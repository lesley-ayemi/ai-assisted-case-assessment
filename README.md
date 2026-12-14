# CaseIQ: AI-Assisted Case Assessment

[![CI](https://github.com/lesley-ayemi/ai-assisted-case-assessment/actions/workflows/ci.yml/badge.svg)](https://github.com/lesley-ayemi/ai-assisted-case-assessment/actions/workflows/ci.yml)

> Working name. Product naming is set in `backend/app/config.py` and `NEXT_PUBLIC_PRODUCT_NAME`.

A portfolio demo of an AI workflow for **solicitors in England and Wales** handling **contract disputes** and **unfair dismissal** claims. A solicitor creates a case and uploads documents. The system extracts facts with verbatim source quotes, retrieves relevant statutory provisions from legislation.gov.uk, scores how completely the evidence covers each element of the claim, flags time limits, and queues the result for human review.

**It does not predict outcomes and does not give legal advice.** All data is fictional.

**Live demo: [caseiq-snop.onrender.com](https://caseiq-snop.onrender.com)** (free hosting: the first visit after a quiet spell takes about a minute to wake up, and anything you add is cleared when the service restarts).

![Case page: parties, limitation timeline, summary figures and the evidence-readiness breakdown](docs/screenshots/case.png)

| | |
|---|---|
| ![Document viewer with the passages that facts quote highlighted](docs/screenshots/document-viewer.png) | ![Legislation search showing the statutory terms a plain-English query was widened with](docs/screenshots/legislation.png) |
| **Document viewer:** the passages that facts quote, highlighted in the source | **Legislation search:** everyday words widened with statutory terms |
| ![Case list with a stage strip that filters by intake, awaiting review and reviewed](docs/screenshots/cases.png) | ![First page of the PDF assessment report](docs/screenshots/report.png) |
| **Case list:** cases by workflow stage | **PDF report:** for the solicitor's file |

Screenshots were captured in stub mode (no API key), so the facts are whole lines of the documents tagged by keyword rather than model output. Regenerate them with `cd frontend && SCREENSHOTS=1 npx playwright test screenshots`.

## What it shows

| Capability | Where |
|---|---|
| Structured LLM output with Pydantic validation | `backend/app/services/extraction.py` |
| Hallucination check: every quote must appear verbatim in its cited document, and facts that fail don't count toward the score | `unverified_quotes()` |
| Legal RAG: hybrid retrieval over 76 statutory provisions: BM25 with lay-to-legal query expansion, plus embeddings from a small model that runs on the server | `backend/app/services/legal_search.py`, `embeddings.py` |
| Citation check: every statutory citation must be a retrieved provision and quote it verbatim | `unverified_citations()` |
| Solicitor-led case law: a judgment is added only if the quote appears in it word for word on [Find Case Law](https://caselaw.nationalarchives.gov.uk) | `backend/app/services/caselaw.py` |
| Public client intake form (`/intake`): questions and documents in, a reference number out, with size, file and hourly limits | `backend/app/routers/intake.py`, `frontend/src/app/intake/` |
| Merit triage band (weak / unclear / promising) with reasons, set by a fixed rule and never shown as a percentage. Facts that help the other side are listed against it and never raise it | `backend/app/services/triage.py` |
| Explainable, deterministic evidence-readiness score (not a win probability) | `backend/app/services/readiness.py` |
| Two claim types, each with its own elements, weights, statutes and prompt wording: breach of contract and unfair dismissal | `backend/app/services/claims.py` |
| Date rules in code: six years for contract; for dismissal, the 2026 and 2027 changes to the time limit and qualifying service, and time added by Acas conciliation | `backend/app/services/deadlines.py` |
| Value and cost panel: court track, fees, costs at stake and tribunal awards, worked out in code from the solicitor's figures | `backend/app/services/value.py` |
| Human-in-the-loop review with audit trail | `POST /cases/{id}/assessments/{id}/review` |
| PDF assessment report: review status, verification marks, sources and attribution | `backend/app/services/report.py` |
| Evaluation suite: offline retrieval metrics plus full-pipeline checks | `evals/` |
| Playwright end-to-end test: intake, upload, assessment, PDF download, review | `frontend/e2e/` |

## Architecture

```
Next.js (TypeScript, Tailwind)  ──►  FastAPI  ──►  PostgreSQL (SQLite for local dev)
                                        │
                                        ├─► PyMuPDF (PDF text extraction)
                                        ├─► BM25 + embeddings ◄── data/legislation/sections.json
                                        │                           (legislation.gov.uk, OGL v3.0)
                                        └─► Claude API (structured facts + cited legal issues)
```

### How legal retrieval works

1. `scripts/ingest_legislation.py` fetches 76 sections from eight Acts (Limitation Act 1980, Sale of Goods Act 1979, Supply of Goods and Services Act 1982, Late Payment of Commercial Debts (Interest) Act 1998, Unfair Contract Terms Act 1977, Misrepresentation Act 1967, Contracts (Rights of Third Parties) Act 1999, Employment Rights Act 1996) through the legislation.gov.uk XML API, and saves the parsed text to `backend/data/legislation/sections.json`.
2. For each case, eight provisions are retrieved, from the statutes for that kind of claim only. The first six come from BM25. The client's description leads the search, and the uploaded documents are a secondary signal (weighted rank fusion), because document boilerplate drowns out the signal when everything goes into one query.
3. Clients describe problems in everyday words ("cracked", "unpaid invoice") while statutes use legal terms ("satisfactory quality", "qualifying debt"). A small, readable expansion table bridges the gap.
4. Embeddings fill the other two places (and any BM25 leaves empty) with the sections closest in meaning that aren't already there. Each sentence of the description is compared separately, so one telling sentence isn't lost in a long account. The model is an 8-bit all-MiniLM-L6-v2 kept in `backend/data/embeddings/`, so no text leaves the server. After changing the corpus, run `scripts/embed_legislation.py`.
5. The model receives the provisions and may cite only those, by ID, with a verbatim quote. Every citation is checked against the statute text, and the UI marks each one verified or not.
6. Provisions behind the date rules are always listed, whatever the search finds: Limitation Act 1980 s.5 for contract, and Employment Rights Act 1996 ss.108 and 111 for dismissal.

The app labels each provision with how it was found: by keywords, by meaning, or by the date rules. The Legislation search page uses keywords only, because it shows which words matched.

### Unfair dismissal rules

Everything depends on the date employment ended. The rules below come from the Employment Rights Act 1996 as amended by the Employment Rights Act 2025, and were checked against legislation.gov.uk and Acas in December 2026.

| Employment ended | Time limit (s.111) | Service usually needed (s.108) |
|---|---|---|
| Before 1 October 2026 | three months less a day | two years |
| 1 October to 31 December 2026 | six months less a day | two years |
| From 1 January 2027 | six months less a day | six months |

- Acas early conciliation pauses the time limit (s.207B). If no certificate date is known, the app says the limit is paused rather than guessing a date.
- Too little service holds the triage band at "unclear" and doesn't reject the case, because automatically unfair reasons such as whistleblowing need no minimum.
- The date is a prompt for a solicitor to check. The app doesn't work out notice that should have been given (s.97), or decide whether a late claim could be allowed.
- Only ordinary unfair dismissal has its own elements. Discrimination, unpaid wages and redundancy pay aren't covered.

**Not validated against real outcomes.** The plan was to compare the triage band with [CLC-UKET](https://arxiv.org/abs/2409.08098), a dataset of employment tribunal decisions. Access is limited to university researchers with ethical approval, so that hasn't been done. The band reports how much of a claim is documented, and nothing here shows that it tracks who wins.

### Value and cost

The solicitor enters the amount claimed (or pay, age and losses for a dismissal) and, if known, the firm's own costs. Code does the rest from published amounts, checked on 14 December 2026:

| Amount claimed | Usual track (CPR 26.9) | Costs the loser pays after a trial |
|---|---|---|
| Up to £10,000 | small claims | a small fixed sum for starting the claim (CPR 27.14) |
| Up to £25,000 | fast | fixed: PD 45 Table 12 |
| Up to £100,000 | intermediate | fixed: PD 45 Table 14, for a one-day trial |
| More | multi-track | not fixed, so no total is shown |

- Court fees come from [EX50](https://www.gov.uk/government/publications/fees-in-the-civil-and-family-courts-main-fees-ex50/civil-court-fees-ex50) and the fixed costs from [Practice Direction 45](https://www.justice.gov.uk/courts/procedure-rules/civil/rules/part45-fixed-costs/practice-direction-45-fixed-costs).
- A fast track debt is put in complexity band 1 and other money claims in band 3. On the intermediate track a debt is band 1 and anything else is shown as a range from band 2 to band 3. The court or the parties can choose another band.
- Dismissals get the basic award (s.119, with the weekly pay limit for the date employment ended) and the loss entered as the compensatory award. That is held to the s.124 cap only where employment ended before 1 January 2027, when the cap is abolished.
- The amounts are constants in `value.py`. Award limits change each April, and court fees and fixed costs change from time to time, so they need checking.
- The panel shows what winning or losing would leave, side by side. It doesn't weigh them, because the app has no basis for saying how likely either is.

### PDF report

Each assessment exports as an A4 PDF for the solicitor's file (`GET /cases/{id}/assessments/{id}/report.pdf`, or **Download PDF report** on the case page). It shows the review status prominently (a draft can't pass as approved, and every page after the first repeats it), four headline figures, the limitation deadline and time left, the readiness breakdown with points that add up to the score, every fact and citation marked verified or not, the questions for the solicitor, the review record (with sign-off lines while still a draft), and the provisions considered with Open Government Licence attribution.

See [`docs/sample-report.pdf`](docs/sample-report.pdf). It is illustrative: the facts were written by hand for eval case 04, not produced by the model. One deliberately fabricated quote shows how an unverified fact is flagged and left out of the score (Causation stays "missing").

Rendering uses PyMuPDF's HTML-to-PDF Story API, so no extra dependency is needed. The layout avoids CSS background fills, because Story repaints them onto later pages.

## Running locally

You need Python 3.11+ and Node 20.19+ (or 22+). Docker is optional.

### 1. Backend

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp .env.example .env
```

Edit `backend/.env`:

- **Database:** with no Postgres, comment out the Postgres `DATABASE_URL` and uncomment `DATABASE_URL=sqlite:///./dev.db`. To use Postgres, run `docker compose up -d db` and keep the default line.
- **Extraction:** pick one.
  - With an API key, set `ANTHROPIC_API_KEY`. Each assessment costs some API credit.
  - Without one, uncomment `LLM_PROVIDER=stub`. A keyword matcher quotes lines of the documents instead of a model, and the case page shows a "Stub mode" notice. It's for trying the workflow, not real analysis.

```bash
.venv/bin/uvicorn app.main:app --reload
```

To check it's running, open http://localhost:8000/health. API docs are at http://localhost:8000/docs.

To refresh the legislation corpus: `.venv/bin/python scripts/ingest_legislation.py`

### 2. Frontend (second terminal)

```bash
cd frontend
cp .env.example .env.local
npm install && npm run dev
```

Open http://localhost:3000 for the landing page, and click **Open the demo** for the case list.

### 3. Try it

The 25 fictional cases in `evals/cases/` make ready-made test data: each folder has a `case.json` (title, parties, breach date, description) and the documents to upload.

1. **Create a case:** click **New case**, then **Use sample case** to fill in the details from `evals/cases/04-defective-worktops/case.json` (or type them yourself).
2. **Upload documents:** upload the three `.txt` files from that folder, one at a time.
3. **Run the assessment.** Check:
   - the merit triage band, with a reason for each claim element
   - the readiness score and the six claim elements
   - the extracted facts, each with its source quote
   - **Relevant legislation**, with each citation marked verified or not
   - **Provisions considered**, where Limitation Act s.5 should say "applied by the date rules"
4. **Download PDF report:** it should show a "DRAFT: NOT YET REVIEWED" banner.
5. **Review it:** add a note and click **Approve with amendments**. Download the PDF again and the banner should have changed.
6. **Back on Cases:** the case should show as "reviewed".
7. **Legislation page:** try the example searches, or describe a problem in plain words.

Other cases worth trying:

- `07-near-limitation` (breach 2021-02-10): a warning that the limitation period expires on 2027-02-10.
- `21-dismissed-without-process` to `25-nine-months-service-2027`: unfair dismissal, covering the date rules above. Choose **Unfair dismissal** as the type of claim.
- `11-description-only`: no documents, so most elements come out missing.

**Troubleshooting**

- **"Could not reach the API" on the case list:** the backend isn't running on port 8000, or `NEXT_PUBLIC_API_URL` in `frontend/.env.local` points somewhere else.
- **Starting again:** stop the backend, delete `backend/dev.db`, and restart it.

## Hosting

The live demo runs on Render's free plan as two web services, described in [`render.yaml`](render.yaml):

- **caseiq-api** (FastAPI): SQLite on the service's own disk, `LLM_PROVIDER=stub` and `DEMO_SEED=true`. The disk is wiped on every restart, so on startup the backend loads four fictional eval cases (one at intake, two awaiting review, one reviewed; one of them is a dismissal) and the demo always has something to show. Seeded cases are assessed only in stub mode, so a restart never spends API credit.
- **caseiq** (Next.js): `NEXT_PUBLIC_API_URL` points at the API, and the API's `CORS_ORIGINS` allows this frontend's address.

The client form at `/intake` is public. `DEMO_SEED=true` also stops it saving contact details, because the demo's case list is open to anyone. Set `CLIENT_IP_HEADER=cf-connecting-ip` on Render so its hourly limit counts visitors rather than the proxy; only name a header your host overwrites, or visitors could fake it.

To use the real model, set `ANTHROPIC_API_KEY` on the API service and remove `LLM_PROVIDER`. For data that survives restarts, set `DATABASE_URL` to a Postgres database: `postgres://` URLs from Render are accepted as they are.

## Tests and evals

```bash
cd backend && .venv/bin/pytest                                  # no API key or database needed
backend/.venv/bin/python evals/run_evals.py --retrieval-only    # offline retrieval eval, free
backend/.venv/bin/python evals/run_evals.py                     # full pipeline; costs API credit
cd frontend && npx playwright install chromium && npm run test:e2e   # browser end-to-end test
```

GitHub Actions runs everything above except the two eval scripts on every push and pull request: ruff and pytest for the backend, then lint, typecheck, a production build and the Playwright tests for the frontend (`.github/workflows/ci.yml`).

### End-to-end test

`frontend/e2e/case-workflow.spec.ts` drives the app in Chromium the way a solicitor would: create a case, upload the three documents from eval case 04, run the assessment, check that facts and statutory citations are marked verified and that Limitation Act s.5 is applied by rule, download the PDF report, approve it with amendments, and confirm the case list shows it as reviewed. Two smaller tests cover rejected uploads and legislation search.

Playwright starts its own backend (fresh SQLite database, port 8010) and frontend (port 3010, built into `.next-e2e`), so it doesn't touch your dev data and can run while `npm run dev` is running. The backend runs with `LLM_PROVIDER=stub`, a deterministic keyword extractor that quotes lines of the documents verbatim, so the test needs no API key and gives the same result every run. The stub does no real analysis: it tests the workflow, and the evals test the model. Assessments it produces are recorded with the model `stub`.

The full eval checks, per case: every quote is traceable to its source, every statutory citation is verified, the expected claim elements are found or correctly marked missing, key facts are mentioned, limitation flags fire, expected provisions are cited, and the readiness score falls in the hand-labelled range.

### Retrieval results

Retrieval doesn't use the LLM, so this runs offline. There are four labelled sets:

- **Cases:** 9 full cases, 13 labels. The expansion table was developed on these.
- **Choose:** 24 one-line questions in a client's words, 25 labels. Used to pick the embedding model and how to combine it.
- **Test:** 24 more, 25 labels. Kept back until the method was chosen.
- **Dismissal:** 5 full cases and 10 one-line questions about losing a job, 16 labels, searched in the Employment Rights Act only.

Expected provisions found in the top 8 (every retriever gets the same number of places):

| Retriever | Cases | Choose | Test | Dismissal |
|---|---|---|---|---|
| **Hybrid (current)** | **11/13** | **14/25** | **10/25** | **14/16** |
| BM25 + expansion | 11/13 | 10/25 | 4/25 | 11/16 |
| BM25 only | 2/13 | 9/25 | 4/25 | 7/16 |
| Embeddings only | 1/13 | 11/25 | 14/25 | 12/16 |

What this shows:

- **The earlier 77% was flattering.** It came from the cases the expansion table was written for. On new wording, keywords with expansion find 4 of 25.
- **Merging the two rankings made the full cases worse.** With reciprocal rank fusion, the cases fell from 10 of 13 in the top 6 to between 1 and 8, depending on the model and weighting. Giving embeddings their own two places kept every case result and still helped on new wording.
- **Embeddings alone do best on the short test questions but worst on full cases,** which is what the app searches with, so keywords still lead.
- **The dismissal figure is easier to get.** Eight places cover nearly half of the 19 employment sections, and the expansion table was written alongside the questions.

Caveats: the samples are small, the labels and questions were written by the same author as the search, and 10 of 25 leaves plenty of room for improvement. Six models were compared on the choose set, and the three small enough for a 512 MB server on the cases too.

`pytest` fails if any set drops more than one label below these figures, if hybrid does worse than keywords on the cases, or if it stops beating them on the test set. CI runs it on every push.

### The eval set

25 fictional England and Wales cases in `evals/cases/` (20 commercial contract disputes and 5 dismissals), each with a `notes` field saying what it tests. Each case has a fixed `as_of` date so the limitation checks don't change from one run to the next.

| Scenario | Cases |
|---|---|
| Strong evidence across most elements | 01, 04, 08, 12, 15, 16 |
| Thin evidence: oral agreement, no documents | 05, 11 |
| Loss asserted but not quantified | 02, 13 |
| Disputed causation or breach | 09, 14 |
| Limitation: expired, close to expiry, breach date unknown | 03, 19 · 07 · 06, 14 |
| Terms that cut against the client: liability cap, contradicting contract | 10, 20 |
| Claimant is the supplier or licensor | 01, 07, 12, 17, 19 |
| Counterparty solvency risk | 18 |
| Dismissal: no process, with time added by Acas | 21 |
| Dismissal: short service but a safety complaint; out of time | 22 · 23 |
| Dismissal: resigned after a pay cut; six months' service under the 2027 rule | 24 · 25 |

`pytest` validates every fixture (documents exist, labels are valid, key phrases appear in the source, provision labels exist in the corpus, and limitation labels match the rules) without calling the model.

## Roadmap

- [x] Case intake, document upload, PDF and text extraction
- [x] Structured fact extraction with source quotes
- [x] Evidence-readiness score and limitation check
- [x] Merit triage band with reasons
- [x] Public client intake form
- [x] Solicitor-led case law with word-for-word quote checks
- [x] Second claim type: unfair dismissal
- [x] Value and cost panel
- [ ] Compare the triage band with real outcomes (CLC-UKET is open to university researchers only)
- [ ] Automatic case law search (needs a computational analysis licence from The National Archives)
- [x] Solicitor review with audit trail
- [x] Eval harness with 25 fictional cases
- [x] Legal RAG over legislation.gov.uk with citation checking and an offline retrieval eval
- [ ] Run the full evals and publish results in this README
- [x] Hybrid retrieval (BM25 + embeddings) compared on the retrieval eval, with 48 more labelled questions
- [x] PDF assessment report export
- [x] Playwright end-to-end test
- [x] Deploy (Render, free plan, with a self-seeding demo database)
- [ ] Record a 2-minute demo video

## Data and licensing

Case material in `evals/cases/` is entirely fictional.

Statutory text in `backend/data/legislation/` contains public sector information from legislation.gov.uk, licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). It is the latest revised text on the retrieval date recorded in the file, and may not include amendments legislation.gov.uk has yet to incorporate. No judgments are stored: the National Archives' Find Case Law needs a separate licence for computational use, so the app keeps only quotes a solicitor adds, used under the [Open Justice Licence v2.0](https://caselaw.nationalarchives.gov.uk/open-justice-licence).

The embedding model in `backend/data/embeddings/` is all-MiniLM-L6-v2, licensed under Apache 2.0.
