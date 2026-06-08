# Project Catchup — 2026-06-08

## Project Overview
TRBC Translator is a real-time English→Spanish (extensible to N languages) voice translation
pipeline for church Sunday services. Live mic audio is captured, chunked with VAD,
transcribed with faster-whisper, translated via Claude Haiku 4.5, synthesized with OpenAI
TTS, and played through a sounddevice output — all wired together with asyncio. Target
latency: 3–5 seconds. Target cost: <$10/month. Development environment: Intel MacBook with
standard audio I/O; production will use a multi-channel audio device.

## Work Completed

This session executed Tasks 3–7 of the 12-task Phase 1 plan using subagent-driven TDD.
Each task followed the pattern: implement → spec review → code quality review → fix issues.

- **Task 3: AudioCapture** — `src/trbc/audio/capture.py`. Wraps sounddevice InputStream
  with 20ms blocks, device lookup by name (case-insensitive substring) or index, puts
  float32 frames onto an asyncio.Queue. Fixes applied post-review: QueueFull handled
  gracefully, PortAudio status checked and logged, start() made idempotent.

- **Task 4: VADAwareChunker** — `src/trbc/audio/chunker.py`. Reads float32 frames, converts
  to int16 PCM for webrtcvad, emits concatenated float32 chunks on silence (configurable,
  default 300ms) or max-duration hit. Fixes: silence_duration_ms made a constructor param,
  silence-only chunks now suppressed (speech_count guard), VAD exceptions logged not
  silently swallowed.

- **Task 5: STTEngine** — `src/trbc/stt/engine.py`. Wraps faster-whisper in a
  ThreadPoolExecutor (max_workers=1, thread-safe). Async transcribe() via
  get_running_loop().run_in_executor(). Fixes: get_event_loop() → get_running_loop(),
  shutdown() method added.

- **Task 6: Translator** — `src/trbc/translation/translator.py`. Calls Claude Haiku 4.5
  via AsyncAnthropic, loading system prompt once at init for prompt caching. Fixes: empty
  response.content guard added, max_tokens promoted to _MAX_TOKENS class constant,
  test assertion tightened.

- **Task 7: TTSEngine** — `src/trbc/tts/engine.py`. Calls OpenAI tts-1 with
  response_format="pcm", SAMPLE_RATE=24000 class constant. Implemented and spec-reviewed
  (✅), but the code quality review was interrupted before fixes could be applied.

## Key Decisions

- **faster-whisper over whisper.cpp** — easier install, same code works on both Intel Mac
  (BLAS/MKL) and Apple Silicon (Metal/MPS). No compilation required.
- **Claude Haiku 4.5 for translation** — cheapest and fastest model, adequate quality.
  System prompt is stable per pipeline → prompt caching applies automatically.
- **Option B (asyncio fan-out) now, Option C (multiprocessing) later** — queue interfaces
  designed to be API-compatible with multiprocessing.Queue so Phase 4 migration is
  mechanical.
- **Python 3.12 venv at `.venv/`** — system Python is 3.9.6; `python3.12` is at
  `/opt/local/bin/python3.12`. Makefile uses `.venv/bin/` paths throughout.
- **load_config() preserves all languages** — callers (Orchestrator) filter by
  `lang.enabled`. Keeps config loading as pure data parsing.
- **Per-task fix loop** — each task gets an implementer subagent, then spec review, then
  code quality review, with a fix pass if issues are found. This caught real bugs
  (get_event_loop deprecation, QueueFull silent loss, wrong OpenAI response attribute).

## Current State

Tasks 1–6 complete and passing. Task 7 (TTSEngine) is committed but has one known
Important bug identified in code review and not yet fixed:

- **`response.content` is the wrong attribute** for `AsyncBinaryAPIResponse` in
  openai>=1.0. The correct call is `await response.aread()`. The installed SDK is v2.41.0.
  Tests pass only because the mock bypasses the real object — this will raise
  `AttributeError` at runtime.

Not yet started: Tasks 8–12 (AudioOutput, LanguagePipeline, Orchestrator, integration
tests, latency benchmark).

## Open Questions & Blockers

- **TTSEngine `response.content` bug** — must fix before Task 9 (LanguagePipeline) wires
  it end-to-end. Fix: change `return response.content` to `return await response.aread()`
  in `src/trbc/tts/engine.py`, update the test mock to return a real-ish async response
  or keep mock but verify the attribute name.
- **API keys not yet set** — `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` must be in `.env`
  before Tasks 6/7 can be exercised live. Unit tests mock the APIs so they pass without
  keys; the latency benchmark (Task 12) requires real keys.
- **faster-whisper model download** — `medium` model (~500MB) downloads from HuggingFace
  on first STTEngine instantiation. Not a blocker for unit tests but will need network
  access and time on first real run.

## Next Steps

1. **Fix TTSEngine**: change `return response.content` → `return await response.aread()`
   in `src/trbc/tts/engine.py`; update mock in test to use `AsyncMock` with proper `.aread`
   or confirm mock structure still works. Commit fix.
2. **Task 8: AudioOutput** — `src/trbc/audio/output.py`, plays 24kHz int16 PCM via
   sounddevice OutputStream, int16→float32 conversion, channel mapping per language.
3. **Task 9: LanguagePipeline** — wires Translator → TTSEngine → AudioOutput per language
4. **Task 10: Orchestrator + `__main__`** — asyncio.gather fan-out, chunker_wrapper
   sentinel for clean shutdown
5. **Task 11: Integration tests** — WAV fixture + chained component tests
6. **Task 12: Latency benchmark** — requires real API keys
