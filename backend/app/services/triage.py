"""Merit triage band: "weak", "unclear" or "promising", with the reasons for it.

A fixed rule, not a model's opinion and never a percentage. It counts how many elements of
the claim are backed by a verified quote from an uploaded document. It says how well the
claim is evidenced so far. Facts that help the other side never raise the band: they are listed
as reasons against, for a solicitor to weigh.
"""

from collections.abc import Collection
from datetime import date

from app.schemas import ELEMENT_LABELS, ClaimType, ExtractedFacts, Triage, TriageReason
from app.services.claims import CLAIMS
from app.services.deadlines import EmploymentDates, date_checks

PROMISING_AT_LEAST = 4
WEAK_AT_MOST = 2

CLIENT_ACCOUNT_ID = 0  # document_id of facts taken from the client's own description


def triage_claim(
    extracted: ExtractedFacts,
    breach_date: date | None,
    today: date | None = None,
    unverified_quotes: Collection[str] = (),
    claim_type: ClaimType = "contract",
    dates: EmploymentDates | None = None,
) -> Triage:
    today = today or date.today()
    elements = CLAIMS[claim_type].claim_elements
    essential = CLAIMS[claim_type].essential
    unverified = set(unverified_quotes)
    documented = dict.fromkeys(elements, 0)
    client_only = dict.fromkeys(elements, 0)
    adverse = dict.fromkeys(elements, 0)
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
    for element in elements:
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
    elif evidenced >= PROMISING_AT_LEAST and all(documented[e] for e in essential):
        band = "promising"
    else:
        band = "unclear"

    # Dates can hold a case back from "promising", whatever the evidence.
    for check in date_checks(claim_type, breach_date, today, dates):
        if check.kind == "warning":
            continue
        reasons.append(TriageReason(kind=check.kind, text=check.reason))
        if band == "promising":
            band = "unclear"

    return Triage(band=band, evidenced=evidenced, total=len(elements), reasons=reasons)
