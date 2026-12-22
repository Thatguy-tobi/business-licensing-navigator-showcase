"""Join a table printed over several pages into one, and write its rows as sentences.

S12's fee table (Oyo business premises rates) runs over pages 7 to 14, and the PDF draws it as
eleven separate ruled tables. Read piece by piece, a number loses its meaning: a later piece has no
heading rows, so "20,000.00" no longer says Zone B, registration. Three more things happen at the
page breaks, all measured on S12:
  - a row printed outside the ruled grid becomes loose text ("(i) 1-2 PUMPS 20,000.00 10,000.00 ...",
    "53 PLASTIC INDUSTRY 500,000.00 ...");
  - a label wrapped onto the line above its row becomes a paragraph or heading of its own
    ("PRIVATE NURSERY & PRY." above "7 SCHOOLS", "REGISTRATION OF ASSOCIATION OF" above
    "60 ARTISANS/TRADERS ...");
  - the heading rows repeat on every page, once with columns missing (page 10).

join_tables walks the blocks once. A table with amounts and heading rows starts a run. The run
takes in every following piece with the same columns, every text block that is a row (a serial
number, a label and as many amounts as the table has amount columns, or a serial number and a
label alone for a group such as "8 HEALTH SECTOR"), and a capitals-only line directly above such a
row, which is the first line of its label. The run ends at anything else. The result is one table
with column names and the page of every row. No number is typed: each comes from the PDF's text.
Tables without amounts (S4's forms) are left as they are.

row_sentences writes each row as one sentence with its column names, so a number is never cut off
from what it is for: "HEALTH SECTOR, HOSPITALS & CLINICS (S/N (i)): ZONE A IBADAN REGISTRATION:
20,000.00; ...". The chunker uses these sentences (plan step 3).
"""

import re

from .document_blocks import Block

AMOUNT = r"\d{1,3}(?:,\d{3})*(?:\.\d{2})?"
SERIAL = r"\d{1,3}(?:\s*\([ivx]{1,4}\))?|\([ivx]{1,4}\)|\([a-z]\)"
SERIAL_CELL = re.compile(rf"^(?:{SERIAL})$", re.IGNORECASE)
TEXT_ROW = re.compile(rf"^(?P<serial>{SERIAL})\s+(?P<label>.+?)(?P<amounts>(?:\s+{AMOUNT})+)$", re.IGNORECASE)
GROUP_LINE = re.compile(r"^(?P<serial>\d{1,3})\s+(?P<label>[A-Z][A-Z0-9 &/.,'()-]*?)\s*:?$")
CAPITALS_ONLY = re.compile(r"^[A-Z][A-Z &/.,'()-]{3,59}$")
LABEL_COLUMNS = 2   # serial number and label; the rest are amounts


def _is_amount(cell: str | None) -> bool:
    return bool(re.fullmatch(AMOUNT, cell or ""))


def _is_heading_row(row: list[str]) -> bool:
    """A heading row has no serial number and no amount ("S/N", "ZONE A", "REGISTRATION")."""
    return not SERIAL_CELL.match(row[0] or "") and not any(_is_amount(c) for c in row[LABEL_COLUMNS:])


def _has_amounts(block: Block) -> bool:
    return any(_is_amount(cell) for row in block.rows for cell in row[LABEL_COLUMNS:])


def column_names(heading_rows: list[list[str]], width: int) -> list[str]:
    """One name per column from the heading rows. A heading spreads right over the empty cells next
    to it: "ZONE A" over registration and renewal names both, and "CATEGORIZATION" over all the
    amount columns is part of every amount column's name. Nothing printed in the heading is dropped."""
    names: list[list[str]] = [[] for _ in range(width)]
    for row in heading_rows:
        row = (row + [""] * width)[:width]
        for col, cell in enumerate(row):
            if not cell:
                continue
            if col < LABEL_COLUMNS:
                names[col].append(cell)
                continue
            end = next((c for c in range(col + 1, width) if row[c]), width)
            for target in range(col, end):
                names[target].append(cell)
    return [" ".join(parts) for parts in names]


def _row_from_text(text: str, amount_columns: int) -> list[str] | None:
    """A row printed as plain text: serial, label, then exactly the table's number of amounts; or
    a group line, serial and label alone."""
    match = TEXT_ROW.match(text)
    if match:
        amounts = match["amounts"].split()
        if len(amounts) == amount_columns:
            return [match["serial"], match["label"].strip(), *amounts]
    group = GROUP_LINE.match(text)
    if group:
        return [group["serial"], group["label"].strip()] + [""] * amount_columns
    return None


def join_tables(blocks: list[Block]) -> tuple[list[Block], list[str]]:
    """Join each amounts table and the rows that belong to it into one table. Returns the blocks and a
    note of every row taken from loose text, for the report."""
    out: list[Block] = []
    moved: list[str] = []
    run: Block | None = None
    label: Block | None = None      # a capitals line that may be the first line of the next row's label

    def end_run() -> None:
        nonlocal run, label
        if label is not None:
            out.append(label)
            label = None
        run = None

    def add(row: list[str], page: int | None) -> None:
        nonlocal label
        if label is not None:
            row[1] = f"{label.text} {row[1]}"
            label = None
        run.rows.append(row)
        run.row_pages.append(page)

    for block in blocks:
        if block.kind == "table" and block.rows and _has_amounts(block):
            width = max(len(row) for row in block.rows)
            heading = []
            for row in block.rows:
                if not _is_heading_row(row):
                    break
                heading.append(row)
            names = column_names(heading, width) if heading else None
            if run is None or (names and names != run.columns) or width != len(run.columns):
                end_run()
                if names is None:
                    out.append(block)        # amounts but no heading rows to name them: leave as it is
                    continue
                run = Block("table", page=block.page, rows=[], columns=names, row_pages=[])
                out.append(run)
            for row in block.rows[len(heading):]:
                add((row + [""] * width)[:width], block.page)
            continue

        if block.kind == "table" and run is not None and all(_is_heading_row(r) for r in block.rows):
            continue                         # heading rows repeated alone, once with columns missing (S12 p.10)

        if run is not None and block.kind in ("paragraph", "item", "heading"):
            row = _row_from_text(block.text, len(run.columns) - LABEL_COLUMNS)
            if row is not None:
                add(row, block.page)
                moved.append(f"p.{block.page}: {block.text}")
                continue
            if label is None and CAPITALS_ONLY.match(block.text):
                label = block
                continue
        end_run()
        out.append(block)
    end_run()
    return out, moved


def row_sentences(table: Block) -> list[tuple[int | None, str]]:
    """Each data row as one sentence with its column names, and the page it is printed on. A row with
    a label and no amounts is a group ("8 HEALTH SECTOR"); the rows under it carry its name until the
    next numbered row."""
    if not table.columns:
        return []
    sentences, group = [], None
    pages = table.row_pages or [table.page] * len(table.rows)
    for row, page in zip(table.rows, pages, strict=True):
        serial, label, amounts = row[0], row[1].rstrip(" :-"), row[LABEL_COLUMNS:]
        if not any(amounts):
            group = f"{label} (S/N {serial})" if serial else label
            continue
        if re.fullmatch(r"\d{1,3}", serial or ""):
            group = None
        name = f"{group}, {label}" if group else label
        values = "; ".join(f"{column}: {value}"
                           for column, value in zip(table.columns[LABEL_COLUMNS:], amounts, strict=False) if value)
        sentences.append((page, f"{name} (S/N {serial}): {values}."))
    return sentences
