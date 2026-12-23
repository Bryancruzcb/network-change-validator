"""The live lab captures, sanitized, replayed offline.

fixtures/lab-2026-09-12, fixtures/lab-2026-09-18, fixtures/lab-2026-11-20,
fixtures/lab-2026-11-21, fixtures/lab-2026-12-19, fixtures/lab-2026-12-20, and
fixtures/lab-2026-12-22 hold real captures from a Cisco DevNet CML sandbox (see each SOURCE.md), and
some runs also hold a capture of the R1-R2 link. These tests pin what those runs showed, so an
adapter or policy change that would have missed the real change fails here first. They also pin the
findings of each run from 2026-11-21 on to the prediction file written before it, and each link
summary to the capture it was read from.
"""

from __future__ import annotations

import hashlib
import importlib.util
import itertools
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from datetime import datetime

import pytest
import yaml
from conftest import ROOT
from test_bgp_pcap import _frame, _pcap
from test_lab_scripts import _load_script

from ncv.cli import main
from ncv.intent import InterfaceRule, load_intent
from ncv.policy import evaluate
from ncv.snapshot import load_snapshot
from ncv.unchecked import ConfigChange, InterfaceChanges, NotChecked, not_checked, skipped_line


def _diff(root, tmp_path, run, before, after, intent, lab="lab-2026-09-12"):
    lab = root / "fixtures" / lab
    report = tmp_path / f"{run}-{before}-{after}"
    code = main(
        [
            "diff",
            str(lab / run / before),
            str(lab / run / after),
            "--intent",
            str(lab / intent),
            "--report",
            str(report),
        ]
    )
    findings = json.loads((report / "report.json").read_text(encoding="utf-8"))["findings"]
    return code, sorted((f["policy_id"], f["device"], f["path"]) for f in findings)


# What each 2026-09-12 change comparison (pre vs post) gave, sorted as _diff sorts them.
ROUTES_0912 = [
    ("V_ROUTE", "R1", "routing.vrfs.default.routes.1.1.1.0/24"),
    ("V_ROUTE", "R1", "routing.vrfs.default.routes.20.20.20.0/24"),
]
OSPF_0912 = [
    ("V_ADJ", "R1", "ospf.neighbors.2.2.2.2"),
    ("V_ADJ", "R2", "ospf.neighbors.1.1.1.1"),
    *ROUTES_0912,
]


def test_route_run_catches_the_shut_link(root, tmp_path):
    code, findings = _diff(root, tmp_path, "routes", "pre", "post", "intent-routes.yaml")
    assert code == 1
    assert findings == ROUTES_0912


@pytest.mark.parametrize("after", ["pre", "restored"])
def test_route_run_is_clean_without_the_change(root, tmp_path, after):
    code, findings = _diff(root, tmp_path, "routes", "pre", after, "intent-routes.yaml")
    assert code == 0
    assert findings == []


def test_ospf_run_catches_both_lost_adjacencies_and_routes(root, tmp_path):
    code, findings = _diff(root, tmp_path, "ospf", "pre", "post", "intent-ospf.yaml")
    assert code == 1
    assert findings == OSPF_0912


@pytest.mark.parametrize("after", ["pre", "restored"])
def test_ospf_run_is_clean_without_the_change(root, tmp_path, after):
    code, findings = _diff(root, tmp_path, "ospf", "pre", after, "intent-ospf.yaml")
    assert code == 0
    assert findings == []


def test_bgp_run_catches_both_lost_sessions_and_the_shutdown_line(root, tmp_path):
    code, findings = _diff(root, tmp_path, "bgp", "pre", "post", "intent-bgp.yaml", lab="lab-2026-09-18")
    assert code == 1
    assert findings == [
        ("V_ADJ", "R1", "bgp.neighbors.1.1.1.2"),
        ("V_ADJ", "R2", "bgp.neighbors.1.1.1.1"),
        ("V_DRIFT", "R1", "config.running.must_absent"),
    ]


@pytest.mark.parametrize("after", ["pre", "restored"])
def test_bgp_run_is_clean_without_the_change(root, tmp_path, after):
    code, findings = _diff(root, tmp_path, "bgp", "pre", after, "intent-bgp.yaml", lab="lab-2026-09-18")
    assert code == 0
    assert findings == []


HOLDTIMER = {"run": "bgp-holdtimer", "intent": "intent-bgp-holdtimer.yaml", "lab": "lab-2026-11-20"}


def test_holdtimer_run_catches_both_lost_sessions_and_nothing_else(root, tmp_path):
    """No rule names the ACL that caused it, so only the adjacency rules fire."""
    h = HOLDTIMER
    code, findings = _diff(root, tmp_path, h["run"], "pre", "post", h["intent"], lab=h["lab"])
    assert code == 1
    assert findings == [("V_ADJ", "R1", "bgp.neighbors.1.1.1.2"), ("V_ADJ", "R2", "bgp.neighbors.1.1.1.1")]


@pytest.mark.parametrize("after", ["pre", "restored"])
def test_holdtimer_run_is_clean_without_the_change(root, tmp_path, after):
    h = HOLDTIMER
    code, findings = _diff(root, tmp_path, h["run"], "pre", after, h["intent"], lab=h["lab"])
    assert code == 0
    assert findings == []


def test_holdtimer_post_capture_holds_the_acl_and_idle_sessions(root):
    """The change is in the captured config, and both sessions were captured Idle."""
    post = root / "fixtures" / "lab-2026-11-20" / "bgp-holdtimer" / "post"
    running = json.loads((post / "config.json").read_text(encoding="utf-8"))["R1"]["running"]
    assert " ip access-group NCV-BLOCK-BGP in" in running.splitlines()
    bgp = json.loads((post / "bgp.json").read_text(encoding="utf-8"))
    assert {dev: next(iter(rec["neighbors"].values()))["state"] for dev, rec in bgp.items()} == {
        "R1": "Idle",
        "R2": "Idle",
    }


def _bgp_pcap(root, monkeypatch):
    path = root / "scripts" / "lab" / "bgp_pcap.py"
    spec = importlib.util.spec_from_file_location("bgp_pcap", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "bgp_pcap", module)  # dataclasses looks the module up
    spec.loader.exec_module(module)
    return module


def _flow_data(bgp_pcap, pcap, flow):
    """The capture's first timestamp, and the segments with payload on one flow, given as
    (vlan, src, sport, dst, dport), in capture order."""
    frames = bgp_pcap.pcap_frames(pcap)
    segments = (bgp_pcap.tcp_segment(time, frame) for time, frame in frames)
    return frames[0][0], [
        s for s in segments if s and s.payload and (s.vlan, s.src, s.sport, s.dst, s.dport) == flow
    ]


def _sent_at(start, segments, when):
    """The one segment sent `when` seconds after `start`, to the summary's millisecond."""
    (segment,) = [s for s in segments if abs(s.time - start - when) < 0.0005]
    return segment


def _assert_resends_earlier_bytes(segments, resend):
    """A content check apart from the decoder's own: the resend carries the same bytes the flow
    sent earlier at those sequence numbers, rebuilt here from every earlier segment of the flow."""
    earlier: dict[int, int] = {}
    for segment in segments:
        if segment.time < resend.time:
            for offset, byte in enumerate(segment.payload):
                assert earlier.setdefault((segment.seq + offset) % 2**32, byte) == byte
    rebuilt = bytes(earlier[(resend.seq + offset) % 2**32] for offset in range(len(resend.payload)))
    assert resend.payload == rebuilt


def test_holdtimer_pcap_shows_r1s_hold_timer_expiring(root, monkeypatch):
    """The second 2026-11-20 run captured the R1-R2 link: R1, which stopped hearing R2, sent
    NOTIFICATION 4/0 at 13.314 s and retransmitted it at 21.190 s, since R2's ACKs were dropped
    too; R2 sent none; the reconnect after the ACL came off opened with a 9 s hold time on both
    sides. Each side's retransmissions are marked, the repacketized ones at 13.166, 13.668, and
    21.190 s included, and each of those three carries the same bytes its flow sent before."""
    pcap_dir = root / "fixtures" / "lab-2026-11-20" / "bgp-holdtimer-pcap"
    bgp_pcap = _bgp_pcap(root, monkeypatch)
    pcap = (pcap_dir / "link.pcap").read_bytes()
    lines = bgp_pcap.summarize(pcap)
    assert lines == (pcap_dir / "summary.txt").read_text(encoding="utf-8").splitlines()
    notifications = [line for line in lines if "NOTIFICATION" in line]
    assert [_at(line) for line in notifications] == [13.314, 21.190]
    assert all("  1.1.1.1:179 -> 1.1.1.2:63953  " in line for line in notifications)
    assert notifications[0].endswith("NOTIFICATION 4/0 Hold Timer Expired")
    assert notifications[1].endswith("NOTIFICATION 4/0 Hold Timer Expired  (retransmission)")
    marked = {
        flow: [_at(line) for line in lines if f"  {flow}  " in line and "(retransmission" in line]
        for flow in ("1.1.1.1:179 -> 1.1.1.2:63953", "1.1.1.2:63953 -> 1.1.1.1:179")
    }
    assert marked == {
        "1.1.1.1:179 -> 1.1.1.2:63953": [7.149, 9.154, 13.166, 21.190],
        "1.1.1.2:63953 -> 1.1.1.1:179": [7.650, 9.657, 13.668],
    }
    assert not any("(retransmission of " in line for line in lines)
    assert not any("(overlap" in line for line in lines)
    assert not any("(new FIN)" in line or "(FIN seen before)" in line for line in lines)
    assert not any(line.startswith("IPv4 fragments of ") for line in lines)
    assert not any("Cease" in line for line in lines)
    opens = sorted(line.split("  OPEN ")[-1] for line in lines if "  OPEN " in line)
    assert opens == ["AS 65001 hold 9 id 1.1.1.1", "AS 65002 hold 9 id 2.2.2.2"]
    r1 = (None, "1.1.1.1", 179, "1.1.1.2", 63953)
    r2 = (None, "1.1.1.2", 63953, "1.1.1.1", 179)
    for flow, when in ((r1, 13.166), (r2, 13.668), (r1, 21.190)):
        start, segments = _flow_data(bgp_pcap, pcap, flow)
        _assert_resends_earlier_bytes(segments, _sent_at(start, segments, when))


LAB_1121 = "lab-2026-11-21"

# What each 2026-11-21 change comparison (pre vs post) gave, sorted as _diff sorts them. Each run
# keeps its intent and its prediction beside its evidence, as intent-<run>.yaml and expect-<run>.txt.
RUNS_1121 = {
    "ospf-deadtimer": [
        ("V_ADJ", "R1", "ospf.neighbors.2.2.2.2"),
        ("V_ADJ", "R2", "ospf.neighbors.1.1.1.1"),
    ],
    "ibgp": [
        ("V_ADJ", "R1", "bgp.vrfs.default.neighbors.10.255.255.2"),
        ("V_ADJ", "R1", "ospf.neighbors.2.2.2.2"),
        ("V_ADJ", "R2", "bgp.vrfs.default.neighbors.10.255.255.1"),
        ("V_ADJ", "R2", "ospf.neighbors.1.1.1.1"),
        ("V_ROUTE", "R1", "routing.vrfs.default.routes.10.255.255.2/32"),
        ("V_ROUTE", "R1", "routing.vrfs.default.routes.172.16.2.0/24"),
        ("V_ROUTE", "R2", "routing.vrfs.default.routes.10.255.255.1/32"),
        ("V_ROUTE", "R2", "routing.vrfs.default.routes.172.16.1.0/24"),
    ],
    "bgp-vrf": [
        ("V_ADJ", "R1", "bgp.vrfs.NCV.neighbors.1.1.1.2"),
        ("V_ADJ", "R2", "bgp.vrfs.NCV.neighbors.1.1.1.1"),
        ("V_ROUTE", "R1", "routing.vrfs.NCV.routes.1.1.1.0/24"),
        ("V_ROUTE", "R1", "routing.vrfs.NCV.routes.172.16.102.0/24"),
        ("V_ROUTE", "R2", "routing.vrfs.NCV.routes.172.16.101.0/24"),
    ],
    "second-platform-iosv": [
        ("V_ADJ", "R1", "bgp.vrfs.default.neighbors.10.1.3.3"),
        ("V_ADJ", "R1", "ospf.neighbors.3.3.3.3"),
        ("V_ADJ", "R3", "bgp.vrfs.default.neighbors.10.1.3.1"),
        ("V_ADJ", "R3", "ospf.neighbors.1.1.1.1"),
        ("V_ROUTE", "R1", "routing.vrfs.default.routes.10.1.3.0/24"),
        ("V_ROUTE", "R1", "routing.vrfs.default.routes.172.16.3.0/24"),
        ("V_ROUTE", "R1", "routing.vrfs.default.routes.3.3.3.3/32"),
        ("V_ROUTE", "R3", "routing.vrfs.default.routes.1.1.1.0/24"),
        ("V_ROUTE", "R3", "routing.vrfs.default.routes.10.10.10.0/24"),
    ],
}
SECTIONS = ["SOURCE.json", "bgp.json", "config.json", "interface.json", "ospf.json", "routing.json"]


@pytest.mark.parametrize("run", RUNS_1121)
def test_each_2026_11_21_run_catches_exactly_its_recorded_findings(root, tmp_path, run):
    code, findings = _diff(root, tmp_path, run, "pre", "post", f"intent-{run}.yaml", lab=LAB_1121)
    assert code == 1
    assert findings == RUNS_1121[run]


@pytest.mark.parametrize("after", ["pre", "restored"])
@pytest.mark.parametrize("run", RUNS_1121)
def test_each_2026_11_21_run_is_clean_without_the_change(root, tmp_path, run, after):
    """pre vs pre is the no-change check: the pre capture compared with itself, so 0 findings
    shows that capture met every rule. pre vs restored shows the restored capture met them too."""
    code, findings = _diff(root, tmp_path, run, "pre", after, f"intent-{run}.yaml", lab=LAB_1121)
    assert code == 0
    assert findings == []


@pytest.mark.parametrize("run", RUNS_1121)
def test_each_2026_11_21_runs_findings_are_the_ones_its_expect_file_predicted(root, run):
    """The expect file was written and merged before the run. The recorded findings above must be
    exactly its findings, so the prediction and the evidence cannot drift apart."""
    check = _load_script(root, "check_findings.py")
    path = root / "fixtures" / LAB_1121 / f"expect-{run}.txt"
    predicted = check.parse_expected(path.read_text(encoding="utf-8"), path.name)
    assert len(set(RUNS_1121[run])) == len(RUNS_1121[run])
    assert predicted == frozenset(RUNS_1121[run])


def _capture(root, run, capture, section, lab=LAB_1121):
    path = root / "fixtures" / lab / run / capture / f"{section}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _running(root, run, capture, device="R1", lab=LAB_1121):
    return _capture(root, run, capture, "config", lab)[device]["running"].splitlines()


def _block(lines, header):
    """One config block: its header line up to the next '!' line."""
    start = lines.index(header)
    return lines[start : lines.index("!", start)]


def _routes(routing):
    return {
        (dev, vrf, prefix): route["protocol"]
        for dev, rec in routing.items()
        for vrf, table in rec["vrfs"].items()
        for prefix, route in table["routes"].items()
    }


def _lost_routes(root, run, lab=LAB_1121):
    """Routes in pre that are gone from post, with their pre protocol; post gained or changed none."""
    pre, post = (_routes(_capture(root, run, capture, "routing", lab)) for capture in ("pre", "post"))
    assert post.items() <= pre.items()
    return {key: protocol for key, protocol in pre.items() if key not in post}


def _oper_status(root, run, capture, interface, lab=LAB_1121):
    interfaces = _capture(root, run, capture, "interface", lab)
    return {
        dev: rec["interfaces"][interface]["oper_status"]
        for dev, rec in interfaces.items()
        if interface in rec["interfaces"]
    }


BLOCK_OSPF_ACL = [
    "ip access-list extended NCV-BLOCK-OSPF",
    " 10 deny ospf host 1.1.1.2 any",
    " 20 permit ip any any",
]


def _holds_the_ospf_acl(root, run):
    pre, post = _running(root, run, "pre"), _running(root, run, "post")
    assert " ip access-group NCV-BLOCK-OSPF in" in _block(post, "interface Ethernet0/1")
    start = post.index(BLOCK_OSPF_ACL[0])
    assert post[start : start + 3] == BLOCK_OSPF_ACL
    assert not any("NCV-BLOCK-OSPF" in line for line in pre)


def test_ospf_deadtimer_post_capture_holds_the_acl_and_the_one_sided_adjacency(root):
    """R1's post config binds NCV-BLOCK-OSPF inbound on Ethernet0/1, and pre has no such ACL. In
    post R1 lists no OSPF neighbor while R2 still holds 1.1.1.1, in init. Ethernet0/1 stayed up on
    both routers, and no route changed, which is why there is no route finding."""
    run = "ospf-deadtimer"
    _holds_the_ospf_acl(root, run)
    assert _capture(root, run, "post", "ospf") == {
        "R1": {"neighbors": {}},
        "R2": {"neighbors": {"1.1.1.1": {"state": "init", "interface": "Ethernet0/1"}}},
    }
    assert _oper_status(root, run, "post", "Ethernet0/1") == {"R1": "up", "R2": "up"}
    assert _lost_routes(root, run) == {}


def test_ibgp_post_capture_holds_idle_sessions_and_the_missing_loopback_routes(root):
    """The same ACL as the dead-timer run, the same one-sided OSPF state, both iBGP sessions captured
    Idle, and each router missing the peer's Loopback0 /32 (learned by OSPF in pre) and Loopback1
    /24 (learned by BGP in pre). Nothing else in the routing tables changed."""
    run = "ibgp"
    _holds_the_ospf_acl(root, run)
    assert _capture(root, run, "post", "ospf") == {
        "R1": {"neighbors": {}},
        "R2": {"neighbors": {"1.1.1.1": {"state": "init", "interface": "Ethernet0/1"}}},
    }
    assert _capture(root, run, "post", "bgp") == {
        "R1": {"vrfs": {"default": {"neighbors": {"10.255.255.2": {"state": "Idle", "remote_as": 65010}}}}},
        "R2": {"vrfs": {"default": {"neighbors": {"10.255.255.1": {"state": "Idle", "remote_as": 65010}}}}},
    }
    assert _lost_routes(root, run) == {
        ("R1", "default", "10.255.255.2/32"): "ospf",
        ("R1", "default", "172.16.2.0/24"): "bgp",
        ("R2", "default", "10.255.255.1/32"): "ospf",
        ("R2", "default", "172.16.1.0/24"): "bgp",
    }


def test_bgp_vrf_post_capture_holds_the_vrf_session_down_and_the_global_one_up(root):
    """BGP is keyed by VRF in a real capture: each router has a vrf NCV and a default neighbor at
    the same address. In post the NCV neighbor is Idle on R1 and Active on R2, the default
    neighbor is still Established on both, R1's Ethernet0/1.100 is shut and down while R2's is
    up, and only vrf NCV routes are missing."""
    run = "bgp-vrf"
    pre = _capture(root, run, "pre", "bgp")
    assert {dev: sorted(rec["vrfs"]) for dev, rec in pre.items()} == {
        "R1": ["NCV", "default"],
        "R2": ["NCV", "default"],
    }
    assert {
        (dev, vrf): neighbor["state"]
        for dev, rec in pre.items()
        for vrf, table in rec["vrfs"].items()
        for neighbor in table["neighbors"].values()
    } == dict.fromkeys([("R1", "NCV"), ("R1", "default"), ("R2", "NCV"), ("R2", "default")], "Established")
    assert _capture(root, run, "post", "bgp") == {
        "R1": {
            "vrfs": {
                "NCV": {"neighbors": {"1.1.1.2": {"state": "Idle", "remote_as": 65002}}},
                "default": {"neighbors": {"1.1.1.2": {"state": "Established", "remote_as": 65002}}},
            }
        },
        "R2": {
            "vrfs": {
                "NCV": {"neighbors": {"1.1.1.1": {"state": "Active", "remote_as": 65001}}},
                "default": {"neighbors": {"1.1.1.1": {"state": "Established", "remote_as": 65001}}},
            }
        },
    }
    assert " shutdown" in _block(_running(root, run, "post"), "interface Ethernet0/1.100")
    assert " shutdown" not in _block(_running(root, run, "pre"), "interface Ethernet0/1.100")
    assert _oper_status(root, run, "pre", "Ethernet0/1.100") == {"R1": "up", "R2": "up"}
    assert _oper_status(root, run, "post", "Ethernet0/1.100") == {"R1": "down", "R2": "up"}
    assert _oper_status(root, run, "post", "Ethernet0/1") == {"R1": "up", "R2": "up"}
    assert _lost_routes(root, run) == {
        ("R1", "NCV", "1.1.1.0/24"): "connected",
        ("R1", "NCV", "1.1.1.1/32"): "local",
        ("R1", "NCV", "172.16.102.0/24"): "bgp",
        ("R2", "NCV", "172.16.101.0/24"): "bgp",
    }


def test_second_platform_post_capture_holds_r3_and_the_shut_link(root):
    """R3, the IOSv router, is in every section file of every capture, and its config records
    'version 15.9' where R1's records 'version 17.15'. In post R1's Ethernet0/3 is shut and down,
    but R3's GigabitEthernet0/0 stayed up and R3 kept its connected 10.1.3.0/24: that is why there
    are nine findings and not ten. R2 kept its own OSPF and BGP neighbors but lost three routes it
    had learned through R1, with no finding, because the intent does not list R2."""
    run = "second-platform-iosv"
    for capture in ("pre", "post", "restored"):
        assert _capture(root, run, capture, "SOURCE")["devices"] == ["R1", "R2", "R3"]
        for section in ("ospf", "bgp", "routing", "interface", "config"):
            assert sorted(_capture(root, run, capture, section)) == ["R1", "R2", "R3"], (capture, section)
    assert "version 15.9" in _running(root, run, "post", "R3")
    assert "version 17.15" in _running(root, run, "post", "R1")
    assert " shutdown" in _block(_running(root, run, "post"), "interface Ethernet0/3")
    assert " shutdown" not in _block(_running(root, run, "pre"), "interface Ethernet0/3")
    assert _oper_status(root, run, "pre", "Ethernet0/3")["R1"] == "up"
    assert _oper_status(root, run, "post", "Ethernet0/3")["R1"] == "down"
    assert _oper_status(root, run, "post", "GigabitEthernet0/0")["R3"] == "up"
    routing = _capture(root, run, "post", "routing")
    assert routing["R3"]["vrfs"]["default"]["routes"]["10.1.3.0/24"] == {"protocol": "connected"}
    for section in ("ospf", "bgp"):
        assert _capture(root, run, "post", section)["R2"] == _capture(root, run, "pre", section)["R2"]
    lost = _lost_routes(root, run)
    assert {key: protocol for key, protocol in lost.items() if key[0] == "R2"} == {
        ("R2", "default", "10.1.3.0/24"): "ospf",
        ("R2", "default", "3.3.3.3/32"): "ospf",
        ("R2", "default", "172.16.3.0/24"): "bgp",
    }


LAB_1219 = "lab-2026-12-19"
RUN_1219 = "second-platform-cat8000v"
INTENT_1219 = "intent-second-platform-cat8000v.yaml"

# What the 2026-12-19 change comparison (pre vs post) gave, sorted as _diff sorts them. The run keeps
# its intent and its prediction beside its evidence, as intent-<run>.yaml and expect-<run>.txt.
FINDINGS_1219 = [
    ("V_ADJ", "R1", "bgp.vrfs.default.neighbors.10.1.3.3"),
    ("V_ADJ", "R1", "ospf.interfaces.Ethernet0/3.neighbors.3.3.3.3"),
    ("V_ADJ", "R3", "bgp.vrfs.default.neighbors.10.1.3.1"),
    ("V_ADJ", "R3", "ospf.interfaces.GigabitEthernet1.neighbors.1.1.1.1"),
    ("V_ROUTE", "R1", "routing.vrfs.default.routes.10.1.3.0/24"),
    ("V_ROUTE", "R1", "routing.vrfs.default.routes.172.16.3.0/24"),
    ("V_ROUTE", "R1", "routing.vrfs.default.routes.3.3.3.3/32"),
    ("V_ROUTE", "R3", "routing.vrfs.default.routes.1.1.1.0/24"),
    ("V_ROUTE", "R3", "routing.vrfs.default.routes.10.10.10.0/24"),
]


def test_the_2026_12_19_run_catches_exactly_its_recorded_findings(root, tmp_path):
    code, findings = _diff(root, tmp_path, RUN_1219, "pre", "post", INTENT_1219, lab=LAB_1219)
    assert code == 1
    assert findings == FINDINGS_1219


@pytest.mark.parametrize("after", ["pre", "restored"])
def test_the_2026_12_19_run_is_clean_without_the_change(root, tmp_path, after):
    """pre vs pre is the no-change check: the first pre capture of a Catalyst 8000V met every rule
    of the intent written before it, so none needed correcting."""
    code, findings = _diff(root, tmp_path, RUN_1219, "pre", after, INTENT_1219, lab=LAB_1219)
    assert code == 0
    assert findings == []


def test_the_2026_12_19_runs_findings_are_the_ones_its_expect_file_predicted(root):
    """The expect file was merged (PR #16, its OSPF lines in PR #25) before the run, and copied
    beside the evidence unchanged. The recorded findings must be exactly its findings."""
    check = _load_script(root, "check_findings.py")
    path = root / "fixtures" / LAB_1219 / f"expect-{RUN_1219}.txt"
    predicted = check.parse_expected(path.read_text(encoding="utf-8"), path.name)
    assert len(set(FINDINGS_1219)) == len(FINDINGS_1219)
    assert predicted == frozenset(FINDINGS_1219)


LAB_1220 = "lab-2026-12-20"
NEXT_V_OPER = ("V_OPER", "R1", "interface.Ethernet0/3.oper_status")

# What the 2026-12-20 change comparison (pre vs post) gave, sorted as _diff sorts them: the nine of
# 2026-12-19 and R1's V_OPER. The run is the 2026-12-19 run a day later, with one line more in its
# intent, and it keeps that intent and its prediction beside its evidence too.
FINDINGS_1220 = sorted([*FINDINGS_1219, NEXT_V_OPER])
LAB_1222 = "lab-2026-12-22"
CAT8000V_DAYS = [pytest.param(lab, id=lab.removeprefix("lab-")) for lab in (LAB_1219, LAB_1220, LAB_1222)]


def test_the_2026_12_20_run_catches_exactly_its_recorded_findings(root, tmp_path):
    code, findings = _diff(root, tmp_path, RUN_1219, "pre", "post", INTENT_1219, lab=LAB_1220)
    assert code == 1
    assert findings == FINDINGS_1220
    assert len(findings) == 10


@pytest.mark.parametrize("after", ["pre", "restored"])
def test_the_2026_12_20_run_is_clean_without_the_change(root, tmp_path, after):
    """pre vs pre is the no-change check: the pre capture met every rule, the status rule too."""
    code, findings = _diff(root, tmp_path, RUN_1219, "pre", after, INTENT_1219, lab=LAB_1220)
    assert code == 0
    assert findings == []


def test_the_2026_12_20_runs_findings_are_the_ones_its_expect_file_predicted(root):
    """The expect file was merged (PR #32) before the run and copied beside the evidence with its
    findings unchanged. The recorded findings must be exactly its ten."""
    check = _load_script(root, "check_findings.py")
    path = root / "fixtures" / LAB_1220 / f"expect-{RUN_1219}.txt"
    predicted = check.parse_expected(path.read_text(encoding="utf-8"), path.name)
    assert len(set(FINDINGS_1220)) == len(FINDINGS_1220)
    assert predicted == frozenset(FINDINGS_1220)


# The ten findings of the published 2026-12-20 report, in report order, as the run's log and its
# own report.json gave them: (policy, device, path, before, after).
REPORT_1220 = [
    ("V_ADJ", "R1", "ospf.interfaces.Ethernet0/3.neighbors.3.3.3.3", {"state": "full"}, None),
    ("V_ADJ", "R3", "ospf.interfaces.GigabitEthernet1.neighbors.1.1.1.1", {"state": "full"}, None),
    (
        "V_ADJ",
        "R1",
        "bgp.vrfs.default.neighbors.10.1.3.3",
        {"state": "Established", "remote_as": 65003},
        {"state": "Idle", "remote_as": 65003},
    ),
    (
        "V_ADJ",
        "R3",
        "bgp.vrfs.default.neighbors.10.1.3.1",
        {"state": "Established", "remote_as": 65001},
        {"state": "Idle", "remote_as": 65001},
    ),
    ("V_ROUTE", "R1", "routing.vrfs.default.routes.10.1.3.0/24", "connected", None),
    ("V_ROUTE", "R1", "routing.vrfs.default.routes.3.3.3.3/32", "ospf", None),
    ("V_ROUTE", "R1", "routing.vrfs.default.routes.172.16.3.0/24", "bgp", None),
    ("V_ROUTE", "R3", "routing.vrfs.default.routes.1.1.1.0/24", "ospf", None),
    ("V_ROUTE", "R3", "routing.vrfs.default.routes.10.10.10.0/24", "bgp", None),
    ("V_OPER", "R1", "interface.Ethernet0/3.oper_status", "up", "down"),
]


def test_the_published_2026_12_20_report_holds_the_ten_findings_and_notes_the_run_gave(root):
    """fixtures/lab-2026-12-20/SOURCE.md lists the run's findings in report order with their
    before and after values, and its notes. The published report must say the same. Its first
    nine findings are the 2026-12-19 report's, in the same order."""
    artifacts = root / "docs" / "artifacts"
    payload = json.loads((artifacts / f"{LAB_1220}-{RUN_1219}-post.json").read_text(encoding="utf-8"))
    rows = [(f["policy_id"], f["device"], f["path"], f["before"], f["after"]) for f in payload["findings"]]
    assert rows == REPORT_1220
    assert payload["finding_count"] == 10
    assert payload["by_policy"] == {"V_ADJ": 4, "V_ROUTE": 5, "V_OPER": 1}
    assert payload["not_checked"] == {
        "devices": ["R2"],
        "config_lines": {"R1": {"added": 1, "removed": 0}, "R3": {"added": 0, "removed": 0}},
        "interface_status": {"R1": {}, "R3": {}},
        "interface_status_unreported": {"R1": 0, "R3": 0},
        "not_compared": {"config_lines": {}, "interface_status": {}},
    }
    earlier = json.loads((artifacts / f"{LAB_1219}-{RUN_1219}-post.json").read_text(encoding="utf-8"))
    assert payload["findings"][:9] == earlier["findings"]


def test_the_2026_12_20_intent_is_the_one_in_scripts_lab_and_the_2026_12_19_one_plus_r1s_status(root):
    """The run read scripts/lab/intent-second-platform-cat8000v.yaml, and its copy beside the
    evidence holds the same rules: only header comments differ. That intent is the 2026-12-19
    run's with one line added, `oper_status: up` on R1's Ethernet0/3 rule. The two expect files
    predict the same ten findings."""
    recorded = root / "fixtures" / LAB_1220 / INTENT_1219
    assert yaml.safe_load(recorded.read_text(encoding="utf-8")) == yaml.safe_load(
        (root / "scripts" / "lab" / INTENT_1219).read_text(encoding="utf-8")
    )
    earlier = yaml.safe_load((root / "fixtures" / LAB_1219 / INTENT_1219).read_text(encoding="utf-8"))
    later = yaml.safe_load(recorded.read_text(encoding="utf-8"))
    r1_rule = later["interfaces"][0]
    assert (r1_rule["device"], r1_rule["name"], r1_rule.pop("oper_status")) == ("R1", "Ethernet0/3", "up")
    assert later == earlier
    check = _load_script(root, "check_findings.py")
    predictions = [
        check.parse_expected(path.read_text(encoding="utf-8"), path.name)
        for path in (
            root / "fixtures" / LAB_1220 / f"expect-{RUN_1219}.txt",
            root / "scripts" / "lab" / f"expect-{RUN_1219}.txt",
        )
    ]
    assert predictions[0] == predictions[1] == frozenset(FINDINGS_1220)


@pytest.mark.parametrize("capture", ["pre", "post", "restored"])
def test_the_2026_12_20_captures_hold_the_2026_12_19_data_but_for_each_configs_stamp_line(root, capture):
    """The README and SOURCE.md say so: the run is the 2026-12-19 run a day later. SOURCE.json and
    the ospf, bgp, routing, and interface files are equal as parsed JSON, so a CRLF checkout cannot
    matter. Each of the nine running-configs differs in exactly one line, its `! Last configuration
    change at` stamp, at the same place."""
    stamp = "! Last configuration change at "
    for section in ("SOURCE", "ospf", "bgp", "routing", "interface"):
        earlier, later = (_capture(root, RUN_1219, capture, section, lab) for lab in (LAB_1219, LAB_1220))
        assert later == earlier, section
    earlier, later = (_capture(root, RUN_1219, capture, "config", lab) for lab in (LAB_1219, LAB_1220))
    assert list(later) == list(earlier) == ["R1", "R2", "R3"]
    for device in later:
        assert list(later[device]) == list(earlier[device]) == ["running"], device
        old, new = (record[device]["running"].splitlines() for record in (earlier, later))
        assert len(new) == len(old), device
        differing = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
        assert len(differing) == 1, device
        assert all(line.startswith(stamp) for line in differing[0]), device
        assert "Dec 21 2026" in differing[0][1] and "Dec 20 2026" in differing[0][0], device


def _note_1220(root):
    """fixtures/lab-2026-12-20/SOURCE.md as one line, so a sentence is found however it wraps."""
    return " ".join((root / "fixtures" / LAB_1220 / "SOURCE.md").read_text(encoding="utf-8").split())


# SHA-256 of the report.json the 2026-12-20 run wrote on the collector. The file is not published.
RUN_REPORT_1220 = "62c202ad863c6858fa5a7e96e963240590719b2780794edcb5d7508ec2fa4b23"


def test_the_published_2026_12_20_json_without_why_parts_is_the_one_the_run_wrote(root):
    """fixtures/lab-2026-12-20/SOURCE.md says so. The hash covers every other key, `ncv_version`
    among them, so a new version, another added key, or a changed wording fails here. The run's own
    file cannot change, so do not put a new hash here. Change the sentence in SOURCE.md to name the
    last commit at which the two were the same, and then take this test out."""
    published = root / "docs" / "artifacts" / f"{LAB_1220}-{RUN_1219}-post.json"
    payload = json.loads(published.read_text(encoding="utf-8"))
    assert [finding.pop("why_parts") != [] for finding in payload["findings"]] == [True] * 10
    text = json.dumps(payload, indent=2) + "\n"  # as ncv.report.report_texts writes it
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == RUN_REPORT_1220
    assert "`why_parts`; without it the two are still byte for byte the same" in _note_1220(root)


def test_the_2026_12_20_note_gives_the_stamp_each_config_holds(root):
    """The nine stamp lines are all these captures hold that the 2026-12-19 ones do not, and
    SOURCE.md gives each one's time. The times are read here from the published configs, so the
    note cannot drift from them. R2's and R3's are the same in all three captures. The routers'
    clocks run on UTC, eight hours ahead of the collector's Pacific time in December."""
    stamp = re.compile(r"! Last configuration change at (\d\d:\d\d:\d\d) UTC Mon Dec 21 2026")
    captures = ("pre", "post", "restored")
    times = {
        (device, capture): [
            match.group(1)
            for line in _running(root, RUN_1219, capture, device, LAB_1220)
            if (match := stamp.fullmatch(line))
        ]
        for device in ("R1", "R2", "R3")
        for capture in captures
    }
    assert all(len(found) == 1 for found in times.values()), times
    r1, r2, r3 = ([times[device, capture][0] for capture in captures] for device in ("R1", "R2", "R3"))
    assert len(set(r1)) == 3 and len(set(r2)) == 1 and len(set(r3)) == 1
    note = _note_1220(root)
    assert (
        f"The stamps here read Mon Dec 21 2026, UTC: R3 {r3[0]} in all three captures, R2 {r2[0]} in all"
        f" three, and R1 {r1[0]} in `pre`, {r1[1]} in `post`, and {r1[2]} in `restored`."
    ) in note
    pacific = f"{(int(r3[0][:2]) - 8) % 24:02d}{r3[0][2:]}"
    assert f"R3's config stamp reads {r3[0]} UTC, which is {pacific} PT." in note


def test_the_2026_12_20_note_lists_the_published_reports_findings_in_report_order(root):
    """SOURCE.md numbers the ten findings by hand. Each numbered line must name the policy, the
    device, and the path of the published report's finding at that place."""
    note = _note_1220(root)
    places = [
        note.find(f"{number}. `{policy}` {device} `{path}`: ")
        for number, (policy, device, path, _, _) in enumerate(REPORT_1220, 1)
    ]
    assert -1 not in places and places == sorted(places), places
    assert "11. `V_" not in note


@pytest.mark.parametrize("lab", CAT8000V_DAYS)
def test_cat8000v_post_capture_holds_r3_and_the_shut_link(root, lab):
    """R3, the Catalyst 8000V, is in every section file of every capture, and its config records
    'version 17.15' as R1's does, with the serial removed from its license line. In post R1's
    Ethernet0/3 is shut and down, but R3's GigabitEthernet1 stayed up and R3 kept its connected
    10.1.3.0/24, so no finding names that route: nine findings on 2026-12-19, ten on 2026-12-20 and
    on 2026-12-22, not one more. Every capture stores OSPF by interface. Both BGP ends read Idle in
    post; that is what these captures read, and it shows no trait of the image. R2 kept its own OSPF
    and BGP neighbors but lost three routes, with no finding, because the intent does not list R2."""
    run = RUN_1219
    for capture in ("pre", "post", "restored"):
        assert _capture(root, run, capture, "SOURCE", lab)["devices"] == ["R1", "R2", "R3"]
        for section in ("ospf", "bgp", "routing", "interface", "config"):
            devices = sorted(_capture(root, run, capture, section, lab))
            assert devices == ["R1", "R2", "R3"], (capture, section)
        for device, node in _capture(root, run, capture, "ospf", lab).items():
            assert "interfaces" in node and "neighbors" not in node, (capture, device)
    r3 = _running(root, run, "post", "R3", lab)
    assert "version 17.15" in r3
    assert "license udi pid C8000V sn <removed>" in r3
    assert "version 17.15" in _running(root, run, "post", "R1", lab)
    for capture in ("pre", "post", "restored"):
        shut = " shutdown" in _block(_running(root, run, capture, lab=lab), "interface Ethernet0/3")
        assert shut == (capture == "post"), capture
    assert _oper_status(root, run, "pre", "Ethernet0/3", lab)["R1"] == "up"
    assert _oper_status(root, run, "post", "Ethernet0/3", lab)["R1"] == "down"
    assert _oper_status(root, run, "post", "GigabitEthernet1", lab)["R3"] == "up"
    routing = _capture(root, run, "post", "routing", lab)
    assert routing["R3"]["vrfs"]["default"]["routes"]["10.1.3.0/24"] == {"protocol": "connected"}
    for section in ("ospf", "bgp"):
        pre, post = (_capture(root, run, capture, section, lab)["R2"] for capture in ("pre", "post"))
        assert post == pre, section
    assert _lost_routes(root, run, lab) == {
        ("R1", "default", "10.1.3.0/24"): "connected",
        ("R1", "default", "10.1.3.1/32"): "local",
        ("R1", "default", "172.16.3.0/24"): "bgp",
        ("R1", "default", "3.3.3.3/32"): "ospf",
        ("R2", "default", "10.1.3.0/24"): "ospf",
        ("R2", "default", "172.16.3.0/24"): "bgp",
        ("R2", "default", "3.3.3.3/32"): "ospf",
        ("R3", "default", "1.1.1.0/24"): "ospf",
        ("R3", "default", "10.10.10.0/24"): "bgp",
        ("R3", "default", "20.20.20.0/24"): "bgp",
    }
    full = {"state": "full"}
    assert _capture(root, run, "post", "ospf", lab) == {
        "R1": {"interfaces": {"Ethernet0/1": {"neighbors": {"2.2.2.2": full}}}},
        "R2": {"interfaces": {"Ethernet0/1": {"neighbors": {"1.1.1.1": full}}}},
        "R3": {"interfaces": {}},
    }
    assert _capture(root, run, "post", "bgp", lab) == {
        "R1": {
            "vrfs": {
                "default": {
                    "neighbors": {
                        "10.1.3.3": {"state": "Idle", "remote_as": 65003},
                        "1.1.1.2": {"state": "Established", "remote_as": 65002},
                    }
                }
            }
        },
        "R2": {"vrfs": {"default": {"neighbors": {"1.1.1.1": {"state": "Established", "remote_as": 65001}}}}},
        "R3": {"vrfs": {"default": {"neighbors": {"10.1.3.1": {"state": "Idle", "remote_as": 65001}}}}},
    }


# The session of 2026-12-22: three runs, and one pair of captures that is no run.
RUNS_1222 = {
    "admin-state": [
        ("V_OPER", "R1", "interface.Ethernet0/1.oper_status"),
        ("V_OPER", "R1", "interface.Tunnel100.oper_status"),
        ("V_ROUTE", "R1", "routing.vrfs.default.routes.1.1.1.0/24"),
    ],
    RUN_1219: FINDINGS_1220,
    "link-stop": [
        f for f in FINDINGS_1219 if f != ("V_ROUTE", "R1", "routing.vrfs.default.routes.10.1.3.0/24")
    ],
}
STAGES_1222 = [
    pytest.param(run, after, id=f"{run}-{after}")
    for run in RUNS_1222
    for after in ("pre", "restored")
    if (run, after) != ("link-stop", "restored")
]


@pytest.mark.parametrize("run", RUNS_1222)
def test_each_2026_12_22_run_gives_its_findings_reasons_and_notes_as_predicted(root, tmp_path, capsys, run):
    """check_findings.py is the run scripts' own check, and it reads the prediction beside the evidence:
    findings, notes, and, for admin-state, two reasons word for word."""
    code, findings = _diff(root, tmp_path, run, "pre", "post", f"intent-{run}.yaml", lab=LAB_1222)
    assert (code, findings) == (1, RUNS_1222[run])
    report = tmp_path / f"{run}-pre-post" / "report.json"
    expect = root / "fixtures" / LAB_1222 / f"expect-{run}.txt"
    capsys.readouterr()
    assert _load_script(root, "check_findings.py").main(["check_findings.py", str(report), str(expect)]) == 0
    notes = {"admin-state": "1 note", RUN_1219: "2 notes", "link-stop": "1 note"}[run]
    said = [f"{len(findings)} findings and {notes}, as {expect} predicts"]
    if run == "admin-state":
        said.append("2 reasons, word for word as predicted")
    assert capsys.readouterr().out.splitlines() == said


def test_the_admin_state_runs_restored_capture_equals_its_pre_outside_the_config_text(root):
    """The README says so of every restored capture from 2026-11-21 on. The second-platform run's is held
    to it above."""
    _assert_restored_equals_pre_outside_the_config_text(root, LAB_1222, "admin-state")


@pytest.mark.parametrize("run", ["admin-state", "link-stop"])
def test_the_2026_12_22_note_lists_each_new_runs_findings_in_report_order(root, run):
    """SOURCE.md numbers them by hand under each run's heading. The second-platform run's ten are those of
    2026-12-20, which its section names instead."""
    note = (root / "fixtures" / LAB_1222 / "SOURCE.md").read_text(encoding="utf-8")
    section = note[note.index(f"(`{run}/`), 23:") :].split("\n## ")[0]
    listed = re.findall(r"^\d+\. `(V_\w+)` (R\d) `([^`]+)`: ", section, re.M)
    report = root / "docs" / "artifacts" / f"lab-2026-12-22-{run}-post.json"
    findings = json.loads(report.read_text(encoding="utf-8"))["findings"]
    assert listed == [(f["policy_id"], f["device"], f["path"]) for f in findings]


def test_the_2026_12_22_files_beside_the_evidence_hold_the_rules_and_lines_of_scripts_lab(root):
    """What each header says: only the header changed when the files were copied. This changes when a next
    run's file is deliberately changed; the recorded copies stay as made."""
    recorded, upcoming = root / "fixtures" / LAB_1222, root / "scripts" / "lab"
    for run in RUNS_1222:
        lines = [
            [line for line in path.read_text(encoding="utf-8").splitlines() if line and line[0] != "#"]
            for path in (recorded / f"expect-{run}.txt", upcoming / f"expect-{run}.txt")
        ]
        assert lines[0] == lines[1] != [], run
    rules = [
        yaml.safe_load(path.read_text(encoding="utf-8"))
        for path in (upcoming / INTENT_1219, recorded / INTENT_1219, recorded / "intent-link-stop.yaml")
    ]
    assert rules[0] == rules[1] == rules[2]


@pytest.mark.parametrize("capture", ["pre", "post", "restored"])
def test_the_2026_12_22_second_platform_data_is_2026_12_20s_but_for_r3s_management_link(root, capture):
    """SOURCE.md says so: equal OSPF and BGP files, three routes more in R3's vrf NCV-MGMT, and an
    interface file that differs by `enabled` and by GigabitEthernet2, which was shut and is up now."""
    before, now = (
        {
            section: _capture(root, RUN_1219, capture, section, lab)
            for section in ("ospf", "bgp", "routing", "interface")
        }
        for lab in (LAB_1220, LAB_1222)
    )
    assert now["routing"]["R3"]["vrfs"].pop("NCV-MGMT") == {
        "routes": {
            "0.0.0.0/0": {"protocol": "static"},
            "10.10.20.0/24": {"protocol": "connected"},
            "10.10.20.190/32": {"protocol": "local"},
        }
    }
    for node in now["interface"].values():
        for record in node["interfaces"].values():
            assert record.pop("enabled") is (record["oper_status"] == "up")
    management = now["interface"]["R3"]["interfaces"]["GigabitEthernet2"]
    assert management["oper_status"] == "up"
    management["oper_status"] = "down"
    assert now == before


@pytest.mark.parametrize("run,after", STAGES_1222)
def test_each_2026_12_22_run_is_clean_without_the_change(root, tmp_path, run, after):
    assert _diff(root, tmp_path, run, "pre", after, f"intent-{run}.yaml", lab=LAB_1222) == (0, [])


def test_r3_gave_the_same_data_over_ssh_as_over_the_console(root, tmp_path, capsys):
    """Two captures of one router with nothing changed between them. SOURCE.json tells them apart: the
    testbed each went through, and the times."""
    folder = root / "fixtures" / LAB_1222 / "r3-ssh"
    compare = _load_script(root, "compare_captures.py")
    assert compare.main(["compare_captures.py", str(folder / "console"), str(folder / "ssh")]) == 0
    assert capsys.readouterr().out.rstrip().endswith("hold the same data")
    for section in ("ospf", "bgp", "routing", "interface", "config"):
        console, ssh = (_capture(root, "r3-ssh", path, section, LAB_1222) for path in ("console", "ssh"))
        assert ssh == console and list(ssh) == ["R3"], section
    assert _diff(root, tmp_path, "r3-ssh", "console", "ssh", "intent-r3-ssh.yaml", lab=LAB_1222) == (0, [])
    sources = [_capture(root, "r3-ssh", path, "SOURCE", LAB_1222) for path in ("console", "ssh")]
    assert [source["testbed"] for source in sources] == ["testbeds/r3-console.yaml", "testbeds/r3-ssh.yaml"]


def test_both_ends_of_the_stopped_link_read_up_and_no_config_changed(root):
    """No router got a command, so every config is the same, its stamp included. R1 and R3 kept their
    interface and the link's own route, and lost only what they had learned over it."""
    pre, post = (_capture(root, "link-stop", stage, "config", LAB_1222) for stage in ("pre", "post"))
    assert post == pre
    records = _capture(root, "link-stop", "post", "interface", LAB_1222)
    for device, name in (("R1", "Ethernet0/3"), ("R3", "GigabitEthernet1")):
        assert records[device]["interfaces"][name] == {
            "oper_status": "up",
            "enabled": True,
            "in_errors": 0,
            "crc": 0,
        }
    assert _capture(root, "link-stop", "pre", "interface", LAB_1222) == records
    assert _lost_routes(root, "link-stop", LAB_1222) == {
        ("R1", "default", "172.16.3.0/24"): "bgp",
        ("R1", "default", "3.3.3.3/32"): "ospf",
        ("R2", "default", "172.16.3.0/24"): "bgp",
        ("R2", "default", "3.3.3.3/32"): "ospf",
        ("R3", "default", "1.1.1.0/24"): "ospf",
        ("R3", "default", "10.10.10.0/24"): "bgp",
        ("R3", "default", "20.20.20.0/24"): "bgp",
    }


def _captures_1222(root):
    return sorted(path.parent for path in (root / "fixtures" / LAB_1222).glob("*/*/SOURCE.json"))


def test_enabled_is_false_exactly_where_the_config_holds_shutdown(root):
    """The admin state Genie read and the running config are two readings of one router. In all 23 device
    captures of the session they agree on every interface, and each shut one reads down."""
    shut = seen = 0
    for capture in _captures_1222(root):
        config, interfaces = (
            json.loads((capture / f"{name}.json").read_text(encoding="utf-8"))
            for name in ("config", "interface")
        )
        for device, node in interfaces.items():
            lines = config[device]["running"].splitlines()
            for name, record in node["interfaces"].items():
                seen += 1
                assert record["enabled"] is (" shutdown" not in _block(lines, f"interface {name}")), (
                    capture,
                    name,
                )
                if not record["enabled"]:
                    shut += 1
                    assert record["oper_status"] == "down", (capture, name)
    assert (seen, shut) == (109, 27)


def test_the_2026_12_22_note_gives_each_capture_time_and_each_change_falls_between_two_captures(root):
    """SOURCE.json's times are UTC. The change and undo times are the run logs' step lines, the same clock
    in Pacific time, eight hours behind. The logs are not published, so the note is their record."""
    text = (root / "fixtures" / LAB_1222 / "SOURCE.md").read_text(encoding="utf-8")
    times = {}
    for capture in _captures_1222(root):
        source = json.loads((capture / "SOURCE.json").read_text(encoding="utf-8"))
        assert list(source["captured"]) == source["devices"]
        read = [(device, when["start"], when["end"]) for device, when in source["captured"].items()]
        flat = [moment for _, start, end in read for moment in (start, end)]
        assert flat == sorted(flat) and all(re.fullmatch(r"2026-12-23T07:\d\d:\d\d\+00:00", m) for m in flat)
        times[f"{capture.parent.name}/{capture.name}"] = [moment[11:19] for moment in flat]
        cells = {device: f"{start[11:19]} to {end[11:19]}" for device, start, end in read}
        row = " | ".join(cells.get(device, "") for device in ("R1", "R2", "R3"))
        assert re.sub(r" +", " ", f"| `{capture.parent.name}/{capture.name}` | {row} |") in re.sub(
            r" +", " ", text
        )
    changes = re.findall(r"^\| `([\w-]+)` \| 23:(\d\d:\d\d) PT \| 23:(\d\d:\d\d) PT \|$", text, re.M)
    assert [run for run, _, _ in changes] == list(RUNS_1222)
    for run, change, undo in changes:
        assert times[f"{run}/pre"][-1] < f"07:{change}" < times[f"{run}/post"][0], run
        assert times[f"{run}/post"][-1] < f"07:{undo}", run
        if run != "link-stop":
            assert f"07:{undo}" < times[f"{run}/restored"][0], run
            stamp = next(
                line for line in _running(root, run, "post", lab=LAB_1222) if "Last configuration" in line
            )
            at = stamp.split()[5]
            assert f"07:{change}" < at < times[f"{run}/post"][0] and at in text, run
    assert times["r3-ssh/console"][-1] < times["r3-ssh/ssh"][0]


def test_live_md_says_how_long_a_device_took_to_read_in_the_2026_12_22_captures(root):
    """docs/LIVE.md gives the shortest and the longest read of one device and the pause before the next
    one. Both come from `captured` in the session's 23 device captures."""
    took, pauses = [], []
    for capture in _captures_1222(root):
        read = json.loads((capture / "SOURCE.json").read_text(encoding="utf-8"))["captured"].values()
        moments = [[datetime.fromisoformat(when[edge]) for edge in ("start", "end")] for when in read]
        took += [(end - start).total_seconds() for start, end in moments]
        pauses += [(later[0] - sooner[1]).total_seconds() for sooner, later in itertools.pairwise(moments)]
    assert len(took) == 23 and set(pauses) == {10, 11}
    assert (
        f"In them a device took {min(took):.0f} to {max(took):.0f} seconds to read, the next one began"
        " about 10 seconds after it"
    ) in _one_line(root / "docs" / "LIVE.md")


def _config_lines(root, lab):
    """Each device's running configs in one day's captures: a list of lines for each capture of it."""
    configs = {}
    for path in sorted((root / "fixtures" / lab).glob("*/*/config.json")):
        for device, record in json.loads(path.read_text(encoding="utf-8")).items():
            configs.setdefault(device, []).append(record["running"].splitlines())
    return configs


def _lines_not_in(configs, others):
    """The lines of these configs that none of the others holds, but for the size and the stamp."""
    known = {line for config in others for line in config}
    moving = ("Current configuration : ", "! Last configuration change at ")
    return {
        line for config in configs for line in config if line not in known and not line.startswith(moving)
    }


def test_the_2026_12_22_note_counts_the_config_texts_and_names_each_line_no_earlier_config_holds(root):
    """What SOURCE.md says reading the configs found, held to the configs. The 23 hold nine texts. Set
    against every config published before for the same router, the lines that are new besides the size
    and the stamp are four on R1 and five on R3, and labctl.py's tunnel lines and cml_lab.py's day-0
    configuration hold each of them. One line of R3's 2026-12-20 config is gone, and R3's stamp is the
    same in every capture of it."""
    note = _one_line(root / "fixtures" / LAB_1222 / "SOURCE.md")
    now = _config_lines(root, LAB_1222)
    texts = {device: len({tuple(config) for config in configs}) for device, configs in now.items()}
    assert (sum(map(len, now.values())), texts) == (23, {"R1": 6, "R2": 2, "R3": 1})
    word = COUNT_WORDS
    assert (
        f"The 23 texts are {word[sum(texts.values())]} different ones: {word[texts['R1']]} of R1,"
        f" {word[texts['R2']]} of R2, and {word[texts['R3']]} of R3."
    ) in note
    earlier = {}
    for day in sorted((root / "fixtures").glob("lab-*")):
        if day.name != LAB_1222:
            for device, configs in _config_lines(root, day.name).items():
                earlier.setdefault(device, []).extend(configs)
    new = {device: _lines_not_in(configs, earlier[device]) for device, configs in now.items()}
    assert new == {
        "R1": {
            "interface Tunnel100",
            " ip address 172.16.100.1 255.255.255.252",
            " tunnel source Ethernet0/0",
            " tunnel destination 1.1.1.2",
        },
        "R2": set(),
        "R3": {
            "vrf definition NCV-MGMT",
            "ip domain name ncv.example",
            " vrf forwarding NCV-MGMT",
            " ip address 10.10.20.190 255.255.255.0",
            "ip route vrf NCV-MGMT 0.0.0.0 0.0.0.0 10.10.20.254",
        },
    }
    assert "Against each router's configs published before this session, the new lines are" in note
    sent_to_r1 = _load_script(root, "labctl.py").tunnel_setup_lines()
    day0 = _load_script(root, "cml_lab.py").cat8000v_day0("made-up", "GigabitEthernet1")
    assert {line.strip() for line in new["R1"]} <= set(sent_to_r1)
    assert {line.strip() for line in new["R3"]} <= {line.strip() for line in day0}
    assert _lines_not_in(_config_lines(root, LAB_1220)["R3"], now["R3"]) == {" length 0"}
    assert "R3 also has one line fewer than on 2026-12-20, ` length 0` under `line vty 0 4`." in note
    (stamp,) = {line for config in now["R3"] for line in config if line.startswith("! Last configuration")}
    captures = word[len(now["R3"])]
    assert f"R3's config stamp, {stamp.split()[5]} UTC, is the same in all {captures} captures of it." in note


# The oper_status rule, replayed on the published captures. Most recorded intents name no status (see
# NAMED_STATUSES), so each test below sets one on a recorded intent in memory; nothing under fixtures/
# changes.


def _wanting(intent, device, name, wanted="up"):
    """The intent with its rule for this interface wanting a status. An interface no rule names
    gets a status-only rule, which checks no counters."""
    target = (device, name)
    rules = intent.interfaces
    if target in [(rule.device, rule.name) for rule in rules]:
        rules = tuple(
            replace(rule, oper_status=wanted) if (rule.device, rule.name) == target else rule
            for rule in rules
        )
    else:
        rules = (*rules, InterfaceRule(device, name, oper_status=wanted))
    return replace(intent, interfaces=rules)


def _replay(root, lab, run, intent, after):
    """The findings of pre against one capture of the run, from the snapshots on disk."""
    captures = root / "fixtures" / lab / run
    return evaluate(intent, load_snapshot(captures / "pre"), load_snapshot(captures / after))


def _run_id(lab, run):
    """A test id that names a run with its lab day, since two runs on different days share the
    name second-platform-cat8000v."""
    return f"{lab.removeprefix('lab-')}-{run}"


# Every interface an operator shut in a published run whose intent names no status, all on R1, with
# the run's recorded findings. The 2026-12-20 run and two of 2026-12-22 shut one too, but their intents
# already want that interface up and their recorded findings hold the V_OPER, so they are not listed
# here.
SHUT_INTERFACES = [
    pytest.param(
        "lab-2026-09-12",
        "routes",
        "intent-routes.yaml",
        "Ethernet0/1",
        ROUTES_0912,
        id=_run_id("lab-2026-09-12", "routes"),
    ),
    pytest.param(
        "lab-2026-09-12",
        "ospf",
        "intent-ospf.yaml",
        "Ethernet0/1",
        OSPF_0912,
        id=_run_id("lab-2026-09-12", "ospf"),
    ),
    pytest.param(
        LAB_1121,
        "bgp-vrf",
        "intent-bgp-vrf.yaml",
        "Ethernet0/1.100",
        RUNS_1121["bgp-vrf"],
        id=_run_id(LAB_1121, "bgp-vrf"),
    ),
    pytest.param(
        LAB_1121,
        "second-platform-iosv",
        "intent-second-platform-iosv.yaml",
        "Ethernet0/3",
        RUNS_1121["second-platform-iosv"],
        id=_run_id(LAB_1121, "second-platform-iosv"),
    ),
    pytest.param(
        LAB_1219, RUN_1219, INTENT_1219, "Ethernet0/3", FINDINGS_1219, id=_run_id(LAB_1219, RUN_1219)
    ),
]


@pytest.mark.parametrize("lab,run,intent,name,recorded", SHUT_INTERFACES)
def test_a_status_rule_on_each_shut_interface_adds_one_v_oper_to_the_recorded_findings(
    root, lab, run, intent, name, recorded
):
    """R1's rule wants the shut interface up. In post that adds exactly one V_OPER, up then down,
    to the findings the run recorded. In pre and in restored the interface was up, so those stay
    clean. Ethernet0/1.100 has null counters in every capture, so its rule is status-only."""
    wanting_up = _wanting(load_intent(root / "fixtures" / lab / intent), "R1", name)
    findings = _replay(root, lab, run, wanting_up, "post")
    (oper,) = [f for f in findings if f.policy_id == "V_OPER"]
    assert (oper.device, oper.path, oper.before, oper.after) == (
        "R1",
        f"interface.{name}.oper_status",
        "up",
        "down",
    )
    assert sorted((f.policy_id, f.device, f.path) for f in findings if f is not oper) == recorded
    for after in ("pre", "restored"):
        assert _replay(root, lab, run, wanting_up, after) == [], after


@pytest.mark.parametrize("capture", ["pre", "post", "restored"])
@pytest.mark.parametrize(
    "lab,run,intent,name",
    [
        pytest.param(
            LAB_1121,
            "second-platform-iosv",
            "intent-second-platform-iosv.yaml",
            "GigabitEthernet0/0",
            id=_run_id(LAB_1121, "second-platform-iosv"),
        ),
        pytest.param(LAB_1219, RUN_1219, INTENT_1219, "GigabitEthernet1", id=_run_id(LAB_1219, RUN_1219)),
    ],
)
def test_r3s_end_of_the_shut_link_gives_no_v_oper_in_any_capture(root, lab, run, intent, name, capture):
    """R3's end of the link R1 shut stayed up, so a rule that wants it up never fires."""
    wanting_up = _wanting(load_intent(root / "fixtures" / lab / intent), "R3", name)
    assert [f for f in _replay(root, lab, run, wanting_up, capture) if f.policy_id == "V_OPER"] == []


def test_a_status_rule_on_every_interface_fires_only_for_the_eight_shutdowns_and_the_tunnel(root):
    """Every interface of every device an intent lists, in all thirteen runs, gets a status-only rule
    that wants the status its pre capture holds. Replayed, those rules give no V_OPER in pre or
    in restored. In post they give one for each of the eight times an operator shut an interface: the
    five runs of SHUT_INTERFACES, the 2026-12-20 run, and two of 2026-12-22, whose own intents already
    gave it. The ninth is R1's Tunnel100, which nobody shut: it lost its route to its destination. The
    link-stop run gives none, since both ends of the stopped link stayed up. No capture of any device,
    R2 where the intent does not list it included, holds a status other than up and down."""
    runs = sorted(path.parent for path in (root / "fixtures").glob("lab-*/*/pre"))
    assert len(runs) == 13
    fired, statuses = [], set()
    for run in runs:
        intent = load_intent(run.parent / f"intent-{run.name}.yaml")
        captures = {path.name: load_snapshot(path) for path in sorted(run.iterdir())}
        for snapshot in captures.values():
            statuses.update(
                record["oper_status"]
                for node in snapshot["interface"].values()
                for record in node["interfaces"].values()
            )
        rules = tuple(
            InterfaceRule(device, name, oper_status=record["oper_status"])
            for device in intent.devices
            for name, record in captures["pre"]["interface"][device]["interfaces"].items()
        )
        assert {rule.device for rule in rules} == set(intent.devices), run
        watching = replace(intent, interfaces=rules)
        fired += [
            (run.parent.name, run.name, capture, f.device, f.path, f.before, f.after)
            for capture, snapshot in captures.items()
            for f in evaluate(watching, captures["pre"], snapshot)
            if f.policy_id == "V_OPER"
        ]
    assert statuses == {"up", "down"}
    assert sorted(fired) == sorted(
        [
            *(
                (lab, run, "post", "R1", f"interface.{name}.oper_status", "up", "down")
                for lab, run, _, name, _ in (case.values for case in SHUT_INTERFACES)
            ),
            *(
                (lab, run, "post", "R1", f"interface.{name}.oper_status", "up", "down")
                for lab, run, name in (
                    (LAB_1220, RUN_1219, "Ethernet0/3"),
                    (LAB_1222, "admin-state", "Ethernet0/1"),
                    (LAB_1222, "admin-state", "Tunnel100"),
                    (LAB_1222, RUN_1219, "Ethernet0/3"),
                )
            ),
        ]
    )


# The statuses the recorded intents name, all wanting up, and the interfaces of R1 that each prediction
# says go down. A recorded intent or prediction that is in neither table names none.
NAMED_STATUSES = {
    (LAB_1220, RUN_1219): [("R1", "Ethernet0/3")],
    (LAB_1222, "admin-state"): [
        ("R1", "Ethernet0/1"),
        ("R1", "Tunnel100"),
        ("R1", "Ethernet0/0"),
        ("R2", "Ethernet0/1"),
    ],
    (LAB_1222, RUN_1219): [("R1", "Ethernet0/3")],
    (LAB_1222, "link-stop"): [("R1", "Ethernet0/3")],
}
PREDICTED_DOWN = {
    (LAB_1220, RUN_1219): ["Ethernet0/3"],
    (LAB_1222, "admin-state"): ["Ethernet0/1", "Tunnel100"],
    (LAB_1222, RUN_1219): ["Ethernet0/3"],
}


def test_four_recorded_intents_name_an_oper_status_and_three_predictions_hold_a_v_oper(root):
    """Every rule of the ten other recorded intents names no status, as every interface rule did before
    the status rule. The second-platform intents of 2026-12-20 and 2026-12-22 and the link-stop one name
    one status, R1 Ethernet0/3 wanting up, on the rule that also checks its counters. The admin-state one
    names four, on rules that check no counters. The link-stop prediction holds no V_OPER, since both
    ends were to stay up. The README says which runs named a status."""
    recorded = sorted((root / "fixtures").glob("lab-*/intent-*.yaml"))
    assert len(recorded) == 14
    for path in recorded:
        rules = load_intent(path).interfaces
        assert rules, path
        statuses = [(rule.device, rule.name) for rule in rules if rule.oper_status]
        assert statuses == NAMED_STATUSES.get((path.parent.name, path.stem.removeprefix("intent-")), []), path
        assert all(rule.oper_status in (None, "up") for rule in rules), path
        status_only = path.stem == "intent-admin-state"
        assert all(rule.counter_limits == (None if status_only else (0, 0)) for rule in rules), path
    expects = sorted((root / "fixtures").glob("lab-*/expect-*.txt"))
    assert len(expects) == 9
    check = _load_script(root, "check_findings.py")
    for path in expects:
        text = path.read_text(encoding="utf-8")
        oper = [(d, p) for policy, d, p in check.parse_expected(text, path.name) if policy == "V_OPER"]
        lost = PREDICTED_DOWN.get((path.parent.name, path.stem.removeprefix("expect-")), [])
        assert sorted(oper) == [("R1", f"interface.{name}.oper_status") for name in lost], path


def test_the_next_second_platform_predictions_hold_r1s_status_and_the_ospf_and_ibgp_ones_do_not(root):
    """The three intents prepared in scripts/lab for the next second-platform runs each hold one
    status rule, R1 Ethernet0/3 wanting up, on the rule that also checks its counters. R3's rule
    names no status: R3's records on NX-OS may carry none. Each of their predictions holds that
    one V_OPER line, and the next OSPF dead-timer and iBGP predictions hold none. The cat8000v
    prediction ran on a device on 2026-12-20 and on 2026-12-22 and gave its V_OPER each time. The iosv
    and nxosv9000 ones have not run on a device: they are checked by replay and on synthetic snapshots
    only. The next admin-state prediction holds two V_OPER lines, and the next link-stop one, whose run
    reads the cat8000v intent, holds none. tests/test_next_runs.py holds those."""
    lab = root / "scripts" / "lab"
    prepared = sorted(lab.glob("intent-second-platform-*.yaml"))
    assert [path.name for path in prepared] == [
        f"intent-second-platform-{platform}.yaml" for platform in ("cat8000v", "iosv", "nxosv9000")
    ]
    naming = [p for p in lab.glob("intent-*.yaml") if any(r.oper_status for r in load_intent(p).interfaces)]
    assert set(naming) == set(prepared)
    for path in prepared:
        rules = load_intent(path).interfaces
        statuses = [(rule.device, rule.name, rule.oper_status, rule.counter_limits) for rule in rules]
        assert statuses[0] == ("R1", "Ethernet0/3", "up", (0, 0)), path
        assert [(device, wanted) for device, _, wanted, _ in statuses[1:]] == [("R3", None)], path
    without = {lab / "expect-admin-state.txt", lab / "expect-link-stop.txt"}
    expects = sorted(set(lab.glob("expect-*.txt")) - without)
    assert len(expects) + len(sorted((root / "fixtures").glob("lab-*/expect-*.txt"))) == 14
    check = _load_script(root, "check_findings.py")
    for path in expects:
        predicted = check.parse_expected(path.read_text(encoding="utf-8"), path.name)
        oper = sorted(finding for finding in predicted if finding[0] == "V_OPER")
        wanted = [NEXT_V_OPER] if path.name.startswith("expect-second-platform-") else []
        assert oper == wanted, path.name
    assert {path.name for path in expects} == {
        "expect-ospf-deadtimer.txt",
        "expect-ibgp.txt",
        *(f"expect-second-platform-{platform}.txt" for platform in ("cat8000v", "iosv", "nxosv9000")),
    }


def _next_run_diff(root, tmp_path, lab, run, platform, after):
    """ncv diff of a recorded run's pre and one of its captures, with the intent the next run on
    `platform` reads from scripts/lab. Returns the exit, the findings, and report.json's path."""
    captures = root / "fixtures" / lab / run
    intent = root / "scripts" / "lab" / f"intent-second-platform-{platform}.yaml"
    report = tmp_path / f"next-{platform}-{after}"
    code = main(
        [
            "diff",
            str(captures / "pre"),
            str(captures / after),
            "--intent",
            str(intent),
            "--report",
            str(report),
        ]
    )
    payload = json.loads((report / "report.json").read_text(encoding="utf-8"))
    findings = sorted((f["policy_id"], f["device"], f["path"]) for f in payload["findings"])
    return code, findings, report / "report.json"


@pytest.mark.parametrize("lab", CAT8000V_DAYS)
def test_the_next_cat8000v_intent_and_prediction_replayed_on_each_cat8000v_run(root, tmp_path, capsys, lab):
    """What the next cat8000v run would check, replayed on each recorded Catalyst 8000V run: no
    finding against pre or restored, and against post exactly the ten findings of the next run's
    expect file and its two notes, as check_findings.py reads them, the run script's own check. The
    tenth is R1's V_OPER. With a status rule on R1 Ethernet0/3, the report's interface note lists
    nothing. The 2026-12-20 run read this intent and this expect file, which held no NOTE line yet,
    and the 2026-12-22 run read both as they are. Each gave the same."""
    check = _load_script(root, "check_findings.py")
    expect = root / "scripts" / "lab" / "expect-second-platform-cat8000v.txt"
    predicted = sorted(check.parse_expected(expect.read_text(encoding="utf-8"), expect.name))
    assert len(predicted) == 10 and NEXT_V_OPER in predicted
    for after in ("pre", "restored"):
        code, findings, _ = _next_run_diff(root, tmp_path, lab, RUN_1219, "cat8000v", after)
        assert (code, findings) == (0, []), after
    code, findings, report = _next_run_diff(root, tmp_path, lab, RUN_1219, "cat8000v", "post")
    assert (code, findings) == (1, predicted)
    assert sorted([*FINDINGS_1219, NEXT_V_OPER]) == predicted
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["not_checked"]["interface_status"] == {"R1": {}, "R3": {}}
    capsys.readouterr()
    assert check.main(["check_findings.py", str(report), str(expect)]) == 0
    assert capsys.readouterr().out == f"10 findings and 2 notes, as {expect} predicts\n"


def test_the_next_iosv_intent_replayed_on_the_2026_11_21_captures_adds_only_r1s_status(root, tmp_path):
    """The 2026-11-21 captures store OSPF in the flat shape (`ospf.neighbors.<router id>`), so the
    next iosv run's expect file, written for the by-interface shape, cannot match them. What
    they can show: against post, the next intent gives the recorded run's own prediction plus
    R1's V_OPER, and against pre and restored nothing. The interface note lists nothing."""
    check = _load_script(root, "check_findings.py")
    recorded = root / "fixtures" / LAB_1121 / "expect-second-platform-iosv.txt"
    predicted = sorted(
        [*check.parse_expected(recorded.read_text(encoding="utf-8"), recorded.name), NEXT_V_OPER]
    )
    for after in ("pre", "restored"):
        code, findings, _ = _next_run_diff(root, tmp_path, LAB_1121, "second-platform-iosv", "iosv", after)
        assert (code, findings) == (0, []), after
    code, findings, report = _next_run_diff(root, tmp_path, LAB_1121, "second-platform-iosv", "iosv", "post")
    assert (code, findings) == (1, predicted)
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["not_checked"]["interface_status"] == {"R1": {}, "R3": {}}


# The notes each next run's expect file predicts, and what they rest on: the published captures, pre
# against post, with the intent the next run reads. The last column is the published report that holds
# exactly these notes, for a reader to open. The iosv replay has none: the published report of that run
# was made with its recorded intent, which names no status, so it also lists R1 Ethernet0/3.
SECOND_PLATFORM_NOTES = {"NOTE R1 config +1 -0", "NOTE R2 unlisted"}
BLOCK_ACL_NOTES = {"NOTE R1 config +4 -0"}
NEXT_NOTES = [
    ("ospf-deadtimer", LAB_1121, "ospf-deadtimer", BLOCK_ACL_NOTES, "lab-2026-11-21-ospf-deadtimer-post"),
    ("ibgp", LAB_1121, "ibgp", BLOCK_ACL_NOTES, "lab-2026-11-21-ibgp-post"),
    ("second-platform-iosv", LAB_1121, "second-platform-iosv", SECOND_PLATFORM_NOTES, None),
    (RUN_1219, LAB_1219, RUN_1219, SECOND_PLATFORM_NOTES, None),
    (RUN_1219, LAB_1220, RUN_1219, SECOND_PLATFORM_NOTES, "lab-2026-12-20-second-platform-cat8000v-post"),
    (RUN_1219, LAB_1222, RUN_1219, SECOND_PLATFORM_NOTES, "lab-2026-12-22-second-platform-cat8000v-post"),
    ("admin-state", LAB_1222, "admin-state", {"NOTE R1 config +1 -0"}, "lab-2026-12-22-admin-state-post"),
    ("link-stop", LAB_1222, "link-stop", {"NOTE R2 unlisted"}, "lab-2026-12-22-link-stop-post"),
]


def _next_notes(root, check, name):
    """The notes scripts/lab/expect-<name>.txt predicts, each as its line."""
    path = root / "scripts" / "lab" / f"expect-{name}.txt"
    notes = check.parse_expected_notes(path.read_text(encoding="utf-8"), path.name)
    return {" ".join(note) for note in notes}


@pytest.mark.parametrize(
    "name,lab,run,notes,published", NEXT_NOTES, ids=[_run_id(lab, run) for _, lab, run, _, _ in NEXT_NOTES]
)
def test_each_next_predictions_notes_are_the_ones_its_recorded_captures_replay_to(
    root, tmp_path, name, lab, run, notes, published
):
    """The next run's intent is in scripts/lab when it names a status the recorded one does not, and
    beside the evidence when the run reads its recorded intent. These are every note of each replay,
    since a file with one NOTE line predicts them all."""
    check = _load_script(root, "check_findings.py")
    captures = root / "fixtures" / lab / run
    upcoming = root / "scripts" / "lab" / f"intent-{name}.yaml"
    intent = upcoming if upcoming.is_file() else root / "fixtures" / lab / f"intent-{run}.yaml"
    report = tmp_path / "report"
    arguments = ["diff", str(captures / "pre"), str(captures / "post"), "--intent", str(intent)]
    assert main([*arguments, "--report", str(report)]) == 1
    reports = [report / "report.json"]
    if published:
        reports.append(root / "docs" / "artifacts" / f"{published}.json")
    for path in reports:
        got = check.report_notes(json.loads(path.read_text(encoding="utf-8")), path.name)
        assert {" ".join(note) for note in got} == notes, path
    assert _next_notes(root, check, name) == notes


def test_the_next_nxosv9000_prediction_holds_no_note_and_every_other_next_one_does(root):
    """No NX-OS capture exists, so nothing says what R3's notes would be. Every other prediction's notes
    are held above to a recorded run."""
    check = _load_script(root, "check_findings.py")
    names = [path.stem.removeprefix("expect-") for path in (root / "scripts" / "lab").glob("expect-*.txt")]
    without = [name for name in names if not _next_notes(root, check, name)]
    assert without == ["second-platform-nxosv9000"]
    assert {name for name, *_ in NEXT_NOTES} == set(names) - set(without)


# What the report's "Not checked by this intent" section counts on each published run, from a count
# made with a script that imports nothing from ncv. Config lines that differ between pre and post and
# that no rule names, per intent device, as (added, removed). Each R1 count is the change the operator
# made: the added `shutdown` or ACL lines, which no rule of that run names. The 2026-09-18 run's one
# changed line is named by its must_absent rule, so it counts 0. No router got a command in the
# 2026-12-22 link-stop run, so it counts 0 too. Against restored every count is 0.
UNNAMED_CONFIG_CHANGES = {
    ("lab-2026-09-12", "routes"): {"R1": (1, 0), "R2": (0, 0)},
    ("lab-2026-09-12", "ospf"): {"R1": (1, 0), "R2": (0, 0)},
    ("lab-2026-09-18", "bgp"): {"R1": (0, 0), "R2": (0, 0)},
    ("lab-2026-11-20", "bgp-holdtimer"): {"R1": (5, 0), "R2": (0, 0)},
    (LAB_1121, "ospf-deadtimer"): {"R1": (4, 0), "R2": (0, 0)},
    (LAB_1121, "ibgp"): {"R1": (4, 0), "R2": (0, 0)},
    (LAB_1121, "bgp-vrf"): {"R1": (1, 0), "R2": (0, 0)},
    (LAB_1121, "second-platform-iosv"): {"R1": (1, 0), "R3": (0, 0)},
    (LAB_1219, RUN_1219): {"R1": (1, 0), "R3": (0, 0)},
    (LAB_1220, RUN_1219): {"R1": (1, 0), "R3": (0, 0)},
    (LAB_1222, "admin-state"): {"R1": (1, 0), "R2": (0, 0)},
    (LAB_1222, RUN_1219): {"R1": (1, 0), "R3": (0, 0)},
    (LAB_1222, "link-stop"): {"R1": (0, 0), "R3": (0, 0)},
}
SECOND_PLATFORM = {
    (LAB_1121, "second-platform-iosv"),
    (LAB_1219, RUN_1219),
    (LAB_1220, RUN_1219),
    (LAB_1222, RUN_1219),
    (LAB_1222, "link-stop"),
}  # the runs whose captures hold R2 and whose intents do not
WITH_RESTORED = [
    run for run in UNNAMED_CONFIG_CHANGES if ROOT.joinpath("fixtures", *run, "restored").is_dir()
]

# What the section lists on each published run for interfaces whose status differs between pre and
# post and that no status rule names, per intent device, as (before, after). Counted with a script
# that imports nothing from ncv. Each listed interface is the one the operator shut. In four runs a
# rule names it for its counters only; no rule names Ethernet0/1.100. The 2026-12-20 run and the
# admin-state and second-platform runs of 2026-12-22 list none: a status rule names each interface that
# went down. In the link-stop run none did. Against restored the list is empty for every device.
UNNAMED_STATUS_CHANGES = {
    ("lab-2026-09-12", "routes"): {"R1": {"Ethernet0/1": ("up", "down")}, "R2": {}},
    ("lab-2026-09-12", "ospf"): {"R1": {"Ethernet0/1": ("up", "down")}, "R2": {}},
    ("lab-2026-09-18", "bgp"): {"R1": {}, "R2": {}},
    ("lab-2026-11-20", "bgp-holdtimer"): {"R1": {}, "R2": {}},
    (LAB_1121, "ospf-deadtimer"): {"R1": {}, "R2": {}},
    (LAB_1121, "ibgp"): {"R1": {}, "R2": {}},
    (LAB_1121, "bgp-vrf"): {"R1": {"Ethernet0/1.100": ("up", "down")}, "R2": {}},
    (LAB_1121, "second-platform-iosv"): {"R1": {"Ethernet0/3": ("up", "down")}, "R3": {}},
    (LAB_1219, RUN_1219): {"R1": {"Ethernet0/3": ("up", "down")}, "R3": {}},
    (LAB_1220, RUN_1219): {"R1": {}, "R3": {}},
    (LAB_1222, "admin-state"): {"R1": {}, "R2": {}},
    (LAB_1222, RUN_1219): {"R1": {}, "R3": {}},
    (LAB_1222, "link-stop"): {"R1": {}, "R3": {}},
}


def _run_ids(table):
    """The test id of each run in a table keyed by (lab, run)."""
    return [_run_id(lab, run) for lab, run in table]


def test_the_count_table_covers_every_published_run(root):
    published = {(path.parents[1].name, path.parent.name) for path in (root / "fixtures").glob("lab-*/*/pre")}
    assert set(UNNAMED_CONFIG_CHANGES) == published


def test_the_status_table_covers_every_published_run_and_its_devices_are_the_count_tables(root):
    assert set(UNNAMED_STATUS_CHANGES) == set(UNNAMED_CONFIG_CHANGES)
    for key, devices in UNNAMED_STATUS_CHANGES.items():
        assert list(devices) == list(UNNAMED_CONFIG_CHANGES[key]), key


def _listed_interfaces(lab, run):
    return [
        (device, name, before)
        for device, changes in UNNAMED_STATUS_CHANGES[(lab, run)].items()
        for name, (before, _) in changes.items()
    ]


def test_the_listed_interfaces_are_the_five_an_operator_shut(root):
    listed = sorted(
        (lab, run, device, name)
        for lab, run in UNNAMED_STATUS_CHANGES
        for device, name, _ in _listed_interfaces(lab, run)
    )
    shut = sorted(
        (lab, run, "R1", name) for lab, run, _, name, _ in (case.values for case in SHUT_INTERFACES)
    )
    assert listed == shut


def test_a_counters_rule_names_four_of_the_five_listed_interfaces_and_no_rule_names_the_fifth(root):
    """The README says so. It is why the note's heading says "no status rule names": "no rule
    names" would be false in four of the five reports. The note marks those four, and only them."""
    with_a_rule = []
    for lab, run in UNNAMED_STATUS_CHANGES:
        intent = load_intent(root / "fixtures" / lab / f"intent-{run}.yaml")
        pre, post = (load_snapshot(root / "fixtures" / lab / run / capture) for capture in ("pre", "post"))
        marked = {
            (entry.device, change.interface): change.counters_rule
            for entry in not_checked(intent, pre, post).interfaces
            for change in entry.changes
        }
        for device, name, _ in _listed_interfaces(lab, run):
            on_it = [rule for rule in intent.interfaces if (rule.device, rule.name) == (device, name)]
            assert all(rule.oper_status is None and rule.counter_limits for rule in on_it), (run, name)
            assert marked[(device, name)] == bool(on_it), (run, name)
            with_a_rule.append((run, name, marked[(device, name)]))
    assert sorted(with_a_rule) == [
        ("bgp-vrf", "Ethernet0/1.100", False),
        ("ospf", "Ethernet0/1", True),
        ("routes", "Ethernet0/1", True),
        ("second-platform-cat8000v", "Ethernet0/3", True),
        ("second-platform-iosv", "Ethernet0/3", True),
    ]


@pytest.mark.parametrize("lab,run", UNNAMED_STATUS_CHANGES, ids=_run_ids(UNNAMED_STATUS_CHANGES))
def test_a_status_rule_on_each_listed_interface_empties_the_note_and_adds_one_v_oper_each(root, lab, run):
    """Each listed interface gets a rule that wants its pre status, in memory: a counters rule
    on it gains the status, and an interface no rule names gets a status-only rule. The note then
    lists nothing, and the findings are the recorded ones plus one V_OPER for each. The recorded
    ones may hold a V_OPER already: the intents of 2026-12-20 and 2026-12-22 name a status, so those
    runs list nothing and gain nothing."""
    intent = load_intent(root / "fixtures" / lab / f"intent-{run}.yaml")
    watching = intent
    for device, name, before in _listed_interfaces(lab, run):
        watching = _wanting(watching, device, name, before)
    pre, post = (load_snapshot(root / "fixtures" / lab / run / capture) for capture in ("pre", "post"))
    assert not_checked(watching, pre, post).interfaces == tuple(
        InterfaceChanges(device, ()) for device in intent.devices
    )
    findings = evaluate(watching, pre, post)
    recorded = evaluate(intent, pre, post)
    added = [f for f in findings if f not in recorded]
    assert [f for f in findings if f not in added] == recorded
    assert all(f.policy_id == "V_OPER" for f in added)
    assert sorted((f.device, f.path) for f in added) == sorted(
        (device, f"interface.{name}.oper_status") for device, name, _ in _listed_interfaces(lab, run)
    )


COMPARED = [
    pytest.param(lab, run, after, id=f"{_run_id(lab, run)}-{after}")
    for lab, run in UNNAMED_CONFIG_CHANGES
    for after in ("post", "restored")
    if after == "post" or (lab, run) in WITH_RESTORED
]


@pytest.mark.parametrize("lab,run,after", COMPARED)
def test_each_runs_report_counts_its_unnamed_config_changes_and_names_r2_where_unlisted(
    root, tmp_path, lab, run, after
):
    """Every intent device was compared. R2 is named as not listed in the four second-platform runs and
    the link-stop run, where it lost routes with no finding; no other run has a device its intent does
    not list. The interface note lists the shut interface in post where no status rule names it, and
    nothing in restored. The runs whose intents name a status list nothing."""
    report = tmp_path / "report"
    main(
        [
            "diff",
            str(root / "fixtures" / lab / run / "pre"),
            str(root / "fixtures" / lab / run / after),
            "--intent",
            str(root / "fixtures" / lab / f"intent-{run}.yaml"),
            "--report",
            str(report),
        ]
    )
    not_checked = json.loads((report / "report.json").read_text(encoding="utf-8"))["not_checked"]
    expected = {
        device: dict(zip(("added", "removed"), counts if after == "post" else (0, 0), strict=True))
        for device, counts in UNNAMED_CONFIG_CHANGES[(lab, run)].items()
    }
    statuses = {
        device: {
            name: {
                "before": before,
                "after": now,
                "in_pre": True,
                "in_post": True,
                "counters_rule": run != "bgp-vrf",
            }
            for name, (before, now) in changes.items()
            if after == "post"
        }
        for device, changes in UNNAMED_STATUS_CHANGES[(lab, run)].items()
    }
    assert not_checked == {
        "devices": ["R2"] if (lab, run) in SECOND_PLATFORM else [],
        "config_lines": expected,
        "interface_status": statuses,
        "interface_status_unreported": dict.fromkeys(statuses, 0),
        "not_compared": {"config_lines": {}, "interface_status": {}},
    }


def _kind_of_change(line):
    """What an added R1 line is, by its shape: the shutdown, or part of an NCV-BLOCK ACL (its
    header, its numbered entries, or the line that applies it). Returns a kind, never the line."""
    if line == "shutdown":
        return "shutdown"
    if "NCV-BLOCK" in line:
        return "acl"
    return "acl" if re.match(r"\d+ (deny|permit) ", line) else "other"


@pytest.mark.parametrize("lab,run", UNNAMED_CONFIG_CHANGES, ids=_run_ids(UNNAMED_CONFIG_CHANGES))
def test_each_r1_count_is_the_change_the_operator_made(root, lab, run):
    """The README says so: every unnamed line R1 gained is the `shutdown` or a line of the ACL, and
    no run lost one. On 2026-09-18 the one added line is named by a rule, so nothing is left, and in the
    link-stop run of 2026-12-22 no router got a command."""
    intent = load_intent(root / "fixtures" / lab / f"intent-{run}.yaml")
    named = {
        line
        for rule in (*intent.must_include, *intent.must_absent)
        if rule.device == "R1"
        for line in rule.lines
    }
    pre, post = (
        Counter(
            line.strip()
            for line in _capture(root, run, capture, "config", lab)["R1"]["running"].splitlines()
            if not skipped_line(line) and line.strip() not in named
        )
        for capture in ("pre", "post")
    )
    kinds = Counter(_kind_of_change(line) for line in (post - pre).elements())
    lost = sum((pre - post).values())
    assert lost == 0, run
    assert sum(kinds.values()) == UNNAMED_CONFIG_CHANGES[(lab, run)]["R1"][0]
    assert set(kinds) <= {"shutdown", "acl"}, kinds
    assert kinds["shutdown"] in (0, 1)


def _ios_configs(root):
    """Every published config.json of a Cisco device: the CML sandbox's and the shared switch's."""
    places = ("lab-*/*/*/config.json", "always-on-*/*/config.json")
    return sorted(path for place in places for path in (root / "fixtures").glob(place))


def test_every_line_the_count_skips_in_a_published_config_is_one_of_the_three_kinds(root):
    """The README says which lines the count skips: blank lines, lines that start with `!`, and
    the `Current configuration : <n> bytes` line. In all 94 published configs of Cisco devices, every line
    that starts with `!` is a bare `!` or a `! Last configuration change at` stamp. A failure names the
    file and line numbers only, never the line."""
    configs = 0
    for path in _ios_configs(root):
        for device, record in json.loads(path.read_text(encoding="utf-8")).items():
            configs += 1
            odd = [
                number
                for number, line in enumerate(record["running"].splitlines(), start=1)
                if skipped_line(line)
                and not (
                    line.strip() in ("", "!")
                    or line.strip().startswith("! Last configuration change at ")
                    or re.fullmatch(r"Current configuration : [0-9]+ bytes", line.strip())
                )
            ]
            assert odd == [], (path.relative_to(root).as_posix(), device)
    assert configs == 94


def test_a_second_copy_of_a_named_line_removed_gives_no_finding_and_is_counted(root):
    """In the vrf NCV run, R1's config holds `neighbor 1.1.1.2 remote-as 65002` twice, and a rule
    names it. Removing one copy, here in memory from the pre capture, gives no V_DRIFT: the rule
    compares a set of lines, and the other copy is still there. The count sees it: R1 0 added,
    1 removed. Nothing under fixtures/ changes."""
    intent = load_intent(root / "fixtures" / LAB_1121 / "intent-bgp-vrf.yaml")
    named = "neighbor 1.1.1.2 remote-as 65002"
    assert any(rule.device == "R1" and named in rule.lines for rule in intent.must_include)
    pre = load_snapshot(root / "fixtures" / LAB_1121 / "bgp-vrf" / "pre")
    lines = pre["config"]["R1"]["running"].splitlines(keepends=True)
    copies = [n for n, line in enumerate(lines) if line.strip() == named]
    assert len(copies) == 2
    edited = deepcopy(pre)
    edited["config"]["R1"]["running"] = "".join(lines[: copies[1]] + lines[copies[1] + 1 :])
    assert evaluate(intent, pre, edited) == []
    assert not_checked(intent, pre, edited) == NotChecked(
        devices=(),
        config=(ConfigChange("R1", 0, 1), ConfigChange("R2", 0, 0)),
        interfaces=(InterfaceChanges("R1", ()), InterfaceChanges("R2", ())),
    )


def _config_body(running):
    """Config text without the two header lines IOS rewrites on every change, and without blank lines."""
    volatile = ("Current configuration : ", "! Last configuration change at ")
    return [line for line in running.splitlines() if line.strip() and not line.startswith(volatile)]


def _assert_restored_equals_pre_outside_the_config_text(root, lab, run):
    """Every normalized section file of restored equals pre's, except config.json, whose text
    differs only in the 'Current configuration' and 'Last configuration change' lines and in
    blank lines."""
    path = root / "fixtures" / lab / run
    for capture in ("pre", "restored"):
        assert sorted(p.name for p in (path / capture).iterdir()) == SECTIONS
    for name in SECTIONS:
        if name != "config.json":
            pre, restored = (
                json.loads((path / c / name).read_text(encoding="utf-8")) for c in ("pre", "restored")
            )
            if name == "SOURCE.json":  # the capture times, which captures before 2026-12-22 do not hold
                pre.pop("captured", None), restored.pop("captured", None)
            assert restored == pre, name
    pre, restored = (_capture(root, run, c, "config", lab) for c in ("pre", "restored"))
    assert restored != pre
    assert {dev: _config_body(rec["running"]) for dev, rec in restored.items()} == {
        dev: _config_body(rec["running"]) for dev, rec in pre.items()
    }


@pytest.mark.parametrize("run", RUNS_1121)
def test_each_2026_11_21_restored_capture_equals_pre_outside_the_config_text(root, run):
    """Every normalized section file of restored equals pre's, except config.json. The config text
    differs only in the 'Current configuration' and 'Last configuration change' lines and in blank
    lines. This is not a claim that the lab came back identical: ncv compares no OSPF DR/BDR role
    or TCP port, and the link captures show both changed (see the pcap tests below)."""
    _assert_restored_equals_pre_outside_the_config_text(root, LAB_1121, run)


@pytest.mark.parametrize("lab", CAT8000V_DAYS)
def test_each_cat8000v_note_counts_the_lines_the_sanitizer_replaced(root, lab):
    """Each SOURCE.md says how many lines of each router's config hold a replaced secret, and that
    every config lost one certificate body. Both are counted here in the published configs, in
    all three captures, so the note cannot drift from them."""
    note = (root / "fixtures" / lab / "SOURCE.md").read_text(encoding="utf-8")
    words = {number: word.lower() for word, number in NUMBERS.items()}
    for capture in ("pre", "post", "restored"):
        for device in ("R1", "R2", "R3"):
            lines = _running(root, "second-platform-cat8000v", capture, device, lab)
            replaced = sum("<removed>" in line for line in lines)
            assert f"- {device}, {words[replaced]} lines:" in note, (capture, device)
            assert sum("<certificate body removed>" in line for line in lines) == 1, (capture, device)


@pytest.mark.parametrize("lab", CAT8000V_DAYS)
def test_each_cat8000v_restored_capture_equals_pre_outside_one_line_of_r1s_config(root, lab):
    """As on 2026-11-21, restored equals pre in every normalized section file but config.json.
    Here the config text is closer still: R2's and R3's are identical in all three captures, and
    R1's pre and restored differ in one line only, its 'Last configuration change' stamp. No
    packet capture was taken, so nothing here speaks to the DR/BDR role or the TCP port."""
    _assert_restored_equals_pre_outside_the_config_text(root, lab, RUN_1219)
    configs = {c: _capture(root, RUN_1219, c, "config", lab) for c in ("pre", "post", "restored")}
    for device in ("R2", "R3"):
        assert configs["pre"][device] == configs["post"][device] == configs["restored"][device], device
    pre, restored = (configs[c]["R1"]["running"].splitlines() for c in ("pre", "restored"))
    assert len(pre) == len(restored)
    differing = [(a, b) for a, b in zip(pre, restored, strict=True) if a != b]
    assert len(differing) == 1
    assert all(line.startswith("! Last configuration change at ") for line in differing[0])


def _link_pcap(root, monkeypatch):
    path = root / "scripts" / "lab" / "link_pcap.py"
    # the script puts its own directory on sys.path to import bgp_pcap; keep that to this test
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("link_pcap", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "link_pcap", module)
    spec.loader.exec_module(module)
    return module


PCAP_RUNS_1121 = ["ospf-deadtimer", "ibgp", "bgp-vrf"]


def _pcap_dir(root, run):
    return root / "fixtures" / LAB_1121 / f"{run}-pcap"


def _summary(root, run):
    return (_pcap_dir(root, run) / "summary.txt").read_text(encoding="utf-8").splitlines()


def _at(line):
    """The time of a summary line, in seconds from the capture's first packet."""
    return float(line.split()[0])


@pytest.mark.parametrize("run", PCAP_RUNS_1121)
def test_each_2026_11_21_link_summary_is_what_link_pcap_reads_from_the_capture(root, monkeypatch, run):
    """summary.txt is the current link_pcap.py's reading of link.pcap. The decoder must read the
    capture the same way, line for line, or the facts pinned below would describe a stale text.
    No published line carries a partial retransmission mark, an overlap mark, or a FIN mark, and no
    published summary ends with a fragment line."""
    lines = _link_pcap(root, monkeypatch).summarize((_pcap_dir(root, run) / "link.pcap").read_bytes())
    assert lines == _summary(root, run)
    assert not any("(retransmission of " in line for line in lines)
    assert not any("(overlap" in line for line in lines)
    assert not any("(new FIN)" in line or "(FIN seen before)" in line for line in lines)
    assert not any(line.startswith("IPv4 fragments of ") for line in lines)


def _regen_summaries(root, monkeypatch):
    path = root / "scripts" / "lab" / "regen_summaries.py"
    # the script puts its own directory on sys.path to import the two tools; keep that to this test
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("regen_summaries", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "regen_summaries", module)
    spec.loader.exec_module(module)
    return module


def test_regen_summaries_lists_every_published_capture_with_the_tool_that_wrote_it(root, monkeypatch):
    """The table in regen_summaries.py is the one list of published captures: every
    fixtures/lab-*/*-pcap directory, each holding a link.pcap and a summary.txt, and nothing else.
    A new capture published without a row fails here. The tools are the ones each SOURCE.md
    names: bgp_pcap.py for 2026-11-20 and link_pcap.py for 2026-11-21."""
    regen = _regen_summaries(root, monkeypatch)
    published = {path.relative_to(root).as_posix() for path in root.glob("fixtures/lab-*/*-pcap")}
    assert set(regen.SUMMARIES) == published
    for directory in published:
        assert {"link.pcap", "summary.txt"} <= {path.name for path in (root / directory).iterdir()}
    assert regen.SUMMARIES == {
        "fixtures/lab-2026-11-20/bgp-holdtimer-pcap": "bgp_pcap.py",
        "fixtures/lab-2026-11-21/bgp-vrf-pcap": "link_pcap.py",
        "fixtures/lab-2026-11-21/ibgp-pcap": "link_pcap.py",
        "fixtures/lab-2026-11-21/ospf-deadtimer-pcap": "link_pcap.py",
    }
    # Each name runs its own script. On a capture of untagged BGP alone the two tools print the
    # same lines, so --check could not tell them apart.
    assert {name: tool.__module__ for name, tool in regen.TOOLS.items()} == {
        "bgp_pcap.py": "bgp_pcap",
        "link_pcap.py": "link_pcap",
    }
    assert regen.unlisted(["b-pcap", "a-pcap", "c-pcap"], {"c-pcap": "link_pcap.py"}) == ["a-pcap", "b-pcap"]


def test_every_published_summary_is_what_its_tool_reads_from_its_capture(root, monkeypatch, capsys):
    """`regen_summaries.py --check` over the published captures, byte for byte, so a lost last
    newline or a stray blank line fails too, which the replay tests above, reading lines, let
    pass."""
    regen = _regen_summaries(root, monkeypatch)
    assert regen.main(["regen_summaries.py", "--check"]) == 0
    assert capsys.readouterr().out == "all 4 summaries are what their tools read from their captures\n"
    assert regen.main(["regen_summaries.py", "--fix"]) == 2
    assert capsys.readouterr().out == "usage: regen_summaries.py [--check]\n"


def _published_copy(root, tmp_path, regen):
    for directory in regen.SUMMARIES:
        shutil.copytree(root / directory, tmp_path / directory)
    return tmp_path


def _summaries(copy, regen):
    return {directory: (copy / directory / "summary.txt").read_bytes() for directory in regen.SUMMARIES}


def test_regen_summaries_names_a_stale_summary_and_rewrites_only_that_one(
    root, tmp_path, monkeypatch, capsys
):
    regen = _regen_summaries(root, monkeypatch)
    copy = _published_copy(root, tmp_path, regen)
    stale = "fixtures/lab-2026-11-21/ibgp-pcap"
    summary = copy / stale / "summary.txt"
    published = summary.read_bytes().replace(b"\r\n", b"\n")
    summary.write_bytes(published.replace(b"[SYN]", b"[SYN,ACK]", 1))
    before = _summaries(copy, regen)
    assert regen.main(["regen_summaries.py", "--check"], root=copy) == 1
    assert (
        capsys.readouterr().out == f"{stale}/summary.txt is not what link_pcap.py reads from its link.pcap\n"
    )
    assert _summaries(copy, regen) == before
    assert regen.main(["regen_summaries.py"], root=copy) == 0
    assert capsys.readouterr().out == f"rewrote {stale}/summary.txt\n"
    assert summary.read_bytes() == published
    assert _summaries(copy, regen) == {**before, stale: published}
    assert regen.main(["regen_summaries.py", "--check"], root=copy) == 0
    assert regen.main(["regen_summaries.py"], root=copy) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "all 4 summaries are what their tools read from their captures"
    )


def test_regen_summaries_takes_a_crlf_checkout_but_not_a_lost_newline_or_another_encoding(
    root, tmp_path, monkeypatch, capsys
):
    """git holds each summary with LF line endings, and a Windows checkout may write CRLF, so both
    pass. A missing last newline, an extra blank line, two carriage returns before each newline,
    or UTF-16 does not."""
    regen = _regen_summaries(root, monkeypatch)
    copy = _published_copy(root, tmp_path, regen)
    summary = copy / "fixtures/lab-2026-11-20/bgp-holdtimer-pcap" / "summary.txt"
    lf = summary.read_bytes().replace(b"\r\n", b"\n")
    for text, code in (
        (lf, 0),
        (lf.replace(b"\n", b"\r\n"), 0),
        (lf[:-1], 1),
        (lf + b"\n", 1),
        (lf.replace(b"\n", b"\r\r\n"), 1),
        (lf.decode("utf-8").encode("utf-16"), 1),
    ):
        summary.write_bytes(text)
        assert regen.main(["regen_summaries.py", "--check"], root=copy) == code, text[-40:]
    capsys.readouterr()


def test_regen_summaries_counts_a_missing_summary_as_stale_and_names_them_in_table_order(
    root, tmp_path, monkeypatch, capsys
):
    """The table's last summary is gone and its first has one blank line too many. --check names
    both, in the table's order, and writes neither. Without --check both are written."""
    regen = _regen_summaries(root, monkeypatch)
    copy = _published_copy(root, tmp_path, regen)
    first, last = list(regen.SUMMARIES)[0], list(regen.SUMMARIES)[-1]
    published = {
        directory: data.replace(b"\r\n", b"\n") for directory, data in _summaries(copy, regen).items()
    }
    (copy / first / "summary.txt").write_bytes(published[first] + b"\n")
    (copy / last / "summary.txt").unlink()
    assert regen.main(["regen_summaries.py", "--check"], root=copy) == 1
    assert capsys.readouterr().out == (
        f"{first}/summary.txt is not what bgp_pcap.py reads from its link.pcap\n"
        f"{last}/summary.txt is not what link_pcap.py reads from its link.pcap\n"
    )
    assert (copy / first / "summary.txt").read_bytes() == published[first] + b"\n"
    assert not (copy / last / "summary.txt").exists()
    assert regen.main(["regen_summaries.py"], root=copy) == 0
    assert capsys.readouterr().out == f"rewrote {first}/summary.txt\nrewrote {last}/summary.txt\n"
    assert (copy / first / "summary.txt").read_bytes() == published[first]
    assert (copy / last / "summary.txt").read_bytes() == published[last]


def test_regen_summaries_refuses_a_capture_directory_its_table_does_not_list(
    root, tmp_path, monkeypatch, capsys
):
    """A published capture with no row would go unchecked while the script said every summary
    was right. So a fixtures/lab-*/*-pcap directory that holds a link.pcap and has no row ends
    the run with exit 2, before any summary is written. One with no link.pcap is not a capture."""
    regen = _regen_summaries(root, monkeypatch)
    copy = _published_copy(root, tmp_path, regen)
    stale = copy / "fixtures/lab-2026-11-21/ibgp-pcap" / "summary.txt"
    stale.write_bytes(stale.read_bytes() + b"one more line\n")
    (copy / "fixtures/lab-2026-11-21/notes-pcap").mkdir()
    (copy / "fixtures/lab-2026-11-21/notes-pcap" / "summary.txt").write_bytes(b"no capture here\n")
    before = _summaries(copy, regen)
    assert regen.main(["regen_summaries.py", "--check"], root=copy) == 1
    capsys.readouterr()
    for unlisted in ("fixtures/lab-2026-11-21/zz-new-pcap", "fixtures/lab-2026-11-20/a-new-pcap"):
        (copy / unlisted).mkdir()
        shutil.copy(copy / "fixtures/lab-2026-11-21/ibgp-pcap" / "link.pcap", copy / unlisted / "link.pcap")
    for argv in (["regen_summaries.py", "--check"], ["regen_summaries.py"]):
        assert regen.main(argv, root=copy) == 2
        assert capsys.readouterr().out.splitlines() == [
            f"regen_summaries.py: {unlisted} holds a link.pcap and is not in SUMMARIES"
            for unlisted in ("fixtures/lab-2026-11-20/a-new-pcap", "fixtures/lab-2026-11-21/zz-new-pcap")
        ]
    assert _summaries(copy, regen) == before


def test_regen_summaries_exits_2_when_a_capture_or_a_summary_cannot_be_read_or_written(
    root, tmp_path, monkeypatch, capsys
):
    """Exit 1 is for a summary that differs. A file the script cannot read or write is not that,
    so it ends in exit 2 with one line, not in a traceback, which also exits 1."""
    regen = _regen_summaries(root, monkeypatch)
    copy = _published_copy(root, tmp_path, regen)
    stale = "fixtures/lab-2026-11-20/bgp-holdtimer-pcap"
    (copy / stale / "summary.txt").write_bytes(b"stale\n")
    before = _summaries(copy, regen)
    locked = "fixtures/lab-2026-11-21/ibgp-pcap"
    read_bytes, write_bytes = regen.Path.read_bytes, regen.Path.write_bytes

    def refuse(name, real):
        def call(path, *args):
            if path.name == name and path.parent.name == "ibgp-pcap":
                raise PermissionError(13, "Permission denied")
            return real(path, *args)

        return call

    for name, line in (
        ("link.pcap", f"regen_summaries.py: cannot read {locked}/link.pcap: [Errno 13] Permission denied\n"),
        ("summary.txt", "regen_summaries.py: cannot read a summary.txt: [Errno 13] Permission denied\n"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(regen.Path, "read_bytes", refuse(name, read_bytes))
            for argv in (["regen_summaries.py", "--check"], ["regen_summaries.py"]):
                assert regen.main(argv, root=copy) == 2
                assert capsys.readouterr().out == line
    assert _summaries(copy, regen) == before
    (copy / locked / "summary.txt").write_bytes(b"stale too\n")
    with monkeypatch.context() as patch:
        patch.setattr(regen.Path, "write_bytes", refuse("summary.txt", write_bytes))
        assert regen.main(["regen_summaries.py"], root=copy) == 2
    assert capsys.readouterr().out == (
        f"rewrote {stale}/summary.txt\n"
        f"regen_summaries.py: cannot write {locked}/summary.txt: [Errno 13] Permission denied\n"
    )


def test_regen_summaries_writes_nothing_when_a_tool_refuses_a_capture_or_a_row_has_none(
    root, tmp_path, monkeypatch, capsys
):
    """Each tool runs in this process, so a refusal comes back as exit 2 with its line on the
    screen and never lands in a summary.txt. No summary is written then, not even a stale one
    listed before the refused capture."""
    regen = _regen_summaries(root, monkeypatch)
    copy = _published_copy(root, tmp_path, regen)
    stale = copy / "fixtures/lab-2026-11-21/ibgp-pcap" / "summary.txt"
    stale.write_bytes(stale.read_bytes() + b"one more line\n")
    refused = "fixtures/lab-2026-11-21/ospf-deadtimer-pcap"
    frame = _frame("1.1.1.1", 11000, "1.1.1.2", 179, 1, 0x10)
    (copy / refused / "link.pcap").write_bytes(_pcap([(1.0, frame[:40])], original={0: len(frame)}))
    before = _summaries(copy, regen)
    for argv in (["regen_summaries.py", "--check"], ["regen_summaries.py"]):
        assert regen.main(argv, root=copy) == 2
        assert capsys.readouterr().out == (
            f"regen_summaries.py: link_pcap.py refuses {refused}/link.pcap:"
            f" frame 1 was cut short by the capture: 40 of its {len(frame)} bytes are in the file\n"
        )
    assert _summaries(copy, regen) == before
    (copy / refused / "link.pcap").unlink()
    for argv in (["regen_summaries.py", "--check"], ["regen_summaries.py"]):
        assert regen.main(argv, root=copy) == 2
        assert capsys.readouterr().out == f"regen_summaries.py: {refused} has no link.pcap\n"
    assert _summaries(copy, regen) == before


def test_ospf_deadtimer_pcap_shows_r1s_hellos_drop_r2_while_r2s_still_list_r1(root):
    """On the wire: every Hello carries hello 1 and dead 4. R1's Hellos list 2.2.2.2 up to 9.206 s,
    list no neighbor from 10.134 s to 112.223 s, and list 2.2.2.2 again after that. Every Hello R2
    sends, before, during and after, lists 1.1.1.1. No other OSPF packet appears until 112.237 s,
    and from then on the DR and BDR are swapped (R2 DR, R1 BDR; the capture began with R1 DR).
    Inferred, not on the wire: R1 stopped accepting R2's Hellos (the ACL) and dropped R2 when its
    dead interval ran out. The capture is taken outside both routers and cannot show what R1
    accepted."""
    lines = _summary(root, "ospf-deadtimer")
    hellos = [line for line in lines if "OSPF Hello " in line]
    assert hellos and all(" hello 1 dead 4 " in line for line in hellos)
    r1 = [line for line in hellos if " rid 1.1.1.1 " in line]
    r2 = [line for line in hellos if " rid 2.2.2.2 " in line]
    assert len(r1) + len(r2) == len(hellos)
    assert all(line.endswith(" neighbors 1.1.1.1") for line in r2)
    empty = [_at(line) for line in r1 if line.endswith(" neighbors none")]
    assert (empty[0], empty[-1]) == (10.134, 112.223)
    assert [line for line in r1 if empty[0] <= _at(line) <= empty[-1]] == [
        line for line in r1 if line.endswith(" neighbors none")
    ]
    assert all(line.endswith(" neighbors 2.2.2.2") for line in r1 if not empty[0] <= _at(line) <= empty[-1])
    assert max(_at(line) for line in r1 if _at(line) < empty[0]) == 9.206
    assert min(_at(line) for line in lines if "OSPF" in line and "OSPF Hello " not in line) == 112.237
    assert " dr 1.1.1.1 bdr 1.1.1.2 " in hellos[0]
    assert all(" dr 1.1.1.2 bdr 1.1.1.1 " in line for line in hellos if _at(line) > 113)


def test_ibgp_pcap_shows_no_notification_during_the_outage_and_a_late_one_on_the_old_connection(root):
    """On the wire: the iBGP session runs on 10.255.255.1:64623 to 10.255.255.2:179, and its last
    segment before the gap is at 10.111 s. No port-179 segment of any kind follows until 160.533 s,
    so no NOTIFICATION was on the link during the outage, against the written packet prediction.
    Then R1 opens a new connection from port 65081, and both OPENs carry hold 9. The capture's one
    NOTIFICATION comes at 172.029 s, after those OPENs: 4/0 Hold Timer Expired from 10.255.255.2,
    on the old connection, and 10.255.255.1 answers it with a reset. Inferred, not on the wire:
    those bytes had waited in R2 since the outage. Nothing on the link shows how R1's side of the
    old session ended."""
    lines = _summary(root, "ibgp")
    bgp = [line for line in lines if ":179 " in line]
    resumed = next(n for n, line in enumerate(bgp) if _at(line) > 10.111)
    assert _at(bgp[resumed - 1]) == 10.111
    assert all("10.255.255.1:64623 " in line and "10.255.255.2:179 " in line for line in bgp[:resumed])
    assert not any("NOTIFICATION" in line for line in bgp[:resumed])
    assert _at(bgp[resumed]) == 160.533
    assert bgp[resumed].split()[1:] == ["10.255.255.1:65081", "->", "10.255.255.2:179", "[SYN]"]
    opens = [line for line in bgp if "  OPEN " in line]
    assert [line.split("  OPEN ")[-1] for line in opens] == [
        "AS 65010 hold 9 id 1.1.1.1",
        "AS 65010 hold 9 id 2.2.2.2",
    ]
    assert all("10.255.255.1:65081" in line for line in opens)
    notifications = [n for n, line in enumerate(lines) if "NOTIFICATION" in line]
    assert len(notifications) == 1
    late = lines[notifications[0]]
    assert _at(late) == 172.029 > max(_at(line) for line in opens)
    assert "10.255.255.2:179 -> 10.255.255.1:64623 " in late
    assert late.endswith("NOTIFICATION 4/0 Hold Timer Expired")
    assert lines[notifications[0] + 1].split()[1:] == [
        "10.255.255.1:64623",
        "->",
        "10.255.255.2:179",
        "[RST]",
    ]


def test_bgp_vrf_pcap_shows_r2s_notification_on_vlan_100_while_the_untagged_session_runs_on(
    root, monkeypatch
):
    """On the wire: the vrf NCV session rides 802.1Q VLAN 100 and the default-VRF session is
    untagged, between the same two addresses. R1 sends nothing on VLAN 100 from 3.709 s until it
    opens a new connection at 117.336 s, and both new VLAN-100 OPENs carry hold 9. R2 sends
    NOTIFICATION 4/0 Hold Timer Expired on VLAN 100 at 13.312 s. The NOTIFICATION shows again at
    21.189 s, marked as a retransmission: that segment starts at the TCP sequence number of R2's
    unanswered keepalive at 6.144 s and ends with the 13.312 s NOTIFICATION's bytes, so TCP
    resent them in one larger segment. R2 sent one NOTIFICATION. The decoder marks it because
    each of its positions holds the byte first seen there; this test also rebuilds the flow's
    earlier bytes from the capture, apart from the decoder, and checks that the 13.164 s and
    21.189 s segments carry exactly those bytes. Through the whole
    capture the untagged session carries only keepalives and ACKs, never more than 3.1 s apart
    either way. Inferred, not on the wire: R1 ended the VRF session when its subinterface went
    down; the capture cannot show what R1 never sent."""
    lines = _summary(root, "bgp-vrf")
    tagged = [line for line in lines if line.split()[1:3] == ["vlan", "100"]]
    untagged = [line for line in lines if "vlan" not in line]
    assert len(tagged) + len(untagged) == len(lines)
    notifications = [line for line in lines if "NOTIFICATION" in line]
    assert [_at(line) for line in notifications] == [13.312, 21.189]
    assert all(line in tagged and "  1.1.1.2:179 -> 1.1.1.1:41395  " in line for line in notifications)
    assert notifications[0].endswith("NOTIFICATION 4/0 Hold Timer Expired")
    assert notifications[1].endswith("NOTIFICATION 4/0 Hold Timer Expired  (retransmission)")
    r2_flow = [line for line in tagged if "  1.1.1.2:179 -> 1.1.1.1:41395  " in line]
    assert [_at(line) for line in r2_flow if "(retransmission" in line] == [7.147, 9.153, 13.164, 21.189]
    assert all(line.endswith(("[PSH,ACK]  KEEPALIVE", "[ACK]")) for line in untagged)
    for source in ("1.1.1.1:12085", "1.1.1.2:179"):
        keepalives = [
            _at(line) for line in untagged if line.split()[1] == source and line.endswith("KEEPALIVE")
        ]
        assert keepalives[0] < 3.709 and keepalives[-1] > 117.336
        assert max(b - a for a, b in itertools.pairwise(keepalives)) < 3.1
    r1_tagged = [_at(line) for line in tagged if line.split()[3].startswith("1.1.1.1:")]
    assert 3.709 in r1_tagged and 117.336 in r1_tagged
    assert not [t for t in r1_tagged if 3.709 < t < 117.336]
    opens = [line for line in tagged if "  OPEN " in line]
    assert [line.split("  OPEN ")[-1] for line in opens] == [
        "AS 65001 hold 9 id 1.1.1.1",
        "AS 65002 hold 9 id 2.2.2.2",
    ]
    assert all("1.1.1.1:62426" in line for line in opens)

    bgp_pcap = _link_pcap(root, monkeypatch).bgp_pcap
    pcap = (_pcap_dir(root, "bgp-vrf") / "link.pcap").read_bytes()
    start, r2_data = _flow_data(bgp_pcap, pcap, (100, "1.1.1.2", 179, "1.1.1.1", 41395))
    keepalive, notification, again = (_sent_at(start, r2_data, when) for when in (6.144, 13.312, 21.189))
    assert again.seq == keepalive.seq
    assert again.payload.endswith(notification.payload)
    assert notification.seq == again.seq + len(again.payload) - len(notification.payload)
    for resend in (_sent_at(start, r2_data, 13.164), again):
        _assert_resends_earlier_bytes(r2_data, resend)


NUMBERS = {
    "Two": 2,
    "Three": 3,
    "Four": 4,
    "Five": 5,
    "Six": 6,
    "Seven": 7,
    "Eight": 8,
    "Nine": 9,
    "Ten": 10,
    "Eleven": 11,
    "Twelve": 12,
    "Thirteen": 13,
    "Fourteen": 14,
    "Fifteen": 15,
    "Sixteen": 16,
    "Seventeen": 17,
    "Eighteen": 18,
    "Nineteen": 19,
    "Twenty": 20,
}


def test_the_count_words_name_each_number_from_two_to_twenty_once_in_order():
    """The run count test reads its number from this table, so a word off by one would pass a
    wrong count once the runs reach it."""
    assert list(NUMBERS.values()) == list(range(2, 21))


def test_the_readme_counts_the_live_runs_its_table_lists(root):
    """The live-lab section opens with how many runs there were, above a table with one row per
    run; a new run adds a row, and the count in the sentence has to follow it."""
    readme = (root / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("### Live lab") :]
    count = re.match(r"### Live lab[^\n]*\n\n(\w+) runs,", section)
    assert count, "the live-lab section no longer opens with its run count"
    table = section[section.index("| Date | Change |") :].split("\n\n")[0]
    rows = [line for line in table.splitlines() if re.match(r"\| \d{4}-\d{2}-\d{2} ", line)]
    assert NUMBERS[count.group(1)] == len(rows)


COUNT_WORDS = {1: "one", **{number: word.lower() for word, number in NUMBERS.items()}}


def _runs(count):
    """A count of runs in words, as the README writes it: "one run", "two runs"."""
    return f"{COUNT_WORDS[count]} run" if count == 1 else f"{COUNT_WORDS[count]} runs"


def _one_line(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def test_the_readme_and_explain_count_runs_configs_and_r3s_as_the_fixtures_hold_them(root):
    """The README and docs/EXPLAIN.md give counts that a new run changes and that no other test
    reads from them: the live runs, those whose findings were predicted, the published configs the
    config count was checked on, the post and restored comparisons that list no interface, the runs
    that took a restored capture, the interfaces that went down and how many of them an operator shut,
    and the runs that captured each kind of R3. Each sentence is built
    here from the fixtures and the tables above, so a published run cannot leave one behind. On
    2026-12-20 every one of them had to be found by hand."""
    word = COUNT_WORDS
    runs = sorted(
        (path.parents[1].name.removeprefix("lab-"), path.parent.name)
        for path in (root / "fixtures").glob("lab-*/*/pre")
    )
    assert {(f"lab-{day}", run) for day, run in runs} == set(UNNAMED_STATUS_CHANGES)
    total = word[len(runs)]
    readme, explain = _one_line(root / "README.md"), _one_line(root / "docs" / "EXPLAIN.md")
    assert f"sanitized captures from {total} live runs against a Cisco DevNet" in readme
    assert f"are sanitized captures from {total} DevNet CML runs, all in one" in explain
    # The README counts its runs twice: in the summary, held above, and at the start of the live-lab
    # section, held by the test above this one. A third count would be one that no test reads.
    assert len(re.findall(rf"\b{total} (?:live |lab )?runs\b", readme, re.I)) == 2, (
        "the README counts the runs in a place no test holds"
    )
    # A closed range of days, so a later run leaves it true. The two runs of 2026-09-12 had no
    # prediction; each later day's SOURCE.md says its prediction was merged before the run. Of the counts
    # here, this one and the one of restored captures also cover the SR Linux run.
    folders = {day: f"lab-{day}" for day, _ in runs} | {"2026-12-23": "srlinux-2026-12-23"}
    days = [*(day for day, _ in runs), "2026-12-23"]
    predicted = [day for day in days if "2026-09-18" <= day <= "2026-12-23"]
    merged_before = {
        day
        for day, folder in folders.items()
        if re.search(
            r"merged (the day )?before (the run|it ran)",
            _one_line(root / "fixtures" / folder / "SOURCE.md"),
        )
    }
    assert set(predicted) <= merged_before and "2026-09-12" not in merged_before
    assert (
        f"For the {word[len(predicted)]} runs from {predicted[0]} to {predicted[-1]}, the expected" in readme
    )

    configs = sum(len(json.loads(path.read_text(encoding="utf-8"))) for path in _ios_configs(root))
    assert f"captures. In all {configs} of their configs, every line the count skips" in readme

    listing = sum(any(devices.values()) for devices in UNNAMED_STATUS_CHANGES.values())
    assert f"{word[listing]} post comparisons list one R1 interface each" in readme
    others = word[len(runs) - listing]
    restored = word[len(list((root / "fixtures").glob("lab-*/*/restored")))]
    stages = [path.parent.name for path in (root / "fixtures").rglob("SOURCE.json")]
    assert stages.count("pre") - stages.count("restored") == 1
    assert "All but one took one more capture after the change was undone" in readme
    assert f"The other {others} post comparisons and all {restored} restored comparisons list none." in readme

    listed = [case.values[3] for case in SHUT_INTERFACES]
    down = [*listed, *(name for names in PREDICTED_DOWN.values() for name in names)]
    shut = [name for name in down if name != "Tunnel100"]
    times = word[len(shut)]
    assert (
        f"In post they give {word[len(down)]}. {times.capitalize()} are one for each time an operator shut an"
        f" interface down: {word[len(set(shut))]} interfaces, all on R1, in {times} runs."
    ) in readme
    assert f"In {word[len(listed)]} of those {times} runs no rule named a status" in readme
    named = word[len(down) - len(listed)]
    assert f"It gave {named} findings in {word[len(PREDICTED_DOWN)]} published runs" in explain

    versions = [
        re.search(r"^version (\S+)$", config["R3"]["running"], re.M).group(1)
        for path in (root / "fixtures").glob("lab-*/*/pre/config.json")
        if "R3" in (config := json.loads(path.read_text(encoding="utf-8")))
    ]
    with_r3 = len(versions)
    on_cat8000v, on_iosv = versions.count("17.15"), versions.count("15.9")
    assert f"{word[with_r3].capitalize()} runs also captured R3" in readme
    assert f"R3, in {_runs(with_r3)} only" in readme
    assert (
        f"and on a Catalyst 8000V (R3, in {_runs(on_cat8000v)}), and classic IOS 15.9 on IOSv (R3, in"
        f" {_runs(on_iosv)})"
    ) in readme
    assert (
        f"{word[with_r3].capitalize()} also captured a third router: {word[on_iosv]} running classic IOS"
        f" 15.9 on IOSv, and {word[on_cat8000v]} running IOS XE 17.15 on a Catalyst 8000V."
    ) in explain


def test_the_predicted_run_page_gives_the_counts_and_times_of_the_record(root):
    """docs/PREDICTED-RUN.md tells the 2026-12-20 run to a reader who is not a network engineer. Its
    table's counts add up to the prediction, policy by policy. Its count of checklist entries, and of
    those that held, come from the intent. Each clock time of the run, and the commit the run used,
    is in the run's SOURCE.md, and so is the minute the session started. The dates of the commits are
    git's: see the test below this one."""
    lab = root / "fixtures" / "lab-2026-12-20"
    page = (root / "docs" / "PREDICTED-RUN.md").read_text(encoding="utf-8")
    one_line = " ".join(page.split())
    predicted = Counter(
        line.split()[0]
        for line in (lab / "expect-second-platform-cat8000v.txt").read_text(encoding="utf-8").splitlines()
        if line.startswith("V_")
    )
    table = Counter()
    for policy, count in re.findall(r"^\| .+ \| `(V_[A-Z]+)` \| (\d+) \|$", page, re.M):
        table[policy] += int(count)
    assert table == predicted and sum(predicted.values()) == 10
    intent = load_intent(lab / "intent-second-platform-cat8000v.yaml")
    lines = sum(len(rule.lines) for rule in (*intent.must_include, *intent.must_absent))
    parts = (len(intent.adjacencies), len(intent.routes), len(intent.interfaces), lines)
    word = COUNT_WORDS
    assert f"had {sum(parts)} entries for R1 and R3: {word[parts[0]]} neighbors" in one_line
    assert f"{word[parts[1]]} routes that must exist, {word[parts[2]]} interfaces" in one_line
    assert f"and {word[parts[3]]} configuration lines" in one_line
    assert f"The other {word[sum(parts) - 10]} entries of the checklist held" in one_line
    source = (lab / "SOURCE.md").read_text(encoding="utf-8")
    times = re.findall(r"\b\d\d:\d\d:\d\d\b", page)
    assert len(times) == 5 and [time for time in times if time not in source] == []
    assert "The lab session started at 19:57 on 2026-12-20" in one_line and "19:57:15 to" in source
    assert "`8827097`" in page and "`ed2f49f`" in page and "8827097" in source and "ed2f49f" in source


def test_the_predicted_run_page_dates_each_commit_as_git_does(root):
    """The page's table gives each commit of the prediction the date `git log` prints for it, in
    the commit's own time zone, and says the run's commit already held all three. It also says that
    the last one's prediction and the copy beside the evidence hold the same findings. Git is asked
    here, so this runs only where the clone holds those commits. A shallow clone, as CI's is, and a
    copy without its history skip it."""

    def git(*words):
        return subprocess.run(["git", "-C", str(root), *words], capture_output=True, text=True)

    page = (root / "docs" / "PREDICTED-RUN.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d{4}-\d\d-\d\d \d\d:\d\d) \| \[`([0-9a-f]{7})`\]", page, re.M)
    commits = [commit for _, commit in rows]
    assert commits == ["300f486", "7d5ba5a", "ed2f49f"]
    used = re.search(r"at commit\s+\[`([0-9a-f]{7})`\]", page).group(1)
    if shutil.which("git") is None or any(
        git("cat-file", "-e", f"{commit}^{{commit}}").returncode for commit in [used, *commits]
    ):
        pytest.skip("this clone does not hold the commits the page names")
    for date, commit in rows:
        dated = git("log", "-1", "--format=%ad", "--date=format:%Y-%m-%d %H:%M", commit).stdout.strip()
        assert dated == date, commit
        assert git("merge-base", "--is-ancestor", commit, used).returncode == 0, commit

    def findings(text):
        return [line for line in text.splitlines() if line.startswith("V_")]

    name = "expect-second-platform-cat8000v.txt"
    committed = findings(git("show", f"{commits[-1]}:scripts/lab/{name}").stdout)
    copy = findings((root / "fixtures" / "lab-2026-12-20" / name).read_text(encoding="utf-8"))
    assert committed == copy and len(copy) == 10
    assert "holds the same ten lines under a comment reworded after the run" in " ".join(page.split())


def test_the_commands_of_the_predicted_run_page_do_what_the_page_says(root, tmp_path, capsys):
    """The page's "Check it yourself" block. Its second command is run here through main() and
    exits 1 with ten findings. Its third is run through check_findings.py's main(), on the report
    the second one wrote and the prediction the page names, and exits 0. The first asks git for
    the prediction at a commit, which a shallow clone cannot answer, so only its words are read.
    Paths are taken from the repository's root, and the report goes to a folder of the test's own."""
    page = (root / "docs" / "PREDICTED-RUN.md").read_text(encoding="utf-8")
    block = re.search(r"```bash\n(.*?)```", page, re.S).group(1).replace("\\\n", " ")
    show, diff, check = [line.split() for line in block.splitlines() if line.strip()]
    assert show == ["git", "show", "ed2f49f:scripts/lab/expect-second-platform-cat8000v.txt"]
    assert diff[:4] == ["python3", "-m", "ncv", "diff"] and diff[-2] == "--report"
    assert check[:2] == ["python3", "scripts/lab/check_findings.py"]
    assert check[2] == f"{diff[-1]}/report.json"

    def here(word):
        return str(root / word) if (root / word).exists() else word

    assert main([*(here(word) for word in diff[3:-1]), str(tmp_path / "report")]) == 1
    assert json.loads(capsys.readouterr().out)["finding_count"] == 10
    checker = _load_script(root, "check_findings.py")
    assert checker.main([check[1], str(tmp_path / "report" / "report.json"), here(check[3])]) == 0
    assert "10 findings, as " in capsys.readouterr().out
    one_line = " ".join(page.split())
    assert "The second exits 1 with ten findings. The third compares the two and exits 0." in one_line
