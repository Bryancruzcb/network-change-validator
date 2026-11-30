"""The capture's connect against real Unicon, driving Unicon's own mock devices.

Each test starts a mock device as a local process behind tests/console_tap.py, which logs every
byte typed at it; that log is what "sent to the device" means here. No lab and no network is
involved. The mock devices are Unicon 26.8's, in the states its own mock data defines; the few
prompts that data lacks come from MOCK_PROMPTS below. Logins are made up afresh for each test.

The module needs Unicon and Genie (the `lab` extra), which no CI job installs and Windows cannot
install, so it is skipped there; run it from a Python that has the extra. Run it on a machine
that is not busy: Unicon presses return on a console that has printed nothing for ten seconds or
so, and a mock device that starts that slowly makes a test here fail on that keystroke.
"""

from __future__ import annotations

import importlib.util
import re
import secrets
import shlex
import sys
from pathlib import Path

import pytest
import yaml

from ncv import live

MOCK_DEVICE = Path(sys.executable).with_name("mock_device_cli")
pytestmark = pytest.mark.skipif(
    any(importlib.util.find_spec(name) is None for name in ("unicon", "genie")) or not MOCK_DEVICE.exists(),
    reason="needs Unicon, Genie and Unicon's mock devices (the lab extra)",
)

TAP = Path(__file__).with_name("console_tap.py")
FIRST_BOOT = "device is at a first-boot setup dialog; ncv will not answer it"
LOADER = "device is at a loader prompt (loader >); ncv will not boot it"
ROMMON = "device is at a ROMMON prompt (rommon >, grub> or switch:); ncv will not boot it"
BOOT_MODE = "device is at a boot-mode prompt (switch(boot)#); ncv will not load NX-OS from it"
ADMIN_VDC = 'device is at the question "Do you want to enable admin vdc"; ncv will not answer it'
SNMP_PORT = 'device is at the question "Enable the SNMP port?"; ncv will not answer it'
DEFAULT_VDC = 'device is at the question "Boot up system with default vdc"; ncv will not answer it'
NEW_PASSWORD = (
    "device is at a new-password prompt (Enter new password or Confirm password); ncv will not set a password"
)
TCL_CONTINUATION = "device is at a Tcl shell continuation prompt (+>); ncv will not type into it"

# Prompts Unicon's own mock data does not have. Each question accepts the answer Unicon would
# give and then shows an enable prompt, so a guard that misses it fails its test in seconds
# instead of repeating the answer until the connection times out.
MOCK_PROMPTS = """\
admin_vdc:
  prompt: "Do you want to enable admin vdc (yes/no) [n]:"
  commands: {"no": {new_state: enable}}
snmp_port:
  prompt: "Enable the SNMP port? (yes/no) [y]:"
  commands: {"": {new_state: enable}}
default_vdc:
  prompt: "Boot up system with default vdc (yes/no) [y]:"
  commands: {"yes": {new_state: enable}}
new_password:
  prompt: "Enter new password:"
confirm_password:
  prompt: "Confirm password:"
encryption_selection:
  prompt: "Enter your encryption selection [2]: "
  commands: {"2": {new_state: enable}}
tcl_continuation:
  prompt: "+>"
  commands: {"}": {new_state: enable}}
enable:
  prompt: "switch# "
"""


def _mock_testbed(tmp_path, os_name, state, platform=None, mock_data=None, edit=None):
    """Write a testbed whose one device, R3, is a Unicon mock device in the given state, and
    return the testbed's path and the path of the log of what is typed at the device."""
    sent = tmp_path / "sent.bin"
    sent.touch()
    mock = [str(MOCK_DEVICE), "--os", os_name, "--state", state]
    if mock_data is not None:
        (tmp_path / "mock").mkdir()
        (tmp_path / "mock" / "prompts.yaml").write_text(mock_data, encoding="utf-8")
        mock += ["--mock_data_dir", str(tmp_path / "mock")]
    device = {
        "os": os_name,
        "type": "router",
        "credentials": {"default": {"username": secrets.token_hex(4), "password": secrets.token_hex(8)}},
        "connections": {
            "cli": {
                "command": shlex.join([sys.executable, str(TAP), str(sent), *mock]),
                # No waiting after a disconnect, and a short boot timer: both only shorten a
                # failing test, since Unicon reads the timer only after it has sent `boot`.
                "settings": {
                    "POST_DISCONNECT_WAIT_SEC": 0,
                    "GRACEFUL_DISCONNECT_WAIT_SEC": 0,
                    "BOOT_TIMEOUT": 5,
                },
                # As in the example testbeds, with a timeout long enough that a slow start of
                # the mock device does not make Unicon's prompt recovery press return.
                "arguments": {"learn_hostname": True, "prompt_recovery": True, "connection_timeout": 60},
            }
        },
    }
    if platform is not None:
        device["platform"] = platform
    testbed = {"devices": {"R3": device}}
    if edit is not None:
        edit(testbed)
    path = tmp_path / "testbed.yaml"
    path.write_text(yaml.safe_dump(testbed), encoding="utf-8")
    return path, sent


def _typed_lines(sent: Path) -> list[str]:
    return sent.read_bytes().decode().split("\r")


@pytest.mark.parametrize(
    "os_name, platform, state, custom, refusal",
    [
        # Unicon answers each of these, when nothing stops it, with the text in the comment.
        ("nxos", "n9k", "n9k_loader", False, LOADER),  # boot
        ("nxos", "n9k", "n9k_boot", False, BOOT_MODE),  # load-nxos
        ("nxos", "n9k", "n9k_boot_config", False, BOOT_MODE),  # end, then load-nxos
        ("iosxe", None, "general_rommon", False, ROMMON),  # rommon1>: dir bootflash:, then boot
        ("iosxe", "cat8k", "c8kv_rommon", False, ROMMON),  # grub>: the same
        ("iosxe", "cat3k", "cat3k_rommon", False, ROMMON),  # switch: the same, from flash:
        ("nxos", "n9k", "admin_vdc", True, ADMIN_VDC),  # no
        ("nxos", "n9k", "snmp_port", True, SNMP_PORT),  # a bare return, which takes the default
        ("nxos", "n9k", "default_vdc", True, DEFAULT_VDC),  # yes
        ("nxos", "n9k", "new_password", True, NEW_PASSWORD),  # the login's password
        ("nxos", "n9k", "confirm_password", True, NEW_PASSWORD),  # the login's password
        ("iosxe", None, "tcl_continuation", True, TCL_CONTINUATION),  # }
        ("nxos", "n9k", "vdc3_password_standard", False, FIRST_BOOT),  # n
        ("nxos", "n9k", "vdc3_enter_password", False, FIRST_BOOT),  # the login's password
        ("nxos", "n9k", "vdc3_confirm_password", False, FIRST_BOOT),  # the login's password
        ("ios", None, "ios_setup", False, FIRST_BOOT),  # no
        ("ios", None, "ios_setup_mgmt", False, FIRST_BOOT),  # Ctrl-C
        ("iosxe", None, "enter_enable_secret", False, FIRST_BOOT),  # an enable secret
        ("iosxe", None, "confirm_enable_secret", False, FIRST_BOOT),  # an enable secret
        ("iosxe", None, "management_setup_confirm_selection", False, FIRST_BOOT),  # 2, which saves
        ("iosxe", None, "encryption_selection", True, FIRST_BOOT),  # 2
    ],
)
def test_the_capture_refuses_a_guarded_prompt_and_sends_nothing(
    tmp_path, os_name, platform, state, custom, refusal
):
    testbed, sent = _mock_testbed(tmp_path, os_name, state, platform, MOCK_PROMPTS if custom else None)
    out = tmp_path / "out"
    with pytest.raises(RuntimeError) as raised:
        live.snapshot_live(str(testbed), str(out), True, features=("interface",))
    # One comparison, so that a failure shows what was typed at the device beside the error.
    assert (sent.read_bytes(), str(raised.value)) == (
        b"",
        f"lab capture failed for R3 during connect: {refusal}",
    )
    assert not out.exists()


def _connected(testbed: Path):
    """The testbed's R3, connected the way a capture connects it."""
    from genie.testbed import load

    device = load(str(testbed)).devices["R3"]
    live.connect_for_capture(device)
    return device


def test_a_connect_at_an_nxos_enable_prompt_sends_nothing(tmp_path):
    testbed, sent = _mock_testbed(tmp_path, "nxos", "exec", "n9k")
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        assert sent.read_bytes() == b""
    finally:
        device.disconnect()


def test_an_iosxe_connect_at_a_user_prompt_still_reaches_enable_with_only_enable_and_shows(tmp_path):
    """The path the recorded IOS XE captures took: a console at `Router>` that Unicon moves to
    enable. The guard must leave that alone. The show commands are the IOS XE plugin's own."""
    testbed, sent = _mock_testbed(tmp_path, "iosxe", "general_exec_no_password")
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        typed = _typed_lines(sent)
        assert "enable" in typed
        assert [line for line in typed if line not in ("", "enable") and not line.startswith("show ")] == []
    finally:
        device.disconnect()


def _two_login_mock(console_password: str, device_password: str, after_console_login: str) -> str:
    """Mock data for a console server that asks for its own password and then shows the device:
    its `login:` prompt, or whatever state `after_console_login` names."""
    return f"""\
console_password:
  prompt: "Password: "
  commands: {{"{console_password}": {{new_state: {after_console_login}}}}}
device_login:
  prompt: "login: "
  commands: {{"admin": {{new_state: device_password}}}}
device_password:
  prompt: "Password: "
  commands: {{"{device_password}": {{new_state: enable}}}}
secure_password:
  prompt: "Do you want to enforce secure password standard (yes/no) [y]:"
enable:
  prompt: "switch# "
"""


@pytest.fixture
def r3_example_on_a_mock(tmp_path, root, monkeypatch):
    """R3's connection from testbeds/cml-console-r3.yaml.example, pointed at a mock console
    server and device: only its command, timeout and disconnect waits are replaced, so the
    credentials, their order and its settings are the example's own."""
    console_password, device_password = secrets.token_hex(8), secrets.token_hex(8)
    monkeypatch.setenv("NCV_CML_USER", secrets.token_hex(4))
    monkeypatch.setenv("NCV_CML_PASS", console_password)
    monkeypatch.setenv("NCV_LAB_PASS", device_password)
    example = yaml.safe_load((root / "testbeds/cml-console-r3.yaml.example").read_text(encoding="utf-8"))

    def build(after_console_login: str):
        def use_the_example(testbed):
            mock_cli = testbed["devices"]["R3"]["connections"]["cli"]
            cli = example["devices"]["R3"]["connections"]["cli"]
            cli["command"] = mock_cli["command"]
            cli["arguments"]["connection_timeout"] = mock_cli["arguments"]["connection_timeout"]
            cli["settings"] = {**cli.get("settings", {}), **mock_cli["settings"]}
            testbed["testbed"] = example["testbed"]
            testbed["devices"] = {"R3": example["devices"]["R3"]}

        mock_data = _two_login_mock(console_password, device_password, after_console_login)
        testbed, sent = _mock_testbed(tmp_path, "nxos", "console_password", "n9k", mock_data, use_the_example)
        return testbed, sent, console_password, device_password

    return build


def test_the_r3_example_logs_in_with_its_two_credentials_and_no_other_keystroke(r3_example_on_a_mock):
    testbed, sent, console_password, device_password = r3_example_on_a_mock("device_login")
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        assert _typed_lines(sent) == [console_password, "admin", device_password, ""]
    finally:
        device.disconnect()


def test_the_r3_example_sends_a_visible_first_boot_question_nothing_after_the_console_login(
    r3_example_on_a_mock, tmp_path
):
    testbed, sent, console_password, _ = r3_example_on_a_mock("secure_password")
    with pytest.raises(RuntimeError) as raised:
        live.snapshot_live(str(testbed), str(tmp_path / "out"), True, features=("interface",))
    assert str(raised.value) == f"lab capture failed for R3 during connect: {FIRST_BOOT}"
    assert _typed_lines(sent) == [console_password, ""]


# What Unicon's connect statements may do without changing a device: fail the connect, log in,
# press a bare return, answer the local ssh client's host-key question, or page output.
HARMLESS_ACTIONS = {
    "connection_refused_handler",
    "connection_failure_handler",
    "permission_denied_handler",
    "bad_password_handler",
    "incorrect_login_handler",
    "no_password_handler",
    "user_access_verification",
    "login_handler",
    "password_handler",
    "passphrase_handler",
    "escape_char_callback",
    "wait_and_enter",
    "syslog_wait_send_return",
    "ssh_continue_connecting",
    "more_prompt_handler",
}
# For every other statement, a piece of its pattern and the prompts it answers.
ANSWERED_PROMPTS = {
    "Enter new password": ["Enter new password:", "Confirm password:"],
    "enable secret": ["Enter enable secret:", "  Confirm enable secret: "],
    "configuration dialog": [
        "Would you like to enter the initial configuration dialog? [yes/no]: ",
        "Would you like to enter the basic configuration dialog (yes/no): ",
    ],
    "basic management setup": ["Would you like to enter basic management setup? [yes/no]: "],
    "Enter your selection": ["Enter your selection [2]: "],
    "Enter your encryption selection": ["Enter your encryption selection [2]: "],
    r"\+\>": ["+>"],
    "enable admin vdc": ["Do you want to enable admin vdc (yes/no) [n]:"],
    "default vdc": ["Boot up system with default vdc (yes/no) [y]:"],
    "SNMP port": ["Enable the SNMP port? (yes/no) [y]:"],
    "the password for": ['Enter the password for "admin":', 'Confirm the password for "admin":'],
    "secure password standard": ["Do you want to enforce secure password standard (yes/no) [y]:"],
    "Auto Provisioning": [
        "Abort Power On Auto Provisioning [yes - continue with normal setup, skip - bypass password "
        "and basic configuration, no - continue with Power On Auto Provisioning] (yes/skip/no)[no]:"
    ],
}


def _is_harmless(statement) -> bool:
    """Whether a connect statement's action is one of HARMLESS_ACTIONS. Unicon turns the action
    strings `sendline()` and `sendline(no)` into its `sendline` with the text as an argument, so
    that one is harmless only when it has no text to send."""
    name = getattr(statement.action, "__name__", str(statement.action))
    if name == "sendline":
        return not any((statement.args or {}).values())
    return name in HARMLESS_ACTIONS


@pytest.mark.parametrize("os_name, platform", [("nxos", "n9k"), ("iosxe", None), ("ios", None)])
def test_the_guard_refuses_every_prompt_unicons_connect_would_answer(tmp_path, os_name, platform):
    """Unicon's own connect dialog, read from the plugin a capture would use: each statement in
    it either does something harmless or answers prompts that the guard refuses first. A Unicon
    release that adds an answer fails here until the answer is classified."""
    from unicon import Connection

    connection = Connection(
        hostname="R3",
        start=["true"],
        os=os_name,
        platform=platform,
        credentials={"default": {"username": secrets.token_hex(4), "password": secrets.token_hex(8)}},
        log_stdout=False,
        logfile=str(tmp_path / "unicon.log"),
    )
    # The provider a connect would build; nothing is started or sent by asking it for its dialog.
    dialog = connection.connection_provider_class(connection).get_connection_dialog()
    guard_patterns = [pattern for pattern, _ in live.GUARDED_PROMPTS]
    answered = [statement for statement in dialog.statements if not _is_harmless(statement)]
    assert len(answered) >= 7  # the generic plugin's own answers, so the walk above found them
    for statement in answered:
        pieces = [piece for piece in ANSWERED_PROMPTS if piece in statement.pattern]
        assert pieces, f"Unicon answers a prompt this test does not know: {statement.pattern!r}"
        for prompt in ANSWERED_PROMPTS[max(pieces, key=len)]:
            assert re.search(statement.pattern, prompt), (statement.pattern, prompt)
            assert any(re.search(pattern, prompt) for pattern in guard_patterns), prompt
