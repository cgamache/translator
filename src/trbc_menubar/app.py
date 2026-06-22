import logging
import threading
import rumps

from trbc_menubar import (
    paths, keychain, settings, models, login_item,
)
from trbc_menubar.controller import Controller
from trbc_menubar.transcript_window import TranscriptWindow
from trbc_menubar.voice_window import VoiceWindow

logger = logging.getLogger(__name__)

IDLE, RUNNING, ERROR, DOWNLOADING = "Idle", "Running", "Downloading…", "Error"


def _set_dock_icon():
    """Set the runtime Dock icon when running unbundled (the .icns only applies
    inside a py2app bundle). No-op if AppKit isn't available."""
    try:
        from AppKit import NSApplication, NSImage
        path = str(paths.resource_path("app.png"))
        image = NSImage.alloc().initWithContentsOfFile_(path)
        if image is not None:
            NSApplication.sharedApplication().setApplicationIconImage_(image)
    except Exception:
        logger.exception("Could not set Dock icon")


class TRBCApp(rumps.App):
    def __init__(self):
        # title (not name) carries the visible state word — with an icon present,
        # rumps no longer falls back to showing the name, so title must be set.
        super().__init__("TRBC Translator", title=IDLE,
                         icon=str(paths.resource_path("tray.png")),
                         template=True, quit_button=None)
        _set_dock_icon()
        self._controller = Controller(app_dir=paths.app_data_dir())
        self._transcripts = None
        self._voices = None
        self._phase = None            # None | "downloading" | "ready" | "failed"
        self._pending_codes = None    # transcript codes to launch with after a download
        settings.ensure_config(paths.config_path())
        self._build_menu()
        self._timer = rumps.Timer(self._tick, 1.0)
        self._timer.start()
        prefs = settings.load_prefs(paths.prefs_path())
        if prefs.get("start_on_launch") and keychain.has_key():
            self._start(None)

    # --- menu construction ---------------------------------------------------------

    def _build_menu(self):
        self.menu = [
            rumps.MenuItem("Start", callback=self._start),
            rumps.MenuItem("Stop", callback=self._stop),
            None,
            self._device_menu("Input device", self._set_input),
            self._device_menu("Output device", self._set_output),
            self._translations_menu(),
            None,
            rumps.MenuItem("Show Transcripts", callback=self._show_transcripts),
            self._settings_menu(),
            rumps.MenuItem("Set API Key…", callback=self._set_key),
            rumps.MenuItem("Re-download models", callback=self._redownload),
            None,
            rumps.MenuItem("Quit", callback=self._quit),
        ]

    def _device_menu(self, title, setter):
        import sounddevice as sd
        item = rumps.MenuItem(title)
        kind = "input" if "Input" in title else "output"
        for d in sd.query_devices():
            ch = d["max_input_channels"] if kind == "input" else d["max_output_channels"]
            if ch > 0:
                item.add(rumps.MenuItem(
                    d["name"], callback=lambda s, n=d["name"]: setter(n)))
        return item

    def _translations_menu(self):
        item = rumps.MenuItem("Translations")
        cfg = settings.read_config(paths.config_path())
        for t in settings.list_translations(cfg):
            ch = t["output_channel"] if t["output_channel"] is not None else "?"
            label = f"{t['name']} — ch {ch} ({t['tts_voice']})"
            mi = rumps.MenuItem(label, callback=lambda s, c=t["code"]: self._toggle(c))
            mi.state = 1 if t["enabled"] else 0
            item.add(mi)
        item.add(None)
        item.add(rumps.MenuItem("Manage voices…", callback=self._manage_voices))
        return item

    def _settings_menu(self):
        item = rumps.MenuItem("Settings")
        prefs = settings.load_prefs(paths.prefs_path())
        lal = rumps.MenuItem("Launch at login", callback=self._toggle_login)
        lal.state = 1 if prefs["launch_at_login"] else 0
        sol = rumps.MenuItem("Start on launch", callback=self._toggle_start_mode)
        sol.state = 1 if prefs["start_on_launch"] else 0
        item.add(lal)
        item.add(sol)
        return item

    # --- actions -------------------------------------------------------------------

    def _start(self, _):
        if not keychain.has_key():
            rumps.alert("Set your Anthropic API key first (Set API Key…).")
            return
        if self._phase == "downloading" or self._controller.is_running():
            return
        cfg = settings.read_config(paths.config_path())
        enabled = settings.enabled_translations(cfg)
        codes = [t["code"] for t in enabled]
        voice_ids = [t["tts_voice"] for t in enabled]
        stt_model = cfg.get("stt", {}).get("model", "small.en")
        if models.models_present(paths.models_dir(), stt_model, voice_ids):
            self._launch(codes)
            return
        # Download off the main thread so the UI stays responsive; _tick launches
        # the pipeline once the download finishes.
        self._pending_codes = codes
        self._phase = "downloading"
        self.title = DOWNLOADING
        threading.Thread(target=self._download_worker,
                         args=(stt_model, list(voice_ids), False), daemon=True).start()

    def _stop(self, _):
        # Cancel any in-flight download so its completion in _tick does not
        # auto-launch the pipeline after the user has asked to stop. The worker
        # thread may still set _phase="ready" later, but with _pending_codes
        # cleared, _tick simply returns to IDLE without launching.
        self._phase = None
        self._pending_codes = None
        self._controller.stop()
        self.title = IDLE

    def _set_input(self, name):
        settings.set_input_device(paths.config_path(), name)
        self._controller.reload()

    def _set_output(self, name):
        settings.set_output_device(paths.config_path(), name)
        self._controller.reload()

    def _toggle(self, code):
        cfg = settings.read_config(paths.config_path())
        current = {t["code"]: t["enabled"] for t in settings.list_translations(cfg)}
        cfg = settings.set_translation(cfg, code, enabled=not current[code])
        settings.write_config(paths.config_path(), cfg)
        self._build_menu()  # refresh checkmarks; applies on next Start
        rumps.alert("Translation change applies on the next Start.")

    def _show_transcripts(self, _):
        cfg = settings.read_config(paths.config_path())
        codes = [t["code"] for t in settings.enabled_translations(cfg)]
        if self._transcripts is None:
            self._transcripts = TranscriptWindow(paths.transcripts_dir(), codes)
        self._transcripts.show()

    def _manage_voices(self, _):
        if self._voices is None:
            self._voices = VoiceWindow(paths.models_dir())
        self._voices.show()

    def _set_key(self, _):
        resp = rumps.Window("Enter your Anthropic API key:", "API Key",
                            secure=True, dimensions=(360, 24)).run()
        if resp.clicked and resp.text.strip():
            keychain.set_key(resp.text.strip())
            rumps.alert("API key saved to Keychain.")

    def _download_worker(self, stt_model, voice_ids, repair):
        # Runs on a background thread. Must NOT touch AppKit/rumps state directly;
        # it only sets self._phase, which the main-thread _tick reads.
        try:
            if repair:
                models.repair(paths.models_dir(), stt_model, voice_ids)
            else:
                if not models.stt_present(paths.models_dir(), stt_model):
                    models.download_stt(stt_model, paths.models_dir())
                for vid in voice_ids:
                    if not models.voice_present(paths.models_dir(), vid):
                        models.download_voice(vid, paths.models_dir())
            self._phase = "ready"
        except Exception:
            logger.exception("Model download failed")
            self._phase = "failed"

    def _launch(self, codes):
        self._controller.start(env_extra={"ANTHROPIC_API_KEY": keychain.get_key()})
        if self._transcripts is None:
            self._transcripts = TranscriptWindow(paths.transcripts_dir(), codes)
        self.title = RUNNING

    def _redownload(self, _):
        if self._phase == "downloading":
            return
        cfg = settings.read_config(paths.config_path())
        voice_ids = [t["tts_voice"] for t in settings.list_translations(cfg)]
        stt_model = cfg.get("stt", {}).get("model", "small.en")
        self._pending_codes = None       # repair only; do not auto-start
        self._phase = "downloading"
        self.title = DOWNLOADING
        threading.Thread(target=self._download_worker,
                         args=(stt_model, list(voice_ids), True), daemon=True).start()

    def _toggle_login(self, sender):
        prefs = settings.load_prefs(paths.prefs_path())
        new = not prefs["launch_at_login"]
        if new:
            login_item.enable(["/usr/bin/open", "-a", "TRBC Translator"])
        else:
            login_item.disable()
        prefs["launch_at_login"] = new
        settings.save_prefs(paths.prefs_path(), prefs)
        sender.state = 1 if new else 0

    def _toggle_start_mode(self, sender):
        prefs = settings.load_prefs(paths.prefs_path())
        prefs["start_on_launch"] = not prefs["start_on_launch"]
        settings.save_prefs(paths.prefs_path(), prefs)
        sender.state = 1 if prefs["start_on_launch"] else 0

    def _quit(self, _):
        self._controller.stop()
        rumps.quit_application()

    # --- timer ---------------------------------------------------------------------

    def _tick(self, _):
        if self._transcripts is not None:
            self._transcripts.poll()
        if self._voices is not None:
            self._voices.poll()
        if self._phase == "ready":
            self._phase = None
            codes, self._pending_codes = self._pending_codes, None
            if codes is not None:
                self._launch(codes)
            else:
                self.title = IDLE
        elif self._phase == "failed":
            self._phase = None
            self._pending_codes = None
            rumps.alert("Model download failed. Check your connection and try again.")
            self.title = IDLE
        elif self._phase != "downloading" and self.title == RUNNING \
                and not self._controller.is_running():
            self.title = ERROR
