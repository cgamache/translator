# Settings UI Overhaul & Multi-Device Routing — Design

**Date:** 2026-06-21
**Branch:** `feature/control-surface`
**Status:** Approved design, ready for implementation planning

## Overview

The menu-bar control surface works but its management UIs are thin: voices are
shown in a read-only window whose download method is wired to no button,
translations can only be toggled (no add/edit UI), all numeric/processing values
are config-file-only, and there is no reset. This work replaces those with a
single tabbed **Settings** window, gives each translation its own output device +
channel (**multi-device, multi-channel**), and splits the transcript view into one
window per language with individual + show-all/hide-all toggles.

## Goals

- One unified **Settings** window with three tabs: **General**, **Translations**,
  **Voices**.
- **Multi-device, multi-channel** output: each translation routes to its own
  output device and channel (built now, not deferred).
- A guided, finite-list **Add/Edit translation** flow (no free-form text).
- **Voices** management with Install / Remove / Repair.
- **Reset to Defaults** for numeric/processing settings only.
- **First-run seeding** of the input device from the macOS system default (output
  devices are per-translation, set when the user adds a translation).
- **One transcript window per language** (English + each enabled translation),
  with per-window and Show-All/Hide-All menu toggles.

## Non-Goals

- Phase 2 py2app/DMG bundling (separate effort).
- App/tray icons (completed earlier this session).
- Live application of configuration changes (see Apply Timing).

## Key Decisions

- **Settings = one tabbed AppKit window** (`NSTabView`): General | Translations |
  Voices. Chosen over a single scrolling page (tables want vertical room) and over
  menu-only/prompt-chain UI.
- **Editing = display tables + guided dialogs**, not inline-editable table cells.
  Avoids the most fragile PyObjC (cell-embedded controls + delegates) and keeps all
  logic in pure, pytest-tested functions with AppKit as a thin view.
- **Multi-device, multi-channel built now.** Each translation carries its own
  `output_device` + `output_channel`. The audio engine is unchanged: it becomes
  "one `OutputMixer` per distinct output device" instead of one mixer total.
- **Finite-list Add flow.** Language and voice are both chosen from finite lists
  derived from the Piper voice catalog; nothing is typed by hand.
- **Reset to Defaults** restores only numeric/processing settings; never devices or
  the translations list.
- **First-run** seeds `audio.input_device` from the macOS system default input and
  seeds an **empty translations list** (no hard-coded Spanish entry, which would be
  invalid on a fresh machine without that voice). The user adds translations via the
  guided flow, which enforces an installed, valid voice and an output device/channel.
- **Repair = remove + redownload** (one code path).
- **Apply timing: on next Start.** All configuration changes take effect when the
  pipeline is next started. SIGHUP remains only for transient device
  drop/return reconnect (same configuration). Keeps the child's audio graph static.
- **Mono (all channels) channel option.** Because `OutputMixer` routes a clip to a
  single channel (so "channel 0" on stereo headphones = left ear only), the channel
  picker offers `Mono (all)` in addition to numbered channels. `Mono (all)` writes
  the clip to every channel of that device, preserving the prior headphone behavior
  and letting us delete the `AudioOutput` single-language special case.

## Config Schema Change

Output device/channel move from global `audio.*` onto each language entry.
`audio.input_device` stays global (one capture source).

```yaml
audio:
  input_device: <name>          # global capture source
  sample_rate: 16000
  chunk_duration_ms: 3000
  silence_duration_ms: 700
  vad_aggressiveness: 2
languages:
  - code: es
    name: Spanish
    tts_voice: es_ES-sharvard-medium
    enabled: true
    output_device: BlackHole 16ch   # NEW, per-translation
    output_channel: 0               # NEW: int channel index, or "all" for Mono
stt:         { model: small.en, language: en }
translation: { model: claude-haiku-4-5 }
```

Removed: `audio.output_device`, `audio.output_channel_map`.

**Migration:** an existing `config.yaml` with the old shape is upgraded on read —
for each language, `output_device` defaults to the old global `audio.output_device`
and `output_channel` from the old `output_channel_map` (or its index). The migrated
config is written back in the new shape.

### Runtime / pipeline changes

- `src/trbc/config.py`: `LanguageConfig` gains `output_device: str | int` and
  `output_channel: int | str` (`"all"` sentinel). `AudioConfig` drops
  `output_device` and `output_channel_map`. `load_config` updated + migration shim.
- `src/trbc/__main__.py`: replace the single-mixer block with **group enabled
  languages by `output_device`**, create one `OutputMixer` per device (channel count
  = max numbered channel in that group + 1), and a `MixerChannel` per language. The
  `AudioOutput` single-language branch is removed in favor of `Mono (all)`.
- `src/trbc/audio/mixer.py`: `OutputMixer.play` accepts a `"all"` channel that sums
  the clip into every channel; `MixerChannel` carries `"all"` through.
- `src/trbc/audio/runtime.py`: `resolve_channels` reads per-language
  channel/device; `apply_devices` re-points each output to its own configured
  device (used by the transient-reconnect SIGHUP path only).

## Settings Window

New module `settings_window.py` — a thin `NSTabView` view opened from a **Settings…**
menu item. All logic lives in `settings.py` / `models.py`.

### General tab
Editable fields: input device (popup), `sample_rate`, `chunk_duration_ms`,
`silence_duration_ms`, `vad_aggressiveness`, `stt.model`, `stt.language`,
`translation.model`. Plus **Launch at login** and **Start on launch** (moved here
from the menu). A **Reset to Defaults** button restores only the numeric/processing
fields (`sample_rate`, `chunk_duration_ms`, `silence_duration_ms`,
`vad_aggressiveness`, `stt.model`, `stt.language`, `translation.model`) — never the
input device or translations.

### Translations tab
A table: **On · Language · Voice · Output device · Channel · ✎ ✕**, plus **Add
translation**. **Add** and **Edit (✎)** open the guided dialog:

1. **Language** — popup of the catalog's distinct languages, excluding
   already-added codes (codes must be unique).
2. **Voice** — popup of that language's catalog voices (installed state + size).
   Picking an uninstalled voice offers to install it (triggers the Voices download).
3. **Output device** — popup of output devices; **Channel** — popup of
   `Mono (all)`, `0 … N-1` for that device.

Live validation flags a duplicate channel *on the same device* or an out-of-range
channel before save. A note states changes apply on the next Start. Code and display
name are derived from the chosen language; nothing is typed.

### Voices tab
Catalog grouped by language (via `list_catalog`), each row showing install state +
size with **Install / Remove / Repair** buttons. Downloads run on a background
thread with progress mirrored through the app timer (the pattern the current
`VoiceWindow` already uses) — this wires the buttons the read-only window lacks.
`models.py` gains `remove_voice()`; repair = remove + download.

### Menu simplification
The standalone `VoiceWindow` and scattered menu items (device submenus, Manage
voices…, Settings submenu, Re-download models) collapse into this window. The menu
bar becomes: **Start, Stop, Transcripts ▸, Settings…, Set API Key…, Quit**.

## Transcript Windows

- One window per stream: **English** plus one per *enabled* translation. Each is its
  own `NSWindow` titled by language, tailing its own file (`english.txt`, `es.txt`,
  …). The rotation-tolerant tail logic moves in unchanged; the `[EN]/[ES]` tagging is
  removed (each window is a single language).
- A **`TranscriptWindows` manager** owns the set, built from the enabled
  translations at Start and polled by the app timer.
- **`Transcripts ▸` submenu:** one checkmarked item per stream toggling that window
  open/closed; a separator; then **Show All** (opens any not yet open). Once all are
  open the item flips to **Hide All** (closes them). The label is recomputed each
  time the menu opens from the count of currently-visible windows.

## Module Layout

- `settings_window.py` (new) — tabbed AppKit view (thin).
- `transcript_window.py` — `TranscriptWindow` becomes single-language; add a
  `TranscriptWindows` manager (here or a small `transcripts.py`).
- `settings.py` — schema migration, first-run seeding from system defaults,
  `reset_numeric_defaults()`, per-device validation, per-translation
  device/channel in `list/add/set/remove_translation`.
- `models.py` — `remove_voice()`; repair = remove + download.
- `app.py` — slimmed menu, `Settings…` opens the window, `Transcripts ▸` submenu,
  `VoiceWindow` dropped.
- `voice_window.py` — deleted (folded into the Voices tab).
- Pipeline: `config.py`, `__main__.py`, `runtime.py`, `mixer.py` for multi-device.

## Testing Strategy

Pytest-only (per repo convention — no ad-hoc `python -c`). Logic lives in pure
functions so it is unit-testable; AppKit views stay import-smoke-tested.

Unit tests cover:
- Config schema round-trip + **old→new migration**.
- First-run seeding: mock `sd.default.device` → default input name; translations
  list seeded empty.
- `reset_numeric_defaults` (restores numeric fields only; leaves devices +
  translations).
- Per-device validation: duplicate channel on the *same* device rejected; same
  channel on *different* devices allowed; out-of-range rejected; `Mono (all)`
  accepted.
- Add-flow finite-list filtering (already-added languages excluded) and
  catalog → language/voice derivation.
- `remove_voice()` and repair (remove + download) behavior.
- Multi-device mixer grouping in `__main__` wiring (one mixer per device, correct
  channel counts); `OutputMixer` `"all"` channel sums into every channel.
- `resolve_channels` / `apply_devices` per-translation device/channel.
- Show-All/Hide-All label logic as a pure function over "n visible".

## Open Risks

- **Independent device up/down** under multi-device in the transient-reconnect
  (SIGHUP) path — the main thing to test by hand on-device.
- PyObjC verbosity of the tabbed window; mitigated by the thin-view / guided-dialog
  approach.
