import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from trbc.tts.engine import TTSEngine


async def test_synthesize_returns_bytes():
    fake_pcm = b"\x00\x01" * 100
    with patch("openai.AsyncOpenAI") as mock_cls:
        mock_response = AsyncMock()
        mock_response.aread.return_value = fake_pcm
        mock_cls.return_value.audio.speech.create = AsyncMock(return_value=mock_response)
        engine = TTSEngine(voice="nova")
        result = await engine.synthesize("Hola mundo")
    assert result == fake_pcm


async def test_synthesize_sends_correct_model_voice_format():
    with patch("openai.AsyncOpenAI") as mock_cls:
        mock_response = AsyncMock()
        mock_response.aread.return_value = b"\x00" * 10
        mock_create = AsyncMock(return_value=mock_response)
        mock_cls.return_value.audio.speech.create = mock_create
        engine = TTSEngine(voice="alloy")
        await engine.synthesize("Test")

    kwargs = mock_create.call_args.kwargs
    assert kwargs["model"] == "tts-1"
    assert kwargs["voice"] == "alloy"
    assert kwargs["response_format"] == "pcm"
