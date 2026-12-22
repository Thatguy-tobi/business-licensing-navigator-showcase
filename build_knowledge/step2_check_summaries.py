"""Check every summary in knowledge/summaries/ against the saved source snapshots.

For each block of a summary (a paragraph or a bullet with its continuation lines):
  - every citation tag like [S4 p.2, 1.5] must point to a snapshot that exists,
    and to a page that exists in that snapshot;
  - every number in the block (fees, days, metres, staff counts, dates) must appear
    on one of the cited pages. If the block cites no page, the whole source is searched;
  - a block that contains numbers but no citation is flagged. List items inherit the
    citations of the line that introduces them, e.g. "Fees by tier [S8 p.3]:".

Anything flagged must be checked by a person before the summary is used.

Usage:
  python build_knowledge/step2_check_summaries.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.logic.numbers import NUMBER  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = config.SUMMARIES
SNAPSHOT_DIR = config.OFFICIAL_PAGES

CITATION = re.compile(r"\[(S\d+)(?:\s+p\.(\d+))?[^\]]*\]")
LIST_MARKER = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")
BLOCKED_MARKERS = ("Radware Captcha Page", "Please solve this CAPTCHA")


def load_snapshot(source_id: str) -> dict[int, str] | None:
    """Return {page_number: text}; page 0 holds the whole document."""
    path = SNAPSHOT_DIR / f"{source_id}.txt"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    if any(marker in text for marker in BLOCKED_MARKERS):
        return None
    pages = {0: text}
    # OCR'd pages are marked "--- page 2 (OCR) ---" by fetch_sources.py
    for match in re.finditer(r"--- page (\d+)(?: \(OCR\))? ---\n(.*?)(?=\n--- page \d+(?: \(OCR\))? ---|\Z)", text, re.S):
        pages[int(match.group(1))] = match.group(2)
    return pages


def normalise(text: str) -> str:
    # "N5, 000" and "250,000" both become plain digits, and "250,000.00" (as fee tables print it)
    # matches "250,000" in a summary
    # a thousands comma is followed by exactly 3 digits; "09034423126,07012990552" is two numbers
    text = re.sub(r"(?<=\d),\s?(?=\d{3}(?!\d))", "", text)
    return re.sub(r"(?<=\d)\.0+(?!\d)", "", text)


def number_in(number: str, text: str) -> bool:
    return re.search(rf"(?<![\d.]){re.escape(number)}(?![\d]|\.\d)", normalise(text)) is not None


def split_blocks(markdown: str) -> list[list[tuple[int, str]]]:
    """Group lines into blocks: a new block starts at a blank line, heading or list item."""
    blocks, current = [], []
    for number, line in enumerate(markdown.splitlines(), start=1):
        starts_new = not line.strip() or line.startswith("#") or LIST_MARKER.match(line)
        if starts_new and current:
            blocks.append(current)
            current = []
        if line.strip() and not line.startswith("#"):
            current.append((number, line))
    if current:
        blocks.append(current)
    return blocks


def in_header(block: list[tuple[int, str]], header_end: int) -> bool:
    return block[0][0] <= header_end


def check_file(path: Path, snapshots: dict) -> list[str]:
    markdown = path.read_text(encoding="utf-8")
    lines = markdown.splitlines()
    # the metadata header (regulator, sources, date read) ends at the "Date read" line
    header_end = next((i + 1 for i, line in enumerate(lines) if line.startswith("Date read")), 0)
    problems = []
    lead_citations = []  # citations of an intro line ending in ":", inherited by its list items

    for block in split_blocks(markdown):
        if in_header(block, header_end):
            continue
        text = " ".join(line for _, line in block)
        line_number = block[0][0]
        is_list_item = LIST_MARKER.match(block[0][1]) is not None
        citations = CITATION.findall(text)
        body = LIST_MARKER.sub("", CITATION.sub("", text))
        if not is_list_item:
            lead_citations = citations if body.rstrip().endswith(":") else []
        elif not citations:
            citations = lead_citations
        body = re.sub(r"https?://\S+|www\.\S+", "", body)
        body = re.sub(r"\bS\d+\b", "", body)  # source ids like "S6" are not facts
        # numbers from the summary get the same normalising as the snapshot text ("250,000.00" -> "250000")
        numbers = [re.sub(r"\.0+$", "", n.replace(",", "")) for n in NUMBER.findall(body)]

        cited_pages = []
        for source_id, page in citations:
            pages = snapshots.get(source_id)
            if pages is None:
                problems.append(f"line {line_number}: cites {source_id}, but its snapshot is missing or blocked")
                continue
            page_number = int(page) if page else 0
            if page_number not in pages:
                problems.append(f"line {line_number}: cites {source_id} p.{page_number}, which does not exist")
                continue
            cited_pages.append((source_id, page_number, pages[page_number]))

        if numbers and not citations:
            problems.append(f"line {line_number}: has numbers {numbers} but no citation")
            continue

        for number in numbers:
            if cited_pages and not any(number_in(number, page_text) for _, _, page_text in cited_pages):
                where = ", ".join(f"{s} p.{p}" if p else s for s, p, _ in cited_pages)
                problems.append(f"line {line_number}: number {number} not found in {where}")

    return problems


def main() -> None:
    snapshots = {}
    for path in SNAPSHOT_DIR.glob("S*.txt"):
        snapshots[path.stem] = load_snapshot(path.stem)
    blocked = [source_id for source_id, pages in snapshots.items() if pages is None]
    if blocked:
        print(f"Snapshots missing or blocked: {', '.join(sorted(blocked))}\n")

    total = 0
    for path in sorted(DOCS_DIR.glob("*.md")):
        problems = check_file(path, snapshots)
        total += len(problems)
        status = "OK  " if not problems else "FLAG"
        print(f"{status} {path.name}  ({len(problems)} issue(s))")
        for problem in problems:
            print(f"       {problem}")

    print(f"\n{total} issue(s) to review.")
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
