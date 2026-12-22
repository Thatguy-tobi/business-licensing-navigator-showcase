"""Put back the spaces OCR loses, without letting the model change a single character (plan step 3b).

OCR often runs words together ("OYOSTATEGOVERNMENT", "TheProfessional/Business"), which makes
those pages harder to find in search. A language model can put the spaces back, but a model asked to
"correct" text can also change it, and a changed amount is the one error the Navigator cannot accept.

So the model is asked only to add or remove spaces, and the rule that matters is enforced here, in
code: a line the model returns is kept only if, with all whitespace removed, it is exactly the same
as the OCR line with all whitespace removed, and every number in it reads the same (so no space can
split "1,500" into "1, 500"). "OYOSTATEGOVERNMENT" -> "OYO STATE GOVERNMENT" passes; any change to
a digit, letter, code or punctuation fails, and the OCR line is kept as it was. A reply
with a different number of lines is refused for the whole page. No number can change, whatever the
model writes.

Results are kept beside the OCR cache (knowledge/official_pages/ocr/<id>.spaced.json), keyed by the
PDF's sha256, the OCR method, the model and PROMPT_VERSION, so a page is sent once, and the reader
(step 8) uses them only while all of those still match.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .numbers import NUMBER

PROMPT_VERSION = 1
SYSTEM_PROMPT = """You restore the spaces that OCR lost between words in text read from scanned Nigerian \
government documents. The text is in English, with names, place names, acronyms (CAC, NAFDAC, OYIRS, MDA), \
revenue codes (BVC231, MVREGTRAILERSTD) and amounts (N50,000.00).

You may ONLY add spaces where words have been run together, or remove a space that splits one word. \
Change nothing else: keep every letter, digit, symbol and punctuation mark exactly as it is, in the same \
order, even when a word looks misspelt or a number looks wrong. Keep codes and amounts exactly as written; \
do not put spaces inside them. If you are unsure, leave the line as it is.

Return exactly one output line for each input line, in the same order."""

Ask = Callable[[list[str]], list[str]]   # sends a page's lines to a model, returns its lines


@dataclass
class PageResult:
    lines: list[str]
    changed: int = 0                    # lines whose spacing was changed and kept
    refused: int = 0                    # lines the model changed beyond spacing, kept as OCR read them
    page_refused: bool = False          # the reply had the wrong number of lines
    refusals: list[tuple[str, str]] = field(default_factory=list)   # (OCR line, what the model wrote)




def same_characters(original: str, spaced: str) -> bool:
    """True when the two lines differ only in whitespace AND read the same numbers. The second part
    matters: "1,500" -> "1, 500" keeps every character but would read as two numbers, 1 and 500."""
    return re.sub(r"\s", "", original) == re.sub(r"\s", "", spaced) and NUMBER.findall(original) == NUMBER.findall(spaced)


def apply_rule(original: list[str], reply: list[str]) -> PageResult:
    """Keep each reply line only if it has exactly the original's characters; otherwise the original."""
    if len(reply) != len(original):
        return PageResult(lines=list(original), page_refused=True)
    result = PageResult(lines=[])
    for before, after in zip(original, reply, strict=True):
        after = re.sub(r"\s+", " ", after).strip()
        if not same_characters(before, after):
            result.lines.append(before)
            result.refused += 1
            result.refusals.append((before, after))
        else:
            result.lines.append(after)
            result.changed += after != before
    return result


def cache_file(ocr_cache: Path) -> Path:
    return ocr_cache.with_name(ocr_cache.stem + ".spaced.json")


def respace(ocr_cache: Path, ask: Ask, model: str) -> dict[int, PageResult]:
    """Respace every OCR'd page in a document's OCR cache, sending each page once (cached)."""
    ocr = json.loads(ocr_cache.read_text(encoding="utf-8"))
    path = cache_file(ocr_cache)
    key = {"sha256": ocr["sha256"], "ocr_method": ocr.get("method"), "model": model, "prompt_version": PROMPT_VERSION}
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if {k: cache.get(k) for k in key} != key:
        cache = {**key, "pages": {}}
    results = {}
    for number, lines in sorted(ocr["pages"].items(), key=lambda item: int(item[0])):
        if number not in cache["pages"]:
            outcome = apply_rule(lines, ask(lines))
            cache["pages"][number] = {"lines": outcome.lines, "changed": outcome.changed, "refused": outcome.refused,
                                      "page_refused": outcome.page_refused, "refusals": outcome.refusals}
            path.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
        saved = cache["pages"][number]
        results[int(number)] = PageResult(lines=saved["lines"], changed=saved["changed"], refused=saved["refused"],
                                          page_refused=saved["page_refused"],
                                          refusals=[tuple(r) for r in saved["refusals"]])
    return results


def spaced_lines(ocr_cache: Path, raw: dict[int, list[str]]) -> dict[int, list[str]] | None:
    """The respaced lines for the reader, or None when there are none for this exact OCR. Each line is
    checked against the OCR line again, so a hand-edited cache file cannot change a character either."""
    path = cache_file(ocr_cache)
    if not path.exists() or not ocr_cache.exists():
        return None
    ocr = json.loads(ocr_cache.read_text(encoding="utf-8"))
    cache = json.loads(path.read_text(encoding="utf-8"))
    if cache.get("sha256") != ocr["sha256"] or cache.get("ocr_method") != ocr.get("method") \
            or cache.get("prompt_version") != PROMPT_VERSION:
        return None
    out = {}
    for number, lines in raw.items():
        saved = cache["pages"].get(str(number), {}).get("lines")
        if saved is None or len(saved) != len(lines) or not all(map(same_characters, lines, saved)):
            out[number] = lines
        else:
            out[number] = saved
    return out
