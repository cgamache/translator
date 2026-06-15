# Project Catchup — 2026-06-13

## Project Overview
TRBC Translator is a real-time English→Spanish (extensible to N languages) voice
translation pipeline for church services. Live audio (BlackHole/mic) → VAD chunking →
faster-whisper STT → Claude Haiku 4.5 translation → **local Piper neural TTS** → sounddevice
output, wired with asyncio. Target: a few seconds behind the speaker, stay live, survive
disruptions. Dev machine: Intel MacBook (CPU-only; no usable GPU for STT). The pipeline is
functional end-to-end ("best run yet") and now in latency/quality/robustness tuning.

## Work Completed (this session)
Started from a working-but-rough pipeline and hardened it through many live-run/log cycles:

- **Replaced OpenAI tts-1 with local Piper** (`src/trbc/tts/engine.py`) — the single biggest
  change. OpenAI TTS intermittently hung 10–19 s (network), making "stay live" impossible.
  Piper (ONNX, on-CPU) synthesizes in ~50–250 ms with no network. Voice models in `models/`
  (`make voices`); audio samples in `samples/`. Sample rate 22050 plumbed to AudioOutput.
- **Rolling context for translation** — Translator keeps the last 3 (English→Spanish) turns
  as multi-turn context for coherence, with a 10 s-gap reset and success-only history.
- **Meta-response guard** (`translator.py`) — strips `Traducción:` labels / quotes and
  discards model "I'm ready to translate…" replies (English + Spanish patterns).
- **Whisper hallucination filtering** (`stt/engine.py`) — phrase blocklist + exact-match
  ("thank you very much", "you", "bye"…) + **confidence gating** on `no_speech_prob` /
  `avg_logprob` to drop probably-silence segments before they reach Claude/TTS.
- **Audio output rework** (`audio/output.py`) — persistent `OutputStream` + edge fades
  (fixed Bluetooth/AirPods pops); catches device-unplug errors and reopens (no wedge).
- **Chunker silence bug fix** (`audio/chunker.py`) — bounded sliding window so a long pause
  no longer accumulates one giant chunk that stalls STT on resume.
- **Bounded-lag architecture** — small queues + drop-to-live: orchestrator input queue = 3
  (drop-oldest), pipeline audio queue drops stale clips, and the **capture queue drops the
  OLDEST frame (keeps newest)** so it can never get stuck replaying stale audio.
- **STT throughput fix** — `small.en` + **`beam_size=1`** (greedy; ~3–5× faster than beam=5,
  which had been running at ~real-time and couldn't recover from hiccups) +
  `condition_on_previous_text=False`. STT now logs processing time (`… in XXXms`).
- **`--transcripts` feature** (`transcript.py`, `make dev-transcripts`) — appends English to
  `transcripts/english.txt` and each translation to `transcripts/<lang>.txt`.
- **Ops/quality** — startup warm-up call, quieted noisy third-party loggers, fail-fast
  timeouts + bounded retries on Claude, removed `openai` dep, added `piper-tts`. 64 unit
  tests passing.

## Key Decisions
- **Local Piper TTS over any cloud TTS** — for a live interpreter, a network round-trip that
  can hang is disqualifying. Local synthesis removes the entire stall/hang class.
- **Bounded lag with drop-to-live, NOT no-drop** — these conflict under real-world
  disruptions (earbuds out, pauses, CPU spikes). Staying within a few seconds wins; we drop
  stale backlog to resync rather than play minute-old audio. (User oscillated; final call:
  never far behind > completeness.)
- **`beam_size=1`** — accept a small accuracy dip to keep STT comfortably faster than
  real-time so it self-heals from hiccups.
- **`small.en` (English-only model)** — more accurate on English than multilingual `small`
  at the same speed, since the source is English.
- **Claude Haiku 4.5 stays** — now the slowest stage (~0.6–1.4 s, occasional 3–4 s spikes);
  bounded-lag absorbs spikes. A faster/local translator would hurt quality.
- **Voice: `es_ES-sharvard-medium`** (deeper/mature male). A pitch-shift hack was tried and
  rejected as terrible; pitch left natural, only ~10% faster cadence (`length_scale`).
- **faster-whisper / CTranslate2 is CPU-only here** — no AMD/ROCm support; the Radeon GPU is
  unusable for STT.

## Current State
End-to-end working and the best run yet on latency/quality. The two most recent fixes
(`beam_size=1` and capture drop-oldest) are **verified by unit tests + a model-load smoke
test, but not yet validated in a live run** by the user. Remaining rough edge: `small.en`
still mishears some words ("townspeople" untranslated, "He's he's Amy") — accuracy, not a
crash. Pops, device-unplug crumble, minute-behind lag, hung TTS, and silence-hallucinations
are all addressed.

## Open Questions & Blockers
- **Live validation pending** — confirm next run shows `STT recognized (… in XXXms)` well
  under 2000 ms and that an input-overflow now self-heals within seconds instead of flooding
  until quit.
- **STT accuracy ceiling** — if `small.en` accuracy is still unacceptable once latency is
  solid, the untested next lever is **`medium.en` + `beam_size=1`** (more accurate; CPU-speed
  risk — watch the `in XXXms` number to see if it keeps up).
- **Occasional Claude latency spikes** (3–4 s) — bounded-lag handles them, but they're the
  current latency floor along with the 2 s chunk fill.

## Next Steps
1. **Live-test the current build** (`make dev-transcripts`); read the new `in XXXms` STT
   timings and confirm overflow self-heals.
2. If accuracy still insufficient, switch `config.yaml` `stt.model` to `medium.en` and test
   whether the CPU keeps up.
3. Optionally lower `chunk_duration_ms` (now 2000) toward 1500 for less lag if desired.
4. Audition `samples/*.wav` if you want a different voice than `es_ES-sharvard-medium`.
