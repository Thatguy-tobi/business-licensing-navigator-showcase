"""Choose the model provider from .env: Amazon Bedrock first, the Anthropic API as the automatic fallback.

Every provider configured in .env is used, in this order:
  1. Amazon Bedrock, if BEDROCK_<PURPOSE>_MODEL is set
  2. the Anthropic API, if ANTHROPIC_API_KEY is set (model ANTHROPIC_<PURPOSE>_MODEL, default claude-haiku-5-5)
With both set, a call that Bedrock cannot serve goes to the Anthropic API automatically, but not at
the first error: a temporary problem (outage, throttling, network) is retried on Bedrock 3 times
first, and an access problem first checks whether the AWS login still works. Bedrock is then skipped
for a few minutes before it is tried again (src/connections/fallback.py, ADR 0023). With one set, that one is used alone. No code changes
are needed to add, remove or reorder a provider: edit .env.

Both the agent and the graph extraction script get their model from strands_model().

Bedrock and the Anthropic API name the same models differently:
  Bedrock:        us.anthropic.claude-haiku-5-5
  Anthropic API:  claude-haiku-5-5
"""

import os
from typing import Literal

from dotenv import load_dotenv

from .. import config

Purpose = Literal["agent", "extraction", "spacing"]
DEFAULT_ANTHROPIC_MODEL = "claude-haiku-5-5"
MAX_TOKENS = 16000
EFFORT = {"agent": "medium", "extraction": "high", "spacing": "low"}   # spacing: OCR spaces (step 8b), no deep thought needed
# a purpose with no model of its own in .env uses the agent's (only "spacing" today)
BORROWS_AGENT_MODEL = {"spacing"}
NAMES = {"bedrock": "Amazon Bedrock", "anthropic": "the Anthropic API"}


def providers(purpose: Purpose) -> list[tuple[str, str]]:
    """Every configured (provider, model id) for a purpose, in order of preference."""
    load_dotenv(config.ENV_FILE)

    def setting(provider: str) -> str:
        own = os.environ.get(f"{provider}_{purpose.upper()}_MODEL", "").strip()
        return own or (os.environ.get(f"{provider}_AGENT_MODEL", "").strip() if purpose in BORROWS_AGENT_MODEL else "")

    found = []
    if setting("BEDROCK"):
        found.append(("bedrock", setting("BEDROCK")))
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        found.append(("anthropic", setting("ANTHROPIC") or DEFAULT_ANTHROPIC_MODEL))
    if not found:
        raise RuntimeError(f"No model configured for the {purpose}. In .env, set BEDROCK_{purpose.upper()}_MODEL "
                           f"(Amazon Bedrock) or ANTHROPIC_API_KEY (Anthropic API); see .env.example.")
    return found


def _label(provider: str, model_id: str) -> str:
    return f"{model_id} via {NAMES[provider]}"


def describe(purpose: Purpose = "agent") -> str:
    """'us.anthropic.claude-haiku-5-5 via Amazon Bedrock', with the fallback named when there is one."""
    found = providers(purpose)
    text = _label(*found[0])
    return text + (f" (falls back to {_label(*found[1])})" if len(found) > 1 else "")


def _one_model(provider: str, model_id: str, purpose: Purpose):
    # Thinking is named explicitly (adaptive is also the models' default) so that Strands can recover when it
    # trims a long conversation: Claude 5.5 binds each thinking block to the history before it, and once
    # old messages are trimmed the API rejects them unless asked to drop stale blocks. Strands retries
    # with drop_block only if the request names its thinking settings.
    settings = {"thinking": {"type": "adaptive"}, "output_config": {"effort": EFFORT[purpose]}}
    from strands.models import CacheConfig
    # Prompt caching (ADR 0017): the tool list, the system prompt and the conversation so far are
    # marked as cacheable, so a request that starts the same way as a recent one reuses that work.
    # The model reads exactly the same text either way; only speed and input cost change. A
    # cached read costs about a tenth of the input price, a write about 1.25 times; entries last 5 minutes.
    cache = CacheConfig(strategy="auto", tools_ttl=True)
    if provider == "bedrock":
        from strands.models import BedrockModel
        return BedrockModel(model_id=model_id, region_name=os.environ.get("AWS_REGION", "us-east-1"),
                            max_tokens=MAX_TOKENS, additional_request_fields=settings, cache_config=cache)
    from strands.models.anthropic import AnthropicModel
    return AnthropicModel(client_args={"api_key": os.environ["ANTHROPIC_API_KEY"]}, model_id=model_id,
                          max_tokens=MAX_TOKENS, params=settings, cache_config=cache)


def strands_model(purpose: Purpose = "agent", model_id: str | None = None):
    """The Strands model for a purpose: the first configured provider, wrapped with the others as
    automatic fallbacks when there are several. `model_id` overrides the first provider's model."""
    found = providers(purpose)
    if model_id:
        found[0] = (found[0][0], model_id)
    if len(found) == 1:
        return _one_model(*found[0], purpose)
    from .aws import login_works
    from .fallback import FallbackModel
    # Bedrock's access errors are checked against the AWS login before giving it up (ADR 0023)
    return FallbackModel([(_label(provider, model), _one_model(provider, model, purpose),
                           login_works if provider == "bedrock" else None) for provider, model in found])
