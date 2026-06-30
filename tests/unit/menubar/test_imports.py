def test_transcript_window_imports():
    from trbc_menubar.transcript_window import TranscriptWindow, TranscriptWindows
    assert TranscriptWindow is not None and TranscriptWindows is not None



def test_app_imports():
    from trbc_menubar.app import TRBCApp
    assert TRBCApp is not None


def test_build_menu_is_idempotent(tmp_path, monkeypatch):
    """Regression: rumps' `self.menu = [...]` setter appends (Menu.update) instead of
    replacing, so rebuilding the menu on every toggle/launch used to stack a fresh
    copy each time. _build_menu must clear first; rebuilding twice keeps the same
    number of native menu items."""
    monkeypatch.setenv("TRBC_APP_DIR", str(tmp_path))
    from trbc_menubar import keychain
    monkeypatch.setattr(keychain, "has_key", lambda: False)  # no auto-start
    from trbc_menubar.app import TRBCApp
    app = TRBCApp()
    before = app._menu._menu.numberOfItems()
    app._build_menu()
    app._build_menu()
    assert app._menu._menu.numberOfItems() == before


def test_settings_window_imports():
    from trbc_menubar.settings_window import SettingsWindow
    assert SettingsWindow is not None


def test_settings_window_builds():
    """Regression: building the window wires SettingsWindow as an NSTableView
    data source (setDataSource_) and as button targets (setTarget_/setAction_).
    A plain Python object raises NSInvalidArgumentException
    ('does not recognize -conformsToProtocol:'). It must be an NSObject subclass,
    and the data source must answer queries triggered during setDataSource_."""
    from trbc_menubar.settings_window import SettingsWindow
    w = SettingsWindow.alloc().init()
    w._build()
    assert w._window is not None
    assert w._tx_table.dataSource() is w
    assert w._v_table.dataSource() is w


def test_settings_window_not_released_when_closed():
    """Regression: NSWindow defaults to releasedWhenClosed=YES, so closing via the
    red X deallocs the ObjC window while Python still holds proxies to it and its
    views — the next poll()/show() then dereferences freed memory and segfaults
    (EXC_BAD_ACCESS). We must disable that so the window object outlives a close."""
    from trbc_menubar.settings_window import SettingsWindow
    w = SettingsWindow.alloc().init()
    w._build()
    assert w._window.isReleasedWhenClosed() is False


def test_transcript_window_not_released_when_closed():
    """Same use-after-free guard as the settings window: poll() touches _window
    every second, so a closed-and-released window would segfault."""
    from pathlib import Path
    from trbc_menubar.transcript_window import TranscriptWindow
    w = TranscriptWindow(Path("/tmp"), "en", "English")
    w._build()
    assert w._window.isReleasedWhenClosed() is False


def test_fill_popup_index_maps_to_original_options():
    """Regression: NSPopUpButton removes an item when another with the same title is
    added (and reorders), so indexOfSelectedItem() no longer matches the position in
    the options list — selecting an item returns a shifted ('N-off') index. The
    resolved index must always point back at the option whose title is selected."""
    from AppKit import NSPopUpButton, NSMakeRect
    from trbc_menubar.settings_window import SettingsWindow
    w = SettingsWindow.alloc().init()
    popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 26))
    options = ["Mono (all)", "0", "1", "2", "3", "0", "1"]  # duplicates collapse
    w._fill_popup(popup, options)
    for idx in range(popup.numberOfItems()):
        popup.selectItemAtIndex_(idx)
        resolved = w._selected_index(popup)
        assert options[resolved] == popup.titleOfSelectedItem()


def test_channel_popup_preselects_and_round_trips_value():
    """The add/edit dialog pre-selects the current channel and reads it back: int
    channels map to their option, 'all' to Mono (all)."""
    from AppKit import NSPopUpButton, NSMakeRect
    from trbc_menubar.settings_window import SettingsWindow
    w = SettingsWindow.alloc().init()
    popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 26))
    w._fill_channel_popup(popup, max_ch=4, current_channel=2)
    assert w._channel_value(popup) == 2
    w._fill_channel_popup(popup, max_ch=4, current_channel="all")
    assert w._channel_value(popup) == "all"
    # An out-of-range channel (device now has fewer channels) falls back to Mono (all).
    w._fill_channel_popup(popup, max_ch=2, current_channel=5)
    assert w._channel_value(popup) == "all"


def test_fmt_speed_matches_speed_options():
    from trbc_menubar.settings_window import _fmt_speed, SPEED_OPTIONS
    assert _fmt_speed(1.1) == "1.1"
    assert _fmt_speed(1) == "1.0"
    assert _fmt_speed(1.1) in SPEED_OPTIONS


def test_menu_shows_version(tmp_path, monkeypatch):
    monkeypatch.setenv("TRBC_APP_DIR", str(tmp_path))
    from trbc_menubar import keychain
    monkeypatch.setattr(keychain, "has_key", lambda: False)  # no auto-start
    from trbc_menubar.app import TRBCApp
    from trbc_menubar.__about__ import __version__
    app = TRBCApp()
    assert f"TRBC Translator {__version__}" in app.menu  # rumps keys on item title


def test_menu_has_check_for_updates(tmp_path, monkeypatch):
    monkeypatch.setenv("TRBC_APP_DIR", str(tmp_path))
    from trbc_menubar import keychain
    monkeypatch.setattr(keychain, "has_key", lambda: False)
    from trbc_menubar.app import TRBCApp
    app = TRBCApp()
    assert "Check for Updates…" in app.menu


def test_input_channel_popup_rebuilds_for_device(monkeypatch):
    from AppKit import NSPopUpButton, NSMakeRect
    from trbc_menubar import settings_window
    from trbc_menubar.settings_window import SettingsWindow
    monkeypatch.setattr(settings_window, "input_channel_counts", lambda: {"Dev": 8})
    w = SettingsWindow.alloc().init()
    w._build()
    # Pretend "Dev" is the selected input device.
    w._input_popup.removeAllItems()
    w._input_popup.addItemsWithTitles_(["Dev"])
    w._input_popup.selectItemWithTitle_("Dev")
    w._rebuild_input_channels(4)
    assert w._input_channel_popup.numberOfItems() == 8      # 0..7
    assert w._selected_index(w._input_channel_popup) == 4   # pre-selected channel
    # Out-of-range channel falls back to 0.
    w._rebuild_input_channels(20)
    assert w._selected_index(w._input_channel_popup) == 0
