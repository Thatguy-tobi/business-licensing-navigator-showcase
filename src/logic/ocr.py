"""Read a scanned page image with RapidOCR (local, free, no network or model API).

Shared by step 1 (the text snapshots) and the document reader (step 8). OCR recognises letters
in a picture, so unlike a PDF's text layer it can misread: every page read this way is marked
as OCR, and amounts from it are never quoted without a person checking the page image.
"""

import hashlib
import io
import json
import statistics
from pathlib import Path

from pypdf import PdfReader

SAME_LINE = 0.5      # a box whose centre is within this share of a typical box height of a line's is on it
METHOD = 2           # bump when the reading changes, so cached pages are read again (2: lines by centre)

_ocr_engines = None


def _box(points) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _covered(found: list[tuple], new: tuple) -> float:
    """Share of the new box's area covered by the already-found boxes, in total. (Checking each found
    box on its own would re-add a line that the first pass split into several small fragments.)"""
    area = (new[2] - new[0]) * (new[3] - new[1])
    if area <= 0:
        return 1.0
    overlap = 0.0
    for box in found:
        width = min(box[2], new[2]) - max(box[0], new[0])
        height = min(box[3], new[3]) - max(box[1], new[1])
        if width > 0 and height > 0:
            overlap += width * height
    return overlap / area


def _reading_order(boxes: list[tuple[tuple, str]]) -> list[str]:
    """Group boxes into printed lines, then read each line left to right. A box joins a line when its
    vertical centre is within half a typical box height of the line's centre (the mean of the
    centres of the boxes already in it).

    Earlier versions did worse: a fixed pixel bucket split one line in two whenever its fragments sat
    either side of a bucket edge, and comparing each box with the line's whole top-to-bottom range
    let that range grow box by box, so on a dense, slightly skewed table every row chained into the
    next and S20's page 5 (53 rows) came out as one line. Centres keep each row apart: 51 rows
    there with their code and rate together, and S13 reads exactly as before (30 lines)."""
    if not boxes:
        return []
    height = statistics.median(box[3] - box[1] for box, _ in boxes)
    lines: list[list[tuple[tuple, str]]] = []
    for box, text in sorted(boxes, key=lambda item: (item[0][1] + item[0][3]) / 2):
        centre = (box[1] + box[3]) / 2
        if lines:
            line_centre = statistics.mean((b[1] + b[3]) / 2 for b, _ in lines[-1])
            if abs(centre - line_centre) <= SAME_LINE * height:
                lines[-1].append((box, text))
                continue
        lines.append([(box, text)])
    return [" ".join(text for _, text in sorted(line, key=lambda item: item[0][0])) for line in lines]


def ocr_image(image: bytes, rotate: int = 0) -> str:
    """Read a scanned page image with RapidOCR (runs locally; no network or model API).

    One pass misses whole lines, and which lines it misses depends on the detection size (checked
    on S13 against a line-by-line reading of the page images). So the page is read twice, at a
    detection size of 2000 px and at RapidOCR's default, and lines the second pass finds where the
    first found nothing are added. On S13 this found all 58 printed lines, with no duplicates.
    """
    global _ocr_engines
    import cv2  # installed with rapidocr-onnxruntime
    import numpy as np
    if _ocr_engines is None:
        from rapidocr_onnxruntime import (
            RapidOCR,  # imported only when a source needs OCR
        )
        _ocr_engines = (RapidOCR(det_limit_side_len=2000), RapidOCR())
    picture = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
    # turn the image the way a PDF viewer turns the page (its /Rotate, degrees clockwise), so the
    # text is upright and lines come out in reading order (S17 is stored sideways)
    turns = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
    if rotate % 360 in turns:
        picture = cv2.rotate(picture, turns[rotate % 360])
    first = [(_box(points), text) for points, text, _ in _ocr_engines[0](picture)[0] or []]
    found = [box for box, _ in first]
    extra = [(_box(points), text) for points, text, _ in _ocr_engines[1](picture)[0] or []
             if _covered(found, _box(points)) < 0.3]
    return "\n".join(_reading_order(first + extra))


def ocr_pdf_pages(path: Path, pages: list[int], cache_file: Path) -> dict[int, list[str]]:
    """OCR the given pages (numbered from 1) of a PDF, each from its largest image, as step 1 does.
    Results are kept in cache_file with the PDF's sha256 and the reading METHOD, so an unchanged PDF
    is never read twice by the same method: S20's 39 pages take about 9 minutes."""
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    if cache.get("sha256") != digest or cache.get("method") != METHOD:
        cache = {"sha256": digest, "method": METHOD, "pages": {}}
    reader = None
    for number in pages:
        if str(number) in cache["pages"]:
            continue
        reader = reader or PdfReader(io.BytesIO(data))
        page = reader.pages[number - 1]
        image = max(page.images, key=lambda img: len(img.data))
        text = ocr_image(image.data, int(page.get("/Rotate") or 0))
        cache["pages"][str(number)] = [line for line in text.splitlines() if line.strip()]
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
    return {number: cache["pages"][str(number)] for number in pages}
