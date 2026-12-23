"""Check a lab comparison's findings, their reasons, and its notes against the prediction written
before the run.

A comparison that exits 1 has found something, but not necessarily what the run predicted:
one V_ADJ in place of two, or an extra V_DRIFT, exits 1 all the same. So each run that
sources _lib.sh keeps the predicted findings of its change comparison in an expect file, one
per line as `<policy> <device> <path>`, with `#` starting a comment and blank lines ignored. A
path holds no space, so a finding at a virtual or sham link (`ospf.interfaces.<transit area>
<router id>...`) cannot be written in one. The prediction for a run's next attempt is in
scripts/lab/expect-<run>.txt; a recorded run's prediction stays as made next to its evidence
(fixtures/lab-<day>/expect-<run>.txt, in fixtures/lab-2026-11-21, fixtures/lab-2026-12-19,
and fixtures/lab-2026-12-20 so far), and the BGP VRF run, which has no OSPF finding, still
reads its recorded one. The run script checks its report against its file through _lib.sh's
expect_findings, and tests/test_lab_scripts.py reads the same file to pin the prediction on
synthetic snapshots, so the two can never drift apart.

A line whose first word is NOTE predicts one note of the report's "Not checked by this intent"
section, read from `not_checked` in report.json:

  NOTE R2 unlisted                    a device in the snapshots that the intent does not list
  NOTE R1 config +4 -0                config lines added and removed that no rule names
  NOTE R1 status Ethernet0/3 up down  a status before and after; `-` where a side reports none
  NOTE R3 unreported 5                how many interfaces report no status in either snapshot
  NOTE R3 config not-compared         its config is not in both snapshots
  NOTE R3 status not-compared         its interfaces are not in both snapshots

A file with a NOTE line predicts every note, so any other note is unexpected. A file with none
predicts findings only, and the notes are not read: the recorded files were made before notes
could be predicted. So no file can say that a report must have no note at all. A name or a status
that holds a space cannot be written, as with a path. Two lines that cannot both hold, such as two
config counts for one device, are both accepted, and no report matches such a file. Two parts of
the notes are not predicted: the mark that a counters rule names an interface, which comes from
the intent alone, and which snapshot lacks a device's data.

A finding is compared by its policy, device, and path, and its reason is not read. A line whose
first word is WHY gives the reason of one finding the same file predicts, word for word:

  WHY <policy> <device> <path> <the reason, word for word>

The reason is the finding's `why` in report.json. Runs of spaces count as one, and a reason that
holds a `#` cannot be written. A finding with no WHY line may have any reason. One that is missing
gets its own `missing:` line and none for its reason. Two WHY lines for one finding are both
accepted, and no report matches such a file.

Exit 0 when the report's (policy_id, device, path) set equals the file's and, when the file holds
NOTE lines, its set of notes does too, and each reason the file gives is the one in the report; 1
when one is not (each difference printed as a `missing:` or `unexpected:` line), and 2 on bad usage
or input that cannot be read. On a match of a file with WHY lines, a second line counts them.
Standard library only, and outside ncv like the rest of scripts/lab.

Usage:
  check_findings.py <report.json> <expected file>
  check_findings.py output/lab/ibgp-<stamp>-change/report.json scripts/lab/expect-ibgp.txt
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

USAGE = "usage: check_findings.py <report.json> <expected file>"

FINDING_LINE = "'<policy> <device> <path>'"
NOTE_LINE = "a NOTE line in a form check_findings.py lists"
WHY_LINE = "'WHY <policy> <device> <path> <the reason, word for word>' for a finding this file predicts"
MARKS = ("NOTE", "WHY")  # the first word of a line that is not a finding

Finding = tuple[str, str, str]
Line = tuple[str, ...]  # the fields of one line of an expected file; a note's first is NOTE

# A device whose config did not change has no note, so `+0 -0` could never match and is refused.
_COUNT = "(?:0|[1-9][0-9]*)"
_NOTE = re.compile(
    rf"NOTE \S+ (?:unlisted|config (?:not-compared|(?!\+0 -0$)\+{_COUNT} -{_COUNT})"
    r"|status (?:not-compared|\S+ \S+ \S+)|unreported [1-9][0-9]*)"
)


class BadLine(ValueError):
    """A line of an expected file in no form the reader knows: its number, and the form wanted
    there. The message also quotes the line; the two parts never do."""

    def __init__(self, source: str, number: int, wanted: str, line: str) -> None:
        super().__init__(f"{source}:{number}: expected {wanted}, got {line!r}")
        self.number, self.wanted = number, wanted


def read_lines(text: str, source: str) -> list[tuple[int, Line]]:
    """Each line of an expected file that predicts something: its number and its fields. A line
    that, once its comment is cut off, is neither exactly three fields, nor a note in a known form,
    nor the reason of a finding the file predicts is refused with its file and line number, so a
    typo cannot quietly turn into a prediction nobody meant."""
    lines = []
    for number, raw in enumerate(text.splitlines(), start=1):
        fields = tuple(raw.split("#", 1)[0].split())
        if not fields:
            continue
        if fields[0].upper() == "NOTE":  # `note R1 unlisted` would pass for a finding
            if not _NOTE.fullmatch(" ".join(fields)):
                raise BadLine(source, number, NOTE_LINE, raw.strip())
        elif fields[0].upper() == "WHY":
            if fields[0] != "WHY" or len(fields) < 5:
                raise BadLine(source, number, WHY_LINE, raw.strip())
        elif len(fields) != 3:
            raise BadLine(source, number, FINDING_LINE, raw.strip())
        lines.append((number, fields))
    predicted = {fields for _, fields in lines if fields[0] not in MARKS}
    for number, fields in lines:
        if fields[0] == "WHY" and fields[1:4] not in predicted:
            raise BadLine(source, number, WHY_LINE, " ".join(fields))
    return lines


def parse_expected(text: str, source: str) -> frozenset[Finding]:
    """The findings an expected file names."""
    return frozenset(fields for _, fields in read_lines(text, source) if fields[0] not in MARKS)


def parse_expected_notes(text: str, source: str) -> frozenset[Line]:
    """The notes an expected file names. None at all when it predicts findings only."""
    return frozenset(fields for _, fields in read_lines(text, source) if fields[0] == "NOTE")


def parse_expected_reasons(text: str, source: str) -> frozenset[Line]:
    """The reasons an expected file gives, each in the fields of its WHY line."""
    return frozenset(fields for _, fields in read_lines(text, source) if fields[0] == "WHY")


def report_findings(report: object, source: str) -> frozenset[Finding]:
    """The (policy_id, device, path) of every finding in an ncv report.json."""
    rows = report.get("findings") if isinstance(report, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f"{source}: not an ncv report: no findings list")
    try:
        return frozenset((row["policy_id"], row["device"], row["path"]) for row in rows)
    except (KeyError, TypeError) as error:
        raise ValueError(f"{source}: a finding lacks policy_id, device, or path") from error


def _of(kind: type, value: object) -> Any:
    """The value, when it is of the kind ncv writes there. A JSON true is not a count."""
    if type(value) is not kind:
        raise TypeError(f"expected {kind.__name__}")
    return value


def report_reasons(report: Any, source: str, findings: frozenset[Finding]) -> frozenset[Line]:
    """The reason of each of `findings` in a report that report_findings has read, in the fields a
    WHY line has."""
    try:
        return frozenset(
            ("WHY", *finding, *_of(str, row["why"]).split())
            for row in report["findings"]
            if (finding := (row["policy_id"], row["device"], row["path"])) in findings
        )
    except (KeyError, TypeError) as error:
        raise ValueError(f"{source}: a finding's why is not text") from error


def report_notes(report: object, source: str) -> frozenset[Line]:
    """Every note in an ncv report.json's `not_checked`, in the fields a NOTE line has. A device
    whose config did not change, and one with no interface left out of the count, has no note."""
    try:
        sections = _of(dict, _of(dict, report)["not_checked"])
        notes = [(_of(str, device), "unlisted") for device in _of(list, sections["devices"])]
        for device, lines in _of(dict, sections["config_lines"]).items():
            if lines is None:
                notes.append((device, "config", "not-compared"))
                continue
            added, removed = _of(int, lines["added"]), _of(int, lines["removed"])
            if added or removed:
                notes.append((device, "config", f"+{added}", f"-{removed}"))
        for device, changes in _of(dict, sections["interface_status"]).items():
            if changes is None:
                notes.append((device, "status", "not-compared"))
                continue
            for name, change in _of(dict, changes).items():
                sides = (change["before"], change["after"])
                notes.append((device, "status", name, *("-" if s is None else _of(str, s) for s in sides)))
        for device, count in _of(dict, sections["interface_status_unreported"]).items():
            if count is not None and _of(int, count):  # None when the device is not compared
                notes.append((device, "unreported", str(count)))
    except (KeyError, TypeError) as error:
        raise ValueError(f"{source}: no not_checked notes in the shape ncv writes") from error
    return frozenset(("NOTE", *note) for note in notes)


def differences(got: frozenset[Line], expected: frozenset[Line]) -> list[str]:
    """One line per finding or note predicted but not found, then one per one found but not
    predicted, each sorted; empty when the two sets are equal."""
    missing = [f"missing: {' '.join(line)}" for line in sorted(expected - got)]
    unexpected = [f"unexpected: {' '.join(line)}" for line in sorted(got - expected)]
    return missing + unexpected


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"{path}: cannot read: {error}") from error


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv if argv is None else argv
    if len(argv) != 3:
        print(USAGE, file=sys.stderr)
        return 2
    report_path, expected_path = Path(argv[1]), Path(argv[2])
    try:
        report = json.loads(_read(report_path))
        got = report_findings(report, str(report_path))
        text = _read(expected_path)
        expected = parse_expected(text, str(expected_path))
        expected_notes = parse_expected_notes(text, str(expected_path))
        got_notes = report_notes(report, str(report_path)) if expected_notes else frozenset()
        reasons = parse_expected_reasons(text, str(expected_path))
        named = frozenset(line[1:4] for line in reasons) & got  # a missing finding has its own line
        reasons = frozenset(line for line in reasons if line[1:4] in named)
        got_reasons = report_reasons(report, str(report_path), named)
    except json.JSONDecodeError as error:
        print(f"check_findings.py: {report_path}: not JSON: {error}", file=sys.stderr)
        return 2
    except ValueError as error:
        print(f"check_findings.py: {error}", file=sys.stderr)
        return 2
    lines = [
        *differences(got, expected),
        *differences(got_notes, expected_notes),
        *differences(got_reasons, reasons),
    ]
    for line in lines:
        print(line)
    found, predicted = f"{len(got)} findings", f"{len(expected)}"
    if expected_notes:
        found += f" and {len(got_notes)} note{'' if len(got_notes) == 1 else 's'}"
        predicted += f" and {len(expected_notes)}"
    if lines:
        print(f"{found} in {report_path}; {expected_path} predicts {predicted}")
        return 1
    print(f"{found}, as {expected_path} predicts")
    if reasons:
        print(f"{len(reasons)} reason{'' if len(reasons) == 1 else 's'}, word for word as predicted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
