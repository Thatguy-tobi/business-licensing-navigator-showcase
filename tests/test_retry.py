"""One retry when Bedrock is briefly unavailable (ADR 0020), without repeating the user's message.

No model calls: a scripted model raises the same error Bedrock raised in the demo.
Run:  python -m pytest tests -v
"""

import asyncio

import pytest
from botocore.exceptions import ClientError, EventStreamError
from fakes.scripted_model import ScriptedModel

from src.agent import hooks
from src.agent.agent import APOLOGY, Agent
from src.agent.hooks import is_unavailable

PLAN = ("plan_steps", {"business_types": ["bt_online_store"], "state": "Lagos"})


def unavailable() -> EventStreamError:
    """The error from the demo: ConverseStream refused mid-stream."""
    return EventStreamError({"Error": {"Code": "serviceUnavailableException",
                                       "Message": "Bedrock is unable to process your request."}}, "ConverseStream")


def invalid() -> ClientError:
    return ClientError({"Error": {"Code": "ValidationException", "Message": "Malformed input."}}, "ConverseStream")


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(hooks, "RETRY_DELAY_SECONDS", 0)


def texts(agent: Agent) -> list[str]:
    return [block["text"] for message in agent.strands.messages for block in message["content"] if "text" in block]


def test_unavailable_is_retried_once_and_the_message_is_not_repeated():
    model = ScriptedModel(unavailable(), "Here is the answer.")
    agent = Agent("demo-a", model=model)
    result = agent.send("What do I need?")
    assert result["reply"] == "Here is the answer."
    assert len(model.requests) == 2
    assert model.requests[0]["messages"] == model.requests[1]["messages"]   # the retry sent the same history
    assert texts(agent).count("What do I need?") == 1
    assert [m["role"] for m in agent.strands.messages] == ["user", "assistant"]


def test_a_retry_after_a_tool_call_keeps_the_tool_result_once():
    model = ScriptedModel([PLAN], unavailable(), "Here is your plan.")
    agent = Agent("demo-a", model=model)
    result = agent.send("Plan my store")
    assert result["reply"] == "Here is your plan."
    assert [m["role"] for m in agent.strands.messages] == ["user", "assistant", "user", "assistant"]
    assert [t["tool"] for t in result["tools"]] == ["plan_steps"]


def test_unavailable_twice_gives_the_apology_and_the_next_message_works():
    model = ScriptedModel(unavailable(), unavailable())
    agent = Agent("demo-a", model=model)
    assert agent.send("Hello")["reply"] == APOLOGY
    assert len(model.requests) == 2                                          # one retry, no more
    model.add("Hello again.")
    assert agent.send("Hello?")["reply"] == "Hello again."


def test_each_message_gets_its_own_retry():
    model = ScriptedModel(unavailable(), "One.", unavailable(), "Two.")
    agent = Agent("demo-a", model=model)
    assert agent.send("First")["reply"] == "One."
    assert agent.send("Second")["reply"] == "Two."


def test_other_errors_are_not_retried():
    model = ScriptedModel(invalid())
    assert Agent("demo-a", model=model).send("Hello")["reply"] == APOLOGY
    assert len(model.requests) == 1


def test_streaming_also_retries():
    model = ScriptedModel(unavailable(), "Streamed answer.")
    agent = Agent("demo-a", model=model)

    async def run():
        return [event async for event in agent.stream("Hello")]

    events = asyncio.run(run())
    assert events[-1]["type"] == "done" and events[-1]["reply"] == "Streamed answer."
    assert texts(agent).count("Hello") == 1


def test_the_unavailable_code_is_found_through_wrapping_errors():
    try:
        try:
            raise unavailable()
        except EventStreamError as error:
            raise RuntimeError("event loop cycle failed") from error
    except RuntimeError as wrapped:
        assert is_unavailable(wrapped)
    assert not is_unavailable(invalid()) and not is_unavailable(ValueError("x")) and not is_unavailable(None)
