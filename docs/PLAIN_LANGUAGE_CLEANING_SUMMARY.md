# Plain-language cleaning summary

## What the pipeline does

The cleaning pipeline takes the original healthcare facility export and turns it into a smaller, consistent, and reviewable dataset for Facility Trust Desk.

It prepares the available information for later evidence analysis. It does not certify a facility, confirm that a medical service is currently available, or decide whether a facility is clinically trustworthy.

## 1. It checks every input row

The supplied source file contains 10,088 readable rows and 51 columns.

A row enters the clean dataset only when:

- It has a correctly formatted facility ID.
- Its organization type is `facility`.
- It has a facility name.
- Its source is currently `kie`.
- The same facility ID has not already been accepted.

## 2. It separates unusable records

The completed run produced:

- 9,959 accepted facilities.
- 129 quarantined rows:
  - 88 malformed fragments.
  - 30 otherwise-valid records outside the current `kie` source policy.
  - 11 duplicate facility IDs.

Nothing is silently deleted. Every quarantined row is saved with its original data and one or more reasons explaining why it was not accepted.

## 3. It cleans individual values

For accepted facilities, the pipeline:

- Removes surrounding spaces and recognized null values.
- Removes two broken invisible characters found in facility names.
- Converts doctor and capacity values into whole numbers when possible.
- Keeps zero as a valid reported number.
- Flags negative or unreadable numbers instead of inventing replacements.
- Keeps PIN codes as text so leading zeros are not lost.

## 4. It cleans list fields

Several source fields contain lists stored as text:

- Specialties.
- Procedures.
- Equipment.
- Capabilities.
- Source URLs.

For these fields, the pipeline:

- Converts readable lists into proper lists.
- Removes empty items.
- Removes repeated items without changing the first item's original wording.
- Preserves unreadable list text as evidence and adds a warning instead of discarding it.

For example:

```text
["Ventilator", "ventilator", ""]
```

becomes:

```text
["Ventilator"]
```

## 5. It checks location data

Latitude and longitude receive one of four labels:

- `valid`: both values are readable and fall inside the configured India boundary.
- `suspicious`: both values are readable but fall outside that boundary.
- `missing`: both values are unavailable.
- `invalid`: the values are incomplete or unreadable.

Six accepted facilities have suspicious coordinates. They remain in the clean dataset, but they are clearly flagged for manual review.

The India boundary is deliberately broad. This check identifies obvious problems but is not accurate enough for distance or travel-time calculations.

## 6. It keeps a fixed set of 28 clean fields

The accepted facility file contains:

```text
source_row_number
facility_id
name
organization_type
facility_type
operator_type
address_line1
address_line2
address_line3
city
state
pincode
country
country_code
description
doctor_count
capacity
specialties_json
procedures_json
equipment_json
capabilities_json
source_urls_json
latitude
longitude
coordinate_status
source
searchable_text
data_quality_flags_json
```

Important helper fields include:

- `source_row_number`: identifies the corresponding row in the original CSV.
- `searchable_text`: combines the main evidence fields into a lower-cased search field.
- `data_quality_flags_json`: lists warnings that should be shown or reviewed downstream.

The original descriptions, procedures, equipment, specialties, and capability statements remain available. The search field does not replace the source wording.

## 7. It records missing information honestly

The pipeline does not fill missing healthcare facts with guesses.

In the accepted dataset:

- Capacity is unavailable for approximately 74.8% of facilities.
- Doctor count is unavailable for approximately 63.6%.
- Equipment is unavailable for approximately 28.6%.
- Procedures are unavailable for approximately 11.2%.

Missing information means "not available in this dataset." It does not mean that the facility lacks the service, staff, equipment, or capacity.

## 8. It creates audit files

The cleaning run generates:

- `clean_facilities.csv`: the 9,959 accepted facilities.
- `rejected_rows.csv`: quarantined rows and their reasons.
- `duplicate_rows.csv`: details of duplicate facility IDs.
- `cleaning_report.json`: counts, missingness, warnings, rule versions, and file fingerprints.

The report contains an accounting check confirming that every input row is represented in either the accepted or quarantined output.

File fingerprints allow teammates to confirm that they used the same input data, rules, and generated output.

## 9. It creates a 15-row demonstration sample

A separate process selects real records from the clean dataset:

- 5 ICU facilities.
- 5 NICU facilities.
- 5 Emergency facilities.

A record needs an explicit matching statement. Examples include:

- ICU: `ICU`, `intensive care`, `critical care`, or `criticalCareMedicine`.
- NICU: `NICU`, `neonatal intensive care`, `neonatology`, or `neonatologyPerinatalMedicine`.
- Emergency: `emergency department`, `24/7 emergency`, `emergencyMedicine`, or `trauma`.

Supporting equipment and services improve a record's selection position. Examples include ventilators, central oxygen lines, neonatal warmers, ambulances, trauma procedures, and blood banks.

For each selected facility, the sample keeps:

- The category it was selected for.
- Its position within that category.
- The matching terms.
- The exact source field and quote supporting the match.

The same facility cannot occupy more than one of the 15 sample positions. A manually reviewed facility can be excluded from the demo fixture with a documented reason without deleting it from the clean dataset.

The sample selection score is only used to choose useful demonstration records. It is not a clinical trust score, certification, or probability.

## Final interpretation rule

All source fields should be treated as reported claims or extracted statements. The clean dataset makes those claims consistent and traceable, but a human reviewer or later verification process must decide how much confidence to place in them.
