"""Put back the spaces OCR lost, with Haiku, under a rule that no character may change (Step 8b).

Plan step 3b (docs/plans/pdf-search-index.md, section 5b). Reads the OCR cache step 8 wrote
(knowledge/official_pages/ocr/<id>.json), sends each OCR'd page once to the "spacing" model (Haiku,
low effort, through src/connections/claude.py so provider failover applies), and keeps a returned
line only if it has exactly the OCR line's characters (src/logic/ocr_spacing.py). Results are cached
in knowledge/official_pages/ocr/<id>.spaced.json; rerun steps 8 and 9 afterwards to use them.

PAID: one Haiku call per OCR'd page. Run --dry-run first to see how much would be sent.

Writes  knowledge/official_pages/ocr/<id>.spaced.json
        results/reports/ocr_spacing.md   (lines changed, lines refused by the rule, samples)

Usage:
  python build_knowledge/step8b_fix_ocr_spacing.py --dry-run    free: count pages, lines and tokens
  python build_knowledge/step8b_fix_ocr_spacing.py              send the pages (asks nothing more)
  python build_knowledge/step8b_fix_ocr_spacing.py S13          only these documents
"""

import json
import sys
import time
from pathlib import Path

from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.connections.fallback import attempt_wait, is_unavailable  # noqa: E402
from src.logic.ocr_spacing import SYSTEM_PROMPT, PageResult, respace  # noqa: E402

ROOT = config.ROOT
OCR_DIR = config.OCR_CACHE
REPORT_FILE = config.REPORTS / "ocr_spacing.md"
CHARS_PER_TOKEN = 3.5   # a rough guide for the dry run's estimate


class Lines(BaseModel):
    lines: list[str] = Field(description="One output line for each input line, in the same order.")


def make_ask(usage: dict):
    """A function that sends one page's lines to the spacing model and returns its lines."""
    from strands import Agent

    from src.connections.claude import strands_model

    model = strands_model("spacing")

    def ask(lines: list[str]) -> list[str]:
        prompt = f"{len(lines)} lines follow. Return {len(lines)} lines.\n\n" + "\n".join(lines)
        # a temporary provider problem is tried again, as everywhere else (fallback.py): with only Bedrock
        # configured there is no FallbackModel to do it, and one "internalServerException" stopped the
        # first run after 41 of 46 pages
        attempt = 0
        while True:
            attempt += 1
            try:
                agent = Agent(model=model, system_prompt=SYSTEM_PROMPT, callback_handler=None)
                result = agent(prompt, structured_output_model=Lines)
                break
            except Exception as error:
                wait = attempt_wait("spacing model", error, attempt, None) if is_unavailable(error) else None
                if wait is None:
                    raise
                time.sleep(wait)
        spent = result.metrics.accumulated_usage
        # with prompt caching, inputTokens leaves out what was read from or written to the cache
        usage["input"] += spent.get("inputTokens", 0) + spent.get("cacheReadInputTokens", 0) \
            + spent.get("cacheWriteInputTokens", 0)
        usage["output"] += spent.get("outputTokens", 0)
        usage["calls"] += 1
        return result.structured_output.lines if result.structured_output else []

    return ask


def dry_run(caches: list[Path]) -> None:
    pages = lines = chars = 0
    for cache in caches:
        ocr = json.loads(cache.read_text(encoding="utf-8"))["pages"]
        doc_chars = sum(len(line) for page in ocr.values() for line in page)
        pages, lines, chars = pages + len(ocr), lines + sum(map(len, ocr.values())), chars + doc_chars
        print(f"{cache.stem:4} {len(ocr):>3} pages  {sum(map(len, ocr.values())):>5} lines  {doc_chars:>7,} characters")
    tokens = int(chars / CHARS_PER_TOKEN)
    print(f"\n{pages} model calls; about {tokens:,} tokens of text in, as many out, plus the instructions "
          f"(about {len(SYSTEM_PROMPT) // 4} tokens) on each call. Nothing was sent.")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    caches = sorted((p for p in OCR_DIR.glob("*.json") if not p.name.endswith(".spaced.json")
                     and (not args or p.stem in args)), key=lambda p: int(p.stem[1:]))
    if not caches:
        sys.exit("No OCR cache found; run step 8 first.")
    if "--dry-run" in sys.argv:
        dry_run(caches)
        return

    from src.connections.claude import describe
    usage = {"input": 0, "output": 0, "calls": 0}
    ask, model = make_ask(usage), describe("spacing")
    report = ["# OCR spacing (step 8b)", "",
              (f"Model: {model}. A line is kept only if it has exactly the OCR line's characters; anything else "
              "the model changed is refused and the OCR line kept (src/logic/ocr_spacing.py)."), "",
              "| Source | Pages | Lines | Spacing changed | Lines refused | Pages refused |",
              "|---|---|---|---|---|---|"]
    samples, refusals = [], []
    for cache in caches:
        results: dict[int, PageResult] = respace(cache, ask, model)
        raw = json.loads(cache.read_text(encoding="utf-8"))["pages"]
        line_count = sum(len(r.lines) for r in results.values())
        changed = sum(r.changed for r in results.values())
        refused = sum(r.refused for r in results.values())
        pages_refused = [str(n) for n, r in results.items() if r.page_refused]
        report.append(f"| {cache.stem} | {len(results)} | {line_count} | {changed} | {refused} | "
                      f"{', '.join(pages_refused) or 0} |")
        for number, result in results.items():
            samples += [(cache.stem, number, before, after) for before, after in zip(raw[str(number)], result.lines,
                                                                                     strict=True) if before != after]
            refusals += [(cache.stem, number, before, after) for before, after in result.refusals]
        print(f"OK    {cache.stem:4} {len(results):>3} pages  {changed:>5} lines respaced  {refused:>3} refused")

    report += ["", (f"Calls this run: {usage['calls']} (pages already in the cache are not sent again); "
               f"tokens {usage['input']:,} in, {usage['output']:,} out."), "",
               "## Sample of respaced lines (OCR, then kept)", ""]
    for source, page, before, after in samples[:25]:
        report += [f"- {source} p.{page}: `{before[:110]}`", f"  -> `{after[:120]}`"]
    report += ["", f"## Lines refused by the rule ({len(refusals)})", "",
               "The model changed more than spacing here; the OCR line was kept unchanged.", ""]
    for source, page, before, after in refusals[:25]:
        report += [f"- {source} p.{page}: OCR `{before[:100]}`", f"  model `{after[:100]}`"]
    REPORT_FILE.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\n{usage['calls']} calls, {usage['input']:,} tokens in, {usage['output']:,} out. "
          f"Report in {REPORT_FILE.relative_to(ROOT)}. Rerun steps 8 and 9 to use the respaced lines.")


if __name__ == "__main__":
    main()
