from __future__ import annotations

import json
import re
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any

from .normalize import learned_to_mapping, normalize_learn
from .schema import LEARNED_FEATURES
from .snapshot import capture_times, snapshot_destination, utc_now, write_sections

FEATURES = LEARNED_FEATURES
# The prompts of a device that has no configuration yet: NX-OS's POAP, secure-password and
# admin-password questions, and the setup dialog of IOS and IOS XE with its management-setup,
# enable-secret and closing selection questions.
FIRST_BOOT_DIALOG = (
    r"Abort( Power On)? Auto Provisioning|Do you want to enforce secure password standard|"
    r"(Enter|Confirm) the password for|(initial|basic) configuration dialog|basic management setup|"
    r"(Enter|Confirm) enable secret|Enter your (encryption )?selection"
)
FIRST_BOOT_REFUSAL = "device is at a first-boot setup dialog; ncv will not answer it"
LOADER_REFUSAL = "device is at a loader prompt (loader >); ncv will not boot it"
ROMMON_REFUSAL = "device is at a ROMMON prompt (rommon >, grub> or switch:); ncv will not boot it"
BOOT_MODE_REFUSAL = "device is at a boot-mode prompt (switch(boot)#); ncv will not load NX-OS from it"
ADMIN_VDC_REFUSAL = 'device is at the question "Do you want to enable admin vdc"; ncv will not answer it'
SNMP_PORT_REFUSAL = 'device is at the question "Enable the SNMP port?"; ncv will not answer it'
DEFAULT_VDC_REFUSAL = 'device is at the question "Boot up system with default vdc"; ncv will not answer it'
NEW_PASSWORD_REFUSAL = (
    "device is at a new-password prompt (Enter new password or Confirm password); ncv will not set a password"
)
TCL_CONTINUATION_REFUSAL = "device is at a Tcl shell continuation prompt (+>); ncv will not type into it"
# Where the Tcl continuation prompt starts: at the start of the output or of a line, or right
# after a terminal escape sequence, which Unicon's mock devices print before a prompt.
_PROMPT_START = r"(?:^|[\r\n]|\x1b\[[?\d;]*[A-Za-z])[ \t]*"
# Unicon's login and password statements, `^.*([Uu]sername|(?<!Last )[Ll]ogin): ?$` and
# `^.*[Pp]assword( for )?(\S+)?: ?$`, as lookahead bodies. Unicon answers them with the login
# before its state machine looks at the output.
_UNICON_LOGIN_PROMPT = r"[\s\S]*([Uu]sername|(?<!Last )[Ll]ogin): ?$"
_UNICON_PASSWORD_PROMPT = r"[\s\S]*[Pp]assword( for )?(\S+)?: ?$"
# How Unicon 26.8 matches a dialog's or a state's pattern, the guard's rows included, from its
# own docstring and probes of its matcher. Only the last 8192 characters of output count. A
# pattern that ends in `$` and holds no `\r` or `\n` is matched against the last line of those,
# with its line end (for one ending in `\s*$`, once trailing whitespace is stripped); any other
# pattern, such as the Tcl row below, anywhere in them; re.DOTALL either way.
#
# The prompts at which Unicon's connect would send more than a login or a bare return, on every
# platform, each with what ncv says instead. NX-OS's loader and boot-mode prompts are in
# GUARDED_MODES: Unicon's other plugins have no loader state, and take `R1(boot)#` for an
# ordinary enable prompt.
# - The ROMMON row is the ROMMON state pattern of Unicon's base generic, IOS and IOS XE plugins,
#   `rommon >`, `grub>` or `switch:` ending the last line, so it refuses wherever that state
#   would have Unicon send `boot`: a healthy router at `lab-rommon>`, and a `switch:` after other
#   text on its line. It leaves alone what Unicon's login and password statements take first, so
#   that `Password for switch:` still gets the login password. Those statements hold no hostname,
#   so the guard can copy them exactly, and the row, like them and the state, ends in `$` and
#   holds no `\r` or `\n`, so Unicon matches all of them against the same last line.
# - The question rows are wider than Unicon's own statements and find their words anywhere, on
#   every platform, on purpose. Unicon presses return at a question nothing answers, which, as
#   the question reads, takes its default: its prompt recovery does, with keys that differ by
#   plugin, and so does its syslog statement when a syslog line follows the question.
#   docs/LIVE.md gives the measurements.
# The refusals are ncv's own words: no device output goes into them. Every row, those of
# GUARDED_MODES too, also becomes one part of a longer pattern (held_return_pattern), so a row has
# no inline flag such as `(?i)` at its start and no numbered back-reference.
GUARDED_PROMPTS: tuple[tuple[str, str], ...] = (
    (FIRST_BOOT_DIALOG, FIRST_BOOT_REFUSAL),
    (
        rf"\A(?!{_UNICON_LOGIN_PROMPT})(?!{_UNICON_PASSWORD_PROMPT})"
        r"[\s\S]*(rommon[\s\d]*>|grub>|switch:)\s*(\x1b\S+)?$",
        ROMMON_REFUSAL,
    ),
    (r"Do you want to enable admin vdc", ADMIN_VDC_REFUSAL),
    (r"Enable the SNMP port\?", SNMP_PORT_REFUSAL),
    (r"Boot up system with default vdc", DEFAULT_VDC_REFUSAL),
    (r"Enter new password|Confirm password", NEW_PASSWORD_REFUSAL),
    (_PROMPT_START + r"\+>\s?$", TCL_CONTINUATION_REFUSAL),
)
CONFIG_MODE_REFUSAL = "device is in configuration mode (a prompt like (config)#); ncv will not leave it"
MAINTENANCE_MODE_REFUSAL = "device is in maintenance mode ((maint-mode)#); ncv will not stop maintenance"
SHELL_REFUSAL = "device is at a Linux shell prompt (bash or guest shell); ncv will not exit it"
LINE_CARD_REFUSAL = "device is at a line card prompt (module-1# or root@lc1); ncv will not exit it"
DEBUG_PROMPT_REFUSAL = (
    "device is at a debug prompt (Linux(debug)#, sqlite> or L2RIBCLIENT>); ncv will not exit it"
)
TCL_SHELL_REFUSAL = "device is in the Tcl shell ((tcl)#); ncv will not exit it"
CONFIGLET_MODE_REFUSAL = (
    "device is in a configlet mode ((acm)#, (syntax)# or (rules)#); ncv will not leave it"
)
MACRO_REFUSAL = "device is at a macro prompt ({..} > or then.else.fi>); ncv will not type into it"


def _config_mode(keywords: str, *, boot_mode_row: bool = False) -> str:
    """The pattern of a configuration-mode prompt: one whose last parenthesised part holds one of
    a plugin's configuration keywords, as in `R1(config-if)#`. The keyword has to be inside that
    part, on the prompt's own line, so a router named `con-rtr` is not refused at
    `con-rtr(standby)#`. On a platform with its own boot-mode row (NX-OS), `boot_mode_row` leaves
    `switch(boot)(config)#` to that row; elsewhere this row refuses `R1(boot)(config)#` too, where
    Unicon would send `end`."""
    not_after_boot = r"(?<!\(boot\))" if boot_mode_row else ""
    return rf"{not_after_boot}\([^()\s]*({keywords})[^()\s]*\)#[\s\x07]*$"


_GUEST_SHELL = r"\[\S+@guestshell\s+.*\][#$]\s?$"
# The modes Unicon's connect leaves by itself on its way to enable, by the device's `os`, each
# with what ncv says instead. Unicon sends `end` from a configuration mode, and `no` when the
# device then asks about uncommitted changes; `exit` from a shell, a line card or a debug prompt,
# more than once from a nested one; `boot` from the NX-OS loader; `load-nxos` from NX-OS boot
# mode, after `end` from its configuration mode; `stop maintenance` and `yes` from IOS XE
# maintenance mode; and a return and a show command into an IOS XE macro or certificate prompt.
# The NX-OS loader row is the pattern of Unicon's NX-OS loader state, which has no end anchor and
# takes `loader>` anywhere in the output: text such as `core-uploader>`, and a boot log above a
# healthy `R3#`, where on a mock device without this row Unicon sent `boot`. The rows are per
# `os` because the same prompt differs by platform: on NX-OS `switch(maint-mode)#` is an ordinary
# enable prompt, which a capture must still read, and on IOS XE and IOS so is `R1(boot)#`. Each
# pattern follows the one that plugin's state machine uses for the state, without its hostname
# part; tests/test_live_unicon.py checks that a row matches every prompt in Unicon's own mock
# data that Unicon takes for that state. A healthy NX-OS switch whose hostname ends like
# `module-1` or `bash-1` is refused: Unicon sends it `exit`. An `os` with no entry here has no
# mode rows. User mode is not a row: a capture needs Unicon's `enable`.
GUARDED_MODES: dict[str, tuple[tuple[str, str], ...]] = {
    "nxos": (
        (r"[Ll]oader\s*>", LOADER_REFUSAL),
        (r"\(boot\)(\(\S*\))?#[\s\x07]*$", BOOT_MODE_REFUSAL),
        (_config_mode("con|cfg|ipsec-profile", boot_mode_row=True), CONFIG_MODE_REFUSAL),
        (rf"(bash-\S+|Linux)[#$]\s?$|{_GUEST_SHELL}", SHELL_REFUSAL),
        (r"(module-\d+(\(\w+-elam(-insel\d+)?\))?|root@lc\d+:\S+)#\s*$", LINE_CARD_REFUSAL),
        (r"(Linux\(debug\)#|sqlite>)\s*$|L2RIBCLIENT-.+>", DEBUG_PROMPT_REFUSAL),
    ),
    "iosxe": (
        (
            _config_mode(
                "con|cfg|ipsec-profile|ca-trustpoint|ca-certificate-map|cs-server|ca-profile|"
                "gkm-local-server|cloud|host-list|config-gkm-group|gkm-sa-ipsec|gdoi-coop-ks-config|"
                "wsma|enforce-rule|DDNS|ca-trustpool|cert-trustpool"
            ),
            CONFIG_MODE_REFUSAL,
        ),
        (r"\(maint-mode\)#[\s\x07]*$", MAINTENANCE_MODE_REFUSAL),
        (rf"\[[^\[\]\r\n]+\]\$\s?$|{_GUEST_SHELL}", SHELL_REFUSAL),
        (r"\(tcl[^()\s]*\)#[\s\x07]*$", TCL_SHELL_REFUSAL),
        (r"\((acm|syntax|rules)[^()\s]*\)#[\s\x07]*$", CONFIGLET_MODE_REFUSAL),
        (r"(\{\.\.\}|then.else.fi)\s*>\s*$", MACRO_REFUSAL),
    ),
    "ios": ((_config_mode("con|cfg|ipsec-profile|ca-trustpoint|gkm-local-server"), CONFIG_MODE_REFUSAL),),
}
# What a capture's connect passes to Unicon for one `os`, on top of what every capture passes.
# Unicon's IOS XE plugin, on every connect, presses return, runs `show version | include
# operating mode` and, when the answer is `Controller-Managed`, sends `pnpa service discovery
# stop`, after which, its own comment says, the device may reload. The plugin skips all of that
# when the connection's `operating_mode` is already set. It sets that itself only when the device
# is controller-managed, so on an autonomous device the step runs again on every connect.
CONNECT_ARGUMENTS: dict[str, dict[str, Any]] = {"iosxe": {"operating_mode": True}}
# The Unicon setting that holds the prompts at which Unicon presses no return once it has seen a
# console server's `Escape character is` line, or a line `Password OK`. After either line it waits
# for the output to go quiet and then presses return, up to seven times, and it asks no dialog
# first, so not the guard. Its own value holds login prompts only. On a stand-in console it
# pressed return at a guarded prompt that came up while it waited there: at a ROMMON prompt shown
# 1.1 to 1.5 seconds after the escape line, and seven times at a question that ended a boot log.
HELD_RETURN_SETTING = "ESCAPE_CHAR_PROMPT_PATTERN"
RUNNING_CONFIG_STEP = "show running-config"
RUNNING_CONFIG_REFUSAL = "empty, non-text, or CLI error running-config response"


class ConnectGuardError(RuntimeError):
    """The connect guard's refusal. It has its own type so that a connect the guard stopped can
    be told apart from every other failed connect, however Unicon wraps it. Its text is one of
    the refusals in GUARDED_PROMPTS or GUARDED_MODES, never device output."""


def guarded_prompts(os_name: Any = None) -> tuple[tuple[str, str], ...]:
    """Every pattern the guard stops at for a device of the given `os`, each with its refusal:
    the prompts guarded on every platform, then that platform's modes. The prompts come first
    because Unicon acts on the first statement that matches."""
    return GUARDED_PROMPTS + GUARDED_MODES.get(os_name, ())


def connect_arguments(os_name: Any = None) -> dict[str, Any]:
    """What a capture passes to Unicon's connect for a device of the given `os`, apart from the
    guard: Unicon's initialization commands emptied, and that platform's CONNECT_ARGUMENTS. The
    lists are new on every call, since Unicon keeps the ones it is given."""
    return {"init_exec_commands": [], "init_config_commands": [], **CONNECT_ARGUMENTS.get(os_name, {})}


def held_return_pattern(os_name: Any, unicons_own: str) -> str:
    """The value a capture gives HELD_RETURN_SETTING: Unicon's own pattern, or the testbed's, and
    every pattern the guard stops at for a device of the given `os`. Where the guard would refuse,
    Unicon then presses no return and goes back to its dialog, in which the guard comes first.

    Unicon searches all the output with this pattern, and not its last line alone, so it also holds
    the return at a ROMMON or mode prompt with a blank line below it, where the guard sees only
    the blank line. Such a device gets nothing until `connection_timeout` runs out. Then, with
    prompt recovery on, it gets that recovery's return and is refused; with it off, the connect
    ends in Unicon's own `failed to connect`.

    A value the guard's patterns cannot follow comes back as it is: a testbed's own under the flag
    `(?x)`, where the `#` of a mode row starts a comment. Unicon would raise on a value that is no
    pattern, at every console server's escape line."""
    # The value ncv adds to stays first and as it is, so that one that starts with an inline flag
    # such as `(?i)` still compiles.
    held = "|".join([unicons_own, *(f"(?:{pattern})" for pattern, _ in guarded_prompts(os_name))])
    try:
        re.compile(held)
    except re.error:
        return unicons_own
    return held


def _unicons_held_return() -> Any | None:
    """Unicon's own value of HELD_RETURN_SETTING, or None when Unicon cannot be imported or has no
    such setting. Read from Unicon, not copied here, so that a prompt a later release adds stays."""
    try:
        from unicon.plugins.generic.settings import GenericSettings
    except ImportError:
        return None
    return getattr(GenericSettings(), HELD_RETURN_SETTING, None)


def cause_of(exc: BaseException, kind: type[BaseException]) -> BaseException | None:
    """The exception itself, or the first thing it was raised from or while handling, that is of
    the given kind; None when nothing in that chain is."""
    seen: set[int] = set()
    pending: list[BaseException | None] = [exc]
    while pending:
        link = pending.pop()
        if link is None or id(link) in seen:
            continue
        if isinstance(link, kind):
            return link
        seen.add(id(link))
        pending += [link.__cause__, link.__context__]
    return None


def failure_detail(operation: str, exc: Exception) -> str:
    """What a failed capture step says about its exception. Unicon reports a connect the guard
    stopped as its own `failed to connect`, with the guard's refusal only in the chain of
    causes, so that case gives the refusal instead. Unicon's timeout and failure exceptions
    quote the device's output so far, and during the running-config read that output is a
    running config with its passwords, so that step names only the exception's type. ncv's own
    refusal of the response holds no device output and keeps its text."""
    refusal = cause_of(exc, ConnectGuardError)
    if refusal is not None:
        return str(refusal)
    if operation != RUNNING_CONFIG_STEP or (
        isinstance(exc, ValueError) and str(exc) == RUNNING_CONFIG_REFUSAL
    ):
        return str(exc)
    return f"{type(exc).__name__} (details withheld: the device's output can hold passwords)"


def _refusing(refusal: str) -> Any:
    """A Unicon dialog action that fails the connection with the given refusal."""

    def refuse(spawn: Any) -> None:
        # Unicon calls an action with what its parameter names ask for, and refuses a `spawn`
        # that is not a plain positional parameter, so this one has no default. The spawn holds
        # the device's output, which stays out of the refusal.
        raise ConnectGuardError(refusal)

    return refuse


def connect_guard(os_name: Any = None) -> Any | None:
    """A Unicon dialog that fails the connection at each prompt in GUARDED_PROMPTS and at each
    mode GUARDED_MODES lists for the given `os`, or None when Unicon cannot be imported.

    Left alone, Unicon's connect acts on those prompts itself. On NX-OS it sends `boot` at a
    loader prompt and `load-nxos` at a boot-mode prompt, aborts POAP, declines the
    secure-password standard, types the admin password, and answers the admin-VDC, SNMP-port
    and default-VDC questions. On IOS and IOS XE it sends `boot` at a ROMMON prompt. Its generic
    statements, which every plugin shares, answer the setup dialog, type an enable secret, save
    the dialog's configuration at `Enter your selection`, type a password at `Enter new
    password`, and type `}` at a Tcl continuation prompt. And its state machine leaves the modes
    in GUARDED_MODES to reach enable. Each of those changes the device or someone's open
    session during a capture, which ncv never does. Passed as `connect_reply`, this dialog comes
    before Unicon's own statements and before its state machine acts on the prompt, so the
    connect fails with nothing sent at the prompt. It cannot stop a return Unicon presses before
    the device has shown the prompt; docs/LIVE.md, "What the guard does not stop", says when that
    is. Checked offline against Unicon 26.8's mock devices only.
    """
    try:
        from unicon.eal.dialogs import Dialog, Statement
    except ImportError:
        return None
    return Dialog(
        [
            Statement(pattern=pattern, action=_refusing(refusal), loop_continue=False)
            for pattern, refusal in guarded_prompts(os_name)
        ]
    )


def connect_for_capture(device: Any) -> None:
    """Open a device's session the one way a capture does: with Unicon's initialization commands
    emptied, the connect arguments of the device's `os`, the connect guard for that `os` ahead of
    Unicon's own answers, and the guard's prompts added to those at which Unicon presses no return
    after a console server's escape line."""
    os_name = getattr(device, "os", None)
    unicons_held_return = _unicons_held_return()
    # Unicon defaults can initialize configuration. Disable initialization, including testbed
    # arguments which otherwise take precedence over kwargs.
    for connection in device.connections.values():
        if isinstance(connection, dict):
            connection.setdefault("arguments", {}).update(connect_arguments(os_name))
            # Unicon reads its settings from the testbed's connection too. Settings ncv cannot
            # add to, such as an empty `settings:`, stay as they are: Unicon connects with them.
            if unicons_held_return is not None:
                settings = connection.setdefault("settings", {})
                if isinstance(settings, dict):
                    own = settings.get(HELD_RETURN_SETTING, unicons_held_return)
                    if isinstance(own, str):
                        settings[HELD_RETURN_SETTING] = held_return_pattern(os_name, own)
    # A fresh guard per device: a Unicon dialog is not documented as reusable.
    guard = connect_guard(os_name)
    refuse_guarded_prompts = {} if guard is None else {"connect_reply": guard}
    device.connect(log_stdout=False, **connect_arguments(os_name), **refuse_guarded_prompts)


def snapshot_live(
    testbed_path: str,
    output_dir: str,
    i_am_in_a_lab: bool,
    features: tuple[str, ...] = FEATURES,
    clock: Callable[[], datetime] = utc_now,
) -> Path:
    if not i_am_in_a_lab:
        raise PermissionError(
            "live snapshot refused: pass --i-am-in-a-lab after pointing the testbed at a lab you own"
        )
    unsupported = [name for name in features if name not in FEATURES]
    if not features or unsupported:
        raise ValueError(f"features must be a non-empty subset of {', '.join(FEATURES)}")
    try:
        from genie.testbed import load
    except ImportError as exc:
        raise RuntimeError(
            "pyATS/Genie is not installed; install the optional lab extra: python3 -m pip install -e '.[lab]'"
        ) from exc

    with snapshot_destination(output_dir) as stage:
        try:
            testbed = load(testbed_path)
        except Exception as exc:
            raise RuntimeError(f"cannot load lab testbed {testbed_path}: {exc}") from exc
        if not testbed.devices:
            raise ValueError("lab testbed has no devices")
        for name in testbed.devices:
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                raise ValueError(f"unsupported lab device name {name!r}; use letters, digits, _ or -")
        sections: dict[str, dict[str, Any]] = {name: {} for name in (*features, "config")}
        raw_dir = stage / "raw"
        raw_dir.mkdir()
        captured: dict[str, dict[str, str]] = {}
        for name, device in testbed.devices.items():
            operation = "connect"
            start = clock()
            try:
                connect_for_capture(device)
                for feature in features:
                    operation = f"learn {feature}"
                    dumped = learned_to_mapping(device.learn(feature))
                    sections[feature].update(normalize_learn(name, feature, dumped))
                    (raw_dir / f"{name}_{feature}.json").write_text(
                        json.dumps(dumped, indent=2, default=str) + "\n", encoding="utf-8"
                    )
                operation = RUNNING_CONFIG_STEP
                running = device.execute(RUNNING_CONFIG_STEP)
                end = clock()  # every answer ncv stores for this device came between start and end
                if not isinstance(running, str) or not running.strip() or running.lstrip().startswith("%"):
                    raise ValueError(RUNNING_CONFIG_REFUSAL)
                sections["config"][name] = {"running": running}
                (raw_dir / f"{name}_config.txt").write_text(running, encoding="utf-8")
                captured[name] = capture_times(start, end)
            except Exception as exc:
                detail = failure_detail(operation, exc)
                raise RuntimeError(f"lab capture failed for {name} during {operation}: {detail}") from exc
            finally:
                with suppress(Exception):  # Preserve the collection error, if any.
                    device.disconnect()
        write_sections(stage, sections)
        meta = {
            "source": "live-pyats",
            "testbed": testbed_path,
            "devices": list(testbed.devices),
            "features": [*features, "config"],
            "captured": captured,
        }
        (stage / "SOURCE.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return Path(output_dir)
