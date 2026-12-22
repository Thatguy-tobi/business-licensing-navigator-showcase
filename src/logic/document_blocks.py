"""The shared shape of a read document, and how it is written out as Markdown.

Both readers (reading_pdfs.py and reading_web_pages.py) turn an official document into a list of
blocks: headings, paragraphs, list items, tables and scanned pages with no text yet. The Markdown
written from them is the reviewable middle step of the document index (docs/plans/pdf-search-index.md,
route A): a person can read what the machine read, git shows what changed when a regulator updates
a document, and the chunker cuts the Markdown, not the PDF.

Markdown conventions the chunker relies on:
  <!-- page N -->                            the page the following text is on (PDFs only)
  <!-- page N (OCR: ...) -->                 the same, for a scanned page read by OCR
  ## / ### / ####                            headings; level 1 in the document is ##, as # is its title
  <!-- page N: scanned image ... -->         a scanned page not read yet
A table joined across pages is written once per page, each part under its own page marker and
with the same column names, so a row is always cited with the page it is printed on.
"""

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass
class Block:
    kind: str                            # heading, paragraph, item, table, image_page
    text: str = ""
    level: int = 0                       # headings only: 1 is the top level
    page: int | None = None              # PDFs: the page the block starts on
    rows: list[list[str]] | None = None  # tables only: data rows (the heading rows are in columns)
    columns: list[str] | None = None     # tables only: one name per column, from the heading rows
    row_pages: list[int] | None = None   # tables only: the page each row is printed on
    ocr: bool = False                    # read by OCR from a scanned image: may misread


@dataclass
class Document:
    blocks: list[Block]
    pages: int | None = None                                   # PDFs only
    removed_lines: list[str] = field(default_factory=list)     # running headers and footers dropped
    repaired_words: list[str] = field(default_factory=list)    # "Apa rt -> Apart"
    blank_pages: list[int] = field(default_factory=list)       # no text and no image
    ocr_lines: dict[int, list[str]] = field(default_factory=dict)  # page -> lines read by OCR
    rows_moved: list[str] = field(default_factory=list)        # table rows found outside the ruled grid
    respaced_pages: list[int] = field(default_factory=list)    # OCR pages whose spaces step 8b put back


def clean(text: str) -> str:
    """One line of text: ligatures and odd spaces made plain, whitespace collapsed."""
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    return re.sub(r"\s+", " ", text).strip()


def outline(document: Document) -> list[Block]:
    return [b for b in document.blocks if b.kind == "heading"]


def _table(rows: list[list[str]], columns: list[str] | None = None) -> list[str]:
    """A Markdown table. With column names, they are its heading row; without, its first row is."""
    rows = ([columns] if columns else []) + rows
    width = max(len(row) for row in rows)
    cells = [[clean(cell or "").replace("|", "\\|") for cell in row] + [""] * (width - len(row)) for row in rows]
    lines = ["| " + " | ".join(cells[0]) + " |", "|" + " --- |" * width]
    return lines + ["| " + " | ".join(row) + " |" for row in cells[1:]]


def _table_by_page(block: Block) -> list[tuple[int, list[str]]]:
    """A table joined across pages is written one page at a time, each part with the column names,
    so every row stays under the right page marker for citations."""
    parts: list[tuple[int, list[list[str]]]] = []
    for row, page in zip(block.rows, block.row_pages, strict=True):
        if parts and parts[-1][0] == page:
            parts[-1][1].append(row)
        else:
            parts.append((page, [row]))
    return [(page, _table(rows, block.columns)) for page, rows in parts]


def to_markdown(source: dict, document: Document) -> str:
    """The document as Markdown, with a header saying where it came from and that no person checked it.
    Nothing here depends on the day it runs, so rerunning the step on unchanged files changes nothing."""
    lines = [
        "<!--",
        f"source: {source['id']}",
        f"regulator: {source['regulator']}",
        f"title: {source['title']}",
        f"url: {source['url']}",
        f"read from the site: {source.get('fetched_at', 'unknown')}",
        f"file: knowledge/official_pages/raw/{source['id']}.{source.get('format', '')}"
        + (f" (sha256 {source['sha256'][:16]})" if source.get("sha256") else ""),
        "Machine-converted by build_knowledge/step8_convert_documents.py and not checked by a person.",
        "Amounts must not be quoted from this file; the checked summaries are the source for amounts.",
        "Do not edit by hand: change the reader and rerun the step.",
        "-->",
        "",
        f"# {source['title']}",
    ]
    page = None
    for block in document.blocks:
        if block.kind == "image_page":
            lines += ["", f"<!-- page {block.page}: scanned image with no text layer; OCR not run yet -->"]
            page = block.page
            continue
        if block.kind == "table" and block.row_pages:
            for part_page, table_lines in _table_by_page(block):
                if part_page != page:
                    page = part_page
                    lines += ["", f"<!-- page {page} -->"]
                lines += [""] + table_lines
            continue
        if block.page is not None and block.page != page:
            page = block.page
            spaces = "; spaces restored by a model, characters unchanged" if page in document.respaced_pages else ""
            lines += ["", f"<!-- page {page} (OCR: read from a scanned image{spaces}; check numbers against the PDF) -->"
                      if block.ocr else f"<!-- page {page} -->"]
        if block.kind == "heading":
            lines += ["", f"{'#' * min(block.level + 1, 6)} {block.text}"]
        elif block.kind == "paragraph":
            lines += ["", block.text]
        elif block.kind == "item":
            lines += [f"- {block.text}"] if lines[-1].startswith("- ") else ["", f"- {block.text}"]
        elif block.kind == "table" and block.rows:
            lines += [""] + _table(block.rows)
    return "\n".join(lines).strip() + "\n"
