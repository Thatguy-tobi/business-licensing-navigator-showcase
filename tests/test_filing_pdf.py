"""The filled official form (src/logic/filing_pdf.py, ADR 0025): right boxes, approved answers only.

Every box in knowledge/forms/cac_business_name.yaml is checked against the table cells pdfplumber
finds on the saved form (S21), with the label printed to its left; then the filled PDF is read back.
"""

import io

import pdfplumber
import pytest
from cryptography.fernet import Fernet

from src import config
from src.logic import filing, filing_pdf

USER, FORM = "demo-ola", "cac_business_name"
S21 = config.OFFICIAL_PAGES / "raw" / "S21.pdf"


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setattr(filing, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv(filing.KEY_SETTING, Fernet.generate_key().decode())


def save_and_approve(answers, approve=None):
    filing.save_answers(USER, FORM, answers, confirmed=True)
    for field_id in (answers if approve is None else approve):
        filing.set_approval(USER, FORM, field_id, True)


def text_of(pdf_bytes) -> list[str]:
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        return [page.extract_text() or "" for page in pdf.pages]


# --- The boxes are the form's own cells ------------------------------------------------------

def test_every_box_is_a_cell_of_the_official_form_beside_its_label():
    fields = [f for f in filing.load_form(FORM)["fields"].values() if "pdf" in f]
    with pdfplumber.open(S21) as pdf:
        cells = {n: [c for t in page.find_tables() for c in t.cells] for n, page in enumerate(pdf.pages, start=1)}
        for field in fields:
            page_number = field["pdf"]["page"]
            for box in field["pdf"]["boxes"]:
                assert any(all(abs(a - b) < 0.2 for a, b in zip(box, cell)) for cell in cells[page_number]), \
                    (field["id"], box)
                assert pdf.pages[page_number - 1].crop(box).extract_text().strip() == "", field["id"]  # an empty box
            boxes = field["pdf"]["boxes"]
            left = (40, boxes[0][1], boxes[0][0], boxes[-1][3])
            label = " ".join(pdf.pages[page_number - 1].crop(left).extract_text().split())
            assert field["pdf"]["label"] in label, (field["id"], label)


def test_never_stored_fields_have_no_box_and_every_other_form_field_has_one():
    for field in filing.load_form(FORM)["fields"].values():
        if not field.get("store", True):
            assert "pdf" not in field, field["id"]
        elif field["source"].startswith("[S21"):
            assert "pdf" in field, field["id"]


def test_a_changed_form_is_refused(monkeypatch):
    form = filing.load_form(FORM)
    monkeypatch.setitem(form, "pdf_form", {**form["pdf_form"], "sha256": "0" * 64})
    save_and_approve({"surname": "Okafor"})
    assert filing_pdf.fill_form(USER, FORM)["status"] == "form_changed"


# --- What is written -------------------------------------------------------------------------

def test_only_approved_answers_are_written_and_a_draft_says_so():
    save_and_approve({"surname": "Okafor", "first_name": "Amaka", "commencement_date": "2026-12-01"},
                     approve=["surname", "commencement_date"])
    result = filing_pdf.fill_form(USER, FORM)
    assert result["status"] == "ready" and result["draft"] and result["filename"].endswith("_draft.pdf")
    page1, page2 = text_of(result["pdf"])
    assert "Okafor" in page2 and "Amaka" not in page2                     # first name is saved, not approved
    assert "1 December 2026" in page1                                       # dates are written out in full
    assert "DRAFT: 2 of 21 required answers approved" in page1


def test_a_fully_approved_form_has_no_draft_line():
    from tests.test_filing import COMPLETE
    save_and_approve(COMPLETE)
    result = filing_pdf.fill_form(USER, FORM)
    assert result["status"] == "ready" and not result["draft"]
    page1, page2 = text_of(result["pdf"])
    assert "DRAFT" not in page1 and "Amaka Zobo Drinks" in page1 and "Ibadan North" in page2


def test_yoruba_and_igbo_letters_are_written_as_given():
    save_and_approve({"surname": "Adébáyọ̀", "first_name": "Ọlọ́lá", "other_names": "Ṣadé Chíọmà"})
    page2 = text_of(filing_pdf.fill_form(USER, FORM)["pdf"])[1]
    for letter in ("ọ", "Ọ", "Ṣ", "é", "á"):
        assert letter in page2, letter


def test_the_nature_of_business_wraps_over_its_four_lines():
    long = ("Making, bottling and selling zobo drinks and other natural fruit drinks to shops, offices "
            "and events in Ibadan and the towns around it")
    save_and_approve({"nature_of_business": long})
    boxes = filing.load_form(FORM)["fields"]["nature_of_business"]["pdf"]["boxes"]
    with pdfplumber.open(io.BytesIO(filing_pdf.fill_form(USER, FORM)["pdf"])) as pdf:
        lines = [pdf.pages[0].crop(box).extract_text() for box in boxes]
    assert sum(bool(line) for line in lines) >= 2                   # it took more than one line
    assert " ".join(" ".join(lines).split()) == long                # every word, in order, nothing cut


def test_a_value_too_long_for_its_box_is_reported_not_cut():
    save_and_approve({"phone": "+2348031234567", "occupation": "Wholesale and retail trader " * 4})
    result = filing_pdf.fill_form(USER, FORM)
    assert result["status"] == "does_not_fit" and result["fields"] == ["Occupation"]


def test_without_a_key_nothing_is_read(monkeypatch):
    monkeypatch.delenv(filing.KEY_SETTING)
    assert filing_pdf.fill_form(USER, FORM)["status"] == "storage_not_set_up"


def test_the_server_sends_the_pdf_or_says_why_not():
    from fastapi.testclient import TestClient

    from server import server
    client = TestClient(server.app)
    save_and_approve({"surname": "Okafor"})
    response = client.get("/api/filing/pdf", params={"userId": USER})
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF") and "_draft.pdf" in response.headers["content-disposition"]
    save_and_approve({"occupation": "Wholesale and retail trader " * 4})
    refused = client.get("/api/filing/pdf", params={"userId": USER})
    assert refused.status_code == 409 and "Occupation" in refused.json()["detail"]
