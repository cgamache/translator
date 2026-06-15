import asyncio
import logging
import time
import numpy as np
import sounddevice as sd

from trbc.audio import devices

logger = logging.getLogger(__name__)


class AudioOutput:
    """Plays PCM through a persistent OutputStream bound STRICTLY to the configured
    device (never substitutes a different one). Opens at the device's native rate and
    resamples to it (so devices like AirPods that reject 22050 Hz work). When the
    configured device is offline it drops audio and waits; the device monitor refreshes
    the device list and it reconnects by name once it's back."""

    _FADE_MS = 5  # short ramp at each clip's edges to avoid click/pop transients
    _REOPEN_BACKOFF_S = 2.0  # don't retry/log on every clip while the device is missing

    def __init__(self, channel: int = 0, num_channels: int = 1, device=None, sample_rate: int = 22050):
        self._channel = channel
        self._configured_channels = num_channels
        self._device = device  # configured device — NEVER substituted
        self._src_rate = sample_rate
        self._stream: sd.OutputStream | None = None
        self._stream_rate = sample_rate
        self._stream_channels = num_channels
        self._route = num_channels > 1  # True = multichannel routing; False = mono→all
        self._last_fail = 0.0
        self._failed = False

    # --- opening -------------------------------------------------------------------

    def _open(self) -> None:
        with devices.audio_lock:
            idx = devices.find_output_device(self._device)  # raises if offline
            info = sd.query_devices(idx, "output")
            rate = int(info.get("default_samplerate") or self._src_rate)
            max_ch = max(int(info.get("max_output_channels") or self._configured_channels), 1)
            if self._configured_channels > 1 and self._configured_channels <= max_ch:
                channels, route = self._configured_channels, True
            else:
                channels, route = (min(2, max_ch) or 1), False
            stream = sd.OutputStream(samplerate=rate, channels=channels, device=idx, dtype="float32")
            stream.start()
            self._stream = stream
            self._stream_rate = rate
            self._stream_channels = channels
            self._route = route
        logger.info("Audio output open: device=%r rate=%d channels=%d", self._device, rate, channels)

    # --- frame preparation ---------------------------------------------------------

    def _resample(self, samples: np.ndarray) -> np.ndarray:
        if self._stream_rate == self._src_rate or len(samples) == 0:
            return samples
        n = max(1, round(len(samples) * self._stream_rate / self._src_rate))
        resampled = np.interp(
            np.linspace(0, len(samples) - 1, n), np.arange(len(samples)), samples
        )
        return resampled.astype(np.float32)

    def _apply_fades(self, samples: np.ndarray) -> None:
        n = min(int(self._stream_rate * self._FADE_MS / 1000), len(samples) // 2)
        if n > 0:
            ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
            samples[:n] *= ramp
            samples[-n:] *= ramp[::-1]

    def _to_frames(self, pcm_bytes: bytes) -> np.ndarray:
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        samples = np.ascontiguousarray(self._resample(samples))
        self._apply_fades(samples)
        if self._stream_channels == 1:
            return samples.reshape(-1, 1)
        out = np.zeros((len(samples), self._stream_channels), dtype=np.float32)
        if self._route:
            ch = self._channel if self._channel < self._stream_channels else 0
            out[:, ch] = samples
        else:
            out[:] = samples[:, None]  # duplicate mono across all channels
        return out

    def _write(self, frames: np.ndarray) -> None:
        with devices.audio_lock:
            if self._stream is not None:  # a concurrent reset may have closed it
                self._stream.write(frames)

    # --- playback ------------------------------------------------------------------

    async def play(self, pcm_bytes: bytes) -> None:
        if self._stream is None:
            if time.monotonic() - self._last_fail < self._REOPEN_BACKOFF_S:
                return  # backing off — drop this clip, stay live
            try:
                self._open()
                self._failed = False
            except Exception:
                self._last_fail = time.monotonic()
                self._failed = True
                logger.warning("Output device %r unavailable; audio dropped, waiting for it", self._device)
                return
        frames = self._to_frames(pcm_bytes)
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(None, self._write, frames)
        except Exception:
            logger.warning("Output write failed (device changed?); will reconnect to %r", self._device)
            self.close()
            self._last_fail = time.monotonic()
            self._failed = True

    def is_down(self) -> bool:
        """True when the configured device is unavailable (a play attempt failed)."""
        return self._failed

    def clear_backoff(self) -> None:
        """Let the next clip reopen immediately (called right after a device refresh)."""
        self._last_fail = 0.0

    def close(self) -> None:
        with devices.audio_lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:
                    pass
                self._stream = None
