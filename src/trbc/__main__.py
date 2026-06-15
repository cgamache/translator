import argparse
import asyncio
import logging
import signal
from pathlib import Path

from trbc.audio.capture import AudioCapture
from trbc.audio.chunker import VADAwareChunker
from trbc.audio.mixer import OutputMixer, MixerChannel
from trbc.audio.output import AudioOutput
from trbc.audio.runtime import resolve_channels, apply_devices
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
    transcript = TranscriptWriter() if transcripts else None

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
    channels = resolve_channels(enabled_languages, config.audio.output_channel_map)
    multi = len(enabled_languages) > 1

    mixer = None
    if multi:
        num_channels = max((ch for _, ch in channels), default=0) + 1
        # All Piper "medium" voices are 22050 Hz; the mixer resamples to the device rate.
        mixer = OutputMixer(num_channels=num_channels,
                            device=config.audio.output_device, sample_rate=22050)

    pipelines = []
    outputs = []
    for (code, channel), lang in zip(channels, enabled_languages):
        translator = Translator(target_language=lang.name, model=config.translation.model)
        tts = TTSEngine(voice=lang.tts_voice)
        if multi:
            output = MixerChannel(mixer, channel)
        else:
            output = AudioOutput(channel=channel, num_channels=1,
                                 device=config.audio.output_device,
                                 sample_rate=tts.SAMPLE_RATE)
        outputs.append(output)
        pipelines.append(
            LanguagePipeline(translator, tts, output, transcript=transcript, lang_code=code))

    orchestrator = Orchestrator(capture, chunker, stt, pipelines, transcript=transcript)

    loop = asyncio.get_running_loop()
    stop = loop.create_future()
    loop.add_signal_handler(signal.SIGINT, stop.set_result, None)
    loop.add_signal_handler(signal.SIGTERM, stop.set_result, None)

    def _on_sighup() -> None:
        # Re-read device names + channel map from config and reconnect WITHOUT a model
        # reload. Translation-set changes (which languages) apply on next Start.
        fresh = load_config(Path("config.yaml"))
        apply_devices(capture, outputs,
                      fresh.audio.input_device, fresh.audio.output_device)
        orchestrator._reset_audio()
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
