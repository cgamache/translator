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
