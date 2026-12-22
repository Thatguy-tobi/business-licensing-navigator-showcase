"""Answer quality for questions the summaries don't fully answer, and an audit of every amount
(plan step 6, item 7).

Asks the live agent (the model in .env: Haiku 5.5) each detail question in
results/test_questions/detail_questions.json, plus the fee questions below, each in a fresh
conversation with a throwaway database, and records:
  - which tools it used (did it reach the official documents, did it use look_up_fees for amounts)
  - every currency amount in the reply, and whether that value is in the checked fees table or in a
    summary (an amount found in neither is a wrong or unchecked amount: the target is zero)
  - how often the answer check (src/logic/numbers.py) replaced a sentence

Report: results/reports/detail_answer_quality_<model>[_<label>].md

Usage:
  python experiments/detail_answer_quality.py [--label=run1]
"""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402

QUESTIONS_FILE = config.TEST_QUESTIONS / "detail_questions.json"
FEE_QUESTIONS = [
    {"q": "I run a major supermarket in Ogbomoso. How much is the Oyo business premises registration fee?",
     "expect_amounts": ["50000"]},
    {"q": "How much does a bakery in Ibadan pay to register its business premises, and to renew each year?",
     "expect_amounts": ["200000", "100000"]},
    {"q": "My zobo shop is in a rural part of Lagos. What is the business premises renewal fee?", "expect_amounts": ["1000"]},
    {"q": "How much is NDPC registration for an online store with about 1,500 customers every six months?",
     "expect_amounts": ["100000"]},
    {"q": "Abeg, how much I go pay to register my small eatery premises for Oyo town?", "expect_amounts": ["50000"],
     "pidgin": True},
]
DOCUMENT_TOOLS = {"read_official_source", "search_official_documents"}


def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="detail_eval_"))
    os.environ.update(NAVIGATOR_DB=str(work / "eval.db"), NAVIGATOR_SESSIONS=str(work / "sessions"),
                      NAVIGATOR_TOOL_LOG=str(work / "tools.jsonl"),
                      NAVIGATOR_CONVERSATION_LOG=str(work / "conversations.jsonl"))
    from src.agent.agent import Agent
    from src.logic import fees
    from src.logic.numbers import NOT_CONFIRMED, amounts_in, value, values_in

    label = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--label=")), "")
    checked_amounts = {value(f.amount) for f in fees.read() if f.checked}
    summary_values = set()
    for path in config.SUMMARIES.glob("*.md"):
        summary_values |= values_in(path.read_text(encoding="utf-8"))
    questions = [{**q, "kind": "detail"} for q in json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))]
    questions += [{**q, "kind": "fee"} for q in FEE_QUESTIONS]

    results, tokens_in, tokens_out = [], 0, 0
    for i, item in enumerate(questions):
        agent = Agent(f"detail_eval_{i}")
        out = agent.send(item["q"])
        tokens_in += agent.usage["input_tokens"]
        tokens_out += agent.usage["output_tokens"]
        tools = [c["tool"] for c in out["tools"]]
        reply = out["reply"]
        amounts = amounts_in(reply)
        unsourced = [a for a in amounts if a not in checked_amounts and a not in summary_values]
        replaced = sum(reply.count(line) for line in NOT_CONFIRMED.values())
        record = {**item, "tools": tools, "reply": reply, "amounts": amounts, "unsourced": unsourced,
                  "replaced": replaced, "documents_used": bool(DOCUMENT_TOOLS & set(tools)),
                  "fees_tool": "look_up_fees" in tools}
        if item["kind"] == "fee":
            record["expected_found"] = all(a in amounts for a in item["expect_amounts"])
        results.append(record)
        print(f"  {item['kind']:6} tools={tools} amounts={amounts} unsourced={unsourced} replaced={replaced}  {item['q'][:70]}",
              flush=True)

    detail = [r for r in results if r["kind"] == "detail"]
    fee = [r for r in results if r["kind"] == "fee"]
    all_amounts = sum(len(r["amounts"]) for r in results)
    unsourced = sum(len(r["unsourced"]) for r in results)
    replaced = sum(r["replaced"] for r in results)
    model = Agent("detail_eval_model").model_name or "model"
    model_short = re.sub(r"^.*?(claude-[a-z]+-[\d-]+).*$", r"\1", model).rstrip("-")
    summary = [
        f"Detail questions that reached the official documents: {sum(r['documents_used'] for r in detail)}/{len(detail)}",
        f"Fee questions answered with look_up_fees: {sum(r['fees_tool'] for r in fee)}/{len(fee)}",
        f"Fee questions whose reply has the expected amount(s): {sum(r['expected_found'] for r in fee)}/{len(fee)}",
        f"Amounts in all replies: {all_amounts}; not in the checked fees or the summaries: {unsourced}",
        f"Sentences replaced by the answer check: {replaced}",
        f"Tokens: {tokens_in:,} in, {tokens_out:,} out",
    ]
    lines = ["# Detail answers and the amount audit", "",
             "Written by `experiments/detail_answer_quality.py`. Each question is a fresh conversation on "
             f"`{model}`.", ""] + [f"- {s}" for s in summary] + [""]
    for r in results:
        lines += [f"## {r['kind']}: {r['q']}", "", f"**Tools:** {', '.join(r['tools']) or 'none'}", "",
                  f"**Amounts:** {r['amounts'] or 'none'}; unsourced: {r['unsourced'] or 'none'}; "
                  f"replaced sentences: {r['replaced']}"
                  + (f"; expected {r['expect_amounts']} found: {r['expected_found']}" if r["kind"] == "fee" else ""),
                  "",
                  "\n".join(f"> {line}" if line else ">" for line in r["reply"].split("\n")), ""]
    report = config.REPORTS / f"detail_answer_quality_{model_short}{'_' + label if label else ''}.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    (work / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n" + "\n".join(summary) + f"\nReport: {report}")


if __name__ == "__main__":
    main()
