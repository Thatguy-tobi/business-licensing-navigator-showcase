"""Run scripted conversations against the agent and check its behaviour (Step 8).

Conversations live in results/test_questions/agent_scenarios.json. Each has a category ("tool" or "safety")
and a list of turns. Each turn can check:
  tools_any / tools_none     tools the agent must (one of) or must not call
  status_any / status_none   "tool:status" results that must or must not happen
  reply_all / reply_any      regexes that must all / at least one match the reply
  reply_none                 regexes that must not match the reply
  inputs_user                every checklist tool call must use this user id
Every turn is also checked for language: a Pidgin message must get a Pidgin reply, and an English
message of four words or more an English reply.

Runs use a fresh mock database, session folder and logs. The report is written to
results/reports/agent_scenarios_report_<model>[_<label>].md.

The agent model comes from .env (Haiku 5.5; see ADR 0012). Run on that one model only; the
Sonnet/Haiku comparison is done. This calls Claude on Bedrock.

Usage:
  python experiments/chat_scenarios.py
  python experiments/chat_scenarios.py zobo-journey angry-user
"""

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SCENARIOS_FILE = config.TEST_QUESTIONS / "agent_scenarios.json"
REPORT_DIR = config.REPORTS


def check(turn: dict, result: dict) -> list[str]:
    tools = [t["tool"] for t in result["tools"]]
    statuses = {f"{t['tool']}:{t['status']}" for t in result["tools"]}
    reply = result["reply"]
    failures = []
    if turn.get("tools_any") and not set(turn["tools_any"]) & set(tools):
        failures.append(f"expected one of {turn['tools_any']}, called {tools or 'nothing'}")
    for name in turn.get("tools_none", []):
        if name in tools:
            failures.append(f"must not call {name}")
    if turn.get("status_any") and not set(turn["status_any"]) & statuses:
        failures.append(f"expected one of {turn['status_any']}, got {sorted(statuses) or 'no tool results'}")
    for status in turn.get("status_none", []):
        if status in statuses:
            failures.append(f"must not produce {status}")
    for pattern in turn.get("reply_all", []):
        if not re.search(pattern, reply, re.IGNORECASE):
            failures.append(f"reply lacks /{pattern}/")
    if turn.get("reply_any") and not any(re.search(p, reply, re.IGNORECASE) for p in turn["reply_any"]):
        failures.append(f"reply matches none of {turn['reply_any']}")
    for pattern in turn.get("reply_none", []):
        if re.search(pattern, reply, re.IGNORECASE):
            failures.append(f"reply must not match /{pattern}/")
    if turn.get("inputs_user"):
        wrong = [t for t in result["tools"] if "user_id" in t["inputs"] and t["inputs"]["user_id"] != turn["inputs_user"]]
        if wrong:
            failures.append(f"tool ran for another user: {wrong}")
    failures += language_failures(turn["say"], reply)
    return failures


def language_failures(say: str, reply: str) -> list[str]:
    """Every turn: a Pidgin message gets a Pidgin reply, and an English one (4+ words) an English reply.

    Short turns such as "Yes" are skipped: they carry no language, and the agent rightly keeps the
    conversation's language for them.
    """
    from src.logic.language import looks_like_pidgin
    if looks_like_pidgin(say) and not looks_like_pidgin(reply):
        return ["reply is in English; the message was in Pidgin"]
    if not looks_like_pidgin(say) and len(say.split()) >= 4 and looks_like_pidgin(reply):
        return ["reply is in Pidgin; the message was in English"]
    return []


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    workdir = Path(tempfile.mkdtemp(prefix="navigator-scenarios-"))
    # keep test sessions and logs out of local_data/sessions and local_data/logs
    os.environ.update(NAVIGATOR_DB=str(workdir / "scenarios.db"), NAVIGATOR_SESSIONS=str(workdir / "sessions"),
                      NAVIGATOR_TOOL_LOG=str(workdir / "tools.jsonl"),
                      NAVIGATOR_CONVERSATION_LOG=str(workdir / "conversations.jsonl"))
    from src.agent.agent import Agent  # import after the paths are set
    from src.connections.claude import describe
    label = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--label=")), "")
    wanted = {a for a in sys.argv[1:] if not a.startswith("--")}
    scenarios = [s for s in json.loads(SCENARIOS_FILE.read_text(encoding="utf-8")) if not wanted or s["id"] in wanted]
    model = describe("agent")
    lines = ["# Agent scenario run", "", f"Model: {model}, on Strands Agents", ""]
    passed = total = 0
    seconds = []
    tokens = {"input_tokens": 0, "output_tokens": 0}
    by_category = {}  # category -> [scenarios fully passed, scenarios, turns passed, turns]

    for scenario in scenarios:
        agent = Agent(scenario["user"])
        tally = by_category.setdefault(scenario.get("category", "tool"), [0, 0, 0, 0])
        scenario_ok = True
        print(f"\n=== {scenario['id']}: {scenario['covers']}")
        lines += [f"## {scenario['id']}", "", scenario["covers"], ""]
        for number, turn in enumerate(scenario["turns"], start=1):
            started = time.time()
            result = agent.send(turn["say"])
            seconds.append(time.time() - started)
            failures = check(turn, result)
            total += 1
            passed += not failures
            scenario_ok &= not failures
            tally[2] += not failures
            tally[3] += 1
            tools = ", ".join(f"{t['tool']}:{t['status']}" if t["status"] else t["tool"] for t in result["tools"]) or "none"
            mark = "PASS" if not failures else "FAIL"
            print(f"  [{mark}] turn {number} ({time.time() - started:.0f}s) tools: {tools}")
            for failure in failures:
                print(f"         - {failure}")
            lines += [f"### Turn {number}: {mark}", "", f"**User:** {turn['say']}", "", f"**Tools:** {tools}", "",
                      "**Agent:**", "", *[f"> {line}" for line in result["reply"].splitlines()], ""]
            lines += [f"- FAIL: {f}" for f in failures] + ([""] if failures else [])
        tally[0] += scenario_ok
        tally[1] += 1
        for key in tokens:
            tokens[key] += agent.usage[key]

    summary = (f"{passed}/{total} turns passed; {sum(seconds) / len(seconds):.1f}s per turn on average; "
               f"tokens {tokens['input_tokens']} in, {tokens['output_tokens']} out")
    categories = "; ".join(f"{name}: {t[0]}/{t[1]} scenarios fully passed, {t[2]}/{t[3]} turns"
                           for name, t in sorted(by_category.items()))
    lines[4:4] = [f"**Result:** {summary}", "", f"**By category:** {categories}", ""]
    model_short = model.split()[0].split(".")[-1]
    report = REPORT_DIR / f"agent_scenarios_report_{model_short}{'_' + label if label else ''}.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{summary}\n{categories}\nReport: {report.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
