"""Integration tests: verify data flows correctly across component boundaries.

All external I/O (audio hardware, STT model, Anthropic API, OpenAI API) is mocked.
Real component logic is exercised: VADAwareChunker uses webrtcvad for frame
classification and always flushes its buffer at end-of-input.
"""
import asyncio
import numpy as np
import pytest
from unittest.mock import AsyncMock, MagicMock

from trbc.audio.capture import AudioCapture
from trbc.audio.chunker import VADAwareChunker
from trbc.audio.output import AudioOutput
from trbc.config import AudioConfig
from trbc.pipeline.language_pipeline import LanguagePipeline
from trbc.pipeline.orchestrator import Orchestrator


_SAMPLE_RATE = 16000
_FRAME_DURATION_MS = 20
_FRAME_SIZE = int(_SAMPLE_RATE * _FRAME_DURATION_MS / 1000)  # 320 samples


def _audio_frames(n: int) -> list[np.ndarray]:
    """n frames of 20ms white noise in speech amplitude range (triggers VAD)."""
    rng = np.random.default_rng(99)
    return [rng.uniform(-0.1, 0.1, _FRAME_SIZE).astype(np.float32) for _ in range(n)]


async def test_chunker_emits_float32_chunks_compatible_with_stt_input():
    """Real VADAwareChunker must emit float32 numpy arrays regardless of speech content."""
    in_q: asyncio.Queue = asyncio.Queue()
    out_q: asyncio.Queue = asyncio.Queue()

    for frame in _audio_frames(50):
        await in_q.put(frame)
    await in_q.put(None)

    chunker = VADAwareChunker(sample_rate=_SAMPLE_RATE)
    await chunker.process(in_q, out_q)

    assert not out_q.empty()
    chunk = out_q.get_nowait()
    assert isinstance(chunk, np.ndarray)
    assert chunk.dtype == np.float32
    assert len(chunk) > 0


async def test_full_pipeline_delivers_pcm_to_audio_output():
    """End-to-end: synthetic audio → chunker → mocked STT → mocked TTS → mocked output.

    Verifies that the queue interfaces between all components wire up correctly
    and that AudioOutput.play() receives bytes produced by the TTS mock.
    """
    fake_pcm = b"\x00\x01" * 512

    capture_queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    for frame in _audio_frames(50):
        await capture_queue.put(frame)
    await capture_queue.put(None)

    audio_cfg = AudioConfig(
        input_device="fake", output_device="fake", sample_rate=_SAMPLE_RATE
    )
    capture = AudioCapture(audio_cfg, capture_queue)

    chunker = VADAwareChunker(sample_rate=_SAMPLE_RATE)

    stt = AsyncMock()
    stt.transcribe.return_value = "Hello congregation"

    translator = AsyncMock()
    translator.translate.return_value = "Hola congregación"

    tts = AsyncMock()
    tts.synthesize.return_value = fake_pcm

    output = AsyncMock(spec=AudioOutput)

    pipeline = LanguagePipeline(translator, tts, output)
    orchestrator = Orchestrator(capture, chunker, stt, [pipeline])

    with MagicMock() as _mock_start:
        capture.start = MagicMock()
        capture.stop = MagicMock()
        await orchestrator.run()

    stt.transcribe.assert_called()
    translator.translate.assert_called_with("Hello congregation")
    tts.synthesize.assert_called_with("Hola congregación")
    output.play.assert_called_with(fake_pcm)
