"""What a comparison did not check: names and counts for the report, never a config line.

Two notes, neither of them a finding. One names the devices in the snapshots that the intent does
not list. The other counts, for each intent device, the running-config lines that differ between
the snapshots and that no config rule names. A changed line can hold a secret, so only its count
leaves this module.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from .intent import Intent

# IOS and IOS XE rewrite this header line on every change, with the config's new size.
_SIZE_LINE = re.compile(r"Current configuration : \d+ bytes")


@dataclass(frozen=True)
class ConfigChange:
    """Lines one intent device's running-config gained and lost, duplicates counted."""

    device: str
    added: int
    removed: int


@dataclass(frozen=True)
class ConfigNotCompared:
    """An intent device whose running-config is not in both snapshots. Not the same as no change."""

    device: str


@dataclass(frozen=True)
class NotChecked:
    devices: tuple[str, ...]  # in either snapshot, not in the intent; sorted
    config: tuple[ConfigChange | ConfigNotCompared, ...]  # every intent device, in intent order


def skipped_line(line: str) -> bool:
    """A line the count leaves out: blank, starting with `!`, or the `Current configuration`
    size line. In the published IOS and IOS XE captures those are the lines that change with
    no change to the device's behavior: the `! Last configuration change at` stamp, the size,
    `!` separators, and blank lines."""
    text = line.strip()
    return not text or text.startswith("!") or _SIZE_LINE.fullmatch(text) is not None


def not_checked(intent: Intent, pre: dict[str, Any], post: dict[str, Any]) -> NotChecked:
    unlisted = (_device_names(pre) | _device_names(post)) - set(intent.devices)
    named = _named_lines(intent)
    return NotChecked(
        devices=tuple(sorted(unlisted)),
        config=tuple(
            _config_change(device, pre, post, named.get(device, set())) for device in intent.devices
        ),
    )


def _device_names(snap: dict[str, Any]) -> set[str]:
    return {name for section in snap.values() if isinstance(section, dict) for name in section}


def _named_lines(intent: Intent) -> dict[str, set[str]]:
    """The lines each device's config rules name, must_include and must_absent alike."""
    named: dict[str, set[str]] = {}
    for rule in (*intent.must_include, *intent.must_absent):
        named.setdefault(rule.device, set()).update(rule.lines)
    return named


def _running(snap: dict[str, Any], device: str) -> list[str] | None:
    """The device's running-config as stripped lines, or None when the snapshot holds no text."""
    config = snap.get("config")
    node = config.get(device) if isinstance(config, dict) else None
    running = node.get("running") if isinstance(node, dict) else None
    return [line.strip() for line in running.splitlines()] if isinstance(running, str) else None


def _config_change(
    device: str, pre: dict[str, Any], post: dict[str, Any], named: set[str]
) -> ConfigChange | ConfigNotCompared:
    before, after = _running(pre, device), _running(post, device)
    if before is None or after is None:
        return ConfigNotCompared(device)
    # A config rule compares the set of lines, so it sees a named line appear or vanish and
    # nothing else. Only that change is left to the rule; a copy more or fewer is counted.
    seen_by_a_rule = named & (set(before) ^ set(after))
    pre_count, post_count = (
        Counter(line for line in lines if not skipped_line(line) and line not in seen_by_a_rule)
        for lines in (before, after)
    )
    return ConfigChange(
        device,
        added=sum((post_count - pre_count).values()),
        removed=sum((pre_count - post_count).values()),
    )
