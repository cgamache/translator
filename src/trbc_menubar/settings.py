import copy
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


def _channel_map(cfg: dict) -> dict:
    return cfg.setdefault("audio", {}).setdefault("output_channel_map", {})


def list_translations(cfg: dict) -> list[dict]:
    chmap = cfg.get("audio", {}).get("output_channel_map", {})
    out = []
    for lang in cfg.get("languages", []):
        out.append({
            "code": lang["code"],
            "name": lang["name"],
            "tts_voice": lang["tts_voice"],
            "enabled": lang.get("enabled", True),
            "output_channel": chmap.get(lang["code"]),
        })
    return out


def enabled_translations(cfg: dict) -> list[dict]:
    return [t for t in list_translations(cfg) if t["enabled"]]


def add_translation(cfg, code, name, tts_voice, output_channel, enabled=True) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("languages", []).append(
        {"code": code, "name": name, "tts_voice": tts_voice, "enabled": enabled})
    _channel_map(cfg)[code] = output_channel
    return cfg


def set_translation(cfg, code, **changes) -> dict:
    cfg = copy.deepcopy(cfg)
    for lang in cfg.get("languages", []):
        if lang["code"] == code:
            for key in ("name", "tts_voice", "enabled"):
                if key in changes:
                    lang[key] = changes[key]
            if "output_channel" in changes:
                _channel_map(cfg)[code] = changes["output_channel"]
            break
    return cfg


def remove_translation(cfg, code) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg["languages"] = [l for l in cfg.get("languages", []) if l["code"] != code]
    _channel_map(cfg).pop(code, None)
    return cfg


def validate_translations(cfg, installed_voices: set[str], device_channels: int) -> None:
    enabled = enabled_translations(cfg)
    seen_codes, seen_channels = set(), set()
    for t in enabled:
        if t["code"] in seen_codes:
            raise ValueError(f"duplicate language code: {t['code']}")
        seen_codes.add(t["code"])
        if t["tts_voice"] not in installed_voices:
            raise ValueError(f"voice not installed for {t['code']}: {t['tts_voice']}")
        ch = t["output_channel"]
        if ch is None or ch < 0 or ch >= device_channels:
            raise ValueError(f"output channel out of range for {t['code']}: {ch}")
        if ch in seen_channels:
            raise ValueError(f"duplicate output channel: {ch}")
        seen_channels.add(ch)
