"""Hold one long conversation (24 turns) to check the agent survives history trimming.

Strands keeps the last 40 messages, so this conversation is trimmed partway through. Claude 5.5
models bind their thinking blocks to the history before them, so trimming used to make every
later request fail. This script fails if any turn errors.

Uses a throwaway database. Runs on the agent model from .env (Haiku 5.5).

Usage:
  python experiments/long_chat_test.py
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MESSAGES = [
    "I want to sell zobo in Lagos.", "Business name, no customer records.", "Save the checklist.", "Yes",
    "What documents does NAFDAC want?", "How long does NAFDAC take?", "Why Tax ID before NAFDAC?",
    "What does a Tax ID cost?", "I finished CAC registration.", "Yes", "What is next?",
    "Where is the NAFDAC office?", "What must my label show?", "Do I need trademark registration?",
    "What is fumigation for?", "Set a reminder for the Tax ID on 2027-01-15.", "Yes",
    "I also want to sell online and keep customer details.", "Update my checklist.", "Yes",
    "What is the NDPC fee for 500 customers?", "Abeg, wetin remain for my list?", "Thank you", "Show me my checklist.",
]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    workdir = Path(tempfile.mkdtemp(prefix="navigator-stress-"))
    # keep test sessions and logs out of local_data/sessions and local_data/logs
    os.environ.update(NAVIGATOR_DB=str(workdir / "stress.db"), NAVIGATOR_SESSIONS=str(workdir / "sessions"),
                      NAVIGATOR_TOOL_LOG=str(workdir / "tools.jsonl"),
                      NAVIGATOR_CONVERSATION_LOG=str(workdir / "conversations.jsonl"))
    from src.agent.agent import Agent  # import after the paths are set

    agent = Agent("demo-long")
    print(f"Model: {agent.model_name}")
    errors, trimmed = 0, False
    previous_length = 0
    for number, message in enumerate(MESSAGES, start=1):
        result = agent.send(message)
        length = len(agent.strands.messages)
        trimmed = trimmed or length < previous_length + 2
        previous_length = length
        failed = [t for t in result["tools"] if t["tool"] == "agent_error"]
        errors += bool(failed)
        tools = [f"{t['tool']}:{t['status']}" if t["status"] else t["tool"] for t in result["tools"]]
        print(f"{number:>2} {'ERROR' if failed else 'ok   '} history={length:>3} {tools} | {message[:40]}")
        if failed:
            print(f"     {failed[0]['inputs'].get('message', '')[:300]}")
    print(f"\nHistory trimmed during the run: {'yes' if trimmed else 'no'}; turns with errors: {errors}/{len(MESSAGES)}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
