from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

TriageBand = Literal["weak", "unclear", "promising"]
ClaimType = Literal["contract", "unfair_dismissal"]

# ---------- Case intake ----------


def _check_employment_dates(body, is_dismissal: bool) -> None:
    started, ended, acas_from, acas_to = (
        body.employment_started, body.breach_date, body.acas_from, body.acas_to
    )
    if not is_dismissal:
        if started or acas_from or acas_to:
            raise ValueError("Employment dates are only for unfair dismissal claims")
        return
    if started and ended and started > ended:
        raise ValueError("Employment can't end before it started")
    if acas_to and not acas_from:
        raise ValueError("Add the date Acas was contacted as well as the certificate date")
    if acas_to and acas_to < acas_from:
        raise ValueError("The Acas certificate can't be earlier than the date Acas was contacted")


class CaseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    client_name: str = Field(min_length=1, max_length=200)
    counterparty: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    claim_type: ClaimType = "contract"
    # For unfair dismissal this is the date employment ended.
    breach_date: date | None = None
    # Unfair dismissal only.
    employment_started: date | None = None
    acas_from: date | None = None
    acas_to: date | None = None

    @model_validator(mode="after")
    def _dates_in_order(self):
        _check_employment_dates(self, self.claim_type == "unfair_dismissal")
        return self


class TimeLimit(BaseModel):
    """The last day to start a tribunal claim, worked out by rule."""

    last_day: date
    months: int
    extended: bool  # by Acas early conciliation
    paused_since: date | None  # conciliation has started and no certificate date is known


# Kinds of dispute a client can choose, with the wording used in the case title.
INTAKE_MATTERS = {
    "unpaid": "Unpaid money",
    "goods": "Faulty or missing goods",
    "services": "Poor or unfinished work",
    "ended": "Contract ended early",
    "dismissed": "Dismissal",
    "other": "Contract dispute",
}


class IntakeAnswers(BaseModel):
    """What a client tells the firm on the public form."""

    model_config = ConfigDict(str_strip_whitespace=True)

    matter: Literal["unpaid", "goods", "services", "ended", "dismissed", "other"]
    counterparty: str = Field(min_length=1, max_length=150)
    agreed: str = Field(min_length=1, max_length=5000)
    went_wrong: str = Field(min_length=1, max_length=5000)
    breach_date: date | None = None
    # Only when the matter is "dismissed"
    employment_started: date | None = None
    acas_from: date | None = None
    acas_to: date | None = None
    cost: str = Field(default="", max_length=2000)
    contacted: str = Field(default="", max_length=2000)
    client_name: str = Field(min_length=1, max_length=200)
    contact_name: str = Field(min_length=1, max_length=200)
    contact_email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    contact_phone: str = Field(default="", max_length=40)
    understood: Literal[True]  # not advice, and not yet a client of the firm

    @field_validator("breach_date", "employment_started", "acas_from", "acas_to")
    @classmethod
    def _not_in_future(cls, v: date | None, info: ValidationInfo) -> date | None:
        # Someone working their notice has a last day that hasn't come yet.
        on_notice = info.field_name == "breach_date" and info.data.get("matter") == "dismissed"
        if v and v > date.today() and not on_notice:
            raise ValueError("can't be in the future")
        return v

    @model_validator(mode="after")
    def _dates_in_order(self):
        _check_employment_dates(self, self.matter == "dismissed")
        return self


class IntakeReceipt(BaseModel):
    reference: str


class IntakeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    reference: str
    contact_name: str
    contact_email: str
    contact_phone: str
    submitted_at: datetime


class JudgmentCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: str = Field(min_length=1, max_length=300, description="Find Case Law link or neutral citation")
    quote: str = Field(min_length=20, max_length=2000)  # long enough to mean something
    note: str = Field(default="", max_length=1000)


class JudgmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    title: str
    citation: str
    court: str
    decided: date | None
    quote: str
    note: str
    paragraph: str  # blank if the quote runs across paragraphs
    paragraph_id: str
    verified: bool
    checked_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    content_type: str
    page_count: int
    uploaded_at: datetime


class DocumentText(DocumentOut):
    text: str


# ---------- Value and cost ----------


class ClaimValueIn(BaseModel):
    """The solicitor's figures, in pounds. Never filled in by the model."""

    # Contract: the amount claimed. Dismissal: pay and benefits lost, after new earnings.
    amount: Decimal = Field(ge=0, le=10_000_000, decimal_places=2)
    # What the firm expects to charge to take it to a hearing, if known
    own_costs: Decimal | None = Field(default=None, ge=0, le=10_000_000, decimal_places=2)
    is_debt: bool = False  # contract only: a fixed price that wasn't paid
    # Dismissal only
    weekly_pay: Decimal | None = Field(default=None, gt=0, le=100_000, decimal_places=2)
    age: int | None = Field(default=None, ge=13, le=100)  # when employment ended


class MoneyLine(BaseModel):
    label: str
    low: float
    high: float  # same as low unless it is a range
    note: str = ""


class Outcome(BaseModel):
    """What the client would be left with, or out of pocket by, after a trial."""

    result: Literal["win", "lose"]
    low: float
    high: float


class ValueEstimate(BaseModel):
    """Arithmetic on the solicitor's figures and published amounts. Says nothing about the odds."""

    worth: float
    track: Literal["small", "fast", "intermediate", "multi", "tribunal"]
    worth_lines: list[MoneyLine]  # how `worth` is made up, if it has parts
    cost_lines: list[MoneyLine]
    outcomes: list[Outcome]  # empty if part of the sum isn't known
    notes: list[str]
    rates_checked: date


class ClaimValueOut(BaseModel):
    amount: float
    own_costs: float | None
    is_debt: bool
    weekly_pay: float | None
    age: int | None
    updated_at: datetime
    estimate: ValueEstimate


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    client_name: str
    counterparty: str
    description: str
    claim_type: ClaimType = "contract"
    breach_date: date | None
    employment_started: date | None = None
    acas_from: date | None = None
    acas_to: date | None = None
    time_limit: TimeLimit | None = None  # tribunal claims only
    status: str
    created_at: datetime
    documents: list[DocumentOut] = []
    triage_band: TriageBand | None = None
    judgments: list[JudgmentOut] = []
    value: ClaimValueOut | None = None  # once the solicitor has entered the figures
    intake: IntakeOut | None = None  # set if the client sent it through the public form


# ---------- Structured fact extraction (the LLM's output contract) ----------


class Element(str, Enum):
    """Elements a claimant must evidence. Each claim type uses its own (services/claims.py)."""

    CONTRACT_FORMED = "contract_formed"
    TERMS_IDENTIFIED = "terms_identified"
    BREACH = "breach"
    LOSS = "loss"
    CAUSATION = "causation"
    EMPLOYMENT = "employment"
    SERVICE = "service"
    DISMISSAL = "dismissal"
    UNFAIRNESS = "unfairness"
    PRE_ACTION = "pre_action"


ELEMENT_LABELS = {
    Element.CONTRACT_FORMED: "Contract formed",
    Element.TERMS_IDENTIFIED: "Terms identified",
    Element.BREACH: "Breach",
    Element.LOSS: "Loss",
    Element.CAUSATION: "Causation",
    Element.EMPLOYMENT: "Employee status",
    Element.SERVICE: "Length of service",
    Element.DISMISSAL: "Dismissal",
    Element.UNFAIRNESS: "Unfairness",
    Element.PRE_ACTION: "Pre-action steps",
}


class SourceRef(BaseModel):
    """Where in the uploaded material a fact came from. Every fact must carry one."""

    document_id: int
    quote: str = Field(description="Short verbatim quote from the document supporting the fact")


class ExtractedFact(BaseModel):
    statement: str
    element: Element
    stance: Literal["supports", "undermines"] = Field(
        description="'undermines' if the fact helps the other side on this element, such as a "
        "denial or another explanation for the loss; otherwise 'supports'"
    )
    source: SourceRef
    date: str | None = Field(default=None, description="ISO date if the fact has one")

    @model_validator(mode="before")
    @classmethod
    def _stance_for_older_facts(cls, data):
        # Facts saved before stance existed. The field stays required in the schema the
        # model is given, so a new extraction always has to choose.
        if isinstance(data, dict) and "stance" not in data:
            return {**data, "stance": "supports"}
        return data


class LegalIssue(BaseModel):
    issue: str = Field(description="How the provision may bear on this case, in one or two sentences")
    provision_id: str = Field(description="The id attribute of a provided <provision>, verbatim")
    quote: str = Field(description="Short verbatim quote from that provision's text")


class ExtractedFacts(BaseModel):
    parties: list[str]
    facts: list[ExtractedFact]
    legal_issues: list[LegalIssue] = Field(
        description="Issues raised by the provided provisions only; empty if none are relevant"
    )
    open_questions: list[str] = Field(
        description="Facts a solicitor would need to confirm that the documents do not answer"
    )


# ---------- Readiness score ----------


class ElementScore(BaseModel):
    element: Element
    status: Literal["supported", "weak", "missing"]
    fact_count: int
    weight: float


class TriageReason(BaseModel):
    # shown: evidence for the claim; gap: something missing; against: helps the other side
    kind: Literal["shown", "gap", "against"]
    text: str


class Triage(BaseModel):
    """How well the claim is evidenced so far. A band with reasons, never a win percentage."""

    band: TriageBand
    evidenced: int  # claim elements with a verified quote from an uploaded document
    total: int
    reasons: list[TriageReason]


class ReadinessReport(BaseModel):
    score: int = Field(ge=0, le=100)
    elements: list[ElementScore]
    flags: list[str]
    missing: list[Element]
    # Facts left out of the score because their quote was not found in the source.
    excluded_facts: int = 0
    # Verified facts left out because they help the other side.
    adverse_facts: int = 0
    # None on assessments run before triage existed; they keep the result that was reviewed.
    triage: Triage | None = None


# ---------- Legal sources ----------


class ProvisionRef(BaseModel):
    id: str
    citation: str
    title: str
    url: str
    via: Literal["search", "meaning", "rule"] = Field(
        description="'search' if found by keywords, 'meaning' if added by embeddings, "
        "'rule' if applied by a fixed check"
    )
    score: float | None = None


class ProvisionOut(BaseModel):
    id: str
    act: str
    section: str
    citation: str
    title: str
    url: str
    text: str


class ProvisionHit(BaseModel):
    id: str
    citation: str
    title: str
    url: str
    score: float
    text: str
    matched: list[str] = []  # query terms (stemmed, after expansion) found in this provision


class QueryExpansion(BaseModel):
    matched: str  # the everyday phrase found in the query
    terms: str  # statutory terms it adds to the search


class Verification(BaseModel):
    """Results of checking the model's output against its sources."""

    unverified_quotes: list[str] = []
    unverified_citations: list[str] = []


# ---------- Review ----------


class AssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    facts: ExtractedFacts
    readiness: ReadinessReport
    sources: list[ProvisionRef]
    verification: Verification
    model: str
    review_status: str
    reviewer_note: str
    created_at: datetime
    reviewed_at: datetime | None


class ReviewDecision(BaseModel):
    decision: Literal["approved", "rejected", "amended"]
    note: str = ""
