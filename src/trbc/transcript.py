import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class TranscriptWriter:
    """Appends recognized English and each language's translation to text files for
    later examination. English → <dir>/english.txt; translation → <dir>/<code>.txt."""

    _MAX_BYTES = 5 * 1024 * 1024

    def __init__(self, directory: str = "transcripts"):
        self._dir = Path(directory)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._header = f"# --- session {datetime.now():%Y-%m-%d %H:%M:%S} ---"
        self._headered: set[Path] = set()
        logger.info("Writing transcripts to %s/", self._dir)

    def _rotate(self, path: Path) -> None:
        backup = path.parent / (path.name + ".1")
        if backup.exists():
            backup.unlink()
        path.rename(backup)
        self._headered.discard(path)

    def _append(self, path: Path, line: str) -> None:
        incoming = (line.rstrip() + "\n").encode("utf-8")
        if path not in self._headered:
            header_bytes = (self._header + "\n").encode("utf-8")
            incoming = header_bytes + incoming
        current_size = path.stat().st_size if path.exists() else 0
        if current_size + len(incoming) > self._MAX_BYTES:
            self._rotate(path)
            header_bytes = (self._header + "\n").encode("utf-8")
            incoming = header_bytes + incoming
        self._headered.add(path)
        with open(path, "ab") as f:
            f.write(incoming)

    def english(self, text: str) -> None:
        self._append(self._dir / "english.txt", text)

    def translation(self, lang_code: str, text: str) -> None:
        self._append(self._dir / f"{lang_code}.txt", text)
