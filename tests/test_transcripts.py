"""Conversations kept on the server, so any browser can show them again (src/logic/transcripts.py).

Free: the scripted model and temporary session folders (conftest.py), no network.
"""

import json
import os

from test_server import SAVE, client, model, result, run  # noqa: F401 (model is a fixture)

from src.logic import transcripts
from src.logic.numbers import NOT_CONFIRMED


def saved_session(session_id: str, user_id: str, messages: list[dict]) -> None:
    """A session folder as Strands writes it, from before transcripts existed."""
    folder = transcripts.sessions_dir() / f"session_{session_id}" / transcripts.AGENT_FOLDER
    (folder / "messages").mkdir(parents=True)
    (folder / "agent.json").write_text(json.dumps({"state": {"user_id": user_id}}), encoding="utf-8")
    for number, message in enumerate(messages):
        (folder / "messages" / f"message_{number}.json").write_text(json.dumps({"message": message}), encoding="utf-8")


OLD_CHAT = [
    {"role": "user", "content": [{"text": "How much is NDPC registration?"},
                                 {"text": "(Reply language: I wrote in English, so write your whole reply in English.)"}]},
    {"role": "assistant", "content": [{"text": "Let me check."}, {"toolUse": {"name": "vector_search", "input": {"query": "NDPC fee"}}}]},
    {"role": "user", "content": [{"toolResult": {"content": [{"text": '{"text": "OHL tier: N10,000"}'}]}}]},
    {"role": "assistant", "content": [{"text": "It is ₦10,000 for your tier. Renewal is ₦7,500."}]},
    {"role": "user", "content": [{"text": "Thanks"}]},
    {"role": "assistant", "content": [{"text": "You're welcome."}]},
]


def test_an_old_conversation_is_rebuilt_from_the_saved_messages_with_amounts_checked():
    saved_session("demo-old-1", "demo-old", OLD_CHAT)
    found = transcripts.latest("demo-old")
    assert found["threadId"] == "demo-old-1"
    texts = [(m["from"], m["text"]) for m in found["messages"]]
    assert texts[0] == ("user", "How much is NDPC registration?")          # the language note is not the user's
    assert texts[1] == ("agent", f"It is ₦10,000 for your tier. {NOT_CONFIRMED[False]}")   # the final answer only
    assert texts[2:] == [("user", "Thanks"), ("agent", "You're welcome.")]
    assert found["messages"][1]["final"]["tools"][0]["tool"] == "vector_search"


def test_the_latest_conversation_of_that_user_only_is_returned():
    saved_session("demo-old-1", "demo-old", OLD_CHAT)
    saved_session("demo-old-2", "demo-old", OLD_CHAT[4:])
    saved_session("demo-other-1", "demo-other", OLD_CHAT)
    older = transcripts.sessions_dir() / "session_demo-old-1" / transcripts.AGENT_FOLDER / "agent.json"
    os.utime(older, (1, 1))
    assert transcripts.latest("demo-old")["threadId"] == "demo-old-2"
    assert transcripts.latest("nobody") == {"threadId": None, "messages": []}


def test_a_conversation_comes_back_from_the_server_with_the_yes_no_answer(model):  # noqa: F811
    model.add([("save_checklist", SAVE)])
    _, events = run("Save my zobo checklist", user="demo-back")
    first = result(events)
    model.add("Saved.")
    run("Yes", thread=first["threadId"], user="demo-back")
    found = client.get("/api/conversation", params={"userId": "demo-back"}).json()
    assert found["threadId"] == first["threadId"]
    assert [(m["from"], m["text"]) for m in found["messages"]] == [
        ("user", "Save my zobo checklist"), ("agent", first["reply"]), ("user", "Yes"), ("agent", "Saved.")]
    assert found["messages"][1]["final"]["question"] == first["question"]   # the page shows the yes/no card


def test_an_old_conversation_opened_again_keeps_its_earlier_turns(model):  # noqa: F811
    from server import server
    model.add("Hello.")
    _, events = run("First question", user="demo-old")
    thread = result(events)["threadId"]
    (transcripts.sessions_dir() / f"session_{thread}" / "transcript.jsonl").unlink()   # as before transcripts
    server._agents.clear()                                                            # as after a restart
    model.add("Anything else?")
    run("One more question", thread=thread, user="demo-old")
    found = transcripts.latest("demo-old")["messages"]
    assert [(m["from"], m["text"]) for m in found] == [("user", "First question"), ("agent", "Hello."),
                                                       ("user", "One more question"), ("agent", "Anything else?")]


def test_a_bad_user_id_is_refused():
    assert client.get("/api/conversation", params={"userId": "a/b"}).status_code == 400
