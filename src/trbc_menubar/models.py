import json
from pathlib import Path
from urllib.request import urlopen


def installed_voices(models_dir: Path) -> set[str]:
    return {p.stem for p in Path(models_dir).glob("*.onnx")}


def voice_present(models_dir: Path, voice_id: str) -> bool:
    return (Path(models_dir) / f"{voice_id}.onnx").exists()


def stt_present(models_dir: Path, model_size: str) -> bool:
    # faster-whisper downloads to <root>/models--Systran--faster-whisper-<size>/snapshots/*/model.bin
    return any(Path(models_dir).glob(f"*faster-whisper-{model_size}/**/model.bin"))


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
            "quality": meta.get("quality", ""),
            "size_bytes": onnx_bytes,
        })
    catalog.sort(key=lambda c: (c["language"], c["id"]))
    return catalog
