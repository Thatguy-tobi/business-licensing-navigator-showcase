"""Preparing a filing: the official form's fields, the user's answers, and their approval.

Navigator v2 (ADR 0025). Each filing is defined in knowledge/forms/<filing>.yaml, where every field
cites the page of the official form it comes from. This module:

- validates answers against the field's kind (date, email, phone, state, choice, text);
- refuses fields marked `store: false` (the NIN and the identity number): the user types those into
  the portal themselves, so the Navigator never holds them;
- stores answers encrypted with NAVIGATOR_PROFILE_KEY from .env, and saves nothing without that key;
- previews a change unless `confirmed` is true, like src/logic/checklists.py, so the agent's tool
  can ask the user first;
- keeps an approval per field that only the review page sets (`set_approval`); saving a new value
  clears its approval;
- forgets every answer of a filing on request.

The database is the app database (local_data/app/navigator.db, or NAVIGATOR_DB).
"""

import os
import re
from datetime import date
from functools import lru_cache

import yaml
from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv

from .. import config
from .checklists import _db, _needs_confirmation, _now

KEY_SETTING = "NAVIGATOR_PROFILE_KEY"

SCHEMA = """
CREATE TABLE IF NOT EXISTS filing_answers (
    user_id TEXT NOT NULL, filing TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0, updated TEXT NOT NULL,
    PRIMARY KEY (user_id, filing, field));
"""

NIGERIAN_STATES = (
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa", "Benue", "Borno", "Cross River",
    "Delta", "Ebonyi", "Edo", "Ekiti", "Enugu", "Gombe", "Imo", "Jigawa", "Kaduna", "Kano", "Katsina",
    "Kebbi", "Kogi", "Kwara", "Lagos", "Nasarawa", "Niger", "Ogun", "Ondo", "Osun", "Oyo", "Plateau",
    "Rivers", "Sokoto", "Taraba", "Yobe", "Zamfara", "FCT")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PHONE = re.compile(r"^\+?\d{7,15}$")
MAX_LENGTH = 300


# --- The form definition ---------------------------------------------------------------------

@lru_cache
def load_form(filing: str) -> dict:
    """The form definition for `filing`, with a flat field index under "fields"."""
    path = config.FORMS / f"{filing}.yaml"
    if not re.fullmatch(r"[a-z0-9_]+", filing) or not path.exists():
        raise KeyError(filing)
    form = yaml.safe_load(path.read_text(encoding="utf-8"))
    form["fields"] = {field["id"]: {**field, "section": section["id"]}
                      for section in form["sections"] for field in section["fields"]}
    return form


def available_filings() -> list[str]:
    return sorted(path.stem for path in config.FORMS.glob("*.yaml"))


def _stored(field: dict) -> bool:
    return field.get("store", True)


NOT_KEPT = "[not kept]"


def redact(filing: str, answers: dict) -> dict:
    """`answers` with the value of every never-stored field replaced by NOT_KEPT, for logs."""
    try:
        fields = load_form(filing)["fields"]
    except KeyError:
        return answers
    return {k: NOT_KEPT if k in fields and not _stored(fields[k]) else v for k, v in answers.items()}


# --- Checking one answer ---------------------------------------------------------------------

def check_value(field: dict, value: str) -> tuple[str | None, str | None]:
    """(clean value, None) if `value` suits the field, else (None, the reason in plain words)."""
    value = " ".join(str(value).split())
    if not value:
        return None, "it is empty"
    if len(value) > MAX_LENGTH:
        return None, f"it is longer than {MAX_LENGTH} characters"
    kind = field["kind"]
    if kind == "date":
        try:
            day = date.fromisoformat(value)
        except ValueError:
            return None, "use the format YYYY-MM-DD, e.g. 2026-12-01"
        if field["id"] == "date_of_birth" and day >= date.today():
            return None, "a date of birth must be in the past"
        return day.isoformat(), None
    if kind == "email":
        return (value, None) if EMAIL.match(value) else (None, "it does not look like an email address")
    if kind == "phone":
        digits = re.sub(r"[\s()-]", "", value)
        return (digits, None) if PHONE.match(digits) else (None, "it does not look like a phone number")
    if kind == "state":
        name = re.sub(r"\s+state$", "", value, flags=re.IGNORECASE).strip()
        aliases = {"abuja": "FCT", "federal capital territory": "FCT"}
        match = aliases.get(name.lower()) or next((s for s in NIGERIAN_STATES if s.lower() == name.lower()), None)
        return (match, None) if match else (None, "it is not one of Nigeria's 36 states or the FCT")
    if kind == "choice":
        match = next((c for c in field["choices"] if c.lower() == value.lower()), None)
        return (match, None) if match else (None, f"choose one of: {', '.join(field['choices'])}")
    return value, None


# --- Encrypted storage -----------------------------------------------------------------------

def _cipher() -> Fernet | None:
    load_dotenv(config.ENV_FILE)
    key = os.environ.get(KEY_SETTING, "").strip()
    if not key:
        return None
    try:
        return Fernet(key.encode())
    except ValueError:
        return None


def _db_with_table():
    connection = _db()
    connection.executescript(SCHEMA)
    return connection


def _saved(user_id: str, filing: str, cipher: Fernet) -> dict:
    """{field: {"value", "approved", "updated"}} for one user's filing."""
    with _db_with_table() as db:
        rows = db.execute("SELECT field, value, approved, updated FROM filing_answers "
                          "WHERE user_id = ? AND filing = ?", (user_id, filing)).fetchall()
    saved = {}
    for row in rows:
        try:
            value = cipher.decrypt(row["value"].encode()).decode()
        except InvalidToken:
            value = None                                # saved under another key: treat as missing
        if value is not None:
            saved[row["field"]] = {"value": value, "approved": bool(row["approved"]), "updated": row["updated"]}
    return saved


def _no_key() -> dict:
    return {"status": "storage_not_set_up",
            "message": f"Answers cannot be saved: {KEY_SETTING} is not set in .env. Nothing was stored."}


def _unknown(filing: str) -> dict:
    return {"status": "unknown_filing", "message": f"There is no form for '{filing}'.",
            "filings": available_filings()}


# --- Reading the form with the user's progress -----------------------------------------------

def get_filing_form(user_id: str, filing: str) -> dict:
    """Every field with its status (missing, saved, approved, enter_on_portal) and saved value."""
    try:
        form = load_form(filing)
    except KeyError:
        return _unknown(filing)
    cipher = _cipher()
    saved = _saved(user_id, filing, cipher) if cipher else {}
    sections, missing = [], []
    for section in form["sections"]:
        fields = []
        for field in section["fields"]:
            entry = {"id": field["id"], "label": field["label"], "kind": field["kind"],
                     "required": field["required"], "source": field["source"]}
            for extra in ("choices", "note"):
                if extra in field:
                    entry[extra] = field[extra]
            if not _stored(field):
                entry["status"] = "enter_on_portal"
            elif field["id"] in saved:
                entry.update(value=saved[field["id"]]["value"],
                             status="approved" if saved[field["id"]]["approved"] else "saved")
            else:
                entry["status"] = "missing"
                if field["required"]:
                    missing.append(field["id"])
            fields.append(entry)
        sections.append({"id": section["id"], "title": section["title"], "fields": fields})
    stored_required = [f for f in form["fields"].values() if _stored(f) and f["required"]]
    approved = [f["id"] for f in stored_required if saved.get(f["id"], {}).get("approved")]
    return {"status": "found", "filing": filing, "title": form["title"],
            "storage": "ready" if cipher else "not_set_up",
            "sections": sections, "missing_required": missing,
            "ready_for_review": not missing,
            "approved_required": f"{len(approved)} of {len(stored_required)}",
            "fully_approved": len(approved) == len(stored_required),
            "never_stored": [f["label"] for f in form["fields"].values() if not _stored(f)],
            "uploads": form.get("uploads", [])}


# --- Saving answers (preview first) ----------------------------------------------------------

def save_answers(user_id: str, filing: str, answers: dict, confirmed: bool = False) -> dict:
    """Check every answer; refuse unknown and never-stored fields; save the valid ones after a yes.

    Saving a new value clears that field's approval, so the user approves what is actually stored.
    """
    try:
        form = load_form(filing)
    except KeyError:
        return _unknown(filing)
    if not answers:
        return {"status": "nothing_to_save", "message": "No answers were given."}
    valid, problems, refused = {}, {}, []
    for field_id, value in answers.items():
        field = form["fields"].get(field_id)
        if field is None:
            problems[field_id] = "this form has no such field"
        elif not _stored(field):
            refused.append(field["label"])
        else:
            clean, reason = check_value(field, value)
            if reason:
                problems[field["label"]] = reason
            else:
                valid[field_id] = clean
    result = {}
    if refused:
        result["never_stored"] = {
            "fields": refused,
            "message": "These are never stored. Do not ask for them again: the user types them into the "
                       "portal themselves. Tell the user their number was not kept."}
    if problems:
        result["problems"] = problems
    if not valid:
        return {"status": "nothing_saved", **result}
    cipher = _cipher()
    if cipher is None:
        return {**_no_key(), **result}
    labels = {form["fields"][f]["label"]: v for f, v in valid.items()}
    if not confirmed:
        return {**_needs_confirmation(f"save {len(valid)} answer(s) for the {form['title']} form"),
                "answers": labels, **result}
    saved = _saved(user_id, filing, cipher)
    with _db_with_table() as db:
        for field_id, value in valid.items():
            if saved.get(field_id, {}).get("value") == value:
                continue                                # unchanged: keep its approval
            db.execute("""INSERT INTO filing_answers VALUES (?, ?, ?, ?, 0, ?)
                          ON CONFLICT(user_id, filing, field) DO UPDATE SET value = excluded.value,
                          approved = 0, updated = excluded.updated""",
                       (user_id, filing, field_id, cipher.encrypt(value.encode()).decode(), _now()))
    after = get_filing_form(user_id, filing)
    return {"status": "saved", "saved": labels, **result,
            "missing_required": after["missing_required"], "ready_for_review": after["ready_for_review"]}


# --- Approval (review page only) and forgetting ----------------------------------------------

def set_approval(user_id: str, filing: str, field_id: str, approved: bool) -> dict:
    """Mark one saved answer approved or not. Called by the review page, never by the agent."""
    try:
        form = load_form(filing)
    except KeyError:
        return _unknown(filing)
    if field_id not in form["fields"] or not _stored(form["fields"][field_id]):
        return {"status": "unknown_field", "message": f"'{field_id}' is not a stored field of this form."}
    with _db_with_table() as db:
        cursor = db.execute("UPDATE filing_answers SET approved = ? WHERE user_id = ? AND filing = ? AND field = ?",
                            (int(approved), user_id, filing, field_id))
    if cursor.rowcount == 0:
        return {"status": "not_saved", "message": "There is no saved answer to approve yet."}
    return {"status": "approved" if approved else "unapproved", "field": field_id}


def forget(user_id: str, filing: str, confirmed: bool = False) -> dict:
    """Delete every saved answer of this filing for this user."""
    try:
        form = load_form(filing)
    except KeyError:
        return _unknown(filing)
    with _db_with_table() as db:
        count = db.execute("SELECT COUNT(*) FROM filing_answers WHERE user_id = ? AND filing = ?",
                           (user_id, filing)).fetchone()[0]
    if count == 0:
        return {"status": "nothing_saved", "message": "There are no saved answers to delete."}
    if not confirmed:
        return _needs_confirmation(f"permanently delete all {count} saved answer(s) for the {form['title']} form")
    with _db_with_table() as db:
        db.execute("DELETE FROM filing_answers WHERE user_id = ? AND filing = ?", (user_id, filing))
    return {"status": "deleted", "deleted": count}


# --- The portal walkthrough ------------------------------------------------------------------

def submission_steps(user_id: str, filing: str) -> dict:
    """The portal's steps in order, each with the saved answers to type at that step."""
    try:
        form = load_form(filing)
    except KeyError:
        return _unknown(filing)
    status = get_filing_form(user_id, filing)
    by_id = {f["id"]: f for s in status["sections"] for f in s["fields"]}
    steps = []
    for step in form["portal_steps"]:
        to_type = [{"label": f["label"], "value": f.get("value"), "status": f["status"]}
                   for f_id, f in by_id.items() if form["fields"][f_id]["portal_step"] == step["id"]]
        steps.append({"title": step["title"], "source": step["source"], "steps": step["steps"],
                      **({"to_type": to_type} if to_type else {})})
    return {"status": "found", "filing": filing, "title": form["title"],
            "ready": status["fully_approved"],
            "message": ("Every answer is approved." if status["fully_approved"] else
                        "Some answers are missing or not yet approved on the review page."),
            "portal_steps": steps, "uploads": form.get("uploads", []),
            "who_submits": "The user logs in, pays and submits. The Navigator never does."}
