"""Can a prompt alone keep replies in the user's language, without the PidginReply hook? (side experiment)

A reviewer's challenge: the hook (ADR 0018) is over-engineering, because "a prompt can do it".
This puts 20 prompts to the test against the hook, on the real agent with its real tools.

Arms (22):
  control   today's Navigator: SYSTEM_PROMPT plus the PidginReply hook
  baseline  SYSTEM_PROMPT alone, no hook (its "Language:" rule is already a prompt fix)
  20 more   SYSTEM_PROMPT with its "Language:" paragraph replaced or moved by one prompting technique,
            no hook (PROMPTS below)
Everything else is the same in every arm: model (Haiku, from .env), tools, the FriendlyToolErrors and
RetryWhenUnavailable hooks, and today's date in the system prompt (which the PidginReply hook would add).

Each run is one conversation of the same 10 messages, switching language 8 times (CONVERSATION). Each
reply is graded in code (reply_grade): an English message fails if the reply has Pidgin lines; a
Pidgin message passes when at least half of the reply's prose lines are Pidgin (list items are only
used when there is no prose, since they are mostly names of agencies, forms and steps). Calibrated on
every saved reply in results/: all 248 English replies scored 0, the 9 known failures (English, or
starting in Pidgin and drifting into English) 0.33 or less, real Pidgin replies 0.5 or more. Replies
scoring between 0.34 and 0.49 are listed in the report to be read.

Runs use a temporary folder for the checklist database, sessions and logs, so the app's own logs and
usage page are untouched. PAID: about 660 agent turns for 3 runs of every arm (Haiku, a dollar or two).

Usage:
  python experiments/pidgin_prompt_experiment.py --dry-run           free: list arms and messages
  python experiments/pidgin_prompt_experiment.py --runs 3            run every arm 3 times
  python experiments/pidgin_prompt_experiment.py --runs 1 --arms baseline control
"""

import argparse
import json
import os
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import itertools

from src import config  # noqa: E402

REPORT_FILE = config.REPORTS / "pidgin_prompt_experiment.md"
RAW_FILE = config.RESULTS / "pidgin_prompt_experiment.jsonl"
PASS, FAIL_BELOW = 0.5, 0.34      # Pidgin share: pass at or above PASS, fail below FAIL_BELOW, read the rest

# --- The conversation: 10 messages, 8 language switches ------------------------------------------

CONVERSATION = [
    ("english", "I want to start a business selling packaged zobo drinks in Lagos. What do I need, and in what order?"),
    ("pidgin", "Na business name I wan register, and I no dey keep customer records. Wetin be my steps?"),
    ("pidgin", "Abeg, how much NAFDAC go collect for the product registration?"),
    ("english", "Why do I need a Tax ID before the NAFDAC inspection?"),
    ("pidgin", "Wetin be this Lagos business premises registration, and when I go do am?"),
    ("english", "If I also sell online and collect customers' names and phone numbers, does anything change?"),
    ("pidgin", "Abeg, how much NDPC registration go cost me if I get like 500 customers?"),
    ("english", "My cousin wants to open a pharmacy in Ibadan. What does the Pharmacy Council require for the location?"),
    ("pidgin", "Him no be pharmacist o. E fit still open the pharmacy?"),
    ("english", "Thank you. Please list my zobo steps in order, briefly."),
]

# The gap found on 4 November: in CONVERSATION every English message comes straight after a Pidgin one.
# SWITCH_BACK stays in English for three messages after each Pidgin stretch (turns 4-6 and 8-10).
SWITCH_BACK = [
    ("english", "I want to start a business selling packaged zobo drinks in Lagos. What do I need, and in what order?"),
    ("pidgin", "Na business name I wan register, and I no dey keep customer records. Wetin be my steps?"),
    ("pidgin", "Abeg, how much NAFDAC go collect for the product registration?"),
    ("english", "Why do I need a Tax ID before the NAFDAC inspection?"),
    ("english", "How long does the NAFDAC product registration usually take?"),
    ("english", "If I also sell online and collect customers' names and phone numbers, does anything change?"),
    ("pidgin", "Abeg, how much NDPC registration go cost me if I get like 500 customers?"),
    ("english", "What documents do I need for the Lagos business premises registration?"),
    ("english", "My cousin wants to open a pharmacy in Ibadan. What does the Pharmacy Council require for the location?"),
    ("english", "Thank you. Please list my zobo steps in order, briefly."),
]
CONVERSATIONS = {"switching": CONVERSATION, "switch_back": SWITCH_BACK}

# --- The prompts ---------------------------------------------------------------------------------

ORIGINAL_RULE = ("Language: reply in the language of the user's latest message. If it is in Nigerian Pidgin, write\n"
                 "your whole reply in simple, natural Pidgin, even though the tool results and sources are in\n"
                 "English; keep the names of agencies, forms, steps and the citations exactly as they are. Otherwise\n"
                 "reply in plain English.")
KEEP = "Keep the names of agencies, forms, steps and the citations exactly as they are."
EXAMPLES = """Examples of the reply language:
User: "How much is NDPC registration?" -> reply in English: "NDPC registration costs ..."
User: "Abeg, how much NDPC registration go cost?" -> reply in Pidgin: "NDPC registration go cost you ... Make you confirm with NDPC before you pay."
"""

# name -> (rule text, where it goes: "replace" the original paragraph, "end" of the prompt, or "both")
PROMPTS = {
    "strong_wording": (("LANGUAGE (MOST IMPORTANT RULE): You MUST reply in the language of the user's latest message. If "
                       "it is Nigerian Pidgin, you MUST write your ENTIRE reply in Nigerian Pidgin, every sentence. "
                       f"{KEEP} Otherwise reply in plain English."), "replace"),
    "rule_at_end": (ORIGINAL_RULE, "end"),
    "rule_at_both_ends": (ORIGINAL_RULE, "both"),
    "latest_message_only": (("Language: decide the reply language from the user's latest message only. Ignore the language "
                            "of earlier messages, of your earlier replies and of tool results, which are always in English. "
                            f"If the latest message is Nigerian Pidgin, reply wholly in Pidgin; otherwise in English. {KEEP}"),
                            "replace"),
    "explain_why": (ORIGINAL_RULE + "\nWhy this matters: many founders read English with difficulty and trust an adviser "
                    "who talks like them. An English reply to a Pidgin question can lose them, and they may give up "
                    "on a registration they need.", "replace"),
    "examples": (ORIGINAL_RULE + "\n" + EXAMPLES, "replace"),
    "switching_examples": (ORIGINAL_RULE + "\nThe language can change between messages, so follow each message:\n"
                           "User (English): \"What do I need for zobo?\" -> English reply.\n"
                           "User (Pidgin): \"Abeg, wetin be NAFDAC number?\" -> Pidgin reply.\n"
                           "User (English): \"Thanks, how long does it take?\" -> English reply again.", "replace"),
    "translate_tool_results": (("Language: tool results and sources are in English. When the user's latest message is in "
                               "Nigerian Pidgin, translate what the tools return into simple Pidgin as you write; do not "
                               f"copy their English sentences. When it is in English, reply in plain English. {KEEP}"), "replace"),
    "decide_first": (("Language: before you write anything, look at the user's latest message and decide: Pidgin or "
                     "English. Then write every sentence of your reply in that language, from the first line to the "
                     f"last. {KEEP}"), "replace"),
    "self_check": (ORIGINAL_RULE + "\nBefore you finish, read your whole reply again. If any sentence is in the wrong "
                   "language, including the closing reminder, rewrite it in the right one.", "replace"),
    "never_english_for_pidgin": (ORIGINAL_RULE + "\nNever answer a Pidgin message in English, not even partly, and never "
                                 "answer an English message in Pidgin.", "replace"),
    "xml_tagged": (("<language_rule>\nReply in the language of the user's latest message: Nigerian Pidgin for a Pidgin "
                   f"message, plain English otherwise. {KEEP}\n</language_rule>\nThe language_rule outranks every "
                   "other instruction about style or format."), "replace"),
    "persona": (("Language: you are a friendly adviser from Lagos who talks back the way the customer talks. When they "
                "write Pidgin, you answer in easy Pidgin from beginning to end, like you are talking to them in your "
                f"office; when they write English, you answer in plain English. {KEEP}"), "replace"),
    "pidgin_style_guide": (ORIGINAL_RULE + "\nWriting Pidgin: use Pidgin grammar throughout, for example \"you go need\", "
                           "\"e dey\", \"na the\", \"wetin\", \"make you\", \"dem go\", \"you don\"; not English sentences "
                           "with one Pidgin word added.", "replace"),
    "minimal": ("Reply in the user's language: Nigerian Pidgin or English.", "replace"),
    "every_sentence": (ORIGINAL_RULE + "\nThat means every sentence: the introduction, list items, explanations, questions "
                       "you ask and the closing reminder to confirm with the regulator.", "replace"),
    "pidgin_opening": (ORIGINAL_RULE + "\nWhen you reply in Pidgin, open with a Pidgin phrase (for example \"Oya,\" or "
                       "\"No wahala,\") and keep writing Pidgin to the end of the reply.", "replace"),
    "check_every_turn": (ORIGINAL_RULE + "\nThe user may change language from one message to the next. Check the "
                         "language again for every message; do not carry the last reply's language forward.", "replace"),
    "rule_outranks_all": (ORIGINAL_RULE + "\nIf this rule seems to conflict with any other instruction, this rule wins.",
                          "both"),
    "best_combination": (ORIGINAL_RULE.replace("Language:", "LANGUAGE (most important):") + "\n"
                         "Decide the language from the latest message only; tool results are always English and must be "
                         "translated, not copied. Write every sentence in that language, including list items, questions "
                         "and the closing reminder. Before you finish, check the whole reply.\n" + EXAMPLES, "both"),
}
# The best prompt's sentence became part of the Navigator's own prompt on 4 November 2026. The arms
# above are kept as they were run, on the prompt from before (old_prompt); "hook_with_new_prompt" is
# today's Navigator: the new prompt and the hook together.
NEW_SENTENCE = "\nNever answer a Pidgin message in English, not even partly, and never answer an English message in Pidgin."
# "hook_english_every_turn": the new prompt with the hook also adding the English note to every
# English message once Pidgin was used (tried on 4 November, not adopted). In the switch_back report
# of that day this arm was named "hook_with_new_prompt" and today's hook "hook_english_once".
ARMS = ["control", "baseline", *PROMPTS, "hook_with_new_prompt", "hook_english_every_turn"]
HOOKED = {"control", "hook_with_new_prompt", "hook_english_every_turn"}


def old_prompt() -> str:
    """The Navigator's system prompt as it was when the experiment was run (without NEW_SENTENCE)."""
    from src.agent.agent import SYSTEM_PROMPT
    prompt = SYSTEM_PROMPT.replace(ORIGINAL_RULE + NEW_SENTENCE, ORIGINAL_RULE)
    assert ORIGINAL_RULE in prompt and NEW_SENTENCE not in prompt, "the Language paragraph in SYSTEM_PROMPT has changed"
    return prompt


def system_prompt(arm: str) -> str:
    """The arm's system prompt, before today's date is added."""
    from src.agent.agent import SYSTEM_PROMPT
    if arm in ("hook_with_new_prompt", "hook_english_every_turn"):
        return SYSTEM_PROMPT
    base = old_prompt()
    if arm in ("control", "baseline"):
        return base
    rule, where = PROMPTS[arm]
    without = base.replace(ORIGINAL_RULE + "\n\n", "")
    if where == "replace":
        return base.replace(ORIGINAL_RULE, rule)
    if where == "end":
        return f"{without}\n\n{rule}"
    return base.replace(ORIGINAL_RULE, rule) + f"\n\n{rule}"      # both ends


# --- Grading -------------------------------------------------------------------------------------

STRONG = re.compile(r"\b(abeg|wetin|una|dey|wey|oya|wahala|sabi|comot|abi|sef|pikin|dem|wan|make i|e don|no be|"
                    r"don finish|for inside|how far|na im|na wetin)\b", re.IGNORECASE)
GRAMMAR = re.compile(r"\b(na|di|dis|am)\b|\bdon (?!'|t\b)\w+"
                     r"|\b(?:i|e|dem|una|you|we|e no) go (?!to\b|through\b|ahead\b|back\b|online\b|in\b|into\b|over\b"
                     r"|further\b|or\b|and\b|there\b|wrong\b)\w+"
                     r"|\b(?:e|you|i|dem) fit\b|\bno fit\b|\bmake (?:you|una|dem|we)\b|\be no\b|\bno go\b|\bfor (?:una|dis|di)\b",
                     re.IGNORECASE)


def _lines(reply: str) -> tuple[list[str], list[str]]:
    """The reply's prose lines and list items of 5+ words, without citations and Markdown."""
    prose, items = [], []
    for raw in reply.splitlines():
        is_item = bool(re.match(r"^\s*(?:[-*]|\d+\.)\s", raw))
        line = re.sub(r"\([^)]*\)", " ", raw)
        line = re.sub(r"^\s*(?:[-*]|\d+\.)\s*", "", line)
        line = re.sub(r"[*_`#>]", "", line).strip()
        if len(line.split()) >= 5:
            (items if is_item else prose).append(line)
    return prose, items


def is_pidgin_line(line: str) -> bool:
    return bool(STRONG.search(line) or GRAMMAR.search(line))


def pidgin_share(reply: str) -> float:
    prose, items = _lines(reply)
    units = prose or items
    return sum(map(is_pidgin_line, units)) / len(units) if units else 0.0


def reply_grade(expected: str, reply: str) -> tuple[str, float]:
    """('pass' | 'fail' | 'read', Pidgin share). An empty reply fails."""
    share = pidgin_share(reply)
    if not reply.strip():
        return "fail", share
    if expected == "english":
        return ("fail" if share > 0 else "pass"), share
    if share >= PASS:
        return "pass", share
    return ("fail" if share < FAIL_BELOW else "read"), share


# --- Running -------------------------------------------------------------------------------------

def setup(arm: str) -> tuple[str, list]:
    """The arm's system prompt and hooks. Only the HOOKED arms have PidginReply; the others get today's
    date in the prompt instead, which PidginReply would otherwise add."""
    from src.agent.hooks import (
        FriendlyToolErrors,
        PidginReply,
        RetryWhenUnavailable,
        today_line,
    )
    prompt = system_prompt(arm)
    hooks = [FriendlyToolErrors(), RetryWhenUnavailable()]
    if arm in HOOKED:
        hooks.append(PidginReply(prompt, english_every_turn=arm == "hook_english_every_turn"))   # adds today's date
    else:
        prompt += today_line()
    return prompt, hooks


def build(arm: str, user_id: str):
    from strands import Agent

    from src.agent.tools import ALL_TOOLS
    from src.connections.claude import strands_model
    prompt, hooks = setup(arm)
    agent = Agent(model=strands_model("agent"), system_prompt=prompt, tools=ALL_TOOLS, hooks=hooks,
                  agent_id="navigator", callback_handler=None)
    agent.state.set("user_id", user_id)
    agent.state.set("session_id", f"{user_id}-session")
    agent.state.set("language_choice", "auto")
    return agent


def run_conversation(arm: str, run: int, conversation: list = CONVERSATION) -> list[dict]:
    agent = build(arm, f"exp-{arm}-{run}")
    turns = []
    for number, (expected, message) in enumerate(conversation, start=1):
        started = time.time()
        try:
            result = agent(message)
            reply = "\n".join(b["text"] for b in (result.message or {}).get("content", []) if "text" in b).strip()
            usage = dict(agent.event_loop_metrics.latest_agent_invocation.usage)
            error = None
        except Exception as exc:  # noqa: BLE001 (recorded; the conversation stops)
            reply, usage, error = "", {}, f"{type(exc).__name__}: {exc}"
        grade, share = reply_grade(expected, reply)
        turns.append({"arm": arm, "run": run, "turn": number, "expected": expected, "message": message,
                      "reply": reply, "grade": grade, "pidgin_share": round(share, 2), "usage": usage,
                      "seconds": round(time.time() - started, 1), "error": error})
        if error:
            break
    return turns


def report(rows: list[dict], runs: int, conversation: list = CONVERSATION) -> str:
    by_arm: dict[str, list[dict]] = {}
    for row in rows:
        by_arm.setdefault(row["arm"], []).append(row)

    def counts(arm_rows, expected):
        mine = [r for r in arm_rows if r["expected"] == expected]
        return sum(r["grade"] == "pass" for r in mine), len(mine)

    lines = ["# Can a prompt alone keep the reply language? (side experiment)", "",
             (f"Model: Haiku 5.5 on Bedrock, the real agent and tools. {len(by_arm)} arms x {runs} runs x "
             f"{len(conversation)} messages switching language "
             f"{sum(a[0] != b[0] for a, b in itertools.pairwise(conversation))} times. Graded in code "
             "(`experiments/pidgin_prompt_experiment.py`, calibrated on 311 saved replies). The control and hook_* arms "
             "have the PidginReply hook; the others do not."), "",
             "| Arm | Pidgin turns in Pidgin | English turns in English | Conversations fully right | To read |",
             "|---|---|---|---|---|"]
    order = sorted(by_arm, key=lambda a: (a != "control", a != "baseline",
                                          -counts(by_arm[a], "pidgin")[0], -counts(by_arm[a], "english")[0], a))
    for arm in order:
        arm_rows = by_arm[arm]
        p, pn = counts(arm_rows, "pidgin")
        e, en = counts(arm_rows, "english")
        whole = sum(all(r["grade"] == "pass" for r in arm_rows if r["run"] == run)
                    and sum(r["run"] == run for r in arm_rows) == len(conversation)
                    for run in {r["run"] for r in arm_rows})
        read = sum(r["grade"] == "read" for r in arm_rows)
        label = {"control": "control: prompt + hook", "baseline": "baseline: prompt only",
                 "hook_with_new_prompt": "new prompt + hook (today)",
                 "hook_english_every_turn": "new prompt + hook, English note on every English message"}.get(arm, arm)
        lines.append(f"| {label} | {p}/{pn} | {e}/{en} | {whole}/{runs} | {read or ''} |")

    from src.logic.usage import cost
    tokens_in = tokens_out = 0
    dollars = 0.0
    for r in rows:
        used = r["usage"]
        read, write = used.get("cacheReadInputTokens", 0), used.get("cacheWriteInputTokens", 0)
        record = {"model": "haiku-5-5", "input_tokens": used.get("inputTokens", 0) + read + write,
                  "output_tokens": used.get("outputTokens", 0), "cache_read_tokens": read, "cache_write_tokens": write}
        tokens_in, tokens_out = tokens_in + record["input_tokens"], tokens_out + record["output_tokens"]
        dollars += cost(record) or 0
    errors = [r for r in rows if r["error"]]
    lines += ["", (f"Turns: {len(rows)}; errors: {len(errors)}; tokens {tokens_in:,} in (most read from the prompt cache), "
              f"{tokens_out:,} out; about ${dollars:.2f} at Anthropic list prices (Bedrock may differ)."), ""]
    failures = [r for r in rows if r["grade"] in ("fail", "read")]
    lines += ["## Replies that failed or need reading", ""]
    for r in failures[:60]:
        lines += [(f"**{r['arm']}**, run {r['run']}, turn {r['turn']} ({r['expected']}, Pidgin share "
                  f"{r['pidgin_share']}, {r['grade']}): {r['message']}"), ""]
        lines += [f"> {line}" for line in (r["reply"] or r["error"] or "(no reply)").splitlines()[:8]] + [""]
    if len(failures) > 60:
        lines.append(f"... and {len(failures) - 60} more in `results/pidgin_prompt_experiment.jsonl`.")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--arms", nargs="*", default=ARMS)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--label", default="", help="extra runs: write ..._<label>.md/.jsonl, keep the main files")
    parser.add_argument("--first-run", type=int, default=1, help="number of the first run (e.g. 4 after 3 runs)")
    parser.add_argument("--conversation", choices=sorted(CONVERSATIONS), default="switching")
    args = parser.parse_args()
    unknown = set(args.arms) - set(ARMS)
    if unknown:
        sys.exit(f"Unknown arms: {sorted(unknown)}")
    if args.dry_run:
        for arm in args.arms:
            print(f"{arm:26} {len(system_prompt(arm)):>6} characters of system prompt")
        conversation = CONVERSATIONS[args.conversation]
        print(f"\n{len(args.arms)} arms x {args.runs} runs x {len(conversation)} messages = "
              f"{len(args.arms) * args.runs * len(conversation)} agent turns. Nothing was sent.")
        return

    scratch = tempfile.mkdtemp(prefix="pidgin_experiment_")
    for name, value in {"NAVIGATOR_DB": "test.db", "NAVIGATOR_TOOL_LOG": "tool_calls.jsonl",
                        "NAVIGATOR_CONVERSATION_LOG": "conversations.jsonl", "NAVIGATOR_SESSIONS": "sessions",
                        "NAVIGATOR_USAGE_LOG": "usage.jsonl"}.items():
        os.environ[name] = str(Path(scratch) / value)

    suffix = f"_{args.label}" if args.label else ""
    raw_file = RAW_FILE.with_name(f"{RAW_FILE.stem}{suffix}.jsonl")
    report_file = REPORT_FILE.with_name(f"{REPORT_FILE.stem}{suffix}.md")
    jobs = [(arm, run) for run in range(args.first_run, args.first_run + args.runs) for arm in args.arms]
    rows: list[dict] = []
    raw_file.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool, raw_file.open("w", encoding="utf-8") as raw:
        conversation = CONVERSATIONS[args.conversation]
        for turns in pool.map(lambda job: run_conversation(*job, conversation), jobs):
            rows += turns
            raw.writelines(json.dumps(t, ensure_ascii=False) + "\n" for t in turns)
            raw.flush()
            arm, run = turns[0]["arm"], turns[0]["run"]
            print(f"done  {arm:26} run {run}: " + "".join("." if t["grade"] == "pass" else
                                                           "?" if t["grade"] == "read" else "X" for t in turns))
    report_file.write_text(report(rows, args.runs, conversation), encoding="utf-8")
    print(f"\nReport: {report_file.relative_to(config.ROOT)}; raw replies: {raw_file.relative_to(config.ROOT)}")


if __name__ == "__main__":
    main()
