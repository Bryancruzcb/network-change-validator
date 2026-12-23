"""Read a run's intent and its expect file before the run starts, so a file that cannot be read,
or a pair that does not match, stops a session before any login is typed.

The intent is loaded with ncv's own loader and the expect file with check_findings.py's reader:
the two readers the run uses later. When both can be read, each OSPF line of the expect file that
names an interface (`ospf.interfaces.<interface>.neighbors.<router id>`) must be a path that an
OSPF rule of the intent gives. So an R3 interface corrected in the intent alone is refused here, not
found by a run that ends with exit 3. Nothing else is checked: not a path in the older flat shape
(`ospf.neighbors.<router id>`), which names no interface, not the other lines, and not that a
prediction is right. It reads the two files and contacts nothing.

Exit 0 when both can be read and match, printing nothing. Exit 2 with one line on stderr for each
file that cannot be read, the intent first, or one line for a pair that does not match. Each line
names the file and gives the reason, made from the parts of the reader's error, and never quotes
the file: no line of it and no value from it, since an intent's config rule holds config lines. So a
YAML error gives its line and column, a bad or unmatched expect line its line number, and a refusal
of ncv's loader its field and its words but not the value it names. Exit 2 also on bad usage, and
with one line when this interpreter cannot import ncv. It imports ncv, which no other tool in
scripts/lab does, because the intent's reader is ncv's.

Usage:
  check_inputs.py <intent.yaml> <expected file>
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ncv.intent import Intent

# check_findings.py sits next to this file and scripts/lab is not a package.
HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import check_findings  # noqa: E402

USAGE = "usage: check_inputs.py <intent.yaml> <expected file>"
NOT_AN_INTENT = "not an intent ncv can load"
NOT_AN_EXPECT_FILE = "not an expect file check_findings.py can read"


def problem(path: str, kind: str, reason: str) -> str:
    """One line for a file the run could not use: the file, what is wrong with it, and why."""
    return f"check_inputs.py: {path}: {kind} ({reason})"


def unreadable(error: Exception) -> str | None:
    """The reason for a file that could not be read as UTF-8 text, or None for another error."""
    if isinstance(error, UnicodeDecodeError):  # a ValueError, so before the reader's own errors
        return f"not UTF-8 text: byte {error.start + 1} does not decode"
    if isinstance(error, OSError):
        return f"cannot be read: {error.strerror or type(error).__name__}"
    return None


def intent_reason(path: str, error: Exception, intent_error: type[Exception]) -> str:
    """Why ncv's loader refused the intent at path, quoting nothing of the file. An IntentError
    gives its field and its words, which hold no value from the file; its field names the file
    first, which is left out here. Any other error gives its type alone."""
    reason = unreadable(error)
    if reason:
        return reason
    if not isinstance(error, intent_error):
        return f"ncv's loader stopped with {type(error).__name__}"
    field = error.field.removeprefix(path).lstrip(".")
    return f"{field}: {error.words}" if field else error.words


def expect_reason(error: Exception) -> str:
    """Why check_findings.py's reader refused the expect file, quoting nothing of it. A BadLine gives
    the line's number and the form wanted there, which hold nothing from the file."""
    reason = unreadable(error)
    if reason:
        return reason
    if not isinstance(error, check_findings.BadLine):
        return "check_findings.py's reader refused it"
    return f"line {error.number}: expected {error.wanted}"


def unmatched_ospf_lines(intent: Intent, lines: list[tuple[int, check_findings.Line]]) -> list[int]:
    """The numbers of the expect lines whose OSPF path, keyed by interface, is not one an OSPF rule
    of the intent gives. A rule that names no interface gives `*` there, as ncv's policy does."""
    given = {
        (rule.device, f"ospf.interfaces.{rule.interface or '*'}.neighbors.{rule.neighbor}")
        for rule in intent.adjacencies
        if rule.protocol == "ospf"
    }
    return [
        number
        for number, (first, *rest) in lines
        if first not in check_findings.MARKS
        and rest[1].startswith("ospf.interfaces.")
        and tuple(rest) not in given
    ]


def problems(
    intent_path: str,
    expected_path: str,
    load_intent: Callable[[str], Intent],
    intent_error: type[Exception],
) -> list[str]:
    """A line for each of the two files that cannot be read, the intent first; when both can, a line
    for an expect file that does not match the intent. Empty when the run can use the pair."""
    lines, intent, expected = [], None, None
    try:
        intent = load_intent(intent_path)
    except Exception as error:  # whatever ncv's loader raises, the run could not read this intent
        lines.append(problem(intent_path, NOT_AN_INTENT, intent_reason(intent_path, error, intent_error)))
    try:
        expected = check_findings.read_lines(Path(expected_path).read_text(encoding="utf-8"), expected_path)
    except (OSError, ValueError) as error:
        lines.append(problem(expected_path, NOT_AN_EXPECT_FILE, expect_reason(error)))
    if intent is not None and expected is not None:
        unmatched = unmatched_ospf_lines(intent, expected)
        if unmatched:
            where = f"line{'s' if len(unmatched) > 1 else ''} {', '.join(map(str, unmatched))}"
            reason = f"no OSPF rule there gives the path at {where}"
            lines.append(problem(expected_path, f"does not match {intent_path}", reason))
    return lines


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        from ncv.intent import IntentError, load_intent
    except ImportError as error:
        print(
            f"check_inputs.py: this interpreter cannot import ncv ({' '.join(str(error).split())})",
            file=sys.stderr,
        )
        return 2
    lines = problems(argv[1], argv[2], load_intent, IntentError)
    for line in lines:
        print(line, file=sys.stderr)
    return 2 if lines else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
