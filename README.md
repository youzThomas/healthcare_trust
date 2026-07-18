# Facility Trust Desk - data cleaning workflow

This repository contains a local-first, dependency-free cleaning pipeline for the India healthcare facility CSV. It turns the raw export into a stable one-row-per-facility file, quarantines records that cannot safely enter the clean layer, and writes a machine-readable audit report.

The workflow deliberately stops before capability scoring. Its job is to make the raw data safe and traceable for the later ICU/NICU/Emergency evidence pipeline.

## Fast start

1. Install Python 3.10 or newer.
2. Put the event CSV at `data/raw/facilities_raw.csv` (do not commit it).
3. Run:

```bash
make clean-data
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

Read [the cleaning workflow](docs/DATA_CLEANING_WORKFLOW.md) before changing a rule. Remote handoff steps are in [the handoff checklist](docs/HANDOFF_CHECKLIST.md).

The checked-in default requires `source = kie`, as recommended for the stable MVP. To retain other sources later, set `required_source` to `null` in a reviewed config change and increment `rules_version`.

## Important interpretation rule

Every source field is a claim or extracted statement, not verified clinical truth. Missing data means “unavailable in this dataset,” not “the facility lacks the capability.” The clean layer preserves original evidence text; lower-cased text is used only for search.
