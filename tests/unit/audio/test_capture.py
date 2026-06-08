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
