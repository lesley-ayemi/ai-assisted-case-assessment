from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db as db_module
from app.config import settings
from app.db import normalise_url
from app.models import Case
from app.seed import seed_demo


def _session():
    engine = create_engine("sqlite://")
    db_module.Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def test_seed_adds_demo_cases_once(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "stub")
    db = _session()
    assert seed_demo(db) == 4
    statuses = {c.title: c.status for c in db.query(Case)}
    assert statuses == {
        "Unpaid catering for product launch": "intake",
        "Unpaid scaffolding hire": "reviewed",
        "Resigned after pay cut": "awaiting_review",
        "Cracked quartz worktops": "awaiting_review",
    }
    worktops = db.query(Case).filter_by(title="Cracked quartz worktops").one()
    assert len(worktops.documents) == 3 and worktops.assessments[0].model == "stub"
    assert seed_demo(db) == 0  # never seeds a database that already has cases


def test_seed_never_calls_the_model(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "anthropic")
    db = _session()
    assert seed_demo(db) == 4
    assert all(not c.assessments and c.status == "intake" for c in db.query(Case))


def test_postgres_urls_get_the_psycopg_driver():
    assert normalise_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalise_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalise_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalise_url("sqlite:///./dev.db") == "sqlite:///./dev.db"
