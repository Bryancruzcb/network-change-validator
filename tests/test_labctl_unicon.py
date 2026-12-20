"""scripts/lab/labctl.py's enable-check against real Unicon, driving Unicon's own mock devices.

R1 and R2 are Unicon 26.8's iosxe mock device, each behind tests/console_tap.py as in
tests/test_live_unicon.py, whose enable password is the mock data's `cisco`. The other passwords
are made up afresh for each test. No lab and no network is involved. The mock echoes what is typed
at its password prompt, so its transcript holds the made-up passwords; the check's output must
not. Skipped where the lab extra is not installed, as tests/test_live_unicon.py is.
"""

from __future__ import annotations

import secrets
import shlex
import sys

import pytest
import yaml
from test_lab_scripts import _load_script
from test_live_unicon import MOCK_DEVICE, TAP, pytestmark  # noqa: F401  (skips this module too)

MOCK_ENABLE_PASSWORD = "cisco"
REFUSED = (
    "{name}: the router refused the enable password (NCV_LAB_PASS). Its console answered and asked "
    "for it after `enable`, so the CML login worked."
)


def _mock_lab(tmp_path, state, enable_password):
    """A testbed whose R1 and R2 are iosxe mock devices in `state`, with a made-up default
    password and `enable_password` as the enable credential; returns its path and the default."""
    default = secrets.token_hex(8)
    devices = {}
    for name in ("R1", "R2"):
        sent = tmp_path / f"{name}-sent.bin"
        sent.touch()
        mock = [str(MOCK_DEVICE), "--os", "iosxe", "--state", state]
        devices[name] = {
            "os": "iosxe",
            "type": "router",
            "connections": {
                "cli": {
                    "command": shlex.join([sys.executable, str(TAP), str(sent), *mock]),
                    "settings": {"POST_DISCONNECT_WAIT_SEC": 0, "GRACEFUL_DISCONNECT_WAIT_SEC": 0},
                    "arguments": {"learn_hostname": True, "prompt_recovery": True, "connection_timeout": 60},
                }
            },
        }
    credentials = {
        "default": {"username": "developer", "password": default},
        "enable": {"password": enable_password},
    }
    testbed = {"testbed": {"name": "mock-lab", "credentials": credentials}, "devices": devices}
    path = tmp_path / "testbed.yaml"
    path.write_text(yaml.safe_dump(testbed), encoding="utf-8")
    return path, default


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
