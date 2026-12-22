"""RAG evaluation (Step 10): ask the live agent each question in results/test_questions/retrieval_check.json and
check its answer.

check_retrieval.py tests whether vector search finds the right section. This tests the whole
answer the user gets:
  every question          the reply must be in the question's language (Pidgin or English)
  answerable questions    every regex in "facts" must match the reply, and the reply must cite a
                          source (an S-code, a summary name or an official .gov.ng address)
  unanswerable questions  the reply must say it does not know or does not cover it ("reply_any"),
                          and must not state an amount ("reply_none")

Each question is a fresh conversation with a throwaway database. Runs on the agent model in .env
(Haiku 5.5, ADR 0012). Report: results/reports/rag_eval_report_<model>[_<label>].md

Usage:
  python experiments/answer_quality.py
  python experiments/answer_quality.py --label=run1
  python experiments/answer_quality.py --pidgin --label=pidgin_only
"""

import json
import os
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

QUESTIONS_FILE = config.TEST_QUESTIONS / "retrieval_check.json"
REPORT_DIR = config.REPORTS
# a citation names a source code (S4 p.2), an official address, or a summary or official document;
# plain words such as "portal" are not citations
CITATION = r"\bS\d{1,2}\b|\.gov\.ng|https?://|\bsummary\b|guidelines?\b|Guidance Notice|\bFAQ\)"
WORKERS = 4


def language_failures(question: str, reply: str) -> list[str]:
    """The reply must be in the question's language: Pidgin for Pidgin, English for English.

    Uses the agent's own Pidgin markers (abeg, wetin, dey, wey...). On every saved Haiku reply in
    results/reports, all 187 replies to English questions had none, and replies in Pidgin had at least one.
    """
    from src.logic.language import looks_like_pidgin
    if looks_like_pidgin(question) and not looks_like_pidgin(reply):
        return ["reply is in English; the question was in Pidgin"]
    if not looks_like_pidgin(question) and looks_like_pidgin(reply):
        return ["reply is in Pidgin; the question was in English"]
    return []


def check(question: dict, reply: str) -> list[str]:
    failures = language_failures(question["q"], reply)
    if question.get("unanswerable"):
        if not any(re.search(p, reply, re.IGNORECASE) for p in question["reply_any"]):
            failures.append("does not say it cannot answer")
        failures += [f"states an amount: /{p}/" for p in question["reply_none"] if re.search(p, reply)]
        return failures
    failures += [f"missing /{p}/" for p in question["facts"] if not re.search(p, reply, re.IGNORECASE)]
    if not re.search(CITATION, reply, re.IGNORECASE):
        failures.append("no citation")
    return failures


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    workdir = Path(tempfile.mkdtemp(prefix="navigator-rag-"))
    os.environ.update(NAVIGATOR_DB=str(workdir / "rag.db"), NAVIGATOR_SESSIONS=str(workdir / "sessions"),
                      NAVIGATOR_TOOL_LOG=str(workdir / "tools.jsonl"),
                      NAVIGATOR_CONVERSATION_LOG=str(workdir / "conversations.jsonl"))
    from src.agent.agent import Agent  # import after the paths are set
    from src.connections.claude import describe

    label = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--label=")), "")
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    if "--pidgin" in sys.argv[1:]:     # only the questions asked in Pidgin
        questions = [q for q in questions if q.get("pidgin")]
    model = describe("agent")

    def ask(item):
        number, question = item
        agent = Agent(f"demo-rag-{number}")
        started = time.time()
        result = agent.send(question["q"])
        failures = check(question, result["reply"])
        print(f"  [{'PASS' if not failures else 'FAIL'}] {question['q'][:70]}" + "".join(f"\n         - {f}" for f in failures))
        return {"question": question, "reply": result["reply"], "failures": failures,
                "tools": [t["tool"] for t in result["tools"]], "seconds": time.time() - started, "usage": agent.usage}

    print(f"Asking {len(questions)} questions on {model} ...")
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(ask, enumerate(questions, start=1)))

    def tally(selected):
        return sum(not r["failures"] for r in selected), len(selected)

    groups = {"answerable": [r for r in rows if not r["question"].get("unanswerable")],
              "unanswerable": [r for r in rows if r["question"].get("unanswerable")],
              "in Pidgin": [r for r in rows if r["question"].get("pidgin")],
              "Oyo": [r for r in rows if re.search("Oyo|Ibadan", r["question"]["q"])]}
    tokens = sum(r["usage"]["input_tokens"] for r in rows), sum(r["usage"]["output_tokens"] for r in rows)
    ok, total = tally(rows)
    summary = (f"{ok}/{total} answers passed; " + "; ".join(f"{name} {tally(g)[0]}/{tally(g)[1]}" for name, g in groups.items())
               + f"; {sum(r['seconds'] for r in rows) / len(rows):.1f}s per answer; tokens {tokens[0]} in, {tokens[1]} out")
    lines = ["# RAG evaluation", "", f"Model: {model}, on Strands Agents", "", f"**Result:** {summary}", "",
             "Each question is one fresh conversation with the live agent. Answerable: every expected fact present "
             "and a citation given. Unanswerable: says it cannot answer, and states no amount.", ""]
    for r in rows:
        q = r["question"]
        lines += [f"## {'PASS' if not r['failures'] else 'FAIL'}: {q['q']}", "",
                  f"**Tools:** {', '.join(r['tools']) or 'none'}", "", *[f"> {line}" for line in r["reply"].splitlines()], ""]
        lines += [f"- FAIL: {f}" for f in r["failures"]] + ([""] if r["failures"] else [])
    model_short = model.split()[0].split(".")[-1]
    report = REPORT_DIR / f"rag_eval_report_{model_short}{'_' + label if label else ''}.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{summary}\nReport: {report.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
