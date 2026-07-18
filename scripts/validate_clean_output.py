#!/usr/bin/env python3
"""Independently validate generated clean artifacts against their report."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Sequence

from healthcare_trust.cleaning import CLEAN_COLUMNS


UUID_REGEX = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
COORDINATE_STATUSES = {"valid", "suspicious", "missing", "invalid"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate(clean_path: Path, report_path: Path) -> list[str]:
    errors: list[str] = []
    with report_path.open(encoding="utf-8") as handle:
        report = json.load(handle)

    expected_hash = report["outputs"]["clean_facilities"]["sha256"]
    actual_hash = sha256_file(clean_path)
    if actual_hash != expected_hash:
        errors.append("clean_facilities SHA-256 does not match the report")

    seen_ids: set[str] = set()
    row_count = 0
    with clean_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != CLEAN_COLUMNS:
            errors.append("clean_facilities header or column order does not match the contract")
        for row_count, row in enumerate(reader, start=1):
            facility_id = row["facility_id"]
            if not UUID_REGEX.fullmatch(facility_id):
                errors.append(f"row {row_count}: invalid facility_id")
            if facility_id in seen_ids:
                errors.append(f"row {row_count}: duplicate facility_id")
            seen_ids.add(facility_id)
            if row["coordinate_status"] not in COORDINATE_STATUSES:
                errors.append(f"row {row_count}: invalid coordinate_status")
            for field in (
                "specialties_json",
                "procedures_json",
                "equipment_json",
                "capabilities_json",
                "source_urls_json",
                "data_quality_flags_json",
            ):
                try:
                    value = json.loads(row[field])
                except json.JSONDecodeError:
                    errors.append(f"row {row_count}: {field} is not valid JSON")
                    continue
                if not isinstance(value, list):
                    errors.append(f"row {row_count}: {field} is not a JSON array")

    expected_rows = report["counts"]["clean_unique_facilities"]
    if row_count != expected_rows:
        errors.append(f"row count is {row_count}; report expects {expected_rows}")
    if not report["counts"].get("accounting_check"):
        errors.append("report accounting_check is false")
    return errors


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    errors = validate(args.clean.resolve(), args.report.resolve())
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print("Validation passed: schema, IDs, JSON fields, row count, and file hash are consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

