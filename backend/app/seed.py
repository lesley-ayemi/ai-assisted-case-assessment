"""Demo data for a hosted instance: four fictional eval cases, loaded into an empty database.

Enabled with DEMO_SEED=true. On a host with a throwaway disk (such as a free web service using
SQLite) the database starts empty after every restart, so the demo always has something to show.
Assessments are only run in stub mode, so a restart never spends API credit.
"""

import json
import logging
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Case, ClaimDetails, ClaimValue, Document, Intake
from app.routers.cases import review_assessment, run_assessment
from app.schemas import ClaimValueIn, ReviewDecision
from app.services.documents import extract_text

log = logging.getLogger(__name__)

EVAL_CASES = Path(__file__).resolve().parents[2] / "evals" / "cases"

# (eval case folder, run an assessment, review decision to record)
DEMO_CASES = [
    ("11-description-only", False, None),
    ("07-near-limitation", True, ("approved", "Checked against the hire agreement and final invoice.")),
    ("24-resigned-after-pay-cut", True, None),
    ("04-defective-worktops", True, None),
]
# Figures a solicitor might have entered. The firm's own costs are invented.
DEMO_VALUES = {
    "07-near-limitation": ClaimValueIn(amount=26_300, is_debt=True, own_costs=14_000),
    "24-resigned-after-pay-cut": ClaimValueIn(amount=9_500, weekly_pay="615.38", age=44, own_costs=8_000),
    "04-defective-worktops": ClaimValueIn(amount=18_500, own_costs=15_000),
}
# Shown as sent in by the client. The contact is fictional.
FROM_CLIENT_FORM = "11-description-only"


def seed_demo(db: Session, cases_dir: Path = EVAL_CASES) -> int:
    """Add the demo cases if the database has none. Returns how many were added."""
    if db.query(Case).count():
        return 0
    if not cases_dir.is_dir():
        log.warning("Demo seed skipped: %s not found", cases_dir)
        return 0

    added = 0
    for folder, assess, review in DEMO_CASES:
        path = cases_dir / folder
        spec = json.loads((path / "case.json").read_text())
        case = Case(
            title=spec["title"],
            client_name=spec["client_name"],
            counterparty=spec["counterparty"],
            description=spec["description"],
            breach_date=date.fromisoformat(spec["breach_date"]) if spec.get("breach_date") else None,
        )
        if claim_type := spec.get("claim_type"):
            dates = {
                k: date.fromisoformat(spec[k])
                for k in ("employment_started", "acas_from", "acas_to") if spec.get(k)
            }
            case.claim = ClaimDetails(claim_type=claim_type, **dates)
        if figures := DEMO_VALUES.get(folder):
            case.claim_value = ClaimValue(figures=figures)
        if folder == FROM_CLIENT_FORM:
            case.intake = Intake(
                reference="CQ-DEMX2345", contact_name="Sofia Marsh", contact_email="sofia@saffronandsage.example"
            )
        for name in spec["documents"]:
            text, pages = extract_text((path / name).read_bytes(), "text/plain", name)
            case.documents.append(Document(filename=name, content_type="text/plain", text=text, page_count=pages))
        db.add(case)
        db.commit()
        added += 1

        if assess and settings.llm_provider == "stub":
            assessment = run_assessment(case.id, db)
            if review:
                decision, note = review
                review_assessment(case.id, assessment.id, ReviewDecision(decision=decision, note=note), db)
    log.info("Demo seed: added %d cases", added)
    return added
