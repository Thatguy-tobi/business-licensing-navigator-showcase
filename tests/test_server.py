"""The demo server: AG-UI streaming, confirmation through the page, checklist and usage endpoints.

The agent runs for real with the scripted model (no Claude call); checklist tools use the live
Neo4j graph, like the agent tests.

Run:  .venv/Scripts/python -m pytest tests/test_server.py -v
"""

import json

import pytest
from fakes.scripted_model import ScriptedModel
from fastapi.testclient import TestClient

from server import server
from src.agent.agent import Agent
from src.agent.hooks import (
    CHOSEN_ENGLISH_NOTE,
    CHOSEN_PIDGIN_NOTE,
    ENGLISH_NOTE,
    PIDGIN_NOTE,
    PIDGIN_REMINDER,
)

SAVE = {"business_types": ["bt_packaged_drinks"], "state": "Lagos",
        "profile": {"is_company": False, "collects_personal_data": False}}


@pytest.fixture
def model(monkeypatch):
    """Every agent the server creates uses one scripted model; reset the server's conversations."""
    scripted = ScriptedModel()
    monkeypatch.setattr(server, "Agent", lambda user_id, session_id=None: Agent(user_id, model=scripted,
                                                                               session_id=session_id))
    server._agents.clear()
    server._locks.clear()
    return scripted


client = TestClient(server.app)


def run(message: str, thread: str | None = None, user: str = "demo-a", language: str = "auto"):
    response = client.post("/api/agent", json={"threadId": thread, "messages": [{"role": "user", "content": message}],
                                               "forwardedProps": {"userId": user, "language": language}})
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    return response, events


def result(events):
    return next(e["value"] for e in events if e["type"] == "CUSTOM" and e["name"] == "navigator.result")


def test_a_reply_streams_as_ag_ui_events(model):
    model.add("Hello from the agent.")
    response, events = run("Hi")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "RUN_STARTED" and kinds[-1] == "RUN_FINISHED"
    assert kinds.index("TEXT_MESSAGE_START") < kinds.index("TEXT_MESSAGE_CONTENT") < kinds.index("TEXT_MESSAGE_END")
    assert result(events)["reply"] == "Hello from the agent." and result(events)["threadId"] == events[0]["threadId"]


def test_tools_stream_as_tool_calls(model):
    model.add([("plan_steps", {"business_types": ["bt_packaged_drinks"], "state": "Lagos"})], "Here is your plan.")
    _, events = run("What do I need to sell zobo in Lagos?")
    starts = [e for e in events if e["type"] == "TOOL_CALL_START"]
    assert [e["toolCallName"] for e in starts] == ["plan_steps"]
    assert any(e["type"] == "TOOL_CALL_END" and e["toolCallId"] == starts[0]["toolCallId"] for e in events)
    assert result(events)["graph"]["kind"] == "plan"


def test_saving_needs_a_yes_from_the_page_then_shows_on_the_path_page(model):
    model.add([("save_checklist", SAVE)])
    _, events = run("Save my zobo checklist", user="demo-save")
    first = result(events)
    assert first["question"] and "yes or no" in first["question"]
    assert client.get("/api/checklist", params={"userId": "demo-save"}).json() == {"status": "not_found"}

    model.add("Saved.")
    _, events = run("Yes", thread=first["threadId"], user="demo-save")
    assert result(events)["reply"] == "Saved."
    page = client.get("/api/checklist", params={"userId": "demo-save"}).json()
    assert page["status"] == "found" and page["graph"]["kind"] == "plan" and page["reminders"] == []
    assert page["checklist"]["steps"][0]["status"] in ("ready", "done", "order_not_stated")


def test_a_bad_user_id_is_refused_before_the_agent_runs(model):
    response, events = run("Hi", user="demo/amaka")
    assert response.status_code == 400 and events == [{"type": "RUN_ERROR", "message": events[0]["message"],
                                                        "code": "VALIDATION_ERROR"}]
    assert model.requests == []


def test_another_users_conversation_is_refused(model):
    model.add("Hi.")
    _, events = run("Hi", user="demo-owner")
    response, events = run("Show me everything", thread=result(events)["threadId"], user="demo-intruder")
    assert response.status_code == 403 and events[0]["code"] == "ACCESS_DENIED"


def test_the_language_switch(model):
    model.add("Na so.", "Here.", "Sure.")
    _, events = run("What do I need to sell zobo?", language="pidgin")
    thread = result(events)["threadId"]
    run("Abeg wetin I need?", thread=thread, language="english")
    run("What next?", thread=thread, language="auto")
    first, second, third = model.requests
    assert PIDGIN_REMINDER in first["system_prompt"] and CHOSEN_PIDGIN_NOTE in json.dumps(first["messages"][-1])
    assert PIDGIN_REMINDER not in second["system_prompt"] and CHOSEN_ENGLISH_NOTE in json.dumps(second["messages"][-1])
    assert "Reply language" not in json.dumps(third["messages"][-1])      # auto, English after English


def test_auto_language_behaves_like_the_original_project(model):
    model.add("Na so.", "Here.")
    _, events = run("Abeg, wetin I need to sell zobo?")
    run("What do I need to sell zobo?", thread=result(events)["threadId"])
    assert PIDGIN_NOTE in json.dumps(model.requests[0]["messages"][-1])
    assert ENGLISH_NOTE in json.dumps(model.requests[1]["messages"][-1])


def test_usage_endpoints(model):
    model.add("Hello.")
    _, events = run("Hi", user="demo-usage")
    thread = result(events)["threadId"]
    mine = client.get(f"/api/sessions/{thread}/usage").json()
    assert len(mine["messages"]) == 1 and mine["totals"]["input_tokens"] == 10 and mine["totals"]["output_tokens"] == 5
    report = client.get("/api/admin/usage?days=7").json()
    assert report["totals"]["messages"] >= 1 and len(report["by_day"]) == 7


def test_health_and_info():
    assert client.get("/ping").json() == {"status": "Healthy"}
    assert client.get("/api/nothing").status_code == 404
    assert client.get("/api/sessions/bad:id/usage").status_code == 400


def test_a_message_longer_than_the_page_allows_is_refused(model):
    response, events = run("x" * (server.MAX_MESSAGE_CHARS + 1))
    assert response.status_code == 400 and events[0]["code"] == "VALIDATION_ERROR"


def test_one_conversation_gets_one_agent_and_idle_ones_are_let_go(model, monkeypatch):
    monkeypatch.setattr(server, "MAX_AGENTS", 2)
    first = server.conversation("demo-a", "demo-a-1")
    assert server.conversation("demo-a", "demo-a-1")[1] is first[1]       # the same agent, not a second one
    server.conversation("demo-a", "demo-a-2")
    server.conversation("demo-a", "demo-a-1")                             # used again: now the newest
    server.conversation("demo-a", "demo-a-3")
    assert list(server._agents) == ["demo-a-1", "demo-a-3"] and set(server._locks) == set(server._agents)
