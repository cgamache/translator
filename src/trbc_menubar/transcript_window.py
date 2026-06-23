from pathlib import Path
from AppKit import (
    NSApp, NSWindow, NSScrollView, NSTextView, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect,
)
from trbc_menubar.transcripts import streams_for, show_all_label


class TranscriptWindow:
    """A scrolling NSTextView that tails ONE transcript file (one language)."""

    def __init__(self, transcripts_dir: Path, key: str, title: str):
        self._dir = Path(transcripts_dir)
        self._file = f"{key}.txt"
        self._title = title
        self._offset = 0
        self._window = None
        self._textview = None

    def _build(self) -> None:
        rect = NSMakeRect(200, 200, 480, 420)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_(self._title)
        # Keep the window alive across a user close (red X). Default releasedWhenClosed
        # would dealloc it while we still hold _window/_textview proxies, and poll()
        # dereferences them every second -> use-after-free segfault.
        self._window.setReleasedWhenClosed_(False)
        scroll = NSScrollView.alloc().initWithFrame_(rect)
        scroll.setHasVerticalScroller_(True)
        self._textview = NSTextView.alloc().initWithFrame_(rect)
        self._textview.setEditable_(False)
        scroll.setDocumentView_(self._textview)
        self._window.setContentView_(scroll)

    def show(self) -> None:
        if self._window is None:
            self._build()
        self._window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)
        self._window.orderFrontRegardless()

    def hide(self) -> None:
        if self._window is not None:
            self._window.orderOut_(None)

    def is_visible(self) -> bool:
        return self._window is not None and self._window.isVisible()

    def poll(self) -> None:
        if not self.is_visible():
            return
        path = self._dir / self._file
        if not path.exists():
            return
        size = path.stat().st_size
        if size < self._offset:      # rotated/truncated — re-read from the top
            self._offset = 0
        if size <= self._offset:
            self._offset = size
            return
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(self._offset)
            new = f.read()
        self._offset = size
        for line in new.splitlines():
            if line.strip():
                self._append(line + "\n")

    def _append(self, text: str) -> None:
        storage = self._textview.textStorage()
        storage.beginEditing()
        storage.replaceCharactersInRange_withString_((storage.length(), 0), text)
        storage.endEditing()
        self._textview.scrollRangeToVisible_((storage.length(), 0))


class TranscriptWindows:
    """Owns one TranscriptWindow per stream (English + each enabled translation)."""

    def __init__(self, transcripts_dir: Path, enabled_translations):
        self._streams = streams_for(enabled_translations)
        self._windows = {
            key: TranscriptWindow(transcripts_dir, key, title)
            for key, title in self._streams
        }

    def keys(self):
        return [k for k, _ in self._streams]

    def title(self, key):
        return dict(self._streams)[key]

    def toggle(self, key):
        w = self._windows[key]
        w.hide() if w.is_visible() else w.show()

    def is_visible(self, key):
        return self._windows[key].is_visible()

    def n_visible(self):
        return sum(1 for w in self._windows.values() if w.is_visible())

    def show_all_label(self):
        return show_all_label(len(self._windows), self.n_visible())

    def show_all_or_hide_all(self):
        if self.n_visible() >= len(self._windows):
            for w in self._windows.values():
                w.hide()
        else:
            for w in self._windows.values():
                w.show()

    def close_all(self):
        for w in self._windows.values():
            w.hide()

    def poll(self):
        for w in self._windows.values():
            w.poll()
