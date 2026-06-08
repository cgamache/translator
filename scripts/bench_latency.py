"""Latency benchmark: measures STT, translation, and TTS stage timings.

Requirements:
  - ANTHROPIC_API_KEY set in environment or .env
  - OPENAI_API_KEY set in environment or .env
  - faster-whisper model downloaded (STTEngine downloads on first use)

Usage:
  make bench
  # or
  .venv/bin/python scripts/bench_latency.py [--model tiny] [--runs 3]
"""
import argparse
import asyncio
import os
import time
from pathlib import Path

import numpy as np
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")


def _check_keys() -> None:
    missing = [k for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY") if not os.getenv(k)]
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}\nSet them in .env or export them before running.")


def _synthetic_speech(duration_s: float = 2.0, sample_rate: int = 16000) -> np.ndarray:
    """440 Hz sine wave at 0.3 amplitude — simple speech-length audio fixture."""
    t = np.linspace(0, duration_s, int(sample_rate * duration_s), dtype=np.float32)
    return (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


async def _run_benchmark(model_size: str, runs: int) -> None:
    from trbc.stt.engine import STTEngine
    from trbc.translation.translator import Translator
    from trbc.tts.engine import TTSEngine

    print(f"\nLoading STTEngine (model={model_size}) — may download on first run...")
    stt = STTEngine(model_size=model_size, language="en")

    translator = Translator(target_language="Spanish")
    tts = TTSEngine(voice="nova")

    audio = _synthetic_speech()

    stt_times, trans_times, tts_times, total_times = [], [], [], []

    for i in range(runs):
        print(f"\n--- Run {i + 1}/{runs} ---")
        t0 = time.perf_counter()

        t1 = time.perf_counter()
        text = await stt.transcribe(audio)
        t2 = time.perf_counter()
        stt_ms = (t2 - t1) * 1000
        print(f"  STT  ({stt_ms:6.0f} ms): {text!r}")

        if not text.strip():
            print("  [skipping empty transcription]")
            continue

        t3 = time.perf_counter()
        translation = await translator.translate(text)
        t4 = time.perf_counter()
        trans_ms = (t4 - t3) * 1000
        print(f"  Trans({trans_ms:6.0f} ms): {translation!r}")

        t5 = time.perf_counter()
        pcm = await tts.synthesize(translation)
        t6 = time.perf_counter()
        tts_ms = (t6 - t5) * 1000
        total_ms = (t6 - t0) * 1000
        print(f"  TTS  ({tts_ms:6.0f} ms): {len(pcm)} bytes PCM")
        print(f"  Total latency: {total_ms:.0f} ms")

        stt_times.append(stt_ms)
        trans_times.append(trans_ms)
        tts_times.append(tts_ms)
        total_times.append(total_ms)

    stt.shutdown()

    if not total_times:
        print("\nNo completed runs (all transcriptions were empty).")
        return

    def _stats(label: str, values: list[float]) -> None:
        print(f"  {label:8s}  min={min(values):6.0f}  avg={sum(values)/len(values):6.0f}  max={max(values):6.0f} ms")

    print(f"\n=== Summary ({len(total_times)} runs) ===")
    _stats("STT", stt_times)
    _stats("Translate", trans_times)
    _stats("TTS", tts_times)
    _stats("Total", total_times)
    target_ms = 5000
    avg_total = sum(total_times) / len(total_times)
    status = "✓ within target" if avg_total <= target_ms else f"✗ over target ({target_ms} ms)"
    print(f"\n  Average total: {avg_total:.0f} ms  — {status}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="tiny", help="faster-whisper model size (default: tiny for speed)")
    parser.add_argument("--runs", type=int, default=3, help="number of benchmark runs")
    args = parser.parse_args()

    _check_keys()
    asyncio.run(_run_benchmark(args.model, args.runs))


if __name__ == "__main__":
    main()
