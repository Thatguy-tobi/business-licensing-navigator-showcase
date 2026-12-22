"""Compare an LLM-extracted graph with the hand-drawn sketch (Step 5).

For each relationship type (DEPENDS_ON, REQUIRES, NEEDS_DOCUMENT) it reports:
  - matched: in both graphs;
  - missed:  in the sketch, not found by the LLM (recall);
  - extra:   found by the LLM, not in the sketch (precision);
  - citation agreement on matched relationships (same source id), and whether every LLM
    citation points to a source and page that exist in the snapshots.

Extra relationships are not automatically wrong: they are what a person reviews next.
The report is written to results/graph_scores/comparison_<model>.md.

Usage:
  python build_knowledge/step4_score_graph.py claude-haiku-5-5
"""

import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from step2_check_summaries import load_snapshot  # noqa: E402
from step5_check_graph import expand  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SKETCH_FILE = config.GRAPH_DIR / "sketch.yaml"
EXTRACTED_DIR = config.GRAPH_SCORES / "extracted"
SOURCES_FILE = config.SOURCES_FILE

# relationship type -> (field holding the start node, field holding the end node) in extracted.json
LLM_FIELDS = {
    "DEPENDS_ON": ("dependencies", "requirement", "depends_on"),
    "REQUIRES": ("business_requirements", "business_type", "requirement"),
    "NEEDS_DOCUMENT": ("documents", "requirement", "document"),
}


def citation_exists(citation: str, known: set[str], snapshots: dict) -> bool:
    parts = citation.split()
    if not parts or parts[0] not in known:
        return False
    pages = snapshots.setdefault(parts[0], load_snapshot(parts[0]))
    if pages is None:
        return False
    if " p." in citation:
        try:
            return int(citation.split(" p.")[1].split(",")[0]) in pages
        except ValueError:
            return False
    return True


def main() -> None:
    model = sys.argv[1] if len(sys.argv) > 1 else "claude-haiku-5-5"
    extracted = json.loads((EXTRACTED_DIR / model / "extracted.json").read_text(encoding="utf-8"))
    _, sketch_edges = expand(yaml.safe_load(SKETCH_FILE.read_text(encoding="utf-8")))
    known_sources = {s["id"] for s in json.loads(SOURCES_FILE.read_text(encoding="utf-8"))}
    snapshots: dict = {}

    lines = [f"# Graph extraction review: {extracted['model']}", "",
             "Compared with the hand-drawn graph in `knowledge/graph/sketch.yaml`.", ""]
    summary_rows = []
    for kind, (field, start, end) in LLM_FIELDS.items():
        sketch = {(e["from"], e["to"]): e for e in sketch_edges if e["type"] == kind}
        llm = {(item[start], item[end]): item for item in extracted[field]}
        matched = sorted(set(sketch) & set(llm))
        missed = sorted(set(sketch) - set(llm))
        extra = sorted(set(llm) - set(sketch))
        agree = sum(1 for key in matched if llm[key]["source"].split()[:1] == sketch[key]["source"].split()[:1])
        bad_citations = [key for key, item in llm.items() if not citation_exists(item["source"], known_sources, snapshots)]

        precision = len(matched) / len(llm) if llm else 0.0
        recall = len(matched) / len(sketch) if sketch else 0.0
        summary_rows.append((kind, len(sketch), len(llm), len(matched), precision, recall, agree, len(bad_citations)))

        lines += [f"## {kind}", "",
                  (f"Sketch {len(sketch)} · LLM {len(llm)} · matched {len(matched)} · "
                   f"precision {precision:.0%} · recall {recall:.0%} · "
                   f"same source on {agree} of {len(matched)} matched · {len(bad_citations)} invalid LLM citation(s)"), ""]
        if missed:
            lines += ["### Missed by the LLM (in sketch only)", ""]
            lines += [f"- `{a}` → `{b}`  [{sketch[(a, b)]['source']}]" for a, b in missed]
            lines.append("")
        if extra:
            lines += ["### Extra from the LLM (review each)", ""]
            for a, b in extra:
                item = llm[(a, b)]
                cond = f" (if {item['condition']})" if item.get("condition") else ""
                lines.append(f"- `{a}` → `{b}`{cond}  [{item['source']}] — \"{item['evidence']}\" ({item['doc']})")
            lines.append("")
        if bad_citations:
            lines += ["### LLM citations that do not resolve", ""]
            lines += [f"- `{a}` → `{b}`: [{llm[(a, b)]['source']}]" for a, b in bad_citations]
            lines.append("")

    if extracted["new_nodes"]:
        lines += ["## New nodes proposed by the LLM", ""]
        for node in extracted["new_nodes"]:
            lines.append(f"- `{node['id']}` ({node['kind']}): {node['name']}  [{node['source']}] — \"{node['evidence']}\"")
        lines.append("")

    table = ["| Relationship | Sketch | LLM | Matched | Precision | Recall | Same source | Bad citations |",
             "|---|---|---|---|---|---|---|---|"]
    table += [f"| {k} | {s} | {l} | {m} | {p:.0%} | {r:.0%} | {a}/{m} | {b} |" for k, s, l, m, p, r, a, b in summary_rows]
    lines[4:4] = table + [""]
    report = config.GRAPH_SCORES / f"comparison_{model}.md"
    report.write_text("\n".join(lines), encoding="utf-8")

    print("\n".join(table))
    print(f"\nNew nodes proposed: {len(extracted['new_nodes'])}")
    print(f"Report written to {report.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
