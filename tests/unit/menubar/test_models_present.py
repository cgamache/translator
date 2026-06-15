from trbc_menubar import models


def test_installed_voices_lists_onnx_stems(tmp_path):
    (tmp_path / "es_ES-sharvard-medium.onnx").touch()
    (tmp_path / "es_ES-sharvard-medium.onnx.json").touch()
    (tmp_path / "fr_FR-siwis-medium.onnx").touch()
    assert models.installed_voices(tmp_path) == {
        "es_ES-sharvard-medium", "fr_FR-siwis-medium"}


def test_voice_present(tmp_path):
    (tmp_path / "es_ES-sharvard-medium.onnx").touch()
    assert models.voice_present(tmp_path, "es_ES-sharvard-medium") is True
    assert models.voice_present(tmp_path, "fr_FR-siwis-medium") is False


def test_stt_present_finds_model_bin(tmp_path):
    snap = tmp_path / "models--Systran--faster-whisper-small.en" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "model.bin").touch()
    assert models.stt_present(tmp_path, "small.en") is True
    assert models.stt_present(tmp_path, "medium.en") is False


def test_models_present_requires_stt_and_all_voices(tmp_path):
    snap = tmp_path / "models--Systran--faster-whisper-small.en" / "snapshots" / "a"
    snap.mkdir(parents=True)
    (snap / "model.bin").touch()
    (tmp_path / "es_ES-sharvard-medium.onnx").touch()
    assert models.models_present(tmp_path, "small.en", ["es_ES-sharvard-medium"]) is True
    assert models.models_present(
        tmp_path, "small.en", ["es_ES-sharvard-medium", "fr_FR-siwis-medium"]) is False
