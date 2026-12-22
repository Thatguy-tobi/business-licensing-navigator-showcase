"""Validate the hand-drawn graph sketch and preview what the agent will do with it.

Reads knowledge/graph/sketch.yaml, expands it into nodes and edges, and checks that:
  - every node id is unique and every edge joins the right kinds of node
    (e.g. REQUIRES goes from a BusinessType to a Requirement);
  - every edge cites a source that exists, on a page that exists in the snapshot;
  - DEPENDS_ON has no cycles (otherwise no order of steps is possible);
  - every DEPENDS_ON and NEEDS_DOCUMENT edge is backed by its requirement's summary in knowledge/summaries/
    (the summary cites the same source section, or its parent or child section), and every
    REQUIRES edge is cited somewhere in knowledge/summaries/. The graph must never know a fact the documents
    don't, or the graph-vs-vector-only comparison would be unfair;
  - the graph meets the brief: at least 30 nodes and 60 relationships.

Then it prints the ordered checklist for each business type and the dependency chain
behind two key requirements, which is what plan_steps and explain_path will return.
The expanded graph is written to knowledge/graph/graph.json for loading into Neo4j.

Usage:
  python build_knowledge/step5_check_graph.py
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from step2_check_summaries import load_snapshot  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SKETCH_FILE = config.GRAPH_DIR / "sketch.yaml"
GRAPH_FILE = config.GRAPH_DIR / "graph.json"
SOURCES_FILE = config.SOURCES_FILE
DOCS_DIR = config.SUMMARIES

MIN_NODES, MIN_EDGES = 30, 60
EDGE_ENDPOINTS = {
    "REQUIRES": ("BusinessType", "Requirement"),
    "DEPENDS_ON": ("Requirement", "Requirement"),
    "ISSUED_BY": ("Requirement", "Regulator"),
    "NEEDS_DOCUMENT": ("Requirement", "RequiredDocument"),
    "APPLIES_IN": ("Requirement", "State"),
}


def expand(sketch: dict) -> tuple[list[dict], list[dict]]:
    nodes, edges = [], []

    def edge(kind, start, spec):
        edges.append({"type": kind, "from": start, **spec})

    for item in sketch["business_types"]:
        nodes.append({"id": item["id"], "label": "BusinessType", "name": item["name"]})
        for spec in item.get("requires", []):
            edge("REQUIRES", item["id"], spec)
    for item in sketch["states"]:
        nodes.append({"id": item["id"], "label": "State", "name": item["name"]})
    for item in sketch["regulators"]:
        nodes.append({"id": item["id"], "label": "Regulator", "name": item["name"]})
    for item in sketch["documents"]:
        nodes.append({"id": item["id"], "label": "RequiredDocument", "name": item["name"]})

    all_states = [state["id"] for state in sketch["states"]]
    for item in sketch["requirements"]:
        nodes.append({
            "id": item["id"], "label": "Requirement", "name": item["name"],
            "doc": item["doc"], "scope": item["scope"], "source": item["source"],
            "recurring": item.get("recurring", False),
            **({"prerequisites_stated": item["prerequisites_stated"]} if "prerequisites_stated" in item else {}),
        })
        for regulator in item["issued_by"]:
            edge("ISSUED_BY", item["id"], {"to": regulator, "source": item["source"]})
        # national requirements apply in every state we model
        states = item.get("applies_in", all_states if item["scope"] == "national" else [])
        for state in states:
            edge("APPLIES_IN", item["id"], {"to": state, "source": item["source"]})
        for spec in item.get("depends_on", []):
            edge("DEPENDS_ON", item["id"], spec)
        for spec in item.get("needs_documents", []):
            edge("NEEDS_DOCUMENT", item["id"], spec)

    return nodes, edges


def validate(nodes: list[dict], edges: list[dict]) -> list[str]:
    problems = []
    labels = {}
    for node in nodes:
        if node["id"] in labels:
            problems.append(f"duplicate node id {node['id']}")
        labels[node["id"]] = node["label"]
        if node["label"] == "Requirement" and not (DOCS_DIR / node["doc"]).exists():
            problems.append(f"{node['id']}: summary {node['doc']} does not exist")

    known_sources = {source["id"] for source in json.loads(SOURCES_FILE.read_text(encoding="utf-8"))}
    snapshots = {}
    for edge in edges:
        name = f"{edge['type']} {edge['from']} -> {edge['to']}"
        expected = EDGE_ENDPOINTS[edge["type"]]
        actual = (labels.get(edge["from"]), labels.get(edge["to"]))
        if actual != expected:
            problems.append(f"{name}: joins {actual}, expected {expected}")

        citation = edge.get("source", "")
        source_id = citation.split()[0] if citation else ""
        if source_id not in known_sources:
            problems.append(f"{name}: cites unknown source '{citation}'")
            continue
        pages = snapshots.setdefault(source_id, load_snapshot(source_id))
        if pages is None:
            problems.append(f"{name}: snapshot for {source_id} is missing")
        elif " p." in citation:
            page = int(citation.split(" p.")[1].split(",")[0])
            if page not in pages:
                problems.append(f"{name}: {source_id} has no page {page}")

    used = {edge["to"] for edge in edges} | {edge["from"] for edge in edges}
    for node in nodes:
        if node["id"] not in used:
            problems.append(f"{node['id']} ({node['label']}) is not connected to anything")

    # a missing DEPENDS_ON edge must say whether the summary names a starting point or is silent
    with_prerequisites = {edge["from"] for edge in edges if edge["type"] == "DEPENDS_ON"}
    for node in nodes:
        if node["label"] != "Requirement":
            continue
        if node["id"] in with_prerequisites and "prerequisites_stated" in node:
            problems.append(f"{node['id']}: has DEPENDS_ON edges, so prerequisites_stated is not needed")
        if node["id"] not in with_prerequisites and "prerequisites_stated" not in node and not node["recurring"]:
            problems.append(f"{node['id']}: no DEPENDS_ON edges; set prerequisites_stated (true: the summary "
                            "says it is a starting point, false: the summary does not say what comes first)")
    for edge in edges:
        if edge["type"] == "DEPENDS_ON" and not edge.get("reason", "").strip():
            problems.append(f"DEPENDS_ON {edge['from']} -> {edge['to']}: no reason")

    cycle = find_cycle(edges)
    if cycle:
        problems.append("DEPENDS_ON cycle: " + " -> ".join(cycle))
    problems += check_coverage(nodes, edges)
    return problems


def same_section(citation: str, tag: str) -> bool:
    """True when two citations name the same section, or one is a parent of the other.

    "S4 p.3, 4.1" covers "S4 p.3, 4.1.3"; "S6 p.8, 3.1" does not cover "S6 p.8, 2.5.1".
    """
    short, long = sorted((citation.strip(), tag.strip()), key=len)
    return long == short or (long.startswith(short) and long[len(short)] in ".,")


def check_coverage(nodes: list[dict], edges: list[dict]) -> list[str]:
    docs = {node["id"]: node["doc"] for node in nodes if node["label"] == "Requirement"}
    tags = {path.name: re.findall(r"\[(S\d+[^\]]*)\]", path.read_text(encoding="utf-8"))
            for path in DOCS_DIR.glob("*.md")}
    all_tags = [tag for found in tags.values() for tag in found]
    problems = []
    for edge in edges:
        if edge["type"] in ("DEPENDS_ON", "NEEDS_DOCUMENT"):
            doc = docs.get(edge["from"])
            available = tags.get(doc, [])
            where = doc
        elif edge["type"] == "REQUIRES":
            available, where = all_tags, "any summary"
        else:
            continue
        if not any(same_section(edge["source"], tag) for tag in available):
            problems.append(f"{edge['type']} {edge['from']} -> {edge['to']}: "
                            f"[{edge['source']}] is not cited in {where}")
    return problems


def dependencies(edges: list[dict]) -> dict[str, list[dict]]:
    deps = defaultdict(list)
    for edge in edges:
        if edge["type"] == "DEPENDS_ON":
            deps[edge["from"]].append(edge)
    return deps


def find_cycle(edges: list[dict]) -> list[str] | None:
    deps = dependencies(edges)
    state = {}

    def visit(node, path):
        state[node] = "open"
        for edge in deps[node]:
            if state.get(edge["to"]) == "open":
                return path + [node, edge["to"]]
            if edge["to"] not in state:
                found = visit(edge["to"], path + [node])
                if found:
                    return found
        state[node] = "done"
        return None

    for node in list(deps):
        if node not in state:
            found = visit(node, [])
            if found:
                return found
    return None


def plan(business_type: str, edges: list[dict], recurring: set[str]) -> list[list[str]]:
    """Ordered steps for a business type; alternatives in one step are 'any one of'.

    Setup steps come first, in dependency order. When several steps are free to go next,
    the one that more later steps depend on goes first, and unconditional steps go before
    conditional ones. Recurring duties go last.
    """
    deps = dependencies(edges)
    conditions = {}
    required, order = set(), []
    unconditional = set()

    def add(node, condition=None):
        if node not in required:
            required.add(node)
            order.append(node)
        if condition and node not in unconditional:
            conditions[node] = condition
        elif not condition:
            unconditional.add(node)
            conditions.pop(node, None)

    for edge in edges:
        if edge["type"] == "REQUIRES" and edge["from"] == business_type:
            add(edge["to"], edge.get("condition"))

    # follow DEPENDS_ON; for an alternative group, add all options only if none is present yet.
    # A step pulled in only by a conditional step inherits that condition.
    queue = list(order)
    while queue:
        node = queue.pop(0)
        groups = defaultdict(list)
        for edge in deps[node]:
            groups[edge.get("group") or edge["to"]].append(edge["to"])
        for options in groups.values():
            if not any(option in required for option in options):
                for option in options:
                    add(option, conditions.get(node))
                    queue.append(option)

    dependents = {node: 0 for node in required}
    for node in required - recurring:  # a renewal should not make its own registration look urgent
        for below in all_below(node, deps):
            if below in dependents:
                dependents[below] += 1

    alternatives = {}
    for node in required:
        for edge in deps[node]:
            if edge.get("group"):
                alternatives.setdefault(edge["to"], edge["group"])

    steps, done = [], set()
    setup = [n for n in order if n not in recurring]
    ongoing = [n for n in order if n in recurring]
    for batch in (setup, ongoing):
        while any(n not in done for n in batch):
            ready = [n for n in batch if n not in done and all_done(n, deps, done, required)]
            # more dependents first, then unconditional before conditional; ties keep discovery order
            ready.sort(key=lambda n: (-dependents[n], n in conditions))
            node = ready[0]
            group = alternatives.get(node)
            members = [n for n in ready if group and alternatives.get(n) == group] or [node]
            label = "ongoing: " if node in recurring else ""
            steps.append([label + (f"{m}  (if {conditions[m]})" if m in conditions else m) for m in members])
            done.update(members)
    return steps


def all_below(node: str, deps: dict) -> set[str]:
    seen, stack = set(), [node]
    while stack:
        for edge in deps[stack.pop()]:
            if edge["to"] not in seen:
                seen.add(edge["to"])
                stack.append(edge["to"])
    return seen


def all_done(node, deps, done, required) -> bool:
    """A step is ready when, for each dependency group, at least one option is done."""
    groups = defaultdict(list)
    for edge in deps[node]:
        if edge["to"] in required:
            groups[edge.get("group") or edge["to"]].append(edge["to"])
    return all(any(option in done for option in options) for options in groups.values())


def chain(requirement: str, edges: list[dict], names: dict) -> list[str]:
    """Longest DEPENDS_ON path below a requirement, with the source of each link."""
    deps = dependencies(edges)

    def longest(node):
        best = [names[node]]
        for edge in deps[node]:
            below = longest(edge["to"])
            if len(below) + 1 > len(best):
                best = [f"{names[node]}  <-[{edge['source']}]-"] + below
        return best

    return longest(requirement)


def main() -> None:
    sketch = yaml.safe_load(SKETCH_FILE.read_text(encoding="utf-8"))
    nodes, edges = expand(sketch)
    problems = validate(nodes, edges)

    by_label = defaultdict(int)
    for node in nodes:
        by_label[node["label"]] += 1
    by_type = defaultdict(int)
    for edge in edges:
        by_type[edge["type"]] += 1
    print(f"Nodes: {len(nodes)}  " + ", ".join(f"{k} {v}" for k, v in by_label.items()))
    print(f"Edges: {len(edges)}  " + ", ".join(f"{k} {v}" for k, v in by_type.items()))
    if len(nodes) < MIN_NODES:
        problems.append(f"only {len(nodes)} nodes; the brief asks for at least {MIN_NODES}")
    if len(edges) < MIN_EDGES:
        problems.append(f"only {len(edges)} edges; the brief asks for at least {MIN_EDGES}")

    if problems:
        print(f"\n{len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        sys.exit(1)
    print("\nValidation passed.")

    names = {node["id"]: node["name"] for node in nodes}
    recurring = {node["id"] for node in nodes if node.get("recurring")}
    for business in sketch["business_types"]:
        print(f"\nChecklist: {business['name']}")
        for number, step in enumerate(plan(business["id"], edges, recurring), start=1):
            labels = []
            for text in step:
                prefix = "ongoing: " if text.startswith("ongoing: ") else ""
                node_id, _, rest = text.removeprefix(prefix).partition("  (if")
                labels.append(prefix + names[node_id] + (f"  (if{rest}" if rest else ""))
            print(f"  {number:>2}. " + "  OR  ".join(labels))

    for requirement in ("nafdac_product_registration", "pcn_premises_licence"):
        print(f"\nWhy {names[requirement]}? (longest dependency chain)")
        for line in chain(requirement, edges, names):
            print(f"    {line}")

    GRAPH_FILE.write_text(json.dumps({"nodes": nodes, "edges": edges}, indent=2), encoding="utf-8")
    print(f"\nGraph written to {GRAPH_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
