# Remote handoff checklist

Before running or modifying the workflow, read `docs/ARCHITECTURE.md` for component ownership, data flow, and extension boundaries.

## What to share

- Repository commit or archive.
- Exact command used.
- `cleaning_report.json` (small and safe to share internally).
- The raw CSV through an approved private channel, never Git.
- Any deviations from `config/cleaning_rules.json`.

## Receiver steps

1. Confirm Python 3.10+ is available.
2. Put the raw file at `data/raw/facilities_raw.csv` or set `INPUT` explicitly.
3. Run `make test`.
4. Run `make clean-data`.
5. Open `data/processed/cleaning_report.json` and confirm:
   - `accounting_check` is true.
   - The input SHA-256 matches the sender’s report.
   - Rejection and duplicate counts are understood.
   - The eligibility funnel matches the agreed source policy.
6. Spot-check at least one accepted facility, one invalid fragment, one duplicate UUID, and one suspicious coordinate.
7. Run `scripts/validate_clean_output.py` using the command in the cleaning workflow.
8. Run `make demo-sample` and confirm the report contains 5 ICU, 5 NICU, 5 Emergency, and 15 unique facility IDs.

## Change notation for remote work

Use this compact note in each cleaning pull request or handoff message:

```text
Rule version:
Input SHA-256:
Reason for change:
Rows before / clean / quarantined:
Quality flags affected:
Tests added or changed:
Known limitations:
Next owner/action:
```

## Ownership boundary

- Cleaning owner: schema, quarantine rules, list parsing, numeric normalization, coordinate flags, reproducibility report.
- Analysis owner: ICU/NICU/Emergency term sets, evidence extraction, missing evidence, contradictions, trust scoring.
- Demo-sample owner: category vocabulary, sample balance, exact evidence quotes, and selection-rule versioning.
- App owner: filters, ranking display, evidence detail, and persisted reviewer decisions.

Do not place scoring logic in the cleaning script. This boundary lets teammates work independently without changing the clean-data contract.

## Known MVP limitations

- UUID shape is checked, but the ID is not verified against an external registry.
- India bounds are deliberately coarse and should not be used for distance calculations.
- Invalid JSON list text is preserved as one item; manual review may be needed.
- The first duplicate UUID wins. Conflicting duplicates are quarantined and require a deliberate merge policy later.
- No source URL is fetched or independently verified.
