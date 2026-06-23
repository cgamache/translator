from unittest.mock import patch
from trbc.audio.mixer import OutputMixer


def _open_with(num_channels, fill_all, max_ch):
    m = OutputMixer(num_channels=num_channels, device="X", sample_rate=22050,
                    fill_all=fill_all)
    with patch("trbc.audio.devices.find_output_device", return_value=3), \
         patch("sounddevice.query_devices", return_value={
             "default_samplerate": 22050, "max_output_channels": max_ch}), \
         patch("sounddevice.OutputStream") as mock_cls:
        m._open()
    return m, mock_cls


def test_fill_all_opens_all_device_channels():
    # A device whose only routing is "all": num_channels collapses to 1, but the
    # stream must still open at the device's full channel count so "all" reaches
    # every channel (e.g. both ears of stereo headphones).
    m, mock_cls = _open_with(num_channels=1, fill_all=True, max_ch=2)
    assert mock_cls.call_args.kwargs["channels"] == 2
    assert m._stream_channels == 2


def test_without_fill_all_opens_requested_channels():
    m, mock_cls = _open_with(num_channels=1, fill_all=False, max_ch=2)
    assert mock_cls.call_args.kwargs["channels"] == 1
    assert m._stream_channels == 1


def test_numbered_group_still_opens_min_when_no_all():
    # 2 numbered channels on a 8ch device, no "all" → open exactly 2.
    m, mock_cls = _open_with(num_channels=2, fill_all=False, max_ch=8)
    assert mock_cls.call_args.kwargs["channels"] == 2
