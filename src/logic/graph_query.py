"""Read-only graph queries the model writes itself (text-to-Cypher), checked before they run.

The fixed tools in graph.py answer the questions founders usually ask (what do I need, in what order,
why). This one is for the rest, such as "which steps does NAFDAC handle across all three businesses?"
or "which documents are needed by more than one step?": the model writes a Cypher query, and it runs
only if every check passes (ADR 0024):

1. Words: no clause or procedure that could change anything (CREATE, MERGE, SET, DELETE, REMOVE,
   DROP, CALL, LOAD CSV, FOREACH...), looked for with quoted text and comments left out, and one
   statement only. It must start by reading (MATCH, OPTIONAL MATCH, WITH, UNWIND, RETURN) and return
   something.
2. Schema: only the knowledge graph's own labels and relationships. Fees, summary passages and official
   documents are refused: amounts come only from look_up_fees, and text search from its own tools.
3. Neo4j's own check: the query is first sent with EXPLAIN, which plans it without running it; Neo4j
   reports whether it reads or writes, and anything but "read only" is refused. A syntax error comes
   back to the model as a plain message, so it can correct the query.
4. Running: inside a read-only transaction (Neo4j itself rejects a write there), with a time limit,
   and at most MAX_ROWS rows are read; vectors and very long values are left out of the result.

The free AuraDB tier cannot create a read-only database user, so these checks in code are the guard.
"""

import json
import re

from neo4j import READ_ACCESS, unit_of_work
from neo4j.exceptions import ClientError
from neo4j.graph import Node, Path, Relationship

from ..connections.database import shared

LABELS = {"BusinessType", "Requirement", "Regulator", "RequiredDocument", "State"}
RELATIONSHIPS = {"REQUIRES", "DEPENDS_ON", "ISSUED_BY", "NEEDS_DOCUMENT", "APPLIES_IN"}
ELSEWHERE = {"Fee": "look_up_fees", "HAS_FEE": "look_up_fees", "Chunk": "vector_search",
             "SourceChunk": "search_official_documents or read_official_source"}
WRITES = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD|CALL|FOREACH|USE|ALTER|GRANT|DENY|"
                    r"REVOKE|RENAME|START|STOP|TERMINATE|SHOW|FINISH|apoc|dbms)\b", re.IGNORECASE)
# properties of fees, passages and documents: a query that reaches those nodes without naming their label
# (MATCH (n) WHERE 'Fee' IN labels(n)) still may not read them, and its results hide them
HIDDEN_KEYS = {"amount", "currency", "zone", "applies_to", "paid_for", "quote", "body", "text", "section",
               "pages", "citations", "checked", "ocr", "embedding", "embedding_model", "embedding_backup",
               "embedding_backup_model"}
HIDDEN_PROPERTY = re.compile(r"\.\s*(" + "|".join(sorted(HIDDEN_KEYS)) + r")\b", re.IGNORECASE)
NOT_HERE = "(not part of the knowledge graph)"
READS_FIRST = re.compile(r"^\s*(OPTIONAL\s+MATCH|MATCH|WITH|UNWIND|RETURN)\b", re.IGNORECASE)
MAX_CHARS = 2000
MAX_ROWS = 50
MAX_RESULT_CHARS = 12000
TIMEOUT_SECONDS = 5.0

SCHEMA = """Nodes (all have id and name):
  (:BusinessType)  bt_packaged_drinks, bt_online_store, bt_retail_pharmacy
  (:Requirement)   a registration or licence; also doc, source, scope ("national" or "state"),
                   recurring (true for renewals), prerequisites_stated (false only when the sources do not
                   say what comes first; when it is missing or true, they do)
  (:Regulator)     e.g. reg_cac, reg_nafdac, reg_pcn, reg_ndpc, reg_lirs, reg_oyo_trade
  (:RequiredDocument)
  (:State)         Lagos, Oyo
Relationships (all have source, the citation):
  (:BusinessType)-[:REQUIRES {condition, when, group, note}]->(:Requirement)
  (:Requirement)-[:DEPENDS_ON {reason, group}]->(:Requirement)      the second must be done first
  (:Requirement)-[:ISSUED_BY]->(:Regulator)
  (:Requirement)-[:NEEDS_DOCUMENT]->(:RequiredDocument)
  (:Requirement)-[:APPLIES_IN]->(:State)"""


def _skeleton(cypher: str) -> str:
    """The query with comments, quoted text and backticked names blanked, so a word inside a string
    ("Set up the shop") is not mistaken for a clause."""
    text = re.sub(r"//[^\n]*|/\*.*?\*/", " ", cypher, flags=re.S)
    text = re.sub(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", "''", text)
    # a backticked name is still a name: (n:`Fee`) must be checked like (n:Fee)
    return re.sub(r"`([^`]*)`", lambda m: re.sub(r"\W", "_", m.group(1)) or "_", text)


def _names(skeleton: str) -> set[str]:
    """Every label and relationship type the query names: (n:Label), [r:TYPE|OTHER*1..3]."""
    no_maps = re.sub(r"\{[^{}]*\}", " ", skeleton)      # {name: 'x'} and map projections are not labels
    names = set()
    for chain in re.findall(r"(?<!:):\s*([A-Za-z_]\w*(?:\s*[|&]\s*:?\s*[A-Za-z_]\w*)*)", no_maps):
        names |= {name.strip(" :") for name in re.split(r"[|&]", chain)}
    return names


def check(cypher: str) -> str | None:
    """Why the query may not run, or None when it passes the checks made before Neo4j sees it."""
    if not cypher or not cypher.strip():
        return "The query is empty."
    if len(cypher) > MAX_CHARS:
        return f"The query is longer than {MAX_CHARS} characters. Ask something simpler."
    skeleton = _skeleton(cypher).strip().rstrip(";")
    if ";" in skeleton:
        return "Send one query only, without semicolons."
    write = WRITES.search(skeleton)
    if write:
        return f"Refused: {write.group(1).upper()} is not allowed. This tool only reads the graph."
    if not READS_FIRST.match(skeleton):
        return "The query must start with MATCH, OPTIONAL MATCH, WITH, UNWIND or RETURN."
    if not re.search(r"\bRETURN\b", skeleton, re.IGNORECASE):
        return "The query must RETURN something."
    hidden = HIDDEN_PROPERTY.search(skeleton)
    if hidden:
        return (f"Refused: .{hidden.group(1)} belongs to fees or documents, not the knowledge graph; use "
                "look_up_fees for amounts and the search tools for text.")
    for name in sorted(_names(skeleton)):
        if name in ELSEWHERE:
            return f"Refused: {name} is not available here; use {ELSEWHERE[name]}."
        if name not in LABELS | RELATIONSHIPS:
            return (f"Unknown label or relationship '{name}'. Use only: {', '.join(sorted(LABELS))}; "
                    f"{', '.join(sorted(RELATIONSHIPS))}.")
    return None


def _plain(value):
    """Neo4j values as plain JSON: nodes and relationships as their properties, never vectors."""
    if isinstance(value, Node):
        if not set(value.labels) <= LABELS:
            return NOT_HERE
        return {"labels": sorted(value.labels), **{k: _plain(v) for k, v in value.items()}}
    if isinstance(value, Relationship):
        if value.type not in RELATIONSHIPS:
            return NOT_HERE
        return {"type": value.type, **{k: _plain(v) for k, v in value.items()}}
    if isinstance(value, Path):
        return [node.get("name", node.get("id")) if set(node.labels) <= LABELS else NOT_HERE for node in value.nodes]
    if isinstance(value, list):
        return [_plain(v) for v in value[:MAX_ROWS]]
    if isinstance(value, dict):
        if HIDDEN_KEYS & set(value):          # properties(n) of a fee or a passage
            return NOT_HERE
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + "..."
    return value


def _db():
    return shared()


def query_graph(cypher: str) -> dict:
    """Run a model-written, read-only Cypher query on the knowledge graph, after the checks above."""
    problem = check(cypher)
    if problem:
        return {"status": "refused", "error": problem, "schema": SCHEMA}
    driver, database = _db()

    @unit_of_work(timeout=TIMEOUT_SECONDS)
    def plan_then_run(tx):
        kind = tx.run("EXPLAIN " + cypher).consume().query_type
        if kind != "r":
            return {"status": "refused", "error": "Refused: Neo4j reports that this query would change the graph. This tool only reads."}
        result = tx.run(cypher)
        rows, more = [], False
        for record in result:
            if len(rows) == MAX_ROWS:
                more = True
                break
            rows.append({key: _plain(value) for key, value in record.items()})
        result.consume()
        return {"rows": rows, "more_rows": more}

    try:
        with driver.session(database=database, default_access_mode=READ_ACCESS) as session:
            found = session.execute_read(plan_then_run)
    except ClientError as error:   # a syntax error, an unknown function, a write refused by Neo4j, a timeout
        return {"status": "refused", "error": f"Neo4j could not run the query: {error.message[:300]}", "schema": SCHEMA}
    if "error" in found:
        return found
    text = json.dumps(found["rows"], ensure_ascii=False, default=str)
    if len(text) > MAX_RESULT_CHARS:
        return {"status": "refused", "error": "The result is too large. Return fewer columns (names, not whole nodes) or fewer rows."}
    return {"status": "found", "rows": found["rows"], "row_count": len(found["rows"]), "more_rows": found["more_rows"],
            "note": "From the knowledge graph. Cite with each Requirement's source; amounts are not here."}
