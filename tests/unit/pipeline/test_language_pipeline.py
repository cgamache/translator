import asyncio
import pytest
from unittest.mock import AsyncMock, call

from trbc.pipeline.language_pipeline import LanguagePipeline


async def test_process_calls_translate_synthesize_play_in_order():
    """process() must translate text, synthesize the translation, then play the PCM."""
    mock_translator = AsyncMock()
    mock_tts = AsyncMock()
    mock_output = AsyncMock()

    mock_translator.translate.return_value = "Hola mundo"
    mock_tts.synthesize.return_value = b"\x00\x01" * 50

    pipeline = LanguagePipeline(mock_translator, mock_tts, mock_output)
    await pipeline.process("Hello world")

    mock_translator.translate.assert_called_once_with("Hello world")
    mock_tts.synthesize.assert_called_once_with("Hola mundo")
    mock_output.play.assert_called_once_with(b"\x00\x01" * 50)


async def test_run_processes_queue_items_until_none_sentinel():
    """run() should call process() for each item and stop when it dequeues None."""
    mock_translator = AsyncMock()
    mock_tts = AsyncMock()
    mock_output = AsyncMock()
    mock_translator.translate.side_effect = lambda t: f"[{t}]"
    mock_tts.synthesize.return_value = b"\x00"

    queue: asyncio.Queue = asyncio.Queue()
    await queue.put("first")
    await queue.put("second")
    await queue.put(None)

    pipeline = LanguagePipeline(mock_translator, mock_tts, mock_output)
    await pipeline.run(queue)

    assert mock_translator.translate.call_count == 2
    mock_translator.translate.assert_any_call("first")
    mock_translator.translate.assert_any_call("second")
    assert queue.empty()
