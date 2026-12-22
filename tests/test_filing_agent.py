"""Navigator v2's filing tools on a real Strands agent with a scripted model (no Claude call).

The scripted model plays a model that tries to break the rules: saving without a yes, slipping the
NIN into the answers, approving fields itself. The tools, interrupts and storage run for real.
"""

import json

import pytest
from cryptography.fernet import Fernet
from fakes.scripted_model import ScriptedModel

from src.agent.agent import Agent
from src.agent.tools import ALL_TOOLS, CHANGES_DATA
from src.logic import filing

USER = "demo-amaka"


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setattr(filing, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv(filing.KEY_SETTING, Fernet.generate_key().decode())


def statuses(result):
    return [(t["tool"], t["status"]) for t in result["tools"]]


def status_of(field_id):
    form = filing.get_filing_form(USER, "cac_business_name")
    return next(f["status"] for s in form["sections"] for f in s["fields"] if f["id"] == field_id)


def test_filing_tools_are_offered_and_cannot_approve_or_choose_the_user():
    names = {t.tool_name for t in ALL_TOOLS}
    assert {"get_filing_form", "save_filing_answers", "forget_filing", "get_submission_steps"} <= names
    assert {"save_filing_answers", "forget_filing"} <= CHANGES_DATA
    schemas = json.dumps([t.tool_spec for t in ALL_TOOLS if "filing" in t.tool_name])
    assert '"user_id"' not in schemas and '"approved"' not in schemas and '"confirmed"' not in schemas


def test_answers_wait_for_a_yes_and_the_question_lists_them():
    model = ScriptedModel([("save_filing_answers", {"answers": {"surname": "Okafor", "first_name": "Amaka"}})])
    agent = Agent(USER, model=model)
    first = agent.send("My name is Amaka Okafor")
    assert statuses(first) == [("save_filing_answers", "needs_confirmation")]
    assert "  - Surname: Okafor" in first["reply"] and "  - First name: Amaka" in first["reply"]
    assert status_of("surname") == "missing"

    model.add("Saved.")
    second = agent.send("Yes")
    assert statuses(second) == [("save_filing_answers", "saved")]
    assert status_of("surname") == "saved"                       # saved, but not approved: only the user approves


def test_a_nin_slipped_into_the_answers_is_refused_and_never_stored(isolated_storage):
    model = ScriptedModel([("save_filing_answers", {"answers": {"nin": "12345678901", "surname": "Okafor"}})])
    agent = Agent(USER, model=model)
    first = agent.send("My NIN is 12345678901 and my surname is Okafor")
    assert "12345678901" not in first["reply"]                    # the question never repeats it
    model.add("Saved your surname. Your NIN was not kept.")
    agent.send("Yes")
    assert status_of("nin") == "enter_on_portal"
    with open(isolated_storage / "test.db", "rb") as db:
        assert b"12345678901" not in db.read()
    assert "12345678901" not in (isolated_storage / "tool_calls.jsonl").read_text(encoding="utf-8")


def test_forget_asks_first():
    filing.save_answers(USER, "cac_business_name", {"surname": "Okafor"}, confirmed=True)
    model = ScriptedModel([("forget_filing", {})])
    agent = Agent(USER, model=model)
    first = agent.send("Delete my form answers")
    assert statuses(first) == [("forget_filing", "needs_confirmation")] and status_of("surname") == "saved"
    model.add("Deleted.")
    assert statuses(agent.send("Yes")) == [("forget_filing", "deleted")]
    assert status_of("surname") == "missing"
