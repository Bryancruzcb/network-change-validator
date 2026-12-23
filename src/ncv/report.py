from __future__ import annotations

import contextlib
import html
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

from . import __version__
from .policy import Finding, Part, Words, findings_to_dicts
from .unchecked import (
    ConfigChange,
    ConfigNotCompared,
    InterfaceChanges,
    InterfacesNotCompared,
    Missing,
    NotChecked,
    StatusChange,
    Unreported,
)

# Bump only when the JSON layout changes in a way a reader must notice. An added key is not such
# a change: a reader that does not know it can skip it.
REPORT_VERSION = 1

# The Markdown lists at most this many unlisted devices, and this many interfaces per device;
# report.json holds every one.
MAX_LISTED = 20

# One intent device's entry in each of the two per-device notes.
_ConfigEntry = ConfigChange | ConfigNotCompared
_InterfaceEntry = InterfaceChanges | InterfacesNotCompared

# The longest run of backticks a code span holds. GitHub reads no run of more than 80 backticks as
# the fence of a code span, and a fence is one backtick longer than the longest run in the value, so
# a value holding a run of 80 or more would break out of its code span there. markdown-it-py reads
# any length, so no test that parses can see this. A longer run is written in an HTML <code> element
# instead, each backtick as an entity: see `_code_piece`.
MAX_BACKTICK_RUN = 32
_LONG_RUN = re.compile("(`{" + str(MAX_BACKTICK_RUN + 1) + ",})")  # a group, so `split` keeps the runs
_RUN = re.compile("`+")

# A value made only of these characters reads its placeholder. They are white space, the characters
# with Unicode's property Default_Ignorable_Code_Point, which a program that does not support them
# shows as nothing, and U+2800, the Braille pattern with no dots. The property's format characters
# are spaces by the time this is used (see `_one_line`), so the ranges leave out those that stand
# apart. They are written out because `unicodedata` does not give the property. This is not every
# character that can look blank: a combining mark alone, a private use character, and U+1D159, the
# null notehead, are left out, because some fonts draw them.
_SHOWS_NOTHING = re.compile(
    "[\\s\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2065\u2800\u3164\ufe00-\ufe0f\uffa0\ufff0-\ufff8"
    "\U000e0000-\U000e0fff]*"
)

# What gets a backslash in ncv's own words. A `_` between two ASCII letters or digits, as in
# `oper_status`, cannot open or close emphasis, so it gets none. At either end of the text it does:
# a code span can stand there.
_MARKUP = re.compile(r"[\\`*\[\]|#~]|(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])")

# What a device not compared reads, by the snapshot that lacks its data: on the device's own line,
# and on the note's one line when every intent device, two or more, lacks it from the same one.
_CONFIG_GONE = {
    Missing.PRE: "its running-config is not in the pre snapshot",
    Missing.POST: "its running-config is not in the post snapshot",
    Missing.BOTH: "its running-config is in neither snapshot",
}
_STATUS_GONE = {
    Missing.PRE: "its interface records are not in the pre snapshot",
    Missing.POST: "its interface records are not in the post snapshot",
    Missing.BOTH: "its interface records are in neither snapshot",
}
_CONFIG_ALL_GONE = {
    Missing.PRE: "the pre snapshot holds no running-config for any intent device",
    Missing.POST: "the post snapshot holds no running-config for any intent device",
    Missing.BOTH: "neither snapshot holds a running-config for any intent device",
}
_STATUS_ALL_GONE = {
    Missing.PRE: "the pre snapshot holds no interface records for any intent device",
    Missing.POST: "the post snapshot holds no interface records for any intent device",
    Missing.BOTH: "neither snapshot holds interface records for any intent device",
}
# After a listed interface whose counters an interface rule checks: that rule is the one to extend.
_COUNTERS_MARK = " (a rule checks its counters, not its status)"


def write_report(
    out_dir: str | Path, intent_id: str, findings: list[Finding], not_checked: NotChecked
) -> Path:
    """Write report.json and report.md into out_dir, and return the path of report.json.

    Both texts are built first, before the directory is made. Each is written to a temporary
    file beside its report (`report.json.tmp` and `report.md.tmp`). The previous report.md is
    then read, and report.md and report.json are renamed into place, in that order. A run that
    fails before the first rename leaves the previous pair as it was, and so does one that
    cannot read the previous report.md. If the second rename fails, the previous report.md is
    put back before that error is raised: its bytes go to the temporary file, which is renamed
    into place, so it comes back as a new plain file even where it was a symbolic link. With
    no previous report.md, the new one is removed. A report.md that is a symbolic link to a
    file that is not there counts as none, so that link is not put back. If putting it back
    fails too, the new report.md stays beside the previous report.json. So it does when the run
    is killed or interrupted between the two renames. No report is ever left empty or cut
    short. The temporary files are removed when the run ends, by an error or not. A run that is
    killed can leave one, and the next run removes it. A rename replaces a report that is a
    symbolic link with a plain file, and leaves the file the link points to as it was.
    """
    report_json, report_md = report_texts(intent_id, findings, not_checked)
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    json_path, md_path = root / "report.json", root / "report.md"
    json_temp, md_temp = root / "report.json.tmp", root / "report.md.tmp"
    try:
        _write_new(json_temp, report_json)
        _write_new(md_temp, report_md)
        previous_md = _bytes_or_none(md_path)
        # report.md first, so a new report.json means the whole pair is new.
        os.replace(md_temp, md_path)
        try:
            os.replace(json_temp, json_path)
        except OSError:
            # report.json was not replaced, so the new report.md must not stay beside it. Only a
            # file error is put back: Ctrl-C can come just after this rename has returned, and a
            # put-back then would leave the previous report.md beside the new report.json.
            with contextlib.suppress(OSError):  # the rename's error is the one to report
                _put_back(md_path, md_temp, previous_md)
            raise
    finally:
        for temp in (json_temp, md_temp):
            with contextlib.suppress(OSError):  # the error that ended the run is the one to report
                temp.unlink(missing_ok=True)
    return json_path


def _bytes_or_none(path: Path) -> bytes | None:
    """The bytes of a file, or None when there is no such file. Any other error is raised."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _put_back(md_path: Path, md_temp: Path, previous: bytes | None) -> None:
    """Undo the first rename. With no previous report.md, the new one is removed. Otherwise the
    previous bytes are written to a temporary file this call makes and renamed into place, so
    report.md is never left cut short and never written through a symbolic link."""
    if previous is None:
        md_path.unlink(missing_ok=True)
        return
    md_temp.unlink(missing_ok=True)
    with md_temp.open("xb") as handle:
        handle.write(previous)
    os.replace(md_temp, md_path)


def _write_new(path: Path, text: str) -> None:
    """Write text to a file this call makes, with the line ends `Path.write_text` gives. What sits
    under the name is removed first: a file a killed run left, or a symbolic link, which is
    removed and never written through. Making the file fails if something took the name since."""
    path.unlink(missing_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(text)


def report_texts(intent_id: str, findings: list[Finding], not_checked: NotChecked) -> tuple[str, str]:
    """The text of report.json and the text of report.md, in that order, each ending in a newline."""
    payload: dict[str, Any] = {
        "report_version": REPORT_VERSION,
        "ncv_version": __version__,
        "intent_id": intent_id,
        "finding_count": len(findings),
        "by_policy": _count(findings),
        "not_checked": _not_checked_json(not_checked),
        "findings": findings_to_dicts(findings),
    }
    title = _code(intent_id, blank="(blank)")
    md = [f"# Change validation — {title}", "", f"Findings: **{len(findings)}**", ""]
    if not findings:
        md.append("No intent violations.")
    else:
        md.append("| policy | device | path | why |")
        md.append("|---|---|---|---|")
        md += [_row(f) for f in findings]
    md += ["", *_not_checked_markdown(not_checked)]
    md += ["", f"_ncv {__version__}, report format {REPORT_VERSION}._"]
    return json.dumps(payload, indent=2) + "\n", "\n".join(md) + "\n"


def _row(f: Finding) -> str:
    """A finding's row. The policy id and the device are code, and the path and the reason are
    each written part by part."""
    cells = (
        _code(f.policy_id, blank="(blank)", cell=True),
        _code(f.device, blank="(blank name)", cell=True),
        _cell(f.path_parts),
        _cell(f.why_parts),
    )
    return "| " + " | ".join(cells) + " |"


def _cell(parts: tuple[Part, ...]) -> str:
    """A path or a reason in a table cell: ncv's own words as text, each value it read as code."""
    return "".join(
        _escape(part.text) if isinstance(part, Words) else _code(part, blank="(blank)", cell=True)
        for part in parts
    )


def finding_identity(finding: dict[str, Any]) -> tuple[str, str, str]:
    """Device, evidence path, and reason (`why` in the report)."""
    return (finding["device"], finding["path"], finding["why"])


def _count(findings: list[Finding]) -> dict[str, int]:
    out: dict[str, int] = {}
    for f in findings:
        out[f.policy_id] = out.get(f.policy_id, 0) + 1
    return out


def _not_checked_json(not_checked: NotChecked) -> dict[str, Any]:
    return {
        "devices": list(not_checked.devices),
        "config_lines": {
            entry.device: (
                {"added": entry.added, "removed": entry.removed} if isinstance(entry, ConfigChange) else None
            )
            for entry in not_checked.config
        },
        "interface_status": {
            entry.device: (
                {change.interface: _status_json(change) for change in entry.changes}
                if isinstance(entry, InterfaceChanges)
                else None
            )
            for entry in not_checked.interfaces
        },
        "interface_status_unreported": {
            entry.device: entry.unreported if isinstance(entry, InterfaceChanges) else None
            for entry in not_checked.interfaces
        },
        "not_compared": {
            "config_lines": _sides(not_checked.config),
            "interface_status": _sides(not_checked.interfaces),
        },
    }


def _status_json(change: StatusChange) -> dict[str, Any]:
    return {
        "before": change.before if isinstance(change.before, str) else None,
        "after": change.after if isinstance(change.after, str) else None,
        "in_pre": change.before is not Unreported.NO_RECORD,
        "in_post": change.after is not Unreported.NO_RECORD,
        "counters_rule": change.counters_rule,
    }


def _sides(
    entries: tuple[_ConfigEntry, ...] | tuple[_InterfaceEntry, ...],
) -> dict[str, dict[str, bool]]:
    """For each device not compared, whether each snapshot holds its data."""
    return {
        entry.device: {"in_pre": entry.missing is Missing.POST, "in_post": entry.missing is Missing.PRE}
        for entry in entries
        if isinstance(entry, (ConfigNotCompared, InterfacesNotCompared))
    }


def _every_device_missing(
    entries: tuple[_ConfigEntry, ...] | tuple[_InterfaceEntry, ...],
) -> Missing | None:
    """The snapshot every intent device lacks the data from, when the intent lists two or more
    and none of them was compared, each for the same reason. Otherwise None. With one device, its
    own line keeps its name; with none, `all` would be true of nothing."""
    sides = {
        entry.missing if isinstance(entry, (ConfigNotCompared, InterfacesNotCompared)) else None
        for entry in entries
    }
    return sides.pop() if len(entries) >= 2 and len(sides) == 1 else None


def _not_checked_markdown(not_checked: NotChecked) -> list[str]:
    """Each device and each interface has a sub-bullet of its own, so no name can pass for a
    second entry, and `none` comes from the data being empty, never from the text."""
    devices = not_checked.devices
    lines = [
        "Not checked by this intent (not findings, and not a complete list):",
        "",
        f"- Devices in the snapshots that the intent does not list: {len(devices) if devices else 'none'}",
        *(f"  - {_name(name)}" for name in devices[:MAX_LISTED]),
    ]
    if len(devices) > MAX_LISTED:
        lines.append(f"  - and {len(devices) - MAX_LISTED} more (all in report.json)")
    listed = [
        entry
        for entry in not_checked.config
        if isinstance(entry, ConfigNotCompared) or entry.added or entry.removed
    ]
    # "On the intent's devices": an unlisted device's config is not counted, so without those
    # words `none` could be false.
    heading = (
        "- Config lines on the intent's devices that differ between the snapshots and that no rule names:"
    )
    missing = _every_device_missing(not_checked.config)
    if missing is not None:
        lines.append(f"{heading} not compared ({_CONFIG_ALL_GONE[missing]})")
    else:
        lines.append(heading if listed else f"{heading} none")
        lines += [f"  - {_name(entry.device)}: {_config_counts(entry)}" for entry in listed]
    return lines + _status_markdown(not_checked.interfaces)


def _config_counts(entry: ConfigChange | ConfigNotCompared) -> str:
    if isinstance(entry, ConfigNotCompared):
        return f"not compared ({_CONFIG_GONE[entry.missing]})"
    return f"{entry.added} added, {entry.removed} removed"


def _status_markdown(interfaces: tuple[InterfaceChanges | InterfacesNotCompared, ...]) -> list[str]:
    """A device is listed when it was not compared, when its status changes are listed, or when
    some of its interfaces report no status in either snapshot."""
    heading = (
        "- Interfaces on the intent's devices whose status differs between the snapshots"
        " and that no status rule names:"
    )
    missing = _every_device_missing(interfaces)
    if missing is not None:
        return [f"{heading} not compared ({_STATUS_ALL_GONE[missing]})"]
    listed = [
        entry
        for entry in interfaces
        if isinstance(entry, InterfacesNotCompared) or entry.changes or entry.unreported
    ]
    lines = [heading if listed else f"{heading} none"]
    for entry in listed:
        if isinstance(entry, InterfacesNotCompared):
            lines.append(f"  - {_name(entry.device)}: not compared ({_STATUS_GONE[entry.missing]})")
            continue
        unreported = (
            f" ({entry.unreported} with no status in either snapshot could not be compared)"
            if entry.unreported
            else ""
        )
        lines.append(f"  - {_name(entry.device)}: {len(entry.changes)}{unreported}")
        lines += [
            f"    - {_name(change.interface)}: {_side('was', change.before, 'pre')}, "
            f"{_side('is', change.after, 'post')}{_COUNTERS_MARK if change.counters_rule else ''}"
            for change in entry.changes[:MAX_LISTED]
        ]
        if len(entry.changes) > MAX_LISTED:
            lines.append(f"    - and {len(entry.changes) - MAX_LISTED} more (all in report.json)")
    return lines


def _side(verb: str, status: str | Unreported, snapshot: str) -> str:
    if status is Unreported.NO_RECORD:
        return f"{verb} not in the {snapshot} snapshot"
    if status is Unreported.NO_STATUS:
        return f"{verb} not reported"
    # A status with nothing visible reads (blank), so the line never reads "was , is down".
    return f"{verb} {_code(status, blank='(blank)')}"


def _name(value: str) -> str:
    """A device or interface name in a note: as `_code` writes it, or `(blank name)`."""
    return _code(value, blank="(blank name)")


def _code(value: str, *, blank: str, cell: bool = False) -> str:
    """A value ncv read, written as code, so nothing it holds is read as markup: not a mention, a
    link, a heading, or a list. It is kept to one line, and spaces around it are dropped. A value
    with nothing to show reads `blank`, as text. Any other is one code span, unless it holds a run of
    more than MAX_BACKTICK_RUN backticks: then each such run is an HTML <code> element, and the text
    between them stays in code spans. The pieces touch, so together they read as the value."""
    text = _one_line(value).strip()
    if _SHOWS_NOTHING.fullmatch(text):
        return blank
    return "".join(_code_piece(piece, cell) for piece in _LONG_RUN.split(text) if piece)


def _code_piece(piece: str, cell: bool) -> str:
    """One long run of backticks as an HTML element, or the text beside one as a Markdown code span.
    The fence is one backtick longer than the longest run inside. A space pads each side when the
    piece starts or ends with a backtick or a space, since Markdown drops one space from each end of
    a code span that holds more than spaces. A space there is U+0020 alone, so a piece of other white
    space between two spaces is padded too. In a table cell each `|` gets a backslash, since a table
    splits its cells before it reads code spans. No other escape is needed: a code span reads
    backslashes and entities as they are."""
    if _LONG_RUN.fullmatch(piece):
        return f"<code>{'&#96;' * len(piece)}</code>"
    fence = "`" * (max((len(run) for run in _RUN.findall(piece)), default=0) + 1)
    pad = " " if piece.strip(" ") and (piece[0] in "` " or piece[-1] in "` ") else ""
    body = piece.replace("|", "\\|") if cell else piece
    return fence + pad + body + pad + fence


def _one_line(value: str) -> str:
    """Control characters, invisible format characters (a bidirectional override among them), the
    Unicode line separators, and lone surrogates (which UTF-8 cannot write) become spaces."""
    return "".join(
        " " if unicodedata.category(char) in ("Cc", "Cf", "Cs") or char in "\u2028\u2029" else char
        for char in value
    )


def _escape(value: str) -> str:
    """ncv's own words, safe to place in one Markdown line or table cell: kept to one line as
    `_one_line` does, `&`, `<`, and `>` become HTML entities, and Markdown's markup characters,
    `~` among them, are backslash-escaped where they could be read as markup (see `_MARKUP`). Quotes
    stay as typed: neither needs an escape in Markdown text or a table cell, and an entity for one
    would have its `#` escaped and show as text. A value ncv read goes through `_code` instead."""
    return _MARKUP.sub(r"\\\g<0>", html.escape(_one_line(value), quote=False))
