"""Pure helpers shared by __main__ wiring and the SIGHUP reconfigure path."""


def resolve_channels(enabled_languages, channel_map: dict) -> list[tuple[str, int]]:
    """Assign each enabled language an output channel: its mapped channel, or its index
    as a fallback when unmapped."""
    out = []
    for i, lang in enumerate(enabled_languages):
        out.append((lang.code, channel_map.get(lang.code, i)))
    return out


def apply_devices(capture, outputs, input_device, output_device) -> None:
    """Point the capture and every output (AudioOutput or OutputMixer) at the freshly
    configured device names. Caller triggers the coordinated reconnect afterwards."""
    capture._config.input_device = input_device
    for out in outputs:
        out._device = output_device
