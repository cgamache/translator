import logging
import os

logger = logging.getLogger(__name__)

# Sparkle appcast feed (also baked into the bundle Info.plist as SUFeedURL). Kept
# here so non-bundle contexts and tests can reference the same value.
FEED_URL = "https://raw.githubusercontent.com/cgamache/translator/gh-pages/appcast.xml"

SPARKLE_VERSION = "2.6.4"  # keep in sync with scripts/fetch_sparkle.sh


def sparkle_framework_path():
    """Locate Sparkle.framework: the app's PrivateFrameworks dir at runtime, else the
    fetched copy under build/ when running unbundled (dev). Returns a path or None.
    Never raises."""
    candidates = []
    try:
        from Foundation import NSBundle
        priv = NSBundle.mainBundle().privateFrameworksPath()
        if priv:
            candidates.append(os.path.join(priv, "Sparkle.framework"))
    except Exception:
        pass
    candidates.append(
        os.path.join("build", "sparkle", SPARKLE_VERSION, "Sparkle.framework"))
    for p in candidates:
        if p and os.path.isdir(p):
            return p
    return None


class Updater:
    """Thin wrapper over Sparkle's SPUStandardUpdaterController. Safe to construct
    anywhere: if Sparkle can't load (unbundled, or framework missing) it logs and the
    update actions become no-ops, so the menu bar still works. Only meaningful inside
    the app bundle, whose Info.plist carries SUFeedURL / SUPublicEDKey."""

    def __init__(self):
        self._controller = None

    def start(self):
        """Load Sparkle and start its updater (reads SUFeedURL/SUPublicEDKey from the
        bundle Info.plist). Best-effort; failures disable auto-update without crashing."""
        path = sparkle_framework_path()
        if not path:
            logger.info("Sparkle.framework not found; auto-update disabled")
            return
        try:
            import objc
            from Foundation import NSBundle
            if not NSBundle.bundleWithPath_(path).load():
                logger.warning("Failed to load Sparkle.framework at %s", path)
                return
            controller_cls = objc.lookUpClass("SPUStandardUpdaterController")
            self._controller = (
                controller_cls.alloc()
                .initWithStartingUpdater_updaterDelegate_userDriverDelegate_(
                    True, None, None))
            logger.info("Sparkle updater started (feed %s)", FEED_URL)
        except Exception:
            logger.exception("Sparkle initialization failed; auto-update disabled")

    def check_for_updates(self):
        """Show Sparkle's 'check for updates' UI. No-op when Sparkle isn't active."""
        if self._controller is None:
            logger.info("Update check requested but Sparkle is not active")
            return
        self._controller.checkForUpdates_(None)

    @property
    def active(self) -> bool:
        return self._controller is not None
