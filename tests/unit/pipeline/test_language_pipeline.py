import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock

from trbc.pipeline.language_pipeline import LanguagePipeline


async def test_generate_translates_then_synthesizes():
    """generate() must translate text, synthesize it, and return (translation, PCM)."""
    mock_translator = AsyncMock()
    mock_tts = AsyncMock()
    mock_output = AsyncMock()

    mock_translator.translate.return_value = "Hola mundo"
    mock_tts.synthesize.return_value = b"\x00\x01" * 50

    pipeline = LanguagePipeline(mock_translator, mock_tts, mock_output)
    translation, pcm = await pipeline.generate("Hello world")

    mock_translator.translate.assert_called_once_with("Hello world")
    mock_tts.synthesize.assert_called_once_with("Hola mundo")
    assert translation == "Hola mundo"
    assert pcm == b"\x00\x01" * 50


async def test_translation_written_to_transcript_when_enabled():
    mock_translator = AsyncMock()
    mock_tts = AsyncMock()
    mock_output = AsyncMock()
    mock_translator.translate.side_effect = lambda t: f"[{t}]"
    mock_tts.synthesize.side_effect = lambda tr: tr.encode()
    transcript = MagicMock()

    queue: asyncio.Queue = asyncio.Queue()
    await queue.put("hi")
    await queue.put(None)

    pipeline = LanguagePipeline(
        mock_translator, mock_tts, mock_output, transcript=transcript, lang_code="es"
    )
    await pipeline.run(queue)

    transcript.translation.assert_called_once_with("es", "[hi]")


async def test_run_generates_and_plays_each_item_until_sentinel():
    """run() translates+synthesizes each queued item and plays it, stopping on None."""
    mock_translator = AsyncMock()
    mock_tts = AsyncMock()
    mock_output = AsyncMock()
    mock_translator.translate.side_effect = lambda t: f"[{t}]"
    mock_tts.synthesize.side_effect = lambda tr: tr.encode()

    queue: asyncio.Queue = asyncio.Queue()
    await queue.put("first")
    await queue.put("second")
    await queue.put(None)

    pipeline = LanguagePipeline(mock_translator, mock_tts, mock_output, max_buffered_clips=4)
    await pipeline.run(queue)

    assert mock_translator.translate.call_count == 2
    mock_translator.translate.assert_any_call("first")
    mock_translator.translate.assert_any_call("second")
    played = [c.args[0] for c in mock_output.play.call_args_list]
    assert played == [b"[first]", b"[second]"]
    assert queue.empty()


async def test_run_skips_utterance_when_generation_fails():
    """A failed/timed-out generate() (e.g. a hung TTS request) must not wedge the
    pipeline — it should be logged and skipped so later utterances still play."""
    mock_translator = AsyncMock()
    mock_tts = AsyncMock()
    mock_output = AsyncMock()

    def translate(text):
        if text == "boom":
            raise TimeoutError("hung TTS request")
        return f"[{text}]"

    mock_translator.translate.side_effect = translate
    mock_tts.synthesize.side_effect = lambda tr: tr.encode()

    queue: asyncio.Queue = asyncio.Queue()
    await queue.put("boom")   # this one's generation blows up
    await queue.put("after")  # ...the pipeline must still handle this
    await queue.put(None)

    pipeline = LanguagePipeline(mock_translator, mock_tts, mock_output, max_buffered_clips=4)
    await pipeline.run(queue)  # must not raise

    played = [c.args[0] for c in mock_output.play.call_args_list]
    assert played == [b"[after]"]  # failed utterance skipped, next one survives


async def test_audio_stage_uses_drop_oldest_queue(monkeypatch):
    """The audio stage must enqueue clips via put_drop_oldest (bounded lag / never
    block) rather than a blocking put — so playback can't make generation wedge."""
    import trbc.pipeline.language_pipeline as mod

    calls = []
    real = mod.put_drop_oldest

    def spy(q, item, **kw):
        calls.append(item)
        real(q, item, **kw)  # still enqueue, so the sentinel reaches playback

    monkeypatch.setattr(mod, "put_drop_oldest", spy)

    mock_translator = AsyncMock()
    mock_tts = AsyncMock()
    mock_output = AsyncMock()
    mock_translator.translate.side_effect = lambda t: f"[{t}]"
    mock_tts.synthesize.side_effect = lambda tr: tr.encode()

    queue: asyncio.Queue = asyncio.Queue()
    await queue.put("one")
    await queue.put(None)

    await LanguagePipeline(mock_translator, mock_tts, mock_output).run(queue)

    # Clip went through put_drop_oldest (not a blocking put), then the sentinel.
    assert b"[one]" in calls
    assert None in calls
