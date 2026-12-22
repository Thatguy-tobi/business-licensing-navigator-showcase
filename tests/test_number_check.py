"""The answer check for amounts (plan step 5b, guard 2). Free: no model, no network."""

import asyncio
import json
from types import SimpleNamespace

from src.agent import agent as agent_module
from src.logic.numbers import NOT_CONFIRMED, AmountCheck, AmountGate, amounts_in, value

NDPC = json.dumps({"text": "Ordinary-High Level: over 200 and under 1,000 data subjects, fee N10,000. "
                           "Extra-High Level: N100,000."})
S12 = json.dumps({"text": "| 1 | COMMERCIAL BANKS | 100,000.00 | 50,000.00 |"})


def test_values_ignore_commas_and_zero_decimals_but_not_digits():
    assert value("10,000.00") == value("10000") == value("10,000") == "10000"
    assert value("100,000") != value("10,000")
    assert value("1.5", "million") == "1500000" and value("0.5") == "0.5"


def test_amounts_are_found_in_every_way_they_are_written():
    text = "₦10,000, N1,500, NGN 250,000, 5,000 naira, ₦1 million and **₦100,000.00**."
    assert amounts_in(text) == ["10000", "1500", "250000", "5000", "1000000", "100000"]
    assert amounts_in("Step 3 of 7 (S12 p.7, 2023); 30 square metres; 2 weeks") == []


def test_a_reply_whose_amounts_are_in_the_tool_results_is_unchanged():
    reply = "For about 500 customers the fee is **₦10,000** (S8 p.3). Above 1,000 it is ₦100,000."
    check = AmountCheck.from_sources([NDPC], "about 500 customers")
    assert check.reply(reply) == reply and check.failed == []


def test_a_misread_digit_is_caught_both_ways():
    check = AmountCheck.from_sources([json.dumps({"text": "fee N100,000"})])
    out = check.reply("The fee is ₦10,000 (S8 p.3). Confirm with NDPC.")
    assert out == f"{NOT_CONFIRMED[False]} Confirm with NDPC." and check.failed == ["10000"]
    check = AmountCheck.from_sources([json.dumps({"text": "fee N10,000"})])
    assert NOT_CONFIRMED[False] in check.reply("The fee is ₦100,000.") and check.failed == ["100000"]


def test_table_cells_with_decimals_confirm_a_plain_amount():
    check = AmountCheck.from_sources([S12])
    assert check.reply("Commercial banks pay ₦100,000 to register in Zone A.").startswith("Commercial banks")


def test_the_users_own_numbers_and_list_numbering_are_allowed():
    check = AmountCheck.from_sources([NDPC], "My budget is N40,000. Is that enough?")
    reply = "1. Your budget of ₦40,000 covers the ₦10,000 fee.\n2. Keep the receipt."
    assert check.reply(reply) == reply


def test_only_the_failing_sentence_is_replaced_and_its_list_mark_kept():
    check = AmountCheck.from_sources([NDPC])
    reply = "Fees:\n- Ordinary-High Level: ₦10,000 (S8 p.3).\n- Ultra-High Level: ₦250,000 (S8 p.4).\nConfirm first."
    out = check.reply(reply)
    assert out == f"Fees:\n- Ordinary-High Level: ₦10,000 (S8 p.3).\n- {NOT_CONFIRMED[False]}\nConfirm first."


def test_pidgin_replies_get_the_pidgin_line():
    check = AmountCheck.from_sources([NDPC], pidgin=True)
    assert check.reply("Na ₦7,000 you go pay.") == NOT_CONFIRMED[True]


def test_the_gate_never_lets_an_unchecked_amount_out_before_its_check():
    check = AmountCheck.from_sources([NDPC])
    gate, shown = AmountGate(lambda: check), []
    for piece in ["The fee is ", "₦1", "0,000", " (S8 p.3). ", "Bigger stores pay ₦", "999", ",000. Done."]:
        shown.append(gate.feed(piece))
        assert "999" not in "".join(shown)           # a held sentence is never partly shown
    shown.append(gate.flush())
    text = "".join(shown)
    assert text == f"The fee is ₦10,000 (S8 p.3). {NOT_CONFIRMED[False]} Done."
    assert shown[0] == shown[1] == shown[2] == ""     # nothing of the first sentence before its end


class FakeStrands:
    """Streams a reply in pieces after one tool result, like Strands does."""

    def __init__(self, pieces, payload):
        self.pieces, self.payload, self.state = pieces, payload, SimpleNamespace(get=lambda key: None)

    async def stream_async(self, prompt, **_):
        self.log.results.append(("vector_search", self.payload))
        yield {"current_tool_use": {"toolUseId": "t1", "name": "vector_search"}}
        for piece in self.pieces:
            yield {"data": piece}
        yield {"result": "done"}


def test_the_agent_stream_holds_back_and_replaces_an_unconfirmed_amount(monkeypatch):
    log = SimpleNamespace(results=[], calls=[])
    fake = FakeStrands(["The fee is ₦10,000. ", "Renewal is ₦5,000. ", "Confirm with NDPC."],
                       {"text": "fee N10,000"})
    fake.log = log
    agent = agent_module.Agent.__new__(agent_module.Agent)
    agent.strands, agent._tool_log, agent.user_id = fake, log, "u1"
    monkeypatch.setattr(agent_module.Agent, "_prompt", lambda self, message: message)
    monkeypatch.setattr(agent_module.Agent, "_finish", lambda self, result: {"reply": "", "tools": []})

    async def run():
        return [e async for e in agent.stream("How much is NDPC registration?")]

    events = asyncio.run(run())
    text = "".join(e["text"] for e in events if e["type"] == "text")
    assert "5,000" not in text and text == f"The fee is ₦10,000. {NOT_CONFIRMED[False]} Confirm with NDPC."


def test_a_finished_reply_is_checked_and_the_failure_logged(monkeypatch, tmp_path):
    monkeypatch.setenv("NAVIGATOR_TOOL_LOG", str(tmp_path / "tools.jsonl"))
    log = SimpleNamespace(results=[("vector_search", {"text": "fee N10,000"})], calls=[])
    agent = agent_module.Agent.__new__(agent_module.Agent)
    agent.strands = SimpleNamespace(state=SimpleNamespace(get=lambda key: None))
    agent._tool_log, agent._user_message = log, "How much?"
    assert agent._checked("The fee is ₦12,000.") == NOT_CONFIRMED[False]
    assert log.calls == [{"tool": "amount_check", "inputs": {"not_confirmed": ["12000"]}, "status": "held_back"}]
    assert "amount_check" in (tmp_path / "tools.jsonl").read_text(encoding="utf-8")


def test_amounts_from_an_earlier_turns_tool_results_are_confirmed(monkeypatch, tmp_path):
    monkeypatch.setenv("NAVIGATOR_TOOL_LOG", str(tmp_path / "tools.jsonl"))
    history = [{"role": "user", "content": [{"toolResult": {"toolUseId": "t0", "status": "success",
                                                            "content": [{"text": '{"amount": "250,000.00"}'}]}}]}]
    agent = agent_module.Agent.__new__(agent_module.Agent)
    agent.strands = SimpleNamespace(state=SimpleNamespace(get=lambda key: None), messages=history)
    agent._tool_log, agent._user_message = SimpleNamespace(results=[], calls=[]), "And the renewal?"
    assert agent._checked("Renewal is ₦250,000.") == "Renewal is ₦250,000."
    assert agent._tool_log.calls == []


def test_shorthand_thousands_are_read_as_their_full_value():
    assert amounts_in("Na ₦10k for registration, N250k to renew.") == ["10000", "250000"]
    check = AmountCheck.from_sources([NDPC])
    assert check.reply("The fee is ₦10k.") == "The fee is ₦10k."
