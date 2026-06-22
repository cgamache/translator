# tests/unit/pipeline/test_runtime.py
from dataclasses import dataclass
from trbc.audio.runtime import resolve_outputs, apply_devices


@dataclass
class L:
    code: str
    output_device: str
    output_channel: object


def test_resolve_outputs_groups_by_device():
    langs = [
        L("es", "BlackHole 16ch", 0),
        L("fr", "USB", "all"),
        L("zh", "BlackHole 16ch", 1),
    ]
    groups = resolve_outputs(langs)
    # device -> list of (code, channel)
    assert groups["BlackHole 16ch"] == [("es", 0), ("zh", 1)]
    assert groups["USB"] == [("fr", "all")]


class _Cfg:
    def __init__(self):
        self.input_device = None


class _Cap:
    def __init__(self):
        self._config = _Cfg()


class _Out:
    def __init__(self, dev):
        self._device = dev


def test_apply_devices_sets_input_and_each_output():
    cap = _Cap()
    outs = [_Out("old"), _Out("old")]
    apply_devices(cap, outs, "NewMic", ["DevA", "DevB"])
    assert cap._config.input_device == "NewMic"
    assert [o._device for o in outs] == ["DevA", "DevB"]
