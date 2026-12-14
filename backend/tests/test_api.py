import pymupdf as fitz

from app.schemas import Element, ExtractedFact, ExtractedFacts, LegalIssue, SourceRef
from app.services import extraction

CASE = {
    "title": "Unpaid invoices: Harbour Signs",
    "client_name": "Harbour Signs Ltd",
    "counterparty": "Meridian Retail Ltd",
    "description": "Meridian ordered 40 shop signs and has not paid invoice INV-104.",
    "breach_date": "2025-06-30",
}


def make_pdf(text: str) -> bytes:
    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), text)
    data = pdf.tobytes()
    pdf.close()
    return data


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["extraction"] == "anthropic"  # pinned in conftest


def test_create_and_get_case(client):
    created = client.post("/cases", json=CASE)
    assert created.status_code == 201
    case_id = created.json()["id"]
    assert client.get(f"/cases/{case_id}").json()["title"] == CASE["title"]
    assert len(client.get("/cases").json()) == 1


def test_missing_case_404(client):
    assert client.get("/cases/999").status_code == 404


def test_upload_pdf_extracts_text(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    r = client.post(
        f"/cases/{case_id}/documents",
        files={"file": ("invoice.pdf", make_pdf("Invoice INV-104 total 4,800 GBP"), "application/pdf")},
    )
    assert r.status_code == 201
    assert r.json()["page_count"] == 1

    doc = client.get(f"/cases/{case_id}/documents/{r.json()['id']}").json()
    assert "Invoice INV-104" in doc["text"]
    assert client.get(f"/cases/{case_id}/documents/999").status_code == 404


def test_upload_rejects_unsupported(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    r = client.post(
        f"/cases/{case_id}/documents", files={"file": ("x.exe", b"MZ", "application/octet-stream")}
    )
    assert r.status_code == 415


def test_assessment_and_review_flow(client, monkeypatch):
    seen = {}

    def fake_extract(description, docs, provisions, claim_type):
        seen["provisions"] = provisions
        top = provisions[0]
        return ExtractedFacts(
            parties=["Harbour Signs Ltd", "Meridian Retail Ltd"],
            facts=[
                ExtractedFact(
                    statement="Invoice unpaid",
                    element=Element.BREACH,
                    source=SourceRef(document_id=0, quote="has not paid invoice INV-104"),
                )
            ],
            legal_issues=[
                LegalIssue(issue="Interest may run", provision_id=top.id, quote=top.text[:40]),
                LegalIssue(issue="Invented", provision_id="ukpga/2099/1/section/1", quote="x"),
            ],
            open_questions=["Was there a signed order form?"],
        )

    monkeypatch.setattr(extraction, "extract_facts", fake_extract)

    case_id = client.post("/cases", json=CASE).json()["id"]
    r = client.post(f"/cases/{case_id}/assessments")
    assert r.status_code == 201
    body = r.json()
    assert body["review_status"] == "pending"
    assert 0 <= body["readiness"]["score"] <= 100
    # The only fact comes from the client's own account, so nothing is evidenced yet.
    assert body["readiness"]["triage"]["band"] == "weak"
    assert client.get(f"/cases/{case_id}").json()["triage_band"] == "weak"

    # An unpaid invoice should retrieve the late payment legislation.
    assert any("Late Payment" in p.act for p in seen["provisions"])
    sources = {s["id"]: s for s in body["sources"]}
    assert sources["ukpga/1980/58/section/5"]["via"] == "rule"
    assert body["verification"]["unverified_citations"] == ["ukpga/2099/1/section/1"]
    assert body["verification"]["unverified_quotes"] == []

    review_url = f"/cases/{case_id}/assessments/{body['id']}/review"
    r = client.post(review_url, json={"decision": "approved", "note": "Agree"})
    assert r.json()["review_status"] == "approved"
    assert r.json()["reviewed_at"] is not None
    assert client.post(review_url, json={"decision": "rejected"}).status_code == 409
    assert client.get(f"/cases/{case_id}").json()["status"] == "reviewed"


def test_triage_band_hidden_without_a_usable_assessment(client, monkeypatch):
    empty = ExtractedFacts(parties=[], facts=[], legal_issues=[], open_questions=[])
    monkeypatch.setattr(extraction, "extract_facts", lambda *a: empty)
    case_id = client.post("/cases", json=CASE).json()["id"]
    band = lambda: client.get("/cases").json()[0]["triage_band"]
    assert band() is None
    aid = client.post(f"/cases/{case_id}/assessments").json()["id"]
    assert band() == "weak"
    client.post(f"/cases/{case_id}/assessments/{aid}/review", json={"decision": "rejected"})
    assert band() is None


def test_assessments_from_before_triage_still_load():
    from app.schemas import ReadinessReport

    old = {"score": 50, "elements": [], "flags": [], "missing": []}
    assert ReadinessReport.model_validate(old).triage is None


def test_unverified_quotes_catches_fabrication():
    facts = ExtractedFacts(
        parties=[],
        facts=[
            ExtractedFact(
                statement="ok",
                element=Element.BREACH,
                source=SourceRef(document_id=0, quote="has  NOT paid"),
            ),
            ExtractedFact(
                statement="made up",
                element=Element.LOSS,
                source=SourceRef(document_id=0, quote="lost a major client"),
            ),
        ],
        legal_issues=[], open_questions=[],
    )
    bad = extraction.unverified_quotes(facts, CASE["description"], [])
    assert bad == ["lost a major client"]


def test_api_key_is_read_from_backend_env_file(tmp_path, monkeypatch):
    """ANTHROPIC_API_KEY in backend/.env must reach the client, whatever folder runs the code."""
    from app.config import Settings

    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=sk-test-from-file\n")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir("/")
    assert Settings(_env_file=env).anthropic_api_key == "sk-test-from-file"
    assert Settings.model_config["env_file"].name == ".env"
    assert Settings.model_config["env_file"].parent.name == "backend"
