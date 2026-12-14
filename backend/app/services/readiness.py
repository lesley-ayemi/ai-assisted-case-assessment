"""Evidence-readiness score.

Deliberately deterministic and explainable: it measures how well the extracted facts
cover each element of the claim (weights are in claims.py). It is NOT a prediction of outcome.
"""

from collections.abc import Collection
from datetime import date

from app.schemas import ClaimType, Element, ElementScore, ExtractedFacts, ReadinessReport
from app.services.claims import CLAIMS
from app.services.deadlines import EmploymentDates, date_checks

# One supporting fact counts as "weak"; two or more independent ones as "supported".
SUPPORTED_THRESHOLD = 2

# Share of an element's weight each status earns.
CREDIT = {"supported": 1.0, "weak": 0.5, "missing": 0.0}


def limitation_flags(breach_date: date | None, today: date) -> list[str]:
    return [c.flag for c in date_checks("contract", breach_date, today)]


def score_readiness(
    extracted: ExtractedFacts,
    breach_date: date | None,
    today: date | None = None,
    unverified_quotes: Collection[str] = (),
    claim_type: ClaimType = "contract",
    dates: EmploymentDates | None = None,
) -> ReadinessReport:
    """Score evidence coverage. Facts whose quote failed verification don't count, so a
    hallucinated fact can never raise the score. Nor do facts that help the other side."""
    today = today or date.today()
    unverified = set(unverified_quotes)
    counts = {e: 0 for e in Element}
    excluded = adverse = 0
    for fact in extracted.facts:
        if fact.source.quote in unverified:
            excluded += 1
            continue
        if fact.stance == "undermines":
            adverse += 1
            continue
        counts[fact.element] += 1

    elements: list[ElementScore] = []
    total = 0.0
    for element, weight in CLAIMS[claim_type].weights.items():
        n = counts[element]
        status = "supported" if n >= SUPPORTED_THRESHOLD else "weak" if n == 1 else "missing"
        total += weight * CREDIT[status]
        elements.append(ElementScore(element=element, status=status, fact_count=n, weight=weight))

    return ReadinessReport(
        score=round(total * 100),
        elements=elements,
        flags=[c.flag for c in date_checks(claim_type, breach_date, today, dates)],
        missing=[e.element for e in elements if e.status == "missing"],
        excluded_facts=excluded,
        adverse_facts=adverse,
    )
