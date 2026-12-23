"""Live capture paths exercised with fake connections; no live lab required."""

from __future__ import annotations

import builtins
import inspect
import json
import re
import sys
import threading
from datetime import datetime, timedelta, timezone
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from ncv.cli import main
from ncv.live import (
    ADMIN_VDC_REFUSAL,
    BOOT_MODE_REFUSAL,
    CONFIG_MODE_REFUSAL,
    CONFIGLET_MODE_REFUSAL,
    DEBUG_PROMPT_REFUSAL,
    DEFAULT_VDC_REFUSAL,
    FIRST_BOOT_REFUSAL,
    GUARDED_MODES,
    GUARDED_PROMPTS,
    HELD_RETURN_SETTING,
    LINE_CARD_REFUSAL,
    LOADER_REFUSAL,
    MACRO_REFUSAL,
    MAINTENANCE_MODE_REFUSAL,
    NEW_PASSWORD_REFUSAL,
    ROMMON_REFUSAL,
    SHELL_REFUSAL,
    SNMP_PORT_REFUSAL,
    TCL_CONTINUATION_REFUSAL,
    TCL_SHELL_REFUSAL,
    ConnectGuardError,
    cause_of,
    connect_arguments,
    connect_for_capture,
    connect_guard,
    guarded_prompts,
    held_return_pattern,
    snapshot_live,
)
from ncv.snapshot import load_snapshot

# Every `os` the guard has mode rows for, and None for a device of any other `os`.
GUARDED_OSES = (None, *GUARDED_MODES)
# Each refusal once, the prompts' first: one mode's refusal can stand in several platforms' rows.
ALL_REFUSALS = list(
    dict.fromkeys(refusal for os_name in GUARDED_OSES for _, refusal in guarded_prompts(os_name))
)
# Each row of the guard once: the prompts' rows, then each platform's own mode rows.
GUARD_ROWS = [(None, row) for row in range(len(GUARDED_PROMPTS))] + [
    (os_name, len(GUARDED_PROMPTS) + row)
    for os_name, modes in GUARDED_MODES.items()
    for row in range(len(modes))
]


def test_live_refuses_without_lab_flag(tmp_path):
    with pytest.raises(PermissionError):
        snapshot_live("testbeds/lab.yaml", str(tmp_path / "out"), i_am_in_a_lab=False)
    assert not (tmp_path / "out").exists()


def test_guard_precedes_import_and_output(tmp_path, monkeypatch, capsys):
    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        assert not name.startswith(("genie", "pyats"))
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    out = tmp_path / "out"
    assert main(["snapshot", "--testbed", "lab.yaml", "--output", str(out)]) == 2
    assert "--i-am-in-a-lab" in capsys.readouterr().err
    assert not out.exists()


def test_optional_dependency_error(tmp_path, monkeypatch):
    original = builtins.__import__

    def missing(name, *args, **kwargs):
        if name.startswith("genie"):
            raise ImportError("mock missing dependency")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    with pytest.raises(RuntimeError, match="optional lab extra"):
        snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    assert not (tmp_path / "out").exists()


def test_mock_capture_is_complete_and_disables_initialization(tmp_path, fake_lab):
    device, _ = fake_lab
    out = snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    device.connect.assert_called_once_with(log_stdout=False, init_exec_commands=[], init_config_commands=[])
    assert device.connections["cli"]["arguments"]["init_config_commands"] == []
    device.execute.assert_called_once_with("show running-config")
    device.configure.assert_not_called()
    device.disconnect.assert_called_once()
    snapshot = load_snapshot(out)
    assert snapshot["interface"]["r1"]["interfaces"]["Gi1"]["crc"] == 0
    assert snapshot["bgp"]["r1"]["vrfs"]["default"]["neighbors"]["203.0.113.1"]["state"] == "established"
    assert snapshot["ospf"]["r1"] == {"interfaces": {"Gi1": {"neighbors": {"10.0.0.2": {"state": "full"}}}}}
    assert json.loads((out / "SOURCE.json").read_text())["devices"] == ["r1"]
    assert len(list((out / "raw").iterdir())) == 5


def _recording_device(name, events):
    """A fake device that puts each call ncv makes to it into `events`."""
    learned = SimpleNamespace(info={"Gi1": {"oper_status": "down", "enabled": False}})
    device = Mock(os="iosxe", connections={"cli": {}})
    device.connect.side_effect = lambda **_: events.append(f"connect {name}")
    device.learn.side_effect = lambda feature: events.append(f"learn {feature} {name}") or learned
    device.execute.side_effect = lambda _: events.append(f"config {name}") or f"hostname {name}\n"
    device.disconnect.side_effect = lambda: events.append(f"disconnect {name}")
    return device


def test_source_json_holds_each_devices_capture_start_and_end_in_utc(tmp_path, fake_lab):
    """The clock is read just before a device's connect and just after its running config, so what
    ncv stored for it was read between the two. This clock is eight hours behind UTC, steps 30 s at
    each reading, and stands at the end of a second: the fraction is cut off, not rounded."""
    _, load = fake_lab
    events = []
    load.return_value.devices = {name: _recording_device(name, events) for name in ("R2", "R1")}
    first = datetime(2026, 12, 23, 20, 5, 42, 999999, tzinfo=timezone(timedelta(hours=-8)))
    readings = (first + timedelta(seconds=30 * step) for step in range(9))

    def clock():
        events.append("clock")
        return next(readings)

    out = snapshot_live("lab.yaml", str(tmp_path / "out"), True, ("interface",), clock=clock)
    assert events == [
        event
        for name in ("R2", "R1")
        for event in (
            "clock",
            f"connect {name}",
            f"learn interface {name}",
            f"config {name}",
            "clock",
            f"disconnect {name}",
        )
    ]
    source = {
        "source": "live-pyats",
        "testbed": "lab.yaml",
        "devices": ["R2", "R1"],
        "features": ["interface", "config"],
        "captured": {
            "R2": {"start": "2026-12-24T04:05:42+00:00", "end": "2026-12-24T04:06:12+00:00"},
            "R1": {"start": "2026-12-24T04:06:42+00:00", "end": "2026-12-24T04:07:12+00:00"},
        },
    }
    # Compared as text, so that the order of the keys counts.
    assert (out / "SOURCE.json").read_text(encoding="utf-8") == json.dumps(source, indent=2) + "\n"
    ports = {name: load_snapshot(out)["interface"][name]["interfaces"]["Gi1"] for name in ("R1", "R2")}
    down = {"oper_status": "down", "enabled": False, "in_errors": None, "crc": None}
    assert ports == {"R1": down, "R2": down}


def test_the_capture_times_in_docs_live_md_read_as_a_capture_writes_them(root, tmp_path, fake_lab):
    """docs/LIVE.md shows `captured` with made-up times. A clock that gives those moments makes a
    capture write the same object, so the example keeps the keys and the time format of the code."""
    text = (root / "docs" / "LIVE.md").read_text(encoding="utf-8")
    (example,) = re.findall(r'```json\n("captured": \{.*?\})\n```', text, re.DOTALL)
    documented = json.loads("{" + example + "}")["captured"]
    assert len(documented) == 2
    _, load = fake_lab
    load.return_value.devices = {name: _recording_device(name, []) for name in documented}
    readings = (datetime.fromisoformat(moment) for times in documented.values() for moment in times.values())
    out = snapshot_live("lab.yaml", str(tmp_path / "out"), True, ("interface",), clock=lambda: next(readings))
    written = json.loads((out / "SOURCE.json").read_text(encoding="utf-8"))["captured"]
    assert json.dumps(written) == json.dumps(documented)


def test_the_capture_times_come_from_the_collectors_own_clock_by_default(tmp_path, fake_lab):
    out = snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    captured = json.loads((out / "SOURCE.json").read_text(encoding="utf-8"))["captured"]
    assert list(captured) == ["r1"] and list(captured["r1"]) == ["start", "end"]
    for moment in captured["r1"].values():
        assert datetime.fromisoformat(moment).utcoffset() == timedelta(0), moment


@pytest.mark.parametrize("operation", ["connect", "learn", "execute"])
def test_failed_capture_disconnects_and_never_publishes(tmp_path, fake_lab, operation):
    device, _ = fake_lab
    getattr(device, operation).side_effect = RuntimeError("synthetic failure")
    out = tmp_path / "out"
    with pytest.raises(RuntimeError, match="lab capture failed for r1"):
        snapshot_live("lab.yaml", str(out), True)
    device.disconnect.assert_called_once()
    assert not out.exists()
    assert list(tmp_path.iterdir()) == []


def test_nonempty_output_refused_before_testbed_load(tmp_path, fake_lab):
    device, load = fake_lab
    (tmp_path / "keep").write_text("evidence")
    with pytest.raises(ValueError, match="new or empty"):
        snapshot_live("lab.yaml", str(tmp_path), True)
    load.assert_not_called()
    device.connect.assert_not_called()
    assert (tmp_path / "keep").read_text() == "evidence"


@pytest.mark.parametrize("devices", [{}, {"../escape": Mock()}])
def test_invalid_testbed_does_not_connect(tmp_path, fake_lab, devices):
    device, load = fake_lab
    load.return_value.devices = devices
    with pytest.raises(ValueError):
        snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    device.connect.assert_not_called()
    assert not (tmp_path / "out").exists()


def test_features_can_be_narrowed_to_what_the_lab_runs(tmp_path, fake_lab):
    device, _ = fake_lab
    out = snapshot_live("lab.yaml", str(tmp_path / "out"), True, features=("interface",))
    assert [call.args[0] for call in device.learn.call_args_list] == ["interface"]
    snapshot = load_snapshot(out)
    assert snapshot["bgp"] == {} and snapshot["ospf"] == {}
    assert json.loads((out / "SOURCE.json").read_text())["features"] == ["interface", "config"]


@pytest.mark.parametrize("features", [(), ("ospf", "arp")])
def test_unknown_features_are_refused_before_connecting(tmp_path, fake_lab, features):
    device, load = fake_lab
    with pytest.raises(ValueError, match="subset"):
        snapshot_live("lab.yaml", str(tmp_path / "out"), True, features=features)
    load.assert_not_called()
    device.connect.assert_not_called()
    assert not (tmp_path / "out").exists()


def test_a_feature_the_device_does_not_run_fails_the_capture_by_name(tmp_path, fake_lab):
    device, _ = fake_lab
    device.learn.side_effect = lambda feature: SimpleNamespace()  # Genie learned nothing: no `info`
    out = tmp_path / "out"
    with pytest.raises(RuntimeError, match="during learn ospf: learn returned no info.*--features"):
        snapshot_live("lab.yaml", str(out), True)
    device.disconnect.assert_called_once()
    assert not out.exists()


@pytest.mark.parametrize("response", ["", None, "% Invalid input detected at '^' marker."])
def test_invalid_config_response_aborts_capture(tmp_path, fake_lab, response):
    device, _ = fake_lab
    device.execute.return_value = response
    with pytest.raises(RuntimeError, match="running-config response"):
        snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    device.disconnect.assert_called_once()
    assert not (tmp_path / "out").exists()


class SubCommandFailure(Exception):
    """Named like Unicon's, whose text quotes everything the device printed before it failed."""


def test_a_failed_running_config_read_names_only_the_exception_type(tmp_path, fake_lab, capsys):
    device, _ = fake_lab
    device.execute.side_effect = SubCommandFailure(
        "Command 'show running-config' failed, buffer: 'enable password 0 MARKER-PASSWORD'"
    )
    out = tmp_path / "out"
    with pytest.raises(RuntimeError) as raised:
        snapshot_live("lab.yaml", str(out), True)
    assert str(raised.value) == (
        "lab capture failed for r1 during show running-config: SubCommandFailure "
        "(details withheld: the device's output can hold passwords)"
    )
    assert raised.value.__cause__ is device.execute.side_effect
    device.disconnect.assert_called_once()
    assert not out.exists()
    # The CLI prints the message alone, so the device's output reaches no terminal or log.
    assert main(["snapshot", "--testbed", "lab.yaml", "--output", str(out), "--i-am-in-a-lab"]) == 2
    captured = capsys.readouterr()
    assert "SubCommandFailure (details withheld" in captured.err
    assert "MARKER-PASSWORD" not in captured.err + captured.out


@pytest.mark.parametrize(
    "operation, failure, message",
    [
        ("learn", RuntimeError("synthetic learn failure"), "during learn ospf: synthetic learn failure"),
        ("connect", ConnectionError("no answer on port 23"), "during connect: no answer on port 23"),
        (
            "execute",
            None,
            "during show running-config: empty, non-text, or CLI error running-config response",
        ),
    ],
)
def test_every_other_failed_step_keeps_the_exception_text(tmp_path, fake_lab, operation, failure, message):
    device, _ = fake_lab
    if failure is None:
        device.execute.return_value = ""  # ncv's own refusal of the response
    else:
        getattr(device, operation).side_effect = failure
    with pytest.raises(RuntimeError) as raised:
        snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    assert str(raised.value) == f"lab capture failed for r1 {message}"


class _Statement:
    def __init__(self, pattern, action, loop_continue):
        self.pattern, self.action, self.loop_continue = pattern, action, loop_continue


class _Dialog:
    def __init__(self, statements):
        self.statements = statements


# Unicon 26.8's own value of the setting a capture adds the guard's prompts to: the prompts at
# which it presses no return after a console server's escape line. tests/test_live_unicon.py
# checks this copy against Unicon.
UNICONS_HELD_RETURN = (
    r".*(User Access Verification|sername:\s*$|assword:\s*$|login:\s*$|The highlighted entry will)"
)


@pytest.fixture
def fake_unicon(monkeypatch):
    """unicon.eal.dialogs with the two classes the guard builds, recording what it was given, and
    unicon.plugins.generic.settings with the one setting a capture reads."""
    dialogs = ModuleType("unicon.eal.dialogs")
    dialogs.Dialog, dialogs.Statement = _Dialog, _Statement
    settings = ModuleType("unicon.plugins.generic.settings")
    settings.GenericSettings = lambda: SimpleNamespace(**{HELD_RETURN_SETTING: UNICONS_HELD_RETURN})
    for name in ("unicon", "unicon.eal", "unicon.plugins", "unicon.plugins.generic"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "unicon.eal.dialogs", dialogs)
    monkeypatch.setitem(sys.modules, "unicon.plugins.generic.settings", settings)
    return dialogs


def test_the_capture_connects_with_a_guard_ahead_of_unicons_own_answers(tmp_path, fake_lab, fake_unicon):
    device, _ = fake_lab
    snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    device.connect.assert_called_once()
    kwargs = device.connect.call_args.kwargs
    assert kwargs.pop("connect_reply").__class__ is _Dialog
    assert kwargs == {"log_stdout": False, "init_exec_commands": [], "init_config_commands": []}


def unicon_finds(pattern: str, output: str) -> bool:
    """Whether Unicon 26.8 finds a dialog's or a state's pattern in the device's output. Its
    matcher's docstring gives most of these rules and probes of the matcher gave the rest;
    tests/test_live_unicon.py holds this copy to that matcher. Only the last 8192 characters
    count. A pattern that ends in `$` (not `\\$`), holds no `\\r` or `\\n`, and is not a bare
    catch-all such as `.*` is matched against the last line of those only, with its line end;
    for one ending in `\\s*$` the trailing whitespace is stripped first, and an empty line matches
    nothing. Any other pattern is found anywhere in them. re.DOTALL applies either way."""
    output = output[-8192:]
    whole = (
        "\\r" in pattern
        or "\\n" in pattern
        or pattern in (".*", "^.*$", ".*$", "^.*", ".+", "^.+$", ".+$", "^.+")
    )
    if not whole and pattern.endswith("$") and not pattern.endswith("\\$"):
        if pattern.endswith("\\s*$"):
            output = output.rstrip()
        lines = output.splitlines(keepends=True)
        if not lines:
            return False
        output = lines[-1]
    return re.search(pattern, output, re.DOTALL) is not None


def _refusals_at(prompt: str, os_name: str | None = None) -> list[tuple[str, bool]]:
    """What the guard for a device of the given `os` does at a prompt: for every statement whose
    pattern Unicon finds in the prompt, the refusal its action raises and whether the dialog
    would go on after it."""
    found = []
    for statement in connect_guard(os_name).statements:
        if unicon_finds(statement.pattern, prompt):
            with pytest.raises(ConnectGuardError) as raised:
                statement.action(object())
            found.append((str(raised.value), statement.loop_continue))
    return found


# The rules of `unicon_finds` that the guard's rows rely on, by example; tests/test_live_unicon.py
# checks these against Unicon.
UNICON_MATCHING_EXAMPLES = [
    (r"first.*second", "first\r\nsecond", True),  # anywhere, and `.` crosses a line end
    (r"first.*second$", "first\r\nsecond", False),  # an end-anchored pattern sees the last line
    (r"\Asecond$", "first\r\nsecond", True),
    (r"\Asecond$", "first\rsecond", True),  # a line ends where str.splitlines says
    (r"\Asecond$", "first\x1csecond", True),
    (r"second$", "first\r\nsecond\r\n", False),  # the last line keeps its line end
    (r"second\s+$", "first\r\nsecond\r\n\r\n", False),
    (r"second\s*(x)?$", "first\r\nsecond\r\n\r\n", False),
    (r"second[\s\x07]*$", "first\r\nsecond\r\n\r\n", False),
    (r"second\s*$", "first\r\nsecond\r\n\r\n", True),  # trailing whitespace stripped for \s*$ alone
    (r"\Asecond\s*$", "first\r\nsecond \r\n \r\n", True),
    (r"\s*$", " \r\n", False),  # an empty last line matches nothing
    (r"[\r\n]second$", "first\r\nsecond", True),  # a pattern that holds \r or \n sees it all
    (r"first", "x" * 8187 + "first", True),  # only the last 8192 characters
    (r"first", "first" + "x" * 8188, False),
]


@pytest.mark.parametrize("pattern, output, found", UNICON_MATCHING_EXAMPLES)
def test_unicons_matching_rules(pattern, output, found):
    assert unicon_finds(pattern, output) is found


def test_the_guard_is_matched_here_by_unicons_rules(fake_unicon, monkeypatch):
    monkeypatch.setattr(
        "ncv.live.GUARDED_PROMPTS", ((r"first.*second", "anywhere"), (r"first.*second$", "last"))
    )
    assert _refusals_at("first\r\nsecond") == [("anywhere", False)]


@pytest.mark.parametrize(
    "os_name", ["nxos", "iosxe", "ios", "iosxr"]
)  # iosxr stands for any `os` with no row of its own
def test_the_capture_connects_with_the_guard_and_the_arguments_of_the_devices_os(
    tmp_path, fake_lab, fake_unicon, os_name
):
    device, _ = fake_lab
    device.os = os_name
    snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    device.connect.assert_called_once()
    kwargs = device.connect.call_args.kwargs
    guard = kwargs.pop("connect_reply")
    assert [statement.pattern for statement in guard.statements] == [
        pattern for pattern, _ in guarded_prompts(os_name)
    ]
    assert kwargs == {"log_stdout": False, **connect_arguments(os_name)}
    # The testbed's own arguments, which Unicon reads ahead of the keyword arguments, get the same.
    assert device.connections["cli"]["arguments"] == connect_arguments(os_name)


def test_a_device_with_no_os_connects_with_the_prompts_rows_alone(fake_unicon):
    device = SimpleNamespace(connections={}, connect=Mock())
    connect_for_capture(device)
    kwargs = device.connect.call_args.kwargs
    assert len(kwargs.pop("connect_reply").statements) == len(GUARDED_PROMPTS)
    assert kwargs == {"log_stdout": False, "init_exec_commands": [], "init_config_commands": []}


def test_only_an_iosxe_connect_is_told_its_operating_mode_is_known():
    """Which keeps Unicon's IOS XE plugin from asking for it and, on a device in controller
    mode, from sending `pnpa service discovery stop`."""
    plain = {"init_exec_commands": [], "init_config_commands": []}
    assert connect_arguments("iosxe") == {**plain, "operating_mode": True}
    assert [connect_arguments(os_name) for os_name in (None, "nxos", "ios", "iosxr")] == [plain] * 4


def test_each_connect_gets_its_own_empty_command_lists():
    first, second = connect_arguments("iosxe"), connect_arguments("iosxe")
    assert first == second
    assert first["init_exec_commands"] is not second["init_exec_commands"]
    assert first["init_config_commands"] is not second["init_config_commands"]


def test_a_devices_guard_is_the_prompts_and_then_the_modes_of_its_os():
    assert sorted(GUARDED_MODES) == ["ios", "iosxe", "nxos"]
    assert guarded_prompts() == GUARDED_PROMPTS
    assert guarded_prompts("iosxr") == GUARDED_PROMPTS
    for os_name, modes in GUARDED_MODES.items():
        assert guarded_prompts(os_name) == GUARDED_PROMPTS + modes


GUARDED_PROMPT_EXAMPLES = [
    (
        "Abort Power On Auto Provisioning [yes - continue with normal setup, skip - bypass password "
        "and basic configuration, no - continue with Power On Auto Provisioning] (yes/skip/no)[no]:",
        FIRST_BOOT_REFUSAL,
    ),
    ("Do you want to enforce secure password standard (yes/no) [y]:", FIRST_BOOT_REFUSAL),
    ('Enter the password for "admin":', FIRST_BOOT_REFUSAL),
    ('Confirm the password for "admin":', FIRST_BOOT_REFUSAL),
    ("Would you like to enter the initial configuration dialog? [yes/no]:", FIRST_BOOT_REFUSAL),
    ("Would you like to enter the basic configuration dialog (yes/no):", FIRST_BOOT_REFUSAL),
    ("Would you like to enter basic management setup? [yes/no]: ", FIRST_BOOT_REFUSAL),
    # Forms Unicon's own statements miss, which its prompt recovery or password handler would
    # still answer: the rows are wider than Unicon's patterns on purpose.
    ("Would you like to enter the initial configuration dialog? (yes/no) [no]:", FIRST_BOOT_REFUSAL),
    ("Confirm password for admin:", NEW_PASSWORD_REFUSAL),
    ("Do you want to enable admin vdc (yes/no) [y]:", ADMIN_VDC_REFUSAL),
    ("Enable the SNMP port? (yes/no) [n]:", SNMP_PORT_REFUSAL),
    ("Boot up system with default vdc (yes/no) [n]:", DEFAULT_VDC_REFUSAL),
    ("Enter enable secret:", FIRST_BOOT_REFUSAL),
    ("  Confirm enable secret: ", FIRST_BOOT_REFUSAL),
    ("Enter your selection [2]: ", FIRST_BOOT_REFUSAL),
    ("Enter your encryption selection [2]: ", FIRST_BOOT_REFUSAL),
    # A syslog line after a question. The question rows find their words anywhere: with a row
    # anchored at the end, Unicon pressed return twice below the SNMP question, and its own setup
    # statement typed `no` below the setup dialog's.
    (
        "Enable the SNMP port? (yes/no) [y]:\r\n%ETHPORT-5-IF_UP: Interface mgmt0 is up\r\n",
        SNMP_PORT_REFUSAL,
    ),
    (
        "Would you like to enter the initial configuration dialog? [yes/no]: \r\n"
        "%LINK-3-UPDOWN: Interface GigabitEthernet0/0, changed state to up\r\n",
        FIRST_BOOT_REFUSAL,
    ),
    (
        "Do you want to enable admin vdc (yes/no) [n]:\r\n%VDC_MGR-2-VDC_ONLINE: vdc 1 has come online\r\n",
        ADMIN_VDC_REFUSAL,
    ),
    (
        "Boot up system with default vdc (yes/no) [y]:\r\n%VDC_MGR-2-VDC_ONLINE: vdc 1 has come online\r\n",
        DEFAULT_VDC_REFUSAL,
    ),
    ("Confirm password:\r\n%SYS-5-CONFIG_I: Configured from console\r\n", NEW_PASSWORD_REFUSAL),
    ("Enter new password:\r\n%SYS-5-CONFIG_I: Configured from console\r\n", NEW_PASSWORD_REFUSAL),
    (
        "Would you like to enter basic management setup? [yes/no]: \r\n%LINK-3-UPDOWN: x\r\n",
        FIRST_BOOT_REFUSAL,
    ),
    (
        "Abort Auto Provisioning and continue with normal setup ?(yes/no)[n]:\r\n"
        "%POAP-2-POAP_INFO: Waiting for DHCP\r\n",
        FIRST_BOOT_REFUSAL,
    ),
    ("rommon 1 > ", ROMMON_REFUSAL),
    ("rommon1>", ROMMON_REFUSAL),
    ("grub>", ROMMON_REFUSAL),
    ("switch: ", ROMMON_REFUSAL),
    ("\x1b[?25hswitch: ", ROMMON_REFUSAL),  # after a private-mode escape sequence
    ("booting...\r\nrommon 2 > ", ROMMON_REFUSAL),
    ("booting...\r\nswitch: ", ROMMON_REFUSAL),
    ("grub> \x1b[?25h", ROMMON_REFUSAL),  # an escape sequence after it, as Unicon's pattern allows
    ("switch: \x1b[?25h", ROMMON_REFUSAL),
    ("grub> \x1b[0m\x1b[?25h", ROMMON_REFUSAL),
    ("switch: \x1b8", ROMMON_REFUSAL),  # an escape sequence that is not a CSI one
    ("switch: \x1b[?25h\n", ROMMON_REFUSAL),
    ("rommon 1 > \r\n", ROMMON_REFUSAL),
    ("rommon  1 >", ROMMON_REFUSAL),
    # A healthy router whose user prompt ends like a ROMMON prompt. Unicon takes it for ROMMON
    # and sends `boot`, so the guard refuses it as well.
    ("lab-rommon>", ROMMON_REFUSAL),
    ("lab-rommon1>", ROMMON_REFUSAL),
    ("lab-grub>", ROMMON_REFUSAL),
    ("\x1b[H\x1b[Jgrub> ", ROMMON_REFUSAL),  # after the escape sequences of a GRUB screen
    ("\x1b[?25hrommon 1 > ", ROMMON_REFUSAL),  # after a private-mode escape sequence
    # A `switch:` after other text on its line, which Unicon's ROMMON pattern also takes: on the
    # mock devices it typed `dir bootflash:` and `boot` after a save-cursor escape sequence.
    ("\x1b7switch: ", ROMMON_REFUSAL),
    ("\x00switch: ", ROMMON_REFUSAL),
    ("lab-switch: ", ROMMON_REFUSAL),
    # `switch:` endings near a login word that Unicon's login and password statements do not take,
    # so its ROMMON state does: the guard copies those statements exactly.
    ("Username for switch:", ROMMON_REFUSAL),
    ("Password for switch:\r\n", ROMMON_REFUSAL),
    ("Password for switch:  ", ROMMON_REFUSAL),
    ("Password  for switch:", ROMMON_REFUSAL),
    ("PASSWORD for switch:", ROMMON_REFUSAL),
    ("Password for\r\nswitch:", ROMMON_REFUSAL),
    ("Password: \r\n\r\nswitch: ", ROMMON_REFUSAL),
    ("The password-recovery mechanism is enabled.\r\n\r\nswitch: ", ROMMON_REFUSAL),
    ("\x1b[6n+>", TCL_CONTINUATION_REFUSAL),
    ("\x1b[?25h+> ", TCL_CONTINUATION_REFUSAL),  # after a private-mode escape sequence
    ("\x1b[1;1H+>", TCL_CONTINUATION_REFUSAL),
    ("puts {\r\n+>", TCL_CONTINUATION_REFUSAL),  # below another line
    ("puts {\r+>", TCL_CONTINUATION_REFUSAL),
    ("puts {\n  +> ", TCL_CONTINUATION_REFUSAL),
    ("Do you want to enable admin vdc (yes/no) [n]:", ADMIN_VDC_REFUSAL),
    ("Enable the SNMP port? (yes/no) [y]:", SNMP_PORT_REFUSAL),
    ("Boot up system with default vdc (yes/no) [y]:", DEFAULT_VDC_REFUSAL),
    ("Enter new password:", NEW_PASSWORD_REFUSAL),
    ("Confirm password:", NEW_PASSWORD_REFUSAL),
    ("+>", TCL_CONTINUATION_REFUSAL),
    ("+> ", TCL_CONTINUATION_REFUSAL),
]


@pytest.mark.parametrize("prompt, refusal", GUARDED_PROMPT_EXAMPLES)
def test_the_guard_stops_at_each_guarded_prompt_with_that_prompts_refusal(fake_unicon, prompt, refusal):
    assert _refusals_at(prompt) == [(refusal, False)]


@pytest.mark.parametrize("os_name", sorted(GUARDED_MODES))
def test_a_platforms_modes_add_no_second_refusal_at_a_guarded_prompt(fake_unicon, os_name):
    """A platform's mode rows never add a second refusal where a prompt row already refuses."""
    for prompt, refusal in GUARDED_PROMPT_EXAMPLES:
        assert _refusals_at(prompt, os_name) == [(refusal, False)], prompt


# Each platform's mode prompts, with the refusal of the mode row that stops a capture there.
MODE_PROMPT_EXAMPLES = [
    # NX-OS. Unicon alone sends `load-nxos` from boot mode, after `end` from its configuration
    # mode; `end` from configuration mode, and `no` when the device then asks about
    # uncommitted changes; from the others `exit`, twice or more from a nested one.
    ("nxos", "loader > ", LOADER_REFUSAL),
    ("nxos", "booting...\r\nLoader>", LOADER_REFUSAL),
    ("nxos", "\x1b[6nloader > ", LOADER_REFUSAL),  # as Unicon's mock device prints it
    ("nxos", "core-uploader>", LOADER_REFUSAL),  # text that ends like the loader prompt
    ("nxos", "loader  >", LOADER_REFUSAL),
    # The loader row has no end anchor, as Unicon's loader pattern has none: text after the
    # prompt, and a boot log with more lines after it.
    ("nxos", "loader > \x1b[?25h", LOADER_REFUSAL),
    ("nxos", "loader> boot nxos.bin\r\nBooting nxos.bin...\r\n", LOADER_REFUSAL),
    ("nxos", "switch(boot)# ", BOOT_MODE_REFUSAL),
    ("nxos", "R3(boot)#", BOOT_MODE_REFUSAL),
    ("nxos", "switch(boot)(config)# ", BOOT_MODE_REFUSAL),
    ("nxos", "\x1b[6nswitch(boot)#", BOOT_MODE_REFUSAL),  # as Unicon's mock device prints it
    ("nxos", "switch(config)# ", CONFIG_MODE_REFUSAL),
    ("nxos", "switch(config-if)# ", CONFIG_MODE_REFUSAL),
    ("nxos", "switch(config-dual-stage)# ", CONFIG_MODE_REFUSAL),
    ("nxos", "switch(config-s)# ", CONFIG_MODE_REFUSAL),
    ("nxos", "switch(maint-mode)(config)# ", CONFIG_MODE_REFUSAL),
    ("nxos", "\x1b[6nswitch(config)#", CONFIG_MODE_REFUSAL),  # as Unicon's mock device prints it
    ("nxos", "bash-4.2$ ", SHELL_REFUSAL),
    ("nxos", "bash-4.3# ", SHELL_REFUSAL),
    ("nxos", "Linux$ ", SHELL_REFUSAL),
    ("nxos", "[admin@guestshell ~]$ ", SHELL_REFUSAL),
    ("nxos", "module-1# ", LINE_CARD_REFUSAL),
    ("nxos", "module-1(TAH-elam)# ", LINE_CARD_REFUSAL),
    ("nxos", "module-1(TAH-elam-insel9)# ", LINE_CARD_REFUSAL),
    ("nxos", "root@lc1:~# ", LINE_CARD_REFUSAL),
    ("nxos", "Linux(debug)# ", DEBUG_PROMPT_REFUSAL),
    ("nxos", "sqlite> ", DEBUG_PROMPT_REFUSAL),
    ("nxos", "L2RIBCLIENT-90001>", DEBUG_PROMPT_REFUSAL),
    # A healthy switch whose hostname ends like a line card or shell prompt. Unicon takes it
    # for one and sends `exit`, so the guard refuses it as well.
    ("nxos", "leaf-module-1# ", LINE_CARD_REFUSAL),
    ("nxos", "lab-bash-1# ", SHELL_REFUSAL),
    # IOS XE. Unicon alone sends `end`, `stop maintenance` and then `yes`, `exit`, or a return
    # and a show command into the macro or the certificate being typed.
    ("iosxe", "Router(config)#", CONFIG_MODE_REFUSAL),
    ("iosxe", "Router(config-line)#", CONFIG_MODE_REFUSAL),
    ("iosxe", "Router(conf)#", CONFIG_MODE_REFUSAL),
    ("iosxe", "Router(ca-trustpoint)#", CONFIG_MODE_REFUSAL),
    ("iosxe", "Router(config-pki-hexmode)#", CONFIG_MODE_REFUSAL),
    ("iosxe", "\x1b[6nRouter(config)#", CONFIG_MODE_REFUSAL),
    # Unicon's IOS XE and IOS configuration patterns take a boot-mode configuration prompt
    # too, and send `end`; only NX-OS has a boot-mode row of its own.
    ("iosxe", "Switch(boot)(config)#", CONFIG_MODE_REFUSAL),
    ("iosxe", "Router(maint-mode)#", MAINTENANCE_MODE_REFUSAL),
    ("iosxe", "[Router_RP_0:/]$ ", SHELL_REFUSAL),
    ("iosxe", "[guestshell@guestshell ~]$ ", SHELL_REFUSAL),
    ("iosxe", "[root@guestshell ~]# ", SHELL_REFUSAL),
    ("iosxe", "Router(tcl)#", TCL_SHELL_REFUSAL),
    ("iosxe", "Router(acm)#", CONFIGLET_MODE_REFUSAL),
    ("iosxe", "Router(syntax-if)#", CONFIGLET_MODE_REFUSAL),
    ("iosxe", "Router(rules-match-action)#", CONFIGLET_MODE_REFUSAL),
    ("iosxe", "{..} >", MACRO_REFUSAL),
    ("iosxe", "then.else.fi>", MACRO_REFUSAL),
    # IOS. Unicon alone sends `end`.
    ("ios", "Router(config)#", CONFIG_MODE_REFUSAL),
    ("ios", "Router(config-line)#", CONFIG_MODE_REFUSAL),
    ("ios", "Router(ca-trustpoint)#", CONFIG_MODE_REFUSAL),
    ("ios", "Router(boot)(config)#", CONFIG_MODE_REFUSAL),
]


@pytest.mark.parametrize("os_name, prompt, refusal", MODE_PROMPT_EXAMPLES)
def test_the_guard_stops_at_each_mode_with_that_modes_refusal(fake_unicon, os_name, prompt, refusal):
    assert _refusals_at(prompt, os_name) == [(refusal, False)]


# Prompts that a platform's rows leave to Unicon.
PLATFORM_PROMPTS_LEFT_ALONE = [
    # An NX-OS switch in maintenance mode says so in its ordinary enable prompt, and a
    # capture must still read it.
    ("nxos", "switch(maint-mode)# "),
    ("nxos", "switch# "),
    ("nxos", "switch(standby)# "),
    ("nxos", "R3 login: "),
    ("nxos", "Password: "),
    # A configuration keyword in the hostname alone, also below a line that holds a bracket.
    ("nxos", "con-sw1(maint-mode)# "),
    ("nxos", "Nexus (tm) software\r\ncon-sw1(maint-mode)# "),
    ("iosxe", "Router#"),
    ("iosxe", "Router>"),
    ("iosxe", "Router(standby)#"),
    ("iosxe", "Router(recovery-mode)#"),
    ("iosxe", "Router(rp-rec-mode)#"),
    ("iosxe", "(unlicensed)Router#"),
    ("iosxe", "Router-stby#"),
    ("iosxe", "con-rtr(standby)#"),
    ("iosxe", "Destination filename [startup-config]? "),
    ("ios", "Router#"),
    ("ios", "Router>"),
    ("ios", "Router(standby)#"),
    # On IOS XE and IOS, and on any other platform, Unicon takes a boot-mode prompt for an
    # ordinary enable prompt.
    ("iosxe", "R1(boot)#"),
    ("iosxe", "loader>"),
    ("iosxe", "core-uploader>"),
    ("ios", "Loader >"),
    ("ios", "Switch(boot)#"),
    (None, "switch(boot)#"),
    # A mode prompt left behind by an earlier command, with the ordinary prompt after it:
    # one for each mode row, so that each row's end anchor is pinned.
    ("nxos", "switch(boot)# load-nxos\r\nswitch# "),
    ("nxos", "switch(config)# end\r\nswitch# "),
    ("nxos", "bash-4.2$ exit\r\nswitch# "),
    ("nxos", "[admin@guestshell ~]$ exit\r\nswitch# "),
    ("nxos", "module-1# exit\r\nswitch# "),
    ("nxos", "Linux(debug)# exit\r\nswitch# "),
    ("iosxe", "R1(config)#end\r\nR1#"),
    ("iosxe", "Router(maint-mode)#stop maintenance\r\nRouter#"),
    ("iosxe", "[Router_RP_0:/]$ exit\r\nRouter#"),
    ("iosxe", "[root@guestshell ~]# exit\r\nRouter#"),
    ("iosxe", "Router(tcl)#exit\r\nRouter#"),
    ("iosxe", "Router(acm)#end\r\nRouter#"),
    ("iosxe", "{..} >\r\nRouter#"),
    ("ios", "R1(config)#end\r\nR1>"),
    # A mode prompt with a blank line below it: one for each row whose pattern ends in
    # `[\s\x07]*$`. Unicon matches such a row against the last line only, which is blank.
    ("nxos", "switch(boot)#\r\n\r\n"),
    ("nxos", "switch(config)#\r\n\r\n"),
    ("iosxe", "Router(config)#\r\n\r\n"),
    ("iosxe", "Router(maint-mode)#\r\n\r\n"),
    ("iosxe", "Router(tcl)#\r\n\r\n"),
    ("iosxe", "Router(acm)#\r\n\r\n"),
    ("ios", "Router(config)#\r\n\r\n"),
    # A mode row belongs to its platform alone.
    ("ios", "Router(maint-mode)#"),
    ("nxos", "Router(tcl)#"),
    # A device of any other `os`, or of none, gets the prompts' rows only.
    ("iosxr", "RP/0/RP0/CPU0:R1(config)#"),
    (None, "R1(config)#"),
]


@pytest.mark.parametrize("os_name, prompt", PLATFORM_PROMPTS_LEFT_ALONE)
def test_the_guard_leaves_each_platforms_ordinary_prompts_to_unicon(fake_unicon, os_name, prompt):
    assert _refusals_at(prompt, os_name) == []


def test_each_refusal_names_its_prompt_in_ncvs_own_words():
    assert [refusal for _, refusal in GUARDED_PROMPTS] == [
        "device is at a first-boot setup dialog; ncv will not answer it",
        "device is at a ROMMON prompt (rommon >, grub> or switch:); ncv will not boot it",
        'device is at the question "Do you want to enable admin vdc"; ncv will not answer it',
        'device is at the question "Enable the SNMP port?"; ncv will not answer it',
        'device is at the question "Boot up system with default vdc"; ncv will not answer it',
        "device is at a new-password prompt (Enter new password or Confirm password); "
        "ncv will not set a password",
        "device is at a Tcl shell continuation prompt (+>); ncv will not type into it",
    ]


def test_each_mode_refusal_names_its_mode_in_ncvs_own_words():
    in_configuration = "device is in configuration mode (a prompt like (config)#); ncv will not leave it"
    at_a_shell = "device is at a Linux shell prompt (bash or guest shell); ncv will not exit it"
    assert {os_name: [refusal for _, refusal in modes] for os_name, modes in GUARDED_MODES.items()} == {
        "nxos": [
            "device is at a loader prompt (loader >); ncv will not boot it",
            "device is at a boot-mode prompt (switch(boot)#); ncv will not load NX-OS from it",
            in_configuration,
            at_a_shell,
            "device is at a line card prompt (module-1# or root@lc1); ncv will not exit it",
            "device is at a debug prompt (Linux(debug)#, sqlite> or L2RIBCLIENT>); ncv will not exit it",
        ],
        "iosxe": [
            in_configuration,
            "device is in maintenance mode ((maint-mode)#); ncv will not stop maintenance",
            at_a_shell,
            "device is in the Tcl shell ((tcl)#); ncv will not exit it",
            "device is in a configlet mode ((acm)#, (syntax)# or (rules)#); ncv will not leave it",
            "device is at a macro prompt ({..} > or then.else.fi>); ncv will not type into it",
        ],
        "ios": [in_configuration],
    }


# The configuration keywords of each plugin's configuration pattern in Unicon 26.8, written out
# here so that a keyword lost from the guard fails a test; tests/test_live_unicon.py reads them
# from Unicon itself.
CONFIG_KEYWORDS = {
    "nxos": ["con", "cfg", "ipsec-profile"],
    "iosxe": [
        "con",
        "cfg",
        "ipsec-profile",
        "ca-trustpoint",
        "ca-certificate-map",
        "cs-server",
        "ca-profile",
        "gkm-local-server",
        "cloud",
        "host-list",
        "config-gkm-group",
        "gkm-sa-ipsec",
        "gdoi-coop-ks-config",
        "wsma",
        "enforce-rule",
        "DDNS",
        "ca-trustpool",
        "cert-trustpool",
    ],
    "ios": ["con", "cfg", "ipsec-profile", "ca-trustpoint", "gkm-local-server"],
}


@pytest.mark.parametrize(
    "os_name, keyword",
    [(os_name, keyword) for os_name, keywords in CONFIG_KEYWORDS.items() for keyword in keywords],
)
def test_each_configuration_keyword_of_a_platform_is_refused(fake_unicon, os_name, keyword):
    assert _refusals_at(f"R3({keyword})#", os_name) == [(CONFIG_MODE_REFUSAL, False)]


@pytest.mark.parametrize("os_name", GUARDED_OSES)
def test_a_refusal_holds_none_of_the_output_the_device_printed(fake_unicon, os_name):
    """Unicon hands an action the spawn, whose buffer is the device's output so far."""
    spawn = SimpleNamespace(buffer="enable password 0 MARKER-PASSWORD\r\nloader > ")
    spawn.match = SimpleNamespace(match_output=spawn.buffer)
    refusals = []
    for statement in connect_guard(os_name).statements:
        with pytest.raises(ConnectGuardError) as raised:
            statement.action(spawn)
        refusals.append(str(raised.value))
    assert refusals == [refusal for _, refusal in guarded_prompts(os_name)]


def _wrapped_the_way_unicon_wraps(link: str, refusal: str) -> Exception:
    """A failed connect whose chain of causes ends at the guard's refusal, linked one of the two
    ways Python chains exceptions: `__cause__` (raise ... from) or `__context__` (a raise inside
    an except). The exceptions around the refusal quote the device, as Unicon's do."""
    guard_refusal = ConnectGuardError(refusal)
    inner = TimeoutError("sub command failed, buffer: 'enable password 0 MARKER-PASSWORD'")
    outer = ConnectionError("failed to connect to r1")
    setattr(inner, f"__{link}__", guard_refusal)
    setattr(outer, f"__{link}__", inner)
    return outer


@pytest.mark.parametrize("link", ["cause", "context"])
@pytest.mark.parametrize("refusal", ALL_REFUSALS)
def test_a_connect_the_guard_stopped_names_the_prompt(tmp_path, fake_lab, capsys, link, refusal):
    """Real Unicon 26.8 reports it as `failed to connect to R3`, with the guard's refusal two
    causes down; without this the operator cannot tell it from a wrong console path."""
    device, _ = fake_lab
    device.connect.side_effect = _wrapped_the_way_unicon_wraps(link, refusal)
    expected = f"lab capture failed for r1 during connect: {refusal}"
    with pytest.raises(RuntimeError) as raised:
        snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    assert str(raised.value) == expected
    device.disconnect.assert_called_once()
    assert not (tmp_path / "out").exists()
    assert (
        main(["snapshot", "--testbed", "lab.yaml", "--output", str(tmp_path / "cli"), "--i-am-in-a-lab"]) == 2
    )
    captured = capsys.readouterr()
    assert captured.err.strip() == f"ncv: error: {expected}"
    assert "MARKER-PASSWORD" not in captured.err + captured.out


def test_a_connect_that_failed_for_another_reason_keeps_its_own_message(tmp_path, fake_lab):
    device, _ = fake_lab
    try:
        raise ConnectionError("failed to connect to r1") from TimeoutError("no answer")
    except ConnectionError as failure:
        device.connect.side_effect = failure
    with pytest.raises(RuntimeError) as raised:
        snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    assert str(raised.value) == "lab capture failed for r1 during connect: failed to connect to r1"


@pytest.mark.parametrize("os_name, row", GUARD_ROWS)
def test_the_guards_own_refusal_is_the_one_the_capture_recognises(
    tmp_path, fake_lab, fake_unicon, os_name, row
):
    """The guard's action and the capture's message meet only through the exception's type, so
    this takes the exception from the action itself and wraps it as real Unicon 26.8 does: a
    connection error raised from a state machine error raised from the refusal."""
    device, _ = fake_lab
    statement = connect_guard(os_name).statements[row]
    with pytest.raises(ConnectGuardError) as refused:
        statement.action(object())
    state_machine, failed = RuntimeError("state machine"), ConnectionError("failed to connect to r1")
    state_machine.__cause__, failed.__cause__ = refused.value, state_machine
    device.connect.side_effect = failed
    with pytest.raises(RuntimeError) as raised:
        snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    refusal = guarded_prompts(os_name)[row][1]
    assert str(raised.value) == f"lab capture failed for r1 during connect: {refusal}"


def test_cause_of_reads_the_whole_chain():
    refusal, middle, outer = ConnectGuardError("x"), TimeoutError("y"), ConnectionError("z")
    middle.__cause__, outer.__context__ = refusal, middle
    assert cause_of(refusal, ConnectGuardError) is refusal
    assert cause_of(outer, ConnectGuardError) is refusal
    assert cause_of(outer, KeyError) is None
    raised_from_another = ConnectionError("z")
    raised_from_another.__cause__, raised_from_another.__context__ = OSError("w"), refusal
    assert cause_of(raised_from_another, ConnectGuardError) is refusal


def test_cause_of_ends_on_a_loop_of_causes():
    """Run on its own thread with a time limit, so a walk that never ends fails here instead of
    hanging the suite."""
    first, second = ValueError("a"), ValueError("b")
    first.__cause__, second.__cause__ = second, first
    answers: list[BaseException | None] = []
    walk = threading.Thread(target=lambda: answers.append(cause_of(first, ConnectGuardError)), daemon=True)
    walk.start()
    walk.join(timeout=5)
    assert answers == [None]


@pytest.mark.parametrize("os_name", GUARDED_OSES)
def test_every_guard_action_takes_spawn_the_way_unicon_requires(fake_unicon, os_name):
    """Unicon 26.8 refuses to build a Statement whose action has `spawn` with a default value
    (StatementValidationError, found with the real Unicon); the fake here does not check that."""
    statements = connect_guard(os_name).statements
    assert len(statements) == len(GUARDED_PROMPTS) + len(GUARDED_MODES.get(os_name, ()))
    for statement in statements:
        spawn = inspect.signature(statement.action).parameters["spawn"]
        assert spawn.default is inspect.Parameter.empty
        assert spawn.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD


# Prompts that the prompt rows leave to Unicon (a device with no `os`).
PROMPTS_LEFT_ALONE = [
    "R3 login:",
    "Password:",
    "R1#",
    "R1>",
    "Escape character is '^]'.",
    "switch# ",
    "R1(config)#",
    "R1(config-if)#",
    "Router(maint-mode)#",
    "bash-4.3# ",
    # Hostnames that end like a loader prompt, at an ordinary user prompt: only NX-OS has a
    # loader state.
    "core-uploader>",
    "bootloader> ",
    "loader>",
    # Login and password prompts that end in a ROMMON-like ending or follow one on their line.
    # Unicon's login and password statements answer them with the login before its ROMMON
    # state looks.
    "Password for switch:",
    "Password for switch: ",
    "password for switch:",
    "Password for lab-switch:",
    "User Access Verification\r\n\r\nPassword for switch: ",
    "switch:\x1b[0mUsername:",
    "switch:\x1b[0musername:",
    "grub>\x1b[Hlogin:",
    "grub>\x1b[HLogin:",
    "switch:\x1b[0mPassword:",
    # Unicon's ROMMON pattern takes a lowercase `switch:` only.
    "Switch:",
    # A ROMMON prompt with a blank line after it, which Unicon's ROMMON state does not take
    # either: its pattern ends in `(\x1b\S+)?$`, not `\s*$`, so it sees only the blank line.
    "switch:\r\n\r\n",
    "booting...\r\nswitch: \r\n\r\n",
    # The words of a guarded prompt inside ordinary output, which is not a prompt.
    "This switch: property of the lab\r\nR1>",
    # A ROMMON or Tcl continuation prompt left behind, with the ordinary prompt after it.
    "rommon 1 > boot\r\nRouter>",
    "switch: boot\r\nRouter>",
    "+>}\r\nR1#",
]


@pytest.mark.parametrize("prompt", PROMPTS_LEFT_ALONE)
def test_the_guard_leaves_an_ordinary_prompt_to_unicon(fake_unicon, prompt):
    assert _refusals_at(prompt) == []


def test_without_unicon_the_capture_still_connects_without_a_guard(tmp_path, fake_lab):
    device, _ = fake_lab
    assert connect_guard() is None
    snapshot_live("lab.yaml", str(tmp_path / "out"), True)
    device.connect.assert_called_once_with(log_stdout=False, init_exec_commands=[], init_config_commands=[])
    assert "settings" not in device.connections["cli"]


# The line a console server prints when it opens a console. Unicon waits there, and then presses
# return unless what came after the line matches a setting: HELD_RETURN_SETTING.
ESCAPE_LINE = "Escape character is '^]'.\r\n"


@pytest.mark.parametrize("os_name", GUARDED_OSES)
def test_unicon_is_told_to_hold_its_return_wherever_the_guard_refuses(os_name):
    """Unicon reads the setting with `re.search` over all the output, and the guard's rows by the
    rules of `unicon_finds`. Over every example output here, below the escape line, the setting
    holds the return wherever the guard refuses. It holds it at a few more, listed here: a prompt
    with a blank line below it, where the guard sees the blank line alone."""
    held = held_return_pattern(os_name, UNICONS_HELD_RETURN)
    examples = [
        *(prompt for prompt, _ in GUARDED_PROMPT_EXAMPLES),
        *(prompt for _, prompt, _ in MODE_PROMPT_EXAMPLES),
        *(prompt for _, prompt in PLATFORM_PROMPTS_LEFT_ALONE),
        *PROMPTS_LEFT_ALONE,
    ]
    refused, held_besides = [], []
    for prompt in dict.fromkeys(examples):
        output = ESCAPE_LINE + prompt
        if any(unicon_finds(pattern, output) for pattern, _ in guarded_prompts(os_name)):
            assert re.search(held, output), prompt
            refused.append(prompt)
        elif re.search(held, output) and not re.search(UNICONS_HELD_RETURN, output):
            held_besides.append(prompt)
    assert len(refused) >= 60
    in_a_mode = {
        None: [],
        "nxos": ["switch(boot)#\r\n\r\n", "switch(config)#\r\n\r\n", "Router(config)#\r\n\r\n"],
        "iosxe": [
            "switch(config)#\r\n\r\n",
            "Router(config)#\r\n\r\n",
            "Router(maint-mode)#\r\n\r\n",
            "Router(tcl)#\r\n\r\n",
            "Router(acm)#\r\n\r\n",
        ],
        "ios": ["switch(config)#\r\n\r\n", "Router(config)#\r\n\r\n"],
    }
    assert held_besides == [*in_a_mode[os_name], "switch:\r\n\r\n", "booting...\r\nswitch: \r\n\r\n"]


@pytest.mark.parametrize("os_name", [*GUARDED_OSES, "iosxr"])
def test_the_held_return_pattern_compiles_behind_a_testbeds_own_value(os_name):
    """A pattern that does not compile would raise inside Unicon at every console server's escape
    line. A flag such as `(?i)` is allowed at the start of a pattern only, so the value ncv adds
    to stays first."""
    re.compile(held_return_pattern(os_name, UNICONS_HELD_RETURN))
    held = held_return_pattern(os_name, "(?i)the line is busy")
    assert re.search(held, ESCAPE_LINE + "The line is busy")
    assert re.search(held, ESCAPE_LINE + "rommon 1 > ")
    assert not re.search(held, ESCAPE_LINE + "R1#")


@pytest.mark.parametrize("os_name", [*GUARDED_OSES, "iosxr"])
@pytest.mark.parametrize("own", [r"(?x) the \s line \s is \s busy", "(the line is busy"])
def test_a_testbeds_value_the_guards_prompts_cannot_follow_stays_as_it_is(os_name, own):
    """Under the flag `(?x)` a `#` starts a comment, and every mode row holds one: with those rows
    behind it the testbed's value is no pattern any more, and Unicon would raise at every console
    server's escape line where it connected before. A value that is no pattern by itself fails in
    Unicon as it did before."""
    held = held_return_pattern(os_name, own)
    if os_name in GUARDED_MODES or own.startswith("(the"):
        assert held == own
    else:
        re.compile(held)


@pytest.mark.parametrize("os_name", [*GUARDED_OSES, "iosxr"])
def test_unicon_still_presses_return_at_a_console_that_shows_no_guarded_prompt(os_name):
    """A healthy router's console can stay silent until a return. So the setting must find nothing
    in a console server's lines alone, with blank lines or a syslog line below them, or with a
    healthy prompt there: a return held at such a console would leave the connect waiting for a
    prompt that never comes."""
    held = held_return_pattern(os_name, UNICONS_HELD_RETURN)
    cml_lines = "Connecting to console for R1\r\nConnected to CML terminalserver.\r\n" + ESCAPE_LINE
    syslog = "*Dec 19 10:15:02.411: %LINK-3-UPDOWN: Interface GigabitEthernet2, changed state to up\r\n"
    prompts = ["R1#", "R1>", "\r\nR1#", "R1#\r\n", "switch# "]
    below = ["", " ", "\r\n", "\r\n\r\n", syslog, "\r\n" + syslog, *prompts]
    held_at = [(server, shown) for server in ("", ESCAPE_LINE, cml_lines) for shown in below]
    assert [output for output in held_at if re.search(held, "".join(output))] == []


@pytest.mark.parametrize("os_name", ["nxos", "iosxe", "ios", "iosxr", None])
def test_a_capture_adds_the_guards_prompts_to_the_setting_that_holds_unicons_return(fake_unicon, os_name):
    """In every connection of the device, beside the testbed's other settings; a value the testbed
    has of its own takes the place of Unicon's. `defaults` is the entry a testbed can use for what
    its connections share."""
    connections = {
        "defaults": {"class": "unicon.Unicon"},
        "cli": {"settings": {"POST_DISCONNECT_WAIT_SEC": 0}},
        "vty": {"settings": {HELD_RETURN_SETTING: "The line is busy"}},
        "alias": "cli",
    }
    device = SimpleNamespace(os=os_name, connections=connections, connect=Mock())
    connect_for_capture(device)
    device.connect.assert_called_once()
    held = held_return_pattern(os_name, UNICONS_HELD_RETURN)
    assert connections["defaults"]["settings"] == {HELD_RETURN_SETTING: held}
    assert connections["cli"]["settings"] == {"POST_DISCONNECT_WAIT_SEC": 0, HELD_RETURN_SETTING: held}
    assert connections["vty"]["settings"] == {
        HELD_RETURN_SETTING: held_return_pattern(os_name, "The line is busy")
    }
    assert connections["alias"] == "cli"


@pytest.mark.parametrize("settings", [None, "not a mapping", {HELD_RETURN_SETTING: None}])
def test_settings_a_capture_cannot_add_to_are_left_alone_and_it_still_connects(fake_unicon, settings):
    """An empty `settings:` in a testbed reads as None, and Unicon connects with it."""
    before = dict(settings) if isinstance(settings, dict) else settings
    device = SimpleNamespace(os="iosxe", connections={"cli": {"settings": settings}}, connect=Mock())
    connect_for_capture(device)
    device.connect.assert_called_once()
    assert device.connections["cli"]["settings"] == before


def test_a_unicon_without_the_setting_still_connects_with_the_guard(fake_unicon, monkeypatch):
    settings = sys.modules["unicon.plugins.generic.settings"]
    monkeypatch.setattr(settings, "GenericSettings", SimpleNamespace)
    device = SimpleNamespace(os="iosxe", connections={"cli": {}}, connect=Mock())
    connect_for_capture(device)
    assert device.connect.call_args.kwargs["connect_reply"].statements
    assert "settings" not in device.connections["cli"]
