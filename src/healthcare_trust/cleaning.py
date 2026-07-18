"""Auditable, dependency-free cleaning for the Facility Trust Desk CSV.

The module intentionally does not calculate ICU/NICU/Emergency trust scores.
It creates a stable clean layer while preserving source wording for later evidence
extraction. Invalid and duplicate records are quarantined with explicit reasons.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


PIPELINE_VERSION = "0.1.0"

RAW_COLUMNS = [
    "unique_id",
    "source_types",
    "source_ids",
    "source_content_id",
    "name",
    "organization_type",
    "content_table_id",
    "phone_numbers",
    "officialPhone",
    "email",
    "websites",
    "officialWebsite",
    "yearEstablished",
    "acceptsVolunteers",
    "facebookLink",
    "address_line1",
    "address_line2",
    "address_line3",
    "address_city",
    "address_stateOrRegion",
    "address_zipOrPostcode",
    "address_country",
    "address_countryCode",
    "countries",
    "facilityTypeId",
    "operatorTypeId",
    "affiliationTypeIds",
    "description",
    "area",
    "numberDoctors",
    "capacity",
    "specialties",
    "procedure",
    "equipment",
    "capability",
    "recency_of_page_update",
    "distinct_social_media_presence_count",
    "affiliated_staff_presence",
    "custom_logo_presence",
    "number_of_facts_about_the_organization",
    "post_metrics_most_recent_social_media_post_date",
    "post_metrics_post_count",
    "engagement_metrics_n_followers",
    "engagement_metrics_n_likes",
    "engagement_metrics_n_engagements",
    "source",
    "coordinates",
    "latitude",
    "longitude",
    "cluster_id",
    "source_urls",
]

CLEAN_COLUMNS = [
    "source_row_number",
    "facility_id",
    "name",
    "organization_type",
    "facility_type",
    "operator_type",
    "address_line1",
    "address_line2",
    "address_line3",
    "city",
    "state",
    "pincode",
    "country",
    "country_code",
    "description",
    "doctor_count",
    "capacity",
    "specialties_json",
    "procedures_json",
    "equipment_json",
    "capabilities_json",
    "source_urls_json",
    "latitude",
    "longitude",
    "coordinate_status",
    "source",
    "searchable_text",
    "data_quality_flags_json",
]

REJECT_COLUMNS = [
    "source_row_number",
    "record_identifier",
    "rejection_reasons_json",
    "raw_row_json",
]

DUPLICATE_COLUMNS = [
    "facility_id",
    "kept_source_row_number",
    "duplicate_source_row_number",
    "duplicate_kind",
    "duplicate_raw_row_json",
]

LIST_OUTPUT_NAMES = {
    "specialties": "specialties_json",
    "procedure": "procedures_json",
    "equipment": "equipment_json",
    "capability": "capabilities_json",
    "source_urls": "source_urls_json",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class NulReplacingIterator:
    """Replace literal NUL characters while streaming physical CSV lines."""

    def __init__(self, handle: Any) -> None:
        self.handle = handle
        self.replacement_count = 0

    def __iter__(self) -> "NulReplacingIterator":
        return self

    def __next__(self) -> str:
        line = next(self.handle)
        count = line.count("\x00")
        if count:
            self.replacement_count += count
            return line.replace("\x00", "")
        return line


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize_scalar(value: Any, null_tokens: set[str]) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.casefold() in null_tokens:
        return ""
    return text


def clean_list(items: Iterable[Any], null_tokens: set[str]) -> list[str]:
    """Remove empty/null items and deduplicate case-insensitively in source order."""

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item is None:
            continue
        if isinstance(item, (dict, list)):
            text = canonical_json(item)
        else:
            text = str(item).strip()
        if not text or text.casefold() in null_tokens:
            continue
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
    return cleaned


def parse_list(value: Any, null_tokens: set[str]) -> tuple[list[str], str | None]:
    """Parse a JSON-like list and return (items, warning_code).

    A scalar fallback is retained instead of discarded so the later evidence layer
    can still display the original claim. The warning makes that fallback auditable.
    """

    text = normalize_scalar(value, null_tokens)
    if not text:
        return [], None
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError, json.JSONDecodeError):
        return clean_list([text], null_tokens), "invalid_json_fallback"
    if isinstance(parsed, list):
        return clean_list(parsed, null_tokens), None
    return clean_list([parsed], null_tokens), "non_array_json_fallback"


def parse_nonnegative_int(
    value: Any, null_tokens: set[str], field_name: str
) -> tuple[int | None, str | None]:
    text = normalize_scalar(value, null_tokens)
    if not text:
        return None, None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None, f"invalid_{field_name}"
    if not math.isfinite(number) or not number.is_integer():
        return None, f"invalid_{field_name}"
    integer = int(number)
    if integer < 0:
        return None, f"negative_{field_name}"
    return integer, None


def parse_float(value: Any, null_tokens: set[str]) -> tuple[float | None, bool]:
    text = normalize_scalar(value, null_tokens)
    if not text:
        return None, False
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None, True
    if not math.isfinite(number):
        return None, True
    return number, False


def coordinate_quality(
    latitude_value: Any,
    longitude_value: Any,
    coordinate_value: Any,
    null_tokens: set[str],
    bounds: Mapping[str, float],
    tolerance: float,
) -> tuple[str, float | None, float | None, list[str]]:
    """Classify coordinates without deleting suspicious records."""

    flags: list[str] = []
    lat, lat_invalid = parse_float(latitude_value, null_tokens)
    lon, lon_invalid = parse_float(longitude_value, null_tokens)

    if lat_invalid or lon_invalid:
        flags.append("invalid_latitude_or_longitude")
        return "invalid", lat, lon, flags
    if lat is None and lon is None:
        return "missing", None, None, flags
    if lat is None or lon is None:
        flags.append("partial_coordinates")
        return "invalid", lat, lon, flags

    in_bounds = (
        bounds["latitude_min"] <= lat <= bounds["latitude_max"]
        and bounds["longitude_min"] <= lon <= bounds["longitude_max"]
    )
    status = "valid" if in_bounds else "suspicious"
    if not in_bounds:
        flags.append("suspicious_coordinates")

    coordinate_text = normalize_scalar(coordinate_value, null_tokens)
    if coordinate_text:
        try:
            geometry = json.loads(coordinate_text)
            pair = geometry.get("coordinates") if isinstance(geometry, dict) else None
            if not isinstance(pair, list) or len(pair) < 2:
                flags.append("invalid_coordinates_geometry")
            else:
                geo_lon = float(pair[0])
                geo_lat = float(pair[1])
                if abs(geo_lon - lon) > tolerance or abs(geo_lat - lat) > tolerance:
                    flags.append("coordinate_geometry_mismatch")
        except (TypeError, ValueError, json.JSONDecodeError):
            flags.append("invalid_coordinates_geometry")

    return status, lat, lon, flags


def normalized_row_fingerprint(row: Mapping[str, Any]) -> str:
    payload = {column: row.get(column, "") for column in RAW_COLUMNS}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def rejection_reasons(
    row: Mapping[str, Any], uuid_regex: re.Pattern[str], config: Mapping[str, Any]
) -> list[str]:
    reasons: list[str] = []
    facility_id = str(row.get("unique_id") or "").strip()
    if not uuid_regex.fullmatch(facility_id):
        reasons.append("invalid_uuid")
    if str(row.get("organization_type") or "").strip().casefold() != str(
        config["required_organization_type"]
    ).casefold():
        reasons.append("organization_type_not_facility")
    name = str(row.get("name") or "").strip()
    if not name or name.casefold() in {"null", "none", "nan"}:
        reasons.append("missing_name")
    required_source = config.get("required_source")
    if required_source and str(row.get("source") or "").strip().casefold() != str(
        required_source
    ).casefold():
        reasons.append("source_not_allowed")
    return reasons


def build_searchable_text(
    raw_row: Mapping[str, Any],
    parsed_lists: Mapping[str, Sequence[str]],
    fields: Sequence[str],
    null_tokens: set[str],
) -> str:
    parts: list[str] = []
    for field in fields:
        if field in parsed_lists:
            parts.extend(parsed_lists[field])
        else:
            value = normalize_scalar(raw_row.get(field), null_tokens)
            if value:
                parts.append(value)
    return " ".join(" ".join(parts).casefold().split())


def transform_row(
    row: Mapping[str, Any], source_row_number: int, config: Mapping[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    null_tokens = {str(token).casefold() for token in config["null_tokens"]}
    quality_flags: list[str] = []
    parsed_lists: dict[str, list[str]] = {}

    for column in config["list_columns"]:
        values, warning = parse_list(row.get(column), null_tokens)
        parsed_lists[column] = values
        if warning:
            quality_flags.append(f"{warning}:{column}")

    doctor_count, doctor_warning = parse_nonnegative_int(
        row.get("numberDoctors"), null_tokens, "doctor_count"
    )
    capacity, capacity_warning = parse_nonnegative_int(
        row.get("capacity"), null_tokens, "capacity"
    )
    for warning in (doctor_warning, capacity_warning):
        if warning:
            quality_flags.append(warning)

    coordinate_status, latitude, longitude, coordinate_flags = coordinate_quality(
        row.get("latitude"),
        row.get("longitude"),
        row.get("coordinates"),
        null_tokens,
        config["india_coordinate_bounds"],
        float(config["coordinate_match_tolerance_degrees"]),
    )
    quality_flags.extend(coordinate_flags)

    cleaned: dict[str, Any] = {
        "source_row_number": source_row_number,
        "facility_id": normalize_scalar(row.get("unique_id"), null_tokens),
        "name": normalize_scalar(row.get("name"), null_tokens),
        "organization_type": normalize_scalar(row.get("organization_type"), null_tokens),
        "facility_type": normalize_scalar(row.get("facilityTypeId"), null_tokens),
        "operator_type": normalize_scalar(row.get("operatorTypeId"), null_tokens),
        "address_line1": normalize_scalar(row.get("address_line1"), null_tokens),
        "address_line2": normalize_scalar(row.get("address_line2"), null_tokens),
        "address_line3": normalize_scalar(row.get("address_line3"), null_tokens),
        "city": normalize_scalar(row.get("address_city"), null_tokens),
        "state": normalize_scalar(row.get("address_stateOrRegion"), null_tokens),
        "pincode": normalize_scalar(row.get("address_zipOrPostcode"), null_tokens),
        "country": normalize_scalar(row.get("address_country"), null_tokens),
        "country_code": normalize_scalar(row.get("address_countryCode"), null_tokens),
        "description": normalize_scalar(row.get("description"), null_tokens),
        "doctor_count": "" if doctor_count is None else doctor_count,
        "capacity": "" if capacity is None else capacity,
        "latitude": "" if latitude is None else latitude,
        "longitude": "" if longitude is None else longitude,
        "coordinate_status": coordinate_status,
        "source": normalize_scalar(row.get("source"), null_tokens),
        "searchable_text": build_searchable_text(
            row,
            parsed_lists,
            config["searchable_fields"],
            null_tokens,
        ),
    }
    for source_column, output_column in LIST_OUTPUT_NAMES.items():
        cleaned[output_column] = canonical_json(parsed_lists.get(source_column, []))
    cleaned["data_quality_flags_json"] = canonical_json(sorted(set(quality_flags)))
    return cleaned, sorted(set(quality_flags))


def validate_input_header(fieldnames: Sequence[str] | None) -> dict[str, list[str]]:
    if fieldnames is None:
        raise ValueError("The CSV has no header row.")
    missing = sorted(set(RAW_COLUMNS) - set(fieldnames))
    extra = sorted(set(fieldnames) - set(RAW_COLUMNS))
    if missing:
        raise ValueError(f"CSV is missing required columns: {', '.join(missing)}")
    return {"missing_columns": missing, "extra_columns": extra}


def atomic_csv_writer(path: Path, fieldnames: Sequence[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    )
    writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    return handle, writer, Path(handle.name)


def write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary_path = Path(handle.name)
    os.replace(temporary_path, path)


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    required_keys = {
        "rules_version",
        "uuid_pattern",
        "required_organization_type",
        "null_tokens",
        "list_columns",
        "india_coordinate_bounds",
        "coordinate_match_tolerance_degrees",
        "searchable_fields",
    }
    missing = sorted(required_keys - set(config))
    if missing:
        raise ValueError(f"Cleaning config is missing keys: {', '.join(missing)}")
    return config


def run_cleaning(input_path: Path, output_dir: Path, config_path: Path) -> dict[str, Any]:
    """Run the cleaning workflow and return the audit report."""

    input_path = input_path.resolve()
    output_dir = output_dir.resolve()
    config_path = config_path.resolve()
    if not input_path.is_file():
        raise FileNotFoundError(f"Input CSV not found: {input_path}")

    config = load_config(config_path)
    uuid_regex = re.compile(config["uuid_pattern"], re.IGNORECASE)
    clean_path = output_dir / "clean_facilities.csv"
    reject_path = output_dir / "rejected_rows.csv"
    duplicate_path = output_dir / "duplicate_rows.csv"
    report_path = output_dir / "cleaning_report.json"

    clean_handle, clean_writer, clean_temp = atomic_csv_writer(clean_path, CLEAN_COLUMNS)
    reject_handle, reject_writer, reject_temp = atomic_csv_writer(reject_path, REJECT_COLUMNS)
    duplicate_handle, duplicate_writer, duplicate_temp = atomic_csv_writer(
        duplicate_path, DUPLICATE_COLUMNS
    )

    logical_rows = 0
    accepted_rows = 0
    rejected_rows = 0
    duplicate_rows = 0
    rejection_counts: Counter[str] = Counter()
    quality_counts: Counter[str] = Counter()
    coordinate_counts: Counter[str] = Counter()
    missing_counts: Counter[str] = Counter()
    eligibility_counts: Counter[str] = Counter()
    seen_facilities: dict[str, tuple[str, int]] = {}
    nul_characters_replaced = 0

    try:
        csv.field_size_limit(max(csv.field_size_limit(), 100_000_000))
        with input_path.open("r", encoding="utf-8-sig", newline="") as source:
            sanitized_source = NulReplacingIterator(source)
            reader = csv.DictReader(sanitized_source)
            header_audit = validate_input_header(reader.fieldnames)
            for source_row_number, row in enumerate(reader, start=2):
                logical_rows += 1
                reasons = rejection_reasons(row, uuid_regex, config)
                facility_id = str(row.get("unique_id") or "").strip()
                uuid_matches = bool(uuid_regex.fullmatch(facility_id))
                organization_matches = str(row.get("organization_type") or "").strip().casefold() == str(
                    config["required_organization_type"]
                ).casefold()
                raw_name = str(row.get("name") or "").strip()
                name_present = bool(raw_name and raw_name.casefold() not in {"null", "none", "nan"})
                base_eligible = uuid_matches and organization_matches and name_present
                required_source = config.get("required_source")
                source_allowed = not required_source or str(row.get("source") or "").strip().casefold() == str(
                    required_source
                ).casefold()
                eligibility_counts.update(
                    {
                        "uuid_shaped_rows": int(uuid_matches),
                        "facility_type_rows": int(organization_matches),
                        "named_rows": int(name_present),
                        "base_eligible_rows": int(base_eligible),
                        "source_eligible_rows": int(base_eligible and source_allowed),
                    }
                )

                if not reasons:
                    fingerprint = normalized_row_fingerprint(row)
                    if facility_id in seen_facilities:
                        duplicate_rows += 1
                        kept_fingerprint, kept_source_row_number = seen_facilities[facility_id]
                        duplicate_kind = (
                            "duplicate_facility_id_identical"
                            if kept_fingerprint == fingerprint
                            else "duplicate_facility_id_conflicting"
                        )
                        reasons.append(duplicate_kind)
                        duplicate_writer.writerow(
                            {
                                "facility_id": facility_id,
                                "kept_source_row_number": kept_source_row_number,
                                "duplicate_source_row_number": source_row_number,
                                "duplicate_kind": duplicate_kind,
                                "duplicate_raw_row_json": canonical_json(dict(row)),
                            }
                        )
                    else:
                        seen_facilities[facility_id] = (fingerprint, source_row_number)

                if reasons:
                    rejected_rows += 1
                    rejection_counts.update(reasons)
                    reject_writer.writerow(
                        {
                            "source_row_number": source_row_number,
                            "record_identifier": facility_id,
                            "rejection_reasons_json": canonical_json(reasons),
                            "raw_row_json": canonical_json(dict(row)),
                        }
                    )
                    continue

                cleaned, quality_flags = transform_row(row, source_row_number, config)
                accepted_rows += 1
                quality_counts.update(quality_flags)
                coordinate_counts.update([cleaned["coordinate_status"]])
                for field in (
                    "facility_type",
                    "city",
                    "state",
                    "pincode",
                    "description",
                    "doctor_count",
                    "capacity",
                    "specialties_json",
                    "procedures_json",
                    "equipment_json",
                    "capabilities_json",
                    "source_urls_json",
                ):
                    if cleaned[field] in ("", "[]"):
                        missing_counts.update([field])
                clean_writer.writerow(cleaned)
            nul_characters_replaced = sanitized_source.replacement_count
    except Exception:
        clean_handle.close()
        reject_handle.close()
        duplicate_handle.close()
        clean_temp.unlink(missing_ok=True)
        reject_temp.unlink(missing_ok=True)
        duplicate_temp.unlink(missing_ok=True)
        raise
    else:
        clean_handle.close()
        reject_handle.close()
        duplicate_handle.close()
        os.replace(clean_temp, clean_path)
        os.replace(reject_temp, reject_path)
        os.replace(duplicate_temp, duplicate_path)

    report: dict[str, Any] = {
        "pipeline_version": PIPELINE_VERSION,
        "rules_version": config["rules_version"],
        "generated_at_utc": utc_now(),
        "input": {
            "path": str(input_path),
            "size_bytes": input_path.stat().st_size,
            "sha256": sha256_file(input_path),
            "header_audit": header_audit,
        },
        "config": {
            "path": str(config_path),
            "sha256": sha256_file(config_path),
            "required_source": config.get("required_source"),
        },
        "counts": {
            "logical_input_rows": logical_rows,
            "clean_unique_facilities": accepted_rows,
            "quarantined_rows": rejected_rows,
            "duplicate_rows_quarantined": duplicate_rows,
            "nul_characters_replaced": nul_characters_replaced,
            "accounting_check": accepted_rows + rejected_rows == logical_rows,
        },
        "eligibility_funnel": {
            "logical_input_rows": logical_rows,
            **dict(eligibility_counts),
            "clean_unique_facilities": accepted_rows,
        },
        "rejections_by_reason": dict(sorted(rejection_counts.items())),
        "coordinate_status_counts": dict(sorted(coordinate_counts.items())),
        "data_quality_flag_counts": dict(sorted(quality_counts.items())),
        "clean_missingness": {
            field: {
                "missing_count": missing_counts[field],
                "missing_rate": round(missing_counts[field] / accepted_rows, 6)
                if accepted_rows
                else 0.0,
            }
            for field in (
                "facility_type",
                "city",
                "state",
                "pincode",
                "description",
                "doctor_count",
                "capacity",
                "specialties_json",
                "procedures_json",
                "equipment_json",
                "capabilities_json",
                "source_urls_json",
            )
        },
        "outputs": {
            "clean_facilities": {
                "path": str(clean_path),
                "sha256": sha256_file(clean_path),
            },
            "rejected_rows": {
                "path": str(reject_path),
                "sha256": sha256_file(reject_path),
            },
            "duplicate_rows": {
                "path": str(duplicate_path),
                "sha256": sha256_file(duplicate_path),
            },
        },
    }
    write_json_atomic(report_path, report)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clean and audit the Facility Trust Desk raw facilities CSV."
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to the raw CSV")
    parser.add_argument(
        "--output-dir", required=True, type=Path, help="Directory for clean CSV and audit files"
    )
    parser.add_argument(
        "--config", required=True, type=Path, help="Path to cleaning_rules.json"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = run_cleaning(args.input, args.output_dir, args.config)
    counts = report["counts"]
    print(f"Input rows: {counts['logical_input_rows']}")
    print(f"Clean unique facilities: {counts['clean_unique_facilities']}")
    print(f"Quarantined rows: {counts['quarantined_rows']}")
    print(f"Report: {Path(args.output_dir).resolve() / 'cleaning_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
