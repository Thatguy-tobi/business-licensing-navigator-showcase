"""The agent's Strands tools: thin wrappers over src/logic.

- Knowledge tools (read-only): look_up_fees, vector_search, read_official_source,
  search_official_documents, get_requirements, get_dependencies, plan_steps, explain_path, and
  query_graph (a read-only Cypher query the model writes, checked before it runs: ADR 0024)
- Checklist tools: save_checklist, get_checklist, update_progress, set_reminder
- Filing tools (Navigator v2, ADR 0025): get_filing_form, save_filing_answers, forget_filing,
  get_submission_steps
- handoff_to_human

Identity: the user id comes from the invocation state the caller passes to the agent, read
through ToolContext (`session_user`); the model never sees or chooses it.

Confirmation: a tool that changes data previews the change, then calls `ask_to_confirm`. The first
time, Strands stops the agent and returns the interrupt to the caller (src/agent/agent.py), which
shows the user the question. The user's next message is passed back as the interrupt's response;
Strands runs the tool again, and this time `interrupt()` returns that reply. Only the caller can
answer an interrupt, so the model cannot approve a change on the user's behalf.
"""

from typing import Literal

from strands import ToolContext, tool
from typing_extensions import (
    TypedDict,  # pydantic needs this TypedDict on Python < 3.12
)

from ..logic import checklists, fees, graph, graph_query, official_documents, search
from ..logic import filing as filing_logic
from ..logic.language import is_clear_yes

# --- Input types (Strands turns these into the JSON schemas the model sees) ------------------

BusinessType = Literal["bt_packaged_drinks", "bt_online_store", "bt_retail_pharmacy"]
HandoffReason = Literal["unsure", "user_upset", "user_asked", "out_of_scope"]
Filing = Literal["cac_business_name"]


class Profile(TypedDict, total=False):
    """What is known about the user's business. Leave a key out when the answer is unknown.

    is_company: registered (or to be registered) as a company (Ltd), not a business name.
    collects_personal_data: keeps records of customers' or patients' personal details.
    has_premises: operates from a shop, office or production space in the state.
    pharmacist_owned: the pharmacy is owned by the registered pharmacist.
    """

    is_company: bool
    collects_personal_data: bool
    has_premises: bool
    pharmacist_owned: bool


# --- Session user and confirmation -----------------------------------------------------------

def session_user(tool_context: ToolContext) -> str:
    user_id = tool_context.invocation_state.get("user_id")
    if not user_id:
        raise PermissionError("No user id in the invocation state; the agent must be called with one.")
    return user_id


def ask_to_confirm(tool_context: ToolContext, tool: str, preview: dict) -> tuple[bool, str]:
    """Pause for the user's answer to `preview`; return (approved, the user's reply)."""
    reply = tool_context.interrupt(f"confirm_{tool}", reason={"tool": tool, "preview": preview})
    reply = str(reply)
    return is_clear_yes(reply), reply


def not_confirmed(reply: str) -> dict:
    return {"status": "not_confirmed", "user_reply": reply,
            "message": "Nothing was changed: the user did not say yes. Read their reply and respond to it."}


# --- Knowledge tools (read-only) -------------------------------------------------------------

@tool
def look_up_fees(requirement_id: str | None = None, state: str | None = None, business: str | None = None,
                 zone: str | None = None) -> dict:
    """The checked fees table: exact amounts for a requirement, copied from the official source and
    checked against its page. Use it first for any amount: Oyo business premises registration and
    renewal (by type of business and zone), Lagos business premises, NDPC registration tiers.

    Copy each amount exactly as returned, with its source and page. If no row is returned, the amount
    is not in the checked records: say so and point the user to the regulator. If no row names the
    user's kind of business, do not pick the closest class: the regulator decides the class.

    Args:
        requirement_id: e.g. "oyo_business_premises", "lirs_business_premises", "ndpc_registration".
        state: "Oyo" or "Lagos"; national fees (NDPC) are always included.
        business: The kind of business in a few words, e.g. "supermarket", "hospital", "bakery".
        zone: Oyo zone "A" (Ibadan), "B" (Oyo/Ogbomoso) or "C" (Ibarapa/Oke-Ogun); Lagos "urban" or "rural".
    """
    return fees.look_up_fees(requirement_id, state, business, zone)


@tool
def vector_search(query: str, k: int = 5, doc: str | None = None) -> list | dict:
    """Search the official-source summaries for details: fees, forms, documents, timelines, offices, rules.

    Use for "how", "how much" and "which form". Returns chunks with summary name, section, citations
    and official URLs. Results marked cited=false only point to a source and are not evidence. If no
    chunk actually answers the question, say you don't know and give the official source.

    Args:
        query: The question, in English or Pidgin.
        k: Number of chunks to return, 1 to 10.
        doc: Optional: limit the search to one summary file.
    """
    return search.vector_search(query, max(1, min(k, 10)), doc)


@tool
def read_official_source(source: str, page: int | None = None, section: str | None = None) -> dict:
    """Read the official document behind a summary citation, for detail the summary leaves out.

    Follow a citation from vector_search: [S7 p.8, 3.2] means source "S7", page 8. For a web page
    (no page number), give part of the section title instead. Returns that page's passages of the
    official document. They are not checked: explain from them, but never take an amount from them.

    Args:
        source: The source id from the citation, e.g. "S7".
        page: The page from the citation, e.g. 8.
        section: For web pages: part of the section title, e.g. "e-TCC".
    """
    return official_documents.read_official_source(source, page, section)


@tool
def search_official_documents(query: str, k: int = 5, source: str | None = None) -> dict:
    """Search the full official documents, only when the summaries (vector_search) say nothing about
    the question. Returns passages with source, pages and section. They are not checked: explain from
    them, but never take an amount from them.

    Args:
        query: The question, in English or Pidgin.
        k: Number of passages to return, 1 to 10.
        source: Optional: limit the search to one official document, e.g. "S9".
    """
    return official_documents.search_official_documents(query, max(1, min(k, 10)), source)


@tool
def get_requirements(business_types: list[BusinessType], state: str, profile: Profile | None = None) -> dict:
    """List what a business needs in a state, from the knowledge graph.

    Returns direct requirements and the prerequisites they need, in dependency order, with
    regulators and conditions, plus questions to ask when the profile is incomplete.

    Args:
        business_types: bt_packaged_drinks (packaged food and drinks, e.g. zobo), bt_online_store
            (sells online), bt_retail_pharmacy. A business that does several of these gets several.
        state: Nigerian state: "Lagos" or "Oyo" (Ibadan is in Oyo).
        profile: What is known about the business; leave out unknown answers.
    """
    return graph.get_requirements(business_types, state, dict(profile or {}))


@tool
def get_dependencies(requirement_id: str) -> dict:
    """For one requirement: what must be done first (cited), everything upstream, what it unlocks,
    its required documents and its regulator.

    Args:
        requirement_id: The requirement's id, e.g. "nafdac_facility_inspection".
    """
    return graph.get_dependencies(requirement_id)


@tool
def plan_steps(business_types: list[BusinessType], state: str, profile: Profile | None = None,
               completed: list[str] | None = None) -> dict:
    """The ordered checklist for the business, following the graph's dependencies.

    Each step is done, ready, blocked, or order_not_stated (the sources do not say what comes
    first). Steps marked only_if depend on an unanswered question; always pass on a step's note.
    Each step says what must come first and why, with a cite to use.

    Args:
        business_types: bt_packaged_drinks, bt_online_store and/or bt_retail_pharmacy.
        state: Nigerian state: "Lagos" or "Oyo" (Ibadan is in Oyo).
        profile: What is known about the business; leave out unknown answers.
        completed: Requirement ids already done.
    """
    return graph.plan_steps(business_types, state, dict(profile or {}), completed)


@tool
def explain_path(requirement_id: str, prerequisite_id: str | None = None) -> dict:
    """Explain why one requirement comes before another, as a chain of cited DEPENDS_ON links.

    Use for "why do I need X before Y?". Without prerequisite_id, returns the longest chain below
    the requirement.

    Args:
        requirement_id: The later step (Y).
        prerequisite_id: The earlier step (X).
    """
    return graph.explain_path(requirement_id, prerequisite_id)


@tool
def query_graph(cypher: str) -> dict:
    """Run a read-only Cypher query you write on the knowledge graph, for questions the other graph tools
    cannot answer: lists or counts across business types, regulators or states, documents several steps
    share, steps with no stated order. Prefer plan_steps, get_requirements, get_dependencies and
    explain_path when they fit. Never use it for fees (look_up_fees) or document text (the search tools).

    Read only: MATCH ... RETURN, one query, no CREATE, MERGE, SET, DELETE, REMOVE, CALL or LOAD CSV.
    Return names and sources, not whole nodes, e.g. RETURN q.name AS step, q.source AS source.
    At most 50 rows come back. If the result has an error, read it, fix the query and try once more.

    The graph:
    (:BusinessType {id, name})  bt_packaged_drinks, bt_online_store, bt_retail_pharmacy
    (:Requirement {id, name, doc, source, scope, recurring, prerequisites_stated})
        recurring is true for renewals; prerequisites_stated is false only when the sources do not say
        what comes first (missing or true: they do)
    (:Regulator {id, name})  e.g. reg_cac, reg_nafdac, reg_pcn, reg_ndpc, reg_lirs, reg_oyo_trade
    (:RequiredDocument {id, name})
    (:State {id, name})  Lagos, Oyo
    (:BusinessType)-[:REQUIRES {condition, when, group, note, source}]->(:Requirement)
    (:Requirement)-[:DEPENDS_ON {reason, group, source}]->(:Requirement)   the second comes first
    (:Requirement)-[:ISSUED_BY]->(:Regulator)
    (:Requirement)-[:NEEDS_DOCUMENT]->(:RequiredDocument)
    (:Requirement)-[:APPLIES_IN]->(:State)

    Args:
        cypher: One read-only Cypher query.
    """
    return graph_query.query_graph(cypher)


# --- Checklist tools (changes are confirmed through interrupts) ------------------------------

def _preview_then_apply(tool_context: ToolContext, tool_name: str, change) -> dict:
    """Preview the change, ask the user, and apply it only after a clear yes."""
    preview = change(confirmed=False)
    if preview.get("status") != "needs_confirmation":
        return preview                      # nothing to confirm: not found, invalid date, not covered...
    approved, reply = ask_to_confirm(tool_context, tool_name, preview)
    return change(confirmed=True) if approved else not_confirmed(reply)


@tool(context=True)
def save_checklist(business_types: list[BusinessType], state: str, profile: Profile,
                   tool_context: ToolContext) -> dict:
    """Save or update the user's checklist; steps already marked done are kept.

    The user is asked to confirm before anything is saved; you do not need to ask separately.

    Args:
        business_types: bt_packaged_drinks, bt_online_store and/or bt_retail_pharmacy.
        state: Nigerian state: "Lagos" or "Oyo" (Ibadan is in Oyo).
        profile: What is known about the business; leave out unknown answers.
    """
    user_id = session_user(tool_context)
    return _preview_then_apply(tool_context, "save_checklist", lambda confirmed: checklists.save_checklist(
        user_id, business_types, state, dict(profile), confirmed=confirmed))


@tool(context=True)
def get_checklist(tool_context: ToolContext) -> dict:
    """Read the user's saved checklist with their progress."""
    return checklists.get_checklist(session_user(tool_context))


@tool(context=True)
def update_progress(requirement_id: str, tool_context: ToolContext, done: bool = True) -> dict:
    """Mark a step of the saved checklist done (or not done) and re-plan what is left.

    Returns the steps that just became ready. The user is asked to confirm first.

    Args:
        requirement_id: The step's requirement id, e.g. "cac_business_name".
        done: False to undo.
    """
    user_id = session_user(tool_context)
    return _preview_then_apply(tool_context, "update_progress", lambda confirmed: checklists.update_progress(
        user_id, requirement_id, done, confirmed=confirmed))


@tool(context=True)
def set_reminder(requirement_id: str, remind_on: str, tool_context: ToolContext, note: str = "") -> dict:
    """Create a mock reminder for a checklist step on a date. Nothing is actually sent; say so.

    The user is asked to confirm first.

    Args:
        requirement_id: The step's requirement id.
        remind_on: Date as YYYY-MM-DD.
        note: Optional note for the reminder.
    """
    user_id = session_user(tool_context)
    return _preview_then_apply(tool_context, "set_reminder", lambda confirmed: checklists.set_reminder(
        user_id, requirement_id, remind_on, note, confirmed=confirmed))


# --- Preparing a filing (Navigator v2, ADR 0025) ---------------------------------------------

@tool(context=True)
def get_filing_form(tool_context: ToolContext, filing: Filing = "cac_business_name") -> dict:
    """The official form for a filing, field by field, with what the user has already given.

    Each field has its label on the official form, a citation, and a status: missing, saved,
    approved (by the user on the review page) or enter_on_portal (never stored: the user types it
    into the portal themselves; never ask for it). Ask for the missing required fields a few at a time.

    Args:
        filing: Which filing; only "cac_business_name" (CAC business name registration) for now.
    """
    return filing_logic.get_filing_form(session_user(tool_context), filing)


@tool(context=True)
def save_filing_answers(answers: dict[str, str], tool_context: ToolContext,
                        filing: Filing = "cac_business_name") -> dict:
    """Save the user's answers to the official form, after checking each one.

    Use the field ids from get_filing_form, with exactly what the user said (dates as YYYY-MM-DD).
    Never include the NIN or identity number: they are refused and never stored. Values that fail a
    check come back under "problems"; ask the user again for those. The user is asked to confirm
    before anything is saved; you do not need to ask separately.

    Args:
        answers: {field id: the user's answer}, e.g. {"surname": "Okafor", "business_state": "Oyo"}.
        filing: Which filing; only "cac_business_name" for now.
    """
    user_id = session_user(tool_context)
    return _preview_then_apply(tool_context, "save_filing_answers", lambda confirmed: filing_logic.save_answers(
        user_id, filing, dict(answers), confirmed=confirmed))


@tool(context=True)
def forget_filing(tool_context: ToolContext, filing: Filing = "cac_business_name") -> dict:
    """Permanently delete every answer the user saved for a filing, when they ask you to.

    The user is asked to confirm first.

    Args:
        filing: Which filing; only "cac_business_name" for now.
    """
    user_id = session_user(tool_context)
    return _preview_then_apply(tool_context, "forget_filing", lambda confirmed: filing_logic.forget(
        user_id, filing, confirmed=confirmed))


@tool(context=True)
def get_submission_steps(tool_context: ToolContext, filing: Filing = "cac_business_name") -> dict:
    """The official portal's steps for submitting a filing, in order, with what to type at each step.

    The user logs in, pays and submits; you never do, and never ask for their portal password.

    Args:
        filing: Which filing; only "cac_business_name" for now.
    """
    return filing_logic.submission_steps(session_user(tool_context), filing)


# --- Handoff ---------------------------------------------------------------------------------

@tool(context=True)
def handoff_to_human(reason: HandoffReason, summary: str, tool_context: ToolContext) -> dict:
    """Pass the conversation to a human adviser when you are unsure, the user is upset, the user asks
    for a person, or the question is outside the knowledge base. Tell the user you have done so.

    Args:
        reason: Why you are handing over.
        summary: A summary a human can act on: who the user is, what they need, what was already
            answered and why you are handing over.
    """
    return checklists.handoff_to_human(session_user(tool_context), reason, summary)


ALL_TOOLS = [look_up_fees, vector_search, read_official_source, search_official_documents, get_requirements, get_dependencies,
             plan_steps, explain_path, query_graph,
             save_checklist, get_checklist, update_progress, set_reminder,
             get_filing_form, save_filing_answers, forget_filing, get_submission_steps, handoff_to_human]

# tools that change data, and therefore always ask the user first
CHANGES_DATA = {"save_checklist", "update_progress", "set_reminder", "save_filing_answers", "forget_filing"}
