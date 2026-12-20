"""Check or rewrite every published packet summary with the tool that wrote it.

Each fixtures/lab-*/<run>-pcap directory holds a capture of the lab link, link.pcap, and
summary.txt, the tool's reading of it as the run printed it. SUMMARIES below is the one list
of those directories, each with the tool that wrote its summary: bgp_pcap.py for 2026-11-20
and link_pcap.py for 2026-11-21. After a change to either tool, run

    .venv/bin/python scripts/lab/regen_summaries.py --check

It exits 0 when every summary.txt is what its tool reads from its link.pcap today, and 1 with
one line naming each summary that is not. Without --check it rewrites only those and exits 0.
Either way it exits 2, and writes nothing, when a tool refuses a capture, when a directory in
the table has no link.pcap, or when a fixtures/lab-*/*-pcap directory that holds a link.pcap is
not in the table. It reads every capture and every summary before it writes one. The tools run
in this process, so a refusal shows on the screen and never lands in a summary.txt. A file that
cannot be read or written ends the run with exit 2 as well. A write that fails leaves the
summaries written before it as they were written.

A summary is written as UTF-8 with LF line endings and a newline after the last line, as git
holds it. A Windows checkout may write CRLF in its place, so --check also accepts a file whose
bytes are right once each CRLF becomes LF. A missing last newline, an extra blank line, or
another encoding still fails.

Standard library only, and outside ncv like the rest of scripts/lab.
Usage: regen_summaries.py [--check]
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

# The two tools sit next to this file and scripts/lab is not a package, so the script's own
# directory goes on the import path before the imports, which therefore cannot be at the top.
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import bgp_pcap  # noqa: E402
import link_pcap  # noqa: E402

ROOT = HERE.parents[1]
# Each published capture directory, from the repository root, and the tool that wrote its summary.
SUMMARIES = {
    "fixtures/lab-2026-11-20/bgp-holdtimer-pcap": "bgp_pcap.py",
    "fixtures/lab-2026-11-21/bgp-vrf-pcap": "link_pcap.py",
    "fixtures/lab-2026-11-21/ibgp-pcap": "link_pcap.py",
    "fixtures/lab-2026-11-21/ospf-deadtimer-pcap": "link_pcap.py",
}
TOOLS: dict[str, Callable[[bytes], list[str]]] = {
    "bgp_pcap.py": bgp_pcap.summarize,
    "link_pcap.py": link_pcap.summarize,
}
USAGE = "usage: regen_summaries.py [--check]"


def summary_bytes(lines: list[str]) -> bytes:
    """A summary's file contents: UTF-8, LF line endings, a newline after the last line."""
    return ("\n".join(lines) + "\n").encode("utf-8")


def is_current(on_disk: bytes | None, expected: bytes) -> bool:
    """Whether a summary file's bytes (None when there is no file) are `expected`, as written
    or as a Windows checkout writes them, with CRLF for each LF."""
    return on_disk is not None and expected in (on_disk, on_disk.replace(b"\r\n", b"\n"))


def stale(expected: Mapping[str, bytes], on_disk: Mapping[str, bytes | None]) -> list[str]:
    """The directories, in table order, whose summary.txt is not what its tool reads."""
    return [directory for directory, data in expected.items() if not is_current(on_disk[directory], data)]


def unlisted(found: Iterable[str], table: Iterable[str]) -> list[str]:
    """The capture directories found under fixtures that the table does not list, sorted."""
    return sorted(set(found) - set(table))


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def main(argv: list[str], root: Path = ROOT) -> int:
    if argv[1:] not in ([], ["--check"]):
        print(USAGE)
        return 2
    found = [
        path.parent.relative_to(root).as_posix() for path in root.glob("fixtures/lab-*/*-pcap/link.pcap")
    ]
    missing = unlisted(found, SUMMARIES)
    for directory in missing:
        print(f"regen_summaries.py: {directory} holds a link.pcap and is not in SUMMARIES")
    if missing:
        return 2
    expected = {}
    for directory, tool in SUMMARIES.items():
        pcap = root / directory / "link.pcap"
        if not pcap.is_file():
            print(f"regen_summaries.py: {directory} has no link.pcap")
            return 2
        try:
            data = pcap.read_bytes()
        except OSError as err:
            print(f"regen_summaries.py: cannot read {directory}/link.pcap: {err}")
            return 2
        try:
            expected[directory] = summary_bytes(TOOLS[tool](data))
        except ValueError as err:
            print(f"regen_summaries.py: {tool} refuses {directory}/link.pcap: {err}")
            return 2
    try:
        on_disk = {directory: _read(root / directory / "summary.txt") for directory in expected}
    except OSError as err:
        print(f"regen_summaries.py: cannot read a summary.txt: {err}")
        return 2
    differing = stale(expected, on_disk)
    if argv[1:] == ["--check"]:
        for directory in differing:
            print(f"{directory}/summary.txt is not what {SUMMARIES[directory]} reads from its link.pcap")
        if differing:
            return 1
    else:
        for directory in differing:
            try:
                (root / directory / "summary.txt").write_bytes(expected[directory])
            except OSError as err:
                print(f"regen_summaries.py: cannot write {directory}/summary.txt: {err}")
                return 2
            print(f"rewrote {directory}/summary.txt")
    if not differing:
        print(f"all {len(expected)} summaries are what their tools read from their captures")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
