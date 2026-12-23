"""scripts/lab/labctl.py's enable-check and enable-retry against real Unicon.

In the enable-check tests R1 and R2 are Unicon 26.8's iosxe mock device, each behind
tests/console_tap.py as in tests/test_live_unicon.py, whose enable password is the mock data's
`cisco`. The other passwords are made up afresh for each test. No lab and no network is involved.
The mock echoes what is typed at its password prompt, so its transcript holds the made-up
passwords; the check's output must not. A mock device starts afresh on every connection, so the
tests of a console that an earlier refusal left at a password prompt use tests/ios_console.py
instead, a stand-in made up from what IOS documents: they show what the commands do on such a
console. R2 did the same on 2026-12-22, in the one session that tried it on a router. One test gives
keep_transcripts.py a transcript Unicon wrote behind a made-up ssh. Skipped where the lab extra is
not installed, as tests/test_live_unicon.py is.
"""

from __future__ import annotations

import json
import os
import secrets
import shlex
import sys
import time
from pathlib import Path

import pytest
import yaml
from test_lab_scripts import _load_script
from test_live_unicon import MOCK_DEVICE, TAP, pytestmark  # noqa: F401  (skips this module too)

MOCK_ENABLE_PASSWORD = "cisco"
IOS_CONSOLE = Path(__file__).with_name("ios_console.py")
REFUSED = (
    "{name}: the router refused the enable password (NCV_LAB_PASS). Its console answered and asked "
    "for it after `enable`, so the CML login worked."
)


def _lab(tmp_path, commands, enable_password):
    """A testbed whose routers are reached by `commands` (name to argument list), with a made-up
    default password and `enable_password` as the enable credential; returns its path and the
    default."""
    default = secrets.token_hex(8)
    devices = {
        name: {
            "os": "iosxe",
            "type": "router",
            "connections": {
                "cli": {
                    "command": shlex.join(command),
                    "settings": {"POST_DISCONNECT_WAIT_SEC": 0, "GRACEFUL_DISCONNECT_WAIT_SEC": 0},
                    "arguments": {"learn_hostname": True, "prompt_recovery": True, "connection_timeout": 60},
                }
            },
        }
        for name, command in commands.items()
    }
    credentials = {
        "default": {"username": "developer", "password": default},
        "enable": {"password": enable_password},
    }
    testbed = {"testbed": {"name": "mock-lab", "credentials": credentials}, "devices": devices}
    path = tmp_path / "testbed.yaml"
    path.write_text(yaml.safe_dump(testbed), encoding="utf-8")
    return path, default


def _mock_lab(tmp_path, state, enable_password):
    """R1 and R2 are iosxe mock devices in `state`."""
    commands = {}
    for name in ("R1", "R2"):
        sent = tmp_path / f"{name}-sent.bin"
        sent.touch()
        mock = [str(MOCK_DEVICE), "--os", "iosxe", "--state", state]
        commands[name] = [sys.executable, str(TAP), str(sent), *mock]
    return _lab(tmp_path, commands, enable_password)


def _ios_lab(tmp_path, *names, state=None):
    """Each named router is a stand-in console with the same made-up enable password, in `state`
    when one is given. Returns the testbed's path, its made-up passwords, and each state file."""
    right = secrets.token_hex(8)
    states = {name: tmp_path / f"{name}-state.json" for name in names}
    for path in states.values():
        if state is not None:
            path.write_text(json.dumps(state), encoding="utf-8")
    commands = {
        name: [sys.executable, str(IOS_CONSOLE), str(path), name, right, "30"]
        for name, path in states.items()
    }
    testbed, default = _lab(tmp_path, commands, right)
    return testbed, (right, default), states


def _enable_check(root, monkeypatch, testbed):
    labctl = _load_script(root, "labctl.py")
    monkeypatch.setenv("NCV_TESTBED", str(testbed))
    return labctl.main(["labctl.py", "enable-check"])


@pytest.mark.parametrize("state", ["general_exec", "general_enable"])
def test_enable_check_says_each_router_refused_a_wrong_enable_password_and_prints_neither_password(
    root, monkeypatch, capsys, tmp_path, state
):
    """At general_exec the connect itself is refused; at general_enable the console is already in
    enable mode, the connect asks for nothing, and only `disable` then `enable` ask."""
    wrong = secrets.token_hex(8)
    testbed, default = _mock_lab(tmp_path, state, wrong)
    code = _enable_check(root, monkeypatch, testbed)
    out = capsys.readouterr().out
    assert code == 1
    assert out == "".join(REFUSED.format(name=name) + "\n" for name in ("R1", "R2"))
    assert wrong not in out and default not in out


def test_enable_check_passes_with_the_right_enable_password(root, monkeypatch, capsys, tmp_path):
    testbed, default = _mock_lab(tmp_path, "general_exec", MOCK_ENABLE_PASSWORD)
    code = _enable_check(root, monkeypatch, testbed)
    out = capsys.readouterr().out
    assert (code, out) == (0, "R1: the enable password was accepted\nR2: the enable password was accepted\n")
    assert default not in out


def test_enable_check_names_a_console_an_earlier_refusal_left_at_a_password_prompt(
    root, monkeypatch, capsys, tmp_path
):
    """Two wrong answers were given and the third prompt is open. Unicon's Return on opening is
    the third wrong answer, so the first check fails without asking for the enable password, and
    the second finds both consoles free. The line keeps "NCV_LAB_PASS is wrong" out of it."""
    waiting = {"mode": "password", "tries": 2, "since": time.time()}
    testbed, passwords, _ = _ios_lab(tmp_path, "R1", "R2", state=waiting)
    assert _enable_check(root, monkeypatch, testbed) == 1
    first = capsys.readouterr().out
    labctl = _load_script(root, "labctl.py")
    assert first == "".join(labctl.CONSOLE_ASKING.format(name=name) + "\n" for name in ("R1", "R2"))
    assert _enable_check(root, monkeypatch, testbed) == 0
    second = capsys.readouterr().out
    assert second == "R1: the enable password was accepted\nR2: the enable password was accepted\n"
    assert not [secret for secret in passwords if secret in first + second]


def test_keep_transcripts_takes_and_masks_what_unicon_wrote_behind_ssh(root, monkeypatch, capsys, tmp_path):
    """A made-up `ssh` first on PATH asks for a password as the console server does, then starts
    the stand-in console, so the spawn line and the prompts are Unicon's own text. connect(logfile=)
    keeps the transcript out of /tmp, where a session running now could take it for its own."""
    right = secrets.token_hex(8)
    console = [sys.executable, str(IOS_CONSOLE), str(tmp_path / "state.json"), "R2", right, "30"]
    (tmp_path / "bin").mkdir()
    ssh = tmp_path / "bin" / "ssh"
    ssh.write_text(
        "#!/usr/bin/env bash\n"
        """printf "%s's password: " "$2"; IFS= read -rs _; echo\n"""
        f"exec {shlex.join(console)}\n",
        encoding="utf-8",
    )
    ssh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    user, address = "made-up-user", "192.0.2.161"
    command = ["ssh", "-tt", f"{user}@{address}", "open /default-lab/R2/0"]
    testbed, default = _lab(tmp_path, {"R2": command}, right)
    monkeypatch.setenv("NCV_TESTBED", str(testbed))
    folder = tmp_path / "transcripts"
    folder.mkdir()
    name = "R2-cli-29991231T235959000"
    device = _load_script(root, "labctl.py").load_testbed(str(testbed)).devices["R2"]
    device.connect(
        logfile=str(folder / f"{name}.log"), log_stdout=False, init_exec_commands=[], init_config_commands=[]
    )
    device.disable()
    device.enable()
    device.execute("show running-config")
    device.settings.POST_DISCONNECT_WAIT_SEC = 0
    device.disconnect()

    tool = _load_script(root, "keep_transcripts.py")
    for variable in tool.LOGINS:
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("NCV_CML_USER", user)
    monkeypatch.setenv("NCV_CML_PASS", default)
    monkeypatch.setenv("NCV_LAB_PASS", right)
    capsys.readouterr()  # what the connect printed
    out = tmp_path / "kept"
    assert tool.main(["", "20261222T000000", str(out), str(folder), str(testbed)]) == 0
    assert capsys.readouterr().out == f"kept 1 masked console transcript in {out}\n"
    text = (out / f"{name}.txt").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert f"<hidden>@{address}'s password: <hidden>" in lines
    assert [line for line in lines if "connection to spawn: ssh -tt <hidden>@" in line]
    assert lines.count("Password: <hidden>") == 2  # the connect's enable, and the one above
    assert "R2>" in lines and "R2#" in lines
    after = lines[next(i for i, line in enumerate(lines) if "'show running-config'" in line) + 1 :]
    assert [line for line in after if "%UNICON-" not in line] == []
    assert not [secret for secret in (user, default, right) if secret in text]


def test_enable_retry_refuses_a_console_on_purpose_and_gets_back_in(root, monkeypatch, capsys, tmp_path):
    """One round, with no wait: the first try finds the third prompt open and its Return ends it,
    so the next one is accepted. That is the stand-in's rule. On 2026-12-22 the router R2 gave these
    lines too (fixtures/lab-2026-12-22/console-extracts)."""
    testbed, passwords, states = _ios_lab(tmp_path, "R2")
    labctl = _load_script(root, "labctl.py")
    monkeypatch.setattr(labctl, "RETRY_WAITS", (0,))
    monkeypatch.setenv("NCV_TESTBED", str(testbed))
    code = labctl.main(["labctl.py", "enable-retry"])
    out = capsys.readouterr().out
    assert code == 0, out
    lines = out.splitlines()
    assert lines[:3] == [
        "R2: the enable password was accepted; now made-up ones are sent on purpose, 1 times",
        "R2: refusal 1 of 1: two made-up passwords refused; the right one is tried 0 s later",
        "R2: 0 s after the refusal: not accepted: its console was still at a password prompt "
        "(UniconAuthenticationError)",
    ]
    assert lines[3].startswith("R2: ") and lines[3].endswith(" s after the refusal: accepted")
    assert lines[4:] == ["R2: done; its console is at its enable prompt"]
    assert json.loads(states["R2"].read_text(encoding="utf-8"))["mode"] == "enable"
    assert not [secret for secret in (*passwords, *labctl.MADE_UP) if secret in out]
