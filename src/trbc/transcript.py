import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class TranscriptWriter:
    """Appends recognized English and each language's translation to text files for
    later examination. English → <dir>/english.txt; translation → <dir>/<code>.txt."""

    def __init__(self, directory: str = "transcripts"):
        self._dir = Path(directory)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._header = f"# --- session {datetime.now():%Y-%m-%d %H:%M:%S} ---"
        self._headered: set[Path] = set()
        logger.info("Writing transcripts to %s/", self._dir)

    def _append(self, path: Path, line: str) -> None:
        if path not in self._headered:
            self._headered.add(path)
            line = f"{self._header}\n{line}"
        with open(path, "a", encoding="utf-8") as f:
            f.write(line.rstrip() + "\n")

    def english(self, text: str) -> None:
        self._append(self._dir / "english.txt", text)

    def translation(self, lang_code: str, text: str) -> None:
        self._append(self._dir / f"{lang_code}.txt", text)
