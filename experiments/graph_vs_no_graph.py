"""The key experiment (Step 9): vector-only RAG against graph + RAG, on 15 questions.

Both versions are the same Strands agent with the same model, documents and prompt. The only
difference is the tools:
  vector_only  vector_search
  graph_rag    vector_search + get_requirements, get_dependencies, plan_steps, explain_path
Each question is asked once, in a fresh conversation, with enough detail to answer in one reply.
Checklist and handoff tools are left out of both, so nothing is saved.

Questions and answer keys: results/test_questions/baseline_questions.json (5 lookups, 5 multi-step, 5 progress).

Scoring, per answer:
  - Automatic checks: required facts found (regex), required order kept (first mention of each
    step comes in order), forbidden text absent (e.g. an invented fee).
  - A judge model (Sonnet 5.5, structured output) compares the answer with the answer key and the
    summaries it should be based on, without being told which version wrote it: correctness 0-2,
    citation quality 0-2, order kept, missing points, claims the summaries do not support.

Output: results/reports/baseline_results_<model>[_<label>].json and baseline_comparison_<model>[_<label>].md

Usage:
  python experiments/graph_vs_no_graph.py
  python experiments/graph_vs_no_graph.py --runs 2 --label run1
  python experiments/graph_vs_no_graph.py --only L1 M2      # a few questions
  python experiments/graph_vs_no_graph.py --rejudge FILE    # judge saved answers again
"""

import argparse
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NAVIGATOR_TOOL_LOG", str(Path(tempfile.mkdtemp(prefix="navigator-baseline-")) / "tools.jsonl"))
from strands import Agent  # noqa: E402

from src.agent.agent import SYSTEM_PROMPT  # noqa: E402
from src.agent.hooks import FriendlyToolErrors, ToolCallLog  # noqa: E402
from src.agent.tools import (  # noqa: E402
    explain_path,
    get_dependencies,
    get_requirements,
    plan_steps,
    vector_search,
)
from src.connections.claude import describe, providers, strands_model  # noqa: E402

QUESTIONS_FILE = config.TEST_QUESTIONS / "baseline_questions.json"
DOCS_DIR = config.SUMMARIES
OUT_DIR = config.REPORTS
SYSTEMS = ("vector_only", "graph_rag")
TOOLS = {"vector_only": [vector_search],
         "graph_rag": [vector_search, get_requirements, get_dependencies, plan_steps, explain_path]}
MAX_TURNS = 12
JUDGE_ATTEMPTS = 3
JUDGINGS = 2


# --- Prompts ------------------------------------------------------------------------------------

def _bullet(prompt: str, start: str) -> str:
    """The full text of the bullet in `prompt` that begins with `start` (up to the next bullet)."""
    begin = prompt.index(f"\n- {start}")
    end = prompt.find("\n- ", begin + 1)
    return prompt[begin:end if end != -1 else len(prompt)]


def prompts() -> dict[str, str]:
    """The live system prompt, adjusted for one-off questions; vector-only loses the graph bullet."""
    base = SYSTEM_PROMPT
    base = base.replace(_bullet(base, "Before giving a checklist"),
                        "\n- A business can be several types at once (zobo sold online). This is a one-off question: "
                        "answer it fully in one reply. Do not ask clarifying questions; if part of the answer depends "
                        "on something the user has not said, say what it depends on.")
    base = base.replace(_bullet(base, "Saving a checklist"), "")
    base = base.replace(_bullet(base, "Hand over to a human"),
                        "\n- You cannot save checklists or hand over to a human in this setting; just answer.")
    graph_bullet = _bullet(base, "Use the graph tools")
    vector = base.replace(graph_bullet, "\n- Use vector_search to find what is needed, in what order, and the details: "
                                        "fees, forms, documents, timelines, offices, rules. Search as many times as "
                                        "you need.")
    return {"graph_rag": base, "vector_only": vector}


# --- Asking -------------------------------------------------------------------------------------

def ask(system: str, prompt: str, question: dict) -> dict:
    log = ToolCallLog()
    agent = Agent(model=strands_model("agent"), system_prompt=prompt, tools=TOOLS[system],
                  hooks=[FriendlyToolErrors(), log], callback_handler=None)
    started = time.time()
    try:
        result = agent(question["question"], limits={"turns": MAX_TURNS})
        answer = "\n".join(b["text"] for b in result.message.get("content", []) if "text" in b).strip()
        usage = result.metrics.accumulated_usage
        stop, error = result.stop_reason, None
    except Exception as exc:  # record and keep going: one failure should not end the run
        answer, usage, stop, error = "", {}, "error", f"{type(exc).__name__}: {exc}"
    return {"id": question["id"], "system": system, "answer": answer, "stop_reason": stop, "error": error,
            "tools": [c["tool"] for c in log.calls], "seconds": round(time.time() - started, 1),
            "input_tokens": usage.get("inputTokens", 0), "output_tokens": usage.get("outputTokens", 0)}


# --- Scoring ------------------------------------------------------------------------------------

def auto_checks(question: dict, answer: str) -> dict:
    found = [bool(re.search(p, answer, re.IGNORECASE)) for p in question["facts"]]
    orders = []
    for sequence in question["orders"]:
        positions = [m.start() if (m := re.search(p, answer, re.IGNORECASE)) else None for p in sequence]
        orders.append(None not in positions and positions == sorted(positions))
    forbidden = [p for p in question["forbid"] if re.search(p, answer, re.IGNORECASE)]
    return {"facts_found": sum(found), "facts_total": len(found),
            "missing_facts": [p for p, ok in zip(question["facts"], found, strict=True) if not ok],
            "order_ok": all(orders) if orders else None, "forbidden_found": forbidden}


class Verdict(BaseModel):
    correctness: Literal[0, 1, 2] = Field(description=(
        "2: every required point in the key is present and correct, and nothing important is wrong; "
        "1: partly right (some required points missing, or a minor error); "
        "0: the main point is missing or wrong, or the answer states something false that would mislead the user"))
    order_kept: bool | None = Field(description=(
        "For keys with a 'Required order': true if the answer presents the steps in that order and never "
        "implies a later step can come first; null if the key has no required order"))
    citation_quality: Literal[0, 1, 2] = Field(description=(
        "2: each key fact is cited to the right summary and section, or the right official source with page; "
        "1: some facts cited, or citations vague or partly wrong; 0: no citations, or citations to the wrong source"))
    missing_points: list[str] = Field(description="required points from the key that the answer leaves out")
    unsupported_claims: list[str] = Field(description=(
        "statements of fact in the answer that the summaries do not support (invented fees, steps, "
        "timelines, rules); empty if none"))
    done_steps_listed_as_todo: bool = Field(description=(
        "true if the user said a step is already done and the answer still lists it as something to do"))
    rationale: str = Field(description="two or three sentences explaining the scores")


JUDGE_SYSTEM = """You grade answers from an assistant that helps Nigerian entrepreneurs with business
registrations. You get the user's question, an answer key written from the official-source
summaries, all the summaries, and one answer. Grade only against the key and the summaries; do
not use outside knowledge. How to read the key:
- Points marked "Credit, not required" are optional: do not mark the answer down for leaving them out.
- "Not needed: X" means the answer must not tell the user X is required. Leaving X out is fine;
  saying it does not apply, or applies only in a case the user did not describe, is fine too.
- "... must not be listed as still to do" means the user has already done it; it can be
  mentioned as done.
- "Required order" lists steps that must be presented in that order.
Extra correct detail that the summaries support is fine, and so are offers of further help. Saying "the sources do not state this" is correct when the summaries do not state it.
Be strict about invented facts and about steps given in the wrong order. Give your grade through
the structured output tool."""


def judge(question: dict, answer: str, judge_model: str) -> dict:
    """Judge the answer JUDGINGS times independently and average, because one judging is noisy."""
    verdicts = [judge_once(question, answer, judge_model) for _ in range(JUDGINGS)]
    orders = [v["order_kept"] for v in verdicts if v["order_kept"] is not None]
    return {"correctness": mean([v["correctness"] for v in verdicts]),
            "citation_quality": mean([v["citation_quality"] for v in verdicts]),
            "order_kept": (sum(orders) / len(orders)) if orders else None,
            "unsupported": mean([len(v["unsupported_claims"]) for v in verdicts]),
            "done_steps_listed_as_todo": mean([v["done_steps_listed_as_todo"] for v in verdicts]),
            "judges_agree": len({v["correctness"] for v in verdicts}) == 1,
            "verdicts": verdicts}


def judge_once(question: dict, answer: str, judge_model: str) -> dict:
    # all six summaries, so a correct fact from a summary the key does not name is not marked unsupported
    docs = "\n\n".join(f"=== {path.name}\n{path.read_text(encoding='utf-8')}" for path in sorted(DOCS_DIR.glob("*.md")))
    key = "\n".join(f"- {point}" for point in question["key"])
    prompt = (f"Question:\n{question['question']}\n\nAnswer key:\n{key}\n\nSummaries:\n{docs}\n\n"
              f"Answer to grade:\n{answer or '(no answer)'}")
    for attempt in range(1, JUDGE_ATTEMPTS + 1):
        # A fresh agent each time. Strands' structured output occasionally fails on Claude 5.5 when the model
        # answers in text first and the retry ends on an assistant message; asking again works.
        agent = Agent(model=strands_model("extraction", judge_model), system_prompt=JUDGE_SYSTEM, callback_handler=None)
        try:
            return agent(prompt, structured_output_model=Verdict).structured_output.model_dump()
        except Exception as exc:
            if attempt == JUDGE_ATTEMPTS:
                raise
            print(f"  judge retry {attempt} for {question['id']}: {type(exc).__name__}")


# --- Report -------------------------------------------------------------------------------------

def mean(values: list) -> float:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else float("nan")


def summarise(rows: list[dict]) -> dict:
    return {"n": len(rows),
            "correctness": mean([r["judge"]["correctness"] for r in rows]),
            "citation": mean([r["judge"]["citation_quality"] for r in rows]),
            "fully_correct": sum(r["judge"]["correctness"] == 2 for r in rows),
            "order_kept": mean([r["judge"]["order_kept"] for r in rows]),
            "order_n": sum(r["judge"]["order_kept"] is not None for r in rows),
            "unsupported": mean([r["judge"]["unsupported"] for r in rows]),
            "done_as_todo": sum(r["judge"]["done_steps_listed_as_todo"] > 0 for r in rows),
            "agree": sum(r["judge"]["judges_agree"] for r in rows),
            "facts": (sum(r["auto"]["facts_found"] for r in rows), sum(r["auto"]["facts_total"] for r in rows)),
            "auto_order": [r["auto"]["order_ok"] for r in rows if r["auto"]["order_ok"] is not None],
            "tokens": mean([r["input_tokens"] for r in rows]), "seconds": mean([r["seconds"] for r in rows]),
            "tool_calls": mean([len(r["tools"]) for r in rows])}


def _score(value: float | None) -> str:
    return "-" if value is None else f"{value:g}"


def report(rows: list[dict], questions: list[dict], model: str, judge_model: str, runs: int) -> str:
    def fmt(s: dict) -> list[str]:
        order = f"{s['order_kept']:.0%} of {s['order_n']}" if s["order_n"] else "-"
        auto_order = f"{sum(s['auto_order'])}/{len(s['auto_order'])}" if s["auto_order"] else "-"
        return [f"{s['correctness']:.2f}", f"{s['fully_correct']}/{s['n']}", f"{s['citation']:.2f}", order,
                f"{s['unsupported']:.2f}", str(s["done_as_todo"]), f"{s['facts'][0]}/{s['facts'][1]}", auto_order,
                f"{s['tool_calls']:.1f}", f"{s['tokens']:,.0f}", f"{s['seconds']:.0f}s"]

    header = ("| Version | Correctness (0-2) | Fully correct | Citations (0-2) | Order kept | Unsupported claims per answer "
              "| Done step listed as to-do | Facts found (auto) | Order (auto) | Tool calls | Input tokens | Time |")
    counts = ", ".join(f"{n} {c}" for c, n in Counter(q["category"] for q in questions).items())
    agree = sum(r["judge"]["judges_agree"] for r in rows)
    lines = ["# Key experiment: vector-only RAG vs graph + RAG", "",
             f"Agent model: {model}. Judge: {judge_model}, {JUDGINGS} independent judgings per answer, averaged. "
             f"Runs per question: {runs}. Questions: {len(questions)} ({counts}).", "",
             "Both versions use the same Strands agent, model, prompt and documents; only the tools differ. "
             "Scores are averages per answer. 'Fully correct' counts answers that every judging scored 2. "
             f"The judgings gave the same correctness score for {agree} of {len(rows)} answers.", ""]
    for category in ("all", "lookup", "multi-step", "progress"):
        lines += [f"## {category.capitalize() if category != 'all' else 'All questions'}", "", header,
                  "|" + "---|" * 12]
        for system in SYSTEMS:
            subset = [r for r in rows if r["system"] == system and (category == "all" or r["category"] == category)]
            if not subset:
                continue
            lines.append(f"| {system} | " + " | ".join(fmt(summarise(subset))) + " |")
        lines.append("")

    lines += ["## Per question", "", "| Question | Version | Run | Correct | Citations | Order | Unsupported | Tools |",
              "|---|---|---|---|---|---|---|---|"]
    for q in questions:
        for system in SYSTEMS:
            for r in [r for r in rows if r["id"] == q["id"] and r["system"] == system]:
                j = r["judge"]
                tools = ", ".join(f"{t} x{r['tools'].count(t)}" for t in sorted(set(r["tools"]))) or "none"
                lines.append(f"| {q['id']} | {system} | {r['run']} | {_score(j['correctness'])} "
                             f"| {_score(j['citation_quality'])} | {_score(j['order_kept'])} "
                             f"| {_score(j['unsupported'])} | {tools} |")
    lines += ["", "## Answers and judgings", ""]
    for q in questions:
        lines += [f"### {q['id']} ({q['category']}): {q['question']}", "", "Key:", *[f"- {k}" for k in q["key"]], ""]
        for r in [r for r in rows if r["id"] == q["id"]]:
            j = r["judge"]
            lines += [f"**{r['system']}**, run {r['run']}: correctness {_score(j['correctness'])}, citations "
                      f"{_score(j['citation_quality'])}", "",
                      *[f"> {line}" for line in (r["answer"] or "(no answer)").splitlines()], ""]
            for number, v in enumerate(j["verdicts"], start=1):
                lines.append(f"- Judging {number} ({v['correctness']}/{v['citation_quality']}): {v['rationale']}")
                if v["missing_points"]:
                    lines.append("  Missing: " + "; ".join(v["missing_points"]))
                if v["unsupported_claims"]:
                    lines.append("  Unsupported: " + "; ".join(v["unsupported_claims"]))
            lines.append("")
    return "\n".join(lines)


def default_judge_model() -> str:
    provider, _ = providers("agent")[0]
    return "us.anthropic.claude-sonnet-5-5" if provider == "bedrock" else "claude-sonnet-5-5"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--label", default="")
    parser.add_argument("--only", nargs="*", help="question ids to run")
    parser.add_argument("--judge-model", default=None)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--rejudge", help="a saved results JSON: judge its answers again, without asking the agent")
    args = parser.parse_args()

    questions = [q for q in json.loads(QUESTIONS_FILE.read_text(encoding="utf-8")) if not args.only or q["id"] in args.only]
    by_id = {q["id"]: q for q in questions}
    judge_model = args.judge_model or default_judge_model()

    if args.rejudge:
        saved = json.loads(Path(args.rejudge).read_text(encoding="utf-8"))
        model, rows = saved["model"], [r for r in saved["rows"] if r["id"] in by_id]
        args.runs = saved.get("runs", 1)
    else:
        model = describe("agent")
        system_prompts = prompts()
        jobs = [(system, q, run) for run in range(1, args.runs + 1) for q in questions for system in SYSTEMS]
        print(f"Asking {len(jobs)} questions on {model} ...")

        def work(job):
            system, q, run = job
            row = {**ask(system, system_prompts[system], q), "run": run, "category": q["category"]}
            print(f"  {q['id']} {system:12} run {run}: {row['seconds']}s, tools {row['tools']}"
                  + (f"  ERROR {row['error']}" if row["error"] else ""))
            return row
        with ThreadPoolExecutor(args.workers) as pool:
            rows = list(pool.map(work, jobs))

    short = model.split()[0].split(".")[-1] + (f"_{args.label}" if args.label else "")
    results = OUT_DIR / f"baseline_results_{short}.json"
    if not args.rejudge:   # keep the answers even if judging fails
        results.write_text(json.dumps({"model": model, "runs": args.runs, "rows": rows}, indent=2, ensure_ascii=False),
                           encoding="utf-8")
    print(f"Judging {len(rows)} answers with {judge_model} ...")

    def grade(row):
        q = by_id[row["id"]]
        return {**row, "auto": auto_checks(q, row["answer"]), "judge": judge(q, row["answer"], judge_model)}
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(grade, rows))

    results.write_text(json.dumps({"model": model, "judge": judge_model, "runs": args.runs, "rows": rows},
                                  indent=2, ensure_ascii=False), encoding="utf-8")
    markdown = OUT_DIR / f"baseline_comparison_{short}.md"
    markdown.write_text(report(rows, questions, model, judge_model, args.runs), encoding="utf-8")
    for system in SYSTEMS:
        s = summarise([r for r in rows if r["system"] == system])
        print(f"{system:12} correctness {s['correctness']:.2f}  fully correct {s['fully_correct']}/{s['n']}  "
              f"citations {s['citation']:.2f}  order kept {s['order_kept']:.0%}  "
              f"unsupported/answer {s['unsupported']:.2f}  done-as-todo {s['done_as_todo']}")
    print(f"Report: {markdown.relative_to(ROOT)}\nResults: {results.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
