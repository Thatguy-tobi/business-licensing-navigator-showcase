"""Shared test setup: every test gets its own database, logs and session folder."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setenv("NAVIGATOR_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("NAVIGATOR_TOOL_LOG", str(tmp_path / "tool_calls.jsonl"))
    monkeypatch.setenv("NAVIGATOR_CONVERSATION_LOG", str(tmp_path / "conversations.jsonl"))
    monkeypatch.setenv("NAVIGATOR_SESSIONS", str(tmp_path / "sessions"))
    monkeypatch.setenv("NAVIGATOR_USAGE_LOG", str(tmp_path / "usage.jsonl"))
    return tmp_path


# --- What this public copy leaves out --------------------------------------------------------
# Some tests read a live Neo4j database, the full graph, or official documents that are not
# published here (see the README). They are skipped with the reason, never silently passed.

NEEDS_DATABASE = {
    "test_change_waits_for_the_user_then_applies_after_yes", "test_model_cannot_approve_for_the_user",
    "test_no_changes_nothing_and_the_model_reads_the_reply", "test_yes_to_one_change_does_not_approve_another",
    "test_user_id_comes_from_the_session_not_the_model", "test_pending_confirmation_survives_a_restart",
    "test_tool_calls_and_conversations_are_logged", "test_the_reminder_follows_tool_results_in_pidgin_only",
    "test_a_yes_to_a_pidgin_question_adds_no_note_but_keeps_pidgin",
    "test_confirmation_question_follows_the_users_language",
    "test_a_state_named_with_the_word_state_is_covered", "test_an_uncovered_state_is_still_uncovered",
    "test_explaining_a_step_against_itself_asks_which_steps", "test_a_blank_message_keeps_a_pending_confirmation",
    "test_a_read_query_answers_from_the_live_graph",
    "test_a_syntax_error_comes_back_as_a_message_the_model_can_fix",
    "test_neo4j_reports_a_write_and_the_tool_refuses_it_even_past_the_text_check",
    "test_neo4j_refuses_a_write_in_a_read_only_transaction", "test_fees_reached_without_their_label_are_hidden",
    "test_at_most_fifty_rows_come_back", "test_saving_needs_a_yes_from_the_page_then_shows_on_the_path_page",
    "test_zobo_plan_is_ordered_and_asks_questions", "test_zobo_beverage_caveat_is_attached",
    "test_unconfirmed_change_is_only_a_preview", "test_progress_replans_and_reports_newly_ready",
    "test_explain_path_is_cited", "test_unstated_order_is_not_ready", "test_explain_path_reversed_question",
    "test_uncovered_state", "test_oyo_plan_uses_the_oyo_state_layer", "test_reminder_rules",
    "test_vector_search_returns_cited_source", "test_unknown_requirement_is_an_error",
}
NEEDS_FULL_GRAPH = {   # the online store or the pharmacy, and the database
    "test_tools_stream_as_tool_calls", "test_a_change_still_waits_for_yes_when_streaming",
    "test_adding_online_store_adds_ndpc_and_keeps_progress", "test_pharmacy_profile_conflict_warns",
    "test_get_requirements_is_in_dependency_order",
}
NEEDS_DOCUMENT = {   # official documents: build_knowledge/step1_fetch_sources.py downloads them
    "test_s12_gives_six_rows_per_business_with_the_amounts_as_printed": "S12",
    "test_group_rows_name_their_sub_rows": "S12",
    "test_ocr_uses_its_cache_and_never_reads_a_page_twice": "S13",
}
NEEDS_FULL_FEES = {"test_the_saved_table_has_only_the_two_known_source_oddities_flagged"}


def pytest_collection_modifyitems(items):
    from dotenv import load_dotenv

    from src import config
    load_dotenv(config.ENV_FILE)
    database = bool(os.environ.get("NEO4J_URI"))
    graph = (config.GRAPH_DIR / "graph.json").read_text(encoding="utf-8")
    full_graph = "bt_online_store" in graph
    for item in items:
        name = item.originalname
        reason = None
        if name in NEEDS_FULL_GRAPH and not (database and full_graph):
            reason = "needs Neo4j and the full graph, which is not published"
        elif name in NEEDS_DATABASE and not database:
            reason = "needs a Neo4j database (NEO4J_URI in .env)"
        elif name in NEEDS_FULL_FEES and not full_graph:
            reason = "checks the full fees table, which is not published"
        elif name in NEEDS_DOCUMENT and not (config.OFFICIAL_PAGES / "raw" / f"{NEEDS_DOCUMENT[name]}.pdf").exists():
            reason = f"needs official document {NEEDS_DOCUMENT[name]} (run step 1)"
        if reason:
            item.add_marker(pytest.mark.skip(reason=reason))
