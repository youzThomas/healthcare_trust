from __future__ import annotations

import json
import unittest

from healthcare_trust.cleaning import CLEAN_COLUMNS
from healthcare_trust.demo_sample import matching_terms, select_sample


def clean_row(facility_id: str, **overrides: str) -> dict[str, str]:
    row = {column: "" for column in CLEAN_COLUMNS}
    row.update(
        {
            "facility_id": facility_id,
            "name": f"Facility {facility_id[-1]}",
            "organization_type": "facility",
            "facility_type": "hospital",
            "specialties_json": "[]",
            "procedures_json": "[]",
            "equipment_json": "[]",
            "capabilities_json": "[]",
            "source_urls_json": '["https://example.org"]',
            "coordinate_status": "valid",
            "data_quality_flags_json": "[]",
        }
    )
    row.update(overrides)
    return row


RULES = {
    "sample_size_per_category": 1,
    "category_order": ["NICU", "ICU", "Emergency"],
    "evidence_fields": [
        "capabilities_json",
        "equipment_json",
        "procedures_json",
        "specialties_json",
        "description",
    ],
    "field_weights": {
        "capabilities_json": 5,
        "equipment_json": 5,
        "procedures_json": 4,
        "specialties_json": 4,
        "description": 2,
    },
    "categories": {
        "NICU": {
            "explicit_terms": ["nicu", "neonatal intensive care"],
            "support_terms": ["radiant warmer"],
        },
        "ICU": {
            "explicit_terms": ["icu", "intensive care"],
            "support_terms": ["ventilator"],
        },
        "Emergency": {
            "explicit_terms": ["emergency", "trauma"],
            "support_terms": ["ambulance"],
        },
    },
}


class DemoSampleTests(unittest.TestCase):
    def test_icu_term_does_not_match_inside_nicu(self):
        self.assertEqual(matching_terms("NICU Level III", ["icu"]), [])
        self.assertEqual(matching_terms("Dedicated ICU", ["icu"]), ["icu"])

    def test_balanced_selection_is_distinct_and_preserves_quotes(self):
        rows = [
            clean_row(
                "11111111-1111-4111-8111-111111111111",
                capabilities_json='["Neonatal intensive care unit"]',
                equipment_json='["Radiant warmer"]',
            ),
            clean_row(
                "22222222-2222-4222-8222-222222222222",
                equipment_json='["Dedicated ICU with ventilator"]',
            ),
            clean_row(
                "33333333-3333-4333-8333-333333333333",
                capabilities_json='["24/7 Emergency Department"]',
                procedures_json='["Trauma surgery"]',
            ),
        ]

        selected = select_sample(rows, RULES)
        self.assertEqual([row["sample_category"] for row in selected], ["NICU", "ICU", "Emergency"])
        self.assertEqual(len({row["facility_id"] for row in selected}), 3)
        icu_quotes = json.loads(selected[1]["evidence_quotes_json"])
        self.assertEqual(icu_quotes[0]["field"], "equipment_json")
        self.assertIn("Dedicated ICU with ventilator", icu_quotes[0]["quote"])


if __name__ == "__main__":
    unittest.main()
