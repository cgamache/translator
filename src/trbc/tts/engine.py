import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from piper import PiperVoice, SynthesisConfig

logger = logging.getLogger(__name__)


class TTSEngine:
    """Local neural TTS via Piper (ONNX, on-CPU). No network round-trip, so there is
    no hang/stall class — synthesis is ~50-200ms, far faster than real time."""

    _SPEED = 1.1  # default cadence when none is given. >1 = faster (pitch unchanged).
    # Spanish is wordier than English; a slightly quicker cadence keeps playback near
    # the source duration. Other languages may want a different speed (set per-language).

    def __init__(self, voice: str = "es_MX-ald-medium", models_dir: str = "models",
                 speed: float = _SPEED):
        model_path = Path(models_dir) / f"{voice}.onnx"
        self._voice = PiperVoice.load(model_path)
        self.SAMPLE_RATE = self._voice.config.sample_rate  # 22050 for medium voices
        # length_scale is inverse speed (smaller = faster); pitch is left untouched.
        self._syn_config = SynthesisConfig(length_scale=1.0 / speed)
        self._executor = ThreadPoolExecutor(max_workers=1)
        # Warm the ONNX graph so the first real synth isn't the slow (~440ms) one.
        try:
            list(self._voice.synthesize("hola", syn_config=self._syn_config))
        except Exception:
            logger.info("TTS warm-up synth failed (ignored)", exc_info=True)

    async def synthesize(self, text: str) -> bytes:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, self._synthesize_sync, text)

    def _synthesize_sync(self, text: str) -> bytes:
        start = time.perf_counter()
        chunks = self._voice.synthesize(text, syn_config=self._syn_config)
        audio = b"".join(chunk.audio_int16_bytes for chunk in chunks)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "Piper TTS (%.0fms, %d bytes ~%.2fs audio): %r",
            elapsed_ms,
            len(audio),
            len(audio) / 2 / self.SAMPLE_RATE,  # int16 mono
            text,
        )
        return audio

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)
