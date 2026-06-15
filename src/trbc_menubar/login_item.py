import os
import subprocess
from pathlib import Path

LABEL = "com.trbc.translator"

_active_path: Path | None = None


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def render_plist(label: str, program_args: list[str], run_at_load: bool = True) -> str:
    args_xml = "\n".join(f"        <string>{a}</string>" for a in program_args)
    run = "<true/>" if run_at_load else "<false/>"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{label}</string>
    <key>ProgramArguments</key>
    <array>
{args_xml}
    </array>
    <key>RunAtLoad</key>
    {run}
</dict>
</plist>
"""


def enable(program_args: list[str]) -> None:
    global _active_path
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_plist(LABEL, program_args, run_at_load=True))
    _active_path = path
    uid = os.getuid()
    subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], check=False)


def disable() -> None:
    global _active_path
    path = plist_path()
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], check=False)
    if path.exists():
        path.unlink()
    _active_path = None


def is_enabled() -> bool:
    if _active_path is not None:
        return _active_path.exists()
    return plist_path().exists()
