import asyncio
import logging
import time

from trbc.audio import devices
from .queues import put_drop_oldest

logger = logging.getLogger(__name__)


class Orchestrator:
    _MONITOR_INTERVAL_S = 1.0
    _INPUT_STALL_S = 3.0  # no input frames this long ⇒ input device likely gone
    _RESET_COOLDOWN_S = 5.0  # don't re-enumerate more often than this

    def __init__(self, capture, chunker, stt, pipelines, transcript=None):
        self._capture = capture
        self._chunker = chunker
        self._stt = stt
        self._pipelines = pipelines
        self._transcript = transcript

    async def run(self) -> None:
        chunk_queue: asyncio.Queue = asyncio.Queue(maxsize=10)
        # Small per-pipeline buffer to CAP lag: a few sentences absorb normal jitter
        # (a Claude latency spike), but after a disruption (device unplug, pause, CPU
        # spike) the oldest backlog is dropped so we resync to live rather than play
        # minute-old audio. Bounds total lag to ~(this + audio queue) clips.
        pipeline_queues = [asyncio.Queue(maxsize=3) for _ in self._pipelines]

        self._capture.start()
        monitor = asyncio.create_task(self._device_monitor())
        try:
            await asyncio.gather(
                self._run_chunker(self._capture.queue, chunk_queue),
                self._transcription_loop(chunk_queue, pipeline_queues),
                *[p.run(q) for p, q in zip(self._pipelines, pipeline_queues)],
            )
        finally:
            monitor.cancel()
            try:
                await monitor
            except asyncio.CancelledError:
                pass
            self._capture.stop()

    async def _run_chunker(self, capture_queue, chunk_queue) -> None:
        await self._chunker.process(capture_queue, chunk_queue)
        await chunk_queue.put(None)

    async def _transcription_loop(self, chunk_queue, pipeline_queues) -> None:
        while True:
            chunk = await chunk_queue.get()
            if chunk is None:
                break
            text = await self._stt.transcribe(chunk)
            if text:
                if self._transcript:
                    self._transcript.english(text)
                for q in pipeline_queues:
                    put_drop_oldest(q, text, label="English")
        for q in pipeline_queues:
            put_drop_oldest(q, None, label="sentinel")

    # --- device resilience ---------------------------------------------------------

    def _outputs(self):
        return [p.output for p in self._pipelines if getattr(p, "output", None) is not None]

    async def _device_monitor(self) -> None:
        """Watch for the configured input/output devices going offline and, when they
        do, re-enumerate PortAudio and reconnect to them BY NAME (never substitute) once
        they return — fixing stale device indices that otherwise misroute audio."""
        last_reset = 0.0
        while True:
            await asyncio.sleep(self._MONITOR_INTERVAL_S)
            input_stalled = (
                self._capture.is_running()
                and self._capture.seconds_since_audio() > self._INPUT_STALL_S
            )
            output_down = any(o.is_down() for o in self._outputs())
            if (input_stalled or output_down) and time.monotonic() - last_reset > self._RESET_COOLDOWN_S:
                last_reset = time.monotonic()
                logger.warning(
                    "Audio device issue (input_stalled=%s, output_down=%s) — re-enumerating "
                    "and reconnecting to configured devices", input_stalled, output_down,
                )
                self._reset_audio()

    def _reset_audio(self) -> None:
        # Coordinated, STRICT reconnect: close everything, refresh the device list so
        # returned devices get current indices, then reopen the configured devices by
        # name. If one is still offline we stay down and the next tick retries — we
        # never fall back to a different device. Held under the audio lock so it can't
        # collide with an in-flight stream write.
        with devices.audio_lock:
            self._capture.stop()
            for o in self._outputs():
                o.close()
            devices.refresh_devices()
            for o in self._outputs():
                o.clear_backoff()  # let the next clip reopen immediately
            try:
                self._capture.start()
            except Exception:
                logger.warning("Input device still offline; will retry next tick")
