"""scripts/lab/labctl.py's commands, run through main() against a fake lab.

The lab is reachable only during a reservation, so a typo in a command would otherwise be
found there. Each test replaces load_testbed with a fake testbed whose R1 and R2 append every
connect, configure, show, and disconnect to one shared log, as (device, operation, payload),
and answer show commands from a table the test gives; a show command the test did not expect
fails it, and an exception in the table is raised the way Unicon raises on a rejected command.
Each command's test compares the whole log, so it also catches a command that touches the
other router, a show sent before the configure it should follow, or a router left connected.
The line builders the log is compared against are pinned literally in tests/test_lab_scripts.py.
The clock is replaced too, so the waits never sleep.
"""

from __future__ import annotations

import re
import sys
from types import SimpleNamespace
from typing import Any

import pytest
from test_lab_scripts import (
    NEIGHBOR_FAST_TIMERS,
    NEIGHBOR_STALE_TIMERS,
    OSPF_INTERFACE_DEFAULT,
    OSPF_INTERFACE_FAST,
    OSPF_NOT_ENABLED,
    SHOW_VRF,
    VRF_NEIGHBOR,
    _load_script,
    _running,
)


class FakeDevice:
    """One router of the fake lab. What it is sent goes onto the log it shares with the other.
    `error` is what it raises where `fail_on` says, and `logfile`, when given, is the path of its
    console transcript, as a pyATS device names it in its `logfile` attribute. `says` is what its
    connect adds to that transcript before it returns or raises, as a real device's does."""

    def __init__(self, name, answers, log, fail_on=None, error=None, logfile=None, says=""):
        self.name, self.answers, self.log, self.fail_on = name, answers, log, fail_on
        self.error, self.says = error, says
        if logfile is not None:
            self.logfile = str(logfile)

    def connect(self, **kwargs):
        if self.says:
            with open(self.logfile, "a", encoding="utf-8", newline="") as transcript:
                transcript.write(self.says)
        if self.fail_on == "connect":
            raise self.error or ConnectionError(f"{self.name} did not answer")
        self.log.append((self.name, "connect", None))

    def disconnect(self):
        self.log.append((self.name, "disconnect", None))

    def disable(self):
        self.log.append((self.name, "disable", None))

    def enable(self):
        if self.fail_on == "enable":
            raise self.error or RuntimeError(f"{self.name} refused enable")
        self.log.append((self.name, "enable", None))

    def configure(self, lines):
        if self.fail_on == "configure":
            raise RuntimeError(f"{self.name} refused the configuration")
        self.log.append((self.name, "configure", list(lines)))

    def execute(self, command):
        if self.fail_on == "execute":
            raise RuntimeError(f"{self.name} dropped the connection")
        if command not in self.answers:
            pytest.fail(f"{self.name} was sent {command!r}, which this test has no answer for")
        self.log.append((self.name, "execute", command))
        if isinstance(self.answers[command], Exception):  # the router rejected it
            raise self.answers[command]
        return self.answers[command]


class FakeClock:
    """Stands in for the time module inside labctl: sleeping moves the clock, not the test."""

    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def strftime(self, fmt):
        return "00:00:00"


@pytest.fixture
def labctl(root, monkeypatch):
    module = _load_script(root, "labctl.py")
    monkeypatch.setattr(module, "time", FakeClock())
    monkeypatch.delenv("NCV_TESTBED", raising=False)
    return module


def _run(labctl, monkeypatch, argv, answers=None, fail_on=None, errors=None, logfiles=None, says=None):
    """main(argv) on a fake R1 and R2: the exit code and the shared log. Checks every device
    connected was disconnected, even when the command raised. `errors`, `logfiles`, and `says`
    give a device the exception it raises where `fail_on` says, the path of its transcript, and
    what its connect adds there."""
    answers, errors, logfiles, says = answers or {}, errors or {}, logfiles or {}, says or {}
    log: list[tuple[str, str, Any]] = []
    devices = {
        name: FakeDevice(
            name,
            answers.get(name, {}),
            log,
            fail_on.get(name) if fail_on else None,
            errors.get(name),
            logfiles.get(name),
            says.get(name, ""),
        )
        for name in ("R1", "R2")
    }
    loaded = []

    def load_testbed(path):
        loaded.append(path)
        return SimpleNamespace(devices=devices)

    monkeypatch.setattr(labctl, "load_testbed", load_testbed)
    try:
        code = labctl.main(["labctl.py", *argv])
    finally:
        for name in devices:
            assert log.count((name, "connect", None)) == log.count((name, "disconnect", None)), log
    assert loaded == [labctl.testbed_path({})]
    return code, log


def _session(name, *operations):
    """What one connection to a router logs: connect, each (operation, payload), disconnect."""
    return [
        (name, "connect", None),
        *((name, op, payload) for op, payload in operations),
        (name, "disconnect", None),
    ]


def _polls(show, polls):
    """What a wait logs: it connects to both routers, reads `show` on each `polls` times, then
    disconnects them, without configuring anything."""
    names = ("R1", "R2")
    return (
        [(name, "connect", None) for name in names]
        + [(name, "execute", show) for _ in range(polls) for name in names]
        + [(name, "disconnect", None) for name in names]
    )


def _shows(command_for):
    """What a check logs: one connection per router in turn, each sending one show command."""
    return [entry for name in ("R1", "R2") for entry in _session(name, ("execute", command_for[name]))]


def _echoed(name, command, output, reading):
    """A check's printout for one router: its prompt and command, the raw output, then the
    reading parsed from it."""
    newline = "" if output.endswith("\n") else "\n"
    return f"{name}# {command}\n{output}{newline}{reading}\n"


INTERFACE_BRIEF = "show ip interface brief"
BGP_SUMMARY = "show bgp ipv4 unicast summary"
VRF_SUMMARY = "show bgp vpnv4 unicast vrf NCV summary"
OSPF = "show ip ospf neighbor"
SHOWS = {
    name: {INTERFACE_BRIEF: "Interface  IP-Address  Status", BGP_SUMMARY: "", VRF_SUMMARY: "", OSPF: ""}
    for name in ("R1", "R2")
}


def _on_both(build):
    """The log of a setup: R1 is configured with build(labctl, "R1") and let go, then R2 with
    its own lines, and nothing is shown."""
    return lambda m: [
        entry for name in ("R1", "R2") for entry in _session(name, ("configure", build(m, name)))
    ]


def _on_r1(build, show):
    """The log of a change: R1 alone is configured with build(labctl), then shows `show`."""
    return lambda m: _session("R1", ("configure", build(m)), ("execute", show))


# command -> the whole log it should leave, built from labctl's line builders
CONFIGURE_COMMANDS = {
    "setup-ospf": _on_both(lambda m, name: m.ospf_setup_lines(name)),
    "shut": _on_r1(lambda m: ["interface Ethernet0/1", "shutdown"], INTERFACE_BRIEF),
    "noshut": _on_r1(lambda m: ["interface Ethernet0/1", "no shutdown"], INTERFACE_BRIEF),
    "setup-bgp": _on_both(lambda m, name: m.bgp_setup_lines(name)),
    "bgp-shut": _on_r1(lambda m: ["router bgp 65001", "neighbor 1.1.1.2 shutdown"], BGP_SUMMARY),
    "bgp-noshut": _on_r1(lambda m: ["router bgp 65001", "no neighbor 1.1.1.2 shutdown"], BGP_SUMMARY),
    "setup-bgp-fast": _on_both(lambda m, name: m.bgp_setup_lines(name, m.FAST_TIMERS)),
    "bgp-block": _on_r1(lambda m: m.bgp_block_lines(), BGP_SUMMARY),
    "bgp-unblock": _on_r1(lambda m: m.bgp_unblock_lines(), BGP_SUMMARY),
    "setup-ospf-fast": _on_both(lambda m, name: m.ospf_setup_lines(name, m.OSPF_FAST_HELLO)),
    "ospf-block": _on_r1(lambda m: m.ospf_block_lines(), OSPF),
    "ospf-unblock": _on_r1(lambda m: m.ospf_unblock_lines(), OSPF),
    "setup-ibgp": _on_both(lambda m, name: m.ibgp_setup_lines(name)),
    "setup-vrf": _on_both(lambda m, name: m.vrf_setup_lines(name)),
    "vrf-shut": _on_r1(lambda m: ["interface Ethernet0/1.100", "shutdown"], VRF_SUMMARY),
    "vrf-noshut": _on_r1(lambda m: ["interface Ethernet0/1.100", "no shutdown"], VRF_SUMMARY),
    "setup-r3-link": _on_r1(lambda m: m.r3_link_lines(), INTERFACE_BRIEF),
    "r3-shut": _on_r1(lambda m: ["interface Ethernet0/3", "shutdown"], INTERFACE_BRIEF),
    "r3-noshut": _on_r1(lambda m: ["interface Ethernet0/3", "no shutdown"], INTERFACE_BRIEF),
    "setup-tunnel": _on_r1(lambda m: m.tunnel_setup_lines(), INTERFACE_BRIEF),
}


@pytest.mark.parametrize("command", CONFIGURE_COMMANDS)
def test_each_change_command_sends_its_lines_to_its_router(labctl, monkeypatch, command):
    code, log = _run(labctl, monkeypatch, [command], SHOWS)
    assert code == 0
    assert log == CONFIGURE_COMMANDS[command](labctl)


def test_the_log_shows_the_order_across_both_routers(labctl, monkeypatch):
    """A literal log, so the shape every comparison above relies on is pinned once by hand: a
    change reaches R1 only and shows after it configures; a setup lets R1 go before R2."""
    _, change = _run(labctl, monkeypatch, ["shut"], SHOWS)
    assert change == [
        ("R1", "connect", None),
        ("R1", "configure", ["interface Ethernet0/1", "shutdown"]),
        ("R1", "execute", "show ip interface brief"),
        ("R1", "disconnect", None),
    ]
    _, setup = _run(labctl, monkeypatch, ["setup-ospf"], SHOWS)
    assert setup == [
        ("R1", "connect", None),
        ("R1", "configure", ["router ospf 1", "router-id 1.1.1.1", "network 1.1.1.0 0.0.0.255 area 0"]),
        ("R1", "disconnect", None),
        ("R2", "connect", None),
        ("R2", "configure", ["router ospf 1", "router-id 2.2.2.2", "network 1.1.1.0 0.0.0.255 area 0"]),
        ("R2", "disconnect", None),
    ]


OSPF_HEADER = "Neighbor ID     Pri   State           Dead Time   Address         Interface\n"
OSPF_FULL = {
    "R1": OSPF_HEADER + "2.2.2.2           1   FULL/DR         00:00:35    1.1.1.2         Ethernet0/1\n",
    "R2": OSPF_HEADER + "1.1.1.1           1   FULL/BDR        00:00:33    1.1.1.1         Ethernet0/1\n",
}
OSPF_GONE = {"R1": OSPF_HEADER, "R2": OSPF_HEADER}
# What the dead-timer run predicts once R1's ACL drops OSPF from R2: R1 has deleted 2.2.2.2,
# and R2, which still hears R1's hellos without itself in them, holds 1.1.1.1 in INIT.
OSPF_LOST = {
    "R1": OSPF_HEADER,
    "R2": OSPF_HEADER + "1.1.1.1           1   INIT/DROTHER    00:00:03    1.1.1.1         Ethernet0/1\n",
}
BGP_HEADER = "Neighbor     V    AS MsgRcvd MsgSent TblVer InQ OutQ Up/Down  State/PfxRcd\n"
BGP_UP = {
    "R1": BGP_HEADER + "1.1.1.2      4 65002      15      15      3   0    0 00:10:12        1\n",
    "R2": BGP_HEADER + "1.1.1.1      4 65001      15      15      3   0    0 00:10:12        1\n",
}
BGP_DOWN = {
    "R1": BGP_HEADER + "1.1.1.2      4 65002       0       0      1   0    0 never    Idle (Admin)\n",
    "R2": BGP_HEADER + "1.1.1.1      4 65001       0       0      1   0    0 00:00:03 Active\n",
}

# The iBGP run's sessions, between the loopbacks: up with the peer's prefix learned, up with
# nothing learned yet, and down (Idle while there is no route to the peer, Active once there is).
IBGP_UP = {
    "R1": BGP_HEADER + "10.255.255.2 4 65010      12      12      3   0    0 00:00:30        1\n",
    "R2": BGP_HEADER + "10.255.255.1 4 65010      12      12      3   0    0 00:00:30        1\n",
}
IBGP_NOTHING_LEARNED = {
    name: output.replace("        1\n", "        0\n") for name, output in IBGP_UP.items()
}
IBGP_DOWN = {
    "R1": BGP_HEADER + "10.255.255.2 4 65010       0       0      1   0    0 00:00:05 Idle\n",
    "R2": BGP_HEADER + "10.255.255.1 4 65010       0       0      1   0    0 00:00:02 Active\n",
}

# The BGP VRF run's sessions, in vrf NCV's own summary: up with the peer's Loopback100 network
# learned, up with nothing learned yet, and down (R1 Idle with its subinterface shut, R2 Active).
VRF_UP = {
    "R1": BGP_HEADER + "1.1.1.2      4 65002      12      12      3   0    0 00:00:31        1\n",
    "R2": BGP_HEADER + "1.1.1.1      4 65001      12      12      3   0    0 00:00:31        1\n",
}
VRF_NOTHING_LEARNED = {name: output.replace("        1\n", "        0\n") for name, output in VRF_UP.items()}
VRF_DOWN = {
    "R1": BGP_HEADER + "1.1.1.2      4 65002       0       0      1   0    0 00:00:04 Idle\n",
    "R2": BGP_HEADER + "1.1.1.1      4 65001       0       0      1   0    0 00:00:02 Active\n",
}
# `show vrf` with vrf NCV still there (as while IOS deletes it after reset) and without it.
VRF_LISTED = {"R1": SHOW_VRF, "R2": SHOW_VRF.replace("65001:", "65002:")}
VRF_GONE = {
    name: "\n".join(line for line in output.splitlines() if not line.strip().startswith(("NCV ", "Lo100")))
    for name, output in VRF_LISTED.items()
}

# command -> (the show it polls, output that satisfies it, output that never does)
WAIT_COMMANDS = {
    "wait-full": (OSPF, OSPF_FULL, OSPF_GONE),
    "wait-gone": (OSPF, OSPF_GONE, OSPF_FULL),
    "wait-bgp-up": (BGP_SUMMARY, BGP_UP, BGP_DOWN),
    "wait-bgp-down": (BGP_SUMMARY, BGP_DOWN, BGP_UP),
    "wait-ospf-lost": (OSPF, OSPF_LOST, OSPF_FULL),
    "wait-ibgp-up": (BGP_SUMMARY, IBGP_UP, IBGP_DOWN),
    "wait-ibgp-down": (BGP_SUMMARY, IBGP_DOWN, IBGP_UP),
    "wait-vrf-gone": ("show vrf", VRF_GONE, VRF_LISTED),
    "wait-vrf-bgp-up": (VRF_SUMMARY, VRF_UP, VRF_DOWN),
    "wait-vrf-bgp-down": (VRF_SUMMARY, VRF_DOWN, VRF_UP),
}


def _answers(show, outputs):
    return {name: {show: output} for name, output in outputs.items()}


@pytest.mark.parametrize("command", WAIT_COMMANDS)
def test_a_wait_that_is_already_satisfied_returns_on_the_first_poll(labctl, monkeypatch, command):
    show, satisfied, _ = WAIT_COMMANDS[command]
    code, log = _run(labctl, monkeypatch, [command], _answers(show, satisfied))
    assert code == 0
    assert log == _polls(show, 1)
    assert labctl.time.sleeps == []


@pytest.mark.parametrize("command", WAIT_COMMANDS)
def test_a_wait_that_never_comes_true_times_out_with_exit_1(labctl, monkeypatch, capsys, command):
    show, _, never = WAIT_COMMANDS[command]
    code, log = _run(labctl, monkeypatch, [command, "0"], _answers(show, never))
    assert code == 1
    assert "timed out waiting for" in capsys.readouterr().out
    # with 0 seconds: one poll, one 5 s sleep that passes the deadline, a last poll, and out
    assert log == _polls(show, 2)
    assert labctl.time.sleeps == [5]


def test_after_the_dead_timer_change_only_wait_ospf_lost_finishes(labctl, monkeypatch):
    """R2 keeps an entry for R1, so the wait-gone the 2026-09-12 run used would time out."""
    lost = _answers(OSPF, OSPF_LOST)
    assert _run(labctl, monkeypatch, ["wait-gone", "0"], lost)[0] == 1
    assert _run(labctl, monkeypatch, ["wait-ospf-lost", "0"], lost)[0] == 0


def test_wait_ibgp_up_waits_for_a_learned_prefix_not_just_established(labctl, monkeypatch, capsys):
    """A session that has just come up shows a prefix count of 0, which bgp_session_state reads
    as Established; the iBGP captures need the learned route, so wait-ibgp-up keeps waiting."""
    nothing_learned = _answers(BGP_SUMMARY, IBGP_NOTHING_LEARNED)
    assert _run(labctl, monkeypatch, ["wait-ibgp-up", "0"], nothing_learned)[0] == 1
    assert "{'R1': 0, 'R2': 0}" in capsys.readouterr().out
    assert _run(labctl, monkeypatch, ["wait-ibgp-down", "0"], nothing_learned)[0] == 1


def test_the_ebgp_wait_still_counts_an_established_session_with_nothing_learned_as_up(labctl, monkeypatch):
    nothing_learned = {name: output.replace("        1\n", "        0\n") for name, output in BGP_UP.items()}
    assert _run(labctl, monkeypatch, ["wait-bgp-up", "0"], _answers(BGP_SUMMARY, nothing_learned))[0] == 0


def test_the_ibgp_waits_ignore_the_ebgp_peers(labctl, monkeypatch):
    """Each wait reads only its own peers: the eBGP sessions being up says nothing about iBGP."""
    assert _run(labctl, monkeypatch, ["wait-ibgp-up", "0"], _answers(BGP_SUMMARY, BGP_UP))[0] == 1
    assert _run(labctl, monkeypatch, ["wait-bgp-up", "0"], _answers(BGP_SUMMARY, IBGP_UP))[0] == 1


def test_wait_vrf_bgp_up_waits_for_a_learned_prefix_in_the_vrf_table(labctl, monkeypatch, capsys):
    """The VRF waits read vrf NCV's summary only: the global sessions being up says nothing about
    the VRF ones, and an Established VRF session that has learned nothing is not up yet."""
    nothing_learned = _answers(VRF_SUMMARY, VRF_NOTHING_LEARNED)
    assert _run(labctl, monkeypatch, ["wait-vrf-bgp-up", "0"], nothing_learned)[0] == 1
    assert "{'R1': 0, 'R2': 0}" in capsys.readouterr().out
    assert _run(labctl, monkeypatch, ["wait-vrf-bgp-down", "0"], nothing_learned)[0] == 1
    # wait-bgp-up asks only for the global summary; a VRF answer there would not count.
    code, log = _run(labctl, monkeypatch, ["wait-bgp-up"], _answers(BGP_SUMMARY, BGP_UP))
    assert code == 0 and log == _polls(BGP_SUMMARY, 1)


# The second-platform run, as R1 sees R3 on Ethernet0/3 next to the R1-R2 setup: OSPF neighbor
# 3.3.3.3 and BGP peer 10.1.3.3. R1's own formats; R3's show output is never read.
R3_NEIGHBOR = "3.3.3.3           1   FULL/BDR        00:00:03    10.1.3.3        Ethernet0/3\n"
R3_OSPF_FULL = OSPF_FULL["R1"] + R3_NEIGHBOR
R3_PEER = "10.1.3.3     4 65003      20      20      5   0    0 00:01:02        {}\n"
R3_BGP_UP = BGP_UP["R1"] + R3_PEER.format("       1")
R3_BGP_NOTHING_LEARNED = BGP_UP["R1"] + R3_PEER.format("       0")
R3_BGP_DOWN = BGP_UP["R1"] + R3_PEER.format("Idle")


def _r3_answers(ospf, bgp):
    return {"R1": {OSPF: ospf, BGP_SUMMARY: bgp}}


R3_UP = _r3_answers(R3_OSPF_FULL, R3_BGP_UP)
# After `shutdown` on R1 Ethernet0/3: R1 drops the neighbor and resets the session at once.
R3_DOWN = _r3_answers(OSPF_FULL["R1"], R3_BGP_DOWN)
R3_POLL = (("execute", OSPF), ("execute", BGP_SUMMARY))
R3_DIAGNOSTICS = ("show interfaces Ethernet0/3 | include line protocol", "show cdp neighbors")


def _r3_polls(polls):
    """What an R3 wait logs: one connection to R1 alone, reading both tables `polls` times."""
    return _session("R1", *(R3_POLL * polls))


@pytest.mark.parametrize(("command", "satisfied"), [("wait-r3-up", R3_UP), ("wait-r3-down", R3_DOWN)])
def test_an_r3_wait_reads_r1_only_and_returns_on_the_first_poll_when_satisfied(
    labctl, monkeypatch, command, satisfied
):
    code, log = _run(labctl, monkeypatch, [command], satisfied)
    assert code == 0
    assert log == _r3_polls(1)
    assert labctl.time.sleeps == []


def test_wait_r3_down_that_never_comes_true_times_out_with_exit_1(labctl, monkeypatch, capsys):
    code, log = _run(labctl, monkeypatch, ["wait-r3-down", "0"], R3_UP)
    assert code == 1
    assert log == _r3_polls(2)
    out = capsys.readouterr().out
    assert "{'R1': (True, 1)}" in out
    assert "timed out waiting for R3 to be neither FULL nor Established, seen from R1" in out


def test_wait_r3_up_timing_out_prints_r1s_view_of_the_link(labctl, monkeypatch, capsys):
    """The line protocol tells a link that never came up from an R3 whose configuration is wrong,
    and CDP names whatever is on the far side; both are read on R1 after the wait lets go."""
    answers = _r3_answers(OSPF_FULL["R1"], BGP_UP["R1"])
    answers["R1"].update(
        {
            R3_DIAGNOSTICS[0]: "Ethernet0/3 is up, line protocol is up \n",
            R3_DIAGNOSTICS[1]: "Device ID    Local Intrfce   Holdtme   Capability  Platform  Port ID\n",
        }
    )
    code, log = _run(labctl, monkeypatch, ["wait-r3-up", "0"], answers)
    assert code == 1
    assert log == (
        _r3_polls(2)
        + _session("R1", ("execute", R3_DIAGNOSTICS[0]))
        + _session("R1", ("execute", R3_DIAGNOSTICS[1]))
    )
    out = capsys.readouterr().out
    assert "{'R1': (None, None)}" in out
    timed_out = out.index("timed out waiting for R3 FULL and Established with a prefix, seen from R1\n")
    shown = out.index(f"R1# {R3_DIAGNOSTICS[0]}\nEthernet0/3 is up, line protocol")
    assert timed_out < shown < out.index("R1# show cdp neighbors\nDevice ID")


def test_wait_r3_up_succeeding_shows_nothing_more(labctl, monkeypatch, capsys):
    code, log = _run(labctl, monkeypatch, ["wait-r3-up"], R3_UP)
    assert code == 0 and log == _r3_polls(1)
    assert "show cdp neighbors" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("ospf", "bgp", "up", "down"),
    [
        (R3_OSPF_FULL, R3_BGP_UP, True, False),
        # a session that has just come up and learned nothing: not up yet, and not down
        (R3_OSPF_FULL, R3_BGP_NOTHING_LEARNED, False, False),
        # BGP learned its prefix, but OSPF is not FULL: not up, and not down either
        (OSPF_FULL["R1"], R3_BGP_UP, False, False),
        (R3_OSPF_FULL, R3_BGP_DOWN, False, False),
        (OSPF_FULL["R1"], R3_BGP_DOWN, False, True),
        # neither listed at all, as before setup-r3-link: down
        (OSPF_FULL["R1"], BGP_UP["R1"], False, True),
    ],
)
def test_r3_up_needs_full_and_a_learned_prefix_and_r3_down_needs_neither(labctl, ospf, bgp, up, down):
    state = labctl.r3_check(FakeDevice("R1", {OSPF: ospf, BGP_SUMMARY: bgp}, []), "R1")
    assert (labctl.r3_up(state), labctl.r3_down(state)) == (up, down)


def test_the_r3_checks_ignore_the_r1_r2_peers(labctl):
    """R1's own OSPF neighbor 2.2.2.2 and BGP peer 1.1.1.2 are FULL and Established throughout;
    the R3 checks read 3.3.3.3 and 10.1.3.3 only."""
    state = labctl.r3_check(FakeDevice("R1", {OSPF: OSPF_FULL["R1"], BGP_SUMMARY: BGP_UP["R1"]}, []), "R1")
    assert state == (None, None)


# The admin-state run: R1's Tunnel100, as the one line the waits ask for prints it. The text is made
# up in the form IOS documents. On 2026-12-22 the waits read R1's own line as up and up before the change
# and as up and down after it. No run has shown a shut tunnel's.
TUNNEL = "show interfaces Tunnel100 | include line protocol"
TUNNEL_UP = "Tunnel100 is up, line protocol is up \n"
TUNNEL_NO_ROUTE = "Tunnel100 is up, line protocol is down \n"
TUNNEL_SHUT = "Tunnel100 is administratively down, line protocol is down \n"


@pytest.mark.parametrize(
    ("output", "name", "state"),
    [
        (TUNNEL_UP, "Tunnel100", ("up", "up")),
        (TUNNEL_NO_ROUTE, "Tunnel100", ("up", "down")),
        (TUNNEL_SHUT, "Tunnel100", ("administratively down", "down")),
        ("Ethernet0/3 is deleted, line protocol is down", "Ethernet0/3", ("deleted", "down")),
        ("R1#\r\n  Tunnel100 is up, line protocol is up\r\n", "Tunnel100", ("up", "up")),
        (f"Tunnel10 is up, line protocol is up\n{TUNNEL_NO_ROUTE}", "Tunnel100", ("up", "down")),
        (TUNNEL_UP, "Tunnel10", None),
        ("% Invalid input detected at '^' marker.", "Tunnel100", None),
        ("", "Tunnel100", None),
    ],
)
def test_port_state_reads_an_interfaces_status_line_as_ios_prints_it(labctl, output, name, state):
    assert labctl.port_state(output, name) == state


@pytest.mark.parametrize(
    ("command", "satisfied"), [("wait-tunnel-up", TUNNEL_UP), ("wait-tunnel-down", TUNNEL_NO_ROUTE)]
)
def test_a_tunnel_wait_reads_r1_only_and_logs_the_routers_own_words(
    labctl, monkeypatch, capsys, command, satisfied
):
    code, log = _run(labctl, monkeypatch, [command], {"R1": {TUNNEL: satisfied}})
    assert code == 0
    assert log == _session("R1", ("execute", TUNNEL))
    assert labctl.time.sleeps == []
    assert str({"R1": labctl.port_state(satisfied, "Tunnel100")}) in capsys.readouterr().out


@pytest.mark.parametrize(
    ("command", "never", "label"),
    [
        ("wait-tunnel-up", TUNNEL_NO_ROUTE, "Tunnel100 to be up with its line protocol up"),
        ("wait-tunnel-down", TUNNEL_UP, "Tunnel100 to be up with its line protocol down"),
        # shut, which the run never does to it, is not the state the run waits for
        ("wait-tunnel-down", TUNNEL_SHUT, "Tunnel100 to be up with its line protocol down"),
    ],
)
def test_a_tunnel_wait_that_never_comes_true_times_out_with_exit_1(
    labctl, monkeypatch, capsys, command, never, label
):
    code, log = _run(labctl, monkeypatch, [command, "0"], {"R1": {TUNNEL: never}})
    assert code == 1
    assert log == _session("R1", ("execute", TUNNEL), ("execute", TUNNEL))
    assert capsys.readouterr().out.splitlines()[-1] == f"timed out waiting for {label}"


def test_a_wait_for_a_tunnel_that_does_not_exist_times_out_without_a_traceback(labctl, monkeypatch, capsys):
    """Unicon raises on `% Invalid input`, which is what R1 answers about an interface it does not
    have. The wait reads that as no state, and any other error still ends the command."""
    refused = SubCommandFailure("% Invalid input detected at '^' marker.")
    code, _ = _run(labctl, monkeypatch, ["wait-tunnel-up", "0"], {"R1": {TUNNEL: refused}})
    out = capsys.readouterr().out
    assert code == 1
    assert "{'R1': None}" in out and "Invalid input" not in out
    assert out.splitlines()[-1] == "timed out waiting for Tunnel100 to be up with its line protocol up"
    with pytest.raises(TimeoutError):
        _run(labctl, monkeypatch, ["wait-tunnel-up", "0"], {"R1": {TUNNEL: TimeoutError("console")}})


BGP_NEIGHBORS = "show bgp ipv4 unicast neighbors"


def _neighbors(r1_output, r2_output, peers=None, command=BGP_NEIGHBORS):
    peers = peers or {"R1": "1.1.1.2", "R2": "1.1.1.1"}
    return {
        "R1": {f"{command} {peers['R1']}": r1_output},
        "R2": {f"{command} {peers['R2']}": r2_output},
    }


GLOBAL_NEIGHBORS = {"R1": f"{BGP_NEIGHBORS} 1.1.1.2", "R2": f"{BGP_NEIGHBORS} 1.1.1.1"}


def test_check_hold_time_passes_only_when_both_sessions_run_the_fast_timers(labctl, monkeypatch, capsys):
    fast = _neighbors(NEIGHBOR_FAST_TIMERS, NEIGHBOR_FAST_TIMERS)
    code, log = _run(labctl, monkeypatch, ["check-hold-time"], fast)
    assert code == 0
    assert log == _shows(GLOBAL_NEIGHBORS)
    out = capsys.readouterr().out
    for name in ("R1", "R2"):
        reading = f"{name}: negotiated (hold, keepalive) = (9, 3)"
        assert _echoed(name, GLOBAL_NEIGHBORS[name], NEIGHBOR_FAST_TIMERS, reading) in out
    stale = _neighbors(NEIGHBOR_FAST_TIMERS, NEIGHBOR_STALE_TIMERS)
    assert _run(labctl, monkeypatch, ["check-hold-time"], stale)[0] == 1
    reading = "R2: negotiated (hold, keepalive) = (180, 60)"
    assert _echoed("R2", GLOBAL_NEIGHBORS["R2"], NEIGHBOR_STALE_TIMERS, reading) in capsys.readouterr().out


IBGP_PEERS = {"R1": "10.255.255.2", "R2": "10.255.255.1"}


def test_check_ibgp_hold_time_reads_the_loopback_peers(labctl, monkeypatch, capsys):
    fast = _neighbors(NEIGHBOR_FAST_TIMERS, NEIGHBOR_FAST_TIMERS, IBGP_PEERS)
    code, log = _run(labctl, monkeypatch, ["check-ibgp-hold-time"], fast)
    assert code == 0
    commands = {"R1": f"{BGP_NEIGHBORS} 10.255.255.2", "R2": f"{BGP_NEIGHBORS} 10.255.255.1"}
    assert log == _shows(commands)
    out = capsys.readouterr().out
    for name in ("R1", "R2"):
        reading = f"{name}: negotiated (hold, keepalive) = (9, 3)"
        assert _echoed(name, commands[name], NEIGHBOR_FAST_TIMERS, reading) in out
    stale = _neighbors(NEIGHBOR_STALE_TIMERS, NEIGHBOR_FAST_TIMERS, IBGP_PEERS)
    assert _run(labctl, monkeypatch, ["check-ibgp-hold-time"], stale)[0] == 1
    assert "`clear ip bgp 10.255.255.2` on R1" in capsys.readouterr().out


VRF_NEIGHBORS = "show bgp vpnv4 unicast vrf NCV neighbors"


def test_check_vrf_hold_time_reads_the_vrf_neighbors_and_names_the_vrf_clear(labctl, monkeypatch, capsys):
    fast = _neighbors(VRF_NEIGHBOR, VRF_NEIGHBOR, command=VRF_NEIGHBORS)
    code, log = _run(labctl, monkeypatch, ["check-vrf-hold-time"], fast)
    assert code == 0
    commands = {"R1": f"{VRF_NEIGHBORS} 1.1.1.2", "R2": f"{VRF_NEIGHBORS} 1.1.1.1"}
    assert log == _shows(commands)
    out = capsys.readouterr().out
    for name in ("R1", "R2"):
        reading = f"{name}: negotiated (hold, keepalive) = (9, 3)"
        assert _echoed(name, commands[name], VRF_NEIGHBOR, reading) in out
    stale = _neighbors(VRF_NEIGHBOR, NEIGHBOR_STALE_TIMERS, command=VRF_NEIGHBORS)
    assert _run(labctl, monkeypatch, ["check-vrf-hold-time"], stale)[0] == 1
    assert "`clear ip bgp vrf NCV 1.1.1.2` on R1" in capsys.readouterr().out
    # The global check is unchanged: same command, same advice.
    stale = _neighbors(NEIGHBOR_STALE_TIMERS, NEIGHBOR_FAST_TIMERS)
    assert _run(labctl, monkeypatch, ["check-hold-time"], stale)[0] == 1
    assert "`clear ip bgp 1.1.1.2` on R1" in capsys.readouterr().out


OSPF_INTERFACE = "show ip ospf interface Ethernet0/1"


def _interface(r1_output, r2_output):
    return {"R1": {OSPF_INTERFACE: r1_output}, "R2": {OSPF_INTERFACE: r2_output}}


def test_check_dead_time_passes_only_when_both_routers_run_the_fast_timers(labctl, monkeypatch, capsys):
    fast = _interface(OSPF_INTERFACE_FAST, OSPF_INTERFACE_FAST)
    code, log = _run(labctl, monkeypatch, ["check-dead-time"], fast)
    assert code == 0
    assert log == _shows({"R1": OSPF_INTERFACE, "R2": OSPF_INTERFACE})
    out = capsys.readouterr().out
    for name in ("R1", "R2"):
        reading = f"{name}: Ethernet0/1 (hello, dead) = (1, 4)"
        assert _echoed(name, OSPF_INTERFACE, OSPF_INTERFACE_FAST, reading) in out
    for r2, reading in (
        (OSPF_INTERFACE_DEFAULT, "R2: Ethernet0/1 (hello, dead) = (10, 40)"),
        (OSPF_NOT_ENABLED, "R2: Ethernet0/1 (hello, dead) = None"),
    ):
        assert _run(labctl, monkeypatch, ["check-dead-time"], _interface(OSPF_INTERFACE_FAST, r2))[0] == 1
        out = capsys.readouterr().out
        assert _echoed("R2", OSPF_INTERFACE, r2, reading) in out
        assert "expected Hello 1 s and Dead 4 s" in out
        assert "`labctl.py reset` followed by `labctl.py setup-ospf-fast`" in out
    # R1 stale and R2 right fails too: the result is both routers', not the last one read.
    r1_stale = _interface(OSPF_INTERFACE_DEFAULT, OSPF_INTERFACE_FAST)
    assert _run(labctl, monkeypatch, ["check-dead-time"], r1_stale)[0] == 1
    assert "R1: Ethernet0/1 (hello, dead) = (10, 40)" in capsys.readouterr().out


def test_a_check_prints_output_without_a_final_newline_and_empty_output_as_they_came(labctl):
    assert labctl.echoed("R1", "show x", "line") == "R1# show x\nline\n"
    assert labctl.echoed("R1", "show x", "line\n") == "R1# show x\nline\n"
    assert labctl.echoed("R2", "show x", "") == "R2# show x\n\n"


def test_reset_configures_only_the_router_that_needs_it(root, labctl, monkeypatch, capsys):
    dirty = _running(root, "lab-2026-11-20/bgp-holdtimer/post", "R1")
    clean = _running(root, "lab-2026-09-12/routes/pre", "R2")
    answers = {"R1": {"show running-config": dirty}, "R2": {"show running-config": clean}}
    code, log = _run(labctl, monkeypatch, ["reset"], answers)
    assert code == 0
    lines = labctl.reset_lines(dirty)
    assert lines[-1] == "no router bgp 65001"
    assert log == _session("R1", ("execute", "show running-config"), ("configure", lines)) + _session(
        "R2", ("execute", "show running-config")
    )
    assert "R2: nothing to reset" in capsys.readouterr().out


@pytest.mark.parametrize("failing", ["R1", "R2"])
def test_reset_prints_only_the_type_of_a_failed_running_config_read_and_exits_1(
    root, labctl, monkeypatch, capsys, failing
):
    dirty = _running(root, "lab-2026-11-20/bgp-holdtimer/post", "R1")
    answers = {name: {"show running-config": dirty} for name in ("R1", "R2")}
    # Unicon's failure text quotes what the router printed so far: here, a password line.
    answers[failing]["show running-config"] = SubCommandFailure("buffer: 'enable password 0 MARKER-PASSWORD'")
    code, log = _run(labctl, monkeypatch, ["reset"], answers)
    assert code == 1
    configured = [entry for entry in log if entry[1] == "configure"]
    assert configured == ([] if failing == "R1" else [("R1", "configure", labctl.reset_lines(dirty))])
    assert log[-1] == (failing, "disconnect", None)  # it stops at the router that failed
    out = capsys.readouterr().out
    assert f"{failing}: show running-config failed (SubCommandFailure)\n" in out
    assert "MARKER-PASSWORD" not in out


@pytest.mark.parametrize(
    "argv, answers, fail_on",
    [
        (["shut"], SHOWS, {"R1": "configure"}),
        (["setup-bgp"], {}, {"R2": "configure"}),
        (["wait-bgp-up"], {}, {"R1": "execute"}),
        (["check-hold-time"], _neighbors(NEIGHBOR_FAST_TIMERS, ""), {"R2": "execute"}),
        (["check-dead-time"], _interface(OSPF_INTERFACE_FAST, ""), {"R2": "execute"}),
        (["ospf-block"], SHOWS, {"R1": "configure"}),
        (["setup-ibgp"], {}, {"R2": "configure"}),
        (["wait-ibgp-up"], _answers(BGP_SUMMARY, IBGP_UP), {"R2": "execute"}),
        (["check-ibgp-hold-time"], _neighbors(NEIGHBOR_FAST_TIMERS, "", IBGP_PEERS), {"R2": "execute"}),
        (["wait-vrf-gone"], _answers("show vrf", VRF_GONE), {"R2": "execute"}),
        (["setup-vrf"], {}, {"R2": "configure"}),
        (["wait-vrf-bgp-up"], _answers(VRF_SUMMARY, VRF_UP), {"R2": "execute"}),
        (
            ["check-vrf-hold-time"],
            _neighbors(VRF_NEIGHBOR, "", command=VRF_NEIGHBORS),
            {"R2": "execute"},
        ),
        (["vrf-shut"], SHOWS, {"R1": "configure"}),
        (["setup-r3-link"], SHOWS, {"R1": "configure"}),
        (["wait-r3-up"], R3_UP, {"R1": "execute"}),
        (["wait-r3-down"], R3_DOWN, {"R1": "execute"}),
        (["setup-tunnel"], SHOWS, {"R1": "configure"}),
        (["wait-tunnel-down"], {}, {"R1": "execute"}),
    ],
)
def test_a_command_that_raises_still_disconnects_every_router_it_reached(
    labctl, monkeypatch, argv, answers, fail_on
):
    # _run asserts every connect was matched by a disconnect, even as the error propagates.
    with pytest.raises(RuntimeError):
        _run(labctl, monkeypatch, argv, answers, fail_on)


def test_every_command_in_the_table_is_exercised_here(labctl):
    checks = {"check-hold-time", "check-dead-time", "check-ibgp-hold-time", "check-vrf-hold-time", "reset"}
    r1_waits = {"wait-r3-up", "wait-r3-down", "wait-tunnel-up", "wait-tunnel-down"}
    exercised = set(CONFIGURE_COMMANDS) | set(WAIT_COMMANDS) | checks | r1_waits
    exercised |= {"probe", "enable-check", "enable-retry"}
    assert exercised == set(labctl.COMMANDS)


def test_usage_is_the_old_text_with_the_later_commands_added(labctl):
    assert labctl.USAGE == (
        "usage: labctl.py setup-ospf | shut | noshut | wait-full [seconds] | wait-gone [seconds]"
        " | setup-bgp | bgp-shut | bgp-noshut | wait-bgp-up [seconds] | wait-bgp-down [seconds]"
        " | setup-bgp-fast | check-hold-time | bgp-block | bgp-unblock"
        " | setup-ospf-fast | check-dead-time | ospf-block | ospf-unblock | wait-ospf-lost [seconds]"
        " | setup-ibgp | wait-ibgp-up [seconds] | wait-ibgp-down [seconds] | check-ibgp-hold-time"
        " | wait-vrf-gone [seconds] | setup-vrf | wait-vrf-bgp-up [seconds] | wait-vrf-bgp-down [seconds]"
        " | check-vrf-hold-time | vrf-shut | vrf-noshut"
        " | setup-r3-link | wait-r3-up [seconds] | wait-r3-down [seconds] | r3-shut | r3-noshut"
        " | setup-tunnel | wait-tunnel-up [seconds] | wait-tunnel-down [seconds]"
        " | reset | probe | enable-check | enable-retry"
    )


@pytest.mark.parametrize("argv", [[], ["frobnicate"], ["wait-full", "soon"]])
def test_bad_usage_prints_usage_and_exits_2_before_touching_the_lab(labctl, monkeypatch, capsys, argv):
    monkeypatch.setattr(labctl, "load_testbed", lambda path: pytest.fail("the testbed was loaded"))
    assert labctl.main(["labctl.py", *argv]) == 2
    assert capsys.readouterr().out == labctl.USAGE + "\n"


def test_main_reads_sys_argv_when_given_no_arguments(labctl, monkeypatch, capsys):
    monkeypatch.setattr(labctl, "load_testbed", lambda path: pytest.fail("the testbed was loaded"))
    monkeypatch.setattr(sys, "argv", ["labctl.py"])
    assert labctl.main() == 2
    assert capsys.readouterr().out == labctl.USAGE + "\n"


def _documented_in_docstring(doc):
    names = set()
    for line in doc.splitlines():
        if line.startswith("  labctl.py "):
            usage = re.split(r"\s{2,}", line.strip())[0].removeprefix("labctl.py ")
            names |= {word for word in re.split(r"[\s|]+", usage) if word and word != "[seconds]"}
    return names


def test_the_docstring_and_the_readme_list_every_command(root, labctl):
    assert _documented_in_docstring(labctl.__doc__) == set(labctl.COMMANDS)
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    (row,) = [line for line in readme.splitlines() if line.startswith("| `labctl.py` |")]
    assert set(re.findall(r"`([^`]+)`", row)) - {"labctl.py"} == set(labctl.COMMANDS)


def test_testbed_path_defaults_to_the_repository_lab_file_and_honours_ncv_testbed(root, labctl, tmp_path):
    default = root / "testbeds" / "lab.yaml"
    assert labctl.testbed_path({}) == default
    assert labctl.testbed_path({"NCV_TESTBED": ""}) == default
    assert labctl.testbed_path({"NCV_TESTBED": "testbeds/other.yaml"}) == root / "testbeds" / "other.yaml"
    absolute = tmp_path / "elsewhere.yaml"
    assert labctl.testbed_path({"NCV_TESTBED": str(absolute)}) == absolute


def test_main_loads_the_testbed_ncv_testbed_names(labctl, monkeypatch, tmp_path):
    chosen = tmp_path / "second-reservation.yaml"
    monkeypatch.setenv("NCV_TESTBED", str(chosen))
    loaded = []
    monkeypatch.setattr(
        labctl, "load_testbed", lambda path: loaded.append(path) or SimpleNamespace(devices={})
    )
    with pytest.raises(KeyError):  # an empty testbed has no R1; the path is what this checks
        labctl.main(["labctl.py", "shut"])
    assert loaded == [chosen]


PROBE = [
    "show ip interface brief",
    "show vrf",
    "show ip route vrf Mgmt-intf",
    "show ip arp vrf Mgmt-intf",
    "show ip ssh",
    "show users",
    "ping vrf Mgmt-intf 10.10.20.254 repeat 2",
    "ping vrf Mgmt-intf 10.10.20.161 repeat 2",
    "show cdp neighbors",
    "show interfaces Ethernet0/3",
    "show version | include Version",
]


class SubCommandFailure(Exception):
    """Named like the exception Unicon raises when a router answers `% Invalid input`."""


def _probe_answers(name, rejected=None):
    answers = {command: f"{name} answer to {command}\n" for command in PROBE}
    if rejected:
        answers[rejected] = SubCommandFailure("% Invalid input detected at '^' marker.")
    return answers


def _probe_log(name):
    return _session(name, *(("execute", command) for command in PROBE))


def test_probe_sends_exactly_the_read_only_list_to_r1_then_r2_and_never_configures(
    labctl, monkeypatch, capsys
):
    assert list(labctl.PROBE_COMMANDS) == PROBE
    answers = {name: _probe_answers(name) for name in ("R1", "R2")}
    code, log = _run(labctl, monkeypatch, ["probe"], answers)
    assert code == 0
    assert log == _probe_log("R1") + _probe_log("R2")
    assert capsys.readouterr().out == "".join(
        f"{name}# {command}\n{answers[name][command]}" for name in ("R1", "R2") for command in PROBE
    )
    assert not [command for command in PROBE if command.startswith(("conf", "show run"))]


def test_probe_prints_a_rejected_command_with_its_error_and_goes_on(labctl, monkeypatch, capsys):
    answers = {"R1": _probe_answers("R1", rejected="show ip ssh"), "R2": _probe_answers("R2")}
    code, log = _run(labctl, monkeypatch, ["probe"], answers)
    assert code == 0
    assert log == _probe_log("R1") + _probe_log("R2")
    out = capsys.readouterr().out
    assert "R1# show ip ssh: SubCommandFailure: % Invalid input detected at '^' marker.\n" in out
    assert "R1# show users\nR1 answer to show users\n" in out
    assert out.endswith("R2# show version | include Version\nR2 answer to show version | include Version\n")


def test_probe_exits_1_when_it_cannot_connect_and_still_probes_the_other_router(labctl, monkeypatch, capsys):
    answers = {"R2": _probe_answers("R2")}
    code, log = _run(labctl, monkeypatch, ["probe"], answers, fail_on={"R1": "connect"})
    assert code == 1
    assert log == _probe_log("R2")
    assert capsys.readouterr().out.startswith("R1: could not connect: ConnectionError: R1 did not answer\n")


# A refused enable password. On 2026-12-19 three session starts stopped at the probe's router
# connects with `CredentialsExhaustedError: The following credentials have been tried without
# success : ['default']`, which reads like a failed CML login. The five console transcripts of
# those connects (R1 and R2 at 18:16 and 18:30, R2 at 18:48) all have the shape below, between
# Unicon's own marker lines. The lines, times, and path are those of R1's 18:16 connect, without
# the line that names the ssh command, and no password is in it. Extracts of all five are in
# fixtures/lab-2026-12-19/console-extracts, and tests/test_console_extracts.py reads those.
# The first prompt is the CML console server's own, for the CML login: it is not the router's.


class CredentialsExhaustedError(Exception):
    """Named like the exception Unicon raises when every credential it tried was refused."""


EXHAUSTED = "The following credentials have been tried without success : ['default']"
REFUSED_LINE = (
    "{name}: the router refused the enable password (NCV_LAB_PASS). Its console answered and asked "
    "for it after `enable`, so the CML login worked."
)
_CONNECTED = """\
2026-12-19 18:16:13,420: %UNICON-INFO: +++ {name} logfile /tmp/{name}-cli-20261219T181613419.log +++
2026-12-19 18:16:13,420: %UNICON-INFO: +++ Unicon plugin iosxe (unicon.plugins.iosxe) +++
developer@10.10.20.161's password:
2026-12-19 18:16:13,561: %UNICON-INFO: connection to {name}
Connecting to console for {name}
Connected to CML terminalserver.
Escape character is '^]'.
"""
_MARKER = "2026-12-19 18:16:16,754: %UNICON-INFO: +++ {name} with via 'cli': enable +++\n"
_LEARNED = """\
2026-12-19 18:16:16,577: %UNICON-INFO: Storing credentials from default as current_credentials
2026-12-19 18:16:16,579: %UNICON-INFO: Learned hostname(s): '{name}'.
"""


def _transcript(name, *parts):
    return "".join(part.format(name=name) for part in parts)


def refused_transcript(name):
    """The real shape: the user prompt, `enable`, and three password prompts, then nothing."""
    return _transcript(
        name, _CONNECTED, "{name}>\n", _LEARNED, "{name}>\n", _MARKER, "enable\n", "Password: \n" * 3
    )


# Unicon's iosxe mock device at general_exec, refusing a made-up enable password behind
# tests/console_tap.py: the tap's pty puts an escape before each device line, and the mock echoes
# what was typed, so this transcript holds both made-up passwords. A real router echoes nothing.
TYPED = ("made-up-enable-password", "made-up-default-password")
MOCK_REFUSAL = (
    "2026-12-19 21:02:11,101: %UNICON-INFO: +++ Switch(alias=R3) with via 'cli': enable +++\n"
    "enable\n"
    "\x1b[6nPassword: \n"
    f"% Invalid command '{TYPED[0]}'\nValid commands:\n cisco\n"
    "\x1b[6nPassword: \n"
    f"% Invalid command '{TYPED[1]}'\nValid commands:\n cisco\n"
    "\x1b[6nPassword: \n"
)
SYSLOG = "*Dec 19 18:16:17.001: %SYS-5-CONFIG_I: Configured from console by console\n"


@pytest.mark.parametrize("name", ["R1", "R2"])
def test_enable_refused_reads_the_real_refusal(labctl, name):
    assert labctl.enable_refused(refused_transcript(name)) is True


def test_enable_refused_reads_the_mock_refusal_with_its_escapes_and_echo(labctl):
    assert labctl.enable_refused(MOCK_REFUSAL) is True


def test_enable_refused_reads_the_refusal_whatever_ends_its_lines(labctl):
    """A pty gives `\\r\\n`: the transcript Unicon wrote for its mock device behind the tap held
    both bytes. The extracts kept from 2026-12-19 had theirs stripped. Every ending is read the
    same."""
    for ending in ("\r\n", "\r", "\r\r\n"):
        for text in (refused_transcript("R1"), MOCK_REFUSAL):
            assert labctl.enable_refused(text.replace("\n", ending)) is True
        asked_once = _transcript("R1", _CONNECTED, "R1>\n", _MARKER, "enable\nPassword: \nR1#\n")
        assert labctl.enable_refused(asked_once.replace("\n", ending)) is False


@pytest.mark.parametrize(
    ("text", "refused"),
    [
        (refused_transcript("R1"), True),
        (MOCK_REFUSAL, True),
        (_transcript("R1", _CONNECTED, "R1>\n", _MARKER, "enable\nPassword: \nR1#\n"), False),
    ],
    ids=["refused on a router", "refused on a mock", "asked once and let in"],
)
def test_enable_refused_reads_a_transcript_that_holds_both_line_endings(labctl, tmp_path, text, refused):
    """In the real transcripts of 2026-12-21 the lines the device printed end with `\\r\\n` and
    Unicon's own lines with `\\n`. The texts here are the ones above, given those endings: they are
    not those transcripts. Each is read twice. As a string, enable_refused gets both endings, so a
    reader that settles on one ending for the whole text fails there. From a file, as a run reads
    it, _transcript has already turned each `\\r\\n` into `\\n`."""
    mixed = "".join(
        line if "%UNICON-INFO" in line else line.replace("\n", "\r\n")
        for line in text.splitlines(keepends=True)
    )
    assert "enable +++\n" in mixed and "enable\r\n" in mixed  # both endings, each on its own lines
    assert labctl.enable_refused(mixed) is refused
    path = tmp_path / "R1.log"
    path.write_bytes(mixed.encode())
    assert labctl.enable_refused(labctl._transcript(SimpleNamespace(logfile=str(path)))) is refused


def test_a_console_line_between_the_marker_and_enable_does_not_hide_the_refusal(labctl):
    text = _transcript("R1", _CONNECTED, "R1>\n", _MARKER, SYSLOG, "enable\n", "Password: \n" * 3)
    assert labctl.enable_refused(text) is True


def test_only_the_last_enable_marker_counts(labctl):
    """enable-check connects, then sends `disable` and `enable` itself: the refusal follows the
    last marker. A connect that refused once and passed later does not count either, and an
    `enable` typed before the last marker does not stand in for one typed after it."""
    passed_then_refused = _transcript(
        "R1", _CONNECTED, "R1#\n", _MARKER, "enable\nR1#\n", _MARKER, "enable\n", "Password: \n" * 3
    )
    refused_then_passed = _transcript(
        "R1", _CONNECTED, "R1>\n", _MARKER, "enable\n", "Password: \n" * 3, _MARKER, "enable\nR1#\n"
    )
    asked_then_a_bare_prompt = _transcript(
        "R1", _CONNECTED, "R1>\n", _MARKER, "enable\nPassword: \nR1#\n", _MARKER, "Password: \n"
    )
    assert labctl.enable_refused(passed_then_refused) is True
    assert labctl.enable_refused(refused_then_passed) is False
    assert labctl.enable_refused(asked_then_a_bare_prompt) is False


@pytest.mark.parametrize(
    "text",
    [
        "",
        # the console was already at R1#: Unicon's `enable` asked for nothing (R1 at 18:48)
        _transcript("R1", _CONNECTED, "R1#\n", _MARKER, "enable\nR1#\n", _LEARNED, "R1#\n"),
        # user mode, and `enable` gave the enable prompt with no password prompt
        _transcript("R3", _CONNECTED, "R3>\n", _MARKER, "enable\nR3#\n"),
        # asked once, and the password typed was right
        _transcript("R1", _CONNECTED, "R1>\n", _MARKER, "enable\nPassword: \nR1#\n"),
        # a password prompt with no enable marker: the console was left at one
        _transcript("R1", _CONNECTED, "Password: \nPassword: \n"),
        # a console line after the last prompt: not the shape, so today's line stands
        refused_transcript("R1") + SYSLOG,
        # the marker, then prompts, but no `enable` before them
        _transcript("R1", _CONNECTED, _MARKER, "Password: \n"),
        # the CML console server's own prompt last, even after `enable`: it is not the router's
        _transcript("R1", _CONNECTED, "R1>\n", _MARKER, "enable\n", "developer@10.10.20.161's password: \n"),
    ],
    ids=[
        "empty",
        "already-enabled",
        "enabled-without-prompt",
        "asked-once",
        "no-marker",
        "syslog-last",
        "no-enable-line",
        "cml-server-prompt-last",
    ],
)
def test_enable_refused_is_false_for_every_other_shape(labctl, text):
    assert labctl.enable_refused(text) is False


def test_connect_failure_says_the_router_refused_the_enable_password(labctl):
    line = labctl.connect_failure("R2", CredentialsExhaustedError(EXHAUSTED), refused_transcript("R2"))
    assert line == REFUSED_LINE.format(name="R2")


def test_connect_failure_finds_the_error_when_a_later_unicon_wraps_it(labctl):
    for link in ("__cause__", "__context__"):
        outer = RuntimeError("connect failed")
        setattr(outer, link, CredentialsExhaustedError(EXHAUSTED))
        assert labctl.connect_failure("R1", outer, refused_transcript("R1")) == REFUSED_LINE.format(name="R1")


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (ConnectionError("R1 did not answer"), refused_transcript("R1")),
        (CredentialsExhaustedError(EXHAUSTED), ""),
        (CredentialsExhaustedError(EXHAUSTED), _transcript("R1", _CONNECTED, "R1>\n")),
        (ConnectionError("R1 did not answer"), _transcript("R1", _CONNECTED, "Password: \n")),
    ],
    ids=["another-error", "no-transcript", "no-refusal-in-it", "another-error-at-a-password-prompt"],
)
def test_connect_failure_keeps_todays_line_for_anything_else(labctl, error, text):
    assert (
        labctl.connect_failure("R1", error, text) == f"R1: could not connect: {type(error).__name__}: {error}"
    )


def test_no_typed_password_in_a_transcript_reaches_the_line(labctl):
    line = labctl.connect_failure("R3", CredentialsExhaustedError(EXHAUSTED), MOCK_REFUSAL)
    assert line == REFUSED_LINE.format(name="R3")
    assert not [secret for secret in TYPED if secret in line]


class _BrokenLogfile:
    @property
    def logfile(self):
        raise RuntimeError("no connection was ever made")


def test_the_transcript_is_the_devices_logfile_or_empty_and_reading_it_never_raises(labctl, tmp_path):
    path = tmp_path / "R1-cli.log"
    path.write_bytes(refused_transcript("R1").encode() + b"\xff\n")
    assert labctl._transcript(SimpleNamespace(logfile=str(path))).startswith(refused_transcript("R1"))
    assert labctl._transcript(SimpleNamespace()) == ""
    assert labctl._transcript(SimpleNamespace(logfile=None)) == ""
    assert labctl._transcript(SimpleNamespace(logfile=str(tmp_path / "gone.log"))) == ""
    assert labctl._transcript(_BrokenLogfile()) == ""
    assert labctl._seen(_BrokenLogfile()) == labctl._seen(SimpleNamespace()) == (None, 0)
    assert labctl._added(_BrokenLogfile(), (str(path), 4)) == ""


# A console still at a password prompt from an earlier refusal. The first is what R2 gave on 2026-12-22,
# twice, to a connect at once and one 20 s after a refusal
# (fixtures/lab-2026-12-22/console-extracts). The other two are made up: a prompt shown again before the
# refusal, and the words of a router that holds an `enable secret`.
class UniconAuthenticationError(Exception):
    """Named like the exception Unicon raises when a console prints `% Bad passwords`."""


AT_A_PASSWORD_PROMPT = {
    "as-r2-gave-it": _transcript("R2", _CONNECTED, "% Bad passwords\nR2>\n"),
    "prompt-shown-again": _transcript("R2", _CONNECTED, "Password: \n% Bad secrets\nR2>\n"),
    "nothing-shown-first": _transcript("R2", _CONNECTED, "% Bad secrets\nR2>\n"),
}
ASKING_LINE = (
    "{name}: its console was already at a password prompt when it was opened, most likely left there by "
    "an enable password refused a moment ago. This connect never asked for the enable password, so it "
    "does not say whether NCV_LAB_PASS is right. Start again: on the one router where this was seen, the "
    "next connect was accepted. If this line comes back, wait a minute first."
)


@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("shape", AT_A_PASSWORD_PROMPT)
def test_console_was_asking_reads_a_console_opened_at_a_password_prompt(labctl, shape, ending):
    assert labctl.console_was_asking(AT_A_PASSWORD_PROMPT[shape].replace("\n", ending)) is True


@pytest.mark.parametrize(
    "text",
    [
        _transcript("R1", _CONNECTED, "Password: \nPassword: \n"),
        _transcript("R1", _CONNECTED, "\x1b[6nPassword: \n"),
        # Unicon's own lines and a console message can stand between the banner and the prompt
        _transcript("R1", _CONNECTED, _LEARNED.splitlines(True)[0], SYSLOG, "Password: \n"),
        *(
            _transcript("R1", _CONNECTED, f"% {words}\n")
            for words in ("Access denied", "Authentication failed", "Login invalid")
        ),
        # an earlier connect's lines, then one that opened at a prompt
        _transcript("R1", _CONNECTED, "R1>\n", _CONNECTED, "Password: \n"),
    ],
)
def test_console_was_asking_knows_the_other_forms_of_it(labctl, text):
    assert labctl.console_was_asking(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "",
        # no console server's banner: the SSH path, whose own login prompt can read like this
        "Password: \n% Bad secrets\n",
        "developer@10.10.20.161's password: \nPermission denied, please try again.\n",
        # the prompt had timed out before anyone came back, so the console is free
        _transcript("R1", _CONNECTED, "% Password:  timeout expired!\nR1>\n"),
        # a normal connect: the password prompts are the ones its own `enable` met
        _transcript("R1", _CONNECTED, "R1>\n", _MARKER, "enable\nPassword: \nR1#\n"),
        _transcript("R1", _CONNECTED, _MARKER, "enable\nPassword: \nPassword: \nPassword: \n"),
        refused_transcript("R1"),
        refused_transcript("R1") + SYSLOG,
        # an earlier connect opened at a prompt and this one did not
        _transcript("R1", _CONNECTED, "Password: \n", _CONNECTED, "R1>\n"),
    ],
)
def test_console_was_asking_is_false_for_every_other_shape(labctl, text):
    assert labctl.console_was_asking(text) is False


@pytest.mark.parametrize("error", [CredentialsExhaustedError(EXHAUSTED), UniconAuthenticationError("bad")])
@pytest.mark.parametrize("shape", AT_A_PASSWORD_PROMPT)
def test_connect_failure_names_a_console_already_at_a_password_prompt(labctl, error, shape):
    line = labctl.connect_failure("R2", error, AT_A_PASSWORD_PROMPT[shape])
    assert line == ASKING_LINE.format(name="R2")


def test_a_refusal_wins_over_the_password_prompt_the_console_was_opened_at(labctl):
    """Such a connect did ask for the enable password, and the other line says it never did."""
    both = _transcript("R1", _CONNECTED, "Password: \nR1>\n", _MARKER, "enable\n", "Password: \n" * 3)
    error = CredentialsExhaustedError(EXHAUSTED)
    assert labctl.console_was_asking(both) is True
    assert labctl.failed_connect(error, both) == "refused"
    assert labctl.connect_failure("R1", error, both) == REFUSED_LINE.format(name="R1")


def test_no_password_typed_at_a_waiting_console_reaches_the_line(labctl):
    text = _transcript("R2", _CONNECTED, f"Password: \n{TYPED[0]}\n{TYPED[1]}\n% Bad secrets\nR2>\n")
    line = labctl.connect_failure("R2", UniconAuthenticationError(f"after {TYPED[0]}"), text)
    assert line == ASKING_LINE.format(name="R2")


@pytest.mark.parametrize(
    ("before", "added", "error"),
    [
        (refused_transcript("R1"), "", CredentialsExhaustedError(EXHAUSTED)),
        (
            AT_A_PASSWORD_PROMPT["nothing-shown-first"],
            "ssh: connect to host 192.0.2.1 port 22: Connection refused\n",
            UniconAuthenticationError("no console"),
        ),
    ],
    ids=["an-earlier-refusal", "an-earlier-password-prompt"],
)
def test_only_what_this_connect_added_to_the_transcript_is_read(
    labctl, monkeypatch, capsys, tmp_path, before, added, error
):
    """One Unicon device writes all its connects into one transcript, so the last console lines
    in it can be an earlier connect's: a connect that never reached the console adds none."""
    transcript = tmp_path / "R1-cli.log"
    transcript.write_text(before, encoding="utf-8")
    code, _ = _run(
        labctl,
        monkeypatch,
        ["reset"],
        {},
        {"R1": "connect"},
        {"R1": error},
        {"R1": transcript},
        {"R1": added},
    )
    assert code == 1
    assert capsys.readouterr().out == f"R1: could not connect: {type(error).__name__}: {error}\n"


def test_a_transcript_that_is_another_file_after_the_connect_is_read_whole(labctl, tmp_path):
    """Unicon 26.8 adds to the device's first file. One that starts a new file for each connect
    would put the whole of this connect there, however short it is."""
    first, second = tmp_path / "first.log", tmp_path / "second.log"
    first.write_text(refused_transcript("R2") * 3, encoding="utf-8")
    device = SimpleNamespace(logfile=str(first))

    def connect(**kwargs):
        second.write_text(AT_A_PASSWORD_PROMPT["prompt-shown-again"], encoding="utf-8")
        device.logfile = str(second)
        raise UniconAuthenticationError("bad secrets")

    device.connect = connect
    with pytest.raises(labctl.ConnectError) as failed:
        labctl.connect(SimpleNamespace(devices={"R2": device}), "R2")
    assert str(failed.value) == ASKING_LINE.format(name="R2")
    assert failed.value.met == "asking"


def _refusal_on(tmp_path, *names, text=refused_transcript):
    """For each named router: the error it raises, its transcript's path, and what its connect
    adds there. Nothing is written before the connect, as with a real device."""
    errors = {name: CredentialsExhaustedError(EXHAUSTED) for name in names}
    logfiles = {name: tmp_path / f"{name}-cli.log" for name in names}
    return errors, logfiles, {name: text(name) for name in names}


def test_probe_says_which_router_refused_the_enable_password_and_goes_on(
    labctl, monkeypatch, capsys, tmp_path
):
    errors, logfiles, says = _refusal_on(tmp_path, "R1")
    answers = {"R2": _probe_answers("R2")}
    code, log = _run(labctl, monkeypatch, ["probe"], answers, {"R1": "connect"}, errors, logfiles, says)
    assert code == 1
    assert log == _probe_log("R2")
    assert capsys.readouterr().out.startswith(REFUSED_LINE.format(name="R1") + "\n")


@pytest.mark.parametrize("logfile", ["none", "missing"])
def test_probe_keeps_todays_line_when_there_is_no_transcript_to_read(
    labctl, monkeypatch, capsys, tmp_path, logfile
):
    errors = {"R1": CredentialsExhaustedError(EXHAUSTED)}
    logfiles = {"R1": tmp_path / "never-written.log"} if logfile == "missing" else {}
    answers = {"R2": _probe_answers("R2")}
    code, _ = _run(labctl, monkeypatch, ["probe"], answers, {"R1": "connect"}, errors, logfiles)
    assert code == 1
    assert capsys.readouterr().out.startswith(
        f"R1: could not connect: CredentialsExhaustedError: {EXHAUSTED}\n"
    )


def test_reset_ends_with_the_line_and_no_traceback_when_a_router_refuses(
    labctl, monkeypatch, capsys, tmp_path
):
    errors, logfiles, says = _refusal_on(tmp_path, "R1")
    code, log = _run(labctl, monkeypatch, ["reset"], {}, {"R1": "connect"}, errors, logfiles, says)
    assert (code, log) == (1, [])
    assert capsys.readouterr().out == REFUSED_LINE.format(name="R1") + "\n"


def test_a_wait_ends_with_the_line_when_its_second_router_refuses(labctl, monkeypatch, capsys, tmp_path):
    errors, logfiles, says = _refusal_on(tmp_path, "R2")
    code, log = _run(labctl, monkeypatch, ["wait-full"], {}, {"R2": "connect"}, errors, logfiles, says)
    assert (code, log) == (1, [("R1", "connect", None), ("R1", "disconnect", None)])
    assert capsys.readouterr().out == REFUSED_LINE.format(name="R2") + "\n"


ACCEPTED = "{name}: the enable password was accepted"


def _enable_checked(name):
    return _session(name, ("disable", None), ("enable", None))


def test_enable_check_asks_each_router_for_the_enable_password_and_configures_nothing(
    labctl, monkeypatch, capsys
):
    code, log = _run(labctl, monkeypatch, ["enable-check"])
    assert code == 0
    assert log == _enable_checked("R1") + _enable_checked("R2")
    assert capsys.readouterr().out == "".join(ACCEPTED.format(name=name) + "\n" for name in ("R1", "R2"))


def test_enable_check_fails_when_only_r2_refuses_after_r1_passed(labctl, monkeypatch, capsys, tmp_path):
    """A console left in enable mode asks nothing at connect, so the check forces the question
    with `disable` and `enable`; here R2 refuses it."""
    errors, logfiles, says = _refusal_on(tmp_path, "R2")
    code, log = _run(labctl, monkeypatch, ["enable-check"], {}, {"R2": "enable"}, errors, logfiles, says)
    assert code == 1
    assert log == _enable_checked("R1") + _session("R2", ("disable", None))
    out = capsys.readouterr().out
    assert out == ACCEPTED.format(name="R1") + "\n" + REFUSED_LINE.format(name="R2") + "\n"


def test_enable_check_goes_on_to_r2_when_r1_refuses_at_connect(labctl, monkeypatch, capsys, tmp_path):
    errors, logfiles, says = _refusal_on(tmp_path, "R1")
    code, log = _run(labctl, monkeypatch, ["enable-check"], {}, {"R1": "connect"}, errors, logfiles, says)
    assert code == 1
    assert log == _enable_checked("R2")  # R1, never connected, is not disconnected either
    out = capsys.readouterr().out
    assert out == REFUSED_LINE.format(name="R1") + "\n" + ACCEPTED.format(name="R2") + "\n"


def test_enable_check_names_only_the_type_of_another_enable_failure(labctl, monkeypatch, capsys, tmp_path):
    """Unicon's failure messages quote the console's output so far, which can hold what was
    typed, so a failure that is not the refusal is named by its type alone."""
    error = RuntimeError(f"buffer: '% Invalid command {TYPED[0]}'")
    code, _ = _run(labctl, monkeypatch, ["enable-check"], {}, {"R1": "enable"}, {"R1": error})
    assert code == 1
    out = capsys.readouterr().out
    assert out.startswith("R1: disable or enable failed (RuntimeError)\n")
    assert TYPED[0] not in out


def test_enable_check_never_prints_what_a_transcript_holds(labctl, monkeypatch, capsys, tmp_path):
    errors, logfiles, says = _refusal_on(tmp_path, "R1", "R2", text=lambda name: MOCK_REFUSAL)
    code, _ = _run(
        labctl, monkeypatch, ["enable-check"], {}, {"R1": "enable", "R2": "connect"}, errors, logfiles, says
    )
    assert code == 1
    out = capsys.readouterr().out
    assert out == REFUSED_LINE.format(name="R1") + "\n" + REFUSED_LINE.format(name="R2") + "\n"
    assert not [secret for secret in TYPED if secret in out]


# enable-retry. R2 is a fake whose every connect takes the next outcome the test gives, and whose
# log carries the time of each operation, since the times are what this command is about.


class RetryDevice(FakeDevice):
    """R2 for enable-retry. `meets` holds, for each connect in turn, what it adds to the
    transcript and the exception it raises (None: it connects). A connect takes 3 s of the fake
    clock. `prompts` counts the password prompts it shows before `expect` finds none."""

    def __init__(self, clock, logfile, meets, prompts=99, fail_on=None, error=None):
        super().__init__("R2", {}, [], fail_on, error, logfile)
        self.clock, self.meets, self.prompts = clock, list(meets), prompts
        self.settings = SimpleNamespace(POST_DISCONNECT_WAIT_SEC=10)
        self.open = False

    def _note(self, operation, payload=None):
        self.log.append((self.clock.now, operation, payload))

    def connect(self, **kwargs):
        assert not self.open, "a connect on an open connection would prove nothing"
        says, error = self.meets.pop(0)
        with open(self.logfile, "a", encoding="utf-8") as transcript:
            transcript.write(says)
        self._note("connect", type(error).__name__ if error else "works")
        self.clock.now += 3
        if error:
            raise error
        self.open = True

    def disconnect(self):
        assert self.open and self.settings.POST_DISCONNECT_WAIT_SEC == 0
        self.open = False
        self._note("disconnect")

    def disable(self):
        self._note("disable")

    def enable(self):
        if self.fail_on == "enable":
            raise self.error
        self._note("enable")

    def configure(self, lines):
        pytest.fail("enable-retry configures nothing")

    def execute(self, command):
        pytest.fail(f"enable-retry runs no show command, and sent {command!r}")

    def sendline(self, text):
        self._note("sendline", text)

    def expect(self, patterns, timeout):
        self.prompts -= 1
        if self.prompts < 0:
            raise TimeoutError(f"no prompt after {TYPED[0]}")
        assert any(re.search(pattern, "Password: ") for pattern in patterns)
        self._note("expect", timeout)


WORKS = (_transcript("R2", _CONNECTED, "R2>\n", _MARKER, "enable\nPassword: \nR2#\n"), None)
WAITING = (AT_A_PASSWORD_PROMPT["as-r2-gave-it"], UniconAuthenticationError(f"after {TYPED[1]}"))
REFUSED = (refused_transcript("R2"), CredentialsExhaustedError(EXHAUSTED))
NO_CONSOLE = ("ssh: connect to host 192.0.2.1 port 22: Connection refused\n", ConnectionError(TYPED[0]))
REFUSAL = [
    ("disable", None),
    ("sendline", "enable"),
    ("expect", 10),
    ("sendline", "ncv-made-up-1"),
    ("expect", 10),
    ("sendline", "ncv-made-up-2"),
    ("expect", 10),
    ("disconnect", None),
]
STARTS = "R2: the enable password was accepted; now made-up ones are sent on purpose, 3 times"
NOT_BACK = (
    "R2: its console did not take the right enable password again, and may still be at a password "
    "prompt. Wait a minute, then run run-session.sh probe."
)


def _refusal_line(number, wait):
    return f"R2: refusal {number} of 3: two made-up passwords refused; the right one is tried {wait} s later"


def _retry(labctl, monkeypatch, capsys, tmp_path, meets, **device):
    """enable-retry on that R2, with no R1 at all: the exit code, the lines, and R2 itself.
    Checks what holds for every way through: nothing left open and no password in a line."""
    r2 = RetryDevice(labctl.time, tmp_path / "R2-cli.log", meets, **device)
    monkeypatch.setattr(labctl, "load_testbed", lambda path: SimpleNamespace(devices={"R2": r2}))
    code = labctl.main(["labctl.py", "enable-retry"])
    out = capsys.readouterr().out
    assert not r2.open and not r2.meets
    assert not [secret for secret in (*TYPED, *labctl.MADE_UP, "Traceback") if secret in out]
    return code, out.splitlines(), r2


_NOT_ACCEPTED = "not accepted: its console was still at a password prompt (UniconAuthenticationError)"
# What the command printed for the router R2 on 2026-12-22. The stand-in console had taken this course
# before it.
R2_GAVE = [
    STARTS,
    _refusal_line(1, 0),
    f"R2: 0 s after the refusal: {_NOT_ACCEPTED}",
    "R2: 3 s after the refusal: accepted",
    _refusal_line(2, 20),
    f"R2: 20 s after the refusal: {_NOT_ACCEPTED}",
    "R2: 23 s after the refusal: accepted",
    _refusal_line(3, 40),
    "R2: 40 s after the refusal: accepted",
    "R2: done; its console is at its enable prompt",
]


def test_enable_retry_times_the_right_password_after_each_refusal(labctl, monkeypatch, capsys, tmp_path):
    """The course R2 took on 2026-12-22, line for line, with a connect of 3 s: at 0 and 20 s the first
    try meets the open prompt and the next one works, and at 40 s the console is free."""
    meets = [WORKS, WAITING, WORKS, WAITING, WORKS, WORKS]
    code, lines, r2 = _retry(labctl, monkeypatch, capsys, tmp_path, meets)
    assert code == 0
    assert lines == R2_GAVE
    assert r2.log == [
        (0, "connect", "works"),
        (3, "disable", None),
        (3, "enable", None),
        *((3, *sent) for sent in REFUSAL),
        (3, "connect", "UniconAuthenticationError"),
        (6, "connect", "works"),
        *((9, *sent) for sent in REFUSAL),
        (29, "connect", "UniconAuthenticationError"),
        (32, "connect", "works"),
        *((35, *sent) for sent in REFUSAL),
        (75, "connect", "works"),
        (78, "disconnect", None),
    ]


def test_the_readme_quotes_the_password_prompt_line_and_what_r2_gave(labctl, root):
    """scripts/lab/README.md gives the line for a console found at a password prompt as labctl.py prints
    it, wrapped, and the ten lines of enable-retry as one block."""
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    assert f"``{labctl.CONSOLE_ASKING.format(name='R1')}``" in " ".join(readme.split())
    assert "\n" + "".join(f"    {line}\n" for line in R2_GAVE) + "\n" in readme


def test_enable_retry_tells_a_refusal_and_a_console_it_never_reached_apart(
    labctl, monkeypatch, capsys, tmp_path
):
    """The second and third tries follow one that met the open prompt, whose lines are still in
    the transcript; neither may be called a console at a password prompt."""
    meets = [WORKS, WAITING, NO_CONSOLE, WORKS, REFUSED, WORKS, WORKS]
    code, lines, _ = _retry(labctl, monkeypatch, capsys, tmp_path, meets)
    assert code == 0
    assert lines[3:5] == [
        "R2: 3 s after the refusal: no answer (ConnectionError)",
        "R2: 60 s after the refusal: accepted",
    ]
    assert lines[6] == (
        "R2: 20 s after the refusal: refused: its console asked for the enable password and did not "
        "take it (CredentialsExhaustedError)"
    )


def test_enable_retry_stops_when_the_right_password_is_never_taken_again(
    labctl, monkeypatch, capsys, tmp_path
):
    meets = [WORKS, WAITING, WAITING, WAITING]
    code, lines, r2 = _retry(labctl, monkeypatch, capsys, tmp_path, meets)
    assert code == 1
    assert [line.split(" after")[0] for line in lines[2:5]] == ["R2: 0 s", "R2: 3 s", "R2: 60 s"]
    assert lines[5:] == [NOT_BACK]
    assert [entry for entry in r2.log if entry[1] == "sendline"] == [
        (3, "sendline", "enable"),
        (3, "sendline", "ncv-made-up-1"),
        (3, "sendline", "ncv-made-up-2"),
    ]


def test_enable_retry_sends_nothing_wrong_when_the_typed_password_is_refused(
    labctl, monkeypatch, capsys, tmp_path
):
    code, lines, r2 = _retry(
        labctl, monkeypatch, capsys, tmp_path, [REFUSED[:1] + (None,)], fail_on="enable", error=REFUSED[1]
    )
    assert (code, lines) == (1, [REFUSED_LINE.format(name="R2")])
    assert [operation for _, operation, _ in r2.log] == ["connect", "disable", "disconnect"]
    code, lines, r2 = _retry(labctl, monkeypatch, capsys, tmp_path, [REFUSED])
    assert (code, lines) == (1, [REFUSED_LINE.format(name="R2")])
    assert [operation for _, operation, _ in r2.log] == ["connect"]


@pytest.mark.parametrize("prompts", [0, 1, 2])
@pytest.mark.parametrize("comes_back", [True, False])
def test_enable_retry_stops_when_the_refusal_does_not_go_as_expected(
    labctl, monkeypatch, capsys, tmp_path, prompts, comes_back
):
    """The router shows fewer password prompts than three: `enable` asked for nothing, or took a
    made-up answer. One more connect a minute later, and no second refusal."""
    meets = [WORKS, WORKS if comes_back else WAITING]
    code, lines, r2 = _retry(labctl, monkeypatch, capsys, tmp_path, meets, prompts=prompts)
    assert code == 1
    assert lines[:2] == [
        STARTS,
        "R2: sending the made-up passwords did not go as expected (TimeoutError); stopping, with one "
        "more connect in 60 s",
    ]
    assert lines[2].startswith("R2: 60 s after the refusal: " + ("accepted" if comes_back else "not"))
    assert lines[3:] == ([] if comes_back else [NOT_BACK])
    assert [payload for _, operation, payload in r2.log if operation == "sendline"] == [
        "enable",
        "ncv-made-up-1",
        "ncv-made-up-2",
    ][: prompts + 1]


def test_the_readme_names_the_waits_enable_retry_uses(root, labctl):
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    assert (labctl.RETRY_ROUTER, labctl.RETRY_WAITS, labctl.RETRY_LAST) == ("R2", (0, 20, 40), 60)
    assert "0, 20, and 40 s after a refusal" in " ".join(readme.split())
