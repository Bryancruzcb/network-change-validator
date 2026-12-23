"""Run `ncv diff` on every change folder a pull request adds or edits.

A change folder is `changes/<name>`, holding `intent.yaml`, `pre/`, and `post/`. The change-check
workflow (.github/workflows/change-check.yml) runs this on GitHub's merge commit for a pull
request. It reads saved files only and contacts no device.

The run must be one a `pull_request` event started, and the checkout's HEAD must be that merge
commit, with both parents fetched. What the pull request changes is the difference between the
first parent, the branch it merges into, and HEAD. Each folder's verdict goes to stdout, one line
each, and the verdicts and ncv's reports are added to the summary file as Markdown.

Folder names and file contents come from the pull request, so they are untrusted. No name reaches
a shell. A symbolic link anywhere in a folder is refused, so nothing outside the folder is read.

Exit 0 when every folder gave no finding, or there was none to check. Exit 1 when ncv found a
broken rule. Exit 2 when a folder could not be checked, also when another one broke a rule, and
when this script cannot tell what the pull request changes or cannot write the summary.

Usage:
  check_changes.py <checkout> <summary file> <event name>

The event name is GitHub's `GITHUB_EVENT_NAME`. To try the script by hand on a merge commit, give
`pull_request`.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import os
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from ncv.cli import main as ncv_main

# The report's own writer of a value as a code span, so a name from the pull request is written
# one way in the whole summary.
from ncv.report import _code

USAGE = "usage: check_changes.py <checkout> <summary file> <event name>"
EVENT = "pull_request"
CHANGES = "changes"
# On any other event the checkout is a branch's last commit. When that commit is a merge, it would
# read as a pull request's merge commit, and the check would pass or fail the wrong change.
NOT_A_PULL_REQUEST = "this check runs for the pull_request event only, and this run's event is"
NOT_A_MERGE = (
    "HEAD is not a merge commit with two parents. This check needs GitHub's merge commit for a "
    "pull request, checked out with fetch-depth 2."
)
TOO_LONG = (
    "# Change check\n\nThe results are too long for this page. The job log has a line for each folder.\n"
)
# GitHub drops a step's whole summary when it is over 1 MiB (1,048,576 bytes).
SUMMARY_LIMIT = 1_000_000
WHY_LIMIT = 500


@dataclass(frozen=True)
class Checked:
    """A folder ncv compared: how many findings it gave, and its report.md."""

    folder: str
    findings: int
    report: str


@dataclass(frozen=True)
class NotRead:
    """A folder ncv could not compare, and why."""

    folder: str
    why: str


Result = Checked | NotRead


def touched(paths: Iterable[str]) -> list[str]:
    """`changes/<name>` for each changed path under `changes/`, once each, in the order given.
    Whether it is a folder is for `check` to see: a file such as changes/README.md is named here
    too. Git refuses to check out a path that holds `..`, and so does this."""
    split = [path.split("/") for path in paths]
    if any(".." in parts for parts in split):
        raise ValueError("a changed path holds '..'")
    return list(dict.fromkeys("/".join(parts[:2]) for parts in split if parts[0] == CHANGES))


def exit_code(results: Sequence[Result]) -> int:
    if any(isinstance(result, NotRead) for result in results):
        return 2
    return 1 if any(result.findings for result in results) else 0


def verdict(result: Result) -> str:
    if isinstance(result, NotRead):
        return "could not be checked"
    if result.findings:
        return f"failed, {result.findings} finding{'' if result.findings == 1 else 's'}"
    return "passed"


def log_text(value: str) -> str:
    """Untrusted text for the job log: a JSON string, so one ASCII line in quotes, with each `#`
    escaped too. The runner takes `##[command]` anywhere in a line, and `::command::` at the start
    of one, as an instruction to itself."""
    return json.dumps(value).replace("#", "\\u0023")


def log_lines(results: Sequence[Result]) -> list[str]:
    """A line for each folder. Each starts with this script's own words."""
    if not results:
        return ["nothing to check: the pull request adds or edits no change folder"]
    return [
        f"{verdict(result)}: {log_text(result.folder)}"
        + (f": {log_text(result.why)}" if isinstance(result, NotRead) else "")
        for result in results
    ]


def summary(results: Sequence[Result]) -> str:
    """The run's summary: a verdict for each folder, then each report as ncv wrote it. Names and
    reasons are code spans, as every value in a report is, so none can end the Markdown it sits
    in. A report that would take the summary past SUMMARY_LIMIT is left out, and says so. A
    summary that is still past it, as with thousands of folders, is one line that points at the
    job log."""
    if not results:
        return (
            "# Change check\n\nNothing to check: this pull request adds or edits no change folder "
            f"(`{CHANGES}/<name>`).\n"
        )
    text = "# Change check\n\nncv compared the saved snapshots in each folder with its intent. "
    text += "It contacted no device.\n\n"
    for result in results:
        why = f": {_code(result.why, blank='(no reason given)')}" if isinstance(result, NotRead) else ""
        text += f"- {_code(result.folder, blank='(blank name)')}: {verdict(result)}{why}\n"
    size = len(text.encode())
    for result in results:
        if isinstance(result, NotRead):
            continue
        heading = f"\n## {_code(result.folder, blank='(blank name)')}\n\n"
        section = heading + result.report
        if size + len(section.encode()) > SUMMARY_LIMIT:
            section = (
                f"{heading}The report is too long for this page. Run `ncv diff` on the folder to read it.\n"
            )
        text += section
        size += len(section.encode())
    return text if size <= SUMMARY_LIMIT else TOO_LONG


def _git(checkout: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(checkout), *args], check=True, stdout=subprocess.PIPE).stdout


def changed_paths(checkout: Path) -> list[str]:
    """Every path that differs between the merge commit's first parent and the merge commit. A
    renamed file gives its old and its new path. `-z` gives each name as it is, unquoted."""
    head = _git(checkout, "rev-list", "--parents", "--max-count=1", "HEAD").split()
    if len(head) != 3:  # the commit and its parents
        raise ValueError(NOT_A_MERGE)
    names = _git(checkout, "diff-tree", "-r", "-z", "--name-only", "HEAD^1", "HEAD").split(b"\0")
    return [os.fsdecode(name) for name in names if name]


def first_link(checkout: Path, folder: str) -> str | None:
    """The first symbolic link found on the way to the folder or in it, or None."""
    top = checkout / folder
    inside = (Path(here, name) for here, dirs, files in os.walk(top) for name in (*dirs, *files))
    for path in itertools.chain((checkout / CHANGES, top), inside):
        if path.is_symlink():
            return path.relative_to(checkout).as_posix()
    return None


def check(checkout: Path, folder: str) -> Result | None:
    """What `ncv diff` says of one folder, or None when there is no change folder of that name: the
    pull request removed it, the name is a file's, or it is `changes` itself. A pull request that
    turns a plain file named `changes` into the folder changes that name too, and each folder in it
    has paths of its own."""
    top = checkout / folder
    if folder == CHANGES and not top.is_symlink():
        return None
    link = first_link(checkout, folder)
    if link is not None:
        return NotRead(folder, f"{link} is a symbolic link, and this check follows none")
    if not top.is_dir():
        return None
    said = io.StringIO()
    with TemporaryDirectory() as out:
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(said):
                code = ncv_main(
                    ["diff", str(top / "pre"), str(top / "post")]
                    + ["--intent", str(top / "intent.yaml"), "--report", out]
                )
        except Exception as error:  # an error ncv does not expect is not a broken rule
            return NotRead(folder, f"ncv stopped with {type(error).__name__}")
        if code in (0, 1):
            findings = json.loads(Path(out, "report.json").read_text(encoding="utf-8"))["finding_count"]
            return Checked(folder, findings, Path(out, "report.md").read_text(encoding="utf-8"))
    why = said.getvalue().strip().removeprefix("ncv: error: ")
    here = str(checkout) + os.sep
    for shown in (here, repr(here)[1:-1]):  # an OSError shows its path as repr does: `\\` on Windows
        why = why.replace(shown, "")
    return NotRead(folder, why if len(why) <= WHY_LIMIT else why[:WHY_LIMIT] + " ...")


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(USAGE, file=sys.stderr)
        return 2
    if argv[3] != EVENT:
        print(f"{NOT_A_PULL_REQUEST} {log_text(argv[3])}")
        return 2
    checkout = Path(argv[1]).resolve()
    try:
        folders = touched(changed_paths(checkout))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"cannot tell what the pull request changes: {log_text(str(error))}")
        return 2
    results = [result for folder in folders if (result := check(checkout, folder)) is not None]
    for line in log_lines(results):
        print(line)
    try:
        with open(argv[2], "a", encoding="utf-8") as handle:
            handle.write(summary(results))
    except OSError as error:  # a traceback would exit 1, the code for a broken rule
        print(f"cannot write the summary: {log_text(str(error))}")
        return 2
    return exit_code(results)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
