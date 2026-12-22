"""Following a summary's citation into the official documents, and searching them (plan step 5).

Free: a fake Neo4j driver and fake embeddings, no network.
"""

from types import SimpleNamespace

import pytest

from src.agent.agent import SYSTEM_PROMPT
from src.agent.tools import ALL_TOOLS
from src.connections import embeddings, fallback
from src.logic import official_documents, search

S4_PAGE_8 = {"id": "S4#009", "source": "S4", "regulator": "NAFDAC",
             "title": "Guidelines for production inspection", "url": "https://nafdac.gov.ng/...",
             "date_read": "2026-10-23", "section": "5. Inspection > 5.1 Facility inspection",
             "pages": [8, 9], "kind": "text", "ocr": False, "checked": False,
             "body": "The premises shall be inspected before registration ..."}


class FakeDriver:
    def __init__(self, nodes=(), models=None):
        self.nodes, self.models, self.queries = list(nodes), models or {}, []

    def execute_query(self, query, params=None, **_):
        self.queries.append((query, params or {}))
        for model_property, tag in self.models.items():
            if f"c.{model_property} AS model" in query:
                return SimpleNamespace(records=[{"model": tag}])
        if "SEARCH node IN" in query:
            return SimpleNamespace(records=[{"node": n, "score": 0.81} for n in self.nodes])
        return SimpleNamespace(records=[{"c": n} for n in self.nodes])


@pytest.fixture
def driver(monkeypatch):
    def use(nodes=(), models=None):
        fake = FakeDriver(nodes, models)
        monkeypatch.setattr(search, "_db", lambda: (fake, "neo4j"))
        monkeypatch.setattr(official_documents, "_db", lambda: (fake, "neo4j"))
        return fake
    return use


def test_following_a_citation_returns_that_page_marked_unchecked(driver):
    fake = driver([S4_PAGE_8])
    result = official_documents.read_official_source("s4", page=8)
    assert result["source"] == "S4" and result["passages"][0]["text"].startswith("The premises shall")
    assert result["passages"][0]["checked"] is False and result["passages"][0]["pages"] == [8, 9]
    assert "Never state an amount" in result["note"]
    query, params = fake.queries[0]
    assert "MATCH (c:SourceChunk {source: $source})" in query and "$page IN c.pages" in query
    assert params["source"] == "S4" and params["page"] == 8


def test_web_pages_are_followed_by_section(driver):
    fake = driver([S4_PAGE_8])
    official_documents.read_official_source("S9", section="e-TCC")
    assert fake.queries[0][1]["section"] == "e-TCC" and fake.queries[0][1]["page"] is None


def test_unclear_citations_get_a_plain_message(driver):
    driver([])
    assert "not a source id" in official_documents.read_official_source("NAFDAC", page=2)["error"]
    assert "Give the page" in official_documents.read_official_source("S4")["error"]
    empty = official_documents.read_official_source("S4", page=99)
    assert empty["passages"] == [] and "search_official_documents" in empty["message"]


def test_document_search_uses_the_document_index_and_filters_by_source(driver, monkeypatch):
    fallback._down_until.clear()
    monkeypatch.setattr(embeddings, "embed_query", lambda q: ("bedrock:cohere.embed-v4:0", [0.1] * 4))
    monkeypatch.setattr(search, "embed_query", lambda q: ("bedrock:cohere.embed-v4:0", [0.1] * 4))
    monkeypatch.setattr(search, "slot", lambda tag: ("embedding", "embedding_model", "embedding"))
    fake = driver([S4_PAGE_8], models={"embedding_model": "bedrock:cohere.embed-v4:0"})
    result = official_documents.search_official_documents("What happens at an inspection?", source="s4")
    assert result["passages"][0]["source"] == "S4" and result["passages"][0]["score"] == 0.81
    assert "body" not in result["passages"][0] and result["passages"][0]["text"].startswith("The premises")
    assert "Never state an amount" in result["note"]
    search_query, params = next(q for q in fake.queries if "SEARCH node IN" in q[0])
    assert "MATCH (node:SourceChunk)" in search_query and "VECTOR INDEX source_chunk_embedding FOR" in search_query
    assert params["field"] == "source" and params["value"] == "S4"


def test_the_summary_search_is_unchanged(driver, monkeypatch):
    monkeypatch.setattr(search, "embed_query", lambda q: ("bedrock:cohere.embed-v4:0", [0.1] * 4))
    monkeypatch.setattr(search, "slot", lambda tag: ("embedding", "embedding_model", "embedding"))
    fake = driver([], models={"embedding_model": "bedrock:cohere.embed-v4:0"})
    search.vector_search("NDPC fee", doc="05_ndpc_data_protection_registration.md")
    search_query, params = next(q for q in fake.queries if "SEARCH node IN" in q[0])
    assert "MATCH (node:Chunk)" in search_query and "VECTOR INDEX chunk_embedding FOR" in search_query
    assert params["field"] == "doc" and params["value"] == "05_ndpc_data_protection_registration.md"


def test_the_agent_has_both_tools_and_is_told_summaries_first():
    names = {t.tool_name for t in ALL_TOOLS}
    assert {"read_official_source", "search_official_documents", "vector_search"} <= names
    assert len(ALL_TOOLS) == 18
    assert "use it first for details" in SYSTEM_PROMPT and "read_official_source" in SYSTEM_PROMPT
    assert "take every amount, fee, penalty and deadline from look_up_fees or the summaries" in SYSTEM_PROMPT
