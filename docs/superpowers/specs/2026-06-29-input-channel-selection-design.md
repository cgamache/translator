# Input Channel Selection — Design

Date: 2026-06-29
Status: Approved (pending spec review)
Branch: `feature/control-surface`

## Goal

Let the user pick **which channel** of a multi-channel input device carries the
spoken-English source — not just which device. The source device may be a
Dante/aggregate device (e.g. Waves SoundGrid) with many channels; today capture
always grabs channel 0, so any source not on channel 0 is unreachable.

Scope: one source feed, **one** selected channel (0-based). Mixing multiple channels
is out of scope — the user combines upstream into an aggregate device and points us
at the single resulting channel.

## Background

- One English source → N translation pipelines (unchanged).
- `AudioCapture` (`src/trbc/audio/capture.py`) opens
  `sd.InputStream(device=idx, channels=1, …)` and flattens each block — i.e. it
  always captures channel 0 as the mono feed for VAD/STT.
- `audio.input_device` is the only input setting today; there is no channel control.
- The output side already has a per-translation device→channel picker; this mirrors
  that pattern on the input side, but with a single global channel.

## 1. Config

Add `audio.input_channel: int = 0` (0-based), alongside `audio.input_device`.
- `trbc/config.py` `AudioConfig.input_channel: int = 0`; `load_config` reads
  `audio_data.get("input_channel", 0)`.
- `trbc_menubar/settings.py` `default_config()` seeds `audio.input_channel = 0`.
- NOT added to `NUMERIC_DEFAULTS` — it's device configuration, not a processing
  default, so "Reset to Defaults" leaves it alone (same treatment as `input_device`).
- Applies on next Start, like every other setting.

## 2. Capture (`capture.py`)

Open the stream with `channels = input_channel + 1` and slice that one column as the
mono feed. CoreAudio yields channels `0..k-1` when asked for `k`, so opening up
through the selected channel is enough — no need to open all N channels of a
64-channel aggregate.

- In `start()`, after resolving the device index, read the device's
  `max_input_channels`. Clamp: if `input_channel >= max_input_channels`, log a
  warning and fall back to channel 0 (mirrors the output side clamping an
  out-of-range channel to 0). Store the resolved channel as `self._channel`.
- Open `sd.InputStream(..., channels=self._channel + 1, ...)`.
- In `_callback`, replace `indata.flatten()` with `indata[:, self._channel].copy()`
  (a contiguous mono copy; for channel 0 this is equivalent to today's behavior).

No change to block size, sample rate, dtype, the drop-oldest queue, or the watchdog.
SIGHUP reconnect reopens with the same configured channel (channel changes apply on
the next Start, consistent with devices).

## 3. UI (Settings ▸ General)

Add an **Input channel** popup directly under the existing **Input device** popup.

- Options are the selected input device's channel count, 0-based: `"0" … "N-1"`.
- Rebuilds when the input device changes (same device→channel dependency already
  built for the Add/Edit output dialog). The input device popup's action becomes a
  handler that repopulates the channel options for the newly selected device
  (preserving the current channel if still in range) and then saves.
- Both popups auto-save on change (the General tab already auto-saves; no Save
  button). `saveGeneral_` writes `audio.input_channel` from the channel popup.
- `_reload` populates both: input device from config, then the channel popup built
  from that device's channel count with the configured channel pre-selected.
- A new `input_channel_counts()` helper (name → `max_input_channels`) mirrors the
  existing `device_channel_counts()` (which uses `max_output_channels`).
- The channel popup is filled with the existing tag-based `_fill_popup` helper, and
  the selected channel is read back as its 0-based index via `_selected_index`.
- The General tab grows by one row; the tab/window heights increase to fit.

## 4. Error handling

- Out-of-range configured channel → clamp to 0 with a logged warning (capture).
- Device with unknown channel count (query fails) → treat as 1 channel (channel 0).
- The UI only offers in-range channels, so a bad value only arises from a device
  swap between Start runs, which the clamp covers.

## 5. Testing

- **capture** (mock `sd.InputStream` / `sd.query_devices`):
  - configured channel opens `channels = channel + 1`;
  - the callback emits `indata[:, channel]` (the selected column);
  - an out-of-range channel clamps to 0 with `channels = 1`.
- **config**: `input_channel` loads (explicit value) and defaults to 0 when absent.
- **settings**: `default_config()` includes `audio.input_channel = 0`.
- **settings_window**: the General tab still builds (smoke), and the input-channel
  popup rebuilds for a device's channel count (pure helper logic where feasible;
  AppKit views remain build/launch-validated).

## Out of scope

- Mixing/summing multiple input channels (user aggregates upstream).
- Per-language source inputs (architecture stays one-source → N-translations).
- 1-based channel display (using 0-based to match the output channel picker).
