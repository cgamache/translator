# Packaging, Installer & Updater — Design

Date: 2026-06-25
Status: Approved (pending spec review)
Branch: `feature/control-surface`

## Goal

Ship TRBC Translator as a double-clickable macOS `.app` inside a `.dmg`, with an
in-app **Sparkle** updater. Target: Intel macOS 14, CPU-only. Distribution via
GitHub Releases (DMGs) + GitHub Pages (Sparkle appcast).

Constraints chosen with the user:
- **Unsigned now, signing-ready later.** No Apple Developer ID yet; the build's
  sign + notarize step is env-gated and a no-op until a Developer ID exists.
  Adding the cert later requires no rework.
- **Sparkle** is the updater (the macOS standard). Unsigned + Sparkle is fine: the
  first DMG install needs one right-click -> Open; Sparkle then replaces the app in
  place on each update and strips quarantine, so later updates are smooth.
- **MacPorts environment.** No Homebrew. Tooling is pip-installable or downloaded
  directly; the MacPorts framework Python is exactly what py2app wants.

Non-goals: Apple notarization (later), CI/GitHub Actions builds (the same local
script is CI-callable later), delta updates, Apple Silicon native build.

## Background (current architecture that constrains the design)

- Two processes: the menu-bar app (`trbc_menubar`) spawns a **child pipeline**
  (`trbc`) via `Controller`, which today runs
  `subprocess.Popen([sys.executable, "-m", "trbc", "--transcripts"], cwd=app_dir, env=...)`.
- `cwd=app_data_dir` aligns `config.yaml` and `models/` between both processes.
- No models are bundled: the STT model auto-downloads on first Start; Piper voices
  download from the Voices settings tab. The API key lives in the macOS Keychain.
- `app.icns` is already staged in `src/trbc_menubar/resources/`.

## Phasing

- **Phase 2a — Bundle + DMG:** a `.app` that launches the menu bar AND can run the
  child pipeline, packaged in a styled `.dmg`. End state: a working installable app.
- **Phase 2b — Updater:** Sparkle integration, EdDSA keys, appcast generation, and
  the GitHub Releases/Pages release flow.

Each phase ships independently; 2a is usable without 2b.

## 1. Bundle structure & the child-process re-exec (the crux)

Inside a py2app bundle, `sys.executable` is the app stub, not a Python
interpreter, so `[sys.executable, "-m", "trbc"]` cannot launch the child. Solution:
**one bundle, two run-modes selected by an environment flag.**

- `src/trbc_menubar/__main__.py` becomes a dispatcher:
  - if `TRBC_RUN_PIPELINE` is set -> run the `trbc` pipeline
    (`asyncio.run(trbc.__main__.main(transcripts=bool(TRBC_TRANSCRIPTS)))`),
  - else -> run the menu-bar app (`TRBCApp().run()`).
- `Controller` selects the spawn command by whether the app is frozen
  (`getattr(sys, "frozen", False)`):
  - **Bundled:** `Popen([sys.executable], env={..., "TRBC_RUN_PIPELINE": "1",
    "TRBC_TRANSCRIPTS": "1"})`.
  - **Dev (unchanged):** `Popen([sys.executable, "-m", "trbc", "--transcripts"], ...)`.

Dev behavior and the existing controller test are unchanged. The frozen branch is
new and unit-tested. `cwd=app_data_dir` continues to align config/models. The
pipeline reads its flags from env in frozen mode rather than argv.

Bundle facts: entry = the dispatcher; `LSUIElement = 1` (menu-bar agent, no Dock
tile — the runtime Dock-icon call becomes a harmless no-op under the bundle);
bundle id `org.trbc.translator`; `iconfile = app.icns`.

## 2. Versioning

Single source of truth: `src/trbc_menubar/__about__.py` -> `__version__`.
- py2app writes it to `CFBundleShortVersionString` and `CFBundleVersion`.
- Sparkle compares `CFBundleVersion` (kept equal to the semantic version, which is
  monotonic across releases).
- The menu/About surface shows it.
- Releases are git-tagged `vX.Y.Z`; the tag and `__version__` must match (the
  release target checks this).

## 3. Build tooling

- `setup_app.py` — py2app configuration (separate from `pyproject.toml`):
  - `app = [the dispatcher entry]`, `iconfile = app.icns`,
  - `plist`: bundle id, version (from `__about__`), `LSUIElement = 1`,
    `SUFeedURL` / `SUPublicEDKey` / `SUEnableAutomaticChecks` (Phase 2b),
  - `packages` / `includes` for native deps: `faster_whisper`, `ctranslate2`,
    `onnxruntime`, `av` (ffmpeg dylibs), `piper`, `sounddevice` (portaudio),
    `webrtcvad`, `anthropic`, `rumps`, `keyring`, `numpy`, `yaml`, `dotenv`.
- `scripts/dmg_settings.py` — `dmgbuild` config (app + Applications symlink,
  window/icon layout, background). `dmgbuild` is pip-installable and wraps the
  built-in `hdiutil` — no Homebrew/MacPorts port, no npm.
- Make targets:
  - `make app` — `python setup_app.py py2app` -> `dist/TRBC Translator.app`.
  - `make dmg` — run `dmgbuild` -> `dist/TRBC-Translator-<version>.dmg`.
  - `make keys` — Phase 2b, one-time EdDSA key generation.
  - `make release` — Phase 2b, the full release flow.
  - An env-gated `codesign` + `notarytool` step (no-op until `DEVELOPER_ID` is set).
- New dev dependencies (in `pyproject.toml` `dev` extras): `py2app`, `dmgbuild`.

Risk: py2app with these native/ML libs (onnxruntime, ctranslate2, ffmpeg dylibs,
portaudio) commonly needs a few iterations to resolve missing dylibs / py2app
recipes. The plan budgets a "build, launch, fix missing module/dylib, repeat" loop
and a smoke check that the launched app reaches the menu bar and can Start.

## 4. Sparkle updater (Phase 2b)

- Bundle `Sparkle.framework` into `Contents/Frameworks` (from the Sparkle release
  tarball; `make` downloads and caches it).
- `src/trbc_menubar/updater.py` — loads Sparkle via PyObjC, exposes a
  **"Check for Updates..."** menu item, and enables automatic background checks.
  Kept thin; any pure logic (e.g. feed-URL construction) is unit-tested, the
  PyObjC binding is import-smoke-tested.
- Menu: add "Check for Updates..." to the menu-bar menu (above Quit).
- Info.plist keys: `SUFeedURL` (Pages appcast URL), `SUPublicEDKey` (EdDSA public
  key), `SUEnableAutomaticChecks = true`.
- `make keys` runs Sparkle's `generate_keys` once: private key -> the user's
  Keychain, public key -> recorded for the Info.plist.

## 5. Appcast & release flow (Phase 2b)

`make release`:
1. Verify the git tag matches `__version__`.
2. `make dmg`.
3. Sparkle `generate_appcast` over the DMG output dir: signs the DMG with the
   EdDSA private key and writes `appcast.xml` whose enclosure URL points at the
   GitHub Release asset download URL.
4. `gh release create vX.Y.Z` uploading the DMG.
5. Publish `appcast.xml` to GitHub Pages.

At runtime the app polls the Pages `appcast.xml`, finds a newer DMG, downloads it,
verifies the EdDSA signature, and installs in place (stripping quarantine).

Hosting: GitHub **Releases** hold the DMGs (stable URLs); GitHub **Pages** serves
`appcast.xml`. Both free, no server.

## 6. Runtime behavior (unchanged — confirmation only)

First launch: `ensure_config` seeds `config.yaml`; no models are bundled, so the
STT model auto-downloads on first Start and voices install from the Voices tab; the
API key is set via the menu (Keychain); the transcripts folder is created on Start.
`app_data_dir` is `~/Library/Application Support/TRBC Translator`. Keychain access
may prompt on first use (unsigned apps may re-prompt; resolved once signed).

## 7. User's one-time setup

- `gh repo create` + `git push` this branch.
- Enable GitHub Pages for the appcast.
- `make keys` once (Phase 2b) — generates the EdDSA keypair.
- Later: enroll for an Apple Developer ID to enable the (already-stubbed) sign +
  notarize step. No rework required.

No Homebrew and no extra MacPorts ports are needed.

## 8. Testing

- Unit-test `Controller`'s spawn-command construction in both modes: dev
  (`-m trbc`, existing test preserved) and frozen (`[sys.executable]` +
  `TRBC_RUN_PIPELINE`/`TRBC_TRANSCRIPTS` env), by faking `sys.frozen` and injecting
  the spawn function.
- Unit-test the `__main__` dispatcher: env flag -> selected mode (extract the
  branch into a testable pure function returning the chosen mode/args, without
  actually launching).
- `updater.py`: unit-test pure logic; import-smoke-test the PyObjC binding.
- Bundle/DMG validated by building and launching (like the rest of the AppKit
  layer): `make app` then launch and confirm the menu bar appears and Start works;
  `make dmg` then mount and verify the app + Applications symlink.

## Open items deferred (not blockers)

- Apple Developer ID signing + notarization (env-gated step already present).
- CI/GitHub Actions release automation (the local `make release` is CI-callable).
- Delta updates; Apple Silicon native build.
