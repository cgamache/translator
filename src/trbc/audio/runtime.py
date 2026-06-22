"""Pure helpers shared by __main__ wiring and the SIGHUP reconfigure path."""


def resolve_outputs(enabled_languages):
    """Group enabled languages by output device. Returns an ordered dict of
    device name -> list of (code, channel) preserving language order."""
    groups: dict[str, list] = {}
    for lang in enabled_languages:
        groups.setdefault(lang.output_device, []).append(
            (lang.code, lang.output_channel))
    return groups


def apply_devices(capture, outputs, input_device, output_devices) -> None:
    """Re-point the capture input and each output to its configured device. Used by
    the transient-reconnect SIGHUP path. output_devices is a per-output list aligned
    with outputs."""
    capture._config.input_device = input_device
    for out, dev in zip(outputs, output_devices):
        out._device = dev
