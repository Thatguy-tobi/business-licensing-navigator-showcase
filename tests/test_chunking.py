"""The document chunker (step 9): free, no model or network calls.

Made-up Markdown checks each rule on its own; the real Markdown files (step 8) check that nothing
is lost and that S12's fee rows keep their meaning.
"""

import pytest

from src import config
from src.logic.chunking import MAX_CHARS, check_chunks, chunk_document

HEADER = """<!--
source: S0
regulator: Test Regulator
title: Test guidelines
url: https://example.gov.ng/guide.pdf
read from the site: 2026-10-23T01:25:51+00:00
-->

# Test guidelines
"""


def chunks_of(body: str) -> list[dict]:
    return chunk_document(HEADER + body)


def test_one_section_is_one_chunk_with_its_heading_path_and_page():
    long_text = "Inspection covers the production room, staff and records. " * 5
    chunks = chunks_of(f"<!-- page 3 -->\n\n## 3.0 Inspection\n\n### 3.2 Pre-registration\n\n{long_text}\n")
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk["section"] == "3.0 Inspection > 3.2 Pre-registration"
    assert chunk["pages"] == [3] and chunk["kind"] == "text" and chunk["checked"] is False
    assert chunk["text"].startswith("Test Regulator: Test guidelines\nSection: 3.0 Inspection > 3.2 Pre-registration\nPages: 3")
    assert chunk["id"] == "S0#001" and chunk["url"] == "https://example.gov.ng/guide.pdf"
    assert chunk["date_read"] == "2026-10-23"


def test_a_short_section_merges_into_the_next_with_its_heading():
    chunks = chunks_of("## 1. General\n\nShort.\n\n## 2. Application\n\n" + "Apply online with your documents. " * 8)
    assert len(chunks) == 1
    assert chunks[0]["section"] == "2. Application"
    assert chunks[0]["body"].startswith("1. General\nShort.")


def test_faq_questions_are_never_merged():
    chunks = chunks_of("#### What is e-TCC?\n\nAn electronic tax clearance certificate.\n\n"
                       "#### How long does it take?\n\nTwo working days.\n")
    assert [c["kind"] for c in chunks] == ["faq", "faq"]
    assert chunks[1]["section"] == "How long does it take?" and "Two working days." in chunks[1]["body"]


def test_a_long_section_splits_between_paragraphs_with_one_paragraph_of_overlap():
    paragraphs = [f"Paragraph {n}. " + "word " * 120 for n in range(1, 6)]     # about 600 characters each
    chunks = chunks_of("## 4. Rules\n\n" + "\n\n".join(paragraphs) + "\n")
    assert len(chunks) > 1
    assert all(len(c["body"]) <= MAX_CHARS for c in chunks)
    first_end = chunks[0]["body"].split("\n")[-1]
    assert chunks[1]["body"].startswith(first_end)           # the overlap


def test_a_long_ocr_page_is_cut_between_lines_and_keeps_its_page_and_flag():
    lines = "\n".join(f"{n} BVC{n} MV REGISTRATION 41503 BOARD OF INTERNAL REVENUE 2,500.00" for n in range(100, 160))
    chunks = chunks_of(f"<!-- page 5 (OCR: read from a scanned image; check numbers against the PDF) -->\n\n{lines}\n")
    assert len(chunks) > 1
    assert all(c["ocr"] and c["pages"] == [5] and len(c["body"]) <= MAX_CHARS for c in chunks)
    assert all(line.endswith("2,500.00") for c in chunks for line in c["body"].split("\n"))   # no row cut in half


def test_a_table_over_two_pages_is_one_table_with_each_rows_page():
    columns = "| S/N | SECTOR | ZONE A REGISTRATION | ZONE A RENEWAL |\n| --- | --- | --- | --- |\n"
    body = (f"## Rates\n\n<!-- page 7 -->\n\n{columns}| 1 | COMMERCIAL BANKS | 100,000.00 | 50,000.00 |\n"
            f"| 8 | HEALTH SECTOR |  |  |\n\n<!-- page 8 -->\n\n{columns}| (i) | HOSPITALS | 20,000.00 | 10,000.00 |\n")
    chunks = [c for c in chunks_of(body) if c["kind"] == "table"]
    assert len(chunks) == 1
    lines = chunks[0]["body"].split("\n")
    assert lines[0] == "Table columns: S/N | SECTOR | ZONE A REGISTRATION | ZONE A RENEWAL"
    assert "COMMERCIAL BANKS (S/N 1): ZONE A REGISTRATION: 100,000.00; ZONE A RENEWAL: 50,000.00." in lines
    assert "HEALTH SECTOR (S/N 8), HOSPITALS (S/N (i)): ZONE A REGISTRATION: 20,000.00; ZONE A RENEWAL: 10,000.00." in lines
    assert chunks[0]["pages"] == [7, 8]


def test_check_chunks_notices_a_lost_number():
    markdown = HEADER + "## Fees\n\nThe fee is 100,000.00 and the renewal 50,000.00 every year in Zone A.\n"
    chunks = chunk_document(markdown)
    assert check_chunks(markdown, chunks) == {"numbers": {}, "words": {}}
    chunks[0]["text"] = chunks[0]["text"].replace("100,000.00", "10,000.00")
    assert check_chunks(markdown, chunks)["numbers"] == {"100,000.00": 1}


# ---- the real documents ----

def markdown_of(source_id: str) -> str:
    path = config.DOCUMENT_MARKDOWN / f"{source_id}.md"
    if not path.exists():
        pytest.skip(f"{source_id} has no Markdown on this machine (run step 8)")
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("source_id", ["S1", "S4", "S8", "S9", "S12", "S13", "S15", "S18", "S20"])
def test_every_word_and_number_reaches_a_chunk(source_id):
    markdown = markdown_of(source_id)
    chunks = chunk_document(markdown)
    assert check_chunks(markdown, chunks) == {"numbers": {}, "words": {}}
    assert all(len(c["body"]) <= MAX_CHARS for c in chunks)
    assert len({c["id"] for c in chunks}) == len(chunks)


def test_s12_fee_rows_keep_their_zone_fee_type_and_page():
    chunks = chunk_document(markdown_of("S12"))
    rows = {line: chunk["pages"] for chunk in chunks if chunk["kind"] == "table" for line in chunk["body"].split("\n")}
    banks = next(line for line in rows if line.startswith("COMMERCIAL BANKS"))
    assert "CATEGORIZATION ZONE A IBADAN REGISTRATION: 100,000.00" in banks
    assert "CATEGORIZATION ZONE A IBADAN RENEWAL: 50,000.00" in banks
    assert rows[banks] == [7]
    assert any(line.startswith("PETROL STATIONS (S/N 25), 1-2 PUMPS") for line in rows)


def test_s9_questions_are_one_chunk_each():
    chunks = chunk_document(markdown_of("S9"))
    faq = [c for c in chunks if c["kind"] == "faq"]
    assert len(faq) >= 150
    assert any(c["section"].endswith("When did IBILE-Hub start operation?") and "October 5, 2020" in c["body"]
               for c in faq)


# ---- storing the chunks (step 9 --store), with a fake database and fake embeddings ----

def test_store_embeds_every_chunk_with_every_model_and_creates_one_index_each():
    import importlib.util

    from src.connections.embeddings import SLOTS
    spec = importlib.util.spec_from_file_location("step9", config.ROOT / "build_knowledge" / "step9_build_document_index.py")
    step9 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(step9)

    chunks = chunk_document(HEADER + "## Fees\n\nThe fee is 100,000.00 and the renewal 50,000.00 every year.\n"
                            "\n## Steps\n\n" + "Apply online with your CAC certificate and pay the fee. " * 6)
    queries, embedded = [], []

    def run(query, **params):
        queries.append((query, params))
        return []

    def embed(texts, kind, tag):
        embedded.append((tag, kind, len(texts)))
        return [[0.1 if tag.startswith("bedrock") else 0.2] * 4 for _ in texts]

    tags = ["bedrock:cohere.embed-v4:0", "voyage:voyage-4"]
    filled = step9.store(chunks, run, embed=embed, tags=tags, slot=lambda tag: SLOTS[tags.index(tag)])
    assert filled == {tags[0]: len(chunks), tags[1]: len(chunks)}
    assert embedded == [(tags[0], "search_document", len(chunks)), (tags[1], "search_document", len(chunks))]
    text = "\n".join(q for q, _ in queries)
    assert "VECTOR INDEX source_chunk_embedding IF NOT EXISTS" in text and "ON (c.embedding)" in text
    assert "VECTOR INDEX source_chunk_embedding_backup IF NOT EXISTS" in text and "ON (c.embedding_backup)" in text
    stored = [row for q, p in queries if "MERGE (c:SourceChunk" in q for row in p["rows"]]
    assert len(stored) == len(chunks)
    row = stored[0]
    assert row["embedding_model"] == tags[0] and row["embedding_backup_model"] == tags[1]
    assert row["embedding"] == [0.1] * 4 and row["embedding_backup"] == [0.2] * 4
    assert row["checked"] is False and row["source"] == "S0" and row["text"].startswith("Test Regulator: Test guidelines")
    assert any("NOT c.id IN $ids DETACH DELETE" in q for q, _ in queries)     # old chunks are removed
