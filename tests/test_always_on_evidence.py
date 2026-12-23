"""The two captures of a shared Cisco switch, sanitized, replayed offline.

fixtures/always-on-2026-12-23 holds what scripts/lab/run-always-on.sh read from Cisco's always-on Catalyst
9000v sandbox (see SOURCE.md there). It is no run: nobody here changed anything and nothing was predicted.
These tests replay its two comparisons, pin what the captures hold, and hold SOURCE.md to the files. The
script's own tests, on made-up devices, are in test_always_on.py.
"""

from __future__ import annotations

import ipaddress
import json
import re
from datetime import datetime

import pytest
from test_lab_scripts import _load_script

from ncv.cli import main
from ncv.intent import load_intent

FOLDER = "fixtures/always-on-2026-12-23"
STAGES = ("first", "second")
SECTIONS = ("bgp", "config", "interface", "ospf", "routing")
PORTS = [f"GigabitEthernet1/0/{number}" for number in range(1, 9)]


def _section(root, stage, name):
    return json.loads((root / FOLDER / stage / f"{name}.json").read_text(encoding="utf-8"))


def _config(root, stage):
    return _section(root, stage, "config")["XE"]["running"].splitlines()


def _note(root):
    return (root / FOLDER / "SOURCE.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("after", STAGES)
def test_both_comparisons_give_no_finding_and_no_note(root, tmp_path, after):
    """The two the script makes: `first` against itself, and `first` against `second`."""
    folder = root / FOLDER
    intent = str(folder / "intent-always-on-iosxe.yaml")
    command = ["diff", str(folder / "first"), str(folder / after), "--intent", intent]
    assert main([*command, "--report", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["findings"] == []
    assert report["not_checked"] == {
        "devices": [],
        "config_lines": {"XE": {"added": 0, "removed": 0}},
        "interface_status": {"XE": {}},
        "interface_status_unreported": {"XE": 0},
        "not_compared": {"config_lines": {}, "interface_status": {}},
    }


def test_the_intent_is_what_the_script_writes_from_the_first_capture(root, tmp_path, capsys):
    written = tmp_path / "intent.yaml"
    tool = _load_script(root, "intent_from_snapshot.py")
    assert tool.main(["", str(root / FOLDER / "first"), str(written), "always-on-iosxe"]) == 0
    assert capsys.readouterr().out.endswith(": 0 neighbor, 4 route, and 11 interface rules\n")
    published = root / FOLDER / "intent-always-on-iosxe.yaml"
    assert written.read_text(encoding="utf-8") == published.read_text(encoding="utf-8")
    wanted = [rule.oper_status for rule in load_intent(published).interfaces]
    assert (wanted.count("up"), wanted.count("down")) == (1, 10)


def test_the_two_captures_hold_the_same_data_and_differ_in_their_times_only(root):
    for name in SECTIONS:
        assert _section(root, "first", name) == _section(root, "second", name), name
    first, second = (_section(root, stage, "SOURCE") for stage in STAGES)
    assert first.pop("captured") != second.pop("captured")
    assert first == second
    assert first["features"] == ["interface", "routing", "config"]


def test_the_note_gives_each_capture_time_and_the_second_began_two_minutes_after_the_first(root):
    moments = []
    for stage in STAGES:
        read = _section(root, stage, "SOURCE")["captured"]["XE"]
        assert f"| `{stage}` | {read['start'][11:19]} to {read['end'][11:19]} |" in _note(root)
        moments += [datetime.fromisoformat(read[edge]) for edge in ("start", "end")]
    assert moments == sorted(moments)
    assert (moments[2] - moments[1]).total_seconds() >= 120  # the script's wait


def test_enabled_beside_each_status_and_vlan1_is_down_with_no_shutdown_in_its_configuration(root):
    """`enabled` is false on exactly the interfaces whose configuration holds `shutdown`. Vlan1 is the one
    that reads down and is not marked as shut."""
    interfaces = _section(root, "first", "interface")["XE"]["interfaces"]
    assert {name: (port["oper_status"], port["enabled"]) for name, port in interfaces.items()} == {
        "GigabitEthernet0/0": ("up", True),
        **dict.fromkeys(PORTS, ("down", False)),
        "Vlan10": ("down", False),
        "Vlan1": ("down", True),
    }
    assert {(port["in_errors"], port["crc"]) for port in interfaces.values()} == {(0, 0)}
    text = "\n".join(_config(root, "first"))
    blocks = dict(re.findall(r"^interface (\S+)\n((?: .*\n)*)", text, re.M))
    assert set(blocks) == set(interfaces)
    shut = {name for name, block in blocks.items() if " shutdown\n" in block}
    assert shut == {name for name, port in interfaces.items() if not port["enabled"]} == {*PORTS, "Vlan10"}


def test_ospf_and_bgp_are_empty_because_the_switch_runs_neither(root):
    assert _section(root, "first", "ospf") == _section(root, "first", "bgp") == {}
    assert [line for line in _config(root, "first") if line.startswith("router ")] == []


def test_the_note_names_each_line_that_was_replaced_and_no_other_was(root):
    """The last two addresses were taken out by hand: the sanitizer keeps addresses."""
    lines = _config(root, "first")
    assert [line for line in lines if "<removed>" in line] == [
        "! Last configuration change at 16:59:00 UTC Wed Dec 23 2026 by <removed>",
        "enable password 7 <removed>",
        "username admin privilege 15 password 7 <removed>",
        " address ipv4 <removed>",
        " key 7 <removed>",
        "ntp server <removed>",
    ]
    assert lines[lines.index(" address ipv4 <removed>") - 1] == "tacacs server sandboxtacacs"
    assert lines.count("  <certificate body removed>") == 2
    note = " ".join(_note(root).split())
    assert "beyond the sanitizer's rules" in note and f"one text of {len(lines)} lines" in note
    config = _section(root, "first", "config")["XE"]["running"]
    for words in (" address ipv4 ", "ntp server "):
        config = config.replace(f"{words}<removed>", f"{words}192.0.2.9")
    assert config.count("192.0.2.9") == 2
    assert _load_script(root, "sanitize_capture.py").sanitize(config)[0] == config


def test_no_file_in_the_folder_holds_an_address_from_outside_the_switchs_own_subnet(root):
    """The switch's management subnet, the default route, and a mask are the only IPv4 addresses that may
    stand in this folder. A failure names the file and says how many, never the address."""
    subnet = ipaddress.ip_network("10.10.20.0/24")
    files = [path for path in (root / FOLDER).rglob("*") if path.is_file()]
    assert len(files) == 2 * 6 + 2
    for path in files:
        found = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", path.read_text(encoding="utf-8"))
        others = [
            address
            for address in found
            if address not in ("0.0.0.0", "255.255.255.0") and ipaddress.ip_address(address) not in subnet
        ]
        assert len(others) == 0, path.name


@pytest.mark.parametrize(
    "name", ["README.md", "docs/ALWAYS-ON.md", "docs/EXPLAIN.md", "docs/LIVE.md", "scripts/lab/README.md"]
)
def test_the_pages_that_say_what_was_recorded_name_this_folder(root, name):
    assert FOLDER in (root / name).read_text(encoding="utf-8")
