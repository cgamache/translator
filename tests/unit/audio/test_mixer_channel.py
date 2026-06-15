from unittest.mock import MagicMock, AsyncMock
from trbc.audio.mixer import MixerChannel


async def test_play_forwards_to_mixer_with_channel():
    mixer = MagicMock()
    mixer.play = AsyncMock()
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
