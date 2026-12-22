"""Agent.stream(): the reply arrives in pieces, with the same rules and the same final result as send().

Runs a real Strands agent with the scripted model (no Claude call). The checklist test uses the
live Neo4j graph, like test_agent_rules.py.

Run:  python -m pytest tests/test_streaming.py -v
"""

import asyncio

from fakes.scripted_model import ScriptedModel

from src.agent.agent import APOLOGY, Agent
from src.logic import graph
from src.logic.checklists import get_checklist

PLAN = ("plan_steps", {"business_types": ["bt_online_store"], "state": "Lagos"})
SAVE = {"business_types": ["bt_packaged_drinks"], "state": "Lagos",
        "profile": {"is_company": False, "collects_personal_data": False}}


def collect(agent: Agent, message: str) -> list[dict]:
    async def run():
        return [event async for event in agent.stream(message)]
    return asyncio.run(run())


def test_text_and_tools_stream_then_done_carries_the_result(monkeypatch):
    monkeypatch.setattr(graph, "plan_steps", lambda *a, **k: {"covered": False})
    events = collect(Agent("demo-a", model=ScriptedModel([PLAN], "Here is your plan.")), "What do I need?")
    kinds = [e["type"] for e in events]
    assert kinds[-1] == "done" and kinds.count("done") == 1
    assert {"type": "tool", "tool": "plan_steps"} in events
    assert "".join(e["text"] for e in events if e["type"] == "text") == "Here is your plan."
    done = events[-1]
    assert done["reply"] == "Here is your plan." and [t["tool"] for t in done["tools"]] == ["plan_steps"]


def test_stream_and_send_give_the_same_final_reply():
    streamed = collect(Agent("demo-a", model=ScriptedModel("Hello there.")), "Hi")[-1]
    sent = Agent("demo-b", model=ScriptedModel("Hello there.")).send("Hi")
    assert {k: streamed[k] for k in ("reply", "graph", "question")} == {k: sent[k] for k in ("reply", "graph", "question")}


def test_a_change_still_waits_for_yes_when_streaming():
    model = ScriptedModel([("save_checklist", SAVE)])
    agent = Agent("demo-a", model=model)
    first = collect(agent, "Save my zobo checklist")[-1]
    assert first["question"] and "yes or no" in first["question"] and first["question"] in first["reply"]
    assert get_checklist("demo-a")["status"] == "not_found"            # nothing saved yet

    model.add("Saved.")
    second = collect(agent, "Yes")[-1]
    assert second["reply"] == "Saved." and second["question"] is None
    assert get_checklist("demo-a")["status"] == "found"


def test_a_failed_model_call_ends_the_stream_with_the_apology():
    agent = Agent("demo-a", model=ScriptedModel())                     # an empty script: the model call raises
    events = collect(agent, "Hello")
    assert events[-1]["type"] == "done" and events[-1]["reply"] == APOLOGY
    agent.strands.model.add("Hello again.")
    assert collect(agent, "Hello?")[-1]["reply"] == "Hello again."
