# Manual Test Checklist — Control Surface (Phase 1)

Run with: `TRBC_APP_DIR="$(pwd)" .venv/bin/python -m trbc_menubar`

(Setting `TRBC_APP_DIR` to the repo points the app at the repo's `config.yaml`/`models/`
so you can test against the existing dev setup. Omit it to use the real
`~/Library/Application Support/TRBC Translator/` location.)

- [ ] Menu shows Start, Stop, Input device, Output device, Translations, Show
      Transcripts, Settings, Set API Key…, Re-download models, Quit.
- [ ] Set API Key… stores the key (verify with `security find-generic-password -s
      trbc-translator`), and the key is NOT written to any file.
- [ ] Start with no key → alert prompts for the key (no child spawned).
- [ ] Start with a key → child runs; Spanish is heard; title shows ▶.
- [ ] Input/Output device submenus list only devices with the right channel direction;
      selecting one rewrites config.yaml and (while running) reconnects via SIGHUP.
- [ ] Manage voices… lists the Piper catalog grouped by language with install state;
      downloading a new voice shows progress and ends as "installed".
- [ ] Add a second language (es + fr) with distinct channels, restart, and confirm both
      are heard on their channels of the configured multichannel device (e.g. BlackHole).
- [ ] Show Transcripts opens a scrolling window tailing English + each language live.
- [ ] Settings ▸ Launch at login writes ~/Library/LaunchAgents/com.trbc.translator.plist;
      unchecking removes it.
- [ ] Settings ▸ Start on launch persists; relaunch auto-starts when a key is present.
- [ ] Kill the child externally (`pkill -f "trbc"`) → title flips to ⚠ within ~1s.
- [ ] Quit stops the child and exits.

Known v1 notes:
- Translation enable/disable + add applies on next Start (not live).
- config.yaml comments are not preserved when the app rewrites the file.
- STT download progress is coarse (start/finish); voice download is byte-accurate.
- The Translations submenu currently shows a text label per language and toggles
  enable/disable; "Add translation…" (a language+voice+channel dialog) was descoped from
  the menu wiring in Phase 1 — add a translation by editing `config.yaml` (or via the
  tested `settings.add_translation` helper) and pick its voice in Manage voices…. Wiring an
  in-menu add dialog is a fast follow.
