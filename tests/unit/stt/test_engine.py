import numpy as np
import pytest
from unittest.mock import MagicMock, patch
from trbc.stt.engine import STTEngine


@pytest.fixture
def mock_whisper_model():
    model = MagicMock()
    segment = MagicMock()
    segment.text = " Hello world"
    model.transcribe.return_value = ([segment], MagicMock())
    return model


async def test_transcribe_returns_stripped_text(mock_whisper_model):
    with patch("trbc.stt.engine.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == "Hello world"


async def test_transcribe_returns_empty_string_on_no_segments(mock_whisper_model):
    mock_whisper_model.transcribe.return_value = ([], MagicMock())
    with patch("trbc.stt.engine.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == ""


async def test_transcribe_joins_multiple_segments(mock_whisper_model):
    seg1, seg2 = MagicMock(), MagicMock()
    seg1.text = " First"
    seg2.text = " second"
    mock_whisper_model.transcribe.return_value = ([seg1, seg2], MagicMock())
    with patch("trbc.stt.engine.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == "First second"
