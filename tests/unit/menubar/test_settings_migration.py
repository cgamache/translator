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
