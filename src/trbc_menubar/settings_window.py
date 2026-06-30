import logging
import subprocess
import threading
import time
import objc
import sounddevice as sd
from Foundation import NSObject
from AppKit import (
    NSAlert, NSApp, NSWindow, NSTabView, NSTabViewItem, NSView, NSTextField, NSButton,
    NSPopUpButton, NSTableView, NSTableColumn, NSScrollView, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect, NSSwitchButton,
)

from trbc_menubar import paths, settings, models

logger = logging.getLogger(__name__)

# Per-language TTS cadence choices (1.1 = the Spanish-tuned default). >1 = faster.
SPEED_OPTIONS = ["0.8", "0.9", "1.0", "1.1", "1.2", "1.3", "1.4", "1.5"]


def _fmt_speed(value) -> str:
    """A speed value as it appears in SPEED_OPTIONS (e.g. 1.1 -> '1.1', 1 -> '1.0')."""
    return f"{float(value):.1f}"


def output_devices() -> list[str]:
    return [d["name"] for d in sd.query_devices() if d["max_output_channels"] > 0]


def input_devices() -> list[str]:
    return [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]


def input_channel_counts() -> dict[str, int]:
    return {d["name"]: d["max_input_channels"]
            for d in sd.query_devices() if d["max_input_channels"] > 0}


def device_channel_counts() -> dict[str, int]:
    return {d["name"]: d["max_output_channels"]
            for d in sd.query_devices() if d["max_output_channels"] > 0}


class SettingsWindow(NSObject):
    """Tabbed General / Translations / Voices window. Thin AppKit view over the
    pure settings/models helpers.

    Subclasses NSObject so it can serve as the NSTableView data source and the
    target for button actions; construct with ``SettingsWindow.alloc().init()``."""

    def init(self):
        self = objc.super(SettingsWindow, self).init()
        if self is None:
            return None
        self._window = None
        self._voice_status = {}     # voice_id -> "downloading 42%" / "installed" / "error: .."
        self._lock = threading.Lock()
        # Backing data the table data source reads. setDataSource_ queries the
        # data source synchronously, before _reload() runs, so these must exist
        # and yield zero rows until real data is loaded.
        self._cfg = {}
        self._catalog = []
        self._tx_table = None
        self._v_table = None
        # Device-list change detection: the input popup is rebuilt only when these
        # names change, and the device cache is re-enumerated on a throttle.
        self._input_names = []
        self._last_device_scan = 0.0
        self._dlg = None            # live controls while the add/edit dialog is modal
        return self

    # --- lifecycle -------------------------------------------------------------
    @objc.python_method
    def show(self):
        if self._window is None:
            self._build()
        self._reload()
        self._window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)
        self._window.orderFrontRegardless()

    @objc.python_method
    def is_visible(self):
        return self._window is not None and self._window.isVisible()

    @objc.python_method
    def poll(self):
        if not self.is_visible():
            return
        # Pick up audio devices added/removed while the window is open. Re-enumerating
        # PortAudio is throttled; the input popup is rebuilt only when the set changes.
        now = time.monotonic()
        if now - self._last_device_scan >= 2.0:
            self._last_device_scan = now
            self._refresh_device_cache()
            self._sync_input_popup()
        self._render_voices()

    @objc.python_method
    def _rebuild_input_channels(self, channel):
        """Fill the input-channel popup with 0..N-1 for the currently selected input
        device, pre-selecting `channel` if in range, else 0."""
        name = self._input_popup.titleOfSelectedItem() or ""
        max_in = max(int(input_channel_counts().get(name, 1)), 1)
        opts = [str(i) for i in range(max_in)]
        sel = channel if isinstance(channel, int) and 0 <= channel < max_in else 0
        self._fill_popup(self._input_channel_popup, opts, sel)

    def inputDeviceChanged_(self, _sender):
        # New input device: keep the channel if the device still has it, else 0.
        self._rebuild_input_channels(self._selected_index(self._input_channel_popup) or 0)
        self.saveGeneral_(None)

    @objc.python_method
    def _refresh_device_cache(self):
        """Re-enumerate audio devices so newly added/removed hardware shows up.
        PortAudio caches the device list at init; reinitializing refreshes it. Safe
        here because the menubar process holds no audio streams (the pipeline runs in
        the child controller process) and all PortAudio use is on the main thread.
        Best-effort: a failure just leaves the previous list in place."""
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            logger.debug("Audio device refresh failed", exc_info=True)

    @objc.python_method
    def _sync_input_popup(self):
        """Rebuild the input-device popup only when the available devices change,
        preserving the current selection if it still exists — so a device added or
        removed elsewhere appears without disrupting the control every poll."""
        names = input_devices()
        if names == self._input_names:
            return
        self._input_names = names
        current = self._input_popup.titleOfSelectedItem()
        self._input_popup.removeAllItems()
        self._input_popup.addItemsWithTitles_(names)
        if current and current in names:
            self._input_popup.selectItemWithTitle_(current)

    # --- build -----------------------------------------------------------------
    @objc.python_method
    def _build(self):
        rect = NSMakeRect(240, 240, 620, 600)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_("TRBC Settings")
        # NSWindow defaults to releasedWhenClosed=YES. We keep Python references to
        # this window and its subviews, so letting AppKit dealloc it on close would
        # leave us with dangling proxies -> use-after-free segfault on the next
        # poll()/show(). Keep it alive; closing just orders it out.
        self._window.setReleasedWhenClosed_(False)
        self._tabs = NSTabView.alloc().initWithFrame_(rect)
        self._tabs.addTabViewItem_(self._tab("General", self._build_general()))
        self._tabs.addTabViewItem_(self._tab("Translations", self._build_translations()))
        self._tabs.addTabViewItem_(self._tab("Voices", self._build_voices()))
        self._window.setContentView_(self._tabs)

    @objc.python_method
    def _tab(self, label, view):
        item = NSTabViewItem.alloc().initWithIdentifier_(label)
        item.setLabel_(label)
        item.setView_(view)
        return item

    @objc.python_method
    def _build_general(self):
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 620, 560))
        self._g_fields = {}
        y = 510
        self._input_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(180, y, 360, 26))
        # Auto-save on selection change (programmatic reselects in _reload/_sync do
        # not fire the action, so this only saves real user picks).
        self._input_popup.setTarget_(self); self._input_popup.setAction_("inputDeviceChanged:")
        self._labeled(view, "Input device", y, self._input_popup)
        y -= 36
        self._input_channel_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(180, y, 120, 26))
        self._input_channel_popup.setTarget_(self)
        self._input_channel_popup.setAction_("saveGeneral:")  # auto-save on channel change
        self._labeled(view, "Input channel", y, self._input_channel_popup)
        for key, label in [("sample_rate", "Sample rate"),
                           ("chunk_duration_ms", "Chunk ms"),
                           ("silence_duration_ms", "Silence ms"),
                           ("vad_aggressiveness", "VAD (0-3)")]:
            y -= 36
            tf = NSTextField.alloc().initWithFrame_(NSMakeRect(180, y, 120, 24))
            tf.setDelegate_(self)   # auto-save when editing ends (Enter / focus loss)
            self._g_fields[("audio", key)] = tf
            self._labeled(view, label, y, tf)
        for section, key, label in [("stt", "model", "STT model"),
                                    ("stt", "language", "STT language"),
                                    ("translation", "model", "Translation model")]:
            y -= 36
            tf = NSTextField.alloc().initWithFrame_(NSMakeRect(180, y, 240, 24))
            tf.setDelegate_(self)   # auto-save when editing ends (Enter / focus loss)
            self._g_fields[(section, key)] = tf
            self._labeled(view, label, y, tf)
        y -= 36
        self._transcripts_field = NSTextField.alloc().initWithFrame_(NSMakeRect(180, y, 360, 24))
        self._transcripts_field.setDelegate_(self)  # auto-save on Enter / focus loss
        self._labeled(view, "Transcripts folder", y, self._transcripts_field)
        y -= 34
        reveal = NSButton.alloc().initWithFrame_(NSMakeRect(180, y, 150, 28))
        reveal.setTitle_("Show in Finder"); reveal.setTarget_(self)
        reveal.setAction_("openTranscripts:")
        view.addSubview_(reveal)
        clear = NSButton.alloc().initWithFrame_(NSMakeRect(340, y, 170, 28))
        clear.setTitle_("Clear Transcripts…"); clear.setTarget_(self)
        clear.setAction_("clearTranscripts:")
        view.addSubview_(clear)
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
        # Settings auto-save on change; only Reset to Defaults remains a button.
        reset = NSButton.alloc().initWithFrame_(NSMakeRect(180, y, 160, 28))
        reset.setTitle_("Reset to Defaults"); reset.setTarget_(self)
        reset.setAction_("resetGeneral:")
        view.addSubview_(reset)
        return view

    @objc.python_method
    def _labeled(self, parent, text, y, control):
        lbl = NSTextField.alloc().initWithFrame_(NSMakeRect(20, y, 150, 24))
        lbl.setStringValue_(text); lbl.setEditable_(False); lbl.setBordered_(False)
        lbl.setDrawsBackground_(False)
        parent.addSubview_(lbl)
        parent.addSubview_(control)
        return control

    @objc.python_method
    def _build_translations(self):
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 620, 480))
        self._tx_table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, 600, 420))
        for ident, title in [("on", "On"), ("name", "Language"), ("tts_voice", "Voice"),
                             ("output_device", "Device"), ("output_channel", "Ch"),
                             ("tts_speed", "Speed")]:
            col = NSTableColumn.alloc().initWithIdentifier_(ident)
            col.headerCell().setStringValue_(title)
            self._tx_table.addTableColumn_(col)
        self._tx_table.setDataSource_(self)
        self._tx_table.setTarget_(self)
        self._tx_table.setDoubleAction_("editTranslation:")  # double-click a row to edit
        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(10, 60, 600, 410))
        scroll.setHasVerticalScroller_(True)
        scroll.setDocumentView_(self._tx_table)
        view.addSubview_(scroll)
        buttons = [
            ("Add translation", "addTranslation:"),
            ("Remove selected", "removeTranslation:"),
            ("Edit selected…", "editTranslation:"),
            ("Enable/Disable", "toggleEnableTranslation:"),
        ]
        for i, (title, action) in enumerate(buttons):
            b = NSButton.alloc().initWithFrame_(NSMakeRect(10 + i * 150, 20, 145, 28))
            b.setTitle_(title); b.setTarget_(self); b.setAction_(action)
            view.addSubview_(b)
        return view

    @objc.python_method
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
    @objc.python_method
    def _reload(self):
        # Re-enumerate on (re)open so devices added since launch are present.
        self._refresh_device_cache()
        self._last_device_scan = time.monotonic()
        cfg = settings.read_config(paths.config_path())
        self._cfg = cfg
        self._input_names = input_devices()
        self._input_popup.removeAllItems()
        self._input_popup.addItemsWithTitles_(self._input_names)
        cur_in = cfg.get("audio", {}).get("input_device", "")
        if cur_in:
            self._input_popup.selectItemWithTitle_(cur_in)
        self._rebuild_input_channels(cfg.get("audio", {}).get("input_channel", 0))
        for (section, key), tf in self._g_fields.items():
            tf.setStringValue_(str(cfg.get(section, {}).get(key, "")))
        self._transcripts_field.setStringValue_(
            cfg.get("transcripts_dir") or settings.DEFAULT_TRANSCRIPTS_DIR)
        prefs = settings.load_prefs(paths.prefs_path())
        self._login_box.setState_(1 if prefs.get("launch_at_login") else 0)
        self._start_box.setState_(1 if prefs.get("start_on_launch") else 0)
        self._catalog = self._safe_catalog()
        self._tx_table.reloadData()
        self._render_voices()

    @objc.python_method
    def _safe_catalog(self):
        try:
            return models.list_catalog()
        except Exception:
            return []

    def controlTextDidEndEditing_(self, _notification):
        # NSControl delegate: a General-tab text field finished editing (Enter or
        # focus loss) -> persist immediately. No-op while the popup is the sender.
        self.saveGeneral_(None)

    def saveGeneral_(self, _sender):
        cfg = settings.read_config(paths.config_path())
        cfg.setdefault("audio", {})["input_device"] = str(self._input_popup.titleOfSelectedItem() or "")
        cfg.setdefault("audio", {})["input_channel"] = self._selected_index(self._input_channel_popup) or 0
        for (section, key), tf in self._g_fields.items():
            val = tf.stringValue()
            if key in ("sample_rate", "chunk_duration_ms", "silence_duration_ms",
                       "vad_aggressiveness"):
                try:
                    val = int(val)
                except ValueError:
                    continue
            cfg.setdefault(section, {})[key] = val
        cfg["transcripts_dir"] = (self._transcripts_field.stringValue().strip()
                                  or settings.DEFAULT_TRANSCRIPTS_DIR)
        settings.write_config(paths.config_path(), cfg)

    def openTranscripts_(self, _sender):
        # The folder is only created on Start, so it may not exist yet.
        d = settings.transcripts_dir(settings.read_config(paths.config_path()))
        if not d.exists():
            self._alert(f"No transcripts yet — {d} is created when you Start the pipeline.")
            return
        subprocess.run(["open", str(d)], check=False)

    def clearTranscripts_(self, _sender):
        d = settings.transcripts_dir(settings.read_config(paths.config_path()))
        files = sorted(d.glob("*.txt")) + sorted(d.glob("*.txt.1")) if d.exists() else []
        if not files:
            self._alert("No transcripts to clear.")
            return
        a = NSAlert.alloc().init()
        a.setMessageText_(f"Delete {len(files)} transcript file(s) in {d}?")
        a.setInformativeText_("This cannot be undone.")
        a.addButtonWithTitle_("Delete")
        a.addButtonWithTitle_("Cancel")
        if a.runModal() != 1000:  # not Delete
            return
        for f in files:
            try:
                f.unlink()
            except OSError:
                logger.warning("Could not delete transcript %s", f, exc_info=True)

    def resetGeneral_(self, _sender):
        cfg = settings.reset_numeric_defaults(settings.read_config(paths.config_path()))
        settings.write_config(paths.config_path(), cfg)
        self._reload()

    # --- voices rendering ------------------------------------------------------
    @objc.python_method
    def _render_voices(self):
        self._installed_cache = models.installed_voices(paths.models_dir())
        if getattr(self, "_v_table", None) is not None:
            self._v_table.reloadData()

    # --- NSTableViewDataSource -------------------------------------------------
    def numberOfRowsInTableView_(self, table):
        if table is self._tx_table:
            return len(settings.list_translations(self._cfg))
        if table is self._v_table:
            return len(self._catalog)
        return 0

    def tableView_objectValueForTableColumn_row_(self, table, col, row):
        ident = col.identifier()
        if table is self._tx_table:
            t = settings.list_translations(self._cfg)[row]
            if ident == "on":
                return "☑" if t["enabled"] else "☐"
            if ident == "output_channel":
                return "all" if t["output_channel"] == "all" else str(t["output_channel"])
            return str(t.get(ident, ""))
        if table is self._v_table:
            v = self._catalog[row]
            if ident == "voice":
                return v["id"]
            installed = getattr(self, "_installed_cache", None)
            if installed is None:
                installed = models.installed_voices(paths.models_dir())
            with self._lock:
                st = self._voice_status.get(v["id"])
            if st:
                return st
            return "installed" if v["id"] in installed else \
                f"{v['size_bytes'] // 1_000_000} MB"
        return ""

    # --- add / edit / remove translation ---------------------------------------
    def addTranslation_(self, _sender):
        result = self._translation_dialog(None)
        if result is not None:
            self._apply_translation(result, None)

    def removeTranslation_(self, _sender):
        row = self._tx_table.selectedRow()
        rows = settings.list_translations(self._cfg)
        if 0 <= row < len(rows):
            cfg = settings.remove_translation(
                settings.read_config(paths.config_path()), rows[row]["code"])
            settings.write_config(paths.config_path(), cfg)
            self._reload()

    def editTranslation_(self, _sender):
        row = self._tx_table.selectedRow()
        rows = settings.list_translations(self._cfg)
        if not (0 <= row < len(rows)):
            self._alert("Select a translation to edit.")
            return
        current = rows[row]
        result = self._translation_dialog(current)
        if result is not None:
            self._apply_translation(result, current)

    @objc.python_method
    def _translation_dialog(self, current):
        """One OK/Cancel dialog for adding (current=None) or editing a translation.
        Every field is pre-selected to the row's current values (edit) or sensible
        defaults (add). Returns the chosen values as a dict, or None if cancelled.
        Language is a popup when adding (and drives the voice list); it's fixed text
        when editing, since changing it would be a remove+add."""
        catalog = self._catalog
        dev_channels = device_channel_counts()
        devs = sorted(dev_channels)
        if not devs:
            self._alert("No output devices available.")
            return None

        if current is None:
            used = {t["code"] for t in settings.list_translations(
                settings.read_config(paths.config_path()))}
            langs = models.catalog_languages(catalog, exclude_codes=used)
            if not langs:
                self._alert("No more languages available (catalog empty or all added).")
                return None
            active_code, active_name = langs[0]["code"], langs[0]["name"]
            cur_voice, cur_device, cur_channel, cur_speed = None, devs[0], "all", 1.1
            title = "Add translation"
        else:
            langs = None
            active_code, active_name = current["code"], current["name"]
            cur_voice = current.get("tts_voice")
            cur_device = current.get("output_device") or devs[0]
            cur_channel = current.get("output_channel", 0)
            cur_speed = current.get("tts_speed", 1.1)
            title = f"Edit {active_name}"

        voice_ids = [v["id"] for v in models.catalog_voices_for_code(catalog, active_code)]
        if not voice_ids:
            self._alert(f"No catalog voices found for {active_name}.")
            return None

        W, row_h = 360, 32
        height = 5 * row_h + 8
        view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, W, height))

        def row(idx, label, control):
            y = height - (idx + 1) * row_h
            lbl = NSTextField.alloc().initWithFrame_(NSMakeRect(0, y, 86, 22))
            lbl.setStringValue_(label); lbl.setEditable_(False)
            lbl.setBordered_(False); lbl.setDrawsBackground_(False)
            view.addSubview_(lbl)
            control.setFrame_(NSMakeRect(92, y - 2, W - 92, 26))
            view.addSubview_(control)

        if current is None:
            lang_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 26))
            self._fill_popup(lang_popup, [l["name"] for l in langs], 0)
            lang_popup.setTarget_(self)
            lang_popup.setAction_("dialogLanguageChanged:")
            row(0, "Language", lang_popup)
        else:
            fixed = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 22))
            fixed.setStringValue_(active_name); fixed.setEditable_(False)
            fixed.setBordered_(False); fixed.setDrawsBackground_(False)
            row(0, "Language", fixed)
            lang_popup = None

        voice_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 26))
        self._fill_popup(voice_popup, voice_ids,
                         voice_ids.index(cur_voice) if cur_voice in voice_ids else 0)
        row(1, "Voice", voice_popup)

        device_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 26))
        self._fill_popup(device_popup, devs,
                         devs.index(cur_device) if cur_device in devs else 0)
        device_popup.setTarget_(self)
        device_popup.setAction_("dialogDeviceChanged:")
        row(2, "Device", device_popup)

        channel_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 26))
        active_device = cur_device if cur_device in devs else devs[0]
        self._fill_channel_popup(channel_popup, dev_channels.get(active_device, 1), cur_channel)
        row(3, "Channel", channel_popup)

        speed_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 26))
        cur_speed_s = _fmt_speed(cur_speed)
        self._fill_popup(speed_popup, SPEED_OPTIONS,
                         SPEED_OPTIONS.index(cur_speed_s) if cur_speed_s in SPEED_OPTIONS
                         else SPEED_OPTIONS.index("1.1"))
        row(4, "Speed", speed_popup)

        # The device/language popups rebuild dependent popups live while the alert is
        # modal; their handlers read these references.
        self._dlg = {"catalog": catalog, "langs": langs, "devs": devs,
                     "dev_channels": dev_channels, "lang_popup": lang_popup,
                     "voice_popup": voice_popup, "device_popup": device_popup,
                     "channel_popup": channel_popup}
        try:
            a = NSAlert.alloc().init()
            a.setMessageText_(title)
            a.addButtonWithTitle_("OK")
            a.addButtonWithTitle_("Cancel")
            a.setAccessoryView_(view)
            if a.runModal() != 1000:  # NSAlertFirstButtonReturn == OK
                return None
            if current is None:
                li = self._selected_index(lang_popup)
                code, name = langs[li]["code"], langs[li]["name"]
            else:
                code, name = active_code, active_name
            # Voice/device/speed read by title (unique), so a relisted popup is fine.
            return {
                "code": code, "name": name,
                "tts_voice": voice_popup.titleOfSelectedItem(),
                "output_device": device_popup.titleOfSelectedItem(),
                "output_channel": self._channel_value(channel_popup),
                "tts_speed": float(speed_popup.titleOfSelectedItem()),
            }
        finally:
            self._dlg = None

    def dialogLanguageChanged_(self, _sender):
        d = self._dlg
        if not d or d["lang_popup"] is None:
            return
        code = d["langs"][self._selected_index(d["lang_popup"])]["code"]
        voice_ids = [v["id"] for v in models.catalog_voices_for_code(d["catalog"], code)]
        self._fill_popup(d["voice_popup"], voice_ids, 0)

    def dialogDeviceChanged_(self, _sender):
        d = self._dlg
        if not d:
            return
        device = d["devs"][self._selected_index(d["device_popup"])]
        keep = self._channel_value(d["channel_popup"])  # preserve if still in range
        self._fill_channel_popup(d["channel_popup"], d["dev_channels"].get(device, 1), keep)

    @objc.python_method
    def _apply_translation(self, result, current):
        cfg0 = settings.read_config(paths.config_path())
        if current is None:
            cfg = settings.add_translation(
                cfg0, result["code"], result["name"], result["tts_voice"],
                result["output_device"], result["output_channel"],
                tts_speed=result["tts_speed"])
        else:
            cfg = settings.set_translation(
                cfg0, result["code"], tts_voice=result["tts_voice"],
                output_device=result["output_device"],
                output_channel=result["output_channel"], tts_speed=result["tts_speed"])
        # Treat the chosen voice as available (its download may be queued below); the
        # tested validator catches duplicate/out-of-range channels before persisting.
        installed = models.installed_voices(paths.models_dir()) | {result["tts_voice"]}
        try:
            settings.validate_translations(cfg, installed, device_channel_counts())
        except ValueError as e:
            self._alert(str(e))
            return
        settings.write_config(paths.config_path(), cfg)
        if not models.voice_present(paths.models_dir(), result["tts_voice"]):
            self._start_voice_download(result["tts_voice"])
        self._reload()

    def toggleEnableTranslation_(self, _sender):
        row = self._tx_table.selectedRow()
        rows = settings.list_translations(self._cfg)
        if not (0 <= row < len(rows)):
            self._alert("Select a translation to enable or disable.")
            return
        current = rows[row]
        new_enabled = not current["enabled"]
        cfg = settings.set_translation(
            settings.read_config(paths.config_path()), current["code"],
            enabled=new_enabled)
        # Only enabling needs validation (a disabled row can't break a running set).
        if new_enabled:
            installed = models.installed_voices(paths.models_dir())
            try:
                settings.validate_translations(cfg, installed, device_channel_counts())
            except ValueError as e:
                self._alert(str(e))
                return
        settings.write_config(paths.config_path(), cfg)
        self._reload()

    # --- AppKit helpers -------------------------------------------------------
    @objc.python_method
    def _alert(self, message):
        a = NSAlert.alloc().init()
        a.setMessageText_(message)
        a.runModal()

    @objc.python_method
    def _selected_index(self, popup):
        item = popup.selectedItem()
        return item.tag() if item is not None else None

    @objc.python_method
    def _fill_popup(self, popup, options, selected_index=0):
        """(Re)populate a popup, tagging each item with its position. NSPopUpButton
        removes an existing item when another with the same title is added (and
        reorders), so tags — not visual position — are how _selected_index maps a
        selection back to `options`."""
        popup.removeAllItems()
        for i, title in enumerate(options):
            popup.addItemWithTitle_(str(title))
            item = popup.lastItem()
            if item is not None:
                item.setTag_(i)
        if 0 <= selected_index < popup.numberOfItems():
            popup.selectItemAtIndex_(selected_index)

    @objc.python_method
    def _fill_channel_popup(self, popup, max_ch, current_channel):
        """Channel options for a device — 'Mono (all)' then 0..max_ch-1 — with the
        current channel pre-selected (out-of-range falls back to Mono (all))."""
        opts = ["Mono (all)"] + [str(i) for i in range(max_ch)]
        if isinstance(current_channel, int) and 0 <= current_channel < max_ch:
            sel = current_channel + 1
        else:
            sel = 0
        self._fill_popup(popup, opts, sel)

    @objc.python_method
    def _channel_value(self, popup):
        """The channel a channel-popup selection represents: 'all' for Mono (all),
        else the 0-based channel index."""
        idx = self._selected_index(popup)
        return "all" if idx in (0, None) else idx - 1

    # --- voice actions --------------------------------------------------------
    @objc.python_method
    def _selected_voice_id(self):
        row = self._v_table.selectedRow()
        if 0 <= row < len(self._catalog):
            return self._catalog[row]["id"]
        return None

    @objc.python_method
    def _start_voice_download(self, voice_id, repair=False):
        with self._lock:
            if self._voice_status.get(voice_id, "").startswith("downloading"):
                return
            self._voice_status[voice_id] = "downloading 0%"
        def run():
            def cb(done, total):
                pct = int(100 * done / total) if total else 0
                with self._lock:
                    self._voice_status[voice_id] = f"downloading {pct}%"
            try:
                if repair:
                    models.repair_voice(voice_id, paths.models_dir(), progress_cb=cb)
                else:
                    models.download_voice(voice_id, paths.models_dir(), progress_cb=cb)
                with self._lock:
                    self._voice_status[voice_id] = "installed"
            except Exception as e:  # noqa: BLE001
                with self._lock:
                    self._voice_status[voice_id] = f"error: {e}"
        threading.Thread(target=run, daemon=True).start()

    def installVoice_(self, _sender):
        vid = self._selected_voice_id()
        if vid:
            self._start_voice_download(vid)

    def repairVoice_(self, _sender):
        vid = self._selected_voice_id()
        if vid:
            self._start_voice_download(vid, repair=True)

    def removeVoice_(self, _sender):
        vid = self._selected_voice_id()
        if vid:
            models.remove_voice(paths.models_dir(), vid)
            with self._lock:
                self._voice_status.pop(vid, None)
            self._render_voices()

    # --- login / start toggles ------------------------------------------------
    def toggleLogin_(self, _sender):
        from trbc_menubar import login_item
        prefs = settings.load_prefs(paths.prefs_path())
        new = self._login_box.state() == 1
        if new:
            login_item.enable(["/usr/bin/open", "-a", "TRBC Translator"])
        else:
            login_item.disable()
        prefs["launch_at_login"] = new
        settings.save_prefs(paths.prefs_path(), prefs)

    def toggleStartMode_(self, _sender):
        prefs = settings.load_prefs(paths.prefs_path())
        prefs["start_on_launch"] = self._start_box.state() == 1
        settings.save_prefs(paths.prefs_path(), prefs)
