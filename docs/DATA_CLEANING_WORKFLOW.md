# Data cleaning workflow

## Scope and contract

This stage converts the 51-column facility export into an auditable clean layer. It does not decide whether a facility truly has ICU, NICU, or emergency capability, and it does not calculate a trust score.

The source fields (`description`, `specialties`, `procedure`, `equipment`, and `capability`) remain claims or extracted statements. The pipeline preserves their original wording in JSON arrays. `searchable_text` is a derived, lower-cased search index only.

## Data flow

```text
raw facilities CSV
  -> schema validation
  -> row eligibility checks
  -> duplicate UUID check
  -> streaming NUL-character removal
  -> scalar/list/coordinate normalization
  -> clean_facilities.csv
  -> rejected_rows.csv + cleaning_report.json
```

The rule file at `config/cleaning_rules.json` is the shared contract. Change a behavior there when possible, increment `rules_version`, rerun tests, and record the change in the pull request or handoff note.

## Row eligibility

A row enters the clean layer only when all of these are true:

1. `unique_id` is a UUID-shaped identifier.
2. `organization_type` is `facility`.
3. `name` is present and is not a null sentinel.
4. The UUID has not already been accepted.
5. If `required_source` is configured, `source` matches it.

No row is silently discarded. Rows failing a rule go to `rejected_rows.csv` with one or more reason codes and the original 51-field row serialized as JSON. Duplicate UUIDs are also quarantined; the first occurrence is kept deterministically.

For the stable MVP, the checked-in config sets `required_source` to `kie`. This is reversible: use a reviewed config version with `required_source: null` to retain otherwise-valid rows from other or missing sources.

## Normalization rules

### Nulls

Configured null tokens become empty values in the clean CSV. This keeps CSV interoperability while JSON list fields use `[]`.

The raw export contains literal NUL bytes inside two facility names. They are removed by a streaming input wrapper before CSV parsing and counted in the audit report. No other text normalization is applied to evidence fields.

### List-like fields

The MVP parses `specialties`, `procedure`, `equipment`, `capability`, and `source_urls`.

- Valid JSON arrays are parsed.
- Empty/null elements are removed.
- Items are deduplicated case-insensitively while the first item’s original casing is preserved.
- Invalid JSON is retained as a one-item list and flagged, not discarded.

### Numeric fields

`numberDoctors` and `capacity` become non-negative integers when possible. Invalid or negative values become empty and receive an explicit data-quality flag. Missing numeric values are not flagged as absence of capability.

### Coordinates

Coordinates receive one status:

- `valid`: both values parse and fall inside the configured India bounding box.
- `suspicious`: both values parse but fall outside that box.
- `missing`: both are unavailable.
- `invalid`: one value is missing or a supplied value cannot be parsed.

Suspicious coordinates are preserved. If the GeoJSON `coordinates` field disagrees with the latitude/longitude columns beyond the configured tolerance, the record receives `coordinate_geometry_mismatch`.

## Output fields

`source_row_number` is retained so a teammate can trace a cleaned record to the original CSV. The clean layer renames fields for readability and adds:

- Parsed list JSON columns.
- `coordinate_status`.
- `searchable_text`.
- `data_quality_flags_json`.

The generated report contains input/config hashes, output hashes, an eligibility funnel, clean-field missingness, row accounting, NUL replacement count, rejection counts, coordinate counts, and quality-flag counts. Rejection reason counts are multi-label and therefore do not add up to the quarantined-row count. A run is acceptable only when `accounting_check` is `true`.

Run the independent validator after cleaning:

```bash
PYTHONPATH=src python3 scripts/validate_clean_output.py \
  --clean data/processed/clean_facilities.csv \
  --report data/processed/cleaning_report.json
```

## Local and Databricks handoff

The implementation uses only the Python standard library so it can run locally without event credentials. In Databricks, upload the repository and raw CSV, then invoke the same script from a shell-capable job or translate the validated clean CSV into a Delta table. Do not duplicate the cleaning logic in an untracked notebook; the repository script and rule file remain the source of truth.

## Definition of done

- All tests pass.
- `accounting_check` is true.
- The raw input and generated outputs are not committed.
- The report hash identifies the exact raw file used.
- A teammate can reproduce the output with the command in `README.md`.
- Any rule change increments `rules_version` and includes a short rationale.

## Balanced demo sample

After validating the clean layer, run `make demo-sample`. This creates a separate 15-row demonstration file containing 5 distinct ICU, 5 distinct NICU, and 5 distinct Emergency facilities. Records are ranked using the versioned vocabulary in `config/demo_sample_rules.json`; the sampler requires an explicit category term and saves every matched source quote in `evidence_quotes_json`.

The 15 records are a presentation and testing fixture, not a statistically representative sample. Category allocation is exclusive, so the same facility cannot occupy more than one of the 15 slots.

If manual review finds an entity-attribution problem, add the facility UUID and a concise reason to `excluded_facility_ids` in the sample rules, increment the sample `rules_version`, and regenerate. This exclusion affects only the demo fixture; it does not delete or alter the cleaned facility record.
