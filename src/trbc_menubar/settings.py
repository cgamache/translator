import json
from pathlib import Path

DEFAULT_PREFS = {"launch_at_login": False, "start_on_launch": False}


def load_prefs(path: Path) -> dict:
    prefs = dict(DEFAULT_PREFS)
    if Path(path).exists():
        prefs.update(json.loads(Path(path).read_text()))
    return prefs


def save_prefs(path: Path, prefs: dict) -> None:
    Path(path).write_text(json.dumps(prefs, indent=2))
