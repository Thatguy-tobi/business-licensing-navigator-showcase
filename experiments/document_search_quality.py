"""Does the official-document search find the right passage for questions the summaries don't answer?
(plan step 6, item 4)

Questions live in results/test_questions/detail_questions.json, each with the (source, part of the
section title) pairs that answer it. A returned passage is a hit when its source matches and its
section contains that text.

Scores hit@1, hit@3 and the mean reciprocal rank for
- documents only: search_official_documents
- both together: the summaries' and the documents' results merged by score, as the agent could see them
  (a hit here still means an official passage that answers it; summaries rarely do for these questions).

Cost: one query embedding per question per store (Cohere on Bedrock), well under a cent.

Usage:
  python experiments/document_search_quality.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.logic.official_documents import search_official_documents  # noqa: E402
from src.logic.search import vector_search  # noqa: E402

QUESTIONS_FILE = config.TEST_QUESTIONS / "detail_questions.json"
REPORT = Path(__file__).resolve().parent.parent / "results" / "reports" / "document_search_quality.md"


def is_hit(passage: dict, expect: list) -> bool:
    return any(passage.get("source") == source and section.lower() in (passage.get("section") or "").lower()
               for source, section in expect)


def rank(passages: list[dict], expect: list) -> int | None:
    return next((i for i, p in enumerate(passages, 1) if is_hit(p, expect)), None)


def scores(ranks: list[int | None]) -> dict:
    n = len(ranks)
    return {"hit@1": sum(r == 1 for r in ranks) / n, "hit@3": sum(r is not None and r <= 3 for r in ranks) / n,
            "mrr": sum(1 / r for r in ranks if r) / n}


def main() -> None:
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    rows, doc_ranks, both_ranks = [], [], []
    for item in questions:
        documents = search_official_documents(item["q"], k=5)
        if "error" in documents:
            sys.exit(documents["error"])
        summaries = vector_search(item["q"], k=5)
        if isinstance(summaries, dict):
            sys.exit(summaries["error"])
        merged = sorted(documents["passages"] + summaries, key=lambda p: -p["score"])[:5]
        doc_rank, both_rank = rank(documents["passages"], item["expect"]), rank(merged, item["expect"])
        doc_ranks.append(doc_rank)
        both_ranks.append(both_rank)
        top = documents["passages"][0]
        rows.append((item["q"], doc_rank, both_rank, f"{top['source']} {top['section'][:60]}", top["score"]))
        print(f"  docs {doc_rank or '-'}  both {both_rank or '-'}  {item['q']}")

    doc, both = scores(doc_ranks), scores(both_ranks)
    lines = ["# Official-document search quality", "",
             f"Written by `experiments/document_search_quality.py`: {len(questions)} questions that only the full "
             "official documents answer (`results/test_questions/detail_questions.json`).", "",
             "| Search | hit@1 | hit@3 | MRR |", "|---|---|---|---|",
             f"| Documents only | {doc['hit@1']:.0%} | {doc['hit@3']:.0%} | {doc['mrr']:.2f} |",
             f"| Summaries and documents merged by score | {both['hit@1']:.0%} | {both['hit@3']:.0%} | {both['mrr']:.2f} |",
             "", "| Question | Rank (documents) | Rank (merged) | Top document passage | Score |", "|---|---|---|---|---|"]
    lines += [f"| {q} | {d or '-'} | {b or '-'} | {top} | {s:.3f} |" for q, d, b, top, s in rows]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\ndocuments: {doc}\nmerged:    {both}\nReport: {REPORT}")


if __name__ == "__main__":
    main()
