"""Compare embedding models offline, without touching the live vector store (Neo4j).

Each model embeds the same 72 chunks (knowledge/search_index/chunks.json) and the same questions; ranking is
done in memory with cosine similarity. Two tests, the same ones used to choose Cohere (ADR 0007):

  1. Pidgin margin test: 3 Pidgin questions against 3 English passages; the margin is how far the
     right passage scores above the best wrong one.
  2. Retrieval check: the 23 questions in results/test_questions/retrieval_check.json (20 answerable, 5 of them
     in Pidgin; 3 unanswerable). hit@1, hit@3, mean reciprocal rank, and the gap between the
     weakest answerable top score and the strongest unanswerable one.

Results go to results/reports/embedding_comparison.md.

Usage:
  python experiments/compare_embedding_models.py                       # Cohere v4, voyage-4, and VOYAGE_EMBEDDING_MODEL
  python experiments/compare_embedding_models.py voyage-4 voyage-4-lite
"""

import json
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.connections import embeddings  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_FILE = config.CHUNKS_FILE
QUESTIONS_FILE = config.TEST_QUESTIONS / "retrieval_check.json"
REPORT_FILE = config.REPORTS / "embedding_comparison.md"
COHERE = "cohere.embed-v4:0"

PIDGIN_PASSAGES = {
    "NDPC fees": "NDPC registration fee by tier: Ultra-High Level N250,000, Extra-High Level N100,000, "
                 "Ordinary-High Level N10,000.",
    "NAFDAC timeline": "Micro scale route: about ninety (90) working days from step 1 to step 6.",
    "PCN location": "A pharmacy must not be sited in motor parks, petrol stations, market places or kiosks. "
                    "At least 200 metres from any other pharmaceutical premises.",
}
PIDGIN_QUESTIONS = {
    "Abeg, how much I go pay to register with NDPC for my online shop?": "NDPC fees",
    "How long NAFDAC go take before dem give me number for my zobo?": "NAFDAC timeline",
    "Fit I open pharmacy for inside market?": "PCN location",
}


def embed_with(model: str, texts: list[str], kind: str) -> list[list[float]]:
    """Embed with a named model, retrying politely if Voyage rate-limits a new account."""
    if model == COHERE:
        return embeddings._cohere(texts, kind, model)
    for attempt in range(8):
        try:
            return embeddings._voyage(texts, kind, model)
        except Exception as error:  # voyageai raises its own RateLimitError; retry only on rate limits
            if "rate" not in str(error).lower() or attempt == 7:
                raise
            time.sleep(25)
    raise RuntimeError("unreachable")


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def pidgin_test(model: str) -> dict:
    passages = dict(zip(PIDGIN_PASSAGES, embed_with(model, list(PIDGIN_PASSAGES.values()), "search_document"), strict=True))
    questions = embed_with(model, list(PIDGIN_QUESTIONS), "search_query")
    right, margins = 0, []
    for want, vector in zip(PIDGIN_QUESTIONS.values(), questions, strict=True):
        scores = {name: cosine(vector, passage) for name, passage in passages.items()}
        right += max(scores, key=scores.get) == want
        margins.append(scores[want] - max(s for name, s in scores.items() if name != want))
    return {"right": right, "min_margin": min(margins)}


def retrieval_check(model: str, chunks: list[dict], questions: list[dict]) -> dict:
    chunk_vectors = embed_with(model, [c["text"] for c in chunks], "search_document")
    question_vectors = embed_with(model, [q["q"] for q in questions], "search_query")
    hits1 = hits3 = reciprocal = pidgin3 = 0
    answerable_top, unanswerable_top, misses = [], [], []
    for item, vector in zip(questions, question_vectors, strict=True):
        ranked = sorted(((cosine(vector, cv), c["id"]) for c, cv in zip(chunks, chunk_vectors, strict=True)), reverse=True)
        top_score, ids = ranked[0][0], [chunk_id for _, chunk_id in ranked]
        if item.get("unanswerable"):
            unanswerable_top.append(top_score)
            continue
        answerable_top.append(top_score)
        rank = next((i + 1 for i, chunk_id in enumerate(ids) if chunk_id in item["expect"]), None)
        hits1 += rank == 1
        hits3 += rank is not None and rank <= 3
        reciprocal += 1 / rank if rank else 0
        if item.get("pidgin"):
            pidgin3 += rank is not None and rank <= 3
        if rank != 1:
            misses.append(f"#{rank or '>72'}: {item['q']}")
    answerable = len(answerable_top)
    return {"hit1": hits1, "hit3": hits3, "answerable": answerable, "mrr": reciprocal / answerable,
            "pidgin3": pidgin3, "pidgin": sum(1 for q in questions if q.get("pidgin")),
            "gap": min(answerable_top) - max(unanswerable_top), "misses": misses}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    embeddings.provider()   # loads .env
    if not os.environ.get("VOYAGE_API_KEY"):
        sys.exit("Set VOYAGE_API_KEY in .env first.")
    models = sys.argv[1:] or list(dict.fromkeys([COHERE, "voyage-4", os.environ.get("VOYAGE_EMBEDDING_MODEL") or "voyage-4"]))
    chunks = json.loads(CHUNKS_FILE.read_text(encoding="utf-8"))
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))

    rows, details = [], []
    for model in models:
        print(f"Testing {model}...")
        pidgin, retrieval = pidgin_test(model), retrieval_check(model, chunks, questions)
        rows.append(f"| {model} | {pidgin['right']}/3 | {pidgin['min_margin']:+.3f} | "
                    f"{retrieval['hit1']}/{retrieval['answerable']} | {retrieval['hit3']}/{retrieval['answerable']} | "
                    f"{retrieval['mrr']:.2f} | {retrieval['pidgin3']}/{retrieval['pidgin']} | {retrieval['gap']:+.3f} |")
        details += [f"### {model}", ""] + [f"- {m}" for m in retrieval["misses"]] + [""]
        print("  " + rows[-1])

    report = ["# Embedding model comparison", "",
              "Offline test: the live vector store in Neo4j was not changed. Same 72 chunks and questions for every model.",
              "", ("| Model | Pidgin test | Smallest Pidgin margin | hit@1 | hit@3 | MRR | Pidgin in top 3 | "
               "Answerable vs unanswerable gap |"), "|---|---|---|---|---|---|---|---|", *rows, "",
              "A positive gap would mean a score threshold could separate answerable from unanswerable questions.",
              "", "## Questions where the right section was not ranked first", "", *details]
    REPORT_FILE.write_text("\n".join(report), encoding="utf-8")
    print(f"\nReport: {REPORT_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
