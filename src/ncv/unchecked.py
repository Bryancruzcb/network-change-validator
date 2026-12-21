"""What a comparison did not check: names, counts, and status words for the report, never a config line.

Three notes, none of them a finding. One names the devices in the snapshots that the intent does
not list. One counts, for each intent device, the running-config lines that differ between the
snapshots and that no config rule names. A changed line can hold a secret, so only its count
leaves this module. The third lists, for each intent device, the interfaces whose status differs
between the snapshots and that no status rule names, and counts those that report no status in
either snapshot. It holds interface names and oper_status text, which a V_OPER finding prints too.
A device whose data is not in both snapshots is not compared, and the result says which snapshot
lacks it.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .evidence import interface_records, reported_status, running_lines
from .intent import Intent

# IOS and IOS XE rewrite this header line on every change, with the config's new size in ASCII
# digits. `\d` would take any Unicode decimal digit too.
_SIZE_LINE = re.compile(r"Current configuration : [0-9]+ bytes")


@dataclass(frozen=True)
class ConfigChange:
    """Lines one intent device's running-config gained and lost, duplicates counted."""

    device: str
    added: int
    removed: int


class Missing(Enum):
    """Which snapshot lacks a device's data, when the device is not compared."""

    PRE = "pre"
    POST = "post"
    BOTH = "both"


@dataclass(frozen=True)
class ConfigNotCompared:
    """An intent device whose running-config is not in both snapshots. Not the same as no change."""

    device: str
    missing: Missing


class Unreported(Enum):
    """Why a snapshot gives no status for an interface."""

    NO_STATUS = "no status"  # a record whose oper_status is null, blank, or not text
    NO_RECORD = "no record"  # the snapshot's interface map does not hold the name


@dataclass(frozen=True)
class StatusChange:
    """One interface whose reported status differs between the snapshots."""

    interface: str
    before: str | Unreported  # the captured text with spaces trimmed and case kept
    after: str | Unreported
    # An interface rule for this device and this exact name checks its counters. No status rule
    # names a listed interface, so this says a rule names it, and that rule is the one to extend.
    counters_rule: bool = False


@dataclass(frozen=True)
class InterfaceChanges:
    device: str
    changes: tuple[StatusChange, ...]  # sorted by interface name, plain string order
    # Interfaces no status rule names that report no status in either snapshot, a missing record
    # counted as no status. They are not listed, since ncv cannot tell whether their status changed.
    unreported: int = 0


@dataclass(frozen=True)
class InterfacesNotCompared:
    """An intent device whose interface records are not in both snapshots. Not the same as no
    change."""

    device: str
    missing: Missing


@dataclass(frozen=True)
class NotChecked:
    devices: tuple[str, ...]  # in either snapshot, not in the intent; sorted
    config: tuple[ConfigChange | ConfigNotCompared, ...]  # every intent device, in intent order
    interfaces: tuple[InterfaceChanges | InterfacesNotCompared, ...]  # every intent device, intent order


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
    watched = _status_rules(intent)
    counted = _counters_rules(intent)
    return NotChecked(
        devices=tuple(sorted(unlisted)),
        config=tuple(
            _config_change(device, pre, post, named.get(device, set())) for device in intent.devices
        ),
        interfaces=tuple(
            _interface_changes(device, pre, post, watched.get(device, set()), counted.get(device, set()))
            for device in intent.devices
        ),
    )


def _missing(before: object, after: object) -> Missing:
    """The side that lacks the data, for a pair with at least one None."""
    if before is None:
        return Missing.BOTH if after is None else Missing.PRE
    return Missing.POST


def _device_names(snap: dict[str, Any]) -> set[str]:
    return {name for section in snap.values() if isinstance(section, dict) for name in section}


def _named_lines(intent: Intent) -> dict[str, set[str]]:
    """The lines each device's config rules name, must_include and must_absent alike."""
    named: dict[str, set[str]] = {}
    for rule in (*intent.must_include, *intent.must_absent):
        named.setdefault(rule.device, set()).update(rule.lines)
    return named


def _config_change(
    device: str, pre: dict[str, Any], post: dict[str, Any], named: set[str]
) -> ConfigChange | ConfigNotCompared:
    before, after = running_lines(pre, device), running_lines(post, device)
    if before is None or after is None:
        return ConfigNotCompared(device, _missing(before, after))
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


def _status_rules(intent: Intent) -> dict[str, set[str]]:
    """The interfaces each device's status rules name. A rule that names only counters does not
    name the status."""
    named: dict[str, set[str]] = {}
    for rule in intent.interfaces:
        if rule.oper_status is not None:
            named.setdefault(rule.device, set()).add(rule.name)
    return named


def _counters_rules(intent: Intent) -> dict[str, set[str]]:
    """The interfaces each device's interface rules check the counters of. Every rule does but
    one that names only oper_status, so a rule that names no check at all is counted here too."""
    named: dict[str, set[str]] = {}
    for rule in intent.interfaces:
        if rule.counter_limits is not None:
            named.setdefault(rule.device, set()).add(rule.name)
    return named


def _status(records: dict[str, Any], name: str) -> str | Unreported:
    """The record's oper_status, trimmed, read by `reported_status` as the policy reads it. A
    status that is null, blank, or not text, or a record that is not an object, reads as no
    status. A name the map does not hold has no record."""
    if name not in records:
        return Unreported.NO_RECORD
    return reported_status(records[name]) or Unreported.NO_STATUS


def _interface_changes(
    device: str, pre: dict[str, Any], post: dict[str, Any], named: set[str], counted: set[str]
) -> InterfaceChanges | InterfacesNotCompared:
    before, after = interface_records(pre, device), interface_records(post, device)
    if before is None or after is None:
        return InterfacesNotCompared(device, _missing(before, after))
    # A status rule gives V_OPER unless the post status matches, missing evidence included, so a
    # named interface is checked whatever the rule's outcome. Either kind of unreported compares as
    # no status: two snapshots that both hold nothing do not differ, and such a name is counted.
    # Every other name is listed or reads the same status on both sides.
    changes, unreported = [], 0
    for name in sorted((before.keys() | after.keys()) - named):
        was, now = _status(before, name), _status(after, name)
        if _compared(was) != _compared(now):
            changes.append(StatusChange(name, was, now, name in counted))
        elif _compared(was) is None:
            unreported += 1
    return InterfaceChanges(device, tuple(changes), unreported)


def _compared(status: str | Unreported) -> str | None:
    return status.lower() if isinstance(status, str) else None
