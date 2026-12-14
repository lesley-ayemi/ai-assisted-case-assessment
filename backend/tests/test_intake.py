import json
from datetime import date, timedelta

import pymupdf
import pytest

from app.config import settings
from app.routers import intake
from app.services.rate_limit import WINDOW_SECONDS, RateLimiter

ANSWERS = {
    "matter": "goods", "counterparty": "Stoneway Surfaces Ltd",
    "agreed": "We ordered 2,000 worktops.", "went_wrong": "About 600 arrived cracked.",
    "breach_date": "2025-09-12", "cost": "£18,500 to replace them.", "contacted": "",
    "client_name": "Linden Kitchens Ltd", "contact_name": "K. Patel",
    "contact_email": "k.patel@linden.example", "contact_phone": "", "understood": True,
}


@pytest.fixture(autouse=True)
def fresh_limits():
    intake.limiter.reset()


def send(client, files=(), website="", headers=None, **changes):
    return client.post(
        "/intake", data={"answers": json.dumps({**ANSWERS, **changes}), "website": website},
        files=[("files", f) for f in files], headers=headers,
    )


def test_submission_creates_a_case_with_documents(client):
    r = send(client, [("order.txt", b"PURCHASE ORDER", "text/plain"), ("photos.txt", b"cracks", "text/plain")])
    assert r.status_code == 201
    assert list(r.json()) == ["reference"]  # nothing that leads to the case file

    case = client.get("/cases").json()[0]
    assert case["title"] == "Faulty or missing goods: Stoneway Surfaces Ltd"
    assert case["status"] == "intake"
    assert case["description"] == (
        "We ordered 2,000 worktops.\n\nAbout 600 arrived cracked.\n\n£18,500 to replace them."
    )
    assert [d["filename"] for d in case["documents"]] == ["order.txt", "photos.txt"]
    assert case["intake"]["reference"] == r.json()["reference"]
    assert case["intake"]["contact_email"] == "k.patel@linden.example"


def test_cases_opened_by_the_firm_have_no_intake(client):
    body = {"title": "t", "client_name": "A", "counterparty": "B", "description": "d"}
    assert client.post("/cases", json=body).json()["intake"] is None


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"contact_email": "not-an-email"}, "contact email"),
        ({"went_wrong": "   "}, "went wrong"),
        ({"understood": False}, "understood"),
        ({"breach_date": (date.today() + timedelta(days=2)).isoformat()}, "breach date"),
        ({"agreed": "x" * 5001}, "agreed"),
    ],
)
def test_bad_answers_name_the_field_and_save_nothing(client, change, field):
    r = send(client, **change)
    assert r.status_code == 422 and field in r.json()["detail"]
    assert client.get("/cases").json() == []


@pytest.mark.parametrize(
    "bad",
    [("photo.png", b"x", "image/png"), ("broken.pdf", b"not a pdf", "application/pdf"),
     ("empty.pdf", b"", "application/pdf")],
)
def test_one_bad_file_saves_nothing(client, bad):
    r = send(client, [("ok.txt", b"fine", "text/plain"), bad])
    assert r.status_code == 415 and bad[0] in r.json()["detail"]
    assert client.get("/cases").json() == []


def test_password_protected_pdf_is_refused(client):
    pdf = pymupdf.open()
    pdf.new_page()
    locked = pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="o")
    assert send(client, [("locked.pdf", locked, "application/pdf")]).status_code == 415


def test_file_limits(client, monkeypatch):
    assert send(client, [(f"{i}.txt", b"x", "text/plain") for i in range(11)]).status_code == 413
    monkeypatch.setattr(intake, "MAX_FILE_BYTES", 10)
    r = send(client, [("big.txt", b"x" * 11, "text/plain")])
    assert r.status_code == 413 and "big.txt" in r.json()["detail"]
    monkeypatch.setattr(intake, "MAX_TOTAL_BYTES", 0)
    monkeypatch.setattr(intake, "BODY_ALLOWANCE", 10)
    r = send(client, headers={"Origin": settings.cors_origins[0]})
    assert r.status_code == 413
    assert "access-control-allow-origin" in r.headers  # the browser can show the message
    assert client.get("/cases").json() == []


def test_bots_that_fill_the_hidden_field_are_ignored(client):
    r = send(client, website="https://spam.example")
    assert r.status_code == 201 and r.json()["reference"].startswith("CQ-")
    assert client.get("/cases").json() == []


def test_submissions_are_limited_per_visitor(client, monkeypatch):
    monkeypatch.setattr(settings, "intake_per_visitor", 2)
    monkeypatch.setattr(settings, "client_ip_header", "cf-connecting-ip")
    a, b = {"cf-connecting-ip": "1.1.1.1"}, {"cf-connecting-ip": "2.2.2.2"}
    assert [send(client, headers=a).status_code for _ in range(3)] == [201, 201, 429]
    assert send(client, headers=b).status_code == 201
    assert len(client.get("/cases").json()) == 3


def test_limit_resets_after_an_hour_and_has_an_overall_cap():
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    assert limiter.allow("a", 1, 2) and not limiter.allow("a", 1, 2)
    assert limiter.allow("b", 1, 2) and not limiter.allow("c", 1, 2)
    now[0] = WINDOW_SECONDS
    assert limiter.allow("a", 1, 2)


def test_public_demo_never_keeps_contact_details(client, monkeypatch):
    monkeypatch.setattr(settings, "demo_seed", True)
    assert send(client, contact_phone="07700 900000").status_code == 201
    case = client.get("/cases").json()[0]
    assert "patel" not in json.dumps(case).lower() and "900000" not in json.dumps(case)


DISMISSED = {
    "matter": "dismissed", "counterparty": "Harrow Lane Logistics Ltd", "agreed": "I was a supervisor.",
    "went_wrong": "They dismissed me by text.", "breach_date": "2026-09-18", "employment_started": "2021-03-01",
}


def test_dismissal_opens_an_unfair_dismissal_case(client):
    assert send(client, **DISMISSED, acas_from="2026-10-20", acas_to="2026-11-17").status_code == 201
    case = client.get("/cases").json()[0]
    assert case["title"] == "Dismissal: Harrow Lane Logistics Ltd"
    assert case["claim_type"] == "unfair_dismissal" and case["employment_started"] == "2021-03-01"
    assert case["time_limit"]["last_day"] == "2027-01-14"


def test_dismissal_dates(client):
    soon = (date.today() + timedelta(days=20)).isoformat()
    assert send(client, **{**DISMISSED, "breach_date": soon}).status_code == 201  # working their notice
    r = send(client, **{**DISMISSED, "employment_started": "2026-09-19"})
    assert (r.status_code, r.json()["detail"]) == (422, "Employment can't end before it started.")
    assert send(client, acas_from="2025-10-20").status_code == 422  # not a dismissal
    r = send(client, **DISMISSED, acas_from=soon)
    assert (r.status_code, r.json()["detail"]) == (422, "Please check: acas from.")
