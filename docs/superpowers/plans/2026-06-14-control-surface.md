# Control Surface Implementation Plan (Phase 1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a macOS menu-bar control surface for the TRBC Translator pipeline — start/stop, secure API key, device + multi-language translation configuration, voice download/management, live transcripts, and launch-at-login — runnable via `python -m trbc_menubar`.

**Architecture:** The menu-bar app (`rumps`) controls the existing pipeline as a **child process** (`python -m trbc`): it spawns/kills it, injects the Anthropic key from Keychain into the child env, writes device/translation config to `config.yaml` and signals the child with SIGHUP to reconnect audio. All decision logic lives in small, unit-tested modules (`keychain`, `settings`, `models`, `controller`, `login_item`); the GUI files are thin wiring covered by a manual checklist. A new `OutputMixer` in the pipeline plays N languages concurrently onto N channels of one output device.

**Tech Stack:** Python 3.12, rumps + PyObjC (menu bar + windows), keyring (Keychain), PyYAML (config), faster-whisper + piper-tts (model/voice download), sounddevice/numpy (mixer), pytest/pytest-asyncio/pytest-mock.

**Scope note:** This plan covers **Phase 1 only** (the control surface, spec components 1–8c), which is fully usable and testable on its own. **Phase 2 (py2app + DMG packaging, spec component 9)** is build/manual-oriented and depends on Phase 1 running; it gets its own plan after Phase 1 works.

**Runtime-reconfigure scope decision (spec §8):** Live SIGHUP reconnect is limited to **device + output-channel** changes. Adding/removing/enabling a *translation* (which changes the set of `LanguagePipeline`s) applies on **next Start**. This is the spec's documented fallback and keeps the child's asyncio task graph static at runtime.

**App data dir:** `~/Library/Application Support/TRBC Translator/` holds `config.yaml`, `prefs.json`, `transcripts/`, `models/`, `pipeline.log`. All modules resolve it via `settings.app_data_dir()`, overridable with the `TRBC_APP_DIR` env var (used by every test to point at a tmp dir, and in dev to use the repo).

---

## File Structure

New package `src/trbc_menubar/` (control surface):
- `__init__.py` — package marker.
- `paths.py` — `app_data_dir()`, `config_path()`, `prefs_path()`, `models_dir()`, `transcripts_dir()` (env-overridable). *Tested.*
- `keychain.py` — Keychain wrapper (`get_key`/`set_key`/`has_key`). *Tested.*
- `settings.py` — `prefs.json` load/save + pure `config.yaml` translation/device transforms + validation. *Tested.*
- `models.py` — installed-voice listing, presence checks, Piper voice catalog, voice/STT download with progress. *Tested.*
- `controller.py` — child-process lifecycle (start/stop/reload) over an injectable runner. *Tested.*
- `login_item.py` — LaunchAgent plist render + enable/disable. *Tested (render pure; launchctl mocked).*
- `app.py` — `rumps.App` menu wiring. *Manual.*
- `transcript_window.py` — PyObjC transcript window. *Manual.*
- `voice_window.py` — PyObjC voice catalog window. *Manual.*
- `__main__.py` — entry point. *Manual.*

Pipeline additions (existing package `src/trbc/`):
- `audio/mixer.py` — `OutputMixer` (concurrent multi-channel playback) + `MixerChannel` adapter. *Tested.*
- `audio/runtime.py` — pure helpers: `resolve_channels()`, `apply_devices()`. *Tested.*
- `__main__.py` — use mixer when >1 language; add SIGHUP handler. *Manual smoke test.*

Tests mirror under `tests/unit/menubar/` and `tests/unit/audio/`.

---

## Task 1: `paths.py` — app data directory resolution

**Files:**
- Create: `src/trbc_menubar/__init__.py`
- Create: `src/trbc_menubar/paths.py`
- Test: `tests/unit/menubar/__init__.py`, `tests/unit/menubar/test_paths.py`

- [ ] **Step 1: Create package markers**

```bash
mkdir -p src/trbc_menubar tests/unit/menubar
touch src/trbc_menubar/__init__.py tests/unit/menubar/__init__.py
```

- [ ] **Step 2: Write the failing test**

`tests/unit/menubar/test_paths.py`:

```python
from pathlib import Path
from trbc_menubar import paths


def test_app_data_dir_honors_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("TRBC_APP_DIR", str(tmp_path))
    assert paths.app_data_dir() == tmp_path
    assert paths.app_data_dir().is_dir()  # created on access


def test_default_app_data_dir_is_application_support(monkeypatch):
    monkeypatch.delenv("TRBC_APP_DIR", raising=False)
    assert paths.app_data_dir() == (
        Path.home() / "Library" / "Application Support" / "TRBC Translator"
    )


def test_derived_paths_live_under_app_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("TRBC_APP_DIR", str(tmp_path))
    assert paths.config_path() == tmp_path / "config.yaml"
    assert paths.prefs_path() == tmp_path / "prefs.json"
    assert paths.models_dir() == tmp_path / "models"
    assert paths.transcripts_dir() == tmp_path / "transcripts"
    assert paths.models_dir().is_dir()  # dir paths are created
```

- [ ] **Step 3: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_paths.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'trbc_menubar.paths'`

- [ ] **Step 4: Write minimal implementation**

`src/trbc_menubar/paths.py`:

```python
import os
from pathlib import Path


def app_data_dir() -> Path:
    """Root for all app state. Override with TRBC_APP_DIR (tests/dev); defaults to the
    standard macOS Application Support location. Created on access."""
    override = os.environ.get("TRBC_APP_DIR")
    base = Path(override) if override else (
        Path.home() / "Library" / "Application Support" / "TRBC Translator"
    )
    base.mkdir(parents=True, exist_ok=True)
    return base


def config_path() -> Path:
    return app_data_dir() / "config.yaml"


def prefs_path() -> Path:
    return app_data_dir() / "prefs.json"


def _subdir(name: str) -> Path:
    d = app_data_dir() / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir() -> Path:
    return _subdir("models")


def transcripts_dir() -> Path:
    return _subdir("transcripts")
```

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_paths.py -v`
Expected: PASS (3 passed)

- [ ] **Step 6: Commit**

```bash
git add src/trbc_menubar/__init__.py src/trbc_menubar/paths.py tests/unit/menubar
git commit -m "feat(menubar): app data dir + path resolution"
```

---

## Task 2: `keychain.py` — secure API key storage

**Files:**
- Create: `src/trbc_menubar/keychain.py`
- Test: `tests/unit/menubar/test_keychain.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_keychain.py`:

```python
from unittest.mock import patch
from trbc_menubar import keychain


def test_set_then_get_round_trips():
    with patch("keyring.set_password") as setp, patch("keyring.get_password") as getp:
        keychain.set_key("sk-ant-123")
        setp.assert_called_once_with("trbc-translator", "anthropic_api_key", "sk-ant-123")
        getp.return_value = "sk-ant-123"
        assert keychain.get_key() == "sk-ant-123"


def test_has_key_true_when_present():
    with patch("keyring.get_password", return_value="sk-ant-123"):
        assert keychain.has_key() is True


def test_has_key_false_when_absent_or_blank():
    with patch("keyring.get_password", return_value=None):
        assert keychain.has_key() is False
    with patch("keyring.get_password", return_value=""):
        assert keychain.has_key() is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_keychain.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'trbc_menubar.keychain'`

- [ ] **Step 3: Write minimal implementation**

`src/trbc_menubar/keychain.py`:

```python
import keyring

SERVICE = "trbc-translator"
ACCOUNT = "anthropic_api_key"


def get_key() -> str | None:
    return keyring.get_password(SERVICE, ACCOUNT)


def set_key(value: str) -> None:
    keyring.set_password(SERVICE, ACCOUNT, value)


def has_key() -> bool:
    return bool(get_key())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_keychain.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/keychain.py tests/unit/menubar/test_keychain.py
git commit -m "feat(menubar): Keychain-backed API key storage"
```

---

## Task 3: `settings.py` — app prefs (prefs.json)

**Files:**
- Create: `src/trbc_menubar/settings.py`
- Test: `tests/unit/menubar/test_settings_prefs.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_settings_prefs.py`:

```python
from trbc_menubar import settings


def test_load_prefs_returns_defaults_when_absent(tmp_path):
    prefs = settings.load_prefs(tmp_path / "prefs.json")
    assert prefs == {"launch_at_login": False, "start_on_launch": False}


def test_save_then_load_round_trips(tmp_path):
    p = tmp_path / "prefs.json"
    settings.save_prefs(p, {"launch_at_login": True, "start_on_launch": False})
    assert settings.load_prefs(p) == {"launch_at_login": True, "start_on_launch": False}


def test_load_prefs_fills_missing_keys_with_defaults(tmp_path):
    p = tmp_path / "prefs.json"
    p.write_text('{"launch_at_login": true}')
    assert settings.load_prefs(p) == {"launch_at_login": True, "start_on_launch": False}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_settings_prefs.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'trbc_menubar.settings'`

- [ ] **Step 3: Write minimal implementation**

`src/trbc_menubar/settings.py`:

```python
import json
from pathlib import Path

DEFAULT_PREFS = {"launch_at_login": False, "start_on_launch": False}


def load_prefs(path: Path) -> dict:
    prefs = dict(DEFAULT_PREFS)
    if Path(path).exists():
        prefs.update(json.loads(Path(path).read_text()))
    return prefs


def save_prefs(path: Path, prefs: dict) -> None:
    Path(path).write_text(json.dumps(prefs, indent=2))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_settings_prefs.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/settings.py tests/unit/menubar/test_settings_prefs.py
git commit -m "feat(menubar): app prefs (launch_at_login, start_on_launch)"
```

---

## Task 4: `settings.py` — config.yaml read/write + device setters

**Files:**
- Modify: `src/trbc_menubar/settings.py`
- Test: `tests/unit/menubar/test_settings_config.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_settings_config.py`:

```python
from trbc_menubar import settings

SAMPLE = """
environment: dev
audio:
  input_device: BlackHole 16ch
  output_device: AirPods
  output_channel_map:
    es: 0
languages:
  - {code: es, name: Spanish, tts_voice: es_ES-sharvard-medium, enabled: true}
stt: {model: small.en, language: en}
translation: {model: claude-haiku-4-5}
"""


def test_read_config_returns_dict(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(SAMPLE)
    cfg = settings.read_config(p)
    assert cfg["audio"]["input_device"] == "BlackHole 16ch"


def test_set_devices_writes_and_round_trips(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(SAMPLE)
    settings.set_input_device(p, "USB Mic")
    settings.set_output_device(p, "BlackHole 16ch")
    cfg = settings.read_config(p)
    assert cfg["audio"]["input_device"] == "USB Mic"
    assert cfg["audio"]["output_device"] == "BlackHole 16ch"
    # untouched sections preserved
    assert cfg["stt"]["model"] == "small.en"
    assert cfg["languages"][0]["code"] == "es"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_settings_config.py -v`
Expected: FAIL with `AttributeError: module 'trbc_menubar.settings' has no attribute 'read_config'`

- [ ] **Step 3: Write minimal implementation**

Append to `src/trbc_menubar/settings.py`:

```python
import yaml


def read_config(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text()) or {}


def write_config(path: Path, cfg: dict) -> None:
    Path(path).write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))


def _update(path: Path, mutate) -> None:
    cfg = read_config(path)
    cfg.setdefault("audio", {})
    mutate(cfg)
    write_config(path, cfg)


def set_input_device(path: Path, name: str) -> None:
    _update(path, lambda cfg: cfg["audio"].__setitem__("input_device", name))


def set_output_device(path: Path, name: str) -> None:
    _update(path, lambda cfg: cfg["audio"].__setitem__("output_device", name))
```

Add `import yaml` at the top of the file with the other imports (do not duplicate if present).

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_settings_config.py -v`
Expected: PASS (2 passed)

> Note: `yaml.safe_dump` does not preserve YAML comments. The app owns `config.yaml`, so normalization on write is acceptable; document this in the manual checklist.

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/settings.py tests/unit/menubar/test_settings_config.py
git commit -m "feat(menubar): read/write config.yaml + device setters"
```

---

## Task 5: `settings.py` — translation list, mutation, validation

**Files:**
- Modify: `src/trbc_menubar/settings.py`
- Test: `tests/unit/menubar/test_settings_translations.py`

A "translation" is the merge of a `languages[]` entry with its `audio.output_channel_map[code]`:
`{"code","name","tts_voice","enabled","output_channel"}`.

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_settings_translations.py`:

```python
import pytest
from trbc_menubar import settings


def base_cfg():
    return {
        "audio": {"output_channel_map": {"es": 0}},
        "languages": [
            {"code": "es", "name": "Spanish",
             "tts_voice": "es_ES-sharvard-medium", "enabled": True},
        ],
    }


def test_list_translations_merges_channel_map():
    t = settings.list_translations(base_cfg())
    assert t == [{"code": "es", "name": "Spanish",
                  "tts_voice": "es_ES-sharvard-medium",
                  "enabled": True, "output_channel": 0}]


def test_add_translation_appends_and_maps_channel():
    cfg = settings.add_translation(base_cfg(), "fr", "French",
                                   "fr_FR-siwis-medium", output_channel=1)
    codes = [l["code"] for l in cfg["languages"]]
    assert codes == ["es", "fr"]
    assert cfg["audio"]["output_channel_map"]["fr"] == 1


def test_set_translation_updates_fields():
    cfg = settings.set_translation(base_cfg(), "es", enabled=False,
                                   tts_voice="es_MX-ald-medium", output_channel=2)
    es = cfg["languages"][0]
    assert es["enabled"] is False
    assert es["tts_voice"] == "es_MX-ald-medium"
    assert cfg["audio"]["output_channel_map"]["es"] == 2


def test_remove_translation_drops_language_and_channel():
    cfg = settings.remove_translation(base_cfg(), "es")
    assert cfg["languages"] == []
    assert "es" not in cfg["audio"]["output_channel_map"]


def test_enabled_translations_filters_disabled():
    cfg = settings.set_translation(base_cfg(), "es", enabled=False)
    assert settings.enabled_translations(cfg) == []


def test_validate_rejects_duplicate_channel():
    cfg = settings.add_translation(base_cfg(), "fr", "French",
                                   "fr_FR-siwis-medium", output_channel=0)  # collides with es
    with pytest.raises(ValueError, match="channel"):
        settings.validate_translations(
            cfg, installed_voices={"es_ES-sharvard-medium", "fr_FR-siwis-medium"},
            device_channels=16)


def test_validate_rejects_missing_voice():
    with pytest.raises(ValueError, match="voice"):
        settings.validate_translations(
            base_cfg(), installed_voices=set(), device_channels=16)


def test_validate_rejects_channel_out_of_range():
    cfg = settings.set_translation(base_cfg(), "es", output_channel=20)
    with pytest.raises(ValueError, match="channel"):
        settings.validate_translations(
            cfg, installed_voices={"es_ES-sharvard-medium"}, device_channels=16)


def test_validate_passes_for_valid_config():
    settings.validate_translations(
        base_cfg(), installed_voices={"es_ES-sharvard-medium"}, device_channels=16)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_settings_translations.py -v`
Expected: FAIL with `AttributeError: module 'trbc_menubar.settings' has no attribute 'list_translations'`

- [ ] **Step 3: Write minimal implementation**

Append to `src/trbc_menubar/settings.py`:

```python
import copy


def _channel_map(cfg: dict) -> dict:
    return cfg.setdefault("audio", {}).setdefault("output_channel_map", {})


def list_translations(cfg: dict) -> list[dict]:
    chmap = cfg.get("audio", {}).get("output_channel_map", {})
    out = []
    for lang in cfg.get("languages", []):
        out.append({
            "code": lang["code"],
            "name": lang["name"],
            "tts_voice": lang["tts_voice"],
            "enabled": lang.get("enabled", True),
            "output_channel": chmap.get(lang["code"]),
        })
    return out


def enabled_translations(cfg: dict) -> list[dict]:
    return [t for t in list_translations(cfg) if t["enabled"]]


def add_translation(cfg, code, name, tts_voice, output_channel, enabled=True) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("languages", []).append(
        {"code": code, "name": name, "tts_voice": tts_voice, "enabled": enabled})
    _channel_map(cfg)[code] = output_channel
    return cfg


def set_translation(cfg, code, **changes) -> dict:
    cfg = copy.deepcopy(cfg)
    for lang in cfg.get("languages", []):
        if lang["code"] == code:
            for key in ("name", "tts_voice", "enabled"):
                if key in changes:
                    lang[key] = changes[key]
            if "output_channel" in changes:
                _channel_map(cfg)[code] = changes["output_channel"]
            break
    return cfg


def remove_translation(cfg, code) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg["languages"] = [l for l in cfg.get("languages", []) if l["code"] != code]
    _channel_map(cfg).pop(code, None)
    return cfg


def validate_translations(cfg, installed_voices: set[str], device_channels: int) -> None:
    enabled = enabled_translations(cfg)
    seen_codes, seen_channels = set(), set()
    for t in enabled:
        if t["code"] in seen_codes:
            raise ValueError(f"duplicate language code: {t['code']}")
        seen_codes.add(t["code"])
        if t["tts_voice"] not in installed_voices:
            raise ValueError(f"voice not installed for {t['code']}: {t['tts_voice']}")
        ch = t["output_channel"]
        if ch is None or ch < 0 or ch >= device_channels:
            raise ValueError(f"output channel out of range for {t['code']}: {ch}")
        if ch in seen_channels:
            raise ValueError(f"duplicate output channel: {ch}")
        seen_channels.add(ch)
```

Add `import copy` at the top with the other imports.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_settings_translations.py -v`
Expected: PASS (9 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/settings.py tests/unit/menubar/test_settings_translations.py
git commit -m "feat(menubar): translation list/mutation/validation helpers"
```

---

## Task 6: `models.py` — installed voices + presence checks

**Files:**
- Create: `src/trbc_menubar/models.py`
- Test: `tests/unit/menubar/test_models_present.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_models_present.py`:

```python
from trbc_menubar import models


def test_installed_voices_lists_onnx_stems(tmp_path):
    (tmp_path / "es_ES-sharvard-medium.onnx").touch()
    (tmp_path / "es_ES-sharvard-medium.onnx.json").touch()
    (tmp_path / "fr_FR-siwis-medium.onnx").touch()
    assert models.installed_voices(tmp_path) == {
        "es_ES-sharvard-medium", "fr_FR-siwis-medium"}


def test_voice_present(tmp_path):
    (tmp_path / "es_ES-sharvard-medium.onnx").touch()
    assert models.voice_present(tmp_path, "es_ES-sharvard-medium") is True
    assert models.voice_present(tmp_path, "fr_FR-siwis-medium") is False


def test_stt_present_finds_model_bin(tmp_path):
    snap = tmp_path / "models--Systran--faster-whisper-small.en" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "model.bin").touch()
    assert models.stt_present(tmp_path, "small.en") is True
    assert models.stt_present(tmp_path, "medium.en") is False


def test_models_present_requires_stt_and_all_voices(tmp_path):
    snap = tmp_path / "models--Systran--faster-whisper-small.en" / "snapshots" / "a"
    snap.mkdir(parents=True)
    (snap / "model.bin").touch()
    (tmp_path / "es_ES-sharvard-medium.onnx").touch()
    assert models.models_present(tmp_path, "small.en", ["es_ES-sharvard-medium"]) is True
    assert models.models_present(
        tmp_path, "small.en", ["es_ES-sharvard-medium", "fr_FR-siwis-medium"]) is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_models_present.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'trbc_menubar.models'`

- [ ] **Step 3: Write minimal implementation**

`src/trbc_menubar/models.py`:

```python
from pathlib import Path


def installed_voices(models_dir: Path) -> set[str]:
    return {p.stem for p in Path(models_dir).glob("*.onnx")}


def voice_present(models_dir: Path, voice_id: str) -> bool:
    return (Path(models_dir) / f"{voice_id}.onnx").exists()


def stt_present(models_dir: Path, model_size: str) -> bool:
    # faster-whisper downloads to <root>/models--Systran--faster-whisper-<size>/snapshots/*/model.bin
    return any(Path(models_dir).glob(f"*faster-whisper-{model_size}/**/model.bin"))


def models_present(models_dir: Path, model_size: str, voice_ids) -> bool:
    return stt_present(models_dir, model_size) and all(
        voice_present(models_dir, v) for v in voice_ids)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_models_present.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/models.py tests/unit/menubar/test_models_present.py
git commit -m "feat(menubar): installed voice listing + model presence checks"
```

---

## Task 7: `models.py` — voice catalog from Piper voices index

**Files:**
- Modify: `src/trbc_menubar/models.py`
- Test: `tests/unit/menubar/test_models_catalog.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_models_catalog.py`:

```python
from trbc_menubar import models

FAKE_INDEX = {
    "es_ES-sharvard-medium": {
        "key": "es_ES-sharvard-medium", "quality": "medium",
        "language": {"name_english": "Spanish", "code": "es_ES"},
        "files": {"es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx":
                  {"size_bytes": 63000000},
                  "es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx.json":
                  {"size_bytes": 5000}},
    },
    "fr_FR-siwis-medium": {
        "key": "fr_FR-siwis-medium", "quality": "medium",
        "language": {"name_english": "French", "code": "fr_FR"},
        "files": {"fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx":
                  {"size_bytes": 60000000}},
    },
}


def test_list_catalog_parses_and_sorts_by_language():
    cat = models.list_catalog(loader=lambda: FAKE_INDEX)
    assert [c["id"] for c in cat] == ["fr_FR-siwis-medium", "es_ES-sharvard-medium"]
    fr = cat[0]
    assert fr["language"] == "French"
    assert fr["quality"] == "medium"
    assert fr["size_bytes"] == 60000000


def test_list_catalog_size_sums_only_onnx():
    cat = models.list_catalog(loader=lambda: FAKE_INDEX)
    es = next(c for c in cat if c["id"] == "es_ES-sharvard-medium")
    assert es["size_bytes"] == 63000000  # .onnx only, excludes .onnx.json
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_models_catalog.py -v`
Expected: FAIL with `AttributeError: module 'trbc_menubar.models' has no attribute 'list_catalog'`

- [ ] **Step 3: Write minimal implementation**

Append to `src/trbc_menubar/models.py`:

```python
import json
from urllib.request import urlopen

_VOICES_JSON = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/voices.json?download=true"
)


def _default_loader() -> dict:
    with urlopen(_VOICES_JSON) as response:  # network; injected in tests
        return json.load(response)


def list_catalog(loader=_default_loader) -> list[dict]:
    """Piper voices grouped/sorted by language then id. Each entry:
    {id, language, code, quality, size_bytes (the .onnx model only)}."""
    index = loader()
    catalog = []
    for vid, meta in index.items():
        onnx_bytes = sum(
            f["size_bytes"] for path, f in meta.get("files", {}).items()
            if path.endswith(".onnx"))
        catalog.append({
            "id": vid,
            "language": meta["language"]["name_english"],
            "code": meta["language"]["code"],
            "quality": meta.get("quality", ""),
            "size_bytes": onnx_bytes,
        })
    catalog.sort(key=lambda c: (c["language"], c["id"]))
    return catalog
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_models_catalog.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/models.py tests/unit/menubar/test_models_catalog.py
git commit -m "feat(menubar): Piper voice catalog from voices.json"
```

---

## Task 8: `models.py` — voice + STT download with progress

**Files:**
- Modify: `src/trbc_menubar/models.py`
- Test: `tests/unit/menubar/test_models_download.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_models_download.py`:

```python
import io
from unittest.mock import patch
from trbc_menubar import models


class FakeResponse(io.BytesIO):
    def __init__(self, data, length):
        super().__init__(data)
        self.headers = {"Content-Length": str(length)}
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def test_download_voice_writes_files_and_reports_progress(tmp_path):
    payload = b"x" * 1000
    seen = []
    # one response per urlopen call: .onnx then .onnx.json
    responses = [FakeResponse(payload, 1000), FakeResponse(b"{}", 2)]
    with patch("trbc_menubar.models.urlopen", side_effect=responses):
        models.download_voice("es_ES-sharvard-medium", tmp_path,
                              progress_cb=lambda done, total: seen.append((done, total)))
    assert (tmp_path / "es_ES-sharvard-medium.onnx").read_bytes() == payload
    assert (tmp_path / "es_ES-sharvard-medium.onnx.json").exists()
    assert seen[-1][0] == seen[-1][1]  # finished: done == total
    assert seen[0][1] == 1000          # total taken from Content-Length


def test_download_voice_rejects_bad_id(tmp_path):
    import pytest
    with pytest.raises(ValueError, match="pattern"):
        models.download_voice("not-a-voice", tmp_path)


def test_download_stt_invokes_whisper_with_download_root(tmp_path):
    with patch("trbc_menubar.models.WhisperModel") as wm:
        models.download_stt("small.en", tmp_path, progress_cb=lambda d, t: None)
    assert wm.call_args.kwargs["download_root"] == str(tmp_path)
    assert wm.call_args.args[0] == "small.en"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_models_download.py -v`
Expected: FAIL with `AttributeError: module 'trbc_menubar.models' has no attribute 'download_voice'`

- [ ] **Step 3: Write minimal implementation**

Append to `src/trbc_menubar/models.py`:

```python
import re
from faster_whisper import WhisperModel

# Mirrors piper.download_voices URL + pattern so we can stream with byte progress.
_URL_FORMAT = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
    "{lang_family}/{lang_code}/{voice_name}/{voice_quality}/"
    "{lang_code}-{voice_name}-{voice_quality}{extension}?download=true"
)
_VOICE_PATTERN = re.compile(
    r"^(?P<lang_family>[^_]+)_(?P<lang_region>[^-]+)-(?P<voice_name>.+)-(?P<voice_quality>[^-]+)$"
)


def _stream_to_file(url, dest, progress_cb, base_done, grand_total):
    with urlopen(url) as response:
        length = int(response.headers.get("Content-Length") or 0)
        done = base_done
        with open(dest, "wb") as f:
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb:
                    progress_cb(done, grand_total or length or done)
    return done


def download_voice(voice_id: str, models_dir: Path, progress_cb=None) -> None:
    m = _VOICE_PATTERN.match(voice_id.strip())
    if not m:
        raise ValueError(
            f"Voice {voice_id!r} did not match pattern <lang>-<name>-<quality>")
    lang_code = f"{m['lang_family']}_{m['lang_region']}"
    args = {"lang_family": m["lang_family"], "lang_code": lang_code,
            "voice_name": m["voice_name"], "voice_quality": m["voice_quality"]}
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    onnx_url = _URL_FORMAT.format(extension=".onnx", **args)
    json_url = _URL_FORMAT.format(extension=".onnx.json", **args)
    done = _stream_to_file(onnx_url, models_dir / f"{voice_id}.onnx",
                           progress_cb, 0, 0)
    _stream_to_file(json_url, models_dir / f"{voice_id}.onnx.json",
                    progress_cb, done, 0)
    if progress_cb:
        progress_cb(done, done)  # ensure a terminal done==total tick


def download_stt(model_size: str, models_dir: Path, progress_cb=None) -> None:
    # huggingface_hub does not expose byte progress here; report coarse start/finish.
    if progress_cb:
        progress_cb(0, 1)
    WhisperModel(model_size, device="cpu", compute_type="int8",
                 download_root=str(models_dir))
    if progress_cb:
        progress_cb(1, 1)


def repair(models_dir: Path, model_size: str, voice_ids, progress_cb=None) -> None:
    download_stt(model_size, models_dir, progress_cb)
    for vid in voice_ids:
        download_voice(vid, models_dir, progress_cb)
```

> Note: progress for a single `.onnx` is byte-accurate via `Content-Length`; the trailing `progress_cb(done, done)` guarantees a final 100% tick. STT progress is coarse (start/finish) — documented in the manual checklist.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_models_download.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/models.py tests/unit/menubar/test_models_download.py
git commit -m "feat(menubar): voice/STT download with progress + repair"
```

---

## Task 9: `controller.py` — child-process lifecycle

**Files:**
- Create: `src/trbc_menubar/controller.py`
- Test: `tests/unit/menubar/test_controller.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_controller.py`:

```python
import signal
import subprocess
from unittest.mock import MagicMock
from trbc_menubar.controller import Controller


def make_proc(poll_return=None):
    proc = MagicMock()
    proc.poll.return_value = poll_return  # None = running
    return proc


def test_start_spawns_child_with_key_in_env_and_cwd(tmp_path):
    proc = make_proc()
    spawn = MagicMock(return_value=proc)
    c = Controller(spawn=spawn, app_dir=tmp_path, python="/usr/bin/python3")
    c.start(env_extra={"ANTHROPIC_API_KEY": "sk-ant-1"})
    cmd = spawn.call_args.kwargs["cmd"]
    assert cmd == ["/usr/bin/python3", "-m", "trbc"]
    assert spawn.call_args.kwargs["cwd"] == tmp_path
    assert spawn.call_args.kwargs["env"]["ANTHROPIC_API_KEY"] == "sk-ant-1"
    assert c.is_running() is True


def test_start_is_idempotent_while_running(tmp_path):
    spawn = MagicMock(return_value=make_proc())
    c = Controller(spawn=spawn, app_dir=tmp_path)
    c.start(env_extra={})
    c.start(env_extra={})
    assert spawn.call_count == 1  # already running, not respawned


def test_stop_terminates_then_kills_on_timeout(tmp_path):
    proc = make_proc()
    proc.wait.side_effect = subprocess.TimeoutExpired(cmd="trbc", timeout=3)
    c = Controller(spawn=MagicMock(return_value=proc), app_dir=tmp_path)
    c.start(env_extra={})
    c.stop(timeout=3)
    proc.terminate.assert_called_once()
    proc.kill.assert_called_once()  # escalated after wait timed out
    assert c.is_running() is False


def test_stop_terminate_only_when_exits_in_time(tmp_path):
    proc = make_proc()
    proc.wait.return_value = 0  # exits cleanly
    c = Controller(spawn=MagicMock(return_value=proc), app_dir=tmp_path)
    c.start(env_extra={})
    c.stop(timeout=3)
    proc.terminate.assert_called_once()
    proc.kill.assert_not_called()


def test_reload_sends_sighup(tmp_path):
    proc = make_proc()
    c = Controller(spawn=MagicMock(return_value=proc), app_dir=tmp_path)
    c.start(env_extra={})
    c.reload()
    proc.send_signal.assert_called_once_with(signal.SIGHUP)


def test_is_running_reflects_child_exit(tmp_path):
    proc = make_proc(poll_return=1)  # already exited
    c = Controller(spawn=MagicMock(return_value=proc), app_dir=tmp_path)
    c.start(env_extra={})
    assert c.is_running() is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_controller.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'trbc_menubar.controller'`

- [ ] **Step 3: Write minimal implementation**

`src/trbc_menubar/controller.py`:

```python
import os
import signal
import subprocess
import sys
from pathlib import Path


def _default_spawn(cmd, cwd, env):
    return subprocess.Popen(cmd, cwd=cwd, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Controller:
    """Owns the `python -m trbc` pipeline child: start (with the API key injected into
    its env), stop (SIGTERM then SIGKILL), and reload (SIGHUP for live device/channel
    reconnect). The spawn function is injected so the lifecycle logic is unit-testable."""

    def __init__(self, spawn=_default_spawn, app_dir: Path = None, python: str = None):
        self._spawn = spawn
        self._app_dir = Path(app_dir) if app_dir else Path.cwd()
        self._python = python or sys.executable
        self._proc = None

    def start(self, env_extra: dict) -> None:
        if self.is_running():
            return
        env = dict(os.environ)
        env.update(env_extra or {})
        self._proc = self._spawn(
            cmd=[self._python, "-m", "trbc"], cwd=self._app_dir, env=env)

    def stop(self, timeout: float = 3.0) -> None:
        if self._proc is None:
            return
        self._proc.terminate()
        try:
            self._proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        self._proc = None

    def reload(self) -> None:
        if self.is_running():
            self._proc.send_signal(signal.SIGHUP)

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_controller.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/controller.py tests/unit/menubar/test_controller.py
git commit -m "feat(menubar): pipeline child lifecycle controller"
```

---

## Task 10: `login_item.py` — launch at login

**Files:**
- Create: `src/trbc_menubar/login_item.py`
- Test: `tests/unit/menubar/test_login_item.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/menubar/test_login_item.py`:

```python
from unittest.mock import patch
from trbc_menubar import login_item


def test_render_plist_contains_label_and_args():
    xml = login_item.render_plist(
        label="com.trbc.translator",
        program_args=["/Applications/TRBC Translator.app/Contents/MacOS/TRBC Translator"],
        run_at_load=True)
    assert "com.trbc.translator" in xml
    assert "<key>RunAtLoad</key>" in xml
    assert "<true/>" in xml
    assert "/Applications/TRBC Translator.app/Contents/MacOS/TRBC Translator" in xml


def test_enable_writes_plist_and_bootstraps(tmp_path):
    plist = tmp_path / "com.trbc.translator.plist"
    with patch("trbc_menubar.login_item.plist_path", return_value=plist), \
         patch("trbc_menubar.login_item.subprocess.run") as run:
        login_item.enable(["/Applications/TRBC Translator.app/Contents/MacOS/TRBC Translator"])
    assert plist.exists()
    assert login_item.is_enabled() is True
    run.assert_called()  # launchctl bootstrap invoked


def test_disable_removes_plist(tmp_path):
    plist = tmp_path / "com.trbc.translator.plist"
    plist.write_text("x")
    with patch("trbc_menubar.login_item.plist_path", return_value=plist), \
         patch("trbc_menubar.login_item.subprocess.run"):
        login_item.disable()
    assert not plist.exists()
    assert login_item.is_enabled() is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/menubar/test_login_item.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'trbc_menubar.login_item'`

- [ ] **Step 3: Write minimal implementation**

`src/trbc_menubar/login_item.py`:

```python
import os
import subprocess
from pathlib import Path

LABEL = "com.trbc.translator"


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def render_plist(label: str, program_args: list[str], run_at_load: bool = True) -> str:
    args_xml = "\n".join(f"        <string>{a}</string>" for a in program_args)
    run = "<true/>" if run_at_load else "<false/>"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{label}</string>
    <key>ProgramArguments</key>
    <array>
{args_xml}
    </array>
    <key>RunAtLoad</key>
    {run}
</dict>
</plist>
"""


def enable(program_args: list[str]) -> None:
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_plist(LABEL, program_args, run_at_load=True))
    uid = os.getuid()
    subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], check=False)


def disable() -> None:
    path = plist_path()
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], check=False)
    if path.exists():
        path.unlink()


def is_enabled() -> bool:
    return plist_path().exists()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/menubar/test_login_item.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/login_item.py tests/unit/menubar/test_login_item.py
git commit -m "feat(menubar): launch-at-login via LaunchAgent plist"
```

---

## Task 11: `OutputMixer` — concurrent multi-channel playback

**Files:**
- Create: `src/trbc/audio/mixer.py`
- Test: `tests/unit/audio/test_mixer.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/audio/test_mixer.py`:

```python
import numpy as np
from unittest.mock import patch
from trbc.audio.mixer import OutputMixer


def _caps(rate=48000, max_ch=16):
    return patch("sounddevice.query_devices", return_value={
        "default_samplerate": rate, "max_output_channels": max_ch})


def test_callback_routes_each_clip_to_its_channel():
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    mix._stream_channels = 2
    mix._clips = [
        {"channel": 0, "samples": np.full(4, 0.5, np.float32), "pos": 0},
        {"channel": 1, "samples": np.full(4, 0.25, np.float32), "pos": 0},
    ]
    out = np.zeros((4, 2), dtype=np.float32)
    mix._callback(out, 4, None, None)
    assert np.allclose(out[:, 0], 0.5)
    assert np.allclose(out[:, 1], 0.25)


def test_callback_sums_overlapping_clips_on_same_channel():
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    mix._stream_channels = 2
    mix._clips = [
        {"channel": 0, "samples": np.full(4, 0.3, np.float32), "pos": 0},
        {"channel": 0, "samples": np.full(4, 0.2, np.float32), "pos": 0},
    ]
    out = np.zeros((4, 2), dtype=np.float32)
    mix._callback(out, 4, None, None)
    assert np.allclose(out[:, 0], 0.5)  # summed


def test_callback_drops_finished_clips():
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    mix._stream_channels = 2
    mix._clips = [{"channel": 0, "samples": np.ones(4, np.float32), "pos": 0}]
    out = np.zeros((4, 2), dtype=np.float32)
    mix._callback(out, 4, None, None)
    assert mix._clips == []


async def test_play_opens_at_device_rate_and_queues_resampled_clip():
    pcm = np.full(480, 16384, dtype=np.int16).tobytes()
    with _caps(rate=48000, max_ch=16), patch("sounddevice.OutputStream") as cls:
        mix = OutputMixer(num_channels=2, sample_rate=22050)
        await mix.play(1, pcm)
    assert cls.call_args.kwargs["samplerate"] == 48000
    assert cls.call_args.kwargs["channels"] == 2
    assert cls.call_args.kwargs["callback"] is mix._callback
    assert len(mix._clips) == 1
    assert mix._clips[0]["channel"] == 1
    assert len(mix._clips[0]["samples"]) > 480  # upsampled 22050 -> 48000


async def test_play_strict_never_substitutes_offline_device():
    pcm = np.zeros(480, dtype=np.int16).tobytes()

    def fake_query(device=None, kind=None):
        if device is None and kind is None:
            return [{"name": "Built-in", "max_input_channels": 1, "max_output_channels": 2}]
        return {"default_samplerate": 48000, "max_output_channels": 2}

    with patch("sounddevice.query_devices", side_effect=fake_query), \
         patch("sounddevice.OutputStream") as cls:
        mix = OutputMixer(num_channels=2, device="BlackHole", sample_rate=22050)
        await mix.play(0, pcm)
    assert cls.call_count == 0
    assert mix.is_down() is True


def test_close_is_idempotent():
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    mix.close()
    mix.close()  # must not raise
    assert mix._stream is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/audio/test_mixer.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'trbc.audio.mixer'`

- [ ] **Step 3: Write minimal implementation**

`src/trbc/audio/mixer.py`:

```python
import asyncio
import logging
import threading
import time
import numpy as np
import sounddevice as sd

from trbc.audio import devices

logger = logging.getLogger(__name__)


class OutputMixer:
    """One OutputStream on a multichannel device that plays N languages CONCURRENTLY,
    each on its own channel. Because every language translates the same English, clips
    overlap in time; a callback sums all active clips into their target channels. Strict
    configured-only device behavior mirrors AudioOutput (backoff, is_down, clear_backoff,
    close) so the orchestrator's device monitor works unchanged."""

    _FADE_MS = 5
    _REOPEN_BACKOFF_S = 2.0

    def __init__(self, num_channels: int, device=None, sample_rate: int = 22050):
        self._num_channels = num_channels
        self._device = device
        self._src_rate = sample_rate
        self._stream: sd.OutputStream | None = None
        self._stream_rate = sample_rate
        self._stream_channels = num_channels
        self._clips: list[dict] = []
        self._clips_lock = threading.Lock()
        self._last_fail = 0.0
        self._failed = False

    # --- realtime mixing callback --------------------------------------------------

    def _callback(self, outdata, frames, time_info, status) -> None:
        outdata.fill(0.0)
        with self._clips_lock:
            for clip in self._clips:
                chunk = clip["samples"][clip["pos"]:clip["pos"] + frames]
                n = len(chunk)
                if n:
                    outdata[:n, clip["channel"]] += chunk
                clip["pos"] += n
            self._clips = [c for c in self._clips if c["pos"] < len(c["samples"])]

    # --- opening -------------------------------------------------------------------

    def _open(self) -> None:
        with devices.audio_lock:
            idx = devices.find_output_device(self._device)  # raises if offline
            info = sd.query_devices(idx, "output")
            rate = int(info.get("default_samplerate") or self._src_rate)
            max_ch = max(int(info.get("max_output_channels") or self._num_channels), 1)
            channels = min(self._num_channels, max_ch)
            stream = sd.OutputStream(samplerate=rate, channels=channels, device=idx,
                                     dtype="float32", callback=self._callback)
            stream.start()
            self._stream = stream
            self._stream_rate = rate
            self._stream_channels = channels
        logger.info("Output mixer open: device=%r rate=%d channels=%d",
                    self._device, rate, channels)

    # --- clip preparation ----------------------------------------------------------

    def _resample(self, samples: np.ndarray) -> np.ndarray:
        if self._stream_rate == self._src_rate or len(samples) == 0:
            return samples
        n = max(1, round(len(samples) * self._stream_rate / self._src_rate))
        resampled = np.interp(
            np.linspace(0, len(samples) - 1, n), np.arange(len(samples)), samples)
        return resampled.astype(np.float32)

    def _prepare(self, pcm_bytes: bytes) -> np.ndarray:
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        samples = np.ascontiguousarray(self._resample(samples))
        n = min(int(self._stream_rate * self._FADE_MS / 1000), len(samples) // 2)
        if n > 0:
            ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
            samples[:n] *= ramp
            samples[-n:] *= ramp[::-1]
        return samples

    # --- playback ------------------------------------------------------------------

    async def play(self, channel: int, pcm_bytes: bytes) -> None:
        if self._stream is None:
            if time.monotonic() - self._last_fail < self._REOPEN_BACKOFF_S:
                return
            try:
                self._open()
                self._failed = False
            except Exception:
                self._last_fail = time.monotonic()
                self._failed = True
                logger.warning("Output device %r unavailable; audio dropped", self._device)
                return
        samples = self._prepare(pcm_bytes)
        ch = channel if channel < self._stream_channels else 0
        with self._clips_lock:
            self._clips.append({"channel": ch, "samples": samples, "pos": 0})

    def is_down(self) -> bool:
        return self._failed

    def clear_backoff(self) -> None:
        self._last_fail = 0.0

    def close(self) -> None:
        with devices.audio_lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:
                    pass
                self._stream = None
        with self._clips_lock:
            self._clips.clear()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/audio/test_mixer.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/mixer.py tests/unit/audio/test_mixer.py
git commit -m "feat(audio): OutputMixer for concurrent multi-channel playback"
```

---

## Task 12: `MixerChannel` adapter

**Files:**
- Modify: `src/trbc/audio/mixer.py`
- Test: `tests/unit/audio/test_mixer_channel.py`

The adapter lets each `LanguagePipeline` keep calling `output.play(pcm)` / `is_down()` /
`clear_backoff()` / `close()` unchanged while sharing one mixer.

- [ ] **Step 1: Write the failing test**

`tests/unit/audio/test_mixer_channel.py`:

```python
from unittest.mock import MagicMock, AsyncMock
from trbc.audio.mixer import MixerChannel


async def test_play_forwards_to_mixer_with_channel():
    mixer = MagicMock()
    mixer.play = AsyncMock()
    ch = MixerChannel(mixer, channel=3)
    await ch.play(b"pcm")
    mixer.play.assert_awaited_once_with(3, b"pcm")


def test_state_methods_delegate_to_mixer():
    mixer = MagicMock()
    mixer.is_down.return_value = True
    ch = MixerChannel(mixer, channel=0)
    assert ch.is_down() is True
    ch.clear_backoff()
    mixer.clear_backoff.assert_called_once()
    ch.close()
    mixer.close.assert_called_once()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/audio/test_mixer_channel.py -v`
Expected: FAIL with `ImportError: cannot import name 'MixerChannel'`

- [ ] **Step 3: Write minimal implementation**

Append to `src/trbc/audio/mixer.py`:

```python
class MixerChannel:
    """Per-language view over a shared OutputMixer. Quacks like AudioOutput so
    LanguagePipeline and the device monitor need no changes."""

    def __init__(self, mixer: OutputMixer, channel: int):
        self._mixer = mixer
        self._channel = channel

    async def play(self, pcm_bytes: bytes) -> None:
        await self._mixer.play(self._channel, pcm_bytes)

    def is_down(self) -> bool:
        return self._mixer.is_down()

    def clear_backoff(self) -> None:
        self._mixer.clear_backoff()

    def close(self) -> None:
        self._mixer.close()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/audio/test_mixer_channel.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/mixer.py tests/unit/audio/test_mixer_channel.py
git commit -m "feat(audio): MixerChannel adapter over shared OutputMixer"
```

---

## Task 13: `runtime.py` — channel resolution + live device update helpers

**Files:**
- Create: `src/trbc/audio/runtime.py`
- Test: `tests/unit/audio/test_runtime.py`

- [ ] **Step 1: Write the failing test**

`tests/unit/audio/test_runtime.py`:

```python
from types import SimpleNamespace
from trbc.audio.runtime import resolve_channels, apply_devices


def test_resolve_channels_uses_channel_map():
    langs = [SimpleNamespace(code="es"), SimpleNamespace(code="fr")]
    assert resolve_channels(langs, {"es": 0, "fr": 1}) == [("es", 0), ("fr", 1)]


def test_resolve_channels_falls_back_to_index_when_unmapped():
    langs = [SimpleNamespace(code="es"), SimpleNamespace(code="fr")]
    assert resolve_channels(langs, {"es": 5}) == [("es", 5), ("fr", 1)]


def test_apply_devices_updates_capture_and_outputs():
    capture = SimpleNamespace(_config=SimpleNamespace(input_device="old-in"))
    out_a = SimpleNamespace(_device="old-out")
    out_b = SimpleNamespace(_device="old-out")
    apply_devices(capture, [out_a, out_b], input_device="new-in", output_device="new-out")
    assert capture._config.input_device == "new-in"
    assert out_a._device == "new-out"
    assert out_b._device == "new-out"


def test_apply_devices_handles_mixer_with_device_attr():
    capture = SimpleNamespace(_config=SimpleNamespace(input_device="old"))
    mixer = SimpleNamespace(_device="old-out")
    apply_devices(capture, [mixer], input_device="in", output_device="out")
    assert mixer._device == "out"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/audio/test_runtime.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'trbc.audio.runtime'`

- [ ] **Step 3: Write minimal implementation**

`src/trbc/audio/runtime.py`:

```python
"""Pure helpers shared by __main__ wiring and the SIGHUP reconfigure path."""


def resolve_channels(enabled_languages, channel_map: dict) -> list[tuple[str, int]]:
    """Assign each enabled language an output channel: its mapped channel, or its index
    as a fallback when unmapped."""
    out = []
    for i, lang in enumerate(enabled_languages):
        out.append((lang.code, channel_map.get(lang.code, i)))
    return out


def apply_devices(capture, outputs, input_device, output_device) -> None:
    """Point the capture and every output (AudioOutput or OutputMixer) at the freshly
    configured device names. Caller triggers the coordinated reconnect afterwards."""
    capture._config.input_device = input_device
    for out in outputs:
        out._device = output_device
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/audio/test_runtime.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/runtime.py tests/unit/audio/test_runtime.py
git commit -m "feat(audio): channel resolution + live device update helpers"
```

---

## Task 14: Wire mixer + SIGHUP into the pipeline `__main__`

**Files:**
- Modify: `src/trbc/__main__.py:27-98`

This task has no new unit test (it is process/audio integration covered by the manual
checklist in Task 19). It reuses the tested `resolve_channels`, `apply_devices`,
`OutputMixer`, and `MixerChannel`.

- [ ] **Step 1: Replace pipeline construction to use the mixer when >1 language**

In `src/trbc/__main__.py`, replace the block that builds `pipelines` (currently lines
~45-61) with:

```python
    enabled_languages = [lang for lang in config.languages if lang.enabled]
    channels = resolve_channels(enabled_languages, config.audio.output_channel_map)
    multi = len(enabled_languages) > 1

    mixer = None
    if multi:
        num_channels = max((ch for _, ch in channels), default=0) + 1
        # Mixer source rate = the voices' rate (all Piper "medium" voices are 22050).
        mixer = OutputMixer(num_channels=num_channels,
                            device=config.audio.output_device, sample_rate=22050)

    pipelines = []
    outputs = []
    for (code, channel), lang in zip(channels, enabled_languages):
        translator = Translator(target_language=lang.name, model=config.translation.model)
        tts = TTSEngine(voice=lang.tts_voice)
        if multi:
            output = MixerChannel(mixer, channel)
        else:
            output = AudioOutput(channel=channel, num_channels=1,
                                 device=config.audio.output_device,
                                 sample_rate=tts.SAMPLE_RATE)
        outputs.append(output)
        pipelines.append(
            LanguagePipeline(translator, tts, output, transcript=transcript, lang_code=code))
```

- [ ] **Step 2: Add the imports**

At the top of `src/trbc/__main__.py`, add:

```python
from trbc.audio.mixer import OutputMixer, MixerChannel
from trbc.audio.runtime import resolve_channels, apply_devices
```

- [ ] **Step 3: Add a SIGHUP handler for live device/channel reconnect**

After the orchestrator is created and the SIGINT/SIGTERM handlers are registered
(around line 67), add:

```python
    def _on_sighup() -> None:
        # Re-read device names + channel map from config and reconnect WITHOUT a model
        # reload. Translation-set changes (which languages) apply on next Start.
        fresh = load_config(Path("config.yaml"))
        apply_devices(capture, outputs,
                      fresh.audio.input_device, fresh.audio.output_device)
        orchestrator._reset_audio()
        logger.info("SIGHUP: reconnected audio to configured devices")

    loop.add_signal_handler(signal.SIGHUP, _on_sighup)
```

- [ ] **Step 4: Manually verify single-language still works**

Run: `.venv/bin/python -m trbc` (with the current single-language `config.yaml`)
Expected: starts, transcribes, speaks Spanish on the configured output (unchanged behavior).
Stop with Ctrl+C.

- [ ] **Step 5: Run the full unit suite to confirm no regressions**

Run: `.venv/bin/pytest -q`
Expected: all tests pass (existing 69 + new menubar/audio tests).

- [ ] **Step 6: Commit**

```bash
git add src/trbc/__main__.py
git commit -m "feat(pipeline): multi-language mixer wiring + SIGHUP reconnect"
```

---

## Task 15: Dependencies + Makefile target

**Files:**
- Modify: `pyproject.toml:9-18`
- Modify: `Makefile`

- [ ] **Step 1: Add runtime dependencies**

In `pyproject.toml`, add to the `dependencies` list:

```toml
    "rumps>=0.4.0",
    "keyring>=24.0.0",
```

- [ ] **Step 2: Install them**

Run: `.venv/bin/pip install -e .`
Expected: rumps and keyring install successfully.

- [ ] **Step 3: Add a `menubar` Makefile target**

In `Makefile`, add `menubar` to the `.PHONY` line and add this target:

```makefile
# Run the menu-bar control surface against the repo config/models (dev).
menubar:
	$(PYTHON) -m trbc_menubar
```

- [ ] **Step 4: Verify the package imports**

Run: `.venv/bin/python -c "import rumps, keyring, trbc_menubar; print('ok')"`
Expected: prints `ok`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml Makefile
git commit -m "build: add rumps + keyring deps and make menubar target"
```

---

## Task 16: `transcript_window.py` — live transcript window (GUI)

**Files:**
- Create: `src/trbc_menubar/transcript_window.py`

GUI module — no unit test; verified in the Task 19 checklist.

- [ ] **Step 1: Implement the window**

`src/trbc_menubar/transcript_window.py`:

```python
from pathlib import Path
from AppKit import (
    NSWindow, NSScrollView, NSTextView, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect,
)


class TranscriptWindow:
    """A scrolling NSTextView that tails english.txt + each enabled language's file.
    Driven by the app's rumps.Timer (no separate run loop)."""

    def __init__(self, transcripts_dir: Path, codes: list[str]):
        self._dir = Path(transcripts_dir)
        self._files = ["english.txt"] + [f"{c}.txt" for c in codes]
        self._offsets: dict[str, int] = {}
        self._window = None
        self._textview = None

    def _build(self) -> None:
        rect = NSMakeRect(200, 200, 640, 480)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_("TRBC Transcripts")
        scroll = NSScrollView.alloc().initWithFrame_(rect)
        scroll.setHasVerticalScroller_(True)
        self._textview = NSTextView.alloc().initWithFrame_(rect)
        self._textview.setEditable_(False)
        scroll.setDocumentView_(self._textview)
        self._window.setContentView_(scroll)

    def show(self) -> None:
        if self._window is None:
            self._build()
        self._window.makeKeyAndOrderFront_(None)

    def is_visible(self) -> bool:
        return self._window is not None and self._window.isVisible()

    def poll(self) -> None:
        """Append any new lines since the last read. Called on a timer."""
        if not self.is_visible():
            return
        for fname in self._files:
            path = self._dir / fname
            if not path.exists():
                continue
            size = path.stat().st_size
            start = self._offsets.get(fname, 0)
            if size <= start:
                continue
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(start)
                new = f.read()
            self._offsets[fname] = size
            tag = "EN" if fname == "english.txt" else fname.removesuffix(".txt").upper()
            for line in new.splitlines():
                if line.strip():
                    self._append(f"[{tag}] {line}\n")

    def _append(self, text: str) -> None:
        storage = self._textview.textStorage()
        storage.beginEditing()
        storage.replaceCharactersInRange_withString_(
            (storage.length(), 0), text)
        storage.endEditing()
        self._textview.scrollRangeToVisible_((storage.length(), 0))
```

- [ ] **Step 2: Smoke-check it imports**

Run: `.venv/bin/python -c "from trbc_menubar.transcript_window import TranscriptWindow; print('ok')"`
Expected: prints `ok`

- [ ] **Step 3: Commit**

```bash
git add src/trbc_menubar/transcript_window.py
git commit -m "feat(menubar): live transcript window (PyObjC)"
```

---

## Task 17: `voice_window.py` — voice catalog window (GUI)

**Files:**
- Create: `src/trbc_menubar/voice_window.py`

GUI module — no unit test; verified in the Task 19 checklist. Logic (`list_catalog`,
`installed_voices`, `download_voice`) is already tested in `models.py`.

- [ ] **Step 1: Implement the window**

`src/trbc_menubar/voice_window.py`:

```python
import threading
from pathlib import Path
from AppKit import (
    NSWindow, NSScrollView, NSTextView, NSButton, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect,
)
from trbc_menubar import models


class VoiceWindow:
    """Lists the Piper catalog grouped by language with install state, and downloads a
    voice on a background thread (progress mirrored into the text view via the app timer-
    polled `status` dict)."""

    def __init__(self, models_dir: Path):
        self._models_dir = Path(models_dir)
        self._window = None
        self._textview = None
        self._catalog = []
        self._status = {}  # voice_id -> "downloading 42%" / "installed"
        self._lock = threading.Lock()

    def _build(self):
        rect = NSMakeRect(220, 220, 560, 520)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_("Manage Voices")
        scroll = NSScrollView.alloc().initWithFrame_(rect)
        scroll.setHasVerticalScroller_(True)
        self._textview = NSTextView.alloc().initWithFrame_(rect)
        self._textview.setEditable_(False)
        scroll.setDocumentView_(self._textview)
        self._window.setContentView_(scroll)

    def show(self):
        if self._window is None:
            self._build()
        try:
            self._catalog = models.list_catalog()
        except Exception:
            self._catalog = []
        self._render()
        self._window.makeKeyAndOrderFront_(None)

    def is_visible(self):
        return self._window is not None and self._window.isVisible()

    def download(self, voice_id: str):
        """Kick off a background download; progress lands in self._status."""
        def run():
            def cb(done, total):
                pct = int(100 * done / total) if total else 0
                with self._lock:
                    self._status[voice_id] = f"downloading {pct}%"
            try:
                models.download_voice(voice_id, self._models_dir, progress_cb=cb)
                with self._lock:
                    self._status[voice_id] = "installed"
            except Exception as e:  # noqa: BLE001
                with self._lock:
                    self._status[voice_id] = f"error: {e}"
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        if self.is_visible():
            self._render()

    def _render(self):
        installed = models.installed_voices(self._models_dir)
        lines, lang = [], None
        for v in self._catalog:
            if v["language"] != lang:
                lang = v["language"]
                lines.append(f"\n== {lang} ==")
            with self._lock:
                state = self._status.get(v["id"])
            if state is None:
                state = "installed" if v["id"] in installed else \
                    f"{v['size_bytes'] // 1_000_000} MB — Download"
            lines.append(f"  {v['id']} ({v['quality']}) — {state}")
        self._textview.setString_("\n".join(lines) or "No catalog (offline?)")
```

> Note: this v1 renders the catalog as text with per-voice state and exposes
> `download(voice_id)`; the menu wiring (Task 18) provides "Download <voice>" items. A
> richer per-row button table is a later refinement, not required for Phase 1.

- [ ] **Step 2: Smoke-check it imports**

Run: `.venv/bin/python -c "from trbc_menubar.voice_window import VoiceWindow; print('ok')"`
Expected: prints `ok`

- [ ] **Step 3: Commit**

```bash
git add src/trbc_menubar/voice_window.py
git commit -m "feat(menubar): voice catalog window with background download"
```

---

## Task 18: `app.py` + `__main__.py` — menu-bar app wiring (GUI)

**Files:**
- Create: `src/trbc_menubar/app.py`
- Create: `src/trbc_menubar/__main__.py`

GUI wiring — no unit test; verified in the Task 19 checklist. All decision logic is
delegated to the tested modules.

- [ ] **Step 1: Implement the app**

`src/trbc_menubar/app.py`:

```python
import logging
import rumps

from trbc_menubar import (
    paths, keychain, settings, models, login_item,
)
from trbc_menubar.controller import Controller
from trbc_menubar.transcript_window import TranscriptWindow
from trbc_menubar.voice_window import VoiceWindow

logger = logging.getLogger(__name__)

IDLE, RUNNING, ERROR = "⏹ TRBC", "▶ TRBC", "⚠ TRBC"


class TRBCApp(rumps.App):
    def __init__(self):
        super().__init__(IDLE, quit_button=None)
        self._controller = Controller(app_dir=paths.app_data_dir())
        self._transcripts = None
        self._voices = None
        self._build_menu()
        self._timer = rumps.Timer(self._tick, 1.0)
        self._timer.start()
        prefs = settings.load_prefs(paths.prefs_path())
        if prefs.get("start_on_launch") and keychain.has_key():
            self._start(None)

    # --- menu construction ---------------------------------------------------------

    def _build_menu(self):
        self.menu = [
            rumps.MenuItem("Start", callback=self._start),
            rumps.MenuItem("Stop", callback=self._stop),
            None,
            self._device_menu("Input device", self._set_input),
            self._device_menu("Output device", self._set_output),
            self._translations_menu(),
            None,
            rumps.MenuItem("Show Transcripts", callback=self._show_transcripts),
            self._settings_menu(),
            rumps.MenuItem("Set API Key…", callback=self._set_key),
            rumps.MenuItem("Re-download models", callback=self._redownload),
            None,
            rumps.MenuItem("Quit", callback=self._quit),
        ]

    def _device_menu(self, title, setter):
        import sounddevice as sd
        item = rumps.MenuItem(title)
        kind = "input" if "Input" in title else "output"
        for d in sd.query_devices():
            ch = d["max_input_channels"] if kind == "input" else d["max_output_channels"]
            if ch > 0:
                item.add(rumps.MenuItem(
                    d["name"], callback=lambda s, n=d["name"]: setter(n)))
        return item

    def _translations_menu(self):
        item = rumps.MenuItem("Translations")
        cfg = settings.read_config(paths.config_path())
        for t in settings.list_translations(cfg):
            label = f"{t['name']} — ch {t['output_channel']} ({t['tts_voice']})"
            mi = rumps.MenuItem(label, callback=lambda s, c=t["code"]: self._toggle(c))
            mi.state = 1 if t["enabled"] else 0
            item.add(mi)
        item.add(None)
        item.add(rumps.MenuItem("Manage voices…", callback=self._manage_voices))
        return item

    def _settings_menu(self):
        item = rumps.MenuItem("Settings")
        prefs = settings.load_prefs(paths.prefs_path())
        lal = rumps.MenuItem("Launch at login", callback=self._toggle_login)
        lal.state = 1 if prefs["launch_at_login"] else 0
        sol = rumps.MenuItem("Start on launch", callback=self._toggle_start_mode)
        sol.state = 1 if prefs["start_on_launch"] else 0
        item.add(lal)
        item.add(sol)
        return item

    # --- actions -------------------------------------------------------------------

    def _start(self, _):
        if not keychain.has_key():
            rumps.alert("Set your Anthropic API key first (Set API Key…).")
            return
        cfg = settings.read_config(paths.config_path())
        codes = [t["code"] for t in settings.enabled_translations(cfg)]
        voice_ids = [t["tts_voice"] for t in settings.enabled_translations(cfg)]
        stt_model = cfg.get("stt", {}).get("model", "small.en")
        if not models.models_present(paths.models_dir(), stt_model, voice_ids):
            self._download_blocking(stt_model, voice_ids)
        self._controller.start(env_extra={"ANTHROPIC_API_KEY": keychain.get_key()})
        self._transcripts = TranscriptWindow(paths.transcripts_dir(), codes)
        self.title = RUNNING

    def _stop(self, _):
        self._controller.stop()
        self.title = IDLE

    def _set_input(self, name):
        settings.set_input_device(paths.config_path(), name)
        self._controller.reload()

    def _set_output(self, name):
        settings.set_output_device(paths.config_path(), name)
        self._controller.reload()

    def _toggle(self, code):
        cfg = settings.read_config(paths.config_path())
        current = {t["code"]: t["enabled"] for t in settings.list_translations(cfg)}
        cfg = settings.set_translation(cfg, code, enabled=not current[code])
        settings.write_config(paths.config_path(), cfg)
        self._build_menu()  # refresh checkmarks; applies on next Start
        rumps.notification("TRBC", "", "Translation change applies on next Start.")

    def _show_transcripts(self, _):
        cfg = settings.read_config(paths.config_path())
        codes = [t["code"] for t in settings.enabled_translations(cfg)]
        if self._transcripts is None:
            self._transcripts = TranscriptWindow(paths.transcripts_dir(), codes)
        self._transcripts.show()

    def _manage_voices(self, _):
        if self._voices is None:
            self._voices = VoiceWindow(paths.models_dir())
        self._voices.show()

    def _set_key(self, _):
        resp = rumps.Window("Enter your Anthropic API key:", "API Key",
                            secure=True, dimensions=(360, 24)).run()
        if resp.clicked and resp.text.strip():
            keychain.set_key(resp.text.strip())
            rumps.notification("TRBC", "", "API key saved to Keychain.")

    def _redownload(self, _):
        cfg = settings.read_config(paths.config_path())
        voice_ids = [t["tts_voice"] for t in settings.list_translations(cfg)]
        stt_model = cfg.get("stt", {}).get("model", "small.en")
        self._download_blocking(stt_model, voice_ids, repair=True)

    def _download_blocking(self, stt_model, voice_ids, repair=False):
        # Coarse modal progress; downloads run synchronously before enabling Start.
        rumps.notification("TRBC", "", "Downloading models… this can take a few minutes.")
        if repair:
            models.repair(paths.models_dir(), stt_model, voice_ids)
        else:
            if not models.stt_present(paths.models_dir(), stt_model):
                models.download_stt(stt_model, paths.models_dir())
            for vid in voice_ids:
                if not models.voice_present(paths.models_dir(), vid):
                    models.download_voice(vid, paths.models_dir())
        rumps.notification("TRBC", "", "Models ready.")

    def _toggle_login(self, sender):
        prefs = settings.load_prefs(paths.prefs_path())
        new = not prefs["launch_at_login"]
        if new:
            login_item.enable(["/usr/bin/open", "-a", "TRBC Translator"])
        else:
            login_item.disable()
        prefs["launch_at_login"] = new
        settings.save_prefs(paths.prefs_path(), prefs)
        sender.state = 1 if new else 0

    def _toggle_start_mode(self, sender):
        prefs = settings.load_prefs(paths.prefs_path())
        prefs["start_on_launch"] = not prefs["start_on_launch"]
        settings.save_prefs(paths.prefs_path(), prefs)
        sender.state = 1 if prefs["start_on_launch"] else 0

    def _quit(self, _):
        self._controller.stop()
        rumps.quit_application()

    # --- timer ---------------------------------------------------------------------

    def _tick(self, _):
        if self._transcripts is not None:
            self._transcripts.poll()
        if self._voices is not None:
            self._voices.poll()
        if self.title == RUNNING and not self._controller.is_running():
            self.title = ERROR  # child crashed
```

- [ ] **Step 2: Implement the entry point**

`src/trbc_menubar/__main__.py`:

```python
import logging
from trbc_menubar.app import TRBCApp

logging.basicConfig(level=logging.INFO)

if __name__ == "__main__":
    TRBCApp().run()
```

- [ ] **Step 3: Smoke-check imports (no GUI run in CI)**

Run: `.venv/bin/python -c "from trbc_menubar.app import TRBCApp; print('ok')"`
Expected: prints `ok`

- [ ] **Step 4: Commit**

```bash
git add src/trbc_menubar/app.py src/trbc_menubar/__main__.py
git commit -m "feat(menubar): status-bar app wiring (start/stop, devices, translations, key, voices)"
```

---

## Task 19: Full suite + manual verification checklist

**Files:**
- Create: `docs/superpowers/plans/manual-checklist-control-surface.md`

- [ ] **Step 1: Run the entire unit suite**

Run: `.venv/bin/pytest -q`
Expected: all tests pass (existing + all new menubar/audio tests).

- [ ] **Step 2: Seed a dev app dir and launch the menu bar**

```bash
TRBC_APP_DIR="$(pwd)" .venv/bin/python -m trbc_menubar
```
Expected: a "⏹ TRBC" item appears in the macOS menu bar.

- [ ] **Step 3: Write the manual checklist**

`docs/superpowers/plans/manual-checklist-control-surface.md`:

```markdown
# Manual Test Checklist — Control Surface (Phase 1)

Run with: `TRBC_APP_DIR="$(pwd)" .venv/bin/python -m trbc_menubar`

- [ ] Menu shows Start, Stop, Input device, Output device, Translations, Show
      Transcripts, Settings, Set API Key…, Re-download models, Quit.
- [ ] Set API Key… stores the key (verify with `security find-generic-password -s
      trbc-translator`), and the key is NOT written to any file.
- [ ] Start with no key → alert prompts for the key (no child spawned).
- [ ] Start with a key → child runs; Spanish is heard; title shows ▶.
- [ ] Input/Output device submenus list only devices with the right channel direction;
      selecting one rewrites config.yaml and (while running) reconnects via SIGHUP.
- [ ] Manage voices… lists the Piper catalog grouped by language with install state;
      downloading a new voice shows progress and ends as "installed".
- [ ] Add a second language (es + fr) with distinct channels, restart, and confirm both
      are heard on their channels of the configured multichannel device (e.g. BlackHole).
- [ ] Show Transcripts opens a scrolling window tailing English + each language live.
- [ ] Settings ▸ Launch at login writes ~/Library/LaunchAgents/com.trbc.translator.plist;
      unchecking removes it.
- [ ] Settings ▸ Start on launch persists; relaunch auto-starts when a key is present.
- [ ] Kill the child externally (`pkill -f "trbc"`) → title flips to ⚠ within ~1s.
- [ ] Quit stops the child and exits.

Known v1 notes:
- Translation enable/disable + add applies on next Start (not live).
- config.yaml comments are not preserved when the app rewrites the file.
- STT download progress is coarse (start/finish); voice download is byte-accurate.
```

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/plans/manual-checklist-control-surface.md
git commit -m "docs: manual test checklist for the control surface"
```

---

## Self-Review

**Spec coverage:**
- Start/Stop releasing devices → Tasks 9, 14, 18. ✓
- Configure devices + change on the fly → Tasks 4, 13, 14 (SIGHUP), 18. ✓
- Configure ≥1 translation + output channel → Tasks 5, 18. ✓
- Voice catalog: browse/download/select installed → Tasks 6, 7, 8, 17, 18. ✓
- API key in Keychain, injected only into child → Tasks 2, 9, 18. ✓
- Live transcript window (English + every language) → Task 16, 18. ✓
- Launch at login + start mode → Tasks 3, 10, 18. ✓
- Models on first launch w/ progress + always re-downloadable → Tasks 6–8, 18 (`_download_blocking`, Re-download). ✓
- Shared multi-channel mixer (concurrent languages) → Tasks 11, 12, 14. ✓
- Strict configured-only devices preserved → Task 11 (mixer mirrors AudioOutput), 13. ✓
- Phase 2 packaging → intentionally deferred to its own plan (stated in header). ✓

**Placeholder scan:** No TBD/TODO; every code step has complete code. GUI tasks have full implementations + import smoke checks; integration behavior is covered by the Task 19 checklist. ✓

**Type/name consistency:** `OutputMixer.play(channel, pcm)` ↔ `MixerChannel.play(pcm)` forwards `(channel, pcm)` (Tasks 11/12). `settings.list_translations/set_translation/enabled_translations/validate_translations/read_config/write_config` names match across Tasks 4/5/18. `models.installed_voices/voice_present/stt_present/models_present/list_catalog/download_voice/download_stt/repair` names match across Tasks 6/7/8/18. `paths.*` names match across all consumers. `resolve_channels/apply_devices` match Tasks 13/14. ✓
