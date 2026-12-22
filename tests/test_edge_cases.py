"""Unusual inputs found in the pre-demo robustness check (26 October 2026).

Each test is a case that used to fail or mislead. Graph tests use the live Neo4j graph; agent tests
use the scripted model (no Claude call).

Run:  python -m pytest tests/test_edge_cases.py -v
"""

import pytest
from fakes.scripted_model import ScriptedModel

from src.agent.agent import EMPTY_REPLY, Agent, check_id
from src.logic import graph
from src.logic import search as vector_search

ZOBO = ["bt_packaged_drinks"]


@pytest.mark.parametrize("state", ["Lagos State", "lagos state", " Oyo State ", "OYO"])
def test_a_state_named_with_the_word_state_is_covered(state):
    assert graph.plan_steps(ZOBO, state, {})["covered"] is True


def test_an_uncovered_state_is_still_uncovered():
    assert graph.plan_steps(ZOBO, "Kano State", {})["covered"] is False


def test_explaining_a_step_against_itself_asks_which_steps():
    result = graph.explain_path("national_tax_id", "national_tax_id")
    assert result["found"] is False and "same step" in result["message"]


def test_an_empty_search_query_explains_instead_of_failing():
    assert "empty" in vector_search.vector_search("   ")["error"]


@pytest.mark.parametrize("bad", ["", "   ", "demo/amaka", "C:\\x", "amaka:1", 'a"b', "a" * 65])
def test_unusable_user_ids_are_refused_clearly(bad):
    with pytest.raises(ValueError, match="1 to 64 characters"):
        check_id(bad)


@pytest.mark.parametrize("good", ["demo-amaka", "demo amaka", "ọlá", "user_1.test", "a" * 64])
def test_ordinary_user_ids_are_accepted(good):
    assert check_id(good) == good


def test_the_agent_refuses_a_bad_id_before_touching_the_disk(isolated_storage):
    with pytest.raises(ValueError):
        Agent("demo/amaka", model=ScriptedModel("Hi."))
    with pytest.raises(ValueError):
        Agent("demo-a", model=ScriptedModel("Hi."), session_id="../escape")
    assert not (isolated_storage / "sessions").exists() or not any((isolated_storage / "sessions").iterdir())


def test_a_blank_message_gets_a_prompt_without_calling_the_model():
    model = ScriptedModel()                      # an empty script: any model call would fail
    agent = Agent("demo-a", model=model)
    assert agent.send("   ")["reply"] == EMPTY_REPLY[False]
    assert model.requests == []


def test_a_blank_message_keeps_a_pending_confirmation():
    save = {"business_types": ZOBO, "state": "Lagos", "profile": {"is_company": False}}
    model = ScriptedModel([("save_checklist", save)])
    agent = Agent("demo-a", model=model)
    assert agent.send("Abeg save my zobo list")["question"]
    assert agent.send("")["reply"] == EMPTY_REPLY[True]          # still in Pidgin, nothing answered
    model.add("I don save am.")
    assert agent.send("Yes")["reply"] == "I don save am."
