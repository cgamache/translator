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
