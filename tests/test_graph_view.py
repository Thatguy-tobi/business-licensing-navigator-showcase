"""The graph view: the part of the graph behind an answer, built from tool results (no model or database).

Run:  python -m pytest tests/test_graph_view.py -v
"""

from fakes.scripted_model import ScriptedModel

from src.agent.agent import Agent
from src.logic import graph, graph_view

CHAIN = {"found": True, "chain": [
    {"requirement": "NAFDAC product registration", "needs_first": "NAFDAC facility inspection",
     "reason": "samples are tested after a satisfactory inspection", "cite": "NAFDAC summary; S5"},
    {"requirement": "NAFDAC facility inspection", "needs_first": "National Tax ID",
     "reason": "the portal asks for the Tax ID first", "cite": "NAFDAC summary; S4"},
]}

PLAN = {"covered": True, "business_types": ["Packaged food and drinks producer"], "state": "Lagos", "steps": [
    {"step": 1, "name": "CAC business name registration", "status": "done", "must_come_first": []},
    {"step": 2, "name": "National Tax ID", "status": "ready",
     "must_come_first": [{"name": "CAC business name registration", "reason": "needs the CAC number", "cite": "Tax ID summary"}]},
    {"step": 3, "name": "Lagos business premises registration", "status": "order_not_stated", "must_come_first": []},
    {"step": 4, "name": "Premises renewal", "status": "blocked", "recurring": True,
     "must_come_first": [{"name": "Lagos business premises registration", "reason": "renews it", "cite": "S9"}]},
]}

DEPENDENCIES = {"requirement_id": "national_tax_id", "name": "National Tax ID",
                "must_be_done_first": [{"name": "CAC business name registration", "reason": "needs the CAC number",
                                        "cite": "Tax ID summary"}],
                "unlocks": [{"requirement_id": "req_nafdac_inspection", "name": "NAFDAC facility inspection"}]}


def labels(view, ids):
    by_id = {n["id"]: n["label"] for n in view["nodes"]}
    return [by_id[i] for i in ids]


def test_a_chain_reads_from_the_first_step_to_the_asked_step():
    view = graph_view.build([("explain_path", CHAIN)])
    assert view["kind"] == "path"
    assert [n["label"] for n in view["nodes"]] == ["National Tax ID", "NAFDAC facility inspection",
                                                   "NAFDAC product registration"]
    # arrows go from what must come first to what needs it, each with its reason and source
    assert [labels(view, (e["from"], e["to"])) for e in view["edges"]] == [
        ["National Tax ID", "NAFDAC facility inspection"], ["NAFDAC facility inspection", "NAFDAC product registration"]]
    assert all(e["reason"] and e["cite"] for e in view["edges"])
    assert "National Tax ID -> NAFDAC facility inspection -> NAFDAC product registration" in view["text"]


def test_a_plan_keeps_every_step_its_status_and_its_order_links():
    view = graph_view.build([("plan_steps", PLAN)])
    assert [(n["step"], n["status"]) for n in view["nodes"]] == [(1, "done"), (2, "ready"), (3, "order_not_stated"),
                                                                 (4, "blocked")]
    assert [labels(view, (e["from"], e["to"])) for e in view["edges"]] == [
        ["CAC business name registration", "National Tax ID"],
        ["Lagos business premises registration", "Premises renewal"]]
    assert "class s1 done" in view["mermaid"] and "s1 --> s2" in view["mermaid"]
    assert 's1["Step 1: CAC' in view["mermaid"]   # "1. CAC" would render as an unsupported Markdown list


def test_dependencies_show_only_what_comes_before(monkeypatch):
    # "unlocks" spans every state and business type, so it stays out of the picture
    monkeypatch.setattr(graph, "prerequisite_links", lambda rid: [])
    view = graph_view.build([("get_dependencies", DEPENDENCIES)])
    roles = {n["label"]: n["role"] for n in view["nodes"]}
    assert roles == {"CAC business name registration": "before", "National Tax ID": "focus"}
    assert graph_view.build([("get_dependencies", {**DEPENDENCIES, "must_be_done_first": []})]) is None


def test_dependencies_draw_the_order_among_the_earlier_steps(monkeypatch):
    links = [{"requirement": "Inspection", "needs_first": "National Tax ID", "reason": "portal asks", "cite": "S4"},
             {"requirement": "Inspection", "needs_first": "CAC", "reason": "evidence", "cite": "S4"},
             {"requirement": "National Tax ID", "needs_first": "CAC", "reason": "CAC number", "cite": "S10"}]
    monkeypatch.setattr(graph, "prerequisite_links", lambda rid: links)
    result = {"requirement_id": "inspection", "name": "Inspection",
              "must_be_done_first": [{"name": "National Tax ID"}, {"name": "CAC"}]}
    view = graph_view.build([("get_dependencies", result)])
    drawn = [labels(view, (e["from"], e["to"])) for e in view["edges"] if not e["implied"]]
    assert drawn == [["National Tax ID", "Inspection"], ["CAC", "National Tax ID"]]   # CAC -> Tax ID -> Inspection


def test_dependencies_fall_back_to_the_direct_links_when_the_extra_query_fails(monkeypatch):
    def down(rid):
        raise ConnectionError("Neo4j unreachable")
    monkeypatch.setattr(graph, "prerequisite_links", down)
    view = graph_view.build([("get_dependencies", DEPENDENCIES)])
    assert [labels(view, (e["from"], e["to"])) for e in view["edges"]] == [["CAC business name registration", "National Tax ID"]]


def test_either_or_steps_give_one_arrow_and_implied_links_are_not_drawn():
    plan = {"covered": True, "business_types": ["Zobo"], "state": "Oyo", "steps": [
        {"step": 1, "name": "CAC business name OR CAC company", "status": "ready", "must_come_first": []},
        {"step": 2, "name": "National Tax ID", "status": "blocked", "must_come_first": [
            {"name": "CAC business name", "reason": "r1", "cite": "c"}, {"name": "CAC company", "reason": "r1", "cite": "c"}]},
        {"step": 3, "name": "Inspection", "status": "blocked", "must_come_first": [
            {"name": "CAC company", "reason": "r2", "cite": "c"}, {"name": "National Tax ID", "reason": "r3", "cite": "c"}]},
    ]}
    view = graph_view.build([("plan_steps", plan)])
    assert [(e["from"], e["to"], e["implied"]) for e in view["edges"]] == [
        ("s1", "s2", False), ("s1", "s3", True), ("s2", "s3", False)]
    assert "s1 --> s3" not in view["mermaid"] and "s1 --> s2" in view["mermaid"]
    assert "Inspection needs CAC business name OR CAC company: r2" in view["text"]   # its reason is kept


def test_the_most_specific_view_wins_and_misses_give_nothing():
    assert graph_view.build([("plan_steps", PLAN), ("explain_path", CHAIN)])["kind"] == "path"
    assert graph_view.build([("explain_path", {"found": False, "message": "not linked"}), ("plan_steps", PLAN)])["kind"] == "plan"
    assert graph_view.build([("vector_search", [{"text": "fees"}])]) is None
    assert graph_view.build([("plan_steps", {"covered": False})]) is None


def test_quotes_in_names_do_not_break_the_diagram():
    plan = {**PLAN, "steps": [{"step": 1, "name": 'Register "trading" name', "status": "ready", "must_come_first": []}]}
    assert '#quot;trading#quot;' in graph_view.build([("plan_steps", plan)])["mermaid"]


def test_the_agent_returns_the_view_with_its_reply(monkeypatch):
    monkeypatch.setattr(graph, "explain_path", lambda *a, **k: CHAIN)
    model = ScriptedModel([("explain_path", {"requirement_id": "req_nafdac_product"})], "Because of the inspection.")
    result = Agent("demo-a", model=model).send("Why do I need the inspection first?")
    assert result["graph"]["kind"] == "path" and result["reply"] == "Because of the inspection."
    model.add("Hello.")
    assert Agent("demo-b", model=model).send("Hi")["graph"] is None
