"""A made-up IOS console that stays as it was left between connections, as a real line does.

usage: ios_console.py STATE NAME ENABLE_PASSWORD HOLD_SECONDS

It is made up from what IOS documents and is not a capture, so it shows what labctl.py does on
such a console, not what a router does. It prints the CML console server's banner first. A
command is echoed and an answer at a password prompt is not. `enable` asks for the password; a
third wrong answer, an empty one included, prints `% Bad passwords` and gives the user prompt back.
A password prompt left alone for HOLD_SECONDS does so too, after `% Password:  timeout expired!`.

On 2026-12-22 the router R2, left at its third prompt and then connected to, gave what this console
gives there: `% Bad passwords` and its user prompt (fixtures/lab-2026-12-22/console-extracts). Its
prompt was still open after 20 s and gone after 40 s. No capture shows the `timeout expired!` line or
how long a router's prompt lasts, so those two are still made up.

STATE is a JSON file that holds, between connections, `mode` (user, enable, or password), `tries`
(the wrong answers so far), and `since` (when the prompt was printed). Without it the console
starts at its user prompt. Unicon's own mock devices start afresh on every connection, which is
why this exists. POSIX only, as Unicon is; pytest never imports it.
"""

from __future__ import annotations

import json
import os
import select
import sys
import time
import tty
from pathlib import Path


def main(state_path: str, name: str, enable_password: str, hold: float) -> None:
    path = Path(state_path)
    fresh = {"mode": "user", "tries": 0, "since": 0.0}
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else fresh

    def say(text: str) -> None:
        os.write(1, text.replace("\n", "\r\n").encode())

    def change(mode: str, tries: int = 0) -> None:
        state.update(mode=mode, tries=tries, since=time.time())
        path.write_text(json.dumps(state), encoding="utf-8")

    def prompt() -> None:
        say({"user": f"{name}>", "enable": f"{name}#", "password": "Password: "}[state["mode"]])

    def timed_out() -> bool:
        if state["mode"] != "password" or time.time() - state["since"] < hold:
            return False
        change("user")
        return True

    def answer(text: str) -> None:
        """One line typed at the console: an answer to its password prompt, or a command."""
        say("\n")
        if state["mode"] == "password":
            if text == enable_password:
                change("enable")
            elif state["tries"] == 2:
                say("% Bad passwords\n\n")
                change("user")
            else:
                change("password", state["tries"] + 1)
        elif text == "enable" and state["mode"] == "user":
            change("password")
        elif text == "disable":
            change("user")
        elif text.startswith("show install"):  # not every IOS XE has it, and Unicon asks
            say("% Invalid input detected at '^' marker.\n")
        prompt()

    if os.isatty(0):
        tty.setraw(0)
    timed_out()  # nobody was there to read the line that says so
    say(f"Connecting to console for {name}\nConnected to CML terminalserver.\nEscape character is '^]'.\n\n")
    typed = b""
    while True:
        if not select.select([0], [], [], 0.2)[0]:
            if timed_out():
                say("\n% Password:  timeout expired!\n")
                prompt()
            continue
        try:
            data = os.read(0, 256)
        except OSError:
            return
        if not data:
            return
        for key in (bytes([code]) for code in data):
            if key in (b"\x04", b"\x1d"):  # Ctrl-D and Ctrl-]: the connection closes
                return
            if key in (b"\r", b"\n"):
                timed_out()
                answer(typed.decode("utf-8", "replace"))
                typed = b""
            else:
                typed += key
                if state["mode"] != "password":
                    os.write(1, key)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]))
