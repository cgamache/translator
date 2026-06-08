# TRBC Real-Time Voice Translation System — Design Spec

**Date:** 2026-06-07
**Status:** Approved
**Author:** Chris Gamache

---

## Overview

Real-time English → N-language audio translation system for TRBC Sunday services. Live audio is captured, transcribed via Whisper, translated via Claude API, synthesized via OpenAI TTS, and routed to separate output channels for each target language. Congregation members hear translated audio through speakers or personal devices.

**Target latency:** 3–5 seconds end-to-end
**Target cost:** <$10/month
**Target languages (initial):** Spanish (extensible to French, Haitian Creole, etc.)

---

## Architecture

### Phase 1: asyncio Parallel Fan-out (initial implementation)

```
Microphone
    ↓
AudioCapture (sounddevice InputStream)
    ↓
VADAwareChunker (webrtcvad, max 3s chunks)
    ↓
STTEngine (faster-whisper)
    ↓ transcript text
    ├──→ SpanishPipeline:  Translator → TTSEngine → AudioOutput (channel 0)
    ├──→ FrenchPipeline:   Translator → TTSEngine → AudioOutput (channel 1)
    └──→ [N more languages, all run via asyncio.gather in parallel]

OperatorUI   (FastAPI, localhost:8000)  — start/stop, latency monitor
WebListener  (FastAPI + WebSocket, localhost:8001) — browser audio for congregation
```

Each language pipeline runs independently. A failure in one does not affect others.

### Phase 2: Worker Process Pool (future, Option C)

The asyncio queue interface between components is designed to be API-compatible with `multiprocessing.Queue`. Migration path:

- `asyncio.Queue` → `multiprocessing.Queue` (or Redis for multi-machine)
- Coroutines → `multiprocessing.Process` workers
- No logic changes required — only the queue type and process boundary change

This enables: process isolation, per-worker crash recovery, and multi-machine scaling.

---

## Components

### AudioCapture

- Library: `sounddevice` InputStream
- Input: configurable device (name substring match or index), 16kHz mono, float32 PCM
- Output: raw PCM chunks pushed to asyncio queue
- Behavior: continuous streaming; no buffering beyond the OS input buffer

### VADAwareChunker

- Library: `webrtcvad` (mode 3 — aggressive)
- Accumulates PCM frames; emits a chunk when:
  - Silence detected after speech (natural sentence boundary), or
  - Max chunk duration exceeded (default: 3000ms)
- Prevents mid-word cuts that degrade STT accuracy
- Output: complete audio segments pushed to STT queue

### STTEngine

- Library: `faster-whisper` with CTranslate2 backend
- Model: `medium` (dev/Intel), `large-v3` (production/Apple Silicon)
- Execution: `ThreadPoolExecutor` (CPU-bound, non-blocking to event loop)
- Platform acceleration: MKL/BLAS on Intel, Metal (MPS) on Apple Silicon — same code, same install
- Output: transcript text string + detected language confidence

### LanguagePipeline

- One instance per target language
- Receives transcript text from STT
- Runs `Translator` and `TTSEngine` sequentially within the pipeline
- Multiple language pipelines run concurrently via `asyncio.gather`
- Owns its assigned output channel slot

### Translator

- Model: `claude-haiku-4-5` (Anthropic SDK, Python)
- Streaming enabled (reduces time-to-first-token)
- System prompt: stable across requests → prompt caching (beta header) applied automatically
- System prompt includes:
  - Source and target language specification
  - Church/sermon context (proper nouns, scripture book names, common religious terminology)
  - Instruction to preserve speaker tone and not paraphrase
- Input: English transcript text
- Output: translated text string

### TTSEngine

- Provider: OpenAI `tts-1`
- Voice: configurable per language (default: `nova` for Spanish)
- Output format: PCM audio bytes
- Streaming response to minimize buffering latency

### AudioOutput

- Library: `sounddevice` OutputStream
- Dev environment (stereo MacBook): language 0 → left channel, language 1 → right channel
- Production (multi-channel device): language N → device channel N (configured in `output_channel_map`)
- Single multi-channel stream with per-language channel write, or separate streams per language

### OperatorUI

- Framework: FastAPI, served at `localhost:8000`
- Pages:
  - Pipeline start/stop
  - Real-time per-stage latency display (STT ms, translate ms, TTS ms, per chunk)
  - Language enable/disable toggles
  - Audio device selector (enumerates available sounddevice inputs/outputs)
- Operator runs this on the same machine as the pipeline

### WebListener

- Framework: FastAPI + WebSocket, served at `localhost:8001`
- Pushes audio stream for a selected language to connected browser clients
- Browser-side: simple HTML audio player, mobile-friendly
- Operator controls which language stream is active per WebSocket connection

---

## Audio Device Abstraction

```python
@dataclass
class AudioConfig:
    input_device: str | int         # name substring or device index
    output_device: str | int
    sample_rate: int = 16000
    chunk_duration_ms: int = 3000
    output_channel_map: dict[str, int]  # {"es": 0, "fr": 1}
```

- Device selected by name substring match at startup
- Clear error raised if device name not found (lists available devices)
- Config loaded from `config.yaml`, selected by `environment: dev | production`

---

## Configuration

`config.yaml`:

```yaml
environment: dev   # dev | production

audio:
  input_device: "MacBook Pro Microphone"
  output_device: "MacBook Pro Speakers"
  sample_rate: 16000
  chunk_duration_ms: 3000
  output_channel_map:
    es: 0

languages:
  - code: es
    name: Spanish
    tts_voice: nova
    enabled: true

stt:
  model: medium          # medium (dev) | large-v3 (production)
  language: en

translation:
  model: claude-haiku-4-5
```

API keys via environment variables (never in config):

```
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
```

`.env` file supported (loaded via `python-dotenv`), gitignored.

---

## Error Handling

| Failure | Response |
|---|---|
| STT returns empty or low-confidence result | Log and skip chunk; no output for that window |
| Claude API error or timeout | Retry once after 500ms; skip chunk if still failing; log gap |
| OpenAI TTS error | Retry once; skip chunk if still failing |
| Audio device disconnect | Pause pipeline; operator UI shows alert |
| API rate limit (429) | Exponential backoff: 1s, 2s, 4s; operator UI warning |
| Language pipeline exception | That pipeline logs and restarts; other languages unaffected |

---

## Latency Budget

| Stage | Dev (Intel, medium model) | Production (Apple Silicon, large-v3) |
|---|---|---|
| VAD + chunking | 0–500ms (silence detection) | 0–500ms |
| STT (faster-whisper) | 800–1500ms | 400–800ms |
| Translation (Haiku 4.5) | 200–500ms | 200–500ms |
| TTS (OpenAI tts-1) | 300–600ms | 300–600ms |
| Output buffering | ~100ms | ~100ms |
| **Total** | **~1.5–3.2s** | **~1.0–2.5s** |

Target of 3–5s met in both environments with headroom.

---

## Cost Estimate (per 90-minute service)

**Translation (Claude Haiku 4.5):**
- ~1080 chunks (5s avg chunk interval)
- ~150 input tokens + ~150 output tokens per chunk (system prompt cached)
- Input: 1080 × 150 × $1/1M ≈ $0.16
- Output: 1080 × 150 × $5/1M ≈ $0.81
- **~$1.00 per service per language**

**TTS (OpenAI tts-1):**
- ~150 chars per translated chunk × 1080 chunks = ~162,000 chars
- At $0.015/1k chars ≈ **$2.43 per service per language**

**STT:** faster-whisper runs locally, no cost.

**Total per service (1 language):** ~$3.50
**Monthly (4 services, 1 language):** ~$14 — within range; add languages proportionally.

To reduce cost: switch Haiku → Claude Haiku 4.5 (already cheapest), or reduce chunk rate with longer VAD windows.

---

## Testing Strategy

**Unit tests** (`tests/unit/`):
- Each component tested in isolation
- External APIs (Claude, OpenAI) mocked via `pytest-mock` / `respx`
- File-based audio fixtures (WAV files) for AudioCapture and STTEngine

**Integration tests** (`tests/integration/`):
- Full pipeline: WAV file in → WAV file out
- No real audio devices or live API calls required
- HTTP cassettes via `pytest-recording` / `vcrpy`

**Latency benchmark** (`scripts/bench_latency.py`):
- Feeds a 5-minute test WAV through the pipeline
- Reports per-stage timing: STT ms, translate ms, TTS ms, total ms per chunk
- Run before each production deployment

**Dev smoke test:**
- `make run-dev` — starts pipeline with MacBook mic/speakers, single Spanish output
- Operator talks into mic, hears Spanish through speakers

---

## Project Structure

```
trbc-translator/
├── config.yaml
├── .env.example
├── requirements.txt
├── Makefile
├── prompts/
│   └── translation_system.txt      # stable system prompt for Claude
├── src/
│   └── trbc/
│       ├── audio/
│       │   ├── capture.py          # AudioCapture
│       │   ├── chunker.py          # VADAwareChunker
│       │   └── output.py           # AudioOutput
│       ├── stt/
│       │   └── engine.py           # STTEngine (faster-whisper)
│       ├── translation/
│       │   └── translator.py       # Translator (Claude Haiku)
│       ├── tts/
│       │   └── engine.py           # TTSEngine (OpenAI)
│       ├── pipeline/
│       │   ├── language_pipeline.py
│       │   └── orchestrator.py     # main asyncio event loop
│       ├── config.py               # config.yaml loader + AudioConfig
│       └── ui/
│           ├── operator.py         # FastAPI operator UI
│           └── listener.py         # FastAPI WebSocket listener
├── tests/
│   ├── unit/
│   └── integration/
├── scripts/
│   └── bench_latency.py
└── docs/
    └── superpowers/
        └── specs/
            └── 2026-06-07-trbc-translator-design.md
```

---

## Phase Roadmap

| Phase | Scope |
|---|---|
| 1 | Audio capture → STT → single language (Spanish) translate + TTS → speaker output |
| 2 | Multi-language fan-out, operator UI, config-driven language list |
| 3 | WebSocket browser listener for congregation |
| 4 | Worker process pool (Option C migration) for isolation and resilience |
| 5 | Production multi-channel audio device integration and Apple Silicon optimization |
