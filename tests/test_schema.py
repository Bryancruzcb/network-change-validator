"""Snapshot section validation reports the offending file and field."""

from __future__ import annotations

import json
import re

import pytest

from ncv.snapshot import load_snapshot


@pytest.mark.parametrize("payload", [[], {"r1": []}, {"r1": {"interfaces": {"Gi1": {"crc": "oops"}}}}])
def test_bad_snapshot_has_file_context(tmp_path, payload):
    path = tmp_path / "interface.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="interface.json"):
        load_snapshot(tmp_path)


@pytest.mark.parametrize("admin", [{"enabled": True}, {"enabled": False}, {"enabled": None}, {}])
def test_an_interface_record_loads_with_an_admin_state_and_without_one(tmp_path, admin):
    """Snapshots from before ncv stored `enabled` have no such key."""
    section = {"r1": {"interfaces": {"Gi1": {"oper_status": "down", **admin, "in_errors": 0, "crc": 0}}}}
    (tmp_path / "interface.json").write_text(json.dumps(section))
    assert load_snapshot(tmp_path)["interface"] == section


@pytest.mark.parametrize("enabled", ["false", 0, 1, []])
def test_an_admin_state_that_is_not_true_false_or_null_is_refused(tmp_path, enabled):
    section = {"r1": {"interfaces": {"Gi1": {"oper_status": "down", "enabled": enabled}}}}
    (tmp_path / "interface.json").write_text(json.dumps(section))
    field = re.escape("interface.json.r1.interfaces.Gi1.enabled: expected true, false, or null")
    with pytest.raises(ValueError, match=field):
        load_snapshot(tmp_path)


@pytest.mark.parametrize("record", [{"remote_as": "65100"}, {"remote_as": True}, {"state": 1}])
def test_bad_bgp_record_has_file_and_field_context(tmp_path, record):
    (tmp_path / "bgp.json").write_text(json.dumps({"r1": {"neighbors": {"203.0.113.1": record}}}))
    with pytest.raises(ValueError, match="bgp.json"):
        load_snapshot(tmp_path)


BY_VRF = {
    "r1": {
        "vrfs": {
            "default": {"neighbors": {"198.51.100.1": {"state": "Established", "remote_as": 65010}}},
            "NCV": {"neighbors": {"198.51.100.1": {"state": "Idle", "remote_as": None}}},
        }
    },
    "r2": {"vrfs": {}},
}


def test_bgp_section_keyed_by_vrf_loads(tmp_path):
    (tmp_path / "bgp.json").write_text(json.dumps(BY_VRF))
    assert load_snapshot(tmp_path)["bgp"] == BY_VRF


def test_bgp_node_with_both_neighbors_and_vrfs_is_refused(tmp_path):
    node = {"neighbors": {}, "vrfs": {}}
    (tmp_path / "bgp.json").write_text(json.dumps({"r1": node}))
    with pytest.raises(ValueError, match=r"bgp\.json\.r1: has both neighbors and vrfs"):
        load_snapshot(tmp_path)


def test_bad_remote_as_inside_vrfs_has_file_and_field_context(tmp_path):
    bad = {"r1": {"vrfs": {"NCV": {"neighbors": {"198.51.100.1": {"state": "Idle", "remote_as": -1}}}}}}
    (tmp_path / "bgp.json").write_text(json.dumps(bad))
    field = re.escape("bgp.json.r1.vrfs.NCV.neighbors.198.51.100.1.remote_as: expected")
    with pytest.raises(ValueError, match=field):
        load_snapshot(tmp_path)


def test_a_legacy_flat_record_whose_vrf_is_not_text_is_refused(tmp_path):
    flat = {"r1": {"neighbors": {"198.51.100.1": {"state": "Idle", "vrf": 5}}}}
    (tmp_path / "bgp.json").write_text(json.dumps(flat))
    field = re.escape("bgp.json.r1.neighbors.198.51.100.1.vrf: expected a string or null")
    with pytest.raises(ValueError, match=field):
        load_snapshot(tmp_path)


@pytest.mark.parametrize("vrf_field", ["NCV", "default", None])
def test_a_vrf_field_inside_a_by_vrf_record_is_refused(tmp_path, vrf_field):
    record = {"state": "Established", "vrf": vrf_field, "remote_as": 65010}
    (tmp_path / "bgp.json").write_text(
        json.dumps({"r1": {"vrfs": {"default": {"neighbors": {"198.51.100.1": record}}}}})
    )
    field = re.escape("bgp.json.r1.vrfs.default.neighbors.198.51.100.1.vrf: the vrf is the key, not a field")
    with pytest.raises(ValueError, match=field):
        load_snapshot(tmp_path)


@pytest.mark.parametrize(
    "node,where",
    [
        pytest.param({"vrfs": []}, "bgp.json.r1.vrfs: expected a JSON object", id="vrfs-list"),
        pytest.param({"vrfs": {"NCV": "up"}}, "bgp.json.r1.vrfs.NCV: expected a JSON object", id="vrf-text"),
        pytest.param(
            {"vrfs": {"NCV": {"neighbors": []}}},
            "bgp.json.r1.vrfs.NCV.neighbors: expected a JSON object",
            id="vrf-neighbors-list",
        ),
        pytest.param(
            {"neighbors": []}, "bgp.json.r1.neighbors: expected a JSON object", id="flat-neighbors-list"
        ),
    ],
)
def test_a_bgp_vrfs_or_neighbors_value_that_is_not_an_object_is_refused(tmp_path, node, where):
    (tmp_path / "bgp.json").write_text(json.dumps({"r1": node}))
    with pytest.raises(ValueError, match=re.escape(where)):
        load_snapshot(tmp_path)


# OSPF snapshots keyed by interface, built here: the fixtures before 2026-12-19 keep the flat shape.
BY_INTERFACE = {
    "r1": {
        "interfaces": {
            "Ethernet0/1": {"neighbors": {"2.2.2.2": {"state": "FULL"}}},
            "0.0.0.1 10.36.3.3": {"neighbors": {"2.2.2.2": {"state": None}}},
        }
    },
    "r2": {"interfaces": {}},
}


def test_ospf_section_keyed_by_interface_loads(tmp_path):
    (tmp_path / "ospf.json").write_text(json.dumps(BY_INTERFACE))
    assert load_snapshot(tmp_path)["ospf"] == BY_INTERFACE


def test_ospf_flat_section_still_loads(tmp_path):
    flat = {
        "r1": {"neighbors": {"2.2.2.2": {"state": "FULL", "interface": "Ethernet0/1"}}},
        "r2": {"neighbors": {}},
    }
    (tmp_path / "ospf.json").write_text(json.dumps(flat))
    assert load_snapshot(tmp_path)["ospf"] == flat


def test_ospf_node_with_both_neighbors_and_interfaces_is_refused(tmp_path):
    (tmp_path / "ospf.json").write_text(json.dumps({"r1": {"neighbors": {}, "interfaces": {}}}))
    with pytest.raises(ValueError, match=r"ospf\.json\.r1: has both neighbors and interfaces"):
        load_snapshot(tmp_path)


@pytest.mark.parametrize("interface_field", ["Ethernet0/1", "Ethernet0/2", None])
def test_an_interface_field_inside_a_by_interface_record_is_refused(tmp_path, interface_field):
    record = {"state": "FULL", "interface": interface_field}
    (tmp_path / "ospf.json").write_text(
        json.dumps({"r1": {"interfaces": {"Ethernet0/1": {"neighbors": {"2.2.2.2": record}}}}})
    )
    field = re.escape(
        "ospf.json.r1.interfaces.Ethernet0/1.neighbors.2.2.2.2.interface: "
        "the interface is the key, not a field"
    )
    with pytest.raises(ValueError, match=field):
        load_snapshot(tmp_path)


@pytest.mark.parametrize(
    "node,where",
    [
        pytest.param(
            {"interfaces": []}, "ospf.json.r1.interfaces: expected a JSON object", id="interfaces-list"
        ),
        pytest.param(
            {"interfaces": {"Ethernet0/1": "up"}},
            "ospf.json.r1.interfaces.Ethernet0/1: expected a JSON object",
            id="link-text",
        ),
        pytest.param(
            {"interfaces": {"Ethernet0/1": {"neighbors": []}}},
            "ospf.json.r1.interfaces.Ethernet0/1.neighbors: expected a JSON object",
            id="link-neighbors-list",
        ),
        pytest.param(
            {"interfaces": {"Ethernet0/1": {"neighbors": {"2.2.2.2": "FULL"}}}},
            "ospf.json.r1.interfaces.Ethernet0/1.neighbors.2.2.2.2: expected a JSON object",
            id="record-text",
        ),
        pytest.param(
            {"interfaces": {"Ethernet0/1": {"neighbors": {"2.2.2.2": {"state": 8}}}}},
            "ospf.json.r1.interfaces.Ethernet0/1.neighbors.2.2.2.2.state: expected a string or null",
            id="state-number",
        ),
        pytest.param(
            {"neighbors": []}, "ospf.json.r1.neighbors: expected a JSON object", id="flat-neighbors-list"
        ),
        pytest.param(
            {"neighbors": {"2.2.2.2": {"interface": 1}}},
            "ospf.json.r1.neighbors.2.2.2.2.interface: expected a string or null",
            id="flat-interface-number",
        ),
    ],
)
def test_an_ospf_value_of_the_wrong_type_is_refused(tmp_path, node, where):
    (tmp_path / "ospf.json").write_text(json.dumps({"r1": node}))
    with pytest.raises(ValueError, match=re.escape(where)):
        load_snapshot(tmp_path)
