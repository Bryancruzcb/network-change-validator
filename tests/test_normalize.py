"""Genie-shaped learn output is adapted, or rejected when ambiguous."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ncv.normalize import learned_to_mapping, normalize_learn


def _ospf_area(vrf="default", instance="1", area="0.0.0.0", **links):
    """Genie's OSPF Ops path to one area: `links` maps a link kind (interfaces, virtual_links,
    sham_links) to {link name: {router id: neighbor record}}."""
    area_node = {
        kind: {name: {"neighbors": neighbors} for name, neighbors in named.items()}
        for kind, named in links.items()
    }
    return {vrf: {"address_family": {"ipv4": {"instance": {instance: {"areas": {area: area_node}}}}}}}


def test_ospf_files_a_neighbor_under_its_parent_interface():
    data = {
        "info": {
            "vrf": _ospf_area(interfaces={"Gi1": {"10.0.0.2": {"state": "FULL", "address": "10.0.0.2"}}})
        }
    }
    assert normalize_learn("r1", "ospf", data) == {
        "r1": {"interfaces": {"Gi1": {"neighbors": {"10.0.0.2": {"state": "FULL"}}}}}
    }


def test_ospf_one_router_id_on_two_interfaces_is_two_records():
    data = {
        "vrf": _ospf_area(
            interfaces={"Gi1": {"10.0.0.2": {"state": "FULL"}}, "Gi2": {"10.0.0.2": {"state": "INIT"}}}
        )
    }
    assert normalize_learn("r1", "ospf", data)["r1"]["interfaces"] == {
        "Gi1": {"neighbors": {"10.0.0.2": {"state": "FULL"}}},
        "Gi2": {"neighbors": {"10.0.0.2": {"state": "INIT"}}},
    }


def test_ospf_one_router_id_in_two_vrfs_on_two_interfaces_is_two_records():
    data = {
        "vrf": {
            **_ospf_area(interfaces={"Gi1": {"10.0.0.2": {"state": "full"}}}),
            **_ospf_area("VRF1", "2", "0.0.0.1", interfaces={"Gi3": {"10.0.0.2": {"state": "full"}}}),
        }
    }
    assert normalize_learn("r1", "ospf", data)["r1"]["interfaces"] == {
        "Gi1": {"neighbors": {"10.0.0.2": {"state": "full"}}},
        "Gi3": {"neighbors": {"10.0.0.2": {"state": "full"}}},
    }


def test_ospf_a_virtual_link_and_a_physical_link_to_one_router_are_two_records():
    # An ABR that is both a physical neighbor and a virtual-link peer; Genie keys a virtual link
    # "<transit area> <router id>".
    data = {
        "vrf": _ospf_area(
            area="0.0.0.1",
            interfaces={"GigabitEthernet2": {"10.36.3.3": {"state": "full"}}},
            virtual_links={"0.0.0.1 10.36.3.3": {"10.36.3.3": {"state": "full"}}},
        )
    }
    assert normalize_learn("r1", "ospf", data)["r1"]["interfaces"] == {
        "GigabitEthernet2": {"neighbors": {"10.36.3.3": {"state": "full"}}},
        "0.0.0.1 10.36.3.3": {"neighbors": {"10.36.3.3": {"state": "full"}}},
    }


def test_ospf_a_sham_link_is_keyed_by_its_name():
    data = {"vrf": _ospf_area(sham_links={"10.229.11.11 10.151.22.22": {"10.151.22.22": {"state": "full"}}})}
    assert normalize_learn("r1", "ospf", data)["r1"]["interfaces"] == {
        "10.229.11.11 10.151.22.22": {"neighbors": {"10.151.22.22": {"state": "full"}}}
    }


def test_ospf_the_singular_interface_parent_key_is_still_read():
    data = {
        "vrf": {"default": {"interface": {"Gi1": {"neighbors": {"10.0.0.2": {"neighbor_state": "FULL"}}}}}}
    }
    assert normalize_learn("r1", "ospf", data)["r1"]["interfaces"] == {
        "Gi1": {"neighbors": {"10.0.0.2": {"state": "FULL"}}}
    }


def test_ospf_the_same_router_id_twice_under_one_link_name_is_rejected():
    # The link name is the only key, so the same interface name in two VRFs (or instances, or
    # areas) cannot hold one router id twice.
    data = {
        "vrf": {
            **_ospf_area(interfaces={"Gi1": {"10.0.0.2": {"state": "full"}}}),
            **_ospf_area("VRF1", interfaces={"Gi1": {"10.0.0.2": {"state": "full"}}}),
        }
    }
    with pytest.raises(
        ValueError, match="ambiguous OSPF neighbor 10.0.0.2 on Gi1: in more than one vrf, instance, or area"
    ):
        normalize_learn("r1", "ospf", data)


@pytest.mark.parametrize(
    "data",
    [
        {"neighbors": {"10.0.0.2": {"state": "FULL"}}},
        {"vrf": {"default": {"areas": {"0.0.0.0": {"neighbors": {"10.0.0.2": {"state": "FULL"}}}}}}},
        # A record's own interface field is not a link: the old adapter filed it under that name.
        {"neighbors": {"10.0.0.2": {"state": "FULL", "interface": "Gi1"}}},
    ],
)
def test_ospf_a_neighbor_under_no_link_is_rejected_not_guessed(data):
    with pytest.raises(
        ValueError, match="OSPF neighbor 10.0.0.2 is not under an interface, virtual link, or sham link"
    ):
        normalize_learn("r1", "ospf", data)


def test_ospf_a_records_own_interface_field_is_ignored_for_the_parent_key():
    # Genie's Ops never puts `interface` in a neighbor record; the parent key is the only source,
    # so a virtual link is never filed under another name.
    data = {
        "vrf": _ospf_area(
            virtual_links={"0.0.0.1 10.36.3.3": {"10.36.3.3": {"state": "full", "interface": "Gi9"}}}
        )
    }
    assert normalize_learn("r1", "ospf", data)["r1"]["interfaces"] == {
        "0.0.0.1 10.36.3.3": {"neighbors": {"10.36.3.3": {"state": "full"}}}
    }


@pytest.mark.parametrize(
    "data", [{"neighbors": {}}, {"vrf": {}}, {"vrf": _ospf_area(interfaces={"Gi1": {}})}]
)
def test_ospf_a_device_with_no_neighbors_writes_an_empty_interfaces_map(data):
    assert normalize_learn("r1", "ospf", data) == {"r1": {"interfaces": {}}}


@pytest.mark.parametrize(
    "data,message",
    [
        ({"neighbors": []}, "OSPF neighbors must be a mapping"),
        ({"vrf": _ospf_area(interfaces={"Gi1": {"10.0.0.2": "FULL"}})}, "invalid OSPF neighbor 10.0.0.2"),
    ],
)
def test_ospf_malformed_neighbors_are_rejected(data, message):
    with pytest.raises(ValueError, match=message):
        normalize_learn("r1", "ospf", data)


GENIE_OSPF_DATASETS = [
    ("iosxe", "OspfInfo", 5),
    ("iosxe", "OspfInfo_custom", 1),
    ("ios", "OspfInfo", 5),
    ("nxos", "OspfInfo", 6),
    ("nxos", "OspfInfo_custom", 3),
    ("iosxr", "OspfInfo", 4),
    ("iosxr", "OspfInfo_custom", 2),
]


def _genie_neighbor_records(node, link=None):
    """Every (link, router id, record) in Genie's OSPF Ops data, found independently of ncv."""
    if not isinstance(node, dict):
        return []
    found = []
    for key, value in node.items():
        if key == "neighbors" and isinstance(value, dict):
            found += [(link, rid, rec) for rid, rec in value.items()]
        elif key in ("interfaces", "virtual_links", "sham_links") and isinstance(value, dict):
            found += [item for name, rec in value.items() for item in _genie_neighbor_records(rec, name)]
        else:
            found += _genie_neighbor_records(value, link)
    return found


@pytest.mark.parametrize(("os_name", "attribute", "count"), GENIE_OSPF_DATASETS)
def test_ospf_genie_test_data_normalizes_to_one_record_per_link_and_router_id(os_name, attribute, count):
    """Genie 26.8's own OSPF Ops test data, replayed through ncv's adapter: every neighbor lands
    under the link Genie lists it under, none is refused, and no Genie neighbor record carries an
    `interface` key (the premise for reading the link from the parent key alone)."""
    pytest.importorskip("genie.libs.ops.ospf")
    output = pytest.importorskip(f"genie.libs.ops.ospf.{os_name}.tests.ospf_output").OspfOutput
    data = getattr(output, attribute)
    records = _genie_neighbor_records(data)
    assert len(records) == count
    assert all("interface" not in rec for _, _, rec in records)
    links = normalize_learn("R1", "ospf", data)["R1"]["interfaces"]
    assert sum(len(link["neighbors"]) for link in links.values()) == count
    assert {(link, rid): rec["state"] for link, rid, rec in records} == {
        (link, rid): rec["state"] for link, node in links.items() for rid, rec in node["neighbors"].items()
    }


def test_bgp_session_state_vrf_and_remote_as_are_normalized():
    data = {
        "info": {
            "instance": {
                "default": {
                    "vrf": {
                        "default": {
                            "neighbor": {
                                "203.0.113.1": {"session_state": "Established", "remote_as": "65100"}
                            }
                        }
                    }
                }
            }
        }
    }
    rec = normalize_learn("r1", "bgp", data)["r1"]["vrfs"]["default"]["neighbors"]["203.0.113.1"]
    assert rec == {"state": "Established", "remote_as": 65100}


def test_bgp_same_address_in_two_vrfs_is_two_records():
    data = {
        "instance": {
            "default": {
                "vrf": {
                    name: {"neighbor": {"203.0.113.1": {"session_state": "established"}}}
                    for name in ("default", "mgmt")
                }
            }
        }
    }
    vrfs = normalize_learn("r1", "bgp", data)["r1"]["vrfs"]
    assert vrfs == {
        name: {"neighbors": {"203.0.113.1": {"state": "established", "remote_as": None}}}
        for name in ("default", "mgmt")
    }


def test_bgp_same_address_twice_in_one_vrf_across_instances_is_rejected():
    data = {
        "instance": {
            name: {"vrf": {"default": {"neighbor": {"203.0.113.1": {"session_state": "Established"}}}}}
            for name in ("default", "second")
        }
    }
    with pytest.raises(
        ValueError, match="ambiguous BGP neighbor 203.0.113.1 in vrf default: multiple instances"
    ):
        normalize_learn("r1", "bgp", data)


@pytest.mark.parametrize(
    "data",
    [
        {"neighbor": {"203.0.113.1": {"session_state": "Established"}}},
        {"instance": {"default": {"neighbors": {"203.0.113.1": {"session_state": "Established"}}}}},
    ],
)
def test_bgp_neighbor_outside_any_vrf_is_rejected_not_guessed(data):
    with pytest.raises(ValueError, match="BGP neighbor 203.0.113.1 is not under a vrf"):
        normalize_learn("r1", "bgp", data)


def test_bgp_two_vrf_input_shaped_like_genie_test_data_normalizes_to_two_vrfs():
    # Shaped like Genie 26.8's IOS XE BGP Ops test data (`bgp_info`): the same peers in `default`
    # and `VRF1`, remote AS 65000, one IPv4 and one IPv6 peer each. Built here, not a capture.
    peers = {
        "2.2.2.2": {"remote_as": 65000, "session_state": "Established", "bgp_version": 4, "shutdown": False},
        "2001:2:2:2::2": {"remote_as": 65000, "session_state": "Established", "shutdown": False},
    }
    data = {
        "instance": {
            "default": {"bgp_id": 65000, "vrf": {"default": {"neighbor": peers}, "VRF1": {"neighbor": peers}}}
        }
    }
    vrfs = normalize_learn("R1", "bgp", data)["R1"]["vrfs"]
    expected = {address: {"state": "Established", "remote_as": 65000} for address in peers}
    assert vrfs == {"default": {"neighbors": expected}, "VRF1": {"neighbors": expected}}


def test_bgp_shape_without_neighbors_normalizes_to_none():
    data = {"instance": {"default": {"bgp_id": 65001, "vrf": {"default": {}}}}}
    assert normalize_learn("r1", "bgp", data) == {"r1": {"vrfs": {}}}


def test_a_learn_that_returned_no_info_is_a_failed_capture():
    # Genie's ops object for a feature the device does not run: internals, but no `info`.
    learned_nothing = SimpleNamespace(to_dict=lambda: {"attributes": None, "commands": None})
    with pytest.raises(ValueError, match="no info.*leave it out of --features"):
        learned_to_mapping(learned_nothing)


def test_routing_uses_source_protocol_not_route_preference():
    data = {
        "vrf": {
            "default": {
                "address_family": {
                    "ipv4": {
                        "routes": {
                            "10.0.0.0/24": {"source_protocol": "ospf", "route_preference": 110},
                            "10.1.0.0/24": {"route_preference": 110},
                        }
                    }
                }
            }
        }
    }
    routes = normalize_learn("r1", "routing", data)["r1"]["vrfs"]["default"]["routes"]
    assert routes["10.0.0.0/24"]["protocol"] == "ospf"
    assert routes["10.1.0.0/24"]["protocol"] is None


def test_interface_missing_counters_remain_unknown():
    data = {"info": {"interfaces": {"Gi1": {"oper_status": "up", "counters": {"in_errors": "0"}}}}}
    rec = normalize_learn("r1", "interface", data)["r1"]["interfaces"]["Gi1"]
    assert rec == {"oper_status": "up", "enabled": None, "in_errors": 0, "crc": None}


def test_interface_accepts_genie_ops_shape():
    data = {
        "Ethernet0/1": {
            "oper_status": "up",
            "enabled": True,
            "counters": {"in_errors": 0, "in_crc_errors": 2},
        },
        "Ethernet0/3": {"oper_status": "down", "enabled": False},
        "vrf": {"Mgmt-intf": {"interfaces": ["Ethernet0/2"]}},
    }
    interfaces = normalize_learn("r1", "interface", data)["r1"]["interfaces"]
    assert interfaces == {
        "Ethernet0/1": {"oper_status": "up", "enabled": True, "in_errors": 0, "crc": 2},
        "Ethernet0/3": {"oper_status": "down", "enabled": False, "in_errors": None, "crc": None},
    }


def test_interface_keeps_the_admin_state_beside_the_status_and_apart_from_it():
    """`enabled` sits right after `oper_status`, and a record that holds only one of the two keeps
    it. The records are built here. The parser test below gives the same two shapes from Genie's own
    parsers, for `loopback9` on NX-OS and `pseudowire1` on IOS XE, where Genie is installed."""
    data = {
        "Ethernet0/1": {"oper_status": "up"},
        "loopback9": {"enabled": False},
        "pseudowire1": {"enabled": True},
    }
    interfaces = normalize_learn("r1", "interface", data)["r1"]["interfaces"]
    # Compared as lists of pairs, so that the order of the keys counts.
    assert {name: list(record.items()) for name, record in interfaces.items()} == {
        "Ethernet0/1": [("oper_status", "up"), ("enabled", None), ("in_errors", None), ("crc", None)],
        "loopback9": [("oper_status", None), ("enabled", False), ("in_errors", None), ("crc", None)],
        "pseudowire1": [("oper_status", None), ("enabled", True), ("in_errors", None), ("crc", None)],
    }


@pytest.mark.parametrize("enabled", ["false", 0, 1, [False]])
def test_an_admin_state_that_is_not_true_or_false_fails_the_learn(enabled):
    """A capture stores no value it cannot read: the adapter validates what it returns."""
    data = {"Ethernet0/1": {"oper_status": "down", "enabled": enabled}}
    with pytest.raises(ValueError, match=r"Ethernet0/1\.enabled: expected true, false, or null"):
        normalize_learn("r1", "interface", data)


def test_interface_genie_shape_rejects_non_interface_records():
    data = {"Ethernet0/1": {"oper_status": "up"}, "summary": {"total": 4}}
    with pytest.raises(ValueError, match="unsupported"):
        normalize_learn("r1", "interface", data)


# Shaped like Genie 26.8's NX-OS InterfaceOpsOutput_info (genie.libs.ops.interface.nxos.tests),
# trimmed to one record of each kind; not a capture. NX-OS lists ports `show interface` does not
# describe (only their own `vrf`), a switchport's record holds only switchport keys, Genie
# capitalizes `mgmt0`, and Mgmt0 has counters without input errors.
NXOS_INTERFACES = {
    "Ethernet2/1": {
        "oper_status": "up",
        "enabled": True,
        "type": "1000/10000 Ethernet",
        "mtu": 1600,
        "vrf": "VRF1",
        "counters": {"in_errors": 0, "in_crc_errors": 0, "in_pkts": 2},
    },
    "Ethernet2/10": {"vrf": "default"},
    "Ethernet2/3": {
        "access_vlan": 1,
        "native_vlan": 1,
        "switchport_enable": True,
        "switchport_mode": "access",
        "trunk_vlans": "1-4094",
    },
    "Mgmt0": {"oper_status": "up", "enabled": True, "vrf": "management", "counters": {"in_pkts": 9}},
    "Null0": {"vrf": "default"},
}


def test_interface_nxos_records_without_a_status_are_kept_as_unknown():
    interfaces = normalize_learn("r3", "interface", NXOS_INTERFACES)["r3"]["interfaces"]
    unknown = {"oper_status": None, "enabled": None, "in_errors": None, "crc": None}
    assert interfaces == {
        "Ethernet2/1": {"oper_status": "up", "enabled": True, "in_errors": 0, "crc": 0},
        "Ethernet2/10": unknown,
        "Ethernet2/3": unknown,
        "Mgmt0": {"oper_status": "up", "enabled": True, "in_errors": None, "crc": None},
        "Null0": unknown,
    }


def test_interface_records_that_only_name_a_vrf_are_refused_when_no_record_has_a_status():
    """IOS XE builds records from `show vrf` as well as `show interfaces`; if the latter fails to
    parse, this is all the learn holds, and it must not pass as a capture of one interface."""
    with pytest.raises(ValueError, match="unsupported interface data"):
        normalize_learn("r1", "interface", {"Ethernet0/2": {"vrf": "Mgmt-intf"}})
    switchports_only = {"Ethernet2/3": NXOS_INTERFACES["Ethernet2/3"], "Null0": {"vrf": "default"}}
    with pytest.raises(ValueError, match="unsupported interface data"):
        normalize_learn("r3", "interface", switchports_only)


def test_a_records_own_vrf_string_is_not_the_top_level_vrf_summary():
    data = {
        "Ethernet0/1": {"oper_status": "up", "vrf": "NCV"},
        "vrf": {"NCV": {"interfaces": ["Ethernet0/1"]}},
    }
    interfaces = normalize_learn("r1", "interface", data)["r1"]["interfaces"]
    (record,) = interfaces.values()
    assert record == {"oper_status": "up", "enabled": None, "in_errors": None, "crc": None}


DOWN_BY_ADMIN = "is administratively down (Administratively down), line protocol is down"


@pytest.mark.parametrize(
    "os_name,output,status,enabled",
    [
        ("iosxe", "Ethernet0/3 is administratively down, line protocol is down", "down", False),
        ("iosxe", "Ethernet0/3 is deleted, line protocol is down", "down", False),
        ("iosxe", "Ethernet0/3 is down, line protocol is down", "down", True),
        ("iosxe", "Ethernet0/3 is up, line protocol is down", "down", True),
        ("iosxe", "Tunnel0 is administratively down, line protocol is up", "up", False),
        ("iosxe", "pseudowire1 is up", None, True),
        ("ios", "GigabitEthernet0/1 is administratively down, line protocol is down", "down", False),
        ("nxos", "Ethernet1/3 is down (Administratively down)\nadmin state is down", "down", False),
        ("nxos", f"Vlan23 {DOWN_BY_ADMIN}, autostate enabled", "down", False),
        ("nxos", "loopback9 is administratively down", None, False),
        ("nxos", "Ethernet1/3 is down (Link not connected)\nadmin state is up", "down", True),
        ("nxos", "Ethernet1/3 is down (XCVR not inserted)\nadmin state is down", "down", True),
    ],
)
def test_genies_own_interface_parsers_give_the_admin_state_ncv_stores(os_name, output, status, enabled):
    """Genie's `show interfaces` parser for IOS XE and IOS, and its `show interface` one for NX-OS,
    on status lines made up here, not captured. They hold what docs/LIVE.md says `enabled` means:
    false for administratively down and, on IOS XE, for deleted; true only says that the status line
    says neither, so an NX-OS port with no transceiver reads true though its `admin state is down`."""
    parsers = pytest.importorskip(f"genie.libs.parser.{os_name}.show_interface")
    if os_name == "nxos":
        learned = parsers.ShowInterface(device=Mock()).cli("show interface", output=output)
    else:
        learned = parsers.ShowInterfaces(device=Mock()).cli(output=output)
    (record,) = normalize_learn("r1", "interface", learned)["r1"]["interfaces"].values()
    assert (record["oper_status"], record["enabled"]) == (status, enabled)


@pytest.mark.parametrize("data", [{"unexpected": {}}, {}])
@pytest.mark.parametrize("feature", ["ospf", "bgp", "routing", "interface", "unknown"])
def test_unsupported_learn_shapes_rejected(feature, data):
    with pytest.raises(ValueError, match="unsupported"):
        normalize_learn("r1", feature, data)


def test_ospf_genie_nxos_parser_data_keeps_one_router_id_on_three_links_apart():
    """Genie's NX-OS parser golden data for `show ip ospf neighbor detail`, the input to the OSPF
    Ops model rather than its output, lists 10.64.4.4 on two physical links and a virtual link and
    10.4.1.1 on two physical links. Before neighbors were keyed by link it aborted the capture."""
    golden = pytest.importorskip(
        "genie.libs.parser.nxos.tests.ShowIpOspfNeighborDetail.cli.equal.golden_output_expected"
    )
    links = normalize_learn("R1", "ospf", golden.expected_output)["R1"]["interfaces"]
    assert sum(len(link["neighbors"]) for link in links.values()) == 9
    listing = {
        rid: sorted(name for name, link in links.items() if rid in link["neighbors"])
        for rid in ("10.64.4.4", "10.4.1.1")
    }
    assert listing == {
        "10.64.4.4": ["0.0.0.1 10.64.4.4", "Ethernet1/5", "Ethernet2/3"],
        "10.4.1.1": ["Ethernet1/2", "Ethernet2/4"],
    }
