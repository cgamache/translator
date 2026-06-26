from setuptools import setup

from trbc_menubar.__about__ import __version__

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
    },
    # Whole packages (with their data files and dylibs) py2app must bundle.
    "packages": [
        "trbc", "trbc_menubar",
        "faster_whisper", "ctranslate2", "onnxruntime", "av", "piper",
        "sounddevice", "anthropic", "rumps", "keyring", "numpy", "yaml", "dotenv",
    ],
    "includes": ["webrtcvad", "objc", "AppKit", "Foundation"],
}

setup(app=APP, options={"py2app": OPTIONS}, setup_requires=["py2app"])
