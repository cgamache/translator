import json
import os
import re
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

from faster_whisper import WhisperModel


def _hf_hub_cache() -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    if os.environ.get("HF_HOME"):
        return Path(os.environ["HF_HOME"]) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def installed_voices(models_dir: Path) -> set[str]:
    return {p.stem for p in Path(models_dir).glob("*.onnx")}


def voice_present(models_dir: Path, voice_id: str) -> bool:
    return (Path(models_dir) / f"{voice_id}.onnx").exists()


def stt_present(models_dir: Path, model_size: str) -> bool:
    # faster-whisper downloads to <root>/models--Systran--faster-whisper-<size>/snapshots/*/model.bin
    glob_pattern = f"*faster-whisper-{model_size}/**/model.bin"
    return (
        any(Path(models_dir).glob(glob_pattern))
        or any(_hf_hub_cache().glob(glob_pattern))
    )


def models_present(models_dir: Path, model_size: str, voice_ids) -> bool:
    return stt_present(models_dir, model_size) and all(
        voice_present(models_dir, v) for v in voice_ids)


_VOICES_JSON = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/voices.json?download=true"
)


def _default_loader() -> dict:
    with urlopen(_VOICES_JSON) as response:  # network; injected in tests
        return json.load(response)


def list_catalog(loader=_default_loader) -> list[dict]:
    """Piper voices grouped/sorted by language then id. Each entry:
    {id, language, code, quality, size_bytes (the .onnx model only)}."""
    index = loader()
    catalog = []
    for vid, meta in index.items():
        onnx_bytes = sum(
            f["size_bytes"] for path, f in meta.get("files", {}).items()
            if path.endswith(".onnx"))
        catalog.append({
            "id": vid,
            "language": meta["language"]["name_english"],
            "code": meta["language"]["code"],
            "country": meta["language"].get("country_english", ""),
            "quality": meta.get("quality", ""),
            "size_bytes": onnx_bytes,
        })
    catalog.sort(key=lambda c: (c["language"], c["id"]))
    return catalog


# Mirrors piper.download_voices URL + pattern so we can stream with byte progress.
_URL_FORMAT = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
    "{lang_family}/{lang_code}/{voice_name}/{voice_quality}/"
    "{lang_code}-{voice_name}-{voice_quality}{extension}?download=true"
)
_VOICE_PATTERN = re.compile(
    r"^(?P<lang_family>[^_]+)_(?P<lang_region>[^-]+)-(?P<voice_name>.+)-(?P<voice_quality>[^-]+)$"
)


def _stream_to_file(url, dest, progress_cb, base_done, grand_total):
    with urlopen(url) as response:
        length = int(response.headers.get("Content-Length") or 0)
        done = base_done
        with open(dest, "wb") as f:
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb:
                    progress_cb(done, grand_total or length or done)
    return done


def download_voice(voice_id: str, models_dir: Path, progress_cb=None) -> None:
    m = _VOICE_PATTERN.match(voice_id.strip())
    if not m:
        raise ValueError(
            f"Voice {voice_id!r} did not match pattern <lang>-<name>-<quality>")
    lang_code = f"{m['lang_family']}_{m['lang_region']}"
    args = {"lang_family": m["lang_family"], "lang_code": lang_code,
            "voice_name": m["voice_name"], "voice_quality": m["voice_quality"]}
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    onnx_url = _URL_FORMAT.format(extension=".onnx", **args)
    json_url = _URL_FORMAT.format(extension=".onnx.json", **args)
    done = _stream_to_file(onnx_url, models_dir / f"{voice_id}.onnx",
                           progress_cb, 0, 0)
    done = _stream_to_file(json_url, models_dir / f"{voice_id}.onnx.json",
                           progress_cb, done, 0)
    if progress_cb:
        progress_cb(done, done)  # ensure a terminal done==total tick


def download_stt(model_size: str, models_dir: Path, progress_cb=None) -> None:
    # huggingface_hub does not expose byte progress here; report coarse start/finish.
    if progress_cb:
        progress_cb(0, 1)
    WhisperModel(model_size, device="cpu", compute_type="int8",
                 download_root=str(models_dir))
    if progress_cb:
        progress_cb(1, 1)


def remove_voice(models_dir: Path, voice_id: str) -> None:
    """Delete a voice's .onnx and .onnx.json if present (no error if missing)."""
    mdir = Path(models_dir)
    for suffix in (".onnx", ".onnx.json"):
        f = mdir / f"{voice_id}{suffix}"
        if f.exists():
            f.unlink()


def repair_voice(voice_id: str, models_dir: Path, progress_cb=None) -> None:
    """Remove the voice then download a fresh copy."""
    remove_voice(models_dir, voice_id)
    download_voice(voice_id, models_dir, progress_cb)


def catalog_languages(catalog, exclude_codes=frozenset()) -> list[dict]:
    """Distinct {code, name} languages in the catalog, minus exclude_codes,
    sorted by name. When several distinct codes share an English name (e.g.
    es_ES/es_MX/es_AR all 'Spanish'), the name is qualified by country so every
    regional variant is selectable — otherwise identical names collapse in the
    picker and only one variant is reachable. First entry seen for a code wins."""
    seen = {}  # code -> {"name", "country"}
    for v in catalog:
        if v["code"] in exclude_codes or v["code"] in seen:
            continue
        seen[v["code"]] = {"name": v["language"], "country": v.get("country", "")}
    name_counts = Counter(info["name"] for info in seen.values())
    out = []
    for code, info in seen.items():
        name = info["name"]
        if name_counts[name] > 1 and info["country"]:
            name = f"{name} ({info['country']})"
        out.append({"code": code, "name": name})
    return sorted(out, key=lambda d: d["name"])


def catalog_voices_for_code(catalog, code) -> list[dict]:
    """Catalog entries for a language code, in catalog order."""
    return [v for v in catalog if v["code"] == code]
