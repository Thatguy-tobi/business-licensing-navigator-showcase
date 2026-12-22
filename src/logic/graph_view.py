"""The part of the knowledge graph behind an answer, as something a front end can draw.

Built from the graph tools' own results in the current turn, never from the model's text, so the
picture can only show links the graph has, and it costs no tokens (the dependencies view makes one
extra read query for the links among the earlier steps). One view per turn, the most
specific one the turn produced:

  path          explain_path: the chain behind "why X before Y?"
  dependencies  get_dependencies: what must come before one step
  plan          plan_steps: every step in the plan, its status, and what must come first

Each view comes in three forms, so any channel can show it: `nodes` and `edges` (structured),
`mermaid` (a Mermaid flowchart, which many Markdown chat windows draw) and `text` (plain lines,
for the terminal). Arrows point from the step that must come first to the step that needs it.
"""

from typing import Any

from . import graph

STATUS_WORDS = {"done": "done", "ready": "do next", "blocked": "waiting", "order_not_stated": "order not stated"}
_MOST_SPECIFIC = ("explain_path", "get_dependencies", "plan_steps")


def build(results: list[tuple[str, Any]]) -> dict | None:
    """The view for this turn's graph tool results, or None when no graph tool found anything."""
    for tool in _MOST_SPECIFIC:
        for name, payload in reversed(results):   # the latest call of the most specific tool wins
            if name == tool and isinstance(payload, dict):
                view = _BUILDERS[tool](payload)
                if view:
                    return _finish(view)
    return None


def _path(result: dict) -> dict | None:
    if not result.get("found") or not result.get("chain"):
        return None
    chain = result["chain"]   # each link: requirement needs needs_first first
    names = [chain[-1]["needs_first"]] + [link["needs_first"] for link in reversed(chain[:-1])] + [chain[0]["requirement"]]
    nodes = [{"id": f"n{i}", "label": name} for i, name in enumerate(names)]
    ids = {name: node["id"] for name, node in zip(names, nodes)}
    edges = [{"from": ids[link["needs_first"]], "to": ids[link["requirement"]],
              "reason": link.get("reason"), "cite": link.get("cite")} for link in reversed(chain)]
    return {"kind": "path", "title": f"Why {chain[0]['requirement']} comes after {chain[-1]['needs_first']}",
            "nodes": nodes, "edges": edges}


def _dependencies(result: dict) -> dict | None:
    # Only what comes before: "unlocks" spans every state and business type in the graph, so in a
    # conversation about one business it would mostly show steps that do not apply.
    first = result.get("must_be_done_first") or []
    if "error" in result or not result.get("name") or not first:
        return None
    # The tool result has only the direct links; the earlier steps' own links (CAC -> Tax ID) make
    # the picture show the order. One read query, made here, so the model never pays for it.
    try:
        links = graph.prerequisite_links(result["requirement_id"])
    except Exception:  # noqa: BLE001 (a picture with the direct links only beats no picture)
        links = []
    links = links or [{"requirement": result["name"], "needs_first": d["name"], "reason": d.get("reason"),
                       "cite": d.get("cite")} for d in first]
    names = [result["name"]] + sorted({link["needs_first"] for link in links} - {result["name"]})
    ids = {name: ("n0" if n == 0 else f"b{n}") for n, name in enumerate(names)}
    nodes = [{"id": ids[name], "label": name, "role": "focus" if ids[name] == "n0" else "before"} for name in names]
    edges = [{"from": ids[link["needs_first"]], "to": ids[link["requirement"]], "reason": link.get("reason"),
              "cite": link.get("cite")} for link in links if link["requirement"] in ids]
    _mark_implied(edges)
    return {"kind": "dependencies", "title": f"What must come before {result['name']}", "nodes": nodes, "edges": edges}


def _plan(result: dict) -> dict | None:
    if not result.get("covered") or not result.get("steps"):
        return None
    nodes, step_of = [], {}
    for step in result["steps"]:
        node = {"id": f"s{step['step']}", "label": step["name"], "status": step["status"], "step": step["step"],
                "recurring": step.get("recurring", False)}
        nodes.append(node)
        for member in step["name"].split(" OR "):   # an either-or step lists both names
            step_of[member] = node["id"]
    edges, seen = [], set()
    for step in result["steps"]:
        for need in step.get("must_come_first", []):
            pair = (step_of.get(need["name"]), f"s{step['step']}")
            if pair[0] and pair not in seen:   # both options of an either-or step give the same link
                seen.add(pair)
                edges.append({"from": pair[0], "to": pair[1], "reason": need.get("reason"), "cite": need.get("cite")})
    _mark_implied(edges)
    title = f"Your plan: {' and '.join(result.get('business_types', []))} in {result.get('state', '')}".strip()
    return {"kind": "plan", "title": title, "nodes": nodes, "edges": edges}


def _mark_implied(edges: list[dict]) -> None:
    """Mark a link `implied` when a longer route already puts the two steps in that order.

    CAC -> inspection is a real, cited link, but CAC -> Tax ID -> inspection already shows it, so
    the drawing leaves it out to stay simple. Its reason still appears in the text form.
    """
    after: dict[str, set[str]] = {}
    for e in edges:
        after.setdefault(e["from"], set()).add(e["to"])

    def reachable(start: str, target: str, skip: tuple[str, str]) -> bool:
        stack, seen = [start], set()
        while stack:
            node = stack.pop()
            for nxt in after.get(node, ()):
                if (node, nxt) == skip or nxt in seen:
                    continue
                if nxt == target:
                    return True
                seen.add(nxt)
                stack.append(nxt)
        return False

    for e in edges:
        e["implied"] = reachable(e["from"], e["to"], skip=(e["from"], e["to"]))


_BUILDERS = {"explain_path": _path, "get_dependencies": _dependencies, "plan_steps": _plan}


# --- The Mermaid and plain-text forms ------------------------------------------------------------

def _mermaid_label(node: dict) -> str:
    label = node["label"].replace('"', "#quot;")
    if "step" in node:
        label = f"Step {node['step']}: {label}"   # not "1. ...": Mermaid reads that as a Markdown list
    if node.get("status"):
        label += f"<br/><i>{STATUS_WORDS.get(node['status'], node['status'])}{', every year' if node.get('recurring') else ''}</i>"
    return f'{node["id"]}["{label}"]'


def _mermaid(view: dict) -> str:
    lines = ["flowchart TD"]
    lines += [f"  {_mermaid_label(node)}" for node in view["nodes"]]
    lines += [f"  {edge['from']} --> {edge['to']}" for edge in view["edges"] if not edge.get("implied")]
    for node in view["nodes"]:
        css = node.get("status") or node.get("role")
        if css:
            lines.append(f"  class {node['id']} {css}")
    # text colours are set on every style, so the boxes read the same on light and dark pages
    lines += ["  classDef done fill:#0b7a50,color:#ffffff,stroke:#0b7a50",
              "  classDef ready fill:#e2f0e9,color:#111316,stroke:#0b7a50,stroke-width:2px",
              "  classDef blocked fill:#f2f3f5,color:#474c54,stroke:#9aa0a6",
              "  classDef order_not_stated fill:#ffffff,color:#474c54,stroke:#9aa0a6,stroke-dasharray:4 3",
              "  classDef focus fill:#e2f0e9,color:#111316,stroke:#0b7a50,stroke-width:2px"]
    return "\n".join(lines)


def _text(view: dict) -> str:
    label = {node["id"]: node["label"] for node in view["nodes"]}
    lines = [view["title"]]
    if view["kind"] == "path":
        lines.append("  " + " -> ".join(node["label"] for node in view["nodes"]))
    elif view["kind"] == "plan":
        for node in view["nodes"]:
            first = [label[e["from"]] for e in view["edges"] if e["to"] == node["id"] and not e.get("implied")]
            lines.append(f"  {node['step']}. {node['label']} [{STATUS_WORDS.get(node['status'], node['status'])}]"
                         + (f" after: {', '.join(first)}" if first else ""))
    else:
        lines.append("  before it: " + ", ".join(n["label"] for n in view["nodes"] if n.get("role") == "before"))
    lines += [f"  why {label[e['to']]} needs {label[e['from']]}: {e['reason']} ({e['cite']})"
              for e in view["edges"] if e.get("reason")]
    return "\n".join(lines)


def _finish(view: dict) -> dict:
    return {**view, "mermaid": _mermaid(view), "text": _text(view)}
