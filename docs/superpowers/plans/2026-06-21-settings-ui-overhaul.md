# Settings UI Overhaul & Multi-Device Routing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the thin menu-bar management UIs with a single tabbed Settings window, give each translation its own output device + channel (multi-device, multi-channel), and split transcripts into one window per language.

**Architecture:** Output routing moves from one global device to per-translation `output_device` + `output_channel` (config schema change, old→new migration). The audio engine becomes "one `OutputMixer` per distinct output device." All logic lives in pure, pytest-tested functions in `settings.py`/`models.py`/`runtime.py`; AppKit views (`settings_window.py`, `transcript_window.py`) stay thin and import-smoke-tested.

**Tech Stack:** Python 3.12, rumps, PyObjC (AppKit), sounddevice, faster-whisper, Piper, PyYAML, pytest.

**Reference spec:** `docs/superpowers/specs/2026-06-21-settings-ui-overhaul-design.md`

**Conventions:** Verify with pytest only (no ad-hoc `python -c`). Commit messages have NO `Co-Authored-By` trailers.

---

## File Structure

**Pipeline (`src/trbc/`):**
- `config.py` — `LanguageConfig` gains `output_device` + `output_channel`; `AudioConfig` drops `output_device` + `output_channel_map`.
- `audio/mixer.py` — `OutputMixer.play` / `MixerChannel` accept an `"all"` channel.
- `audio/runtime.py` — `resolve_outputs` (per-language device+channel); `apply_devices` per-output.
- `__main__.py` — group enabled languages by device → one mixer per device.

**Menu bar (`src/trbc_menubar/`):**
- `settings.py` — schema migration, first-run seeding, per-device validation, per-translation device/channel CRUD, `reset_numeric_defaults`, `system_default_input`.
- `models.py` — `remove_voice`, `repair_voice` (remove + download).
- `settings_window.py` — NEW tabbed AppKit window (General/Translations/Voices).
- `transcript_window.py` — `TranscriptWindow` becomes single-language; add `TranscriptWindows` manager.
- `app.py` — slimmed menu, `Settings…`, `Transcripts ▸` submenu.
- `voice_window.py` — DELETED (folded into Voices tab).

---

## Phase 1 — Config schema & migration

### Task 1: Pipeline `LanguageConfig` carries device + channel

**Files:**
- Modify: `src/trbc/config.py`
- Test: `tests/unit/pipeline/test_config.py` (create if absent)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/pipeline/test_config.py
from pathlib import Path
from trbc.config import load_config


def _write(tmp_path, text):
    p = tmp_path / "config.yaml"
    p.write_text(text)
    return p


def test_loads_per_language_device_and_channel(tmp_path):
    p = _write(tmp_path, """
environment: test
audio:
  input_device: MacBook Mic
  sample_rate: 16000
languages:
  - code: es
    name: Spanish
    tts_voice: es_ES-sharvard-medium
    enabled: true
    output_device: BlackHole 16ch
    output_channel: 0
  - code: fr
    name: French
    tts_voice: fr_FR-siwis-medium
    enabled: true
    output_device: USB Interface
    output_channel: all
stt: {model: small.en, language: en}
translation: {model: claude-haiku-4-5}
""")
    cfg = load_config(p)
    assert cfg.audio.input_device == "MacBook Mic"
    assert cfg.languages[0].output_device == "BlackHole 16ch"
    assert cfg.languages[0].output_channel == 0
    assert cfg.languages[1].output_channel == "all"
    assert not hasattr(cfg.audio, "output_device")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_config.py -v`
Expected: FAIL (AudioConfig still requires `output_device`; LanguageConfig lacks `output_device`).

- [ ] **Step 3: Edit `src/trbc/config.py`**

Replace `LanguageConfig` and `AudioConfig` and the loader body:

```python
@dataclass
class LanguageConfig:
    code: str
    name: str
    tts_voice: str
    enabled: bool = True
    output_device: str | int = ""
    output_channel: int | str = 0  # int channel index, or "all" for every channel


@dataclass
class AudioConfig:
    input_device: str | int
    sample_rate: int = 16000
    chunk_duration_ms: int = 3000
    silence_duration_ms: int = 700  # silence before flushing a chunk; longer = fuller sentences
    vad_aggressiveness: int = 2  # webrtcvad 0-3; higher = more frames judged non-speech
```

In `load_config`, replace the `audio = AudioConfig(...)` and `languages = [...]` blocks:

```python
    audio_data = data["audio"]
    audio = AudioConfig(
        input_device=audio_data["input_device"],
        sample_rate=audio_data.get("sample_rate", 16000),
        chunk_duration_ms=audio_data.get("chunk_duration_ms", 3000),
        silence_duration_ms=audio_data.get("silence_duration_ms", 700),
        vad_aggressiveness=audio_data.get("vad_aggressiveness", 2),
    )

    languages = [
        LanguageConfig(
            code=lang["code"],
            name=lang["name"],
            tts_voice=lang["tts_voice"],
            enabled=lang.get("enabled", True),
            output_device=lang.get("output_device", ""),
            output_channel=lang.get("output_channel", 0),
        )
        for lang in (data.get("languages") or [])
    ]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc/config.py tests/unit/pipeline/test_config.py
git commit -m "feat(config): per-translation output device + channel"
```

---

### Task 2: Menu-bar settings migration (old → new shape)

**Files:**
- Modify: `src/trbc_menubar/settings.py`
- Test: `tests/unit/menubar/test_settings_migration.py` (create)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/menubar/test_settings_migration.py
from trbc_menubar import settings


def test_migrate_moves_global_device_and_channel_map_onto_languages():
    old = {
        "environment": "production",
        "audio": {
            "input_device": "BlackHole 16ch",
            "output_device": "AirPods Pro",
            "output_channel_map": {"es": 0, "fr": 2},
            "sample_rate": 16000,
        },
        "languages": [
            {"code": "es", "name": "Spanish", "tts_voice": "es_ES-sharvard-medium", "enabled": True},
            {"code": "fr", "name": "French", "tts_voice": "fr_FR-siwis-medium", "enabled": True},
        ],
    }
    new = settings.migrate(old)
    assert "output_device" not in new["audio"]
    assert "output_channel_map" not in new["audio"]
    es = next(l for l in new["languages"] if l["code"] == "es")
    fr = next(l for l in new["languages"] if l["code"] == "fr")
    assert es["output_device"] == "AirPods Pro" and es["output_channel"] == 0
    assert fr["output_device"] == "AirPods Pro" and fr["output_channel"] == 2


def test_migrate_is_idempotent_on_new_shape():
    new = {
        "environment": "production",
        "audio": {"input_device": "Mic", "sample_rate": 16000},
        "languages": [
            {"code": "es", "name": "Spanish", "tts_voice": "es_ES-sharvard-medium",
             "enabled": True, "output_device": "BlackHole 16ch", "output_channel": 1},
        ],
    }
    assert settings.migrate(new) == new
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_settings_migration.py -v`
Expected: FAIL (`settings.migrate` does not exist).

- [ ] **Step 3: Add `migrate` to `src/trbc_menubar/settings.py`**

```python
import copy  # already imported


def migrate(cfg: dict) -> dict:
    """Upgrade an old-shape config (global audio.output_device + output_channel_map)
    to per-translation output_device + output_channel. Idempotent."""
    audio = cfg.get("audio", {})
    if "output_device" not in audio and "output_channel_map" not in audio:
        return cfg  # already new shape
    cfg = copy.deepcopy(cfg)
    audio = cfg.setdefault("audio", {})
    old_device = audio.pop("output_device", "")
    chmap = audio.pop("output_channel_map", {}) or {}
    for i, lang in enumerate(cfg.get("languages", [])):
        lang.setdefault("output_device", old_device)
        lang.setdefault("output_channel", chmap.get(lang["code"], i))
    return cfg
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_settings_migration.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/settings.py tests/unit/menubar/test_settings_migration.py
git commit -m "feat(settings): migrate config to per-translation device + channel"
```

---

### Task 3: First-run seeding from system default input; empty translations

**Files:**
- Modify: `src/trbc_menubar/settings.py`
- Test: `tests/unit/menubar/test_settings_firstrun.py` (create)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/menubar/test_settings_firstrun.py
from trbc_menubar import settings


def test_default_config_seeds_input_and_empty_languages(monkeypatch):
    monkeypatch.setattr(settings, "system_default_input", lambda: "MacBook Pro Microphone")
    cfg = settings.default_config()
    assert cfg["audio"]["input_device"] == "MacBook Pro Microphone"
    assert cfg["languages"] == []
    assert "output_device" not in cfg["audio"]
    assert cfg["audio"]["sample_rate"] == 16000
    assert cfg["stt"]["model"] == "small.en"


def test_default_config_input_blank_when_no_default(monkeypatch):
    monkeypatch.setattr(settings, "system_default_input", lambda: None)
    cfg = settings.default_config()
    assert cfg["audio"]["input_device"] == ""


def test_ensure_config_writes_default(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "system_default_input", lambda: "Mic X")
    p = tmp_path / "config.yaml"
    settings.ensure_config(p)
    loaded = settings.read_config(p)
    assert loaded["audio"]["input_device"] == "Mic X"
    assert loaded["languages"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_settings_firstrun.py -v`
Expected: FAIL (`system_default_input` / `default_config` do not exist; old `DEFAULT_CONFIG` seeds Spanish).

- [ ] **Step 3: Edit `src/trbc_menubar/settings.py`**

Add helpers and replace the static `DEFAULT_CONFIG` / `ensure_config`:

```python
NUMERIC_DEFAULTS = {
    "audio": {
        "sample_rate": 16000,
        "chunk_duration_ms": 3000,
        "silence_duration_ms": 700,
        "vad_aggressiveness": 2,
    },
    "stt": {"model": "small.en", "language": "en"},
    "translation": {"model": "claude-haiku-4-5"},
}


def system_default_input() -> str | None:
    """Name of the macOS system default input device, or None if unavailable."""
    try:
        import sounddevice as sd
        idx = sd.default.device[0]
        if idx is None or idx < 0:
            return None
        return sd.query_devices(idx)["name"]
    except Exception:
        return None


def default_config() -> dict:
    return {
        "environment": "production",
        "audio": {
            "input_device": system_default_input() or "",
            **copy.deepcopy(NUMERIC_DEFAULTS["audio"]),
        },
        "stt": copy.deepcopy(NUMERIC_DEFAULTS["stt"]),
        "translation": copy.deepcopy(NUMERIC_DEFAULTS["translation"]),
        "languages": [],
    }


def ensure_config(path: Path) -> None:
    """Seed a default config.yaml on first run; migrate an existing one in place."""
    p = Path(path)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        write_config(p, default_config())
        return
    migrated = migrate(read_config(p))
    write_config(p, migrated)
```

Delete the old `DEFAULT_CONFIG` dict.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_settings_firstrun.py -v`
Expected: PASS

- [ ] **Step 5: Run the existing settings suite to catch fallout**

Run: `.venv/bin/python -m pytest tests/unit/menubar -v`
Expected: failures only in `test_settings_config.py` / `test_settings_translations.py` that reference the removed `DEFAULT_CONFIG` or old shape — fixed in Tasks 4-5.

- [ ] **Step 6: Commit**

```bash
git add src/trbc_menubar/settings.py tests/unit/menubar/test_settings_firstrun.py
git commit -m "feat(settings): first-run seeds default input + empty translations"
```

---

### Task 4: Per-translation CRUD with device + channel

**Files:**
- Modify: `src/trbc_menubar/settings.py`
- Test: `tests/unit/menubar/test_settings_translations.py` (rewrite the device/channel parts)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/menubar/test_settings_translations.py  (replace file contents)
from trbc_menubar import settings


def _base():
    return {"audio": {"input_device": "Mic"}, "languages": []}


def test_add_translation_carries_device_and_channel():
    cfg = settings.add_translation(_base(), "es", "Spanish",
                                   "es_ES-sharvard-medium", "BlackHole 16ch", 0)
    rows = settings.list_translations(cfg)
    assert rows == [{
        "code": "es", "name": "Spanish", "tts_voice": "es_ES-sharvard-medium",
        "enabled": True, "output_device": "BlackHole 16ch", "output_channel": 0,
    }]


def test_set_translation_updates_device_channel_voice():
    cfg = settings.add_translation(_base(), "es", "Spanish",
                                   "es_ES-sharvard-medium", "BlackHole 16ch", 0)
    cfg = settings.set_translation(cfg, "es", output_device="USB", output_channel="all",
                                   tts_voice="es_MX-claude-medium", enabled=False)
    row = settings.list_translations(cfg)[0]
    assert row["output_device"] == "USB"
    assert row["output_channel"] == "all"
    assert row["tts_voice"] == "es_MX-claude-medium"
    assert row["enabled"] is False


def test_remove_translation():
    cfg = settings.add_translation(_base(), "es", "Spanish",
                                   "es_ES-sharvard-medium", "BlackHole 16ch", 0)
    cfg = settings.remove_translation(cfg, "es")
    assert settings.list_translations(cfg) == []


def test_enabled_translations_filters():
    cfg = settings.add_translation(_base(), "es", "Spanish", "v1", "D", 0)
    cfg = settings.add_translation(cfg, "fr", "French", "v2", "D", 1, enabled=False)
    assert [t["code"] for t in settings.enabled_translations(cfg)] == ["es"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_settings_translations.py -v`
Expected: FAIL (`add_translation` signature uses old `output_channel`-via-channel_map; `list_translations` reads channel_map).

- [ ] **Step 3: Edit `src/trbc_menubar/settings.py`**

Remove `_channel_map`, `set_input_device`, `set_output_device` (devices are now edited via the window writing whole config), and replace the translation functions:

```python
def list_translations(cfg: dict) -> list[dict]:
    out = []
    for lang in cfg.get("languages", []):
        out.append({
            "code": lang["code"],
            "name": lang["name"],
            "tts_voice": lang["tts_voice"],
            "enabled": lang.get("enabled", True),
            "output_device": lang.get("output_device", ""),
            "output_channel": lang.get("output_channel", 0),
        })
    return out


def enabled_translations(cfg: dict) -> list[dict]:
    return [t for t in list_translations(cfg) if t["enabled"]]


def add_translation(cfg, code, name, tts_voice, output_device, output_channel,
                    enabled=True) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("languages", []).append({
        "code": code, "name": name, "tts_voice": tts_voice, "enabled": enabled,
        "output_device": output_device, "output_channel": output_channel,
    })
    return cfg


def set_translation(cfg, code, **changes) -> dict:
    cfg = copy.deepcopy(cfg)
    for lang in cfg.get("languages", []):
        if lang["code"] == code:
            for key in ("name", "tts_voice", "enabled", "output_device", "output_channel"):
                if key in changes:
                    lang[key] = changes[key]
            break
    return cfg


def remove_translation(cfg, code) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg["languages"] = [l for l in cfg.get("languages", []) if l["code"] != code]
    return cfg
```

Keep `set_input_device` IF any caller still needs it; the window writes whole config, so delete it and let Task 9 remove its `app.py` callers.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_settings_translations.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/settings.py tests/unit/menubar/test_settings_translations.py
git commit -m "feat(settings): per-translation device + channel CRUD"
```

---

### Task 5: Per-device validation + `reset_numeric_defaults`

**Files:**
- Modify: `src/trbc_menubar/settings.py`
- Test: `tests/unit/menubar/test_settings_validation.py` (create), update `tests/unit/menubar/test_settings_config.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/menubar/test_settings_validation.py
import pytest
from trbc_menubar import settings


def _cfg(rows):
    return {"audio": {"input_device": "Mic"}, "languages": rows}


INSTALLED = {"v1", "v2"}
DEVCH = {"BlackHole 16ch": 16, "USB": 2}


def _row(code, dev, ch, voice="v1", enabled=True):
    return {"code": code, "name": code, "tts_voice": voice,
            "output_device": dev, "output_channel": ch, "enabled": enabled}


def test_duplicate_channel_same_device_rejected():
    cfg = _cfg([_row("es", "BlackHole 16ch", 0), _row("fr", "BlackHole 16ch", 0, "v2")])
    with pytest.raises(ValueError, match="channel"):
        settings.validate_translations(cfg, INSTALLED, DEVCH)


def test_same_channel_different_devices_allowed():
    cfg = _cfg([_row("es", "BlackHole 16ch", 0), _row("fr", "USB", 0, "v2")])
    settings.validate_translations(cfg, INSTALLED, DEVCH)  # no raise


def test_mono_all_allowed_and_repeatable():
    cfg = _cfg([_row("es", "USB", "all"), _row("fr", "USB", "all", "v2")])
    settings.validate_translations(cfg, INSTALLED, DEVCH)  # no raise


def test_channel_out_of_range_rejected():
    cfg = _cfg([_row("es", "USB", 5)])
    with pytest.raises(ValueError, match="range"):
        settings.validate_translations(cfg, INSTALLED, DEVCH)


def test_voice_not_installed_rejected():
    cfg = _cfg([_row("es", "USB", 0, voice="missing")])
    with pytest.raises(ValueError, match="not installed"):
        settings.validate_translations(cfg, INSTALLED, DEVCH)


def test_reset_numeric_defaults_keeps_devices_and_languages():
    cfg = {
        "audio": {"input_device": "Keep Me", "sample_rate": 8000,
                  "chunk_duration_ms": 1, "silence_duration_ms": 1, "vad_aggressiveness": 0},
        "stt": {"model": "large", "language": "fr"},
        "translation": {"model": "other"},
        "languages": [_row("es", "USB", 0)],
    }
    out = settings.reset_numeric_defaults(cfg)
    assert out["audio"]["input_device"] == "Keep Me"      # preserved
    assert out["languages"] == cfg["languages"]            # preserved
    assert out["audio"]["sample_rate"] == 16000            # reset
    assert out["audio"]["vad_aggressiveness"] == 2
    assert out["stt"] == {"model": "small.en", "language": "en"}
    assert out["translation"] == {"model": "claude-haiku-4-5"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_settings_validation.py -v`
Expected: FAIL (`validate_translations` old signature; `reset_numeric_defaults` missing).

- [ ] **Step 3: Edit `src/trbc_menubar/settings.py`**

Replace `validate_translations` and add `reset_numeric_defaults`:

```python
def validate_translations(cfg, installed_voices: set[str],
                          device_channels: dict[str, int]) -> None:
    """Raise ValueError on the first problem among ENABLED translations.
    device_channels maps an output device name to its channel count."""
    seen_codes = set()
    seen_dev_ch = set()
    for t in enabled_translations(cfg):
        if t["code"] in seen_codes:
            raise ValueError(f"duplicate language code: {t['code']}")
        seen_codes.add(t["code"])
        if t["tts_voice"] not in installed_voices:
            raise ValueError(f"voice not installed for {t['code']}: {t['tts_voice']}")
        ch = t["output_channel"]
        dev = t["output_device"]
        if ch == "all":
            continue
        max_ch = device_channels.get(dev, 0)
        if not isinstance(ch, int) or ch < 0 or ch >= max_ch:
            raise ValueError(
                f"output channel out of range for {t['code']}: {ch} on {dev!r}")
        key = (dev, ch)
        if key in seen_dev_ch:
            raise ValueError(f"duplicate output channel {ch} on device {dev!r}")
        seen_dev_ch.add(key)


def reset_numeric_defaults(cfg: dict) -> dict:
    """Restore numeric/processing settings to defaults; leave input device + languages."""
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("audio", {}).update(copy.deepcopy(NUMERIC_DEFAULTS["audio"]))
    cfg["stt"] = copy.deepcopy(NUMERIC_DEFAULTS["stt"])
    cfg["translation"] = copy.deepcopy(NUMERIC_DEFAULTS["translation"])
    return cfg
```

- [ ] **Step 4: Update `tests/unit/menubar/test_settings_config.py`**

Open it and remove/repair any test that references the deleted `DEFAULT_CONFIG`, `set_input_device`, `set_output_device`, or `output_channel_map`. Replace assertions about a seeded Spanish default with `default_config()` expectations (empty languages). Run `.venv/bin/python -m pytest tests/unit/menubar/test_settings_config.py -v` and fix until green.

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar -v`
Expected: PASS (whole menubar settings suite green).

- [ ] **Step 6: Commit**

```bash
git add src/trbc_menubar/settings.py tests/unit/menubar/test_settings_validation.py tests/unit/menubar/test_settings_config.py
git commit -m "feat(settings): per-device validation + reset to numeric defaults"
```

---

## Phase 2 — Multi-device audio runtime

### Task 6: `OutputMixer` supports the `"all"` channel

**Files:**
- Modify: `src/trbc/audio/mixer.py`
- Test: `tests/unit/pipeline/test_mixer_all_channel.py` (create)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/pipeline/test_mixer_all_channel.py
import numpy as np
from trbc.audio.mixer import OutputMixer


def _drain(mixer, frames, channels):
    out = np.zeros((frames, channels), dtype=np.float32)
    mixer._callback(out, frames, None, None)
    return out


def test_all_channel_writes_every_channel():
    m = OutputMixer(num_channels=3, device="X", sample_rate=22050)
    m._stream_channels = 3            # pretend the stream is open with 3 channels
    samples = np.ones(4, dtype=np.float32)
    with m._clips_lock:
        m._clips.append({"channel": "all", "samples": samples, "pos": 0})
    out = _drain(m, 4, 3)
    assert np.allclose(out, 1.0)      # all three channels got the clip


def test_numbered_channel_writes_one_channel():
    m = OutputMixer(num_channels=3, device="X", sample_rate=22050)
    m._stream_channels = 3
    samples = np.ones(4, dtype=np.float32)
    with m._clips_lock:
        m._clips.append({"channel": 1, "samples": samples, "pos": 0})
    out = _drain(m, 4, 3)
    assert np.allclose(out[:, 1], 1.0)
    assert np.allclose(out[:, 0], 0.0) and np.allclose(out[:, 2], 0.0)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_mixer_all_channel.py -v`
Expected: FAIL (`outdata[:n, "all"]` raises / no `"all"` handling).

- [ ] **Step 3: Edit `_callback` and `play` in `src/trbc/audio/mixer.py`**

In `_callback`, replace the per-clip write:

```python
            for clip in self._clips:
                chunk = clip["samples"][clip["pos"]:clip["pos"] + frames]
                n = len(chunk)
                if n:
                    if clip["channel"] == "all":
                        outdata[:n, :] += chunk[:, None]
                    else:
                        outdata[:n, clip["channel"]] += chunk
                clip["pos"] += n
```

In `play`, replace the channel-clamp line:

```python
        ch = channel
        if ch != "all" and ch >= self._stream_channels:
            ch = 0
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_mixer_all_channel.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/mixer.py tests/unit/pipeline/test_mixer_all_channel.py
git commit -m "feat(mixer): support 'all' channel (mono duplicated to every channel)"
```

---

### Task 7: `resolve_outputs` + per-output `apply_devices`

**Files:**
- Modify: `src/trbc/audio/runtime.py`
- Test: `tests/unit/pipeline/test_runtime.py` (create or extend)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/pipeline/test_runtime.py
from dataclasses import dataclass
from trbc.audio.runtime import resolve_outputs, apply_devices


@dataclass
class L:
    code: str
    output_device: str
    output_channel: object


def test_resolve_outputs_groups_by_device():
    langs = [
        L("es", "BlackHole 16ch", 0),
        L("fr", "USB", "all"),
        L("zh", "BlackHole 16ch", 1),
    ]
    groups = resolve_outputs(langs)
    # device -> list of (code, channel)
    assert groups["BlackHole 16ch"] == [("es", 0), ("zh", 1)]
    assert groups["USB"] == [("fr", "all")]


class _Cfg:
    def __init__(self):
        self.input_device = None


class _Cap:
    def __init__(self):
        self._config = _Cfg()


class _Out:
    def __init__(self, dev):
        self._device = dev


def test_apply_devices_sets_input_and_each_output():
    cap = _Cap()
    outs = [_Out("old"), _Out("old")]
    apply_devices(cap, outs, "NewMic", ["DevA", "DevB"])
    assert cap._config.input_device == "NewMic"
    assert [o._device for o in outs] == ["DevA", "DevB"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_runtime.py -v`
Expected: FAIL (`resolve_outputs` missing; `apply_devices` takes a single `output_device`).

- [ ] **Step 3: Replace `src/trbc/audio/runtime.py`**

```python
"""Pure helpers shared by __main__ wiring and the SIGHUP reconfigure path."""


def resolve_outputs(enabled_languages):
    """Group enabled languages by output device. Returns an ordered dict of
    device name -> list of (code, channel) preserving language order."""
    groups: dict[str, list] = {}
    for lang in enabled_languages:
        groups.setdefault(lang.output_device, []).append(
            (lang.code, lang.output_channel))
    return groups


def apply_devices(capture, outputs, input_device, output_devices) -> None:
    """Re-point the capture input and each output to its configured device. Used by
    the transient-reconnect SIGHUP path. output_devices is a per-output list aligned
    with outputs."""
    capture._config.input_device = input_device
    for out, dev in zip(outputs, output_devices):
        out._device = dev
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_runtime.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/runtime.py tests/unit/pipeline/test_runtime.py
git commit -m "feat(runtime): group outputs by device; per-output apply_devices"
```

---

### Task 8: Wire one mixer per device in `__main__`

**Files:**
- Modify: `src/trbc/__main__.py` (lines ~47-89 region and the SIGHUP handler)
- Test: manual + existing orchestrator suite (this is integration wiring; logic lives in tested helpers)

- [ ] **Step 1: Read the current wiring**

Run: `.venv/bin/python -m pytest tests/unit/pipeline -q` to confirm a green baseline first.

- [ ] **Step 2: Replace the output-building block** (`src/trbc/__main__.py`)

Replace the block that computes `channels`, `multi`, `mixer`, and the `for ... outputs.append(...)` loop with:

```python
    enabled_languages = [lang for lang in config.languages if lang.enabled]
    groups = resolve_outputs(enabled_languages)

    # One OutputMixer per distinct output device; each language is a MixerChannel.
    mixers = {}
    for device, members in groups.items():
        numbered = [ch for _, ch in members if ch != "all"]
        num_channels = (max(numbered) + 1) if numbered else 1
        mixers[device] = OutputMixer(num_channels=num_channels, device=device,
                                     sample_rate=22050)

    pipelines = []
    outputs = []
    output_devices = []  # aligned with outputs, for apply_devices on SIGHUP
    for lang in enabled_languages:
        translator = Translator(target_language=lang.name, model=config.translation.model)
        tts = TTSEngine(voice=lang.tts_voice)
        output = MixerChannel(mixers[lang.output_device], lang.output_channel)
        outputs.append(output)
        output_devices.append(lang.output_device)
        pipelines.append(LanguagePipeline(
            translator, tts, output, transcript=transcript, lang_code=lang.code))
```

Remove the now-unused `from trbc.audio.output import AudioOutput` import and the `from trbc.audio.runtime import resolve_channels, apply_devices` → change to `from trbc.audio.runtime import resolve_outputs, apply_devices`.

- [ ] **Step 3: Update the SIGHUP handler**

Replace the `apply_devices(...)` call in `_on_sighup`:

```python
        fresh = load_config(Path("config.yaml"))
        fresh_enabled = [l for l in fresh.languages if l.enabled]
        fresh_devices = [l.output_device for l in fresh_enabled]
        apply_devices(capture, outputs, fresh.audio.input_device, fresh_devices)
```

(Translation-set changes still require a Start; this only re-points devices for the current set.)

- [ ] **Step 4: Confirm `MixerChannel` carries `"all"`**

`MixerChannel.__init__` already stores `self._channel = channel`; `play` calls `self._mixer.play(self._channel, ...)`. With Task 6, `"all"` flows through. No change needed.

- [ ] **Step 5: Run the pipeline suite + import smoke**

Run: `.venv/bin/python -m pytest tests/unit/pipeline -v`
Then: `.venv/bin/python -c "import trbc.__main__"` is disallowed — instead add/confirm an import smoke test:

```python
# tests/unit/pipeline/test_main_imports.py
def test_main_module_imports():
    import importlib
    importlib.import_module("trbc.__main__")
```

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_main_imports.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/trbc/__main__.py tests/unit/pipeline/test_main_imports.py
git commit -m "feat(pipeline): one output mixer per device (multi-device routing)"
```

---

## Phase 3 — Voice management logic

### Task 9: `remove_voice` + `repair_voice`

**Files:**
- Modify: `src/trbc_menubar/models.py`
- Test: `tests/unit/menubar/test_models_remove_repair.py` (create)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/menubar/test_models_remove_repair.py
from trbc_menubar import models


def test_remove_voice_deletes_onnx_and_json(tmp_path):
    (tmp_path / "es_ES-sharvard-medium.onnx").write_text("x")
    (tmp_path / "es_ES-sharvard-medium.onnx.json").write_text("{}")
    models.remove_voice(tmp_path, "es_ES-sharvard-medium")
    assert not models.voice_present(tmp_path, "es_ES-sharvard-medium")
    assert list(tmp_path.glob("es_ES*")) == []


def test_remove_voice_missing_is_noop(tmp_path):
    models.remove_voice(tmp_path, "nope-medium")  # no raise


def test_repair_voice_removes_then_downloads(tmp_path, monkeypatch):
    calls = {}
    (tmp_path / "v-medium.onnx").write_text("corrupt")

    def fake_download(vid, mdir, progress_cb=None):
        calls["downloaded"] = vid
        (tmp_path / f"{vid}.onnx").write_text("fresh")

    monkeypatch.setattr(models, "download_voice", fake_download)
    models.repair_voice("v-medium", tmp_path)
    assert calls["downloaded"] == "v-medium"
    assert (tmp_path / "v-medium.onnx").read_text() == "fresh"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_models_remove_repair.py -v`
Expected: FAIL (`remove_voice`, `repair_voice` missing).

- [ ] **Step 3: Add to `src/trbc_menubar/models.py`**

```python
def remove_voice(models_dir: Path, voice_id: str) -> None:
    """Delete a voice's .onnx and .onnx.json if present (no error if missing)."""
    mdir = Path(models_dir)
    for suffix in (".onnx", ".onnx.json"):
        f = mdir / f"{voice_id}{suffix}"
        if f.exists():
            f.unlink()


def repair_voice(voice_id: str, models_dir: Path, progress_cb=None) -> None:
    """Remove the voice then download a fresh copy."""
    remove_voice(models_dir, voice_id)
    download_voice(voice_id, models_dir, progress_cb)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_models_remove_repair.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/models.py tests/unit/menubar/test_models_remove_repair.py
git commit -m "feat(models): remove_voice + repair_voice (remove then download)"
```

---

### Task 10: Catalog → language list + voice list helpers

**Files:**
- Modify: `src/trbc_menubar/models.py`
- Test: `tests/unit/menubar/test_models_pickers.py` (create)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/menubar/test_models_pickers.py
from trbc_menubar import models

CATALOG = [
    {"id": "es_ES-sharvard-medium", "language": "Spanish", "code": "es",
     "quality": "medium", "size_bytes": 60_000_000},
    {"id": "es_MX-claude-medium", "language": "Spanish (Mexican)", "code": "es",
     "quality": "medium", "size_bytes": 61_000_000},
    {"id": "fr_FR-siwis-medium", "language": "French", "code": "fr",
     "quality": "medium", "size_bytes": 62_000_000},
]


def test_catalog_languages_excludes_used_codes():
    langs = models.catalog_languages(CATALOG, exclude_codes={"fr"})
    assert {"code": "es", "name": "Spanish"} in langs
    assert all(l["code"] != "fr" for l in langs)
    # distinct by code, first name wins, sorted by name
    assert [l["code"] for l in langs] == ["es"]


def test_catalog_voices_for_code():
    voices = models.catalog_voices_for_code(CATALOG, "es")
    assert [v["id"] for v in voices] == ["es_ES-sharvard-medium", "es_MX-claude-medium"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_models_pickers.py -v`
Expected: FAIL (helpers missing).

- [ ] **Step 3: Add to `src/trbc_menubar/models.py`**

```python
def catalog_languages(catalog, exclude_codes=frozenset()) -> list[dict]:
    """Distinct {code, name} languages in the catalog, minus exclude_codes,
    sorted by name. First display name seen for a code wins."""
    seen = {}
    for v in catalog:
        if v["code"] in exclude_codes or v["code"] in seen:
            continue
        seen[v["code"]] = v["language"]
    return sorted(({"code": c, "name": n} for c, n in seen.items()),
                  key=lambda d: d["name"])


def catalog_voices_for_code(catalog, code) -> list[dict]:
    """Catalog entries for a language code, in catalog order."""
    return [v for v in catalog if v["code"] == code]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_models_pickers.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/models.py tests/unit/menubar/test_models_pickers.py
git commit -m "feat(models): catalog language + voice picker helpers"
```

---

## Phase 4 — Transcript windows (pure logic first)

### Task 11: Show-All / Hide-All label logic

**Files:**
- Create: `src/trbc_menubar/transcripts.py`
- Test: `tests/unit/menubar/test_transcripts_logic.py` (create)

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/menubar/test_transcripts_logic.py
from trbc_menubar.transcripts import show_all_label, streams_for


def test_show_all_label_flips_when_all_visible():
    assert show_all_label(n_total=3, n_visible=0) == "Show All"
    assert show_all_label(n_total=3, n_visible=2) == "Show All"
    assert show_all_label(n_total=3, n_visible=3) == "Hide All"
    assert show_all_label(n_total=0, n_visible=0) == "Show All"


def test_streams_for_prepends_english():
    rows = [{"code": "es", "name": "Spanish"}, {"code": "fr", "name": "French"}]
    assert streams_for(rows) == [
        ("english", "English"), ("es", "Spanish"), ("fr", "French")]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_transcripts_logic.py -v`
Expected: FAIL (module/functions missing).

- [ ] **Step 3: Create `src/trbc_menubar/transcripts.py`**

```python
"""Pure helpers for the per-language transcript windows. The AppKit manager lives
in transcript_window.py and calls these."""


def streams_for(enabled_translations) -> list[tuple[str, str]]:
    """(key, title) per stream: English source first, then each enabled translation.
    The key doubles as the transcript filename stem (english.txt, es.txt, ...)."""
    streams = [("english", "English")]
    for t in enabled_translations:
        streams.append((t["code"], t["name"]))
    return streams


def show_all_label(n_total: int, n_visible: int) -> str:
    return "Hide All" if n_total > 0 and n_visible >= n_total else "Show All"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_transcripts_logic.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/transcripts.py tests/unit/menubar/test_transcripts_logic.py
git commit -m "feat(transcripts): stream list + show-all/hide-all label logic"
```

---

### Task 12: Single-language `TranscriptWindow` + `TranscriptWindows` manager

**Files:**
- Modify: `src/trbc_menubar/transcript_window.py`
- Test: `tests/unit/menubar/test_imports.py` (extend)

- [ ] **Step 1: Rewrite `src/trbc_menubar/transcript_window.py`**

```python
from pathlib import Path
from AppKit import (
    NSApp, NSWindow, NSScrollView, NSTextView, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect,
)
from trbc_menubar.transcripts import streams_for, show_all_label


class TranscriptWindow:
    """A scrolling NSTextView that tails ONE transcript file (one language)."""

    def __init__(self, transcripts_dir: Path, key: str, title: str):
        self._dir = Path(transcripts_dir)
        self._file = f"{key}.txt"
        self._title = title
        self._offset = 0
        self._window = None
        self._textview = None

    def _build(self) -> None:
        rect = NSMakeRect(200, 200, 480, 420)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_(self._title)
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
        NSApp.activateIgnoringOtherApps_(True)
        self._window.orderFrontRegardless()

    def hide(self) -> None:
        if self._window is not None:
            self._window.orderOut_(None)

    def is_visible(self) -> bool:
        return self._window is not None and self._window.isVisible()

    def poll(self) -> None:
        if not self.is_visible():
            return
        path = self._dir / self._file
        if not path.exists():
            return
        size = path.stat().st_size
        if size < self._offset:      # rotated/truncated — re-read from the top
            self._offset = 0
        if size <= self._offset:
            self._offset = size
            return
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(self._offset)
            new = f.read()
        self._offset = size
        for line in new.splitlines():
            if line.strip():
                self._append(line + "\n")

    def _append(self, text: str) -> None:
        storage = self._textview.textStorage()
        storage.beginEditing()
        storage.replaceCharactersInRange_withString_((storage.length(), 0), text)
        storage.endEditing()
        self._textview.scrollRangeToVisible_((storage.length(), 0))


class TranscriptWindows:
    """Owns one TranscriptWindow per stream (English + each enabled translation)."""

    def __init__(self, transcripts_dir: Path, enabled_translations):
        self._streams = streams_for(enabled_translations)
        self._windows = {
            key: TranscriptWindow(transcripts_dir, key, title)
            for key, title in self._streams
        }

    def keys(self):
        return [k for k, _ in self._streams]

    def title(self, key):
        return dict(self._streams)[key]

    def toggle(self, key):
        w = self._windows[key]
        w.hide() if w.is_visible() else w.show()

    def is_visible(self, key):
        return self._windows[key].is_visible()

    def n_visible(self):
        return sum(1 for w in self._windows.values() if w.is_visible())

    def show_all_label(self):
        return show_all_label(len(self._windows), self.n_visible())

    def show_all_or_hide_all(self):
        if self.n_visible() >= len(self._windows):
            for w in self._windows.values():
                w.hide()
        else:
            for w in self._windows.values():
                w.show()

    def poll(self):
        for w in self._windows.values():
            w.poll()
```

- [ ] **Step 2: Extend `tests/unit/menubar/test_imports.py`**

Replace the `test_transcript_window_imports` body and add a manager import check:

```python
def test_transcript_window_imports():
    from trbc_menubar.transcript_window import TranscriptWindow, TranscriptWindows
    assert TranscriptWindow is not None and TranscriptWindows is not None
```

- [ ] **Step 3: Run import + logic tests**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_imports.py tests/unit/menubar/test_transcripts_logic.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add src/trbc_menubar/transcript_window.py tests/unit/menubar/test_imports.py
git commit -m "feat(transcripts): one window per language + manager"
```

---

## Phase 5 — Settings window & menu wiring

### Task 13: The tabbed Settings window (AppKit view)

**Files:**
- Create: `src/trbc_menubar/settings_window.py`
- Modify: `tests/unit/menubar/test_imports.py`

> This is a thin view: it reads config via `settings.read_config`, edits in memory, and writes via `settings.write_config`. All decisions (validation, CRUD, reset, picker lists) call the pure functions already built and tested. It is import-smoke-tested; behaviour is validated on-device.

- [ ] **Step 1: Create `src/trbc_menubar/settings_window.py`**

```python
import threading
import sounddevice as sd
from pathlib import Path
from AppKit import (
    NSApp, NSWindow, NSTabView, NSTabViewItem, NSView, NSTextField, NSButton,
    NSPopUpButton, NSTableView, NSTableColumn, NSScrollView, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect,
)

from trbc_menubar import paths, settings, models


def output_devices() -> list[str]:
    return [d["name"] for d in sd.query_devices() if d["max_output_channels"] > 0]


def input_devices() -> list[str]:
    return [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]


def device_channel_counts() -> dict[str, int]:
    return {d["name"]: d["max_output_channels"]
            for d in sd.query_devices() if d["max_output_channels"] > 0}


class SettingsWindow:
    """Tabbed General / Translations / Voices window. Thin AppKit view over the
    pure settings/models helpers."""

    def __init__(self):
        self._window = None
        self._voice_status = {}     # voice_id -> "downloading 42%" / "installed" / "error: .."
        self._lock = threading.Lock()

    # --- lifecycle -------------------------------------------------------------
    def show(self):
        if self._window is None:
            self._build()
        self._reload()
        self._window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)
        self._window.orderFrontRegardless()

    def is_visible(self):
        return self._window is not None and self._window.isVisible()

    def poll(self):
        if self.is_visible():
            self._render_voices()

    # --- build -----------------------------------------------------------------
    def _build(self):
        rect = NSMakeRect(240, 240, 620, 520)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_("TRBC Settings")
        self._tabs = NSTabView.alloc().initWithFrame_(rect)
        self._tabs.addTabViewItem_(self._tab("General", self._build_general()))
        self._tabs.addTabViewItem_(self._tab("Translations", self._build_translations()))
        self._tabs.addTabViewItem_(self._tab("Voices", self._build_voices()))
        self._window.setContentView_(self._tabs)

    def _tab(self, label, view):
        item = NSTabViewItem.alloc().initWithIdentifier_(label)
        item.setLabel_(label)
        item.setView_(view)
        return item

    # NOTE: the field/table construction below is intentionally compact; positions
    # are approximate and tuned on-device. Each control's target/action calls a
    # method that delegates to settings.py / models.py.
    def _build_general(self):
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 620, 480))
        self._g_fields = {}
        y = 430
        self._input_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(180, y, 360, 26))
        view.addSubview_(self._labeled(view, "Input device", y, self._input_popup))
        for key, label in [("sample_rate", "Sample rate"),
                           ("chunk_duration_ms", "Chunk ms"),
                           ("silence_duration_ms", "Silence ms"),
                           ("vad_aggressiveness", "VAD (0-3)")]:
            y -= 36
            tf = NSTextField.alloc().initWithFrame_(NSMakeRect(180, y, 120, 24))
            self._g_fields[("audio", key)] = tf
            view.addSubview_(self._labeled(view, label, y, tf))
        for section, key, label in [("stt", "model", "STT model"),
                                    ("stt", "language", "STT language"),
                                    ("translation", "model", "Translation model")]:
            y -= 36
            tf = NSTextField.alloc().initWithFrame_(NSMakeRect(180, y, 240, 24))
            self._g_fields[(section, key)] = tf
            view.addSubview_(self._labeled(view, label, y, tf))
        # Launch-at-login / Start-on-launch checkboxes (moved here from the menu).
        from AppKit import NSSwitchButton
        y -= 44
        self._login_box = NSButton.alloc().initWithFrame_(NSMakeRect(180, y, 300, 22))
        self._login_box.setButtonType_(NSSwitchButton)
        self._login_box.setTitle_("Launch at login")
        self._login_box.setTarget_(self); self._login_box.setAction_("toggleLogin:")
        view.addSubview_(self._login_box)
        y -= 28
        self._start_box = NSButton.alloc().initWithFrame_(NSMakeRect(180, y, 300, 22))
        self._start_box.setButtonType_(NSSwitchButton)
        self._start_box.setTitle_("Start pipeline on launch")
        self._start_box.setTarget_(self); self._start_box.setAction_("toggleStartMode:")
        view.addSubview_(self._start_box)
        y -= 48
        save = NSButton.alloc().initWithFrame_(NSMakeRect(180, y, 120, 28))
        save.setTitle_("Save"); save.setTarget_(self); save.setAction_("saveGeneral:")
        view.addSubview_(save)
        reset = NSButton.alloc().initWithFrame_(NSMakeRect(310, y, 160, 28))
        reset.setTitle_("Reset to Defaults"); reset.setTarget_(self)
        reset.setAction_("resetGeneral:")
        view.addSubview_(reset)
        return view

    def _labeled(self, parent, text, y, control):
        lbl = NSTextField.alloc().initWithFrame_(NSMakeRect(20, y, 150, 24))
        lbl.setStringValue_(text); lbl.setEditable_(False); lbl.setBordered_(False)
        lbl.setDrawsBackground_(False)
        parent.addSubview_(lbl)
        parent.addSubview_(control)
        return control

    def _build_translations(self):
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 620, 480))
        self._tx_table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, 600, 420))
        for ident, title in [("on", "On"), ("name", "Language"), ("tts_voice", "Voice"),
                             ("output_device", "Device"), ("output_channel", "Ch")]:
            col = NSTableColumn.alloc().initWithIdentifier_(ident)
            col.headerCell().setStringValue_(title)
            self._tx_table.addTableColumn_(col)
        self._tx_table.setDataSource_(self)
        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(10, 60, 600, 410))
        scroll.setHasVerticalScroller_(True)
        scroll.setDocumentView_(self._tx_table)
        view.addSubview_(scroll)
        add = NSButton.alloc().initWithFrame_(NSMakeRect(10, 20, 150, 28))
        add.setTitle_("Add translation"); add.setTarget_(self); add.setAction_("addTranslation:")
        view.addSubview_(add)
        rm = NSButton.alloc().initWithFrame_(NSMakeRect(170, 20, 150, 28))
        rm.setTitle_("Remove selected"); rm.setTarget_(self); rm.setAction_("removeTranslation:")
        view.addSubview_(rm)
        return view

    def _build_voices(self):
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 620, 480))
        self._v_table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, 600, 420))
        for ident, title in [("voice", "Voice"), ("state", "State")]:
            col = NSTableColumn.alloc().initWithIdentifier_(ident)
            col.headerCell().setStringValue_(title)
            self._v_table.addTableColumn_(col)
        self._v_table.setDataSource_(self)
        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(10, 60, 600, 410))
        scroll.setHasVerticalScroller_(True)
        scroll.setDocumentView_(self._v_table)
        view.addSubview_(scroll)
        for i, (title, action) in enumerate(
                [("Install", "installVoice:"), ("Remove", "removeVoice:"),
                 ("Repair", "repairVoice:")]):
            b = NSButton.alloc().initWithFrame_(NSMakeRect(10 + i * 130, 20, 120, 28))
            b.setTitle_(title); b.setTarget_(self); b.setAction_(action)
            view.addSubview_(b)
        return view

    # --- data load / save ------------------------------------------------------
    def _reload(self):
        cfg = settings.read_config(paths.config_path())
        self._cfg = cfg
        self._input_popup.removeAllItems()
        self._input_popup.addItemsWithTitles_(input_devices())
        cur_in = cfg.get("audio", {}).get("input_device", "")
        if cur_in:
            self._input_popup.selectItemWithTitle_(cur_in)
        for (section, key), tf in self._g_fields.items():
            tf.setStringValue_(str(cfg.get(section, {}).get(key, "")))
        prefs = settings.load_prefs(paths.prefs_path())
        self._login_box.setState_(1 if prefs.get("launch_at_login") else 0)
        self._start_box.setState_(1 if prefs.get("start_on_launch") else 0)
        self._catalog = self._safe_catalog()
        self._tx_table.reloadData()
        self._render_voices()

    def _safe_catalog(self):
        try:
            return models.list_catalog()
        except Exception:
            return []

    def saveGeneral_(self, _sender):
        cfg = settings.read_config(paths.config_path())
        cfg.setdefault("audio", {})["input_device"] = self._input_popup.titleOfSelectedItem() or ""
        for (section, key), tf in self._g_fields.items():
            val = tf.stringValue()
            if key in ("sample_rate", "chunk_duration_ms", "silence_duration_ms",
                       "vad_aggressiveness"):
                try:
                    val = int(val)
                except ValueError:
                    continue
            cfg.setdefault(section, {})[key] = val
        settings.write_config(paths.config_path(), cfg)

    def resetGeneral_(self, _sender):
        cfg = settings.reset_numeric_defaults(settings.read_config(paths.config_path()))
        settings.write_config(paths.config_path(), cfg)
        self._reload()

    # --- voices rendering ------------------------------------------------------
    def _render_voices(self):
        if getattr(self, "_v_table", None) is not None:
            self._v_table.reloadData()

    # The translation add/edit dialog, install/remove/repair handlers, and the
    # NSTableViewDataSource methods (numberOfRowsInTableView_,
    # tableView_objectValueForTableColumn_row_) are implemented in Task 14.
```

- [ ] **Step 2: Add an import smoke test** in `tests/unit/menubar/test_imports.py`

```python
def test_settings_window_imports():
    from trbc_menubar.settings_window import SettingsWindow
    assert SettingsWindow is not None
```

- [ ] **Step 3: Run import smoke**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_imports.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add src/trbc_menubar/settings_window.py tests/unit/menubar/test_imports.py
git commit -m "feat(menubar): tabbed Settings window skeleton (thin view)"
```

---

### Task 14: Settings window data source + add/edit dialog + voice actions

**Files:**
- Modify: `src/trbc_menubar/settings_window.py`

> Behaviour-validated on-device; the underlying logic (CRUD, validation, pickers, remove/repair) is already unit-tested. Keep handlers thin — delegate to `settings`/`models`.

- [ ] **Step 1: Add the NSTableViewDataSource methods** to `SettingsWindow`

```python
    def numberOfRowsInTableView_(self, table):
        if table is self._tx_table:
            return len(settings.list_translations(self._cfg))
        if table is self._v_table:
            return len(self._catalog)
        return 0

    def tableView_objectValueForTableColumn_row_(self, table, col, row):
        ident = col.identifier()
        if table is self._tx_table:
            t = settings.list_translations(self._cfg)[row]
            if ident == "on":
                return "☑" if t["enabled"] else "☐"
            if ident == "output_channel":
                return "all" if t["output_channel"] == "all" else str(t["output_channel"])
            return str(t.get(ident, ""))
        if table is self._v_table:
            v = self._catalog[row]
            if ident == "voice":
                return v["id"]
            installed = models.installed_voices(paths.models_dir())
            with self._lock:
                st = self._voice_status.get(v["id"])
            if st:
                return st
            return "installed" if v["id"] in installed else \
                f"{v['size_bytes'] // 1_000_000} MB"
        return ""
```

- [ ] **Step 2: Add the guided add/edit dialog** using sequential `rumps`-free AppKit popups. Use a modal helper built from `NSAlert` + `NSPopUpButton`:

```python
    def addTranslation_(self, _sender):
        used = {t["code"] for t in settings.list_translations(self._cfg)}
        langs = models.catalog_languages(self._catalog, exclude_codes=used)
        if not langs:
            self._alert("No more languages available (catalog empty or all added).")
            return
        lang = self._choose("Language", [l["name"] for l in langs])
        if lang is None:
            return
        chosen_lang = langs[lang]
        voices = models.catalog_voices_for_code(self._catalog, chosen_lang["code"])
        vi = self._choose("Voice", [f"{v['id']}" for v in voices])
        if vi is None:
            return
        voice = voices[vi]
        devs = output_devices()
        di = self._choose("Output device", devs)
        if di is None:
            return
        device = devs[di]
        max_ch = device_channel_counts().get(device, 1)
        channel_opts = ["Mono (all)"] + [str(i) for i in range(max_ch)]
        ci = self._choose("Channel", channel_opts)
        if ci is None:
            return
        channel = "all" if ci == 0 else int(channel_opts[ci])
        cfg = settings.add_translation(
            settings.read_config(paths.config_path()),
            chosen_lang["code"], chosen_lang["name"], voice["id"], device, channel)
        # Reuse the tested validator (treat the just-chosen voice as available, since
        # its download may be queued below). Catches duplicate channel on the same
        # device / out-of-range before persisting.
        installed = models.installed_voices(paths.models_dir()) | {voice["id"]}
        try:
            settings.validate_translations(cfg, installed, device_channel_counts())
        except ValueError as e:
            self._alert(str(e))
            return
        settings.write_config(paths.config_path(), cfg)
        if not models.voice_present(paths.models_dir(), voice["id"]):
            self._start_voice_download(voice["id"])
        self._reload()

    def removeTranslation_(self, _sender):
        row = self._tx_table.selectedRow()
        rows = settings.list_translations(self._cfg)
        if 0 <= row < len(rows):
            cfg = settings.remove_translation(
                settings.read_config(paths.config_path()), rows[row]["code"])
            settings.write_config(paths.config_path(), cfg)
            self._reload()
```

- [ ] **Step 3: Add the small AppKit helpers** (`_choose`, `_alert`) and voice action handlers:

```python
    def _alert(self, message):
        from AppKit import NSAlert
        a = NSAlert.alloc().init()
        a.setMessageText_(message)
        a.runModal()

    def _choose(self, prompt, options):
        """Modal single-choice popup. Returns the selected index, or None if cancelled."""
        from AppKit import NSAlert, NSPopUpButton
        if not options:
            self._alert(f"No options for {prompt}.")
            return None
        a = NSAlert.alloc().init()
        a.setMessageText_(prompt)
        a.addButtonWithTitle_("OK")
        a.addButtonWithTitle_("Cancel")
        popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 280, 26))
        popup.addItemsWithTitles_(list(options))
        a.setAccessoryView_(popup)
        if a.runModal() == 1000:  # NSAlertFirstButtonReturn
            return popup.indexOfSelectedItem()
        return None

    def _selected_voice_id(self):
        row = self._v_table.selectedRow()
        if 0 <= row < len(self._catalog):
            return self._catalog[row]["id"]
        return None

    def _start_voice_download(self, voice_id, repair=False):
        def run():
            def cb(done, total):
                pct = int(100 * done / total) if total else 0
                with self._lock:
                    self._voice_status[voice_id] = f"downloading {pct}%"
            try:
                if repair:
                    models.repair_voice(voice_id, paths.models_dir(), progress_cb=cb)
                else:
                    models.download_voice(voice_id, paths.models_dir(), progress_cb=cb)
                with self._lock:
                    self._voice_status[voice_id] = "installed"
            except Exception as e:  # noqa: BLE001
                with self._lock:
                    self._voice_status[voice_id] = f"error: {e}"
        threading.Thread(target=run, daemon=True).start()

    def installVoice_(self, _sender):
        vid = self._selected_voice_id()
        if vid:
            self._start_voice_download(vid)

    def repairVoice_(self, _sender):
        vid = self._selected_voice_id()
        if vid:
            self._start_voice_download(vid, repair=True)

    def removeVoice_(self, _sender):
        vid = self._selected_voice_id()
        if vid:
            models.remove_voice(paths.models_dir(), vid)
            with self._lock:
                self._voice_status.pop(vid, None)
            self._render_voices()

    def toggleLogin_(self, _sender):
        from trbc_menubar import login_item
        prefs = settings.load_prefs(paths.prefs_path())
        new = self._login_box.state() == 1
        if new:
            login_item.enable(["/usr/bin/open", "-a", "TRBC Translator"])
        else:
            login_item.disable()
        prefs["launch_at_login"] = new
        settings.save_prefs(paths.prefs_path(), prefs)

    def toggleStartMode_(self, _sender):
        prefs = settings.load_prefs(paths.prefs_path())
        prefs["start_on_launch"] = self._start_box.state() == 1
        settings.save_prefs(paths.prefs_path(), prefs)
```

- [ ] **Step 4: Run import smoke (catches syntax/selector typos)**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_imports.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/settings_window.py
git commit -m "feat(menubar): settings window data source, add dialog, voice actions"
```

---

### Task 15: Rewire `app.py` menu (Settings…, Transcripts ▸) and delete `voice_window.py`

**Files:**
- Modify: `src/trbc_menubar/app.py`
- Delete: `src/trbc_menubar/voice_window.py`
- Test: `tests/unit/menubar/test_imports.py` (drop the VoiceWindow import test)

- [ ] **Step 1: Replace the menu + actions in `src/trbc_menubar/app.py`**

Imports at top — replace the VoiceWindow/TranscriptWindow imports:

```python
from trbc_menubar.transcript_window import TranscriptWindows
from trbc_menubar.settings_window import SettingsWindow
from trbc_menubar import transcripts as transcripts_logic  # noqa: F401 (label logic via manager)
```

In `__init__`, replace `self._transcripts = None` / `self._voices = None` with:

```python
        self._transcripts = None      # TranscriptWindows, built at launch
        self._settings_window = None
```

Replace `_build_menu` with the slimmed menu (note the dynamic `Transcripts` submenu built by a helper):

```python
    def _build_menu(self):
        self.menu = [
            rumps.MenuItem("Start", callback=self._start),
            rumps.MenuItem("Stop", callback=self._stop),
            None,
            self._transcripts_menu(),
            rumps.MenuItem("Settings…", callback=self._open_settings),
            rumps.MenuItem("Set API Key…", callback=self._set_key),
            None,
            rumps.MenuItem("Quit", callback=self._quit),
        ]

    def _transcripts_menu(self):
        item = rumps.MenuItem("Transcripts")
        cfg = settings.read_config(paths.config_path())
        enabled = settings.enabled_translations(cfg)
        if self._transcripts is None:
            self._transcripts = TranscriptWindows(paths.transcripts_dir(), enabled)
        for key in self._transcripts.keys():
            mi = rumps.MenuItem(self._transcripts.title(key),
                                callback=lambda s, k=key: self._toggle_transcript(k))
            mi.state = 1 if self._transcripts.is_visible(key) else 0
            item.add(mi)
        item.add(None)
        item.add(rumps.MenuItem(self._transcripts.show_all_label(),
                                callback=self._toggle_all_transcripts))
        return item

    def _toggle_transcript(self, key):
        self._transcripts.toggle(key)
        self._build_menu()  # refresh checkmarks + Show/Hide All label

    def _toggle_all_transcripts(self, _):
        self._transcripts.show_all_or_hide_all()
        self._build_menu()

    def _open_settings(self, _):
        if self._settings_window is None:
            self._settings_window = SettingsWindow()
        self._settings_window.show()
```

Delete the now-dead actions: `_set_input`, `_set_output`, `_toggle`, `_show_transcripts`, `_manage_voices`, `_redownload`, `_device_menu`, `_translations_menu`, `_settings_menu`, `_toggle_login`, `_toggle_start_mode`. Launch-at-login and start-on-launch are NOT lost — they now live as checkboxes on the General tab (Tasks 13-14), so deleting the menu handlers here is safe.

Update `_launch` to (re)build the transcript manager for the current enabled set:

```python
    def _launch(self, codes):
        self._controller.start(env_extra={"ANTHROPIC_API_KEY": keychain.get_key()})
        cfg = settings.read_config(paths.config_path())
        self._transcripts = TranscriptWindows(
            paths.transcripts_dir(), settings.enabled_translations(cfg))
        self._build_menu()
        self.title = RUNNING
```

Update `_tick` transcript polling:

```python
    def _tick(self, _):
        if self._transcripts is not None:
            self._transcripts.poll()
        if self._settings_window is not None:
            self._settings_window.poll()
        # ... keep the existing _phase state machine below unchanged ...
```

- [ ] **Step 2: Delete `voice_window.py` and its import test**

```bash
git rm src/trbc_menubar/voice_window.py
```

In `tests/unit/menubar/test_imports.py`, delete `test_voice_window_imports`.

- [ ] **Step 3: Run the full menubar suite + import smoke**

Run: `.venv/bin/python -m pytest tests/unit/menubar -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add src/trbc_menubar/app.py tests/unit/menubar/test_imports.py
git commit -m "feat(menubar): Settings… + Transcripts submenu; drop VoiceWindow"
```

---

## Phase 6 — Full verification

### Task 16: Whole-suite green + on-device checklist

**Files:** none (verification only)

- [ ] **Step 1: Run the entire suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all green (no references to removed `DEFAULT_CONFIG`, `output_channel_map`, `set_input_device`, `set_output_device`, `resolve_channels`, `VoiceWindow`).

- [ ] **Step 2: Grep for dangling references**

Run:
```bash
grep -rn "output_channel_map\|DEFAULT_CONFIG\|set_input_device\|set_output_device\|resolve_channels\|VoiceWindow\|AudioOutput" src/ tests/
```
Expected: no hits in `src/` except an intentional `AudioOutput` definition file if still present (its single-language use is removed from `__main__`; the class may remain unused or be deleted in a follow-up). Fix any stragglers.

- [ ] **Step 3: On-device validation** (manual; record results in CATCHUP)

Launch: `TRBC_APP_DIR="$(pwd)" .venv/bin/python -m trbc_menubar`
Confirm:
- Settings… opens the tabbed window; General fields populate; Save persists; Reset restores numerics only.
- Translations tab: Add walks Language ▸ Voice ▸ Device ▸ Channel; an uninstalled voice triggers a background download; Remove works.
- Voices tab: Install / Remove / Repair work; progress updates live.
- Transcripts ▸ lists English + each enabled translation; per-item toggles; Show All flips to Hide All when all open.
- Start with two translations on different devices → both stream to their channels; `Mono (all)` duplicates across a stereo device.

- [ ] **Step 4: Final commit (if any fixups)**

```bash
git add -A
git commit -m "chore: settings UI overhaul verification fixups"
```

---

## Self-Review Notes

- **Spec coverage:** tabbed window (T13-15), multi-device schema + migration (T1-2), first-run seeding (T3), CRUD + per-device validation + reset (T4-5), mixer `all` + per-device wiring (T6-8), remove/repair + pickers (T9-10), per-language transcript windows + show/hide-all (T11-12), menu simplification + delete VoiceWindow (T15), pytest-only logic with smoke-tested views (throughout). All spec sections map to a task.
- **Launch-at-login / Start-on-launch:** moved into the General tab as checkboxes (T13 build, T14 `toggleLogin_`/`toggleStartMode_` handlers, T15 drops the old menu handlers). No regression.
- **Live validation:** the add-translation flow calls the tested `validate_translations` before persisting (T14), satisfying the spec's "flag duplicate channel on the same device / out-of-range before save."
- **Out of scope:** Phase 2 py2app/DMG bundling; icons (already done).
