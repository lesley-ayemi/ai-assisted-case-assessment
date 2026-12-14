import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Assessment, Case, ClaimDetails, ClaimValue, Document
from app.schemas import (
    AssessmentOut,
    CaseCreate,
    CaseOut,
    ClaimValueIn,
    DocumentOut,
    DocumentText,
    ProvisionRef,
    ReviewDecision,
    Verification,
)
from app.services import extraction, stub_extraction
from app.services.claims import CLAIMS
from app.services.documents import UnsupportedDocument, extract_text
from app.services.legal_search import get_provision, search_hybrid
from app.services.readiness import score_readiness
from app.services.report import build_report_pdf
from app.services.triage import triage_claim

router = APIRouter(prefix="/cases", tags=["cases"])

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _get_case(db: Session, case_id: int) -> Case:
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(404, "Case not found")
    return case


def _get_assessment(db: Session, case_id: int, assessment_id: int) -> Assessment:
    assessment = db.get(Assessment, assessment_id)
    if assessment is None or assessment.case_id != case_id:
        raise HTTPException(404, "Assessment not found")
    return assessment


@router.post("", response_model=CaseOut, status_code=201)
def create_case(body: CaseCreate, db: Session = Depends(get_db)):
    employment = {"claim_type", "employment_started", "acas_from", "acas_to"}
    case = Case(**body.model_dump(exclude=employment))
    if body.claim_type != "contract":
        case.claim = ClaimDetails(**body.model_dump(include=employment))
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


@router.get("", response_model=list[CaseOut])
def list_cases(db: Session = Depends(get_db)):
    return db.scalars(select(Case).order_by(Case.created_at.desc())).all()


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: int, db: Session = Depends(get_db)):
    return _get_case(db, case_id)


@router.put("/{case_id}/value", response_model=CaseOut)
def set_value(case_id: int, body: ClaimValueIn, db: Session = Depends(get_db)):
    """Save the solicitor's figures. They replace any entered before."""
    case = _get_case(db, case_id)
    if case.claim_type == "unfair_dismissal":
        if body.weekly_pay is None or body.age is None:
            raise HTTPException(422, "Enter the client's weekly pay and their age when employment ended")
        if body.is_debt:
            raise HTTPException(422, "Only a contract claim can be a debt")
    elif body.weekly_pay is not None or body.age is not None:
        raise HTTPException(422, "Weekly pay and age are only for unfair dismissal claims")
    elif body.amount == 0:
        raise HTTPException(422, "Enter the amount claimed")
    if case.claim_value is None:
        case.claim_value = ClaimValue()
    case.claim_value.figures = body
    db.commit()
    db.refresh(case)
    return case


@router.post("/{case_id}/documents", response_model=DocumentOut, status_code=201)
async def upload_document(case_id: int, file: UploadFile, db: Session = Depends(get_db)):
    case = _get_case(db, case_id)
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large (20 MB max)")
    try:
        text, pages = extract_text(data, file.content_type or "", file.filename or "")
    except UnsupportedDocument as e:
        raise HTTPException(415, str(e)) from e
    doc = Document(
        case=case,
        filename=file.filename or "upload",
        content_type=file.content_type or "",
        text=text,
        page_count=pages,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


@router.get("/{case_id}/documents/{document_id}", response_model=DocumentText)
def get_document(case_id: int, document_id: int, db: Session = Depends(get_db)):
    """A document with the text extracted from it, as the model saw it."""
    case = _get_case(db, case_id)
    doc = next((d for d in case.documents if d.id == document_id), None)
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


@router.post("/{case_id}/assessments", response_model=AssessmentOut, status_code=201)
def run_assessment(case_id: int, db: Session = Depends(get_db)):
    case = _get_case(db, case_id)
    docs = [(d.id, d.filename, d.text) for d in case.documents]

    claim_type = case.claim_type
    hits = search_hybrid(case.description, [text for _, _, text in docs], claim_type=claim_type)
    provisions = [h.provision for h in hits]

    stub = settings.llm_provider == "stub"
    try:
        if stub:
            facts = stub_extraction.extract_facts(case.description, docs, provisions, claim_type)
        else:
            facts = extraction.extract_facts(case.description, docs, provisions, claim_type)
    except extraction.ExtractionRefused as e:
        raise HTTPException(422, str(e)) from e

    sources = [
        ProvisionRef(id=h.provision.id, citation=h.provision.citation, title=h.provision.title,
                     url=h.provision.url, via=h.via, score=h.score)
        for h in hits
    ]
    found = {s.id for s in sources}
    for provision_id in CLAIMS[claim_type].rule_provisions:
        p = get_provision(provision_id)
        if p and p.id not in found:
            sources.append(ProvisionRef(id=p.id, citation=p.citation, title=p.title, url=p.url, via="rule"))
    verification = Verification(
        unverified_quotes=extraction.unverified_quotes(facts, case.description, docs),
        unverified_citations=extraction.unverified_citations(facts, provisions),
    )
    rules = {
        "unverified_quotes": verification.unverified_quotes,
        "claim_type": claim_type,
        "dates": case.employment_dates,
    }
    readiness = score_readiness(facts, case.breach_date, **rules)
    readiness.triage = triage_claim(facts, case.breach_date, **rules)

    assessment = Assessment(
        case=case,
        facts=facts.model_dump(mode="json"),
        readiness=readiness.model_dump(mode="json"),
        sources=[s.model_dump(mode="json") for s in sources],
        verification=verification.model_dump(mode="json"),
        model=stub_extraction.STUB_MODEL if stub else settings.llm_model,
    )
    case.status = "awaiting_review"
    db.add(assessment)
    db.commit()
    db.refresh(assessment)
    return assessment


@router.get("/{case_id}/assessments", response_model=list[AssessmentOut])
def list_assessments(case_id: int, db: Session = Depends(get_db)):
    return _get_case(db, case_id).assessments


@router.post("/{case_id}/assessments/{assessment_id}/review", response_model=AssessmentOut)
def review_assessment(
    case_id: int, assessment_id: int, body: ReviewDecision, db: Session = Depends(get_db)
):
    assessment = _get_assessment(db, case_id, assessment_id)
    if assessment.review_status != "pending":
        raise HTTPException(409, "Assessment already reviewed")
    assessment.review_status = body.decision
    assessment.reviewer_note = body.note
    assessment.reviewed_at = datetime.now(UTC)
    assessment.case.status = "reviewed"
    db.commit()
    db.refresh(assessment)
    return assessment


@router.get(
    "/{case_id}/assessments/{assessment_id}/report.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_report(case_id: int, assessment_id: int, db: Session = Depends(get_db)):
    assessment = _get_assessment(db, case_id, assessment_id)
    pdf = build_report_pdf(assessment.case, assessment)
    slug = re.sub(r"[^a-z0-9]+", "-", assessment.case.title.lower()).strip("-")[:60] or "case"
    filename = f"assessment-{assessment.id}-{slug}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
