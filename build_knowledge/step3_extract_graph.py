"""Extract a knowledge graph from the summaries with Claude, through a Strands agent (Step 5).

Each summary in knowledge/summaries/ is sent to a fresh Strands agent. Claude must answer in a fixed
schema (Strands structured output), so the reply is always valid, typed data:
  - which requirement depends on which (DEPENDS_ON),
  - which business type needs which requirement (REQUIRES),
  - which documents a requirement needs (NEEDS_DOCUMENT),
  - any requirement or document missing from our catalogue (new_ ids, flagged for review).

Claude is given the catalogue of known node ids from the hand-drawn sketch, so its
relationships can be compared one-to-one with the sketch (build_knowledge/step4_score_graph.py).
Every relationship must carry a citation copied from the summary and a short quote.

Output: results/graph_scores/extracted/<model>/<summary>.json and a merged extracted.json.

Usage:
  python build_knowledge/step3_extract_graph.py                 # model and provider from .env (see src/connections/claude.py)
  python build_knowledge/step3_extract_graph.py --model us.anthropic.claude-sonnet-5-5
  python build_knowledge/step3_extract_graph.py --model us.anthropic.claude-sonnet-5-5 --label after
      (writes to extracted/claude-sonnet-5-5_after/, keeping earlier runs)
"""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from strands import Agent  # noqa: E402

from src import config  # noqa: E402
from src.connections.claude import describe, strands_model  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = config.SUMMARIES
SKETCH_FILE = config.GRAPH_DIR / "sketch.yaml"
OUT_DIR = config.GRAPH_SCORES / "extracted"

BusinessTypeId = Literal["bt_packaged_drinks", "bt_online_store", "bt_retail_pharmacy"]


class Dependency(BaseModel):
    requirement: str = Field(description="id of the requirement that comes later")
    depends_on: str = Field(description="id of the requirement that must be done first")
    group: str | None = Field(description="same label on alternatives, e.g. 'cac' when either CAC option is enough; else null")
    source: str = Field(description="citation copied from the summary, e.g. 'S4 p.2' or 'S7 p.7, 3.1'")
    evidence: str = Field(description="short quote from the summary that states this rule")


class BusinessRequirement(BaseModel):
    business_type: BusinessTypeId
    requirement: str
    condition: str | None = Field(description="when it only applies in some cases, the condition in plain words; else null")
    source: str
    evidence: str


class DocumentNeed(BaseModel):
    requirement: str
    document: str = Field(description="id of the required document")
    source: str
    evidence: str


class NewNode(BaseModel):
    id: str = Field(description="new id starting with 'new_'")
    kind: Literal["Requirement", "RequiredDocument"]
    name: str
    source: str
    evidence: str


class Extraction(BaseModel):
    dependencies: list[Dependency]
    business_requirements: list[BusinessRequirement]
    documents: list[DocumentNeed]
    new_nodes: list[NewNode]


SYSTEM = """You build a knowledge graph of Nigerian business licensing requirements from one
summary document at a time. Extract only relationships that the document itself states.
Do not use outside knowledge and do not guess.

Relationship meanings:
- DEPENDS_ON: requirement A can only be done after requirement B (B is a prerequisite of A).
  Typical wording: "must be done first", "needs", "after", "only after", "before you can".
  A document that is merely submitted (a certificate, a form) is NOT a requirement; use
  NEEDS_DOCUMENT for that.
- REQUIRES: a business type needs a requirement. Business types: bt_packaged_drinks
  (packaged food and drinks, e.g. zobo), bt_online_store (e-commerce),
  bt_retail_pharmacy (community pharmacy). Only add one when the document says who needs it.
  If it only applies in some cases, put that case in `condition`.
- NEEDS_DOCUMENT: a requirement asks the applicant to submit or hold a document.

Rules:
- Use the ids from the catalogue below. If the document clearly describes a requirement or
  document that is not in the catalogue, add it to new_nodes with an id starting "new_" and
  use that id.
- When either of two requirements satisfies a prerequisite (for example a CAC business name
  OR a CAC company), add one DEPENDS_ON for each, with the same `group` label.
- `source` must be copied from the citation in square brackets next to the fact, without the
  brackets, e.g. "S4 p.3, 4.1.1". If a fact has no citation, do not extract it.
- `evidence` is a short quote (under 25 words) from the document.
"""


def catalogue(sketch: dict) -> str:
    lines = ["Requirements:"]
    for item in sketch["requirements"]:
        lines.append(f"- {item['id']}: {item['name']}")
    lines.append("\nRequired documents:")
    for item in sketch["documents"]:
        lines.append(f"- {item['id']}: {item['name']}")
    return "\n".join(lines)


def extract(model_id: str | None, system: str, doc: Path) -> tuple[Extraction, dict]:
    """One summary, one fresh Strands agent, so no summary sees another's history."""
    agent = Agent(model=strands_model("extraction", model_id), system_prompt=system, callback_handler=None)
    result = agent(f"Document: {doc.name}\n\n{doc.read_text(encoding='utf-8')}", structured_output_model=Extraction)
    if result.structured_output is None:
        raise RuntimeError(f"{doc.name}: no structured output (stopped with {result.stop_reason})")
    usage = result.metrics.accumulated_usage
    return result.structured_output, {"input_tokens": usage.get("inputTokens", 0),
                                      "output_tokens": usage.get("outputTokens", 0)}


def merge(results: dict[str, Extraction]) -> dict:
    """Combine per-summary extractions; keep the first citation seen for each relationship."""
    merged = {"dependencies": {}, "business_requirements": {}, "documents": {}, "new_nodes": {}}
    for doc_name, extraction in results.items():
        for item in extraction.dependencies:
            merged["dependencies"].setdefault((item.requirement, item.depends_on), {**item.model_dump(), "doc": doc_name})
        for item in extraction.business_requirements:
            merged["business_requirements"].setdefault((item.business_type, item.requirement), {**item.model_dump(), "doc": doc_name})
        for item in extraction.documents:
            merged["documents"].setdefault((item.requirement, item.document), {**item.model_dump(), "doc": doc_name})
        for item in extraction.new_nodes:
            merged["new_nodes"].setdefault(item.id, {**item.model_dump(), "doc": doc_name})
    return {key: list(values.values()) for key, values in merged.items()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", help="override the model id; must suit the provider set in .env")
    parser.add_argument("--label", help="suffix for the output folder, to keep earlier runs")
    args = parser.parse_args()

    sketch = yaml.safe_load(SKETCH_FILE.read_text(encoding="utf-8"))
    system = SYSTEM + "\nCatalogue of known ids:\n" + catalogue(sketch)
    args.model = args.model or describe("extraction").split()[0]

    out_dir = OUT_DIR / (args.model.split(".")[-1] + (f"_{args.label}" if args.label else ""))
    out_dir.mkdir(parents=True, exist_ok=True)
    results, totals = {}, {"input_tokens": 0, "output_tokens": 0}
    for doc in sorted(DOCS_DIR.glob("*.md")):
        started = time.time()
        extraction, usage = extract(args.model, system, doc)
        results[doc.name] = extraction
        for key in totals:
            totals[key] += usage[key]
        (out_dir / f"{doc.stem}.json").write_text(extraction.model_dump_json(indent=2), encoding="utf-8")
        print(f"{doc.name:45} {len(extraction.dependencies):>2} deps  {len(extraction.business_requirements):>2} requires"
              f"  {len(extraction.documents):>2} docs  {len(extraction.new_nodes):>2} new  ({time.time() - started:.0f}s)")

    merged = merge(results)
    merged["model"] = args.model
    merged["usage"] = totals
    (out_dir / "extracted.json").write_text(json.dumps(merged, indent=2), encoding="utf-8")
    print(f"\nTokens: {totals['input_tokens']} in, {totals['output_tokens']} out")
    print(f"Merged graph written to {(out_dir / 'extracted.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
