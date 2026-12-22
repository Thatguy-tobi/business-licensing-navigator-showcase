"""Automatic failover between model providers: when one is down, the same call goes to the next.

FallbackModel is a Strands model made of several real ones in order of preference (Amazon Bedrock,
then the Anthropic API). A provider is not given up at the first error (ADR 0023):

- A temporary problem (service unavailable, throttling, internal or overloaded errors, no
  network, timeouts): the same provider is tried up to ATTEMPTS times, waiting WAITS seconds
  between tries. Only then does the call move to the next provider.
- An access problem (missing or expired credentials, access denied): retrying cannot fix a login
  that no longer works, so the provider's access check runs (for Bedrock, a free "who am I" call to
  AWS). If the login is broken, the call moves to the next provider at once. If the login still
  works, the error is treated as temporary and retried as above.
- Any other error (a request the provider rejects as wrong) is raised as it is: the next provider
  would reject it too.

A provider given up is skipped for COOLDOWN_SECONDS, then tried first again. A call that fails after
it has started streaming is not retried or switched: the user has already seen part of the answer.
The error is raised, and the agent's own handling (one retry, then an apology) applies.

last_used says which provider answered the latest call, so the usage log charges the right one.
The same rules serve the embeddings (embeddings.embed_query) through attempt_wait and in_order.
"""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator, AsyncIterable, Callable
from typing import Any

from strands.models import Model

ATTEMPTS = 3                 # tries per provider for a temporary problem
WAITS = (2.0, 4.0)           # seconds to wait after the 1st and 2nd failed try
COOLDOWN_SECONDS = 300       # how long a provider given up is skipped
logger = logging.getLogger(__name__)

# error codes, class names and HTTP statuses meaning "the login does not work"
ACCESS_CODES = {"AccessDeniedException", "UnrecognizedClientException", "ExpiredTokenException",
                "ExpiredTokenError", "InvalidSignatureException"}
ACCESS_TYPES = {"NoCredentialsError", "PartialCredentialsError", "TokenRetrievalError", "SSOTokenLoadError",
                "AuthenticationError", "PermissionDeniedError"}
ACCESS_STATUS = {401, 403}
# ... and "the provider cannot serve the call right now, try again shortly"
# Bedrock's streaming calls name their errors with a small first letter ("internalServerException",
# seen on 4 November), its other calls with a capital: both spellings are listed
TEMPORARY_CODES = {"ServiceUnavailableException", "serviceUnavailableException", "ThrottlingException",
                   "throttlingException", "InternalServerException", "internalServerException",
                   "ModelNotReadyException", "modelNotReadyException", "ModelTimeoutException",
                   "modelTimeoutException", "ModelStreamErrorException", "modelStreamErrorException"}
TEMPORARY_TYPES = {
    "EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError", "ConnectionClosedError",   # botocore
    "ModelThrottledException",                                                                       # Strands
    "APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError", "OverloadedError",
    "ServiceUnavailableError",                                                                       # anthropic
    "Timeout", "TryAgain", "ServerError",                                                            # voyageai
}
TEMPORARY_STATUS = {408, 429, 500, 502, 503, 504, 529}

AccessCheck = Callable[[], bool] | None
_down_until: dict[str, float] = {}    # provider label -> time until which it is skipped


def problem(error: BaseException | None) -> str | None:
    """'access', 'temporary' or None (not a provider problem), looking through the chain of causes.
    An access problem anywhere in the chain wins: retrying will not fix it."""
    found, seen = None, set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        response = getattr(error, "response", None)      # botocore's ClientError carries a dict
        code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
        name, status = type(error).__name__, getattr(error, "status_code", None)
        if code in ACCESS_CODES or name in ACCESS_TYPES or status in ACCESS_STATUS:
            return "access"
        if code in TEMPORARY_CODES or name in TEMPORARY_TYPES or status in TEMPORARY_STATUS:
            found = "temporary"
        error = error.__cause__ or error.__context__
    return found


def is_unavailable(error: BaseException | None) -> bool:
    """Whether an error means the provider is down, unreachable or locked out."""
    return problem(error) is not None


def attempt_wait(label: str, error: BaseException, attempt: int, check: AccessCheck) -> float | None:
    """After try number `attempt` of a provider failed with a provider problem: the seconds to wait
    before trying it again, or None to move on to the next provider."""
    if problem(error) == "access":
        if check is None or not check():
            logger.warning("%s: the login does not work (%s: %s); moving to the next provider",
                           label, type(error).__name__, error)
            return None
        logger.warning("%s refused the call (%s) although the login works; trying again", label, type(error).__name__)
    if attempt >= ATTEMPTS:
        return None
    logger.warning("%s failed (%s: %s); try %d of %d in %.0f s", label, type(error).__name__, error,
                   attempt + 1, ATTEMPTS, WAITS[attempt - 1])
    return WAITS[attempt - 1]


def in_order(labels: list[str]) -> list[str]:
    """Providers that are up, in order of preference, then the ones given up (as a last try)."""
    now = time.monotonic()
    up = [label for label in labels if _down_until.get(label, 0) <= now]
    return up + [label for label in labels if label not in up]


def mark_down(label: str, error: BaseException) -> None:
    _down_until[label] = time.monotonic() + COOLDOWN_SECONDS
    logger.warning("%s given up (%s); using the next provider for %d minutes",
                   label, type(error).__name__, COOLDOWN_SECONDS // 60)


def mark_up(label: str) -> None:
    _down_until.pop(label, None)


class FallbackModel(Model):
    def __init__(self, models: list[tuple]) -> None:
        """models: (label, model) or (label, model, access_check) in order of preference, e.g.
        ("haiku via Amazon Bedrock", BedrockModel(...), aws.login_works)."""
        if not models:
            raise ValueError("FallbackModel needs at least one model")
        self.models = [(m[0], m[1], m[2] if len(m) > 2 else None) for m in models]
        self.last_used = self.models[0][0]

    def _order(self) -> list[tuple[str, Model, AccessCheck]]:
        by_label = {label: (label, model, check) for label, model, check in self.models}
        return [by_label[label] for label in in_order([label for label, _, _ in self.models])]

    def update_config(self, **model_config: Any) -> None:
        for _, model, _ in self.models:
            model.update_config(**model_config)

    def get_config(self) -> Any:
        for label, model, _ in self.models:
            if label == self.last_used:
                return model.get_config()
        return self.models[0][1].get_config()

    async def _run(self, call: Callable[[Model], AsyncIterable[Any]]) -> AsyncGenerator[Any, None]:
        """Try each provider by the rules in the module docstring, yielding the first one's events."""
        order = self._order()
        for position, (label, model, check) in enumerate(order):
            attempt = 0
            while True:
                attempt += 1
                started = False
                try:
                    async for event in call(model):
                        if not started:
                            started = True
                            self.last_used = label
                        yield event
                    mark_up(label)
                    return
                except Exception as error:
                    if started or not is_unavailable(error):
                        raise
                    wait = attempt_wait(label, error, attempt, check)
                    if wait is not None:
                        await asyncio.sleep(wait)
                        continue
                    if position == len(order) - 1:
                        raise
                    mark_down(label, error)
                    break

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs) -> AsyncIterable[Any]:
        async for event in self._run(lambda model: model.stream(messages, tool_specs, system_prompt, **kwargs)):
            yield event

    async def structured_output(self, output_model, prompt, system_prompt=None, **kwargs) -> AsyncGenerator[Any, None]:
        async for event in self._run(lambda model: model.structured_output(output_model, prompt, system_prompt, **kwargs)):
            yield event
