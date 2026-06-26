# Packaging Phase 2a — Bundle + DMG Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Package TRBC Translator as a launchable macOS `.app` (py2app) inside a styled `.dmg`, with the menu-bar app and its child pipeline both running from the one bundle.

**Architecture:** One bundle, two run-modes. `trbc_menubar/__main__.py` dispatches to the menu-bar app or, when `TRBC_RUN_PIPELINE` is set, the `trbc` pipeline. `Controller` relaunches the bundle in pipeline mode via that env flag when frozen (since `sys.executable` is the app stub, not Python), and keeps the `-m trbc` command unchanged in dev. py2app builds the `.app`; `dmgbuild` wraps it in a DMG.

**Tech Stack:** py2app, dmgbuild (pip), rumps/PyObjC, MacPorts framework Python 3.12, `make`.

**Scope:** This is Phase 2a of the packaging spec (`docs/superpowers/specs/2026-06-25-packaging-installer-updater-design.md`). The Sparkle updater + appcast/release flow (Phase 2b) is a separate plan, written after 2a is validated and the GitHub repo/Pages exist.

---

## File Structure

- Create: `src/trbc_menubar/__about__.py` — single source of the version string.
- Modify: `src/trbc_menubar/__main__.py` — dispatcher (`chosen_mode`, `run`).
- Modify: `src/trbc_menubar/controller.py` — frozen-mode child command + `frozen` flag.
- Modify: `src/trbc_menubar/app.py` — show version in the menu.
- Create: `app_main.py` (repo root) — py2app entry that calls `run()`.
- Create: `setup_app.py` (repo root) — py2app build configuration.
- Create: `scripts/dmg_settings.py` — dmgbuild layout config.
- Modify: `Makefile` — `app`, `dmg` targets.
- Modify: `pyproject.toml` — add `py2app`, `dmgbuild` to `dev` extras.
- Modify: `tests/unit/menubar/test_controller.py` — add frozen-mode test.
- Create: `tests/unit/menubar/test_entry_dispatch.py` — `chosen_mode` tests.
- Modify: `tests/unit/menubar/test_imports.py` — version-in-menu test.

---

### Task 1: Version single-source (`__about__.py`)

**Files:**
- Create: `src/trbc_menubar/__about__.py`
- Test: `tests/unit/menubar/test_about.py`

- [ ] **Step 1: Write the failing test**

Create `tests/unit/menubar/test_about.py`:

```python
import re
from trbc_menubar.__about__ import __version__


def test_version_is_semver_string():
    assert isinstance(__version__, str)
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__), __version__
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_about.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'trbc_menubar.__about__'`

- [ ] **Step 3: Write minimal implementation**

Create `src/trbc_menubar/__about__.py`:

```python
__version__ = "0.1.0"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_about.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/__about__.py tests/unit/menubar/test_about.py
git commit -m "feat(packaging): version single-source in __about__"
```

---

### Task 2: Entry dispatcher (`__main__.py`)

The bundle's one entry must run the menu bar, or the pipeline when relaunched with
`TRBC_RUN_PIPELINE`. Imports are lazy per branch so the pipeline child does not load
AppKit/rumps.

**Files:**
- Modify: `src/trbc_menubar/__main__.py`
- Test: `tests/unit/menubar/test_entry_dispatch.py`

- [ ] **Step 1: Write the failing test**

Create `tests/unit/menubar/test_entry_dispatch.py`:

```python
from trbc_menubar.__main__ import chosen_mode


def test_pipeline_mode_when_flag_set():
    assert chosen_mode({"TRBC_RUN_PIPELINE": "1"}) == "pipeline"


def test_menubar_mode_when_flag_absent():
    assert chosen_mode({}) == "menubar"


def test_menubar_mode_when_flag_empty():
    assert chosen_mode({"TRBC_RUN_PIPELINE": ""}) == "menubar"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_entry_dispatch.py -q`
Expected: FAIL — `ImportError: cannot import name 'chosen_mode'`

- [ ] **Step 3: Write minimal implementation**

Replace the entire contents of `src/trbc_menubar/__main__.py`:

```python
import logging
import os


def chosen_mode(env) -> str:
    """Which process this launch should be: the menu-bar app, or — when the bundle
    is relaunched as the child pipeline — the 'pipeline' worker."""
    return "pipeline" if env.get("TRBC_RUN_PIPELINE") else "menubar"


def run() -> None:
    logging.basicConfig(level=logging.INFO)
    if chosen_mode(os.environ) == "pipeline":
        import asyncio
        from trbc.__main__ import main
        asyncio.run(main(transcripts=bool(os.environ.get("TRBC_TRANSCRIPTS"))))
    else:
        from trbc_menubar.app import TRBCApp
        TRBCApp().run()


if __name__ == "__main__":
    run()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_entry_dispatch.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/__main__.py tests/unit/menubar/test_entry_dispatch.py
git commit -m "feat(packaging): __main__ dispatches menubar vs pipeline by env flag"
```

---

### Task 3: Controller frozen-mode child command

In a frozen bundle, `sys.executable` is the app stub, so relaunch the bundle with
`TRBC_RUN_PIPELINE` instead of `-m trbc`. Dev behavior is unchanged.

**Files:**
- Modify: `src/trbc_menubar/controller.py`
- Test: `tests/unit/menubar/test_controller.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/unit/menubar/test_controller.py`:

```python
def test_start_frozen_relaunches_bundle_in_pipeline_mode(tmp_path):
    proc = make_proc()
    spawn = MagicMock(return_value=proc)
    c = Controller(spawn=spawn, app_dir=tmp_path, python="/Apps/TRBC.app/Contents/MacOS/TRBC",
                   frozen=True)
    c.start(env_extra={"ANTHROPIC_API_KEY": "sk-ant-1"})
    cmd = spawn.call_args.kwargs["cmd"]
    env = spawn.call_args.kwargs["env"]
    assert cmd == ["/Apps/TRBC.app/Contents/MacOS/TRBC"]  # no -m trbc
    assert env["TRBC_RUN_PIPELINE"] == "1"
    assert env["TRBC_TRANSCRIPTS"] == "1"
    assert env["ANTHROPIC_API_KEY"] == "sk-ant-1"  # key still injected


def test_start_dev_mode_unchanged(tmp_path):
    spawn = MagicMock(return_value=make_proc())
    c = Controller(spawn=spawn, app_dir=tmp_path, python="/usr/bin/python3", frozen=False)
    c.start(env_extra={})
    cmd = spawn.call_args.kwargs["cmd"]
    assert cmd == ["/usr/bin/python3", "-m", "trbc", "--transcripts"]
    assert "TRBC_RUN_PIPELINE" not in spawn.call_args.kwargs["env"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_controller.py -q`
Expected: FAIL — `TypeError: __init__() got an unexpected keyword argument 'frozen'`

- [ ] **Step 3: Write minimal implementation**

In `src/trbc_menubar/controller.py`, replace `__init__` and `start`, and add
`_child_command`:

```python
    def __init__(self, spawn=_default_spawn, app_dir: Path = None, python: str = None,
                 frozen: bool = None):
        self._spawn = spawn
        self._app_dir = Path(app_dir) if app_dir else Path.cwd()
        self._python = python or sys.executable
        # In a py2app bundle sys.executable is the app stub, not Python.
        self._frozen = getattr(sys, "frozen", False) if frozen is None else frozen
        self._proc = None

    def _child_command(self):
        """(command, extra_env) to launch the pipeline child. Frozen: relaunch the
        bundle in pipeline mode via env flags. Dev: run the module directly."""
        if self._frozen:
            return [self._python], {"TRBC_RUN_PIPELINE": "1", "TRBC_TRANSCRIPTS": "1"}
        return [self._python, "-m", "trbc", "--transcripts"], {}

    def start(self, env_extra: dict) -> None:
        if self.is_running():
            return
        cmd, child_env = self._child_command()
        env = dict(os.environ)
        env.update(child_env)
        env.update(env_extra or {})
        self._proc = self._spawn(cmd=cmd, cwd=self._app_dir, env=env)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_controller.py -q`
Expected: PASS (all controller tests, including the preserved dev-mode one)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/controller.py tests/unit/menubar/test_controller.py
git commit -m "feat(packaging): Controller relaunches bundle as pipeline child when frozen"
```

---

### Task 4: Show version in the menu

**Files:**
- Modify: `src/trbc_menubar/app.py`
- Test: `tests/unit/menubar/test_imports.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/unit/menubar/test_imports.py`:

```python
def test_menu_shows_version(tmp_path, monkeypatch):
    monkeypatch.setenv("TRBC_APP_DIR", str(tmp_path))
    from trbc_menubar import keychain
    monkeypatch.setattr(keychain, "has_key", lambda: False)  # no auto-start
    from trbc_menubar.app import TRBCApp
    from trbc_menubar.__about__ import __version__
    app = TRBCApp()
    assert f"TRBC Translator {__version__}" in app.menu  # rumps keys on item title
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_imports.py::test_menu_shows_version -q`
Expected: FAIL — the version title is not a menu key

- [ ] **Step 3: Write minimal implementation**

In `src/trbc_menubar/app.py`, add the import near the top (after the existing
`from trbc_menubar...` imports):

```python
from trbc_menubar.__about__ import __version__
```

Then in `_build_menu`, add the disabled version item as the first entries of the
list (a `rumps.MenuItem` with no callback renders disabled):

```python
    def _build_menu(self):
        # rumps' `self.menu = [...]` setter APPENDS (calls Menu.update); it never
        # clears. _build_menu runs on every toggle/launch, so without clearing first
        # the whole menu stacks another copy each time. Clear, then rebuild.
        self.menu.clear()
        self.menu = [
            rumps.MenuItem(f"TRBC Translator {__version__}"),  # disabled (no callback)
            None,
            rumps.MenuItem("Start", callback=self._start),
            rumps.MenuItem("Stop", callback=self._stop),
            None,
            self._transcripts_menu(),
            rumps.MenuItem("Settings…", callback=self._open_settings),
            rumps.MenuItem("Set API Key…", callback=self._set_key),
            None,
            rumps.MenuItem("Quit", callback=self._quit),
        ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_imports.py -q`
Expected: PASS (version test plus the existing menu-idempotency test, whose count
stays stable across rebuilds)

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/app.py tests/unit/menubar/test_imports.py
git commit -m "feat(packaging): show app version as a disabled menu item"
```

---

### Task 5: Build dependencies

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add build tools to the dev extras**

In `pyproject.toml`, under `[project.optional-dependencies]`, change the `dev` list
to include the two build tools:

```toml
dev = [
    "pytest>=8.3.0",
    "pytest-asyncio>=1.0.0",
    "pytest-mock>=3.14.0",
    "httpx>=0.27.0",
    "py2app>=0.28.8",
    "dmgbuild>=1.6.1",
]
```

- [ ] **Step 2: Install them**

Run: `.venv/bin/pip install -e ".[dev]"`
Expected: installs `py2app` and `dmgbuild` (and deps) without error.

- [ ] **Step 3: Verify they are present**

Run: `.venv/bin/pip show py2app dmgbuild | grep -E "^Name|^Version"`
Expected: shows `Name: py2app` and `Name: dmgbuild` with versions.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml
git commit -m "build(packaging): add py2app and dmgbuild dev dependencies"
```

---

### Task 6: py2app entry + build config

`app_main.py` is the bundle entry (a thin wrapper around `run()` so py2app gets a
top-level script). `setup_app.py` is the py2app configuration.

**Files:**
- Create: `app_main.py`
- Create: `setup_app.py`

- [ ] **Step 1: Create the entry script**

Create `app_main.py` (repo root):

```python
# py2app entry point. Kept thin so the bundle has a top-level script; all logic is
# in trbc_menubar.__main__.run (which also serves `python -m trbc_menubar`).
from trbc_menubar.__main__ import run

run()
```

- [ ] **Step 2: Create the py2app config**

Create `setup_app.py` (repo root):

```python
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
```

- [ ] **Step 3: Commit (build not run yet)**

```bash
git add app_main.py setup_app.py
git commit -m "build(packaging): py2app entry script and build config"
```

---

### Task 7: Makefile targets + first successful build

py2app with these native/ML libs typically needs a few iterations to resolve
missing modules/dylibs. This task includes that loop.

**Files:**
- Modify: `Makefile`

- [ ] **Step 1: Add build targets**

Add to `Makefile` (and add `app dmg` to the `.PHONY` line):

```makefile
VERSION := $(shell $(PYTHON) -c "import sys; sys.path.insert(0,'src'); from trbc_menubar.__about__ import __version__; print(__version__)")
DMGBUILD := .venv/bin/dmgbuild

app:
	rm -rf build "dist/TRBC Translator.app"
	$(PYTHON) setup_app.py py2app

dmg:
	$(DMGBUILD) -s scripts/dmg_settings.py "TRBC Translator" "dist/TRBC-Translator-$(VERSION).dmg"
```

- [ ] **Step 2: Build the app**

Run: `make app`
Expected: produces `dist/TRBC Translator.app`. If it fails to import a module at
build time, note the missing name.

- [ ] **Step 3: Launch and watch for missing-module/dylib errors**

Run: `"dist/TRBC Translator.app/Contents/MacOS/TRBC Translator"`
(Run from a terminal so stderr is visible.)
Expected eventually: the menu-bar icon appears with no `ModuleNotFoundError` /
`ImportError` / missing-dylib crash. Quit via the menu.

- [ ] **Step 4: Resolve missing pieces (iterate)**

For each `ModuleNotFoundError: No module named 'X'` or missing-dylib error:
- add `"X"` to `OPTIONS["packages"]` (if it has data/dylibs) or `OPTIONS["includes"]`
  (pure-Python leaf module) in `setup_app.py`,
- rebuild (`make app`) and relaunch (Step 3),
- repeat until the app launches cleanly.

Likely additions seen with this stack: `onnxruntime` data dirs, `ctranslate2`
dylib, `av`'s ffmpeg dylibs, `tokenizers`, `huggingface_hub`. Add them as they
surface; do not pre-add speculatively.

- [ ] **Step 5: Smoke-test the running bundle**

With the launched app: open Settings (confirm the window opens), set the API key,
and click Start. Confirm in Activity Monitor that a second `TRBC Translator` process
spawns (the frozen pipeline child) and that `~/Library/Application Support/TRBC
Translator/` gains a `config.yaml`. Stop and Quit.

- [ ] **Step 6: Commit the working build config**

```bash
git add Makefile setup_app.py
git commit -m "build(packaging): make app target builds a launchable .app bundle"
```

---

### Task 8: DMG packaging

**Files:**
- Create: `scripts/dmg_settings.py`

- [ ] **Step 1: Create the dmgbuild layout config**

Create `scripts/dmg_settings.py`:

```python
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
```

- [ ] **Step 2: Wire DMG_APP into the Makefile dmg target**

Update the `dmg` target in `Makefile` to export the app path:

```makefile
dmg:
	DMG_APP="dist/TRBC Translator.app" $(DMGBUILD) -s scripts/dmg_settings.py \
		"TRBC Translator" "dist/TRBC-Translator-$(VERSION).dmg"
```

- [ ] **Step 3: Build the DMG**

Run: `make app && make dmg`
Expected: produces `dist/TRBC-Translator-0.1.0.dmg`.

- [ ] **Step 4: Verify the DMG mounts with the expected layout**

Run: `hdiutil attach "dist/TRBC-Translator-0.1.0.dmg"`
Expected: mounts a "TRBC Translator" volume containing `TRBC Translator.app` and an
`Applications` symlink. Then: `ls -la "/Volumes/TRBC Translator"` shows both.
Detach: `hdiutil detach "/Volumes/TRBC Translator"`.

- [ ] **Step 5: Install-from-DMG smoke test**

Mount the DMG, drag the app to `/Applications` (or `cp -R`), then:
`xattr -dr com.apple.quarantine "/Applications/TRBC Translator.app"` (simulates the
right-click→Open a user does once), launch it, and confirm the menu bar appears and
Start spawns the pipeline child. Quit.

- [ ] **Step 6: Commit**

```bash
git add scripts/dmg_settings.py Makefile
git commit -m "build(packaging): dmgbuild config and make dmg target"
```

---

### Task 9: Ignore build artifacts

**Files:**
- Modify: `.gitignore`

- [ ] **Step 1: Ignore py2app/dmg output**

Append to `.gitignore`:

```gitignore
/build/
/dist/
```

- [ ] **Step 2: Verify nothing under build/ or dist/ is staged**

Run: `git status --porcelain | grep -E "build/|dist/" || echo "clean"`
Expected: `clean`

- [ ] **Step 3: Commit**

```bash
git add .gitignore
git commit -m "chore(packaging): ignore build/ and dist/"
```

---

### Task 10: Full regression

- [ ] **Step 1: Run the whole suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass (the prior 167 plus the new about/dispatch/controller/menu
tests).

- [ ] **Step 2: Final manual confirmation**

Confirm `dist/TRBC-Translator-0.1.0.dmg` exists, installs, launches, and Start runs
the pipeline. Phase 2a is complete; Phase 2b (Sparkle updater) is the next plan.

---

## Notes for the implementer

- Run everything from the repo root with the project venv (`.venv/bin/...`), the
  MacPorts framework Python 3.12. py2app requires a framework Python — MacPorts
  provides one, so no extra setup.
- Tasks 1–5 are pure TDD and CI-safe. Tasks 6–8 are build/manual: their
  "verification" is launching the bundle and reading stderr, since py2app output
  cannot be unit-tested.
- Do not bundle models — they download at runtime (STT on first Start, voices from
  the Voices tab). This keeps the DMG small and matches existing behavior.
- If `make app` cannot import `trbc_menubar.__about__` while computing `VERSION`,
  ensure `pip install -e .` has been run so the `src/` packages are importable.
