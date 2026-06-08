import asyncio
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from faster_whisper import WhisperModel


class STTEngine:
    def __init__(self, model_size: str = "medium", language: str = "en"):
        self._language = language
        self._executor = ThreadPoolExecutor(max_workers=1)
        # Blocks here on first run to download and load the model
        self._model = WhisperModel(model_size, device="cpu", compute_type="int8")

    async def transcribe(self, audio: np.ndarray) -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, self._transcribe_sync, audio)

    def _transcribe_sync(self, audio: np.ndarray) -> str:
        segments, _ = self._model.transcribe(
            audio,
            language=self._language,
            beam_size=5,
            vad_filter=True,
        )
        return " ".join(seg.text.strip() for seg in segments)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)
