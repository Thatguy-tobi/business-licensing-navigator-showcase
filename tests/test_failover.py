"""Automatic failover between language model providers (ADR 0023), tested with fake models.

The agent, hooks and tools run for real (tests/fakes/scripted_model.py); only the providers are fakes,
so a test can make Bedrock fail in each way it can fail and check what the user gets.
"""

import asyncio

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from strands.types.exceptions import ModelThrottledException

from src.agent.agent import Agent
from src.connections import claude as models
from src.connections import fallback
from src.connections.fallback import FallbackModel, is_unavailable
from tests.fakes.scripted_model import ScriptedModel

UNAVAILABLE = ClientError({"Error": {"Code": "ServiceUnavailableException", "Message": "Bedrock is unable"}},
                          "ConverseStream")
BAD_REQUEST = ClientError({"Error": {"Code": "ValidationException", "Message": "input is too long"}},
                          "ConverseStream")


@pytest.fixture(autouse=True)
def no_cooldowns(monkeypatch):
    fallback._down_until.clear()
    monkeypatch.setattr(fallback, "WAITS", (0.0, 0.0))     # the real waits are 2 and 4 seconds
    yield
    fallback._down_until.clear()


def three(error: BaseException) -> list[BaseException]:
    """Bedrock failing every try: a temporary problem is tried ATTEMPTS times before switching."""
    return [error] * fallback.ATTEMPTS


def run(model: FallbackModel) -> list[dict]:
    async def collect():
        return [event async for event in model.stream([{"role": "user", "content": [{"text": "hi"}]}])]
    return asyncio.run(collect())


def test_an_outage_is_tried_three_times_then_goes_to_the_next_provider():
    bedrock, anthropic = ScriptedModel(*three(UNAVAILABLE)), ScriptedModel("From the Anthropic API.")
    model = FallbackModel([("haiku via Amazon Bedrock", bedrock), ("haiku via the Anthropic API", anthropic)])
    events = run(model)
    assert {"contentBlockDelta": {"delta": {"text": "From the Anthropic API."}}} in events
    assert model.last_used == "haiku via the Anthropic API"
    assert len(bedrock.requests) == 3 and len(anthropic.requests) == 1


def test_a_short_outage_is_ridden_out_on_bedrock_without_switching():
    bedrock, anthropic = ScriptedModel(UNAVAILABLE, "Bedrock again."), ScriptedModel("never used")
    model = FallbackModel([("bedrock", bedrock), ("anthropic", anthropic)])
    assert {"contentBlockDelta": {"delta": {"text": "Bedrock again."}}} in run(model)
    assert len(bedrock.requests) == 2 and anthropic.requests == [] and model.last_used == "bedrock"


def test_the_waits_between_tries_are_two_then_four_seconds(monkeypatch):
    monkeypatch.setattr(fallback, "WAITS", (2.0, 4.0))
    waits = []

    async def no_sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(fallback.asyncio, "sleep", no_sleep)
    run(FallbackModel([("bedrock", ScriptedModel(*three(UNAVAILABLE))), ("anthropic", ScriptedModel("ok"))]))
    assert waits == [2.0, 4.0]


def test_a_broken_aws_login_switches_at_once_without_retrying():
    expired = ClientError({"Error": {"Code": "ExpiredTokenException", "Message": "expired"}}, "ConverseStream")
    checks = []
    bedrock, anthropic = ScriptedModel(expired), ScriptedModel("From the Anthropic API.")
    model = FallbackModel([("bedrock", bedrock, lambda: checks.append("checked") or False), ("anthropic", anthropic)])
    run(model)
    assert checks == ["checked"] and len(bedrock.requests) == 1 and model.last_used == "anthropic"


def test_an_access_error_with_a_working_login_is_retried_like_a_temporary_one():
    denied = ClientError({"Error": {"Code": "AccessDeniedException", "Message": "denied"}}, "ConverseStream")
    bedrock, anthropic = ScriptedModel(denied, "Bedrock answered."), ScriptedModel("never used")
    model = FallbackModel([("bedrock", bedrock, lambda: True), ("anthropic", anthropic)])
    assert {"contentBlockDelta": {"delta": {"text": "Bedrock answered."}}} in run(model)
    assert anthropic.requests == []


def test_a_provider_that_failed_is_skipped_for_a_while_then_tried_again(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(fallback.time, "monotonic", lambda: clock[0])
    bedrock = ScriptedModel(*three(UNAVAILABLE), "Bedrock is back.")
    anthropic = ScriptedModel("first", "second")
    model = FallbackModel([("bedrock", bedrock), ("anthropic", anthropic)])
    run(model)
    run(model)                                   # within the cooldown: Bedrock is not asked
    assert len(bedrock.requests) == 3 and len(anthropic.requests) == 2
    clock[0] += fallback.COOLDOWN_SECONDS + 1
    events = run(model)                          # cooldown over: Bedrock first again
    assert {"contentBlockDelta": {"delta": {"text": "Bedrock is back."}}} in events
    assert model.last_used == "bedrock"


def test_a_bad_request_is_not_failed_over():
    """The next provider would reject it too; switching would only hide the real error."""
    anthropic = ScriptedModel("never used")
    model = FallbackModel([("bedrock", ScriptedModel(BAD_REQUEST)), ("anthropic", anthropic)])
    with pytest.raises(ClientError, match="ValidationException"):
        run(model)
    assert anthropic.requests == []


def test_a_failure_after_the_answer_has_started_is_not_switched():
    """The user has seen part of the answer; a second provider would start again from the beginning."""
    class BreaksMidway(ScriptedModel):
        async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
            yield {"messageStart": {"role": "assistant"}}
            raise UNAVAILABLE

    anthropic = ScriptedModel("never used")
    model = FallbackModel([("bedrock", BreaksMidway()), ("anthropic", anthropic)])
    with pytest.raises(ClientError):
        run(model)
    assert anthropic.requests == []


def test_when_every_provider_is_down_the_last_error_is_raised():
    model = FallbackModel([("bedrock", ScriptedModel(*three(UNAVAILABLE))),
                           ("anthropic", ScriptedModel(*three(UNAVAILABLE)))])
    with pytest.raises(ClientError, match="ServiceUnavailable"):
        run(model)


@pytest.mark.parametrize("error", [
    UNAVAILABLE,
    ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow down"}}, "ConverseStream"),
    ClientError({"Error": {"Code": "ExpiredTokenException", "Message": "expired"}}, "ConverseStream"),
    ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no access"}}, "ConverseStream"),
    EndpointConnectionError(endpoint_url="https://bedrock-runtime.us-east-1.amazonaws.com"),
    ModelThrottledException("throttled"),
    type("OverloadedError", (Exception,), {})("Anthropic API overloaded"),
])
def test_what_counts_as_unavailable(error):
    assert is_unavailable(error)
    wrapped = RuntimeError("model call failed")
    wrapped.__cause__ = error
    assert is_unavailable(wrapped)                # found anywhere in the chain of causes


def test_what_does_not_count_as_unavailable():
    assert not is_unavailable(BAD_REQUEST)
    assert not is_unavailable(ValueError("bad tool input"))
    assert not is_unavailable(None)


def test_the_agent_answers_through_the_fallback_and_the_usage_log_names_it(isolated_storage):
    import json
    model = FallbackModel([("haiku via Amazon Bedrock", ScriptedModel(*three(UNAVAILABLE))),
                           ("haiku via the Anthropic API", ScriptedModel("Here is your checklist."))])
    reply = Agent("demo-a", model=model).send("Hello")
    assert reply["reply"] == "Here is your checklist."
    usage = [json.loads(line) for line in (isolated_storage / "usage.jsonl").read_text(encoding="utf-8").splitlines()]
    assert usage[-1]["model"] == "haiku via the Anthropic API"


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(models, "load_dotenv", lambda *a, **k: None)   # ignore the real .env
    for name in ("BEDROCK_AGENT_MODEL", "ANTHROPIC_API_KEY", "ANTHROPIC_AGENT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_with_both_providers_configured_the_model_fails_over(provider):
    provider.setenv("BEDROCK_AGENT_MODEL", "us.anthropic.claude-haiku-5-5")
    provider.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-real")
    model = models.strands_model("agent")
    assert isinstance(model, FallbackModel)
    assert [label for label, _, _ in model.models] == ["us.anthropic.claude-haiku-5-5 via Amazon Bedrock",
                                                    "claude-haiku-5-5 via the Anthropic API"]
    assert [type(m).__name__ for _, m, _ in model.models] == ["BedrockModel", "AnthropicModel"]
    from src.connections.aws import login_works
    assert [check for _, _, check in model.models] == [login_works, None]   # only Bedrock checks the AWS login
    assert models.describe("agent") == ("us.anthropic.claude-haiku-5-5 via Amazon Bedrock "
                                        "(falls back to claude-haiku-5-5 via the Anthropic API)")


def test_with_one_provider_there_is_no_wrapper(provider):
    provider.setenv("BEDROCK_AGENT_MODEL", "us.anthropic.claude-haiku-5-5")
    assert type(models.strands_model("agent")).__name__ == "BedrockModel"


def test_the_aws_login_check_is_free_and_says_yes_or_no(monkeypatch):
    """login_works asks AWS 'who am I' (STS GetCallerIdentity); any failure means the login is unusable."""
    import boto3

    from src.connections.aws import login_works

    class FakeSts:
        def __init__(self, works):
            self.works = works

        def get_caller_identity(self):
            if not self.works:
                raise ClientError({"Error": {"Code": "ExpiredToken", "Message": "expired"}}, "GetCallerIdentity")
            return {"Account": "123456789012"}

    monkeypatch.setattr(boto3, "client", lambda name, **kwargs: FakeSts(works=True))
    assert login_works() is True
    monkeypatch.setattr(boto3, "client", lambda name, **kwargs: FakeSts(works=False))
    assert login_works() is False
