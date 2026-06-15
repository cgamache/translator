from pathlib import Path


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
