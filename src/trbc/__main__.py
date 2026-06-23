import argparse
import asyncio
import logging
import signal
from pathlib import Path

from trbc.audio.capture import AudioCapture
from trbc.audio.chunker import VADAwareChunker
from trbc.audio.mixer import OutputMixer, MixerChannel
from trbc.audio.runtime import resolve_outputs, apply_devices
from trbc.config import load_config
from trbc.pipeline.language_pipeline import LanguagePipeline
from trbc.pipeline.orchestrator import Orchestrator
from trbc.stt.engine import STTEngine
from trbc.transcript import TranscriptWriter
from trbc.translation.translator import Translator
from trbc.tts.engine import TTSEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# Quiet the noisy third-party loggers so the pipeline's own lines (STT recognized,
# Claude translate IN/OUT, Piper TTS) are readable and meta-leakage is easy to spot.
for _noisy in ("httpx", "faster_whisper", "huggingface_hub", "piper", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


async def main(transcripts: bool = False) -> None:
    config = load_config(Path("config.yaml"))

    # Optional: append recognized English and each translation to text files.
    # The configured folder is created here (on start) — not when the path is set.
    transcript = (TranscriptWriter(str(Path(config.transcripts_dir).expanduser()))
                  if transcripts else None)

    # ~5s of 20ms mic frames. Big enough to absorb a burst of buffered frames when
    # the source resumes after a silence (the old 1s buffer overflowed there and
    # dropped input). STT drains far faster than real time, so it empties quickly.
    capture = AudioCapture(config.audio, asyncio.Queue(maxsize=250))
    chunker = VADAwareChunker(
        sample_rate=config.audio.sample_rate,
        max_duration_ms=config.audio.chunk_duration_ms,
        silence_duration_ms=config.audio.silence_duration_ms,
        aggressiveness=config.audio.vad_aggressiveness,
    )
    stt = STTEngine(model_size=config.stt.model, language=config.stt.language)

    enabled_languages = [lang for lang in config.languages if lang.enabled]
    groups = resolve_outputs(enabled_languages)

    # One OutputMixer per distinct output device; each language is a MixerChannel.
    mixers = {}
    for device, members in groups.items():
        numbered = [ch for _, ch in members if ch != "all"]
        num_channels = (max(numbered) + 1) if numbered else 1
        has_all = any(ch == "all" for _, ch in members)
        mixers[device] = OutputMixer(num_channels=num_channels, device=device,
                                     sample_rate=22050, fill_all=has_all)

    pipelines = []
    outputs = []
    output_devices = []  # aligned with outputs; the devices to reconnect on SIGHUP
    for lang in enabled_languages:
        translator = Translator(target_language=lang.name, model=config.translation.model)
        tts = TTSEngine(voice=lang.tts_voice, speed=lang.tts_speed)
        output = MixerChannel(mixers[lang.output_device], lang.output_channel)
        outputs.append(output)
        output_devices.append(lang.output_device)
        pipelines.append(LanguagePipeline(
            translator, tts, output, transcript=transcript, lang_code=lang.code))

    orchestrator = Orchestrator(capture, chunker, stt, pipelines, transcript=transcript)

    loop = asyncio.get_running_loop()
    stop = loop.create_future()
    loop.add_signal_handler(signal.SIGINT, stop.set_result, None)
    loop.add_signal_handler(signal.SIGTERM, stop.set_result, None)

    def _on_sighup() -> None:
        # Transient reconnect only: re-point capture + every output at the SAME
        # devices this run started with, then reset audio (no model reload). All
        # configuration changes — devices, channels, and the translation set —
        # apply on the next Start, so the Start-time device list is authoritative
        # here and stays aligned with `outputs`.
        apply_devices(capture, outputs, config.audio.input_device, output_devices)
        orchestrator.reset_audio()
        logger.info("SIGHUP: reconnected audio to configured devices")

    loop.add_signal_handler(signal.SIGHUP, _on_sighup)

    # Prime Claude + OpenAI connections (and any cold-start) before listening, so
    # the first real sentence isn't slow.
    logger.info("Warming up...")
    await asyncio.gather(*(p.warmup() for p in pipelines), return_exceptions=True)

    run_task = asyncio.create_task(orchestrator.run())

    logger.info("Translator running — press Ctrl+C to stop")
    try:
        await asyncio.wait([run_task, stop], return_when=asyncio.FIRST_COMPLETED)
    finally:
        run_task.cancel()
        try:
            await run_task
        except asyncio.CancelledError:
            pass
        logger.info("Stopped")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="trbc")
    parser.add_argument(
        "--transcripts",
        action="store_true",
        help="Append recognized English to transcripts/english.txt and each "
        "translation to transcripts/<lang>.txt for examination.",
    )
    args = parser.parse_args()
    asyncio.run(main(transcripts=args.transcripts))
