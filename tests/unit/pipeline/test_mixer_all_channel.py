import numpy as np
from trbc.audio.mixer import OutputMixer


def _drain(mixer, frames, channels):
    out = np.zeros((frames, channels), dtype=np.float32)
    mixer._callback(out, frames, None, None)
    return out


def test_all_channel_writes_every_channel():
    m = OutputMixer(num_channels=3, device="X", sample_rate=22050)
    m._stream_channels = 3            # pretend the stream is open with 3 channels
    samples = np.ones(4, dtype=np.float32)
    with m._clips_lock:
        m._clips.append({"channel": "all", "samples": samples, "pos": 0})
    out = _drain(m, 4, 3)
    assert np.allclose(out, 1.0)      # all three channels got the clip


def test_numbered_channel_writes_one_channel():
    m = OutputMixer(num_channels=3, device="X", sample_rate=22050)
    m._stream_channels = 3
    samples = np.ones(4, dtype=np.float32)
    with m._clips_lock:
        m._clips.append({"channel": 1, "samples": samples, "pos": 0})
    out = _drain(m, 4, 3)
    assert np.allclose(out[:, 1], 1.0)
    assert np.allclose(out[:, 0], 0.0) and np.allclose(out[:, 2], 0.0)
