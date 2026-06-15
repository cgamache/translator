import json
from pathlib import Path

import yaml

DEFAULT_PREFS = {"launch_at_login": False, "start_on_launch": False}


def load_prefs(path: Path) -> dict:
    prefs = dict(DEFAULT_PREFS)
    if Path(path).exists():
        prefs.update(json.loads(Path(path).read_text()))
    return prefs


def save_prefs(path: Path, prefs: dict) -> None:
    Path(path).write_text(json.dumps(prefs, indent=2))


def read_config(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text()) or {}


def write_config(path: Path, cfg: dict) -> None:
    Path(path).write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))


def _update(path: Path, mutate) -> None:
    cfg = read_config(path)
    cfg.setdefault("audio", {})
    mutate(cfg)
    write_config(path, cfg)


def set_input_device(path: Path, name: str) -> None:
    _update(path, lambda cfg: cfg["audio"].__setitem__("input_device", name))


def set_output_device(path: Path, name: str) -> None:
    _update(path, lambda cfg: cfg["audio"].__setitem__("output_device", name))
