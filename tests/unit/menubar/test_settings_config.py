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


def test_ensure_config_seeds_default_with_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "system_default_input", lambda: "Test Mic")
    p = tmp_path / "config.yaml"
    settings.ensure_config(p)
    cfg = settings.read_config(p)
    assert cfg["environment"] == "production"
    assert cfg["stt"]["model"] == "small.en"
    assert cfg["languages"] == []
    assert cfg["audio"]["input_device"] == "Test Mic"


def test_ensure_config_does_not_overwrite_existing(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("environment: custom\n")
    settings.ensure_config(p)
    assert settings.read_config(p)["environment"] == "custom"


def test_default_config_includes_transcripts_dir():
    assert settings.default_config()["transcripts_dir"] == settings.DEFAULT_TRANSCRIPTS_DIR


def test_transcripts_dir_defaults_and_expands(tmp_path):
    from pathlib import Path
    # Default when unset, expanded (no ~), and never created on resolve.
    d = settings.transcripts_dir({})
    assert d == (Path.home() / "Documents" / "translator")
    assert not d.exists() or d.is_dir()  # we did not create it
    # Honors an explicit configured path, expanding ~.
    assert settings.transcripts_dir({"transcripts_dir": "~/foo/bar"}) == (
        Path.home() / "foo" / "bar")
    assert settings.transcripts_dir({"transcripts_dir": str(tmp_path)}) == tmp_path


def test_transcripts_dir_does_not_create_folder(tmp_path):
    target = tmp_path / "never_created"
    settings.transcripts_dir({"transcripts_dir": str(target)})
    assert not target.exists()




def test_default_config_seeds_input_channel():
    assert settings.default_config()["audio"]["input_channel"] == 0
