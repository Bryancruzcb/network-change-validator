from __future__ import annotations

import html
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from . import __version__
from .policy import Finding, findings_to_dicts
from .unchecked import ConfigChange, ConfigNotCompared, NotChecked

# Bump only when the JSON layout changes in a way a reader must notice. An added key is not such
# a change: a reader that does not know it can skip it.
REPORT_VERSION = 1

# The Markdown lists at most this many unlisted devices; report.json holds every one.
MAX_LISTED = 20

# A number with `.` or `)` after it opens an ordered list when it starts a list item.
_ORDERED_MARKER = re.compile(r"^(\d{1,9})([.)])(?=\s|$)")


def write_report(
    out_dir: str | Path, intent_id: str, findings: list[Finding], not_checked: NotChecked
) -> Path:
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "report_version": REPORT_VERSION,
        "ncv_version": __version__,
        "intent_id": intent_id,
        "finding_count": len(findings),
        "by_policy": _count(findings),
        "not_checked": _not_checked_json(not_checked),
        "findings": findings_to_dicts(findings),
    }
    json_path = root / "report.json"
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    md = [f"# Change validation — {_escape(intent_id)}", "", f"Findings: **{len(findings)}**", ""]
    if not findings:
        md.append("No intent violations.")
    else:
        md.append("| policy | device | path | why |")
        md.append("|---|---|---|---|")
        for f in findings:
            md.append(
                "| " + " | ".join(_escape(value) for value in (f.policy_id, f.device, f.path, f.why)) + " |"
            )
    md += ["", *_not_checked_markdown(not_checked)]
    md += ["", f"_ncv {__version__}, report format {REPORT_VERSION}._"]
    (root / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return json_path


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
    }


def _not_checked_markdown(not_checked: NotChecked) -> list[str]:
    """Each device has a sub-bullet of its own, so no name can pass for a second entry, and
    `none` comes from the data being empty, never from the text."""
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
    lines.append(heading if listed else f"{heading} none")
    lines += [f"  - {_name(entry.device)}: {_config_counts(entry)}" for entry in listed]
    return lines


def _config_counts(entry: ConfigChange | ConfigNotCompared) -> str:
    if isinstance(entry, ConfigNotCompared):
        return "not compared (its running-config is not in both snapshots)"
    return f"{entry.added} added, {entry.removed} removed"


def _name(value: str) -> str:
    """A device name as the text that opens one list item. `_escape` keeps it to one line; this
    keeps it from opening a block of its own there. Spaces around it are dropped, since four would
    start a code block. A name with nothing left reads `(blank name)`, since a bare `-` under a
    line of text is a heading underline. A leading `-`, `+`, or `~`, or a number with `.` or `)`,
    is escaped, since it would start a nested list, a rule, or a code fence."""
    text = _escape(value).strip()
    if not text:
        return "(blank name)"
    if text[0] in "-+~":
        return "\\" + text
    return _ORDERED_MARKER.sub(r"\1\\\2", text)


def _escape(value: str) -> str:
    """Text safe to place in one Markdown line or table cell: control characters, invisible
    format characters (a bidirectional override among them), the Unicode line separators, and
    lone surrogates (which UTF-8 cannot write) become spaces, HTML is escaped, and Markdown's
    markup characters are backslash-escaped."""
    text = "".join(
        " " if unicodedata.category(char) in ("Cc", "Cf", "Cs") or char in "\u2028\u2029" else char
        for char in value
    )
    text = html.escape(text)
    for char in ("\\", "`", "*", "_", "[", "]", "|", "#"):
        text = text.replace(char, "\\" + char)
    return text
