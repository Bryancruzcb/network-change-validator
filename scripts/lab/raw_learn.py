"""Read one device once and keep what it answered: for each ncv feature, every command Genie sends,
the raw answer, and the data Genie made of it.

run-always-on.sh runs it before its first capture, for two reasons. `ncv snapshot` keeps nothing when
a feature fails, and on a platform ncv has not met, the answer that broke the parser is what a fix
needs. And a feature that this device cannot give would stop every capture, so the last line names
the ones ncv can capture.

Usage: raw_learn.py <testbed with one device> <new dir> <feature>[,<feature> ...]

It opens one session the way a capture does, with ncv's connect_for_capture and so with ncv's
connect guard, sends what `ncv snapshot` sends for the same features and nothing else, and reads the
running config, which every capture needs. For each feature it prints whether ncv can capture it,
with the reason when it cannot, and the line for the running config. An error from Genie or Unicon is
named by its type only, since its text can hold what the device printed. The last line is
`features: <the ones ncv can capture>`.

What is kept, for a person who fixes a parser: `<device>_<feature>.txt` holds each command under a
`=====` line with its raw answer, `<device>_<feature>.json` Genie's data, and `<device>_config.txt`
the running config. In all of them the login values of the NCV_* variables read `<hidden>`, user names
included, and what sanitize_capture.py knows as a secret is replaced. So a user name that is also an
ordinary word, such as `admin`, is hidden wherever that word stands. The files are for the gitignored
output/ folder. They are not ready to publish: a shared device's configuration can name other people.

Before anything is written, the masked text is checked for the login values. If one is left, nothing
is written at all.

Exit 0 when at least one feature and the running config can be captured. Exit 1 when not, with the
files still written; also when the device could not be reached or a login value was left, with
nothing written. Exit 2 on bad usage or when <new dir> exists. It needs pyATS and Genie, and imports
ncv. On 2026-12-23 it read its first device, a shared Catalyst 9000v switch on IOS XE. It has not run
on an NX-OS device: only on a fake one, and with Genie's own sample text behind a made-up ssh.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path
from typing import Any, NamedTuple

from ncv.live import (
    RUNNING_CONFIG_REFUSAL,
    RUNNING_CONFIG_STEP,
    ConnectGuardError,
    cause_of,
    connect_for_capture,
)
from ncv.normalize import learned_to_mapping, normalize_learn
from ncv.schema import LEARNED_FEATURES

# The scripts next to this one; scripts/lab is not a package (see cml_lab.py).
HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from keep_transcripts import LOGINS, holds_a_login, mask  # noqa: E402
from sanitize_capture import CertificateCut, sanitize  # noqa: E402

USAGE = "usage: raw_learn.py <testbed with one device> <new dir> <feature>[,<feature> ...]"
HEADER = "# What {} answered, {}. Login values and the secrets sanitize_capture.py knows are masked.\n"

Answers = tuple[tuple[str, str], ...]  # each command sent, in order, and what came back


class Heard(NamedTuple):
    """What the device answered for one feature, or for the running config."""

    name: str
    answers: Answers
    parsed: dict[str, Any] | None = None  # Genie's data; None when it has none, as for the config
    problem: str = ""  # why ncv cannot capture it, or "" when it can


def scrub(text: str, values: list[str]) -> str:
    """The text with every login value and every secret the sanitizer knows taken out."""
    try:
        return sanitize(mask(text, values))[0]
    except CertificateCut as cut:  # its message gives line numbers only
        return f"<left out: {cut}>"


def scrubbed(node: Any, values: list[str]) -> Any:
    """Genie's data with each key and each value scrubbed one by one, since JSON writes a quote or a
    backslash inside a string another way, and mask would not see the value there."""
    if isinstance(node, dict):
        return {scrub(str(key), values): scrubbed(value, values) for key, value in node.items()}
    if isinstance(node, (list, tuple, set)):
        return [scrubbed(value, values) for value in node]
    text = str(node)
    clean = scrub(text, values)
    return node if clean == text else clean


def pages(device: str, heard: Iterable[Heard], values: list[str]) -> dict[str, tuple[str, str]]:
    """File name -> (its fixed first line, its scrubbed text). The first line is this script's own and
    is kept apart, so that a password that is one of its words does not look like a leak."""
    out = {}
    for one in heard:
        text = "".join(
            f"===== {scrub(command, values)}\n{scrub(answer, values).rstrip()}\n"
            for command, answer in one.answers
        )
        out[f"{device}_{one.name}.txt"] = (HEADER.format(device, one.name), text)
        if one.parsed is not None:
            data = json.dumps(scrubbed(one.parsed, values), indent=2, default=str)
            out[f"{device}_{one.name}.json"] = ("", data + "\n")
    return out


def verdict(device: str, one: Heard) -> str:
    """The line that says whether ncv can capture this feature or the running config."""
    if one.name == "config":
        lines = sum(len(answer.splitlines()) for _, answer in one.answers)
        return f"{device} running config: " + (
            f"not read: {one.problem}" if one.problem else f"read, {lines} lines"
        )
    can = f"ncv cannot capture it: {one.problem}" if one.problem else "ncv can capture it"
    commands = f"{len(one.answers)} command{'' if len(one.answers) == 1 else 's'}"
    return f"{device} {one.name}: {can} ({commands} kept)"


def words(error: BaseException) -> list[str]:
    """The texts of an error and of the errors inside it, each as it is. str() of Unicon's error for a
    refused command writes the device's answer as Python source, where a quote or a line break looks
    another way and mask would miss a login value that holds one."""
    return [
        text
        for part in error.args
        for text in (words(part) if isinstance(part, BaseException) else [str(part)])
    ]


def record(device: Any) -> list[tuple[str, str]]:
    """Keep every command sent from now on, with its answer or the error it ended in.

    Genie sends through the connection, `device.cli`. On a connected device a wrapper put on
    `device.execute` is never called and nothing says so, so it is the connection's that is wrapped."""
    heard: list[tuple[str, str]] = []
    send = device.cli.execute

    def recorded(command: Any, *args: Any, **options: Any) -> Any:
        try:
            answer = send(command, *args, **options)
        except Exception as error:  # for a refused command it holds the device's answer
            heard.append((str(command), "\n".join([f"<{type(error).__name__}>", *words(error)])))
            raise
        heard.append((str(command), str(answer)))
        return answer

    device.cli.execute = recorded
    return heard


def learn(device: Any, name: str, feature: str, sent: list[tuple[str, str]]) -> Heard:
    sent.clear()
    parsed = None
    try:
        blob = device.learn(feature)
    except Exception as error:
        return Heard(feature, tuple(sent), problem=type(error).__name__)
    try:
        parsed = learned_to_mapping(blob)
        normalize_learn(name, feature, parsed)
    except ValueError as error:  # ncv's own reason
        return Heard(feature, tuple(sent), parsed, problem=str(error))
    except Exception as error:
        return Heard(feature, tuple(sent), parsed, problem=type(error).__name__)
    return Heard(feature, tuple(sent), parsed)


def running_config(device: Any, sent: list[tuple[str, str]]) -> Heard:
    """The running config, refused for the same reasons a capture refuses it."""
    sent.clear()
    problem = ""
    try:
        running = device.execute(RUNNING_CONFIG_STEP)
        if not isinstance(running, str) or not running.strip() or running.lstrip().startswith("%"):
            problem = RUNNING_CONFIG_REFUSAL
    except Exception as error:
        problem = type(error).__name__
    return Heard("config", tuple(sent), problem=problem)


def read_device(device: Any, name: str, features: list[str]) -> list[Heard]:
    """One session: each feature, then the running config. The session is closed on every way out."""
    try:
        connect_for_capture(device)
        sent = record(device)
        return [*(learn(device, name, feature, sent) for feature in features), running_config(device, sent)]
    finally:
        with suppress(Exception):
            device.disconnect()


def main(argv: list[str]) -> int:
    features = list(dict.fromkeys(argv[3].split(","))) if len(argv) == 4 else []
    if not features or not set(features) <= set(LEARNED_FEATURES):
        print(f"{USAGE}, from {', '.join(LEARNED_FEATURES)}", file=sys.stderr)
        return 2
    testbed, out = argv[1], Path(argv[2])
    if out.exists():
        print(f"raw_learn.py: {out} already exists", file=sys.stderr)
        return 2
    values = [os.environ[name] for name in LOGINS if os.environ.get(name)]
    try:
        from genie.testbed import load

        ((name, device),) = load(testbed).devices.items()
    except Exception as error:  # its text can hold a line of the testbed, with the login in it
        print(f"raw_learn.py: could not load {testbed}: {type(error).__name__}")
        return 1
    try:
        heard = read_device(device, name, features)
    except Exception as error:
        refusal = cause_of(error, ConnectGuardError)  # ncv's own words, never the device's
        print(f"{name}: could not connect: {refusal or type(error).__name__}")
        return 1
    for one in heard:
        print(mask(verdict(name, one), values))
    kept = pages(name, heard, values)
    leaks = [file for file, (_, text) in kept.items() if holds_a_login(text, values)]
    if leaks:
        print(f"raw_learn.py: nothing kept: a login value was still in the masked text of {', '.join(leaks)}")
        return 1
    out.mkdir(parents=True)
    for file, (header, text) in kept.items():
        (out / file).write_text(header + text, encoding="utf-8")
    working = [one.name for one in heard if not one.problem and one.name != "config"]
    print(f"features: {','.join(working)}")
    return 0 if working and not heard[-1].problem else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
