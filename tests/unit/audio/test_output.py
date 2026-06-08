import numpy as np
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from trbc.audio.output import AudioOutput


async def test_int16_pcm_converted_to_normalized_float32():
    """play() should normalize int16 range to float32 [-1.0, 1.0]."""
    # int16 max = 32767 → ~1.0; int16 min = -32768 → -1.0
    samples_int16 = np.array([32767, -32768, 0], dtype=np.int16)
    pcm_bytes = samples_int16.tobytes()

    captured = {}
    with patch("sounddevice.play") as mock_play:
        mock_play.side_effect = lambda arr, **kw: captured.update({"arr": arr})
        output = AudioOutput()
        await output.play(pcm_bytes)

    arr = captured["arr"]
    assert arr.dtype == np.float32
    assert arr[0] == pytest.approx(32767 / 32768, abs=1e-4)
    assert arr[1] == pytest.approx(-1.0, abs=1e-4)
    assert arr[2] == pytest.approx(0.0, abs=1e-4)


async def test_play_routes_mono_to_correct_channel_in_multichannel_output():
    """play() should zero-fill other channels and route audio to channel index."""
    samples_int16 = np.array([16384, -16384], dtype=np.int16)
    pcm_bytes = samples_int16.tobytes()

    captured = {}
    with patch("sounddevice.play") as mock_play:
        mock_play.side_effect = lambda arr, **kw: captured.update({"arr": arr})
        output = AudioOutput(channel=1, num_channels=2)
        await output.play(pcm_bytes)

    arr = captured["arr"]
    assert arr.shape == (2, 2)
    assert arr[:, 0].tolist() == pytest.approx([0.0, 0.0])
    assert arr[0, 1] == pytest.approx(16384 / 32768, abs=1e-4)
    assert arr[1, 1] == pytest.approx(-16384 / 32768, abs=1e-4)


async def test_play_uses_24khz_sample_rate():
    """play() must pass samplerate=24000 to sounddevice to match TTS PCM output."""
    pcm_bytes = np.zeros(100, dtype=np.int16).tobytes()
    with patch("sounddevice.play") as mock_play:
        await AudioOutput().play(pcm_bytes)
    _, kwargs = mock_play.call_args
    assert kwargs["samplerate"] == 24000
