"""Database tables.

Statutory provisions are read from data/legislation/sections.json rather than the
database, so the test suite runs on SQLite with no setup.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Date, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.schemas import ClaimValueIn, ClaimValueOut, TimeLimit
from app.services.deadlines import EmploymentDates, tribunal_limit
from app.services.value import estimate_value


def _now() -> datetime:
    return datetime.now(UTC)


class Case(Base):
    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    client_name: Mapped[str] = mapped_column(String(200))
    counterparty: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    breach_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="intake")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    documents: Mapped[list["Document"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    assessments: Mapped[list["Assessment"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )

    claim: Mapped["ClaimDetails | None"] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    claim_value: Mapped["ClaimValue | None"] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    judgments: Mapped[list["CaseJudgment"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="CaseJudgment.id"
    )
    intake: Mapped["Intake | None"] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )

    @property
    def claim_type(self) -> str:
        return self.claim.claim_type if self.claim else "contract"

    @property
    def employment_started(self) -> date | None:
        return self.claim and self.claim.employment_started

    @property
    def acas_from(self) -> date | None:
        return self.claim and self.claim.acas_from

    @property
    def acas_to(self) -> date | None:
        return self.claim and self.claim.acas_to

    @property
    def employment_dates(self) -> EmploymentDates:
        return EmploymentDates(self.employment_started, self.acas_from, self.acas_to)

    @property
    def time_limit(self) -> TimeLimit | None:
        if self.claim_type != "unfair_dismissal" or self.breach_date is None:
            return None
        return tribunal_limit(self.breach_date, self.employment_dates)

    @property
    def value(self) -> ClaimValueOut | None:
        """The solicitor's figures with the estimate, worked out afresh from the case's dates."""
        if self.claim_value is None:
            return None
        figures = self.claim_value.figures
        return ClaimValueOut(
            **figures.model_dump(),
            updated_at=self.claim_value.updated_at,
            estimate=estimate_value(self.claim_type, figures, self.employment_started, self.breach_date),
        )

    @property
    def triage_band(self) -> str | None:
        """Band from the latest assessment, unless the solicitor rejected that assessment."""
        latest = max(self.assessments, key=lambda a: a.id, default=None)
        if latest is None or latest.review_status == "rejected":
            return None
        return (latest.readiness.get("triage") or {}).get("band")


class ClaimDetails(Base):
    """Kind of claim and its own dates. Contract cases have no row, so older cases still work."""

    __tablename__ = "claim_details"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), unique=True)
    claim_type: Mapped[str] = mapped_column(String(32))
    employment_started: Mapped[date | None] = mapped_column(Date, nullable=True)
    acas_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    acas_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    case: Mapped[Case] = relationship(back_populates="claim")


def _pounds(pence: int | None) -> Decimal | None:
    return None if pence is None else Decimal(pence) / 100


def _to_pence(pounds: Decimal | None) -> int | None:
    return None if pounds is None else int(pounds * 100)


class ClaimValue(Base):
    """The solicitor's figures for the value and cost panel. Money is stored in pence."""

    __tablename__ = "claim_values"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), unique=True)
    amount_pence: Mapped[int]
    own_costs_pence: Mapped[int | None]
    is_debt: Mapped[bool] = mapped_column(default=False)
    weekly_pay_pence: Mapped[int | None]
    age: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    case: Mapped[Case] = relationship(back_populates="claim_value")

    @property
    def figures(self) -> ClaimValueIn:
        return ClaimValueIn(
            amount=_pounds(self.amount_pence), own_costs=_pounds(self.own_costs_pence),
            is_debt=self.is_debt, weekly_pay=_pounds(self.weekly_pay_pence), age=self.age,
        )

    @figures.setter
    def figures(self, v: ClaimValueIn) -> None:
        self.amount_pence, self.own_costs_pence = _to_pence(v.amount), _to_pence(v.own_costs)
        self.weekly_pay_pence = _to_pence(v.weekly_pay)
        self.is_debt, self.age = v.is_debt, v.age
        self.updated_at = _now()


class Intake(Base):
    """Contact details for a case a client sent in through the public form."""

    __tablename__ = "intakes"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), unique=True)
    reference: Mapped[str] = mapped_column(String(16), unique=True)
    contact_name: Mapped[str] = mapped_column(String(200), default="")
    contact_email: Mapped[str] = mapped_column(String(254), default="")
    contact_phone: Mapped[str] = mapped_column(String(40), default="")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    case: Mapped[Case] = relationship(back_populates="intake")


class CaseJudgment(Base):
    """A judgment the solicitor added. Only the quote is kept, never the judgment's text."""

    __tablename__ = "case_judgments"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    uri: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(Text)
    citation: Mapped[str] = mapped_column(String(100), default="")
    court: Mapped[str] = mapped_column(String(200), default="")
    decided: Mapped[date | None] = mapped_column(Date, nullable=True)
    quote: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, default="")
    paragraph: Mapped[str] = mapped_column(String(40), default="")
    paragraph_id: Mapped[str] = mapped_column(String(80), default="")
    verified: Mapped[bool] = mapped_column(default=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    case: Mapped[Case] = relationship(back_populates="judgments")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text, default="")
    page_count: Mapped[int] = mapped_column(default=0)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    case: Mapped[Case] = relationship(back_populates="documents")


class Assessment(Base):
    """An AI-generated assessment plus the solicitor's review decision (the audit trail)."""

    __tablename__ = "assessments"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    facts: Mapped[dict] = mapped_column(JSON)
    readiness: Mapped[dict] = mapped_column(JSON)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    verification: Mapped[dict] = mapped_column(JSON, default=dict)
    model: Mapped[str] = mapped_column(String(64))
    review_status: Mapped[str] = mapped_column(String(16), default="pending")
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    case: Mapped[Case] = relationship(back_populates="assessments")
