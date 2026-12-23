"""The capture's connect against real Unicon, driving Unicon's own mock devices.

Each test starts a mock device as a local process behind tests/console_tap.py, which logs every
byte typed at it; that log is what "sent to the device" means here. No lab and no network is
involved. The mock devices are Unicon 26.8's, in the states its own mock data defines; the few
prompts that data lacks come from MOCK_PROMPTS below. Logins are made up afresh for each test.

The module needs Unicon and Genie (the `lab` extra), which no CI job installs and Windows cannot
install, so it is skipped there; run it from a Python that has the extra.

Unicon presses return on a console that has printed nothing for a while, 14 seconds at its own
settings, before there is a prompt for the guard to see (docs/LIVE.md, "What the guard does not
stop"). A mock device on a busy machine can start later than that, so the testbeds here make
Unicon wait five minutes for the first output. The tests of that return use a shell script as the
console and set Unicon's own wait back.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import shlex
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from test_live import (
    ESCAPE_LINE,
    GUARDED_PROMPT_EXAMPLES,
    MODE_PROMPT_EXAMPLES,
    PLATFORM_PROMPTS_LEFT_ALONE,
    PROMPTS_LEFT_ALONE,
    UNICON_MATCHING_EXAMPLES,
    UNICONS_HELD_RETURN,
    unicon_finds,
)

from ncv import live
from ncv.snapshot import load_snapshot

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
CONFIG_MODE = "device is in configuration mode (a prompt like (config)#); ncv will not leave it"
MAINTENANCE_MODE = "device is in maintenance mode ((maint-mode)#); ncv will not stop maintenance"
SHELL = "device is at a Linux shell prompt (bash or guest shell); ncv will not exit it"
LINE_CARD = "device is at a line card prompt (module-1# or root@lc1); ncv will not exit it"
DEBUG_PROMPT = "device is at a debug prompt (Linux(debug)#, sqlite> or L2RIBCLIENT>); ncv will not exit it"
TCL_SHELL = "device is in the Tcl shell ((tcl)#); ncv will not exit it"
CONFIGLET_MODE = "device is in a configlet mode ((acm)#, (syntax)# or (rules)#); ncv will not leave it"
MACRO = "device is at a macro prompt ({..} > or then.else.fi>); ncv will not type into it"

# Prompts Unicon's own mock data does not have. Each question accepts the answer Unicon would
# give and then shows an enable prompt, so a guard that misses it fails its test in seconds
# instead of repeating the answer until the connection times out.
MOCK_PROMPTS = """\
dual_stage_uncommitted:
  prompt: "switch(config-dual-stage)# "
  commands: {"end": {new_state: commit_question}}
commit_question:
  prompt: "Uncommitted changes found, commit them before exiting (yes/no/cancel)? [cancel] "
  commands: {"no": {new_state: enable}}
xe_config_uncommitted:
  prompt: "Router(config)#"
  commands: {"end": {new_state: xe_commit_question}}
xe_commit_question:
  prompt: "Uncommitted changes found, commit them? [yes/no/CANCEL] "
  commands: {"no": {new_state: enable}}
hostname_like_a_line_card:
  prompt: "leaf-module-1# "
  commands: {"exit": {new_state: enable}}
hostname_like_a_shell:
  prompt: "lab-bash-1# "
  commands: {"exit": {new_state: enable}}
hostname_like_rommon:
  prompt: "lab-rommon>"
  commands: {"boot": {new_state: enable}}
hostname_like_a_loader:
  prompt: "core-uploader>"
  commands: {"boot": {new_state: enable}}
switch_after_escape:
  prompt: "\\x1b7switch: "
  commands: {"boot": {new_state: enable}}
maintenance_enable:
  prompt: "switch(maint-mode)# "
named_maintenance_enable:
  prompt: "R3(maint-mode)# "
  commands:
    "show interface": |
      mgmt0 is up
      admin state is up,
        Hardware: Ethernet, address: 5254.0012.3456 (bia 5254.0012.3456)
        MTU 1500 bytes, BW 1000000 Kbit , DLY 10 usec
        reliability 255/255, txload 1/255, rxload 1/255
        Encapsulation ARPA, medium is broadcast
        full-duplex, 1000 Mb/s
        1 minute input rate 0 bits/sec, 0 packets/sec
        1 minute output rate 0 bits/sec, 0 packets/sec
        Rx
          2 input packets 0 unicast packets 2 multicast packets
          0 broadcast packets 120 bytes
        Tx
          22 output packets 0 unicast packets 18 multicast packets
          4 broadcast packets 4726 bytes
    "show running-config": |
      hostname R3
      system mode maintenance
admin_vdc:
  prompt: "Do you want to enable admin vdc (yes/no) [n]:"
  commands: {"no": {new_state: enable}}
snmp_port:
  prompt: "Enable the SNMP port? (yes/no) [y]:"
  commands: {"": {new_state: enable}}
snmp_then_syslog:
  prompt: "Enable the SNMP port? (yes/no) [y]:\\r\\n%ETHPORT-5-IF_UP: Interface mgmt0 is up\\r\\n"
  commands: {"": {new_state: enable}}
setup_then_syslog:
  prompt: "Would you like to enter the initial configuration dialog? [yes/no]: \\r\\n\\
    %LINK-3-UPDOWN: Interface GigabitEthernet0/0, changed state to up\\r\\n"
  commands: {"": {new_state: enable}, "no": {new_state: enable}}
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
dialog_variant:
  prompt: "Would you like to enter the initial configuration dialog? (yes/no) [no]:"
  commands: {"no": {new_state: enable}}
tcl_continuation:
  prompt: "+>"
  commands: {"}": {new_state: enable}}
ios_user:
  prompt: "R3>"
  commands: {"enable": {new_state: ios_enable}}
ios_enable:
  prompt: "R3#"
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
                # TRANSITION_WAIT, 2 in Unicon, plus a fifth of connection_timeout is how long
                # Unicon waits for a console's first output before it presses return. The guard
                # cannot stop that return, and a mock device on a busy machine can start later, so
                # here Unicon waits five minutes. A mock device that starts in time costs nothing;
                # one that stays alive and silent holds its test for about seven minutes.
                "settings": {
                    "POST_DISCONNECT_WAIT_SEC": 0,
                    "GRACEFUL_DISCONNECT_WAIT_SEC": 0,
                    "BOOT_TIMEOUT": 5,
                    "TRANSITION_WAIT": 300,
                },
                # As in the example testbeds. Prompt recovery types its keys once this timeout
                # has run out after the first output.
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


def _console_testbed(tmp_path, os_name, script, *, platform=None, settings=None, **arguments):
    """The same for a stand-in console: an `sh` script that prints what a test needs, when it needs
    it. In the script `read line` waits for a return. A line ends in `\\n` there: the tap's terminal
    adds the `\\r`. The testbed names the device."""

    def use_the_script(testbed):
        cli = testbed["devices"]["R3"]["connections"]["cli"]
        cli["command"] = shlex.join(
            [sys.executable, str(TAP), str(tmp_path / "sent.bin"), "sh", "-c", script]
        )
        cli["settings"].update(settings or {})
        cli["arguments"].update(learn_hostname=False, **arguments)

    return _mock_testbed(tmp_path, os_name, "none", platform, edit=use_the_script)


def _typed_lines(sent: Path) -> list[str]:
    return sent.read_bytes().decode().split("\r")


def _refusal_of_a_capture(testbed: Path, tmp_path: Path) -> str:
    """What a capture that fails at connect says after `during connect: `."""
    with pytest.raises(RuntimeError) as raised:
        live.snapshot_live(str(testbed), str(tmp_path / "out"), True, features=("interface",))
    text = str(raised.value)
    start = "lab capture failed for R3 during connect: "
    assert text.startswith(start)
    return text.removeprefix(start)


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
        ("iosxe", None, "switch_after_escape", True, ROMMON),  # dir bootflash:, then boot
        # A healthy router whose user prompt Unicon takes for ROMMON, and text that ends like the
        # NX-OS loader prompt (a real NX-OS exec prompt ends in `#`).
        ("iosxe", None, "hostname_like_rommon", True, ROMMON),  # dir bootflash:, then boot
        ("ios", None, "hostname_like_rommon", True, ROMMON),  # boot
        ("nxos", "n9k", "hostname_like_a_loader", True, LOADER),  # boot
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
        # The question rows are wider than Unicon's own statements, find their words anywhere and
        # apply to every platform. Without that, Unicon answered these: its prompt recovery typed
        # a return, Ctrl-U, Ctrl-Z, a return and Ctrl-^ at a question its own pattern misses, and
        # a return, Ctrl-^ and Ctrl-C at an NX-OS question on a device whose testbed says iosxe;
        # with the row anchored at the end, it pressed return twice below the SNMP question when
        # a syslog line followed, and its setup statement typed `no` below the setup dialog's. A
        # return, as the question reads, takes its default.
        ("ios", None, "dialog_variant", True, FIRST_BOOT),
        ("iosxe", None, "admin_vdc", True, ADMIN_VDC),
        ("nxos", "n9k", "snmp_then_syslog", True, SNMP_PORT),
        ("ios", None, "setup_then_syslog", True, FIRST_BOOT),
    ],
)
def test_the_capture_refuses_a_guarded_prompt_and_sends_nothing(
    tmp_path, os_name, platform, state, custom, refusal
):
    _capture_is_refused_with_nothing_typed(tmp_path, os_name, platform, state, custom, refusal)


def _capture_is_refused_with_nothing_typed(tmp_path, os_name, platform, state, custom, refusal):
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


@pytest.mark.parametrize(
    "os_name, platform, state, custom, refusal",
    [
        # Unicon leaves each of these modes, when nothing stops it, by typing the text in the
        # comment. Where the mock device does not know that text, Unicon goes on to its prompt
        # recovery, whose keys differ by plugin: on NX-OS and IOS returns, Ctrl-U, Ctrl-Z and
        # Ctrl-^, on IOS XE a return, Ctrl-^ and Ctrl-C.
        ("nxos", "n9k", "config", False, CONFIG_MODE),  # end
        ("nxos", "n9k", "config_line", False, CONFIG_MODE),  # end
        ("nxos", "n9k", "config_dual", False, CONFIG_MODE),  # end
        ("nxos", "n9k", "dual_stage_uncommitted", True, CONFIG_MODE),  # end, then no to the commit
        ("nxos", "n9k", "config_maint", False, CONFIG_MODE),  # end
        ("nxos", "n9k", "config_session", False, CONFIG_MODE),  # end, then prompt recovery
        ("nxos", "n9k", "bash", False, SHELL),  # exit
        ("nxos", "n9k", "bash_root", False, SHELL),  # exit, then prompt recovery
        ("nxos", "n9k", "bash_n3k", False, SHELL),  # exit
        ("nxos", "n9k", "guestshell", False, SHELL),  # exit
        ("nxos", "n9k", "attach_module", False, LINE_CARD),  # exit
        ("nxos", "n9k", "attach_module_elam", False, LINE_CARD),  # exit
        ("nxos", "n9k", "attach_module_elam_insel", False, LINE_CARD),  # exit, twice
        ("nxos", "n9k", "lc_shell", False, LINE_CARD),  # exit, twice
        ("nxos", "n9k", "debug", False, DEBUG_PROMPT),  # exit
        ("nxos", "n9k", "sqlite", False, DEBUG_PROMPT),  # .exit, then exit
        ("nxos", "n9k", "nxos_l2rib_pycl_random", False, DEBUG_PROMPT),  # exit, twice
        # A healthy switch at its enable prompt, with a hostname Unicon takes for a mode.
        ("nxos", "n9k", "hostname_like_a_line_card", True, LINE_CARD),  # exit
        ("nxos", "n9k", "hostname_like_a_shell", True, SHELL),  # exit
        ("iosxe", None, "general_config", False, CONFIG_MODE),  # end
        ("iosxe", None, "c9k_config_line", False, CONFIG_MODE),  # end
        ("iosxe", None, "xe_config_uncommitted", True, CONFIG_MODE),  # end, then no to the commit
        ("iosxe", None, "config_pki_hexmode", False, CONFIG_MODE),  # a return and a show command
        ("iosxe", None, "general_maintenance_mode", False, MAINTENANCE_MODE),  # stop maintenance, yes
        ("iosxe", None, "general_bash", False, SHELL),  # exit
        ("iosxe", None, "guestshell", False, SHELL),  # exit
        ("iosxe", None, "tclsh", False, TCL_SHELL),  # a return, then exit
        ("iosxe", None, "acm_configlet", False, CONFIGLET_MODE),  # a return, then end
        ("iosxe", None, "syntax_check", False, CONFIGLET_MODE),  # a return, end, Ctrl-^ and Ctrl-C
        ("iosxe", None, "acm_rules", False, CONFIGLET_MODE),  # a return, end, Ctrl-^ and Ctrl-C
        ("iosxe", None, "macro_prompt_brace", False, MACRO),  # a return and a show command
        ("iosxe", None, "macro_prompt_then_else_fi", False, MACRO),  # a return and a show command
        ("ios", None, "config", False, CONFIG_MODE),  # end
        ("ios", None, "config_line", False, CONFIG_MODE),  # end
        ("ios", None, "config_ca_trustpoint", False, CONFIG_MODE),  # end
    ],
)
def test_the_capture_refuses_a_mode_unicon_would_leave_and_sends_nothing(
    tmp_path, os_name, platform, state, custom, refusal
):
    _capture_is_refused_with_nothing_typed(tmp_path, os_name, platform, state, custom, refusal)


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


def test_an_ios_connect_at_a_user_prompt_reaches_enable_with_only_enable(tmp_path):
    """A healthy `ios` device, the `os` of the recorded IOSv R3: Unicon types `enable` at its user
    prompt and nothing else, and the guard must leave that alone. The testbed names the device
    instead of learning its hostname, for the reason given under the maintenance-mode capture."""

    def name_the_device(testbed):
        testbed["devices"]["R3"]["connections"]["cli"]["arguments"]["learn_hostname"] = False

    testbed, sent = _mock_testbed(tmp_path, "ios", "ios_user", None, MOCK_PROMPTS, name_the_device)
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        typed = _typed_lines(sent)
        assert "enable" in typed
        assert [line for line in typed if line not in ("", "enable")] == []
    finally:
        device.disconnect()


@pytest.mark.parametrize("os_name", ["iosxe", "ios"])
@pytest.mark.parametrize("above", ["", "User Access Verification\\r\\n\\r\\n"])
def test_a_password_prompt_that_ends_in_switch_gets_the_login_password(tmp_path, os_name, above):
    """`Password for switch:` ends like a Catalyst boot loader's `switch:`, which Unicon's ROMMON
    state also takes. Unicon's password statement answers it first, and the guard must leave that
    to Unicon: bare returns aside, only the password is typed, and on IOS XE then the plugin's own
    `enable`, twice, and `show install summary`, as at any IOS XE enable prompt. The testbed names
    the device, for the reason given under the maintenance-mode capture."""
    password = secrets.token_hex(8)
    mock_data = MOCK_PROMPTS + (
        f'password_for_switch:\n  prompt: "{above}Password for switch: "\n'
        f'  commands: {{"{password}": {{new_state: ios_enable}}}}\n'
    )

    def name_the_device_and_set_its_password(testbed):
        r3 = testbed["devices"]["R3"]
        r3["connections"]["cli"]["arguments"]["learn_hostname"] = False
        r3["credentials"]["default"]["password"] = password

    testbed, sent = _mock_testbed(
        tmp_path, os_name, "password_for_switch", None, mock_data, name_the_device_and_set_its_password
    )
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        after_login = ["enable", "enable", "show install summary"] if os_name == "iosxe" else []
        assert [line for line in _typed_lines(sent) if line] == [password, *after_login]
    finally:
        device.disconnect()


def test_a_connect_at_an_nxos_enable_prompt_in_maintenance_mode_sends_nothing(tmp_path):
    """On NX-OS `switch(maint-mode)#` is an ordinary enable prompt: the same words that mean a
    mode to leave on IOS XE. The guard's rows for `nxos` must not refuse it."""
    testbed, sent = _mock_testbed(tmp_path, "nxos", "maintenance_enable", "n9k", MOCK_PROMPTS)
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        assert sent.read_bytes() == b""
    finally:
        device.disconnect()


def test_an_nxos_device_in_maintenance_mode_is_still_captured(tmp_path):
    """A whole capture from `R3(maint-mode)#`: the interface Genie learns and the running config
    are in the snapshot, and only show commands were typed.

    The testbed names the device here instead of learning its hostname. The mock device prints
    an escape sequence before each prompt, Unicon learns that as part of the hostname, and its
    first command then fails on a prompt pattern that no longer compiles."""

    def name_the_device(testbed):
        testbed["devices"]["R3"]["connections"]["cli"]["arguments"]["learn_hostname"] = False

    testbed, sent = _mock_testbed(
        tmp_path, "nxos", "named_maintenance_enable", "n9k", MOCK_PROMPTS, name_the_device
    )
    out = tmp_path / "out"
    live.snapshot_live(str(testbed), str(out), True, features=("interface",))
    snapshot = load_snapshot(out)
    assert snapshot["interface"]["R3"]["interfaces"]["Mgmt0"]["oper_status"] == "up"
    assert "system mode maintenance" in snapshot["config"]["R3"]["running"]
    typed = _typed_lines(sent)
    assert "show interface" in typed and "show running-config" in typed
    assert [line for line in typed if line and not line.startswith("show ")] == []


def test_an_iosxe_connect_to_a_device_in_controller_mode_does_not_stop_its_pnp_discovery(tmp_path):
    """Unicon's mock ISR answers `show version | include operating mode` with
    `Controller-Managed`. Left to itself, Unicon 26.8's IOS XE plugin asked it that on connect and
    then sent `pnpa service discovery stop`, `show version`, `show inventory` and `uname -a`."""
    testbed, sent = _mock_testbed(tmp_path, "iosxe", "isr_exec_1")
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        typed = _typed_lines(sent)
        # One comparison, so that a failure shows everything that was typed at the device.
        assert [line for line in typed if line not in ("", "enable", "show install summary")] == []
    finally:
        device.disconnect()


# What a stand-in prints for its console server, as a `printf` format: the escape line alone, and
# the three lines CML's console server prints above the device's own output, in one write, as
# Unicon most likely read them in the 2026-12-19 connects.
ESCAPE_LINE_ALONE = r"Escape character is '^]'.\n"
CML_LINES = r"Connecting to console for R1\nConnected to CML terminalserver.\n" + ESCAPE_LINE_ALONE


def _guarded(os_name: str, output: str) -> bool:
    return any(unicon_finds(pattern, output) for pattern, _ in live.guarded_prompts(os_name))


@pytest.mark.parametrize("os_name", sorted(live.GUARDED_MODES))
def test_unicons_escape_line_step_presses_no_return_where_the_guard_refuses(os_name):
    """Unicon's own step after a console server's escape line, run on a stand-in for its session
    with the settings a capture's connect gives it, and none of its waits. It types nothing at any
    output the guard refuses. At `R3#` it presses return seven times while nothing answers."""
    from unicon.plugins.generic.settings import GenericSettings
    from unicon.plugins.generic.statements import escape_char_callback

    device = SimpleNamespace(os=os_name, connections={"cli": {}}, connect=lambda **_: None)
    live.connect_for_capture(device)
    settings = GenericSettings()
    settings.update(device.connections["cli"].get("settings", {}))
    settings.ESCAPE_CHAR_CHATTY_TERM_WAIT = settings.ESCAPE_CHAR_PROMPT_WAIT = 0

    def typed_below_the_escape_line(output):
        typed = []
        spawn = SimpleNamespace(
            settings=settings,
            buffer=ESCAPE_LINE + output,
            read_update_buffer=lambda: None,
            send=typed.append,
            log=SimpleNamespace(warning=lambda *_: None),
        )
        escape_char_callback(spawn)
        return typed

    refused = [output for output in EVERY_EXAMPLE_OUTPUT if _guarded(os_name, ESCAPE_LINE + output)]
    assert len(refused) >= 400
    assert [output for output in refused if typed_below_the_escape_line(output)] == []
    assert typed_below_the_escape_line("R3#") == ["\r"] * 7


@pytest.mark.parametrize(
    "os_name, platform, server, prompt, refusal",
    [
        ("nxos", "n9k", ESCAPE_LINE_ALONE, "Abort Auto Provisioning (yes/no)[no]:", FIRST_BOOT),
        ("iosxe", None, CML_LINES, "rommon 1 > ", ROMMON),
    ],
    ids=["poap", "rommon"],
)
def test_a_guarded_prompt_shown_after_the_escape_line_gets_no_return(
    tmp_path, monkeypatch, os_name, platform, server, prompt, refusal
):
    """The prompt comes up while Unicon waits after a console server's escape line. Without the
    setting ncv adds to, Unicon pressed return at it a second later.

    No clock decides this test, so a busy machine cannot fail it. Unicon's wait for quiet at that
    step is wrapped: it first tells the console to show the prompt and reads until the prompt has
    come. Then Unicon's own wait runs, and its look for the setting's prompts, with this one on the
    screen. The script writes `<shown>` into the log of typed bytes just before it prints the
    prompt, so a byte after that mark was typed at the prompt. A return before the mark was typed
    at a console that showed none: Unicon presses one when it reads CML's `Connected` line ahead of
    the escape line, which the guard cannot stop."""
    from unicon.plugins.generic import statements

    at_the_step, log = tmp_path / "at-the-step", tmp_path / "sent.bin"
    unicons_wait_for_quiet = statements.chatty_term_wait

    def wait_with_the_prompt_shown(spawn, *args, **kwargs):
        at_the_step.touch()
        give_up = time.monotonic() + 60
        while prompt not in spawn.buffer and time.monotonic() < give_up:
            spawn.read_update_buffer()
        unicons_wait_for_quiet(spawn, *args, **kwargs)

    monkeypatch.setattr(statements, "chatty_term_wait", wait_with_the_prompt_shown)
    script = (
        f"printf {shlex.quote(server)}; until [ -e {shlex.quote(str(at_the_step))} ]; do sleep 0.05; done; "
        f"printf '<shown>' >> {shlex.quote(str(log))}; printf '{prompt}'; "
        f"while read line; do printf '{prompt}'; done"
    )
    testbed, sent = _console_testbed(tmp_path, os_name, script, platform=platform)
    refused_with = _refusal_of_a_capture(testbed, tmp_path)
    before, shown, after = sent.read_bytes().partition(b"<shown>")
    assert (before.strip(b"\r"), shown, after, refused_with) == (b"", b"<shown>", b"", refusal)


# Unicon's own wait for a first output, 6 seconds with this timeout. The tap drops a return typed
# before it has started; on a machine that slow, prompt recovery's return 20 seconds later serves.
UNICONS_OWN_WAIT = {"settings": {"TRANSITION_WAIT": 2}, "connection_timeout": 20}
# Behind a console server's lines the return comes from Unicon's step after the escape line, the
# step whose setting ncv adds to. Prompt recovery is off there, so that no later return of
# Unicon's can stand in for that one: were it held at a console that shows nothing, the connect
# would fail. With prompt recovery on, both rows passed after a minute on a copy of ncv that held
# every return.
BEHIND_A_CONSOLE_SERVER = {"prompt_recovery": False}


@pytest.mark.parametrize("prompt, refusal", [("R3#", None), ("rommon 1 > ", ROMMON)], ids=["R3", "rommon"])
@pytest.mark.parametrize(
    "server, options",
    [("", UNICONS_OWN_WAIT), (CML_LINES, BEHIND_A_CONSOLE_SERVER)],
    ids=["silent", "console-server"],
)
def test_a_console_that_waits_for_a_return_gets_one_from_unicon(tmp_path, server, options, prompt, refusal):
    """The returns docs/LIVE.md says the guard cannot stop. The console prints its prompt only in
    answer to a return, as an idle router's can: a healthy one connects because of it, which is why
    ncv does not refuse a silent console, and one at a guarded prompt gets that return and is then
    refused. Unicon presses it once at a console that has printed nothing. After the escape line it
    presses again when a second passes with no answer, so on a busy machine there can be more."""
    script = f"printf {shlex.quote(server)}; while read line; do printf '{prompt}'; done"
    testbed, sent = _console_testbed(tmp_path, "ios", script, **options)
    if refusal is None:
        device = _connected(testbed)
        try:
            assert device.state_machine.current_state == "enable"
            typed = sent.read_bytes()
        finally:
            device.disconnect()
    else:
        assert _refusal_of_a_capture(testbed, tmp_path) == refusal
        typed = sent.read_bytes()
    assert typed and typed.strip(b"\r") == b""
    if not server:
        assert typed == b"\r"


def test_an_iosxe_console_that_waits_for_a_return_still_connects(tmp_path):
    """What the 2026-12-19 connects most likely were, on a stand-in: `os: iosxe`, which has the most
    guard rows, CML's three lines, and a console that prints its prompt only in answer to a return.
    With the guard's prompts in Unicon's setting the connect still gets that return, and then types
    what the IOS XE plugin types at an enable prompt and nothing else."""
    script = f"printf {shlex.quote(CML_LINES)}; while read line; do printf 'R3#'; done"
    testbed, sent = _console_testbed(tmp_path, "iosxe", script, **BEHIND_A_CONSOLE_SERVER)
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        typed = _typed_lines(sent)
    finally:
        device.disconnect()
    assert typed[0] == ""
    assert [line for line in typed if line] == ["enable", "enable", "show install summary"]


@pytest.mark.parametrize(
    "line",
    [
        "Connected to CML terminalserver.",
        "Press any key to continue.",
        "Press RETURN to get started!",
        "Hit Enter to proceed:",
        "Press Ctrl+x to Exit the session",
    ],
)
def test_unicon_presses_return_at_these_lines_before_the_guard_sees_a_prompt(tmp_path, line):
    """The lines docs/LIVE.md names. Each stands alone here: the prompt comes after the return."""
    script = f"printf '{line}\\n'; while read line; do printf 'rommon 1 > '; done"
    testbed, sent = _console_testbed(tmp_path, "ios", script)
    refusal = _refusal_of_a_capture(testbed, tmp_path)
    assert (sent.read_bytes(), refusal) == (b"\r", ROMMON)


def test_a_console_that_starts_late_gets_no_return_here(tmp_path):
    """The wait `_mock_testbed` gives Unicon for a first output, which keeps a slow mock device from
    looking like a guard that let a return through. Unicon's own wait would be 3 seconds here."""
    script = "sleep 5; printf 'rommon 1 > '; while read line; do printf 'rommon 1 > '; done"
    testbed, sent = _console_testbed(tmp_path, "iosxe", script, connection_timeout=5)
    refusal = _refusal_of_a_capture(testbed, tmp_path)
    assert (sent.read_bytes(), refusal) == (b"", ROMMON)


@pytest.mark.parametrize(
    "os_name, platform",
    [("nxos", "n9k"), ("iosxe", None), ("iosxe", "cat8k"), ("ios", None), ("ios", "iosv")],
)
def test_the_plugins_keep_unicons_own_prompts_and_waits(tmp_path, os_name, platform):
    """ncv writes the generic plugin's value of the setting, with the guard's prompts added, over a
    plugin's own, so a plugin with prompts of its own there would lose them. tests/test_live.py
    uses the same value, and docs/LIVE.md gives these waits."""
    settings = _unicon_connection(tmp_path, os_name, platform).settings
    assert live._unicons_held_return() == UNICONS_HELD_RETURN
    assert getattr(settings, live.HELD_RETURN_SETTING) == UNICONS_HELD_RETURN
    assert settings.TRANSITION_WAIT == 2
    assert settings.ESCAPE_CHAR_CHATTY_TERM_WAIT == 0.5
    assert (settings.ESCAPE_CHAR_PROMPT_WAIT, settings.ESCAPE_CHAR_PROMPT_WAIT_RETRIES) == (1, 7)


# What ncv does about each state of the state machine a capture's connection would use: None
# where the state is left to Unicon, and otherwise the refusal of the guard row that stops a
# capture there.
STATE_REFUSALS = {
    ("nxos", "n9k"): {
        "enable": None,
        "config": CONFIG_MODE,
        "shell": SHELL,
        "guestshell": SHELL,
        "module": LINE_CARD,
        "module_elam": LINE_CARD,
        "module_elam_insel": LINE_CARD,
        "lc_shell": LINE_CARD,
        "debug": DEBUG_PROMPT,
        "sqlite": DEBUG_PROMPT,
        "l2rib_pycl": DEBUG_PROMPT,
        "rommon": LOADER,
        "boot": BOOT_MODE,
        "boot_config": BOOT_MODE,
    },
    ("iosxe", None): {
        "enable": None,
        "disable": None,
        "standby_locked": None,
        "config": CONFIG_MODE,
        "config_pki_hexmode": CONFIG_MODE,
        "maintenance": MAINTENANCE_MODE,
        "shell": SHELL,
        "guestshell": SHELL,
        "tclsh": TCL_SHELL,
        "acm": CONFIGLET_MODE,
        "syntax": CONFIGLET_MODE,
        "rules": CONFIGLET_MODE,
        "macro": MACRO,
        "rommon": ROMMON,
    },
    ("ios", None): {
        "enable": None,
        "disable": None,
        "standby_locked": None,
        "config": CONFIG_MODE,
        "rommon": ROMMON,
    },
}


# Prompts for the one state Unicon's mock data has none for: its `ios` data never shows ROMMON.
PROMPTS_THE_MOCK_DATA_LACKS = {"ios": ["rommon 1 > ", "switch: "]}


def _mock_data_prompts(os_name: str) -> list[str]:
    """Every prompt in the mock data Unicon ships for a plugin, as a device named R3 prints it,
    and the prompts above."""
    import unicon

    mock_data = Path(unicon.__file__).parent / "plugins" / "tests" / "mock_data" / os_name
    prompts = set(PROMPTS_THE_MOCK_DATA_LACKS.get(os_name, []))
    for path in sorted(mock_data.glob("*.yaml")):
        for state in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).values():
            if isinstance(state, dict) and isinstance(state.get("prompt"), str):
                prompts.add(state["prompt"].replace("%N", "R3"))
    return sorted(prompts)


@pytest.fixture(scope="module")
def unicon_matcher():
    """Unicon's own matcher, the one its dialogs and state machine use, on a spawn of `cat` that
    is never written to: a function that says whether Unicon finds a pattern in an output."""
    from unicon.eal.expect import Spawn

    spawn = Spawn("cat")

    def finds(pattern: str, output: str) -> bool:
        spawn.buffer = output
        return spawn.match_buffer([pattern]) is not False

    yield finds
    spawn.close()


def _unicon_connection(tmp_path, os_name, platform):
    """A Unicon connection for a plugin, built and never started: its state machine and its
    connect dialog can be read without a device."""
    from unicon import Connection

    return Connection(
        hostname="R3",
        start=["true"],
        os=os_name,
        platform=platform,
        credentials={"default": {"username": secrets.token_hex(4), "password": secrets.token_hex(8)}},
        log_stdout=False,
        logfile=str(tmp_path / "unicon.log"),
    )


@pytest.mark.parametrize("os_name, platform", list(STATE_REFUSALS))
def test_every_state_unicon_would_leave_has_a_refusal_at_each_of_its_mock_prompts(
    tmp_path, unicon_matcher, os_name, platform
):
    """Unicon's own state machine, read from the plugin a capture would use, and every prompt in
    the mock data Unicon ships for that plugin. A state is left to Unicon only if it is enable,
    is user mode with `enable` as its one way out, or has no way out at all. Every prompt that
    any other state's pattern takes is refused by the guard, with a refusal of one of those
    states, and no guard row touches a prompt that only enable or user mode take. A Unicon
    release that adds a state fails here until the state is classified."""
    machine = _unicon_connection(tmp_path, os_name, platform).state_machine
    refusals = STATE_REFUSALS[(os_name, platform)]
    assert {state.name for state in machine.states} == set(refusals)
    ways_out = {
        name: sorted(
            (path.to_state.name, str(path.command)) for path in machine.paths if path.from_state.name == name
        )
        for name, refusal in refusals.items()
        if refusal is None and name != "enable"
    }
    assert ways_out == {name: [("enable", "enable")] if name == "disable" else [] for name in ways_out}

    guard = live.guarded_prompts(os_name)
    refused_states = set()
    for prompt in _mock_data_prompts(os_name):
        taken_by = {state.name for state in machine.states if unicon_matcher(state.pattern, prompt)}
        wanted = {refusals[name] for name in taken_by} - {None}
        if wanted:
            first = next((refusal for pattern, refusal in guard if unicon_matcher(pattern, prompt)), None)
            assert first in wanted, (prompt, sorted(taken_by))
            refused_states |= {name for name in taken_by if refusals[name] == first}
        elif taken_by:
            assert not any(unicon_matcher(pattern, prompt) for pattern, _ in guard), (
                prompt,
                sorted(taken_by),
            )
    # There was a prompt for every refused state, so none of them was passed over above.
    assert refused_states == {name for name, refusal in refusals.items() if refusal is not None}


@pytest.mark.parametrize("os_name, platform", list(STATE_REFUSALS))
def test_every_keyword_of_unicons_configuration_pattern_is_refused(
    tmp_path, unicon_matcher, os_name, platform
):
    """Unicon's configuration state takes a prompt whose last parentheses hold one of a list of
    keywords, and Unicon sends `end` there. Each keyword in the plugin's own pattern must get the
    configuration refusal, so a keyword a Unicon release adds fails here."""
    machine = _unicon_connection(tmp_path, os_name, platform).state_machine
    config = next(state for state in machine.states if state.name == "config")
    keywords = re.search(r"\((con\|[^()]*)\)", config.pattern).group(1).split("|")
    assert len(keywords) >= 3
    guard = live.guarded_prompts(os_name)
    for keyword in keywords:
        prompt = f"R3({keyword})#"
        assert unicon_matcher(config.pattern, prompt), prompt
        first = next((refusal for pattern, refusal in guard if unicon_matcher(pattern, prompt)), None)
        assert first == CONFIG_MODE, prompt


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
    server and device: only its command, its timeout, and the waits `_mock_testbed` sets are
    replaced, so the credentials, their order and its other settings are the example's own."""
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
def test_the_guard_refuses_every_prompt_unicons_connect_would_answer(
    tmp_path, unicon_matcher, os_name, platform
):
    """Unicon's own connect dialog, read from the plugin a capture would use: each statement in
    it either does something harmless or answers prompts that the guard refuses first. A Unicon
    release that adds an answer fails here until the answer is classified."""
    connection = _unicon_connection(tmp_path, os_name, platform)
    # The provider a connect would build; nothing is started or sent by asking it for its dialog.
    dialog = connection.connection_provider_class(connection).get_connection_dialog()
    guard_patterns = [pattern for pattern, _ in live.GUARDED_PROMPTS]
    answered = [statement for statement in dialog.statements if not _is_harmless(statement)]
    assert len(answered) >= 7  # the generic plugin's own answers, so the walk above found them
    for statement in answered:
        pieces = [piece for piece in ANSWERED_PROMPTS if piece in statement.pattern]
        assert pieces, f"Unicon answers a prompt this test does not know: {statement.pattern!r}"
        for prompt in ANSWERED_PROMPTS[max(pieces, key=len)]:
            assert unicon_matcher(statement.pattern, prompt), (statement.pattern, prompt)
            assert any(unicon_matcher(pattern, prompt) for pattern in guard_patterns), prompt


# Outputs made up from pieces, so that each ROMMON-like ending meets each start and each tail:
# after a login or password prompt, before one, and after lines Unicon's connect passes over.
_STARTS = [
    "",
    "booting...\r\n",
    "\x1b7",
    "\x1b[6n",
    "\x00",
    "lab-",
    "User Access Verification\r\n\r\n",
    "Password for ",
    "Username for ",
    "Last login: ",
    "%LINK-3-UPDOWN: x\r\n",
    "Password: ",
    "Escape character is '^]'.\r\n",
    "Connected.\r\n",
    "R1>",
]
_ENDINGS = [
    "switch:",
    "switch: ",
    "rommon 1 > ",
    "grub>",
    "lab-rommon>",
    "Password:",
    "Password for switch:",
    "Username:",
    "login: ",
    "R1#",
    "switch:\x1b[0mUsername:",
    "switch:\x1b[0musername:",
    "switch:\x1b[0mPassword:",
]
_TAILS = ["", " ", "\r\n", "\r\n\r\n", "\x1b[?25h", " \x1b7"]
MADE_UP_OUTPUTS = [start + ending + tail for start in _STARTS for ending in _ENDINGS for tail in _TAILS]


# Every output tests/test_live.py reads the guard at, and the outputs made up above.
EVERY_EXAMPLE_OUTPUT = [
    *(prompt for prompt, _ in GUARDED_PROMPT_EXAMPLES),
    *(prompt for _, prompt, _ in MODE_PROMPT_EXAMPLES),
    *(prompt for _, prompt in PLATFORM_PROMPTS_LEFT_ALONE),
    *PROMPTS_LEFT_ALONE,
    *MADE_UP_OUTPUTS,
]


def test_the_matching_rules_test_live_reads_the_guard_by_are_unicons(unicon_matcher):
    """tests/test_live.py reads the guard with `unicon_finds`, a copy of how Unicon's matcher
    works, from its docstring and from probes of it. The copy and Unicon's own matcher must agree
    on each example of those rules, and on every guard row of every platform at every output
    there and every output made up above."""
    assert [(p, o, unicon_matcher(p, o)) for p, o, _ in UNICON_MATCHING_EXAMPLES] == UNICON_MATCHING_EXAMPLES
    patterns = sorted(
        {pattern for os_name in (None, *live.GUARDED_MODES) for pattern, _ in live.guarded_prompts(os_name)}
    )
    outputs = EVERY_EXAMPLE_OUTPUT
    assert len(patterns) >= 15 and len(outputs) >= 1000
    disagreements = [
        (pattern, output)
        for pattern in patterns
        for output in outputs
        if unicon_finds(pattern, output) != unicon_matcher(pattern, output)
    ]
    assert disagreements == []


@pytest.mark.parametrize("os_name", ["iosxe", "ios", "generic"])
def test_the_rommon_row_follows_unicons_own_precedence(tmp_path, unicon_matcher, os_name):
    """The ROMMON row is Unicon's ROMMON state pattern less what its login and password statements
    take first. Over every example output and made-up output, read with Unicon's matcher in the
    order its connect dialog lists its statements and then its states, the row refuses every output
    whose first match is the ROMMON state, where Unicon would send `boot`, and none whose first
    match is the login or password statement, where Unicon logs in."""
    connection = _unicon_connection(tmp_path, os_name, None)
    statements = connection.connection_provider_class(connection).get_connection_dialog().statements
    states = connection.state_machine.states
    row = next(pattern for pattern, refusal in live.GUARDED_PROMPTS if refusal == ROMMON)
    first_matches = set()
    for output in EVERY_EXAMPLE_OUTPUT:
        first = next(
            (
                getattr(s.action, "__name__", str(s.action))
                for s in statements
                if unicon_matcher(s.pattern, output)
            ),
            None,
        ) or next((f"state {s.name}" for s in states if unicon_matcher(s.pattern, output)), None)
        if first == "state rommon":
            assert unicon_matcher(row, output), output
        elif first in ("login_handler", "password_handler"):
            assert not unicon_matcher(row, output), output
        first_matches.add(first)
    # The outputs reach all three, so neither check above passed for want of a case.
    assert {"state rommon", "login_handler", "password_handler"} <= first_matches


IOS_CONSOLE = Path(__file__).with_name("ios_console.py")


@pytest.mark.parametrize(
    ("name", "asked"),
    [
        ("r3-console.yaml", ["-tt", "made-up-user@192.0.2.161", "open /default-lab/R3/0"]),
        ("r3-ssh.yaml", ["-l", "admin", "192.0.2.190", "-p", "22"]),
    ],
)
def test_each_committed_r3_testbed_connects_a_capture_through_a_made_up_ssh(
    root, monkeypatch, tmp_path, name, asked
):
    """The two testbeds run-r3-ssh.sh uses, loaded as a capture loads them. A made-up `ssh` first on
    PATH writes down its arguments, asks for a password, and then acts as an IOS console already in
    enable mode, as a user with privilege 15 should find R3. No R3 has been reached over SSH. The
    addresses are changed to ones for documentation, so that a session that runs now cannot take the
    transcript Unicon writes to /tmp for one of its own."""
    logins = {"NCV_CML_USER": "made-up-user"}
    logins |= {login: secrets.token_hex(8) for login in ("NCV_CML_PASS", "NCV_LAB_PASS")}
    for variable, value in logins.items():
        monkeypatch.setenv(variable, value)
    password = logins["NCV_LAB_PASS" if name == "r3-ssh.yaml" else "NCV_CML_PASS"]
    text = (root / "testbeds" / name).read_text(encoding="utf-8")
    testbed = tmp_path / name
    testbed.write_text(text.replace("10.10.20.", "192.0.2."), encoding="utf-8")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"mode": "enable", "tries": 0, "since": 0.0}), encoding="utf-8")
    console = shlex.join([sys.executable, str(IOS_CONSOLE), str(state), "R3", "unused", "30"])
    ssh = tmp_path / "bin" / "ssh"
    ssh.parent.mkdir()
    ssh.write_text(
        "#!/usr/bin/env bash\n"
        f"printf '%s\\n' \"$@\" > {shlex.quote(str(tmp_path / 'arguments'))}\n"
        'printf "R3\'s password: "; IFS= read -rs typed; echo\n'
        f'[ "$typed" = {password} ] || {{ echo "Permission denied"; exit 1; }}\n'
        f"exec {console}\n",
        encoding="utf-8",
    )
    ssh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{ssh.parent}:{os.environ['PATH']}")
    device = _connected(testbed)
    try:
        assert device.state_machine.current_state == "enable"
        device.execute("show clock")
    finally:
        device.settings.POST_DISCONNECT_WAIT_SEC = 0
        device.disconnect()
    arguments = (tmp_path / "arguments").read_text(encoding="utf-8").splitlines()
    assert [argument for argument in arguments if argument in asked] == asked
    assert "StrictHostKeyChecking=accept-new" in arguments
    keys = "UserKnownHostsFile=output/lab/known_hosts"
    assert (keys in arguments) is (name == "r3-ssh.yaml")
