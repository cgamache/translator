import sys

from setuptools import setup
from py2app.build_app import py2app as _py2app

from trbc_menubar.__about__ import __version__

# py2app's modulegraph recursively walks each module's AST; some deps (numpy,
# onnxruntime) nest deeply enough to blow the default limit. Raise it for the build.
sys.setrecursionlimit(10000)

SPARKLE_VERSION = "2.6.4"  # keep in sync with scripts/fetch_sparkle.sh
SPARKLE_FRAMEWORK = f"build/sparkle/{SPARKLE_VERSION}/Sparkle.framework"

# Sparkle appcast feed (served from the gh-pages branch via raw.githubusercontent).
SU_FEED_URL = "https://raw.githubusercontent.com/cgamache/translator/gh-pages/appcast.xml"
# EdDSA public key for verifying updates. Fill in with the value `make keys` prints
# (Sparkle refuses updates without it); empty is fine until the first signed release.
SU_PUBLIC_ED_KEY = "z+1RiKlZQ2eKMB/6Drmdim4pdsotm1/fLb5CYkOd0gI="


class py2app(_py2app):
    """setuptools fills install_requires from pyproject [project].dependencies, but
    py2app rejects install_requires (it bundles everything). Clear it before py2app
    inspects it in finalize_options."""

    def finalize_options(self):
        self.distribution.install_requires = None
        super().finalize_options()


APP = ["app_main.py"]

OPTIONS = {
    "argv_emulation": False,
    "iconfile": "src/trbc_menubar/resources/app.icns",
    "plist": {
        "CFBundleName": "TRBC Translator",
        "CFBundleDisplayName": "TRBC Translator",
        "CFBundleIdentifier": "org.trbc.translator",
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "LSUIElement": True,           # menu-bar agent, no Dock tile
        "LSMinimumSystemVersion": "14.0",
        "NSHighResolutionCapable": True,
        # Sparkle auto-update configuration.
        "SUFeedURL": SU_FEED_URL,
        "SUPublicEDKey": SU_PUBLIC_ED_KEY,
        "SUEnableAutomaticChecks": True,
        "SUScheduledCheckInterval": 86400,  # once a day
    },
    "frameworks": [SPARKLE_FRAMEWORK],
    # Whole packages (with their data files and dylibs) py2app must bundle.
    "packages": [
        "trbc", "trbc_menubar",
        "faster_whisper", "ctranslate2", "onnxruntime", "av", "piper",
        # sounddevice loads libportaudio.dylib from _sounddevice_data by absolute
        # path at import; that data package must stay UNZIPPED (a real file on disk)
        # or dlopen fails with errno=20 inside python3xx.zip.
        "sounddevice", "_sounddevice_data",
        "anthropic", "rumps", "keyring", "numpy", "yaml", "dotenv",
    ],
    "includes": ["webrtcvad", "objc", "AppKit", "Foundation"],
}

setup(app=APP, options={"py2app": OPTIONS}, cmdclass={"py2app": py2app})
