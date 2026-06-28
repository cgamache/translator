PYTHON := .venv/bin/python
PIP    := .venv/bin/pip
PYTEST := .venv/bin/pytest
DMGBUILD := .venv/bin/dmgbuild

.PHONY: install dev dev-transcripts test test-all bench devices voices menubar app dmg

PIPER_VOICE := es_MX-ald-medium
VERSION := $(shell $(PYTHON) -c "import sys; sys.path.insert(0,'src'); from trbc_menubar.__about__ import __version__; print(__version__)")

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

# --- packaging (Phase 2a) ---------------------------------------------------
# Fetch + cache Sparkle.framework and its tools (idempotent).
sparkle:
	bash scripts/fetch_sparkle.sh

# Build the .app bundle with py2app. Strip ad-hoc signatures off the bundled native
# dylibs first so macholib can relocate them (see scripts/strip_signatures.sh).
app: sparkle
	rm -rf "dist/TRBC Translator.app"
	bash scripts/strip_signatures.sh .venv/lib/python3.12/site-packages
	$(PYTHON) setup_app.py py2app

# Wrap the built .app in a styled DMG.
dmg:
	DMG_APP="dist/TRBC Translator.app" $(DMGBUILD) -s scripts/dmg_settings.py \
		"TRBC Translator" "dist/TRBC-Translator-$(VERSION).dmg"
