"""Policy evaluation: required evidence, inclusive limits, and config drift."""

from __future__ import annotations

import dataclasses
import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace

import pytest

from ncv import policy
from ncv.intent import Adjacency, ConfigRule, Intent, InterfaceRule, Route
from ncv.policy import Finding, Words, evaluate


def test_demo_fixtures_find_five_classes(demo_intent, pre_snapshot, post_snapshot):
    findings = evaluate(demo_intent, pre_snapshot, post_snapshot)
    assert Counter(f.policy_id for f in findings) == {
        "V_ADJ": 3,
        "V_ROUTE": 2,
        "V_ERR": 1,
        "V_OPER": 1,
        "V_DRIFT": 2,
    }
    assert len(findings) == 9


def test_clean_pair_is_silent(demo_intent, pre_snapshot):
    assert evaluate(demo_intent, pre_snapshot, pre_snapshot) == []


@pytest.mark.parametrize("mutation", ["missing_interface", "missing_counter", "null_counter"])
def test_missing_counters_are_findings(demo_intent, pre_snapshot, mutation):
    post = deepcopy(pre_snapshot)
    interfaces = post["interface"]["r1"]["interfaces"]
    if mutation == "missing_interface":
        interfaces.clear()
    elif mutation == "missing_counter":
        del interfaces["GigabitEthernet0/1"]["crc"]
    else:
        interfaces["GigabitEthernet0/1"]["crc"] = None
    (finding,) = [f for f in evaluate(demo_intent, pre_snapshot, post) if f.policy_id == "V_ERR"]
    assert finding.policy_id == "V_ERR"
    assert finding.before == {"in_errors": 0, "crc": 0}
    assert finding.after["crc"] is None


@pytest.mark.parametrize(
    "field,value", [("interface", "GigabitEthernet0/2"), ("interface", None), ("state", "UP")]
)
def test_adjacency_requires_full_on_requested_interface(demo_intent, pre_snapshot, field, value):
    post = deepcopy(pre_snapshot)
    post["ospf"]["r1"]["neighbors"]["10.0.12.2"][field] = value
    (finding,) = evaluate(demo_intent, pre_snapshot, post)
    assert finding.policy_id == "V_ADJ"
    assert finding.after[field] == value


@pytest.mark.parametrize(
    "field,value", [("state", "Idle"), ("state", None), ("vrf", "mgmt"), ("remote_as", 65101)]
)
def test_bgp_peer_must_be_established_in_the_declared_vrf_and_as(demo_intent, pre_snapshot, field, value):
    post = deepcopy(pre_snapshot)
    post["bgp"]["r1"]["neighbors"]["203.0.113.1"][field] = value
    (finding,) = evaluate(demo_intent, pre_snapshot, post)
    assert (finding.policy_id, finding.path) == ("V_ADJ", "bgp.neighbors.203.0.113.1")
    assert finding.after[field] == value
    assert "remote AS 65100" in finding.why


def test_bgp_state_is_case_insensitive_and_a_lost_peer_is_a_finding(demo_intent, pre_snapshot):
    post = deepcopy(pre_snapshot)
    post["bgp"]["r1"]["neighbors"]["203.0.113.1"]["state"] = "established"
    assert evaluate(demo_intent, pre_snapshot, post) == []
    post["bgp"]["r1"]["neighbors"].clear()
    (finding,) = evaluate(demo_intent, pre_snapshot, post)
    assert finding.policy_id == "V_ADJ"
    assert finding.after is None


def test_bgp_vrf_and_remote_as_are_checked_only_when_declared(demo_intent, pre_snapshot):
    intent = replace(demo_intent, adjacencies=(Adjacency("r1", "bgp", "203.0.113.1"),))
    post = deepcopy(pre_snapshot)
    post["bgp"]["r1"]["neighbors"]["203.0.113.1"].update(vrf="mgmt", remote_as=65999)
    assert evaluate(intent, pre_snapshot, post) == []


def test_counter_limits_are_inclusive_absolute_values(demo_intent, pre_snapshot):
    post = deepcopy(pre_snapshot)
    rec = post["interface"]["r1"]["interfaces"]["GigabitEthernet0/1"]
    rec.update(in_errors=10, crc=5)
    assert evaluate(demo_intent, pre_snapshot, post) == []
    rec["in_errors"] = 11
    assert [f.policy_id for f in evaluate(demo_intent, post, post)] == ["V_ERR"]


def test_config_matches_full_trimmed_lines(demo_intent, pre_snapshot):
    intent = replace(
        demo_intent,
        must_include=(ConfigRule("r1", ("ntp server 192.0.2.1",)),),
        must_absent=(ConfigRule("r1", ("username left",)),),
    )
    post = deepcopy(pre_snapshot)
    post["config"]["r1"]["running"] = "ntp server 192.0.2.10\nusername leftover\n"
    (finding,) = evaluate(intent, pre_snapshot, post)
    assert finding.path.endswith("must_include")
    post["config"]["r1"]["running"] += "  ntp server 192.0.2.1  \n"
    assert evaluate(intent, pre_snapshot, post) == []


def test_absence_cannot_be_proven_without_config(demo_intent, pre_snapshot):
    intent = replace(demo_intent, must_include=())
    post = deepcopy(pre_snapshot)
    del post["config"]["r1"]
    (finding,) = evaluate(intent, pre_snapshot, post)
    assert finding.policy_id == "V_DRIFT"
    assert finding.after is None


def test_config_rules_share_evidence_but_not_across_evaluations(demo_intent, pre_snapshot, monkeypatch):
    intent = replace(
        demo_intent,
        must_include=(ConfigRule("r1", ("ntp server 192.0.2.1",)),),
        must_absent=(ConfigRule("r1", ("username left",)),),
    )
    post = deepcopy(pre_snapshot)
    post["config"]["r1"]["running"] = "ntp server 192.0.2.1\n"

    splits: list[str] = []
    original = policy._config_lines

    def counting(snap, device):
        splits.append(device)
        return original(snap, device)

    monkeypatch.setattr(policy, "_config_lines", counting)

    assert evaluate(intent, pre_snapshot, post) == []
    # r1 is split once per snapshot and shared by both rule groups, not split four times.
    assert splits == ["r1", "r1"]

    assert evaluate(intent, pre_snapshot, post) == []
    # A later evaluation re-reads the snapshots instead of reusing the first one's sets.
    assert splits == ["r1", "r1", "r1", "r1"]


def test_missing_config_is_reported_once_across_rule_groups(demo_intent, pre_snapshot):
    intent = replace(
        demo_intent,
        must_include=(ConfigRule("r1", ("ntp server 192.0.2.1",)),),
        must_absent=(ConfigRule("r1", ("username left",)),),
    )
    post = deepcopy(pre_snapshot)
    del post["config"]["r1"]
    (finding,) = evaluate(intent, pre_snapshot, post)
    assert finding.policy_id == "V_DRIFT"
    assert finding.path == "config.running"
    assert finding.before is True
    assert finding.after is None


# Interface rules that name an oper_status, against interface snapshots built here.
IFACE = "Ethernet0/1"
STATUS_PATH = f"interface.{IFACE}.oper_status"
STATUS_ACTION = "inspect the interface and its configuration in the lab"
STATUS_MISSING = f"{IFACE}: required oper_status evidence missing"


def _iface_snap(record):
    """One interface on r1, or no interface at all when record is None."""
    return {"interface": {"r1": {"interfaces": {} if record is None else {IFACE: record}}}}


def _status(status, in_errors=0, crc=0):
    return _iface_snap({"oper_status": status, "in_errors": in_errors, "crc": crc})


def _status_intent(wanted, **limits):
    """One rule for the interface, holding what a file that named these fields would give it. So
    a wanted status with no limit is a status-only rule, and None with no limit names nothing."""
    rule = InterfaceRule("r1", IFACE, oper_status=wanted, **limits)
    return Intent("status", 1, ("r1",), interfaces=(rule,))


@pytest.mark.parametrize(
    "wanted,captured", [("up", "up"), ("down", "down"), ("up", "UP"), ("down", " Down ")]
)
def test_an_interface_in_the_wanted_state_is_compliant_whatever_the_case(wanted, captured):
    assert evaluate(_status_intent(wanted), _status("up"), _status(captured)) == []


@pytest.mark.parametrize("wanted,captured", [("up", "down"), ("down", "up")])
def test_an_interface_in_the_other_state_is_a_finding(wanted, captured):
    findings = evaluate(_status_intent(wanted), _status(wanted), _status(captured))
    assert findings == [
        Finding(
            policy_id="V_OPER",
            device="r1",
            path_parts=(Words("interface."), IFACE, Words(".oper_status")),
            before=wanted,
            after=captured,
            why_parts=(IFACE, Words(" must be "), wanted, Words(", is "), captured),
            action=STATUS_ACTION,
        )
    ]
    assert [(f.path, f.why) for f in findings] == [
        (STATUS_PATH, f"{IFACE} must be {wanted}, is {captured}"),
    ]


@pytest.mark.parametrize("wanted", ["up", "down"])
def test_an_interface_gone_from_post_is_missing_evidence_for_either_wanted_state(wanted):
    """A down rule does not pass when the interface is gone: no record is no evidence. The rule
    names no limit, so the status is all it checks and this is its one finding."""
    (oper,) = evaluate(_status_intent(wanted), _status("up"), _iface_snap(None))
    assert (oper.policy_id, oper.path, oper.before, oper.after, oper.why) == (
        "V_OPER",
        STATUS_PATH,
        "up",
        None,
        STATUS_MISSING,
    )


@pytest.mark.parametrize("wanted", ["up", "down"])
def test_a_status_word_other_than_up_or_down_is_a_finding_for_either_wanted_state(wanted):
    """No published capture holds a third word. One would match neither wanted state, and the
    finding quotes it as captured."""
    (finding,) = evaluate(_status_intent(wanted), _status("up"), _status("Testing"))
    assert (finding.policy_id, finding.after, finding.why) == (
        "V_OPER",
        "Testing",
        f"{IFACE} must be {wanted}, is Testing",
    )


@pytest.mark.parametrize("captured", [None, "", "  "])
def test_a_null_or_blank_status_is_missing_evidence(captured):
    (finding,) = evaluate(_status_intent("up"), _status("up"), _status(captured))
    assert (finding.policy_id, finding.after, finding.why) == ("V_OPER", captured, STATUS_MISSING)


def test_a_rule_that_names_no_status_gives_no_v_oper_for_a_down_interface():
    assert evaluate(_status_intent(None), _status("up"), _status("down")) == []


# How a V_OPER reason ends when the post record holds `enabled`, the admin state a collector read. The
# records are built here. The captures of 2026-12-22 and the SR Linux ones of 2026-12-23 hold the field
# too, and tests/test_lab_evidence.py and tests/test_srlinux_evidence.py replay the reasons they give.
MARKED_DOWN = "; the post snapshot marks it administratively down or deleted"
NOT_MARKED_DOWN = "; the post snapshot does not mark it administratively down"


def _admin(status, *enabled, **counters):
    """One interface on r1 with that oper_status, holding `enabled` only when one is given."""
    record = {"oper_status": status, "in_errors": 0, "crc": 0, **counters}
    return _iface_snap({**record, "enabled": enabled[0]} if enabled else record)


def _all_but_the_reason(finding):
    names = {field.name for field in dataclasses.fields(finding)} | {"path"}
    return {name: getattr(finding, name) for name in names - {"why", "why_parts"}}


@pytest.mark.parametrize("enabled", [True, False, None])
@pytest.mark.parametrize("wanted", ["up", "down"])
def test_a_met_status_rule_gives_no_finding_whatever_the_admin_state_says(wanted, enabled):
    """No rule checks `enabled`. An interface can be `up` and marked administratively down: Genie
    reads that from an IOS XE tunnel's line."""
    assert evaluate(_status_intent(wanted), _admin(wanted), _admin(wanted, enabled)) == []


@pytest.mark.parametrize("enabled,ending", [(False, MARKED_DOWN), (True, NOT_MARKED_DOWN), (None, "")])
@pytest.mark.parametrize("wanted,status", [("up", "down"), ("down", "up"), ("up", None), ("down", " ")])
def test_the_admin_state_changes_the_end_of_a_status_reason_and_nothing_else(wanted, status, enabled, ending):
    (without,) = evaluate(_status_intent(wanted), _admin(wanted), _admin(status))
    (finding,) = evaluate(_status_intent(wanted), _admin(wanted), _admin(status, enabled))
    assert finding.why == without.why + ending
    assert _all_but_the_reason(finding) == _all_but_the_reason(without)


def test_the_ending_follows_the_post_record_and_not_the_pre_one():
    intent = _status_intent("up")
    whys = [
        finding.why
        for pre, post in [
            (_admin("up", True), _admin("down", False)),
            (_admin("up", False), _admin("down", True)),
            (_admin("up", False), _admin("down")),
        ]
        for finding in evaluate(intent, pre, post)
    ]
    wrong = f"{IFACE} must be up, is down"
    assert whys == [wrong + MARKED_DOWN, wrong + NOT_MARKED_DOWN, wrong]


@pytest.mark.parametrize("enabled", [True, False, None])
def test_the_admin_state_leaves_a_counters_finding_as_it_was(enabled):
    """A rule with a limit and a status, on an interface over the limit and down."""
    intent = _status_intent("up", max_crc=0)
    errors, _ = evaluate(intent, _admin("up"), _admin("down", crc=3))
    marked, oper = evaluate(intent, _admin("up", True), _admin("down", enabled, crc=3))
    assert (errors.policy_id, oper.policy_id) == ("V_ERR", "V_OPER")
    assert marked == errors and marked.why_parts == errors.why_parts


def test_the_readme_quotes_each_ending_as_a_reason_gives_it(root):
    """The README's policy details quote both endings, each in one code span."""
    readme = " ".join((root / "README.md").read_text(encoding="utf-8").split())
    for enabled in (False, True):
        (finding,) = evaluate(_status_intent("up"), _admin("up"), _admin("down", enabled))
        ending = finding.why.removeprefix(f"{IFACE} must be up, is down")
        assert ending.startswith("; ") and f"`{ending}`" in readme, ending


def test_a_status_only_rule_checks_no_counters():
    """IOS XE reports no error counters for a subinterface, so a status-only rule must pass on
    null counters, and fail on the status alone."""
    intent = _status_intent("up")
    assert evaluate(intent, _status("up", None, None), _status("up", None, None)) == []
    assert evaluate(intent, _status("up"), _status("up", 7, 7)) == []
    (finding,) = evaluate(intent, _status("up", None, None), _status("down", 7, 7))
    assert finding.policy_id == "V_OPER"


@pytest.mark.parametrize(
    "wanted,limits,counters,exceeded",
    [
        pytest.param(None, {}, (0, 0), None, id="names-nothing-clean"),
        pytest.param(None, {}, (1, 0), "in_errors=1 (max 0), crc=0 (max 0)", id="names-nothing-in-errors"),
        pytest.param(None, {}, (0, 1), "in_errors=0 (max 0), crc=1 (max 0)", id="names-nothing-crc"),
        pytest.param(None, {"max_in_errors": 5}, (5, 0), None, id="one-limit-met"),
        pytest.param(
            None, {"max_in_errors": 5}, (5, 1), "in_errors=5 (max 5), crc=1 (max 0)", id="one-limit-other-0"
        ),
        pytest.param(
            "up", {"max_crc": 5}, (1, 5), "in_errors=1 (max 0), crc=5 (max 5)", id="status-and-one-limit"
        ),
        pytest.param(
            "up", {"max_crc": 0}, (0, 1), "in_errors=0 (max 0), crc=1 (max 0)", id="status-and-a-limit-of-0"
        ),
    ],
)
def test_a_rule_that_checks_counters_holds_the_limit_it_leaves_out_to_0(wanted, limits, counters, exceeded):
    """A rule that names a limit, or none of the three fields, checks both counters, and a limit
    it does not name is 0. Naming a status beside a limit changes none of that, and a limit of 0
    is a named limit. The interface stays up, so the status never adds a finding here."""
    findings = evaluate(_status_intent(wanted, **limits), _status("up"), _status("up", *counters))
    assert [(f.policy_id, f.why) for f in findings] == (
        [("V_ERR", f"{IFACE} errors {exceeded}")] if exceeded else []
    )


@pytest.mark.parametrize(
    "post,whys",
    [
        pytest.param(
            _status("down", in_errors=2),
            (f"{IFACE} errors in_errors=2 (max 1), crc=0 (max 0)", f"{IFACE} must be up, is down"),
            id="over-the-limit-and-down",
        ),
        pytest.param(
            _iface_snap(None),
            (f"{IFACE}: required counter evidence missing", STATUS_MISSING),
            id="gone-from-post",
        ),
    ],
)
def test_a_rule_with_a_limit_and_a_status_can_give_both_findings_at_two_paths(post, whys):
    """V_ERR first, then V_OPER. An interface gone from post is missing evidence for both."""
    findings = evaluate(_status_intent("up", max_in_errors=1), _status("up"), post)
    assert [(f.policy_id, f.path, f.why) for f in findings] == [
        ("V_ERR", f"interface.{IFACE}.counters", whys[0]),
        ("V_OPER", STATUS_PATH, whys[1]),
    ]


# BGP snapshots keyed by VRF, built here: the demo fixtures and the captures before 2026-11-21 keep
# the flat shape.
PEER = "198.51.100.1"
UP = {"state": "Established", "remote_as": 65010}
DOWN = {"state": "Idle", "remote_as": 65010}
FLAT_DOWN = {"state": "Idle", "vrf": "default", "remote_as": 65010}


def _bgp_snap(node):
    return {"bgp": {"r1": node}}


def _by_vrf(**vrfs):
    return _bgp_snap({"vrfs": {vrf: {"neighbors": {PEER: rec}} for vrf, rec in vrfs.items()}})


def _bgp_intent(*adjacencies):
    return Intent("by-vrf", 1, ("r1",), adjacencies=adjacencies)


@pytest.mark.parametrize(
    "post,vrf,after,path",
    [
        pytest.param(
            _bgp_snap({"neighbors": {PEER: FLAT_DOWN}}),
            "default",
            FLAT_DOWN,
            f"bgp.neighbors.{PEER}",
            id="legacy-vrf-named",
        ),
        pytest.param(
            _bgp_snap({"neighbors": {PEER: FLAT_DOWN}}),
            "",
            FLAT_DOWN,
            f"bgp.neighbors.{PEER}",
            id="legacy-vrf-omitted",
        ),
        pytest.param(
            _by_vrf(default=DOWN, NCV=UP),
            "default",
            DOWN,
            f"bgp.vrfs.default.neighbors.{PEER}",
            id="by-vrf-named",
        ),
        pytest.param(
            _by_vrf(default=UP),
            "NCV",
            None,
            f"bgp.vrfs.NCV.neighbors.{PEER}",
            id="by-vrf-named-vrf-missing",
        ),
        pytest.param(
            _by_vrf(default=DOWN, NCV=UP),
            "",
            DOWN,
            f"bgp.vrfs.default.neighbors.{PEER}",
            id="by-vrf-omitted-in-default",
        ),
        pytest.param(
            _by_vrf(NCV=UP),
            "",
            None,
            f"bgp.vrfs.default.neighbors.{PEER}",
            id="by-vrf-omitted-only-in-another-vrf",
        ),
        pytest.param(
            _bgp_snap({"vrfs": {"default": {"neighbors": {"192.0.2.9": UP}}}}),
            "",
            None,
            f"bgp.vrfs.default.neighbors.{PEER}",
            id="by-vrf-omitted-in-no-vrf",
        ),
    ],
)
def test_bgp_evidence_and_path_follow_the_stored_shape(post, vrf, after, path):
    (finding,) = evaluate(_bgp_intent(Adjacency("r1", "bgp", PEER, vrf=vrf)), post, post)
    assert (finding.policy_id, finding.path, finding.before, finding.after) == ("V_ADJ", path, after, after)


@pytest.mark.parametrize("vrf,post", [("NCV", _by_vrf(NCV=UP)), ("", _by_vrf(default=UP))])
def test_a_by_vrf_record_established_in_its_vrf_is_compliant(vrf, post):
    assert evaluate(_bgp_intent(Adjacency("r1", "bgp", PEER, vrf=vrf, remote_as=65010)), post, post) == []


def test_a_rule_that_names_no_vrf_ignores_the_same_address_in_another_vrf():
    # The default session is up; a VRF neighbor with the same address is down. The rule that
    # names no vrf is about the default session only, so nothing moved for it.
    post = _by_vrf(default=UP, NCV=DOWN)
    assert evaluate(_bgp_intent(Adjacency("r1", "bgp", PEER)), _by_vrf(default=UP), post) == []


@pytest.mark.parametrize(
    "vrf,remote_as,why",
    [
        ("", None, f"required BGP neighbor {PEER} must be Established in vrf default"),
        ("", 65010, f"required BGP neighbor {PEER} must be Established in vrf default with remote AS 65010"),
        ("NCV", None, f"required BGP neighbor {PEER} must be Established in vrf NCV"),
        ("NCV", 65010, f"required BGP neighbor {PEER} must be Established in vrf NCV with remote AS 65010"),
    ],
)
def test_a_by_vrf_finding_names_the_vrf_it_checked(vrf, remote_as, why):
    post = _by_vrf(default=DOWN, NCV=DOWN)
    (finding,) = evaluate(_bgp_intent(Adjacency("r1", "bgp", PEER, vrf=vrf, remote_as=remote_as)), post, post)
    assert finding.why == why
    assert finding.action == "inspect the peer session, its vrf, and its remote AS in the lab"


@pytest.mark.parametrize(
    "snap,path",
    [
        pytest.param(_bgp_snap({"neighbors": {}}), f"bgp.neighbors.{PEER}", id="neighbors-key-is-flat"),
        pytest.param(_bgp_snap({}), f"bgp.vrfs.default.neighbors.{PEER}", id="empty-node-is-by-vrf"),
        pytest.param({"bgp": {}}, f"bgp.vrfs.default.neighbors.{PEER}", id="missing-device-is-by-vrf"),
        pytest.param({}, f"bgp.vrfs.default.neighbors.{PEER}", id="missing-section-is-by-vrf"),
    ],
)
def test_a_node_is_flat_only_when_it_holds_neighbors(snap, path):
    # A device with no data at all also gets the V_DRIFT "missing from post" finding; only the
    # adjacency finding is about the shape.
    findings = evaluate(_bgp_intent(Adjacency("r1", "bgp", PEER)), snap, snap)
    (finding,) = [f for f in findings if f.policy_id == "V_ADJ"]
    assert (finding.path, finding.before, finding.after) == (path, None, None)


def test_the_same_peer_in_two_vrfs_is_judged_per_named_vrf():
    post = _by_vrf(default=UP, NCV=DOWN)
    intent = _bgp_intent(Adjacency("r1", "bgp", PEER, vrf="default"), Adjacency("r1", "bgp", PEER, vrf="NCV"))
    (finding,) = evaluate(intent, post, post)
    assert finding.path == f"bgp.vrfs.NCV.neighbors.{PEER}"
    assert finding.after == DOWN
    assert finding.why == f"required BGP neighbor {PEER} must be Established in vrf NCV"
    assert finding.action == "inspect the peer session, its vrf, and its remote AS in the lab"


def test_a_remote_as_mismatch_in_the_named_vrf_is_a_finding():
    post = _by_vrf(NCV={"state": "Established", "remote_as": 65999})
    (finding,) = evaluate(_bgp_intent(Adjacency("r1", "bgp", PEER, vrf="NCV", remote_as=65010)), post, post)
    assert finding.path == f"bgp.vrfs.NCV.neighbors.{PEER}"
    assert finding.why == f"required BGP neighbor {PEER} must be Established in vrf NCV with remote AS 65010"


def test_a_legacy_pre_meets_a_by_vrf_post():
    flat_up = {"state": "Established", "vrf": "default", "remote_as": 65010}
    pre = _bgp_snap({"neighbors": {PEER: flat_up}})
    post = _by_vrf(default=DOWN)
    (finding,) = evaluate(
        _bgp_intent(Adjacency("r1", "bgp", PEER, vrf="default", remote_as=65010)), pre, post
    )
    assert (finding.before, finding.after) == (flat_up, DOWN)
    assert finding.path == f"bgp.vrfs.default.neighbors.{PEER}"


@pytest.mark.parametrize(
    "vrf,why",
    [
        ("default", f"required BGP neighbor {PEER} must be Established in vrf default"),
        ("", f"required BGP neighbor {PEER} must be Established"),
    ],
)
def test_a_by_vrf_pre_meets_a_legacy_post(vrf, why):
    # Each snapshot is read in its own shape: the pre by its default-VRF key, the post (and so
    # the path, compliance, and wording) by the flat record.
    pre = _by_vrf(default=UP)
    post = _bgp_snap({"neighbors": {PEER: FLAT_DOWN}})
    (finding,) = evaluate(_bgp_intent(Adjacency("r1", "bgp", PEER, vrf=vrf)), pre, post)
    assert (finding.before, finding.after) == (UP, FLAT_DOWN)
    assert finding.path == f"bgp.neighbors.{PEER}"
    assert finding.why == why


# OSPF snapshots keyed by interface, built here: the fixtures before 2026-12-19 keep the flat shape.
RID = "2.2.2.2"
FULL = {"state": "FULL"}
INIT = {"state": "INIT"}
FLAT_FULL = {"state": "FULL", "interface": "Ethernet0/1"}
FLAT_INIT = {"state": "INIT", "interface": "Ethernet0/1"}
NAMED_WHY = f"required OSPF neighbor {RID} must be FULL on Ethernet0/1"
ANY_WHY = f"required OSPF neighbor {RID} must be listed, and FULL on every interface that lists it"
ANY_PATH = f"ospf.interfaces.*.neighbors.{RID}"
OSPF_ACTION = "inspect peer state and interface configuration in the lab"


def _ospf_snap(node):
    return {"ospf": {"r1": node}}


def _on(links):
    """A by-interface OSPF snapshot: {link name: the record of RID on that link}."""
    return _ospf_snap({"interfaces": {name: {"neighbors": {RID: rec}} for name, rec in links.items()}})


def _ospf_intent(*adjacencies):
    return Intent("by-interface", 1, ("r1",), adjacencies=adjacencies)


def _ospf_rule(interface=""):
    return Adjacency("r1", "ospf", RID, interface=interface)


def _adjacency_finding(intent, pre, post):
    (finding,) = [f for f in evaluate(intent, pre, post) if f.policy_id == "V_ADJ"]
    return finding


def _named(link):
    return f"ospf.interfaces.{link}.neighbors.{RID}"


ANOTHER_RID = _ospf_snap({"interfaces": {"Ethernet0/1": {"neighbors": {"9.9.9.9": FULL}}}})


@pytest.mark.parametrize(
    "post,interface,after,path",
    [
        pytest.param(
            _ospf_snap({"neighbors": {RID: FLAT_INIT}}),
            "Ethernet0/1",
            FLAT_INIT,
            f"ospf.neighbors.{RID}",
            id="flat-named",
        ),
        pytest.param(
            _ospf_snap({"neighbors": {RID: FLAT_INIT}}),
            "",
            FLAT_INIT,
            f"ospf.neighbors.{RID}",
            id="flat-unnamed",
        ),
        pytest.param(
            _on({"Ethernet0/1": INIT, "Ethernet0/2": FULL}),
            "Ethernet0/1",
            INIT,
            _named("Ethernet0/1"),
            id="named-present",
        ),
        pytest.param(
            _on({"Ethernet0/2": FULL}),
            "Ethernet0/1",
            None,
            _named("Ethernet0/1"),
            id="named-interface-missing",
        ),
        pytest.param(
            _ospf_snap(
                {
                    "interfaces": {
                        "Ethernet0/1": {"neighbors": {"9.9.9.9": FULL}},
                        "Ethernet0/2": {"neighbors": {RID: FULL}},
                    }
                }
            ),
            "Ethernet0/1",
            None,
            _named("Ethernet0/1"),
            id="named-router-id-only-on-another-link",
        ),
        pytest.param(_ospf_snap({}), "Ethernet0/1", None, _named("Ethernet0/1"), id="named-empty-node"),
        pytest.param({"ospf": {}}, "Ethernet0/1", None, _named("Ethernet0/1"), id="named-missing-device"),
        pytest.param({}, "Ethernet0/1", None, _named("Ethernet0/1"), id="named-missing-section"),
        pytest.param(
            _on({"Ethernet0/1": INIT, "Ethernet0/2": FULL}),
            "",
            {"interfaces": {"Ethernet0/1": INIT, "Ethernet0/2": FULL}},
            ANY_PATH,
            id="unnamed-present",
        ),
        pytest.param(ANOTHER_RID, "", None, ANY_PATH, id="unnamed-listed-on-no-link"),
        pytest.param(_ospf_snap({}), "", None, ANY_PATH, id="unnamed-empty-node"),
        pytest.param({"ospf": {}}, "", None, ANY_PATH, id="unnamed-missing-device"),
        pytest.param({}, "", None, ANY_PATH, id="unnamed-missing-section"),
    ],
)
def test_ospf_evidence_and_path_follow_the_stored_shape(post, interface, after, path):
    # A device with no data at all also gets the V_DRIFT "missing from post" finding; only the
    # adjacency finding is about the shape.
    finding = _adjacency_finding(_ospf_intent(_ospf_rule(interface)), post, post)
    assert (finding.path, finding.before, finding.after) == (path, after, after)
    assert finding.action == OSPF_ACTION


@pytest.mark.parametrize(
    "post,interface,why",
    [
        pytest.param(_ospf_snap({"neighbors": {RID: FLAT_INIT}}), "Ethernet0/1", NAMED_WHY, id="flat-named"),
        pytest.param(
            _ospf_snap({"neighbors": {RID: FLAT_INIT}}),
            "",
            f"required OSPF neighbor {RID} must be FULL",
            id="flat-unnamed",
        ),
        pytest.param(_on({"Ethernet0/1": INIT}), "Ethernet0/1", NAMED_WHY, id="by-interface-named"),
        pytest.param(_on({"Ethernet0/1": INIT}), "", ANY_WHY, id="by-interface-unnamed"),
    ],
)
def test_an_ospf_finding_says_what_its_rule_checked(post, interface, why):
    assert _adjacency_finding(_ospf_intent(_ospf_rule(interface)), post, post).why == why


@pytest.mark.parametrize("interface", ["Ethernet0/1", ""])
@pytest.mark.parametrize("state", ["FULL", "full", "FULL/DR", "FULL/BDR", "FULL/  -"])
def test_a_by_interface_record_in_a_full_state_is_compliant(interface, state):
    post = _on({"Ethernet0/1": {"state": state}})
    assert evaluate(_ospf_intent(_ospf_rule(interface)), post, post) == []


@pytest.mark.parametrize("state", [None, "INIT", "2WAY/DROTHER", "EXSTART"])
def test_a_by_interface_record_in_another_state_is_a_finding(state):
    post = _on({"Ethernet0/1": {"state": state}})
    finding = _adjacency_finding(_ospf_intent(_ospf_rule("Ethernet0/1")), post, post)
    assert finding.after == {"state": state}


def test_a_down_record_on_another_link_does_not_move_a_rule_that_names_its_interface():
    pre = _on({"Ethernet0/1": FULL})
    post = _on({"Ethernet0/1": FULL, "Ethernet0/2": INIT})
    assert evaluate(_ospf_intent(_ospf_rule("Ethernet0/1")), pre, post) == []
    # And the other link's record, up or down, never becomes this rule's evidence.
    for other in (FULL, INIT):
        post = _on({"Ethernet0/1": INIT, "Ethernet0/2": other})
        finding = _adjacency_finding(_ospf_intent(_ospf_rule("Ethernet0/1")), pre, post)
        assert (finding.path, finding.before, finding.after) == (_named("Ethernet0/1"), FULL, INIT)


def test_two_rules_for_one_router_id_on_two_links_give_two_findings_at_two_paths():
    pre = _on({"Ethernet0/1": FULL, "Ethernet0/2": FULL})
    post = _on({"Ethernet0/1": INIT})
    intent = _ospf_intent(_ospf_rule("Ethernet0/1"), _ospf_rule("Ethernet0/2"))
    findings = evaluate(intent, pre, post)
    assert [(f.path, f.before, f.after, f.why) for f in findings] == [
        (_named("Ethernet0/1"), FULL, INIT, NAMED_WHY),
        (_named("Ethernet0/2"), FULL, None, f"required OSPF neighbor {RID} must be FULL on Ethernet0/2"),
    ]


@pytest.mark.parametrize(
    "interface,before,after,path,why",
    [
        pytest.param("Ethernet0/1", FLAT_FULL, INIT, _named("Ethernet0/1"), NAMED_WHY, id="named"),
        pytest.param("", FLAT_FULL, {"interfaces": {"Ethernet0/1": INIT}}, ANY_PATH, ANY_WHY, id="unnamed"),
    ],
)
def test_a_flat_pre_meets_a_by_interface_post(interface, before, after, path, why):
    pre = _ospf_snap({"neighbors": {RID: FLAT_FULL}})
    post = _on({"Ethernet0/1": INIT})
    finding = _adjacency_finding(_ospf_intent(_ospf_rule(interface)), pre, post)
    assert (finding.before, finding.after, finding.path, finding.why) == (before, after, path, why)


@pytest.mark.parametrize(
    "interface,before,why",
    [
        pytest.param("Ethernet0/1", FULL, NAMED_WHY, id="named"),
        pytest.param(
            "",
            {"interfaces": {"Ethernet0/1": FULL}},
            f"required OSPF neighbor {RID} must be FULL",
            id="unnamed",
        ),
    ],
)
def test_a_by_interface_pre_meets_a_flat_post(interface, before, why):
    # Each snapshot is read in its own shape: the pre by interface, the post (and so the path,
    # compliance, and wording) by the flat record.
    pre = _on({"Ethernet0/1": FULL})
    post = _ospf_snap({"neighbors": {RID: FLAT_INIT}})
    finding = _adjacency_finding(_ospf_intent(_ospf_rule(interface)), pre, post)
    assert (finding.before, finding.after, finding.path, finding.why) == (
        before,
        FLAT_INIT,
        f"ospf.neighbors.{RID}",
        why,
    )


@pytest.mark.parametrize(
    "links",
    [
        pytest.param({"Ethernet0/1": FULL}, id="one-link-full"),
        pytest.param({"Ethernet0/1": FULL, "0.0.0.1 2.2.2.2": {"state": "FULL/  -"}}, id="two-links-full"),
    ],
)
def test_a_rule_that_names_no_interface_passes_when_every_link_that_lists_the_router_id_is_full(links):
    post = _on(links)
    assert evaluate(_ospf_intent(_ospf_rule()), post, post) == []


def test_a_rule_that_names_no_interface_fails_when_one_link_that_lists_it_is_not_full():
    pre = _on({"Ethernet0/1": FULL, "Ethernet0/2": FULL})
    post = _on({"Ethernet0/1": FULL, "Ethernet0/2": INIT})
    finding = _adjacency_finding(_ospf_intent(_ospf_rule()), pre, post)
    assert finding.before == {"interfaces": {"Ethernet0/1": FULL, "Ethernet0/2": FULL}}
    assert finding.after == {"interfaces": {"Ethernet0/1": FULL, "Ethernet0/2": INIT}}
    assert (finding.path, finding.why) == (ANY_PATH, ANY_WHY)


def test_a_rule_that_names_no_interface_does_not_see_an_entry_gone_from_one_of_two_links():
    """The blind spot, stated: an entry that is gone from one link while another link still lists
    the router id FULL gives no finding for a rule that names no interface. Only a rule that names
    the lost link catches it, which is why the README recommends naming `interface`."""
    pre = _on({"Ethernet0/1": FULL, "Ethernet0/2": FULL})
    post = _on({"Ethernet0/2": FULL})
    assert evaluate(_ospf_intent(_ospf_rule()), pre, post) == []
    finding = _adjacency_finding(_ospf_intent(_ospf_rule("Ethernet0/1")), pre, post)
    assert (finding.path, finding.before, finding.after) == (_named("Ethernet0/1"), FULL, None)


# The OSPF evidence published before captures were keyed by interface, named one by one, so a
# capture published later in the new shape does not need an exception here.
FLAT_OSPF_EVIDENCE = (
    "fixtures/pre",
    "fixtures/post",
    "fixtures/lab-2026-09-12",
    "fixtures/lab-2026-09-18",
    "fixtures/lab-2026-11-20",
    "fixtures/lab-2026-11-21",
)


@pytest.mark.parametrize("place", FLAT_OSPF_EVIDENCE)
def test_the_ospf_evidence_published_before_the_interface_key_is_all_flat(root, place):
    """These snapshots keep reporting OSPF findings at ospf.neighbors.<router id>, because every
    device node in them holds `neighbors` and no `interfaces`."""
    for path in _ospf_files(root, place):
        for device, node in json.loads(path.read_text(encoding="utf-8")).items():
            assert "neighbors" in node and "interfaces" not in node, (path, device)


def _ospf_files(root, place):
    files = sorted((root / place).glob("ospf.json")) + sorted((root / place).rglob("*/ospf.json"))
    assert files, place
    return files


# The OSPF evidence published in the shape ncv writes since the interface key, named one by one.
BY_INTERFACE_OSPF_EVIDENCE = (
    "fixtures/lab-2026-12-19",
    "fixtures/lab-2026-12-20",
    "fixtures/lab-2026-12-22",
    "fixtures/srlinux-2026-12-23",
)


@pytest.mark.parametrize("place", BY_INTERFACE_OSPF_EVIDENCE)
def test_the_ospf_evidence_published_after_the_interface_key_is_all_by_interface(root, place):
    """These snapshots report OSPF findings at ospf.interfaces.<link>.neighbors.<router id>,
    because every device node in them holds `interfaces` and no `neighbors`."""
    for path in _ospf_files(root, place):
        for device, node in json.loads(path.read_text(encoding="utf-8")).items():
            assert "interfaces" in node and "neighbors" not in node, (path, device)


# The published evidence that holds no OSPF at all, because its one device runs none.
NO_OSPF_EVIDENCE = ("fixtures/always-on-2026-12-23",)


@pytest.mark.parametrize("place", NO_OSPF_EVIDENCE)
def test_the_evidence_classed_as_holding_no_ospf_holds_none(root, place):
    for path in _ospf_files(root, place):
        assert json.loads(path.read_text(encoding="utf-8")) == {}, path


def test_every_published_snapshot_directory_is_classed_by_its_ospf(root):
    """No folder of fixtures/, whatever device it is from, can be left out of all three lists above."""
    classed = [*FLAT_OSPF_EVIDENCE, *BY_INTERFACE_OSPF_EVIDENCE, *NO_OSPF_EVIDENCE]
    assert len(set(classed)) == len(classed)
    published = {f"fixtures/{path.name}" for path in (root / "fixtures").iterdir() if path.is_dir()}
    assert set(classed) == published


def test_the_policy_ids_are_the_five_in_the_order_ncv_checks_them():
    """The README's policy table, the chart's colors, and the demo report's count per policy are
    held to this order in tests/test_artifacts.py."""
    assert policy.POLICY_IDS == ("V_ADJ", "V_ROUTE", "V_ERR", "V_OPER", "V_DRIFT")


PLAIN = {
    "policy_id": "V_OPER",
    "device": "r1",
    "path_parts": (Words("path"),),
    "before": None,
    "after": None,
    "why_parts": (Words("why"),),
    "action": "look",
}


def _finding(**fields):
    """A finding of plain fields, with the ones given in their place."""
    return Finding(**{**PLAIN, **fields})


@pytest.mark.parametrize("policy_id", ["V_NOPE", "v_oper", "V_OPER ", "", None])
def test_a_finding_refuses_a_policy_id_that_is_not_one_of_the_five(policy_id):
    with pytest.raises(ValueError, match="unknown policy id"):
        _finding(policy_id=policy_id)


def test_a_finding_takes_each_of_the_five_policy_ids():
    assert [_finding(policy_id=p).policy_id for p in policy.POLICY_IDS] == list(policy.POLICY_IDS)


# Snapshots built in code with shapes the loader refuses: a section that is null or a list, and a
# node that is text. Each reads as missing evidence, as no section at all does. The other section
# is empty, so every rule gives its missing-evidence finding.
ODD_SHAPES = {
    "config section null": {"config": None},
    "config section a list": {"config": ["r1"]},
    "config node text": {"config": {"r1": "hostname r1"}},
    "interface section null": {"interface": None},
    "interface section a list": {"interface": ["r1"]},
    "interface node text": {"interface": {"r1": "GigabitEthernet0/1"}},
    "interfaces a list": {"interface": {"r1": {"interfaces": ["GigabitEthernet0/1"]}}},
}
ODD_INTENT = Intent(
    "odd",
    1,
    ("r1",),
    interfaces=(
        InterfaceRule("r1", "GigabitEthernet0/1", oper_status="up"),
        InterfaceRule("r1", "GigabitEthernet0/2", max_crc=0),
    ),
    must_include=(ConfigRule("r1", ("ntp server 192.0.2.1",)),),
)
MISSING_EVIDENCE = [
    (
        "V_ERR",
        "interface.GigabitEthernet0/2.counters",
        "GigabitEthernet0/2: required counter evidence missing",
    ),
    (
        "V_OPER",
        "interface.GigabitEthernet0/1.oper_status",
        "GigabitEthernet0/1: required oper_status evidence missing",
    ),
    ("V_DRIFT", "config.running", "running-config evidence missing; config rules cannot be checked"),
]


@pytest.mark.parametrize("shape", ODD_SHAPES)
def test_a_section_or_node_of_an_odd_shape_is_missing_evidence_not_an_error(shape):
    post = {"ospf": {"r1": {}}, "bgp": {}, "routing": {}, "interface": {}, "config": {}, **ODD_SHAPES[shape]}
    findings = evaluate(ODD_INTENT, post, post)
    assert [(f.policy_id, f.path, f.why) for f in findings] == MISSING_EVIDENCE


# Every wording a finding's reason can take, one case each, with the reason as it reads and the
# values it quotes from the intent or the snapshot, in order. The device is r1 throughout.
WORDING_IFACE = "Ethernet0/7"
WORDING_PREFIX = "10.20.0.0/24"
WORDING_LINE = "ntp server 192.0.2.1"


def _wording_intent(**rules):
    return Intent("wordings", 1, ("r1",), **rules)


def _routes_snap(routes):
    return {"routing": {"r1": {"vrfs": {"default": {"routes": routes}}}}}


def _config_snap(running):
    return {"config": {"r1": {"running": running}}}


def _wording_iface(record):
    return {"interface": {"r1": {"interfaces": {WORDING_IFACE: record}}}}


WORDING_CASES = [
    pytest.param(
        _wording_intent(),
        {},
        "intent device missing from post snapshot",
        (),
        id="device-missing",
    ),
    pytest.param(
        _wording_intent(adjacencies=(_ospf_rule(),)),
        _on({"Ethernet0/1": INIT}),
        f"required OSPF neighbor {RID} must be listed, and FULL on every interface that lists it",
        (RID,),
        id="ospf-every-link",
    ),
    pytest.param(
        _wording_intent(adjacencies=(_ospf_rule("Ethernet0/1"),)),
        _on({"Ethernet0/1": INIT}),
        f"required OSPF neighbor {RID} must be FULL on Ethernet0/1",
        (RID, "Ethernet0/1"),
        id="ospf-on-an-interface",
    ),
    pytest.param(
        _wording_intent(adjacencies=(_ospf_rule(),)),
        _ospf_snap({"neighbors": {RID: FLAT_INIT}}),
        f"required OSPF neighbor {RID} must be FULL",
        (RID,),
        id="ospf-no-interface",
    ),
    pytest.param(
        _wording_intent(adjacencies=(Adjacency("r1", "bgp", PEER),)),
        _bgp_snap({"neighbors": {PEER: {"state": "Idle"}}}),
        f"required BGP neighbor {PEER} must be Established",
        (PEER,),
        id="bgp-bare",
    ),
    pytest.param(
        _wording_intent(adjacencies=(Adjacency("r1", "bgp", PEER, vrf="NCV"),)),
        _by_vrf(NCV=DOWN),
        f"required BGP neighbor {PEER} must be Established in vrf NCV",
        (PEER, "NCV"),
        id="bgp-vrf",
    ),
    pytest.param(
        _wording_intent(adjacencies=(Adjacency("r1", "bgp", PEER, remote_as=65010),)),
        _bgp_snap({"neighbors": {PEER: {"state": "Idle"}}}),
        f"required BGP neighbor {PEER} must be Established with remote AS 65010",
        (PEER, "65010"),
        id="bgp-remote-as",
    ),
    pytest.param(
        _wording_intent(adjacencies=(Adjacency("r1", "bgp", PEER, vrf="NCV", remote_as=65010),)),
        _by_vrf(NCV=DOWN),
        f"required BGP neighbor {PEER} must be Established in vrf NCV with remote AS 65010",
        (PEER, "NCV", "65010"),
        id="bgp-vrf-and-remote-as",
    ),
    pytest.param(
        _wording_intent(routes=(Route("r1", "default", WORDING_PREFIX, "ospf"),)),
        _routes_snap({}),
        f"required prefix {WORDING_PREFIX} missing from r1 vrf default",
        (WORDING_PREFIX, "r1", "default"),
        id="route-missing",
    ),
    pytest.param(
        _wording_intent(routes=(Route("r1", "default", WORDING_PREFIX, "ospf"),)),
        _routes_snap({WORDING_PREFIX: {"protocol": "static"}}),
        f"prefix {WORDING_PREFIX} present but protocol is static, intent ospf",
        (WORDING_PREFIX, "static", "ospf"),
        id="route-protocol",
    ),
    pytest.param(
        _wording_intent(interfaces=(InterfaceRule("r1", WORDING_IFACE, max_in_errors=10, max_crc=5),)),
        _wording_iface({"in_errors": 42, "crc": 9}),
        f"{WORDING_IFACE} errors in_errors=42 (max 10), crc=9 (max 5)",
        (WORDING_IFACE, "42", "10", "9", "5"),
        id="counters",
    ),
    pytest.param(
        _wording_intent(interfaces=(InterfaceRule("r1", WORDING_IFACE, max_crc=5),)),
        _wording_iface({"in_errors": 0}),
        f"{WORDING_IFACE}: required counter evidence missing",
        (WORDING_IFACE,),
        id="counters-missing",
    ),
    pytest.param(
        _wording_intent(interfaces=(InterfaceRule("r1", WORDING_IFACE, oper_status="up"),)),
        _wording_iface({"oper_status": "down"}),
        f"{WORDING_IFACE} must be up, is down",
        (WORDING_IFACE, "up", "down"),
        id="status",
    ),
    pytest.param(
        _wording_intent(interfaces=(InterfaceRule("r1", WORDING_IFACE, oper_status="up"),)),
        _wording_iface({"oper_status": None}),
        f"{WORDING_IFACE}: required oper_status evidence missing",
        (WORDING_IFACE,),
        id="status-missing",
    ),
    *(
        pytest.param(
            _wording_intent(interfaces=(InterfaceRule("r1", WORDING_IFACE, oper_status="up"),)),
            _wording_iface({"oper_status": status, "enabled": enabled}),
            why + ending,
            values,
            id=f"{case}-{marked}",
        )
        for case, status, why, values in (
            ("status", "down", f"{WORDING_IFACE} must be up, is down", (WORDING_IFACE, "up", "down")),
            (
                "status-missing",
                None,
                f"{WORDING_IFACE}: required oper_status evidence missing",
                (WORDING_IFACE,),
            ),
        )
        for marked, enabled, ending in (
            ("marked-down", False, "; the post snapshot marks it administratively down or deleted"),
            ("not-marked-down", True, "; the post snapshot does not mark it administratively down"),
        )
    ),
    pytest.param(
        _wording_intent(must_include=(ConfigRule("r1", (WORDING_LINE,)),)),
        _wording_iface({}),
        "running-config evidence missing; config rules cannot be checked",
        (),
        id="running-config-missing",
    ),
    pytest.param(
        _wording_intent(must_include=(ConfigRule("r1", (WORDING_LINE,)),)),
        _config_snap("hostname r1\n"),
        f"required line missing: {WORDING_LINE}",
        (WORDING_LINE,),
        id="line-missing",
    ),
    pytest.param(
        _wording_intent(must_absent=(ConfigRule("r1", ("username admin",)),)),
        _config_snap("username admin\n"),
        "forbidden line present: username admin",
        ("username admin",),
        id="line-present",
    ),
]


def test_the_wording_cases_cover_twenty_one_wordings():
    assert len(WORDING_CASES) == len({case.id for case in WORDING_CASES}) == 21


# ncv's own words in a reason, every piece of them. Anything else in a reason is a value it read.
WORDINGS = {
    "intent device missing from post snapshot",
    "required OSPF neighbor ",
    " must be listed, and FULL on every interface that lists it",
    " must be FULL",
    " on ",
    "required BGP neighbor ",
    " must be Established",
    " in vrf ",
    " with remote AS ",
    "required prefix ",
    " missing from ",
    " vrf ",
    "prefix ",
    " present but protocol is ",
    ", intent ",
    " errors in_errors=",
    " (max ",
    "), crc=",
    ")",
    ": required counter evidence missing",
    " must be ",
    ", is ",
    ": required oper_status evidence missing",
    "; the post snapshot marks it administratively down or deleted",
    "; the post snapshot does not mark it administratively down",
    "running-config evidence missing; config rules cannot be checked",
    "required line missing: ",
    "forbidden line present: ",
}


@pytest.mark.parametrize("intent,post,why,values", WORDING_CASES)
def test_each_reason_wording_reads_as_it_always_has(intent, post, why, values):
    """The reason in report.json and in the report's table, as a literal string, so a change to how
    a reason is built cannot change one character of it."""
    assert [f.why for f in evaluate(intent, post, post)] == [why]


@pytest.mark.parametrize("intent,post,why,values", WORDING_CASES)
def test_each_reason_comes_in_parts_that_spell_it_and_quote_exactly_the_values_read(
    intent, post, why, values
):
    (finding,) = evaluate(intent, post, post)
    parts = finding.why_parts
    assert parts
    assert policy._join(parts) == finding.why == why
    assert tuple(part for part in parts if isinstance(part, str)) == values
    assert {part.text for part in parts if isinstance(part, Words)} <= WORDINGS


# Text an intent or a snapshot can hold that a check on a reason's parts could trip on: nothing at
# all, a `$`, backticks, pipes, braces, markup, and characters that break a line. The loader takes
# most of them as a name, a vrf, a config line, or a status. The others reach evaluate only from an
# intent or a snapshot built in code.
HOSTILE_VALUES = [
    "",
    " ",
    "  x  ",
    "$",
    "$x$",
    "a$",
    "$a",
    "`",
    "`a`",
    "`" * 100,
    "|",
    "a|b",
    "\\",
    "\\|",
    "{}",
    "{0}",
    "{}{}",
    "%s",
    "@octocat",
    "#1",
    "[ ] x",
    "x\ny",
    "\x00",
    "\u200b",
    "\ud800",
    "None",
]


def every_wording(value):
    """An intent and a post snapshot that reach all 21 wordings, with `value` in each place a
    reason quotes text: the neighbor, the link, the vrf, the prefix, the route's protocol, the
    interface, its status, and the config line. r1 holds the current shapes and r2 the flat ones
    with no running-config. r3 to r6 hold one interface each, with an admin state: a wrong status
    on r3 and r4, none on r5 and r6. The intent's last device is in no snapshot. The forbidden line
    is r1's one config line as ncv reads it, so it is found whatever spaces the value holds."""
    link, vrf = value or "e", value or "d"
    running = f"hostname {value}"
    marked = {
        "r3": {"oper_status": f"x{value}", "enabled": False},
        "r4": {"oper_status": f"x{value}", "enabled": True},
        "r5": {"enabled": False},
        "r6": {"enabled": True},
    }
    intent = Intent(
        value,
        1,
        ("r1", "r2", *marked, "gone"),
        adjacencies=(
            Adjacency("r1", "ospf", value),
            Adjacency("r1", "ospf", value, interface=link),
            Adjacency("r2", "ospf", value),
            Adjacency("r2", "bgp", value),
            Adjacency("r2", "bgp", value, remote_as=7),
            Adjacency("r1", "bgp", value, vrf=vrf),
            Adjacency("r1", "bgp", value, vrf=vrf, remote_as=7),
        ),
        routes=(Route("r1", vrf, value, "ospf"), Route("r2", vrf, value, "ospf")),
        interfaces=(
            InterfaceRule("r1", value, max_in_errors=1, max_crc=1),
            InterfaceRule("r2", value, max_crc=1),
            InterfaceRule("r1", value, oper_status="up"),
            InterfaceRule("r2", value, oper_status="up"),
            *(InterfaceRule(device, value, oper_status="up") for device in marked),
        ),
        must_include=(ConfigRule("r1", (f"ntp {value}",)), ConfigRule("r2", (value,))),
        must_absent=(ConfigRule("r1", (running.splitlines()[0].strip(),)),),
    )
    post = {
        "ospf": {
            "r1": {"interfaces": {link: {"neighbors": {value: {"state": "INIT"}}}}},
            "r2": {"neighbors": {value: {"state": "INIT"}}},
        },
        "bgp": {
            "r1": {"vrfs": {vrf: {"neighbors": {value: {"state": "Idle"}}}}},
            "r2": {"neighbors": {value: {"state": "Idle"}}},
        },
        "routing": {"r2": {"vrfs": {vrf: {"routes": {value: {"protocol": value}}}}}},
        "interface": {
            "r1": {"interfaces": {value: {"in_errors": 2, "crc": 2, "oper_status": f"x{value}"}}},
            "r2": {"interfaces": {value: {}}},
            **{device: {"interfaces": {value: record}} for device, record in marked.items()},
        },
        "config": {"r1": {"running": running}},
    }
    return intent, post


def _shape(finding):
    """A reason's wording with each value left out: its Words in order, and None for a value."""
    return tuple(part.text if isinstance(part, Words) else None for part in finding.why_parts)


# Every shape a finding's path takes, with `{}` for a name ncv read. The rest is ncv's own words.
PATH_SHAPES = {
    "devices",
    "ospf.neighbors.{}",
    "ospf.interfaces.{}.neighbors.{}",
    "ospf.interfaces.*.neighbors.{}",
    "bgp.neighbors.{}",
    "bgp.vrfs.{}.neighbors.{}",
    "routing.vrfs.{}.routes.{}",
    "routing.vrfs.{}.routes.{}.protocol",
    "interface.{}.counters",
    "interface.{}.oper_status",
    "config.running",
    "config.running.must_include",
    "config.running.must_absent",
}


def _path_shape(finding):
    return "".join(part.text if isinstance(part, Words) else "{}" for part in finding.path_parts)


def _filled(shape, names):
    """The shape with each `{}` in it replaced by its name, in order. A name's own braces stay."""
    pieces = shape.split("{}")
    return pieces[0] + "".join(name + piece for name, piece in zip(names, pieces[1:], strict=True))


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_no_value_an_intent_or_a_snapshot_holds_makes_evaluate_refuse_a_reason(value):
    """A finding refuses parts it could not write safely, and a refusal inside evaluate would stop
    `ncv diff` with no report. So every wording is built here with text a check could trip on, and
    each one still gives its finding: the same 21 wordings over the same 13 path shapes, with the
    values exactly as read."""
    plain = [(case.values[0], case.values[1]) for case in WORDING_CASES]
    wordings = {_shape(f) for plain_intent, snap in plain for f in evaluate(plain_intent, snap, snap)}
    assert len(wordings) == 21
    intent, post = every_wording(value)
    findings = evaluate(intent, post, post)
    assert len(findings) == 21 and {_shape(f) for f in findings} == wordings
    link, vrf = value or "e", value or "d"
    read = {value, link, vrf, "r1", "ospf", "up", f"x{value}", f"ntp {value}", "1", "2", "7"}
    read |= set(intent.must_absent[0].lines)
    assert {_path_shape(f) for f in findings} == PATH_SHAPES
    for finding in findings:
        for parts in (finding.path_parts, finding.why_parts):
            assert {part for part in parts if isinstance(part, str)} <= read, finding.why
        names = [part for part in finding.path_parts if isinstance(part, str)]
        assert finding.path == _filled(_path_shape(finding), names)


PARTS_FIELDS = ("path_parts", "why_parts")


@pytest.mark.parametrize("name", PARTS_FIELDS)
def test_a_finding_cannot_be_built_without_the_parts_of_its_path_and_its_reason(name):
    """A rule added later with a bare path or a bare reason would have it written as one code span,
    or as ncv's words, and nobody would notice. So a finding without parts does not exist."""
    fields = {field: value for field, value in PLAIN.items() if field != name}
    with pytest.raises(TypeError, match=name):
        Finding(**fields)


@pytest.mark.parametrize("name", PARTS_FIELDS)
@pytest.mark.parametrize(
    "parts",
    [
        pytest.param("is down", id="a-bare-string"),
        pytest.param("", id="an-empty-string"),
        pytest.param([Words("is "), "down"], id="a-list"),
        pytest.param((), id="no-part"),
        pytest.param(None, id="none"),
        pytest.param(Words("is down"), id="one-part-and-no-tuple"),
    ],
)
def test_a_finding_refuses_a_path_or_a_reason_that_is_not_a_tuple_of_parts(name, parts):
    """The annotation checks nothing at run time. A bare string would be read letter by letter."""
    with pytest.raises(ValueError, match=f"^{name} must be a tuple of parts with at least one"):
        _finding(**{name: parts})


def test_the_path_and_the_why_of_a_finding_are_what_its_parts_spell():
    finding = _finding(
        path_parts=(Words("interface."), "Eth0/1", Words(".oper_status")),
        why_parts=("Eth0/1", Words(" must be "), "up", Words(", is "), "down"),
    )
    assert finding.path == "interface.Eth0/1.oper_status"
    assert finding.why == "Eth0/1 must be up, is down"
    changed = replace(finding, why_parts=(Words("gone"),))
    assert (changed.path, changed.why) == (finding.path, "gone")


@pytest.mark.parametrize("name", ["path", "why"])
def test_the_path_and_the_why_of_a_finding_cannot_be_set_apart_from_their_parts(name):
    with pytest.raises(TypeError, match=name):
        replace(_finding(), **{name: "x"})
    with pytest.raises(AttributeError):
        setattr(_finding(), name, "x")


@pytest.mark.parametrize("name", PARTS_FIELDS)
def test_findings_are_equal_when_their_parts_are_and_not_when_only_the_text_is(name):
    """`is down` with `down` read from a snapshot is not `is down` in ncv's own words."""
    quoted = {name: (Words("is "), "down")}
    assert _finding(**quoted) == _finding(**quoted)
    assert hash(_finding(**quoted)) == hash(_finding(**quoted))
    assert _finding(**quoted) != _finding(**{name: (Words("is down"),)})
    assert f"{name}=(Words(text='is '), 'down')" in repr(_finding(**quoted))


@pytest.mark.parametrize("name", PARTS_FIELDS)
@pytest.mark.parametrize(
    "parts,message",
    [
        pytest.param((Words("is "), b"down"), "must be a str or Words, not bytes", id="bytes"),
        pytest.param((Words("is "), 5), "must be a str or Words, not int", id="a-number"),
        pytest.param((Words("is "), None), "must be a str or Words, not NoneType", id="none"),
        pytest.param((Words(""), "is down"), "must hold text", id="empty-words"),
        pytest.param((Words(None), "is down"), "must hold text", id="words-holding-none"),
        pytest.param((Words(5), " down"), "must hold text", id="words-holding-a-number"),
        pytest.param(("is ", "down"), "two values side by side", id="two-values"),
        pytest.param((Words("i"), "s", "", Words(" down")), "side by side", id="empty-value-between"),
    ],
)
def test_a_finding_refuses_parts_report_md_could_not_write_safely(name, parts, message):
    with pytest.raises(ValueError, match=message):
        _finding(**{name: parts})


# Where a `$` in ncv's words sits beside a value. GitHub reads math from a `$` right before a code
# element to a `$` right after that one or a later one. tests/test_code_spans.py has the reports.
MATH = [
    pytest.param((Words("$"), "5", Words("$")), id="both-sides"),
    pytest.param((Words("costs $"), "5", Words("$ more")), id="both-sides-inside-words"),
    pytest.param((Words("$"), "5", Words(" and "), "6", Words("$")), id="across-two-values"),
    pytest.param((Words("$"), "5", Words(", "), "6", Words(", "), "7", Words("$")), id="across-three-values"),
    pytest.param(("5", Words("$ and $"), "6", Words(" or "), "7", Words("$")), id="after-a-lone-one"),
    pytest.param(("5", Words("$"), "6", Words("$")), id="one-dollar-closing-and-opening"),
    pytest.param((Words("$"), "", Words("$")), id="around-a-blank-value"),
    pytest.param((Words("$"), "`" * 40, Words("$")), id="around-a-long-run"),
    pytest.param((Words("a "), Words("$"), "5", Words("$"), Words(" b")), id="in-words-of-their-own"),
]
NO_MATH = [
    pytest.param((Words("costs $"), "5"), id="before-only"),
    pytest.param(("5", Words("$ more")), id="after-only"),
    pytest.param(("5", Words("$ and $"), "6"), id="after-one-and-before-the-next"),
    pytest.param((Words("$ costs "), "5", Words(" more $")), id="away-from-the-value"),
    pytest.param((Words("$"), "5", Words(" more $")), id="before-it-and-away-after-it"),
    pytest.param((Words("$ costs "), "5", Words("$")), id="away-before-it-and-after-it"),
    pytest.param((Words("is "), "$5$", Words(" now")), id="inside-the-value"),
    pytest.param((Words("$"), "5$", Words(" now")), id="one-before-it-and-one-inside"),
    pytest.param((Words("$"), "`" * 40, Words(" now")), id="before-a-long-run"),
]


@pytest.mark.parametrize("name", PARTS_FIELDS)
@pytest.mark.parametrize("parts", MATH)
def test_a_finding_refuses_words_that_put_a_dollar_on_both_sides_of_a_value(name, parts):
    with pytest.raises(ValueError, match=r"a \$ on both sides of a value"):
        _finding(**{name: parts})


@pytest.mark.parametrize("name", PARTS_FIELDS)
@pytest.mark.parametrize("parts", NO_MATH)
def test_a_dollar_on_one_side_of_a_value_is_allowed(name, parts):
    assert getattr(_finding(**{name: parts}), name) == parts


def test_a_dollar_in_the_path_and_one_in_the_reason_are_not_two_sides_of_a_value():
    """Each is a table cell of its own, and GitHub joins no two cells."""
    assert _finding(path_parts=(Words("x$"), "5"), why_parts=("5", Words("$ more")))


def test_say_marks_the_template_as_words_and_each_value_as_read_text():
    assert policy._say("{} must be {}, is {}", "Eth0/1", "up", None) == (
        "Eth0/1",
        Words(" must be "),
        "up",
        Words(", is "),
        "None",
    )
    assert policy._say("no holes") == (Words("no holes"),)
    assert policy._say("{}", 7) == ("7",)
    assert policy._say("a {}", "x") + policy._say(" b {}", "y") == (Words("a "), "x", Words(" b "), "y")


@pytest.mark.parametrize(
    "template,values,message",
    [
        ("{} and {}", ("x",), "has 2 holes for 1 values"),
        ("{}", ("x", "y"), "has 1 holes for 2 values"),
        ("no holes", ("x",), "has 0 holes for 1 values"),
        ("{}{}", ("x", "y"), "side by side"),
        ("a {}{} b", ("x", "y"), "side by side"),
    ],
)
def test_say_refuses_a_template_that_does_not_fit_its_values(template, values, message):
    with pytest.raises(ValueError, match=message):
        policy._say(template, *values)


def test_say_never_formats_a_value():
    """A value holding braces is quoted as it is, not read as a template."""
    assert policy._say("is {}", "{0} {}") == (Words("is "), "{0} {}")


def test_findings_to_dicts_gives_the_seven_keys_and_then_the_reason_in_parts():
    """A field added later to Finding fails here until someone has decided whether report.json
    gets it. `path_parts` is one it does not get: `path` holds the path there."""
    finding = Finding("V_OPER", "r1", (Words("a."), "b"), {"a": [1]}, "down", (Words("is "), "down"), "look")
    fields = [field.name for field in dataclasses.fields(Finding)]
    assert fields == ["policy_id", "device", "path_parts", "before", "after", "why_parts", "action"]
    (as_dict,) = policy.findings_to_dicts([finding])
    assert policy.JSON_FIELDS == ("policy_id", "device", "path", "before", "after", "why", "action")
    assert list(as_dict) == [*policy.JSON_FIELDS, "why_parts"]
    assert as_dict == {
        "policy_id": "V_OPER",
        "device": "r1",
        "path": "a.b",
        "before": {"a": [1]},
        "after": "down",
        "why": "is down",
        "action": "look",
        "why_parts": [{"words": "is "}, {"value": "down"}],
    }


@pytest.mark.parametrize(
    "parts,entries",
    [
        pytest.param(
            ("Eth0/1", Words(" must be "), "up", Words(", is "), "None"),
            [
                {"value": "Eth0/1"},
                {"words": " must be "},
                {"value": "up"},
                {"words": ", is "},
                {"value": "None"},
            ],
            id="mixed",
        ),
        pytest.param((Words("no value"),), [{"words": "no value"}], id="words-only"),
        pytest.param(("read",), [{"value": "read"}], id="a-value-only"),
        pytest.param(("",), [{"value": ""}], id="an-empty-value-keeps-its-place"),
        pytest.param(
            (Words("a "), "1", Words(" b"), Words(" c"), Words(" d "), "2"),
            [{"words": "a "}, {"value": "1"}, {"words": " b c d "}, {"value": "2"}],
            id="words-side-by-side-are-one-entry",
        ),
    ],
)
def test_why_parts_in_the_json_tell_ncvs_words_from_the_values(parts, entries):
    (as_dict,) = policy.findings_to_dicts([_finding(why_parts=parts)])
    assert as_dict["why_parts"] == entries


def test_what_ncv_uses_where_the_intent_names_nothing_is_a_value_in_the_parts():
    """The README says so. A BGP rule that names no vrf is checked in `default` when the snapshot is
    by VRF, and a counter limit a rule leaves out is 0. Neither was read, and each is quoted like
    text that was, in the path and in the reason."""
    intent = Intent(
        "x",
        1,
        ("r1",),
        adjacencies=(Adjacency("r1", "bgp", "10.0.0.2"),),
        interfaces=(InterfaceRule("r1", "Eth0/1", max_crc=1),),
    )
    post = {
        "bgp": {"r1": {"vrfs": {"NCV": {"neighbors": {}}}}},
        "interface": {"r1": {"interfaces": {"Eth0/1": {"in_errors": 2, "crc": 1}}}},
    }
    session, counters = evaluate(intent, post, post)
    assert session.path_parts == (Words("bgp.vrfs."), "default", Words(".neighbors."), "10.0.0.2")
    assert policy.findings_to_dicts([session])[0]["why_parts"][-2:] == [
        {"words": " must be Established in vrf "},
        {"value": "default"},
    ]
    assert counters.why == "Eth0/1 errors in_errors=2 (max 0), crc=1 (max 1)"
    assert counters.why_parts[3:6] == (Words(" (max "), "0", Words("), crc="))
    assert {"value": "0"} in policy.findings_to_dicts([counters])[0]["why_parts"]


def _text(entry):
    (text,) = entry.values()
    return text


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_why_parts_in_the_json_spell_every_why_and_take_turns(value):
    """For every wording evaluate gives, with hostile text in each value: one key to an entry,
    `words` or `value`, never the same one twice in a row, and together they spell `why`. The
    values are the ones the finding holds, exactly, whatever report.md does with them."""
    intent, post = every_wording(value)
    findings = evaluate(intent, post, post)
    for finding, as_dict in zip(findings, policy.findings_to_dicts(findings), strict=True):
        entries = as_dict["why_parts"]
        kinds = [list(entry) for entry in entries]
        assert all(kind in (["words"], ["value"]) for kind in kinds)
        assert all(kind != after for kind, after in zip(kinds, kinds[1:], strict=False))
        assert "".join(_text(entry) for entry in entries) == as_dict["why"] == finding.why
        read = [part for part in finding.why_parts if isinstance(part, str)]
        assert [entry["value"] for entry in entries if "value" in entry] == read
        assert json.loads(json.dumps(as_dict["why_parts"])) == entries


def test_findings_to_dicts_copies_the_evidence():
    before = {"a": [1]}
    finding = _finding(before=before)
    (as_dict,) = policy.findings_to_dicts([finding])
    as_dict["before"]["a"].append(2)
    as_dict["why_parts"].append({"words": "x"})
    assert finding.before == {"a": [1]} and before == {"a": [1]}
    assert policy.findings_to_dicts([finding])[0]["why_parts"] == [{"words": "why"}]
