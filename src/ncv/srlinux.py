"""Read a Nokia SR Linux lab over its JSON-RPC interface into ncv's snapshot files.

Genie's models of OSPF, BGP, routes, and interfaces have no SR Linux version, so SR Linux has a
collector of its own. It asks each device the fixed questions in REQUESTS and nothing else, turns
the answers into the same five section files a Genie capture writes, and publishes them only when
every device answered every question. The rules and the report read them unchanged. It needs the
standard library, and PyYAML, which ncv has already, for the devices file.

The mapping was written from the answers of SR Linux 26.7.2. docs/LIVE.md, "Nokia SR Linux", lists
what each field means there, and what SR Linux has no equal for.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import re
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_network
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

from .schema import LEARNED_FEATURES, validate_section
from .snapshot import capture_times, snapshot_destination, utc_now, write_sections

USER_VARIABLE = "NCV_SRL_USER"
PASSWORD_VARIABLE = "NCV_SRL_PASS"
# The configuration is the slow answer: 4 to 12 s from a lab node that had settled, and longer
# right after it booted.
TIMEOUT_SECONDS = 120
CONFIG_STEP = "read running config"


def _state(*paths: str) -> dict[str, Any]:
    commands = [{"path": path, "datastore": "state"} for path in paths]
    return {"jsonrpc": "2.0", "id": 1, "method": "get", "params": {"commands": commands}}


_INSTANCES = "/network-instance[name=*]"
_OSPF = f"{_INSTANCES}/protocols/ospf/instance[name=*]"
_BGP = f"{_INSTANCES}/protocols/bgp"
# Everything ncv ever sends to a device. `get` reads the state datastore, and the one CLI command
# is `info`, which prints the configuration. JSON-RPC's `set`, and every CLI command that changes
# something, are not in the table, and nothing here sends a request that is not in it.
#
# SR Linux answers `{}`, with no error, for a path that matches nothing. So where a section can be
# there and empty, the first path asks for what holds it: that tells a device whose last neighbor
# is gone from one that does not run the protocol. Every key is a wildcard, because an exact key
# gives an answer of another shape.
REQUESTS: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "version": _state("/system/information/version"),
        "ospf": _state(
            f"{_OSPF}/version", f"{_OSPF}/area[area-id=*]/interface[interface-name=*]/neighbor[router-id=*]"
        ),
        "bgp": _state(f"{_BGP}/oper-state", f"{_BGP}/neighbor[peer-address=*]"),
        "routing": _state(f"{_INSTANCES}/oper-state", f"{_INSTANCES}/route-table/ipv4-unicast/route"),
        "interface": _state("/interface[name=*]"),
        "config": {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "cli",
            "params": {"commands": ["info flat from running"], "output-format": "text"},
        },
    }
)

# SR Linux's route types that mean what one of Genie's protocol names means. `bgp` and `static`
# are the same word in both. Any other type keeps SR Linux's own word. `host` is one of those: it
# covers the router's own addresses, which IOS lists as `local`, a loopback's /32, which IOS lists
# as `connected`, and each subnet's broadcast address, which IOS does not list.
ROUTE_PROTOCOLS = {"local": "connected", "ospfv2": "ospf"}


class _Refused(ValueError):
    """ncv's own refusal of an answer, in ncv's words. During the config read its text holds
    nothing the device said, so it is the only text of that step that is shown."""


@dataclass(frozen=True)
class Device:
    name: str
    host: str
    port: int = 443
    ca_file: str | None = None


# How a question is asked: the device and the question's name in, the decoded reply out.
Ask = Callable[[Device, str], Any]


def load_devices(path: str | Path) -> tuple[Device, ...]:
    """The devices a devices file lists. A `ca_file` is read relative to that file's folder."""
    where = str(path)
    text = Path(path).read_text(encoding="utf-8")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {where}") from exc
    entries = data.get("devices") if isinstance(data, dict) else None
    if not isinstance(entries, dict) or not entries or set(data) != {"devices"}:
        raise ValueError(f"{where}: expected a devices mapping with at least one device, and nothing else")
    folder = Path(path).parent
    return tuple(_device(name, entry, folder, f"{where}.devices.{name}") for name, entry in entries.items())


def _device(name: Any, entry: Any, folder: Path, where: str) -> Device:
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(f"unsupported lab device name {name!r}; use letters, digits, _ or -")
    if not isinstance(entry, dict) or not {"host"} <= set(entry) <= {"host", "port", "ca_file"}:
        # The keys are not named: a login written here by mistake must not reach the terminal.
        raise ValueError(f"{where}: expected host, and optionally port and ca_file, and nothing else")
    host, port, ca_file = entry["host"], entry.get("port", 443), entry.get("ca_file")
    if not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", host):
        raise ValueError(f"{where}.host: expected a host name or an IPv4 address, with no scheme or port")
    if type(port) is not int or not 0 < port < 65536:
        raise ValueError(f"{where}.port: expected a port number")
    if ca_file is not None and (not isinstance(ca_file, str) or not ca_file):
        raise ValueError(f"{where}.ca_file: expected a file name")
    return Device(name, host, port, None if ca_file is None else str(folder / ca_file))


def _require_ca_files(devices: tuple[Device, ...], where: str) -> None:
    """Name a certificate file that is not there. Python's ssl gives no file name for it."""
    for device in devices:
        if device.ca_file is not None and not Path(device.ca_file).is_file():
            raise ValueError(
                f"{where}.devices.{device.name}.ca_file: {device.ca_file} does not exist; is the lab started?"
            )


def _login() -> tuple[str, str]:
    user, password = os.environ.get(USER_VARIABLE), os.environ.get(PASSWORD_VARIABLE)
    if not user or not password:
        raise ValueError(f"set {USER_VARIABLE} and {PASSWORD_VARIABLE} to the lab's SR Linux login")
    return user, password


def https_ask(user: str, password: str) -> Ask:
    """Ask over HTTPS with this login. The caller names a question and never gives a request, so
    nothing outside REQUESTS can be sent."""
    token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
    headers = {"Content-Type": "application/json", "Authorization": f"Basic {token}"}

    def ask(device: Device, question: str) -> Any:
        body = json.dumps(REQUESTS[question])
        # The default context checks the certificate and the host name, and nothing here turns
        # that off. http.client follows no redirect and reads no proxy setting, so the login goes
        # to this host only, after its certificate is accepted.
        context = ssl.create_default_context(cafile=device.ca_file)
        link = http.client.HTTPSConnection(device.host, device.port, timeout=TIMEOUT_SECONDS, context=context)
        try:
            link.request("POST", "/jsonrpc", body, headers)
            response = link.getresponse()
            answer = response.read()
        finally:
            link.close()
        if response.status == 401:
            raise _Refused("the device refused the login (HTTP 401)")
        if response.status != 200:
            raise _Refused(f"the device answered HTTP {response.status}")
        return json.loads(answer)

    return ask


def answers(reply: Any, question: str) -> list[Any]:
    """The reply's results, one for each path or command the question holds."""
    error = reply.get("error") if isinstance(reply, dict) else None
    if error is not None:
        # What a device says about its configuration can quote it, so that text is not repeated.
        said = error.get("message") if isinstance(error, dict) and question != "config" else None
        raise _Refused(
            f"the device refused the request: {said}" if said else "the device refused the request"
        )
    asked = len(REQUESTS[question]["params"]["commands"])
    result = reply.get("result") if isinstance(reply, dict) else None
    if not isinstance(result, list) or len(result) != asked:
        raise _Refused(f"unsupported JSON-RPC answer: expected a list of {asked} result(s)")
    return result


# SR Linux names the YANG model a name comes from, as in `srl_nokia-bgp:bgp`. It does so in keys,
# and in the values that are a model's own words.
_MODEL = re.compile(r"^srl_nokia-[a-z0-9-]+:")


def _word(value: Any) -> Any:
    return _MODEL.sub("", value) if isinstance(value, str) else value


def _plain(node: Any) -> Any:
    """The same data with the model name taken off every key. Values are left alone: an IPv6
    address holds colons too, so only the fields known to hold a model's word are read by _word."""
    if isinstance(node, list):
        return [_plain(item) for item in node]
    if not isinstance(node, dict):
        return node
    names = [_word(key) for key in node]
    for name in names:
        if names.count(name) > 1:
            raise _Refused(f"unsupported SR Linux data: two models give one object the name {name}")
    return {_word(key): _plain(value) for key, value in node.items()}


def _object(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _Refused(f"unsupported SR Linux data: {what} is not an object")
    return value


def _inside(node: Any, *path: str) -> dict[str, Any]:
    """The object at `path`, empty when a step of it is absent: SR Linux leaves out what matches
    nothing."""
    found, what = node, "an answer or a record"
    for step in path:
        found, what = _object(found, what).get(step, {}), step
    return _object(found, what)


def _rows(node: Any, *path: str) -> list[dict[str, Any]]:
    """The records of the list at `path`, or none when a step of it is absent."""
    *parents, last = path
    rows = _inside(node, *parents).get(last, [])
    if not isinstance(rows, list):
        raise _Refused(f"unsupported SR Linux data: {last} is not a list")
    return [_object(row, f"a record of {last}") for row in rows]


def _key(row: dict[str, Any], field: str) -> str:
    """The text that names a record."""
    value = row.get(field)
    if not isinstance(value, str) or not value:
        raise _Refused(f"unsupported SR Linux data: a record has no {field}")
    return value


def _count(value: Any) -> Any:
    """A counter, which SR Linux writes as text. Schema validation refuses what is not a count."""
    return int(value) if isinstance(value, str) and value.isdecimal() else value


def _ospf(versions: Any, neighbors: Any) -> dict[str, Any]:
    """Key OSPFv2 neighbors by the link they are seen on, as the Genie path does. A link is a
    subinterface, such as ethernet-1/1.0. OSPFv3 instances are left out: Genie's OSPF is v2."""
    listed = {
        (_key(vrf, "name"), _key(instance, "name")): _word(instance.get("version"))
        for vrf in _rows(versions, "network-instance")
        for instance in _rows(vrf, "protocols", "ospf", "instance")
    }
    if "ospf-v2" not in listed.values():
        raise _Refused(
            "the device runs no OSPFv2 instance; if the lab does not run it, leave ospf out of --features"
        )
    links: dict[str, dict[str, Any]] = {}
    for vrf in _rows(neighbors, "network-instance"):
        for instance in _rows(vrf, "protocols", "ospf", "instance"):
            name = (_key(vrf, "name"), _key(instance, "name"))
            if name not in listed:
                raise _Refused(f"OSPF instance {name[1]} in network instance {name[0]} gave no version")
            if listed[name] != "ospf-v2":
                continue
            for area in _rows(instance, "area"):
                for link in _rows(area, "interface"):
                    _add_ospf_neighbors(links, link)
    return {"interfaces": links}


def _add_ospf_neighbors(links: dict[str, dict[str, Any]], link: dict[str, Any]) -> None:
    for record in _rows(link, "neighbor"):
        interface, neighbor = _key(link, "interface-name"), _key(record, "router-id")
        found = links.setdefault(interface, {"neighbors": {}})["neighbors"]
        if neighbor in found:
            raise _Refused(
                f"ambiguous OSPF neighbor {neighbor} on {interface}: in more than one instance or area"
            )
        found[neighbor] = {"state": _word(record.get("adjacency-state"))}


def _listed(vrfs: dict[str, Any], vrf: dict[str, Any]) -> dict[str, Any]:
    """The entry of a record's network instance, which the question's first path must have listed."""
    name = _key(vrf, "name")
    if name not in vrfs:
        raise _Refused(f"network instance {name} is in the second result and not in the first")
    return vrfs[name]


def _bgp(running: Any, neighbors: Any) -> dict[str, Any]:
    vrfs: dict[str, Any] = {
        _key(vrf, "name"): {"neighbors": {}} for vrf in _rows(running, "network-instance")
    }
    if not vrfs:
        raise _Refused("the device runs no BGP; if the lab does not run it, leave bgp out of --features")
    for vrf in _rows(neighbors, "network-instance"):
        found = _listed(vrfs, vrf)["neighbors"]
        for record in _rows(vrf, "protocols", "bgp", "neighbor"):
            found[_key(record, "peer-address")] = {
                "state": record.get("session-state"),
                "remote_as": record.get("peer-as"),
            }
    return {"vrfs": vrfs}


def _routing(instances: Any, tables: Any) -> dict[str, Any]:
    """The active IPv4 routes of each network instance. SR Linux also lists routes it does not
    use, such as a second entry for the same prefix, and those are left out."""
    vrfs: dict[str, Any] = {_key(vrf, "name"): {"routes": {}} for vrf in _rows(instances, "network-instance")}
    if not vrfs:
        raise _Refused("the device lists no network instance")
    for vrf in _rows(tables, "network-instance"):
        routes = _listed(vrfs, vrf)["routes"]
        for record in _rows(vrf, "route-table", "ipv4-unicast", "route"):
            if record.get("active") is not True:
                continue
            prefix = str(ip_network(_key(record, "ipv4-prefix")))
            if prefix in routes:
                raise _Refused(f"ambiguous duplicate route {prefix}")
            kind = _word(record.get("route-type"))
            routes[prefix] = {"protocol": ROUTE_PROTOCOLS.get(kind, kind)}
    return {"vrfs": vrfs}


def _enabled(record: dict[str, Any]) -> bool | None:
    """A record's own admin-state as the snapshot's `enabled`, or None when it has none. Nokia's
    model knows these two words, so a third is not read as either."""
    state = record.get("admin-state")
    if state not in ("enable", "disable", None):
        raise _Refused("unsupported SR Linux data: an admin-state is neither enable nor disable")
    return None if state is None else state == "enable"


def _interface(listed: Any) -> dict[str, Any]:
    """Each port, and each subinterface as a name of its own. Counters come from the port only:
    no subinterface leaf means what in_errors or crc means, so those stay null whatever a
    subinterface's own statistics hold.

    A subinterface keeps its own admin-state when its port is disabled. It then reads `enable` and
    `down`, just as it does when the link is lost. So `enabled` is null there: true would make one
    that an operator's change took down look like one that lost its link."""
    records: dict[str, Any] = {}
    for port in _rows(listed, "interface"):
        port_enabled = _enabled(port)
        records[_key(port, "name")] = {
            "oper_status": port.get("oper-state"),
            "enabled": port_enabled,
            "in_errors": _count(_inside(port, "statistics").get("in-error-packets")),
            "crc": _count(_inside(port, "ethernet", "statistics").get("in-crc-error-frames")),
        }
        for sub in _rows(port, "subinterface"):
            own = _enabled(sub)
            records[_key(sub, "name")] = {
                "oper_status": sub.get("oper-state"),
                "enabled": None if own and not port_enabled else own,
                "in_errors": None,
                "crc": None,
            }
    if not records:
        raise _Refused("the device lists no interface")
    return {"interfaces": records}


_SECTIONS: Mapping[str, Callable[..., dict[str, Any]]] = MappingProxyType(
    {"ospf": _ospf, "bgp": _bgp, "routing": _routing, "interface": _interface}
)


def normalize_srlinux(device: str, feature: str, result: list[Any]) -> dict[str, Any]:
    """One section of a snapshot for one device, from the results of that section's question.
    Refuses what it cannot read, and what would be ambiguous in the snapshot."""
    section = {device: _SECTIONS[feature](*(_plain(answer) for answer in result))}
    validate_section(feature, section, f"{device}.{feature}")
    return section


def _version(result: list[Any]) -> str:
    """The software version. A path that matches nothing answers `{}`, which is no version."""
    if not isinstance(result[0], str) or not result[0].strip():
        raise _Refused("the answer holds no version")
    return result[0]


def _running(result: list[Any]) -> str:
    """The configuration text, as printed: `set / <path> <value>` lines."""
    if not isinstance(result[0], str) or not re.search(r"^set / ", result[0], re.MULTILINE):
        raise _Refused("the answer holds no `set /` line")
    return result[0]


def _failure_detail(step: str, exc: Exception) -> str:
    """What a failed step says about its exception. During the config read only ncv's own words
    are shown, since any other text can hold what the device sent."""
    if step != CONFIG_STEP or isinstance(exc, _Refused):
        return str(exc)
    return f"{type(exc).__name__} (details withheld: the device's answer can hold passwords)"


def snapshot_srlinux(
    devices_path: str | Path,
    output_dir: str | Path,
    i_am_in_a_lab: bool,
    features: tuple[str, ...] = LEARNED_FEATURES,
    ask: Ask | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> Path:
    """Capture every device in the devices file into `output_dir`, or nothing at all. `ask` stands
    in for the network in tests; without it the questions go over HTTPS with the login in
    NCV_SRL_USER and NCV_SRL_PASS. `clock` gives the times SOURCE.json holds."""
    if not i_am_in_a_lab:
        raise PermissionError(
            "live snapshot refused: pass --i-am-in-a-lab after pointing the devices file at a lab you own"
        )
    if not features or any(name not in LEARNED_FEATURES for name in features):
        raise ValueError(f"features must be a non-empty subset of {', '.join(LEARNED_FEATURES)}")
    devices = load_devices(devices_path)
    if ask is None:
        _require_ca_files(devices, str(devices_path))
        ask = https_ask(*_login())

    with snapshot_destination(output_dir) as stage:
        raw_dir = stage / "raw"
        raw_dir.mkdir()
        sections: dict[str, dict[str, Any]] = {name: {} for name in (*features, "config")}
        versions: dict[str, str] = {}
        captured: dict[str, dict[str, str]] = {}
        for device in devices:
            step = "read version"
            start = clock()
            try:
                versions[device.name] = _version(answers(ask(device, "version"), "version"))
                for feature in features:
                    step = f"read {feature}"
                    result = answers(ask(device, feature), feature)
                    sections[feature].update(normalize_srlinux(device.name, feature, result))
                    (raw_dir / f"{device.name}_{feature}.json").write_text(
                        json.dumps(result, indent=2) + "\n", encoding="utf-8"
                    )
                step = CONFIG_STEP
                reply = ask(device, "config")
                end = clock()  # every answer ncv stores for this device came between start and end
                running = _running(answers(reply, "config"))
                sections["config"][device.name] = {"running": running}
                (raw_dir / f"{device.name}_config.txt").write_text(running, encoding="utf-8")
                captured[device.name] = capture_times(start, end)
            except Exception as exc:
                detail = _failure_detail(step, exc)
                raise RuntimeError(f"lab capture failed for {device.name} during {step}: {detail}") from exc
        write_sections(stage, sections)
        meta = {
            "source": "live-srlinux-json-rpc",
            "devices_file": str(devices_path),
            "devices": [device.name for device in devices],
            "features": [*features, "config"],
            "versions": versions,
            "captured": captured,
        }
        (stage / "SOURCE.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return Path(output_dir)
