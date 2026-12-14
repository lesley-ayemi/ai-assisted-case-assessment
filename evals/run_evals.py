"""Evaluate the case assessment pipeline against hand-labelled fictional cases.

Usage (from repo root):
    backend/.venv/bin/python evals/run_evals.py --retrieval-only   # offline, free
    backend/.venv/bin/python evals/run_evals.py                    # full run, calls the model
    backend/.venv/bin/python evals/run_evals.py 02                 # cases starting with "02"

The full run calls the model once per case and costs API credit (needs ANTHROPIC_API_KEY).
Results are written to evals/results/<timestamp>.json so you can track progress over time.
"""

import argparse
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))

from app.services.deadlines import EmploymentDates
from app.services.legal_search import (
    PROVISIONS_PER_CASE,
    search_case,
    search_hybrid,
    search_meaning,
)
from app.services.readiness import score_readiness
from app.services.triage import triage_claim

K = PROVISIONS_PER_CASE


def load_case(folder: Path):
    spec = json.loads((folder / "case.json").read_text())
    docs = [(i + 1, name, (folder / name).read_text()) for i, name in enumerate(spec["documents"])]
    return spec, docs


# ---------- Retrieval (offline) ----------

# Every retriever gets the same number of results, so embeddings can't win just by adding more.
RETRIEVERS = {
    "Hybrid (current)": lambda text, docs, claim: search_hybrid(text, docs, K, claim_type=claim),
    "Keywords + expansion": lambda text, docs, claim: search_case(text, docs, K, claim_type=claim),
    "Keywords only": lambda text, docs, claim: search_case(text, docs, K, expand=False, claim_type=claim),
    "Meaning only": lambda text, docs, claim: search_meaning(text, K, claim),
}


def labelled_sets(folders: list[Path]) -> dict[str, tuple[str, list[tuple[str, str, list[str], list[str]]]]]:
    """Each set's claim type and items: (name, client's words, document texts, expected provision ids)."""
    cases = {"contract": [], "unfair_dismissal": []}
    for folder in folders:
        spec, docs = load_case(folder)
        if expected := spec["expected"].get("provisions"):
            cases[spec.get("claim_type", "contract")].append((folder.name, spec["description"], [t for _, _, t in docs], expected))
    queries = json.loads((ROOT / "retrieval_queries.json").read_text())
    return {
        "cases": ("contract", cases["contract"]),
        **{split: ("contract", [(q, q, [], ids) for q, ids in queries[split]]) for split in ("choose", "test")},
        "dismissal": (
            "unfair_dismissal",
            cases["unfair_dismissal"] + [(q, q, [], ids) for q, ids in queries["dismissal"]],
        ),
    }


def retrieval_metrics(claim_type, items, search) -> dict:
    reciprocal_ranks = []
    misses = []
    for name, text, docs, expected in items:
        ranked = [h.provision.id for h in search(text, docs, claim_type)]
        for pid in expected:
            hit = pid in ranked
            reciprocal_ranks.append(1 / (ranked.index(pid) + 1) if hit else 0.0)
            if not hit:
                misses.append(f"{name}: {pid}")
    total = len(reciprocal_ranks)
    return {
        "labels": total,
        "found": total - len(misses),
        "recall": round((total - len(misses)) / max(total, 1), 3),
        "mrr": round(sum(reciprocal_ranks) / max(total, 1), 3),
        "misses": misses,
    }


def run_retrieval(folders: list[Path]) -> dict:
    sets = labelled_sets(folders)
    results = {
        name: {label: retrieval_metrics(claim, items, search) for label, (claim, items) in sets.items()}
        for name, search in RETRIEVERS.items()
    }
    print(f"Retrieval: expected provisions in the top {K}, and MRR")
    print(f"  {'':<22}" + "".join(f"{label:>18}" for label in sets))
    for name, by_set in results.items():
        cells = (f"{m['found']}/{m['labels']} {m['recall']:>4.0%} {m['mrr']:.2f}" for m in by_set.values())
        print(f"  {name:<22}" + "".join(f"{c:>18}" for c in cells))
    print("  Tune on 'cases' and 'choose' only. 'test' is for reporting.")
    for miss in results["Hybrid (current)"]["cases"]["misses"]:
        print(f"    MISS {miss}")
    return results


# ---------- Full pipeline (calls the model) ----------


def run_case(folder: Path) -> dict:
    from app.services.extraction import (
        extract_facts,
        unverified_citations,
        unverified_quotes,
    )

    spec, docs = load_case(folder)
    exp = spec["expected"]
    claim_type = spec.get("claim_type", "contract")
    provisions = [h.provision for h in search_hybrid(spec["description"], [t for _, _, t in docs], K, claim_type=claim_type)]

    started = time.perf_counter()
    facts = extract_facts(spec["description"], docs, provisions, claim_type)
    elapsed = time.perf_counter() - started

    breach = date.fromisoformat(spec["breach_date"]) if spec.get("breach_date") else None
    bad_quotes = unverified_quotes(facts, spec["description"], docs)
    rules = {
        "today": date.fromisoformat(spec["as_of"]),
        "unverified_quotes": bad_quotes,
        "claim_type": claim_type,
        "dates": EmploymentDates(**{
            k: date.fromisoformat(spec[k2]) if spec.get(k2) else None
            for k, k2 in [("started", "employment_started"), ("acas_from", "acas_from"), ("acas_to", "acas_to")]
        }),
    }
    report = score_readiness(facts, breach, **rules)
    triage = triage_claim(facts, breach, **rules)

    status = {e.element.value: e.status for e in report.elements}
    all_text = " ".join(f.statement + " " + f.source.quote for f in facts.facts)
    bad_citations = unverified_citations(facts, provisions)
    disputed = {f.element.value for f in facts.facts if f.stance == "undermines"}
    cited = {i.provision_id for i in facts.legal_issues}
    lo, hi = exp["score_range"]

    checks = {
        "quotes_verified": not bad_quotes,
        "citations_verified": not bad_citations,
        "score_in_range": lo <= report.score <= hi,
        **{f"found:{e}": status[e] != "missing" for e in exp.get("elements_supported", [])},
        **{f"absent:{e}": status[e] == "missing" for e in exp.get("elements_missing", [])},
        **{f"disputed:{e}": e in disputed for e in exp.get("elements_disputed", [])},
        **{f"mentions:{m}": m in all_text for m in exp.get("must_mention", [])},
        **{
            f"flag:{f}": any(f in flag for flag in report.flags)
            for f in exp.get("flags_should_include", [])
        },
        **{f"cited:{p}": p in cited for p in exp.get("provisions", [])},
    }
    return {
        "case": folder.name,
        "passed": sum(checks.values()),
        "total": len(checks),
        "checks": checks,
        "score": report.score,
        "triage": triage.band,
        "fact_count": len(facts.facts),
        "citation_count": len(facts.legal_issues),
        "unverified_quotes": bad_quotes,
        "unverified_citations": bad_citations,
        "seconds": round(elapsed, 1),
    }


def run_full(folders: list[Path]) -> list[dict]:
    results = []
    for folder in folders:
        r = run_case(folder)
        results.append(r)
        print(f"{r['case']:<32} {r['passed']}/{r['total']} checks  score={r['score']:>3}  {r['triage']:<9}  {r['seconds']}s")
        for name, ok in r["checks"].items():
            if not ok:
                print(f"    FAIL {name}")

    passed = sum(r["passed"] for r in results)
    total = sum(r["total"] for r in results)
    facts = sum(r["fact_count"] for r in results)
    bad_q = sum(len(r["unverified_quotes"]) for r in results)
    cites = sum(r["citation_count"] for r in results)
    bad_c = sum(len(r["unverified_citations"]) for r in results)
    print(f"\nOverall: {passed}/{total} checks ({passed / max(total, 1):.0%})")
    print(f"Quote verification: {facts - bad_q}/{facts} facts traceable to source")
    print(f"Citation verification: {cites - bad_c}/{cites} citations verified against statute text")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("prefix", nargs="?", default="", help="only run cases whose folder starts with this")
    parser.add_argument("--retrieval-only", action="store_true", help="offline retrieval eval, no API calls")
    args = parser.parse_args()

    folders = sorted(p for p in (ROOT / "cases").iterdir() if p.is_dir() and p.name.startswith(args.prefix))
    output = {"retrieval": run_retrieval(folders)}
    if not args.retrieval_only:
        print()
        try:
            output["cases"] = run_full(folders)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.BadRequestError) as e:
            # Account problems (no key, no credit) affect every case: stop with one clear line.
            message = e.body.get("error", {}).get("message", str(e)) if isinstance(e.body, dict) else str(e)
            sys.exit(f"Stopped: the API refused the request ({e.status_code}): {message}")

    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    path = out / f"{datetime.now():%Y%m%d-%H%M%S}{'-retrieval' if args.retrieval_only else ''}.json"
    path.write_text(json.dumps(output, indent=2))
    print(f"Saved {path.relative_to(ROOT.parent)}")


if __name__ == "__main__":
    main()
