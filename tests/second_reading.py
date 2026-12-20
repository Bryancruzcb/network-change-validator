"""A second reading of what a report must say, written apart from ncv.

It imports nothing from ncv. From an intent and two snapshots it works out three things by its
own code: the dict report.json must hold under `not_checked`, the V_OPER findings as (device,
path, why), and the lines of the report.md section headed "Not checked by this intent".

Tests hold ncv's reports to it: random cases in tests/test_second_reading.py, and a recount of
the published runs. It returns names, counts, and status words. It never returns a config line.

When the notes change, change this file in two places: `_note`, which builds the not_checked
dict, and `markdown`, which turns that dict into the report.md section.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Any

import yaml

SECTIONS = ("ospf", "bgp", "routing", "interface", "config")
HEADING = "Not checked by this intent (not findings, and not a complete list):"
UNLISTED = "- Devices in the snapshots that the intent does not list:"
CONFIG = "- Config lines on the intent's devices that differ between the snapshots and that no rule names:"
STATUS = (
    "- Interfaces on the intent's devices whose status differs between the snapshots"
    " and that no status rule names:"
)
SHOWN = 20  # report.md lists this many unlisted devices, and this many interfaces per device


def read(intent_path: str | Path, pre_dir: str | Path, post_dir: str | Path) -> dict[str, Any]:
    """The reading of an intent file and two snapshot directories, as `reading` gives it."""
    intent = yaml.safe_load(Path(intent_path).read_text(encoding="utf-8"))
    return reading(intent, snapshot(pre_dir), snapshot(post_dir))


def snapshot(folder: str | Path) -> dict[str, Any]:
    """The five section files of a snapshot directory. A missing file reads as an empty section."""
    sections = {}
    for name in SECTIONS:
        path = Path(folder) / f"{name}.json"
        sections[name] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return sections


def reading(intent: dict[str, Any], pre: dict[str, Any], post: dict[str, Any]) -> dict[str, Any]:
    """`intent` is the intent file's mapping, as YAML loads it. Names and lines are trimmed and a
    wanted status is lowercased here, as ncv's loader does. `pre` and `post` hold the sections."""
    devices = [name.strip() for name in intent["devices"]]
    status_rules = [
        (rule["device"].strip(), rule["name"].strip(), rule["oper_status"].strip().lower())
        for rule in intent.get("interfaces") or []
        if "oper_status" in rule
    ]
    # Every interface rule checks counters except one that names oper_status and no limit.
    counters_rules = {
        (rule["device"].strip(), rule["name"].strip())
        for rule in intent.get("interfaces") or []
        if not ("oper_status" in rule and "max_in_errors" not in rule and "max_crc" not in rule)
    }
    config = intent.get("config") or {}
    named_lines: dict[str, set[str]] = {}
    for kind in ("must_include", "must_absent"):
        for rule in config.get(kind) or []:
            named_lines.setdefault(rule["device"].strip(), set()).update(
                line.strip() for line in rule["lines"]
            )
    return {
        "not_checked": _note(devices, status_rules, counters_rules, named_lines, pre, post),
        "v_oper": _v_oper(status_rules, pre, post),
    }


def _note(
    devices: list[str],
    status_rules: list[tuple[str, str, str]],
    counters_rules: set[tuple[str, str]],
    named_lines: dict[str, set[str]],
    pre: dict[str, Any],
    post: dict[str, Any],
) -> dict[str, Any]:
    in_snapshots = {name for snap in (pre, post) for section in snap.values() for name in section}
    watched = {(device, name) for device, name, _ in status_rules}
    texts = {device: (_lines(pre, device), _lines(post, device)) for device in devices}
    records = {device: (_records(pre, device), _records(post, device)) for device in devices}
    statuses = {
        device: _status_changes(
            before,
            after,
            {name for owner, name in watched if owner == device},
            {name for owner, name in counters_rules if owner == device},
        )
        for device, (before, after) in records.items()
    }
    return {
        "devices": sorted(in_snapshots - set(devices)),
        "config_lines": {
            device: _line_counts(before, after, named_lines.get(device, set()))
            for device, (before, after) in texts.items()
        },
        "interface_status": {device: listed for device, (listed, _) in statuses.items()},
        "interface_status_unreported": {device: count for device, (_, count) in statuses.items()},
        "not_compared": {"config_lines": _absent(texts), "interface_status": _absent(records)},
    }


def _absent(pairs: dict[str, tuple[Any, Any]]) -> dict[str, dict[str, bool]]:
    """For each device whose data is missing from a snapshot, whether each snapshot holds it."""
    return {
        device: {"in_pre": before is not None, "in_post": after is not None}
        for device, (before, after) in pairs.items()
        if before is None or after is None
    }


def _lines(snap: dict[str, Any], device: str) -> list[str] | None:
    node = snap["config"].get(device)
    text = node.get("running") if isinstance(node, dict) else None
    return [line.strip() for line in text.splitlines()] if isinstance(text, str) else None


def _left_out(line: str) -> bool:
    """A trimmed line the count leaves out: blank, a `!` line, or the IOS size line."""
    if not line or line.startswith("!"):
        return True
    head, tail = "Current configuration : ", " bytes"
    if not (line.startswith(head) and line.endswith(tail)) or len(line) <= len(head) + len(tail):
        return False
    return line[len(head) : -len(tail)].isdecimal()


def _line_counts(before: list[str] | None, after: list[str] | None, named: set[str]) -> dict[str, int] | None:
    if before is None or after is None:
        return None
    # A named line that appears or vanishes is the rule's to check. Any other copy is counted.
    flipped = {line for line in named if (line in before) != (line in after)}

    def tally(lines: list[str]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for line in lines:
            if not _left_out(line) and line not in flipped:
                counts[line] = counts.get(line, 0) + 1
        return counts

    old, new = tally(before), tally(after)
    return {
        "added": sum(max(count - old.get(line, 0), 0) for line, count in new.items()),
        "removed": sum(max(count - new.get(line, 0), 0) for line, count in old.items()),
    }


def _records(snap: dict[str, Any], device: str) -> dict[str, Any] | None:
    node = snap["interface"].get(device)
    records = node.get("interfaces") if isinstance(node, dict) else None
    return records if isinstance(records, dict) else None


def _word(records: dict[str, Any], name: str) -> str | None:
    """The record's status, trimmed, or None for no record, no status, or a blank one."""
    record = records.get(name)
    value = record.get("oper_status") if isinstance(record, dict) else None
    return (value.strip() or None) if isinstance(value, str) else None


def _status_changes(
    before: dict[str, Any] | None, after: dict[str, Any] | None, watched: set[str], counted: set[str]
) -> tuple[dict[str, Any] | None, int | None]:
    """The listed interfaces and the count of those with no status on either side, or (None,
    None) for a device whose records are not in both snapshots."""
    if before is None or after is None:
        return None, None
    listed, silent = {}, 0
    for name in sorted(set(before) | set(after)):
        if name in watched:
            continue
        was, now = _word(before, name), _word(after, name)
        if (was and was.lower()) != (now and now.lower()):
            listed[name] = {
                "before": was,
                "after": now,
                "in_pre": name in before,
                "in_post": name in after,
                "counters_rule": name in counted,
            }
        elif was is None:
            silent += 1
    return listed, silent


def _v_oper(
    status_rules: list[tuple[str, str, str]], pre: dict[str, Any], post: dict[str, Any]
) -> list[tuple]:
    """One (device, path, why) for each status rule whose post status is not the one it wants.
    A status that is missing, null, or blank is missing evidence. The why quotes the raw status."""
    out = []
    for device, name, wanted in status_rules:
        record = (_records(post, device) or {}).get(name)
        status = record.get("oper_status") if isinstance(record, dict) else None
        seen = status.strip().lower() if isinstance(status, str) else ""
        if seen == wanted:
            continue
        why = (
            f"{name} must be {wanted}, is {status}"
            if seen
            else f"{name}: required oper_status evidence missing"
        )
        out.append((device, f"interface.{name}.oper_status", why))
    return out


def markdown(note: dict[str, Any]) -> list[str]:
    """The report.md section for a not_checked dict, from its heading to its last line."""
    devices = note["devices"]
    lines = [HEADING, "", f"{UNLISTED} {len(devices) if devices else 'none'}"]
    lines += [f"  - {_item(device)}" for device in devices[:SHOWN]]
    if len(devices) > SHOWN:
        lines.append(f"  - and {len(devices) - SHOWN} more (all in report.json)")
    gone = note["not_compared"]["config_lines"]
    counted = [(device, counts) for device, counts in note["config_lines"].items() if counts != _NO_CHANGE]
    whole = _all_gone(list(note["config_lines"]), gone)
    if whole:
        lines.append(f"{CONFIG} not compared ({CONFIG_ALL[whole]})")
    else:
        lines.append(CONFIG if counted else f"{CONFIG} none")
        for device, counts in counted:
            said = (
                f"not compared ({CONFIG_ONE[_gone_from(gone[device])]})"
                if counts is None
                else f"{counts['added']} added, {counts['removed']} removed"
            )
            lines.append(f"  - {_item(device)}: {said}")
    gone = note["not_compared"]["interface_status"]
    silent = note["interface_status_unreported"]
    whole = _all_gone(list(note["interface_status"]), gone)
    if whole:
        lines.append(f"{STATUS} not compared ({STATUS_ALL[whole]})")
        return lines
    changed = [
        (device, changes)
        for device, changes in note["interface_status"].items()
        if changes is None or changes or silent[device]
    ]
    lines.append(STATUS if changed else f"{STATUS} none")
    for device, changes in changed:
        if changes is None:
            lines.append(f"  - {_item(device)}: not compared ({STATUS_ONE[_gone_from(gone[device])]})")
            continue
        more = f" ({silent[device]} with no status in either snapshot could not be compared)"
        lines.append(f"  - {_item(device)}: {len(changes)}{more if silent[device] else ''}")
        for name, change in list(changes.items())[:SHOWN]:
            was = _side("was", change["before"], change["in_pre"], "pre")
            now = _side("is", change["after"], change["in_post"], "post")
            mark = " (a rule checks its counters, not its status)" if change["counters_rule"] else ""
            lines.append(f"    - {_item(name)}: {was}, {now}{mark}")
        if len(changes) > SHOWN:
            lines.append(f"    - and {len(changes) - SHOWN} more (all in report.json)")
    return lines


# Why a device was not compared, by the snapshot that lacks its data: one device, and every one.
CONFIG_ONE = {
    "pre": "its running-config is not in the pre snapshot",
    "post": "its running-config is not in the post snapshot",
    "neither": "its running-config is in neither snapshot",
}
STATUS_ONE = {
    "pre": "its interface records are not in the pre snapshot",
    "post": "its interface records are not in the post snapshot",
    "neither": "its interface records are in neither snapshot",
}
CONFIG_ALL = {
    "pre": "the pre snapshot holds no running-config for any intent device",
    "post": "the post snapshot holds no running-config for any intent device",
    "neither": "neither snapshot holds a running-config for any intent device",
}
STATUS_ALL = {
    "pre": "the pre snapshot holds no interface records for any intent device",
    "post": "the post snapshot holds no interface records for any intent device",
    "neither": "neither snapshot holds interface records for any intent device",
}


def _gone_from(sides: dict[str, bool]) -> str:
    if sides["in_pre"]:
        return "post"
    return "pre" if sides["in_post"] else "neither"


def _all_gone(devices: list[str], gone: dict[str, dict[str, bool]]) -> str | None:
    """The side every intent device lacks, when the intent lists two or more and none of them
    was compared, each for the same reason. Otherwise None."""
    if len(devices) < 2 or any(device not in gone for device in devices):
        return None
    sides = {_gone_from(gone[device]) for device in devices}
    return sides.pop() if len(sides) == 1 else None


_NO_CHANGE = {"added": 0, "removed": 0}


def _side(verb: str, status: str | None, present: bool, snapshot: str) -> str:
    if not present:
        return f"{verb} not in the {snapshot} snapshot"
    if status is None:
        return f"{verb} not reported"
    return f"{verb} {_cell(status).strip() or '(blank)'}"


def v_oper_rows(v_oper: list[tuple]) -> list[str]:
    """The rows report.md's findings table gives the V_OPER findings."""
    return ["| " + " | ".join(_cell(text) for text in ("V_OPER", *row)) + " |" for row in v_oper]


# What report.md writes for a character of captured text. Control and format characters, lone
# surrogates, and the two Unicode line separators become a space. HTML's `&`, `<`, and `>` become
# entities, and Markdown's markup characters get a backslash. Quotes stay as they are.
_ENTITIES = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}
_MARKUP = "\\`*_[]|#~"


def _character(char: str) -> str:
    if unicodedata.category(char) in ("Cc", "Cf", "Cs") or char in "\u2028\u2029":
        return " "
    if char in _ENTITIES:
        return "".join("\\" + part if part in _MARKUP else part for part in _ENTITIES[char])
    return "\\" + char if char in _MARKUP else char


def _cell(text: str) -> str:
    return "".join(_character(char) for char in text)


def _item(name: str) -> str:
    """A name as it opens one list item: trimmed, `(blank name)` when nothing is left, and with a
    backslash before a leading `-` or `+`, or before the `.` or `)` of a leading number of up to
    nine digits that a space or the end follows. A `~` has its backslash already."""
    text = _cell(name).strip()
    if not text:
        return "(blank name)"
    if text[0] in "-+":
        return "\\" + text
    digits = 0
    while digits < len(text) and text[digits].isdecimal():
        digits += 1
    rest = text[digits + 1 :]
    if 1 <= digits <= 9 and text[digits : digits + 1] in (".", ")") and (not rest or rest[0].isspace()):
        return text[:digits] + "\\" + text[digits:]
    return text
