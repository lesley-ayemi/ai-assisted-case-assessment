from datetime import date

from app.schemas import Element, ExtractedFact, ExtractedFacts, SourceRef
from app.services.claims import CLAIMS
from app.services.readiness import limitation_flags, score_readiness


def fact(element: Element) -> ExtractedFact:
    return ExtractedFact(
        statement="x", element=element, source=SourceRef(document_id=0, quote="x")
    )


def test_empty_facts_score_zero():
    report = score_readiness(ExtractedFacts(parties=[], facts=[], legal_issues=[], open_questions=[]), None)
    assert report.score == 0
    assert set(report.missing) == set(CLAIMS["contract"].weights)


def test_fully_supported_scores_100():
    facts = [fact(e) for e in Element for _ in range(2)]
    report = score_readiness(
        ExtractedFacts(parties=[], facts=facts, legal_issues=[], open_questions=[]),
        breach_date=date(2025, 1, 1),
        today=date(2026, 1, 1),
    )
    assert report.score == 100
    assert report.flags == []


def test_single_fact_is_weak_half_credit():
    report = score_readiness(
        ExtractedFacts(parties=[], facts=[fact(Element.BREACH)], legal_issues=[], open_questions=[]), None
    )
    breach = next(e for e in report.elements if e.element == Element.BREACH)
    assert breach.status == "weak"
    assert report.score == round(0.25 * 0.5 * 100)


def test_limitation_expired():
    flags = limitation_flags(date(2019, 3, 1), today=date(2026, 1, 1))
    assert "expired" in flags[0]


def test_limitation_close_to_expiry():
    flags = limitation_flags(date(2020, 4, 1), today=date(2026, 1, 1))
    assert "expires on 2026-04-01" in flags[0]


def test_limitation_unknown_breach_date():
    assert "unknown" in limitation_flags(None, today=date(2026, 1, 1))[0]


def test_unverified_facts_do_not_count():
    good = fact(Element.CAUSATION)
    fabricated = ExtractedFact(
        statement="Supplier admitted fault", element=Element.CAUSATION,
        source=SourceRef(document_id=1, quote="we accept it was our fault"),
    )
    facts = ExtractedFacts(parties=[], facts=[good, fabricated], legal_issues=[], open_questions=[])

    trusted = score_readiness(facts, None, unverified_quotes=[])
    checked = score_readiness(facts, None, unverified_quotes=["we accept it was our fault"])

    causation = next(e for e in checked.elements if e.element == Element.CAUSATION)
    assert causation.status == "weak" and causation.fact_count == 1
    assert checked.excluded_facts == 1 and trusted.excluded_facts == 0
    assert checked.score < trusted.score


def test_facts_that_help_the_other_side_do_not_count():
    adverse = fact(Element.CAUSATION).model_copy(update={"stance": "undermines"})
    facts = ExtractedFacts(parties=[], facts=[adverse], legal_issues=[], open_questions=[])
    report = score_readiness(facts, None)
    assert report.score == 0 and report.adverse_facts == 1
    assert Element.CAUSATION in report.missing


def test_stance_is_required_of_the_model_but_optional_in_saved_facts():
    assert "stance" in ExtractedFact.model_json_schema()["required"]
    saved = {"statement": "x", "element": "breach", "source": {"document_id": 0, "quote": "x"}}
    assert ExtractedFact.model_validate(saved).stance == "supports"
