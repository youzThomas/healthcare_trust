PYTHON ?= python3
INPUT ?= data/raw/facilities_raw.csv
OUTPUT_DIR ?= data/processed
CONFIG ?= config/cleaning_rules.json
SAMPLE_RULES ?= config/demo_sample_rules.json
SAMPLE_INPUT ?= data/processed/clean_facilities.csv

.PHONY: clean-data demo-sample test

clean-data:
	PYTHONPATH=src $(PYTHON) scripts/clean_facilities.py --input "$(INPUT)" --output-dir "$(OUTPUT_DIR)" --config "$(CONFIG)"

demo-sample:
	PYTHONPATH=src $(PYTHON) scripts/build_demo_sample.py --input "$(SAMPLE_INPUT)" --output-dir "$(OUTPUT_DIR)" --rules "$(SAMPLE_RULES)"

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v
