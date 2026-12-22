"""Conversations as the user saw them, kept on the server so any browser can show them again.

The chat page keeps each user's conversation in the browser (localStorage), and a browser keeps one
copy per address: a new browser, a private window, or http://127.0.0.1:8000 instead of
http://localhost:8000 started with an empty chat, and chats from the terminal (dev_tools/chat.py) never
showed on the page at all. The checklist and reminders came back because they live on the server.

So every turn is also written next to the agent's own session files:
  local_data/sessions/session_<id>/transcript.jsonl   one line per turn: the user's words, the reply as
                                                      shown (amounts checked), the yes/no question, the
                                                      tools and the graph
latest(user_id) returns the user's most recent conversation in the chat page's own message shape.

Sessions from before transcripts existed are rebuilt from the agent's saved messages: the user's words
and the final answer of each turn, with every amount checked again against that conversation's tool
results (src/logic/numbers.py). Their yes/no answers were never saved, so those show as the agent's
reply alone. When such a session is opened again, the rebuilt turns are written to its transcript
first (backfill), so it stays complete as new turns are added.
"""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from .. import config
from .numbers import AmountCheck, values_in

AGENT_FOLDER = Path("agents") / "agent_navigator"   # where Strands keeps the agent's state and messages
# notes the agent's language hook appends to the user's message (src/agent/hooks.py): not the user's words
LANGUAGE_NOTE = re.compile(r"^\(Reply language: .*\)$")


def sessions_dir() -> Path:
    return Path(os.environ.get("NAVIGATOR_SESSIONS", config.SESSIONS_DIR))


def _folder(session_id: str) -> Path:
    return sessions_dir() / f"session_{session_id}"


def _transcript(folder: Path) -> Path:
    return folder / "transcript.jsonl"


def _append(folder: Path, turns: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with _transcript(folder).open("a", encoding="utf-8") as handle:
        for turn in turns:
            handle.write(json.dumps(turn, ensure_ascii=False, default=str) + "\n")


def record(session_id: str, user: str, result: dict, model: str | None) -> None:
    """Keep one turn: the user's words and the reply exactly as the page shows it."""
    _append(_folder(session_id), [{
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "user": user,
        "reply": result.get("reply", ""), "question": result.get("question"),
        "tools": result.get("tools", []), "graph": result.get("graph"), "model": model}])


def _saved_messages(folder: Path) -> list[dict]:
    files = (folder / AGENT_FOLDER / "messages").glob("message_*.json")
    ordered = sorted(files, key=lambda path: int(path.stem.split("_")[1]))
    return [json.loads(path.read_text(encoding="utf-8"))["message"] for path in ordered]


def rebuild(folder: Path) -> list[dict]:
    """The turns of a session that has no transcript, from the agent's saved messages."""
    messages = _saved_messages(folder)
    tool_texts = [part["text"] for message in messages for block in message.get("content", [])
                  if "toolResult" in block for part in block["toolResult"].get("content", []) if "text" in part]
    known = AmountCheck.from_sources(tool_texts).known
    turns, current = [], None
    for message in messages:
        texts = [block["text"] for block in message.get("content", []) if "text" in block]
        if message.get("role") == "user":
            words = [text for text in texts if not LANGUAGE_NOTE.match(text.strip())]
            if words:                            # tool results carry no text: they continue the same turn
                current = {"user": "\n".join(words).strip(), "reply": "", "question": None, "tools": [],
                           "graph": None, "model": None}
                turns.append(current)
        elif current is not None:
            current["tools"] += [{"tool": block["toolUse"]["name"], "inputs": block["toolUse"].get("input") or {},
                                  "status": None} for block in message.get("content", []) if "toolUse" in block]
            if texts:                            # the last text of the turn is the answer the user saw
                current["reply"] = "\n".join(texts).strip()
    for turn in turns:
        turn["reply"] = AmountCheck(known | values_in(turn["user"])).reply(turn["reply"])
    return turns


def _turns(folder: Path) -> list[dict]:
    path = _transcript(folder)
    if not path.exists():
        return rebuild(folder)
    turns = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            turns.append(json.loads(line))
        except ValueError:                       # a line still being written
            continue
    return turns


def backfill(session_id: str) -> None:
    """Before a session without a transcript gets its first new turn, write down the turns it already has."""
    folder = _folder(session_id)
    if not _transcript(folder).exists() and (folder / AGENT_FOLDER / "messages").exists():
        turns = rebuild(folder)
        if turns:
            _append(folder, turns)


def _owner(folder: Path) -> str | None:
    try:
        state = json.loads((folder / AGENT_FOLDER / "agent.json").read_text(encoding="utf-8"))["state"]
        return state.get("user_id")
    except (OSError, ValueError, KeyError):
        return None


def _last_change(folder: Path) -> float:
    paths = [folder / AGENT_FOLDER / "agent.json", _transcript(folder)]
    return max((path.stat().st_mtime for path in paths if path.exists()), default=0.0)


def as_page_messages(session_id: str, turns: list[dict]) -> list[dict]:
    """Turns in the chat page's message shape (frontend/src/pages/Chat.jsx)."""
    messages = []
    for number, turn in enumerate(turns):
        messages.append({"id": f"{session_id}-{number}-user", "from": "user", "text": turn["user"]})
        if turn.get("reply") or turn.get("question"):
            messages.append({"id": f"{session_id}-{number}-agent", "from": "agent", "text": turn.get("reply", ""),
                             "final": {"reply": turn.get("reply", ""), "question": turn.get("question"),
                                       "tools": turn.get("tools") or [], "graph": turn.get("graph"),
                                       "model": turn.get("model"), "seconds": None}})
    return messages


def latest(user_id: str) -> dict:
    """The user's most recent conversation that has any turns: {threadId, messages}, or empty."""
    folders = [f for f in sessions_dir().glob("session_*") if f.is_dir() and _owner(f) == user_id]
    for folder in sorted(folders, key=_last_change, reverse=True):
        turns = _turns(folder)
        if turns:
            session_id = folder.name.removeprefix("session_")
            return {"threadId": session_id, "messages": as_page_messages(session_id, turns)}
    return {"threadId": None, "messages": []}
