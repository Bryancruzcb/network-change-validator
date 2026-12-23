"""A made-up `ssh` that ends at a made-up device, for tests/test_always_on.py.

usage: ssh_device.py DEVICE.json LOG [ssh's own arguments ...]

DEVICE.json holds `password`, `prompt`, and `answers` (a command to the text it prints), and may
hold `refuses`, a line ssh prints before it gives up without a login. Any other command gets NX-OS's
line for one it does not know. The arguments and each command typed go to LOG, one JSON line each,
and never what was typed at the password prompt. It is a stand-in, so a test with it shows what the
tools do and not what a sandbox does. POSIX only, as Unicon is; pytest never imports it.
"""

from __future__ import annotations

import json
import os
import sys
import tty
from pathlib import Path


def main(device_path: str, log_path: str, arguments: list[str]) -> int:
    device = json.loads(Path(device_path).read_text(encoding="utf-8"))

    def note(kind: str, value) -> None:
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(json.dumps([kind, value]) + "\n")

    def say(text: str) -> None:
        data = text.replace("\n", "\r\n").encode()
        while data:
            data = data[os.write(1, data) :]

    def line(echo: bool) -> str:
        typed = b""
        while (key := os.read(0, 1)) not in (b"\r", b"\n", b""):
            typed += key
            if echo:
                os.write(1, key)
        say("\n")
        return typed.decode()

    note("ssh", arguments)
    if "refuses" in device:
        say(device["refuses"] + "\n")
        return 255
    if os.isatty(0):
        tty.setraw(0)
    say("Password: ")
    if line(echo=False) != device["password"]:
        say("Permission denied, please try again.\n")
        return 255
    say(device["prompt"])
    while True:
        command = line(echo=True).strip()
        if command:
            note("typed", command)
        if command in ("exit", "logout"):
            return 0
        if command:
            unknown = "% Invalid command at '^' marker."
            say(device["answers"].get(command, unknown).strip("\n") + "\n")
        say(device["prompt"])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2], sys.argv[3:]))
