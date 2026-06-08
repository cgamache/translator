import asyncio
import logging
import signal
from pathlib import Path

from trbc.audio.capture import AudioCapture
from trbc.audio.chunker import VADAwareChunker
from trbc.audio.output import AudioOutput
from trbc.config import load_config
from trbc.pipeline.language_pipeline import LanguagePipeline
from trbc.pipeline.orchestrator import Orchestrator
from trbc.stt.engine import STTEngine
from trbc.translation.translator import Translator
from trbc.tts.engine import TTSEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


async def main() -> None:
    config = load_config(Path("config.yaml"))

    capture_queue: asyncio.Queue = asyncio.Queue(maxsize=50)
    capture = AudioCapture(config.audio, capture_queue)
    chunker = VADAwareChunker(
        sample_rate=config.audio.sample_rate,
        max_duration_ms=config.audio.chunk_duration_ms,
    )
    stt = STTEngine(model=config.stt.model, language=config.stt.language)

    enabled_languages = [lang for lang in config.languages if lang.enabled]
    num_channels = len(enabled_languages)

    pipelines = []
    for i, lang in enumerate(enabled_languages):
        channel = config.audio.output_channel_map.get(lang.code, i)
        translator = Translator(target_language=lang.name, model=config.translation.model)
        tts = TTSEngine(voice=lang.tts_voice)
        output = AudioOutput(
            channel=channel,
            num_channels=num_channels,
            device=config.audio.output_device,
        )
        pipelines.append(LanguagePipeline(translator, tts, output))

    orchestrator = Orchestrator(capture, chunker, stt, pipelines)

    loop = asyncio.get_running_loop()
    stop = loop.create_future()
    loop.add_signal_handler(signal.SIGINT, stop.set_result, None)
    loop.add_signal_handler(signal.SIGTERM, stop.set_result, None)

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
    asyncio.run(main())
