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
    tts_speed: 1.2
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
    # Per-language TTS speed: explicit value loads; absent falls back to the default.
    assert cfg.languages[0].tts_speed == 1.2
    assert cfg.languages[1].tts_speed == 1.1
    # transcripts_dir absent here -> default.
    assert cfg.transcripts_dir == "~/Documents/translator"


def test_loads_explicit_transcripts_dir(tmp_path):
    p = _write(tmp_path, """
environment: test
audio: {input_device: Mic}
transcripts_dir: ~/Documents/sermons
languages: []
stt: {model: small.en, language: en}
translation: {model: claude-haiku-4-5}
""")
    assert load_config(p).transcripts_dir == "~/Documents/sermons"


def test_loads_input_channel(tmp_path):
    p = _write(tmp_path, """
environment: test
audio: {input_device: Mic, input_channel: 4}
languages: []
stt: {model: small.en, language: en}
translation: {model: claude-haiku-4-5}
""")
    assert load_config(p).audio.input_channel == 4


def test_input_channel_defaults_to_zero(tmp_path):
    p = _write(tmp_path, """
environment: test
audio: {input_device: Mic}
languages: []
stt: {model: small.en, language: en}
translation: {model: claude-haiku-4-5}
""")
    assert load_config(p).audio.input_channel == 0
