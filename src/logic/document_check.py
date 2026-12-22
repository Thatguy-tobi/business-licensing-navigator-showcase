"""Is every line and every number of an official document in its Markdown? (step 8's completeness check)

Nobody can read 19 documents line by line against their Markdown, so this does it in code, against
text taken independently of the reading rules:
  - PDFs: pdfplumber's raw text lines, before header removal, heading rules or joins; and, for
    numbers, pypdf's text as a second opinion from a different library.
  - Web pages: step 1's plain-text snapshot (knowledge/official_pages/<id>.txt), which keeps all of
    the page except navigation, header, footer, forms and scripts.
  - Scanned pages: the OCR lines. This proves the Markdown holds everything OCR read; whether OCR
    read the page right is a different question, answered by a person checking the page image.

A source line counts as found if its text is in the Markdown, or failing that if all its words are
(tables and joined lines change spacing and order). Lines that repeat on at least 60% of pages are
running headers and are counted apart. Every number in the source must appear in the Markdown as
often as it does in the source, less the times it sat in a removed header.

What is left is listed for a person: on web pages it is page furniture (menus, chat widgets,
"Close" buttons), on PDFs it should be nothing.
"""

import collections
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
from pypdf import PdfReader

from .document_blocks import Document
from .numbers import NUMBER

WORD = re.compile(r"[a-z0-9]+")
REPEATED = 0.6   # share of pages a line must repeat on to be a running header (as in reading_pdfs)
EDGE = 0.2       # top and bottom share of the page where headers sit (as in reading_pdfs)


@dataclass
class Completeness:
    lines: int = 0                                                  # source lines with words
    header_lines: int = 0                                           # running headers, removed on purpose
    missing: list[tuple[int, str]] = field(default_factory=list)    # (page, line); page 0 for web pages
    missing_numbers: dict[str, int] = field(default_factory=dict)   # number -> times short

    @property
    def found(self) -> int:
        return self.lines - self.header_lines - len(self.missing)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower().replace("­", "")
    return re.sub(r"\s+", " ", text).strip()


def _markdown_text(markdown: str) -> str:
    text = re.sub(r"<!--.*?-->", " ", markdown, flags=re.DOTALL)        # source header and page markers
    text = re.sub(r"^#+ |^- |\|", " ", text, flags=re.MULTILINE)        # heading marks, bullets, table bars
    text = re.sub(r"^ ?---.*$", " ", text, flags=re.MULTILINE)
    return _norm(text)


def _source(path: Path, snapshot: Path, document: Document) -> tuple[list[tuple[int, str, bool]], list[str]]:
    """The source's text lines with their page and whether they sit at the top or bottom of the page,
    and its text from each library for the number check. A scanned page counts by its OCR lines (its
    own text layer, if any, was replaced on purpose: S20 p.1); a scan not read yet counts for nothing."""
    if path.suffix.lower() != ".pdf":
        text = snapshot.read_text(encoding="utf-8").split("=" * 70, 1)[-1]
        return [(0, line, False) for line in text.splitlines() if line.strip()], [text]
    scans = {b.page for b in document.blocks if b.ocr or b.kind == "image_page"}
    lines = []
    with pdfplumber.open(path) as pdf:
        for n, page in enumerate(pdf.pages, 1):
            if n in document.ocr_lines:
                lines += [(n, line, False) for line in document.ocr_lines[n]]
            elif n not in scans:
                lines += [(n, line["text"], line["top"] < EDGE * page.height or line["bottom"] > (1 - EDGE) * page.height)
                          for line in page.extract_text_lines()]
        plumber = "\n".join(page.extract_text() or "" for n, page in enumerate(pdf.pages, 1) if n not in scans)
    second = "\n".join(page.extract_text() or "" for n, page in enumerate(PdfReader(path).pages, 1) if n not in scans)
    ocr = "\n".join(line for page_lines in document.ocr_lines.values() for line in page_lines)
    return lines, [plumber + "\n" + ocr, second + "\n" + ocr]


def check_complete(path: Path, snapshot: Path, markdown: str, document: Document) -> Completeness:
    lines, texts = _source(path, snapshot, document)
    md = _markdown_text(markdown)
    md_words = collections.Counter(WORD.findall(md))
    removed = {_norm(text) for text in document.removed_lines}
    repaired = [repair.split(" -> ")[0].lower() for repair in document.repaired_words]

    pages = {page for page, _, _ in lines}
    seen: dict[str, set[int]] = collections.defaultdict(set)
    for page, line, _ in lines:
        seen[re.sub(r"\d+", "#", _norm(line))].add(page)
    repeating = {t for t, on in seen.items() if len(pages) >= 3 and len(on) >= REPEATED * len(pages)}
    # a header box can wrap differently on each page (S6: "please do not" / "photocopy) Review Due
    # Date ..."): an edge line made only of the header's own words is part of it
    header_words = set(WORD.findall(" ".join(repeating | removed)))

    result, header_text = Completeness(), []
    for page, line, at_edge in lines:
        text = _norm(line).rstrip("-")
        if not WORD.search(text):
            continue
        result.lines += 1
        words = collections.Counter(WORD.findall(text))
        header_fragment = at_edge and header_words and all(w in header_words or w.isdigit() for w in words)
        if text in removed or re.sub(r"\d+", "#", text) in repeating or header_fragment:
            result.header_lines += 1
            header_text.append(text)
            continue
        found = (text in md or any(piece in text for piece in repaired)
                 or all(md_words[w] >= count for w, count in words.items()))
        if not found:
            result.missing.append((page, line.strip()))

    in_markdown = collections.Counter(NUMBER.findall(md))
    in_headers = collections.Counter(NUMBER.findall(" ".join(header_text + sorted(removed))))
    for text in texts:
        for number, count in collections.Counter(NUMBER.findall(_norm(text))).items():
            short = count - in_markdown[number] - in_headers[number]
            if short > result.missing_numbers.get(number, 0):
                result.missing_numbers[number] = short
    return result
