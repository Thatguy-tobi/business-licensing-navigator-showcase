"""Download each official source and save a dated text snapshot.

Reads knowledge/sources/sources.json and writes, for each source:
  knowledge/official_pages/raw/<id>.<pdf|html>   the file exactly as downloaded
  knowledge/official_pages/<id>.txt              extracted text, with page markers for PDFs
and a manifest (knowledge/official_pages/manifest.json) recording URL, fetch time and hash.

Summaries are written from these snapshots, never from memory, so every fact
can be traced back to a saved copy of the official page.

Usage:
  python build_knowledge/step1_fetch_sources.py            fetch every source
  python build_knowledge/step1_fetch_sources.py S4 S6      fetch only these ids
  python build_knowledge/step1_fetch_sources.py --import S3 saved_page.html
      use a page you saved from your own browser (for sites that block scripts)

Scanned PDFs: give the source "ocr": true in knowledge/sources/sources.json. Pages with no text layer are then
read with RapidOCR (local, free) and marked "(OCR)" in the snapshot and the manifest.
"""

import hashlib
import io
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.logic.ocr import ocr_image  # noqa: E402
from src.logic.reading_web_pages import mhtml_to_html  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = config.SOURCES_FILE
SNAPSHOT_DIR = config.OFFICIAL_PAGES
RAW_DIR = SNAPSHOT_DIR / "raw"
MANIFEST_FILE = SNAPSHOT_DIR / "manifest.json"

HEADERS = {"User-Agent": "Mozilla/5.0 (licensing-navigator; polite single fetch)"}
DELAY_SECONDS = 2  # pause between requests so we stay polite to government servers
# Bot-protection pages come back as HTTP 200, so detect them by their text
BLOCKED_MARKERS = ("Radware Captcha Page", "Please solve this CAPTCHA")


MIN_PAGE_CHARS = 40  # a page with less text than this is treated as a scan


def pdf_to_text(data: bytes, ocr: bool = False) -> tuple[str, list[int]]:
    """Text of each page, with page markers. With ocr=True, pages with no text layer are read from
    their largest image and marked "(OCR)". Returns the text and the OCR'd page numbers."""
    reader = PdfReader(io.BytesIO(data))
    pages, ocr_pages = [], []
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if ocr and len(text.strip()) < MIN_PAGE_CHARS and page.images:
            image = max(page.images, key=lambda img: len(img.data))
            text = ocr_image(image.data, int(page.get("/Rotate") or 0))
            pages.append(f"--- page {number} (OCR) ---\n{text}")
            ocr_pages.append(number)
        else:
            pages.append(f"--- page {number} ---\n{text}")
    return "\n\n".join(pages), ocr_pages


def html_to_text(data: bytes) -> str:
    soup = BeautifulSoup(data, "html.parser")
    # "select" drops the Google Translate language list that some portals embed
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "form", "select"]):
        tag.decompose()
    lines = (line.strip() for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


def download(source: dict) -> bytes:
    response = requests.get(source["url"], headers=HEADERS, timeout=60)
    response.raise_for_status()
    return response.content


def save_snapshot(source: dict, data: bytes) -> dict:
    ocr_pages = []
    if data[:5] == b"%PDF-":
        extension = "pdf"
        text, ocr_pages = pdf_to_text(data, ocr=source.get("ocr", False))
    elif b"Snapshot-Content-Location:" in data[:2000]:
        extension, text = "mhtml", html_to_text(mhtml_to_html(data))
    else:
        extension, text = "html", html_to_text(data)
    if any(marker in text for marker in BLOCKED_MARKERS):
        raise RuntimeError("site returned a bot-protection page; save it from your browser and use --import")

    (RAW_DIR / f"{source['id']}.{extension}").write_bytes(data)
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    header = (
        f"SOURCE ID: {source['id']}\n"
        f"REGULATOR: {source['regulator']}\n"
        f"TITLE: {source['title']}\n"
        f"URL: {source['url']}\n"
        f"FETCHED AT: {fetched_at}\n"
        + (f"OCR: pages {', '.join(map(str, ocr_pages))} are scans, read by RapidOCR. Check figures and "
           f"names against raw/{source['id']}.pdf before quoting them.\n" if ocr_pages else "")
        + f"{'=' * 70}\n\n"
    )
    (SNAPSHOT_DIR / f"{source['id']}.txt").write_text(header + text, encoding="utf-8")

    return {
        **source,
        "format": extension,
        "fetched_at": fetched_at,
        "sha256": hashlib.sha256(data).hexdigest(),
        "text_chars": len(text),
        **({"ocr_pages": ocr_pages} if ocr_pages else {}),
    }


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8")) if MANIFEST_FILE.exists() else {}

    if sys.argv[1:2] == ["--import"]:
        source_id, saved_file = sys.argv[2], Path(sys.argv[3])
        source = next(s for s in sources if s["id"] == source_id)
        entry = save_snapshot(source, saved_file.read_bytes())
        manifest[source_id] = {**entry, "imported_from": saved_file.name}
        MANIFEST_FILE.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"OK    {source_id}  imported from {saved_file.name}  ({entry['text_chars']} chars)")
        return

    wanted = set(sys.argv[1:])
    for source in sources:
        if wanted and source["id"] not in wanted:
            continue
        if source.get("manual") and not wanted:
            print(f"SKIP  {source['id']}  saved by hand; update it with --import")
            continue
        try:
            entry = save_snapshot(source, download(source))
            manifest[source["id"]] = entry
            print(f"OK    {source['id']}  {entry['format']:4}  {entry['text_chars']:>7} chars  {source['title'][:50]}")
        except Exception as error:  # keep going so one broken site doesn't stop the rest
            print(f"FAIL  {source['id']}  {error}")
        time.sleep(DELAY_SECONDS)

    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\nManifest written to {MANIFEST_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
