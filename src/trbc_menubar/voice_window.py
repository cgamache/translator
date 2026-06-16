import threading
from pathlib import Path
from AppKit import (
    NSApp, NSWindow, NSScrollView, NSTextView, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect,
)
from trbc_menubar import models


class VoiceWindow:
    """Lists the Piper catalog grouped by language with install state, and downloads a
    voice on a background thread (progress mirrored into the text view via the app timer-
    polled `status` dict)."""

    def __init__(self, models_dir: Path):
        self._models_dir = Path(models_dir)
        self._window = None
        self._textview = None
        self._catalog = []
        self._status = {}  # voice_id -> "downloading 42%" / "installed"
        self._lock = threading.Lock()

    def _build(self):
        rect = NSMakeRect(220, 220, 560, 520)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_("Manage Voices")
        scroll = NSScrollView.alloc().initWithFrame_(rect)
        scroll.setHasVerticalScroller_(True)
        self._textview = NSTextView.alloc().initWithFrame_(rect)
        self._textview.setEditable_(False)
        scroll.setDocumentView_(self._textview)
        self._window.setContentView_(scroll)

    def show(self):
        if self._window is None:
            self._build()
        try:
            self._catalog = models.list_catalog()
        except Exception:
            self._catalog = []
        self._render()
        self._window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)
        self._window.orderFrontRegardless()

    def is_visible(self):
        return self._window is not None and self._window.isVisible()

    def download(self, voice_id: str):
        """Kick off a background download; progress lands in self._status."""
        def run():
            def cb(done, total):
                pct = int(100 * done / total) if total else 0
                with self._lock:
                    self._status[voice_id] = f"downloading {pct}%"
            try:
                models.download_voice(voice_id, self._models_dir, progress_cb=cb)
                with self._lock:
                    self._status[voice_id] = "installed"
            except Exception as e:  # noqa: BLE001
                with self._lock:
                    self._status[voice_id] = f"error: {e}"
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        if self.is_visible():
            self._render()

    def _render(self):
        installed = models.installed_voices(self._models_dir)
        lines, lang = [], None
        for v in self._catalog:
            if v["language"] != lang:
                lang = v["language"]
                lines.append(f"\n== {lang} ==")
            with self._lock:
                state = self._status.get(v["id"])
            if state is None:
                state = "installed" if v["id"] in installed else \
                    f"{v['size_bytes'] // 1_000_000} MB — Download"
            lines.append(f"  {v['id']} ({v['quality']}) — {state}")
        self._textview.setString_("\n".join(lines) or "No catalog (offline?)")
