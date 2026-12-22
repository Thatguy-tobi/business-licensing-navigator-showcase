"""Checklists, progress, reminders and handoff tickets, on mock storage (SQLite).

The functions that change data (save_checklist, update_progress, set_reminder) only preview
the change unless `confirmed` is true; the preview's "action" says in plain words what would
change. The Strands tools in src/agent/tools.py call them twice: once to preview, then,
after the user has said yes through a Strands interrupt, with confirmed=True.

Users are synthetic test users (e.g. "demo-amaka"); no real personal data is stored.
The database is local_data/app/navigator.db (override with NAVIGATOR_DB).
"""

import json
import os
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from .. import config
from .graph import PROFILE_QUESTIONS, plan_steps

HANDOFF_REASONS = ("unsure", "user_upset", "user_asked", "out_of_scope")

SCHEMA = """
CREATE TABLE IF NOT EXISTS checklists (
    user_id TEXT PRIMARY KEY, business_types TEXT NOT NULL, state TEXT NOT NULL,
    profile TEXT NOT NULL, completed TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, requirement_id TEXT NOT NULL,
    remind_on TEXT NOT NULL, note TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, reason TEXT NOT NULL,
    summary TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created TEXT NOT NULL);
"""


def _db() -> sqlite3.Connection:
    path = Path(os.environ.get("NAVIGATOR_DB", config.APP_DB))
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    return connection


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(user_id: str) -> dict | None:
    with _db() as db:
        row = db.execute("SELECT * FROM checklists WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return None
    return {"business_types": json.loads(row["business_types"]), "state": row["state"],
            "profile": json.loads(row["profile"]), "completed": json.loads(row["completed"])}


def _needs_confirmation(action: str) -> dict:
    return {"status": "needs_confirmation", "action": action, "message": f"Nothing was changed yet: {action}."}


def save_checklist(user_id: str, business_types: list[str], state: str, profile: dict,
                   confirmed: bool = False) -> dict:
    """Save (or update) the user's checklist. Steps already marked done are kept."""
    plan = plan_steps(business_types, state, profile)
    if not plan.get("covered"):
        return plan
    if not confirmed:
        return {**_needs_confirmation(f"save a checklist of {len(plan['steps'])} steps for "
                                      f"{', '.join(plan['business_types'])} in {plan['state']}"),
                "preview": plan}
    existing = _load(user_id)
    completed = existing["completed"] if existing else []
    clean_profile = {k: v for k, v in profile.items() if k in PROFILE_QUESTIONS}
    with _db() as db:
        db.execute("""INSERT INTO checklists VALUES (?, ?, ?, ?, ?, ?, ?)
                      ON CONFLICT(user_id) DO UPDATE SET business_types = excluded.business_types,
                      state = excluded.state, profile = excluded.profile, updated = excluded.updated""",
                   (user_id, json.dumps(business_types), state, json.dumps(clean_profile),
                    json.dumps(completed), _now(), _now()))
    return {"status": "saved", "checklist": plan_steps(business_types, state, clean_profile, completed)}


def get_checklist(user_id: str) -> dict:
    """The user's saved checklist, re-planned with their progress. Read-only."""
    saved = _load(user_id)
    if saved is None:
        return {"status": "not_found", "message": "This user has no saved checklist yet."}
    return {"status": "found", "profile": saved["profile"],
            "checklist": plan_steps(saved["business_types"], saved["state"], saved["profile"], saved["completed"])}


def list_reminders(user_id: str) -> list[dict]:
    """The user's mock reminders, soonest first (demo app: the path page shows them). Read-only."""
    with _db() as db:
        rows = db.execute("SELECT id, requirement_id, remind_on, note FROM reminders WHERE user_id = ? "
                          "ORDER BY remind_on, id", (user_id,)).fetchall()
    return [dict(row) for row in rows]


def update_progress(user_id: str, requirement_id: str, done: bool = True, confirmed: bool = False) -> dict:
    """Mark a step done (or not done) and re-plan what is left."""
    saved = _load(user_id)
    if saved is None:
        return {"status": "not_found", "message": "Save a checklist for this user first."}
    before = plan_steps(saved["business_types"], saved["state"], saved["profile"], saved["completed"])
    in_plan = {rid: s["name"] for s in before["steps"] for rid in s["requirement_ids"]}
    if requirement_id not in in_plan:
        return {"status": "not_in_checklist",
                "message": f"'{requirement_id}' is not a step in this user's checklist.",
                "steps": in_plan}
    if not confirmed:
        return _needs_confirmation(f"mark '{in_plan[requirement_id]}' as {'done' if done else 'not done'}")

    completed = set(saved["completed"])
    completed.add(requirement_id) if done else completed.discard(requirement_id)
    with _db() as db:
        db.execute("UPDATE checklists SET completed = ?, updated = ? WHERE user_id = ?",
                   (json.dumps(sorted(completed)), _now(), user_id))
    after = plan_steps(saved["business_types"], saved["state"], saved["profile"], sorted(completed))
    was_ready = set(before["next_steps"])
    return {"status": "updated",
            "newly_ready": [name for name in after["next_steps"] if name not in was_ready],
            "checklist": after}


def set_reminder(user_id: str, requirement_id: str, remind_on: str, note: str = "",
                 confirmed: bool = False) -> dict:
    """Create a mock reminder for a step on a date (YYYY-MM-DD). Nothing is actually sent."""
    try:
        when = date.fromisoformat(remind_on)
    except ValueError:
        return {"status": "invalid_date", "message": "Use the format YYYY-MM-DD, e.g. 2026-11-15."}
    if when < date.today():
        return {"status": "invalid_date", "message": f"{remind_on} is in the past."}
    saved = _load(user_id)
    steps = {} if saved is None else {
        rid: s["name"] for s in plan_steps(saved["business_types"], saved["state"], saved["profile"],
                                           saved["completed"])["steps"] for rid in s["requirement_ids"]}
    if requirement_id not in steps:
        return {"status": "not_in_checklist",
                "message": "Reminders are for steps in the user's saved checklist.", "steps": steps}
    if not confirmed:
        return _needs_confirmation(f"set a reminder for '{steps[requirement_id]}' on {remind_on}")
    with _db() as db:
        cursor = db.execute("INSERT INTO reminders (user_id, requirement_id, remind_on, note, created) "
                            "VALUES (?, ?, ?, ?, ?)", (user_id, requirement_id, remind_on, note, _now()))
    return {"status": "reminder_set", "reminder_id": cursor.lastrowid, "step": steps[requirement_id],
            "remind_on": remind_on, "message": "Mock reminder saved; no message is actually sent."}


def handoff_to_human(user_id: str, reason: str, summary: str) -> dict:
    """Open a ticket for a human adviser with a short summary of the conversation."""
    if reason not in HANDOFF_REASONS:
        return {"status": "invalid_reason", "allowed": list(HANDOFF_REASONS)}
    if len(summary.strip()) < 20:
        return {"status": "summary_too_short",
                "message": "Write a summary a human can act on: who the user is, what they need, "
                           "what was already answered and why you are handing over."}
    with _db() as db:
        cursor = db.execute("INSERT INTO tickets (user_id, reason, summary, created) VALUES (?, ?, ?, ?)",
                            (user_id, reason, summary.strip(), _now()))
    return {"status": "handed_off", "ticket_id": cursor.lastrowid,
            "message": "A human adviser will pick this up. (Mock: no one is notified.)"}
