"""Load the reviewed graph (knowledge/graph/graph.json) into Neo4j AuraDB.

Run build_knowledge/step5_check_graph.py first: it validates the sketch and writes graph.json.

The load is repeatable. Nodes and relationships are merged on their ids, properties are
refreshed, and anything from an earlier load that is no longer in graph.json is removed.
Only nodes with this project's five labels are touched.

Usage:
  python build_knowledge/step6_load_graph.py
"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.connections.database import connect  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GRAPH_FILE = config.GRAPH_DIR / "graph.json"
LABELS = ("BusinessType", "Requirement", "Regulator", "RequiredDocument", "State")
REL_TYPES = ("REQUIRES", "DEPENDS_ON", "ISSUED_BY", "NEEDS_DOCUMENT", "APPLIES_IN")


def main() -> None:
    graph = json.loads(GRAPH_FILE.read_text(encoding="utf-8"))
    driver, database = connect()
    with driver:
        def run(query, **params):
            return driver.execute_query(query, params, database_=database).records

        for label in LABELS:
            run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE")

        for label in LABELS:
            rows = [{k: v for k, v in node.items() if k != "label"} for node in graph["nodes"] if node["label"] == label]
            run(f"UNWIND $rows AS row MERGE (n:{label} {{id: row.id}}) SET n += row", rows=rows)
            run(f"MATCH (n:{label}) WHERE NOT n.id IN $ids DETACH DELETE n", ids=[r["id"] for r in rows])

        for rel in REL_TYPES:
            rows = [{"from": e["from"], "to": e["to"],
                     "props": {k: e[k] for k in ("source", "group", "condition", "when", "note", "note_source", "reason")
                               if e.get(k)}}
                    for e in graph["edges"] if e["type"] == rel]
            # remove relationships of this type that are no longer in the graph, then merge the rest
            run(f"""MATCH (a)-[r:{rel}]->(b)
                    WHERE NOT [a.id, b.id] IN [row IN $rows | [row.from, row.to]]
                    DELETE r""", rows=rows)
            run(f"""UNWIND $rows AS row
                    MATCH (a {{id: row.from}}), (b {{id: row.to}})
                    MERGE (a)-[r:{rel}]->(b)
                    SET r = row.props""", rows=rows)

        nodes = {r["label"]: r["n"] for r in run("MATCH (n) WHERE labels(n)[0] IN $labels "
                                                 "RETURN labels(n)[0] AS label, count(*) AS n", labels=list(LABELS))}
        rels = {r["type"]: r["n"] for r in run("MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n")}

    expected_nodes = Counter(node["label"] for node in graph["nodes"])
    expected_rels = Counter(edge["type"] for edge in graph["edges"])
    print(f"{'':18}{'in Neo4j':>10}{'expected':>10}")
    ok = True
    for name, expected in list(expected_nodes.items()) + list(expected_rels.items()):
        actual = nodes.get(name, rels.get(name, 0))
        ok &= actual == expected
        print(f"{name:18}{actual:>10}{expected:>10}{'' if actual == expected else '  MISMATCH'}")
    print(f"\nTotal: {sum(nodes.values())} nodes, {sum(rels.values())} relationships")
    if not ok:
        sys.exit("Counts in Neo4j do not match graph.json")
    print("Loaded and verified.")


if __name__ == "__main__":
    main()
