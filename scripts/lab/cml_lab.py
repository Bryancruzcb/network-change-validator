"""The CML side of the lab: a read-only inventory, and adding or removing R3, the second platform.

Two things decide what the next runs can do, and nothing in the repository may guess either:
which node definitions and images this controller has, and whether R1 Ethernet0/3, the spare
port, is free for a new link. `inspect` asks the CML 2.7 REST API (/api/v0) and prints what it
finds, ending with those two answers, each "yes", "no", or "unknown" with the line it rests
on. Given a directory, it also saves each response there as one JSON file.

Usage, with the CML login in NCV_CML_USER and NCV_CML_PASS (probe.sh and the run scripts ask):
  cml_lab.py inspect [<output dir>]   read-only: print the inventory; with a directory, save each response
  cml_lab.py check-login              read-only: exit 0 when CML accepts the login, 1 when it does not
  cml_lab.py add-r3 <platform>        add R3 (nxosv9000, cat8000v, or iosv), link it to R1 Ethernet0/3, boot
  cml_lab.py remove-r3                stop, wipe, and delete R3 and its links
  cml_lab.py r3-management            read-only: exit 0 when CML shows a link on R3's management interface
  cml_lab.py stop-r3-link             stop the R1-R3 link, so that it carries nothing
  cml_lab.py start-r3-link            start it again
  cml_lab.py platform-os <platform>   print the pyATS os of a platform's R3 (no login, no call)

The controller is NCV_CML_HOST (default 10.10.20.161) and the lab NCV_CML_LAB (default
default-lab), read the way cml_capture.py reads them. `inspect`, `check-login`, and
`r3-management` only read: after the login (a POST to /authenticate), every call is a GET.
Node configurations hold the routers' passwords, so the inventory asks for the topology without
them, never calls /labs/{id}/nodes/{id}, and drops `configuration`, notes, descriptions, canvas
annotations, and VNC keys from every response before anything is printed or saved; the
/authenticate response is never saved. Several response shapes are documented nowhere this
repository can check, so every field is read as optional and printed as unknown when it is
absent. A call that fails is reported and skipped; the exit code is 1 only when the login or
finding the lab fails.

`add-r3` and `remove-r3` change the lab's topology, the only scripts here that do, and
`stop-r3-link` and `start-r3-link` change the state of one link of it. add-r3 gives
R3 a day-0 configuration with an admin login whose password is NCV_LAB_PASS; that value is
never printed, saved, or logged: the configuration is echoed as it would be with "<removed>"
for the password, the node POST's response is never printed, and every message this script
prints passes through `redact`. It stops with exit 1 and a one-line reason at the first thing
that is not as it needs, and once R3 exists every such line ends by naming remove-r3. The
request paths and bodies come from Cisco's own client (virl2_client 2.7). Two of its
assumptions were settled on the sandbox's CML 2.7.2 on 2026-11-21, by an IOSv R3 and then an
NX-OS R3: the server kept `configuration` sent as one string, and it linked a running IOL R1 to
the new node. The notes where the calls are made say so. Once CML says R3 is BOOTED, add-r3
reads R3's console log (a GET of /labs/{id}/nodes/{id}/consoles/0/log) and says only how many
characters it holds and which of the node definition's boot lines, if any, is in it; the log
itself can hold configuration lines with passwords, so it is never printed, saved, or logged. A
silent console stops add-r3 with exit 1. On 2026-12-19 add-r3 made that call once, on the
sandbox's CML 2.7.2, and found the boot line `Press RETURN to get started!` in a Catalyst 8000V
R3's console log. On 2026-12-20 and 2026-12-22 it made the call again, each time for a new Catalyst
8000V R3, and printed the log's count beside that boot line: 11670 and then 12896 characters besides
whitespace. The refusal below 100 characters, the 404 case, and the branches for a log with no boot
line or one that cannot be read are still UNVERIFIED on a real CML (see SILENT_CHARACTERS). Last,
add-r3 reads the link's packet counts from CML's statistics and says in one line whether R3 has sent
any. That line never stops it. It made that call once, on 2026-12-22 (see _check_packets).

A Catalyst 8000V R3 also gets a management address and an SSH host key in its day-0 configuration,
and add-r3 links that interface to the lab's management switch, where R1's and R2's management
ports are, so that run-r3-ssh.sh can capture R3 over SSH. When the address already answers a ping,
or the link cannot be made, add-r3 says why in one line and goes on: that link never fails the
second-platform run. The address, the key line, and that link ran on the sandbox on 2026-12-22, where
R3 answered SSH, and so did a stop and a start of the R1-R3 link. The lines for an address that is
taken, a management link that cannot be made, and a link that does not take the state asked for have
been seen in tests only.
Exit 2 is bad usage or a missing login. Standard library only, and outside ncv like the rest of
scripts/lab.
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
from collections.abc import Callable
from ipaddress import ip_interface
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

# cml_capture.py sits next to this file and scripts/lab is not a package, so the script's own
# directory goes on the import path before the import, which therefore cannot be at the top.
HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import cml_capture  # noqa: E402

# labctl.py holds R1's side of the R3 link: its addresses, AS numbers, and timers.
import labctl  # noqa: E402

USAGE = (
    "usage: cml_lab.py inspect [<output dir>] | check-login | add-r3 <platform> | remove-r3"
    " | r3-management | stop-r3-link | start-r3-link | platform-os <platform>"
)
# A node's configuration holds the routers' passwords, sample labs write access details into
# notes and descriptions, a topology's text annotations are free text its author wrote on the
# canvas, and a node's VNC key opens its console, so these keys are dropped at any depth.
DROPPED = frozenset(
    {"configuration", "notes", "description", "lab_notes", "lab_description", "annotations", "vnc_key"}
)
# The controller-wide calls, by the name each response is saved under.
SYSTEM_CALLS = (
    ("system_information", "/system_information"),
    ("system_stats", "/system_stats"),
    ("licensing", "/licensing"),
    ("node_definitions", "/node_definitions/"),
    ("image_definitions", "/image_definitions/"),
)
# The routers' one spare port, the only place a new link could attach without removing one.
SPARE = ("R1", labctl.R3_LINK["interface"])
UNKNOWN = "unknown"
# What reading a response of another shape than expected raises.
SHAPE_ERRORS = (AttributeError, KeyError, TypeError, ValueError)


def topology_path(lab_id: str) -> str:
    return f"/labs/{lab_id}/topology?exclude_configurations=true"


def state_path(lab_id: str, node_id: str) -> str:
    return f"/labs/{lab_id}/nodes/{node_id}/state"


def scrub(value):
    """A copy of a parsed response without the DROPPED keys, at any depth."""
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items() if key not in DROPPED}
    if isinstance(value, list):
        return [scrub(item) for item in value]
    return value


def fetch(get, path: str):
    """(scrubbed response, None), or (None, "<path>: <error>") when the call fails."""
    try:
        return scrub(get(path)), None
    except (OSError, ValueError) as err:  # URLError and HTTPError are OSErrors
        return None, f"{path}: {err}"


def node_ids(topology) -> list[str]:
    return [node["id"] for node in _items(topology.get("nodes", []))]


def inspect(get, title: str) -> tuple[dict, list[str]]:
    """(inventory, failure lines), read through `get(path) -> parsed JSON`. The inventory holds
    the lab, each response that arrived by its SYSTEM_CALLS name or as `topology`, and
    `node_states` by node id. Raises LookupError when the lab is not found, and OSError or
    ValueError when the labs cannot be listed."""
    lab_id = cml_capture.find_lab([get(f"/labs/{lab}") for lab in get("/labs")], title)
    data: dict = {"lab": {"id": lab_id, "title": title}, "node_states": {}}
    failures: list[str] = []
    for name, path in SYSTEM_CALLS:
        response, failure = fetch(get, path)
        if failure:
            failures.append(failure)
        else:
            data[name] = response
    topology, failure = fetch(get, topology_path(lab_id))
    if failure:
        return data, [*failures, failure]
    data["topology"] = topology
    try:
        ids = node_ids(topology)
    except SHAPE_ERRORS:
        return data, [*failures, f"unexpected response shape from {topology_path(lab_id)}"]
    for node_id in ids:
        state, failure = fetch(get, state_path(lab_id, node_id))
        if failure:
            failures.append(failure)
        else:
            data["node_states"][node_id] = state
    return data, failures


def saved_files(data: dict) -> dict[str, object]:
    """File name -> response, one per call that arrived. The lab lookup is not among them."""
    files = {f"{name}.json": data[name] for name, _ in SYSTEM_CALLS if name in data}
    if "topology" in data:
        files["topology.json"] = data["topology"]
    for node_id, state in data.get("node_states", {}).items():
        files[f"node-{node_id}-state.json"] = state
    return files


def _items(value) -> list:
    if not isinstance(value, list):
        raise TypeError(f"expected a list, got {type(value).__name__}")
    return value


def _dig(value, *keys):
    """value[k1][k2]..., or None where a level is missing or not an object."""
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _show(value) -> str:
    return UNKNOWN if value is None else str(value)


def _ident(item):
    """A node or image definition's id: the item itself when the list holds bare ids."""
    return item if isinstance(item, str) else item.get("id")


def _version(data: dict) -> list[str]:
    return [f"CML version: {_show(_dig(data.get('system_information'), 'version'))}"]


def _licensing(data: dict) -> list[str]:
    licensing = data.get("licensing")
    registration = _show(_dig(licensing, "registration", "status"))
    authorization = _show(_dig(licensing, "authorization", "status"))
    return [f"licensing: registration {registration}, authorization {authorization}"]


def _usage(data: dict) -> list[str]:
    stats = data.get("system_stats")
    used, total = _dig(stats, "all", "memory", "used"), _dig(stats, "all", "memory", "total")
    return [
        f"controller memory: {_show(used)} used of {_show(total)}, as the API counts it",
        f"controller CPU in use: {_show(_dig(stats, 'all', 'cpu', 'percent'))} %",
    ]


def _node_definitions(data: dict) -> list[str]:
    if "node_definitions" not in data:
        return [f"node definitions: {UNKNOWN}"]
    lines = []
    for item in _items(data["node_definitions"]):
        if isinstance(item, str):
            lines.append(
                f"node definition {item}: RAM {UNKNOWN}, CPUs {UNKNOWN}, interfaces {UNKNOWN}, boot {UNKNOWN}"
            )
            continue
        ram, cpus = _dig(item, "sim", "linux_native", "ram"), _dig(item, "sim", "linux_native", "cpus")
        physical = _dig(item, "device", "interfaces", "physical")
        naming = (
            f"{physical[0]} to {physical[-1]} ({len(physical)})"
            if isinstance(physical, list) and physical
            else UNKNOWN
        )
        ident = _show(item.get("id"))
        sizes = f"RAM {_show(ram)}, CPUs {_show(cpus)}, interfaces {naming}"
        lines.append(f"node definition {ident}: {sizes}, {_boot_facts(item)}")
    return lines or ["node definitions: none listed"]


def _boot_facts(item: dict) -> str:
    """The node definition's boot timeout and boot lines, from its boot section: what decides when
    CML calls a node BOOTED. They are CML's own text, not a device's, so they may be printed."""
    if not isinstance(item.get("boot"), dict):
        return "no boot section"
    timeout, completed = _dig(item, "boot", "timeout"), _dig(item, "boot", "completed")
    said = f"{timeout} s" if _is_number(timeout) else UNKNOWN
    if isinstance(completed, list) and completed and all(isinstance(line, str) for line in completed):
        return f"boot timeout {said}, boot lines " + ", ".join(f'"{line}"' for line in completed)
    return f"boot timeout {said}, boot lines {UNKNOWN}"


def _image_node_definition(image: dict):
    return image.get("node_definition_id", image.get("node_definition"))


def _image_definitions(data: dict) -> list[str]:
    if "image_definitions" not in data:
        return [f"image definitions: {UNKNOWN}"]
    lines = [
        f"image definition {_show(_ident(image))}: node definition {_show(_image_node_definition(image))}"
        for image in _items(data["image_definitions"])
    ]
    return lines or ["image definitions: none listed"]


def _parts(topology) -> tuple[dict, dict, list | None]:
    """(node id -> node, interface id -> interface with its node id, links or None when the
    topology has no link list). Interfaces may be nested under each node or listed at the top."""
    nodes = {node["id"]: node for node in _items(topology.get("nodes", []))}
    interfaces = {
        iface["id"]: dict(iface, node=node_id)
        for node_id, node in nodes.items()
        for iface in _items(node.get("interfaces") or [])
    }
    interfaces.update({iface["id"]: iface for iface in _items(topology.get("interfaces") or [])})
    links = topology.get("links")
    return nodes, interfaces, None if links is None else _items(links)


def _end(nodes: dict, interfaces: dict, iface_id) -> str:
    iface = interfaces.get(iface_id, {})
    label = _dig(nodes.get(iface.get("node")), "label")
    return f"{_show(label)} {_show(iface.get('label'))}"


def _link_line(nodes, interfaces, link) -> str:
    a = _end(nodes, interfaces, link.get("interface_a"))
    b = _end(nodes, interfaces, link.get("interface_b"))
    return f"link {a} - {b}"


def _linked(links: list) -> set:
    return {link.get(end) for link in links for end in ("interface_a", "interface_b")}


def _interface_line(nodes, iface, links) -> str:
    if links is None:
        connected = "connection unknown"
    else:
        connected = "connected" if iface["id"] in _linked(links) else "not connected"
    label = _show(_dig(nodes.get(iface.get("node")), "label"))
    return f"interface {label} {_show(iface.get('label'))}: slot {_show(iface.get('slot'))}, {connected}"


def _state(data: dict, node_id, node: dict) -> str:
    state = data.get("node_states", {}).get(node_id)
    if isinstance(state, dict):
        state = state.get("state")
    return _show(state if state is not None else node.get("state"))


def _lab(data: dict) -> list[str]:
    title = _show(_dig(data, "lab", "title"))
    if "topology" not in data:
        return [f"lab {title}: topology {UNKNOWN}"]
    nodes, interfaces, links = _parts(data["topology"])
    lines = [f"lab {title}: {len(nodes)} nodes, {UNKNOWN if links is None else len(links)} links"]
    lines += [
        f"node {_show(node.get('label'))}: node definition {_show(node.get('node_definition'))}, "
        f"image {_show(node.get('image_definition'))}, state {_state(data, node_id, node)}"
        for node_id, node in nodes.items()
    ]
    lines += [_interface_line(nodes, iface, links) for iface in interfaces.values()]
    lines += [_link_line(nodes, interfaces, link) for link in links or []]
    return lines


def _spare_interfaces(nodes: dict, interfaces: dict) -> list[dict]:
    """Every interface the topology lists as R1 Ethernet0/3: one, when the lab is as expected."""
    node_label, iface_label = SPARE
    return [
        iface
        for iface in interfaces.values()
        if iface.get("label") == iface_label and _dig(nodes.get(iface.get("node")), "label") == node_label
    ]


def spare_port_answer(data: dict) -> str:
    """Whether R1 Ethernet0/3 is free: yes, no, or unknown, with the line it rests on."""
    node_label, iface_label = SPARE
    question = f"answer: {node_label} {iface_label} is free:"
    if "topology" not in data:
        return f"{question} {UNKNOWN} (no topology response)"
    nodes, interfaces, links = _parts(data["topology"])
    found = _spare_interfaces(nodes, interfaces)
    if len(found) != 1:
        count = f"{len(found)} interfaces {iface_label} on {node_label}"
        return f"{question} {UNKNOWN} (the topology lists {count})"
    if links is None:
        return f"{question} {UNKNOWN} (the topology lists no links)"
    used = [link for link in links if found[0]["id"] in _linked([link])]
    if used:
        return f"{question} no ({_link_line(nodes, interfaces, used[0])})"
    return f"{question} yes ({_interface_line(nodes, found[0], links)})"


def platform_images(data: dict, platform: str) -> tuple[bool, list[str]]:
    """(whether the node definitions list `platform`, the images naming it), read from the
    `node_definitions` and `image_definitions` responses in `data`."""
    defined = platform in {_ident(item) for item in _items(data["node_definitions"])}
    images = [
        _show(_ident(image))
        for image in _items(data["image_definitions"])
        if not isinstance(image, str) and _image_node_definition(image) == platform
    ]
    return defined, images


def platform_answer(data: dict, platform: str) -> str:
    """Whether `platform` is available, meaning it has a node definition and at least one image
    naming that definition: yes, no, or unknown, with the evidence."""
    question = f"answer: {platform} available:"
    missing = [path for name, path in SYSTEM_CALLS[3:] if name not in data]
    if missing:
        return f"{question} {UNKNOWN} (no response from {', '.join(missing)})"
    defined, images = platform_images(data, platform)
    listed = ", ".join(images) or "none"
    if defined and images:
        return f"{question} yes (node definition {platform}; images {listed})"
    if defined:
        return f"{question} no (node definition {platform}, but no image definition names it)"
    return f"{question} no (no node definition {platform}; images naming it: {listed})"


def _guarded(build, data: dict, path: str) -> list[str]:
    try:
        return build(data)
    except SHAPE_ERRORS:
        return [f"unexpected response shape from {path}"]


def describe_inventory(data: dict) -> list[str]:
    """The text report of an inventory `inspect` built. A response of an unexpected shape gives
    one line saying so instead of a traceback, and the rest of the report goes on."""
    topology = topology_path(_show(_dig(data, "lab", "id")))
    definitions = "/node_definitions/ or /image_definitions/"
    sections = [
        (_version, "/system_information"),
        (_licensing, "/licensing"),
        (_usage, "/system_stats"),
        (_node_definitions, "/node_definitions/"),
        (_image_definitions, "/image_definitions/"),
        (_lab, topology),
    ]
    lines = [line for build, path in sections for line in _guarded(build, data, path)]
    lines += _guarded(lambda d: [spare_port_answer(d)], data, topology)
    for platform in PLATFORMS:
        lines += _guarded(lambda d, p=platform: [platform_answer(d, p)], data, definitions)
    return lines


# R3, the second platform: a router of another platform, added to the lab and linked to R1's
# spare port. Its addresses: 3.3.3.3/32 on Loopback0 (in OSPF, and the router id) and
# 172.16.3.1/24 on Loopback1 (originated into BGP); the link is labctl's.
R3 = "R3"
R3_LOOPBACKS = {"Loopback0": f"{labctl.R3_RID}/32", "Loopback1": "172.16.3.1/24"}
# How a Catalyst 8000V R3 is reached over SSH: an interface in a VRF of its own, so that no route the
# second-platform run compares can use it, on the subnet of R1's and R2's management ports. The
# default lab's own nodes are said to use .170 to .178 there. That is a community answer and not
# Cisco's documentation, so add-r3 pings the address before it links the interface.
R3_MANAGEMENT = {
    "interface": "GigabitEthernet2",
    "address": "10.10.20.190/24",
    "gateway": "10.10.20.254",
    "vrf": "NCV-MGMT",
}
# Where R3 is drawn on the lab's canvas; cosmetic.
R3_POSITION = (0, 300)
REMOVED = "<removed>"
MIB = 1024 * 1024
POLL_SECONDS = 15
# CML's BOOTED is not proof that a node booted: CML also sets it when the node definition's boot
# timeout runs out. On 2026-11-21 CML's lab events put an NX-OS R3's BOOTED 478 s after STARTED
# (the nxosv9000 timeout is 480 s), and that R3 had not loaded NX-OS. For an IOSv R3 they put it
# 177 s after STARTED (the iosv timeout is 180 s), and add-r3's poll first saw it at 181 s. That
# R3 did boot; its console log was not read, so that its BOOTED came from the timeout is inferred
# from the timing only. Not every BOOTED comes from the timeout: on 2026-12-19 add-r3's poll read
# a Catalyst 8000V R3 STARTED at 136 s and first saw BOOTED at 151 s (the cat8000v timeout is
# 250 s), and its console log held a boot line. All three timeouts are shorter than BOOT_SECONDS,
# so on those platforms this limit cannot catch a stuck boot. That is why add-r3 reads R3's
# console log once CML says BOOTED (see _check_console): a silent console is refused, and a
# console without any of the node definition's boot lines is said so, with the reminder that
# BOOTED also comes from the timeout.
BOOT_SECONDS = 20 * 60  # an NX-OS 9000v is said to take 5 to 15 minutes; IOSv one to three
# The console add-r3 reads R3's log from: 0 is the first serial line.
CONSOLE = 0
# Fewer printed characters than this on R3's console, whitespace not counted, and the console
# counts as silent: R3 has not booted, whatever CML's state says. The first number is observed:
# on 2026-11-21 the stuck NX-OS R3's console log held 12 characters, `|0000000000|`, 36 minutes
# after its start. That a Cisco image prints far more than 100 characters while it boots is an
# assumption with two counts behind it, both of a Catalyst 8000V R3 at BOOTED, printed by add-r3
# beside the boot line: 11670 characters besides whitespace on 2026-12-20 and 12896 on 2026-12-22. No
# other image's count is known. The refusal below this limit has not run on a real CML:
# UNVERIFIED there. 0 turns the refusal off.
SILENT_CHARACTERS = 100
# Still QUEUED, DEFINED_ON_CORE, or STOPPED this long after the start: R3 will not boot.
NOT_STARTED_SECONDS = 3 * 60
STOP_SECONDS = 3 * 60
# How long stop-r3-link and start-r3-link read the link's state for the one they asked for, and how
# often. CML's client has a wait of its own after both calls, so the state may lag.
LINK_SECONDS = 15
LINK_POLL_SECONDS = 3
# How long add-r3 waits for a first packet on the R1-R3 link before it says that it saw none.
PACKET_SECONDS = 60
NOT_STARTED = ("QUEUED", "DEFINED_ON_CORE")
# A node that never started goes back to DEFINED_ON_CORE when it is stopped, not to STOPPED.
AT_REST = ("STOPPED", "DEFINED_ON_CORE")
STARTING = ("STARTED", "QUEUED")
CREATED = "R3 was created; cml_lab.py remove-r3 removes it"
# What _ask gives instead of failing when a call it may accept that for answers 404 (gone).
GONE = object()


def _r3_link():
    """(R3's address on the link with its prefix length, R1's address, R1's AS)."""
    r1 = ip_interface(labctl.R3_LINK["R1"])
    return ip_interface(f"{labctl.R3_LINK['R3']}/{r1.network.prefixlen}"), r1.ip, labctl.BGP["R1"]["asn"]


def nxos_day0(password: str, interface: str) -> list[str]:
    """R3's day-0 configuration on NX-OS 9000v: the features first, the data port taken out of
    switchport mode and brought up (NX-OS ships both the other way), OSPF enabled per interface,
    and the timers that make the run fast: a 1 s hello and a 4 s dead interval on the link, and
    the hold-timer run's BGP timers. The admin login is the one the console asks for."""
    link, r1, r1_asn = _r3_link()
    keepalive, hold = labctl.FAST_TIMERS
    hello = labctl.OSPF_FAST_HELLO
    return [
        f"hostname {R3}",
        "no password strength-check",
        f"username admin password {password} role network-admin",
        "feature ospf",
        "feature bgp",
        "interface loopback0",
        f"  ip address {R3_LOOPBACKS['Loopback0']}",
        "  ip router ospf 1 area 0.0.0.0",
        "interface loopback1",
        f"  ip address {R3_LOOPBACKS['Loopback1']}",
        f"interface {interface}",
        "  no switchport",
        f"  ip address {link.with_prefixlen}",
        f"  ip ospf hello-interval {hello}",
        f"  ip ospf dead-interval {4 * hello}",
        "  ip router ospf 1 area 0.0.0.0",
        "  no shutdown",
        "router ospf 1",
        f"  router-id {labctl.R3_RID}",
        f"router bgp {labctl.R3_ASN}",
        f"  router-id {labctl.R3_RID}",
        "  address-family ipv4 unicast",
        f"    network {ip_interface(R3_LOOPBACKS['Loopback1']).network}",
        f"  neighbor {r1}",
        f"    remote-as {r1_asn}",
        f"    timers {keepalive} {hold}",
        "    address-family ipv4 unicast",
    ]


def ios_day0(password: str, interface: str) -> list[str]:
    """R3's day-0 configuration on Catalyst 8000V (IOS XE) or IOSv: the same router in IOS
    syntax, with a 1 s hello on the link (IOS derives the 4 s dead interval) and the hold-timer
    run's BGP timers. The console line gets no login, so Unicon meets no login prompt there."""
    link, r1, r1_asn = _r3_link()
    keepalive, hold = labctl.FAST_TIMERS
    loopback0, loopback1 = (ip_interface(R3_LOOPBACKS[name]) for name in ("Loopback0", "Loopback1"))
    return [
        f"hostname {R3}",
        f"username admin privilege 15 secret {password}",
        "interface Loopback0",
        f" ip address {loopback0.ip} {loopback0.netmask}",
        "interface Loopback1",
        f" ip address {loopback1.ip} {loopback1.netmask}",
        f"interface {interface}",
        f" ip address {link.ip} {link.netmask}",
        f" ip ospf hello-interval {labctl.OSPF_FAST_HELLO}",
        " no shutdown",
        "router ospf 1",
        f" router-id {labctl.R3_RID}",
        f" network {link.network.network_address} {link.network.hostmask} area 0",
        f" network {loopback0.ip} 0.0.0.0 area 0",
        f"router bgp {labctl.R3_ASN}",
        f" bgp router-id {labctl.R3_RID}",
        " bgp log-neighbor-changes",
        f" neighbor {r1} remote-as {r1_asn}",
        f" neighbor {r1} timers {keepalive} {hold}",
        " address-family ipv4",
        f"  network {loopback1.network.network_address} mask {loopback1.netmask}",
        f"  neighbor {r1} activate",
        " exit-address-family",
        "line vty 0 4",
        " login local",
        " transport input ssh telnet",
    ]


def cat8000v_day0(password: str, interface: str) -> list[str]:
    """R3's day-0 configuration on Catalyst 8000V: ios_day0's, then the management interface in its
    VRF, and last the SSH host key, so that trouble there cannot cost an OSPF or a BGP line. SSH needs
    a host key, and a key is not in a running config. The key line is what vrnetlab's C8000V reads
    from its first-boot configuration. On 2026-12-22 this image, IOS XE 17.15.1, took it from the
    day-0 configuration CML gave it: R3's port 22 was open when run-r3-ssh.sh asked, about nine
    minutes after BOOTED, and ncv captured R3 over SSH (fixtures/lab-2026-12-22/r3-ssh)."""
    address, vrf = ip_interface(R3_MANAGEMENT["address"]), R3_MANAGEMENT["vrf"]
    return [
        *ios_day0(password, interface),
        f"vrf definition {vrf}",
        " address-family ipv4",
        " exit-address-family",
        f"interface {R3_MANAGEMENT['interface']}",
        f" vrf forwarding {vrf}",
        f" ip address {address.ip} {address.netmask}",
        " no shutdown",
        f"ip route vrf {vrf} 0.0.0.0 0.0.0.0 {R3_MANAGEMENT['gateway']}",
        "ip domain name ncv.example",
        "crypto key generate rsa modulus 2048",
    ]


class Platform(NamedTuple):
    """One platform R3 can be built from: its CML node definition, the pyATS `os` its testbed
    entry needs, the label of its first data interface (the one linked to R1), the builder of its
    day-0 configuration from (password, that interface), and the label of the management interface
    that configuration sets up, if it does."""

    node_definition: str
    os: str
    first_interface: str
    day0: Callable[[str, str], list[str]]
    management: str | None = None


# In the order the inventory's answers list them. The node definition ids and interface labels
# are from CML's documentation of its node definitions. On the sandbox's CML 2.7.2 on 2026-11-21,
# all three node definitions existed, and add-r3 found GigabitEthernet0/0 on the IOSv R3 and
# Ethernet1/1 on the NX-OS R3 it created. On 2026-12-19 it found GigabitEthernet1 on the
# Catalyst 8000V R3 it created, and on 2026-12-22 GigabitEthernet2 too.
PLATFORM_TABLE = MappingProxyType(
    {
        "nxosv9000": Platform("nxosv9000", "nxos", "Ethernet1/1", nxos_day0),
        "cat8000v": Platform(
            "cat8000v", "iosxe", "GigabitEthernet1", cat8000v_day0, R3_MANAGEMENT["interface"]
        ),
        "iosv": Platform("iosv", "ios", "GigabitEthernet0/0", ios_day0),
    }
)
PLATFORMS = tuple(PLATFORM_TABLE)


def day0_config(platform: str, password: str) -> str:
    """R3's day-0 configuration for `platform`, with `password` as its admin password."""
    entry = PLATFORM_TABLE[platform]
    return "\n".join(entry.day0(password, entry.first_interface)) + "\n"


def redact(text: str, secret: str) -> str:
    """`text` with every occurrence of `secret` replaced; unchanged for an empty secret. Every
    message this script prints goes through it, since a CML validation error can echo the field
    it rejected, and the day-0 configuration holds the admin password."""
    return text.replace(secret, REMOVED) if secret else text


def node_body(platform: str, password: str) -> dict:
    """The body of the node POST, with `configuration` as one string. Cisco's client sends a
    string or a list of {"name", "content"} files. CML 2.7.2 kept the one string on 2026-11-21 for
    an IOSv R3 and for an NX-OS R3, and the IOSv R3 applied it (its OSPF and BGP came up with R1).
    The NX-OS R3 never loaded NX-OS, so it never read its configuration. add-r3 still reads the
    node back to check, before it starts anything."""
    x, y = R3_POSITION
    return {
        "label": R3,
        "node_definition": PLATFORM_TABLE[platform].node_definition,
        "x": x,
        "y": y,
        "configuration": day0_config(platform, password),
    }


def kept_day0(node) -> bool:
    """Whether the node CML read back holds R3's day-0 configuration, judged by its `hostname R3`
    line, whether CML stores the configuration as one string or as a list of files. A boolean
    only: the configuration itself holds the password."""
    config = node.get("configuration") if isinstance(node, dict) else None
    if isinstance(config, list):
        config = "\n".join(str(item.get("content", "")) for item in config if isinstance(item, dict))
    return isinstance(config, str) and f"hostname {R3}" in (line.strip() for line in config.splitlines())


def memory_check(stats, platform: str, ram_mib) -> tuple[str, bool]:
    """(the line to print, whether free memory is plainly short of what the node definition asks
    for). /system_stats is read as bytes and the node definition's RAM as MiB, which is how
    Cisco's client treats them. Neither unit is documented by this controller; the numbers CML
    2.7.2 returned on 2026-11-21 (about 31 GiB in total, node definitions of 512 to 12288 MiB) fit
    that reading, which is an inference, not a check. When either number is missing the check is
    skipped, and the line says which."""
    used, total = _dig(stats, "all", "memory", "used"), _dig(stats, "all", "memory", "total")
    numbers = {"/system_stats memory": (used, total), f"{platform}'s RAM": (ram_mib,)}
    missing = [name for name, values in numbers.items() if not all(_is_number(v) for v in values)]
    if missing:
        return f"memory check skipped: no {' or '.join(missing)} in the responses", False
    free = int(total - used) // MIB
    line = f"controller memory free: {free} MiB; the {platform} node definition asks for {ram_mib} MiB"
    return line, free < ram_mib


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _definition(definitions, node_definition: str):
    """The entry for `node_definition` in the /node_definitions/ listing, or None."""
    return next((d for d in definitions if isinstance(d, dict) and d.get("id") == node_definition), None)


def boot_lines(definitions, node_definition: str) -> tuple[str, ...] | None:
    """The console lines that make CML set `node_definition`'s node BOOTED before its boot
    timeout, from the boot section the /node_definitions/ listing gives it, or None when the
    listing gives none. They are the node definition's, not the node's, so they may be printed."""
    lines = _dig(_definition(definitions, node_definition), "boot", "completed")
    if not isinstance(lines, list) or not lines or not all(isinstance(x, str) and x for x in lines):
        return None
    return tuple(lines)


class ConsoleReading(NamedTuple):
    """What a console log shows, without anything it says: how many characters the node printed,
    whitespace not counted, and the first of the node definition's boot lines found in it."""

    printed: int
    completed: str | None


def console_reading(log: str, completed) -> ConsoleReading:
    """The reading of console log `log` against the boot lines `completed`. A console log can
    hold configuration lines with passwords, so only the count and a boot line, which comes from
    the node definition, leave here."""
    printed = sum(1 for char in log if not char.isspace())
    found = next((line for line in completed if line and line in log), None)
    return ConsoleReading(printed, found)


def console_report(reading: ConsoleReading, lines: tuple[str, ...] | None) -> tuple[str, bool]:
    """(the line to print, whether R3 has plainly not booted) once CML says BOOTED, from the
    reading of R3's console log and the node definition's boot lines (None when it lists none).
    A boot line found settles it whatever the size: R3 printed a line CML takes as booted.
    Without one, fewer than SILENT_CHARACTERS printed characters means R3 has not booted."""
    held = f"{R3}'s console log holds {reading.printed} characters besides whitespace"
    if reading.completed is not None:
        return f'{held}, among them CML\'s boot line "{reading.completed}"', False
    if reading.printed < SILENT_CHARACTERS:
        return (
            f"{R3} has not booted: its console log holds only {reading.printed} characters besides "
            "whitespace; CML sets BOOTED when the node definition's boot timeout runs out, not only "
            "on a boot line"
        ), True
    if lines is None:
        return (
            f"{held}, but the node definition lists no boot lines, so whether CML's BOOTED came "
            "from one or from the boot timeout is unknown"
        ), False
    return (
        f"{held} and none of CML's boot lines; CML also sets BOOTED when the node definition's "
        f"boot timeout runs out, so {R3} may still be starting"
    ), False


def packets_sent(stats, link_id, r3_is_a: bool) -> tuple[int, int] | None:
    """(packets R3 has sent, packets R1 has sent) on their link, from CML's /simulation_stats
    reply, or None when it holds no two numbers for that link. CML keeps one readpackets and one
    writepackets for each link, and Cisco's client (virl2_client 2.7) takes them as its end A's
    view. That readpackets counts what end A sent is INFERRED from two samples that agree, each with
    one end silent and R1 as end A. On 2026-11-21 R1 had sent hellos for about 700 s, R3 had not
    booted, and CML gave readpackets 760 and writepackets 0. On 2026-12-22 a Catalyst 8000V R3 had
    just booted, R1's end was still shut, and CML gave readpackets 0 and writepackets 8."""
    link = _dig(stats, "links", link_id)
    from_a, from_b = _dig(link, "readpackets"), _dig(link, "writepackets")
    if not (_is_number(from_a) and _is_number(from_b)):
        return None
    return (from_a, from_b) if r3_is_a else (from_b, from_a)


def packet_line(counts: tuple[int, int], r3_is_a: bool, waited: float) -> str:
    """The line to print for the counts packets_sent gave after `waited` seconds. It names both of
    CML's own names, so that a reader can tell when this script reads them the wrong way round."""
    by_r3, by_r1 = counts
    names = ("readpackets", "writepackets") if r3_is_a else ("writepackets", "readpackets")
    if by_r3 > 0:
        return (
            f"{R3} has sent {by_r3} packet{'' if by_r3 == 1 else 's'} on its link to R1, as CML counts "
            f"them ({names[0]} {by_r3} from {R3}, the link's end {'A' if r3_is_a else 'B'}; "
            f"{names[1]} {by_r1} from R1)"
        )
    if by_r1 > 0:
        return (
            f"CML counts no packet under {names[0]}, which this script reads as {R3}'s, and {by_r1} "
            f"under {names[1]}, which it reads as R1's: {R3} has sent nothing, or the two names are "
            "the other way round (that reading rests on two samples); going on"
        )
    return (
        f"CML counts no packet on the R1-{R3} link after {waited:.0f} s (readpackets 0, writepackets "
        f"0): {R3} may not be up yet, whatever BOOTED says; going on"
    )


def management_port(nodes: dict, interfaces: dict, links: list | None) -> str | None:
    """The id of the switch port R3's management interface can take: the free one with the lowest
    slot, on the one unmanaged switch that is linked to an external connector. None when there is
    not exactly one such switch, or it has no free port. On the sandbox's default-lab, R1's and R2's
    management ports are on that switch."""

    def kind(iface_id):
        return _dig(nodes.get(_dig(interfaces.get(iface_id), "node")), "node_definition")

    ends = [(link.get("interface_a"), link.get("interface_b")) for link in links or []]
    switches = {
        interfaces[here]["node"]
        for here, there in [*ends, *((b, a) for a, b in ends)]
        if kind(here) == "unmanaged_switch" and kind(there) == "external_connector"
    }
    used = _linked(links or [])
    free = [
        (iface["slot"], iface_id)
        for iface_id, iface in interfaces.items()
        if iface.get("node") in switches and iface_id not in used and type(iface.get("slot")) is int
    ]
    return min(free)[1] if len(switches) == 1 and free else None


def answers_ping(address: str) -> bool:
    """Whether `address` answers one of two pings. Raises when ping itself fails, which says nothing
    of the address: OSError when it cannot run or exits with anything but 0 and 1, and
    SubprocessError when it does not end."""
    command = ["ping", "-n", "-c", "2", "-W", "2", address]
    silent = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
    code = subprocess.run(command, timeout=10, check=False, **silent).returncode
    if code not in (0, 1):
        raise OSError(f"ping exited {code}")
    return code == 0


class Refusal(Exception):
    """add-r3 or remove-r3 met something not as it needs: the message says what, in one line."""


def caller(request, host: str, token: str):
    """A `call(method, path, body=None) -> parsed JSON or None` for one session, through
    `request`. An empty reply, as a state change may give, is None."""

    def call(method: str, path: str, body=None):
        reply = request(host, method, path, token, body)
        return json.loads(reply) if reply and reply.strip() else None

    return call


def _ask(call, method: str, path: str, body=None, gone_ok: bool = False):
    """`call`, with a failure turned into a Refusal naming the call (an HTTP error by its code
    only: CML's reply body can echo what it was sent). With `gone_ok`, a 404 gives GONE."""
    try:
        return call(method, path, body)
    except urllib.error.HTTPError as err:
        if gone_ok and err.code == 404:
            return GONE
        raise Refusal(f"{method} {path}: HTTP {err.code}") from None
    except (OSError, ValueError) as err:
        raise Refusal(f"{method} {path}: {err}") from None


def _find_lab(call, title: str) -> str:
    try:
        return cml_capture.find_lab([call("GET", f"/labs/{lab}") for lab in call("GET", "/labs")], title)
    except (LookupError, OSError, ValueError) as err:
        raise Refusal(f"could not find lab {title!r}: {err}") from None


def _read_topology(call, lab_id: str) -> tuple[dict, dict, list | None]:
    """(nodes, interfaces, links) of the lab, labels and all, read from its topology export."""
    path = topology_path(lab_id)
    try:
        return _parts(_ask(call, "GET", path))
    except SHAPE_ERRORS:
        raise Refusal(f"unexpected response shape from {path}") from None


def _node_path(lab_id: str, node_id: str) -> str:
    return f"/labs/{lab_id}/nodes/{node_id}"


def _state_of(reply):
    return reply.get("state") if isinstance(reply, dict) else reply


def _labelled_r3(nodes: dict) -> str | None:
    found = [node_id for node_id, node in nodes.items() if node.get("label") == R3]
    if len(found) > 1:
        raise Refusal(f"{len(found)} nodes are labelled {R3}; remove the extra ones in the CML UI first")
    return found[0] if found else None


def _free_spare(nodes: dict, interfaces: dict, links) -> str:
    """The id of R1 Ethernet0/3, refusing unless the topology shows it, once, and unconnected."""
    node_label, iface_label = SPARE
    found = _spare_interfaces(nodes, interfaces)
    if len(found) != 1:
        raise Refusal(f"the topology lists {len(found)} interfaces {iface_label} on {node_label}")
    if links is None:
        raise Refusal(
            f"the topology lists no links, so whether {node_label} {iface_label} is free is unknown"
        )
    used = [link for link in links if found[0]["id"] in _linked([link])]
    if used:
        raise Refusal(
            f"{node_label} {iface_label} is already connected ({_link_line(nodes, interfaces, used[0])})"
        )
    return found[0]["id"]


def _labelled_interface(interfaces: dict, node_id: str, label: str | None) -> list:
    return [
        iface_id
        for iface_id, iface in interfaces.items()
        if iface.get("node") == node_id and iface.get("label") == label
    ]


def _existing_link(nodes, interfaces, links, node_id: str, platform: Platform):
    """(the id of the link from R1 Ethernet0/3 to R3's first data interface, whether R3 is its end
    A), or None."""
    spare = {iface["id"] for iface in _spare_interfaces(nodes, interfaces)}
    ours = set(_labelled_interface(interfaces, node_id, platform.first_interface))
    for link in links or []:
        ends = {link.get("interface_a"), link.get("interface_b")}
        if ends & spare and ends & ours:
            return link.get("id"), link.get("interface_a") in ours
    return None


def _check_memory(call, definitions, platform: Platform, say) -> None:
    ram = _dig(_definition(definitions, platform.node_definition), "sim", "linux_native", "ram")
    try:
        stats = call("GET", "/system_stats")
    except (OSError, ValueError) as err:
        say(f"memory check skipped: /system_stats: {err}")
        return
    line, short = memory_check(stats, platform.node_definition, ram)
    if short:
        raise Refusal(f"{line}: not enough to start R3")
    say(line)


def _create_node(call, lab_id: str, title: str, name: str, password: str) -> str:
    path = f"/labs/{lab_id}/nodes?populate_interfaces=true"
    try:
        reply = call("POST", path, node_body(name, password))  # never printed: it may echo the node
    except urllib.error.HTTPError as err:
        if err.code == 403:  # CML gives 403 for either cause
            raise Refusal(
                f"this login may not change {title}, or the licence's node limit is reached"
            ) from None
        raise Refusal(f"POST {path}: HTTP {err.code}") from None
    except (OSError, ValueError) as err:
        raise Refusal(f"POST {path}: {err}") from None
    node_id = reply.get("id") if isinstance(reply, dict) else None
    if not node_id:
        raise Refusal(
            f"POST {path} gave no node id; if the lab now shows {R3}, cml_lab.py remove-r3 removes it"
        )
    return node_id


def _r3_interface(interfaces: dict, node_id: str, platform: Platform) -> str:
    found = _labelled_interface(interfaces, node_id, platform.first_interface)
    if len(found) != 1:
        labels = sorted(str(i.get("label")) for i in interfaces.values() if i.get("node") == node_id)
        raise Refusal(
            f"{R3} has no interface {platform.first_interface} (it has: {', '.join(labels) or 'none'})"
        )
    return found[0]


def _create_link(call, lab_id: str, spare: str, r3_interface: str) -> str:
    # That CML adds a link to R1 while R1 runs: R1 Ethernet0/3 already exists, so no interface is
    # hot-added. CML 2.7.2 did it on 2026-11-21, for an IOSv R3 and then an NX-OS R3.
    path = f"/labs/{lab_id}/links"
    try:
        reply = call("POST", path, {"src_int": spare, "dst_int": r3_interface})
    except (OSError, ValueError) as err:
        detail = f"HTTP {err.code}" if isinstance(err, urllib.error.HTTPError) else str(err)
        raise Refusal(
            f"could not link R1 Ethernet0/3 to {R3}: POST {path}: {detail} "
            "(CML 2.7.2 linked it while R1 ran, twice on 2026-11-21)"
        ) from None
    link_id = reply.get("id") if isinstance(reply, dict) else None
    if not link_id:
        raise Refusal(f"POST {path} gave no link id")
    return link_id


def _wait_booted(call, lab_id: str, node_id: str, say, sleep, now) -> None:
    """Poll R3's state every POLL_SECONDS until BOOTED, printing each, for at most BOOT_SECONDS.
    Still QUEUED or DEFINED_ON_CORE after NOT_STARTED_SECONDS means CML is not starting it, and
    STOPPED then means it stopped and will not boot without another start. A STOPPED seen earlier
    than that is let pass: the start may not have reached the node yet. BOOTED is only CML's
    state, which it also sets at the node definition's boot timeout (see BOOT_SECONDS), so a
    return from here does not prove that R3 booted. This poll reads only R3's state; add-r3 reads
    R3's console log afterwards, in _check_console, and its link's packet counts, in
    _check_packets."""
    path = f"{_node_path(lab_id, node_id)}/state"
    began = now()
    while True:
        state = _state_of(_ask(call, "GET", path))
        elapsed = now() - began
        say(f"{R3} {state} after {elapsed:.0f} s")
        if state == "BOOTED":
            return
        if state in NOT_STARTED and elapsed >= NOT_STARTED_SECONDS:
            raise Refusal(f"CML has not started {R3} (memory or licence; see cml_lab.py inspect)")
        if state == "STOPPED" and elapsed >= NOT_STARTED_SECONDS:
            raise Refusal(
                f"{R3} is still STOPPED {elapsed:.0f} s after the start; "
                "CML does not boot a stopped node by itself"
            )
        if elapsed >= BOOT_SECONDS:
            raise Refusal(f"{R3} did not boot within {BOOT_SECONDS // 60} minutes (last state {state})")
        sleep(POLL_SECONDS)


def _try_get(call, path: str) -> tuple[object, str | None]:
    """(the parsed reply, None), or (None, why it could not be read): an HTTP error by its code
    only, and a reply cut short by its type only, since an IncompleteRead carries the part it read."""
    try:
        return call("GET", path), None
    except urllib.error.HTTPError as err:
        return None, f"HTTP {err.code}"
    except OSError as err:
        return None, str(err)
    except http.client.HTTPException as err:  # IncompleteRead, BadStatusLine: not OSErrors
        return None, type(err).__name__
    except ValueError:
        return None, "the reply is not JSON"


def _console_log_path(lab_id: str, node_id: str) -> str:
    return f"{_node_path(lab_id, node_id)}/consoles/{CONSOLE}/log"


def _unread(reason: str) -> str:
    return f"{R3}'s console log could not be read ({reason}); CML's BOOTED is all that is known of its boot"


def _check_console(call, lab_id: str, node_id: str, lines: tuple[str, ...] | None, say) -> None:
    """Once CML says BOOTED: read R3's console log and say in one line what it shows, refusing
    when the console is silent (console_report). The log never reaches `say`: only what
    console_reading takes from it does. A log that cannot be read is said and let pass, an HTTP
    error by its code only and a reply cut short by its type only. That includes a 404, which
    CML gives when a console has no log: it may mean R3 printed nothing, and it is let pass, since
    it may as well mean a wrong path. The call and its reply, one JSON string, are from CML
    2.7.2's API description and one read of the stuck NX-OS R3's log on 2026-11-21, made outside
    add-r3. On 2026-12-19 add-r3 made the call once on CML 2.7.2 and found a boot line in a
    Catalyst 8000V R3's log. On 2026-12-20 and 2026-12-22 it made the call again, each time for a new
    Catalyst 8000V R3, found the boot line, and printed the log's count (SILENT_CHARACTERS).
    UNVERIFIED on a real CML: the 404 case and the branches for a log with no boot line or one
    that cannot be read."""
    path = _console_log_path(lab_id, node_id)
    log, why = _try_get(call, path)
    if why is None and not isinstance(log, str):
        why = "the reply is not a string"
    if why is not None:
        say(_unread(f"GET {path}: {why}"))
        return
    line, silent = console_report(console_reading(log, lines or ()), lines)
    if silent:
        raise Refusal(line)
    say(line)


def _start_link(call, lab_id: str, link_id: str, say, link: str = f"the R1-{R3} link") -> None:
    """Make sure a link, `link` in words, is STARTED: start it once if it is not, and refuse if it
    still is not. A link added while R1 runs may stay down otherwise."""
    path = f"/labs/{lab_id}/links/{link_id}"
    state = _state_of(_ask(call, "GET", path))
    if state != "STARTED":
        say(f"{link} is {state}; starting it")
        _ask(call, "PUT", f"{path}/state/start")
        state = _state_of(_ask(call, "GET", path))
        if state != "STARTED":
            raise Refusal(f"{link} is still {state} after a start")
    say(f"{link} is STARTED")


# What a management step must not let through: the second-platform run does not need that link, so
# nothing that goes wrong with it may stop add-r3, a reply cut short or of another shape included.
MANAGEMENT_ERRORS = (Refusal, http.client.HTTPException, *SHAPE_ERRORS)


def _why(err: Exception) -> str:
    return str(err) if isinstance(err, Refusal) else type(err).__name__


def _link_management(
    call, lab_id: str, topology, node_id: str, platform: Platform, say, answers
) -> str | None:
    """Link R3's management interface to the lab's management switch, and return the link's id. None,
    with a line that says why, when the address is taken or the link cannot be made. Without the link
    R3 has the address and nobody can reach it, so it cannot clash with the machine that answered the
    ping. On 2026-12-22 CML 2.7.2 linked it to port9 of the running unmanaged-switch-0. UNVERIFIED on a
    real CML: each line that says why there is no link."""
    address = str(ip_interface(R3_MANAGEMENT["address"]).ip)
    nodes, interfaces, links = topology
    path = f"/labs/{lab_id}/links"
    try:
        ours = _labelled_interface(interfaces, node_id, platform.management)
        if not ours:
            raise Refusal(f"{R3} has no interface {platform.management}")
        port = management_port(nodes, interfaces, links)
        if port is None:
            raise Refusal("no free port on one switch that leads out of the lab")
        try:
            taken = answers(address)
        except (OSError, subprocess.SubprocessError) as err:
            raise Refusal(
                f"whether {address} is in use could not be checked ({type(err).__name__})"
            ) from None
        if taken:
            raise Refusal(f"{address} already answers a ping")
        link_id = _dig(_ask(call, "POST", path, {"src_int": port, "dst_int": ours[0]}), "id")
        if not link_id:
            raise Refusal(f"POST {path} gave no link id")
    except MANAGEMENT_ERRORS as err:
        say(f"{_why(err)}: no management link for {R3}, so r3-ssh cannot reach it; going on")
        return None
    end = _end(nodes, interfaces, port)
    say(f"{R3} gets a management address, {address}: linked its {platform.management} to {end}")
    return link_id


def _start_management_link(call, lab_id: str, link_id: str, say) -> None:
    """_start_link for R3's management link, which says nothing when all is well and never refuses."""
    try:
        _start_link(call, lab_id, link_id, lambda text: None, f"{R3}'s management link")
    except MANAGEMENT_ERRORS as err:
        say(f"r3-ssh may not reach {R3}: {_why(err)}; going on")


def _check_packets(call, lab_id: str, link_id: str, r3_is_a: bool, say, sleep, now) -> None:
    """Once the link is STARTED: say in one line what CML's statistics count on it. It never
    refuses: which of CML's two names is R3's rests on two samples (packets_sent), and a wrong
    refusal would cost the session. It reads every POLL_SECONDS until either name counts a packet,
    for at most PACKET_SECONDS. Either name ends the wait, since on a new link R1 Ethernet0/3 is
    still shut, so any packet there is R3's under whichever name CML counts it. A link with no
    count yet is read again, since it may be new; a read that fails is said at once. The call and
    its reply were read once from CML 2.7.2 on 2026-11-21, outside add-r3. On 2026-12-22 add-r3 made
    the call, and its first reading, within 5 s of BOOTED, counted 8 packets. UNVERIFIED on a real CML:
    every line but the one for packets from R3."""
    path = f"/labs/{lab_id}/simulation_stats"
    began = now()
    while True:
        stats, why = _try_get(call, path)
        if why is not None:
            say(f"CML's statistics could not be read (GET {path}: {why}); going on without them")
            return
        counts = packets_sent(stats, link_id, r3_is_a)
        waited = now() - began
        if (counts is not None and max(counts) > 0) or waited >= PACKET_SECONDS:
            break
        sleep(POLL_SECONDS)
    if counts is None:
        say(f"CML's statistics hold no packet count for the R1-{R3} link; going on without one")
    else:
        say(packet_line(counts, r3_is_a, waited))


def _resume(call, lab_id: str, node_id: str, topology, platform: Platform, lines, say, sleep, now) -> int:
    """An R3 that already exists: done when it is the requested platform and BOOTED, the boot
    poll resumed when it is that platform and still starting, refused otherwise. Its console is
    checked once it is BOOTED, as for a new R3."""
    nodes, interfaces, links = topology
    definition = nodes[node_id].get("node_definition")
    state = _state_of(_ask(call, "GET", f"{_node_path(lab_id, node_id)}/state"))
    if definition != platform.node_definition or state not in ("BOOTED", *STARTING):
        raise Refusal(
            f"{R3} exists with node definition {definition} in state {state}; cml_lab.py remove-r3 removes it"
        )
    link = _existing_link(nodes, interfaces, links, node_id, platform)
    if link is None:
        raise Refusal(
            f"{R3} exists but no link joins R1 Ethernet0/3 and its {platform.first_interface}; "
            "cml_lab.py remove-r3 removes it"
        )
    if state == "BOOTED":
        say(f"{R3} ({definition}) is already BOOTED")
    else:
        say(f"{R3} ({definition}) is {state}; waiting for it to boot")
        _wait_booted(call, lab_id, node_id, say, sleep, now)
    try:
        _check_console(call, lab_id, node_id, lines, say)
    except Refusal as why:
        raise Refusal(f"{why}; cml_lab.py remove-r3 removes it") from None
    link_id, r3_is_a = link
    _start_link(call, lab_id, link_id, say)
    _check_packets(call, lab_id, link_id, r3_is_a, say, sleep, now)
    return 0


def add_r3(
    call,
    title: str,
    name: str,
    password: str,
    say,
    sleep=time.sleep,
    now=time.monotonic,
    answers=answers_ping,
) -> int:
    """add-r3 <name>: R3 on that platform, linked to R1 Ethernet0/3 and BOOTED by CML's state.
    Exit 0 when R3 is BOOTED, its console not found silent, and its link STARTED, 1 at the first
    thing that is not as needed. What CML counts on the link is printed and decides nothing, and so
    is what becomes of a Catalyst 8000V's management link. `answers(address)` is the ping."""
    platform = PLATFORM_TABLE[name]
    definition = platform.node_definition
    created = False
    try:
        lab_id = _find_lab(call, title)
        listings = {
            "node_definitions": _ask(call, "GET", "/node_definitions/"),
            "image_definitions": _ask(call, "GET", "/image_definitions/"),
        }
        try:
            defined, images = platform_images(listings, definition)
        except SHAPE_ERRORS:
            raise Refusal(
                "unexpected response shape from /node_definitions/ or /image_definitions/"
            ) from None
        if not defined:
            raise Refusal(f"the controller has no node definition {definition}")
        if not images:
            raise Refusal(f"node definition {definition} has no image")
        say(f"node definition {definition}: images {', '.join(images)}")
        lines = boot_lines(listings["node_definitions"], definition)
        topology = _read_topology(call, lab_id)
        nodes, interfaces, links = topology
        existing = _labelled_r3(nodes)
        if existing is not None:
            return _resume(call, lab_id, existing, topology, platform, lines, say, sleep, now)
        spare = _free_spare(nodes, interfaces, links)
        say(f"{SPARE[0]} {SPARE[1]} is free")
        _check_memory(call, listings["node_definitions"], platform, say)
        say(f"day-0 configuration for {R3}, with its password removed:")
        for line in day0_config(name, REMOVED).splitlines():
            say(f"  {line}")
        node_id = _create_node(call, lab_id, title, name, password)
        created = True
        say(f"created {R3} ({definition}) in {title}")
        # Read back the way virl2_client 2.7.1 reads a node: its utils.py sets CONFIG_MODE, the
        # query on that GET, to exclude_configurations=false, which asks for the configuration.
        readback = f"{_node_path(lab_id, node_id)}?exclude_configurations=false"
        if not kept_day0(_ask(call, "GET", readback)):
            raise Refusal("CML did not keep the day-0 configuration")
        say("CML kept the day-0 configuration")
        with_r3 = _read_topology(call, lab_id)
        link_id = _create_link(call, lab_id, spare, _r3_interface(with_r3[1], node_id, platform))
        say(f"linked {SPARE[0]} {SPARE[1]} to {R3} {platform.first_interface}")
        management = None
        if platform.management:
            management = _link_management(call, lab_id, with_r3, node_id, platform, say, answers)
        _ask(call, "PUT", f"{_node_path(lab_id, node_id)}/state/start")
        say(f"started {R3}; polling every {POLL_SECONDS} s for up to {BOOT_SECONDS // 60} minutes")
        _wait_booted(call, lab_id, node_id, say, sleep, now)
        _check_console(call, lab_id, node_id, lines, say)
        _start_link(call, lab_id, link_id, say)
        if management:
            _start_management_link(call, lab_id, management, say)
        # _create_link posts R1's interface as src_int, which CML makes the link's end A.
        _check_packets(call, lab_id, link_id, False, say, sleep, now)
        say(f"{R3} is BOOTED and linked to {SPARE[0]} {SPARE[1]}; cml_lab.py remove-r3 takes it out")
        return 0
    except Refusal as why:
        say(f"{why}; {CREATED}" if created else str(why))
        return 1


def _wait_stopped(call, lab_id: str, node_id: str, say, sleep, now) -> str:
    """Poll R3's state until it is STOPPED or DEFINED_ON_CORE, for at most STOP_SECONDS, and return it."""
    path = f"{_node_path(lab_id, node_id)}/state"
    began = now()
    while True:
        state = _state_of(_ask(call, "GET", path))
        elapsed = now() - began
        say(f"{R3} {state} after {elapsed:.0f} s")
        if state in AT_REST:
            return state
        if elapsed >= STOP_SECONDS:
            raise Refusal(
                f"{R3} did not stop within {STOP_SECONDS // 60} minutes (last state {state}); "
                "run cml_lab.py remove-r3 again"
            )
        sleep(POLL_SECONDS)


def remove_r3(call, title: str, say, sleep=time.sleep, now=time.monotonic) -> int:
    """remove-r3: stop R3 unless it is already stopped, wipe its disks, delete its links, then the
    node. No R3, or one that disappears on the way (a 404), is exit 0."""
    try:
        lab_id = _find_lab(call, title)
        nodes, interfaces, links = _read_topology(call, lab_id)
        node_id = _labelled_r3(nodes)
        if node_id is None:
            say(f"no node labelled {R3} in {title}; nothing to remove")
            return 0
        node = _node_path(lab_id, node_id)
        reply = _ask(call, "GET", f"{node}/state", gone_ok=True)
        if reply is GONE:
            say(f"{R3} is already gone")
            return 0
        state = _state_of(reply)
        if state not in AT_REST:
            say(f"{R3} is {state}; stopping it")
            if _ask(call, "PUT", f"{node}/state/stop", gone_ok=True) is not GONE:
                state = _wait_stopped(call, lab_id, node_id, say, sleep, now)
        # A node that never started (DEFINED_ON_CORE, before or after the stop) has no disks to wipe.
        if state != "DEFINED_ON_CORE":
            _ask(call, "PUT", f"{node}/wipe_disks", gone_ok=True)
            say(f"wiped {R3}'s disks")
        ours = {iface_id for iface_id, iface in interfaces.items() if iface.get("node") == node_id}
        for link in links or []:
            if ours & _linked([link]):
                _ask(call, "DELETE", f"/labs/{lab_id}/links/{link.get('id')}", gone_ok=True)
                say(f"deleted {_link_line(nodes, interfaces, link)}")
        _ask(call, "DELETE", node, gone_ok=True)
        say(f"deleted {R3} from {title}")
        return 0
    except Refusal as why:
        say(str(why))
        return 1


def r3_management(call, title: str, say) -> int:
    """r3-management: exit 0 when CML shows a link on R3's management interface, else 1, with one line
    that says which link or why not. add-r3 makes that link only when nobody answered a ping at the
    address, so with it the address is taken to be R3's, and run-r3-ssh.sh types R3's password there. A
    machine that answers no ping would be missed."""
    address = ip_interface(R3_MANAGEMENT["address"]).ip
    try:
        lab_id = _find_lab(call, title)
        nodes, interfaces, links = _read_topology(call, lab_id)
        node_id = _labelled_r3(nodes)
        if node_id is None:
            raise Refusal(f"no node labelled {R3} in {title}")
        ours = set(_labelled_interface(interfaces, node_id, R3_MANAGEMENT["interface"]))
        found = [link for link in links or [] if ours & _linked([link])]
        if not found:
            raise Refusal(
                f"{R3} has no management link: add-r3 says why when it makes {R3}, and {address} may be"
                " another machine's"
            )
    except Refusal as why:
        say(str(why))
        return 1
    say(f"{R3}'s management address is {address}: {_link_line(nodes, interfaces, found[0])}")
    return 0


def set_r3_link(call, title: str, verb: str, say, sleep=time.sleep, now=time.monotonic) -> int:
    """stop-r3-link and start-r3-link: the one change `verb` to the R1-R3 link, then its state, read
    until it is the one asked for, for at most LINK_SECONDS. Exit 1, with one line, when there is no
    such link, CML refuses, or the state does not come. A stop that was sent may have been taken even
    then, so a script that sends one must start the link again whatever this returns. The paths are
    virl2_client 2.7's. On 2026-12-22 CML 2.7.2 took both, and the state read STOPPED after the one and
    STARTED after the other. UNVERIFIED on a real CML: a link that does not take the state asked for."""
    wanted = {"stop": "STOPPED", "start": "STARTED"}[verb]
    try:
        lab_id = _find_lab(call, title)
        nodes, interfaces, links = _read_topology(call, lab_id)
        node_id = _labelled_r3(nodes)
        if node_id is None:
            raise Refusal(f"no node labelled {R3} in {title}")
        definition = nodes[node_id].get("node_definition")
        found = [
            link
            for platform in PLATFORM_TABLE.values()
            if platform.node_definition == definition
            and (link := _existing_link(nodes, interfaces, links, node_id, platform))
        ]
        if not found:
            raise Refusal(f"no link joins {SPARE[0]} {SPARE[1]} and {R3}")
        path = f"/labs/{lab_id}/links/{found[0][0]}"
        _ask(call, "PUT", f"{path}/state/{verb}")
        began = now()
        while (state := _state_of(_ask(call, "GET", path))) != wanted:
            waited = now() - began
            if waited >= LINK_SECONDS:
                raise Refusal(f"the R1-{R3} link is still {state} {waited:.0f} s after a {verb}")
            sleep(LINK_POLL_SECONDS)
    except Refusal as why:
        say(str(why))
        return 1
    say(f"the R1-{R3} link is {wanted}")
    return 0


def parse_args(argv: list[str]) -> tuple[str, str | None] | None:
    """(action, its argument: the output directory or the platform) from the command line, or
    None for bad usage, which includes a platform the table does not have."""
    args = argv[1:]
    alone = ("check-login", "remove-r3", "r3-management", "stop-r3-link", "start-r3-link")
    if len(args) == 1 and args[0] in alone:
        return args[0], None
    if len(args) == 2 and args[0] in ("add-r3", "platform-os") and args[1] in PLATFORM_TABLE:
        return args[0], args[1]
    if args[:1] == ["inspect"] and len(args) <= 2:
        return "inspect", args[1] if len(args) == 2 else None
    return None


def main(argv: list[str], request=None, sleep=time.sleep, now=time.monotonic, answers=None) -> int:
    """`request(host, method, path, token, body) -> bytes` is the transport, cml_capture's
    HTTPS call unless a test gives another; `sleep` and `now` are the clock the boot and stop
    polls use; `answers(address) -> bool` is the ping, answers_ping unless a test gives another."""
    parsed = parse_args(argv)
    if parsed is None:
        print(USAGE)
        return 2
    action, argument = parsed
    if action == "platform-os":
        print(PLATFORM_TABLE[argument].os)
        return 0
    password = os.environ.get("NCV_LAB_PASS", "")
    if action == "add-r3" and not password:
        print("cml_lab.py: NCV_LAB_PASS is not set")
        return 2

    def say(text: str) -> None:
        print(redact(text, password), flush=True)

    try:
        host, title, login = cml_capture.login_from(os.environ)
    except KeyError as missing:
        say(f"cml_lab.py: {missing.args[0]} is not set")
        return 2
    output = argument if action == "inspect" else None
    if output is not None:
        try:
            Path(output).mkdir(parents=True, exist_ok=True)
        except OSError as err:
            say(f"cml_lab.py: cannot write to {output}: {err}")
            return 2
    request = request or cml_capture._request
    try:
        token = cml_capture.authenticate(request, host, login)
    except urllib.error.HTTPError as err:  # the reply's body is never printed
        say(f"the CML login was not accepted (HTTP {err.code})")
        return 1
    except (OSError, ValueError) as err:
        say(f"cml_lab.py: could not reach CML at {host}: {err}")
        return 1
    if action == "check-login":
        say("the CML login was accepted")
        return 0
    if action == "add-r3":
        ping = answers or answers_ping
        return add_r3(caller(request, host, token), title, argument, password, say, sleep, now, ping)
    if action == "r3-management":
        return r3_management(caller(request, host, token), title, say)
    if action in ("stop-r3-link", "start-r3-link"):
        verb = action.split("-")[0]
        return set_r3_link(caller(request, host, token), title, verb, say, sleep, now)
    if action == "remove-r3":
        return remove_r3(caller(request, host, token), title, say, sleep, now)
    try:
        data, failures = inspect(cml_capture.getter(request, host, token), title)
    except (LookupError, OSError, ValueError) as err:
        say(f"cml_lab.py: could not find lab {title!r}: {err}")
        return 1
    for line in failures + describe_inventory(data):
        say(line)
    if output is not None:
        files = saved_files(data)
        for name, value in files.items():
            text = json.dumps(value, indent=2, sort_keys=True) + "\n"
            (Path(output) / name).write_text(text, encoding="utf-8")
        say(f"saved {len(files)} responses to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
