"""The checked fees table (plan step 5c). Free: the real S12 PDF and fakes, no network."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from src.agent.tools import ALL_TOOLS
from src.logic import fees
from src.logic.fees import Fee, check, draft_oyo_rows, on_page, sense_flags

ROW = Fee("oyo-premises-s1-commercial-banks-zone-a-registration", "Oyo Ministry of Trade", "Oyo",
          "oyo_business_premises", "business premises registration", "Commercial banks", "Zone A (Ibadan)",
          "registration", "100,000.00", "NGN", "December 2022", "S12", "7", "COMMERCIAL BANKS")
PAGE = "S/N CLASSIFICATIONS ...\n1 COMMERCIAL BANKS 100,000.00 50,000.00 100,000.00 50,000.00\n4 ARTISANS 2,000.00"


@pytest.fixture(scope="module")
def s12_rows():
    import build_knowledge.step10_check_fees as step10
    return draft_oyo_rows(step10.s12_table())


def test_s12_gives_six_rows_per_business_with_the_amounts_as_printed(s12_rows):
    by_id = {f.id: f for f in s12_rows}
    assert len(by_id) == len(s12_rows) == 450
    bank = by_id["oyo-premises-s1-commercial-banks-zone-a-registration"]
    assert (bank.amount, bank.page, bank.requirement_id) == ("100,000.00", "7", "oyo_business_premises")
    assert by_id["oyo-premises-s1-commercial-banks-zone-a-renewal"].amount == "50,000.00"
    market = by_id["oyo-premises-s10-super-markets-major-zone-b-registration"]
    assert market.amount == "50,000.00" and market.zone.startswith("Zone B") and market.page == "8"


def test_group_rows_name_their_sub_rows(s12_rows):
    names = {f.applies_to for f in s12_rows}
    assert "Health sector: hospitals & clinics" in names and "Manufacturing companies: small scale" in names
    small = next(f for f in s12_rows if f.applies_to == "Manufacturing companies: small scale" and f.zone.startswith("Zone C"))
    assert small.amount == "250,000.00" and small.page == "12"


def test_a_row_passes_when_its_amount_and_quote_are_on_the_page():
    assert on_page(ROW, PAGE) == []


def test_a_changed_digit_fails_the_check_both_ways():
    assert on_page(replace(ROW, amount="10,000.00"), PAGE)
    assert on_page(replace(ROW, amount="1,000,000.00"), PAGE)
    assert on_page(replace(ROW, amount="50,000.00"), "150,000.00 COMMERCIAL BANKS")   # not inside another number
    assert on_page(replace(ROW, quote="MERCHANT BANKS"), PAGE)


def test_spaces_inside_an_amount_on_the_page_are_allowed():
    row = replace(ROW, amount="N5,000", quote="(N5, 000) as data processing")
    assert on_page(row, "Thousand-naira (N5, 000) as data processing activities fee") == []


def test_a_renewal_above_its_registration_is_flagged_and_not_checked():
    renewal = replace(ROW, id="r", requirement_id="oyo_business_premises_renewal", kind="renewal", amount="200,000.00")
    rows = check([ROW, renewal], {("S12", "7"): PAGE + " 200,000.00"}, {}, set())
    assert rows[0].checked and not rows[1].checked and "more than registration" in rows[1].flags


def test_a_person_can_accept_a_flagged_row_but_never_one_that_fails_the_page():
    renewal = replace(ROW, id="r", requirement_id="oyo_business_premises_renewal", kind="renewal", amount="200,000.00")
    assert check([ROW, renewal], {("S12", "7"): PAGE + " 200,000.00"}, {}, {"r"})[1].checked
    wrong = replace(ROW, id="w", amount="300,000.00")
    assert not check([wrong], {("S12", "7"): PAGE}, {}, {"w"})[0].checked


def test_ten_times_between_zones_and_changes_since_the_last_run_are_flagged():
    zone_c = replace(ROW, id="c", zone="Zone C", amount="5,000.00")
    flags = sense_flags([ROW, zone_c], {ROW.id: "90,000.00"})
    assert "ten times" in " ".join(flags["c"]) and any("changed from 90,000.00" in f for f in flags[ROW.id])


def test_the_saved_table_has_only_the_two_known_source_oddities_flagged():
    rows = fees.read()
    flagged = {f.id for f in rows if not f.checked}
    assert len(rows) == 458 and flagged == {"oyo-premises-s37-major-distributors-of-fmcg-zone-a-renewal",
                                            "oyo-premises-s59-major-distributor-zone-c-renewal"}


class FakeDriver:
    def __init__(self, rows):
        self.rows, self.queries = rows, []

    def execute_query(self, query, params=None, **_):
        self.queries.append((query, params))
        return SimpleNamespace(records=[{"f": vars(f)} for f in self.rows])


def test_look_up_finds_a_business_by_its_words_and_zone(monkeypatch):
    market = replace(ROW, id="m", applies_to="Super markets (major)", zone="Zone B (Oyo/Ogbomoso)", amount="50,000.00")
    monkeypatch.setattr(fees, "_db", lambda: (FakeDriver([ROW, market]), "neo4j"))
    found = fees.look_up_fees("oyo_business_premises", business="major supermarkets", zone="Zone B")
    assert [f["amount"] for f in found["fees"]] == ["50,000.00"] and "exactly" in found["note"]


def test_look_up_lists_the_businesses_when_none_matches(monkeypatch):
    monkeypatch.setattr(fees, "_db", lambda: (FakeDriver([ROW]), "neo4j"))
    found = fees.look_up_fees(state="Oyo", business="zobo factory")
    assert found["fees"] == [] and found["businesses_listed"] == ["Commercial banks"] and "do not pick" in found["message"]


def test_look_up_reads_only_fee_nodes_linked_to_requirements(monkeypatch):
    fake = FakeDriver([])
    monkeypatch.setattr(fees, "_db", lambda: (fake, "neo4j"))
    assert "not in the checked records" in fees.look_up_fees("ndpc_registration")["message"]
    assert "MATCH (r:Requirement)-[:HAS_FEE]->(f:Fee)" in fake.queries[0][0]
    assert "error" in fees.look_up_fees()


def test_the_agent_has_the_tool():
    assert "look_up_fees" in {t.tool_name for t in ALL_TOOLS}


def test_a_zone_letter_finds_that_zone_only(monkeypatch):
    rows = [replace(ROW, id=z, zone=fees.ZONES[z.upper()]) for z in "abc"]
    monkeypatch.setattr(fees, "_db", lambda: (FakeDriver(rows), "neo4j"))
    for asked in ("b", "B", "Zone B", "zone b", "Ogbomoso"):
        found = fees.look_up_fees("oyo_business_premises", zone=asked)["fees"]
        assert [f["zone"] for f in found] == ["Zone B (Oyo/Ogbomoso)"], asked   # "b" is also in "Ibadan"
