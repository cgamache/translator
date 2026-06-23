import asyncio
import numpy as np
from unittest.mock import patch
from trbc.audio.mixer import OutputMixer, MixerChannel


def _caps(rate=48000, max_ch=16):
    return patch("sounddevice.query_devices", return_value={
        "default_samplerate": rate, "max_output_channels": max_ch})


def test_callback_routes_each_clip_to_its_channel():
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    mix._stream_channels = 2
    mix._clips = [
        {"channel": 0, "samples": np.full(4, 0.5, np.float32), "pos": 0},
        {"channel": 1, "samples": np.full(4, 0.25, np.float32), "pos": 0},
    ]
    out = np.zeros((4, 2), dtype=np.float32)
    mix._callback(out, 4, None, None)
    assert np.allclose(out[:, 0], 0.5)
    assert np.allclose(out[:, 1], 0.25)


def test_callback_sums_overlapping_clips_on_same_channel():
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    mix._stream_channels = 2
    mix._clips = [
        {"channel": 0, "samples": np.full(4, 0.3, np.float32), "pos": 0},
        {"channel": 0, "samples": np.full(4, 0.2, np.float32), "pos": 0},
    ]
    out = np.zeros((4, 2), dtype=np.float32)
    mix._callback(out, 4, None, None)
    assert np.allclose(out[:, 0], 0.5)  # summed


def test_callback_drops_finished_clips():
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    mix._stream_channels = 2
    mix._clips = [{"channel": 0, "samples": np.ones(4, np.float32), "pos": 0}]
    out = np.zeros((4, 2), dtype=np.float32)
    mix._callback(out, 4, None, None)
    assert mix._clips == []


async def test_play_opens_at_device_rate_and_queues_resampled_clip():
    pcm = np.full(480, 16384, dtype=np.int16).tobytes()
    with _caps(rate=48000, max_ch=16), patch("sounddevice.OutputStream") as cls:
        mix = OutputMixer(num_channels=2, sample_rate=22050)
        await mix.play(1, pcm)
    assert cls.call_args.kwargs["samplerate"] == 48000
    assert cls.call_args.kwargs["channels"] == 2
    assert cls.call_args.kwargs["callback"] is mix._callback
    assert len(mix._clips) == 1
    assert mix._clips[0]["channel"] == 1
    assert len(mix._clips[0]["samples"]) > 480  # upsampled 22050 -> 48000


async def test_play_strict_never_substitutes_offline_device():
    pcm = np.zeros(480, dtype=np.int16).tobytes()

    def fake_query(device=None, kind=None):
        if device is None and kind is None:
            return [{"name": "Built-in", "max_input_channels": 1, "max_output_channels": 2}]
        return {"default_samplerate": 48000, "max_output_channels": 2}

    with patch("sounddevice.query_devices", side_effect=fake_query), \
         patch("sounddevice.OutputStream") as cls:
        mix = OutputMixer(num_channels=2, device="BlackHole", sample_rate=22050)
        await mix.play(0, pcm)
    assert cls.call_count == 0
    assert mix.is_down() is True


async def test_mixer_channel_play_waits_for_clip_to_finish():
    """A language must not talk over itself: MixerChannel.play returns only after the
    mixer signals the clip finished, so LanguagePipeline's playback loop won't start
    the next clip on the same channel until the current one ends. (OutputMixer.play
    stays fire-and-forget so different languages still overlap on their own channels.)"""
    pcm = np.full(480, 16384, dtype=np.int16).tobytes()
    with _caps(rate=48000, max_ch=16), patch("sounddevice.OutputStream"):
        mix = OutputMixer(num_channels=2, sample_rate=22050)
        ch = MixerChannel(mix, channel=1)
        task = asyncio.ensure_future(ch.play(pcm))
        await asyncio.sleep(0)                 # let it queue the clip and start waiting
        assert not task.done()                 # blocked: clip hasn't finished playing
        assert len(mix._clips) == 1
        # Drain the clip the way the PortAudio callback would, then let the loop run.
        out = np.zeros((len(mix._clips[0]["samples"]), 2), dtype=np.float32)
        mix._callback(out, out.shape[0], None, None)
        await asyncio.wait_for(task, timeout=1.0)
        assert mix._clips == []


def test_close_releases_waiting_clips():
    """close() must wake any MixerChannel.play awaiting completion, or the pipeline's
    playback loop would hang forever on shutdown / device loss."""
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    loop = asyncio.new_event_loop()
    try:
        done = asyncio.Event()
        # Simulate an in-flight clip awaiting completion.
        mix._clips = [{"channel": 0, "samples": np.ones(4, np.float32), "pos": 0,
                       "loop": loop, "done": done}]
        mix.close()
        loop.run_until_complete(asyncio.wait_for(done.wait(), timeout=1.0))
        assert done.is_set()
    finally:
        loop.close()


def test_close_is_idempotent():
    mix = OutputMixer(num_channels=2, sample_rate=22050)
    mix.close()
    mix.close()  # must not raise
    assert mix._stream is None
