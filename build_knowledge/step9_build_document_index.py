"""Cut each official document's Markdown into chunks for the document search index (Step 9).

Plan steps 3 and 4 (docs/plans/pdf-search-index.md): cut the Markdown from step 8 with
src/logic/chunking.py and write a report to review; with --store, also embed every chunk and store
it in Neo4j as a (:SourceChunk) node, beside the summaries' (:Chunk) nodes and the graph.

Storing follows the summary index (step 7, ADR 0023): every configured embedding model (Cohere on
Bedrock, then Voyage) embeds every chunk into its own slot, `embedding` and `embedding_backup`, each
with its own vector index (source_chunk_embedding, source_chunk_embedding_backup), so search can fail
over. The confidential S6 and S7 chunks are stored too (decided 4 November) but stay out of git.
Voyage's free limits make the Voyage half take about 20 minutes (src/connections/embeddings.py).

Reads   knowledge/official_pages/markdown/<id>.md                (step 8)
Writes  knowledge/search_index/document_chunks.json              (every source except the confidential ones)
        local_data/search_index/document_chunks_confidential.json (S6, S7: kept on this machine)
        results/reports/document_chunks.md                       (counts, sizes, samples, checks)

Each document's chunks are checked against its Markdown: every word and number must be in them;
nothing is stored unless they all are.
Cutting is free. --store calls the embedding models (under one cent with Cohere; Voyage's free allowance).

Usage:
  python build_knowledge/step9_build_document_index.py            cut and report only
  python build_knowledge/step9_build_document_index.py --store    cut, report, embed and store
"""

import collections
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.logic.chunking import MAX_CHARS, MIN_CHARS, check_chunks, chunk_document  # noqa: E402

# what each stored chunk keeps besides its vectors (the embedded text is `text`: context line and body)
STORED = ("id", "source", "regulator", "title", "url", "date_read", "section", "pages", "kind", "ocr",
          "checked", "body", "text")

ROOT = config.ROOT
MARKDOWN_DIR = config.DOCUMENT_MARKDOWN
CHUNKS_FILE = config.DOCUMENT_CHUNKS_FILE
CONFIDENTIAL_FILE = config.CONFIDENTIAL_CHUNKS_FILE
REPORT_FILE = config.REPORTS / "document_chunks.md"


def sample(chunk: dict, limit: int = 700) -> list[str]:
    text = chunk["text"] if len(chunk["text"]) <= limit else chunk["text"][:limit] + " ..."
    return ["", f"`{chunk['id']}` ({chunk['kind']}{', OCR' if chunk['ocr'] else ''}, {len(chunk['body'])} characters)",
            "", "```text", text, "```"]


def cut() -> tuple[list[dict], list[dict], list[str]]:
    """Cut every Markdown file, write the chunk files and the report; returns public chunks,
    confidential chunks and any completeness problems."""
    sources = {s["id"]: s for s in json.loads(config.SOURCES_FILE.read_text(encoding="utf-8"))}
    files = sorted(MARKDOWN_DIR.glob("*.md"), key=lambda p: int(p.stem[1:]))
    public, confidential, rows, problems = [], [], [], []
    for path in files:
        markdown = path.read_text(encoding="utf-8")
        chunks = chunk_document(markdown)
        short = check_chunks(markdown, chunks)
        secret = sources.get(path.stem, {}).get("confidential", False)
        (confidential if secret else public).extend(chunks)
        kinds = collections.Counter(c["kind"] for c in chunks)
        sizes = [len(c["body"]) for c in chunks]
        lost = sum(short["numbers"].values()) + sum(short["words"].values())
        if lost:
            problems.append(f"- {path.stem}: not in the chunks: {short}")
        rows.append(f"| {path.stem} | {len(chunks)} | {kinds['text']} | {kinds['faq']} | {kinds['table']} | "
                    f"{sum(c['ocr'] for c in chunks)} | {min(sizes)}–{max(sizes)} | {int(statistics.median(sizes))} | "
                    f"{'yes' if secret else ''} | {lost} |")
        print(f"OK    {path.stem:4} {len(chunks):>4} chunks  {sizes and max(sizes):>5} max characters  "
              f"{lost} words or numbers not in the chunks")

    CHUNKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    CHUNKS_FILE.write_text(json.dumps(public, indent=1, ensure_ascii=False), encoding="utf-8")
    CONFIDENTIAL_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIDENTIAL_FILE.write_text(json.dumps(confidential, indent=1, ensure_ascii=False), encoding="utf-8")

    everything = public + confidential
    s20 = sum(c["source"] == "S20" for c in everything)
    by_kind = {kind: next((c for c in public if c["kind"] == kind and not c["ocr"]), None) for kind in ("text", "faq", "table")}
    by_kind["OCR"] = next((c for c in public if c["ocr"] and c["source"] != "S20"), None)
    table_fee = next((c for c in public if c["source"] == "S12" and "COMMERCIAL BANKS" in c["body"]), None)

    report = [
        "# Document chunks (step 9)",
        "",
        "The official documents' Markdown (step 8) cut into chunks for the document search index, to",
        "review before anything is embedded. Made by `build_knowledge/step9_build_document_index.py`.",
        "",
        f"Rules: one section is one chunk; sections under {MIN_CHARS} characters merge into the next (FAQ",
        f"questions never do); sections over {MAX_CHARS} characters split between paragraphs with one",
        "paragraph of overlap; tables become one sentence per row with the column names; every chunk has",
        "a context line (regulator, title, section, pages) and `checked: false`, so amounts are never",
        "quoted from it (plan guard 1).",
        "",
        f"**{len(everything)} chunks** in all: {len(public)} in `knowledge/search_index/document_chunks.json`,",
        f"{len(confidential)} from the confidential PCN documents (S6, S7) kept on this machine. Without S6 and",
        f"S7 the index would have {len(public)}; without S20's OCR pages as well, {len(public) - s20}.",
        "",
        "**Completeness:** every word and number of each document's Markdown is in its chunks."
        if not problems else "**Completeness: words or numbers are missing from the chunks:**",
        *problems,
        "",
        "| Source | Chunks | Text | FAQ | Table | From OCR | Body size (characters) | Median | Confidential | Words or numbers not in the chunks |",
        "|---|---|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        "## Samples",
        "",
        "One chunk of each kind, as it will be embedded (context line first).",
    ]
    for kind, chunk in by_kind.items():
        if chunk:
            report += ["", f"### {kind}"] + sample(chunk)
    if table_fee:
        report += ["", "### S12's fee table (a row's numbers keep their zone and fee type)"] + sample(table_fee, 900)
    REPORT_FILE.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\n{len(everything)} chunks ({len(confidential)} confidential, kept local); "
          f"report in {REPORT_FILE.relative_to(ROOT)}")
    return public, confidential, problems


def store(chunks: list[dict], run, embed=None, tags=None, slot=None) -> dict:
    """Embed every chunk with every configured model and store it as a (:SourceChunk) node; returns
    {model tag: chunks embedded}. `run(query, **params)` sends one query to Neo4j; embed, tags and
    slot default to src/connections/embeddings.py (tests pass fakes)."""
    from src.connections import embeddings
    embed = embed or embeddings.embed
    tags = tags or embeddings.tags()
    slot = slot or embeddings.slot
    rows = [{key: chunk[key] for key in STORED} for chunk in chunks]
    filled = {}
    for tag in tags:
        vector_property, model_property, _ = slot(tag)
        print(f"Embedding {len(rows)} chunks with {tag} ...")
        vectors = embed([row["text"] for row in rows], "search_document", tag)
        for row, vector in zip(rows, vectors, strict=True):
            row[vector_property] = vector
            row[model_property] = tag      # search refuses to mix models
        filled[tag] = len(vectors)

    run("CREATE CONSTRAINT source_chunk_id IF NOT EXISTS FOR (c:SourceChunk) REQUIRE c.id IS UNIQUE")
    for tag in filled:
        vector_property, _, index = slot(tag)
        run(f"""CREATE VECTOR INDEX source_chunk_{index} IF NOT EXISTS FOR (c:SourceChunk) ON (c.{vector_property})
                OPTIONS {{indexConfig: {{`vector.dimensions`: {embeddings.DIMENSIONS},
                                         `vector.similarity_function`: 'cosine'}}}}""")
    # a slot no longer configured is emptied, so search never uses vectors from a model that was removed
    for vector_property, model_property, _ in embeddings.SLOTS[len(filled):]:
        run(f"MATCH (c:SourceChunk) REMOVE c.{vector_property}, c.{model_property}")
    for start in range(0, len(rows), 100):          # in parts: each row carries two 1,024-number vectors
        run("UNWIND $rows AS row MERGE (c:SourceChunk {id: row.id}) SET c += row", rows=rows[start:start + 100])
    run("MATCH (c:SourceChunk) WHERE NOT c.id IN $ids DETACH DELETE c", ids=[row["id"] for row in rows])
    run("CALL db.awaitIndexes(300)")
    return filled


def main() -> None:
    public, confidential, problems = cut()
    if problems:
        sys.exit("Some words or numbers did not reach the chunks; see the report. Nothing was stored.")
    if "--store" not in sys.argv:
        return
    from src.connections.database import connect
    driver, database = connect()
    with driver:
        def run(query, **params):
            return driver.execute_query(query, params, database_=database).records

        filled = store(public + confidential, run)
        stored = run("MATCH (c:SourceChunk) RETURN count(c) AS n")[0]["n"]
    print(f"\nStored {stored} chunks in Neo4j as (:SourceChunk); embedded with "
          + ", ".join(f"{tag} ({count})" for tag, count in filled.items()))


if __name__ == "__main__":
    main()
