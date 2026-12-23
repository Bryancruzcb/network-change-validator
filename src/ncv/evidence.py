"""What a snapshot holds for one device, read one way for every rule and every note.

Calculations over a snapshot. Each reader gives None, not an error, when the snapshot holds no such
evidence, whatever shape sits in its place: a section, a node, or a map that is missing, null, a
list, or text. The loader refuses those shapes, so they come only from a snapshot built in code.

`running_lines` returns config lines, and a config line can hold a secret. A caller that reports on
config passes on counts or the lines a rule names, never these lines.
"""

from __future__ import annotations

from typing import Any


def running_lines(snap: dict[str, Any], device: str) -> list[str] | None:
    """The device's running-config as lines, each with its spaces trimmed, in order and with copies
    kept. It splits where `str.splitlines` does. None when the snapshot holds no text for it."""
    config = snap.get("config")
    node = config.get(device) if isinstance(config, dict) else None
    running = node.get("running") if isinstance(node, dict) else None
    return [line.strip() for line in running.splitlines()] if isinstance(running, str) else None


def interface_records(snap: dict[str, Any], device: str) -> dict[str, Any] | None:
    """The device's interface records by name, as captured, or None when the snapshot holds no map
    of them."""
    section = snap.get("interface")
    node = section.get(device) if isinstance(section, dict) else None
    records = node.get("interfaces") if isinstance(node, dict) else None
    return records if isinstance(records, dict) else None


def reported_status(record: Any) -> str | None:
    """An interface record's oper_status with its spaces trimmed and its case kept. None when the
    status is null, blank, or not text, or when the record is not an object."""
    status = record.get("oper_status") if isinstance(record, dict) else None
    return status.strip() if isinstance(status, str) and status.strip() else None


def marked_enabled(record: Any) -> bool | None:
    """An interface record's admin state, `enabled`: False when the device marks the interface
    administratively down or, on IOS and IOS XE, deleted, and True when it does not. docs/LIVE.md
    says what each collector reads it from, and where one stores null instead. None when the record
    holds no such key, as in every snapshot from before ncv stored it, when it holds null or
    anything else but true and false, or when it is not an object."""
    enabled = record.get("enabled") if isinstance(record, dict) else None
    return enabled if isinstance(enabled, bool) else None
