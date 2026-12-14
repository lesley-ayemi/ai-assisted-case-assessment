"""What differs between the kinds of claim: elements, weights, statutes and prompt wording.

Everything else (quote checks, scoring, triage, review) is shared. To add a claim type, add its
rules here, its time limits in deadlines.py and its Acts in scripts/ingest_legislation.py.
"""

from dataclasses import dataclass

from app.schemas import ClaimType, Element

LIMITATION_PROVISION_ID = "ukpga/1980/58/section/5"


@dataclass(frozen=True)
class ClaimRules:
    label: str
    phrase: str  # completes "each element of ..."
    date_label: str  # what Case.breach_date means for this claim
    # Share of the readiness score each element carries. Adds up to 1.
    weights: dict[Element, float]
    # The elements of the claim itself. Pre-action steps are procedure, so they don't count.
    claim_elements: tuple[Element, ...]
    # Without evidence of these there is no claim to bring, however much else is documented.
    essential: tuple[Element, ...]
    acts: frozenset[str]  # statutes searched for this claim
    rule_provisions: tuple[str, ...]  # always applied, by the date checks
    prompt_subject: str
    prompt_elements: str
    prompt_adverse: str


CLAIMS: dict[ClaimType, ClaimRules] = {
    "contract": ClaimRules(
        label="Contract dispute",
        phrase="a breach of contract claim",
        date_label="Date of alleged breach",
        weights={
            Element.CONTRACT_FORMED: 0.20,
            Element.TERMS_IDENTIFIED: 0.15,
            Element.BREACH: 0.25,
            Element.LOSS: 0.20,
            Element.CAUSATION: 0.10,
            Element.PRE_ACTION: 0.10,
        },
        claim_elements=(
            Element.CONTRACT_FORMED,
            Element.TERMS_IDENTIFIED,
            Element.BREACH,
            Element.LOSS,
            Element.CAUSATION,
        ),
        essential=(Element.CONTRACT_FORMED, Element.BREACH),
        acts=frozenset({
            "Limitation Act 1980",
            "Sale of Goods Act 1979",
            "Supply of Goods and Services Act 1982",
            "Late Payment of Commercial Debts (Interest) Act 1998",
            "Unfair Contract Terms Act 1977",
            "Misrepresentation Act 1967",
            "Contracts (Rights of Third Parties) Act 1999",
        }),
        rule_provisions=(LIMITATION_PROVISION_ID,),
        prompt_subject="a contract dispute",
        prompt_elements="""\
- Tag each fact with the claim element it evidences: contract_formed, terms_identified,
  breach, loss, causation, or pre_action (letters before claim, pre-action correspondence).
  What the contract says (price, quality, deadlines) is terms_identified, not breach or loss.""",
        prompt_adverse="a denial, a set-off, or their claim that the client caused the\n  problem.",
    ),
    "unfair_dismissal": ClaimRules(
        label="Unfair dismissal",
        phrase="an unfair dismissal claim",
        date_label="Date employment ended",
        weights={
            Element.EMPLOYMENT: 0.15,
            Element.SERVICE: 0.15,
            Element.DISMISSAL: 0.20,
            Element.UNFAIRNESS: 0.25,
            Element.LOSS: 0.15,
            Element.PRE_ACTION: 0.10,
        },
        claim_elements=(
            Element.EMPLOYMENT,
            Element.SERVICE,
            Element.DISMISSAL,
            Element.UNFAIRNESS,
            Element.LOSS,
        ),
        essential=(Element.DISMISSAL, Element.UNFAIRNESS),
        acts=frozenset({"Employment Rights Act 1996"}),
        rule_provisions=("ukpga/1996/18/section/111", "ukpga/1996/18/section/108"),
        prompt_subject="a possible unfair dismissal claim by an employee",
        prompt_elements="""\
- Tag each fact with the claim element it evidences, using only these:
  employment (the client was an employee, not self-employed or an agency worker);
  service (when they started, or how long they had worked there);
  dismissal (the employer ended the job, or the client resigned because of its conduct);
  unfairness (no fair reason, or an unfair process: no warning, investigation, meeting or
  appeal, or others treated differently for the same thing);
  loss (pay, notice pay and benefits lost, and efforts to find other work);
  pre_action (an appeal, a grievance, or contact with Acas).""",
        prompt_adverse=(
            "evidence of misconduct, warnings or a\n  fair process, a denial that the client was an"
            " employee, or a claim that they resigned."
        ),
    ),
}
