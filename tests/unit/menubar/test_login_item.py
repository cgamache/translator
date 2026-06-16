from unittest.mock import patch
from trbc_menubar import login_item


def test_render_plist_contains_label_and_args():
    xml = login_item.render_plist(
        label="com.trbc.translator",
        program_args=["/Applications/TRBC Translator.app/Contents/MacOS/TRBC Translator"],
        run_at_load=True)
    assert "com.trbc.translator" in xml
    assert "<key>RunAtLoad</key>" in xml
    assert "<true/>" in xml
    assert "/Applications/TRBC Translator.app/Contents/MacOS/TRBC Translator" in xml


def test_enable_writes_plist_and_bootstraps(tmp_path):
    plist = tmp_path / "com.trbc.translator.plist"
    with patch("trbc_menubar.login_item.plist_path", return_value=plist), \
         patch("trbc_menubar.login_item.subprocess.run") as run:
        login_item.enable(["/Applications/TRBC Translator.app/Contents/MacOS/TRBC Translator"])
        assert plist.exists()
        assert login_item.is_enabled() is True
        run.assert_called()  # launchctl bootstrap invoked


def test_disable_removes_plist(tmp_path):
    plist = tmp_path / "com.trbc.translator.plist"
    plist.write_text("x")
    with patch("trbc_menubar.login_item.plist_path", return_value=plist), \
         patch("trbc_menubar.login_item.subprocess.run"):
        login_item.disable()
        assert not plist.exists()
        assert login_item.is_enabled() is False


def test_render_plist_escapes_xml_special_chars():
    xml = login_item.render_plist(
        label="com.trbc.translator",
        program_args=["/Applications/TRBC & Tools/run"],
        run_at_load=True)
    assert "&amp;" in xml
    assert "TRBC & Tools" not in xml
