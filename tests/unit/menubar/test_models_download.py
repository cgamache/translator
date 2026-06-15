import io
from unittest.mock import patch
from trbc_menubar import models


class FakeResponse(io.BytesIO):
    def __init__(self, data, length):
        super().__init__(data)
        self.headers = {"Content-Length": str(length)}
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def test_download_voice_writes_files_and_reports_progress(tmp_path):
    payload = b"x" * 1000
    seen = []
    # one response per urlopen call: .onnx then .onnx.json
    responses = [FakeResponse(payload, 1000), FakeResponse(b"{}", 2)]
    with patch("trbc_menubar.models.urlopen", side_effect=responses):
        models.download_voice("es_ES-sharvard-medium", tmp_path,
                              progress_cb=lambda done, total: seen.append((done, total)))
    assert (tmp_path / "es_ES-sharvard-medium.onnx").read_bytes() == payload
    assert (tmp_path / "es_ES-sharvard-medium.onnx.json").exists()
    assert seen[-1][0] == seen[-1][1]  # finished: done == total
    assert seen[0][1] == 1000          # total taken from Content-Length


def test_download_voice_rejects_bad_id(tmp_path):
    import pytest
    with pytest.raises(ValueError, match="pattern"):
        models.download_voice("not-a-voice", tmp_path)


def test_download_stt_invokes_whisper_with_download_root(tmp_path):
    with patch("trbc_menubar.models.WhisperModel") as wm:
        models.download_stt("small.en", tmp_path, progress_cb=lambda d, t: None)
    assert wm.call_args.kwargs["download_root"] == str(tmp_path)
    assert wm.call_args.args[0] == "small.en"
