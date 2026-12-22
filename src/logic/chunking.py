"""Cut an official document's Markdown (step 8) into chunks for the document search index.

The Markdown, not the PDF, is cut (route A, docs/plans/pdf-search-index.md), so PDFs and web pages
go through one chunker. The rules:

- One section is one chunk: everything under a heading, up to the next heading at any level, with
  the heading path ("3.0 Inspection > 3.2 Pre-Registration Inspection") at the top.
- A section under MIN_CHARS is merged into the next one (its heading stays in the text), so a
  heading with one line under it does not become a chunk of its own. FAQ sections (a question
  heading, as in S9) are never merged: one question and its answer is one chunk.
- A section over MAX_CHARS is split between paragraphs or list items, and the last one is repeated
  at the start of the next part (overlap), so a fact near a cut is whole in at least one chunk. A
  single paragraph over MAX_CHARS (OCR pages are one long paragraph per page) is split between
  lines or sentences in the same way. A section with no headings at all (S16, S18, the OCR'd scans)
  is the same case: it is cut by size.
- A table becomes its own chunks: each row is written as a sentence with its column names
  (tables.row_sentences for serial-numbered fee tables, "column: value" pairs otherwise), and rows
  are grouped up to MAX_CHARS under a "Table columns:" line. A row's page is the page it is
  printed on.
- Every chunk carries what it needs to stand alone and be cited: source id, regulator, title, URL,
  date read, heading path, pages, kind (text, faq or table), ocr (any part read from a scan), and
  checked: false. The plan's guard 1 says amounts are never quoted from a chunk with checked: false.
- The embedded text starts with a context line (regulator, title, section, pages) so each chunk
  means something on its own.

check_chunks proves the cut lost nothing: every word and number in the Markdown's body is in the
chunks at least as often.
"""

import collections
import re
from dataclasses import dataclass, field

from .document_blocks import Block
from .numbers import NUMBER
from .tables import SERIAL_CELL, row_sentences

MAX_CHARS = 1800      # as the summary chunks (step 7)
MIN_CHARS = 200       # a section shorter than this is merged into the next one
PAGE = re.compile(r"^<!-- page (\d+)( \(OCR)?")
HEADING = re.compile(r"^(#{2,6}) (.+)$")
WORD = re.compile(r"[a-z0-9]+")


@dataclass
class Piece:
    kind: str                      # text, item or table
    text: str = ""
    page: int | None = None
    ocr: bool = False
    columns: list[str] | None = None
    rows: list[list[str]] = field(default_factory=list)
    row_pages: list[int | None] = field(default_factory=list)


@dataclass
class Section:
    path: list[str]
    pieces: list[Piece] = field(default_factory=list)
    merged: list[str] = field(default_factory=list)    # headings of small sections merged into this one

    @property
    def faq(self) -> bool:
        return bool(self.path) and self.path[-1].endswith("?")

    def text_length(self) -> int:
        return sum(len(p.text) for p in self.pieces if p.kind != "table")


def read_header(markdown: str) -> dict:
    """The source details from the comment step 8 writes at the top of each file."""
    head = markdown.split("-->", 1)[0]
    fields = dict(line.split(": ", 1) for line in head.splitlines() if ": " in line)
    return {"source": fields.get("source", ""), "regulator": fields.get("regulator", ""),
            "title": fields.get("title", ""), "url": fields.get("url", ""),
            "date_read": fields.get("read from the site", "")[:10]}


def _cells(line: str) -> list[str]:
    return [cell.strip().replace("\\|", "|") for cell in line.strip().strip("|").split(" | ")]


def parse_sections(markdown: str) -> list[Section]:
    """The Markdown body as sections of pieces, each piece with its page and OCR flag."""
    body = markdown.split("-->", 1)[1] if markdown.startswith("<!--") else markdown
    sections = [Section(path=[])]
    levels: list[tuple[int, str]] = []
    page, ocr = None, False
    paragraph: list[str] = []
    table: Piece | None = None

    def flush_paragraph() -> None:
        if paragraph:
            sections[-1].pieces.append(Piece("text", "\n".join(paragraph), page=page, ocr=ocr))
            paragraph.clear()

    def end_table() -> None:
        nonlocal table
        table = None

    lines = body.splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        marker = PAGE.match(stripped)
        if marker:
            flush_paragraph()
            if "OCR not run yet" not in stripped:          # a scan not read yet has no text after it
                page, ocr = int(marker.group(1)), bool(marker.group(2))
            continue
        if stripped.startswith("<!--"):
            continue
        if stripped.startswith("|"):
            flush_paragraph()
            following = lines[index + 1].strip() if index + 1 < len(lines) else ""
            if re.fullmatch(r"\|( --- \|)+", following):            # a heading row
                columns = _cells(stripped)
                pieces = sections[-1].pieces
                # a table written once per page continues when the same columns come back
                if pieces and pieces[-1].kind == "table" and pieces[-1].columns == columns:
                    table = pieces[-1]
                else:
                    table = Piece("table", page=page, ocr=ocr, columns=columns)
                    pieces.append(table)
            elif re.fullmatch(r"\|( --- \|)+", stripped):
                continue
            elif table is not None:
                table.rows.append(_cells(stripped))
                table.row_pages.append(page)
            continue
        end_table()
        if not stripped:
            flush_paragraph()
            continue
        if stripped.startswith("# "):                               # the document title
            continue
        heading = HEADING.match(stripped)
        if heading:
            flush_paragraph()
            level = len(heading.group(1))
            while levels and levels[-1][0] >= level:
                levels.pop()
            levels.append((level, heading.group(2).strip()))
            sections.append(Section(path=[text for _, text in levels]))
            continue
        if stripped.startswith("- "):
            flush_paragraph()
            sections[-1].pieces.append(Piece("item", stripped[2:], page=page, ocr=ocr))
            continue
        paragraph.append(stripped)
    flush_paragraph()
    return [s for s in sections if s.pieces or s.path]


def _merge_small(sections: list[Section]) -> list[Section]:
    """Fold each short section, heading and all, into the start of the next one."""
    out: list[Section] = []
    carry: Section | None = None
    for section in sections:
        if carry is not None:
            heading = [Piece("text", " > ".join(carry.path), page=carry.pieces[0].page if carry.pieces else None)] \
                if carry.path else []
            section.pieces = heading + carry.pieces + section.pieces
            section.merged = carry.merged + ([" > ".join(carry.path)] if carry.path else [])
            carry = None
        has_table = any(p.kind == "table" for p in section.pieces)
        if not section.faq and not has_table and section.text_length() < MIN_CHARS:
            carry = section
            continue
        out.append(section)
    if carry is not None:                     # a short last section joins the one before it
        if out:
            heading = [Piece("text", " > ".join(carry.path))] if carry.path else []
            out[-1].pieces += heading + carry.pieces
            out[-1].merged += [" > ".join(carry.path)] if carry.path else []
        else:
            out.append(carry)
    return out


def _split_text(text: str, limit: int) -> list[str]:
    """A paragraph too long for one chunk, cut between lines (OCR) or sentences, with the last
    line or sentence repeated at the start of the next part."""
    units = text.split("\n") if "\n" in text else re.split(r"(?<=[.;:])\s+", text)
    # a single line or sentence longer than the limit (a wide OCR'd table row) is cut between words
    fitted = []
    for unit in units:
        while len(unit) > limit:
            cut = unit.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            fitted.append(unit[:cut])
            unit = unit[cut:].lstrip()
        fitted.append(unit)
    units = fitted
    parts, current = [], []
    for unit in units:
        if current and len("\n".join(current)) + len(unit) + 1 > limit:
            parts.append("\n".join(current))
            # repeat the last line as overlap only when it and the next line fit together
            current = [current[-1]] if len(current[-1]) + len(unit) + 1 <= limit else []
        current.append(unit)
    if current:
        parts.append("\n".join(current))
    return parts


def _group(pieces: list[Piece], limit: int) -> list[list[Piece]]:
    """Text pieces in chunks of up to limit characters, the last piece of each repeated at the start
    of the next (one paragraph or item of overlap)."""
    expanded: list[Piece] = []
    for piece in pieces:
        if len(piece.text) > limit:
            expanded += [Piece(piece.kind, part, page=piece.page, ocr=piece.ocr) for part in _split_text(piece.text, limit)]
        else:
            expanded.append(piece)
    def size(piece: Piece) -> int:            # as written in the chunk: "- " before an item, a line break after
        return len(piece.text) + (3 if piece.kind == "item" else 1)

    groups, current = [], []
    for piece in expanded:
        if current and sum(size(p) for p in current) + size(piece) > limit:
            groups.append(current)
            # repeat the last piece as overlap only when it and the next piece fit together
            current = [current[-1]] if size(current[-1]) + size(piece) <= limit else []
        current.append(piece)
    if current:
        groups.append(current)
    return groups


def _row_texts(table: Piece) -> list[tuple[int | None, str]]:
    """Each table row as a sentence with its column names."""
    serials = sum(bool(SERIAL_CELL.match(row[0] or "")) for row in table.rows)
    if table.columns and len(table.columns) >= 3 and serials >= len(table.rows) / 2:
        block = Block("table", rows=table.rows, columns=table.columns, row_pages=table.row_pages)
        sentences = row_sentences(block)
        # a group row with no rows under it (rare) would vanish: keep it as its own line
        named = {s.split(" (S/N")[0].split(", ")[0] for _, s in sentences}
        for row, page in zip(table.rows, table.row_pages, strict=True):
            label = row[1].rstrip(" :-") if len(row) > 1 else ""
            if not any(row[2:]) and label and not any(n.startswith(label) for n in named):
                sentences.append((page, f"{label} (S/N {row[0]})." if row[0] else f"{label}."))
        return sentences
    # a form or layout grid ("Name:" in one cell, the rest blank) has no real column names
    columns = table.columns or []
    named = sum(bool(c) for c in columns) >= max(2, len(columns) / 2)
    texts = []
    for row, page in zip(table.rows, table.row_pages, strict=True):
        pairs = [f"{column}: {value}" if column and named else value
                 for column, value in zip(columns or [""] * len(row), row, strict=False) if value]
        if pairs:
            texts.append((page, ("; " if named else " | ").join(pairs) + ("." if named else "")))
    return texts


def _chunk(source: dict, path: list[str], kind: str, body: str, pages: list[int], ocr: bool) -> dict:
    section = " > ".join(path) if path else "Start of the document"
    where = f"Pages: {', '.join(map(str, pages))}" if pages else ""
    context = f"{source['regulator']}: {source['title']}\nSection: {section}" + (f"\n{where}" if where else "")
    return {"source": source["source"], "regulator": source["regulator"], "title": source["title"],
            "url": source["url"], "date_read": source["date_read"], "section": section, "pages": pages,
            "kind": kind, "ocr": ocr, "checked": False, "body": body, "text": f"{context}\n\n{body}"}


def chunk_document(markdown: str) -> list[dict]:
    source = read_header(markdown)
    chunks: list[dict] = []
    for section in _merge_small(parse_sections(markdown)):
        text_pieces = [p for p in section.pieces if p.kind != "table"]
        kind = "faq" if section.faq else "text"
        for group in _group(text_pieces, MAX_CHARS) if text_pieces else []:
            body = "\n".join(("- " if p.kind == "item" else "") + p.text for p in group)
            pages = sorted({p.page for p in group if p.page})
            chunks.append(_chunk(source, section.path, kind, body, pages, any(p.ocr for p in group)))
        for table in (p for p in section.pieces if p.kind == "table"):
            # every part of a table names its columns, so the search knows what the table is about
            columns = f"Table columns: {' | '.join(c for c in table.columns or [] if c)}"
            limit = MAX_CHARS - len(columns) - 1
            rows = _row_texts(table)
            current: list[tuple[int | None, str]] = []
            for row in rows + [(None, "")]:
                if row[1] and (not current or sum(len(t) + 1 for _, t in current) + len(row[1]) <= limit):
                    current.append(row)
                    continue
                if current:
                    pages = sorted({page for page, _ in current if page})
                    body = "\n".join([columns] + [t for _, t in current])
                    chunks.append(_chunk(source, section.path, "table", body, pages, table.ocr))
                current = [row] if row[1] else []
    for number, chunk in enumerate(chunks, start=1):
        chunk["id"] = f"{source['source']}#{number:03d}"
    return chunks


def _body_text(markdown: str) -> str:
    """The Markdown's words, without its comments, heading marks, bullets and table bars."""
    text = markdown.split("-->", 1)[1] if markdown.startswith("<!--") else markdown
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    text = re.sub(r"^#+ |^- |\|", " ", text, flags=re.MULTILINE)
    text = re.sub(r"^ ?---.*$", " ", text, flags=re.MULTILINE)
    return text.lower()


def check_chunks(markdown: str, chunks: list[dict]) -> dict[str, dict[str, int]]:
    """Words and numbers of the Markdown body that are in the chunks fewer times than in the body.
    Chunks are compared by their whole text, context line included, as headings live there."""
    body = _body_text(markdown)
    joined = "\n".join(chunk["text"].lower() for chunk in chunks)
    short = {}
    for name, pattern in (("numbers", NUMBER), ("words", WORD)):
        have = collections.Counter(pattern.findall(joined))
        short[name] = {token: count - have[token] for token, count in collections.Counter(pattern.findall(body)).items()
                       if count > have[token]}
    return short
