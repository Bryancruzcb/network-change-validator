"""The answers saved in tests/data/srlinux-26.7.2, given in place of a device's.

They are development data, not a recorded run: see SOURCE.md there. `replay` stands in for the
network, so the collector's mapping and its capture run on what two real nodes answered.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent / "data" / "srlinux-26.7.2"
VERSION = "v26.7.2-519-g94fbd638fa8"
FEATURES = ("ospf", "bgp", "routing", "interface")


def saved(stage: str, device: str, question: str) -> list[Any]:
    """The results one device gave to one question, before (`pre`) or after (`post`) the change."""
    if question == "version":  # not in raw/; SOURCE.json of the capture held it
        return [VERSION]
    if question == "config":
        return [(DATA / stage / f"{device}_config.txt").read_text(encoding="utf-8")]
    return json.loads((DATA / stage / f"{device}_{question}.json").read_text(encoding="utf-8"))


def replay(stage: str, change: Any = None):
    """An `ask` that answers from the saved data. `change(device name, question, reply)` may give
    another reply, or raise as a failing connection does; None leaves the reply as saved."""

    def ask(device: Any, question: str) -> Any:
        reply = {"jsonrpc": "2.0", "id": 1, "result": saved(stage, device.name, question)}
        changed = change(device.name, question, reply) if change else None
        return reply if changed is None else changed

    return ask


def devices_file(folder: Path, *names: str) -> Path:
    """A devices file that lists these names at an address nothing listens on."""
    path = folder / "devices.yaml"
    entries = "".join(f"  {name}: {{host: 127.0.0.1, port: 9}}\n" for name in names)
    path.write_text(f"devices:\n{entries}", encoding="utf-8")
    return path
