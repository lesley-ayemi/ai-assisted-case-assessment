from datetime import date

import pytest

from app.schemas import Element, ExtractedFact, ExtractedFacts, SourceRef
from app.services.triage import triage_claim

TODAY = date(2026, 12, 1)
BREACH = date(2025, 6, 30)
C, T, B, L, K = (Element.CONTRACT_FORMED, Element.TERMS_IDENTIFIED, Element.BREACH,
                 Element.LOSS, Element.CAUSATION)


def facts(*elements, doc=1, stance="supports"):
    return ExtractedFacts(
        parties=[], legal_issues=[], open_questions=[],
        facts=[ExtractedFact(statement=e.value, element=e, stance=stance,
                             source=SourceRef(document_id=doc, quote=f"{e.value} {doc}" + ("" if stance == "supports" else " no")))
               for e in elements],
    )


@pytest.mark.parametrize(
    ("elements", "band"),
    [
        ((), "weak"),
        ((C, B), "weak"),
        ((C, T, B), "unclear"),
        ((C, T, B, L), "promising"),
        ((C, T, B, L, K), "promising"),
        ((C, T, L, K), "unclear"),  # four elements, but nothing shows a breach
        ((T, B, L, K), "unclear"),  # four elements, but nothing shows a contract
        ((C, B, Element.PRE_ACTION), "weak"),  # pre-action steps don't count
        ((B, B, B, B), "weak"),  # many facts on one element are still one element
    ],
)
def test_band_follows_the_number_of_evidenced_elements(elements, band):
    assert triage_claim(facts(*elements), BREACH, TODAY).band == band


def test_clients_own_account_is_not_evidence():
    t = triage_claim(facts(C, T, B, L, K, doc=0), BREACH, TODAY)
    assert (t.band, t.evidenced) == ("weak", 0)
    assert "Breach: only the client's account, nothing in the documents" in [r.text for r in t.reasons]


def test_unverified_quotes_cannot_raise_the_band():
    f = facts(C, T, B, L)
    assert triage_claim(f, BREACH, TODAY).band == "promising"
    t = triage_claim(f, BREACH, TODAY, unverified_quotes=["breach 1"])
    assert (t.band, t.evidenced) == ("unclear", 3)


@pytest.mark.parametrize(
    ("breach", "band"),
    [(None, "unclear"), (date(2020, 12, 1), "unclear"), (date(2020, 12, 2), "promising")],
)
def test_limitation_caps_a_well_evidenced_claim(breach, band):
    t = triage_claim(facts(C, T, B, L, K), breach, TODAY)
    assert t.band == band
    assert any("s.5" in r.text for r in t.reasons) == (band == "unclear")


def test_reasons_cover_every_element_and_give_no_percentage():
    t = triage_claim(facts(C, B, B), BREACH, TODAY)
    assert [r.kind for r in t.reasons] == ["shown", "gap", "shown", "gap", "gap"]
    assert t.reasons[2].text == "Breach: 2 verified quotes from the documents"
    assert "%" not in t.model_dump_json()


def test_facts_that_help_the_other_side_never_raise_the_band():
    claim = facts(C, B, L)
    claim.facts += facts(T, K, K, stance="undermines").facts
    t = triage_claim(claim, BREACH, TODAY)
    assert (t.band, t.evidenced) == ("unclear", 3)
    assert [r.text for r in t.reasons if r.kind == "against"] == [
        "Terms identified: 1 verified quote helps the other side",
        "Causation: 2 verified quotes help the other side",
    ]


def test_unverified_adverse_facts_are_not_listed():
    t = triage_claim(facts(K, stance="undermines"), BREACH, TODAY, unverified_quotes=["causation 1 no"])
    assert all(r.kind == "gap" for r in t.reasons)
