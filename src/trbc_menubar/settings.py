import copy
import json
from pathlib import Path

import yaml

DEFAULT_PREFS = {"launch_at_login": False, "start_on_launch": False}

DEFAULT_TRANSCRIPTS_DIR = "~/Documents/translator"


def transcripts_dir(cfg: dict) -> Path:
    """Configured transcripts folder, expanded to an absolute path. Does NOT create
    it — the folder is only created when the pipeline starts."""
    return Path(cfg.get("transcripts_dir") or DEFAULT_TRANSCRIPTS_DIR).expanduser()


def load_prefs(path: Path) -> dict:
    prefs = dict(DEFAULT_PREFS)
    if Path(path).exists():
        prefs.update(json.loads(Path(path).read_text()))
    return prefs


def save_prefs(path: Path, prefs: dict) -> None:
    Path(path).write_text(json.dumps(prefs, indent=2))


def read_config(path: Path) -> dict:
    p = Path(path)
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text()) or {}


NUMERIC_DEFAULTS = {
    "audio": {
        "sample_rate": 16000,
        "chunk_duration_ms": 3000,
        "silence_duration_ms": 700,
        "vad_aggressiveness": 2,
    },
    "stt": {"model": "small.en", "language": "en"},
    "translation": {"model": "claude-haiku-4-5"},
}


def system_default_input() -> str | None:
    """Name of the macOS system default input device, or None if unavailable."""
    try:
        import sounddevice as sd
        idx = sd.default.device[0]
        if idx is None or idx < 0:
            return None
        return sd.query_devices(idx)["name"]
    except Exception:
        return None


def default_config() -> dict:
    return {
        "environment": "production",
        "audio": {
            "input_device": system_default_input() or "",
            "input_channel": 0,
            **copy.deepcopy(NUMERIC_DEFAULTS["audio"]),
        },
        "stt": copy.deepcopy(NUMERIC_DEFAULTS["stt"]),
        "translation": copy.deepcopy(NUMERIC_DEFAULTS["translation"]),
        "transcripts_dir": DEFAULT_TRANSCRIPTS_DIR,
        "languages": [],
    }


def ensure_config(path: Path) -> None:
    """Seed a default config.yaml on first run; migrate an existing one in place."""
    p = Path(path)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        write_config(p, default_config())
        return
    migrated = migrate(read_config(p))
    write_config(p, migrated)


def write_config(path: Path, cfg: dict) -> None:
    Path(path).write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))


def list_translations(cfg: dict) -> list[dict]:
    out = []
    for lang in cfg.get("languages", []):
        out.append({
            "code": lang["code"],
            "name": lang["name"],
            "tts_voice": lang["tts_voice"],
            "enabled": lang.get("enabled", True),
            "output_device": lang.get("output_device", ""),
            "output_channel": lang.get("output_channel", 0),
            "tts_speed": lang.get("tts_speed", 1.1),
        })
    return out


def enabled_translations(cfg: dict) -> list[dict]:
    return [t for t in list_translations(cfg) if t["enabled"]]


# Fields whose values arrive from AppKit popup titles as objc.pyobjc_unicode, which
# yaml.safe_dump cannot serialize — coerce to plain str before they enter the config.
_STR_FIELDS = ("code", "name", "tts_voice", "output_device")


def add_translation(cfg, code, name, tts_voice, output_device, output_channel,
                    enabled=True, tts_speed=1.1) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("languages", []).append({
        "code": str(code), "name": str(name), "tts_voice": str(tts_voice),
        "enabled": enabled, "output_device": str(output_device),
        "output_channel": output_channel, "tts_speed": tts_speed,
    })
    return cfg


def set_translation(cfg, code, **changes) -> dict:
    cfg = copy.deepcopy(cfg)
    for lang in cfg.get("languages", []):
        if lang["code"] == code:
            for key in ("name", "tts_voice", "enabled", "output_device",
                        "output_channel", "tts_speed"):
                if key in changes:
                    val = changes[key]
                    lang[key] = str(val) if key in _STR_FIELDS else val
            break
    return cfg


def remove_translation(cfg, code) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg["languages"] = [l for l in cfg.get("languages", []) if l["code"] != code]
    return cfg


def migrate(cfg: dict) -> dict:
    """Upgrade an old-shape config (global audio.output_device + output_channel_map)
    to per-translation output_device + output_channel. Idempotent."""
    audio = cfg.get("audio", {})
    if "output_device" not in audio and "output_channel_map" not in audio:
        return cfg  # already new shape
    cfg = copy.deepcopy(cfg)
    audio = cfg.setdefault("audio", {})
    old_device = audio.pop("output_device", "")
    chmap = audio.pop("output_channel_map", {}) or {}
    for i, lang in enumerate(cfg.get("languages", [])):
        lang.setdefault("output_device", old_device)
        lang.setdefault("output_channel", chmap.get(lang["code"], i))
    return cfg


def validate_translations(cfg, installed_voices: set[str],
                          device_channels: dict[str, int]) -> None:
    """Raise ValueError on the first problem among ENABLED translations.
    device_channels maps an output device name to its channel count."""
    seen_codes = set()
    seen_dev_ch = set()
    for t in enabled_translations(cfg):
        if t["code"] in seen_codes:
            raise ValueError(f"duplicate language code: {t['code']}")
        seen_codes.add(t["code"])
        if t["tts_voice"] not in installed_voices:
            raise ValueError(f"voice not installed for {t['code']}: {t['tts_voice']}")
        ch = t["output_channel"]
        dev = t["output_device"]
        if ch == "all":
            continue
        max_ch = device_channels.get(dev, 0)
        if not isinstance(ch, int) or ch < 0 or ch >= max_ch:
            raise ValueError(
                f"output channel out of range for {t['code']}: {ch} on {dev!r}")
        key = (dev, ch)
        if key in seen_dev_ch:
            raise ValueError(f"duplicate output channel {ch} on device {dev!r}")
        seen_dev_ch.add(key)


def reset_numeric_defaults(cfg: dict) -> dict:
    """Restore numeric/processing settings to defaults; leave input device + languages."""
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("audio", {}).update(copy.deepcopy(NUMERIC_DEFAULTS["audio"]))
    cfg["stt"] = copy.deepcopy(NUMERIC_DEFAULTS["stt"])
    cfg["translation"] = copy.deepcopy(NUMERIC_DEFAULTS["translation"])
    return cfg
