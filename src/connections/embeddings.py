"""Text embeddings: Cohere Embed v4 on Amazon Bedrock first, Voyage AI as the automatic fallback.

Every provider configured in .env is used, in this order:
  1. Cohere on Amazon Bedrock, if BEDROCK_EMBEDDING_MODEL is set (e.g. cohere.embed-v4:0)
  2. Voyage AI, if VOYAGE_API_KEY is set (VOYAGE_EMBEDDING_MODEL, default voyage-4)

Vectors from different models cannot be compared: a question embedded by Voyage finds nonsense among
chunks embedded by Cohere. So failover needs both sets of vectors in advance. The build scripts embed
every chunk with every configured provider and store each set in its own slot (property and vector
index, see SLOTS): the first provider's in `embedding`, the second's in `embedding_backup`. At search
time embed_query uses the first provider that answers and says which slot to search (ADR 0023).
Each slot records the model that filled it, and vector_search refuses a slot filled by another model.
After adding, removing or reordering a provider, rebuild the store once:
python build_knowledge/step7_build_search_index.py

Cohere was chosen over Amazon Titan v2 after a Pidgin test (ADR 0007); Voyage's voyage-4 is
multilingual. Both return 1,024 numbers per text, the size of the Neo4j vector indexes.
"""

import json
import os
import threading
import time
from typing import Literal

from dotenv import load_dotenv

from .. import config
from .fallback import attempt_wait, in_order, is_unavailable, mark_down, mark_up

DIMENSIONS = 1024
DEFAULT_VOYAGE_MODEL = "voyage-4"
COHERE_BATCH = 96      # Cohere's limit on texts per request
VOYAGE_BATCH = 128     # well under Voyage's 1,000 texts and 320K tokens per request
VOYAGE_BATCH_TOKENS = 6000        # estimated; well under the free limit of 10,000 tokens a minute
VOYAGE_RATE_LIMIT_WAIT = 61       # seconds: the free limits are per minute
VOYAGE_RATE_LIMIT_RETRIES = 8     # building the store only
# where each provider's vectors are kept on a node: (vector property, model property, index name suffix)
SLOTS = [("embedding", "embedding_model", "embedding"),
         ("embedding_backup", "embedding_backup_model", "embedding_backup")]

Kind = Literal["search_document", "search_query"]
_clients: dict = {}
_clients_lock = threading.Lock()   # boto3 is not safe to set up from several threads at once


def _client(name: str, make):
    """One client per provider for the whole process, made on first use."""
    with _clients_lock:
        if name not in _clients:
            _clients[name] = make()
        return _clients[name]


def providers() -> list[tuple[str, str]]:
    """Every configured (provider, model id), in order of preference, at most one per slot."""
    load_dotenv(config.ENV_FILE)
    found = []
    bedrock_model = os.environ.get("BEDROCK_EMBEDDING_MODEL", "").strip()
    if bedrock_model:
        found.append(("bedrock", bedrock_model))
    if os.environ.get("VOYAGE_API_KEY", "").strip():
        found.append(("voyage", os.environ.get("VOYAGE_EMBEDDING_MODEL", "").strip() or DEFAULT_VOYAGE_MODEL))
    if not found:
        raise RuntimeError("No embedding model configured. In .env, set BEDROCK_EMBEDDING_MODEL "
                           "(Cohere on Amazon Bedrock) or VOYAGE_API_KEY (Voyage AI); see .env.example.")
    return found[:len(SLOTS)]


def provider() -> tuple[str, str]:
    """The preferred (provider, model id)."""
    return providers()[0]


def tags() -> list[str]:
    """Labels of every configured model, in order, e.g. ['bedrock:cohere.embed-v4:0', 'voyage:voyage-4']."""
    return [f"{name}:{model_id}" for name, model_id in providers()]


def model_tag() -> str:
    """The label of the preferred model, stored with its vectors."""
    return tags()[0]


def slot(tag: str) -> tuple[str, str, str]:
    """(vector property, model property, index name suffix) where a configured model's vectors live."""
    return SLOTS[tags().index(tag)]


def _cohere(texts: list[str], kind: Kind, model_id: str) -> list[list[float]]:
    import boto3
    client = _client("bedrock", lambda: boto3.client(
        "bedrock-runtime", region_name=os.environ.get("AWS_REGION", "us-east-1")))
    vectors = []
    for start in range(0, len(texts), COHERE_BATCH):
        body = {"texts": texts[start:start + COHERE_BATCH], "input_type": kind,
                "embedding_types": ["float"], "output_dimension": DIMENSIONS}
        response = client.invoke_model(modelId=model_id, body=json.dumps(body))
        vectors += json.loads(response["body"].read())["embeddings"]["float"]
    return vectors


def estimated_tokens(text: str) -> int:
    """A safe upper guess of Voyage's token count. Ordinary English is about 4 characters a token, but
    OCR'd tables full of codes and amounts ("BVC231 41503 2,500.00") split into far more: guessing 3
    characters a token let a batch of S20 chunks exceed the 10,000-token minute on 4 November."""
    return len(text) // 2 + 1


def _voyage_batches(texts: list[str]) -> list[list[str]]:
    """Batches of at most VOYAGE_BATCH texts and VOYAGE_BATCH_TOKENS estimated tokens, so one request
    fits an account on Voyage's free limits (10,000 tokens a minute) even for code-heavy text."""
    batches, current, size = [], [], 0
    for text in texts:
        tokens = estimated_tokens(text)
        if current and (len(current) >= VOYAGE_BATCH or size + tokens > VOYAGE_BATCH_TOKENS):
            batches.append(current)
            current, size = [], 0
        current.append(text)
        size += tokens
    return batches + [current] if current else batches


def _voyage(texts: list[str], kind: Kind, model_id: str) -> list[list[float]]:
    """Embed with Voyage. Building the store ('search_document') is paced for the free limits: when
    Voyage says the minute's allowance is used up, wait a minute and send the batch again. A search
    question is never kept waiting like that; it follows the failover rules instead (fallback.py)."""
    import voyageai
    client = _client("voyage", lambda: voyageai.Client(api_key=os.environ["VOYAGE_API_KEY"]))
    input_type = "document" if kind == "search_document" else "query"
    vectors = []
    for batch in _voyage_batches(texts):
        for waited in range(VOYAGE_RATE_LIMIT_RETRIES + 1):
            try:
                result = client.embed(batch, model=model_id, input_type=input_type, output_dimension=DIMENSIONS)
                break
            except Exception as error:
                if kind != "search_document" or type(error).__name__ != "RateLimitError" \
                        or waited == VOYAGE_RATE_LIMIT_RETRIES:
                    raise
                time.sleep(VOYAGE_RATE_LIMIT_WAIT)
        vectors += result.embeddings
    return vectors


def embed(texts: list[str], kind: Kind, tag: str | None = None) -> list[list[float]]:
    """Embed texts with one model (the preferred one unless `tag` names another configured one);
    use 'search_document' for chunks and 'search_query' for questions."""
    found = dict(zip(tags(), providers(), strict=True))
    name, model_id = found[tag or model_tag()]
    return (_cohere if name == "bedrock" else _voyage)(texts, kind, model_id)


def embed_query(query: str) -> tuple[str, list[float]]:
    """Embed a question with the first model that answers; returns (model tag, vector). The same rules
    as the language model (fallback.py): a temporary problem is retried up to 3 times, an access
    problem on Bedrock first checks the AWS login, and a model given up is skipped for a few minutes."""
    from .aws import login_works
    order = in_order(tags())
    for position, tag in enumerate(order):
        check = login_works if tag.startswith("bedrock:") else None
        attempt = 0
        while True:
            attempt += 1
            try:
                [vector] = embed([query], "search_query", tag)
                mark_up(tag)
                return tag, vector
            except Exception as error:
                if not is_unavailable(error):
                    raise
                wait = attempt_wait(tag, error, attempt, check)
                if wait is not None:
                    time.sleep(wait)
                    continue
                if position == len(order) - 1:
                    raise
                mark_down(tag, error)
                break
    raise RuntimeError("unreachable")
