from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from healthcare_trust.cleaning import (
    RAW_COLUMNS,
    clean_list,
    coordinate_quality,
    parse_list,
    parse_nonnegative_int,
    run_cleaning,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "cleaning_rules.json"
NULL_TOKENS = {"", "null", "none", "nan", "n/a", "na"}


def base_row(unique_id: str, name: str = "Test Hospital") -> dict[str, str]:
    row = {column: "null" for column in RAW_COLUMNS}
    row.update(
        {
            "unique_id": unique_id,
            "name": name,
            "organization_type": "facility",
            "facilityTypeId": "hospital",
            "description": "Provides intensive care.",
            "specialties": '["criticalCareMedicine", "criticalCareMedicine"]',
            "procedure": "[]",
            "equipment": '["Ventilator", "ventilator", ""]',
            "capability": '["24/7 Emergency Department"]',
            "source_urls": '["https://example.org"]',
            "source": "kie",
            "coordinates": '{"coordinates":[77.2,28.6],"type":"Point"}',
            "latitude": "28.6",
            "longitude": "77.2",
        }
    )
    return row


class CleaningUnitTests(unittest.TestCase):
    def test_clean_list_deduplicates_without_losing_original_case(self):
        self.assertEqual(clean_list(["Ventilator", "ventilator", "", None], NULL_TOKENS), ["Ventilator"])

    def test_parse_list_falls_back_without_discarding_text(self):
        values, warning = parse_list("ICU equipment; oxygen", NULL_TOKENS)
        self.assertEqual(values, ["ICU equipment; oxygen"])
        self.assertEqual(warning, "invalid_json_fallback")

    def test_parse_nonnegative_integer(self):
        self.assertEqual(parse_nonnegative_int("60.0", NULL_TOKENS, "doctor_count"), (60, None))
        self.assertEqual(parse_nonnegative_int("-2", NULL_TOKENS, "doctor_count"), (None, "negative_doctor_count"))
        self.assertEqual(parse_nonnegative_int("many", NULL_TOKENS, "doctor_count"), (None, "invalid_doctor_count"))

    def test_coordinate_quality_preserves_suspicious_record(self):
        status, lat, lon, flags = coordinate_quality(
            "59.9",
            "-38.2",
            '{"coordinates":[-38.2,59.9],"type":"Point"}',
            NULL_TOKENS,
            {"latitude_min": 6, "latitude_max": 38, "longitude_min": 68, "longitude_max": 98},
            0.01,
        )
        self.assertEqual((status, lat, lon), ("suspicious", 59.9, -38.2))
        self.assertIn("suspicious_coordinates", flags)


class CleaningIntegrationTests(unittest.TestCase):
    def test_pipeline_accounts_for_every_row_and_quarantines_duplicates(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            input_path = root / "raw.csv"
            output_dir = root / "out"

            valid_id = "11111111-1111-4111-8111-111111111111"
            suspicious_id = "22222222-2222-4222-8222-222222222222"
            rows = [
                base_row(valid_id),
                base_row(valid_id),
                base_row("not-a-uuid", "Broken fragment"),
                base_row("33333333-3333-4333-8333-333333333333", "null"),
                base_row("44444444-4444-4444-8444-444444444444", "Wrong type"),
                base_row(suspicious_id, "Suspicious Location Hospital"),
                base_row("55555555-5555-4555-8555-555555555555", "Non-KIE Hospital"),
            ]
            rows[4]["organization_type"] = "doctor"
            rows[5]["latitude"] = "59.9"
            rows[5]["longitude"] = "-38.2"
            rows[5]["coordinates"] = '{"coordinates":[-38.2,59.9],"type":"Point"}'
            rows[6]["source"] = "null"
            rows[0]["name"] = "Test\x00 Hospital"

            with input_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=RAW_COLUMNS)
                writer.writeheader()
                writer.writerows(rows)

            report = run_cleaning(input_path, output_dir, CONFIG)
            self.assertEqual(report["counts"]["logical_input_rows"], 7)
            self.assertEqual(report["counts"]["clean_unique_facilities"], 2)
            self.assertEqual(report["counts"]["quarantined_rows"], 5)
            self.assertTrue(report["counts"]["accounting_check"])
            self.assertEqual(report["counts"]["nul_characters_replaced"], 1)
            self.assertEqual(report["rejections_by_reason"]["duplicate_facility_id_identical"], 1)
            self.assertEqual(report["rejections_by_reason"]["source_not_allowed"], 1)

            with (output_dir / "clean_facilities.csv").open(encoding="utf-8", newline="") as handle:
                clean_rows = list(csv.DictReader(handle))
            self.assertEqual(len(clean_rows), 2)
            self.assertEqual(json.loads(clean_rows[0]["equipment_json"]), ["Ventilator"])
            self.assertEqual(clean_rows[0]["name"], "Test Hospital")
            self.assertEqual(clean_rows[1]["coordinate_status"], "suspicious")

            with (output_dir / "duplicate_rows.csv").open(encoding="utf-8", newline="") as handle:
                duplicate_rows = list(csv.DictReader(handle))
            self.assertEqual(len(duplicate_rows), 1)

    def test_clean_output_is_deterministic_for_same_input(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            input_path = root / "raw.csv"
            with input_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=RAW_COLUMNS)
                writer.writeheader()
                writer.writerow(base_row("66666666-6666-4666-8666-666666666666"))
            first_report = run_cleaning(input_path, root / "first", CONFIG)
            second_report = run_cleaning(input_path, root / "second", CONFIG)
            self.assertEqual(
                first_report["outputs"]["clean_facilities"]["sha256"],
                second_report["outputs"]["clean_facilities"]["sha256"],
            )


if __name__ == "__main__":
    unittest.main()
