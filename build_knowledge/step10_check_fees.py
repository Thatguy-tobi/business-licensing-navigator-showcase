"""Build and check the fees table (plan section 5, step 5c); with --load, put the checked rows in Neo4j.

Reads   knowledge/official_pages/raw/S12.pdf (its fee table, read as in step 8), S8.pdf and S9.txt
        knowledge/fees/fees.csv (the last run, to flag amounts that changed) and reviewed.csv
Writes  knowledge/fees/fees.csv              every row, checked or flagged
        results/reports/fees_check.md        what passed, what was flagged and why
With --load, the checked rows become (:Fee) nodes, linked (:Requirement)-[:HAS_FEE]->(:Fee); rows no
longer checked are removed. Rows that fail are never loaded.

Usage:
  python build_knowledge/step10_check_fees.py [--load | --load-saved]
"""

import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.logic import fees as fee_table  # noqa: E402
from src.logic.reading_pdfs import read_pdf  # noqa: E402

RAW = config.OFFICIAL_PAGES / "raw"
REPORT = Path(__file__).resolve().parent.parent / "results" / "reports" / "fees_check.md"


def s12_table():
    document = read_pdf(RAW / "S12.pdf", ocr_cache=config.OCR_CACHE / "S12.json")
    tables = [b for b in document.blocks if b.kind == "table" and b.columns and "REGISTRATION" in b.columns[2]]
    if len(tables) != 1:
        sys.exit(f"Expected one fee table in S12, found {len(tables)}")
    return tables[0]


def page_texts(rows) -> dict[tuple[str, str], str]:
    """Each cited page's text from a second reader: pypdf for PDFs, step 1's saved text for web pages."""
    pages, readers = {}, {}
    for source, page in {(f.source, f.page) for f in rows}:
        if page:
            reader = readers.setdefault(source, PdfReader(RAW / f"{source}.pdf"))
            pages[(source, page)] = reader.pages[int(page) - 1].extract_text() or ""
        else:
            pages[(source, page)] = (config.OFFICIAL_PAGES / f"{source}.txt").read_text(encoding="utf-8")
    return pages


def report(rows) -> str:
    checked = [f for f in rows if f.checked]
    flagged = [f for f in rows if not f.checked]
    lines = ["# Fees table check", "",
             "Written by `build_knowledge/step10_check_fees.py`. Each row's amount and quote must appear on its "
             "cited page (read by pypdf, or step 1's text for web pages), and no sense rule may flag it. Flagged "
             "rows are never loaded; a person can accept one by adding its id to `knowledge/fees/reviewed.csv`.", "",
             f"**{len(rows)} rows: {len(checked)} checked, {len(flagged)} flagged.**", "",
             "| Source | Rows | Checked |", "|---|---|---|"]
    by_source = Counter(f.source for f in rows)
    for source, count in sorted(by_source.items()):
        lines.append(f"| {source} | {count} | {sum(1 for f in checked if f.source == source)} |")
    lines += ["", "## Flagged rows (a person should look at these)", ""]
    if flagged:
        lines += ["| Row | Business | Zone | Kind | Amount | Page | Why |", "|---|---|---|---|---|---|---|"]
        lines += [f"| `{f.id}` | {f.applies_to} | {f.zone or '-'} | {f.kind} | {f.amount} | {f.source} p.{f.page or '-'} "
                  f"| {f.flags} |" for f in flagged]
    else:
        lines.append("None.")
    lines += ["", "## Sample of checked rows", "", "| Business | Zone | Kind | Amount | Page |", "|---|---|---|---|---|"]
    sample = [f for f in checked if f.source != "S12"] + [f for f in checked if f.source == "S12"][::12]
    lines += [f"| {f.applies_to} | {f.zone or '-'} | {f.kind} | {f.amount} | {f.source} p.{f.page or '-'} |"
              for f in sample]
    return "\n".join(lines) + "\n"


def load(rows) -> None:
    from src.connections.database import connect

    checked = [asdict(f) for f in rows if f.checked]
    driver, database = connect()
    with driver:
        def run(query, **params):
            return driver.execute_query(query, params, database_=database).records

        run("CREATE CONSTRAINT fee_id IF NOT EXISTS FOR (n:Fee) REQUIRE n.id IS UNIQUE")
        run("UNWIND $rows AS row MERGE (f:Fee {id: row.id}) SET f += row", rows=checked)
        run("MATCH (f:Fee) WHERE NOT f.id IN $ids DETACH DELETE f", ids=[r["id"] for r in checked])
        run("""MATCH (:Requirement)-[r:HAS_FEE]->(:Fee) DELETE r""")
        missing = run("""UNWIND $rows AS row
                         OPTIONAL MATCH (q:Requirement {id: row.requirement_id})
                         WITH row, q WHERE q IS NULL RETURN DISTINCT row.requirement_id AS id""", rows=checked)
        if missing:
            sys.exit(f"Requirements not in the graph: {[r['id'] for r in missing]}")
        run("""UNWIND $rows AS row
               MATCH (q:Requirement {id: row.requirement_id}), (f:Fee {id: row.id})
               MERGE (q)-[:HAS_FEE]->(f)""", rows=checked)
        count = run("MATCH (:Requirement)-[:HAS_FEE]->(f:Fee) RETURN count(f) AS n")[0]["n"]
    print(f"Loaded {count} checked fees into Neo4j (expected {len(checked)}).")
    if count != len(checked):
        sys.exit("Fee count in Neo4j does not match.")


def main() -> None:
    if "--load-saved" in sys.argv[1:]:       # the saved table as it is, without the official documents
        load(fee_table.read())
        return
    previous = {f.id: f.amount for f in fee_table.read()}
    rows = fee_table.draft_oyo_rows(s12_table()) + [fee_table.Fee(**asdict(f)) for f in fee_table.FROM_SUMMARIES]
    duplicates = [i for i, n in Counter(f.id for f in rows).items() if n > 1]
    if duplicates:
        sys.exit(f"Duplicate fee ids: {duplicates}")
    fee_table.check(rows, page_texts(rows), previous, fee_table.accepted_ids())
    fee_table.write(rows)
    REPORT.write_text(report(rows), encoding="utf-8")
    print(f"{len(rows)} rows, {sum(f.checked for f in rows)} checked; report: {REPORT}")
    if "--load" in sys.argv[1:]:
        load(rows)


if __name__ == "__main__":
    main()
