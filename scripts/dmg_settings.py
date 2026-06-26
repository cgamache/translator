import os

# dmgbuild reads module-level names. The .app to package is passed via env so the
# Makefile controls the path.
application = os.environ.get("DMG_APP", "dist/TRBC Translator.app")
appname = os.path.basename(application)

volume_name = "TRBC Translator"
format = "UDZO"  # compressed, read-only
files = [application]
symlinks = {"Applications": "/Applications"}
icon_locations = {appname: (140, 150), "Applications": (480, 150)}
window_rect = ((200, 200), (640, 360))
default_view = "icon-view"
icon_size = 96
