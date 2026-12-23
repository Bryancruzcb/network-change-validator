"""Write an ncv intent that says: stay as this snapshot is.

run-always-on.sh runs it on its first capture of a device nobody here set up, so there is no
checklist to write by hand. The intent holds a rule for what the snapshot shows as working or as
settled, and none for the rest:

- each interface that reads up or down keeps that status;
- each OSPF neighbor that is FULL and each BGP peer that is Established stays so;
- the first 40 routes of a device that it has of its own (connected, direct, local, or static) stay,
  in the order of their VRFs and prefixes. A learned route can come and go with no fault.

It holds no config rule: a config line can hold a secret, and an intent is a file people share. So
`ncv diff` of a snapshot against itself with this intent gives no finding, and against a later one it
names what went away. A neighbor in the flat shape of the older published captures gets no rule.

Usage: intent_from_snapshot.py <snapshot dir> <new intent file> <intent id>

It prints how many rules it wrote. Exit 0 when the file is written, 1 with ncv's own reason when the
snapshot cannot be read, 2 on bad usage. It contacts nothing. It imports ncv, whose loader reads the
snapshot.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

from ncv.snapshot import load_snapshot

USAGE = "usage: intent_from_snapshot.py <snapshot dir> <new intent file> <intent id>"
MAX_ROUTES = 40
OWN_ROUTES = ("connected", "direct", "local", "static")
HEADER = "# Written by scripts/lab/intent_from_snapshot.py: stay as this one snapshot is.\n"


def _word(value: Any) -> str:
    return str(value or "").strip().lower()


def _maps(node: Any, key: str) -> list[tuple[str, Any]]:
    """The entries of the map `node` holds under `key`, sorted by name."""
    return sorted(((node or {}).get(key) or {}).items())


def adjacency_rules(device: str, ospf: Any, bgp: Any) -> list[dict[str, Any]]:
    """A rule for each neighbor that is FULL, whatever DR role IOS writes after it, or Established."""
    full = [
        {"device": device, "protocol": "ospf", "neighbor": neighbor, "interface": link}
        for link, node in _maps(ospf, "interfaces")
        for neighbor, record in _maps(node, "neighbors")
        if _word(record.get("state")).split("/")[0].strip() == "full"
    ]
    established = [
        {"device": device, "protocol": "bgp", "neighbor": peer, "vrf": vrf}
        | ({} if record.get("remote_as") is None else {"remote_as": record["remote_as"]})
        for vrf, node in _maps(bgp, "vrfs")
        for peer, record in _maps(node, "neighbors")
        if _word(record.get("state")) == "established"
    ]
    return full + established


def route_rules(device: str, routing: Any) -> list[dict[str, Any]]:
    """A rule for each route the device has of its own, however many there are."""
    return [
        {"device": device, "vrf": vrf, "prefix": prefix, "protocol": record["protocol"]}
        for vrf, node in _maps(routing, "vrfs")
        for prefix, record in _maps(node, "routes")
        if _word(record.get("protocol")) in OWN_ROUTES
    ]


def interface_rules(device: str, interface: Any) -> list[dict[str, Any]]:
    """A status rule for each interface that reads up or down. A port in other words, or with no
    status, gets none: a rule can only ask for up or down."""
    return [
        {"device": device, "name": name, "oper_status": _word(record.get("oper_status"))}
        for name, record in _maps(interface, "interfaces")
        if _word(record.get("oper_status")) in ("up", "down")
    ]


def intent_for(snapshot: dict[str, Any], intent_id: str) -> tuple[dict[str, Any], int]:
    """The intent for a loaded snapshot, and how many routes were left out of it."""
    devices = sorted({device for section in snapshot.values() for device in section})
    routes = {device: route_rules(device, snapshot["routing"].get(device)) for device in devices}
    intent = {
        "intent_id": intent_id,
        "version": 1,
        "devices": devices,
        "adjacencies": [
            rule
            for device in devices
            for rule in adjacency_rules(device, snapshot["ospf"].get(device), snapshot["bgp"].get(device))
        ],
        "routes": [rule for device in devices for rule in routes[device][:MAX_ROUTES]],
        "interfaces": [
            rule for device in devices for rule in interface_rules(device, snapshot["interface"].get(device))
        ],
    }
    return intent, sum(len(rules[MAX_ROUTES:]) for rules in routes.values())


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(USAGE, file=sys.stderr)
        return 2
    source, out, intent_id = argv[1:]
    try:
        intent, left_out = intent_for(load_snapshot(source), intent_id)
    except (OSError, ValueError) as error:
        print(f"intent_from_snapshot.py: {error}")
        return 1
    Path(out).write_text(HEADER + yaml.safe_dump(intent, sort_keys=False), encoding="utf-8")
    counts = [len(intent[key]) for key in ("adjacencies", "routes", "interfaces")]
    more = f" ({left_out} more routes left out)" if left_out else ""
    print("{}: {} neighbor, {} route, and {} interface rules{}".format(out, *counts, more))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
