# Data provenance and access note

## Current local input

- Local filename: `New_Query_2026_07_18_13_34_36(1).csv`
- Size: approximately 71 MB
- SHA-256: `47bb1aad11f84a68aed3025d2887665bb164bc38c535c39e59eddb436c556691`
- Observed schema: 51 columns
- Observed logical records: 10,088

The file was supplied to this workspace by the project participant. This repository does not assert publication, redistribution, or event-access rights. Until the team confirms those rights with the data owner or organizer, keep the raw CSV, generated row-level outputs, and organizer materials out of public Git repositories.

## Reproducibility boundary

The cleaner makes no network calls and requires no Databricks or event credentials. It records the exact input and config hashes in `cleaning_report.json`. A teammate can therefore verify that two runs used the same source bytes even when the raw file is transferred privately.

The SHA-256 above identifies the current local file; it is not a claim that the dataset is official, complete, or clinically verified.

