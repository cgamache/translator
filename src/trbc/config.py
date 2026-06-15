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
    silence_duration_ms: int = 700  # silence before flushing a chunk; longer = fuller sentences
    vad_aggressiveness: int = 2  # webrtcvad 0-3; higher = more frames judged non-speech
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
        silence_duration_ms=audio_data.get("silence_duration_ms", 700),
        vad_aggressiveness=audio_data.get("vad_aggressiveness", 2),
        output_channel_map={str(k): v for k, v in (audio_data.get("output_channel_map") or {}).items()},
    )

    languages = [
        LanguageConfig(
            code=lang["code"],
            name=lang["name"],
            tts_voice=lang["tts_voice"],
            enabled=lang.get("enabled", True),
        )
        for lang in (data.get("languages") or [])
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
