# Control Surface & Installer — Design (2026-06-14)

## Overview

Add a macOS **menu-bar control surface** and a **self-contained DMG installer** on top of
the existing TRBC Translator pipeline. The pipeline (capture → VAD chunk → faster-whisper
STT → Claude translation → Piper TTS → output, with device resilience) stays as-is and runs
as a child process; the menu-bar app starts/stops and configures it.

### Goals
- Start / Stop translation from the status bar (Stop fully releases audio devices).
- Configure input/output devices, and **change them on the fly** without a model reload.
- Store the Anthropic API key **securely in the macOS Keychain**.
- **Live transcript window** (English + Spanish, updating in real time).
- **Launch at login** (toggle) and **launch mode** (start translating on launch, or idle).
- **Models downloaded on first launch with tracked progress**, and re-downloadable anytime.
- **DMG installer** (drag to Applications), self-contained app bundle, ad-hoc signed.

### Non-goals (YAGNI)
- Windows/Linux. macOS only.
- Apple Developer ID signing / notarization now (build structured to add later).
- Auto-update, crash telemetry, multi-user accounts.
- A full settings GUI beyond what's listed (devices, key, modes, models).

## Architecture

Approach **A** (approved): the menu-bar app controls the pipeline as a **child process**.

```
┌──────────────────────────────────────────────┐
│  trbc-menubar  (rumps, AppKit run loop)        │
│   • menu: Start/Stop, devices, transcripts,    │
│     settings, API key, re-download, quit       │
│   • status icon reflects state                 │
│   • Keychain (keyring)  • prefs.json           │
│   • model manager + progress window            │
│   • transcript window (tails files)            │
└───────────┬───────────────────▲────────────────┘
   spawn/kill │           tail    │ transcript files
   (Popen,    │  SIGHUP (device   │ (english.txt / es.txt)
   SIGTERM)   ▼  change), env key │
        ┌─────────────────────────┴──────────────┐
        │  python -m trbc  (pipeline child)        │
        │   • reads config.yaml + ANTHROPIC_API_KEY│
        │   • SIGHUP → reload devices, live reopen │
        │   • writes transcripts to app data dir   │
        └──────────────────────────────────────────┘
```

Rationale: clean device release on Stop (kill the child), process isolation (a pipeline
crash can't take down the UI), live device switching without the ~15 s Whisper reload (SIGHUP
reuses the device-resilience layer), and an all-Python stack that bundles together.

## Components

### 1. `trbc_menubar` (new package, `src/trbc_menubar/`)
The status-bar app (`rumps`). Kept thin — UI wiring only; all logic lives in the testable
modules below so the GUI itself needs no unit tests.

- **Menu**: Start / Stop · Input device ▸ (live list) · Output device ▸ (live list) ·
  Show Transcripts · Settings (Launch at login ✓, Start on launch ✓) · Set API Key… ·
  Re-download models · Quit.
- **Status icon**: idle / running / starting / error (template image or emoji glyph).
- Polls the child (`Popen.poll()`) on a timer to detect crashes → error state.

### 2. `controller.py` — pipeline child lifecycle
- `start()`: inject API key from Keychain into env, `Popen([sys.executable, "-m", "trbc"])`
  with the app data dir as cwd so transcripts land in a known place.
- `stop()`: SIGTERM, wait up to ~3 s, then SIGKILL. Returns when devices are released.
- `is_running()`, `apply_devices()`: write selected devices to config, `os.kill(pid, SIGHUP)`.
- Pure logic over an injected "process runner" so it's unit-testable with a fake runner.

### 3. `keychain.py` — secure API key
- Thin wrapper over `keyring` (service `trbc-translator`, account `anthropic_api_key`).
- `get_key()`, `set_key(value)`, `has_key()`. Never writes the key to disk/plaintext.
- Injected as `ANTHROPIC_API_KEY` into the child env only.

### 4. `settings.py` — app preferences + device config
- **Device/voice/model** live in `config.yaml` (shared with the pipeline) — device changes
  update this file, then SIGHUP the child.
- **App-only prefs** (`launch_at_login`, `start_on_launch`) in `prefs.json` under the app
  support dir. Simple load/save; defaults if absent.
- **App data dir**: `~/Library/Application Support/TRBC Translator/`. On first run, seed a
  `config.yaml` here from a bundled default; the pipeline child is launched with this as cwd
  so it reads this config. `prefs.json`, `transcripts/`, `models/`, and `pipeline.log` also
  live here. (In dev, the repo `config.yaml`/`models/` are used as-is.)

### 5. `login_item.py` — launch at login
- Manage a `LaunchAgent` plist at `~/Library/LaunchAgents/com.trbc.translator.plist`.
- `enable()` writes the plist (RunAtLoad=true, program = the app) + `launchctl bootstrap`;
  `disable()` removes it + `launchctl bootout`; `is_enabled()` checks file presence.
- Plist generation is a pure function (testable); launchctl calls are isolated.

### 6. `models.py` — first-launch download + repair
- Models live in a **managed dir** (`<app data>/models/`): faster-whisper is pointed there
  via `download_root`, and the Piper `.onnx` voice is downloaded there — so presence checks
  and repair are deterministic (not dependent on the shared `~/.cache/huggingface`).
- `models_present()`: checks the configured Whisper model and the Piper voice exist there.
- `download(progress_cb)`: downloads Whisper (via `huggingface_hub` with a progress hook) and
  the Piper voice (`piper.download_voices.download_voice`), reporting bytes/percent to `cb`.
- `repair()`: delete + re-download. Exposed as "Re-download models" menu item.
- On app launch: if `not models_present()` → show **progress window** and download before
  enabling Start. Download is **always available** via the menu (repair).

### 7. `transcript_window.py` — live transcripts
- A **PyObjC `NSWindow` with a scrolling `NSTextView`** (PyObjC is already a `rumps`
  dependency — no new packages). English + Spanish shown together.
- Tailed via a `rumps.Timer` (cooperates with the app's AppKit run loop): read new bytes
  since the last offset from `transcripts/english.txt` and `transcripts/<lang>.txt` in the
  app data dir, append to the text view, autoscroll.
- Read-only; "Clear" button; closing it doesn't stop translation.

### 8. Pipeline change — `src/trbc/__main__.py`
- Add a **SIGHUP handler**: re-read device names from `config.yaml`, update
  `capture._config.input_device` and each `output._device`, then trigger the orchestrator's
  coordinated reconnect (`_reset_audio`) → streams reopen by name, **no model reload**.
- Add an optional model-download **progress hook** path used by the app's first-launch flow
  (or keep download in `models.py` and have the child assume models present).
- Otherwise unchanged.

### 9. Packaging — `setup.py` (py2app) + `make` targets
- `make app`: `py2app` builds `TRBC Translator.app` bundling Python + all deps (numpy,
  sounddevice, faster-whisper/ctranslate2, piper-tts/onnxruntime, anthropic, rumps, keyring,
  pyyaml, dotenv). Ad-hoc signed (`codesign -s -`).
- `make dmg`: build a DMG (create-dmg or hdiutil) with the app + Applications symlink.
- Models are **not** bundled — downloaded on first launch (keeps the DMG modest).
- Structured so a real Developer ID + `notarytool` step can be added later (a signing var in
  the build).

## Control & data flow

- **Start**: app reads Keychain key → spawns child with key in env + cwd=app data dir → status
  "running"; child loads models (~10–20 s, shown as "starting") then runs.
- **Stop**: SIGTERM → child's existing handler stops cleanly, releases devices → SIGKILL
  fallback → status "stopped".
- **Change device (running)**: app writes device to `config.yaml` → SIGHUP → child reopens
  that stream by name via the resilience layer. (Stopped: just saved; applied on next Start.)
- **Transcripts**: child writes files; window tails them. No IPC protocol needed.
- **API key**: stored in Keychain; injected only into the child env at Start.

## Error handling
- **No API key**: Start is disabled with a "Set API Key…" prompt; menu shows the state.
- **Models missing/partial**: first-launch flow downloads with progress; failure → error +
  Retry; partial/corrupt → "Re-download models" repairs.
- **Child crash**: poll detects exit → status "error", user can Start again (no silent
  auto-restart loop). Log child stderr to a rotating log in the app data dir.
- **Device offline**: handled by the pipeline's existing strict/resilient device layer; the
  app's device list reflects currently available devices (refreshed when the menu opens).
- **launchctl/Keychain failures**: surfaced as a menu notification; non-fatal.

## Testing
- **Unit-tested (logic modules):** `controller` (fake process runner: start/stop/SIGHUP,
  key injection), `keychain` (mock `keyring`), `settings`/`prefs` (tmp dir round-trip),
  `login_item` (plist generation = pure function; launchctl mocked), `models`
  (`models_present` + `download` with mocked downloaders + progress callback), and the
  pipeline **SIGHUP device-reconfigure** (mock capture/output, assert reconnect called).
- **Not unit-tested:** the `rumps` GUI and `py2app`/DMG build — covered by a manual test
  checklist (install from DMG, first-launch download, start/stop, device hot-swap, key entry,
  transcript window, login toggle).
- Run on CI-safe paths (no audio/network) via mocks, consistent with the existing suite.

## Phasing
- **Phase 1 — Control surface** (runnable via `python -m trbc_menubar`): components 1–8.
  Fully usable and testable before packaging.
- **Phase 2 — Packaging/installer**: component 9 (py2app, DMG, first-launch download UI),
  ad-hoc signing, manual install test.

## Open risks
- `py2app` bundling of native libs (`ctranslate2`, `onnxruntime`, `sounddevice`/PortAudio,
  `espeak-ng-data` for Piper) can need explicit `includes`/`resources` tuning — expect
  iteration in Phase 2.
- Gatekeeper on ad-hoc-signed apps: first open requires right-click → Open (documented for
  the user); acceptable for own/church Macs.
- rumps runs one AppKit run loop; the transcript window and timers must cooperate with it
  (use rumps timers, not a separate asyncio loop, in the app process).
