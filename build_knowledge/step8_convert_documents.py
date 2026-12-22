"""Turn each official document into Markdown a person can read and the chunker can cut (Step 8).

Route A of docs/plans/pdf-search-index.md: read the document once into blocks (headings,
paragraphs, list items, tables, scanned pages), write the blocks as Markdown, and cut chunks from
the Markdown later. The Markdown is the evidence of what the machine read: open it next to the PDF
to check it, and git shows what changed when a regulator publishes a new version.

Reads   knowledge/official_pages/raw/<id>.pdf|html|mhtml  (saved by step 1)
Writes  knowledge/official_pages/markdown/<id>.md          (S6 and S7 stay on this machine: .gitignore)
        results/reports/document_outline.md                 (what to review before chunking)

Each Markdown file is then checked against its original (src/logic/document_check.py): every
source line and every number must be in it, apart from running headers. Anything missing is
listed in the report, so nobody has to compare the files by eye.

Scanned pages are read by OCR (RapidOCR, local) and marked as OCR in the Markdown. OCR takes about
14 seconds a page, so its results are kept in knowledge/official_pages/ocr/<id>.json, keyed by the
PDF's sha256: an unchanged PDF is never read twice. Tables printed over several pages are joined
(src/logic/tables.py).

Free: no model or network calls.

Usage:
  python build_knowledge/step8_convert_documents.py          all documents
  python build_knowledge/step8_convert_documents.py S7 S12   only these
"""

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.logic.document_blocks import Document, outline, to_markdown  # noqa: E402
from src.logic.document_check import Completeness, check_complete  # noqa: E402
from src.logic.reading_pdfs import read_pdf  # noqa: E402
from src.logic.reading_web_pages import read_web_page  # noqa: E402

ROOT = config.ROOT
RAW_DIR = config.OFFICIAL_PAGES / "raw"
MANIFEST_FILE = config.OFFICIAL_PAGES / "manifest.json"
OUT_DIR = config.DOCUMENT_MARKDOWN
OCR_DIR = config.OCR_CACHE
REPORT_FILE = config.REPORTS / "document_outline.md"
LONG_HEADING = 80   # headings longer than this (questions aside) are worth a look: they may be sentences


def read(path: Path) -> Document:
    if path.suffix.lower() == ".pdf":
        return read_pdf(path, ocr_cache=OCR_DIR / f"{path.stem}.json")
    return read_web_page(path)


def repeated_serials(document: Document) -> list[str]:
    """Serial numbers printed twice in a joined table: a fault in the source worth a person's look
    (S12 numbers both "WAREHOUSE" and "ARTISANS/TRADERS" as 60)."""
    found = []
    for table in (b for b in document.blocks if b.kind == "table" and b.row_pages):
        counts = collections.Counter(row[0] for row in table.rows if row[0].isdigit())
        found += [f"{serial} (x{count})" for serial, count in counts.items() if count > 1]
    return found


def raw_file(source_id: str) -> Path | None:
    files = [p for p in RAW_DIR.glob(f"{source_id}.*") if p.suffix.lower() in (".pdf", ".html", ".mhtml")]
    return files[0] if files else None


def summary_row(source: dict, document: Document, check: Completeness) -> str:
    kinds = collections.Counter(block.kind for block in document.blocks)
    chars = sum(len(block.text) for block in document.blocks)
    return (f"| {source['id']} | {source.get('format', '')} | {document.pages or ''} | {kinds['heading']} | "
            f"{kinds['paragraph']} | {kinds['item']} | {kinds['table']} | {len(document.ocr_lines)} | {kinds['image_page']} | "
            f"{len(document.removed_lines)} | {len(document.repaired_words)} | {chars:,} | "
            f"{check.found} of {check.lines - check.header_lines} | {len(check.missing)} | "
            f"{sum(check.missing_numbers.values())} |")


def completeness(source: dict, check: Completeness) -> list[str]:
    if not check.missing and not check.missing_numbers:
        return []
    if source.get("confidential"):
        return [(f"- **Not found in the Markdown:** {len(check.missing)} lines, "
                f"{sum(check.missing_numbers.values())} numbers (confidential: run the step locally to see them)")]
    lines = []
    if check.missing:
        shown = "; ".join(f"`{text[:60]}`" + (f" (p.{page})" if page else "") for page, text in check.missing[:12])
        more = f" and {len(check.missing) - 12} more" if len(check.missing) > 12 else ""
        lines += [f"- **Lines not found in the Markdown ({len(check.missing)}):** {shown}{more}"]
    if check.missing_numbers:
        lines += ["- **Numbers short in the Markdown:** "
                  + ", ".join(f"`{number}` x{count}" for number, count in check.missing_numbers.items())]
    return lines


def details(source: dict, document: Document, check: Completeness) -> list[str]:
    lines = ["", f"## {source['id']}: {source['title']}", ""]
    lines += completeness(source, check)
    scans = [str(b.page) for b in document.blocks if b.kind == "image_page"]
    if scans:
        lines += [f"- **Scanned pages, no text yet ({len(scans)}):** {', '.join(scans)}"]
    if document.ocr_lines:
        pages = ", ".join(str(page) for page in document.ocr_lines)
        lines += [(f"- **Read by OCR ({len(document.ocr_lines)} pages: {pages}):** check any number against the "
                  "page image before it is used")]
    if document.blank_pages:
        lines += [f"- **Blank pages skipped:** {', '.join(map(str, document.blank_pages))}"]
    if document.rows_moved:
        lines += [f"- **Table rows printed outside the ruled grid, put back in their table ({len(document.rows_moved)}):** "
                  + "; ".join(f"`{row[:70]}`" for row in document.rows_moved)]
    if repeated_serials(document):
        lines += [f"- **Serial numbers printed twice in the source:** {', '.join(repeated_serials(document))}"]
    if document.repaired_words:
        lines += [f"- **Split words joined:** {'; '.join(document.repaired_words)}"]
    if source.get("confidential"):
        lines += [f"- **Running header lines removed:** {len(document.removed_lines)}",
                  "- Confidential document: its outline and Markdown stay on this machine."]
        return lines
    if document.removed_lines:
        shown = "; ".join(f"`{text[:70]}`" for text in document.removed_lines[:6])
        more = f" and {len(document.removed_lines) - 6} more" if len(document.removed_lines) > 6 else ""
        lines += [f"- **Running header and footer lines removed:** {shown}{more}"]
    long = [b.text for b in outline(document) if len(b.text) > LONG_HEADING and not b.text.endswith("?")]
    if long:
        lines += [f"- **Long headings to check ({len(long)}):** " + "; ".join(f"`{t[:60]}...`" for t in long[:4])]
    headings = outline(document)
    if headings:
        lines += ["", "Outline:", ""]
        lines += [f"{'  ' * (b.level - 1)}- {b.text}" + (f" (p.{b.page})" if b.page else "") for b in headings[:60]]
        if len(headings) > 60:
            lines += [f"- ... and {len(headings) - 60} more headings (see the Markdown file)"]
    tables = [b for b in document.blocks if b.kind == "table"]
    if tables:
        lines += ["", "Tables:", ""]
        for t in tables:
            pages = sorted(set(t.row_pages)) if t.row_pages else [t.page]
            where = f"p.{pages[0]}" + (f"-{pages[-1]}" if len(pages) > 1 else "") if pages[0] else ""
            named = f"; columns: `{' / '.join(t.columns)[:150]}`" if t.columns else ""
            lines += [(f"- {where + ', ' if where else ''}{len(t.rows)} rows x {len(t.rows[0])} columns{named}; "
                      f"first row: `{' / '.join(cell for cell in t.rows[0] if cell)[:90]}`")]
    return lines


def main() -> None:
    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    sources = {s["id"]: {**manifest.get(s["id"], {}), **s}
               for s in json.loads(config.SOURCES_FILE.read_text(encoding="utf-8"))}
    wanted = sys.argv[1:] or list(sources)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    rows, sections = [], []
    for source_id in wanted:
        source, path = sources[source_id], raw_file(source_id)
        if path is None:
            print(f"SKIP  {source_id}  no raw file")
            continue
        document = read(path)
        markdown = to_markdown(source, document)
        (OUT_DIR / f"{source_id}.md").write_text(markdown, encoding="utf-8")
        check = check_complete(path, config.OFFICIAL_PAGES / f"{source_id}.txt", markdown, document)
        rows.append(summary_row(source, document, check))
        sections += details(source, document, check)
        kinds = collections.Counter(block.kind for block in document.blocks)
        print(f"OK    {source_id}  {path.suffix[1:]:5}  {kinds['heading']:>3} headings  {kinds['table']:>2} tables  "
              f"{len(document.ocr_lines):>2} OCR pages  {len(check.missing):>2} lines and "
              f"{sum(check.missing_numbers.values()):>2} numbers not found")

    report = [
        "# Document outline (step 8)",
        "",
        "What the readers found in each official document, to check before anything is chunked or embedded.",
        "Made by `build_knowledge/step8_convert_documents.py`; the Markdown files are in",
        "`knowledge/official_pages/markdown/`. Nothing here was checked by a person yet.",
        "",
        "Completeness is checked in code: every line and number of the original (apart from running",
        "headers) must be in the Markdown. The last three columns count what was found and what was not;",
        "anything not found is listed under its document. On web pages that is page furniture (menus,",
        "chat widgets, buttons); on PDFs it should be nothing. For scanned pages the original is the OCR",
        "text: the check proves the Markdown holds all of it, not that OCR read the page right. Numbers",
        "on OCR pages need a person's look at the page image before they are used.",
        "",
        "To review the structure: check that each outline matches the document's own sections.",
        "",
        "| Source | Format | Pages | Headings | Paragraphs | List items | Tables | Pages read by OCR | Scanned pages not read | Header lines removed | Words joined | Characters | Source lines found | Lines not found | Numbers not found |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        *rows,
        *sections,
    ]
    REPORT_FILE.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\nMarkdown in {OUT_DIR.relative_to(ROOT)}; report in {REPORT_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
