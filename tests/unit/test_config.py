from pathlib import Path
import pytest
from trbc.config import load_config, AppConfig, AudioConfig, LanguageConfig, STTConfig, TranslationConfig


def test_load_config_returns_app_config(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("""
environment: dev
audio:
  input_device: "Test Mic"
  output_device: "Test Speaker"
  sample_rate: 16000
  chunk_duration_ms: 3000
  output_channel_map:
    es: 0
languages:
  - code: es
    name: Spanish
    tts_voice: nova
    enabled: true
stt:
  model: medium
  language: en
translation:
  model: claude-haiku-4-5
""")
    config = load_config(cfg_file)
    assert isinstance(config, AppConfig)
    assert config.environment == "dev"
    assert isinstance(config.audio, AudioConfig)
    assert config.audio.input_device == "Test Mic"
    assert config.audio.sample_rate == 16000
    assert config.audio.output_channel_map == {"es": 0}
    assert len(config.languages) == 1
    assert isinstance(config.languages[0], LanguageConfig)
    assert config.languages[0].code == "es"
    assert config.languages[0].tts_voice == "nova"
    assert isinstance(config.stt, STTConfig)
    assert config.stt.model == "medium"
    assert isinstance(config.translation, TranslationConfig)
    assert config.translation.model == "claude-haiku-4-5"


def test_load_config_filters_disabled_languages(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("""
environment: dev
audio:
  input_device: "Mic"
  output_device: "Speaker"
  sample_rate: 16000
  chunk_duration_ms: 3000
  output_channel_map:
    es: 0
    fr: 1
languages:
  - code: es
    name: Spanish
    tts_voice: nova
    enabled: true
  - code: fr
    name: French
    tts_voice: alloy
    enabled: false
stt:
  model: medium
  language: en
translation:
  model: claude-haiku-4-5
""")
    config = load_config(cfg_file)
    enabled = [l for l in config.languages if l.enabled]
    assert len(enabled) == 1
    assert enabled[0].code == "es"
