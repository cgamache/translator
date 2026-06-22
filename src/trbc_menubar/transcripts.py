"""Pure helpers for the per-language transcript windows. The AppKit manager lives
in transcript_window.py and calls these."""


def streams_for(enabled_translations) -> list[tuple[str, str]]:
    """(key, title) per stream: English source first, then each enabled translation.
    The key doubles as the transcript filename stem (english.txt, es.txt, ...)."""
    streams = [("english", "English")]
    for t in enabled_translations:
        streams.append((t["code"], t["name"]))
    return streams


def show_all_label(n_total: int, n_visible: int) -> str:
    return "Hide All" if n_total > 0 and n_visible >= n_total else "Show All"
