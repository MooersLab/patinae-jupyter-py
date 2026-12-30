# Makefile for patinae-jupyter-py
#
# Activate the environment that holds patinae_jupyter first, or pass the
# interpreter: make test PYTHON=~/venvs/patinae/bin/python

PYTHON  ?= python
SNIPS   ?= ../pymolsnips/jupyterclippingspymolsnips
MODEL   ?= 193l.pdb
RESULTS ?= docs/snippetSurvey.json
REPORT  ?= docs/snippetCompatibility.org

.PHONY: help install test test-verbose test-compat test-maps test-one coverage survey demo clean

help:  ## List the targets
	@grep -E '^[a-zA-Z_-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  %-14s %s\n", $$1, $$2}'

install:  ## Install the package in editable mode with the test tools
	$(PYTHON) -m pip install -e ".[test]"

test:  ## Run all unit tests
	$(PYTHON) -m pytest -q tests

test-verbose:  ## Run all unit tests and name each one
	$(PYTHON) -m pytest -v tests

test-compat:  ## Run the tests of the PyMOL translation layer
	$(PYTHON) -m pytest -q tests/test_compat.py

test-maps:  ## Run the tests of the map preparation
	$(PYTHON) -m pytest -q tests/test_maps.py

test-one:  ## Run the tests whose names match K, for example make test-one K=around
	$(PYTHON) -m pytest -v tests -k "$(K)"

coverage:  ## Run the tests with a coverage report (needs pytest-cov)
	$(PYTHON) -m pytest -q tests --cov=patinae_jupyter --cov-report=term-missing

$(MODEL):
	curl -L -s -o $(MODEL) https://files.rcsb.org/download/193L.pdb

survey: $(MODEL)  ## Rerun the pymolsnips survey and rewrite the report
	$(PYTHON) tools/snippet_survey.py $(SNIPS) $(MODEL) $(RESULTS)
	$(PYTHON) tools/snippet_report.py $(RESULTS) $(REPORT)

demo:  ## Open the demonstration notebook in JupyterLab
	$(PYTHON) -m jupyter lab examples/patinae_demo.ipynb

clean:  ## Remove caches and build products
	rm -rf .pytest_cache build dist *.egg-info
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	find . -name .ipynb_checkpoints -type d -prune -exec rm -rf {} +
