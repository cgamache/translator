import numpy as np
import pytest
from unittest.mock import MagicMock, patch

from trbc.audio.output import AudioOutput


def _caps(rate=48000, max_ch=2):
    """Patch query_devices to report a device with the given native format."""
    return patch("sounddevice.query_devices", return_value={
        "default_samplerate": rate, "max_output_channels": max_ch,
    })


def _written(mock_stream_cls):
    return mock_stream_cls.return_value.write.call_args.args[0]


async def test_opens_at_device_rate_and_resamples():
    # Source is 22050; device is 48000 → must open at 48000 and upsample to it.
    pcm = np.full(480, 16384, dtype=np.int16).tobytes()
    with _caps(rate=48000, max_ch=2), patch("sounddevice.OutputStream") as mock_cls:
        await AudioOutput(sample_rate=22050).play(pcm)

    assert mock_cls.call_args.kwargs["samplerate"] == 48000
    frames = _written(mock_cls)
    assert frames.dtype == np.float32
    assert frames.shape[0] > 480  # upsampled 22050 -> 48000
    assert frames[frames.shape[0] // 2, 0] == pytest.approx(16384 / 32768, abs=1e-3)


async def test_mono_duplicated_across_device_channels():
    pcm = np.full(480, 16384, dtype=np.int16).tobytes()
    with _caps(rate=22050, max_ch=2), patch("sounddevice.OutputStream") as mock_cls:
        await AudioOutput(num_channels=1, sample_rate=22050).play(pcm)

    frames = _written(mock_cls)
    assert frames.shape[1] == 2
    mid = frames.shape[0] // 2
    assert frames[mid, 0] == pytest.approx(frames[mid, 1])  # same in both channels


async def test_multichannel_routing_preserved():
    pcm = np.full(480, 16384, dtype=np.int16).tobytes()
    with _caps(rate=22050, max_ch=4), patch("sounddevice.OutputStream") as mock_cls:
        await AudioOutput(channel=1, num_channels=2, sample_rate=22050).play(pcm)

    frames = _written(mock_cls)
    assert frames.shape[1] == 2
    assert frames[:, 0].tolist() == pytest.approx([0.0] * frames.shape[0])  # other channel silent
    assert frames[frames.shape[0] // 2, 1] == pytest.approx(16384 / 32768, abs=1e-3)


async def test_strict_never_substitutes_an_offline_device():
    # Configured device is offline (not in the enumeration). It must NOT fall back to
    # any other device — it drops audio and marks itself down.
    pcm = np.zeros(480, dtype=np.int16).tobytes()

    def fake_query(device=None, kind=None):
        if device is None and kind is None:  # enumeration: configured device absent
            return [{"name": "Built-in", "max_input_channels": 1, "max_output_channels": 2}]
        return {"default_samplerate": 48000, "max_output_channels": 2}

    with patch("sounddevice.query_devices", side_effect=fake_query), \
         patch("sounddevice.OutputStream") as mock_cls:
        out = AudioOutput(device="AirPods", sample_rate=22050)
        await out.play(pcm)  # AirPods offline

    assert mock_cls.call_count == 0  # never opened ANY device — no substitution
    assert out.is_down() is True


async def test_no_device_backs_off_and_drops_without_raising():
    pcm = np.zeros(480, dtype=np.int16).tobytes()
    with _caps(), patch("sounddevice.OutputStream", side_effect=RuntimeError("no device")) as mock_cls:
        out = AudioOutput(sample_rate=22050)  # default device, but open fails
        await out.play(pcm)              # must not raise
        first_attempts = mock_cls.call_count
        await out.play(pcm)              # within backoff window — should not retry
    assert out._stream is None
    assert out.is_down() is True
    assert mock_cls.call_count == first_attempts  # backed off, no new open attempts


async def test_stream_reused_across_clips():
    pcm = np.zeros(480, dtype=np.int16).tobytes()
    with _caps(), patch("sounddevice.OutputStream") as mock_cls:
        out = AudioOutput(sample_rate=22050)
        await out.play(pcm)
        await out.play(pcm)
    assert mock_cls.call_count == 1  # opened once, reused
    assert mock_cls.return_value.write.call_count == 2


async def test_recovers_from_write_error():
    pcm = np.zeros(480, dtype=np.int16).tobytes()
    with _caps(), patch("sounddevice.OutputStream") as mock_cls:
        mock_cls.return_value.write.side_effect = RuntimeError("device changed")
        out = AudioOutput(sample_rate=22050)
        await out.play(pcm)  # must not raise
        assert out._stream is None  # reset for reopen after the backoff
