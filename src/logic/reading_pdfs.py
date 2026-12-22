"""Read a PDF into blocks: headings, paragraphs, list items and tables, each with its page.

pdfplumber reads the text layer. It keeps words whole where pypdf split them (S6's "Registratio n"
is only in the old pypdf text), and it reads curly quotes, dashes and bullets as themselves.
Four clean-ups, each measured on our documents (docs/plans/pdf-search-index.md):

1. Running headers and footers. A line near the top or bottom of the page that repeats, with its
   digits masked, on at least 60% of pages is dropped, and so is a ruled box that repeats the same
   way. S7 repeats a nine-line header box on every page ("Document Ref. No. ...", "Page Page 3 of
   13"); left in, it would sit in every chunk.
2. Tables. Areas pdfplumber finds by their ruled lines become table blocks, and their text is taken
   out of the running text, so table row numbers are never read as headings (S12).
3. Headings. A numbered line ("3.2 Pre-registration inspection", "2.0 Structure of ...:") whose
   numbering gives its level, with a trailing ".0" ignored, so "2.0" and "2" are both level 1.
   In bold or larger type it is a heading at any level. In plain type only a top-level number
   with a full stop counts ("4. Application" in S4), and only when the line is short, stops
   before the right margin and continues the numbering (1, or the last top-level number plus
   one). So a wrapped numbered sentence ("1.1. These Guidelines are for the general public and
   ...") and item 16 of a list under section 3 stay body text, and plain headings that follow
   each other with nothing between them ("1. Fever", "2. Jaundice") are a list, not sections.
   Dates and amounts are never headings.
   A short, fully bold line with no number that starts with a capital ("PREFACE", "Step I") is a
   heading one level below the last numbered heading.
4. Split words. Two pieces are joined ("Apa rt" -> "Apart" in S8) when the joined word appears
   elsewhere in the same document and at least one piece never appears on its own. A hyphen at a
   line end is removed only when the joined word appears elsewhere ("regis-" + "tration").

5. Scans and blank pages. A page mostly covered by one image is a scan, even when it carries a
   text layer: that layer is someone else's OCR, and S20's first page shows how poor it can be
   ("consequentiy resolved nd approvod"). Scans are read by our OCR (ocr.py, cached by the PDF's
   sha256) when a cache file is given, and marked ocr; without one they become image_page blocks.
   A page with no text and no image (S8 p.6, S12 p.6) is blank and skipped. Where step 8b has put
   back the spaces OCR lost (every character checked unchanged), those lines are used.
6. Tables over several pages are joined into one, with column names and each row's page
   (tables.py), so S12's fee amounts keep their zone and whether they are registration or renewal.
"""

import collections
import itertools
import re
import statistics
from dataclasses import dataclass
from pathlib import Path

import pdfplumber

from .document_blocks import Block, Document, clean
from .ocr import ocr_pdf_pages
from .ocr_spacing import spaced_lines
from .tables import join_tables

SCAN_COVER = 0.8            # a page this much covered by one image is a scan (S13's pages: 83-88%)
EDGE = 0.2                 # top and bottom share of the page where running headers and footers sit
REPEATED = 0.6              # share of pages a line must repeat on to count as a running header
MIN_PAGES_FOR_HEADERS = 3   # with fewer pages, a repeat is not evidence of a running header
MIN_PAGE_CHARS = 40         # a page with less text than this is a scan (as in step 1)
GAP_ALLOWANCE = 1.5         # a gap above a line bigger than this many normal line gaps starts a new block
MAX_HEADING_CHARS = 90
PLAIN_HEADING_CHARS = 60    # a heading in plain type is at most this long
RIGHT_MARGIN = 0.85         # a line ending past this share of the widest line has wrapped

NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)(\.?)\s+(\S.*)$")
LIST_MARKER = re.compile(r"^(?:[•●▪–—*-]|\(?[a-z]\)|\(?(?:i{1,3}|iv|vi{0,3}|ix|xi{0,3})[.)]"
                         r"|\(\d{1,2}\))\s+", re.IGNORECASE)
BULLET = re.compile(r"^[•●▪*]\s+")
SENTENCE_END = (".", ",", ";")
MONTHS = re.compile(r"^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.IGNORECASE)
WORD = re.compile(r"[A-Za-z]+")


@dataclass
class Line:
    text: str
    page: int
    top: float
    bottom: float
    x1: float
    size: float
    bold: float          # share of the line's characters in a bold font
    page_height: float

    @property
    def at_edge(self) -> bool:
        return self.top < EDGE * self.page_height or self.bottom > (1 - EDGE) * self.page_height


def _mask(text: str) -> str:
    return re.sub(r"\d+", "#", text.lower())


def _inside(line: dict, box: tuple) -> bool:
    middle = (line["top"] + line["bottom"]) / 2
    return box[1] <= middle <= box[3] and line["x1"] > box[0] and line["x0"] < box[2]


def _table_rows(table) -> list[list[str]] | None:
    """A ruled area counts as a table only with at least two rows and two columns of text."""
    rows = [[clean(cell or "") for cell in row] for row in table.extract()]
    rows = [row for row in rows if any(row)]
    if len(rows) < 2 or max(sum(1 for cell in row if cell) for row in rows) < 2:
        return None
    return rows


def _page_kind(page) -> str:
    """text, scan or blank (rule 5)."""
    area = page.width * page.height
    if any(image["width"] * image["height"] >= SCAN_COVER * area for image in page.images):
        return "scan"
    return "text" if len((page.extract_text() or "").strip()) >= MIN_PAGE_CHARS else "blank"


def _read_page(page, number: int) -> tuple[list[Line], list[tuple[float, Block, bool]], str]:
    """The page's text lines (outside tables), its tables with their top position and whether they
    touch the header or footer zone, and the kind of page: text, scan or blank."""
    kind = _page_kind(page)
    if kind != "text":
        return [], [], kind
    tables, boxes = [], []
    for table in page.find_tables():
        rows = _table_rows(table)
        if rows:
            at_edge = table.bbox[1] < EDGE * page.height or table.bbox[3] > (1 - EDGE) * page.height
            tables.append((table.bbox[1], Block("table", page=number, rows=rows), at_edge))
            boxes.append(table.bbox)
    lines = []
    for raw in page.extract_text_lines(return_chars=True):
        chars = [c for c in raw["chars"] if c["text"].strip()]
        if not chars or any(_inside(raw, box) for box in boxes):
            continue
        lines.append(Line(
            text=clean(raw["text"]), page=number, top=raw["top"], bottom=raw["bottom"], x1=raw["x1"],
            size=round(statistics.median(c["size"] for c in chars), 1),
            bold=sum("bold" in c["fontname"].lower() for c in chars) / len(chars),
            page_height=page.height))
    return lines, tables, "text"


def _repeating(found: list[tuple[str, int]], page_count: int) -> set[str]:
    """The masked texts that appear on enough pages to be running headers or footers."""
    if page_count < MIN_PAGES_FOR_HEADERS:
        return set()
    seen: dict[str, set[int]] = collections.defaultdict(set)
    for text, page in found:
        seen[text].add(page)
    needed = max(2, REPEATED * page_count)
    return {text for text, on in seen.items() if len(on) >= needed}


def _table_key(table: Block) -> str:
    """A repeated header box is known by its first cell; the rest varies (S6 page 6 drops the number)."""
    return _mask(table.rows[0][0] or " ".join(table.rows[0]))


def _vocabulary(lines: list[Line]) -> tuple[collections.Counter, collections.Counter]:
    words, pairs = collections.Counter(), collections.Counter()
    for line in lines:
        tokens = [t.lower() for t in WORD.findall(line.text)]
        words.update(tokens)
        pairs.update(itertools.pairwise(tokens))
    return words, pairs


def repair_split_words(text: str, words: collections.Counter, pairs: collections.Counter) -> tuple[str, list[str]]:
    """Join two pieces when the joined word is known from elsewhere in the document and at least one
    piece never appears except in this split. Returns the text and what was joined."""
    repairs = []

    def join(match: re.Match) -> str:
        first, second = match.group(1), match.group(2)
        a, b = first.lower(), second.lower()
        joined = a + b
        alone_a, alone_b = words[a] - pairs[(a, b)], words[b] - pairs[(a, b)]
        if words[joined] > 0 and (alone_a == 0 or alone_b == 0) and len(joined) >= 4:
            repairs.append(f"{first} {second} -> {first}{second}")
            return first + second
        return match.group(0)

    return re.sub(r"\b([A-Za-z]+) ([a-z]+)\b", join, text), repairs


def _join(previous: str, text: str, words: collections.Counter) -> str:
    """Continue a block with the next line, mending a hyphen split at the line end."""
    if previous.endswith("-") and len(previous) > 1 and previous[-2].isalpha() and text[:1].islower():
        head = WORD.findall(previous)[-1] if WORD.findall(previous) else ""
        tail = WORD.match(text)
        if head and tail and words[(head + tail.group(0)).lower()] > 0:
            return previous[:-1] + text
        return previous + text
    return f"{previous} {text}"


def heading_level(line: Line, body_size: float, last_numbered: int, widest: float,
                  last_top: int = 0) -> int | None:
    """The heading level of a line, or None if it is body text. See rule 3 in the module docstring.
    last_numbered is the level of the last numbered heading, last_top the last top-level number,
    widest the document's usual right edge of text."""
    text = line.text
    styled = line.bold >= 0.6 or line.size >= body_size + 1
    short = len(text) <= MAX_HEADING_CHARS and not text.endswith(SENTENCE_END)
    match = NUMBERED.match(text)
    if match:
        number, dot, rest = match.groups()
        if MONTHS.match(rest) or not rest[:1].isalpha():
            return None
        parts = number.split(".")
        while len(parts) > 1 and parts[-1] == "0":
            parts.pop()
        # one closing full stop is allowed on a numbered heading ("2. Application : On-Line Application.")
        bare = text.removesuffix(".")
        unfinished = not bare.endswith(SENTENCE_END)
        if styled and unfinished and len(text) <= MAX_HEADING_CHARS:
            return min(len(parts), 4)
        wrapped = line.x1 >= RIGHT_MARGIN * widest
        if (len(parts) == 1 and dot and rest[:1].isupper() and len(text) <= PLAIN_HEADING_CHARS
                and not wrapped and unfinished and int(parts[0]) in (1, last_top + 1)):
            return 1
        return None
    if line.bold >= 0.9 and short and text[:1].isupper() and not LIST_MARKER.match(text):
        return min(last_numbered + 1, 4)
    return None


def _normal_gap(pages: list[list[Line]]) -> float:
    """The usual space between two lines of one paragraph in this document."""
    gaps = [b.top - a.bottom for lines in pages for a, b in itertools.pairwise(lines) if b.top > a.bottom]
    return statistics.median(gaps) if gaps else 3.0


def read_pdf(path: Path, ocr_cache: Path | None = None) -> Document:
    """Read a PDF into blocks. With ocr_cache (a JSON file), scanned pages are read by OCR and the
    result is kept there; without it, they are listed as image_page blocks (fast, for tests)."""
    with pdfplumber.open(path) as pdf:
        read = [_read_page(page, number) for number, page in enumerate(pdf.pages, start=1)]
        page_count = len(pdf.pages)
    scans = [number for number, (_, _, kind) in enumerate(read, start=1) if kind == "scan"]
    ocr_lines = ocr_pdf_pages(path, scans, ocr_cache) if ocr_cache and scans else {}
    # spaces put back by step 8b, used only when made from exactly this OCR, every character unchanged
    spaced = spaced_lines(ocr_cache, ocr_lines) if ocr_lines else None
    respaced = sorted(n for n in ocr_lines if spaced and spaced[n] != ocr_lines[n])
    ocr_lines = spaced or ocr_lines

    running = _repeating([(_mask(line.text), line.page) for lines, _, _ in read for line in lines if line.at_edge],
                         page_count)
    running_tables = _repeating([(_table_key(table), table.page) for _, tables, _ in read
                                 for _, table, at_edge in tables if at_edge], page_count)

    def header_box(table: Block, at_edge: bool) -> bool:
        return at_edge and _table_key(table) in running_tables

    removed = sorted({line.text for lines, _, _ in read for line in lines if line.at_edge and _mask(line.text) in running})
    removed += sorted({" / ".join(cell for row in table.rows for cell in row if cell)
                       for _, tables, _ in read for _, table, at_edge in tables if header_box(table, at_edge)})
    pages = [[line for line in lines if not (line.at_edge and _mask(line.text) in running)] for lines, _, _ in read]
    tables_by_page = [[(top, table) for top, table, at_edge in tables if not header_box(table, at_edge)]
                      for _, tables, _ in read]

    body = [line for lines in pages for line in lines]
    body_size = collections.Counter(line.size for line in body).most_common(1)[0][0] if body else 0
    widest = statistics.quantiles([line.x1 for line in body], n=20)[-1] if len(body) > 1 else 0
    close_gap = GAP_ALLOWANCE * _normal_gap(pages) + 1
    words, pairs = _vocabulary(body)

    blocks: list[Block] = []
    repairs: list[str] = []
    plain_headings: list[int] = []      # positions of headings found in plain type
    last_numbered, last_top, previous_line = 1, 0, None
    blank: list[int] = []
    for number, ((_, _, kind), lines, tables) in enumerate(zip(read, pages, tables_by_page), start=1):
        if kind != "text":
            if kind == "blank":
                blank.append(number)
            elif number in ocr_lines:
                blocks.append(Block("paragraph", "\n".join(ocr_lines[number]), page=number, ocr=True))
            else:
                blocks.append(Block("image_page", page=number))
            previous_line = None
            continue
        # tables sit in the text where they start on the page
        items = [(line.top, line) for line in lines] + tables
        for _, item in sorted(items, key=lambda pair: pair[0]):
            if isinstance(item, Block):
                blocks.append(item)
                previous_line = None
                continue
            line = item
            line.text, fixed = repair_split_words(line.text, words, pairs)
            repairs += fixed
            text = line.text
            previous = blocks[-1] if blocks else None
            close = (previous_line is not None and previous_line.page == line.page
                     and line.top - previous_line.bottom <= close_gap)
            numbered = NUMBERED.match(text)
            # a heading wrapped over two bold lines ("3.1 First Part of a Long Heading,
            # Continued" / "on the Next Line") is one heading
            if (previous and previous.kind == "heading" and close and not numbered and not LIST_MARKER.match(text)
                    and line.bold >= 0.6 and previous_line.bold >= 0.6):
                previous.text = f"{previous.text} {text.rstrip(':').strip()}"
                previous_line = line
                continue
            level = heading_level(line, body_size, last_numbered, widest, last_top)
            if level is not None:
                if numbered and line.bold < 0.6 and line.size < body_size + 1:
                    plain_headings.append(len(blocks))
                blocks.append(Block("heading", text.rstrip(":").strip(), level=level, page=line.page))
                if numbered:
                    last_numbered = level
                    if level == 1:
                        last_top = int(numbered.group(1).split(".")[0])
            else:
                marker = LIST_MARKER.match(text) or numbered
                new_page = previous_line is not None and previous_line.page != line.page
                continues = (previous is not None and previous.kind in ("paragraph", "item") and not marker
                             and (close or (new_page and not previous.text.endswith((".", ":", ";")))))
                if continues:
                    previous.text = _join(previous.text, text, words)
                elif marker:
                    blocks.append(Block("item", BULLET.sub("", text), page=line.page))
                else:
                    blocks.append(Block("paragraph", text, page=line.page))
            previous_line = line
    # plain headings directly after one another, with nothing between them, are a numbered list
    plain = set(plain_headings)
    for position in plain_headings:
        if position + 1 in plain or position - 1 in plain:
            blocks[position].kind, blocks[position].level = "item", 0
    blocks, moved = join_tables(blocks)
    return Document(blocks=blocks, pages=page_count, removed_lines=removed, repaired_words=repairs,
                    blank_pages=blank, ocr_lines=ocr_lines, rows_moved=moved, respaced_pages=respaced)

