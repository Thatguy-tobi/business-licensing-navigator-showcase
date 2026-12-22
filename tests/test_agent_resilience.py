"""The agent survives failures, and both model providers build valid requests (no model calls).

Run:  python -m pytest tests -v
"""

import json

import pytest
from fakes.scripted_model import ScriptedModel

from src.agent.agent import APOLOGY, LIMIT_REPLY, MAX_LOOP_TURNS, SYSTEM_PROMPT, Agent
from src.agent.tools import ALL_TOOLS
from src.connections import claude as models
from src.logic import graph, graph_view
from src.logic.language import looks_like_pidgin

QUESTION = [{"role": "user", "content": [{"text": "What do I need to sell zobo in Lagos?"}]}]
PLAN = ("plan_steps", {"business_types": ["bt_online_store"], "state": "Lagos"})


def test_a_crashing_tool_becomes_an_explained_error(monkeypatch):
    def broken(*args, **kwargs):
        raise ConnectionError("Neo4j unreachable")
    monkeypatch.setattr(graph, "plan_steps", broken)
    model = ScriptedModel([PLAN], "I can't check that right now.")
    result = Agent("demo-a", model=model).send("What do I need?")
    assert [(t["tool"], t["status"]) for t in result["tools"]] == [("plan_steps", "error")]
    seen = json.dumps(model.requests[-1]["messages"][-1])
    assert "unavailable right now" in seen and "Neo4j unreachable" not in seen


def test_a_failed_model_call_apologises_and_the_next_message_works():
    model = ScriptedModel()                  # an empty script: the model call raises
    agent = Agent("demo-a", model=model)
    failed = agent.send("Hello")
    assert failed["reply"] == APOLOGY and failed["tools"][-1]["tool"] == "agent_error"
    model.add("Hello again.")
    assert agent.send("Hello?")["reply"] == "Hello again."


def test_a_failing_graph_picture_never_costs_the_reply(monkeypatch):
    def broken(results):
        raise KeyError("unexpected result shape")
    monkeypatch.setattr(graph_view, "build", broken)
    result = Agent("demo-a", model=ScriptedModel("Here is the answer.")).send("Hello")
    assert result["reply"] == "Here is the answer." and result["graph"] is None


def test_the_conversation_log_records_each_messages_own_tokens(isolated_storage):
    model = ScriptedModel("One.", "Two.")                    # 10 in and 5 out per model call
    agent = Agent("demo-a", model=model)
    agent.send("First")
    agent.send("Second")
    lines = [json.loads(line) for line in (isolated_storage / "conversations.jsonl").read_text().splitlines()]
    assert [line["usage"]["inputTokens"] for line in lines] == [10, 10]   # not a running total (10, 20)


def test_hitting_the_loop_limit_offers_a_human():
    model = ScriptedModel(*[[PLAN]] * MAX_LOOP_TURNS)
    assert Agent("demo-a", model=model).send("Plan everything")["reply"] == LIMIT_REPLY


def test_pidgin_detection_avoids_english_false_positives():
    for text in ["Abeg, wetin I need to open pharmacy?", "How far, I wan register business",
                 "Fit I open pharmacy for inside market?",
                 # taken for English before 4 November (no strong marker), so the hook asked for English
                 "na me go own am and na company", "how your side?", "Him no be pharmacist o.",
                 "I don register my business name"]:
        assert looks_like_pidgin(text), text
    for text in ["I go to the market every day.", "Is this a good fit?", "Na is sodium.",
                 "Can I open a pharmacy in Lekki?", "How long do you go or wait for NAFDAC?",
                 "What should I do next?", "Please confirm the rules before you go further."]:
        assert not looks_like_pidgin(text), text


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(models, "load_dotenv", lambda *a, **k: None)   # ignore the real .env
    for name in ("BEDROCK_AGENT_MODEL", "ANTHROPIC_API_KEY", "ANTHROPIC_AGENT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_anthropic_api_request_is_well_formed(provider):
    provider.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-real")
    model = models.strands_model("agent")
    request = model.format_request(QUESTION, [t.tool_spec for t in ALL_TOOLS], SYSTEM_PROMPT)
    assert type(model).__name__ == "AnthropicModel"
    assert request["model"] == "claude-haiku-5-5" and request["max_tokens"] == models.MAX_TOKENS
    assert request["output_config"] == {"effort": "medium"}
    assert request["thinking"] == {"type": "adaptive"}   # lets Strands recover from trimmed history
    assert len(request["tools"]) == len(ALL_TOOLS) and all("input_schema" in t for t in request["tools"])
    assert "temperature" not in request and "top_p" not in request      # rejected by current Claude models
    assert "Business Licensing Navigator" in str(request["system"])
    assert "cache_control" in json.dumps(request)                       # prompt caching (ADR 0017)


def test_bedrock_request_is_well_formed(provider):
    provider.setenv("BEDROCK_AGENT_MODEL", "us.anthropic.claude-haiku-5-5")
    model = models.strands_model("agent")
    request = model.format_request(QUESTION, [t.tool_spec for t in ALL_TOOLS],
                                   system_prompt_content=[{"text": SYSTEM_PROMPT}])
    assert request["modelId"] == "us.anthropic.claude-haiku-5-5"
    assert request["additionalModelRequestFields"] == {"thinking": {"type": "adaptive"},
                                                       "output_config": {"effort": "medium"}}
    tools = request["toolConfig"]["tools"]
    assert len(tools) == len(ALL_TOOLS) + 1 and tools[-1] == {"cachePoint": {"type": "default"}}
    # prompt caching (ADR 0017): cache points after the tools, the system prompt and the latest message
    assert request["system"][-1] == {"cachePoint": {"type": "default"}}
    assert "cachePoint" in request["messages"][-1]["content"][-1]
    assert "temperature" not in request.get("inferenceConfig", {})
