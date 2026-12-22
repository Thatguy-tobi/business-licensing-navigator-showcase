"""The official form, filled in: the user's approved answers written onto CAC's own PDF (ADR 0025).

The form (S21) has no fillable fields, so each value is written into its box by position. The boxes
are in knowledge/forms/<filing>.yaml (`pdf`), measured on the saved snapshot; the snapshot's sha256
is checked first, so a changed form is refused instead of filled in the wrong places.

- Only approved answers are written. Until every required answer is approved, page 1 carries a
  draft line saying how many are, and the rest stay blank.
- Never-stored fields (the NIN, the identity number), the signature, the photograph and the date of
  the attestation stay blank: the user adds them.
- Text is shrunk to fit its box (10 pt down to 7 pt); the nature of business is wrapped over its
  four lines. A value that still does not fit is reported, never cut.
- Names are written in Noto Sans, which has every Yoruba and Igbo letter (ọ, ẹ, ṣ, ń...).
"""

import hashlib
import io
import unicodedata
from datetime import date

from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .. import config
from . import filing

FONT = "NotoSans"
LARGEST, SMALLEST = 10.0, 7.0
PAD = 4.0                     # space between the box's left edge and the text
INK = (0.05, 0.15, 0.45)      # dark blue, like a pen, so the filled values stand out from the form
DRAFT_RED = (0.75, 0.1, 0.1)
FOOTER = ("Prepared with Navigator from your approved answers. Check every value before you use it. "
          "Add your NIN, identity number, signature, photograph and the date yourself.")


def _font() -> str:
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(config.FONTS / "NotoSans-Regular.ttf")))
    return FONT


def _printable(field: dict, value: str) -> str:
    """The value as it should read on paper: NFC (precomposed letters), dates written out in full."""
    if field["kind"] == "date":
        day = date.fromisoformat(value)
        return f"{day.day} {day:%B %Y}"
    return unicodedata.normalize("NFC", value)


def _width(text: str, size: float) -> float:
    return pdfmetrics.stringWidth(text, _font(), size)


def _fit_one(text: str, box: list[float]) -> float | None:
    """The largest size from LARGEST down to SMALLEST at which `text` fits the box, else None."""
    room = box[2] - box[0] - 2 * PAD
    size = LARGEST
    while size >= SMALLEST:
        if _width(text, size) <= room:
            return size
        size -= 0.5
    return None


def _wrap(text: str, boxes: list[list[float]]) -> tuple[list[str], float] | None:
    """Split `text` over the boxes (one line each) at the largest size that fits, else None."""
    size = LARGEST
    while size >= SMALLEST:
        lines, words = [], text.split()
        for box in boxes:
            room = box[2] - box[0] - 2 * PAD
            line = ""
            while words and _width((line + " " + words[0]).strip(), size) <= room:
                line = (line + " " + words.pop(0)).strip()
            lines.append(line)
        if not words:                 # a word too long for a whole line stays in `words`, so this fails
            return lines, size
        size -= 0.5
    return None


def _draw(page_canvas, page_height: float, box: list[float], text: str, size: float) -> None:
    x0, top, _, bottom = box
    baseline = page_height - bottom + ((bottom - top) - size * 0.72) / 2
    page_canvas.setFont(_font(), size)
    page_canvas.drawString(x0 + PAD, baseline, text)


def _source_pdf(form: dict) -> bytes | None:
    """The saved snapshot of the paper form, if it is the one the boxes were measured on."""
    spec = form.get("pdf_form")
    if not spec:
        return None
    data = (config.OFFICIAL_PAGES / "raw" / f"{spec['source']}.pdf").read_bytes()
    return data if hashlib.sha256(data).hexdigest() == spec["sha256"] else None


def fill_form(user_id: str, filing_id: str) -> dict:
    """{"status": "ready", "pdf": bytes, ...}, or a status saying why the PDF cannot be made."""
    status = filing.get_filing_form(user_id, filing_id)
    if status["status"] != "found":
        return status
    if status["storage"] != "ready":
        return {"status": "storage_not_set_up",
                "message": f"Answers cannot be read: {filing.KEY_SETTING} is not set in .env."}
    form = filing.load_form(filing_id)
    original = _source_pdf(form)
    if original is None:
        return {"status": "form_changed",
                "message": "The saved official form is not the one the boxes were measured on. "
                           "Measure the boxes again before filling it."}

    by_id = {f["id"]: f for s in status["sections"] for f in s["fields"]}
    placements, too_long = {}, []                  # page -> [(box, text, size)]
    for field_id, field in form["fields"].items():
        entry = by_id[field_id]
        if "pdf" not in field or entry["status"] != "approved":
            continue
        text = _printable(field, entry["value"])
        boxes = field["pdf"]["boxes"]
        page = field["pdf"]["page"]
        if len(boxes) == 1:
            size = _fit_one(text, boxes[0])
            if size is None:
                too_long.append(field["label"])
                continue
            placements.setdefault(page, []).append((boxes[0], text, size))
        else:
            wrapped = _wrap(text, boxes)
            if wrapped is None:
                too_long.append(field["label"])
                continue
            lines, size = wrapped
            placements.setdefault(page, []).extend((box, line, size) for box, line in zip(boxes, lines) if line)
    if too_long:
        return {"status": "does_not_fit", "fields": too_long,
                "message": "These answers are too long for their box on the form. Shorten them in the chat."}

    writer = PdfWriter(clone_from=io.BytesIO(original))
    approved_line = status["approved_required"]
    for number, page in enumerate(writer.pages, start=1):
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        overlay = io.BytesIO()
        sheet = canvas.Canvas(overlay, pagesize=(width, height))
        sheet.setFillColorRGB(*INK)
        for box, text, size in placements.get(number, []):
            _draw(sheet, height, box, text, size)
        sheet.setFont(_font(), 6.5)
        sheet.setFillColorRGB(0.35, 0.35, 0.35)
        sheet.drawString(43.7, 22, FOOTER)
        if number == 1 and not status["fully_approved"]:
            sheet.setFillColorRGB(*DRAFT_RED)
            sheet.setFont(_font(), 9)
            sheet.drawString(43.7, height - 40, f"DRAFT: {approved_line} required answers approved. "
                                                "Answers not yet approved on the Filing page are left blank.")
        sheet.save()
        page.merge_page(PdfReader(overlay).pages[0])
    writer.add_metadata({"/Title": f"{form['title']}: prepared with Navigator"})
    out = io.BytesIO()
    writer.write(out)
    return {"status": "ready", "pdf": out.getvalue(), "draft": not status["fully_approved"],
            "approved_required": approved_line,
            "filename": f"{filing_id}{'_draft' if not status['fully_approved'] else ''}.pdf"}
