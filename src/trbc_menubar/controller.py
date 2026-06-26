import os
import signal
import subprocess
import sys
from pathlib import Path


def _default_spawn(cmd, cwd, env):
    return subprocess.Popen(cmd, cwd=cwd, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Controller:
    """Owns the `python -m trbc` pipeline child: start (with the API key injected into
    its env), stop (SIGTERM then SIGKILL), and reload (SIGHUP for live device/channel
    reconnect). The spawn function is injected so the lifecycle logic is unit-testable."""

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

    def stop(self, timeout: float = 3.0) -> None:
        if self._proc is None:
            return
        self._proc.terminate()
        try:
            self._proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        self._proc = None

    def reload(self) -> None:
        if self.is_running():
            self._proc.send_signal(signal.SIGHUP)

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None
