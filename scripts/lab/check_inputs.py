"""Read a run's intent and its expect file before the run starts, so a file that cannot be read
stops a session before any login is typed.

The intent is loaded with ncv's own loader and the expect file with check_findings.py's reader:
the two readers the run uses later. Nothing else is checked: not that the two files agree, and
not that a prediction is right. It reads the two files and contacts nothing.

Exit 0 when both can be read, printing nothing. Exit 2 with one line on stderr for each file
that cannot, the intent first. Each line names the file and gives the reason, made from the
parts of the reader's error, and never quotes the file: no line of it and no value from it, since
an intent's config rule holds config lines. So a YAML error gives its line and column, a bad
expect line its line number, and a refusal of ncv's loader its field and its words but not the
value it names. Exit 2 also on bad usage, and with one line when this interpreter cannot import ncv. It
imports ncv, which no other tool in scripts/lab does, because the intent's reader is ncv's.

Usage:
  check_inputs.py <intent.yaml> <expected file>
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path

# check_findings.py sits next to this file and scripts/lab is not a package.
HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import check_findings  # noqa: E402

USAGE = "usage: check_inputs.py <intent.yaml> <expected file>"
NOT_AN_INTENT = "not an intent ncv can load"
NOT_AN_EXPECT_FILE = "not an expect file check_findings.py can read"
EXPECT_LINE = "expected '<policy> <device> <path>'"


def problem(path: str, kind: str, reason: str) -> str:
    """One line for a file that cannot be read: the file, what it is not, and why."""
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


def expect_reason(path: str, error: Exception) -> str:
    """Why check_findings.py's reader refused the expect file at path, quoting nothing of it. The
    reader names the file and the line first, then quotes the line, which is left out here."""
    reason = unreadable(error)
    if reason:
        return reason
    number = re.match(re.escape(path) + r":([0-9]+): " + re.escape(EXPECT_LINE), str(error))
    return f"line {number.group(1)}: {EXPECT_LINE}" if number else "check_findings.py's reader refused it"


def problems(
    intent_path: str, expected_path: str, load_intent: Callable[[str], object], intent_error: type[Exception]
) -> list[str]:
    """A line for each of the two files that cannot be read, the intent first. Empty when both
    can."""
    lines = []
    try:
        load_intent(intent_path)
    except Exception as error:  # whatever ncv's loader raises, the run could not read this intent
        lines.append(problem(intent_path, NOT_AN_INTENT, intent_reason(intent_path, error, intent_error)))
    try:
        check_findings.parse_expected(Path(expected_path).read_text(encoding="utf-8"), expected_path)
    except (OSError, ValueError) as error:
        lines.append(problem(expected_path, NOT_AN_EXPECT_FILE, expect_reason(expected_path, error)))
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
