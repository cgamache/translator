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
