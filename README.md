# Facility Trust Desk - data cleaning workflow

This repository contains a local-first, dependency-free cleaning pipeline for the India healthcare facility CSV. It turns the raw export into a stable one-row-per-facility file, quarantines records that cannot safely enter the clean layer, and writes a machine-readable audit report.

The workflow deliberately stops before capability scoring. Its job is to make the raw data safe and traceable for the later ICU/NICU/Emergency evidence pipeline.

## Fast start

1. Install Python 3.10 or newer.
2. Put the event CSV at `data/raw/facilities_raw.csv` (do not commit it).
3. Run:

```bash
make clean-data
make demo-sample
make test
```

If the file must stay elsewhere, pass its path without moving it:

```bash
make clean-data INPUT="/path/to/New_Query_2026_07_18_13_34_36.csv"
```

Generated files appear in `data/processed/`:

- `clean_facilities.csv`: one row per accepted facility UUID.
- `rejected_rows.csv`: invalid, out-of-scope, and duplicate rows with explicit reasons.
- `duplicate_rows.csv`: duplicate UUID audit showing the retained and quarantined records.
- `cleaning_report.json`: row counts, rule version, quality counts, and file hashes.
- `demo_sample_15.csv`: 5 real ICU, 5 NICU, and 5 Emergency records with exact evidence.
- `demo_sample_report.json`: sample counts, rules/input/output hashes, and provenance note.

Start with [the plain-language cleaning summary](docs/PLAIN_LANGUAGE_CLEANING_SUMMARY.md) for a non-technical overview and [the repository architecture](docs/ARCHITECTURE.md) for component boundaries. Read [the cleaning workflow](docs/DATA_CLEANING_WORKFLOW.md) before changing a rule, and use [the handoff checklist](docs/HANDOFF_CHECKLIST.md) for remote collaboration.

The checked-in default requires `source = kie`, as recommended for the stable MVP. To retain other sources later, set `required_source` to `null` in a reviewed config change and increment `rules_version`.

The demo sampler is controlled by `config/demo_sample_rules.json`. It never asks an AI to invent rows: it deterministically selects distinct facilities from the clean layer and records the exact field and quote that matched each category.

## Important interpretation rule

Every source field is a claim or extracted statement, not verified clinical truth. Missing data means “unavailable in this dataset,” not “the facility lacks the capability.” The clean layer preserves original evidence text; lower-cased text is used only for search.
