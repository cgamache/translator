PYTHON := .venv/bin/python
PIP    := .venv/bin/pip
PYTEST := .venv/bin/pytest
DMGBUILD := .venv/bin/dmgbuild

.PHONY: install dev dev-transcripts test test-all bench devices voices menubar \
        sparkle app dmg keys release

PIPER_VOICE := es_MX-ald-medium
VERSION := $(shell $(PYTHON) -c "import sys; sys.path.insert(0,'src'); from trbc_menubar.__about__ import __version__; print(__version__)")
SPARKLE_VERSION := 2.6.4
SPARKLE_BIN := build/sparkle/$(SPARKLE_VERSION)/bin
GH_REPO := cgamache/translator
DMG := dist/TRBC-Translator-$(VERSION).dmg
RELEASE_URL_PREFIX := https://github.com/$(GH_REPO)/releases/download/v$(VERSION)/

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
		"TRBC Translator" "$(DMG)"

# One-time: generate the EdDSA update-signing keypair (private key -> login Keychain).
# Paste the printed public key into SU_PUBLIC_ED_KEY in setup_app.py, then rebuild.
keys: sparkle
	-$(SPARKLE_BIN)/generate_keys
	@echo "--- public key — paste into SU_PUBLIC_ED_KEY in setup_app.py ---"
	$(SPARKLE_BIN)/generate_keys -p

# Cut a release: build + DMG, sign and generate the appcast (enclosure points at the
# GitHub release asset), create the GitHub release, and publish the appcast to
# gh-pages. Requires: a matching git tag vX.Y.Z, `make keys` already run, and
# SU_PUBLIC_ED_KEY filled in. gh must be authenticated.
release: app dmg
	@test "v$(VERSION)" = "$$(git describe --tags --exact-match 2>/dev/null)" \
		|| { echo "ERROR: checkout must be tagged v$(VERSION) (matches __about__)"; exit 1; }
	@grep -q 'SU_PUBLIC_ED_KEY = ""' setup_app.py \
		&& { echo "ERROR: SU_PUBLIC_ED_KEY is empty in setup_app.py — run 'make keys' and paste it in"; exit 1; } || true
	$(SPARKLE_BIN)/generate_appcast --download-url-prefix "$(RELEASE_URL_PREFIX)" dist
	gh release create "v$(VERSION)" "$(DMG)" --repo $(GH_REPO) \
		--title "v$(VERSION)" --notes "TRBC Translator v$(VERSION)"
	bash scripts/publish_appcast.sh dist/appcast.xml
