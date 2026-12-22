"""Navigator v2: preparing the CAC business name filing (src/logic/filing.py, ADR 0025)."""

import re
import sqlite3

import pytest
from cryptography.fernet import Fernet

from src import config
from src.logic import filing

USER, FORM = "demo-amaka", "cac_business_name"

COMPLETE = {
    "name_option_1": "Amaka Zobo Drinks", "commencement_date": "2026-12-01",
    "nature_of_business": "Making and selling bottled zobo drinks",
    "business_address": "12 Ring Road", "business_city": "Ibadan", "business_lga": "Ibadan North",
    "business_state": "Oyo", "business_email": "hello@amakazobo.ng",
    "surname": "Okafor", "first_name": "Amaka", "nationality": "Nigerian", "gender": "Female",
    "date_of_birth": "1998-05-14", "phone": "0803 123 4567", "email": "amaka@example.com",
    "occupation": "Trader", "identity_type": "national identity card",
    "proprietor_address": "4 Bodija Road", "proprietor_city": "Ibadan", "proprietor_lga": "Ibadan North",
    "proprietor_state": "Oyo State",
}


@pytest.fixture(autouse=True)
def key(monkeypatch):
    """A fresh key for every test, and never the developer's .env."""
    monkeypatch.setattr(filing, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv(filing.KEY_SETTING, Fernet.generate_key().decode())


def save(answers, confirmed=True):
    return filing.save_answers(USER, FORM, answers, confirmed=confirmed)


# --- The form definition cites its sources ---------------------------------------------------

def test_every_field_cites_the_official_form_or_portal_guide():
    form = filing.load_form(FORM)
    for field in form["fields"].values():
        assert re.fullmatch(r"(\[S2[12] p\.\d+(-\d+)?\]\s*)+", field["source"]), field["id"]
    for step in form["portal_steps"]:
        assert step["source"].startswith("[S22"), step["id"]


def test_every_field_is_typed_at_a_portal_step():
    form = filing.load_form(FORM)
    steps = {step["id"] for step in form["portal_steps"]}
    for field in form["fields"].values():
        if field["section"] == "branch":            # the portal guide does not mention a branch address
            assert field["portal_step"] is None
        else:
            assert field["portal_step"] in steps, field["id"]


def test_every_label_is_in_the_official_form_snapshot():
    """Field labels from S21 must appear in the saved text of the form (S22 labels in the guide)."""
    s21 = " ".join((config.OFFICIAL_PAGES / "S21.txt").read_text(encoding="utf-8").lower().split())
    reworded = {"proprietor_address"}          # the form's label is just "Address", in the proprietor's part
    for field in filing.load_form(FORM)["fields"].values():
        if field["section"] == "branch":           # its heading is an image on the form, not in S21.txt
            continue
        if field["source"].startswith("[S21") and field["id"] not in reworded:
            phrase = field["label"].split(",")[0].split(" (")[0].lower()
            assert phrase in s21, field["id"]


# --- Checking answers ------------------------------------------------------------------------

@pytest.mark.parametrize("kind_field, value, ok", [
    ("commencement_date", "2026-12-01", True), ("commencement_date", "1/12/2026", False),
    ("date_of_birth", "2999-01-01", False), ("business_email", "no-at-sign", False),
    ("phone", "+234 803 123 4567", True), ("phone", "call me", False),
    ("business_state", "lagos state", True), ("business_state", "Abuja", True), ("business_state", "Texas", False),
    ("identity_type", "voter's card", True), ("identity_type", "student ID", False),
    ("surname", "   ", False), ("surname", "x" * 400, False),
])
def test_values_are_checked_by_kind(kind_field, value, ok):
    field = filing.load_form(FORM)["fields"][kind_field]
    _, reason = filing.check_value(field, value)
    assert (reason is None) is ok


def test_values_are_cleaned_to_the_forms_spelling():
    result = save({"business_state": "oyo state", "identity_type": "voter's card", "phone": "0803 123 4567"})
    assert result["saved"] == {"State": "Oyo", "Identity type": "Voter's Card", "Phone number": "08031234567"}


# --- Confirmation, refusal and storage -------------------------------------------------------

def test_nothing_is_saved_before_a_yes():
    preview = save({"surname": "Okafor"}, confirmed=False)
    assert preview["status"] == "needs_confirmation" and preview["answers"] == {"Surname": "Okafor"}
    assert filing.get_filing_form(USER, FORM)["sections"][1]["fields"][0]["status"] == "missing"


def test_the_nin_and_identity_number_are_never_stored():
    result = save({"nin": "12345678901", "identity_number": "A1234567", "surname": "Okafor"})
    assert result["status"] == "saved" and set(result["saved"]) == {"Surname"}
    assert set(result["never_stored"]["fields"]) == {"NIN", "Identity number"}
    form = filing.get_filing_form(USER, FORM)
    statuses = {f["id"]: f["status"] for s in form["sections"] for f in s["fields"]}
    assert statuses["nin"] == statuses["identity_number"] == "enter_on_portal"


def test_only_a_nin_saves_nothing():
    assert save({"nin": "12345678901"})["status"] == "nothing_saved"


def test_answers_are_encrypted_in_the_database(tmp_path):
    save({"surname": "Okafor", "phone": "08031234567"})
    with sqlite3.connect(tmp_path / "test.db") as db:
        stored = " ".join(row[0] for row in db.execute("SELECT value FROM filing_answers"))
    assert "Okafor" not in stored and "08031234567" not in stored


def test_without_a_key_nothing_is_saved(monkeypatch):
    monkeypatch.delenv(filing.KEY_SETTING)
    assert save({"surname": "Okafor"})["status"] == "storage_not_set_up"
    assert filing.get_filing_form(USER, FORM)["storage"] == "not_set_up"


def test_unknown_fields_and_bad_values_are_reported_not_saved():
    result = save({"favourite_colour": "blue", "business_email": "nope", "surname": "Okafor"})
    assert result["problems"] == {"favourite_colour": "this form has no such field",
                                  "Business email address": "it does not look like an email address"}
    assert list(result["saved"]) == ["Surname"]


def test_users_do_not_see_each_others_answers():
    save({"surname": "Okafor"})
    other = filing.get_filing_form("demo-tunde", FORM)
    assert all("value" not in f for s in other["sections"] for f in s["fields"])


# --- Progress, approval and forgetting -------------------------------------------------------

def test_a_complete_form_is_ready_for_review_then_approved_field_by_field():
    result = save(COMPLETE)
    assert result["missing_required"] == [] and result["ready_for_review"]
    form = filing.get_filing_form(USER, FORM)
    assert not form["fully_approved"]
    for field_id in COMPLETE:
        assert filing.set_approval(USER, FORM, field_id, True)["status"] == "approved"
    assert filing.get_filing_form(USER, FORM)["fully_approved"]


def test_changing_a_value_clears_its_approval_but_resaving_the_same_keeps_it():
    save({"surname": "Okafor"})
    filing.set_approval(USER, FORM, "surname", True)
    save({"surname": "Okafor"})
    assert _status("surname") == "approved"
    save({"surname": "Okafor-Bello"})
    assert _status("surname") == "saved"


def test_the_nin_cannot_be_approved_and_unsaved_fields_cannot_be_approved():
    assert filing.set_approval(USER, FORM, "nin", True)["status"] == "unknown_field"
    assert filing.set_approval(USER, FORM, "surname", True)["status"] == "not_saved"


def test_forget_asks_first_then_deletes_everything():
    save(COMPLETE)
    assert filing.forget(USER, FORM)["status"] == "needs_confirmation"
    assert _status("surname") == "saved"
    assert filing.forget(USER, FORM, confirmed=True)["status"] == "deleted"
    assert _status("surname") == "missing"
    assert filing.forget(USER, FORM)["status"] == "nothing_saved"


def test_submission_steps_follow_the_portal_and_say_who_submits():
    save(COMPLETE)
    steps = filing.submission_steps(USER, FORM)
    titles = [step["title"] for step in steps["portal_steps"]]
    assert titles[0] == "Log in to the portal" and titles[-1] == "Track the application"
    business = next(s for s in steps["portal_steps"] if s["title"] == "Enter the business information")
    assert {"label": "Business email address", "value": "hello@amakazobo.ng", "status": "saved"} in business["to_type"]
    assert not steps["ready"] and "never does" in steps["who_submits"]


def test_an_unknown_filing_is_refused():
    assert filing.get_filing_form(USER, "../secrets")["status"] == "unknown_filing"


def _status(field_id):
    form = filing.get_filing_form(USER, FORM)
    return next(f["status"] for s in form["sections"] for f in s["fields"] if f["id"] == field_id)


# --- The filing page's endpoints -------------------------------------------------------------

def test_the_page_reads_approves_and_deletes_through_the_server():
    from fastapi.testclient import TestClient

    from server import server
    client = TestClient(server.app)
    save({"surname": "Okafor"})
    page = client.get("/api/filing", params={"userId": USER}).json()
    assert page["status"] == "found" and page["submission"]["portal_steps"][0]["title"] == "Log in to the portal"
    assert client.post("/api/filing/approve", json={"userId": USER, "field": "surname", "approved": True}).json() \
        == {"status": "approved", "field": "surname"}
    assert client.post("/api/filing/approve", json={"userId": USER, "field": "nin", "approved": True}).status_code == 400
    assert client.get("/api/filing", params={"userId": USER, "filing": "nope"}).status_code == 404
    assert client.get("/api/filing", params={"userId": "bad/id"}).status_code == 400
    assert client.delete("/api/filing", params={"userId": USER}).json() == {"status": "deleted", "deleted": 1}
