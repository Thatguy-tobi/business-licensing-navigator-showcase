"""The prompt-versus-hook experiment's grader and prompt builder: free, no model calls."""

import itertools

import pytest

from experiments import pidgin_prompt_experiment as exp
from src.agent.agent import SYSTEM_PROMPT

PIDGIN_REPLY = """Oya, for your zobo business for Lagos, na these steps you go follow:

1. CAC business name registration (CAC, Registration steps)
2. National Tax ID

You go need your CAC number before you fit get the Tax ID. Abeg confirm the fees with NAFDAC before you pay."""

DRIFTED_REPLY = """Pharmacy for Lagos don need plenty steps. Before I give you the full checklist, I need three answers:

1. Will the pharmacy be owned by a registered pharmacist?

From the official sources so far, the main steps for a retail pharmacy in Lagos are listed below.
Depending on your answers, you may also need CAC registration or a Lagos taxpayer ID.
Please check fees and requirements on the official sites before you pay or apply."""

ENGLISH_REPLY = """For a zobo business in Lagos, here are the steps in order:

1. CAC business name registration (CAC, Registration steps)
2. National Tax ID, retrieved with your CAC number

Please confirm the fees with NAFDAC before you go further."""


def test_a_pidgin_reply_passes_and_an_english_one_passes_as_english():
    assert exp.reply_grade("pidgin", PIDGIN_REPLY)[0] == "pass"
    assert exp.reply_grade("english", ENGLISH_REPLY) == ("pass", 0.0)


def test_a_reply_that_drifts_into_english_fails():
    """It opens in Pidgin, then the prose turns English: the failure the hook was built for."""
    grade, share = exp.reply_grade("pidgin", DRIFTED_REPLY)
    assert grade == "fail" and share < exp.FAIL_BELOW


def test_english_replies_with_pidgin_lines_fail_and_empty_replies_fail():
    assert exp.reply_grade("english", PIDGIN_REPLY)[0] == "fail"
    assert exp.reply_grade("pidgin", "")[0] == "fail"


def test_english_phrases_that_look_like_pidgin_are_not_counted():
    for line in ["Please confirm the ownership rules with PCN before you go further.",
                 "I'd like to confirm before we go further with your plan.",
                 "The sources do not give the fee, or how long you go or wait for it."]:
        assert not exp.is_pidgin_line(line), line


def test_the_conversation_switches_language_eight_times():
    languages = [expected for expected, _ in exp.CONVERSATION]
    assert len(languages) == 10 and sum(a != b for a, b in itertools.pairwise(languages)) == 8


def test_every_variant_changes_only_the_language_rule():
    old = exp.old_prompt()
    without_rule = old.replace(exp.ORIGINAL_RULE, "")
    for arm in exp.PROMPTS:
        prompt = exp.system_prompt(arm)
        assert prompt != old or arm == "rule_at_end", arm
        # every other rule of the agent is still there, word for word
        for paragraph in without_rule.split("\n\n"):
            assert paragraph.strip() in prompt, (arm, paragraph[:40])
    assert exp.system_prompt("rule_at_end").rstrip().endswith("reply in plain English.")
    assert exp.system_prompt("baseline") == exp.system_prompt("control") == old     # as the experiment ran them


def test_the_navigators_prompt_is_now_the_best_prompt_from_the_experiment():
    assert SYSTEM_PROMPT == exp.system_prompt("never_english_for_pidgin") == exp.system_prompt("hook_with_new_prompt")
    assert exp.NEW_SENTENCE.strip() in SYSTEM_PROMPT and exp.NEW_SENTENCE not in exp.old_prompt()


@pytest.mark.parametrize("arm, has_hook", [("control", True), ("hook_with_new_prompt", True), ("hook_english_every_turn", True),
                                           ("baseline", False), ("self_check", False)])
def test_only_the_control_arm_has_the_pidgin_hook(arm, has_hook):
    prompt, hooks = exp.setup(arm)
    assert ("PidginReply" in {type(h).__name__ for h in hooks}) == has_hook
    assert {"FriendlyToolErrors", "RetryWhenUnavailable"} <= {type(h).__name__ for h in hooks}
    assert ("Today's date:" in prompt) != has_hook          # without the hook, the date is added by hand


def test_todays_hook_adds_the_english_note_once_and_the_tried_option_every_time():
    today = next(h for h in exp.setup("hook_with_new_prompt")[1] if type(h).__name__ == "PidginReply")
    tried = next(h for h in exp.setup("hook_english_every_turn")[1] if type(h).__name__ == "PidginReply")
    assert today.english_every_turn is False and tried.english_every_turn is True


def test_the_switch_back_conversation_stays_in_english_after_each_pidgin_stretch():
    languages = [expected for expected, _ in exp.SWITCH_BACK]
    assert languages[3:6] == ["english"] * 3 and languages[7:] == ["english"] * 3
