# Input Channel Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the user pick which channel of a multi-channel input device carries the spoken-English source (not just which device).

**Architecture:** Add a global `audio.input_channel` (0-based). `AudioCapture` opens `channels = input_channel + 1` and slices that column as the mono feed (clamping to 0 if out of range). The Settings ▸ General tab gains an Input channel popup that rebuilds its options when the input device changes.

**Tech Stack:** sounddevice/PortAudio, numpy, rumps/PyObjC, pytest.

## Global Constraints

- Channels are **0-based** everywhere (config, UI display, internal) — matches the output channel picker.
- One source channel only; no mixing (out of scope).
- Config changes apply on the next Start, like all other settings.
- Run tests with `.venv/bin/python -m pytest`. Commit messages carry **no** `Co-Authored-By`/AI trailers.

---

## File Structure

- Modify: `src/trbc/config.py` — `AudioConfig.input_channel` field + loader.
- Modify: `src/trbc_menubar/settings.py` — seed `audio.input_channel` in `default_config()`.
- Modify: `src/trbc/audio/capture.py` — open `channel+1` channels, slice the column, clamp.
- Modify: `src/trbc_menubar/settings_window.py` — Input channel popup + device→channel rebuild + save/reload.
- Tests: `tests/unit/pipeline/test_config.py`, `tests/unit/menubar/test_settings_config.py`, `tests/unit/audio/test_capture.py`, `tests/unit/menubar/test_imports.py`.

---

### Task 1: Config field `audio.input_channel`

**Files:**
- Modify: `src/trbc/config.py`
- Modify: `src/trbc_menubar/settings.py`
- Test: `tests/unit/pipeline/test_config.py`, `tests/unit/menubar/test_settings_config.py`

**Interfaces:**
- Produces: `AudioConfig.input_channel: int` (default `0`); `default_config()["audio"]["input_channel"] == 0`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/unit/pipeline/test_config.py`:

```python
def test_loads_input_channel(tmp_path):
    p = _write(tmp_path, """
environment: test
audio: {input_device: Mic, input_channel: 4}
languages: []
stt: {model: small.en, language: en}
translation: {model: claude-haiku-4-5}
""")
    assert load_config(p).audio.input_channel == 4


def test_input_channel_defaults_to_zero(tmp_path):
    p = _write(tmp_path, """
environment: test
audio: {input_device: Mic}
languages: []
stt: {model: small.en, language: en}
translation: {model: claude-haiku-4-5}
""")
    assert load_config(p).audio.input_channel == 0
```

Append to `tests/unit/menubar/test_settings_config.py`:

```python
def test_default_config_seeds_input_channel():
    assert settings.default_config()["audio"]["input_channel"] == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_config.py::test_loads_input_channel tests/unit/menubar/test_settings_config.py::test_default_config_seeds_input_channel -q`
Expected: FAIL — `AudioConfig` has no `input_channel`; default config lacks the key.

- [ ] **Step 3: Add the field and loader**

In `src/trbc/config.py`, add the field to `AudioConfig` (after `vad_aggressiveness`):

```python
@dataclass
class AudioConfig:
    input_device: str | int
    sample_rate: int = 16000
    chunk_duration_ms: int = 3000
    silence_duration_ms: int = 700  # silence before flushing a chunk; longer = fuller sentences
    vad_aggressiveness: int = 2  # webrtcvad 0-3; higher = more frames judged non-speech
    input_channel: int = 0  # 0-based channel to capture from a multi-channel input device
```

In `load_config`, the `audio = AudioConfig(...)` call adds the new kwarg. The current call is:

```python
    audio = AudioConfig(
        input_device=audio_data["input_device"],
        sample_rate=audio_data.get("sample_rate", 16000),
        chunk_duration_ms=audio_data.get("chunk_duration_ms", 3000),
        silence_duration_ms=audio_data.get("silence_duration_ms", 700),
        vad_aggressiveness=audio_data.get("vad_aggressiveness", 2),
    )
```

Add the line so it becomes:

```python
    audio = AudioConfig(
        input_device=audio_data["input_device"],
        sample_rate=audio_data.get("sample_rate", 16000),
        chunk_duration_ms=audio_data.get("chunk_duration_ms", 3000),
        silence_duration_ms=audio_data.get("silence_duration_ms", 700),
        vad_aggressiveness=audio_data.get("vad_aggressiveness", 2),
        input_channel=audio_data.get("input_channel", 0),
    )
```

In `src/trbc_menubar/settings.py`, the `default_config()` audio dict currently is:

```python
        "audio": {
            "input_device": system_default_input() or "",
            **copy.deepcopy(NUMERIC_DEFAULTS["audio"]),
        },
```

Change it to seed the channel (do NOT add it to `NUMERIC_DEFAULTS` — it must survive "Reset to Defaults", like `input_device`):

```python
        "audio": {
            "input_device": system_default_input() or "",
            "input_channel": 0,
            **copy.deepcopy(NUMERIC_DEFAULTS["audio"]),
        },
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/pipeline/test_config.py tests/unit/menubar/test_settings_config.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trbc/config.py src/trbc_menubar/settings.py tests/unit/pipeline/test_config.py tests/unit/menubar/test_settings_config.py
git commit -m "feat(input): add audio.input_channel config field (0-based, default 0)"
```

---

### Task 2: Capture the selected channel

**Files:**
- Modify: `src/trbc/audio/capture.py`
- Test: `tests/unit/audio/test_capture.py`

**Interfaces:**
- Consumes: `AudioConfig.input_channel` (Task 1).
- Produces: `AudioCapture._channel` (resolved/clamped 0-based channel); `start()` opens `sd.InputStream(channels=self._channel + 1, ...)`; `_callback` emits `indata[:, self._channel]`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/unit/audio/test_capture.py`:

```python
def _multi_channel_config(channel, **kw):
    return AudioConfig(input_device="Aggregate", sample_rate=16000,
                       input_channel=channel, **kw)


async def test_start_opens_selected_channel_plus_one():
    cfg = _multi_channel_config(4)

    def fake_query(device=None, kind=None):
        info = {"name": "Aggregate", "max_input_channels": 8}
        return [info] if device is None else info

    with patch("sounddevice.query_devices", side_effect=fake_query), \
         patch("sounddevice.InputStream") as Stream:
        cap = AudioCapture(cfg, asyncio.Queue())
        cap.start()
    assert cap._channel == 4
    assert Stream.call_args.kwargs["channels"] == 5  # open channels 0..4


async def test_start_clamps_out_of_range_channel_to_zero():
    cfg = _multi_channel_config(5)

    def fake_query(device=None, kind=None):
        info = {"name": "Aggregate", "max_input_channels": 2}
        return [info] if device is None else info

    with patch("sounddevice.query_devices", side_effect=fake_query), \
         patch("sounddevice.InputStream") as Stream:
        cap = AudioCapture(cfg, asyncio.Queue())
        cap.start()
    assert cap._channel == 0
    assert Stream.call_args.kwargs["channels"] == 1


async def test_callback_emits_only_the_selected_channel():
    cfg = _multi_channel_config(2)
    queue = asyncio.Queue()
    cap = AudioCapture(cfg, queue)
    cap._loop = asyncio.get_running_loop()
    block = np.zeros((4, 3), dtype=np.float32)
    block[:, 2] = 7.0  # only channel 2 carries signal
    cap._callback(block, 4, None, None)
    await asyncio.sleep(0)
    np.testing.assert_array_equal(queue.get_nowait(),
                                  np.full(4, 7.0, dtype=np.float32))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/unit/audio/test_capture.py -q`
Expected: FAIL — `AudioCapture` has no `_channel`; `start()` opens `channels=1`; the callback flattens all channels (so the channel-2 test sees zeros mixed in / wrong shape).

- [ ] **Step 3: Implement channel selection**

In `src/trbc/audio/capture.py`, set `_channel` in `__init__`. The current `__init__` ends with `self._last_frame = 0.0 ...`; add the channel line:

```python
    def __init__(self, config: AudioConfig, queue: asyncio.Queue):
        self._config = config
        self._queue = queue
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: sd.InputStream | None = None
        self._dropped = 0
        self._last_frame = 0.0  # monotonic time of the most recent input frame
        self._channel = int(config.input_channel)  # 0-based; clamped in start()
```

Change `_callback` to emit only the selected channel. The current line is:

```python
            self._loop.call_soon_threadsafe(self._put_frame, indata.flatten())
```

Replace with (a contiguous mono copy of the chosen column; PortAudio reuses `indata`):

```python
            self._loop.call_soon_threadsafe(self._put_frame, indata[:, self._channel].copy())
```

In `start()`, resolve the device's channel count and clamp before opening. The current body inside `with devices.audio_lock:` is:

```python
            device_idx = self._find_device(self._config.input_device)
            block_size = int(self._config.sample_rate * self._BLOCK_DURATION_MS / 1000)
            stream = sd.InputStream(
                device=device_idx,
                samplerate=self._config.sample_rate,
                channels=1,
                dtype="float32",
                callback=self._callback,
                blocksize=block_size,
            )
```

Replace it with:

```python
            device_idx = self._find_device(self._config.input_device)
            max_in = int(sd.query_devices(device_idx).get("max_input_channels", 1) or 1)
            channel = int(self._config.input_channel)
            if channel < 0 or channel >= max_in:
                logger.warning(
                    "Input channel %d out of range for %r (%d input channel(s)); using channel 0",
                    channel, self._config.input_device, max_in)
                channel = 0
            self._channel = channel
            block_size = int(self._config.sample_rate * self._BLOCK_DURATION_MS / 1000)
            stream = sd.InputStream(
                device=device_idx,
                samplerate=self._config.sample_rate,
                channels=channel + 1,  # CoreAudio gives channels 0..channel; we slice the last
                dtype="float32",
                callback=self._callback,
                blocksize=block_size,
            )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/audio/test_capture.py -q`
Expected: PASS (new tests plus the existing ones — the channel-0 `(320, 1)` callback test still passes because `indata[:, 0]` equals the old flatten).

- [ ] **Step 5: Commit**

```bash
git add src/trbc/audio/capture.py tests/unit/audio/test_capture.py
git commit -m "feat(input): capture a selectable input channel (open channel+1, slice, clamp)"
```

---

### Task 3: Input channel popup in Settings ▸ General

**Files:**
- Modify: `src/trbc_menubar/settings_window.py`
- Test: `tests/unit/menubar/test_imports.py`

**Interfaces:**
- Consumes: existing `_fill_popup`, `_selected_index` helpers; `audio.input_channel` (Task 1).
- Produces: `input_channel_counts()` (name → `max_input_channels`); `SettingsWindow._input_channel_popup`; `_rebuild_input_channels(channel)`; `inputDeviceChanged_` action.

- [ ] **Step 1: Write the failing test**

Append to `tests/unit/menubar/test_imports.py`:

```python
def test_input_channel_popup_rebuilds_for_device(monkeypatch):
    from AppKit import NSPopUpButton, NSMakeRect
    from trbc_menubar import settings_window
    from trbc_menubar.settings_window import SettingsWindow
    monkeypatch.setattr(settings_window, "input_channel_counts", lambda: {"Dev": 8})
    w = SettingsWindow.alloc().init()
    w._build()
    # Pretend "Dev" is the selected input device.
    w._input_popup.removeAllItems()
    w._input_popup.addItemsWithTitles_(["Dev"])
    w._input_popup.selectItemWithTitle_("Dev")
    w._rebuild_input_channels(4)
    assert w._input_channel_popup.numberOfItems() == 8      # 0..7
    assert w._selected_index(w._input_channel_popup) == 4   # pre-selected channel
    # Out-of-range channel falls back to 0.
    w._rebuild_input_channels(20)
    assert w._selected_index(w._input_channel_popup) == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_imports.py::test_input_channel_popup_rebuilds_for_device -q`
Expected: FAIL — `input_channel_counts` / `_input_channel_popup` / `_rebuild_input_channels` don't exist.

- [ ] **Step 3: Implement the popup, helper, and wiring**

In `src/trbc_menubar/settings_window.py`, add the `input_channel_counts` helper right after the existing `input_devices()` function (which is `def input_devices() -> list[str]: return [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]`):

```python
def input_channel_counts() -> dict[str, int]:
    return {d["name"]: d["max_input_channels"]
            for d in sd.query_devices() if d["max_input_channels"] > 0}
```

In `_build_general`, the input device popup currently is:

```python
        self._input_popup.setTarget_(self); self._input_popup.setAction_("saveGeneral:")
        self._labeled(view, "Input device", y, self._input_popup)
        for key, label in [("sample_rate", "Sample rate"),
```

Replace with (point the device popup at a new handler, and add the channel popup row):

```python
        self._input_popup.setTarget_(self); self._input_popup.setAction_("inputDeviceChanged:")
        self._labeled(view, "Input device", y, self._input_popup)
        y -= 36
        self._input_channel_popup = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(180, y, 120, 26))
        self._input_channel_popup.setTarget_(self)
        self._input_channel_popup.setAction_("saveGeneral:")  # auto-save on channel change
        self._labeled(view, "Input channel", y, self._input_channel_popup)
        for key, label in [("sample_rate", "Sample rate"),
```

Add the rebuild helper and the device-changed action. Put them next to the other `@objc.python_method` helpers — e.g. immediately before `def _refresh_device_cache` is fine; anywhere in the class works. Add:

```python
    @objc.python_method
    def _rebuild_input_channels(self, channel):
        """Fill the input-channel popup with 0..N-1 for the currently selected input
        device, pre-selecting `channel` if in range, else 0."""
        name = self._input_popup.titleOfSelectedItem() or ""
        max_in = max(int(input_channel_counts().get(name, 1)), 1)
        opts = [str(i) for i in range(max_in)]
        sel = channel if isinstance(channel, int) and 0 <= channel < max_in else 0
        self._fill_popup(self._input_channel_popup, opts, sel)

    def inputDeviceChanged_(self, _sender):
        # New input device: keep the channel if the device still has it, else 0.
        self._rebuild_input_channels(self._selected_index(self._input_channel_popup) or 0)
        self.saveGeneral_(None)
```

In `_reload`, after the input-device selection block:

```python
        cur_in = cfg.get("audio", {}).get("input_device", "")
        if cur_in:
            self._input_popup.selectItemWithTitle_(cur_in)
```

add the channel rebuild:

```python
        cur_in = cfg.get("audio", {}).get("input_device", "")
        if cur_in:
            self._input_popup.selectItemWithTitle_(cur_in)
        self._rebuild_input_channels(cfg.get("audio", {}).get("input_channel", 0))
```

In `saveGeneral_`, the input device write is:

```python
        cfg.setdefault("audio", {})["input_device"] = self._input_popup.titleOfSelectedItem() or ""
```

add the channel write right after it:

```python
        cfg.setdefault("audio", {})["input_device"] = self._input_popup.titleOfSelectedItem() or ""
        cfg.setdefault("audio", {})["input_channel"] = self._selected_index(self._input_channel_popup) or 0
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/unit/menubar/test_imports.py -q`
Expected: PASS (new test plus the existing `test_settings_window_builds`, which now also constructs the channel popup).

- [ ] **Step 5: Commit**

```bash
git add src/trbc_menubar/settings_window.py tests/unit/menubar/test_imports.py
git commit -m "feat(input): Input channel popup on the General tab (rebuilds per device, auto-saves)"
```

---

### Task 4: Full regression + manual confirmation

- [ ] **Step 1: Run the whole suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass (prior count plus the new config/capture/settings tests).

- [ ] **Step 2: Manual confirmation (dev menu bar)**

Run: `make menubar`. Open Settings ▸ General. Confirm an **Input channel** popup sits under **Input device**, lists the selected device's channels (0-based), and changing the device repopulates it. Pick a non-zero channel on a multi-channel device, Start the pipeline, and confirm the transcript reflects audio from that channel (silence/zeros if nothing is on it). Stop and Quit.

This feature is complete when the suite is green and the channel picker drives capture on-device.
