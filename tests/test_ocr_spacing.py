"""The OCR spacing fix (step 8b), tested with a fake model: free, no network.

The fake model does what a careless model might: puts spaces back, but also "corrects" an amount,
drops a line, or rewrites a word. Only the spacing may survive.
"""

import json
import shutil

import pytest

from src import config
from src.logic import ocr_spacing
from src.logic.document_blocks import to_markdown
from src.logic.document_check import check_complete
from src.logic.ocr_spacing import apply_rule, respace, same_characters, spaced_lines
from src.logic.reading_pdfs import read_pdf

RAW = config.OFFICIAL_PAGES / "raw"


def test_only_spacing_may_change():
    assert same_characters("OYOSTATEGOVERNMENT", "OYO STATE GOVERNMENT")
    assert same_characters("Registratio n fee", "Registration fee")
    assert not same_characters("BOARD 1,500", "BOARD 15,000")          # a changed amount
    assert not same_characters("Governinen", "Government")              # a spelling fix is not spacing
    # a space inside a number keeps every character but would read as two numbers: refused
    assert not same_characters("FEE 1,500", "FEE 1, 500")
    assert same_characters("BVC231", "BVC 231")           # allowed: the number 231 still reads 231
    assert same_characters("RATE2,500.00", "RATE 2,500.00")


def test_a_reply_is_kept_line_by_line_and_an_amount_change_is_refused():
    ocr = ["OYOSTATEGOVERNMENT", "SOBO BUS 1,500", "TheProfessional/Business Registration"]
    reply = ["OYO STATE GOVERNMENT", "SOBO BUS 15,000", "The Professional/Business  Registration"]
    result = apply_rule(ocr, reply)
    assert result.lines == ["OYO STATE GOVERNMENT", "SOBO BUS 1,500", "The Professional/Business Registration"]
    assert result.changed == 2 and result.refused == 1
    assert result.refusals == [("SOBO BUS 1,500", "SOBO BUS 15,000")]


def test_a_reply_with_the_wrong_number_of_lines_is_refused_for_the_whole_page():
    ocr = ["LINEONE", "LINETWO", "LINETHREE"]
    result = apply_rule(ocr, ["LINE ONE", "LINE TWO"])
    assert result.page_refused and result.lines == ocr and result.changed == 0


@pytest.fixture
def s13_cache(tmp_path):
    source = config.OCR_CACHE / "S13.json"
    if not source.exists():
        pytest.skip("S13 has not been read by OCR on this machine (run step 8)")
    copy = tmp_path / "S13.json"
    shutil.copy(source, copy)
    return copy


def spacing_model(calls: list):
    """A fake model: splits run-together words it knows, and also tries to change 1,500 to 15,000."""
    words = {"OYOSTATEGOVERNMENT": "OYO STATE GOVERNMENT", "INTRODUCTION:": "INTRODUCTION:"}

    def ask(lines):
        calls.append(len(lines))
        return [words.get(line, line.replace("1,500", "15,000")) for line in lines]

    return ask


def test_each_page_is_sent_once_and_the_cache_is_reused(s13_cache):
    calls = []
    first = respace(s13_cache, spacing_model(calls), "fake model")
    pages = len(json.loads(s13_cache.read_text(encoding="utf-8"))["pages"])
    assert len(calls) == pages
    again = respace(s13_cache, lambda lines: pytest.fail("sent twice"), "fake model")
    assert {n: r.lines for n, r in again.items()} == {n: r.lines for n, r in first.items()}


def test_a_new_prompt_version_sends_the_pages_again(s13_cache, monkeypatch):
    calls = []
    respace(s13_cache, spacing_model(calls), "fake model")
    monkeypatch.setattr(ocr_spacing, "PROMPT_VERSION", ocr_spacing.PROMPT_VERSION + 1)
    respace(s13_cache, spacing_model(calls), "fake model")
    assert len(calls) == 2 * len(json.loads(s13_cache.read_text(encoding="utf-8"))["pages"])


def test_a_hand_edited_cache_cannot_change_a_character(s13_cache):
    respace(s13_cache, spacing_model([]), "fake model")
    spaced_file = ocr_spacing.cache_file(s13_cache)
    cache = json.loads(spaced_file.read_text(encoding="utf-8"))
    first_page = next(iter(cache["pages"]))
    cache["pages"][first_page]["lines"][0] = "OYO STATE GOVERNMENT 999,999"     # tampered
    spaced_file.write_text(json.dumps(cache), encoding="utf-8")
    raw = {int(n): lines for n, lines in json.loads(s13_cache.read_text(encoding="utf-8"))["pages"].items()}
    assert spaced_lines(s13_cache, raw)[int(first_page)] == raw[int(first_page)]   # the whole page falls back


def test_step_8_uses_the_respaced_lines_and_says_so(s13_cache):
    respace(s13_cache, spacing_model([]), "fake model")
    document = read_pdf(RAW / "S13.pdf", ocr_cache=s13_cache)
    assert document.ocr_lines[1][0] == "OYO STATE GOVERNMENT"
    assert document.respaced_pages and 1 in document.respaced_pages
    markdown = to_markdown({"id": "S13", "regulator": "", "title": "", "url": ""}, document)
    assert "spaces restored by a model, characters unchanged" in markdown
    check = check_complete(RAW / "S13.pdf", config.OFFICIAL_PAGES / "S13.txt", markdown, document)
    assert check.missing == [] and check.missing_numbers == {}


def test_without_a_respaced_cache_step_8_reads_the_ocr_as_before(s13_cache):
    document = read_pdf(RAW / "S13.pdf", ocr_cache=s13_cache)
    assert document.respaced_pages == []
    assert document.ocr_lines[1][0] == "OYOSTATEGOVERNMENT"
