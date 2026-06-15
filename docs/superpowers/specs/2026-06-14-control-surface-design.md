# Control Surface & Installer — Design (2026-06-14)

## Overview

Add a macOS **menu-bar control surface** and a **self-contained DMG installer** on top of
the existing TRBC Translator pipeline. The pipeline (capture → VAD chunk → faster-whisper
STT → Claude translation → Piper TTS → output, with device resilience) stays as-is and runs
as a child process; the menu-bar app starts/stops and configures it.

English is the **single source language**: it is transcribed once and fanned out to **one or
more target languages at the same time** (the engine already does this — one STT feeds N
`LanguagePipeline`s). The control surface adds the UI to configure those translations, manage
the per-language voices, and route each language to its own output channel.

### Goals
- Start / Stop translation from the status bar (Stop fully releases audio devices).
- Configure input/output devices, and **change them on the fly** without a model reload.
- **Configure one or more translations** (English → N languages at once), each with a chosen
  voice and a distinct **output channel** on the selected multichannel device.
- **Manage Piper voices**: browse a catalog grouped by language, download new voices with
  tracked progress, and pick a translation's voice from already-installed ones.
- Store the Anthropic API key **securely in the macOS Keychain**.
- **Live transcript window** (English + every enabled target language, updating in real time).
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
  **Translations ▸** (one toggle row per configured language + "Add translation…" + "Manage
  voices…") · Show Transcripts · Settings (Launch at login ✓, Start on launch ✓) · Set API
  Key… · Re-download models · Quit.
- **Translations ▸ submenu**: each enabled/available language shows as `✓ Spanish — ch 0
  (es_ES-sharvard-medium)`; toggling enables/disables it. "Add translation…" opens a small
  dialog (language + installed voice + output channel). "Manage voices…" opens the voice
  catalog window (component 8c). Changes write `config.yaml` and SIGHUP the child if running.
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

### 4. `settings.py` — app preferences + device/translation config
- **Device/voice/model/translations** live in `config.yaml` (shared with the pipeline) —
  changes update this file, then SIGHUP the child.
- **Translations model** (the existing `config.languages` list + `output_channel_map`): each
  translation = `{code, name, tts_voice, output_channel, enabled}`. `settings.py` exposes
  pure helpers — `list_translations()`, `add_translation()`, `set_translation(code, ...)`,
  `remove_translation()`, `enabled_translations()` — that read/validate/write this structure.
  Validation: codes unique, each enabled translation's `tts_voice` is installed, output
  channels unique across enabled translations and within the device's channel count.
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

### 6. `models.py` — STT model + voice download/repair
- Models live in a **managed dir** (`<app data>/models/`): faster-whisper is pointed there
  via `download_root`, and Piper `.onnx` voices are downloaded there — so presence checks and
  repair are deterministic (not dependent on the shared `~/.cache/huggingface`).
- **Voice catalog**: `list_catalog()` returns the available Piper voices grouped by language,
  read from the Piper voices index (`piper.download_voices` / bundled `voices.json`, refreshed
  online when reachable, falling back to the bundled copy offline). Each entry: language name,
  voice id, quality, approx size.
- `installed_voices()`: lists `.onnx` voices present in the managed dir (the pool the
  translation UI selects from). `voice_present(voice_id)`: single-voice check.
- `download_voice(voice_id, progress_cb)`: downloads one Piper voice with bytes/percent to
  `cb`. `download_stt(progress_cb)`: downloads the Whisper model.
- `models_present()`: Whisper model present **and** every enabled translation's voice present.
- `repair()`: re-download the Whisper model + all configured voices. Exposed as "Re-download
  models".
- On app launch: if `not models_present()` → show **progress window** and download the missing
  pieces before enabling Start. Voice download is **always available** via "Manage voices…".

### 7. `transcript_window.py` — live transcripts
- A **PyObjC `NSWindow` with a scrolling `NSTextView`** (PyObjC is already a `rumps`
  dependency — no new packages). English + every enabled target language shown together,
  each line prefixed with its language (e.g. `[ES]`, `[FR]`).
- Tailed via a `rumps.Timer` (cooperates with the app's AppKit run loop): read new bytes
  since the last offset from `transcripts/english.txt` and `transcripts/<code>.txt` for every
  enabled translation, append to the text view, autoscroll.
- Read-only; "Clear" button; closing it doesn't stop translation.

### 8. Pipeline change — `src/trbc/__main__.py`
- Add a **SIGHUP handler**: re-read config from `config.yaml` (input/output devices **and** the
  enabled translations / channel map), then trigger the orchestrator's coordinated reconnect
  (`_reset_audio`) → streams reopen by name, **no STT model reload**. (Enabling/disabling a
  translation at runtime adds/removes its `LanguagePipeline`; if that proves complex,
  acceptable fallback for v1 is "translation-set changes apply on next Start", with live
  SIGHUP limited to device + channel changes — documented either way.)
- Add an optional model-download **progress hook** path used by the app's first-launch flow
  (or keep download in `models.py` and have the child assume models present).
- Otherwise unchanged.

### 8b. Shared multi-channel output mixer — `src/trbc/audio/`
Because all enabled languages translate the **same** English, they **play at the same time**.
Today each `LanguagePipeline` owns its own `AudioOutput`/`OutputStream`; multiple streams to
one device with overlapping writes is unreliable. Introduce a single shared **`OutputMixer`**
for the multichannel case:
- One `OutputStream` on the configured output device, opened with `channels = max enabled
  output_channel + 1` (≤ the device's channel count), at the device's native rate.
- Each `LanguagePipeline` calls `mixer.play(channel, pcm)` instead of holding its own stream.
  The mixer resamples each clip to the device rate and **sums** active clips into their target
  channels via a callback-fed ring buffer, so concurrent languages occupy distinct channels
  without colliding.
- Keeps the existing strict/resilient device behavior (configured-only, backoff, `is_down()`,
  `clear_backoff()`, `close()`) so the orchestrator's `_device_monitor`/`_reset_audio` work
  unchanged — they now watch the single mixer instead of N outputs.
- **Single-language / single-channel** stays on today's `AudioOutput` (or a 1-channel mixer) —
  no behavior change for the current Spanish-only setup. The orchestrator picks mixer vs.
  per-pipeline output based on translation count.

### 8c. Voice catalog window — `voice_window.py` (GUI)
- A PyObjC `NSWindow` listing the catalog from `models.list_catalog()` grouped by language,
  with each voice's install state (Installed / Download). A "Download" button calls
  `models.download_voice(id, cb)` and shows a per-voice progress bar (driven by a `rumps.Timer`
  reading download state). Installed voices appear as selectable in the "Add translation…"
  dialog.
- Thin GUI over `models.py` (tested) — the window itself is covered by the manual checklist.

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
- **Add/enable a translation**: app validates (voice installed, channel free) → writes
  `config.languages` + `output_channel_map` → SIGHUP (or applies on next Start per §8). The
  child fans the shared English transcription out to the new `LanguagePipeline`, routed to its
  channel via the mixer.
- **Download a voice**: "Manage voices…" → `models.download_voice` with progress → installed
  voice becomes selectable for a translation. Independent of Start/Stop.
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
  key injection), `keychain` (mock `keyring`), `settings`/`prefs` (tmp dir round-trip) **+
  translation helpers** (add/remove/enable, unique-code/unique-channel/installed-voice
  validation), `login_item` (plist generation = pure function; launchctl mocked), `models`
  (`models_present`, `installed_voices`, `list_catalog`, `download_voice`/`download_stt` with
  mocked downloaders + progress callback), the **`OutputMixer`** (two clips on different
  channels sum to distinct channels; resample to device rate; strict/backoff behavior like
  `AudioOutput`), and the pipeline **SIGHUP reconfigure** (mock capture/output, assert
  reconnect + translation-set rebuild called).
- **Not unit-tested:** the `rumps` GUI, voice catalog window, and `py2app`/DMG build — covered
  by a manual test checklist (install from DMG, first-launch download, start/stop, device
  hot-swap, key entry, transcript window, login toggle, **add translation + download voice +
  hear N languages on N channels**).
- Run on CI-safe paths (no audio/network) via mocks, consistent with the existing suite.

## Phasing
- **Phase 1 — Control surface** (runnable via `python -m trbc_menubar`): components 1–8c
  (incl. translations UI, voice manager, and the multi-channel output mixer). Fully usable and
  testable before packaging.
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
- **CPU/cost scale with translation count.** STT runs once, but each enabled language adds a
  Claude call + a Piper synth per utterance. At the planned 4–6 languages on this CPU, expect
  the bounded-lag layer to drop stale audio more often under load; the design relies on the
  existing drop-to-live queues to stay live rather than fall behind. Claude cost is ~N×.
- The shared `OutputMixer` assumes all languages share **one** multichannel output device
  (e.g. BlackHole 16ch) with enough channels for the enabled translations — consistent with
  the "channels of one device" routing decision. Separate-device-per-language is a non-goal.
