# py2app entry point. Kept thin so the bundle has a top-level script; all logic is
# in trbc_menubar.__main__.run (which also serves `python -m trbc_menubar`).
from trbc_menubar.__main__ import run

run()
