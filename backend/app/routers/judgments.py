"""Judgments a solicitor has added to a case, each with a quote checked against the source."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import CaseJudgment
from app.routers.cases import _get_case
from app.schemas import JudgmentCreate, JudgmentOut
from app.services import caselaw
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/cases/{case_id}/judgments", tags=["case law"])

# Keeps a public demo from being used to send traffic to The National Archives.
limiter = RateLimiter()


def _fetch(uri: str) -> caselaw.Judgment:
    if not limiter.allow("all", settings.caselaw_per_hour, settings.caselaw_per_hour):
        raise HTTPException(429, "Too many judgments have been checked. Please try again in an hour.")
    try:
        return caselaw.fetch_judgment(uri)
    except caselaw.InvalidReference as e:
        raise HTTPException(422, "That document isn't a judgment.") from e
    except caselaw.CaselawUnavailable as e:
        raise HTTPException(502, "Couldn't get the judgment from Find Case Law. Please try again.") from e


def _get(db: Session, case_id: int, judgment_id: int) -> CaseJudgment:
    j = db.get(CaseJudgment, judgment_id)
    if j is None or j.case_id != case_id:
        raise HTTPException(404, "Judgment not found on this case")
    return j


@router.post("", response_model=JudgmentOut, status_code=201)
def add_judgment(case_id: int, body: JudgmentCreate, db: Session = Depends(get_db)):
    case = _get_case(db, case_id)
    try:
        uri = caselaw.parse_reference(body.source)
    except caselaw.InvalidReference as e:
        raise HTTPException(
            422, "Use a Find Case Law link to one judgment, or a neutral citation like [2013] EWHC 111 (QB)."
        ) from e
    if any(j.uri == uri and j.quote == body.quote for j in case.judgments):
        raise HTTPException(409, "This quote is already on the case.")
    try:
        judgment = _fetch(uri)
    except caselaw.JudgmentNotFound as e:
        raise HTTPException(404, "Find Case Law has no judgment there. Check the link or citation.") from e
    found = judgment.find(body.quote)
    if found is None:
        raise HTTPException(
            422, f"Those words aren't in {judgment.title}. Copy the quote exactly, without adding or cutting words."
        )
    paragraph_id, paragraph = found
    j = CaseJudgment(
        case=case, uri=uri, url=judgment.url, title=judgment.title, citation=judgment.citation,
        court=judgment.court, decided=judgment.decided, quote=body.quote, note=body.note,
        paragraph=paragraph, paragraph_id=paragraph_id,
    )
    db.add(j)
    db.commit()
    db.refresh(j)
    return j


@router.post("/{judgment_id}/check", response_model=JudgmentOut)
def check_judgment(case_id: int, judgment_id: int, db: Session = Depends(get_db)):
    """Check the quote again. The licence needs us to use the current version of a judgment and to
    stop showing one that has been withdrawn."""
    j = _get(db, case_id, judgment_id)
    try:
        judgment = _fetch(j.uri)
    except caselaw.JudgmentNotFound as e:
        db.delete(j)
        db.commit()
        raise HTTPException(410, "This judgment is no longer published, so it was removed from the case.") from e
    found = judgment.find(j.quote)
    j.verified = found is not None
    j.paragraph_id, j.paragraph = found or ("", "")
    j.title, j.citation = judgment.title, judgment.citation
    j.court, j.decided = judgment.court, judgment.decided
    j.checked_at = datetime.now(UTC)
    db.commit()
    db.refresh(j)
    return j


@router.delete("/{judgment_id}", status_code=204)
def remove_judgment(case_id: int, judgment_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, case_id, judgment_id))
    db.commit()
