import logging
import threading

import sounddevice as sd

logger = logging.getLogger(__name__)

# Serializes ALL PortAudio operations — stream open/close/write/read AND device-list
# refresh — across the event-loop thread and the output executor thread. A refresh
# (Pa_Terminate/Pa_Initialize) running concurrently with a stream write can crash
# PortAudio, so everything that touches it must hold this lock. It is reentrant so the
# monitor can close/reopen streams while already holding it.
audio_lock = threading.RLock()


def refresh_devices() -> None:
    """Re-enumerate audio devices. PortAudio caches the device list at init, so a
    device that went offline and came back keeps a STALE index — opening it then binds
    to the wrong device. Re-initializing refreshes the list and indices so resolving by
    name lands on the right device. Callers must close their streams first; this
    invalidates any open PortAudio stream."""
    with audio_lock:
        try:
            sd._terminate()
            sd._initialize()
            logger.info("Re-enumerated audio devices")
        except Exception:
            logger.warning("Audio device refresh failed", exc_info=True)


def find_output_device(name) -> int | str | None:
    """Resolve an output device name to a current index (case-insensitive substring).
    Returns the int index, passes through an int, or raises ValueError if not found."""
    if name is None or isinstance(name, int):
        return name
    with audio_lock:
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] > 0 and name.lower() in d["name"].lower():
                return i
    raise ValueError(f"Output device {name!r} not found")
