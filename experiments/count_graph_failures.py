"""Count the failure patterns behind the key experiment's scores (Step 9).

Reads the judgings in results/reports/baseline_results_*.json and counts, per version, the answers in
which any judging flagged each pattern. The patterns are regexes over the judge's "missing" and
"unsupported" notes, so the counts are approximate; read the notes for the details.

Usage:
  python experiments/count_graph_failures.py results/reports/baseline_results_claude-sonnet-5-5.json [...]
"""

import json
import re
import sys
from pathlib import Path

PATTERNS = {
    "missed a required step": (
        "missing_points",
        r"premises registration|NDPC registration if|NDPC registration \(|corporate taxpayer id|"
        r"director's personal lagos taxpayer id|annual renewal|national tax id is not|not clearly framed",
        r"not needed|isn.?t needed|no premises|no physical|because there is no|EHL|OHL|fee"),
    "claimed parallel / no prerequisites": (
        "unsupported_claims",
        r"parallel|same time|alongside|can be done now|do it now|doesn.?t depend|no prerequisites|ready now|"
        r"doesn.?t wait|not blocked|any time|either order", None),
    "cited the graph / plan / checklist": ("unsupported_claims", r"graph|\bplan\b|checklist|internal tool", None),
    "said a stated fact was not in the sources": (
        "unsupported_claims", r"didn.?t find|could not find|can.?t be given|doesn.?t state the fee|don.?t explain|misleading",
        None),
    "left out a fee, documents or reason": (
        "missing_points", r"fee|documents?:|validate|portal|lab analysis|certificate|10 working days|tier", None),
}
SOURCE_IN_TEXT = r"the graph|graph plan|the plan|licensing plan"


def count(rows: list[dict], system: str) -> dict[str, int]:
    answers = [r for r in rows if r["system"] == system]
    result = {}
    for name, (field, pattern, skip) in PATTERNS.items():
        result[name] = sum(any(re.search(pattern, note, re.IGNORECASE) and not (skip and re.search(skip, note, re.IGNORECASE))
                               for verdict in r["judge"]["verdicts"] for note in verdict[field])
                           for r in answers)
    result["names the graph / plan in the answer"] = sum(bool(re.search(SOURCE_IN_TEXT, r["answer"], re.IGNORECASE))
                                                         for r in answers)
    result["answers"] = len(answers)
    return result


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    for path in sys.argv[1:]:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))["rows"]
        counts = {system: count(rows, system) for system in ("vector_only", "graph_rag")}
        print(f"\n{Path(path).name}")
        for name in counts["vector_only"]:
            if name != "answers":
                print(f"  {name:42} vector {counts['vector_only'][name]:>2}/{counts['vector_only']['answers']}"
                      f"   graph {counts['graph_rag'][name]:>2}/{counts['graph_rag']['answers']}")


if __name__ == "__main__":
    main()
