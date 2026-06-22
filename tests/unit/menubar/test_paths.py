from pathlib import Path
from trbc_menubar import paths


def test_app_data_dir_honors_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("TRBC_APP_DIR", str(tmp_path))
    assert paths.app_data_dir() == tmp_path
    assert paths.app_data_dir().is_dir()  # created on access


def test_default_app_data_dir_is_application_support(monkeypatch):
    monkeypatch.delenv("TRBC_APP_DIR", raising=False)
    assert paths.app_data_dir() == (
        Path.home() / "Library" / "Application Support" / "TRBC Translator"
    )


def test_derived_paths_live_under_app_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("TRBC_APP_DIR", str(tmp_path))
    assert paths.config_path() == tmp_path / "config.yaml"
    assert paths.prefs_path() == tmp_path / "prefs.json"
    assert paths.models_dir() == tmp_path / "models"
    assert paths.transcripts_dir() == tmp_path / "transcripts"
    assert paths.models_dir().is_dir()  # dir paths are created


def test_resource_path_resolves_shipped_icons():
    # Icons are package data, independent of TRBC_APP_DIR.
    for name in ("tray.png", "app.png", "app.icns"):
        p = paths.resource_path(name)
        assert p.is_file(), f"missing shipped resource: {name}"
