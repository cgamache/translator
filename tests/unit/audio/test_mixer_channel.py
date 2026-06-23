from unittest.mock import MagicMock, AsyncMock
from trbc.audio.mixer import MixerChannel


async def test_play_forwards_to_mixer_with_channel():
    mixer = MagicMock()
    mixer.play = AsyncMock(return_value=None)  # None = nothing to await (e.g. dropped)
    ch = MixerChannel(mixer, channel=3)
    await ch.play(b"pcm")
    mixer.play.assert_awaited_once_with(3, b"pcm")


def test_state_methods_delegate_to_mixer():
    mixer = MagicMock()
    mixer.is_down.return_value = True
    ch = MixerChannel(mixer, channel=0)
    assert ch.is_down() is True
    ch.clear_backoff()
    mixer.clear_backoff.assert_called_once()
    ch.close()
    mixer.close.assert_called_once()


def test_device_property_proxies_to_underlying_mixer():
    mixer = MagicMock()
    mixer._device = "old-device"
    ch = MixerChannel(mixer, channel=2)
    assert ch._device == "old-device"      # reads through
    ch._device = "new-device"
    assert mixer._device == "new-device"    # writes through to the mixer
