"""Embedding provider switch (Cohere on Bedrock / Voyage AI), tested without network calls.

Run:  python -m pytest tests -v
"""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.connections import embeddings  # noqa: E402
from src.logic import search as search_module  # noqa: E402


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    monkeypatch.setattr(embeddings, "load_dotenv", lambda *a, **k: None)   # ignore the real .env
    for name in ("BEDROCK_EMBEDDING_MODEL", "VOYAGE_API_KEY", "VOYAGE_EMBEDDING_MODEL"):
        monkeypatch.delenv(name, raising=False)
    embeddings._clients.clear()


def test_bedrock_line_wins(monkeypatch):
    monkeypatch.setenv("BEDROCK_EMBEDDING_MODEL", "cohere.embed-v4:0")
    monkeypatch.setenv("VOYAGE_API_KEY", "pa-test")
    assert embeddings.model_tag() == "bedrock:cohere.embed-v4:0"


def test_voyage_takes_over_when_bedrock_is_commented_out(monkeypatch):
    monkeypatch.setenv("VOYAGE_API_KEY", "pa-test")
    assert embeddings.model_tag() == "voyage:voyage-4"
    monkeypatch.setenv("VOYAGE_EMBEDDING_MODEL", "voyage-4-lite")
    assert embeddings.model_tag() == "voyage:voyage-4-lite"


def test_nothing_configured_explains_what_to_set():
    with pytest.raises(RuntimeError, match="BEDROCK_EMBEDDING_MODEL.*VOYAGE_API_KEY"):
        embeddings.model_tag()


def test_voyage_is_called_with_the_right_types_sizes_and_batches(monkeypatch):
    calls = []

    class FakeVoyage:
        def __init__(self, api_key):
            assert api_key == "pa-test"

        def embed(self, texts, model, input_type, output_dimension):
            calls.append((len(texts), model, input_type, output_dimension))
            return SimpleNamespace(embeddings=[[0.1] * output_dimension for _ in texts])

    monkeypatch.setitem(sys.modules, "voyageai", SimpleNamespace(Client=FakeVoyage))
    monkeypatch.setenv("VOYAGE_API_KEY", "pa-test")
    documents = embeddings.embed([f"chunk {i}" for i in range(200)], "search_document")
    question = embeddings.embed(["How long NAFDAC go take?"], "search_query")
    assert len(documents) == 200 and len(documents[0]) == embeddings.DIMENSIONS and len(question) == 1
    assert calls == [(128, "voyage-4", "document", 1024), (72, "voyage-4", "document", 1024),
                     (1, "voyage-4", "query", 1024)]


def fake_voyage(monkeypatch, fails: bool = False):
    class FakeVoyage:
        def __init__(self, api_key):
            pass

        def embed(self, texts, model, input_type, output_dimension):
            if fails:
                raise type("ServerError", (Exception,), {})("Voyage is down")
            return SimpleNamespace(embeddings=[[0.2] * output_dimension for _ in texts])

    monkeypatch.setitem(sys.modules, "voyageai", SimpleNamespace(Client=FakeVoyage))


class FakeDriver:
    """Answers the stored-model check with `stored` and records every query it is sent."""

    def __init__(self, stored: dict[str, str]):
        self.stored, self.queries = stored, []

    def execute_query(self, query, params=None, **_):
        self.queries.append(query)
        for model_property, tag in self.stored.items():
            if f"c.{model_property} AS model" in query:
                return SimpleNamespace(records=[{"model": tag}])
        return SimpleNamespace(records=[])


@pytest.fixture
def no_cooldowns(monkeypatch):
    from src.connections import fallback
    fallback._down_until.clear()
    monkeypatch.setattr(fallback, "WAITS", (0.0, 0.0))     # the real waits are 2 and 4 seconds
    yield
    fallback._down_until.clear()


def test_search_refuses_chunks_from_another_model(monkeypatch, no_cooldowns):
    fake_voyage(monkeypatch)
    driver = FakeDriver({"embedding_model": "bedrock:cohere.embed-v4:0"})
    monkeypatch.setattr(search_module, "_db", lambda: (driver, "neo4j"))
    monkeypatch.setenv("VOYAGE_API_KEY", "pa-test")          # switched to Voyage only, store not rebuilt
    result = search_module.vector_search("NDPC fee")
    assert "error" in result and "step7_build_search_index" in result["error"]


def test_search_fails_over_to_the_voyage_index_when_cohere_is_down(monkeypatch, no_cooldowns):
    """Cohere on Bedrock is unavailable: the question is embedded by Voyage and searched in Voyage's
    own index (embedding_backup), never in Cohere's, whose vectors cannot be compared with it."""
    from botocore.exceptions import ClientError
    monkeypatch.setenv("BEDROCK_EMBEDDING_MODEL", "cohere.embed-v4:0")
    monkeypatch.setenv("VOYAGE_API_KEY", "pa-test")
    fake_voyage(monkeypatch)
    down = ClientError({"Error": {"Code": "ServiceUnavailableException", "Message": "down"}}, "InvokeModel")
    tries = []

    def cohere_down(*args, **kwargs):
        tries.append(1)
        raise down

    monkeypatch.setattr(embeddings, "_cohere", cohere_down)
    driver = FakeDriver({"embedding_model": "bedrock:cohere.embed-v4:0", "embedding_backup_model": "voyage:voyage-4"})
    monkeypatch.setattr(search_module, "_db", lambda: (driver, "neo4j"))
    assert search_module.vector_search("NDPC fee") == []
    assert any("VECTOR INDEX chunk_embedding_backup" in q for q in driver.queries)
    assert not any("VECTOR INDEX chunk_embedding FOR" in q for q in driver.queries)
    assert len(tries) == 3                                    # Cohere was tried three times first


def test_search_says_so_when_no_embedding_service_answers(monkeypatch, no_cooldowns):
    monkeypatch.setenv("VOYAGE_API_KEY", "pa-test")
    fake_voyage(monkeypatch, fails=True)
    monkeypatch.setattr(search_module, "_db", lambda: pytest.fail("the store is not needed"))
    result = search_module.vector_search("NDPC fee")
    assert result == {"error": "No embedding service is reachable right now. Tell the user you cannot look up "
                               "document details right now, and offer a human adviser."}


def test_each_configured_model_has_its_own_slot(monkeypatch):
    monkeypatch.setenv("BEDROCK_EMBEDDING_MODEL", "cohere.embed-v4:0")
    monkeypatch.setenv("VOYAGE_API_KEY", "pa-test")
    assert embeddings.tags() == ["bedrock:cohere.embed-v4:0", "voyage:voyage-4"]
    assert embeddings.slot("bedrock:cohere.embed-v4:0") == ("embedding", "embedding_model", "embedding")
    assert embeddings.slot("voyage:voyage-4") == ("embedding_backup", "embedding_backup_model", "embedding_backup")


def test_voyage_batches_fit_the_free_limit_of_10000_tokens_a_minute():
    texts = ["x" * 1800] * 95                       # like the summary chunks: up to 1,800 characters
    batches = embeddings._voyage_batches(texts)
    assert sum(len(b) for b in batches) == 95
    assert all(sum(map(embeddings.estimated_tokens, batch)) <= embeddings.VOYAGE_BATCH_TOKENS for batch in batches)
    # the guess stays on the safe side for code-heavy OCR text: 2 characters a token, not 3 or 4
    assert embeddings.estimated_tokens("BVC231 41503 2,500.00") >= len("BVC231 41503 2,500.00") // 2


def test_building_waits_out_voyages_rate_limit_but_a_search_question_does_not(monkeypatch):
    calls = []

    class RateLimitError(Exception):
        pass

    class FakeVoyage:
        def __init__(self, api_key):
            self.limited = True

        def embed(self, texts, model, input_type, output_dimension):
            calls.append(input_type)
            if self.limited:
                self.limited = False
                raise RateLimitError("3 RPM and 10K TPM without a payment method")
            return SimpleNamespace(embeddings=[[0.3] * output_dimension for _ in texts])

    monkeypatch.setitem(sys.modules, "voyageai", SimpleNamespace(Client=FakeVoyage))
    monkeypatch.setattr(embeddings, "VOYAGE_RATE_LIMIT_WAIT", 0)
    monkeypatch.setenv("VOYAGE_API_KEY", "pa-test")
    assert len(embeddings.embed(["chunk"], "search_document")) == 1       # waited, then sent again
    assert calls == ["document", "document"]
    embeddings._clients.clear()
    with pytest.raises(RateLimitError):                                    # a question is not kept waiting
        embeddings.embed(["NDPC fee?"], "search_query")


def test_a_provider_client_is_made_once_not_on_every_search(monkeypatch):
    embeddings._clients.clear()
    made = []
    assert embeddings._client("x", lambda: made.append(1) or "client") == "client"
    assert embeddings._client("x", lambda: made.append(1) or "other") == "client" and made == [1]
    embeddings._clients.clear()
