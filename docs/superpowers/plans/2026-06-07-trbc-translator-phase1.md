# TRBC Translator Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a working audio pipeline that captures live English speech, transcribes it with faster-whisper, translates to Spanish via Claude Haiku 4.5, synthesizes speech via OpenAI TTS, and plays it through a sounddevice output — all wired together with asyncio.

**Architecture:** Single asyncio event loop with two queues: raw PCM frames → VAD-chunked audio → STT → transcript fan-out to N language pipelines running in parallel via `asyncio.gather`. Queue interfaces are typed to be drop-in compatible with `multiprocessing.Queue` for Phase 4 Option C migration.

**Tech Stack:** Python 3.12+, faster-whisper (CTranslate2), sounddevice, webrtcvad, anthropic SDK, openai SDK, PyYAML, python-dotenv, pytest, pytest-asyncio

---

## File Map

```
trbc-translator/
├── config.yaml
├── .env.example
├── .gitignore
├── requirements.txt
├── pyproject.toml
├── Makefile
├── prompts/
│   └── translation_system_es.txt
├── src/
│   └── trbc/
│       ├── __init__.py
│       ├── __main__.py                         # python -m trbc entry point
│       ├── config.py                           # AppConfig + load_config()
│       ├── audio/
│       │   ├── __init__.py
│       │   ├── capture.py                      # AudioCapture (sounddevice input)
│       │   ├── chunker.py                      # VADAwareChunker (webrtcvad)
│       │   └── output.py                       # AudioOutput (sounddevice output)
│       ├── stt/
│       │   ├── __init__.py
│       │   └── engine.py                       # STTEngine (faster-whisper)
│       ├── translation/
│       │   ├── __init__.py
│       │   └── translator.py                   # Translator (Claude Haiku 4.5)
│       ├── tts/
│       │   ├── __init__.py
│       │   └── engine.py                       # TTSEngine (OpenAI tts-1)
│       └── pipeline/
│           ├── __init__.py
│           ├── language_pipeline.py            # per-language translate→TTS→output
│           └── orchestrator.py                 # main asyncio event loop
├── tests/
│   ├── conftest.py
│   ├── fixtures/
│   │   └── generate_fixture.py
│   ├── unit/
│   │   ├── __init__.py
│   │   ├── test_config.py
│   │   ├── audio/
│   │   │   ├── __init__.py
│   │   │   ├── test_capture.py
│   │   │   ├── test_chunker.py
│   │   │   └── test_output.py
│   │   ├── stt/
│   │   │   ├── __init__.py
│   │   │   └── test_engine.py
│   │   ├── translation/
│   │   │   ├── __init__.py
│   │   │   └── test_translator.py
│   │   ├── tts/
│   │   │   ├── __init__.py
│   │   │   └── test_engine.py
│   │   └── pipeline/
│   │       ├── __init__.py
│   │       ├── test_language_pipeline.py
│   │       └── test_orchestrator.py
│   └── integration/
│       ├── __init__.py
│       └── test_pipeline.py
└── scripts/
    └── bench_latency.py
```

---

### Task 1: Project Scaffolding

**Files:**
- Create: `requirements.txt`, `pyproject.toml`, `config.yaml`, `.env.example`, `.gitignore`, `Makefile`
- Create: `prompts/translation_system_es.txt`
- Create: all `__init__.py` files listed in the file map above
- Create: `tests/conftest.py`

- [ ] **Step 1: Create requirements.txt**

```
faster-whisper>=1.0.0
sounddevice>=0.4.6
webrtcvad>=2.0.10
anthropic>=0.54.0
openai>=1.50.0
python-dotenv>=1.0.0
PyYAML>=6.0.1
numpy>=1.26.0
pytest>=8.3.0
pytest-asyncio>=0.24.0
pytest-mock>=3.14.0
httpx>=0.27.0
```

- [ ] **Step 2: Create pyproject.toml**

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "trbc-translator"
version = "0.1.0"
requires-python = ">=3.12"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

- [ ] **Step 3: Create config.yaml**

```yaml
environment: dev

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
  model: medium
  language: en

translation:
  model: claude-haiku-4-5
```

- [ ] **Step 4: Create .env.example**

```
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
```

- [ ] **Step 5: Create .gitignore**

```
.env
__pycache__/
*.pyc
*.pyo
.pytest_cache/
*.egg-info/
dist/
build/
.venv/
*.wav
models/
.DS_Store
```

- [ ] **Step 6: Create prompts/translation_system_es.txt**

```
You are a real-time interpreter for a Christian church service.

Translate the following English text to Spanish (Latin American).

Rules:
- Translate faithfully, preserving the speaker's tone and phrasing
- Do not paraphrase, summarize, or add commentary
- Preserve proper nouns (names, places)
- Use standard Spanish Bible book names: Génesis, Éxodo, Salmos, Proverbios, Mateo, Juan, Romanos, etc.
- Common terms: congregation=congregación, sermon=sermón, grace=gracia, salvation=salvación, gospel=evangelio, prayer=oración, worship=adoración, Holy Spirit=Espíritu Santo, Lord=Señor, Scripture=Escritura
- Output ONLY the translated text, nothing else
```

- [ ] **Step 7: Create Makefile**

```makefile
.PHONY: install dev test test-all bench

install:
	pip install -e .
	pip install -r requirements.txt

dev:
	python -m trbc

test:
	pytest tests/unit -v

test-all:
	pytest tests/ -v

bench:
	python scripts/bench_latency.py
```

- [ ] **Step 8: Create tests/conftest.py**

```python
import pytest
import numpy as np


@pytest.fixture
def silent_audio_16k():
    """1 second of silence at 16kHz as float32."""
    return np.zeros(16000, dtype=np.float32)


@pytest.fixture
def speech_audio_16k():
    """1 second of synthetic non-silent audio at 16kHz."""
    rng = np.random.default_rng(42)
    return rng.uniform(0.05, 0.15, 16000).astype(np.float32)
```

- [ ] **Step 9: Create all empty __init__.py files**

Touch each of these (all empty):
```
src/trbc/__init__.py
src/trbc/audio/__init__.py
src/trbc/stt/__init__.py
src/trbc/translation/__init__.py
src/trbc/tts/__init__.py
src/trbc/pipeline/__init__.py
tests/__init__.py
tests/unit/__init__.py
tests/unit/audio/__init__.py
tests/unit/stt/__init__.py
tests/unit/translation/__init__.py
tests/unit/tts/__init__.py
tests/unit/pipeline/__init__.py
tests/integration/__init__.py
```

- [ ] **Step 10: Install dependencies**

```bash
pip install -e .
pip install -r requirements.txt
```

Expected: all packages install without error. Note: `faster-whisper` will download the model on first use, not on install.

- [ ] **Step 11: Commit**

```bash
git add .
git commit -m "feat: project scaffolding and dependencies"
```

---

### Task 2: Config Loader

**Files:**
- Create: `src/trbc/config.py`
- Create: `tests/unit/test_config.py`

- [ ] **Step 1: Write the failing tests**

`tests/unit/test_config.py`:
```python
from pathlib import Path
import pytest
from trbc.config import load_config, AppConfig, AudioConfig, LanguageConfig, STTConfig, TranslationConfig


def test_load_config_returns_app_config(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("""
environment: dev
audio:
  input_device: "Test Mic"
  output_device: "Test Speaker"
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
  model: medium
  language: en
translation:
  model: claude-haiku-4-5
""")
    config = load_config(cfg_file)
    assert isinstance(config, AppConfig)
    assert config.environment == "dev"
    assert isinstance(config.audio, AudioConfig)
    assert config.audio.input_device == "Test Mic"
    assert config.audio.sample_rate == 16000
    assert config.audio.output_channel_map == {"es": 0}
    assert len(config.languages) == 1
    assert isinstance(config.languages[0], LanguageConfig)
    assert config.languages[0].code == "es"
    assert config.languages[0].tts_voice == "nova"
    assert isinstance(config.stt, STTConfig)
    assert config.stt.model == "medium"
    assert isinstance(config.translation, TranslationConfig)
    assert config.translation.model == "claude-haiku-4-5"


def test_load_config_filters_disabled_languages(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("""
environment: dev
audio:
  input_device: "Mic"
  output_device: "Speaker"
  sample_rate: 16000
  chunk_duration_ms: 3000
  output_channel_map:
    es: 0
    fr: 1
languages:
  - code: es
    name: Spanish
    tts_voice: nova
    enabled: true
  - code: fr
    name: French
    tts_voice: alloy
    enabled: false
stt:
  model: medium
  language: en
translation:
  model: claude-haiku-4-5
""")
    config = load_config(cfg_file)
    enabled = [l for l in config.languages if l.enabled]
    assert len(enabled) == 1
    assert enabled[0].code == "es"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/test_config.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.config'`

- [ ] **Step 3: Implement config.py**

`src/trbc/config.py`:
```python
from dataclasses import dataclass, field
from pathlib import Path
import yaml
from dotenv import load_dotenv


@dataclass
class LanguageConfig:
    code: str
    name: str
    tts_voice: str
    enabled: bool = True


@dataclass
class AudioConfig:
    input_device: str | int
    output_device: str | int
    sample_rate: int = 16000
    chunk_duration_ms: int = 3000
    output_channel_map: dict[str, int] = field(default_factory=dict)


@dataclass
class STTConfig:
    model: str = "medium"
    language: str = "en"


@dataclass
class TranslationConfig:
    model: str = "claude-haiku-4-5"


@dataclass
class AppConfig:
    environment: str
    audio: AudioConfig
    languages: list[LanguageConfig]
    stt: STTConfig
    translation: TranslationConfig


def load_config(path: Path = Path("config.yaml")) -> AppConfig:
    load_dotenv()
    with open(path) as f:
        data = yaml.safe_load(f)

    audio_data = data["audio"]
    audio = AudioConfig(
        input_device=audio_data["input_device"],
        output_device=audio_data["output_device"],
        sample_rate=audio_data.get("sample_rate", 16000),
        chunk_duration_ms=audio_data.get("chunk_duration_ms", 3000),
        output_channel_map=audio_data.get("output_channel_map", {}),
    )

    languages = [
        LanguageConfig(
            code=lang["code"],
            name=lang["name"],
            tts_voice=lang["tts_voice"],
            enabled=lang.get("enabled", True),
        )
        for lang in data.get("languages", [])
    ]

    stt_data = data.get("stt", {})
    stt = STTConfig(
        model=stt_data.get("model", "medium"),
        language=stt_data.get("language", "en"),
    )

    translation_data = data.get("translation", {})
    translation = TranslationConfig(
        model=translation_data.get("model", "claude-haiku-4-5"),
    )

    return AppConfig(
        environment=data["environment"],
        audio=audio,
        languages=languages,
        stt=stt,
        translation=translation,
    )
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/unit/test_config.py -v
```
Expected: 2 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add src/trbc/config.py tests/unit/test_config.py
git commit -m "feat: config loader with typed dataclasses"
```

---

### Task 3: AudioCapture

**Files:**
- Create: `src/trbc/audio/capture.py`
- Create: `tests/unit/audio/test_capture.py`

- [ ] **Step 1: Write the failing tests**

`tests/unit/audio/test_capture.py`:
```python
import asyncio
import numpy as np
import pytest
from unittest.mock import patch
from trbc.audio.capture import AudioCapture
from trbc.config import AudioConfig


@pytest.fixture
def audio_config():
    return AudioConfig(
        input_device="Test Mic",
        output_device="Test Speaker",
        sample_rate=16000,
        chunk_duration_ms=3000,
        output_channel_map={"es": 0},
    )


def test_find_device_by_name(audio_config):
    mock_devices = [
        {"name": "Built-in Microphone"},
        {"name": "Test Mic Device"},
    ]
    with patch("sounddevice.query_devices", return_value=mock_devices):
        capture = AudioCapture(audio_config, asyncio.Queue())
        assert capture._find_device("Test Mic") == 1


def test_find_device_by_index(audio_config):
    capture = AudioCapture(audio_config, asyncio.Queue())
    assert capture._find_device(2) == 2


def test_find_device_raises_on_unknown_name(audio_config):
    mock_devices = [{"name": "Built-in Microphone"}]
    with patch("sounddevice.query_devices", return_value=mock_devices):
        capture = AudioCapture(audio_config, asyncio.Queue())
        with pytest.raises(ValueError, match="not found"):
            capture._find_device("Nonexistent Device")


async def test_callback_puts_flattened_audio_on_queue(audio_config):
    queue = asyncio.Queue()
    capture = AudioCapture(audio_config, queue)
    fake_audio = np.ones((320, 1), dtype=np.float32)
    capture._callback(fake_audio, 320, None, None)
    assert not queue.empty()
    result = queue.get_nowait()
    np.testing.assert_array_equal(result, np.ones(320, dtype=np.float32))
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/audio/test_capture.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.audio.capture'`

- [ ] **Step 3: Implement AudioCapture**

`src/trbc/audio/capture.py`:
```python
import asyncio
import numpy as np
import sounddevice as sd
from trbc.config import AudioConfig


class AudioCapture:
    _BLOCK_DURATION_MS = 20  # webrtcvad requires 10/20/30ms frames

    def __init__(self, config: AudioConfig, queue: asyncio.Queue):
        self._config = config
        self._queue = queue
        self._stream: sd.InputStream | None = None

    def _find_device(self, device: str | int) -> int:
        if isinstance(device, int):
            return device
        devices = sd.query_devices()
        for i, d in enumerate(devices):
            if device.lower() in d["name"].lower():
                return i
        available = [d["name"] for d in devices]
        raise ValueError(f"Audio device '{device}' not found. Available: {available}")

    def _callback(self, indata: np.ndarray, frames: int, time, status) -> None:
        self._queue.put_nowait(indata.copy().flatten())

    def start(self) -> None:
        device_idx = self._find_device(self._config.input_device)
        block_size = int(self._config.sample_rate * self._BLOCK_DURATION_MS / 1000)
        self._stream = sd.InputStream(
            device=device_idx,
            samplerate=self._config.sample_rate,
            channels=1,
            dtype="float32",
            callback=self._callback,
            blocksize=block_size,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/unit/audio/test_capture.py -v
```
Expected: 4 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/capture.py tests/unit/audio/test_capture.py
git commit -m "feat: AudioCapture with sounddevice 20ms block streaming"
```

---

### Task 4: VADAwareChunker

**Files:**
- Create: `src/trbc/audio/chunker.py`
- Create: `tests/unit/audio/test_chunker.py`

webrtcvad requires int16 PCM bytes and frame sizes of exactly 10, 20, or 30ms at 8000/16000/32000/48000 Hz. Float32 audio from sounddevice must be converted before VAD inspection.

- [ ] **Step 1: Write the failing tests**

`tests/unit/audio/test_chunker.py`:
```python
import asyncio
import numpy as np
import pytest
from trbc.audio.chunker import VADAwareChunker


async def test_emits_chunk_after_max_duration():
    """Chunker emits when max_duration_ms is exceeded regardless of VAD result."""
    sample_rate = 16000
    chunker = VADAwareChunker(sample_rate=sample_rate, max_duration_ms=500)

    in_q: asyncio.Queue = asyncio.Queue()
    out_q: asyncio.Queue = asyncio.Queue()

    frame_size = int(sample_rate * 0.02)  # 20ms
    frames_needed = (500 // 20) + 2      # enough to exceed 500ms
    rng = np.random.default_rng(0)
    for _ in range(frames_needed):
        await in_q.put(rng.uniform(0.05, 0.2, frame_size).astype(np.float32))
    await in_q.put(None)  # sentinel

    await chunker.process(in_q, out_q)

    assert not out_q.empty()
    chunk = out_q.get_nowait()
    assert isinstance(chunk, np.ndarray)
    assert chunk.dtype == np.float32


async def test_does_not_emit_empty_chunk():
    """Chunker emits nothing when given only a sentinel."""
    chunker = VADAwareChunker(sample_rate=16000, max_duration_ms=3000)
    in_q: asyncio.Queue = asyncio.Queue()
    out_q: asyncio.Queue = asyncio.Queue()
    await in_q.put(None)
    await chunker.process(in_q, out_q)
    assert out_q.empty()


def test_to_pcm_bytes_produces_correct_length():
    chunker = VADAwareChunker()
    audio = np.zeros(320, dtype=np.float32)
    result = chunker._to_pcm_bytes(audio)
    assert len(result) == 640  # 320 samples × 2 bytes each


def test_to_pcm_bytes_clips_to_int16_range():
    chunker = VADAwareChunker()
    audio = np.array([2.0, -2.0], dtype=np.float32)  # out of [-1, 1]
    result = chunker._to_pcm_bytes(audio)
    samples = np.frombuffer(result, dtype=np.int16)
    assert samples[0] == 32767
    assert samples[1] == -32768
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/audio/test_chunker.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.audio.chunker'`

- [ ] **Step 3: Implement VADAwareChunker**

`src/trbc/audio/chunker.py`:
```python
import asyncio
import numpy as np
import webrtcvad


class VADAwareChunker:
    _FRAME_DURATION_MS = 20  # webrtcvad supports 10, 20, or 30ms

    def __init__(
        self,
        sample_rate: int = 16000,
        max_duration_ms: int = 3000,
        aggressiveness: int = 3,
    ):
        self._sample_rate = sample_rate
        self._frame_size = int(sample_rate * self._FRAME_DURATION_MS / 1000)
        self._max_frames = max_duration_ms // self._FRAME_DURATION_MS
        self._silence_trigger = 15  # 15 silent frames (~300ms) → emit
        self._vad = webrtcvad.Vad(aggressiveness)

    def _to_pcm_bytes(self, audio: np.ndarray) -> bytes:
        return np.clip(audio * 32767, -32768, 32767).astype(np.int16).tobytes()

    def _is_speech(self, frame: np.ndarray) -> bool:
        if len(frame) != self._frame_size:
            return False
        try:
            return self._vad.is_speech(self._to_pcm_bytes(frame), self._sample_rate)
        except Exception:
            return False

    async def process(self, in_queue: asyncio.Queue, out_queue: asyncio.Queue) -> None:
        buffer: list[np.ndarray] = []
        speech_count = 0
        silence_count = 0

        while True:
            frame = await in_queue.get()
            if frame is None:
                break

            buffer.append(frame)
            if self._is_speech(frame):
                speech_count += 1
                silence_count = 0
            else:
                silence_count += 1

            max_reached = len(buffer) >= self._max_frames
            silence_after_speech = silence_count >= self._silence_trigger and speech_count > 0

            if (max_reached or silence_after_speech) and buffer:
                await out_queue.put(np.concatenate(buffer))
                buffer = []
                speech_count = 0
                silence_count = 0

        if buffer:
            await out_queue.put(np.concatenate(buffer))
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/unit/audio/test_chunker.py -v
```
Expected: 4 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/chunker.py tests/unit/audio/test_chunker.py
git commit -m "feat: VADAwareChunker with webrtcvad silence detection"
```

---

### Task 5: STTEngine

**Files:**
- Create: `src/trbc/stt/engine.py`
- Create: `tests/unit/stt/test_engine.py`

faster-whisper's `transcribe()` is synchronous and CPU-bound; it runs in a `ThreadPoolExecutor` to avoid blocking the asyncio event loop.

- [ ] **Step 1: Write the failing tests**

`tests/unit/stt/test_engine.py`:
```python
import numpy as np
import pytest
from unittest.mock import MagicMock, patch
from trbc.stt.engine import STTEngine


@pytest.fixture
def mock_whisper_model():
    model = MagicMock()
    segment = MagicMock()
    segment.text = " Hello world"
    model.transcribe.return_value = ([segment], MagicMock())
    return model


async def test_transcribe_returns_stripped_text(mock_whisper_model):
    with patch("faster_whisper.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == "Hello world"


async def test_transcribe_returns_empty_string_on_no_segments(mock_whisper_model):
    mock_whisper_model.transcribe.return_value = ([], MagicMock())
    with patch("faster_whisper.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == ""


async def test_transcribe_joins_multiple_segments(mock_whisper_model):
    seg1, seg2 = MagicMock(), MagicMock()
    seg1.text = " First"
    seg2.text = " second"
    mock_whisper_model.transcribe.return_value = ([seg1, seg2], MagicMock())
    with patch("faster_whisper.WhisperModel", return_value=mock_whisper_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == "First second"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/stt/test_engine.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.stt.engine'`

- [ ] **Step 3: Implement STTEngine**

`src/trbc/stt/engine.py`:
```python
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
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(self._executor, self._transcribe_sync, audio)

    def _transcribe_sync(self, audio: np.ndarray) -> str:
        segments, _ = self._model.transcribe(
            audio,
            language=self._language,
            beam_size=5,
            vad_filter=True,
        )
        return " ".join(seg.text for seg in segments).strip()
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/unit/stt/test_engine.py -v
```
Expected: 3 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add src/trbc/stt/engine.py tests/unit/stt/test_engine.py
git commit -m "feat: STTEngine wrapping faster-whisper in ThreadPoolExecutor"
```

---

### Task 6: Translator

**Files:**
- Create: `src/trbc/translation/translator.py`
- Create: `tests/unit/translation/test_translator.py`

The system prompt is loaded once at init and remains stable across all requests for a given language — this makes it eligible for Anthropic's prompt caching (cache writes happen automatically when the prompt cache beta is enabled).

- [ ] **Step 1: Write the failing tests**

`tests/unit/translation/test_translator.py`:
```python
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from trbc.translation.translator import Translator


@pytest.fixture
def prompt_file(tmp_path):
    p = tmp_path / "system_es.txt"
    p.write_text("Translate English to Spanish.")
    return p


async def test_translate_returns_translated_text(prompt_file):
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Hola mundo")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_cls.return_value.messages.create = AsyncMock(return_value=mock_response)
        translator = Translator(model="claude-haiku-4-5", system_prompt_path=prompt_file)
        result = await translator.translate("Hello world")

    assert result == "Hola mundo"


async def test_translate_sends_correct_model_and_system(prompt_file):
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Buenos días")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(return_value=mock_response)
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(model="claude-haiku-4-5", system_prompt_path=prompt_file)
        await translator.translate("Good morning")

    kwargs = mock_create.call_args.kwargs
    assert kwargs["model"] == "claude-haiku-4-5"
    assert kwargs["system"] == "Translate English to Spanish."


async def test_translate_includes_source_text_in_user_message(prompt_file):
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Gracias")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(return_value=mock_response)
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(model="claude-haiku-4-5", system_prompt_path=prompt_file)
        await translator.translate("Thank you")

    messages = mock_create.call_args.kwargs["messages"]
    assert any("Thank you" in str(m) for m in messages)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/translation/test_translator.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.translation.translator'`

- [ ] **Step 3: Implement Translator**

`src/trbc/translation/translator.py`:
```python
from pathlib import Path
import anthropic


class Translator:
    def __init__(self, model: str, system_prompt_path: Path):
        self._client = anthropic.AsyncAnthropic()
        self._model = model
        self._system_prompt = Path(system_prompt_path).read_text()

    async def translate(self, text: str) -> str:
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=1024,
            system=self._system_prompt,
            messages=[{"role": "user", "content": text}],
        )
        return response.content[0].text
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/unit/translation/test_translator.py -v
```
Expected: 3 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add src/trbc/translation/translator.py tests/unit/translation/test_translator.py
git commit -m "feat: Translator using Claude Haiku 4.5 via Anthropic SDK"
```

---

### Task 7: TTSEngine

**Files:**
- Create: `src/trbc/tts/engine.py`
- Create: `tests/unit/tts/test_engine.py`

OpenAI `tts-1` with `response_format="pcm"` returns 24kHz mono int16 PCM bytes. `AudioOutput` is configured to play at 24kHz to match.

- [ ] **Step 1: Write the failing tests**

`tests/unit/tts/test_engine.py`:
```python
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from trbc.tts.engine import TTSEngine


async def test_synthesize_returns_bytes():
    fake_pcm = b"\x00\x01" * 100
    with patch("openai.AsyncOpenAI") as mock_cls:
        mock_response = MagicMock()
        mock_response.content = fake_pcm
        mock_cls.return_value.audio.speech.create = AsyncMock(return_value=mock_response)
        engine = TTSEngine(voice="nova")
        result = await engine.synthesize("Hola mundo")
    assert result == fake_pcm


async def test_synthesize_sends_correct_model_voice_format():
    with patch("openai.AsyncOpenAI") as mock_cls:
        mock_create = AsyncMock(return_value=MagicMock(content=b"\x00" * 10))
        mock_cls.return_value.audio.speech.create = mock_create
        engine = TTSEngine(voice="alloy")
        await engine.synthesize("Test")

    kwargs = mock_create.call_args.kwargs
    assert kwargs["model"] == "tts-1"
    assert kwargs["voice"] == "alloy"
    assert kwargs["response_format"] == "pcm"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/tts/test_engine.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.tts.engine'`

- [ ] **Step 3: Implement TTSEngine**

`src/trbc/tts/engine.py`:
```python
import openai


class TTSEngine:
    SAMPLE_RATE = 24000  # tts-1 with pcm format outputs 24kHz mono int16

    def __init__(self, voice: str = "nova"):
        self._client = openai.AsyncOpenAI()
        self._voice = voice

    async def synthesize(self, text: str) -> bytes:
        response = await self._client.audio.speech.create(
            model="tts-1",
            voice=self._voice,
            input=text,
            response_format="pcm",
        )
        return response.content
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/unit/tts/test_engine.py -v
```
Expected: 2 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add src/trbc/tts/engine.py tests/unit/tts/test_engine.py
git commit -m "feat: TTSEngine using OpenAI tts-1 with PCM output"
```

---

### Task 8: AudioOutput

**Files:**
- Create: `src/trbc/audio/output.py`
- Create: `tests/unit/audio/test_output.py`

AudioOutput plays at 24kHz (TTS sample rate), not 16kHz (STT capture rate). The stream is opened at `tts_sample_rate`, which defaults to `TTSEngine.SAMPLE_RATE`.

- [ ] **Step 1: Write the failing tests**

`tests/unit/audio/test_output.py`:
```python
import numpy as np
import pytest
from unittest.mock import patch
from trbc.audio.output import AudioOutput
from trbc.config import AudioConfig


@pytest.fixture
def audio_config():
    return AudioConfig(
        input_device="Test Mic",
        output_device="Test Speaker",
        sample_rate=16000,
        chunk_duration_ms=3000,
        output_channel_map={"es": 0},
    )


def test_pcm_to_float32_correct_length_and_dtype(audio_config):
    output = AudioOutput(audio_config, language_code="es")
    pcm = np.array([0, 16384, -16384, 32767], dtype=np.int16).tobytes()
    result = output._pcm_to_float32(pcm)
    assert result.dtype == np.float32
    assert len(result) == 4


def test_pcm_to_float32_normalizes_amplitude(audio_config):
    output = AudioOutput(audio_config, language_code="es")
    pcm = np.array([32767, -32768], dtype=np.int16).tobytes()
    result = output._pcm_to_float32(pcm)
    assert abs(result[0] - 1.0) < 0.001
    assert abs(result[1] + 1.0) < 0.001


def test_find_device_by_name(audio_config):
    mock_devices = [{"name": "Built-in Output"}, {"name": "Test Speaker Device"}]
    with patch("sounddevice.query_devices", return_value=mock_devices):
        output = AudioOutput(audio_config, language_code="es")
        assert output._find_device("Test Speaker") == 1


def test_find_device_raises_on_unknown_name(audio_config):
    mock_devices = [{"name": "Built-in Output"}]
    with patch("sounddevice.query_devices", return_value=mock_devices):
        output = AudioOutput(audio_config, language_code="es")
        with pytest.raises(ValueError, match="not found"):
            output._find_device("Nonexistent")
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/audio/test_output.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.audio.output'`

- [ ] **Step 3: Implement AudioOutput**

`src/trbc/audio/output.py`:
```python
import numpy as np
import sounddevice as sd
from trbc.config import AudioConfig


class AudioOutput:
    def __init__(self, config: AudioConfig, language_code: str, tts_sample_rate: int = 24000):
        self._config = config
        self._tts_sample_rate = tts_sample_rate
        self._channel = config.output_channel_map.get(language_code, 0)
        self._stream: sd.OutputStream | None = None

    def _find_device(self, device: str | int) -> int:
        if isinstance(device, int):
            return device
        devices = sd.query_devices()
        for i, d in enumerate(devices):
            if device.lower() in d["name"].lower():
                return i
        available = [d["name"] for d in devices]
        raise ValueError(f"Audio device '{device}' not found. Available: {available}")

    def _pcm_to_float32(self, pcm_bytes: bytes) -> np.ndarray:
        return np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0

    def start(self) -> None:
        device_idx = self._find_device(self._config.output_device)
        self._stream = sd.OutputStream(
            device=device_idx,
            samplerate=self._tts_sample_rate,
            channels=1,
            dtype="float32",
        )
        self._stream.start()

    def play(self, pcm_bytes: bytes) -> None:
        if not self._stream:
            return
        audio = self._pcm_to_float32(pcm_bytes)
        self._stream.write(audio.reshape(-1, 1))

    def stop(self) -> None:
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/unit/audio/test_output.py -v
```
Expected: 4 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/output.py tests/unit/audio/test_output.py
git commit -m "feat: AudioOutput with sounddevice and int16→float32 conversion"
```

---

### Task 9: LanguagePipeline

**Files:**
- Create: `src/trbc/pipeline/language_pipeline.py`
- Create: `tests/unit/pipeline/test_language_pipeline.py`

- [ ] **Step 1: Write the failing tests**

`tests/unit/pipeline/test_language_pipeline.py`:
```python
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from trbc.pipeline.language_pipeline import LanguagePipeline
from trbc.config import LanguageConfig, AudioConfig


@pytest.fixture
def lang_config():
    return LanguageConfig(code="es", name="Spanish", tts_voice="nova", enabled=True)


@pytest.fixture
def audio_config():
    return AudioConfig(
        input_device="Mic",
        output_device="Speaker",
        sample_rate=16000,
        chunk_duration_ms=3000,
        output_channel_map={"es": 0},
    )


async def test_process_calls_translate_then_tts_then_play(lang_config, audio_config, tmp_path):
    (tmp_path / "translation_system_es.txt").write_text("Translate to Spanish.")
    mock_translator = MagicMock(translate=AsyncMock(return_value="Hola mundo"))
    mock_tts = MagicMock(synthesize=AsyncMock(return_value=b"\x00\x01" * 50))
    mock_output = MagicMock(play=MagicMock())

    with patch("trbc.pipeline.language_pipeline.Translator", return_value=mock_translator), \
         patch("trbc.pipeline.language_pipeline.TTSEngine", return_value=mock_tts), \
         patch("trbc.pipeline.language_pipeline.AudioOutput", return_value=mock_output):
        pipeline = LanguagePipeline(lang_config, audio_config, "claude-haiku-4-5", tmp_path)
        await pipeline.process("Hello world")

    mock_translator.translate.assert_called_once_with("Hello world")
    mock_tts.synthesize.assert_called_once_with("Hola mundo")
    mock_output.play.assert_called_once_with(b"\x00\x01" * 50)


async def test_process_skips_empty_transcript(lang_config, audio_config, tmp_path):
    (tmp_path / "translation_system_es.txt").write_text("Translate to Spanish.")
    mock_translator = MagicMock(translate=AsyncMock(return_value=""))
    mock_tts = MagicMock()
    mock_output = MagicMock()

    with patch("trbc.pipeline.language_pipeline.Translator", return_value=mock_translator), \
         patch("trbc.pipeline.language_pipeline.TTSEngine", return_value=mock_tts), \
         patch("trbc.pipeline.language_pipeline.AudioOutput", return_value=mock_output):
        pipeline = LanguagePipeline(lang_config, audio_config, "claude-haiku-4-5", tmp_path)
        await pipeline.process("")

    mock_translator.translate.assert_not_called()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/pipeline/test_language_pipeline.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.pipeline.language_pipeline'`

- [ ] **Step 3: Implement LanguagePipeline**

`src/trbc/pipeline/language_pipeline.py`:
```python
import logging
from pathlib import Path
from trbc.config import LanguageConfig, AudioConfig
from trbc.translation.translator import Translator
from trbc.tts.engine import TTSEngine
from trbc.audio.output import AudioOutput

logger = logging.getLogger(__name__)


class LanguagePipeline:
    def __init__(
        self,
        lang_config: LanguageConfig,
        audio_config: AudioConfig,
        translation_model: str,
        prompts_dir: Path,
    ):
        self._lang = lang_config
        prompt_path = Path(prompts_dir) / f"translation_system_{lang_config.code}.txt"
        self._translator = Translator(model=translation_model, system_prompt_path=prompt_path)
        self._tts = TTSEngine(voice=lang_config.tts_voice)
        self._output = AudioOutput(audio_config, language_code=lang_config.code)

    def start(self) -> None:
        self._output.start()

    def stop(self) -> None:
        self._output.stop()

    async def process(self, transcript: str) -> None:
        if not transcript.strip():
            return
        try:
            translated = await self._translator.translate(transcript)
            if not translated.strip():
                return
            audio_bytes = await self._tts.synthesize(translated)
            self._output.play(audio_bytes)
        except Exception:
            logger.exception("Pipeline error for language %s", self._lang.code)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/unit/pipeline/test_language_pipeline.py -v
```
Expected: 2 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add src/trbc/pipeline/language_pipeline.py tests/unit/pipeline/test_language_pipeline.py
git commit -m "feat: LanguagePipeline wiring translate → TTS → AudioOutput"
```

---

### Task 10: Orchestrator and Entry Point

**Files:**
- Create: `src/trbc/pipeline/orchestrator.py`
- Create: `src/trbc/__main__.py`
- Create: `tests/unit/pipeline/test_orchestrator.py`

The orchestrator uses `_chunker_wrapper` to send a `None` sentinel into the STT queue after the chunker exits, enabling the `_stt_loop` to terminate cleanly in tests and on graceful shutdown.

- [ ] **Step 1: Write the failing tests**

`tests/unit/pipeline/test_orchestrator.py`:
```python
import asyncio
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from trbc.pipeline.orchestrator import Orchestrator
from trbc.config import AppConfig, AudioConfig, LanguageConfig, STTConfig, TranslationConfig


@pytest.fixture
def app_config():
    return AppConfig(
        environment="dev",
        audio=AudioConfig(
            input_device="Test Mic",
            output_device="Test Speaker",
            sample_rate=16000,
            chunk_duration_ms=3000,
            output_channel_map={"es": 0},
        ),
        languages=[LanguageConfig(code="es", name="Spanish", tts_voice="nova", enabled=True)],
        stt=STTConfig(model="medium", language="en"),
        translation=TranslationConfig(model="claude-haiku-4-5"),
    )


async def test_orchestrator_routes_transcript_to_pipeline(app_config, tmp_path):
    (tmp_path / "translation_system_es.txt").write_text("Translate to Spanish.")

    mock_capture = MagicMock(start=MagicMock(), stop=MagicMock())
    mock_stt = MagicMock(transcribe=AsyncMock(return_value="Hello world"))
    mock_pipeline = MagicMock(
        start=MagicMock(), stop=MagicMock(), process=AsyncMock()
    )

    async def fake_chunker_process(in_q, out_q):
        await out_q.put(MagicMock())  # one audio chunk

    mock_chunker = MagicMock(process=fake_chunker_process)

    with patch("trbc.pipeline.orchestrator.AudioCapture", return_value=mock_capture), \
         patch("trbc.pipeline.orchestrator.VADAwareChunker", return_value=mock_chunker), \
         patch("trbc.pipeline.orchestrator.STTEngine", return_value=mock_stt), \
         patch("trbc.pipeline.orchestrator.LanguagePipeline", return_value=mock_pipeline):
        orch = Orchestrator(app_config, prompts_dir=tmp_path)
        await orch.run()

    mock_pipeline.process.assert_called_once_with("Hello world")
    mock_capture.stop.assert_called_once()
    mock_pipeline.stop.assert_called_once()


async def test_orchestrator_skips_empty_transcript(app_config, tmp_path):
    (tmp_path / "translation_system_es.txt").write_text("Translate to Spanish.")

    mock_capture = MagicMock(start=MagicMock(), stop=MagicMock())
    mock_stt = MagicMock(transcribe=AsyncMock(return_value=""))
    mock_pipeline = MagicMock(
        start=MagicMock(), stop=MagicMock(), process=AsyncMock()
    )

    async def fake_chunker_process(in_q, out_q):
        await out_q.put(MagicMock())

    mock_chunker = MagicMock(process=fake_chunker_process)

    with patch("trbc.pipeline.orchestrator.AudioCapture", return_value=mock_capture), \
         patch("trbc.pipeline.orchestrator.VADAwareChunker", return_value=mock_chunker), \
         patch("trbc.pipeline.orchestrator.STTEngine", return_value=mock_stt), \
         patch("trbc.pipeline.orchestrator.LanguagePipeline", return_value=mock_pipeline):
        orch = Orchestrator(app_config, prompts_dir=tmp_path)
        await orch.run()

    mock_pipeline.process.assert_not_called()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/unit/pipeline/test_orchestrator.py -v
```
Expected: `ModuleNotFoundError: No module named 'trbc.pipeline.orchestrator'`

- [ ] **Step 3: Implement Orchestrator**

`src/trbc/pipeline/orchestrator.py`:
```python
import asyncio
import logging
from pathlib import Path
from trbc.config import AppConfig
from trbc.audio.capture import AudioCapture
from trbc.audio.chunker import VADAwareChunker
from trbc.stt.engine import STTEngine
from trbc.pipeline.language_pipeline import LanguagePipeline

logger = logging.getLogger(__name__)


class Orchestrator:
    def __init__(self, config: AppConfig, prompts_dir: Path = Path("prompts")):
        self._config = config
        self._raw_q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._chunked_q: asyncio.Queue = asyncio.Queue(maxsize=20)

        self._capture = AudioCapture(config.audio, self._raw_q)
        self._chunker = VADAwareChunker(
            sample_rate=config.audio.sample_rate,
            max_duration_ms=config.audio.chunk_duration_ms,
        )
        self._stt = STTEngine(model_size=config.stt.model, language=config.stt.language)
        self._pipelines = [
            LanguagePipeline(
                lang_config=lang,
                audio_config=config.audio,
                translation_model=config.translation.model,
                prompts_dir=prompts_dir,
            )
            for lang in config.languages
            if lang.enabled
        ]

    async def run(self) -> None:
        for pipeline in self._pipelines:
            pipeline.start()
        self._capture.start()
        try:
            await asyncio.gather(
                self._chunker_wrapper(),
                self._stt_loop(),
            )
        finally:
            self._capture.stop()
            for pipeline in self._pipelines:
                pipeline.stop()

    async def _chunker_wrapper(self) -> None:
        await self._chunker.process(self._raw_q, self._chunked_q)
        await self._chunked_q.put(None)  # signal _stt_loop to exit

    async def _stt_loop(self) -> None:
        while True:
            chunk = await self._chunked_q.get()
            if chunk is None:
                break
            transcript = await self._stt.transcribe(chunk)
            if transcript.strip():
                await asyncio.gather(*[p.process(transcript) for p in self._pipelines])
```

- [ ] **Step 4: Create __main__.py**

`src/trbc/__main__.py`:
```python
import asyncio
import logging
from trbc.config import load_config
from trbc.pipeline.orchestrator import Orchestrator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)


def main() -> None:
    config = load_config()
    orch = Orchestrator(config)
    enabled = [l.name for l in config.languages if l.enabled]
    print(f"TRBC Translator — env: {config.environment}, languages: {enabled}")
    print("Press Ctrl+C to stop.")
    try:
        asyncio.run(orch.run())
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Run test to verify it passes**

```bash
pytest tests/unit/pipeline/test_orchestrator.py -v
```
Expected: 2 tests PASSED

- [ ] **Step 6: Run full unit suite**

```bash
pytest tests/unit/ -v
```
Expected: all tests PASSED

- [ ] **Step 7: Commit**

```bash
git add src/trbc/pipeline/orchestrator.py src/trbc/__main__.py tests/unit/pipeline/test_orchestrator.py
git commit -m "feat: Orchestrator asyncio event loop and __main__ entry point"
```

---

### Task 11: Integration Tests

**Files:**
- Create: `tests/fixtures/generate_fixture.py`
- Create: `tests/integration/test_pipeline.py`

- [ ] **Step 1: Create and run the WAV fixture generator**

`tests/fixtures/generate_fixture.py`:
```python
"""Run once to generate sample_english.wav. Not part of the test suite."""
import numpy as np
import wave
from pathlib import Path


def generate_sine_wav(path: Path, duration_s: float = 2.0, freq: float = 440.0, sr: int = 16000) -> None:
    t = np.linspace(0, duration_s, int(sr * duration_s))
    samples = (np.sin(2 * np.pi * freq * t) * 0.3 * 32767).astype(np.int16)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())


if __name__ == "__main__":
    out = Path(__file__).parent / "sample_english.wav"
    generate_sine_wav(out)
    print(f"Created {out}")
```

Run it:
```bash
python tests/fixtures/generate_fixture.py
```
Expected: `Created tests/fixtures/sample_english.wav`

- [ ] **Step 2: Write the integration tests**

`tests/integration/test_pipeline.py`:
```python
import asyncio
import wave
import numpy as np
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

FIXTURE_WAV = Path(__file__).parent.parent / "fixtures" / "sample_english.wav"


def load_wav_as_float32(path: Path) -> np.ndarray:
    with wave.open(str(path)) as wf:
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


async def test_stt_engine_processes_wav_without_error():
    """STTEngine transcribes a WAV file and returns a string."""
    from trbc.stt.engine import STTEngine

    audio = load_wav_as_float32(FIXTURE_WAV)
    seg = MagicMock(text="test audio")
    mock_model = MagicMock()
    mock_model.transcribe.return_value = ([seg], MagicMock())

    with patch("faster_whisper.WhisperModel", return_value=mock_model):
        engine = STTEngine(model_size="medium", language="en")
        result = await engine.transcribe(audio)

    assert isinstance(result, str)


async def test_translate_and_tts_chain(tmp_path):
    """Translator + TTSEngine return correct types when chained."""
    from trbc.translation.translator import Translator
    from trbc.tts.engine import TTSEngine

    prompt = tmp_path / "system_es.txt"
    prompt.write_text("Translate to Spanish.")

    mock_tr = MagicMock()
    mock_tr.content = [MagicMock(text="Hola mundo")]

    mock_tts = MagicMock()
    mock_tts.content = b"\x00\x01" * 200

    with patch("anthropic.AsyncAnthropic") as mock_ant, \
         patch("openai.AsyncOpenAI") as mock_oai:
        mock_ant.return_value.messages.create = AsyncMock(return_value=mock_tr)
        mock_oai.return_value.audio.speech.create = AsyncMock(return_value=mock_tts)

        translator = Translator(model="claude-haiku-4-5", system_prompt_path=prompt)
        tts = TTSEngine(voice="nova")

        translated = await translator.translate("Hello world")
        audio_bytes = await tts.synthesize(translated)

    assert translated == "Hola mundo"
    assert isinstance(audio_bytes, bytes)
    assert len(audio_bytes) > 0
```

- [ ] **Step 3: Run integration tests**

```bash
pytest tests/integration/ -v
```
Expected: 2 tests PASSED

- [ ] **Step 4: Run the complete test suite**

```bash
pytest tests/ -v
```
Expected: all tests PASSED, no failures

- [ ] **Step 5: Commit**

```bash
git add tests/fixtures/ tests/integration/
git commit -m "test: integration tests and WAV fixture generator"
```

---

### Task 12: Latency Benchmark

**Files:**
- Create: `scripts/bench_latency.py`

Requires real API keys and a downloaded faster-whisper model. The model is downloaded to `~/.cache/huggingface/hub/` on first use.

- [ ] **Step 1: Create benchmark script**

`scripts/bench_latency.py`:
```python
"""
Measures per-stage latency through the STT → translate → TTS pipeline.
Requires ANTHROPIC_API_KEY and OPENAI_API_KEY in environment or .env file.
The faster-whisper model is downloaded on first run (~500MB for medium).

Usage:
    python scripts/bench_latency.py
    python scripts/bench_latency.py path/to/audio.wav
"""
import asyncio
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from trbc.config import load_config
from trbc.stt.engine import STTEngine
from trbc.translation.translator import Translator
from trbc.tts.engine import TTSEngine


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as wf:
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


async def bench(wav_path: Path) -> None:
    config = load_config()
    lang = next(l for l in config.languages if l.enabled)
    prompt_path = Path("prompts") / f"translation_system_{lang.code}.txt"

    print(f"Loading STT model ({config.stt.model}) — first run downloads ~500MB ...")
    stt = STTEngine(model_size=config.stt.model, language=config.stt.language)
    translator = Translator(model=config.translation.model, system_prompt_path=prompt_path)
    tts = TTSEngine(voice=lang.tts_voice)

    audio = load_wav(wav_path)
    print(f"Audio: {len(audio) / 16000:.1f}s at 16kHz\n")

    t0 = time.perf_counter()
    transcript = await stt.transcribe(audio)
    t1 = time.perf_counter()
    print(f"STT:         {(t1 - t0) * 1000:.0f}ms  →  \"{transcript}\"")

    t2 = time.perf_counter()
    translated = await translator.translate(transcript)
    t3 = time.perf_counter()
    print(f"Translation: {(t3 - t2) * 1000:.0f}ms  →  \"{translated}\"")

    t4 = time.perf_counter()
    audio_out = await tts.synthesize(translated)
    t5 = time.perf_counter()
    print(f"TTS:         {(t5 - t4) * 1000:.0f}ms  →  {len(audio_out):,} bytes")

    print(f"\nTotal end-to-end: {(t5 - t0) * 1000:.0f}ms")


if __name__ == "__main__":
    wav = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("tests/fixtures/sample_english.wav")
    asyncio.run(bench(wav))
```

- [ ] **Step 2: Verify script is importable (syntax check)**

```bash
python -c "import ast; ast.parse(open('scripts/bench_latency.py').read()); print('OK')"
```
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add scripts/bench_latency.py
git commit -m "feat: latency benchmark script for STT → translate → TTS"
```

---

## Spec Coverage Checklist

- AudioCapture (sounddevice, 20ms blocks) → Task 3 ✓
- VADAwareChunker (webrtcvad, silence detection, max duration) → Task 4 ✓
- STTEngine (faster-whisper, ThreadPoolExecutor, CPU compute_type=int8) → Task 5 ✓
- Translator (Claude Haiku 4.5, Anthropic SDK, stable system prompt) → Task 6 ✓
- TTSEngine (OpenAI tts-1, PCM output, 24kHz) → Task 7 ✓
- AudioOutput (sounddevice, int16→float32, channel mapping) → Task 8 ✓
- LanguagePipeline (translate→TTS→output, error isolation) → Task 9 ✓
- Orchestrator (asyncio.gather fan-out, _chunker_wrapper sentinel) → Task 10 ✓
- Entry point (`python -m trbc`) → Task 10 ✓
- config.yaml + typed dataclasses → Tasks 1 + 2 ✓
- prompts/translation_system_es.txt → Task 1 ✓
- Integration tests → Task 11 ✓
- Latency benchmark → Task 12 ✓
- OperatorUI / WebListener → Phase 2 (not in scope here) ✓
