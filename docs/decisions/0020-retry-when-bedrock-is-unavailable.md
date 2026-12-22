# ADR 0020: Retry a model call once when Bedrock is unavailable

Status: Accepted
Date: 27 October 2026

## Context

During demo testing, "I want to open a pharmacy business in Abuja" got the apology. The log showed
`serviceUnavailableException: Bedrock is unable to process your request` on the agent's second model
call. Bedrock answered normally a minute later, and the same question then got a correct reply.

Strands' default retry strategy retries throttling only (up to 5 retries, waits from 4 s), so a
moment of unavailability ended the user's message. Strands also keeps whatever a failed message
already added to the conversation (the user's message, tool calls and results), so retrying the
whole message would add the user's message to the history a second time.

## Decision

A hook, `RetryWhenUnavailable` (navigator/hooks.py), retries the failed **model call** once, after
2 seconds, when Bedrock reports `serviceUnavailableException` anywhere in the error's chain of causes.

- Only the model call is repeated, through Strands' `AfterModelCallEvent.retry`. A model call adds
  nothing to the conversation until it succeeds, so the history is identical on the retry and the
  user's message appears once.
- One retry per user message. If it fails again, the user gets the usual apology and "Try again".
- Throttling stays with Strands' own strategy (up to 5 retries), which already covers it.
- Other errors (a malformed request, access denied) are not retried: repeating them cannot help.

## Alternatives considered

- **Retry the whole message in `Agent.send()`**: adds the user's message to the history twice, and
  the session file already holds the first copy.
- **Replace Strands' retry strategy with one covering both**: overrides a private method, and would
  change the throttling behaviour that already works.
- **More retries, or longer waits**: the user is waiting on a chat reply; one quick retry covers a
  brief blip, and a longer outage is better answered with the apology than a long silence.

## Consequences

- A brief Bedrock blip costs the user about 2 seconds instead of an apology.
- When streaming, text from the failed call may already have reached the page; the page replaces it
  with the final reply when the message finishes (`done.reply`).
- Tests: tests/test_retry.py (7 tests, no model calls). Full suite: 92 pass.
