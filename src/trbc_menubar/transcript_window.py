from pathlib import Path
from AppKit import (
    NSApp, NSWindow, NSScrollView, NSTextView, NSBackingStoreBuffered,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
    NSMakeRect,
)


class TranscriptWindow:
    """A scrolling NSTextView that tails english.txt + each enabled language's file.
    Driven by the app's rumps.Timer (no separate run loop)."""

    def __init__(self, transcripts_dir: Path, codes: list[str]):
        self._dir = Path(transcripts_dir)
        self._files = ["english.txt"] + [f"{c}.txt" for c in codes]
        self._offsets: dict[str, int] = {}
        self._window = None
        self._textview = None

    def _build(self) -> None:
        rect = NSMakeRect(200, 200, 640, 480)
        mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                | NSWindowStyleMaskResizable)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, NSBackingStoreBuffered, False)
        self._window.setTitle_("TRBC Transcripts")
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

    def is_visible(self) -> bool:
        return self._window is not None and self._window.isVisible()

    def poll(self) -> None:
        """Append any new lines since the last read. Called on a timer."""
        if not self.is_visible():
            return
        for fname in self._files:
            path = self._dir / fname
            if not path.exists():
                continue
            size = path.stat().st_size
            start = self._offsets.get(fname, 0)
            if size < start:        # file was rotated/truncated — re-read from the top
                start = 0
            if size <= start:
                self._offsets[fname] = size
                continue
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(start)
                new = f.read()
            self._offsets[fname] = size
            tag = "EN" if fname == "english.txt" else fname.removesuffix(".txt").upper()
            for line in new.splitlines():
                if line.strip():
                    self._append(f"[{tag}] {line}\n")

    def _append(self, text: str) -> None:
        storage = self._textview.textStorage()
        storage.beginEditing()
        storage.replaceCharactersInRange_withString_(
            (storage.length(), 0), text)
        storage.endEditing()
        self._textview.scrollRangeToVisible_((storage.length(), 0))
