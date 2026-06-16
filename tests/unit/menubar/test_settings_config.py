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


def test_read_config_missing_file_returns_empty(tmp_path):
    assert settings.read_config(tmp_path / "nope.yaml") == {}


def test_ensure_config_seeds_default_with_environment(tmp_path):
    p = tmp_path / "config.yaml"
    settings.ensure_config(p)
    cfg = settings.read_config(p)
    assert cfg["environment"] == "production"
    assert cfg["stt"]["model"] == "small.en"
    assert cfg["languages"][0]["code"] == "es"


def test_ensure_config_does_not_overwrite_existing(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("environment: custom\n")
    settings.ensure_config(p)
    assert settings.read_config(p)["environment"] == "custom"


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
