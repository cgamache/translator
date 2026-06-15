import asyncio
import logging
import numpy as np
import webrtcvad

logger = logging.getLogger(__name__)


class VADAwareChunker:
    _FRAME_DURATION_MS = 20  # webrtcvad supports 10, 20, or 30ms

    def __init__(
        self,
        sample_rate: int = 16000,
        max_duration_ms: int = 3000,
        aggressiveness: int = 3,
        silence_duration_ms: int = 300,
    ):
        self._sample_rate = sample_rate
        self._frame_size = int(sample_rate * self._FRAME_DURATION_MS / 1000)
        self._max_frames = max_duration_ms // self._FRAME_DURATION_MS
        self._silence_trigger = silence_duration_ms // self._FRAME_DURATION_MS
        self._vad = webrtcvad.Vad(aggressiveness)

    def _to_pcm_bytes(self, audio: np.ndarray) -> bytes:
        return np.clip(audio * 32767, -32768, 32767).astype(np.int16).tobytes()

    def _is_speech(self, frame: np.ndarray) -> bool:
        if len(frame) != self._frame_size:
            return False
        try:
            return self._vad.is_speech(self._to_pcm_bytes(frame), self._sample_rate)
        except Exception:
            logger.debug("VAD error on frame", exc_info=True)
            return False

    async def process(self, in_queue: asyncio.Queue, out_queue: asyncio.Queue) -> None:
        buffer: list[np.ndarray] = []
        speech_count = 0
        silence_count = 0

        while True:
            frame = await in_queue.get()
            if frame is None:
                break

            buffer.append(frame)
            if self._is_speech(frame):
                speech_count += 1
                silence_count = 0
            else:
                silence_count += 1

            # During pure silence neither flush condition fires (both need speech),
            # so without this the buffer would grow unbounded through a pause and then
            # dump one giant chunk on resume — stalling STT and overflowing the input
            # queue. Keep only a sliding window of the most recent frames instead.
            if speech_count == 0 and len(buffer) > self._max_frames:
                buffer.pop(0)

            max_reached = len(buffer) >= self._max_frames and speech_count > 0
            silence_after_speech = silence_count >= self._silence_trigger and speech_count > 0

            if max_reached or silence_after_speech:
                await out_queue.put(np.concatenate(buffer))
                buffer = []
                speech_count = 0
                silence_count = 0

        if buffer:
            await out_queue.put(np.concatenate(buffer))
