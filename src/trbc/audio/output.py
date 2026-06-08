import asyncio
import numpy as np
import sounddevice


class AudioOutput:
    SAMPLE_RATE = 24000

    def __init__(self, channel: int = 0, num_channels: int = 1, device=None):
        self._channel = channel
        self._num_channels = num_channels
        self._device = device

    async def play(self, pcm_bytes: bytes) -> None:
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if self._num_channels > 1:
            out = np.zeros((len(samples), self._num_channels), dtype=np.float32)
            out[:, self._channel] = samples
            samples = out
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            None,
            lambda: sounddevice.play(samples, samplerate=self.SAMPLE_RATE, device=self._device, blocking=True),
        )
