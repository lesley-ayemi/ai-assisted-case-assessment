from datetime import date, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TriageBand = Literal["weak", "unclear", "promising"]

# ---------- Case intake ----------


class CaseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    client_name: str = Field(min_length=1, max_length=200)
    counterparty: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    breach_date: date | None = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    content_type: str
    page_count: int
    uploaded_at: datetime


class DocumentText(DocumentOut):
    text: str


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    client_name: str
    counterparty: str
    description: str
    breach_date: date | None
    status: str
    created_at: datetime
    documents: list[DocumentOut] = []
    triage_band: TriageBand | None = None


# ---------- Structured fact extraction (the LLM's output contract) ----------


class Element(str, Enum):
    """Elements a claimant must evidence in a breach-of-contract claim."""

    CONTRACT_FORMED = "contract_formed"
    TERMS_IDENTIFIED = "terms_identified"
    BREACH = "breach"
    LOSS = "loss"
    CAUSATION = "causation"
    PRE_ACTION = "pre_action"


ELEMENT_LABELS = {
    Element.CONTRACT_FORMED: "Contract formed",
    Element.TERMS_IDENTIFIED: "Terms identified",
    Element.BREACH: "Breach",
    Element.LOSS: "Loss",
    Element.CAUSATION: "Causation",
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
    via: Literal["search", "rule"] = Field(
        description="'search' if retrieved for this case, 'rule' if applied by a fixed check"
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
