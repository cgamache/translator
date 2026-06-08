import asyncio
import numpy as np
import pytest
from unittest.mock import AsyncMock, MagicMock

from trbc.pipeline.orchestrator import Orchestrator


class _RecordingPipeline:
    """Test double that records items received from its queue."""

    def __init__(self):
        self.received: list[str] = []

    async def run(self, queue: asyncio.Queue) -> None:
        while True:
            item = await queue.get()
            if item is None:
                break
            self.received.append(item)


async def test_orchestrator_transcribes_chunk_and_delivers_to_all_pipelines():
    """Orchestrator should STT-transcribe each chunk and fan out to every pipeline."""
    chunk_data = np.zeros(100, dtype=np.float32)

    async def fake_chunker_process(in_q, out_q):
        await out_q.put(chunk_data)

    capture = MagicMock()
    chunker = MagicMock()
    chunker.process = AsyncMock(side_effect=fake_chunker_process)
    stt = AsyncMock()
    stt.transcribe.return_value = "Hello world"

    p1 = _RecordingPipeline()
    p2 = _RecordingPipeline()

    orchestrator = Orchestrator(capture, chunker, stt, [p1, p2])
    await orchestrator.run()

    stt.transcribe.assert_called_once()
    np.testing.assert_array_equal(stt.transcribe.call_args[0][0], chunk_data)
    assert p1.received == ["Hello world"]
    assert p2.received == ["Hello world"]


async def test_orchestrator_skips_empty_transcription():
    """Empty STT result (silence/noise) must not be enqueued to pipelines."""
    async def fake_chunker_process(in_q, out_q):
        await out_q.put(np.zeros(100, dtype=np.float32))

    capture = MagicMock()
    chunker = MagicMock()
    chunker.process = AsyncMock(side_effect=fake_chunker_process)
    stt = AsyncMock()
    stt.transcribe.return_value = ""

    pipeline = _RecordingPipeline()
    await Orchestrator(capture, chunker, stt, [pipeline]).run()

    assert pipeline.received == []


async def test_run_starts_capture_before_work_and_stops_it_in_finally():
    """run() must bookend processing with capture.start() and capture.stop()."""
    async def fake_chunker_process(in_q, out_q):
        pass

    capture = MagicMock()
    chunker = MagicMock()
    chunker.process = AsyncMock(side_effect=fake_chunker_process)
    stt = AsyncMock()

    await Orchestrator(capture, chunker, stt, []).run()

    capture.start.assert_called_once()
    capture.stop.assert_called_once()
