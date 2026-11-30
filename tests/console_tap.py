"""Run a command on a pseudo-terminal and log every byte typed at it.

usage: console_tap.py LOG COMMAND [ARGUMENT ...]

tests/test_live_unicon.py wraps Unicon's mock devices in this, so that the log is what reached
the device, read from the wire and not from Unicon's own account of what it sent. POSIX only, as
Unicon is; pytest never imports it.
"""

from __future__ import annotations

import os
import pty
import sys


def main(log_path: str, command: list[str]) -> None:
    with open(log_path, "ab", buffering=0) as log:

        def typed(descriptor: int) -> bytes:
            data = os.read(descriptor, 1024)
            log.write(data)
            return data

        pty.spawn(command, stdin_read=typed)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
