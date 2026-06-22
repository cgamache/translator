# tests/unit/menubar/test_transcripts_logic.py
from trbc_menubar.transcripts import show_all_label, streams_for


def test_show_all_label_flips_when_all_visible():
    assert show_all_label(n_total=3, n_visible=0) == "Show All"
    assert show_all_label(n_total=3, n_visible=2) == "Show All"
    assert show_all_label(n_total=3, n_visible=3) == "Hide All"
    assert show_all_label(n_total=0, n_visible=0) == "Show All"


def test_streams_for_prepends_english():
    rows = [{"code": "es", "name": "Spanish"}, {"code": "fr", "name": "French"}]
    assert streams_for(rows) == [
        ("english", "English"), ("es", "Spanish"), ("fr", "French")]
