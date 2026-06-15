from trbc_menubar import settings


def test_load_prefs_returns_defaults_when_absent(tmp_path):
    prefs = settings.load_prefs(tmp_path / "prefs.json")
    assert prefs == {"launch_at_login": False, "start_on_launch": False}


def test_save_then_load_round_trips(tmp_path):
    p = tmp_path / "prefs.json"
    settings.save_prefs(p, {"launch_at_login": True, "start_on_launch": False})
    assert settings.load_prefs(p) == {"launch_at_login": True, "start_on_launch": False}


def test_load_prefs_fills_missing_keys_with_defaults(tmp_path):
    p = tmp_path / "prefs.json"
    p.write_text('{"launch_at_login": true}')
    assert settings.load_prefs(p) == {"launch_at_login": True, "start_on_launch": False}
