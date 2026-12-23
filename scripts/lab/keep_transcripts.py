#!/usr/bin/env python3
"""Keep masked extracts of the Unicon console transcripts one session wrote.

Unicon writes a transcript of every console connection to /tmp, which WSL empties when it
restarts, and a transcript is the only record of what a console showed at a password prompt.
run-session.sh calls this from its exit trap, so the extracts are kept after a failed run too, and
run-always-on.sh does the same for its SSH sessions, with no testbed file.

Usage: keep_transcripts.py <session start, YYYYMMDDTHHMMSS> <output dir> <transcript dir>
                           [<testbed file> ...]
with the login values in NCV_CML_USER, NCV_CML_PASS, NCV_LAB_PASS, NCV_SSH_USER, and
NCV_SSH_PASS, never as an argument, which `ps` would show. It reads the transcripts and never
changes or deletes one; it writes only into the output folder.

Which transcripts are taken. All three must hold: the stamp in its name is at or after the
session's start; Unicon spawned the console with ssh; and that ssh command holds an IPv4 address
that a testbed file names (the file is read as plain text). A name and a time are not enough,
since a test suite's mock devices write transcripts named like the lab's into the same folder.
With no testbed address known the third rule is left out, and the line this prints says so. What
the rules cannot tell: a transcript that another process wrote through ssh to a lab address while
the session ran, since nothing in a transcript names the session. The line counts the newer
transcripts that were left out and why.

What an extract holds: every marker line Unicon wrote itself, and what the console printed while
it was opened, at `enable` and `disable`, and at the two connect-time commands. What any other
command printed, a `show running-config` above all, is left out: a marker line of any other
service closes the kept part, in each form Unicon writes that line. After a password prompt every
line is `<hidden>` until one this knows comes (a device prompt, a refusal, a console-server line),
so a typed password that a device echoed is not kept, and neither is an unknown line that is no
secret. Whether anything was typed at a prompt is not shown. IOS's `% Password:  timeout expired!`
is kept. When an `expect` times out, Unicon writes a report under its marker line that quotes the
last text it sent and what the console showed; both read `<hidden>`, since the text sent can be an
answer at a password prompt.

Then every login value is masked, user names included, sanitize_capture.py's rules are applied,
and the result is checked: when a login value is still there, also when two lines hold it
together, nothing is written for the whole session, and the exit is 1. A login value that is part
of the mask itself, such as `hidden`, always ends there, which is the safe side. An extract still
holds addresses, host names, and banners, so read it before you publish it.

Exit 0 when every transcript of the session was kept, or there was none; 1 when none could be
kept or one could not be read; 2 on bad usage. An error prints its type only. Standard library
only, and outside ncv like the rest of scripts/lab.
"""

from __future__ import annotations

import os
import re
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

# The scripts next to this one; scripts/lab is not a package (see cml_lab.py).
HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from labctl import BAD_PASSWORD, DEVICE_PROMPT  # noqa: E402
from sanitize_capture import sanitize  # noqa: E402

USAGE = (
    "usage: keep_transcripts.py <session start, YYYYMMDDTHHMMSS> <output dir> <transcript dir>"
    " [<testbed file> ...]"
)
LOGINS = ("NCV_CML_USER", "NCV_CML_PASS", "NCV_LAB_PASS", "NCV_SSH_USER", "NCV_SSH_PASS")
HIDDEN = "<hidden>"
HEADER = """\
# Extract of a Unicon console transcript: the connect, Unicon's own marker lines, and the two
# connect-time commands. Device output of other commands is left out. Login values, and
# whatever follows a password prompt, are masked.
"""
# Why a newer transcript was left out, as the printed line words it.
NOT_SSH = "not spawned by ssh"
ELSEWHERE = "spawned by ssh to an address no testbed names"
UNREADABLE = "that could not be read"

_START = re.compile(r"\d{8}T\d{6}")
_NAME = re.compile(r".+-(\d{8}T\d{6})\d{3}\.log")  # Unicon's: <device>-cli-<local time with ms>.log
_ADDRESS = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?!\d|\.\d)")
_SPAWNED = "%UNICON-INFO: +++ connection to spawn: ssh "
_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # all but a tab and a line feed
_MARKER = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}: %UNICON-[A-Z]+: ")
# A service's line, after the stamp: `+++ <host> with via '<via>': <action> +++`. Unicon also
# writes it with an alias, with both, and with neither, so the host part is not read.
_SERVICE = re.compile(r"\+\+\+ [^:]*: (.*?) \+\+\+")
_CONNECTION = ("+++ connection to ", "connection to ")
# The actions whose device output is kept.
_SHOWN = (
    "enable",
    "disable",
    "executing command 'show version | include operating mode'",
    "executing command 'show install summary'",
)
_ASKED = re.compile(r"(?P<before>.*?)(?P<prompt>password[^:]*:)", re.IGNORECASE)
_TIMED_OUT = re.compile(r"% Password:\s+timeout expired!")
# ssh's own prompt, whole. In a transcript of several connects it can follow a prompt left open.
_SSH_ASKED = re.compile(r"[\w.-]+@[\w.:-]+'s password:")
# Unicon's report of an `expect` that timed out: plain lines under its marker line, ending with
# `Got`. `Command sent` quotes the last text Unicon sent, which can be an answer at a password
# prompt, and `Got` what the console showed after it.
_TIMEOUT = "Timeout occurred"
_REPORTED = re.compile(r" (Target|Command sent|Pattern|Got):")
_QUOTED = ("Command sent", "Got")
_KNOWN = re.compile(
    r"enable|Permission denied.*|Connecting to console for \S+|Connected to CML terminalserver\."
    r"|Escape character is .*"
)


def newer(name: str, began: str) -> bool:
    """Whether `name` is a transcript's and its stamp is at or after `began`."""
    named = _NAME.fullmatch(name)
    return named is not None and named[1] >= began


def addresses(text: str) -> frozenset[str]:
    return frozenset(_ADDRESS.findall(text))


def left_out(text: str, lab: frozenset[str]) -> str:
    """Why this transcript is not of a console of the lab at the addresses `lab`, or ""."""
    spawns = [line for line in text.splitlines() if _SPAWNED in line]
    if not spawns:
        return NOT_SSH
    if lab and not any(addresses(line) & lab for line in spawns):
        return ELSEWHERE
    return ""


def _is_known(line: str) -> bool:
    return any(known.fullmatch(line) for known in (DEVICE_PROMPT, _KNOWN))


def extract(text: str) -> list[str]:
    """The lines of a transcript to keep, with whatever follows a password prompt hidden. No
    login value is needed for that; mask takes those out afterwards."""
    kept: list[str] = []
    shown, asked = True, False  # whether device output is kept, and whether a prompt is unanswered
    report = False  # whether the lines are those of Unicon's timeout report
    for raw in text.splitlines():
        line = _CONTROL.sub("", _ESCAPE.sub("", raw)).rstrip()
        if not line:
            continue
        marker = _MARKER.match(line)
        if marker:
            said = line[marker.end() :]
            service = _SERVICE.fullmatch(said)
            if said.startswith(_CONNECTION):
                shown = True
            elif service:
                shown = service[1] in _SHOWN
            asked, report = False, said.startswith(_TIMEOUT)
            kept.append(line)
            continue
        if report:
            field = _REPORTED.match(line)
            report = not (field and field[1] == "Got")
            if not shown:
                continue
            if field and field[1] not in _QUOTED:
                kept.append(line)
            else:
                kept.append(f" {field[1]}: {HIDDEN}" if field else HIDDEN)
            continue
        if not shown:
            continue
        prompt, refusal = _ASKED.match(line), BAD_PASSWORD.match(line)
        if _TIMED_OUT.fullmatch(line):
            asked = False
            kept.append(line)
        elif prompt:
            # Text in front of a prompt that follows another one can be the echo of an answer.
            echo = asked and prompt["before"] and not _SSH_ASKED.fullmatch(line)
            before = f"{HIDDEN} " if echo else prompt["before"]
            asked = True
            kept.append(f"{before}{prompt['prompt']} {HIDDEN}")
        elif refusal:
            asked = False
            kept.append(refusal[0])
        elif asked and not _is_known(line):
            kept.append(HIDDEN)
        else:
            asked = False
            kept.append(line)
    return kept


def mask(text: str, values: Iterable[str]) -> str:
    """`text` with every login value replaced, the longest first, so that a value that is part of
    a longer one does not leave the rest of it."""
    for value in sorted(values, key=len, reverse=True):
        text = text.replace(value, HIDDEN)
    return text


def masked_extract(text: str, values: Iterable[str]) -> str:
    """What to keep of a transcript, without the header. Raises CertificateCut (sanitize)."""
    return sanitize(mask("".join(f"{line}\n" for line in extract(text)), values))[0]


def holds_a_login(text: str, values: Iterable[str]) -> bool:
    """Whether a login value is in the text, on one line or over several."""
    joined = text.replace("\n", "")
    return any(value in text or value in joined for value in values)


def summary(kept: int, out: str, missed: Counter[str], lab_known: bool) -> str:
    """The one line to print when nothing went wrong with the masking."""
    notes = []
    if missed:
        reasons = [f"{missed[why]} {why}" for why in (NOT_SSH, ELSEWHERE, UNREADABLE) if missed[why]]
        notes.append(f"newer ones left out: {', '.join(reasons)}")
    if kept and not lab_known:
        notes.append("no testbed address known, so every ssh transcript was taken")
    line = "no console transcript of this session to keep"
    if kept:
        line = f"kept {kept} masked console transcript{'' if kept == 1 else 's'} in {out}"
    return line + (f" ({'; '.join(notes)})" if notes else "")


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _keep(began: str, out: str, folder: str, testbeds: list[str], values: list[str]) -> int:
    """Read, mask, and check every transcript, and only then write any."""
    lab = addresses("\n".join(_read(Path(path)) or "" for path in testbeds))
    masked: dict[str, str] = {}
    missed: Counter[str] = Counter()
    for path in sorted(Path(folder).iterdir()):
        if not newer(path.name, began):
            continue
        text = _read(path)
        why = UNREADABLE if text is None else left_out(text, lab)
        if why:
            missed[why] += 1
        else:
            masked[path.name] = masked_extract(text, values)
    # The header is fixed text of this script. Checked with it, a password that is one of its
    # words would stop every session from keeping anything, with nothing wrong in the masking.
    leaks = [name for name, text in masked.items() if holds_a_login(text, values)]
    if leaks:
        print(
            "keep_transcripts.py: no transcript kept: a login value was still in the masked text of "
            + ", ".join(leaks)
        )
        return 1
    if masked:
        Path(out).mkdir(parents=True, exist_ok=True)
    for name, text in masked.items():
        kept = Path(out) / f"{name.removesuffix('.log')}.txt"
        kept.write_text(HEADER + text, encoding="utf-8", newline="\n")
    print(summary(len(masked), out, missed, bool(lab)))
    return 1 if missed[UNREADABLE] else 0


def main(argv: list[str]) -> int:
    if len(argv) < 4 or not _START.fullmatch(argv[1]):
        print(USAGE, file=sys.stderr)
        return 2
    values = [os.environ[name] for name in LOGINS if os.environ.get(name)]
    try:
        return _keep(argv[1], argv[2], argv[3], argv[4:], values)
    except Exception as err:  # its message can hold a path or a line of a transcript
        print(f"keep_transcripts.py: stopped before every transcript was kept: {type(err).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
