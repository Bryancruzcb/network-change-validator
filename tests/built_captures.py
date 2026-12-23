"""The captures of 2026-12-22 as folders a test may change, and the two outcomes of a stopped link that
the recorded run did not have.

Each function copies stages that were captured from the lab (fixtures/lab-2026-12-22), so a rehearsal
of a run script gets what the lab gave. Only link_stop with `down` makes something up, and its
docstring says what.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

RECORDED = Path("fixtures", "lab-2026-12-22")
STAGES = ("pre", "post", "restored")


def _edit(path: Path, change) -> None:
    """Rewrite one section file with what `change` does to it in place."""
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _copy(root: Path, run: str, folder: Path) -> Path:
    shutil.copytree(root / RECORDED / run, folder, dirs_exist_ok=True)
    return folder


def admin_state(root: Path, folder: Path) -> Path:
    """The admin-state run's pre, post, and restored captures in `folder`."""
    return _copy(root, "admin-state", folder)


def r3_ssh(root: Path, folder: Path) -> Path:
    """The two captures of R3 in `folder`: `console` and `ssh`, one over each path."""
    return _copy(root, "r3-ssh", folder)


# Each end of the R1-R3 link: its interface and the routes it has while that is up.
R1_END = ("R1", "Ethernet0/3", ("10.1.3.0/24", "10.1.3.1/32"))
R3_END = ("R3", "GigabitEthernet1", ("10.1.3.0/24", "10.1.3.3/32"))


def link_stop(root: Path, folder: Path, down=None) -> Path:
    """The link-stop run's pre and post captures in `folder`. In the recorded post both ends read up.
    With `down`, R1_END or R3_END, that end reads down instead, nobody having shut it, and loses its
    routes. That is made up: no capture shows it."""
    _copy(root, "link-stop", folder)
    if down:
        device, name, prefixes = down

        def interface(section):
            section[device]["interfaces"][name].update({"oper_status": "down", "enabled": True})

        def routes(section):
            for prefix in prefixes:
                del section[device]["vrfs"]["default"]["routes"][prefix]

        _edit(folder / "post" / "interface.json", interface)
        _edit(folder / "post" / "routing.json", routes)
    return folder
