"""Deterministic stand-in for the LLM extractor, used for end-to-end tests and keyless demos.

Enabled only with LLM_PROVIDER=stub. It tags verbatim lines of the material by keyword, so
every quote passes verification; it does no real analysis. Assessments it produces record
the model as "stub".
"""

import re

from app.schemas import ClaimType, Element, ExtractedFact, ExtractedFacts, LegalIssue, SourceRef
from app.services.claims import CLAIMS
from app.services.legal_search import Provision

STUB_MODEL = "stub"
MAX_FACTS_PER_ELEMENT = 3
MAX_QUOTE_CHARS = 200


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# First match wins, so the more specific patterns come first.
CONTRACT_PATTERNS: list[tuple[Element, re.Pattern[str]]] = [
    (Element.TERMS_IDENTIFIED, _rx(r"\bshall\b|\bmay (reject|terminate)|^(price|contract sum)\b")),
    (Element.LOSS, _rx(r"£\s?\d")),
    (Element.PRE_ACTION, _rx(r"letter before|reject|notice|demand")),
    (Element.CAUSATION, _rx(r"because|caused|due to|as a result|fault")),
    (Element.BREACH, _rx(r"fail|defect|crack|unpaid|not paid|refus|late|will not")),
    (Element.TERMS_IDENTIFIED, _rx(r"\bshall\b|\bmust\b|clause|\bterms?\b")),
    (Element.CONTRACT_FORMED, _rx(r"agreement|contract|purchase order|signed|ordered")),
]

# The other side denying the claim or blaming the client. Only looked for in documents.
ADVERSE = _rx(r"\bwe (deny|dispute|do not accept)\b|\byour (handling|fault)\b")

DISMISSAL_PATTERNS: list[tuple[Element, re.Pattern[str]]] = [
    (Element.LOSS, _rx(r"£\s?\d")),
    (Element.PRE_ACTION, _rx(r"\bacas\b|\bappeal|grievance")),
    (Element.SERVICE, _rx(r"start date|\bsince \w+ ?\d{4}|years'? service|continuous(ly)? employ|\bstarted (work|on)\b")),
    (Element.UNFAIRNESS, _rx(
        r"no (warning|investigation|meeting|hearing|reason)|without (a |any )?(warning|meeting|hearing|investigation)"
        r"|not (told|asked|allowed|given)|never (told|asked|warned)"
    )),
    (Element.DISMISSAL, _rx(r"dismiss|sacked|terminat|employment (will )?end|redundan|last day|resign")),
    (Element.EMPLOYMENT, _rx(r"employee|employer|contract of employment|job title|payslip|\bemployed\b")),
]
DISMISSAL_ADVERSE = _rx(
    r"\bwe (are satisfied|deny|do not accept)\b|self-employed|\b(final|first) written warning\b|you (chose|decided) to resign"
)

# (patterns, the other side's words, the element a bare denial disputes)
BY_CLAIM = {
    "contract": (CONTRACT_PATTERNS, ADVERSE, Element.BREACH),
    "unfair_dismissal": (DISMISSAL_PATTERNS, DISMISSAL_ADVERSE, Element.UNFAIRNESS),
}


def _lines(text: str) -> list[str]:
    # Split into lines and sentences, but not after an initial ("Signed: A. Marsh").
    parts = re.split(r"\n+|(?<!\b[A-Z][.])(?<=[.!?])\s+", text)
    return [p.strip()[:MAX_QUOTE_CHARS] for p in parts if len(p.strip()) > 8]


def extract_facts(
    description: str,
    documents: list[tuple[int, str, str]],
    provisions: list[Provision] | None = None,
    claim_type: ClaimType = "contract",
) -> ExtractedFacts:
    patterns, adverse_words, disputed = BY_CLAIM[claim_type]
    counts = dict.fromkeys(CLAIMS[claim_type].weights, 0)
    facts: list[ExtractedFact] = []
    for doc_id, text in [(0, description), *((d, t) for d, _, t in documents)]:
        for line in _lines(text):
            element = next((e for e, rx in patterns if rx.search(line)), None)
            adverse = doc_id != 0 and adverse_words.search(line) is not None
            if adverse:
                element = element or disputed
            elif element is None or counts[element] >= MAX_FACTS_PER_ELEMENT:
                continue
            else:
                counts[element] += 1
            facts.append(ExtractedFact(
                statement=line, element=element, stance="undermines" if adverse else "supports",
                source=SourceRef(document_id=doc_id, quote=line),
            ))

    issues = [
        LegalIssue(
            issue=f"Retrieved by automatic search: check whether {p.title.lower()} applies.",
            provision_id=p.id,
            quote=" ".join(p.text.split()[:12]),
        )
        for p in (provisions or [])[:2]
    ]
    questions = [
        f"No evidence found for {e.value.replace('_', ' ')}: ask the client."
        for e, n in counts.items() if n == 0
    ]
    return ExtractedFacts(
        parties=[], facts=facts, legal_issues=issues,
        open_questions=questions or ["Confirm the facts above against the original documents."],
    )
