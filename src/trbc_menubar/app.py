import logging
import sys
import threading
import rumps

from trbc_menubar import paths, keychain, settings, models
from trbc_menubar.__about__ import __version__
from trbc_menubar.controller import Controller
from trbc_menubar.transcript_window import TranscriptWindows
from trbc_menubar.settings_window import SettingsWindow
from trbc_menubar.updater import Updater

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
        # Sparkle auto-updates only run from the real app bundle (Info.plist carries
        # the feed/key); starting it unbundled would just log a no-op.
        self._updater = Updater()
        if getattr(sys, "frozen", False):
            self._updater.start()
        self._transcripts = None          # TranscriptWindows, built lazily / at launch
        self._settings_window = None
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
        # rumps' `self.menu = [...]` setter APPENDS (calls Menu.update); it never
        # clears. _build_menu runs on every toggle/launch, so without clearing first
        # the whole menu stacks another copy each time. Clear, then rebuild.
        self.menu.clear()
        self.menu = [
            rumps.MenuItem(f"TRBC Translator {__version__}"),  # disabled (no callback)
            None,
            rumps.MenuItem("Start", callback=self._start),
            rumps.MenuItem("Stop", callback=self._stop),
            None,
            self._transcripts_menu(),
            rumps.MenuItem("Settings…", callback=self._open_settings),
            rumps.MenuItem("Set API Key…", callback=self._set_key),
            None,
            rumps.MenuItem("Check for Updates…", callback=self._check_for_updates),
            rumps.MenuItem("Quit", callback=self._quit),
        ]

    def _check_for_updates(self, _):
        self._updater.check_for_updates()

    def _transcripts_menu(self):
        item = rumps.MenuItem("Transcripts")
        if self._transcripts is None:
            cfg = settings.read_config(paths.config_path())
            self._transcripts = TranscriptWindows(
                settings.transcripts_dir(cfg), settings.enabled_translations(cfg))
        for key in self._transcripts.keys():
            mi = rumps.MenuItem(self._transcripts.title(key),
                                callback=lambda s, k=key: self._toggle_transcript(k))
            mi.state = 1 if self._transcripts.is_visible(key) else 0
            item.add(mi)
        item.add(None)
        item.add(rumps.MenuItem(self._transcripts.show_all_label(),
                                callback=self._toggle_all_transcripts))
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
            self._launch()
            return
        # Download off the main thread so the UI stays responsive; _tick launches
        # the pipeline once the download finishes.
        self._pending_codes = codes
        self._phase = "downloading"
        self.title = DOWNLOADING
        threading.Thread(target=self._download_worker,
                         args=(stt_model, list(voice_ids)), daemon=True).start()

    def _stop(self, _):
        # Cancel any in-flight download so its completion in _tick does not
        # auto-launch the pipeline after the user has asked to stop. The worker
        # thread may still set _phase="ready" later, but with _pending_codes
        # cleared, _tick simply returns to IDLE without launching.
        self._phase = None
        self._pending_codes = None
        self._controller.stop()
        self.title = IDLE

    def _toggle_transcript(self, key):
        self._transcripts.toggle(key)
        self._build_menu()  # refresh checkmarks + Show/Hide All label

    def _toggle_all_transcripts(self, _):
        self._transcripts.show_all_or_hide_all()
        self._build_menu()

    def _open_settings(self, _):
        if self._settings_window is None:
            self._settings_window = SettingsWindow.alloc().init()
        self._settings_window.show()

    def _set_key(self, _):
        resp = rumps.Window("Enter your Anthropic API key:", "API Key",
                            secure=True, dimensions=(360, 24)).run()
        if resp.clicked and resp.text.strip():
            keychain.set_key(resp.text.strip())
            rumps.alert("API key saved to Keychain.")

    def _download_worker(self, stt_model, voice_ids):
        # Runs on a background thread. Must NOT touch AppKit/rumps state directly;
        # it only sets self._phase, which the main-thread _tick reads.
        try:
            if not models.stt_present(paths.models_dir(), stt_model):
                models.download_stt(stt_model, paths.models_dir())
            for vid in voice_ids:
                if not models.voice_present(paths.models_dir(), vid):
                    models.download_voice(vid, paths.models_dir())
            self._phase = "ready"
        except Exception:
            logger.exception("Model download failed")
            self._phase = "failed"

    def _launch(self):
        self._controller.start(env_extra={"ANTHROPIC_API_KEY": keychain.get_key()})
        # Rebuild the transcript windows for the set we're actually starting with.
        # Close any windows the old manager had open so they aren't orphaned on screen.
        if self._transcripts is not None:
            self._transcripts.close_all()
        cfg = settings.read_config(paths.config_path())
        self._transcripts = TranscriptWindows(
            settings.transcripts_dir(cfg), settings.enabled_translations(cfg))
        self._build_menu()
        self.title = RUNNING

    def _quit(self, _):
        self._controller.stop()
        rumps.quit_application()

    # --- timer ---------------------------------------------------------------------

    def _tick(self, _):
        if self._transcripts is not None:
            self._transcripts.poll()
        if self._settings_window is not None:
            self._settings_window.poll()
        if self._phase == "ready":
            self._phase = None
            codes, self._pending_codes = self._pending_codes, None
            if codes is not None:
                self._launch()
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
