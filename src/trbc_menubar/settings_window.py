import threading
import sounddevice as sd
from AppKit import (
    NSAlert, NSApp, NSWindow, NSTabView, NSTabViewItem, NSView, NSTextField, NSButton,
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

    # --- add / remove translation ----------------------------------------------
    def addTranslation_(self, _sender):
        used = {t["code"] for t in
                settings.list_translations(settings.read_config(paths.config_path()))}
        langs = models.catalog_languages(self._catalog, exclude_codes=used)
        if not langs:
            self._alert("No more languages available (catalog empty or all added).")
            return
        lang = self._choose("Language", [l["name"] for l in langs])
        if lang is None:
            return
        chosen_lang = langs[lang]
        voices = models.catalog_voices_for_code(self._catalog, chosen_lang["code"])
        vi = self._choose("Voice", [f"{v['id']}" for v in voices])
        if vi is None:
            return
        voice = voices[vi]
        dev_channels = device_channel_counts()
        devs = sorted(dev_channels)
        di = self._choose("Output device", devs)
        if di is None:
            return
        device = devs[di]
        max_ch = dev_channels.get(device, 1)
        channel_opts = ["Mono (all)"] + [str(i) for i in range(max_ch)]
        ci = self._choose("Channel", channel_opts)
        if ci is None:
            return
        channel = "all" if ci == 0 else int(channel_opts[ci])
        cfg = settings.add_translation(
            settings.read_config(paths.config_path()),
            chosen_lang["code"], chosen_lang["name"], voice["id"], device, channel)
        # Reuse the tested validator (treat the just-chosen voice as available, since
        # its download may be queued below). Catches duplicate channel on the same
        # device / out-of-range before persisting.
        installed = models.installed_voices(paths.models_dir()) | {voice["id"]}
        try:
            settings.validate_translations(cfg, installed, dev_channels)
        except ValueError as e:
            self._alert(str(e))
            return
        settings.write_config(paths.config_path(), cfg)
        if not models.voice_present(paths.models_dir(), voice["id"]):
            self._start_voice_download(voice["id"])
        self._reload()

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
        code = current["code"]
        # Language is fixed for an existing row (changing it = remove + add). Re-pick
        # voice, device, and channel via the same guided flow.
        voices = models.catalog_voices_for_code(self._catalog, code)
        if not voices:
            self._alert(f"No catalog voices found for {current['name']}.")
            return
        vi = self._choose("Voice", [v["id"] for v in voices])
        if vi is None:
            return
        voice = voices[vi]
        dev_channels = device_channel_counts()
        devs = sorted(dev_channels)
        di = self._choose("Output device", devs)
        if di is None:
            return
        device = devs[di]
        max_ch = dev_channels.get(device, 1)
        channel_opts = ["Mono (all)"] + [str(i) for i in range(max_ch)]
        ci = self._choose("Channel", channel_opts)
        if ci is None:
            return
        channel = "all" if ci == 0 else int(channel_opts[ci])
        cfg = settings.set_translation(
            settings.read_config(paths.config_path()), code,
            tts_voice=voice["id"], output_device=device, output_channel=channel)
        installed = models.installed_voices(paths.models_dir()) | {voice["id"]}
        try:
            settings.validate_translations(cfg, installed, dev_channels)
        except ValueError as e:
            self._alert(str(e))
            return
        settings.write_config(paths.config_path(), cfg)
        if not models.voice_present(paths.models_dir(), voice["id"]):
            self._start_voice_download(voice["id"])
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
    def _alert(self, message):
        a = NSAlert.alloc().init()
        a.setMessageText_(message)
        a.runModal()

    def _choose(self, prompt, options):
        """Modal single-choice popup. Returns the selected index, or None if cancelled."""
        if not options:
            self._alert(f"No options for {prompt}.")
            return None
        a = NSAlert.alloc().init()
        a.setMessageText_(prompt)
        a.addButtonWithTitle_("OK")
        a.addButtonWithTitle_("Cancel")
        popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, 280, 26))
        popup.addItemsWithTitles_(list(options))
        a.setAccessoryView_(popup)
        if a.runModal() == 1000:  # NSAlertFirstButtonReturn
            return popup.indexOfSelectedItem()
        return None

    # --- voice actions --------------------------------------------------------
    def _selected_voice_id(self):
        row = self._v_table.selectedRow()
        if 0 <= row < len(self._catalog):
            return self._catalog[row]["id"]
        return None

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
