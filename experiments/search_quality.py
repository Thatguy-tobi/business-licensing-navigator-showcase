"""Check that vector_search finds the right summary section for known questions (Step 6).

Questions live in results/test_questions/retrieval_check.json, each with the chunk id(s) that answer it.
Some are in Nigerian Pidgin; some have no answer in the knowledge base.

Reports, for answerable questions, hit@1 (right chunk ranked first), hit@3 and the mean
reciprocal rank; and compares the top score of unanswerable questions with that of
answerable ones, which shows whether a score threshold can tell the agent "I don't know".

Usage:
  python experiments/search_quality.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.logic.search import vector_search  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS_FILE = config.TEST_QUESTIONS / "retrieval_check.json"


def main() -> None:
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    answerable_top, unanswerable_top = [], []
    hits1 = hits3 = reciprocal = answerable = 0
    for item in questions:
        results = vector_search(item["q"], k=5)
        if isinstance(results, dict):   # the store was embedded with a different model
            sys.exit(results["error"])
        ids = [r["id"] for r in results]
        top = results[0]["score"]
        tag = "pidgin " if item.get("pidgin") else ""
        if item.get("unanswerable"):
            unanswerable_top.append(top)
            print(f"  --   {top:.3f}  {tag}[no answer expected] {item['q']}\n           top: {ids[0]}")
            continue
        answerable += 1
        answerable_top.append(top)
        rank = next((i + 1 for i, chunk in enumerate(ids) if chunk in item["expect"]), None)
        hits1 += rank == 1
        hits3 += rank is not None and rank <= 3
        reciprocal += 1 / rank if rank else 0
        status = "OK " if rank == 1 else (f"#{rank} " if rank else "MISS")
        print(f"  {status} {top:.3f}  {tag}{item['q']}")
        if rank != 1:
            print(f"           top: {ids[0]}   expected: {item['expect'][0]}")

    print(f"\nAnswerable: {answerable}  hit@1 {hits1}/{answerable}  hit@3 {hits3}/{answerable}  "
          f"MRR {reciprocal / answerable:.2f}")
    print(f"Top score, answerable:   min {min(answerable_top):.3f}  max {max(answerable_top):.3f}")
    if unanswerable_top:
        print(f"Top score, unanswerable: min {min(unanswerable_top):.3f}  max {max(unanswerable_top):.3f}")
        if max(unanswerable_top) < min(answerable_top):
            print("A score threshold separates them cleanly.")
        else:
            print("Scores overlap: a threshold alone cannot decide 'I don't know'; the agent must also "
                  "judge whether the retrieved text answers the question.")


if __name__ == "__main__":
    main()
