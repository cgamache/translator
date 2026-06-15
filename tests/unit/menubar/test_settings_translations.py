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
