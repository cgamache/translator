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
        sample_rate=16000,
        chunk_duration_ms=3000,
    )


def test_find_device_by_name(audio_config):
    mock_devices = [
        {"name": "Built-in Microphone", "max_input_channels": 1},
        {"name": "Test Mic Device", "max_input_channels": 2},
    ]
    with patch("sounddevice.query_devices", return_value=mock_devices):
        capture = AudioCapture(audio_config, asyncio.Queue())
        assert capture._find_device("Test Mic") == 1


def test_find_device_ignores_output_only_devices(audio_config):
    # A name match that is output-only (0 input channels) must NOT be selected.
    mock_devices = [
        {"name": "Test Speakers", "max_input_channels": 0},
        {"name": "Test Mic", "max_input_channels": 1},
    ]
    with patch("sounddevice.query_devices", return_value=mock_devices):
        capture = AudioCapture(audio_config, asyncio.Queue())
        assert capture._find_device("Test") == 1  # skips the output-only match


def test_find_device_by_index(audio_config):
    capture = AudioCapture(audio_config, asyncio.Queue())
    assert capture._find_device(2) == 2


def test_find_device_raises_on_unknown_name(audio_config):
    mock_devices = [{"name": "Built-in Microphone", "max_input_channels": 1}]
    with patch("sounddevice.query_devices", return_value=mock_devices):
        capture = AudioCapture(audio_config, asyncio.Queue())
        with pytest.raises(ValueError, match="not found"):
            capture._find_device("Nonexistent Device")


async def test_callback_puts_flattened_audio_on_queue(audio_config):
    queue = asyncio.Queue()
    capture = AudioCapture(audio_config, queue)
    capture._loop = asyncio.get_running_loop()
    fake_audio = np.ones((320, 1), dtype=np.float32)
    capture._callback(fake_audio, 320, None, None)
    await asyncio.sleep(0)  # let call_soon_threadsafe deliver the frame
    assert not queue.empty()
    result = queue.get_nowait()
    np.testing.assert_array_equal(result, np.ones(320, dtype=np.float32))


async def test_callback_updates_liveness(audio_config):
    capture = AudioCapture(audio_config, asyncio.Queue())
    capture._loop = asyncio.get_running_loop()
    capture._callback(np.ones((320, 1), dtype=np.float32), 320, None, None)
    assert capture.seconds_since_audio() < 0.5  # liveness updated by the callback


def test_full_queue_drops_oldest_to_keep_newest(audio_config):
    # When the consumer falls behind, the buffer must hold the most RECENT audio
    # (drop oldest), not get stuck replaying the oldest frames.
    queue = asyncio.Queue(maxsize=2)
    capture = AudioCapture(audio_config, queue)
    for i in range(5):
        capture._put_frame(np.full(2, i, dtype=np.float32))

    remaining = [queue.get_nowait().tolist() for _ in range(queue.qsize())]
    assert remaining == [[3, 3], [4, 4]]  # newest two kept, oldest discarded


def _multi_channel_config(channel, **kw):
    return AudioConfig(input_device="Aggregate", sample_rate=16000,
                       input_channel=channel, **kw)


async def test_start_opens_selected_channel_plus_one():
    cfg = _multi_channel_config(4)

    def fake_query(device=None, kind=None):
        info = {"name": "Aggregate", "max_input_channels": 8}
        return [info] if device is None else info

    with patch("sounddevice.query_devices", side_effect=fake_query), \
         patch("sounddevice.InputStream") as Stream:
        cap = AudioCapture(cfg, asyncio.Queue())
        cap.start()
    assert cap._channel == 4
    assert Stream.call_args.kwargs["channels"] == 5  # open channels 0..4


async def test_start_clamps_out_of_range_channel_to_zero():
    cfg = _multi_channel_config(5)

    def fake_query(device=None, kind=None):
        info = {"name": "Aggregate", "max_input_channels": 2}
        return [info] if device is None else info

    with patch("sounddevice.query_devices", side_effect=fake_query), \
         patch("sounddevice.InputStream") as Stream:
        cap = AudioCapture(cfg, asyncio.Queue())
        cap.start()
    assert cap._channel == 0
    assert Stream.call_args.kwargs["channels"] == 1


async def test_callback_emits_only_the_selected_channel():
    cfg = _multi_channel_config(2)
    queue = asyncio.Queue()
    cap = AudioCapture(cfg, queue)
    cap._loop = asyncio.get_running_loop()
    block = np.zeros((4, 3), dtype=np.float32)
    block[:, 2] = 7.0  # only channel 2 carries signal
    cap._callback(block, 4, None, None)
    await asyncio.sleep(0)
    np.testing.assert_array_equal(queue.get_nowait(),
                                  np.full(4, 7.0, dtype=np.float32))
