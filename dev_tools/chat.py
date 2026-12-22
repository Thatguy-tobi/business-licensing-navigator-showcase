"""Talk to the agent in the terminal. Replies print word by word as the model writes them.

Usage:
  python dev_tools/chat.py                   # as the synthetic user demo-amaka
  python dev_tools/chat.py --user demo-tunde --show-tools --show-graph

Type "quit" to stop. Tool calls are logged to local_data/logs/tool_calls.jsonl either way.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.agent.agent import Agent  # noqa: E402


async def stream_reply(agent: Agent, message: str, show_tools: bool) -> dict:
    """Print the reply as it is written; return the final result (as Agent.send would)."""
    print("\nNavigator: ", end="", flush=True)
    streamed, result = "", {}
    async for event in agent.stream(message):
        if event["type"] == "text":
            streamed += event["text"]
            print(event["text"], end="", flush=True)
        elif event["type"] == "tool" and show_tools:
            print(f"\n  [checking: {event['tool']}]\n", end="", flush=True)
        elif event["type"] == "done":
            result = event
    if not streamed.strip():          # nothing streamed: an apology, or the loop-limit message
        print(result["reply"], end="")
    elif result["question"]:          # the yes/no question is added after the model stops
        print(f"\n\n{result['question']}", end="")
    print("\n")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", default="demo-amaka", help="synthetic user id")
    parser.add_argument("--show-tools", action="store_true", help="print each tool the agent calls")
    parser.add_argument("--show-graph", action="store_true", help="print the part of the graph behind each answer")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    agent = Agent(args.user)
    print(f"Business Licensing Navigator (user {args.user}, session {agent.session_id}). Type 'quit' to stop.\n")
    while True:
        try:
            message = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if message.lower() in {"quit", "exit"}:
            break
        if not message:
            continue
        result = asyncio.run(stream_reply(agent, message, args.show_tools))
        if args.show_tools:
            for call in result["tools"]:
                print(f"  [tool] {call['tool']} {call['status'] or ''}")
            print()
        if args.show_graph and result["graph"]:
            print(f"[graph] {result['graph']['text']}\n")
    print(f"Tokens used: {agent.usage['input_tokens']} in, {agent.usage['output_tokens']} out")


if __name__ == "__main__":
    main()
