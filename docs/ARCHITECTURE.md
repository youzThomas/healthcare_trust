# Repository architecture

## Purpose

This repository is the reproducible data-preparation foundation for Facility Trust Desk. It currently owns two responsibilities:

1. Convert the raw healthcare export into an auditable, one-row-per-facility clean layer.
2. Produce a small, evidence-backed demo fixture containing 5 ICU, 5 NICU, and 5 Emergency facilities.

It does not yet implement capability trust scoring, an API, a frontend, or persisted planner reviews. Those are downstream layers and should consume the clean-data contract instead of reimplementing cleaning.

## System flow

```text
Raw healthcare CSV
        |
        v
+-----------------------------+
| Cleaning pipeline           |
| - validate 51-column schema |
| - check row eligibility     |
| - quarantine duplicate IDs  |
| - normalize scalar/list data|
| - flag coordinate problems  |
| - preserve evidence wording |
+--------------+--------------+
               |
       +-------+-------------------+
       |                           |
       v                           v
clean_facilities.csv       rejected_rows.csv
                           duplicate_rows.csv
                           cleaning_report.json
       |
       v
+-----------------------------+
| Balanced demo sampler       |
| - versioned category terms  |
| - deterministic ranking     |
| - exclusive category slots  |
| - exact evidence quotes     |
| - documented exclusions     |
+--------------+--------------+
               |
               v
       demo_sample_15.csv
       demo_sample_report.json
```

## Directory responsibilities

```text
healthcare_trust/
|-- config/
|   |-- cleaning_rules.json       Cleaning behavior and schema policy
|   `-- demo_sample_rules.json    ICU/NICU/Emergency terms and exclusions
|
|-- src/healthcare_trust/
|   |-- cleaning.py               Core cleaning domain logic
|   `-- demo_sample.py            Balanced evidence-sample logic
|
|-- scripts/
|   |-- clean_facilities.py       Thin cleaning command-line entry point
|   |-- build_demo_sample.py      Thin sample command-line entry point
|   `-- validate_clean_output.py  Independent clean-output validator
|
|-- data/
|   |-- raw/                      Private input; never committed
|   |-- processed/                Reproducible generated outputs
|   `-- reports/                  Reserved for additional local reports
|
|-- tests/
|   |-- test_cleaning.py          Unit and integration cleaning tests
|   `-- test_demo_sample.py       Boundary and balanced-selection tests
|
|-- docs/
|   |-- ARCHITECTURE.md           This ownership and system overview
|   |-- DATA_CLEANING_WORKFLOW.md Detailed cleaning contract
|   `-- HANDOFF_CHECKLIST.md      Remote teammate runbook
|
|-- Makefile                      Stable human-facing commands
|-- DATA_PROVENANCE.md            Input origin and sharing constraints
`-- README.md                     Entry point and fast start
```

## Architectural principles

### Configuration is the shared policy

Behavior that teammates may need to review or tune belongs in `config/`. A policy change must increment the relevant `rules_version`, rerun the tests, regenerate the affected report, and include a short handoff note.

### Domain logic lives under `src/`

Reusable transformation and selection logic belongs in the package under `src/healthcare_trust/`. Files under `scripts/` should remain thin command-line adapters. This makes the same implementation callable from local development, tests, jobs, or a future API.

### Raw, clean, and analytical claims remain separate

- Raw layer: the supplied 51-column export, unchanged and privately stored.
- Clean layer: normalized records plus quality flags; no clinical conclusions.
- Analysis layer: future ICU/NICU/Emergency evidence extraction and trust scoring.
- Application layer: future search, ranking, facility details, and planner reviews.

Missing data in the clean layer means unavailable evidence, not absence of a healthcare capability.

### Evidence is never replaced by a derived label

Original descriptions and list items are preserved. `searchable_text`, category matches, and future scores are derived helpers. A downstream interface should show the exact source field and quote behind a claim.

### Every excluded row is accountable

Cleaning does not silently discard records. Invalid, out-of-policy, and duplicate rows are written to quarantine artifacts with reason codes. Reports include hashes and an accounting check so a teammate can reproduce the same result from the same input and rule versions.

### Generated data remains local

The raw CSV and generated row-level outputs are ignored by Git because redistribution rights are not confirmed. Share them only through an approved private channel. Code, configuration, documentation, and tests are safe to version separately.

## Component contracts

### Cleaning input

- A CSV containing the required 51 raw columns.
- Current stable policy requires `organization_type = facility`, a UUID-shaped ID, a nonempty name, and `source = kie`.

### Cleaning output

- `clean_facilities.csv`: the fixed 28-column clean-data contract.
- `rejected_rows.csv`: source row, reason codes, and serialized raw record.
- `duplicate_rows.csv`: retained and duplicate row references.
- `cleaning_report.json`: versions, hashes, counts, missingness, flags, and row accounting.

### Demo-sample input and output

- Input: validated `clean_facilities.csv`.
- Output: `demo_sample_15.csv` with five distinct records per category.
- Selection metadata: category, rank, selection score, matched terms, and exact evidence quotes.
- Audit: `demo_sample_report.json` records input/rules/output hashes and manual exclusions.

The selection score orders candidates for the fixture. It is not a clinical trust score or probability.

## Commands and dependency order

```text
make test
    |
make clean-data
    |
validate_clean_output.py
    |
make demo-sample
```

`demo-sample` depends on a valid clean output. If the raw input or cleaning rules change, regenerate and validate the clean layer before regenerating the sample.

## Team ownership boundaries

| Area | Owns | Must not own |
|---|---|---|
| Cleaning | Schema, normalization, quarantine, quality flags, reproducibility | ICU/NICU/Emergency scores |
| Demo sample | Category vocabulary, balance, evidence quotes, fixture exclusions | Clinical verification |
| Future analysis | Claims, supporting/missing evidence, contradictions, trust explanations | Raw-data mutation |
| Future API | Read models, filtering, facility detail, review persistence | Duplicate cleaning logic |
| Future app | Planner workflow and evidence presentation | Hidden scoring or data rewriting |

## Intended extension architecture

```text
clean_facilities
       |
       v
capability_analysis
       |
       +-------------------+
       |                   |
       v                   v
read-only search API   review-decision store
       |                   |
       +---------+---------+
                 v
         Facility Trust Desk app
```

Recommended future tables or artifacts:

- `capability_analysis`: one row per facility and capability with exact evidence, missing signals, contradictions, score components, and rule version.
- `review_decisions`: append-only planner decisions, notes, overrides, reviewer identity, and timestamps.

Future scoring should remain deterministic and explainable first. An LLM may help extract or summarize evidence later, but it should not directly generate an unexplained trust score.

## Change procedure

Before handing off an architectural or contract change:

1. Identify the owning layer.
2. Update the appropriate versioned configuration or domain module.
3. Add or update tests.
4. Regenerate and validate the affected artifacts.
5. Record input hash, rule version, counts, limitations, and next owner using the handoff template.
6. Do not commit raw or generated row-level healthcare data without confirmed permission.
