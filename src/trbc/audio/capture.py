import asyncio
import logging
import numpy as np
import sounddevice as sd
from trbc.config import AudioConfig

logger = logging.getLogger(__name__)


class AudioCapture:
    _BLOCK_DURATION_MS = 20  # webrtcvad requires 10/20/30ms frames

    def __init__(self, config: AudioConfig, queue: asyncio.Queue):
        self._config = config
        self._queue = queue
        self._stream: sd.InputStream | None = None

    @property
    def queue(self) -> asyncio.Queue:
        return self._queue

    def _find_device(self, device: str | int) -> int:
        if isinstance(device, int):
            return device
        devices = sd.query_devices()
        for i, d in enumerate(devices):
            if device.lower() in d["name"].lower():
                return i
        available = [d["name"] for d in devices]
        raise ValueError(f"Audio device '{device}' not found. Available: {available}")

    def _callback(self, indata: np.ndarray, frames: int, time, status) -> None:
        if status:
            logger.warning(f"Audio input status: {status}")
        try:
            self._queue.put_nowait(indata.flatten())
        except asyncio.QueueFull:
            logger.warning("Audio queue full, dropping frame")

    def start(self) -> None:
        if self._stream is not None:
            return
        device_idx = self._find_device(self._config.input_device)
        block_size = int(self._config.sample_rate * self._BLOCK_DURATION_MS / 1000)
        self._stream = sd.InputStream(
            device=device_idx,
            samplerate=self._config.sample_rate,
            channels=1,
            dtype="float32",
            callback=self._callback,
            blocksize=block_size,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
