from pathlib import Path

import httpx
import pytest

from app.config import settings
from app.models import Assessment
from app.routers import judgments
from app.services import caselaw
from app.services.caselaw import InvalidReference, parse_judgment, parse_reference

XML = (Path(__file__).resolve().parents[2]
       / "frontend/e2e/fixtures/caselaw/ewhc/comm/2099/1/data.xml").read_bytes()
URI = "ewhc/comm/2099/1"
QUOTE = "The worktops were not of satisfactory quality, and the seller's storage theory fails."


@pytest.mark.parametrize(
    ("source", "uri"),
    [
        ("[2013] EWHC 111 (QB)", "ewhc/qb/2013/111"),
        (" [2024] uksc 12 ", "uksc/2024/12"),
        ("[2015] EWCA Civ 839", "ewca/civ/2015/839"),
        ("https://caselaw.nationalarchives.gov.uk/ewhc/qb/2013/111?query=x#para_131", "ewhc/qb/2013/111"),
        ("caselaw.nationalarchives.gov.uk/uksc/2024/12/data.pdf", "uksc/2024/12"),
        ("https://caselaw.nationalarchives.gov.uk/d-f11e093f-8a53-4e43", "d-f11e093f-8a53-4e43"),
        ("https://caselaw.nationalarchives.gov.uk/tna.cw7s3kws", "tna.cw7s3kws"),
    ],
)
def test_links_and_citations_are_understood(source, uri):
    assert parse_reference(source) == uri


@pytest.mark.parametrize(
    "source",
    [
        "https://evil.example/ewhc/qb/2013/111",
        "https://caselaw.nationalarchives.gov.uk.evil.example/uksc/2024/12",
        "https://caselaw.nationalarchives.gov.uk@evil.example/uksc/2024/12",
        "http://localhost:8000/uksc/2024/12",
        "file:///etc/passwd",
        "https://caselaw.nationalarchives.gov.uk/../admin",
        "https://caselaw.nationalarchives.gov.uk/search?query=contract",
        "https://caselaw.nationalarchives.gov.uk/uksc/2024/12/press-summary/1",
        "http://[bad",
        "Hadley v Baxendale",
    ],
)
def test_anything_else_is_refused(source):
    with pytest.raises(InvalidReference):
        parse_reference(source)


def test_judgment_details_and_paragraphs():
    j = parse_judgment(URI, XML)
    assert (j.title, j.citation) == ("Example Kitchens Ltd v Example Stone Ltd", "[2099] EWHC 1 (Comm)")
    assert j.court == "The Commercial Court" and j.decided.isoformat() == "2099-02-01"
    assert j.find(QUOTE) == ("para_2", "2")  # straight quote, inline tag and footnote all tolerated
    assert j.find("ordered stone worktops. They arrived cracked.") == ("para_1", "1")
    assert j.find("storage theory fails. 3. The claim succeeds.") == ("", "")  # spans paragraphs
    assert j.find("The worktops were of satisfactory quality") is None


@pytest.fixture
def case_id(client, monkeypatch):
    judgments.limiter.reset()
    monkeypatch.setattr(caselaw, "_download", lambda uri: XML)
    body = {"title": "t", "client_name": "A", "counterparty": "B", "description": "They sent cracked goods."}
    return client.post("/cases", json=body).json()["id"]


def add(client, case_id, quote=QUOTE, source="[2099] EWHC 1 (Comm)", **extra):
    return client.post(f"/cases/{case_id}/judgments", json={"source": source, "quote": quote, **extra})


def test_verified_quote_is_added_and_can_be_removed(client, case_id):
    r = add(client, case_id, note="On quality")
    assert r.status_code == 201
    j = r.json()
    assert j["verified"] and j["paragraph"] == "2"
    assert j["url"] == "https://caselaw.nationalarchives.gov.uk/ewhc/comm/2099/1"
    assert [x["id"] for x in client.get(f"/cases/{case_id}").json()["judgments"]] == [j["id"]]
    assert add(client, case_id).status_code == 409
    assert client.delete(f"/cases/999/judgments/{j['id']}").status_code == 404
    assert client.delete(f"/cases/{case_id}/judgments/{j['id']}").status_code == 204
    assert client.get(f"/cases/{case_id}").json()["judgments"] == []


def test_wrong_words_are_never_saved(client, case_id):
    r = add(client, case_id, quote="The worktops were of satisfactory quality, and the seller wins.")
    assert r.status_code == 422 and "aren't in Example Kitchens" in r.json()["detail"]
    assert add(client, case_id, quote="not of satisfactory").status_code == 422  # too short to mean much
    assert client.get(f"/cases/{case_id}").json()["judgments"] == []


def test_checking_again_flags_a_changed_judgment_and_drops_a_withdrawn_one(client, case_id, monkeypatch):
    url = f"/cases/{case_id}/judgments/{add(client, case_id).json()['id']}/check"
    assert client.post(url).json()["verified"] is True
    monkeypatch.setattr(caselaw, "_download", lambda uri: XML.replace(b"storage theory", b"handling theory"))
    assert client.post(url).json()["verified"] is False

    def gone(uri):
        raise caselaw.JudgmentNotFound(uri)

    monkeypatch.setattr(caselaw, "_download", gone)
    assert client.post(url).status_code == 410
    assert client.get(f"/cases/{case_id}").json()["judgments"] == []


def _serve(monkeypatch, handler):
    real = httpx.Client
    monkeypatch.setattr(caselaw.httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def test_download_stays_on_the_site_and_reports_failures(monkeypatch):
    base = settings.caselaw_url
    moved = {f"{base}/uksc/2024/1/data.xml": f"{base}/d-123/data.xml",
             f"{base}/uksc/2024/2/data.xml": "http://169.254.169.254/latest",
             f"{base}/uksc/2024/3/data.xml": f"{base}/uksc/2024/3/data.xml"}

    def handler(request):
        url = str(request.url)
        assert url.startswith(base), "followed a redirect off the site"
        if url in moved:
            return httpx.Response(302, headers={"location": moved[url]})
        return httpx.Response(200, content=XML) if "d-123" in url else httpx.Response(404)

    _serve(monkeypatch, handler)
    assert caselaw._download("uksc/2024/1") == XML
    for uri in ("uksc/2024/2", "uksc/2024/3"):
        with pytest.raises(caselaw.CaselawUnavailable):
            caselaw._download(uri)
    with pytest.raises(caselaw.JudgmentNotFound):
        caselaw._download("uksc/2024/9")
    monkeypatch.setattr(caselaw, "MAX_BYTES", 10)
    with pytest.raises(caselaw.CaselawUnavailable):
        caselaw._download("uksc/2024/1")


def test_outage_and_limit_have_clear_answers(client, case_id, monkeypatch):
    def down(uri):
        raise caselaw.CaselawUnavailable

    monkeypatch.setattr(caselaw, "_download", down)
    assert add(client, case_id).status_code == 502
    monkeypatch.setattr(settings, "caselaw_per_hour", 1)
    assert add(client, case_id).status_code == 429


def test_judgments_reach_the_report_but_never_the_model(client, case_id, monkeypatch):
    from app.services import extraction
    from app.services.report import build_report_html
    from app.services.stub_extraction import extract_facts as stub

    add(client, case_id, note="On quality")
    sent = []
    monkeypatch.setattr(extraction, "extract_facts", lambda *a: sent.append(a) or stub(*a))
    assert client.post(f"/cases/{case_id}/assessments").status_code == 201
    assert "storage theory" not in repr(sent)

    from datetime import UTC, datetime

    from app import db as db_module
    from app.main import app

    db = next(app.dependency_overrides[db_module.get_db]())
    a = db.query(Assessment).one()
    html = build_report_html(a.case, a, datetime.now(UTC))
    assert "Example Kitchens Ltd v Example Stone Ltd" in html and "Paragraph 2." in html
    assert "Contains information licensed under the Open Justice - Licence v2.0" in html
