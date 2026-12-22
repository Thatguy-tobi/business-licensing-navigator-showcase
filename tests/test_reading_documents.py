"""The document readers (step 8): free, no model or network calls.

Two kinds of test:
  - the rules on small made-up inputs (headings, split words, Markdown), so they run anywhere;
  - the real documents in knowledge/official_pages/raw/, checking what the plan's measurements
    found. Documents that are not here are skipped.
"""

import collections
import functools

import pytest

from src import config
from src.logic.document_blocks import Block, Document, outline, to_markdown
from src.logic.document_check import check_complete
from src.logic.reading_pdfs import Line, heading_level, read_pdf, repair_split_words
from src.logic.reading_web_pages import read_web_page
from src.logic.tables import column_names, join_tables, row_sentences

RAW = config.OFFICIAL_PAGES / "raw"


def line(text: str, bold: float = 0.0, size: float = 11.0, x1: float = 300.0) -> Line:
    return Line(text=text, page=1, top=100, bottom=111, x1=x1, size=size, bold=bold, page_height=842)


@functools.cache
def read(source_id: str) -> Document:
    path = next((p for p in RAW.glob(f"{source_id}.*") if p.suffix in (".pdf", ".html", ".mhtml")), None)
    if path is None:
        pytest.skip(f"{source_id} is not on this machine")
    return read_pdf(path) if path.suffix == ".pdf" else read_web_page(path)


def text_of(document: Document) -> str:
    return "\n".join(b.text for b in document.blocks) + "\n".join(
        cell for b in document.blocks if b.rows for row in b.rows for cell in row)


# ---- the rules ----

def test_numbered_bold_heading_takes_its_level_from_the_numbering():
    assert heading_level(line("2.0 Structure of the Premises:", bold=1), 11, 1, 500) == 1
    assert heading_level(line("3.2 Second Inspection", bold=1), 11, 1, 500) == 2
    assert heading_level(line("2.2.3 Application from Abroad", bold=1), 11, 1, 500) == 3


def test_plain_numbered_heading_needs_a_short_line_and_the_next_number():
    assert heading_level(line("4. Application"), 12, 1, 500, last_top=3) == 1
    assert heading_level(line("16. Design layout of premises"), 12, 1, 500, last_top=3) is None
    # a wrapped numbered sentence reaches the right margin
    assert heading_level(line("1. This numbered sentence runs on to the margin and in", x1=495), 12, 1, 500) is None
    # deeper numbering in plain type is a list item, not a heading
    assert heading_level(line("4.1.2 Evidence of Trademark Registration"), 12, 1, 500, last_top=4) is None


def test_dates_amounts_and_sentences_are_not_headings():
    assert heading_level(line("13 January 2025", bold=1), 11, 1, 500) is None
    assert heading_level(line("2 000 naira", bold=1), 11, 1, 500) is None
    assert heading_level(line("it shall be from front main doors", bold=1), 11, 1, 500) is None


def test_bold_line_without_a_number_sits_below_the_last_numbered_heading():
    assert heading_level(line("PREFACE", bold=1), 11, 1, 500) == 2
    assert heading_level(line("Step II", bold=1), 11, 2, 500) == 3


def test_split_word_is_joined_only_when_the_whole_word_is_known():
    words = collections.Counter({"apart": 2, "apa": 1, "rt": 1, "in": 9, "valid": 3, "invalid": 1})
    pairs = collections.Counter({("apa", "rt"): 1, ("in", "valid"): 1})
    assert repair_split_words("(f) Apa rt from those", words, pairs) == ("(f) Apart from those", ["Apa rt -> Apart"])
    # both pieces are real words elsewhere, so "in valid" is left alone
    assert repair_split_words("in valid", words, pairs)[0] == "in valid"


def test_markdown_marks_pages_scans_and_the_unchecked_status():
    document = Document(blocks=[
        Block("heading", "1.0 Introduction", level=1, page=1),
        Block("paragraph", "Some text.", page=1),
        Block("item", "(a) first", page=2),
        Block("image_page", page=3),
        Block("table", page=4, rows=[["Sector", "Fee"], ["Banks", "100,000.00"]]),
    ])
    markdown = to_markdown({"id": "S0", "regulator": "R", "title": "T", "url": "u", "format": "pdf"}, document)
    assert "not checked by a person" in markdown
    assert "Amounts must not be quoted from this file" in markdown
    assert "<!-- page 1 -->\n\n## 1.0 Introduction" in markdown
    assert "<!-- page 2 -->\n\n- (a) first" in markdown
    assert "<!-- page 3: scanned image with no text layer; OCR not run yet -->" in markdown
    assert "| Banks | 100,000.00 |" in markdown


# ---- the real documents ----


def test_s4_sections_are_headings_and_its_numbered_requirements_are_items():
    document = read("S4")
    headings = [b.text for b in outline(document)]
    assert "4. Application" in headings and "6. Tariffs" in headings
    items = [b.text for b in document.blocks if b.kind == "item"]
    assert any(t.startswith("4.1.2 Evidence of Trademark Registration") for t in items)
    assert not any(h.startswith("1.1.") for h in headings)
    assert "Page 3 of 11" not in text_of(document)


def test_s8_split_word_is_repaired_and_amounts_are_kept():
    document = read("S8")
    assert "Apa rt" not in text_of(document)
    assert "Apa rt -> Apart" in document.repaired_words
    assert "the amount payable is N100,000" in text_of(document)


def test_s12_fee_table_keeps_the_commercial_banks_row():
    rows = [row for b in read("S12").blocks if b.kind == "table" for row in b.rows]
    banks = next(row for row in rows if "COMMERCIAL BANKS" in row)
    assert banks[banks.index("COMMERCIAL BANKS") + 1:][:2] == ["100,000.00", "50,000.00"]


def test_scanned_pages_are_listed_not_dropped_and_blank_pages_are_skipped():
    assert [b.page for b in read("S13").blocks if b.kind == "image_page"] == [1, 2, 3]
    # S20's first page is a scan too: a full-page image under someone else's poor text layer
    assert sum(b.kind == "image_page" for b in read("S20").blocks) == 39
    assert read("S8").blank_pages == [6] and read("S12").blank_pages == [6]
    assert not any(b.kind == "image_page" for b in read("S8").blocks)


def test_s9_questions_are_headings_with_answers_below():
    document = read("S9")
    headings = [b.text for b in outline(document)]
    assert sum(h.endswith("?") for h in headings) >= 150
    assert "How to create a Corporate Tax PayerID in Lagos State." in headings
    # a question printed with its answer inside the heading is split in two
    assert "When did IBILE-Hub start operation?" in headings
    position = next(i for i, b in enumerate(document.blocks) if b.text == "When did IBILE-Hub start operation?")
    assert document.blocks[position + 1].text.startswith("It went live")


@pytest.mark.parametrize("source_id", ["S4", "S5", "S8", "S12", "S16"])
def test_pdf_markdown_has_every_line_and_number_of_the_original(source_id):
    """Apart from running headers, nothing in a PDF's text layer may go missing, least of all a number."""
    document = read(source_id)
    path = RAW / f"{source_id}.pdf"
    markdown = to_markdown({"id": source_id, "regulator": "", "title": "", "url": ""}, document)
    check = check_complete(path, config.OFFICIAL_PAGES / f"{source_id}.txt", markdown, document)
    assert check.missing == []
    assert check.missing_numbers == {}
    assert check.lines > 0


def test_completeness_check_catches_a_dropped_number():
    document = read("S12")
    markdown = to_markdown({"id": "S12", "regulator": "", "title": "", "url": ""}, document)
    damaged = markdown.replace("| 1 | COMMERCIAL BANKS | 100,000.00 |", "| 1 | COMMERCIAL BANKS | 10,000.00 |", 1)
    assert damaged != markdown
    check = check_complete(RAW / "S12.pdf", config.OFFICIAL_PAGES / "S12.txt", damaged, document)
    assert check.missing_numbers.get("100,000.00") == 1


def test_tab_buttons_are_content_and_lone_buttons_are_not():
    company_types = [b.text for b in read("S2").blocks if b.kind == "item"]
    assert {"Private/Public", "Limited/unlimited", "Mortgages Reg", "Other Statutory"} <= set(company_types)
    assert {"Individuals", "Corporate", "Others"} <= {b.text for b in read("S3").blocks if b.kind == "item"}
    portal = text_of(read("S15"))
    assert "How To Pay Your Tax" in portal     # guidance kept inside a pop-up window
    assert "Okay" not in [b.text for b in read("S15").blocks]


def test_web_pages_drop_furniture_and_comments_but_keep_the_article():
    news = text_of(read("S18"))
    assert "Tax Clearance Certificate" in news and len(news) > 2000
    assert "Close content-container" not in news
    assert "Leave a Reply" not in news
    assert next(b.text for b in outline(read("S2"))) == "Company Registration"


# ---- tables joined across pages (S12) ----

def test_column_names_spread_over_the_columns_they_head():
    heading = [["S/N", "CLASSIFICATIONS", "CATEGORIZATION", "", "", ""],
               ["", "", "ZONE A", "", "ZONE B", ""],
               ["", "SECTOR", "REGISTRATION", "RENEWAL", "REGISTRATION", "RENEWAL"]]
    assert column_names(heading, 6) == [
        "S/N", "CLASSIFICATIONS SECTOR", "CATEGORIZATION ZONE A REGISTRATION", "CATEGORIZATION ZONE A RENEWAL",
        "CATEGORIZATION ZONE B REGISTRATION", "CATEGORIZATION ZONE B RENEWAL"]


def test_join_tables_takes_in_continuations_stray_rows_and_wrapped_labels():
    heading = [["S/N", "SECTOR", "ZONE A", ""], ["", "", "REGISTRATION", "RENEWAL"]]
    blocks = [
        Block("table", page=1, rows=[*heading, ["1", "BANKS", "100,000.00", "50,000.00"]]),
        Block("item", "(i) 1-2 PUMPS 20,000.00 10,000.00", page=1),           # printed outside the grid
        Block("table", page=2, rows=[["2", "SHOPS", "2,000.00", "1,000.00"]]),  # no heading rows
        Block("paragraph", "PRIVATE NURSERY & PRY.", page=2),                  # first line of a label
        Block("heading", "7 SCHOOLS", level=1, page=2),                        # a group row
        Block("table", page=3, rows=[*heading, ["(i)", "1 - 50 STUDENTS", "30,000.00", "20,000.00"]]),
        Block("paragraph", "Payment is made at the bank.", page=3),
    ]
    joined, moved = join_tables(blocks)
    assert [b.kind for b in joined] == ["table", "paragraph"]
    table = joined[0]
    assert table.columns == ["S/N", "SECTOR", "ZONE A REGISTRATION", "ZONE A RENEWAL"]
    assert [row[1] for row in table.rows] == ["BANKS", "1-2 PUMPS", "SHOPS", "PRIVATE NURSERY & PRY. SCHOOLS",
                                              "1 - 50 STUDENTS"]
    assert table.row_pages == [1, 1, 2, 2, 3]
    assert moved == ["p.1: (i) 1-2 PUMPS 20,000.00 10,000.00", "p.2: 7 SCHOOLS"]
    assert row_sentences(table)[-1] == (
        3, ("PRIVATE NURSERY & PRY. SCHOOLS (S/N 7), 1 - 50 STUDENTS (S/N (i)): ZONE A REGISTRATION: 30,000.00; "
           "ZONE A RENEWAL: 20,000.00."))


def test_a_text_row_needs_exactly_the_tables_number_of_amounts():
    blocks = [Block("table", page=1, rows=[["S/N", "SECTOR", "FEE", "RENEWAL"], ["1", "BANKS", "100.00", "50.00"]]),
              Block("paragraph", "3 Applicants pay 100.00 within 30 days", page=1)]
    joined, moved = join_tables(blocks)
    assert moved == [] and joined[-1].kind == "paragraph"


def test_s12_fee_table_is_one_table_with_named_columns():
    document = read("S12")
    tables = [b for b in document.blocks if b.kind == "table"]
    assert len(tables) == 1
    table = tables[0]
    assert len(table.rows) == 84 and min(table.row_pages) == 7 and max(table.row_pages) == 14
    assert table.columns[2] == "CATEGORIZATION ZONE A IBADAN REGISTRATION"
    assert table.columns[7] == "CATEGORIZATION ZONE C IBARAPA/OKE- OGUN RENEWAL"
    assert len(document.rows_moved) == 6
    # a row's name is its group's name and serial, then its own label: "HEALTH SECTOR (S/N 8), ..."
    sentences = {s.split(": ")[0]: (page, s) for page, s in row_sentences(table)}
    page, hospitals = sentences["HEALTH SECTOR (S/N 8), HOSPITALS & CLINICS (S/N (i))"]
    assert page == 8 and "CATEGORIZATION ZONE B OYO/OGBOMOSO REGISTRATION: 15,000.00" in hospitals
    assert sentences["PETROL STATIONS (S/N 25), 1-2 PUMPS (S/N (i))"][0] == 10    # was loose text on page 10
    assert "PRIVATE NURSERY & PRY. SCHOOLS (S/N 7), 51 STUDENTS & ABOVE (S/N (ii))" in sentences
    assert "REGISTRATION OF ASSOCIATION OF ARTISANS/TRADERS (S/N 60)" in sentences


# ---- OCR ----

def test_ocr_lines_keep_the_rows_of_a_skewed_table_apart():
    """Each box overlaps the next row a little, as on S20's tilted scans. Grouping by a growing
    top-to-bottom range chained every row into one line; grouping by centre keeps them apart."""
    from src.logic.ocr import _reading_order
    boxes = []
    for row in range(5):
        top = row * 16                       # rows 16 px apart, boxes 20 px tall: neighbours overlap
        cells = [f"{row + 101}", f"BVC{row}", "MVREG", f"{row + 1},000.00"]
        # each cell 3 px lower than the one before it: the page is tilted
        boxes += [((col * 80, top + col * 3, col * 80 + 70, top + col * 3 + 20), cell) for col, cell in enumerate(cells)]
    assert _reading_order(boxes) == [f"{r + 101} BVC{r} MVREG {r + 1},000.00" for r in range(5)]


def test_ocr_uses_its_cache_and_never_reads_a_page_twice(tmp_path, monkeypatch):
    from src.logic import ocr
    monkeypatch.setattr(ocr, "ocr_image", lambda data, rotate=0: "TRADE REGISTRATION\nFEE 5,000")
    cache = tmp_path / "S13.json"
    first = ocr.ocr_pdf_pages(RAW / "S13.pdf", [1, 2], cache)
    assert first == {1: ["TRADE REGISTRATION", "FEE 5,000"], 2: ["TRADE REGISTRATION", "FEE 5,000"]}
    monkeypatch.setattr(ocr, "ocr_image", lambda data, rotate=0: pytest.fail("read again"))
    assert ocr.ocr_pdf_pages(RAW / "S13.pdf", [1, 2], cache) == first


@pytest.mark.parametrize("source_id", ["S13", "S17", "S19", "S20"])
def test_ocr_pages_are_complete_and_marked(source_id):
    cache = config.OCR_CACHE / f"{source_id}.json"
    if not cache.exists():
        pytest.skip("OCR has not been run on this machine (step 8)")
    document = read_pdf(RAW / f"{source_id}.pdf", ocr_cache=cache)
    assert document.ocr_lines and all(b.ocr for b in document.blocks if b.page in document.ocr_lines)
    markdown = to_markdown({"id": source_id, "regulator": "", "title": "", "url": ""}, document)
    assert "OCR: read from a scanned image" in markdown
    check = check_complete(RAW / f"{source_id}.pdf", config.OFFICIAL_PAGES / f"{source_id}.txt", markdown, document)
    assert check.missing == [] and check.missing_numbers == {}
