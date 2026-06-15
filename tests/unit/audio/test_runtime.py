from types import SimpleNamespace
from trbc.audio.runtime import resolve_channels, apply_devices


def test_resolve_channels_uses_channel_map():
    langs = [SimpleNamespace(code="es"), SimpleNamespace(code="fr")]
    assert resolve_channels(langs, {"es": 0, "fr": 1}) == [("es", 0), ("fr", 1)]


def test_resolve_channels_falls_back_to_index_when_unmapped():
    langs = [SimpleNamespace(code="es"), SimpleNamespace(code="fr")]
    assert resolve_channels(langs, {"es": 5}) == [("es", 5), ("fr", 1)]


def test_apply_devices_updates_capture_and_outputs():
    capture = SimpleNamespace(_config=SimpleNamespace(input_device="old-in"))
    out_a = SimpleNamespace(_device="old-out")
    out_b = SimpleNamespace(_device="old-out")
    apply_devices(capture, [out_a, out_b], input_device="new-in", output_device="new-out")
    assert capture._config.input_device == "new-in"
    assert out_a._device == "new-out"
    assert out_b._device == "new-out"


def test_apply_devices_updates_mixer_through_mixer_channels():
    from trbc.audio.mixer import OutputMixer, MixerChannel
    capture = SimpleNamespace(_config=SimpleNamespace(input_device="old"))
    mixer = OutputMixer(num_channels=2, device="old-out", sample_rate=22050)
    outputs = [MixerChannel(mixer, 0), MixerChannel(mixer, 1)]
    apply_devices(capture, outputs, input_device="in", output_device="new-out")
    assert capture._config.input_device == "in"
    assert mixer._device == "new-out"  # the real stream-owning device is updated
