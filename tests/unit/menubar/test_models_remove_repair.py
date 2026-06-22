# tests/unit/menubar/test_models_remove_repair.py
from trbc_menubar import models


def test_remove_voice_deletes_onnx_and_json(tmp_path):
    (tmp_path / "es_ES-sharvard-medium.onnx").write_text("x")
    (tmp_path / "es_ES-sharvard-medium.onnx.json").write_text("{}")
    models.remove_voice(tmp_path, "es_ES-sharvard-medium")
    assert not models.voice_present(tmp_path, "es_ES-sharvard-medium")
    assert list(tmp_path.glob("es_ES*")) == []


def test_remove_voice_missing_is_noop(tmp_path):
    models.remove_voice(tmp_path, "nope-medium")  # no raise


def test_repair_voice_removes_then_downloads(tmp_path, monkeypatch):
    calls = {}
    (tmp_path / "v-medium.onnx").write_text("corrupt")

    def fake_download(vid, mdir, progress_cb=None):
        calls["downloaded"] = vid
        (tmp_path / f"{vid}.onnx").write_text("fresh")

    monkeypatch.setattr(models, "download_voice", fake_download)
    models.repair_voice("v-medium", tmp_path)
    assert calls["downloaded"] == "v-medium"
    assert (tmp_path / "v-medium.onnx").read_text() == "fresh"
