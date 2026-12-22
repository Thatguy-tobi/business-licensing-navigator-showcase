"""The business logic behind the tools (Step 7), called directly. These run against the live Neo4j
graph and Bedrock embeddings, with a throwaway SQLite database per test (see conftest.py).
How the agent calls them, and the confirmation rules, are tested in test_agent_rules.py.

Run:  python -m pytest tests -v
"""

from datetime import date, timedelta

from src.logic.checklists import (
    get_checklist,
    handoff_to_human,
    save_checklist,
    set_reminder,
    update_progress,
)
from src.logic.graph import explain_path, get_dependencies, get_requirements, plan_steps
from src.logic.search import vector_search

ZOBO = ["bt_packaged_drinks"]
USER = "demo-amaka"


def step_names(plan):
    return [s["name"] for s in plan["steps"]]


# 1. Demo scenario 1: ordered checklist for zobo in Lagos, with clarifying questions
def test_zobo_plan_is_ordered_and_asks_questions():
    plan = plan_steps(ZOBO, "Lagos")
    names = step_names(plan)
    cac = next(i for i, n in enumerate(names) if n.startswith("CAC"))
    assert cac < names.index("National Tax ID (retrieved from CAC records)")         < names.index("NAFDAC production facility inspection")         < names.index("NAFDAC product registration (NAFDAC number)")
    assert {q["key"] for q in plan["questions"]} == {"is_company", "collects_personal_data"}
    assert plan["steps"][-1]["recurring"]


# 2. The zobo beverage caveat travels with the NAFDAC step
def test_zobo_beverage_caveat_is_attached():
    plan = plan_steps(ZOBO, "Lagos")
    inspection = next(s for s in plan["steps"] if s["requirement_ids"] == ["nafdac_facility_inspection"])
    assert "beverages" in inspection["note"].lower() and inspection["note_source"] == "S4 p.2, 1.5"


# 3. Without confirmed=True a change is only previewed, and nothing is saved
def test_unconfirmed_change_is_only_a_preview():
    preview = save_checklist(USER, ZOBO, "Lagos", {"is_company": False})
    assert preview["status"] == "needs_confirmation" and preview["preview"]["steps"]
    assert get_checklist(USER)["status"] == "not_found"


# 4. Demo scenario 3: "I have finished my business registration. What is next?"
def test_progress_replans_and_reports_newly_ready():
    save_checklist(USER, ZOBO, "Lagos", {"is_company": False, "collects_personal_data": False}, confirmed=True)
    assert update_progress(USER, "cac_business_name")["status"] == "needs_confirmation"
    result = update_progress(USER, "cac_business_name", confirmed=True)
    assert result["status"] == "updated"
    assert result["newly_ready"] == ["National Tax ID (retrieved from CAC records)"]
    assert result["checklist"]["steps"][0]["status"] == "done"


# 5. Demo scenario 4: "Why do I need X before Y?" with a cited path
def test_explain_path_is_cited():
    answer = explain_path("nafdac_facility_inspection", "national_tax_id")
    assert answer["found"] and answer["chain"][0]["source"] == "S4 p.2"
    assert "validate your Tax ID" in answer["chain"][0]["reason"]                     # the reason, not just a code
    assert answer["chain"][0]["cite"].startswith("NAFDAC registration for packaged food and drinks (summary); S4 p.2")


# 5b. A step whose summary does not say what comes first is not called "ready"
def test_unstated_order_is_not_ready():
    plan = plan_steps(ZOBO, "Lagos", {"is_company": False, "collects_personal_data": False})
    premises = next(s for s in plan["steps"] if s["requirement_ids"] == ["lirs_business_premises"])
    assert premises["status"] == "order_not_stated" and premises["order_note"]
    assert premises["name"] not in plan["next_steps"] and premises["name"] in plan["order_not_stated"]
    assert "do not say" in explain_path("ndpc_registration")["message"]
    assert "starting point" in explain_path("cac_company")["message"]


# 6. A backwards "why" question is corrected, not invented
def test_explain_path_reversed_question():
    answer = explain_path("national_tax_id", "nafdac_facility_inspection")
    assert not answer["found"] and "other way round" in answer["message"]


# 7. Demo scenario 5: adding online selling with customer data adds NDPC and keeps progress
def test_adding_online_store_adds_ndpc_and_keeps_progress():
    profile = {"is_company": False, "collects_personal_data": False}
    save_checklist(USER, ZOBO, "Lagos", profile, confirmed=True)
    update_progress(USER, "cac_business_name", confirmed=True)
    updated = save_checklist(USER, ZOBO + ["bt_online_store"], "Lagos",
                             {**profile, "collects_personal_data": True}, confirmed=True)
    assert any(n.startswith("NDPC") for n in step_names(updated["checklist"]))
    assert updated["checklist"]["steps"][0]["status"] == "done"


# 8. A state outside the knowledge base is reported, not guessed
def test_uncovered_state():
    plan = plan_steps(ZOBO, "Kano")
    assert plan["covered"] is False and "Lagos" in plan["message"] and "Oyo" in plan["message"]


# 8b. Demo scenario 1 as the brief writes it (zobo in Ibadan, Oyo State): Oyo's state steps, no Lagos ones
def test_oyo_plan_uses_the_oyo_state_layer():
    names = step_names(plan_steps(ZOBO, "Oyo", {"is_company": False, "collects_personal_data": False}))
    assert "Oyo business premises registration" in names and "Oyo tax clearance certificate (last 3 years)" in names
    assert not any("Lagos" in name for name in names)
    assert names.index("Oyo tax clearance certificate (last 3 years)") < names.index("Oyo business premises registration")
    assert names.index("CAC business name registration") < names.index("Oyo business premises registration")
    assert not any("Oyo" in name for name in step_names(plan_steps(ZOBO, "Lagos", {"is_company": False})))


# 9. A pharmacy not owned by the pharmacist must be a company, and the tool says why
def test_pharmacy_profile_conflict_warns():
    plan = plan_steps(["bt_retail_pharmacy"], "Lagos", {"is_company": False, "pharmacist_owned": False})
    assert "CAC company registration" in step_names(plan) and plan["warnings"]


# 10. Reminders validate dates and steps, and need confirmation
def test_reminder_rules():
    save_checklist(USER, ZOBO, "Lagos", {"is_company": False}, confirmed=True)
    future = (date.today() + timedelta(days=14)).isoformat()
    past = (date.today() - timedelta(days=1)).isoformat()
    assert set_reminder(USER, "national_tax_id", past, confirmed=True)["status"] == "invalid_date"
    assert set_reminder(USER, "pcn_premises_licence", future, confirmed=True)["status"] == "not_in_checklist"
    assert set_reminder(USER, "national_tax_id", future)["status"] == "needs_confirmation"
    assert set_reminder(USER, "national_tax_id", future, confirmed=True)["status"] == "reminder_set"


# 11. Demo scenario 7 (angry user): handoff needs a usable summary
def test_handoff():
    assert handoff_to_human(USER, "user_upset", "help")["status"] == "summary_too_short"
    ticket = handoff_to_human(USER, "user_upset",
                              "Zobo producer in Lagos, frustrated about NAFDAC timelines; already given the "
                              "checklist and the 90 working day estimate; wants to speak to a person.")
    assert ticket["status"] == "handed_off" and ticket["ticket_id"] == 1


# 12. Demo scenario 2 / RAG: a fee question returns a cited chunk with its official source
def test_vector_search_returns_cited_source():
    hits = vector_search("What is the NDPC registration fee for a small online store?", 3)
    assert hits[0]["doc"] == "05_ndpc_data_protection_registration.md" and hits[0]["cited"]
    assert hits[0]["source_urls"][0].startswith("https://ndpc.gov.ng/")


# 13. An unknown requirement is reported, not invented
def test_unknown_requirement_is_an_error():
    assert get_dependencies("pcn_location_approval")["must_be_done_first"]
    assert "error" in get_dependencies("no_such_step")


# 14. get_requirements lists in dependency order, so a list is never read the wrong way round
def test_get_requirements_is_in_dependency_order():
    ids = [i["requirement_id"] for i in get_requirements(["bt_retail_pharmacy"], "Lagos")["requirements"]]
    assert ids.index("pharmacist_provisional_registration") < ids.index("pharmacist_internship")         < ids.index("pharmacist_full_registration") < ids.index("pcn_premises_licence")
