import asyncio
import logging
import threading
import time
import numpy as np
import sounddevice as sd

from trbc.audio import devices

logger = logging.getLogger(__name__)


class OutputMixer:
    """One OutputStream on a multichannel device that plays N languages CONCURRENTLY,
    each on its own channel. Because every language translates the same English, clips
    overlap in time; a callback sums all active clips into their target channels. Strict
    configured-only device behavior mirrors AudioOutput (backoff, is_down, clear_backoff,
    close) so the orchestrator's device monitor works unchanged."""

    _FADE_MS = 5
    _REOPEN_BACKOFF_S = 2.0

    def __init__(self, num_channels: int, device=None, sample_rate: int = 22050,
                 fill_all: bool = False):
        self._num_channels = num_channels
        self._device = device
        self._src_rate = sample_rate
        self._fill_all = fill_all
        self._stream: sd.OutputStream | None = None
        self._stream_rate = sample_rate
        self._stream_channels = num_channels
        self._clips: list[dict] = []
        self._clips_lock = threading.Lock()
        self._last_fail = 0.0
        self._failed = False
        self._callback = self._callback  # pin bound method so identity checks work

    def _callback(self, outdata, frames, time_info, status) -> None:
        outdata.fill(0.0)
        with self._clips_lock:
            for clip in self._clips:
                chunk = clip["samples"][clip["pos"]:clip["pos"] + frames]
                n = len(chunk)
                if n:
                    if clip["channel"] == "all":
                        outdata[:n, :] += chunk[:, None]
                    else:
                        outdata[:n, clip["channel"]] += chunk
                clip["pos"] += n
            remaining = []
            for c in self._clips:
                if c["pos"] < len(c["samples"]):
                    remaining.append(c)
                else:
                    self._signal_done(c)  # wake the language waiting on this clip
            self._clips = remaining

    @staticmethod
    def _signal_done(clip) -> None:
        """Wake the caller awaiting this clip's completion. Runs on the PortAudio
        callback thread, so hop to the clip's event loop. Clips created outside play()
        (e.g. in tests) carry no loop/event and are simply skipped."""
        loop, done = clip.get("loop"), clip.get("done")
        if loop is not None and done is not None:
            loop.call_soon_threadsafe(done.set)

    def _open(self) -> None:
        with devices.audio_lock:
            idx = devices.find_output_device(self._device)  # raises if offline
            info = sd.query_devices(idx, "output")
            rate = int(info.get("default_samplerate") or self._src_rate)
            max_ch = max(int(info.get("max_output_channels") or self._num_channels), 1)
            # When any routing on this device is "all" (mono → every channel), open the
            # device's full channel count so "all" truly reaches every channel.
            channels = max_ch if self._fill_all else min(self._num_channels, max_ch)
            stream = sd.OutputStream(samplerate=rate, channels=channels, device=idx,
                                     dtype="float32", callback=self._callback)
            stream.start()
            self._stream = stream
            self._stream_rate = rate
            self._stream_channels = channels
        logger.info("Output mixer open: device=%r rate=%d channels=%d",
                    self._device, rate, channels)

    def _resample(self, samples: np.ndarray) -> np.ndarray:
        if self._stream_rate == self._src_rate or len(samples) == 0:
            return samples
        n = max(1, round(len(samples) * self._stream_rate / self._src_rate))
        resampled = np.interp(
            np.linspace(0, len(samples) - 1, n), np.arange(len(samples)), samples)
        return resampled.astype(np.float32)

    def _prepare(self, pcm_bytes: bytes) -> np.ndarray:
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        samples = np.ascontiguousarray(self._resample(samples))
        n = min(int(self._stream_rate * self._FADE_MS / 1000), len(samples) // 2)
        if n > 0:
            ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
            samples[:n] *= ramp
            samples[-n:] *= ramp[::-1]
        return samples

    async def play(self, channel: int, pcm_bytes: bytes) -> "asyncio.Event | None":
        if self._stream is None:
            if time.monotonic() - self._last_fail < self._REOPEN_BACKOFF_S:
                return
            try:
                self._open()
                self._failed = False
            except Exception:
                self._last_fail = time.monotonic()
                self._failed = True
                logger.warning("Output device %r unavailable; audio dropped", self._device)
                return
        samples = self._prepare(pcm_bytes)
        ch = channel
        if ch != "all" and ch >= self._stream_channels:
            ch = 0
        # Hand back a completion event so a single language can wait for its own clip
        # to finish (see MixerChannel.play) without serializing other languages.
        done = asyncio.Event()
        with self._clips_lock:
            self._clips.append({"channel": ch, "samples": samples, "pos": 0,
                                "loop": asyncio.get_running_loop(), "done": done})
        return done

    def is_down(self) -> bool:
        return self._failed

    def clear_backoff(self) -> None:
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
            with self._clips_lock:
                for c in self._clips:
                    self._signal_done(c)  # don't leave a language's play() awaiting forever
                self._clips.clear()


class MixerChannel:
    """Per-language view over a shared OutputMixer. Quacks like AudioOutput so
    LanguagePipeline and the device monitor need no changes."""

    def __init__(self, mixer: OutputMixer, channel: int):
        self._mixer = mixer
        self._channel = channel

    @property
    def _device(self):
        return self._mixer._device

    @_device.setter
    def _device(self, value):
        self._mixer._device = value

    async def play(self, pcm_bytes: bytes) -> None:
        # Wait for this clip to finish before returning, so the pipeline's playback
        # loop never starts the next clip on this channel while the current one is
        # still sounding (a language talking over itself). Other languages run as
        # separate tasks on their own channels, so they keep overlapping freely.
        done = await self._mixer.play(self._channel, pcm_bytes)
        if done is not None:
            await done.wait()

    def is_down(self) -> bool:
        return self._mixer.is_down()

    def clear_backoff(self) -> None:
        self._mixer.clear_backoff()

    def close(self) -> None:
        self._mixer.close()
