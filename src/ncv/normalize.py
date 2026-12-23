from __future__ import annotations

from ipaddress import ip_network
from typing import Any

from .schema import validate_section


def normalize_learn(device: str, feature: str, blob: Any) -> dict[str, Any]:
    """Adapt a small set of Genie shapes; reject unsupported or ambiguous data."""
    data = learned_to_mapping(blob)
    if isinstance(data.get("info"), dict):
        data = data["info"]
    if feature == "ospf":
        payload = _ospf_neighbors(data)
    elif feature == "bgp":
        payload = _bgp_neighbors(data)
    elif feature == "routing":
        payload = {"vrfs": _vrfs(data)}
    elif feature == "interface":
        payload = {"interfaces": _ifaces(data)}
    else:
        raise ValueError(f"unsupported learned feature: {feature}")
    result = {device: payload}
    validate_section(feature, result, f"{device}.{feature}")
    return result


def learned_to_mapping(blob: Any) -> dict[str, Any]:
    if isinstance(blob, dict):
        return blob
    info = getattr(blob, "info", None)
    if isinstance(info, dict):
        return info
    # Genie leaves `info` unset when it learned nothing. A device that does not run the
    # feature looks exactly like one whose show commands all failed to parse, so this is a
    # failed capture, not an empty result.
    raise ValueError(
        "learn returned no info (the device does not run this feature, or its show commands "
        "did not parse); if the lab does not run it, leave it out of --features"
    )


# The maps Genie's OSPF Ops model lists neighbors under, each keyed by its link's name. A virtual
# link is keyed "<transit area> <router id>" and a sham link "<local> <remote>".
_OSPF_LINK_KEYS = ("interfaces", "interface", "virtual_links", "sham_links")


def _ospf_neighbors(data: dict[str, Any]) -> dict[str, Any]:
    """Key OSPF neighbors by the link they are seen on, as Genie's Ops model lists them.

    Genie 26.8 puts every neighbor at `vrf.<vrf>.address_family.ipv4.instance.<instance>.areas.
    <area>.{interfaces|virtual_links|sham_links}.<link>.neighbors.<router id>` on iosxe, ios,
    nxos, and iosxr. Genie's NX-OS parser data for `show ip ospf neighbor detail`, the input to
    that model rather than its output, holds one router id on two physical links and a virtual
    link (`genie.libs.parser.nxos.tests.ShowIpOspfNeighborDetail`, golden_output_expected). The
    link's key is the only source of its name: no neighbor record in Genie's OSPF Ops test data
    carries an `interface` field. There is no VRF, instance, or area level, so the same router id twice
    under one link name is refused, as is a neighbor under no link at all.
    """
    if not any(key in data for key in ("neighbors", "vrf")):
        raise ValueError("unsupported OSPF data: expected neighbors or vrf")
    links: dict[str, dict[str, Any]] = {}

    def walk(node: Any, link: str | None = None) -> None:
        if not isinstance(node, dict):
            return
        for key, value in node.items():
            if key == "neighbors":
                if not isinstance(value, dict):
                    raise ValueError("OSPF neighbors must be a mapping")
                for neighbor, rec in value.items():
                    if not isinstance(rec, dict):
                        raise ValueError(f"invalid OSPF neighbor {neighbor}")
                    # Genie always nests neighbors under a link; guessing one would hide a shape change.
                    if link is None:
                        raise ValueError(
                            f"OSPF neighbor {neighbor} is not under an interface, virtual link, or sham link"
                        )
                    found = links.setdefault(link, {})
                    if str(neighbor) in found:
                        raise ValueError(
                            f"ambiguous OSPF neighbor {neighbor} on {link}: "
                            "in more than one vrf, instance, or area"
                        )
                    found[str(neighbor)] = {
                        "state": rec.get("state", rec.get("neighbor_state", rec.get("adj_state")))
                    }
            elif key in _OSPF_LINK_KEYS and isinstance(value, dict):
                for name, record in value.items():
                    walk(record, str(name))
            else:
                walk(value, link)

    walk(data)
    return {"interfaces": {link: {"neighbors": found} for link, found in links.items()}}


def _bgp_neighbors(data: dict[str, Any]) -> dict[str, Any]:
    """Key BGP peers by the VRF they sit in, as Genie's Ops model does.

    Genie 26.8 puts every peer at `instance.<instance>.vrf.<vrf>.neighbor.<address>` on iosxe,
    ios, and nxos, and its own IOS XE test data holds one address in two VRFs. This shape was
    prepared from that model and test data. Lab captures hold it now: in fixtures/lab-2026-11-21,
    bgp-vrf has one address under vrf default and vrf NCV on IOS XE 17.15, and
    second-platform-iosv has R3's peer from IOS 15.9 on IOSv. No NX-OS capture exists.
    """
    if not any(key in data for key in ("instance", "vrf", "neighbor", "neighbors")):
        raise ValueError("unsupported BGP data: expected instance, vrf, or neighbor")
    vrfs: dict[str, dict[str, Any]] = {}

    def walk(node: Any, vrf: str | None = None) -> None:
        if not isinstance(node, dict):
            return
        for key, value in node.items():
            if key in ("neighbor", "neighbors"):
                if not isinstance(value, dict):
                    raise ValueError("BGP neighbors must be a mapping")
                for neighbor, rec in value.items():
                    if not isinstance(rec, dict):
                        raise ValueError(f"invalid BGP neighbor {neighbor}")
                    # Genie always nests peers under a VRF; guessing one would hide a shape change.
                    if vrf is None:
                        raise ValueError(f"BGP neighbor {neighbor} is not under a vrf")
                    found = vrfs.setdefault(vrf, {})
                    if str(neighbor) in found:
                        raise ValueError(
                            f"ambiguous BGP neighbor {neighbor} in vrf {vrf}: multiple instances"
                        )
                    found[str(neighbor)] = _bgp_record(rec)
            elif key == "vrf" and isinstance(value, dict):
                for name, record in value.items():
                    walk(record, str(name))
            else:
                walk(value, vrf)

    walk(data)
    return {"vrfs": {vrf: {"neighbors": found} for vrf, found in vrfs.items()}}


def _bgp_record(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "state": rec.get("session_state", rec.get("state", rec.get("neighbor_state"))),
        "remote_as": _counter(rec, "remote_as"),
    }


def _vrfs(data: dict[str, Any]) -> dict[str, Any]:
    if "vrfs" in data:
        return data["vrfs"]
    vrfs = data.get("vrf")
    if not isinstance(vrfs, dict):
        raise ValueError("unsupported routing data: expected vrf or vrfs")
    out = {}
    for name, rec in vrfs.items():
        if not isinstance(rec, dict):
            raise ValueError(f"invalid routing VRF {name}")
        routes: dict[str, Any] = {}
        _collect_routes(rec, routes)
        out[str(name)] = {"routes": routes}
    return out


def _collect_routes(node: Any, out: dict[str, Any]) -> None:
    if not isinstance(node, dict):
        return
    for key, rec in node.items():
        if key == "routes":
            if not isinstance(rec, dict):
                raise ValueError("routing routes must be a mapping")
            for prefix, route in rec.items():
                if not isinstance(route, dict):
                    raise ValueError(f"invalid route {prefix}")
                prefix = str(ip_network(prefix))
                if prefix in out:
                    raise ValueError(f"ambiguous duplicate route {prefix}")
                out[prefix] = {"protocol": route.get("protocol", route.get("source_protocol"))}
        else:
            _collect_routes(rec, out)


def _counter(record: dict[str, Any], *names: str) -> int | None:
    for name in names:
        if name in record:
            value = record[name]
            if isinstance(value, str) and value.isdecimal():
                return int(value)
            return value  # Schema validation rejects malformed values; unknown stays None.
    return None


# Genie's Interface ops key their info by interface name and add a "vrf" membership summary.
# A record carrying one of these was described by `show interfaces`: it reports a status.
_GENIE_STATUS_KEYS = frozenset({"oper_status", "enabled", "counters", "type", "mtu", "mac_address"})
# NX-OS also lists ports that `show interface` does not describe, from `show vrf all interface`
# (a record holding only its own `vrf`, a string) and `show interface switchport` (only
# switchport keys). Such a record is still an interface, one whose status was not reported.
# Prepared from Genie 26.8's NX-OS test data; no NX-OS capture exists (the 2026-11-21 NX-OS
# attempt stopped before any capture).
_GENIE_INTERFACE_KEYS = _GENIE_STATUS_KEYS | {"vrf", "switchport_enable", "switchport_mode"}


def _genie_interface_records(data: dict[str, Any]) -> dict[str, Any] | None:
    """The interface records of Genie's Ops shape, or None when `data` is not that shape.

    Every record must be a mapping that carries an interface key, and at least one must carry a
    status key. The second rule keeps a parser failure from passing as an empty capture: IOS XE
    builds records from `show vrf` as well as `show interfaces`, so when the latter fails to
    parse the learn can hold nothing but `{"Ethernet0/2": {"vrf": "Mgmt-intf"}}`.
    """
    # A top-level "vrf" is the older membership summary, skipped by name; a record's own "vrf"
    # is a string inside the record and is one of its interface keys.
    records = {name: rec for name, rec in data.items() if name != "vrf"}
    every_record_is_an_interface = all(
        isinstance(rec, dict) and _GENIE_INTERFACE_KEYS & rec.keys() for rec in records.values()
    )
    if not (records and every_record_is_an_interface):
        return None
    if not any(_GENIE_STATUS_KEYS & rec.keys() for rec in records.values()):
        return None
    return records


def _ifaces(data: dict[str, Any]) -> dict[str, Any]:
    src = data.get("interfaces")
    if src is None:
        src = _genie_interface_records(data)
    if not isinstance(src, dict):
        raise ValueError("unsupported interface data: expected interfaces")
    out = {}
    for name, rec in src.items():
        if not isinstance(rec, dict):
            raise ValueError(f"invalid interface {name}")
        counters = rec.get("counters", rec)
        if not isinstance(counters, dict):
            raise ValueError(f"invalid counters for interface {name}")
        out[str(name)] = {
            "oper_status": rec.get("oper_status"),
            "enabled": rec.get("enabled"),  # the admin state; read by evidence.marked_enabled
            "in_errors": _counter(counters, "in_errors", "in_error"),
            "crc": _counter(counters, "crc", "in_crc_errors"),
        }
    return out
