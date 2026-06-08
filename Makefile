PYTHON := .venv/bin/python
PIP    := .venv/bin/pip
PYTEST := .venv/bin/pytest

.PHONY: install dev test test-all bench devices

install:
	python3.12 -m venv .venv
	$(PIP) install -e .
	$(PIP) install -r requirements.txt

dev:
	$(PYTHON) -m trbc

test:
	$(PYTEST) tests/unit -v

test-all:
	$(PYTEST) tests/ -v

bench:
	$(PYTHON) scripts/bench_latency.py

devices:
	$(PYTHON) -c "import sounddevice; print(sounddevice.query_devices())"
