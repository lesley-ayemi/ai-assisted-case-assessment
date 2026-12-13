"""Merit triage band: "weak", "unclear" or "promising", with the reasons for it.

A fixed rule, not a model's opinion and never a percentage. It counts how many elements of
the claim are backed by a verified quote from an uploaded document. It says how well the
claim is evidenced so far. Facts that help the other side never raise the band: they are listed
as reasons against, for a solicitor to weigh.
"""

from collections.abc import Collection
from datetime import date

from app.schemas import ELEMENT_LABELS, Element, ExtractedFacts, Triage, TriageReason
from app.services.readiness import LIMITATION_CITATION, LIMITATION_YEARS, _add_years

# The elements of the claim itself. Pre-action steps are procedure, so they don't count.
CLAIM_ELEMENTS = (
    Element.CONTRACT_FORMED,
    Element.TERMS_IDENTIFIED,
    Element.BREACH,
    Element.LOSS,
    Element.CAUSATION,
)
# Without evidence of these there is no claim to bring, however much else is documented.
ESSENTIAL = (Element.CONTRACT_FORMED, Element.BREACH)

PROMISING_AT_LEAST = 4
WEAK_AT_MOST = 2

CLIENT_ACCOUNT_ID = 0  # document_id of facts taken from the client's own description


def triage_claim(
    extracted: ExtractedFacts,
    breach_date: date | None,
    today: date | None = None,
    unverified_quotes: Collection[str] = (),
) -> Triage:
    today = today or date.today()
    unverified = set(unverified_quotes)
    documented = dict.fromkeys(CLAIM_ELEMENTS, 0)
    client_only = dict.fromkeys(CLAIM_ELEMENTS, 0)
    adverse = dict.fromkeys(CLAIM_ELEMENTS, 0)
    for fact in extracted.facts:
        if fact.element not in documented or fact.source.quote in unverified:
            continue
        if fact.stance == "undermines":
            counts = adverse
        elif fact.source.document_id == CLIENT_ACCOUNT_ID:
            counts = client_only
        else:
            counts = documented
        counts[fact.element] += 1

    reasons: list[TriageReason] = []
    for element in CLAIM_ELEMENTS:
        label, n = ELEMENT_LABELS[element], documented[element]
        if n:
            text = f"{label}: {n} verified {'quote' if n == 1 else 'quotes'} from the documents"
        elif client_only[element]:
            text = f"{label}: only the client's account, nothing in the documents"
        else:
            text = f"{label}: no verified evidence"
        reasons.append(TriageReason(kind="shown" if n else "gap", text=text))
        if against := adverse[element]:
            quotes = "1 verified quote helps" if against == 1 else f"{against} verified quotes help"
            reasons.append(TriageReason(kind="against", text=f"{label}: {quotes} the other side"))

    evidenced = sum(n > 0 for n in documented.values())
    if evidenced <= WEAK_AT_MOST:
        band = "weak"
    elif evidenced >= PROMISING_AT_LEAST and all(documented[e] for e in ESSENTIAL):
        band = "promising"
    else:
        band = "unclear"

    # Limitation can hold a case back from "promising", whatever the evidence.
    limitation = None
    if breach_date is None:
        limitation = f"Breach date unknown, so limitation can't be checked ({LIMITATION_CITATION})"
    elif today >= _add_years(breach_date, LIMITATION_YEARS):
        limitation = f"Limitation period appears to have expired ({LIMITATION_CITATION})"
    if limitation:
        reasons.append(TriageReason(kind="gap" if breach_date is None else "against", text=limitation))
        if band == "promising":
            band = "unclear"

    return Triage(band=band, evidenced=evidenced, total=len(CLAIM_ELEMENTS), reasons=reasons)
