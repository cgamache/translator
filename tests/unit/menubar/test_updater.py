from trbc_menubar.updater import Updater, FEED_URL, sparkle_framework_path


def test_feed_url_points_at_gh_pages_appcast():
    assert FEED_URL == (
        "https://raw.githubusercontent.com/cgamache/translator/gh-pages/appcast.xml")


def test_updater_without_start_is_inactive_noop():
    # Constructed but not started (e.g. unbundled / Sparkle absent): the menu action
    # must be a harmless no-op, never raise.
    u = Updater()
    assert u.active is False
    u.check_for_updates()  # must not raise


def test_sparkle_framework_path_returns_path_or_none():
    # Smoke: resolution never raises and yields None or an existing directory.
    import os
    p = sparkle_framework_path()
    assert p is None or os.path.isdir(p)
