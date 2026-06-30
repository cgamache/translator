import asyncio
import logging
import time
import numpy as np
import sounddevice as sd

from trbc.audio import devices
from trbc.config import AudioConfig

logger = logging.getLogger(__name__)


class AudioCapture:
    _BLOCK_DURATION_MS = 20  # webrtcvad requires 10/20/30ms frames

    def __init__(self, config: AudioConfig, queue: asyncio.Queue):
        self._config = config
        self._queue = queue
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: sd.InputStream | None = None
        self._dropped = 0
        self._last_frame = 0.0  # monotonic time of the most recent input frame
        self._channel = int(config.input_channel)  # 0-based; clamped in start()

    @property
    def queue(self) -> asyncio.Queue:
        return self._queue

    def _find_device(self, device: str | int) -> int:
        if isinstance(device, int):
            return device
        # Resolve by name against the CURRENT device list every time, so a device that
        # left and returned (new index) still binds to the right one.
        devices_list = sd.query_devices()
        for i, d in enumerate(devices_list):
            if d["max_input_channels"] > 0 and device.lower() in d["name"].lower():
                return i
        available = [d["name"] for d in devices_list if d["max_input_channels"] > 0]
        raise ValueError(f"Input device '{device}' not found. Available: {available}")

    def _put_frame(self, frame: np.ndarray) -> None:
        # If the consumer briefly falls behind, drop the OLDEST buffered frame and keep
        # this new one — so we always hold the most recent audio and stay live, rather
        # than getting stuck replaying a stale backlog. Runs on the loop thread.
        if self._queue.full():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            self._dropped += 1
            if self._dropped % 100 == 1:  # throttle: ~once every 2s of overflow
                logger.warning("Input overflow — dropping oldest frames to stay live (%d total)", self._dropped)
        try:
            self._queue.put_nowait(frame)
        except asyncio.QueueFull:
            pass

    def _callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        if status:
            logger.warning(f"Audio input status: {status}")
        self._last_frame = time.monotonic()  # liveness signal for the watchdog
        if self._loop is not None:
            # call_soon_threadsafe is required: this callback runs in PortAudio's thread,
            # not the asyncio loop thread, and wakes the selector so the chunker's
            # await get() sees the frame promptly.
            self._loop.call_soon_threadsafe(self._put_frame, indata[:, self._channel].copy())

    def start(self) -> None:
        """Open the configured input device (resolving by name). Idempotent. Safe to
        call again after stop() to reconnect. Raises if the device isn't present."""
        if self._stream is not None:
            return
        self._loop = asyncio.get_running_loop()
        with devices.audio_lock:
            device_idx = self._find_device(self._config.input_device)
            max_in = int(sd.query_devices(device_idx).get("max_input_channels", 1) or 1)
            channel = int(self._config.input_channel)
            if channel < 0 or channel >= max_in:
                logger.warning(
                    "Input channel %d out of range for %r (%d input channel(s)); using channel 0",
                    channel, self._config.input_device, max_in)
                channel = 0
            self._channel = channel
            block_size = int(self._config.sample_rate * self._BLOCK_DURATION_MS / 1000)
            stream = sd.InputStream(
                device=device_idx,
                samplerate=self._config.sample_rate,
                channels=channel + 1,  # CoreAudio gives channels 0..channel; we slice the last
                dtype="float32",
                callback=self._callback,
                blocksize=block_size,
            )
            stream.start()
            self._stream = stream
            self._last_frame = time.monotonic()  # grace period before the watchdog trips
        logger.info("Input device %r open (index %s)", self._config.input_device, device_idx)

    def stop(self) -> None:
        with devices.audio_lock:
            if self._stream:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:
                    pass
                self._stream = None

    def is_running(self) -> bool:
        return self._stream is not None

    def seconds_since_audio(self) -> float:
        return time.monotonic() - self._last_frame
