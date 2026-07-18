"""Build a small, evidence-backed demo sample from the cleaned facility layer.

The sampler never invents facility data. It deterministically ranks real cleaned
records by exact ICU, NICU, or Emergency evidence and preserves every matched
source quote used to select a record.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, Sequence

from healthcare_trust.cleaning import CLEAN_COLUMNS, canonical_json, sha256_file


SAMPLE_COLUMNS = [
    "sample_category",
    "sample_rank",
    "selection_score",
    "matched_terms_json",
    "evidence_quotes_json",
    *CLEAN_COLUMNS,
]

LIST_EVIDENCE_FIELDS = {
    "capabilities_json",
    "equipment_json",
    "procedures_json",
    "specialties_json",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_rules(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        rules = json.load(handle)
    required = {
        "rules_version",
        "sample_size_per_category",
        "category_order",
        "evidence_fields",
        "field_weights",
        "categories",
    }
    missing = sorted(required - set(rules))
    if missing:
        raise ValueError(f"sample rules missing keys: {', '.join(missing)}")
    for category in rules["category_order"]:
        if category not in rules["categories"]:
            raise ValueError(f"category_order references unknown category: {category}")
    return rules


@lru_cache(maxsize=None)
def term_pattern(term: str) -> re.Pattern[str]:
    """Compile a case-insensitive phrase with safe alphanumeric boundaries."""

    words = [re.escape(part) for part in term.casefold().split()]
    body = r"\s+".join(words)
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])", re.IGNORECASE)


def matching_terms(text: str, terms: Sequence[str]) -> list[str]:
    return [term for term in terms if term_pattern(term).search(text)]


def evidence_items(row: Mapping[str, str], field: str) -> list[str]:
    value = row.get(field, "")
    if field not in LIST_EVIDENCE_FIELDS:
        return [value] if value.strip() else []
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return [value] if value.strip() else []
    if not isinstance(parsed, list):
        return [str(parsed)]
    return [str(item) for item in parsed if str(item).strip()]


def score_record(
    row: Mapping[str, str], category_rules: Mapping[str, Any], rules: Mapping[str, Any]
) -> tuple[int, list[str], list[dict[str, Any]]] | None:
    """Return score and traceable evidence, or None without an explicit claim."""

    explicit_terms = category_rules["explicit_terms"]
    support_terms = category_rules["support_terms"]
    quotes: list[dict[str, Any]] = []
    all_terms: list[str] = []
    score = 0
    explicit_found = False
    matched_fields: set[str] = set()

    for field in rules["evidence_fields"]:
        field_weight = int(rules["field_weights"].get(field, 1))
        for quote in evidence_items(row, field):
            explicit = matching_terms(quote, explicit_terms)
            supporting = matching_terms(quote, support_terms)
            if not explicit and not supporting:
                continue
            if explicit:
                explicit_found = True
                score += field_weight * 4 + len(explicit)
            if supporting:
                score += field_weight * 2 + len(supporting)
            matched_fields.add(field)
            matched = [*explicit, *[term for term in supporting if term not in explicit]]
            all_terms.extend(matched)
            quotes.append(
                {
                    "field": field,
                    "quote": quote,
                    "matched_terms": matched,
                    "evidence_type": "explicit" if explicit else "supporting",
                }
            )

    if not explicit_found:
        return None

    score += max(0, len(matched_fields) - 1) * 5
    if row.get("doctor_count", "").strip():
        score += 2
    if row.get("capacity", "").strip():
        score += 2
    if row.get("source_urls_json", "") not in {"", "[]"}:
        score += 1
    if row.get("coordinate_status") == "suspicious":
        score -= 2

    unique_terms = list(dict.fromkeys(all_terms))
    return score, unique_terms, quotes


def select_sample(
    rows: Sequence[Mapping[str, str]], rules: Mapping[str, Any]
) -> list[dict[str, str]]:
    """Select distinct facilities in configured category order."""

    sample_size = int(rules["sample_size_per_category"])
    excluded_ids = set(rules.get("excluded_facility_ids", {}))
    selected_ids: set[str] = set()
    selected: list[dict[str, str]] = []

    for category in rules["category_order"]:
        candidates: list[tuple[int, str, Mapping[str, str], list[str], list[dict[str, Any]]]] = []
        for row in rows:
            facility_id = row.get("facility_id", "")
            if not facility_id or facility_id in selected_ids or facility_id in excluded_ids:
                continue
            result = score_record(row, rules["categories"][category], rules)
            if result is None:
                continue
            score, terms, quotes = result
            candidates.append((score, facility_id, row, terms, quotes))

        candidates.sort(key=lambda item: (-item[0], item[1]))
        chosen = candidates[:sample_size]
        if len(chosen) < sample_size:
            raise ValueError(
                f"category {category} has only {len(chosen)} distinct eligible records; "
                f"{sample_size} required"
            )

        for rank, (score, facility_id, row, terms, quotes) in enumerate(chosen, start=1):
            selected_ids.add(facility_id)
            output = {
                "sample_category": category,
                "sample_rank": str(rank),
                "selection_score": str(score),
                "matched_terms_json": canonical_json(terms),
                "evidence_quotes_json": canonical_json(quotes),
            }
            output.update({column: row.get(column, "") for column in CLEAN_COLUMNS})
            selected.append(output)

    return selected


def atomic_write_csv(path: Path, rows: Sequence[Mapping[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=SAMPLE_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def build_demo_sample(input_path: Path, output_dir: Path, rules_path: Path) -> dict[str, Any]:
    rules = load_rules(rules_path)
    with input_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != CLEAN_COLUMNS:
            raise ValueError("clean input header does not match the cleaning contract")
        rows = list(reader)

    selected = select_sample(rows, rules)
    output_path = output_dir / "demo_sample_15.csv"
    report_path = output_dir / "demo_sample_report.json"
    atomic_write_csv(output_path, selected)

    counts: dict[str, int] = {}
    for category in rules["category_order"]:
        counts[category] = sum(row["sample_category"] == category for row in selected)

    report = {
        "generated_at_utc": utc_now(),
        "rules_version": rules["rules_version"],
        "rules_sha256": sha256_file(rules_path),
        "input": {
            "path": str(input_path),
            "sha256": sha256_file(input_path),
            "row_count": len(rows),
        },
        "output": {
            "path": str(output_path),
            "sha256": sha256_file(output_path),
            "row_count": len(selected),
            "counts_by_category": counts,
            "unique_facility_count": len({row["facility_id"] for row in selected}),
        },
        "selection_note": (
            "All rows come from clean_facilities.csv. Selection is deterministic and "
            "requires an explicit category term; evidence quotes retain source wording."
        ),
        "manual_exclusions": rules.get("excluded_facility_ids", {}),
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--rules", required=True, type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = build_demo_sample(
        args.input.resolve(), args.output_dir.resolve(), args.rules.resolve()
    )
    print(f"Demo rows: {report['output']['row_count']}")
    print(f"Counts: {report['output']['counts_by_category']}")
    print(f"Saved to: {report['output']['path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
