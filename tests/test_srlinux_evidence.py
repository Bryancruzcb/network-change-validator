"""The recorded run of the Nokia SR Linux lab, sanitized, replayed offline.

fixtures/srlinux-2026-12-23 holds the captures of two SR Linux containers on one PC (see SOURCE.md there).
These tests pin what that run showed, hold its findings, reasons, and notes to the prediction merged before
it, and hold the times and the finding list in SOURCE.md to the files. The answers saved while the collector
was written are development data and have their own tests (test_srlinux.py, test_srlinux_lab.py).
"""

from __future__ import annotations

import json
import re
from datetime import datetime

import pytest
import yaml
from test_lab_scripts import _load_script

from ncv.cli import main
from ncv.unchecked import skipped_line

RUN = "fixtures/srlinux-2026-12-23"
LAB = "scripts/lab/srlinux"
STAGES = ("pre", "post", "restored")
PORT = "ethernet-1/1"
# In report order: (policy, device, path).
FINDINGS = [
    ("V_ADJ", "srl1", "ospf.interfaces.ethernet-1/1.0.neighbors.2.2.2.2"),
    ("V_ADJ", "srl2", "ospf.interfaces.ethernet-1/1.0.neighbors.1.1.1.1"),
    ("V_ADJ", "srl1", "bgp.vrfs.default.neighbors.10.1.12.2"),
    ("V_ADJ", "srl2", "bgp.vrfs.default.neighbors.10.1.12.1"),
    ("V_ROUTE", "srl1", "routing.vrfs.default.routes.10.1.12.0/24"),
    ("V_ROUTE", "srl1", "routing.vrfs.default.routes.2.2.2.2/32"),
    ("V_ROUTE", "srl1", "routing.vrfs.default.routes.172.16.2.0/24"),
    ("V_ROUTE", "srl2", "routing.vrfs.default.routes.10.1.12.0/24"),
    ("V_ROUTE", "srl2", "routing.vrfs.default.routes.1.1.1.1/32"),
    ("V_ROUTE", "srl2", "routing.vrfs.default.routes.172.16.1.0/24"),
    ("V_OPER", "srl1", "interface.ethernet-1/1.oper_status"),
    ("V_OPER", "srl2", "interface.ethernet-1/1.oper_status"),
    ("V_DRIFT", "srl1", "config.running.must_include"),
]


def _section(root, stage, name):
    return json.loads((root / RUN / stage / f"{name}.json").read_text(encoding="utf-8"))


def _diff(root, tmp_path, after):
    """`ncv diff`'s exit code and report for pre against one stage, with the intent beside them."""
    folder, out = root / RUN, tmp_path / after
    stages = [str(folder / "pre"), str(folder / after)]
    code = main(["diff", *stages, "--intent", str(folder / "intent-srlinux.yaml"), "--report", str(out)])
    return code, json.loads((out / "report.json").read_text(encoding="utf-8"))


def test_the_run_gives_its_findings_reasons_and_notes_as_predicted(root, tmp_path, capsys):
    """check_findings.py is the run script's own check, and it reads the prediction beside the captures."""
    code, report = _diff(root, tmp_path, "post")
    assert code == 1
    assert [(item["policy_id"], item["device"], item["path"]) for item in report["findings"]] == FINDINGS
    down = "ethernet-1/1 must be up, is down; the post snapshot "
    assert [item["why"] for item in report["findings"] if item["policy_id"] == "V_OPER"] == [
        down + "marks it administratively down or deleted",
        down + "does not mark it administratively down",
    ]
    expect = str(root / RUN / "expect-srlinux.txt")
    capsys.readouterr()
    check = _load_script(root, "check_findings.py")
    assert check.main(["check_findings.py", str(tmp_path / "post" / "report.json"), expect]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"13 findings and 3 notes, as {expect} predicts",
        "2 reasons, word for word as predicted",
    ]


@pytest.mark.parametrize("after", ["pre", "restored"])
def test_the_run_is_clean_without_the_change(root, tmp_path, after):
    code, report = _diff(root, tmp_path, after)
    assert (code, report["findings"]) == (0, [])


def test_one_port_was_disabled_and_the_port_at_its_far_end_lost_its_link(root):
    """The one config line that changed is srl1's, so nothing disabled srl2's port. Both ports and their
    subinterfaces went down, and no other interface record changed. srl1's subinterface has no admin state,
    because it reads `enable` under a port that is disabled."""
    before, after = (_section(root, stage, "config") for stage in ("pre", "post"))
    lines = {device: node["running"].splitlines() for device, node in before.items()}
    changed = {
        device: [
            pair
            for pair in zip(lines[device], node["running"].splitlines(), strict=True)
            if pair[0] != pair[1]
        ]
        for device, node in after.items()
    }
    admin = f"set / interface {PORT} admin-state "
    assert changed == {"srl1": [(admin + "enable", admin + "disable")], "srl2": []}
    assert admin + "enable" in lines["srl2"]
    before, after = (_section(root, stage, "interface") for stage in ("pre", "post"))
    moved = {
        (device, name): (record["oper_status"], record["enabled"])
        for device, node in after.items()
        for name, record in node["interfaces"].items()
        if record != before[device]["interfaces"][name]
    }
    assert moved == {
        ("srl1", PORT): ("down", False),
        ("srl1", f"{PORT}.0"): ("down", None),
        ("srl2", PORT): ("down", True),
        ("srl2", f"{PORT}.0"): ("down", True),
    }
    for node in (*before.values(), *after.values()):
        assert len(node["interfaces"]) == 65
        assert (node["interfaces"][PORT]["in_errors"], node["interfaces"][PORT]["crc"]) == (0, 0)


def test_what_the_readme_and_live_md_say_of_this_runs_statuses_configs_and_admin_states(root):
    """Three sentences that the sandbox's tests hold to the sandbox's captures only. Here: every interface
    record of this run reads up or down, no config line is one the report's count skips, and the post
    capture holds the four admin states that docs/LIVE.md names."""
    for stage in STAGES:
        for device, node in _section(root, stage, "interface").items():
            statuses = {record["oper_status"] for record in node["interfaces"].values()}
            assert statuses == {"up", "down"}, (stage, device)
        for device, node in _section(root, stage, "config").items():
            skipped = [
                n for n, line in enumerate(node["running"].splitlines(), start=1) if skipped_line(line)
            ]
            assert skipped == [], (stage, device)
    readme = " ".join((root / "README.md").read_text(encoding="utf-8").split())
    assert (
        "The published captures are IOS XE, IOS, and SR Linux only, and they hold `up` and `down` only."
        in readme
    )
    assert "The six configs of that run hold no line of the three kinds the count skips." in readme
    after = _section(root, "post", "interface")
    enabled = [
        after[device]["interfaces"][name]["enabled"] for device in after for name in (PORT, f"{PORT}.0")
    ]
    assert enabled == [False, None, True, True]
    live = " ".join((root / "docs" / "LIVE.md").read_text(encoding="utf-8").split())
    assert (
        "The `post` capture of the recorded run holds four of the values below: `false` for srl1's port,"
        " `null` for its subinterface, and `true` for srl2's port and its subinterface."
    ) in live


def test_each_router_lost_the_links_subnet_and_what_it_had_learned_over_it(root):
    before, after = (
        {
            (device, vrf, prefix): route["protocol"]
            for device, node in _section(root, stage, "routing").items()
            for vrf, table in node["vrfs"].items()
            for prefix, route in table["routes"].items()
        }
        for stage in ("pre", "post")
    )
    assert after.items() <= before.items()
    subnet = {"10.1.12.0/24": "connected", "10.1.12.255/32": "host"}
    own = {
        "srl1": {"10.1.12.1/32": "host", "2.2.2.2/32": "ospf", "172.16.2.0/24": "bgp"},
        "srl2": {"10.1.12.2/32": "host", "1.1.1.1/32": "ospf", "172.16.1.0/24": "bgp"},
    }
    assert {key: protocol for key, protocol in before.items() if key not in after} == {
        (device, "default", prefix): protocol
        for device, routes in own.items()
        for prefix, protocol in {**subnet, **routes}.items()
    }


def test_the_restored_capture_equals_pre_the_configuration_included(root):
    for name in ("ospf", "bgp", "routing", "interface", "config"):
        assert _section(root, "restored", name) == _section(root, "pre", name), name
    pre, restored = (_section(root, stage, "SOURCE") for stage in ("pre", "restored"))
    assert pre.pop("captured") != restored.pop("captured")
    assert pre == restored


def test_each_configuration_holds_the_replaced_values_the_note_names_and_no_ssh_key(root):
    """SOURCE.md counts them. A failure names the stage, the router, and line numbers only."""
    replaced = [
        "set / system tls profile clab-profile key <removed>",
        "set / system aaa authentication linuxadmin-user password <removed>",
        "set / system snmp access-group SNMPv2-RO-Community community-entry RO-Community community <removed>",
    ]
    for stage in STAGES:
        for device, node in _section(root, stage, "config").items():
            lines = node["running"].splitlines()
            assert len(lines) == 702 and lines.count("  <certificate body removed>") == 1, (stage, device)
            assert [line for line in lines if "<removed>" in line] == replaced, (stage, device)
            keys = [n for n, line in enumerate(lines, start=1) if re.search(r"ssh-(?:key|rsa|ed25519)", line)]
            assert keys == [], (stage, device)


def test_the_note_counts_the_config_texts_and_the_lines_that_differ_between_them(root):
    """What SOURCE.md says reading the configurations found, held to the configurations."""
    note = " ".join((root / RUN / "SOURCE.md").read_text(encoding="utf-8").split())
    texts = {
        (stage, device): node["running"].splitlines()
        for stage in STAGES
        for device, node in _section(root, stage, "config").items()
    }
    assert (len(texts), len({tuple(lines) for lines in texts.values()})) == (6, 3)
    assert "The six configurations are three texts of 702 lines each." in note
    first = texts["pre", "srl1"]
    far, after = (
        sum(a != b for a, b in zip(first, texts[name], strict=True))
        for name in (("pre", "srl2"), ("post", "srl1"))
    )
    assert far == 11 and "srl2's differs in the 11 lines that hold" in note
    assert after == 1 and "srl1's of `post` in the one line that disables the port" in note
    lists = sum(line.startswith("set / acl ") for line in first)
    assert f"{lists} of the {len(first)} lines are the access lists" in note


def test_live_md_says_how_long_a_router_took_to_read(root):
    took, pauses = [], []
    for stage in STAGES:
        read = _section(root, stage, "SOURCE")["captured"].values()
        moments = [[datetime.fromisoformat(when[edge]) for edge in ("start", "end")] for when in read]
        took += [(end - start).seconds for start, end in moments]
        pauses.append((moments[1][0] - moments[0][1]).seconds)
    assert pauses == [0, 0, 0]
    live = " ".join((root / "docs" / "LIVE.md").read_text(encoding="utf-8").split())
    assert (
        f"In the SR Linux captures of 2026-12-23 a router took {min(took)} to {max(took)} seconds, and the"
        " next one began in the second the first ended."
    ) in live


def test_the_files_beside_the_captures_hold_the_rules_and_lines_of_the_labs_folder(root):
    """Only comments were changed when the two were copied, and SOURCE.md says which. This changes when a
    next run's file is deliberately changed: the recorded copies stay as made."""
    recorded, upcoming = (
        [
            line
            for line in (root / folder / "expect-srlinux.txt").read_text(encoding="utf-8").splitlines()
            if line and line[0] != "#"
        ]
        for folder in (RUN, LAB)
    )
    assert recorded == upcoming and len(recorded) == 13 + 2 + 3
    rules = [
        yaml.safe_load((root / folder / "intent-srlinux.yaml").read_text(encoding="utf-8"))
        for folder in (RUN, LAB)
    ]
    assert rules[0] == rules[1]


def test_the_note_lists_the_findings_in_report_order(root):
    note = (root / RUN / "SOURCE.md").read_text(encoding="utf-8")
    assert re.findall(r"^\d+\. `(V_\w+)` (srl\d) `([^`]+)`: ", note, re.M) == FINDINGS


def test_the_note_gives_each_capture_time_and_the_change_and_the_undo_fall_between_captures(root):
    """SOURCE.json's times are UTC. The change and the undo are the run log's step lines, the same clock in
    Pacific time, eight hours behind, and srl1's own stamps. The log is not published, so the note is the
    record of both."""
    note = (root / RUN / "SOURCE.md").read_text(encoding="utf-8")
    captures, stamps = note[note.index("## When each router was read") :].split("| Capture |")[1:]
    ends = {}
    for stage in STAGES:
        source = _section(root, stage, "SOURCE")
        read = {device: (when["start"], when["end"]) for device, when in source["captured"].items()}
        assert list(read) == source["devices"] == ["srl1", "srl2"]
        flat = [moment for pair in read.values() for moment in pair]
        assert flat == sorted(flat) and all(re.fullmatch(r"2026-12-23T08:0\d:\d\d\+00:00", m) for m in flat)
        cells = " | ".join(f"{start[11:19]} to {end[11:19]}" for start, end in read.values())
        assert f"| `{stage}` | {cells} |" in captures
        ends[stage] = flat[0][11:19], flat[-1][11:19]
    last = {
        stage: re.search(rf"^\| `{stage}` \| ([\d:.]+) \| ([\d:.]+) \|$", stamps, re.M).groups()
        for stage in STAGES
    }
    assert len({srl2 for _, srl2 in last.values()}) == 1  # no command went to srl2
    change, undo = (
        "08" + re.search(rf"^\d\. 00(:\d\d:\d\d), {words}", note, re.M).group(1)
        for words in ("the one change", "the port was enabled again")
    )
    assert last["pre"][0] < ends["pre"][0]
    assert ends["pre"][1] < change < last["post"][0] < ends["post"][0]
    assert ends["post"][1] < undo < last["restored"][0] < ends["restored"][0]
