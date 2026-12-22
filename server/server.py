"""The Navigator demo server: the agent behind the web pages, on this computer only.

  POST /api/agent                one user message in, AG-UI events out (server-sent events);
                                 also at POST /invocations, the AgentCore path
  GET  /ping                     health check ({"status": "Healthy"}, the AgentCore contract)
  GET  /api/info                 the model and what the agent covers
  GET  /api/checklist            the user's saved checklist, its plan graph and reminders (path page)
  GET  /api/conversation         the user's latest conversation as the chat page shows it
  GET  /api/filing               the official form with the user's answers and approvals (filing page)
  GET  /api/filing/pdf           CAC's own form with the user's approved answers written in
  POST /api/filing/approve       the user approves or withdraws approval of one answer
  DELETE /api/filing             delete the user's saved answers for a filing
  GET  /api/sessions/{id}/usage  one conversation's tokens and estimated cost (chat page)
  GET  /api/admin/usage          usage over the last days (usage page)
  /                              the built front end (frontend/dist), when it has been built

The request body of /api/agent follows AG-UI's RunAgentInput: threadId is the conversation (the
agent's session id; leave it out to start one), messages ends with the user's new message, and
forwardedProps carries {"userId": ..., "language": "auto" | "english" | "pidgin"}. The reply is a
stream of AG-UI events: RUN_STARTED, TEXT_MESSAGE_START / CONTENT / END while the reply is written,
TOOL_CALL_START / END for each tool, a CUSTOM event "navigator.result" with the final reply, the
yes/no question, the tools, the graph view and the usage, then RUN_FINISHED (or RUN_ERROR).

Run:  .venv/Scripts/python server/server.py   then open http://127.0.0.1:8000
      .venv/Scripts/python server/server.py --port 8080
"""

import argparse
import asyncio
import json
import sys
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from neo4j.exceptions import ServiceUnavailable, SessionExpired
from pydantic import BaseModel, ConfigDict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.agent.agent import Agent, check_id  # noqa: E402
from src.connections.claude import describe  # noqa: E402
from src.logic import checklists, filing, graph_view, transcripts  # noqa: E402
from src.logic.filing_pdf import fill_form  # noqa: E402
from src.logic.usage import read_usage, session_usage, summarise  # noqa: E402

DIST = config.ROOT / "frontend" / "dist"
LANGUAGES = ("auto", "english", "pidgin")
MAX_MESSAGE_CHARS = 2000   # the chat page cuts messages to this length too
MAX_AGENTS = 200           # conversations kept in memory; older idle ones are reloaded from disk when used

app = FastAPI(title="Navigator demo API", version="1.0.0",
              description="Business licensing guidance for Nigerian entrepreneurs, from a Strands agent.")

DATABASE_DOWN = ("The knowledge database is not answering right now, so your plan can't be worked out. "
                 "Nothing you saved is lost. Please try again in a few minutes.")


@app.exception_handler(ServiceUnavailable)
@app.exception_handler(SessionExpired)
async def database_down(request: Request, error: Exception) -> JSONResponse:
    """Neo4j unreachable (paused, or the network is down): a plain 503 instead of a bare 500.
    The cause stays in the server log; the page only gets the message a person can act on."""
    print(f"Database unavailable on {request.url.path}: {type(error).__name__}: {error}", file=sys.stderr)
    return JSONResponse({"detail": DATABASE_DOWN}, status_code=503)


# --- AG-UI request ------------------------------------------------------------------------------

class InputMessage(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str | None = None
    role: str
    content: str | None = ""


class RunAgentInput(BaseModel):
    model_config = ConfigDict(extra="allow")
    threadId: str | None = None
    runId: str | None = None
    messages: list[InputMessage] = []
    state: dict = {}
    tools: list = []
    context: list = []
    forwardedProps: dict = {}


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def run_error(message: str, code: str, status: int) -> StreamingResponse:
    """An AG-UI error, as a one-event stream with the matching HTTP status (as AgentCore does)."""
    return StreamingResponse(iter([sse({"type": "RUN_ERROR", "message": message, "code": code})]),
                             status_code=status, media_type="text/event-stream")


# --- Conversations -----------------------------------------------------------------------------

# One agent per conversation, and one lock per conversation so two messages never run at once in it.
# The most recently used MAX_AGENTS are kept in memory; an older idle one is dropped and, if its
# conversation continues, restored from its session files on disk (as after a restart).
_agents: OrderedDict[str, Agent] = OrderedDict()
_locks: dict[str, asyncio.Lock] = {}
_agents_lock = threading.Lock()       # conversation() runs in worker threads: two first messages of one
                                      # conversation must not each build an agent (and a lock) of their own
_running: set[asyncio.Task] = set()   # keeps background runs alive until they finish


def conversation(user_id: str, thread_id: str | None) -> tuple[str, Agent, asyncio.Lock]:
    session = thread_id or f"{user_id}-{uuid.uuid4().hex[:8]}"
    with _agents_lock:
        agent = _agents.get(session)
        if agent is None:
            agent = Agent(user_id, session_id=session)       # raises PermissionError for another user's session
            _agents[session], _locks[session] = agent, asyncio.Lock()
            for old in [s for s in _agents if s != session][:max(0, len(_agents) - MAX_AGENTS)]:
                if not _locks[old].locked():                  # never drop a conversation that is answering
                    del _agents[old], _locks[old]
        elif agent.user_id != user_id:
            raise PermissionError(f"Session {session} belongs to another user.")
        _agents.move_to_end(session)
        return session, agent, _locks[session]


async def agent_events(body: RunAgentInput):
    """Validate the request, then stream the agent's reply as AG-UI events."""
    props = body.forwardedProps or {}
    user_id = str(props.get("userId") or "demo-amaka")
    language = props.get("language") if props.get("language") in LANGUAGES else "auto"
    text = next((m.content or "" for m in reversed(body.messages) if m.role == "user"), "")
    if len(text) > MAX_MESSAGE_CHARS:
        return run_error(f"Messages can be up to {MAX_MESSAGE_CHARS} characters. Please shorten yours.",
                         "VALIDATION_ERROR", 400)
    try:
        check_id(user_id)
        if body.threadId:
            check_id(body.threadId, "thread id")
        session, agent, lock = await asyncio.to_thread(conversation, user_id, body.threadId)
    except ValueError as error:
        return run_error(str(error), "VALIDATION_ERROR", 400)
    except PermissionError as error:
        return run_error(str(error), "ACCESS_DENIED", 403)
    if lock.locked():
        return run_error("This conversation is still answering the previous message. Try again in a moment.",
                         "SESSION_BUSY", 409)

    run_id = body.runId or uuid.uuid4().hex
    queue: asyncio.Queue = asyncio.Queue()

    async def produce() -> None:
        # The agent runs here, not in the response: if the browser goes away mid-reply, the agent still
        # finishes its turn, so the conversation stays consistent for the next message.
        async with lock:
            started = time.time()
            agent.strands.state.set("language_choice", language)
            try:
                async for event in agent.stream(text):
                    if event["type"] == "done":
                        event = {**event, "seconds": round(time.time() - started, 1)}
                    await queue.put(event)
            except Exception as error:  # noqa: BLE001 (reported to the page as RUN_ERROR)
                await queue.put({"type": "crash", "error": f"{type(error).__name__}: {error}"})
            finally:
                await queue.put(None)

    task = asyncio.create_task(produce())
    _running.add(task)
    task.add_done_callback(_running.discard)

    async def stream():
        yield sse({"type": "RUN_STARTED", "threadId": session, "runId": run_id})
        message_id, tool_ids = None, []
        while (event := await queue.get()) is not None:
            if event["type"] == "text":
                if message_id is None:
                    message_id = f"msg-{uuid.uuid4().hex[:12]}"
                    yield sse({"type": "TEXT_MESSAGE_START", "messageId": message_id, "role": "assistant"})
                yield sse({"type": "TEXT_MESSAGE_CONTENT", "messageId": message_id, "delta": event["text"]})
            elif event["type"] == "tool":
                tool_ids.append(f"tool-{uuid.uuid4().hex[:12]}")
                yield sse({"type": "TOOL_CALL_START", "toolCallId": tool_ids[-1], "toolCallName": event["tool"],
                           "parentMessageId": message_id})
            elif event["type"] == "done":
                if message_id:
                    yield sse({"type": "TEXT_MESSAGE_END", "messageId": message_id})
                for tool_id in tool_ids:
                    yield sse({"type": "TOOL_CALL_END", "toolCallId": tool_id})
                result = {"threadId": session, "reply": event["reply"], "question": event.get("question"),
                          "tools": event["tools"], "graph": event.get("graph"), "seconds": event.get("seconds"),
                          "model": agent.model_name, "usage": agent.usage}
                yield sse({"type": "CUSTOM", "name": "navigator.result", "value": result})
                yield sse({"type": "RUN_FINISHED", "threadId": session, "runId": run_id,
                           "result": {"reply": event["reply"]}})
            elif event["type"] == "crash":
                yield sse({"type": "RUN_ERROR", "message": event["error"], "code": "AGENT_ERROR"})

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/agent", tags=["agent"])
async def run_agent(body: RunAgentInput):
    """One user message in, the agent's reply out as AG-UI server-sent events."""
    return await agent_events(body)


@app.post("/invocations", tags=["agent"], include_in_schema=False)
async def invocations(body: RunAgentInput):
    return await agent_events(body)


@app.get("/ping", tags=["system"])
def ping() -> dict:
    return {"status": "Healthy"}


@app.get("/api/info", tags=["system"])
def info() -> dict:
    return {"model": describe("agent"), "states": ["Lagos", "Oyo"],
            "business_types": ["Packaged food and drinks (e.g. zobo)", "Online store", "Retail pharmacy"]}


# --- The user's checklist, and usage -----------------------------------------------------------

def _valid(value: str, what: str) -> str:
    try:
        return check_id(value, what)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@app.get("/api/checklist", tags=["checklist"])
def checklist(user_id: str = Query(..., alias="userId")) -> dict:
    """The saved checklist, re-planned with progress, its plan as a graph, and the user's reminders."""
    saved = checklists.get_checklist(_valid(user_id, "user id"))
    if saved["status"] != "found":
        return {"status": "not_found"}
    plan = saved["checklist"]
    names = {rid: step["name"] for step in plan.get("steps", []) for rid in step["requirement_ids"]}
    reminders = [{**r, "step": names.get(r["requirement_id"], r["requirement_id"])}
                 for r in checklists.list_reminders(user_id)]
    try:
        graph = graph_view.build([("plan_steps", plan)])
    except Exception:  # noqa: BLE001 (the page works without the picture)
        graph = None
    return {"status": "found", "profile": saved["profile"], "checklist": plan, "graph": graph, "reminders": reminders}


@app.get("/api/conversation", tags=["checklist"])
def latest_conversation(user_id: str = Query(..., alias="userId")) -> dict:
    """The user's most recent conversation, so a browser that has none saved can show it again."""
    return transcripts.latest(_valid(user_id, "user id"))


# --- Preparing a filing (Navigator v2, ADR 0025) -----------------------------------------------

class Approval(BaseModel):
    userId: str
    filing: str = "cac_business_name"
    field: str
    approved: bool


def _filing_result(result: dict) -> dict:
    if result.get("status") == "unknown_filing":
        raise HTTPException(404, result["message"])
    return result


@app.get("/api/filing", tags=["filing"])
def filing_form(user_id: str = Query(..., alias="userId"), filing_id: str = Query("cac_business_name", alias="filing")) -> dict:
    """The official form with the user's answers and approvals, and the portal's steps (filing page)."""
    user_id = _valid(user_id, "user id")
    form = _filing_result(filing.get_filing_form(user_id, filing_id))
    return {**form, "submission": filing.submission_steps(user_id, filing_id)}


@app.get("/api/filing/pdf", tags=["filing"])
def filing_pdf_download(user_id: str = Query(..., alias="userId"),
                        filing_id: str = Query("cac_business_name", alias="filing")) -> Response:
    """CAC's own form with the user's approved answers written in (a draft until all are approved)."""
    result = _filing_result(fill_form(_valid(user_id, "user id"), filing_id))
    if result["status"] != "ready":
        detail = result["message"] + (f" ({', '.join(result['fields'])})" if result.get("fields") else "")
        raise HTTPException(409, detail)
    return Response(result["pdf"], media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{result["filename"]}"',
                             "Cache-Control": "no-store"})


@app.post("/api/filing/approve", tags=["filing"])
def approve_field(body: Approval) -> dict:
    """The user approves (or withdraws approval of) one saved answer. Only this page can approve."""
    result = _filing_result(filing.set_approval(_valid(body.userId, "user id"), body.filing, body.field, body.approved))
    if result["status"] in ("unknown_field", "not_saved"):
        raise HTTPException(400, result["message"])
    return result


@app.delete("/api/filing", tags=["filing"])
def forget_filing(user_id: str = Query(..., alias="userId"), filing_id: str = Query("cac_business_name", alias="filing")) -> dict:
    """Delete every saved answer of this filing for the user (the page asks them first)."""
    return _filing_result(filing.forget(_valid(user_id, "user id"), filing_id, confirmed=True))


@app.get("/api/sessions/{session}/usage", tags=["usage"])
def conversation_usage(session: str) -> dict:
    return session_usage(read_usage(), _valid(session, "session id"))


@app.get("/api/admin/usage", tags=["usage"])
def admin_usage(days: int = Query(14, ge=1, le=90)) -> dict:
    return summarise(read_usage(), days)


# --- The front end -------------------------------------------------------------------------------

@app.get("/{path:path}", include_in_schema=False)
def front_end(path: str, request: Request):
    """Serve the built React app; every page path (/chat, /path...) gets index.html."""
    if path.startswith("api/"):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    if not DIST.exists():
        return JSONResponse({"detail": "The front end is not built. Run: cd frontend && npm run build"},
                            status_code=404)
    file = (DIST / path).resolve()
    if path and file.is_file() and DIST.resolve() in file.parents:
        return FileResponse(file)   # built files have a new name on every build, so browsers may keep them
    # The page itself must never come from the browser's cache: an old copy points at an old build
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


def main() -> None:
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    print(f"Navigator demo on http://{args.host}:{args.port}  (model: {describe('agent')}). Ctrl+C to stop.",
          flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
