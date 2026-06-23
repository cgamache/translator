import numpy as np
import pytest
from unittest.mock import MagicMock, patch

from trbc.tts.engine import TTSEngine


def _int16_chunk(samples):
    c = MagicMock()
    c.audio_int16_bytes = np.array(samples, dtype=np.int16).tobytes()
    return c


async def test_synthesize_concatenates_chunk_bytes():
    with patch("trbc.tts.engine.PiperVoice") as MockVoice:
        voice = MockVoice.load.return_value
        voice.config.sample_rate = 22050
        voice.synthesize.return_value = [_int16_chunk([1, 2]), _int16_chunk([3, 4])]
        engine = TTSEngine(voice="es_MX-ald-medium", models_dir="models")
        result = await engine.synthesize("hola mundo")

    assert np.frombuffer(result, dtype=np.int16).tolist() == [1, 2, 3, 4]
    assert engine.SAMPLE_RATE == 22050


async def test_load_uses_models_dir_and_voice_name():
    with patch("trbc.tts.engine.PiperVoice") as MockVoice:
        MockVoice.load.return_value.config.sample_rate = 22050
        MockVoice.load.return_value.synthesize.return_value = []
        TTSEngine(voice="es_MX-ald-medium", models_dir="models")

    model_path = MockVoice.load.call_args.args[0]
    assert str(model_path).replace("\\", "/").endswith("models/es_MX-ald-medium.onnx")


async def test_speed_maps_to_inverse_length_scale_without_pitch_change():
    with patch("trbc.tts.engine.PiperVoice") as MockVoice:
        MockVoice.load.return_value.config.sample_rate = 22050
        MockVoice.load.return_value.synthesize.return_value = []
        TTSEngine()

    syn_config = MockVoice.load.return_value.synthesize.call_args.kwargs["syn_config"]
    assert syn_config.length_scale == pytest.approx(1.0 / TTSEngine._SPEED)


async def test_explicit_speed_overrides_default_length_scale():
    with patch("trbc.tts.engine.PiperVoice") as MockVoice:
        MockVoice.load.return_value.config.sample_rate = 22050
        MockVoice.load.return_value.synthesize.return_value = []
        TTSEngine(speed=0.8)

    syn_config = MockVoice.load.return_value.synthesize.call_args.kwargs["syn_config"]
    assert syn_config.length_scale == pytest.approx(1.0 / 0.8)
