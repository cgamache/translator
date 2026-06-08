import asyncio
import numpy as np
import pytest
from trbc.audio.chunker import VADAwareChunker


async def test_emits_chunk_after_max_duration():
    """Chunker emits when max_duration_ms is exceeded regardless of VAD result."""
    sample_rate = 16000
    chunker = VADAwareChunker(sample_rate=sample_rate, max_duration_ms=500)

    in_q: asyncio.Queue = asyncio.Queue()
    out_q: asyncio.Queue = asyncio.Queue()

    frame_size = int(sample_rate * 0.02)  # 20ms
    frames_needed = (500 // 20) + 2      # enough to exceed 500ms
    rng = np.random.default_rng(0)
    for _ in range(frames_needed):
        await in_q.put(rng.uniform(0.05, 0.2, frame_size).astype(np.float32))
    await in_q.put(None)  # sentinel

    await chunker.process(in_q, out_q)

    assert not out_q.empty()
    chunk = out_q.get_nowait()
    assert isinstance(chunk, np.ndarray)
    assert chunk.dtype == np.float32


async def test_does_not_emit_empty_chunk():
    """Chunker emits nothing when given only a sentinel."""
    chunker = VADAwareChunker(sample_rate=16000, max_duration_ms=3000)
    in_q: asyncio.Queue = asyncio.Queue()
    out_q: asyncio.Queue = asyncio.Queue()
    await in_q.put(None)
    await chunker.process(in_q, out_q)
    assert out_q.empty()


def test_to_pcm_bytes_produces_correct_length():
    chunker = VADAwareChunker()
    audio = np.zeros(320, dtype=np.float32)
    result = chunker._to_pcm_bytes(audio)
    assert len(result) == 640  # 320 samples × 2 bytes each


def test_to_pcm_bytes_clips_to_int16_range():
    chunker = VADAwareChunker()
    audio = np.array([2.0, -2.0], dtype=np.float32)  # out of [-1, 1]
    result = chunker._to_pcm_bytes(audio)
    samples = np.frombuffer(result, dtype=np.int16)
    assert samples[0] == 32767
    assert samples[1] == -32768
