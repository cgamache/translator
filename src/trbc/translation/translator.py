import logging
import re
import time
from collections import deque

import anthropic

logger = logging.getLogger(__name__)

# Catches the model breaking character and addressing the operator instead of
# translating — in English OR the target language. These phrases don't occur in a
# real translation of spoken content, so matching one means discard the output.
_META_PATTERNS = re.compile(
    # English
    r"\b(i'?m ready|i will translate|i'?ll translate|ready to translate|"
    r"please provide|the (final|next) (user )?line|provide the (text|line)|"
    r"as an? (ai|assistant|language model)|i cannot translate|"
    r"here (is|are) the translation)\b"
    # Spanish (high-confidence — won't appear in normal translated speech)
    r"|no puedo traducir|list[oa] para traducir|aqu[ií] (est[áa]|tienes) la traducci[oó]n"
    r"|proporciona (el|la|un|una|tu)|no se proporcion|como (un |una )?(modelo|asistente|ia)\b",
    re.IGNORECASE,
)
# A leading label the model sometimes prepends (e.g. "Traducción: ..."). Strip it
# rather than discard — the real translation follows.
_LABEL_PREFIX = re.compile(r"^\s*(traducci[oó]n|translation)\s*:\s*", re.IGNORECASE)
_WRAP_CHARS = "\"'“”«»*` "


def _sanitize(text: str) -> str:
    t = _LABEL_PREFIX.sub("", text.strip()).strip()
    return t.strip(_WRAP_CHARS).strip()


def _looks_like_meta(text: str) -> bool:
    return bool(_META_PATTERNS.search(text))


class Translator:
    _MAX_TOKENS = 1024
    _TIMEOUT_S = 10.0  # per-attempt cap so a stalled request can't hang the pipeline
    _MAX_RETRIES = 2  # transient 500s / timeouts are retried within the timeout budget
    _CONTEXT_TURNS = 3  # prior (English → translation) pairs carried for continuity
    _RESET_AFTER_S = 10.0  # clear context after a long gap (topic shift / new segment)

    def __init__(self, target_language: str, model: str = "claude-haiku-4-5-20251001"):
        # Default keep-alive: Claude has been reliable (no stalls), and reusing a
        # warm connection keeps per-call latency low.
        self._client = anthropic.AsyncAnthropic(
            timeout=self._TIMEOUT_S, max_retries=self._MAX_RETRIES
        )
        self._model = model
        # Kept deliberately minimal: the multi-turn history below is what carries
        # context. Earlier prompt wording about "context" and "the final line"
        # made the model break character and address the user when context was empty.
        self._system_prompt = (
            f"Translate each English message into {target_language}. "
            f"Reply with ONLY the translation — no preamble, quotes, questions, or "
            f"commentary. Translate sentence fragments as fragments. If a message "
            f"cannot be translated, reply with it unchanged."
        )
        # Each entry is an (english, translation) pair; flattened into the request.
        self._history: deque[tuple[str, str]] = deque(maxlen=self._CONTEXT_TURNS)
        self._last_ts: float | None = None

    def reset_context(self) -> None:
        """Drop the rolling context (e.g. after a warm-up call or a long silence)."""
        self._history.clear()
        self._last_ts = None

    def _build_messages(self, text: str) -> list[dict]:
        messages: list[dict] = []
        for english, translation in self._history:
            messages.append({"role": "user", "content": english})
            messages.append({"role": "assistant", "content": translation})
        messages.append({"role": "user", "content": text})
        return messages

    async def translate(self, text: str) -> str:
        # Drop stale context after a long silence — the speaker has likely moved on,
        # and old context would only mislead the next translation.
        now = time.monotonic()
        if self._last_ts is not None and now - self._last_ts > self._RESET_AFTER_S:
            self._history.clear()
        self._last_ts = now

        logger.info("Claude translate IN (ctx=%d): %r", len(self._history), text)
        start = time.perf_counter()
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=self._MAX_TOKENS,
            system=self._system_prompt,
            messages=self._build_messages(text),
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        raw = response.content[0].text if response.content else ""
        translation = _sanitize(raw)  # strip wrapping quotes / "Traducción:" labels
        if translation and _looks_like_meta(translation):
            # The model addressed us instead of translating — never speak this.
            logger.warning("Discarding meta-response, not a translation: %r", raw)
            translation = ""
        logger.info(
            "Claude translate OUT (%.0fms, stop=%s, in=%d out=%d tok): %r",
            elapsed_ms,
            response.stop_reason,
            response.usage.input_tokens,
            response.usage.output_tokens,
            translation,
        )
        # Only successful, non-empty turns become context. Failed translations raise
        # before reaching here, so they never pollute the rolling window.
        if translation:
            self._history.append((text, translation))
        return translation
