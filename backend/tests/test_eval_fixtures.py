"""Sanity-check the hand-labelled eval cases so a typo can't silently break the eval."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.schemas import Element
from app.services.legal_search import (
    PROVISIONS_PER_CASE,
    load_provisions,
    search_case,
    search_hybrid,
)
from app.services.readiness import LIMITATION_PROVISION_ID, limitation_flags

EVALS = Path(__file__).resolve().parents[2] / "evals"
CASES_DIR = EVALS / "cases"
CASES = sorted(p for p in CASES_DIR.iterdir() if p.is_dir())
ELEMENTS = {e.value for e in Element}
PROVISION_IDS = {p.id for p in load_provisions()}
KNOWN_EXPECTED_KEYS = {
    "elements_supported",
    "elements_missing",
    "elements_disputed",  # the other side's denial or counter-explanation is in the documents
    "must_mention",
    "flags_should_include",
    "provisions",
    "score_range",
}

# Fewest expected provisions the search may find before the build fails. One below the
# figures measured when this was set (11 of 13, 14 of 25, 10 of 25), as the model's
# arithmetic can differ slightly between processors.
MIN_FOUND = {"cases": 10, "choose": 13, "test": 9}


def load(folder: Path) -> dict:
    return json.loads((folder / "case.json").read_text())


def test_at_least_twenty_cases():
    assert len(CASES) >= 20


def test_case_numbers_are_unique():
    prefixes = [p.name.split("-")[0] for p in CASES]
    assert len(prefixes) == len(set(prefixes))


@pytest.mark.parametrize("folder", CASES, ids=lambda p: p.name)
def test_fixture_is_well_formed(folder: Path):
    spec = load(folder)
    exp = spec["expected"]
    assert set(exp) <= KNOWN_EXPECTED_KEYS, f"unscored keys: {set(exp) - KNOWN_EXPECTED_KEYS}"

    for name in spec["documents"]:
        assert (folder / name).is_file(), f"missing document {name}"
    corpus = spec["description"] + "".join((folder / d).read_text() for d in spec["documents"])

    supported = set(exp.get("elements_supported", []))
    missing = set(exp.get("elements_missing", []))
    named = supported | missing | set(exp.get("elements_disputed", []))
    assert named <= ELEMENTS, f"unknown elements {named - ELEMENTS}"
    assert not supported & missing, f"element both supported and missing: {supported & missing}"

    for phrase in exp.get("must_mention", []):
        assert phrase in corpus, f"'{phrase}' never appears in the source material"

    lo, hi = exp["score_range"]
    assert 0 <= lo < hi <= 100

    for pid in exp.get("provisions", []):
        assert pid in PROVISION_IDS, f"provision {pid} is not in the corpus"
        assert pid != LIMITATION_PROVISION_ID, "limitation is applied by rule, not retrieval"


QUERIES = json.loads((EVALS / "retrieval_queries.json").read_text())


def labelled(name: str) -> list[tuple[str, list[str], list[str]]]:
    if name != "cases":
        return [(text, [], ids) for text, ids in QUERIES[name]]
    specs = [(folder, load(folder)) for folder in CASES]
    return [
        (s["description"], [(f / d).read_text() for d in s["documents"]], s["expected"]["provisions"])
        for f, s in specs
        if s["expected"].get("provisions")
    ]


def found(name: str, search) -> int:
    hits = 0
    for text, docs, expected in labelled(name):
        ranked = {h.provision.id for h in search(text, docs)}
        assert len(ranked) <= PROVISIONS_PER_CASE
        hits += sum(pid in ranked for pid in expected)
    return hits


def test_query_labels_are_well_formed():
    texts = [text for split in ("choose", "test") for text, _ in QUERIES[split]]
    assert len(set(texts)) == len(texts) == 48
    for split in ("choose", "test"):
        for _, ids in QUERIES[split]:
            assert ids and set(ids) <= PROVISION_IDS


@pytest.mark.parametrize("name", MIN_FOUND)
def test_retrieval_recall_does_not_regress(name: str):
    n = found(name, search_hybrid)
    assert n >= MIN_FOUND[name], f"{name}: found {n} expected provisions, need {MIN_FOUND[name]}"


def test_embeddings_still_earn_their_place():
    """With the same number of results, hybrid must not lose to keywords, and must win on new words."""
    def keywords(text, docs):
        return search_case(text, docs, PROVISIONS_PER_CASE)

    assert found("cases", search_hybrid) >= found("cases", keywords)
    assert found("test", search_hybrid) > found("test", keywords)


@pytest.mark.parametrize("folder", CASES, ids=lambda p: p.name)
def test_expected_limitation_flags_match_rules(folder: Path):
    """Limitation flags are deterministic, so the labels can be checked without the model."""
    spec = load(folder)
    breach = date.fromisoformat(spec["breach_date"]) if spec["breach_date"] else None
    flags = limitation_flags(breach, today=date.fromisoformat(spec["as_of"]))
    for expected in spec["expected"].get("flags_should_include", []):
        assert any(expected in f for f in flags), f"'{expected}' not in {flags}"
    if not spec["expected"].get("flags_should_include"):
        assert flags == [], f"unlabelled limitation flag fired: {flags}"
