import asyncio
import logging

from .queues import put_drop_oldest

logger = logging.getLogger(__name__)


class LanguagePipeline:
    def __init__(self, translator, tts, output, max_buffered_clips: int = 2,
                 transcript=None, lang_code: str = ""):
        self._translator = translator
        self._tts = tts
        self._output = output
        self.output = output  # public handle for the device monitor
        self._max_buffered_clips = max_buffered_clips
        self._transcript = transcript
        self._lang_code = lang_code

    async def generate(self, text: str) -> tuple[str, bytes]:
        """Translate text and synthesize speech. Returns (translation, PCM bytes)."""
        translation = await self._translator.translate(text)
        pcm = await self._tts.synthesize(translation)
        return translation, pcm

    async def warmup(self) -> None:
        """Prime the Claude + OpenAI connections (DNS/TLS) and any cold-start cost
        before live audio begins, so the first real utterance isn't slow. Best
        effort — failures are ignored, and the throwaway turn is not kept as context."""
        try:
            await self.generate("warming up")
        except Exception:
            logger.info("Warm-up call did not complete (ignored)", exc_info=True)
        finally:
            reset = getattr(self._translator, "reset_context", None)
            if callable(reset):
                reset()

    async def run(self, queue) -> None:
        # Two concurrent stages so generation overlaps playback: while one clip
        # plays in real time, the next is translated + synthesized. The audio queue
        # is small and DROPS stale clips (never blocks) — so if playback falls behind
        # (e.g. a wedged/unplugged output device), generation stays live and we drop
        # old audio to catch up rather than stalling the whole pipeline.
        audio_queue: asyncio.Queue = asyncio.Queue(maxsize=self._max_buffered_clips)
        await asyncio.gather(
            self._generate_loop(queue, audio_queue),
            self._playback_loop(audio_queue),
        )

    async def _generate_loop(self, in_queue, audio_queue) -> None:
        while True:
            text = await in_queue.get()
            if text is None:
                put_drop_oldest(audio_queue, None, label="sentinel")  # signal playback to finish
                break
            try:
                translation, pcm = await self.generate(text)
            except Exception:
                # A hung/failed translate or TTS call must not wedge the pipeline.
                # Skip this utterance and continue with the next.
                logger.warning("Generation failed, skipping utterance: %r", text, exc_info=True)
                continue
            if self._transcript and translation:
                self._transcript.translation(self._lang_code, translation)
            put_drop_oldest(audio_queue, pcm, label="audio clip")  # drop stale, stay live

    async def _playback_loop(self, audio_queue) -> None:
        while True:
            pcm = await audio_queue.get()
            if pcm is None:
                break
            await self._output.play(pcm)
