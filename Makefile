PYTHON ?= python3
INPUT ?= data/raw/facilities_raw.csv
OUTPUT_DIR ?= data/processed
CONFIG ?= config/cleaning_rules.json

.PHONY: clean-data test

clean-data:
	PYTHONPATH=src $(PYTHON) scripts/clean_facilities.py --input "$(INPUT)" --output-dir "$(OUTPUT_DIR)" --config "$(CONFIG)"

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

