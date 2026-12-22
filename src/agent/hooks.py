"""Strands hooks the agent uses.

- ToolCallLog: every tool call (name, inputs, result or error, duration) to local_data/logs/tool_calls.jsonl
  (NAVIGATOR_TOOL_LOG). It also keeps the current invocation's calls in `calls`, which the
  conversation layer returns to its caller.
- ConversationLog: every invocation to local_data/logs/conversations.jsonl (NAVIGATOR_CONVERSATION_LOG)
- PidginReply: the model sometimes drifts into English after reading English tool results (it
  answered Pidgin questions in English in 4 of 7 test runs). Before each invocation, if the user's
  new message is Pidgin, a one-line reminder is added to the system prompt for that invocation,
  a short note is added to the user's message, and the reminder follows each tool result
  (ADR 0018). When the agent resumes from an interrupt (no new text), the previous choice is kept.
- FriendlyToolErrors: when a tool raises (for example, Neo4j is unreachable), Strands passes the
  exception's raw text to the model. This replaces it with a plain instruction: say the check is
  unavailable right now and offer a human adviser. The tool-call log still records the original error.
- UsageLog (demo app): what each message used, to local_data/logs/usage.jsonl, for the usage pages.
- RetryWhenUnavailable: when Bedrock briefly refuses a model call ("service unavailable"), that one
  call is tried again once, after a short wait (ADR 0020). With a fallback provider configured, the
  model itself switches first (ADR 0023), so this retry only runs when every provider has failed.

Demo app only: the page's language switch sets the agent state "language_choice" (auto, english
or pidgin). "auto", the default, behaves exactly like the original project.
"""

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError
from strands.hooks import (
    AfterInvocationEvent,
    AfterModelCallEvent,
    AfterToolCallEvent,
    BeforeInvocationEvent,
    HookProvider,
    HookRegistry,
)

from .. import config
from ..logic import filing
from ..logic.language import looks_like_pidgin
from ..logic.usage import usage_log_file

# --- Logging ---------------------------------------------------------------------------------

MAX_LINE_CHARS = 20000  # keep log lines readable; results are rarely this long


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _append(path: Path, record: dict) -> None:
    line = json.dumps(record, ensure_ascii=False, default=str)
    if len(line) > MAX_LINE_CHARS and "result" in record:
        line = json.dumps({**record, "result": f"<{len(line)} characters, truncated>"}, ensure_ascii=False, default=str)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def tool_log_file() -> Path:
    return Path(os.environ.get("NAVIGATOR_TOOL_LOG", config.LOGS_DIR / "tool_calls.jsonl"))


def conversation_log_file() -> Path:
    return Path(os.environ.get("NAVIGATOR_CONVERSATION_LOG", config.LOGS_DIR / "conversations.jsonl"))


def result_payload(result: dict | None) -> Any:
    """The tool's own return value, decoded from the Strands tool result's JSON text.

    Only the first text block is the tool's own: hooks may append more (the Pidgin reminder does).
    """
    if not result:
        return None
    text = next((block["text"] for block in result.get("content", []) if "text" in block), "")
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def result_status(payload: Any) -> str | None:
    return payload.get("status") if isinstance(payload, dict) else None


def redact_inputs(inputs: dict) -> dict:
    """Tool inputs with any never-stored form answer (the NIN, an identity number) masked, so a
    value the model wrongly passes to save_filing_answers never reaches the log (ADR 0025)."""
    answers = inputs.get("answers")
    if not isinstance(answers, dict):
        return inputs
    filing_id = inputs.get("filing", "cac_business_name")
    return {**inputs, "answers": filing.redact(filing_id, answers)}


class ToolCallLog(HookProvider):
    """Logs each tool call with its inputs, result or error, and duration."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.results: list[tuple[str, Any]] = []   # (tool, result) of this invocation's successful calls

    def register_hooks(self, registry: HookRegistry, **_: Any) -> None:
        registry.add_callback(BeforeInvocationEvent, self._new_invocation)
        registry.add_callback(AfterToolCallEvent, self._after_tool)

    def _new_invocation(self, event: BeforeInvocationEvent) -> None:
        self.calls = []
        self.results = []

    def _after_tool(self, event: AfterToolCallEvent) -> None:
        payload = result_payload(event.result)
        call = {"tool": event.tool_use["name"], "inputs": redact_inputs(event.tool_use.get("input") or {}),
                "status": "error" if event.exception else result_status(payload)}
        self.calls.append(call)
        if event.exception is None:
            self.results.append((call["tool"], payload))
        _append(tool_log_file(), {
            "time": _now(), "session": event.agent.state.get("session_id"), **call,
            "ok": event.exception is None, "result": payload,
            "error": f"{type(event.exception).__name__}: {event.exception}" if event.exception else None,
            "ms": round((event.duration or 0) * 1000)})

    def record_pending(self, agent, tool: str, inputs: dict, status: str) -> None:
        """Log a call that paused on an interrupt (Strands logs no result for it yet)."""
        call = {"tool": tool, "inputs": redact_inputs(inputs), "status": status}
        self.calls.append(call)
        _append(tool_log_file(), {"time": _now(), "session": agent.state.get("session_id"), **call,
                                  "ok": True, "result": None, "error": None, "ms": None})


def model_label(agent) -> str | None:
    """The provider that answered the latest model call: with automatic failover (ADR 0023) that can be
    the fallback, and the usage log must charge the one that was used. Otherwise the configured one."""
    return getattr(agent.model, "last_used", None) or agent.state.get("model")


class ConversationLog(HookProvider):
    """Logs each agent invocation: what came in, how it stopped, and what the agent said."""

    def __init__(self) -> None:
        self._input: Any = None

    def register_hooks(self, registry: HookRegistry, **_: Any) -> None:
        registry.add_callback(BeforeInvocationEvent, self._before)
        registry.add_callback(AfterInvocationEvent, self._after)

    def _before(self, event: BeforeInvocationEvent) -> None:
        self._input = event.messages

    def _after(self, event: AfterInvocationEvent) -> None:
        result = event.result
        _append(conversation_log_file(), {
            "time": _now(), "session": event.agent.state.get("session_id"),
            "model": model_label(event.agent), "input": self._input,
            "stop_reason": getattr(result, "stop_reason", None),
            "reply": "\n".join(block["text"] for block in (result.message or {}).get("content", [])
                               if "text" in block).strip() if result is not None else None,
            "interrupts": [{"name": i.name, "reason": i.reason} for i in (getattr(result, "interrupts", None) or [])],
            # this message's own tokens: accumulated_usage is a running total for the whole conversation
            "usage": dict(invocation.usage) if (invocation := event.agent.event_loop_metrics.latest_agent_invocation)
                     else None})


class UsageLog(HookProvider):
    """Logs what one user message used, one line per invocation (the usage pages read it).

    Tokens come from the latest invocation's metrics, not `accumulated_usage` (a running total for the
    whole conversation). With prompt caching, input_tokens counts the whole prompt (uncached, read from
    the cache and written to it); the cache figures are also kept separately. The after-invocation
    event fires even when the model call fails, so failed messages are counted too (stop_reason "error").
    """

    def __init__(self) -> None:
        self._started = 0.0
        self._tools: list[dict] = []

    def register_hooks(self, registry: HookRegistry, **_: Any) -> None:
        registry.add_callback(BeforeInvocationEvent, self._before)
        registry.add_callback(AfterToolCallEvent, self._after_tool)
        registry.add_callback(AfterInvocationEvent, self._after)

    def _before(self, event: BeforeInvocationEvent) -> None:
        self._started = time.monotonic()
        self._tools = []

    def _after_tool(self, event: AfterToolCallEvent) -> None:
        self._tools.append({"tool": event.tool_use["name"], "ok": event.exception is None})

    def _after(self, event: AfterInvocationEvent) -> None:
        invocation = event.agent.event_loop_metrics.latest_agent_invocation
        usage = invocation.usage if invocation else {}
        cache_read, cache_write = usage.get("cacheReadInputTokens", 0), usage.get("cacheWriteInputTokens", 0)
        _append(usage_log_file(), {
            "time": _now(), "session": event.agent.state.get("session_id"),
            "user": event.agent.state.get("user_id"), "model": model_label(event.agent),
            "input_tokens": usage.get("inputTokens", 0) + cache_read + cache_write,
            "output_tokens": usage.get("outputTokens", 0),
            "cache_read_tokens": cache_read, "cache_write_tokens": cache_write,
            "model_calls": len(invocation.cycles) if invocation else 0,
            "tools": self._tools, "seconds": round(time.monotonic() - self._started, 2),
            "stop_reason": "error" if event.result is None else event.result.stop_reason})


def read_log(session_id: str | None = None) -> list[dict]:
    path = tool_log_file()
    if not path.exists():
        return []
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [r for r in records if session_id is None or r["session"] == session_id]


# --- Pidgin replies --------------------------------------------------------------------------

PIDGIN_REMINDER = ("\n\nThe user's latest message is in Nigerian Pidgin. Write your whole reply in simple, natural "
                   "Pidgin, not English, even though the tool results are in English. Keep the names of agencies, "
                   "forms and steps, and the citations, exactly as they are.")


def _text_of(messages: Any) -> str:
    if not messages:
        return ""
    parts = []
    for message in messages:
        for block in message.get("content", []) if isinstance(message, dict) else []:
            if isinstance(block, dict) and "text" in block:
                parts.append(block["text"])
    return " ".join(parts)


# The same request, placed where the model reads it last (ADR 0018). The system prompt is the start
# of a long request; after thousands of tokens of English tool results or English conversation,
# Haiku sometimes answered in English anyway.
PIDGIN_NOTE = "(Reply language: I wrote in Nigerian Pidgin, so write your whole reply in Pidgin.)"
# On the turn the user switches back from Pidgin: the earlier Pidgin notes are still in the history,
# and without this the model kept answering in Pidgin.
ENGLISH_NOTE = "(Reply language: I wrote in English, so write your whole reply in English.)"
# demo app: when the user picks a reply language on the page that differs from what they typed
CHOSEN_PIDGIN_NOTE = "(Reply language: I chose Nigerian Pidgin, so write your whole reply in Pidgin.)"
CHOSEN_ENGLISH_NOTE = "(Reply language: I chose English, so write your whole reply in English.)"

NIGERIA = timezone(timedelta(hours=1))   # West Africa Time, no daylight saving


def today_line() -> str:
    """The model does not know today's date; without it "next Friday" was worked out from a guess."""
    return f"\n\nToday's date: {datetime.now(NIGERIA):%A %d %B %Y} (Nigeria time)."


class PidginReply(HookProvider):
    """Ask for a Pidgin reply in three places when the user writes in Pidgin.

    1. the system prompt, for the whole invocation (as before);
    2. a short note added to the user's own Pidgin message, the end of the prompt when no tool runs
       (a switch to Pidgin after an English answer is often answered without any tool);
    3. the same reminder after each tool result, the last thing read before the answer.
    The note and the tool reminder are appended, never edited later, so they stay in the history
    exactly as sent (no history edits, which would break prompt caching and thinking blocks).
    """

    def __init__(self, base_prompt: str, english_every_turn: bool = False) -> None:
        """english_every_turn=True also adds the English note to every later English message once the
        conversation has used Pidgin. Tried on 4 November and not adopted: it made no difference in a
        test with three English messages after each Pidgin stretch (16/16 English either way), and it
        would tell the model "reply in English" whenever the detector misses a Pidgin message.
        Kept off, for the experiment (pidgin_prompt_experiment.py, arm hook_english_every_turn)."""
        self.base_prompt = base_prompt
        self.english_every_turn = english_every_turn

    def register_hooks(self, registry: HookRegistry, **_: Any) -> None:
        registry.add_callback(BeforeInvocationEvent, self._before)
        registry.add_callback(AfterToolCallEvent, self._after_tool)

    def _before(self, event: BeforeInvocationEvent) -> None:
        text = _text_of(event.messages)
        was_pidgin = bool(event.agent.state.get("reply_in_pidgin"))
        choice = event.agent.state.get("language_choice") or "auto"   # demo app: the page's switch
        wrote_pidgin = looks_like_pidgin(text) if text else None
        if text:
            event.agent.state.set("reply_in_pidgin", wrote_pidgin if choice == "auto" else choice == "pidgin")
        pidgin = bool(event.agent.state.get("reply_in_pidgin"))
        used_pidgin = bool(event.agent.state.get("used_pidgin"))      # any Pidgin turn in this conversation
        if pidgin and not used_pidgin:
            event.agent.state.set("used_pidgin", True)
        event.agent.system_prompt = self.base_prompt + today_line() + (PIDGIN_REMINDER if pidgin else "")
        if pidgin:
            note = PIDGIN_NOTE if wrote_pidgin else CHOSEN_PIDGIN_NOTE
        elif was_pidgin or wrote_pidgin or (self.english_every_turn and used_pidgin):
            # English after Pidgin, on every English message (not only the first), or English chosen
            note = ENGLISH_NOTE if not wrote_pidgin else CHOSEN_ENGLISH_NOTE
        else:
            note = None
        if text and note:
            for message in event.messages:
                if message.get("role") == "user" and any("text" in block for block in message.get("content", [])):
                    message["content"] = [*message["content"], {"text": note}]

    def _after_tool(self, event: AfterToolCallEvent) -> None:
        if event.agent.state.get("reply_in_pidgin") and event.result:
            event.result = {**event.result, "content": [*event.result.get("content", []),
                                                        {"text": PIDGIN_REMINDER.strip()}]}


# --- Friendly tool errors --------------------------------------------------------------------

class FriendlyToolErrors(HookProvider):
    def register_hooks(self, registry: HookRegistry, **_: Any) -> None:
        # Order with ToolCallLog does not matter: the log reads event.exception, which is never changed here.
        registry.add_callback(AfterToolCallEvent, self._after_tool)

    def _after_tool(self, event: AfterToolCallEvent) -> None:
        if event.exception is None:
            return
        name = event.tool_use["name"]
        message = {"error": f"{name} is unavailable right now ({type(event.exception).__name__}). Tell the user "
                            "you cannot check this at the moment, and offer a human adviser.",
                   "status": "tool_failed"}
        event.result = {"toolUseId": event.tool_use["toolUseId"], "status": "error",
                        "content": [{"text": json.dumps(message)}]}


# --- One retry when Bedrock is briefly unavailable --------------------------------------------

# Bedrock sometimes refuses a call for a moment: "serviceUnavailableException: Bedrock is unable to
# process your request". Strands' own retry strategy covers throttling only (up to 5 retries), so
# this hook retries such a call once. Only the failed model call is repeated: a model call adds
# nothing to the conversation until it succeeds, so the user's message is never added twice.
UNAVAILABLE_CODES = {"serviceUnavailableException", "ServiceUnavailableException"}
RETRY_DELAY_SECONDS = 2.0
logger = logging.getLogger(__name__)


def is_unavailable(error: BaseException | None) -> bool:
    """Whether Bedrock said it is unavailable, anywhere in the exception's chain of causes."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, ClientError) and error.response.get("Error", {}).get("Code") in UNAVAILABLE_CODES:
            return True
        error = error.__cause__ or error.__context__
    return False


class RetryWhenUnavailable(HookProvider):
    def __init__(self, delay: float | None = None) -> None:
        self.delay = RETRY_DELAY_SECONDS if delay is None else delay
        self._retried = False   # one retry per user message

    def register_hooks(self, registry: HookRegistry, **_: Any) -> None:
        registry.add_callback(BeforeInvocationEvent, self._new_invocation)
        registry.add_callback(AfterModelCallEvent, self._after_model_call)

    def _new_invocation(self, event: BeforeInvocationEvent) -> None:
        self._retried = False

    async def _after_model_call(self, event: AfterModelCallEvent) -> None:
        if event.retry or self._retried or not is_unavailable(event.exception):
            return
        self._retried = True
        logger.warning("Bedrock unavailable; retrying the model call once in %.0f s", self.delay)
        await asyncio.sleep(self.delay)
        event.retry = True
