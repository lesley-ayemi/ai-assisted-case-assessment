"""The public client intake form: creates a case at the Intake stage, with its documents.

Anyone can post here, so it gives nothing back but a reference number, saves everything or
nothing, and is limited by size, number of files and submissions per hour.
"""

import secrets

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse

from app.config import settings
from app.db import get_db
from app.models import Case, ClaimDetails, Document, Intake
from app.schemas import INTAKE_MATTERS, IntakeAnswers, IntakeReceipt
from app.services.documents import UnsupportedDocument, extract_text
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/intake", tags=["intake"])

# Mirrored in frontend/src/app/intake/IntakeForm.tsx.
MAX_FILES = 10
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 25 * 1024 * 1024
BODY_ALLOWANCE = 256 * 1024  # the answers and multipart framing on top of the files

REFERENCE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no 0/O, 1/I/L or U

limiter = RateLimiter()


class IntakeSizeLimit:
    """Refuse an oversized submission before its body is read or written to disk."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST" and scope["path"].rstrip("/") == "/intake":
            length = dict(scope["headers"]).get(b"content-length", b"")
            refusal = None
            if not length.isdigit():
                refusal = JSONResponse({"detail": "Content-Length required"}, 411)
            elif int(length) > MAX_TOTAL_BYTES + BODY_ALLOWANCE:
                refusal = JSONResponse({"detail": "Your files are over the 25 MB total limit."}, 413)
            if refusal:
                return await refusal(scope, receive, send)
        await self.app(scope, receive, send)


def _visitor(request: Request) -> str:
    # Behind a proxy every request comes from the proxy's address, so the host's own
    # header is used if one is configured. Never trust one that clients can set.
    if settings.client_ip_header:
        return request.headers.get(settings.client_ip_header, "unknown")
    return request.client.host if request.client else "unknown"


def _reference() -> str:
    return "CQ-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(8))


def _parse(answers: str) -> IntakeAnswers:
    try:
        return IntakeAnswers.model_validate_json(answers)
    except ValidationError as e:
        if rule := next((err for err in e.errors() if not err["loc"]), None):  # dates that don't fit together
            raise HTTPException(422, f"{rule['msg'].removeprefix('Value error, ')}.") from e
        fields = sorted({str(err["loc"][0]).replace("_", " ") for err in e.errors() if err["loc"]})
        raise HTTPException(422, f"Please check: {', '.join(fields) or 'your answers'}.") from e


def _read(files: list[UploadFile]) -> list[Document]:
    if len(files) > MAX_FILES:
        raise HTTPException(413, f"You can send up to {MAX_FILES} files.")
    docs = []
    for f in files:
        name = (f.filename or "upload")[:255]
        data = f.file.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(413, f"{name} is over the 10 MB limit.")
        try:
            text, pages = extract_text(data, f.content_type or "", name)
        except UnsupportedDocument as e:
            raise HTTPException(415, f"{name} couldn't be read. Send a PDF, text or email file.") from e
        docs.append(Document(filename=name, content_type=(f.content_type or "")[:100],
                             text=text, page_count=pages))
    return docs


@router.post("", response_model=IntakeReceipt, status_code=201)
def submit_intake(
    request: Request,
    answers: str = Form(),
    website: str = Form(default=""),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    # "website" is hidden from people. A bot that fills it in is told it worked.
    if website:
        return IntakeReceipt(reference=_reference())

    a = _parse(answers)
    if not limiter.allow(_visitor(request), settings.intake_per_visitor, settings.intake_per_hour):
        raise HTTPException(429, "Too many forms have been sent. Please try again in an hour.")
    docs = _read(files)

    # The public demo's case list is open to anyone, so it never keeps contact details.
    keep = not settings.demo_seed
    intake = Intake(
        reference=_reference(),
        contact_name=a.contact_name if keep else "",
        contact_email=a.contact_email if keep else "",
        contact_phone=a.contact_phone if keep else "",
    )
    claim = None
    if a.matter == "dismissed":
        claim = ClaimDetails(claim_type="unfair_dismissal", employment_started=a.employment_started,
                             acas_from=a.acas_from, acas_to=a.acas_to)
    db.add(Case(
        claim=claim,
        title=f"{INTAKE_MATTERS[a.matter]}: {a.counterparty}",
        client_name=a.client_name,
        counterparty=a.counterparty,
        # Only the client's own words: facts are quoted from this text.
        description="\n\n".join(x for x in (a.agreed, a.went_wrong, a.cost, a.contacted) if x),
        breach_date=a.breach_date,
        documents=docs,
        intake=intake,
    ))
    db.commit()
    return IntakeReceipt(reference=intake.reference)
