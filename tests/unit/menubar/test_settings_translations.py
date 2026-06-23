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
        "tts_speed": 1.1,
    }]


def test_add_and_set_translation_carry_tts_speed():
    cfg = settings.add_translation(_base(), "hi", "Hindi", "hi_IN-x-medium",
                                   "BlackHole 16ch", 0, tts_speed=0.9)
    assert settings.list_translations(cfg)[0]["tts_speed"] == 0.9
    cfg = settings.set_translation(cfg, "hi", tts_speed=1.3)
    assert settings.list_translations(cfg)[0]["tts_speed"] == 1.3


def test_list_translations_defaults_tts_speed_when_absent():
    cfg = {"audio": {"input_device": "Mic"},
           "languages": [{"code": "es", "name": "Spanish", "tts_voice": "v"}]}
    assert settings.list_translations(cfg)[0]["tts_speed"] == 1.1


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
