from unittest.mock import MagicMock, patch
from trbc.pipeline.orchestrator import Orchestrator


def test_reset_audio_reconnects_strictly_to_configured_devices():
    capture = MagicMock()
    output = MagicMock()
    pipeline = MagicMock()
    pipeline.output = output

    orch = Orchestrator(capture, MagicMock(), MagicMock(), [pipeline])

    with patch("trbc.pipeline.orchestrator.devices.refresh_devices") as refresh:
        orch._reset_audio()

    # Coordinated reset: tear down, re-enumerate, then reopen the configured devices.
    capture.stop.assert_called_once()
    output.close.assert_called_once()
    refresh.assert_called_once()
    output.clear_backoff.assert_called_once()  # let it reopen immediately after refresh
    capture.start.assert_called_once()


def test_reset_audio_survives_input_still_offline():
    capture = MagicMock()
    capture.start.side_effect = ValueError("device not found")
    output = MagicMock()
    pipeline = MagicMock()
    pipeline.output = output

    orch = Orchestrator(capture, MagicMock(), MagicMock(), [pipeline])
    with patch("trbc.pipeline.orchestrator.devices.refresh_devices"):
        orch._reset_audio()  # must not raise even if the device is still gone

    output.close.assert_called_once()
