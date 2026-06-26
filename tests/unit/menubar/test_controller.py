import signal
import subprocess
from unittest.mock import MagicMock
from trbc_menubar.controller import Controller


def make_proc(poll_return=None):
    proc = MagicMock()
    proc.poll.return_value = poll_return  # None = running
    return proc


def test_start_spawns_child_with_key_in_env_and_cwd(tmp_path):
    proc = make_proc()
    spawn = MagicMock(return_value=proc)
    c = Controller(spawn=spawn, app_dir=tmp_path, python="/usr/bin/python3")
    c.start(env_extra={"ANTHROPIC_API_KEY": "sk-ant-1"})
    cmd = spawn.call_args.kwargs["cmd"]
    assert cmd == ["/usr/bin/python3", "-m", "trbc", "--transcripts"]
    assert spawn.call_args.kwargs["cwd"] == tmp_path
    assert spawn.call_args.kwargs["env"]["ANTHROPIC_API_KEY"] == "sk-ant-1"
    assert c.is_running() is True


def test_start_is_idempotent_while_running(tmp_path):
    spawn = MagicMock(return_value=make_proc())
    c = Controller(spawn=spawn, app_dir=tmp_path)
    c.start(env_extra={})
    c.start(env_extra={})
    assert spawn.call_count == 1  # already running, not respawned


def test_stop_terminates_then_kills_on_timeout(tmp_path):
    proc = make_proc()
    proc.wait.side_effect = subprocess.TimeoutExpired(cmd="trbc", timeout=3)
    c = Controller(spawn=MagicMock(return_value=proc), app_dir=tmp_path)
    c.start(env_extra={})
    c.stop(timeout=3)
    proc.terminate.assert_called_once()
    proc.kill.assert_called_once()  # escalated after wait timed out
    assert c.is_running() is False


def test_stop_terminate_only_when_exits_in_time(tmp_path):
    proc = make_proc()
    proc.wait.return_value = 0  # exits cleanly
    c = Controller(spawn=MagicMock(return_value=proc), app_dir=tmp_path)
    c.start(env_extra={})
    c.stop(timeout=3)
    proc.terminate.assert_called_once()
    proc.kill.assert_not_called()


def test_reload_sends_sighup(tmp_path):
    proc = make_proc()
    c = Controller(spawn=MagicMock(return_value=proc), app_dir=tmp_path)
    c.start(env_extra={})
    c.reload()
    proc.send_signal.assert_called_once_with(signal.SIGHUP)


def test_is_running_reflects_child_exit(tmp_path):
    proc = make_proc(poll_return=1)  # already exited
    c = Controller(spawn=MagicMock(return_value=proc), app_dir=tmp_path)
    c.start(env_extra={})
    assert c.is_running() is False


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
