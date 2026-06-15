import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)

# faster-whisper invents these caption-style phrases on near-silence/noise. They are
# not real sermon content, so drop them rather than translate + speak them.
_HALLUCINATION_PHRASES = (
    "thanks for watching", "thank you for watching", "please subscribe",
    "like and subscribe", "subscribe to", "see you in the next",
    "see you guys in the next", "i'll see you", "see you next time",
)
# Whole-utterance artifacts Whisper emits (often confidently) on quiet stretches.
# Matched exactly (punctuation stripped) so real sentences containing these words
# are not affected.
_EXACT_HALLUCINATIONS = frozenset({
    "you", "thank you", "thank you very much", "thank you so much",
    "thanks", "thanks a lot", "thank you all", "thank you everyone",
    "bye", "bye bye", "goodbye", "okay", "ok", "mm-hmm", "mmm",
})


def _is_hallucination(text: str) -> bool:
    norm = text.lower().strip()
    if not norm:
        return False
    if norm.rstrip(".!?,;:").strip() in _EXACT_HALLUCINATIONS:
        return True
    if any(p in norm for p in _HALLUCINATION_PHRASES):
        return True
    words = [w for w in norm.replace(".", " ").replace(",", " ").split() if w]
    if len(words) >= 3 and len(set(words)) == 1:  # "Bye. Bye. Bye."
        return True
    if len(words) >= 8 and len(set(words)) <= len(words) * 0.4:  # heavy repetition
        return True
    return False


class STTEngine:
    # Confidence gate: drop segments Whisper itself isn't sure are speech. These are
    # the same thresholds faster-whisper uses internally — applied again as a post
    # filter, they catch hallucinations that slip through on quiet audio.
    _MAX_NO_SPEECH_PROB = 0.6  # higher = "this was probably silence"
    _MIN_AVG_LOGPROB = -1.0    # lower = "I'm not confident about this"

    def __init__(self, model_size: str = "medium", language: str = "en"):
        self._language = language
        self._executor = ThreadPoolExecutor(max_workers=1)
        # Blocks here while loading (and, on first run, downloading ~0.5-1.5GB) the
        # model. Log it so a slow first run doesn't look like a hang.
        logger.info("Loading STT model %r (first run downloads it; please wait)...", model_size)
        start = time.perf_counter()
        self._model = WhisperModel(model_size, device="cpu", compute_type="int8")
        logger.info("STT model %r ready (%.1fs)", model_size, time.perf_counter() - start)

    async def transcribe(self, audio: np.ndarray) -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, self._transcribe_sync, audio)

    def _segment_is_confident(self, seg) -> bool:
        # getattr defaults keep this safe if a Segment lacks the fields.
        no_speech = getattr(seg, "no_speech_prob", 0.0)
        avg_logprob = getattr(seg, "avg_logprob", 0.0)
        return no_speech <= self._MAX_NO_SPEECH_PROB and avg_logprob >= self._MIN_AVG_LOGPROB

    def _transcribe_sync(self, audio: np.ndarray) -> str:
        start = time.perf_counter()
        segments, info = self._model.transcribe(
            audio,
            language=self._language,
            beam_size=1,  # greedy: ~3-5x faster than beam search on CPU, so STT
            # stays well ahead of real time and can drain a backlog instead of
            # falling permanently behind. Beam search was running at ~real-time.
            vad_filter=True,
            condition_on_previous_text=False,  # avoids run-on hallucination loops
        )
        duration_s = len(audio) / 16000
        # Drop low-confidence / probably-silence segments before anything else sees them.
        # (Iterating the generator is where transcription actually runs, so time it here.)
        kept = [seg.text.strip() for seg in segments if self._segment_is_confident(seg)]
        text = " ".join(t for t in kept if t).strip()
        proc_ms = (time.perf_counter() - start) * 1000
        if _is_hallucination(text):
            logger.info("STT dropped likely hallucination (%.2fs audio): %r", duration_s, text)
            return ""
        logger.info(
            "STT recognized (%.2fs audio in %.0fms, p=%.2f): %r",
            duration_s,
            proc_ms,  # if this approaches duration_s*1000, STT is the bottleneck
            getattr(info, "language_probability", 0.0),
            text,
        )
        return text

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)
