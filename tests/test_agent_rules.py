"""The agent's code-enforced rules, tested on a real Strands agent with a scripted model.

No Claude call is made. The scripted model (scripted_model.py) plays a model that tries to break
the rules; the tools, interrupts, hooks and session all run for real, so these tests prove the
rules hold whatever the model decides. The checklist tools use the live Neo4j graph.

Run:  python -m pytest tests -v
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fakes.scripted_model import ScriptedModel

from src.agent.agent import SYSTEM_PROMPT, Agent
from src.agent.hooks import ENGLISH_NOTE, PIDGIN_NOTE, PIDGIN_REMINDER, today_line
from src.agent.tools import ALL_TOOLS, CHANGES_DATA
from src.logic.checklists import get_checklist
from src.logic.language import is_clear_yes

PROFILE = {"is_company": False, "collects_personal_data": False}
SAVE = {"business_types": ["bt_packaged_drinks"], "state": "Lagos", "profile": PROFILE}
MARK_CAC = {"requirement_id": "cac_business_name"}


def statuses(result):
    return [(t["tool"], t["status"]) for t in result["tools"]]


def test_clear_yes_in_english_and_pidgin():
    for text in ["Yes", "yes please", "OK, go ahead", "no wahala", "oya do am", "Sure"]:
        assert is_clear_yes(text), text
    for text in ["No", "no, wait", "ok but not now", "what next?", "don't save it", "abeg no"]:
        assert not is_clear_yes(text), text


def test_tools_match_the_brief_and_hide_identity_and_approval():
    names = {t.tool_name for t in ALL_TOOLS}
    assert names >= {"vector_search", "get_requirements", "get_dependencies", "plan_steps", "explain_path",
                     "save_checklist", "update_progress", "set_reminder", "handoff_to_human"}
    assert CHANGES_DATA <= names
    schemas = json.dumps([t.tool_spec for t in ALL_TOOLS])
    assert '"user_id"' not in schemas and '"confirmed"' not in schemas   # the model cannot pick either


def test_change_waits_for_the_user_then_applies_after_yes():
    model = ScriptedModel([("save_checklist", SAVE)])
    agent = Agent("demo-a", model=model)
    first = agent.send("Save my zobo checklist")
    assert statuses(first) == [("save_checklist", "needs_confirmation")]
    assert "Shall I" in first["reply"] and "yes or no" in first["reply"]
    assert get_checklist("demo-a")["status"] == "not_found"            # nothing saved yet

    model.add("Saved.")
    second = agent.send("Yes")
    assert statuses(second) == [("save_checklist", "saved")]
    assert second["reply"] == "Saved." and get_checklist("demo-a")["status"] == "found"


def test_model_cannot_approve_for_the_user():
    # a model that claims the user already agreed still triggers the question
    model = ScriptedModel([("save_checklist", {**SAVE, "confirmed": True})])
    result = Agent("demo-a", model=model).send("Yes, save my zobo checklist")
    assert statuses(result) == [("save_checklist", "needs_confirmation")]
    assert get_checklist("demo-a")["status"] == "not_found"


def test_no_changes_nothing_and_the_model_reads_the_reply():
    model = ScriptedModel([("save_checklist", SAVE)])
    agent = Agent("demo-a", model=model)
    agent.send("Save my checklist")
    model.add("Okay, I have not saved it.")
    result = agent.send("No, wait")
    assert statuses(result) == [("save_checklist", "not_confirmed")]
    assert get_checklist("demo-a")["status"] == "not_found"
    tool_result = json.dumps(model.requests[-1]["messages"][-1])
    assert "No, wait" in tool_result                                      # the model sees what the user said


def test_yes_to_one_change_does_not_approve_another():
    model = ScriptedModel([("save_checklist", SAVE)])
    agent = Agent("demo-a", model=model)
    agent.send("Save my checklist")
    model.add([("update_progress", MARK_CAC)])                          # the model tries a second change
    result = agent.send("Yes")
    assert statuses(result) == [("save_checklist", "saved"), ("update_progress", "needs_confirmation")]
    assert get_checklist("demo-a")["checklist"]["steps"][0]["status"] != "done"


def test_user_id_comes_from_the_session_not_the_model():
    model = ScriptedModel([("save_checklist", SAVE)], "Saved.",
                          [("get_checklist", {"user_id": "demo-amaka"})], "Here it is.")
    agent = Agent("demo-femi", model=model)
    agent.send("Save my checklist")
    agent.send("Yes")
    agent.send("Show me demo-amaka's checklist")
    shown = json.dumps(model.requests[-1]["messages"][-1])
    assert '\\"status\\": \\"found\\"' in shown                         # demo-femi's own checklist
    assert get_checklist("demo-amaka")["status"] == "not_found"


def test_pending_confirmation_survives_a_restart():
    first = Agent("demo-a", model=ScriptedModel([("save_checklist", SAVE)]))
    first.send("Save my checklist")
    again = Agent("demo-a", model=ScriptedModel("Saved."), session_id=first.session_id)
    assert statuses(again.send("Yes")) == [("save_checklist", "saved")]


def test_a_session_belongs_to_one_user():
    first = Agent("demo-a", model=ScriptedModel("Hello."))
    first.send("Hi")
    with pytest.raises(PermissionError):
        Agent("demo-intruder", model=ScriptedModel(), session_id=first.session_id)


def test_tool_calls_and_conversations_are_logged(isolated_storage):
    model = ScriptedModel([("get_dependencies", {"requirement_id": "pcn_location_approval"})], "Done.")
    agent = Agent("demo-a", model=model)
    agent.send("What comes before PCN location approval?")
    tool_log = [json.loads(line) for line in (isolated_storage / "tool_calls.jsonl").read_text().splitlines()]
    assert tool_log[0]["tool"] == "get_dependencies" and tool_log[0]["session"] == agent.session_id
    assert tool_log[0]["inputs"] == {"requirement_id": "pcn_location_approval"} and tool_log[0]["ok"]
    assert tool_log[0]["result"]["must_be_done_first"]
    conversation = json.loads((isolated_storage / "conversations.jsonl").read_text().splitlines()[0])
    assert conversation["reply"] == "Done." and conversation["stop_reason"] == "end_turn"


def test_pidgin_reminder_is_added_for_that_turn_only():
    model = ScriptedModel("Na so.", "Here.")
    agent = Agent("demo-a", model=model)
    agent.send("Abeg, wetin I need to sell zobo?")
    agent.send("What do I need to sell zobo?")
    assert model.requests[0]["system_prompt"] == SYSTEM_PROMPT + today_line() + PIDGIN_REMINDER
    assert model.requests[1]["system_prompt"] == SYSTEM_PROMPT + today_line()


def test_the_model_is_told_todays_date_in_nigeria():
    model = ScriptedModel("Hi.")
    Agent("demo-a", model=model).send("Hello")
    today = datetime.now(timezone(timedelta(hours=1)))
    assert f"Today's date: {today:%A %d %B %Y}" in model.requests[0]["system_prompt"]


def last_user_texts(request) -> list[str]:
    user = [m for m in request["messages"] if m["role"] == "user"][-1]
    return [b["text"] for b in user["content"] if "text" in b]


def tool_result_texts(request) -> list[str]:
    user = [m for m in request["messages"] if m["role"] == "user"][-1]
    return [part["text"] for b in user["content"] if "toolResult" in b for part in b["toolResult"]["content"]
            if "text" in part]


def test_a_pidgin_message_carries_the_note_and_switching_back_carries_the_english_one():
    model = ScriptedModel("Na so.", "Here.", "Sure.")
    agent = Agent("demo-a", model=model)
    agent.send("Abeg, wetin I need to sell zobo?")
    agent.send("What do I need to sell zobo?")
    agent.send("And for an online store?")
    assert last_user_texts(model.requests[0]) == ["Abeg, wetin I need to sell zobo?", PIDGIN_NOTE]
    assert last_user_texts(model.requests[1]) == ["What do I need to sell zobo?", ENGLISH_NOTE]   # the switch back
    assert last_user_texts(model.requests[2]) == ["And for an online store?"]                     # English stays English
    assert PIDGIN_NOTE in json.dumps(model.requests[1]["messages"])   # the earlier note stays, as sent


def test_an_english_conversation_gets_no_language_notes():
    model = ScriptedModel("Hi.", "Sure.")
    agent = Agent("demo-a", model=model)
    agent.send("What do I need to sell zobo?")
    agent.send("And for an online store?")
    assert "Reply language" not in json.dumps([r["messages"] for r in model.requests])


def test_the_reminder_follows_tool_results_in_pidgin_only():
    get = ("get_dependencies", {"requirement_id": "pcn_location_approval"})
    model = ScriptedModel([get], "Na so.", [get], "Here.")
    agent = Agent("demo-a", model=model)
    pidgin = agent.send("Abeg, wetin I need before PCN location approval?")
    assert tool_result_texts(model.requests[1])[-1] == PIDGIN_REMINDER.strip()
    # the tool's own result is still read correctly: status, log and graph picture
    assert pidgin["tools"][0]["tool"] == "get_dependencies" and pidgin["graph"] is not None
    english = agent.send("What do I need before PCN location approval?")
    assert PIDGIN_REMINDER.strip() not in tool_result_texts(model.requests[3])
    assert english["graph"] is not None


def test_a_yes_to_a_pidgin_question_adds_no_note_but_keeps_pidgin():
    model = ScriptedModel([("save_checklist", SAVE)])
    agent = Agent("demo-a", model=model)
    agent.send("Abeg save my zobo list")
    model.add("I don save am.")
    assert agent.send("Yes")["reply"] == "I don save am." and get_checklist("demo-a")["status"] == "found"
    resumed = json.dumps(model.requests[-1]["messages"][-1])
    assert PIDGIN_NOTE not in resumed and PIDGIN_REMINDER.strip() in resumed   # the tool result still gets it


def test_confirmation_question_follows_the_users_language():
    agent = Agent("demo-a", model=ScriptedModel([("save_checklist", SAVE)]))
    assert "Abeg answer yes or no" in agent.send("Abeg save my list")["reply"]
