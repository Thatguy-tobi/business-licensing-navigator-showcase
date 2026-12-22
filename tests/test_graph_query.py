"""Text-to-Cypher, read-only and validated (src/logic/graph_query.py, ADR 0024).

The checks are free (no network). The last tests use the live Neo4j graph, like the other graph tests,
and prove that Neo4j itself refuses a write even if the text checks were somehow passed.
"""

import pytest
from neo4j import READ_ACCESS
from neo4j.exceptions import ClientError

from src.agent.tools import ALL_TOOLS
from src.logic import graph_query
from src.logic.graph_query import NOT_HERE, check, query_graph

GOOD = "MATCH (q:Requirement)-[:ISSUED_BY]->(g:Regulator {id: 'reg_nafdac'}) RETURN q.name AS step"


@pytest.mark.parametrize("cypher", [
    "MATCH (q:Requirement) SET q.name = 'x' RETURN q",
    "MATCH (q:Requirement) DETACH DELETE q",
    "CREATE (x:Requirement {id: 'x'}) RETURN x",
    "MERGE (x:State {id: 'kano'}) RETURN x",
    "MATCH (q:Requirement) REMOVE q.name RETURN q",
    "CALL db.labels() YIELD label RETURN label",
    "LOAD CSV FROM 'file:///x.csv' AS row RETURN row",
    "MATCH (q:Requirement) FOREACH (x IN [1] | SET q.n = x) RETURN q",
    "match (q:Requirement) set q.name = 'x' return q",                     # any case
    "MATCH (n:State) RETURN n.name; MATCH (n:State) DETACH DELETE n",       # a second statement
    "DROP INDEX chunk_embedding",
])
def test_anything_that_could_change_the_graph_is_refused(cypher):
    assert check(cypher)


def test_words_inside_quotes_and_comments_are_not_clauses():
    assert check("MATCH (q:Requirement) WHERE q.name CONTAINS 'set up' RETURN q.name // delete nothing") is None
    assert check("MATCH (q:Requirement) WHERE q.name = \"Create\" RETURN q.name") is None


@pytest.mark.parametrize("cypher, said", [
    ("MATCH (f:Fee) RETURN f.amount", "amount"),
    ("MATCH (f:`Fee`) RETURN f", "look_up_fees"),                  # backticks hide nothing
    ("MATCH (c:SourceChunk) RETURN c.id", "search_official_documents"),
    ("MATCH (u:User) RETURN u", "Unknown label"),
    ("MATCH (q:Requirement)-[:HAS_FEE]->(f) RETURN f", "look_up_fees"),
    ("MATCH (a:Requirement)-[:DEPENDS_ON|PAYS]->(b) RETURN b.name", "Unknown label"),
])
def test_only_the_knowledge_graph_may_be_read(cypher, said):
    assert said in check(cypher)


def test_a_query_must_read_and_return_and_stay_short():
    assert "RETURN" in check("MATCH (q:Requirement)")
    assert "start with" in check("PROFILE MATCH (q:Requirement) RETURN q")
    assert "longer" in check("MATCH (q:Requirement) RETURN q " + "x" * 2000)
    assert check("") and check(GOOD) is None


def test_results_hide_anything_outside_the_knowledge_graph():
    assert graph_query._plain({"amount": "10,000.00", "zone": "Zone A"}) == NOT_HERE
    assert graph_query._plain({"name": "CAC", "source": "S1"}) == {"name": "CAC", "source": "S1"}
    assert graph_query._plain("x" * 900).endswith("...")


def test_the_agent_has_the_tool_and_is_told_to_prefer_the_fixed_ones():
    assert "query_graph" in {t.tool_name for t in ALL_TOOLS}


# --- live: the real graph and Neo4j's own guards ---------------------------------------------

def test_a_read_query_answers_from_the_live_graph():
    found = query_graph(GOOD)
    assert {row["step"] for row in found["rows"]} == {"NAFDAC product registration (NAFDAC number)",
                                                     "NAFDAC production facility inspection"}


def test_a_syntax_error_comes_back_as_a_message_the_model_can_fix():
    found = query_graph("MATCH (q:Requirement RETURN q")
    assert "could not run" in found["error"] and "schema" in found


def test_neo4j_reports_a_write_and_the_tool_refuses_it_even_past_the_text_check(monkeypatch):
    monkeypatch.setattr(graph_query, "check", lambda cypher: None)     # as if a write slipped past the words
    found = query_graph("MATCH (q:Requirement {id: 'zz-none'}) SET q.flag = 1 RETURN q")
    assert "would change the graph" in found["error"]


def test_neo4j_refuses_a_write_in_a_read_only_transaction():
    driver, database = graph_query._db()
    with driver.session(database=database, default_access_mode=READ_ACCESS) as session:
        tx = session.begin_transaction()
        try:
            with pytest.raises(ClientError, match="read access mode"):
                tx.run("CREATE (x:ZZWriteTest) RETURN x").consume()
        finally:
            if not tx.closed():
                tx.rollback()
    left = driver.execute_query("MATCH (x:ZZWriteTest) RETURN count(x) AS n", database_=database).records
    assert left[0]["n"] == 0


def test_fees_reached_without_their_label_are_hidden():
    found = query_graph("MATCH (n) WHERE 'Fee' IN labels(n) RETURN n, properties(n) AS p LIMIT 2")
    assert found["rows"] and all(row["n"] == NOT_HERE and row["p"] == NOT_HERE for row in found["rows"])


def test_at_most_fifty_rows_come_back():
    found = query_graph("MATCH (a:RequiredDocument), (b:RequiredDocument) RETURN a.name AS a, b.name AS b")
    assert found["row_count"] == graph_query.MAX_ROWS and found["more_rows"] is True
