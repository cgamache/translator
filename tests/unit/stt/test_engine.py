import numpy as np
import pytest
from unittest.mock import MagicMock, patch
from trbc.stt.engine import STTEngine, _is_hallucination


def _seg(text, no_speech=0.1, avg_logprob=-0.2):
    s = MagicMock()
    s.text = text
    s.no_speech_prob = no_speech
    s.avg_logprob = avg_logprob
    return s


@pytest.mark.parametrize("text", [
    "Thanks for watching!",
    "I'll see you guys in the next video.",
    "Please subscribe to my channel.",
    "Bye. Bye. Bye.",
    "Thank you. Thanks for watching. Thanks again. Bye. Bye. Bye.",
    "Thank you very much.",   # the one that slipped through before
    "Thank you.",
    "You",
])
def test_is_hallucination_flags_caption_artifacts(text):
    assert _is_hallucination(text) is True


@pytest.mark.parametrize("text", [
    "Jesus had done for him in every city.",
    "And he went away and began to proclaim.",
    "who was cut off from the living.",
    "Thank you for the gift you gave us today.",  # 'thank you' inside real speech
])
def test_is_hallucination_keeps_real_speech(text):
    assert _is_hallucination(text) is False


@pytest.fixture
def mock_whisper_model():
    model = MagicMock()
    model.transcribe.return_value = ([_seg(" Hello world")], MagicMock())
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
    mock_whisper_model.transcribe.return_value = ([_seg(" First"), _seg(" second")], MagicMock())
    with patch("trbc.stt.engine.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == "First second"


async def test_transcribe_drops_phrase_hallucination(mock_whisper_model):
    mock_whisper_model.transcribe.return_value = ([_seg(" Thank you very much.")], MagicMock())
    with patch("trbc.stt.engine.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == ""  # caption hallucination filtered out


async def test_transcribe_drops_low_confidence_segment(mock_whisper_model):
    # Real-looking text, but Whisper flags it as probably-silence / low confidence.
    seg = _seg(" some noise", no_speech=0.95, avg_logprob=-2.0)
    mock_whisper_model.transcribe.return_value = ([seg], MagicMock())
    with patch("trbc.stt.engine.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == ""  # gated out by confidence


async def test_transcribe_keeps_confident_segment(mock_whisper_model):
    mock_whisper_model.transcribe.return_value = ([_seg(" real speech here", 0.05, -0.3)], MagicMock())
    with patch("trbc.stt.engine.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == "real speech here"
