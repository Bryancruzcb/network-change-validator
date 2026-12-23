"""Snapshots for rehearsing lab runs that have not happened, built from published captures.

Nothing a function here writes was captured from a device. Each one takes a published run's stages
and changes them into what the coming run is predicted to give, so a test can put that run's intent
and prediction through ncv and check_findings.py before the session. What was added or changed is
made up, and each function's docstring says what it is.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

STAGES = ("pre", "post", "restored")


def _edit(path: Path, change) -> None:
    """Rewrite one section file with what `change` does to it in place."""
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# The admin-state run's tunnel as R1 would list it: labctl.py's lines, less the `no shutdown` that
# no running config shows.
TUNNEL_CONFIG = [
    "interface Tunnel100",
    " ip address 172.16.100.1 255.255.255.252",
    " tunnel source Ethernet0/0",
    " tunnel destination 1.1.1.2",
    "!",
]


def tunnel_record(up: bool) -> dict:
    """Tunnel100's interface record: up, or up with its line protocol down, which Genie gives as
    `down` with `enabled` true."""
    return {"oper_status": "up" if up else "down", "enabled": True, "in_errors": 0, "crc": 0}


CAT8000V_RUN = Path("fixtures", "lab-2026-12-20", "second-platform-cat8000v")


def r3_ssh(root: Path, folder: Path) -> Path:
    """The r3-ssh run's two captures in `folder`: R3 alone out of the 2026-12-20 pre capture, twice.
    That the second one came over SSH is made up; no capture did."""
    for stage in ("console", "ssh"):
        shutil.copytree(root / CAT8000V_RUN / "pre", folder / stage)
        for path in (folder / stage).glob("*.json"):
            if path.name != "SOURCE.json":
                data = json.loads(path.read_text(encoding="utf-8"))
                path.write_text(json.dumps({"R3": data["R3"]}, indent=2), encoding="utf-8")
    return folder


def admin_state(root: Path, folder: Path) -> Path:
    """The admin-state run's three stages in `folder`: the 2026-09-12 static-route run, whose change
    was the same `shutdown` on R1 Ethernet0/1, with two things made up. R1 gets Tunnel100, its
    config, its record, and its own routes, down in post. And every record gets the `enabled` those
    captures do not hold: false where the interface reads down, since each of those was shut."""
    for stage in STAGES:
        up = stage != "post"
        out = folder / stage
        shutil.copytree(root / "fixtures" / "lab-2026-09-12" / "routes" / stage, out)

        def mark(section, up=up):
            for device in section.values():
                for record in device["interfaces"].values():
                    record["enabled"] = record["oper_status"] == "up"
            section["R1"]["interfaces"]["Tunnel100"] = tunnel_record(up)

        def add_tunnel(section):
            lines = section["R1"]["running"].splitlines()
            at = lines.index("interface Ethernet0/0")
            section["R1"]["running"] = "\n".join([*lines[:at], *TUNNEL_CONFIG, *lines[at:]]) + "\n"

        def add_routes(section, up=up):
            if up:
                section["R1"]["vrfs"]["default"]["routes"].update(
                    {
                        "172.16.100.0/30": {"protocol": "connected"},
                        "172.16.100.1/32": {"protocol": "local"},
                    }
                )

        _edit(out / "interface.json", mark)
        _edit(out / "config.json", add_tunnel)
        _edit(out / "routing.json", add_routes)
    return folder
