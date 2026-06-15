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


async def _drain(chunker, frames):
    """Feed frames (then a sentinel) through the chunker and return all chunks."""
    in_q: asyncio.Queue = asyncio.Queue()
    out_q: asyncio.Queue = asyncio.Queue()
    for f in frames:
        await in_q.put(f)
    await in_q.put(None)
    await chunker.process(in_q, out_q)
    chunks = []
    while not out_q.empty():
        chunks.append(out_q.get_nowait())
    return chunks


def _speech_then_pause_then_speech(frame_size, gap_frames, tail_frames):
    """10 speech frames, a `gap_frames` silent pause mid-sentence, 10 more speech, then tail silence."""
    speech = np.ones(frame_size, dtype=np.float32)
    silence = np.zeros(frame_size, dtype=np.float32)
    return (
        [speech] * 10 + [silence] * gap_frames + [speech] * 10 + [silence] * tail_frames
    )


async def test_short_pause_does_not_split_sentence():
    """A 400ms mid-sentence pause must NOT flush when silence_duration_ms=700.

    Regression guard for choppy translation: previously a brief pause fragmented
    one sentence into multiple chunks ('no one' / 'could bind him').
    """
    sample_rate = 16000
    frame_size = int(sample_rate * 0.02)  # 20ms
    chunker = VADAwareChunker(
        sample_rate=sample_rate, max_duration_ms=100000, silence_duration_ms=700
    )
    chunker._is_speech = lambda frame: bool(np.any(frame))  # deterministic: nonzero == speech

    # 400ms gap = 20 frames (< 35-frame trigger); tail = 35 frames (== trigger) flushes once.
    frames = _speech_then_pause_then_speech(frame_size, gap_frames=20, tail_frames=35)
    chunks = await _drain(chunker, frames)

    assert len(chunks) == 1  # both speech bursts land in ONE chunk


async def test_short_silence_trigger_fragments_sentence():
    """The old 300ms trigger splits the same utterance — documents why we raised it."""
    sample_rate = 16000
    frame_size = int(sample_rate * 0.02)
    chunker = VADAwareChunker(
        sample_rate=sample_rate, max_duration_ms=100000, silence_duration_ms=300
    )
    chunker._is_speech = lambda frame: bool(np.any(frame))

    frames = _speech_then_pause_then_speech(frame_size, gap_frames=20, tail_frames=35)
    chunks = await _drain(chunker, frames)

    assert len(chunks) >= 2  # the 400ms pause prematurely flushes a fragment


async def test_long_silence_does_not_accumulate_a_giant_chunk():
    """A long pure-silence pause must not buffer unbounded and dump one huge chunk
    when speech resumes (that stalls STT and overflows the input queue)."""
    sample_rate = 16000
    frame_size = int(sample_rate * 0.02)  # 20ms
    chunker = VADAwareChunker(
        sample_rate=sample_rate, max_duration_ms=200, silence_duration_ms=100
    )
    chunker._is_speech = lambda frame: bool(np.any(frame))  # nonzero == speech
    max_frames = 200 // 20  # 10

    silence = np.zeros(frame_size, dtype=np.float32)
    speech = np.ones(frame_size, dtype=np.float32)
    # A long silence (100 frames) — far more than max_frames — then a speech burst.
    frames = [silence] * 100 + [speech] * max_frames
    chunks = await _drain(chunker, frames)

    # Every emitted chunk is bounded near max_frames, not the ~100+ frames of silence.
    assert chunks  # something was emitted
    assert max(len(c) for c in chunks) <= (max_frames + 2) * frame_size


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
