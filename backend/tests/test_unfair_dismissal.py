from datetime import UTC, date, datetime

import pytest

from app.config import settings
from app.models import Assessment
from app.schemas import Element, ExtractedFact, ExtractedFacts, SourceRef
from app.services.claims import CLAIMS
from app.services.deadlines import (
    EmploymentDates,
    date_checks,
    last_day_of_period,
    tribunal_limit,
)
from app.services.extraction import system_prompt
from app.services.legal_search import search_hybrid
from app.services.triage import triage_claim

D = date
UD = "unfair_dismissal"


@pytest.mark.parametrize(
    ("start", "months", "last"),
    [
        # The two worked examples on Acas's time limits page
        (D(2026, 9, 30), 3, D(2026, 12, 29)),
        (D(2026, 10, 1), 6, D(2027, 3, 31)),
        # The month has no matching day: the period ends on its last day
        (D(2025, 11, 30), 3, D(2026, 2, 28)),
        (D(2026, 8, 31), 3, D(2026, 11, 30)),
        (D(2027, 8, 31), 6, D(2028, 2, 29)),
    ],
)
def test_last_day_of_a_period(start, months, last):
    assert last_day_of_period(start, months) == last


def test_time_limit_changes_on_1_october_2026():
    assert tribunal_limit(D(2026, 9, 30), EmploymentDates()).months == 3
    assert tribunal_limit(D(2026, 10, 1), EmploymentDates()).months == 6


@pytest.mark.parametrize(
    ("acas_from", "acas_to", "last", "extended"),
    [
        (None, None, D(2026, 12, 17), False),
        (D(2026, 10, 20), D(2026, 11, 17), D(2027, 1, 14), True),  # 28 days added
        (D(2026, 12, 16), D(2026, 12, 18), D(2027, 1, 18), True),  # at least a month after the certificate
        (D(2026, 12, 18), D(2026, 12, 30), D(2026, 12, 17), False),  # contacted too late to help
        (D(2026, 8, 1), D(2026, 8, 29), D(2026, 12, 17), False),  # over before employment ended
        (D(2026, 9, 1), D(2026, 9, 18), D(2026, 12, 18), True),  # overlaps by one day
    ],
)
def test_acas_conciliation_extends_the_limit(acas_from, acas_to, last, extended):
    limit = tribunal_limit(D(2026, 9, 18), EmploymentDates(None, acas_from, acas_to))
    assert (limit.last_day, limit.extended, limit.paused_since) == (last, extended, None)


def test_clock_is_paused_while_conciliation_runs():
    dates = EmploymentDates(D(2020, 1, 1), D(2026, 12, 1))
    assert tribunal_limit(D(2026, 9, 18), dates).paused_since == D(2026, 12, 1)
    (check,) = date_checks(UD, D(2026, 9, 18), D(2027, 1, 5), dates)
    assert check.kind == "warning" and "paused" in check.flag  # not reported as out of time


@pytest.mark.parametrize(
    ("started", "ended", "enough"),
    [
        (D(2024, 10, 31), D(2026, 10, 30), True),  # two years to the day
        (D(2024, 11, 1), D(2026, 10, 30), False),
        (D(2026, 6, 1), D(2026, 12, 31), False),  # seven months, under the old rule
        (D(2026, 6, 1), D(2027, 1, 1), True),  # and under the new one
        (D(2026, 8, 1), D(2027, 1, 30), False),
        (D(2026, 8, 1), D(2027, 1, 31), True),  # six months to the day
    ],
)
def test_qualifying_service(started, ended, enough):
    checks = date_checks(UD, ended, ended, EmploymentDates(started))
    assert any("service" in c.reason for c in checks) is not enough


def test_out_of_time_and_unknown_dates():
    late = date_checks(UD, D(2026, 7, 31), D(2026, 12, 14), EmploymentDates(D(2015, 9, 7)))
    assert [c.kind for c in late] == ["against"] and "30 October 2026" in late[0].flag
    last_day = date_checks(UD, D(2026, 7, 31), D(2026, 10, 30), EmploymentDates(D(2015, 9, 7)))
    assert [c.kind for c in last_day] == ["warning"] and "0 days left" in last_day[0].flag
    assert [c.kind for c in date_checks(UD, None, D(2026, 12, 14))] == ["gap"]
    assert any("Start date unknown" in c.flag for c in date_checks(UD, D(2026, 11, 1), D(2026, 12, 14)))


def facts(*elements: Element) -> ExtractedFacts:
    return ExtractedFacts(parties=[], legal_issues=[], open_questions=[], facts=[
        ExtractedFact(statement=e, element=e, stance="supports", source=SourceRef(document_id=1, quote=f"{e} {i}"))
        for i, e in enumerate(elements)
    ])


def test_triage_uses_the_claims_own_elements_and_dates():
    everything = facts(*CLAIMS[UD].claim_elements)
    ended, today = D(2026, 11, 6), D(2026, 12, 14)

    def band(f, started=D(2018, 2, 5), ended=ended):
        return triage_claim(f, ended, today, claim_type=UD, dates=EmploymentDates(started)).band

    assert band(everything) == "promising"
    assert band(everything, started=D(2025, 5, 12)) == "unclear"  # too little service
    assert band(everything, started=None) == "unclear"
    assert band(everything, ended=D(2026, 7, 31)) == "unclear"  # out of time
    without_unfairness = facts(Element.EMPLOYMENT, Element.SERVICE, Element.DISMISSAL, Element.LOSS)
    assert band(without_unfairness) == "unclear"
    assert band(facts(Element.CONTRACT_FORMED, Element.BREACH, Element.CAUSATION)) == "weak"


def test_claim_rules_are_consistent():
    for rules in CLAIMS.values():
        assert sum(rules.weights.values()) == pytest.approx(1)
        assert set(rules.essential) <= set(rules.claim_elements) < set(rules.weights)
        for element in rules.weights:
            assert element.value in rules.prompt_elements


def test_each_claim_searches_only_its_own_statutes():
    text = "They dismissed me and will not pay what is outstanding."
    for claim_type, rules in CLAIMS.items():
        assert {h.provision.act for h in search_hybrid(text, [], claim_type=claim_type)} <= rules.acts


def test_prompt_fits_the_claim():
    assert "contract dispute" in system_prompt() and "Acas" not in system_prompt()
    prompt = system_prompt(UD)
    assert "unfair dismissal" in prompt and "contract_formed" not in prompt
    assert "{" not in prompt


BODY = {
    "title": "Dismissed by text", "client_name": "Maya Trent", "counterparty": "Harrow Lane Ltd",
    "description": "My employer dismissed me by text. There was no meeting.", "claim_type": UD,
    "breach_date": "2026-09-18", "employment_started": "2021-03-01",
    "acas_from": "2026-10-20", "acas_to": "2026-11-17",
}


def test_case_keeps_its_claim_type_and_dates(client):
    case = client.post("/cases", json=BODY).json()
    assert case["claim_type"] == UD and case["employment_started"] == "2021-03-01"
    assert case["time_limit"] == {
        "last_day": "2027-01-14", "months": 3, "extended": True, "paused_since": None,
    }
    plain = client.post("/cases", json={
        "title": "t", "client_name": "a", "counterparty": "b", "description": "d",
    }).json()
    assert plain["claim_type"] == "contract" and plain["time_limit"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"employment_started": "2026-09-19"},
        {"acas_from": None},
        {"acas_to": "2026-10-19"},
        {"claim_type": "contract"},
        {"claim_type": "negligence"},
    ],
)
def test_dates_that_cannot_be_right_are_refused(client, change):
    assert client.post("/cases", json={**BODY, **change}).status_code == 422


def test_assessment_and_report(client, monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "stub")
    case_id = client.post("/cases", json=BODY).json()["id"]
    a = client.post(f"/cases/{case_id}/assessments").json()
    assert [e["element"] for e in a["readiness"]["elements"]] == [e.value for e in CLAIMS[UD].weights]
    assert all(s["citation"].startswith("Employment Rights Act 1996") for s in a["sources"])
    assert {"ukpga/1996/18/section/111", "ukpga/1996/18/section/108"} <= {s["id"] for s in a["sources"]}

    from app import db as db_module
    from app.main import app
    from app.services.report import build_report_html

    db = next(app.dependency_overrides[db_module.get_db]())
    saved = db.query(Assessment).one()
    html = build_report_html(saved.case, saved, datetime(2026, 12, 14, tzinfo=UTC))
    for text in (
        "Unfair dismissal", "Date employment ended", "each element of an unfair dismissal claim",
        "Last day to claim is 14 January 2027, including time added by Acas early conciliation (31 days left)",
    ):
        assert text in html
    assert "breach" not in html.lower()
