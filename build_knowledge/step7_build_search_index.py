"""Cut the summaries into chunks, embed them, and store them in a Neo4j vector index (Step 6).

Each summary is split at its "## " section headings, because every summary uses the same
headings (what it is, who needs it, what must be done first, documents, steps, fees,
timeline, where to apply, watch out). One section is one chunk, so every chunk has a clear
section name to cite. The metadata block at the top of each summary (regulator, sources,
date read) becomes its own "Sources" chunk, so the agent can point users to the official
pages. Sections longer than MAX_CHARS are split at blank lines.

Every chunk carries: summary file, summary title, section, the citations it contains
(e.g. "S7 p.2, 2.0"), the source ids, their official URLs and the date the sources were read.

Chunks are stored as (:Chunk) nodes beside the graph, with a vector index on their embedding.
Every configured embedding model (Cohere on Bedrock, Voyage) embeds every chunk into its own slot,
`embedding` and `embedding_backup`, each with its own index, so search can fail over (ADR 0023).
They are not linked to graph nodes, so a vector-only baseline can query them on their own;
a chunk's `doc` matches the `doc` property of the Requirements it describes.

Usage:
  python build_knowledge/step7_build_search_index.py
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.connections.database import connect  # noqa: E402
from src.connections.embeddings import DIMENSIONS, SLOTS, embed, slot, tags  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = config.SUMMARIES
SOURCES_FILE = config.SOURCES_FILE
CHUNKS_FILE = config.CHUNKS_FILE
MAX_CHARS = 1800
CITATION = re.compile(r"\[(S\d+[^\]]*)\]")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def split_long(body: str) -> list[str]:
    if len(body) <= MAX_CHARS:
        return [body]
    parts, current = [], ""
    for block in body.split("\n\n"):
        if current and len(current) + len(block) > MAX_CHARS:
            parts.append(current.strip())
            current = ""
        current += block + "\n\n"
    return parts + [current.strip()] if current.strip() else parts


def chunk_summary(path: Path, urls: dict[str, str]) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    title = text.splitlines()[0].lstrip("# ").strip()
    date_read = next((line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("Date read")), "")
    header, *sections = re.split(r"^## ", text, flags=re.M)
    named = [("Sources", header.split("\n", 1)[1].strip())]
    named += [(s.split("\n", 1)[0].strip(), s.split("\n", 1)[1].strip() if "\n" in s else "") for s in sections]

    summary_sources = sorted(set(re.findall(r"^- (S\d+):", header, flags=re.M)), key=lambda s: int(s[1:]))
    chunks = []
    for section, body in named:
        if not body:
            continue
        parts = split_long(body)
        for number, part in enumerate(parts, start=1):
            label = section if len(parts) == 1 else f"{section} (part {number})"
            citations = sorted(set(CITATION.findall(part)))
            source_ids = sorted({c.split()[0] for c in citations} |
                                set(re.findall(r"^- (S\d+):", part, flags=re.M)),
                                key=lambda s: int(s[1:]))
            # a section with no citation (usually "Not stated ...") still points to the
            # summary's official sources, so the agent can send the user there; `cited`
            # tells the agent this chunk is not evidence for a fact
            cited = bool(citations) or section == "Sources"
            source_ids = source_ids or summary_sources
            chunks.append({
                "id": f"{path.stem}#{slug(label)}",
                "doc": path.name,
                "title": title,
                "section": label,
                # the title and section go into the embedded text so each chunk stands alone
                "text": f"{title}\nSection: {label}\n\n{part}",
                "citations": citations,
                "cited": cited,
                "source_ids": source_ids,
                "source_urls": [urls[s] for s in source_ids if s in urls],
                "date_read": date_read,
            })
    return chunks


def main() -> None:
    urls = {s["id"]: s["url"] for s in json.loads(SOURCES_FILE.read_text(encoding="utf-8"))}
    chunks = [c for path in sorted(DOCS_DIR.glob("*.md")) for c in chunk_summary(path, urls)]
    ids = [c["id"] for c in chunks]
    if len(ids) != len(set(ids)):
        sys.exit("Duplicate chunk ids; two sections in one summary have the same heading")

    # every configured embedding model fills its own slot, so search can fail over (ADR 0023)
    filled = []
    for tag in tags():
        vector_property, model_property, _ = slot(tag)
        vectors = embed([c["text"] for c in chunks], "search_document", tag)
        for chunk, vector in zip(chunks, vectors, strict=True):
            chunk[vector_property] = vector
            chunk[model_property] = tag   # vector_search refuses to mix models
        filled.append(tag)
    vector_properties = [vector for vector, _, _ in SLOTS]

    CHUNKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    CHUNKS_FILE.write_text(json.dumps([{k: v for k, v in c.items() if k not in vector_properties} for c in chunks],
                                      indent=2), encoding="utf-8")

    driver, database = connect()
    with driver:
        def run(query, **params):
            return driver.execute_query(query, params, database_=database).records

        run("CREATE CONSTRAINT chunk_id IF NOT EXISTS FOR (c:Chunk) REQUIRE c.id IS UNIQUE")
        for tag in filled:
            vector_property, _, index = slot(tag)
            run(f"""CREATE VECTOR INDEX chunk_{index} IF NOT EXISTS FOR (c:Chunk) ON (c.{vector_property})
                    OPTIONS {{indexConfig: {{`vector.dimensions`: {DIMENSIONS}, `vector.similarity_function`: 'cosine'}}}}""")
        # a slot no longer configured is emptied, so search never uses vectors from a model that was removed
        for vector_property, model_property, _ in SLOTS[len(filled):]:
            run(f"MATCH (c:Chunk) REMOVE c.{vector_property}, c.{model_property}")
        run("UNWIND $rows AS row MERGE (c:Chunk {id: row.id}) SET c += row", rows=chunks)
        run("MATCH (c:Chunk) WHERE NOT c.id IN $ids DETACH DELETE c", ids=ids)
        run("CALL db.awaitIndexes(300)")
        stored = run("MATCH (c:Chunk) RETURN count(c) AS n")[0]["n"]

    per_doc = {}
    for c in chunks:
        per_doc[c["doc"]] = per_doc.get(c["doc"], 0) + 1
    for doc, n in per_doc.items():
        print(f"{doc:45} {n:>2} chunks")
    sizes = [len(c["text"]) for c in chunks]
    print(f"\n{len(chunks)} chunks, {min(sizes)}-{max(sizes)} characters; {stored} stored in Neo4j; "
          f"embedded with {', '.join(filled)}")
    print(f"Chunk list written to {CHUNKS_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
