import threading
import sounddevice as sd
from pathlib import Path
from AppKit import (
    NSApp, NSWindow, NSTabView, NSTabViewItem, NSView, NSTextField, NSButton,
    NSPopUpButton, NSTableView, NSTableColumn, NSScrollView, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect, NSSwitchButton,
)

from trbc_menubar import paths, settings, models


def output_devices() -> list[str]:
    return [d["name"] for d in sd.query_devices() if d["max_output_channels"] > 0]


def input_devices() -> list[str]:
    return [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]


def device_channel_counts() -> dict[str, int]:
    return {d["name"]: d["max_output_channels"]
            for d in sd.query_devices() if d["max_output_channels"] > 0}


class SettingsWindow:
    """Tabbed General / Translations / Voices window. Thin AppKit view over the
    pure settings/models helpers."""

    def __init__(self):
        self._window = None
        self._voice_status = {}     # voice_id -> "downloading 42%" / "installed" / "error: .."
        self._lock = threading.Lock()

    # --- lifecycle -------------------------------------------------------------
    def show(self):
        if self._window is None:
            self._build()
        self._reload()
        self._window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)
        self._window.orderFrontRegardless()

    def is_visible(self):
        return self._window is not None and self._window.isVisible()

    def poll(self):
        if self.is_visible():
            self._render_voices()

    # --- build -----------------------------------------------------------------
    def _build(self):
        rect = NSMakeRect(240, 240, 620, 520)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_("TRBC Settings")
        self._tabs = NSTabView.alloc().initWithFrame_(rect)
        self._tabs.addTabViewItem_(self._tab("General", self._build_general()))
        self._tabs.addTabViewItem_(self._tab("Translations", self._build_translations()))
        self._tabs.addTabViewItem_(self._tab("Voices", self._build_voices()))
        self._window.setContentView_(self._tabs)

    def _tab(self, label, view):
        item = NSTabViewItem.alloc().initWithIdentifier_(label)
        item.setLabel_(label)
        item.setView_(view)
        return item

    def _build_general(self):
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 620, 480))
        self._g_fields = {}
        y = 430
        self._input_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(180, y, 360, 26))
        self._labeled(view, "Input device", y, self._input_popup)
        for key, label in [("sample_rate", "Sample rate"),
                           ("chunk_duration_ms", "Chunk ms"),
                           ("silence_duration_ms", "Silence ms"),
                           ("vad_aggressiveness", "VAD (0-3)")]:
            y -= 36
            tf = NSTextField.alloc().initWithFrame_(NSMakeRect(180, y, 120, 24))
            self._g_fields[("audio", key)] = tf
            self._labeled(view, label, y, tf)
        for section, key, label in [("stt", "model", "STT model"),
                                    ("stt", "language", "STT language"),
                                    ("translation", "model", "Translation model")]:
            y -= 36
            tf = NSTextField.alloc().initWithFrame_(NSMakeRect(180, y, 240, 24))
            self._g_fields[(section, key)] = tf
            self._labeled(view, label, y, tf)
        y -= 44
        self._login_box = NSButton.alloc().initWithFrame_(NSMakeRect(180, y, 300, 22))
        self._login_box.setButtonType_(NSSwitchButton)
        self._login_box.setTitle_("Launch at login")
        self._login_box.setTarget_(self); self._login_box.setAction_("toggleLogin:")
        view.addSubview_(self._login_box)
        y -= 28
        self._start_box = NSButton.alloc().initWithFrame_(NSMakeRect(180, y, 300, 22))
        self._start_box.setButtonType_(NSSwitchButton)
        self._start_box.setTitle_("Start pipeline on launch")
        self._start_box.setTarget_(self); self._start_box.setAction_("toggleStartMode:")
        view.addSubview_(self._start_box)
        y -= 48
        save = NSButton.alloc().initWithFrame_(NSMakeRect(180, y, 120, 28))
        save.setTitle_("Save"); save.setTarget_(self); save.setAction_("saveGeneral:")
        view.addSubview_(save)
        reset = NSButton.alloc().initWithFrame_(NSMakeRect(310, y, 160, 28))
        reset.setTitle_("Reset to Defaults"); reset.setTarget_(self)
        reset.setAction_("resetGeneral:")
        view.addSubview_(reset)
        return view

    def _labeled(self, parent, text, y, control):
        lbl = NSTextField.alloc().initWithFrame_(NSMakeRect(20, y, 150, 24))
        lbl.setStringValue_(text); lbl.setEditable_(False); lbl.setBordered_(False)
        lbl.setDrawsBackground_(False)
        parent.addSubview_(lbl)
        parent.addSubview_(control)
        return control

    def _build_translations(self):
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 620, 480))
        self._tx_table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, 600, 420))
        for ident, title in [("on", "On"), ("name", "Language"), ("tts_voice", "Voice"),
                             ("output_device", "Device"), ("output_channel", "Ch")]:
            col = NSTableColumn.alloc().initWithIdentifier_(ident)
            col.headerCell().setStringValue_(title)
            self._tx_table.addTableColumn_(col)
        self._tx_table.setDataSource_(self)
        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(10, 60, 600, 410))
        scroll.setHasVerticalScroller_(True)
        scroll.setDocumentView_(self._tx_table)
        view.addSubview_(scroll)
        add = NSButton.alloc().initWithFrame_(NSMakeRect(10, 20, 150, 28))
        add.setTitle_("Add translation"); add.setTarget_(self); add.setAction_("addTranslation:")
        view.addSubview_(add)
        rm = NSButton.alloc().initWithFrame_(NSMakeRect(170, 20, 150, 28))
        rm.setTitle_("Remove selected"); rm.setTarget_(self); rm.setAction_("removeTranslation:")
        view.addSubview_(rm)
        return view

    def _build_voices(self):
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 620, 480))
        self._v_table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, 600, 420))
        for ident, title in [("voice", "Voice"), ("state", "State")]:
            col = NSTableColumn.alloc().initWithIdentifier_(ident)
            col.headerCell().setStringValue_(title)
            self._v_table.addTableColumn_(col)
        self._v_table.setDataSource_(self)
        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(10, 60, 600, 410))
        scroll.setHasVerticalScroller_(True)
        scroll.setDocumentView_(self._v_table)
        view.addSubview_(scroll)
        for i, (title, action) in enumerate(
                [("Install", "installVoice:"), ("Remove", "removeVoice:"),
                 ("Repair", "repairVoice:")]):
            b = NSButton.alloc().initWithFrame_(NSMakeRect(10 + i * 130, 20, 120, 28))
            b.setTitle_(title); b.setTarget_(self); b.setAction_(action)
            view.addSubview_(b)
        return view

    # --- data load / save ------------------------------------------------------
    def _reload(self):
        cfg = settings.read_config(paths.config_path())
        self._cfg = cfg
        self._input_popup.removeAllItems()
        self._input_popup.addItemsWithTitles_(input_devices())
        cur_in = cfg.get("audio", {}).get("input_device", "")
        if cur_in:
            self._input_popup.selectItemWithTitle_(cur_in)
        for (section, key), tf in self._g_fields.items():
            tf.setStringValue_(str(cfg.get(section, {}).get(key, "")))
        prefs = settings.load_prefs(paths.prefs_path())
        self._login_box.setState_(1 if prefs.get("launch_at_login") else 0)
        self._start_box.setState_(1 if prefs.get("start_on_launch") else 0)
        self._catalog = self._safe_catalog()
        self._tx_table.reloadData()
        self._render_voices()

    def _safe_catalog(self):
        try:
            return models.list_catalog()
        except Exception:
            return []

    def saveGeneral_(self, _sender):
        cfg = settings.read_config(paths.config_path())
        cfg.setdefault("audio", {})["input_device"] = self._input_popup.titleOfSelectedItem() or ""
        for (section, key), tf in self._g_fields.items():
            val = tf.stringValue()
            if key in ("sample_rate", "chunk_duration_ms", "silence_duration_ms",
                       "vad_aggressiveness"):
                try:
                    val = int(val)
                except ValueError:
                    continue
            cfg.setdefault(section, {})[key] = val
        settings.write_config(paths.config_path(), cfg)

    def resetGeneral_(self, _sender):
        cfg = settings.reset_numeric_defaults(settings.read_config(paths.config_path()))
        settings.write_config(paths.config_path(), cfg)
        self._reload()

    # --- voices rendering ------------------------------------------------------
    def _render_voices(self):
        if getattr(self, "_v_table", None) is not None:
            self._v_table.reloadData()
