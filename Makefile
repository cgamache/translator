PYTHON := .venv/bin/python
PIP    := .venv/bin/pip
PYTEST := .venv/bin/pytest

.PHONY: install dev dev-transcripts test test-all bench devices voices menubar

PIPER_VOICE := es_MX-ald-medium

install:
	python3.12 -m venv .venv
	$(PIP) install -e .
	$(PIP) install -r requirements.txt
	$(MAKE) voices

# Download the Piper TTS voice model into models/ (local, no API key).
voices:
	$(PYTHON) -c "from piper.download_voices import download_voice; import pathlib; download_voice('$(PIPER_VOICE)', pathlib.Path('models'))"

dev:
	$(PYTHON) -m trbc

# Same as dev, but appends recognized English and translations to transcripts/.
dev-transcripts:
	$(PYTHON) -m trbc --transcripts

test:
	$(PYTEST) tests/unit -v

test-all:
	$(PYTEST) tests/ -v

bench:
	$(PYTHON) scripts/bench_latency.py

devices:
	$(PYTHON) -c "import sounddevice; print(sounddevice.query_devices())"

# Run the menu-bar control surface against the repo config/models (dev).
menubar:
	$(PYTHON) -m trbc_menubar
