def test_transcript_window_imports():
    from trbc_menubar.transcript_window import TranscriptWindow, TranscriptWindows
    assert TranscriptWindow is not None and TranscriptWindows is not None


def test_voice_window_imports():
    from trbc_menubar.voice_window import VoiceWindow
    assert VoiceWindow is not None


def test_app_imports():
    from trbc_menubar.app import TRBCApp
    assert TRBCApp is not None


def test_settings_window_imports():
    from trbc_menubar.settings_window import SettingsWindow
    assert SettingsWindow is not None
