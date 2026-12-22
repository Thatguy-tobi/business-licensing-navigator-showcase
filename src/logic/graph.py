"""Graph tools: fixed, parameterised Cypher queries over the knowledge graph in Neo4j.

The agent never writes Cypher itself. Each tool runs a fixed query with parameters, so
nothing the user types can change what the database does.

  get_requirements  what a business needs in a state (direct requirements + prerequisites)
  get_dependencies  what must be done before a requirement, its documents and regulators
  plan_steps        the ordered checklist, leaving out completed steps
  explain_path      the cited chain of DEPENDS_ON links behind "why X before Y?"

Conditional requirements carry a `when` key (a profile question such as
collects_personal_data). If the user's answer is unknown, plan_steps keeps the step, marks it
"only if ...", and returns the question for the agent to ask.

Every result carries `cite`: the summary's title and the official source, so the agent cites
what the user can check, never "the graph". DEPENDS_ON links carry the summary's `reason`. A step
whose summary does not say what must come first is marked order_not_stated, not ready.
"""

import json
import re
import threading
import time
from collections import defaultdict
from functools import cache

from .. import config
from ..connections.database import shared

BUSINESS_TYPES = {
    "bt_packaged_drinks": "Packaged food and drinks producer (e.g. zobo)",
    "bt_online_store": "Online store (e-commerce)",
    "bt_retail_pharmacy": "Retail (community) pharmacy",
}

PROFILE_QUESTIONS = {
    "is_company": "Is the business registered, or going to be registered, as a company (Ltd) "
                  "rather than a business name?",
    "collects_personal_data": "Will you keep records of customers' personal details, such as names, "
                              "phone numbers or addresses?",
    "has_premises": "Will you operate from a shop, office or production space in the state?",
    "pharmacist_owned": "Is the pharmacy owned by the registered pharmacist?",
}

# Alternatives that a profile answer decides: either CAC option satisfies "CAC registration".
GROUP_CHOICE = {"cac": ("is_company", {True: "cac_company", False: "cac_business_name"})}

DISCLAIMER = ("Requirements, fees and timelines change. These come from official sources read on "
              "23 October 2026; check the official source before acting.")

ORDER_NOT_STATED = ("The sources do not say what must be done before this step. Do not tell the user it can be "
                    "done now or in parallel; say the sources do not state its order and suggest asking the regulator.")


@cache
def _titles() -> tuple[dict, dict]:
    summaries = {path.name: re.sub(r"^#\s*", "", path.read_text(encoding="utf-8").splitlines()[0])
                 for path in config.SUMMARIES.glob("*.md")}
    sources = {item["id"]: f'{item["regulator"]}, "{item["title"]}"'
               for item in json.loads((config.SOURCES_FILE).read_text(encoding="utf-8"))}
    return summaries, sources


def cite(summary: str | None, source: str | None) -> str:
    """'<summary title> (summary); <citation>: <regulator, "title">' for a summary file and a citation."""
    summaries, sources = _titles()
    parts = []
    if summary:
        parts.append(f"{summaries.get(summary, summary)} (summary)")
    if source:
        title = sources.get(source.split()[0])
        parts.append(f"{source}: {title}" if title else source)
    return "; ".join(parts)


# Every query here is a fixed, read-only Cypher query, and the graph changes only when
# build_knowledge/step6_load_graph.py reloads it. So each answer is kept for CACHE_SECONDS and reused: the same
# query with the same parameters returns the very same records, without another round trip to
# AuraDB (each one costs 0.4-0.6 s from Nigeria, and one get_requirements used to make 13).
# After a reload, answers can be up to CACHE_SECONDS old in a running agent; restart it or call
# clear_cache() to see the new graph at once.
CACHE_SECONDS = 600
CACHE_PRUNE_AT = 500   # entries; expired ones are removed once the cache reaches this size
_cache: dict[tuple[str, str], tuple[float, list]] = {}
_cache_lock = threading.Lock()


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _query(cypher: str, **params) -> list:
    key = (cypher, json.dumps(params, sort_keys=True, default=str))
    with _cache_lock:
        hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    driver, database = shared()
    records = driver.execute_query(cypher, params, database_=database).records
    now = time.monotonic()
    with _cache_lock:
        if len(_cache) >= CACHE_PRUNE_AT:   # a long-running agent: drop expired answers so the cache stays small
            for old in [k for k, (stored, _) in _cache.items() if now - stored >= CACHE_SECONDS]:
                del _cache[old]
        _cache[key] = (now, records)
    return records


def _state_id(state: str) -> str | None:
    # "Lagos State" and "oyo state" mean Lagos and Oyo; the graph names states without the word
    name = re.sub(r"\s+state$", "", state.strip(), flags=re.IGNORECASE)
    records = _query("MATCH (s:State) WHERE toLower(s.name) = toLower($state) OR s.id = $state "
                     "RETURN s.id AS id", state=name)
    return records[0]["id"] if records else None


def _covered_states() -> list[str]:
    return [r["name"] for r in _query("MATCH (s:State) RETURN s.name AS name ORDER BY name")]


def _check_inputs(business_types: list[str], state: str) -> tuple[str | None, dict | None]:
    unknown = [b for b in business_types if b not in BUSINESS_TYPES]
    if not business_types or unknown:
        return None, {"error": f"Unknown business type(s): {unknown or 'none given'}",
                      "known_business_types": BUSINESS_TYPES}
    state_id = _state_id(state)
    if state_id is None:
        return None, {"covered": False,
                      "message": f"The knowledge base does not cover {state}. It only covers: "
                                 f"{', '.join(_covered_states())}. Tell the user, and point them to the "
                                 "state government and the federal regulators' official websites."}
    return state_id, None


def _load(business_types: list[str], state_id: str) -> dict:
    requirements = {
        r["q"]["id"]: {**r["q"], "regulators": r["regulators"]}
        for r in _query("""MATCH (q:Requirement)-[:APPLIES_IN]->(:State {id: $state})
                           OPTIONAL MATCH (q)-[:ISSUED_BY]->(g:Regulator)
                           RETURN properties(q) AS q, collect(g.name) AS regulators""", state=state_id)
    }
    requires = [(r["bt"], r["q"], r["props"]) for r in _query(
        """MATCH (b:BusinessType)-[r:REQUIRES]->(q:Requirement) WHERE b.id IN $bts
           RETURN b.id AS bt, q.id AS q, properties(r) AS props ORDER BY b.id""", bts=business_types)]
    depends = defaultdict(list)
    for r in _query("MATCH (a:Requirement)-[r:DEPENDS_ON]->(b:Requirement) "
                    "RETURN a.id AS a, b.id AS b, properties(r) AS props"):
        depends[r["a"]].append({"to": r["b"], **r["props"]})
    return {"requirements": requirements, "requires": requires, "depends": depends}


def _resolve_group(group: str, options: list[str], profile: dict, blocked: set[str],
                   warnings: list[str]) -> tuple[list[str], str | None]:
    """Pick the option(s) of an alternative group the profile allows; return them and any open question."""
    allowed = [o for o in options if o not in blocked] or options
    key, mapping = GROUP_CHOICE.get(group, (None, {}))
    answer = profile.get(key) if key else None
    if answer is None:
        return allowed, key
    chosen = mapping.get(answer)
    if chosen in allowed:
        return [chosen], None
    warnings.append(f"The profile says {key}={answer}, but {chosen} is not allowed for this business "
                    f"(for a pharmacy, a business name is accepted only if the pharmacist owns it), "
                    f"so the plan uses {allowed[0]} instead. Explain this to the user.")
    return allowed[:1], None


def _build_plan(business_types: list[str], state_id: str, profile: dict) -> dict:
    data = _load(business_types, state_id)
    reqs, depends = data["requirements"], data["depends"]
    included, order = {}, []           # requirement id -> step info; discovery order
    questions, warnings = set(), []
    blocked = set()                    # options ruled out by a "no" answer

    def add(req_id: str, only_if: str | None = None, **extra):
        if req_id not in reqs:
            return
        if req_id not in included:
            included[req_id] = {"only_if": only_if, **extra}
            order.append(req_id)
        elif only_if is None:
            included[req_id]["only_if"] = None   # an unconditional path wins
        for key, value in extra.items():
            included[req_id].setdefault(key, value)

    # 1. direct requirements of every business type, with conditions and alternative groups
    groups = defaultdict(list)
    for _, req_id, props in data["requires"]:
        when = props.get("when")
        if when and profile.get(when) is False:
            blocked.add(req_id)
            continue
        if when and profile.get(when) is None:
            questions.add(when)
        only_if = props.get("condition") if when and profile.get(when) is None else None
        extra = {k: props[k] for k in ("note", "note_source") if props.get(k)}
        if props.get("group"):
            groups[props["group"]].append((req_id, only_if, extra))
        else:
            add(req_id, only_if, **extra)
    for group, members in groups.items():
        chosen, question = _resolve_group(group, [m[0] for m in members], profile, blocked, warnings)
        if question:
            questions.add(question)
        for req_id, only_if, extra in members:
            if req_id in chosen:
                add(req_id, only_if, alternative_group=group if len(chosen) > 1 else None, **extra)

    # 2. everything those requirements depend on; prerequisites inherit "only if"
    queue = list(order)
    while queue:
        node = queue.pop(0)
        by_group = defaultdict(list)
        for edge in depends[node]:
            by_group[edge.get("group") or edge["to"]].append(edge["to"])
        for group, options in by_group.items():
            if any(option in included for option in options):
                continue
            chosen, question = (_resolve_group(group, options, profile, blocked, warnings)
                                if len(options) > 1 else (options, None))
            if question:
                questions.add(question)
            for option in chosen:
                add(option, included[node]["only_if"], alternative_group=group if len(chosen) > 1 else None)
                queue.append(option)

    return {"reqs": reqs, "depends": depends, "included": included, "order": order,
            "questions": sorted(questions), "warnings": warnings}


def _all_below(node: str, depends: dict) -> set[str]:
    seen, stack = set(), [node]
    while stack:
        for edge in depends[stack.pop()]:
            if edge["to"] not in seen:
                seen.add(edge["to"])
                stack.append(edge["to"])
    return seen


def _deps_met(node: str, depends: dict, included: dict, done: set[str]) -> tuple[bool, list[list[str]]]:
    """True when every dependency group of `node` has at least one option done; else the open groups."""
    groups = defaultdict(list)
    for edge in depends[node]:
        if edge["to"] in included:
            groups[edge.get("group") or edge["to"]].append(edge["to"])
    waiting = [options for options in groups.values() if not any(o in done for o in options)]
    return not waiting, waiting


def plan_steps(business_types: list[str], state: str = "Lagos", profile: dict | None = None,
               completed: list[str] | None = None) -> dict:
    """Ordered checklist for one or more business types in a state.

    Setup steps come in dependency order (a step that more later steps depend on goes first;
    unconditional before "only if"); renewals come last. Each step's status is done, ready
    (everything before it is done) or blocked (with what it is waiting for).
    """
    state_id, problem = _check_inputs(business_types, state)
    if problem:
        return problem
    profile = {k: v for k, v in (profile or {}).items() if k in PROFILE_QUESTIONS and v is not None}
    plan = _build_plan(business_types, state_id, profile)
    reqs, depends, included, order = plan["reqs"], plan["depends"], plan["included"], plan["order"]
    done_ids = set(completed or []) & set(included)

    dependents = {node: 0 for node in included}
    for node in included:
        if not reqs[node].get("recurring"):
            for below in _all_below(node, depends):
                if below in dependents:
                    dependents[below] += 1

    ordered, placed = [], set()
    for batch in ([n for n in order if not reqs[n].get("recurring")], [n for n in order if reqs[n].get("recurring")]):
        while any(n not in placed for n in batch):
            ready = [n for n in batch if n not in placed and _deps_met(n, depends, included, placed)[0]]
            ready.sort(key=lambda n: (-dependents[n], included[n]["only_if"] is not None))
            node = ready[0]
            group = included[node].get("alternative_group")
            members = [n for n in ready if group and included[n].get("alternative_group") == group] or [node]
            ordered.append(members)
            placed.update(members)

    steps = []
    for number, members in enumerate(ordered, start=1):
        first = members[0]
        info = included[first]
        is_done = any(m in done_ids for m in members)
        met, waiting = _deps_met(first, depends, included, done_ids)
        unstated = reqs[first].get("prerequisites_stated") is False
        status = "done" if is_done else ("blocked" if not met else ("order_not_stated" if unstated else "ready"))
        first_needs = [{"name": reqs[e["to"]]["name"], "reason": e.get("reason"),
                        "cite": cite(reqs[first]["doc"], e.get("source"))}
                       for e in depends[first] if e["to"] in included]
        steps.append({
            "step": number,
            "requirement_ids": members,
            "name": " OR ".join(reqs[m]["name"] for m in members),
            "regulators": sorted({g for m in members for g in reqs[m]["regulators"]}),
            "status": status,
            "waiting_for": [] if is_done or met else sorted(" or ".join(reqs[o]["name"] for o in options)
                                                            for options in waiting),
            "only_if": info["only_if"],
            "note": info.get("note"),
            "note_source": info.get("note_source"),
            "recurring": bool(reqs[first].get("recurring")),
            "must_come_first": first_needs,
            "order_note": ORDER_NOT_STATED if unstated else None,
            "cite": cite(reqs[first]["doc"], reqs[first]["source"]),
        })

    return {
        "covered": True,
        "business_types": [BUSINESS_TYPES[b] for b in business_types],
        "state": next(n for n in _covered_states() if _state_id(n) == state_id),
        "steps": steps,
        "next_steps": [s["name"] for s in steps if s["status"] == "ready"],
        "order_not_stated": [s["name"] for s in steps if s["status"] == "order_not_stated"],
        "status_meaning": {"ready": "everything the sources say must come first is done",
                           "blocked": "waiting for the steps in waiting_for",
                           "order_not_stated": ORDER_NOT_STATED, "done": "already done"},
        "how_to_use": ("This plan gives the steps and their order only. Use vector_search for the fees, documents, "
                       "timelines and rules the user asks about. Cite each step with its cite field."),
        "questions": [{"key": k, "question": PROFILE_QUESTIONS[k]} for k in plan["questions"] if k],
        "warnings": plan["warnings"],
        "completed_not_in_plan": sorted(set(completed or []) - set(included)),
        "disclaimer": DISCLAIMER,
    }


def get_requirements(business_types: list[str], state: str = "Lagos", profile: dict | None = None) -> dict:
    """What the business type(s) need in a state: direct requirements and their prerequisites."""
    state_id, problem = _check_inputs(business_types, state)
    if problem:
        return problem
    profile = {k: v for k, v in (profile or {}).items() if k in PROFILE_QUESTIONS and v is not None}
    plan = _build_plan(business_types, state_id, profile)
    direct = {req_id for _, req_id, _ in _load(business_types, state_id)["requires"]}
    reqs = plan["reqs"]
    # list in dependency order (as plan_steps orders them), so a list is never read in the wrong order
    position = {rid: s["step"] for s in plan_steps(business_types, state, profile)["steps"] for rid in s["requirement_ids"]}
    plan["order"].sort(key=lambda rid: position.get(rid, len(position)))
    items = [{
        "requirement_id": req_id,
        "name": reqs[req_id]["name"],
        "regulators": reqs[req_id]["regulators"],
        "kind": "direct requirement" if req_id in direct else "prerequisite of another requirement",
        "only_if": plan["included"][req_id]["only_if"],
        "note": plan["included"][req_id].get("note"),
        "order_note": ORDER_NOT_STATED if reqs[req_id].get("prerequisites_stated") is False else None,
        "cite": cite(reqs[req_id]["doc"], reqs[req_id]["source"]),
    } for req_id in plan["order"]]
    return {"covered": True, "requirements": items,
            "questions": [{"key": k, "question": PROFILE_QUESTIONS[k]} for k in plan["questions"] if k],
            "disclaimer": DISCLAIMER}


def get_dependencies(requirement_id: str) -> dict:
    """What must be done before a requirement (direct and all), what it unlocks, and its documents."""
    found = _query("""MATCH (q:Requirement {id: $id})
                      OPTIONAL MATCH (q)-[:ISSUED_BY]->(g:Regulator)
                      RETURN properties(q) AS q, collect(g.name) AS regulators""", id=requirement_id)
    if not found:
        return {"error": f"Unknown requirement id '{requirement_id}'",
                "known_ids": [r["id"] for r in _query("MATCH (q:Requirement) RETURN q.id AS id ORDER BY id")]}
    req = found[0]["q"]
    direct = [{"requirement_id": r["id"], "name": r["name"], "reason": r["reason"],
               "alternative_group": r["grp"], "cite": cite(req["doc"], r["source"])}
              for r in _query("""MATCH (:Requirement {id: $id})-[d:DEPENDS_ON]->(p:Requirement)
                                 RETURN p.id AS id, p.name AS name, d.source AS source, d.group AS grp,
                                        d.reason AS reason ORDER BY name""", id=requirement_id)]
    everything = [r["name"] for r in _query("""MATCH (:Requirement {id: $id})-[:DEPENDS_ON*]->(p:Requirement)
                                               RETURN DISTINCT p.name AS name ORDER BY name""", id=requirement_id)]
    unlocks = [{"requirement_id": r["id"], "name": r["name"]}
               for r in _query("""MATCH (n:Requirement)-[:DEPENDS_ON]->(:Requirement {id: $id})
                                  RETURN n.id AS id, n.name AS name ORDER BY name""", id=requirement_id)]
    documents = [{"document": r["name"], "cite": cite(req["doc"], r["source"])}
                 for r in _query("""MATCH (:Requirement {id: $id})-[x:NEEDS_DOCUMENT]->(d:RequiredDocument)
                                    RETURN d.name AS name, x.source AS source ORDER BY name""", id=requirement_id)]
    return {
        "requirement_id": requirement_id,
        "name": req["name"],
        "regulators": found[0]["regulators"],
        "must_be_done_first": direct,
        "all_prerequisites": everything,
        "unlocks": unlocks,
        "documents": documents,
        "order_note": ORDER_NOT_STATED if req.get("prerequisites_stated") is False else None,
        "cite": cite(req["doc"], req["source"]),
        "disclaimer": DISCLAIMER,
    }


def prerequisite_links(requirement_id: str) -> list[dict]:
    """Every DEPENDS_ON link among a requirement and the steps before it, for drawing (not a tool)."""
    records = _query("""MATCH (:Requirement {id: $id})-[:DEPENDS_ON*0..]->(a:Requirement)-[d:DEPENDS_ON]->(b:Requirement)
                        RETURN DISTINCT a.name AS requirement, b.name AS needs_first, d.reason AS reason,
                               d.source AS source, a.doc AS doc""", id=requirement_id)
    return [{"requirement": r["requirement"], "needs_first": r["needs_first"], "reason": r["reason"],
             "cite": cite(r["doc"], r["source"])} for r in records]


def explain_path(requirement_id: str, prerequisite_id: str | None = None) -> dict:
    """The cited DEPENDS_ON chain from a requirement down to a prerequisite.

    Without `prerequisite_id`, returns the longest chain below the requirement. If the
    prerequisite is not upstream of the requirement, says so, and checks the reverse direction.
    """
    found = {r["id"]: r for r in _query("MATCH (q:Requirement) RETURN q.id AS id, q.name AS name, "
                                        "q.prerequisites_stated AS stated")}
    known = {rid: r["name"] for rid, r in found.items()}
    for rid in filter(None, (requirement_id, prerequisite_id)):
        if rid not in known:
            return {"error": f"Unknown requirement id '{rid}'", "known_ids": sorted(known)}
    if prerequisite_id == requirement_id:   # Neo4j's shortest path refuses a path from a node to itself
        return {"found": False, "message": f"Both ids name the same step ({known[requirement_id]}). "
                                           "Ask the user which two steps they mean."}

    if prerequisite_id:
        records = _query("""MATCH (a:Requirement {id: $a}), (b:Requirement {id: $b})
                            MATCH p = shortestPath((a)-[:DEPENDS_ON*]->(b)) RETURN p""",
                         a=requirement_id, b=prerequisite_id)
        if not records:
            reverse = _query("""MATCH (a:Requirement {id: $b}), (b:Requirement {id: $a})
                                MATCH p = shortestPath((a)-[:DEPENDS_ON*]->(b)) RETURN p""",
                             a=requirement_id, b=prerequisite_id)
            message = (f"The sources do not say that {known[requirement_id]} needs {known[prerequisite_id]} first."
                       + (f" It is the other way round: {known[prerequisite_id]} needs {known[requirement_id]} first."
                          if reverse else ""))
            return {"found": False, "message": message}
    else:
        records = _query("""MATCH p = (:Requirement {id: $a})-[:DEPENDS_ON*]->(root:Requirement)
                            WHERE NOT (root)-[:DEPENDS_ON]->() RETURN p ORDER BY length(p) DESC LIMIT 1""",
                         a=requirement_id)
        if not records:
            message = (f"The sources say {known[requirement_id]} is a starting point: nothing comes before it."
                       if found[requirement_id]["stated"] else f"{known[requirement_id]}: {ORDER_NOT_STATED}")
            return {"found": False, "message": message}

    links = [{"requirement": rel.start_node["name"], "needs_first": rel.end_node["name"], "reason": rel["reason"],
              "source": rel["source"], "cite": cite(rel.start_node["doc"], rel["source"])}
             for rel in records[0]["p"].relationships]
    return {
        "found": True,
        "chain": links,
        "explanation": " ".join(f"{link['requirement']} needs {link['needs_first']} first: {link['reason']} "
                                f"({link['cite']})" for link in links),
    }
