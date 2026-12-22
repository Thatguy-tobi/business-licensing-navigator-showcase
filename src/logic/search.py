"""vector_search: find summary chunks that answer a question, with their source and section.

This is the agent's RAG tool (Step 7 wraps it), and on its own it is the vector-only
baseline for the graph-versus-vector experiment: it never reads the graph.

Each result gives the chunk text, summary file and title, section, the citations inside the
chunk, the official source ids and URLs, the date read, whether the chunk is citable
evidence (`cited`), and a similarity score from 0 to 1.

Usage:
  python -m src.logic.search "How long does NAFDAC registration take?"
  python -m src.logic.search "Wetin I need to open pharmacy?" --k 3
"""

import argparse
from dataclasses import dataclass

from ..connections.database import shared
from ..connections.embeddings import embed_query, slot
from ..connections.fallback import is_unavailable

FIELDS = ("id", "doc", "title", "section", "text", "citations", "cited", "source_ids", "source_urls", "date_read")
DOCUMENT_FIELDS = ("id", "source", "regulator", "title", "url", "date_read", "section", "pages", "kind", "ocr",
                   "checked", "body")


@dataclass(frozen=True)
class Store:
    """One searchable set of chunks in Neo4j: its node label, vector index prefix, fields and rebuild step."""
    label: str
    index_prefix: str
    fields: tuple[str, ...]
    rebuild: str


SUMMARIES = Store("Chunk", "chunk", FIELDS, "python build_knowledge/step7_build_search_index.py")
DOCUMENTS = Store("SourceChunk", "source_chunk", DOCUMENT_FIELDS,
                  "python build_knowledge/step9_build_document_index.py --store")


def _db():
    return shared()


def similar(store: Store, query: str, k: int, field: str | None = None, value: str | None = None) -> list[dict] | dict:
    """The k chunks of a store most similar to the query, best first, optionally only those whose
    `field` equals `value`. The question is embedded by the first embedding model that answers
    (Cohere on Bedrock, else Voyage: ADR 0023) and searched in that model's own vector index. If the
    chunks there were embedded by a different model, returns an error instead of meaningless matches."""
    if not query or not query.strip():   # the embedding service rejects empty text
        return {"error": "The search query is empty. Search again with the user's question in words."}
    unavailable = ("Tell the user you cannot look up document details right now, and offer a human adviser.")
    try:
        tag, vector = embed_query(query)
    except Exception as error:
        if not is_unavailable(error):
            raise
        return {"error": f"No embedding service is reachable right now. {unavailable}"}
    vector_property, model_property, index = slot(tag)
    driver, database = _db()
    stored = {r["model"] for r in driver.execute_query(
        f"MATCH (c:{store.label}) RETURN DISTINCT c.{model_property} AS model", database_=database).records}
    if stored != {tag}:
        return {"error": f"The document store's {vector_property} vectors were made with {sorted(map(str, stored))}, "
                         f"but the question was embedded with {tag}. Search is unavailable until the store is "
                         f"rebuilt ({store.rebuild}). {unavailable}"}
    # ask the index for extra candidates when filtering, then keep the top k
    candidates = k * 6 if value else k
    records = driver.execute_query(
        f"""CYPHER 25
           MATCH (node:{store.label})
             SEARCH node IN (VECTOR INDEX {store.index_prefix}_{index} FOR $vector LIMIT $candidates) SCORE AS score
           WITH node, score WHERE $value IS NULL OR node[$field] = $value
           RETURN node, score ORDER BY score DESC LIMIT $k""",
        {"candidates": candidates, "vector": vector, "field": field or "id", "value": value, "k": k},
        database_=database,
    ).records
    return [{**{f: r["node"].get(f) for f in store.fields}, "score": round(r["score"], 4)} for r in records]


def vector_search(query: str, k: int = 5, doc: str | None = None) -> list[dict] | dict:
    """Return the k summary chunks most similar to the query, best first.

    `doc` limits the search to one summary file, e.g. "03_nafdac_food_registration.md".
    """
    return similar(SUMMARIES, query, k, "doc", doc)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("query")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--doc")
    args = parser.parse_args()
    hits = vector_search(args.query, args.k, args.doc)
    if isinstance(hits, dict):
        raise SystemExit(hits["error"])
    for hit in hits:
        marker = "" if hit["cited"] else "  (not cited: points to the official source only)"
        print(f"{hit['score']:.3f}  {hit['doc']} > {hit['section']}{marker}")
        print(f"       citations: {', '.join(hit['citations']) or '-'}   sources: {', '.join(hit['source_urls'])}")


if __name__ == "__main__":
    main()
