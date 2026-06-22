import os
from pathlib import Path


def app_data_dir() -> Path:
    """Root for all app state. Override with TRBC_APP_DIR (tests/dev); defaults to the
    standard macOS Application Support location. Created on access."""
    override = os.environ.get("TRBC_APP_DIR")
    base = Path(override) if override else (
        Path.home() / "Library" / "Application Support" / "TRBC Translator"
    )
    base.mkdir(parents=True, exist_ok=True)
    return base


def config_path() -> Path:
    return app_data_dir() / "config.yaml"


def prefs_path() -> Path:
    return app_data_dir() / "prefs.json"


def _subdir(name: str) -> Path:
    d = app_data_dir() / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir() -> Path:
    return _subdir("models")


def transcripts_dir() -> Path:
    return _subdir("transcripts")


def resource_path(name: str) -> Path:
    """Path to a static asset shipped alongside the package (icons, etc.).
    Resolves both when run from source and when copied into a py2app bundle."""
    return Path(__file__).resolve().parent / "resources" / name
