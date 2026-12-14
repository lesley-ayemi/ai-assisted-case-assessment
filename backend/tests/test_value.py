from datetime import date
from decimal import Decimal

import pytest

from app.config import settings
from app.schemas import ClaimValueIn
from app.services.value import (
    basic_award_weeks,
    estimate_value,
    hearing_fee,
    issue_fee,
    track_for,
    trial_costs,
    whole_years,
)

D = date


def contract(amount, **kw):
    return estimate_value("contract", ClaimValueIn(amount=amount, **kw), None, None)


def dismissal(started, ended, **kw):
    return estimate_value("unfair_dismissal", ClaimValueIn(**kw), started, ended)


@pytest.mark.parametrize(
    ("amount", "fee"),
    [
        ("300", "35"), ("300.01", "50"), ("500", "50"), ("1000", "70"), ("1500", "80"), ("3000", "115"),
        ("5000", "205"), ("10000", "455"), ("10000.01", "500"), ("18500", "925"), ("26300", "1315"),
        ("200000", "10000"), ("200000.01", "10000"), ("5000000", "10000"),
    ],
)
def test_issue_fee(amount, fee):
    assert issue_fee(Decimal(amount)) == Decimal(fee)


@pytest.mark.parametrize(
    ("amount", "track", "fee"),
    [
        ("300", "small", 27), ("3000", "small", 181), ("3000.01", "small", 346), ("10000", "small", 346),
        ("10000.01", "fast", 619), ("25000", "fast", 619), ("25000.01", "intermediate", 1334),
        ("100000", "intermediate", 1334), ("100000.01", "multi", 1334),
    ],
)
def test_track_and_hearing_fee(amount, track, fee):
    assert track_for(Decimal(amount)) == track
    assert hearing_fee(Decimal(amount)) == fee


def test_fixed_costs_after_trial():
    # Fast track, Table 12 stage C plus advocacy
    assert trial_costs(Decimal(18_500), False) == (Decimal(12983), Decimal(12983))  # 5,265 + 5,550 + 2,168
    assert trial_costs(Decimal(12_000), True) == (Decimal(5265), Decimal(5265))  # 3,923 + 1,342
    # Intermediate, Table 14: S8 + S9 + S10
    assert trial_costs(Decimal(26_300), True) == (Decimal(14_660), Decimal(14_660))  # 10,715 + 3,945
    assert trial_costs(Decimal(50_000), False) == (Decimal(32_061), Decimal(34_982))
    assert trial_costs(Decimal(150_000), False) is None


def test_contract_outcomes_add_up():
    win, lose = contract(18_500, own_costs=15_000).outcomes
    assert win.low == win.high == 18_500 + 12_983 - 15_000
    assert lose.low == lose.high == -(15_000 + 925 + 619 + 12_983)


def test_small_claim_winner_recovers_only_the_fixed_sum():
    e = contract(4_000, own_costs=3_000)
    win, lose = e.outcomes
    assert win.low == 4_000 + 80 - 3_000
    assert lose.low == -(3_000 + 205 + 346)


def test_no_outcome_when_part_of_the_sum_is_unknown():
    assert contract(18_500).outcomes == []  # no estimate of the firm's costs
    multi = contract(150_000, own_costs=60_000)
    assert multi.outcomes == [] and any("costs budgets" in n for n in multi.notes)


@pytest.mark.parametrize(
    ("started", "ended", "years"),
    [
        (D(2018, 2, 5), D(2026, 11, 6), 8),
        (D(2024, 10, 1), D(2026, 9, 30), 2),  # the last day completes the second year
        (D(2024, 10, 1), D(2026, 9, 29), 1),
        (D(2026, 10, 1), D(2026, 12, 1), 0),
    ],
)
def test_whole_years_of_service(started, ended, years):
    assert whole_years(started, ended) == years


@pytest.mark.parametrize(
    ("age", "years", "weeks"),
    [
        # Worked by hand from s.119(2)
        (44, 8, "9.5"), (23, 5, "3"), (30, 4, "4"), (41, 2, "2"), (42, 2, "2.5"), (61, 20, "30"),
        (64, 35, "30"),  # only the last 20 years count
        (30, 0, "0"),
    ],
)
def test_basic_award_weeks(age, years, weeks):
    assert basic_award_weeks(age, years) == Decimal(weeks)


def test_weeks_pay_limit_follows_the_date_employment_ended():
    kw = {"amount": 0, "weekly_pay": 1000, "age": 40}
    for ended, week in [(D(2026, 4, 5), 719), (D(2026, 4, 6), 751), (D(2025, 4, 5), 700)]:
        basic = dismissal(D(2020, 1, 1), ended, **kw).worth_lines[0]
        assert basic.low == whole_years(D(2020, 1, 1), ended) * week


def test_compensatory_award_cap_and_its_removal():
    kw = {"amount": 60_000, "weekly_pay": 500, "age": 40}
    capped = dismissal(D(2020, 1, 1), D(2026, 12, 31), **kw).worth_lines[1]
    assert capped.low == 26_000 and "52 weeks' pay" in capped.note
    uncapped = dismissal(D(2020, 1, 1), D(2027, 1, 1), **kw).worth_lines[1]
    assert uncapped.low == 60_000 and "no cap" in uncapped.note
    high = dismissal(D(2020, 1, 1), D(2026, 12, 31), amount=200_000, weekly_pay=4000, age=40).worth_lines[1]
    assert high.low == 123_543


def test_unknown_dates_leave_the_basic_award_out():
    kw = {"amount": 5_000, "weekly_pay": 500, "age": 40}
    for started, ended in [(None, None), (None, D(2026, 11, 1)), (D(2010, 1, 1), D(2023, 4, 5))]:
        e = dismissal(started, ended, **kw)
        assert [x.label for x in e.worth_lines] == ["Compensatory award"] and e.worth == 5_000
    assert "date employment ended" in dismissal(None, None, **kw).notes[0]


# ---------- API ----------

CONTRACT = {"title": "Worktops", "client_name": "A", "counterparty": "B", "description": "They were cracked."}
DISMISSAL = {
    **CONTRACT, "claim_type": "unfair_dismissal", "employment_started": "2018-02-05", "breach_date": "2026-11-06",
}


def test_figures_are_saved_and_can_be_replaced(client):
    case = client.post("/cases", json=CONTRACT).json()
    assert case["value"] is None
    url = f"/cases/{case['id']}/value"
    v = client.put(url, json={"amount": 18500.55}).json()["value"]
    assert v["amount"] == 18500.55 and v["estimate"]["track"] == "fast" and v["estimate"]["outcomes"] == []
    client.put(url, json={"amount": 900, "is_debt": True, "own_costs": 0})
    v = client.get(f"/cases/{case['id']}").json()["value"]
    assert v["amount"] == 900 and v["is_debt"] and v["own_costs"] == 0 and len(v["estimate"]["outcomes"]) == 2


def test_dismissal_figures(client):
    case = client.post("/cases", json=DISMISSAL).json()
    body = {"amount": 9500, "weekly_pay": 615.38, "age": 44, "own_costs": 8000}
    e = client.put(f"/cases/{case['id']}/value", json=body).json()["value"]["estimate"]
    assert e["track"] == "tribunal" and e["worth_lines"][0]["low"] == 5846.11
    assert e["worth"] == 15346.11
    assert [(o["result"], o["low"]) for o in e["outcomes"]] == [("win", 7346.11), ("lose", -8000)]


@pytest.mark.parametrize(
    ("case", "body"),
    [
        (CONTRACT, {"amount": 0}),
        (CONTRACT, {"amount": -5}),
        (CONTRACT, {"amount": "1e30"}),
        (CONTRACT, {"amount": "NaN"}),
        (CONTRACT, {"amount": 10.005}),
        (CONTRACT, {"amount": 500, "weekly_pay": 500, "age": 40}),
        (DISMISSAL, {"amount": 500}),
        (DISMISSAL, {"amount": 500, "weekly_pay": 500, "age": 40, "is_debt": True}),
        (DISMISSAL, {"amount": 500, "weekly_pay": 0, "age": 40}),
    ],
)
def test_bad_figures_are_refused(client, case, body):
    case_id = client.post("/cases", json=case).json()["id"]
    assert client.put(f"/cases/{case_id}/value", json=body).status_code == 422
    assert client.get(f"/cases/{case_id}").json()["value"] is None


def test_value_of_a_missing_case(client):
    assert client.put("/cases/999/value", json={"amount": 5}).status_code == 404


def test_report_includes_the_figures(client, monkeypatch):
    import pymupdf

    monkeypatch.setattr(settings, "llm_provider", "stub")
    case_id = client.post("/cases", json=CONTRACT).json()["id"]
    a = client.post(f"/cases/{case_id}/assessments").json()["id"]

    def text():
        pdf = client.get(f"/cases/{case_id}/assessments/{a}/report.pdf").content
        return " ".join("".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf")).split())

    assert "Value and cost" not in text()
    client.put(f"/cases/{case_id}/value", json={"amount": 18500, "own_costs": 15000})
    out = text()
    for expected in ("Value and cost", "Fast track", "£925", "£12,983", "£16,483 left for the client",
                     "£29,527 out of pocket", "how likely the claim is to succeed"):
        assert expected in out
