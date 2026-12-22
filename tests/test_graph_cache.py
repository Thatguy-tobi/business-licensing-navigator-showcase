"""The graph query cache: one round trip per distinct query, the same records back, refreshed in time.

Uses a fake database driver, so no Neo4j call is made.

Run:  python -m pytest tests/test_graph_cache.py -v
"""

from types import SimpleNamespace

import pytest

from src.logic import graph


@pytest.fixture
def fake_db(monkeypatch):
    calls = []

    def execute_query(cypher, params, database_=None):
        calls.append((cypher, dict(params)))
        return SimpleNamespace(records=[{"answer": len(calls), **params}])

    monkeypatch.setattr(graph, "shared", lambda: (SimpleNamespace(execute_query=execute_query), "neo4j"))
    graph.clear_cache()
    yield calls
    graph.clear_cache()


def test_the_same_query_reaches_the_database_once(fake_db):
    first = graph._query("RETURN $x AS x", x=1)
    again = graph._query("RETURN $x AS x", x=1)
    assert again is first and len(fake_db) == 1


def test_different_parameters_or_queries_are_separate(fake_db):
    graph._query("RETURN $x AS x", x=1)
    graph._query("RETURN $x AS x", x=2)
    graph._query("RETURN 1")
    graph._query("MATCH (b) WHERE b.id IN $bts RETURN b", bts=["bt_online_store", "bt_packaged_drinks"])
    graph._query("MATCH (b) WHERE b.id IN $bts RETURN b", bts=["bt_packaged_drinks", "bt_online_store"])   # order matters
    assert len(fake_db) == 5


def test_expired_answers_are_dropped_once_the_cache_is_full(fake_db, monkeypatch):
    monkeypatch.setattr(graph, "CACHE_PRUNE_AT", 3)
    for x in range(3):
        graph._query("RETURN $x", x=x)
    monkeypatch.setattr(graph, "CACHE_SECONDS", 0)          # everything stored so far has expired
    graph._query("RETURN $x", x=99)
    assert len(graph._cache) == 1                            # only the new answer is left


def test_answers_expire_and_can_be_cleared(fake_db, monkeypatch):
    graph._query("RETURN 1")
    monkeypatch.setattr(graph, "CACHE_SECONDS", 0)
    graph._query("RETURN 1")
    assert len(fake_db) == 2
    monkeypatch.setattr(graph, "CACHE_SECONDS", 600)
    graph._query("RETURN 1")                   # the fresh answer from the line above is reused
    assert len(fake_db) == 2
    graph.clear_cache()
    graph._query("RETURN 1")
    assert len(fake_db) == 3
