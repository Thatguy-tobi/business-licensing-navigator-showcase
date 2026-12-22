// Calls to the demo server (server/server.py). In development Vite forwards /api to the server
// (vite.config.js); the built app is served by the server itself, so the same paths work in both.

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function getJson(path) {
  let response;
  try {
    response = await fetch(path);
  } catch {
    throw new ApiError("The Navigator server is not answering. Is it running?", 0);
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(body.detail || `The server answered ${response.status}.`, response.status);
  return body;
}

export const getInfo = () => getJson("/api/info");
export const getChecklist = (userId) => getJson(`/api/checklist?userId=${encodeURIComponent(userId)}`);
export const getConversation = (userId) => getJson(`/api/conversation?userId=${encodeURIComponent(userId)}`);
export const getConversationUsage = (threadId) => getJson(`/api/sessions/${encodeURIComponent(threadId)}/usage`);
export const getAdminUsage = (days) => getJson(`/api/admin/usage?days=${days}`);

async function sendJson(method, path, body) {
  let response;
  try {
    response = await fetch(path, {
      method, headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("The Navigator server is not answering. Is it running?", 0);
  }
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(result.detail || `The server answered ${response.status}.`, response.status);
  return result;
}

// Navigator v2: the official form, the user's answers and their approvals (ADR 0025)
export const getFiling = (userId) => getJson(`/api/filing?userId=${encodeURIComponent(userId)}`);
export const approveField = (userId, field, approved) => sendJson("POST", "/api/filing/approve", { userId, field, approved });
export const forgetFiling = (userId) => sendJson("DELETE", `/api/filing?userId=${encodeURIComponent(userId)}`);

// CAC's own form with the approved answers written in; resolves to { blob, filename }
export async function getFilingPdf(userId) {
  let response;
  try {
    response = await fetch(`/api/filing/pdf?userId=${encodeURIComponent(userId)}`);
  } catch {
    throw new ApiError("The Navigator server is not answering. Is it running?", 0);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(body.detail || `The server answered ${response.status}.`, response.status);
  }
  const match = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") || "");
  return { blob: await response.blob(), filename: match ? match[1] : "business-name-form.pdf" };
}

const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`).replace(/-/g, "");

// Send one message and read the agent's reply as AG-UI events (server-sent events over a POST).
// onEvent receives each event: RUN_STARTED, TEXT_MESSAGE_CONTENT, TOOL_CALL_START, CUSTOM
// ("navigator.result"), RUN_FINISHED or RUN_ERROR. Errors before the stream starts arrive as RUN_ERROR too.
export async function runAgent({ threadId, text, userId, language, onEvent }) {
  let response;
  try {
    response = await fetch("/api/agent", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({
        threadId: threadId || null, runId: newId(),
        messages: [{ id: newId(), role: "user", content: text }],
        state: {}, tools: [], context: [], forwardedProps: { userId, language },
      }),
    });
  } catch {
    onEvent({ type: "RUN_ERROR", code: "OFFLINE", message: "The Navigator server is not answering. Is it running?" });
    return;
  }
  if (!response.body) {
    onEvent({ type: "RUN_ERROR", code: "HTTP", message: `The server answered ${response.status}.` });
    return;
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let ended = false;
  const handle = (block) => {
    const data = block.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trim()).join("");
    if (!data) return;
    try {
      const event = JSON.parse(data);
      if (event.type === "RUN_FINISHED" || event.type === "RUN_ERROR") ended = true;
      onEvent(event);
    } catch { /* a malformed event is skipped; the run still ends with RUN_FINISHED or RUN_ERROR */ }
  };
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let end;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        handle(buffer.slice(0, end));
        buffer = buffer.slice(end + 2);
      }
    }
    if (buffer.trim()) handle(buffer);
  } catch {
    if (!ended) onEvent({ type: "RUN_ERROR", code: "STREAM", message: "The connection to the server was lost mid-reply." });
    return;
  }
  if (!ended) onEvent({ type: "RUN_ERROR", code: "STREAM", message: "The reply ended early. Please try again." });
}
