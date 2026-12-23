"""The next admin-state, r3-ssh, and link-stop runs, rehearsed on the captures of 2026-12-22.

tests/built_captures.py copies each one's recorded stages, so a run's intent, its next prediction in
scripts/lab, ncv, and check_findings.py are put together on what the lab gave. Each test that then
changes a stage, to show that the checker tells the predicted result from the ones close to it, makes
that change up and says so. tests/test_lab_evidence.py holds the recorded runs themselves.
"""

from __future__ import annotations

import json
from unittest.mock import Mock

import pytest
from built_captures import R1_END, R3_END, RECORDED, admin_state, link_stop, r3_ssh
from conftest import ROOT
from test_lab_scripts import _load_script

from ncv.cli import main
from ncv.intent import load_intent
from ncv.normalize import normalize_learn


def _diff(root, tmp_path, run, before, after, intent):
    """ncv diff of two stages in `run` with the intent at that path: its exit and its report."""
    report = tmp_path / f"report-{before}-{after}"
    arguments = ["diff", str(run / before), str(run / after)]
    arguments += ["--intent", str(root / intent), "--report", str(report)]
    return main(arguments), report / "report.json"


def _check(root, report, expect):
    """check_findings.py on that report and an expect file of scripts/lab: its exit."""
    check = _load_script(root, "check_findings.py")
    return check.main(["check_findings.py", str(report), str(root / "scripts" / "lab" / expect)])


# The intents run-admin-state.sh and run-r3-ssh.sh read are kept beside the captures they were made for.
ADMIN_STATE = (RECORDED / "intent-admin-state.yaml", "expect-admin-state.txt")
R3_SSH_INTENT = RECORDED / "intent-r3-ssh.yaml"
MARKED = "; the post snapshot marks it administratively down or deleted"
NOT_MARKED = "; the post snapshot does not mark it administratively down"


def test_the_admin_state_intent_wants_both_interfaces_the_tunnels_source_and_the_far_end_up(root):
    intent = load_intent(root / ADMIN_STATE[0])
    assert (intent.intent_id, intent.devices) == ("devnet-default-lab-admin-state", ("R1", "R2"))
    rules = [(rule.device, rule.name, rule.oper_status, rule.counter_limits) for rule in intent.interfaces]
    assert rules == [
        ("R1", "Ethernet0/1", "up", None),
        ("R1", "Tunnel100", "up", None),
        ("R1", "Ethernet0/0", "up", None),
        ("R2", "Ethernet0/1", "up", None),
    ]
    labctl = _load_script(root, "labctl.py")
    text = (root / ADMIN_STATE[0]).read_text(encoding="utf-8")
    for line in ("tunnel source Ethernet0/0", "tunnel destination 1.1.1.2"):
        assert f'- "{line}"' in text and line in labctl.tunnel_setup_lines()
    # R1's recorded config holds what labctl.py sent, less the line no running config shows
    config = json.loads((root / RECORDED / "admin-state" / "pre" / "config.json").read_text(encoding="utf-8"))
    block = config["R1"]["running"].split("\ninterface Tunnel100\n")[1].split("\n!")[0]
    assert [line.strip() for line in block.splitlines()] == labctl.tunnel_setup_lines()[1:-1]


def test_the_recorded_admin_state_captures_give_the_next_predictions_every_line(root, tmp_path, capsys):
    """Exits 0, 1, and 0, the three findings, both reasons word for word, and the one note."""
    run = admin_state(root, tmp_path / "run")
    intent, expect = ADMIN_STATE
    for after in ("pre", "restored"):
        code, report = _diff(root, tmp_path, run, "pre", after, intent)
        assert code == 0
        assert json.loads(report.read_text(encoding="utf-8"))["findings"] == []
    code, report = _diff(root, tmp_path, run, "pre", "post", intent)
    assert code == 1
    capsys.readouterr()
    assert _check(root, report, expect) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"3 findings and 1 note, as {root / 'scripts' / 'lab' / expect} predicts",
        "2 reasons, word for word as predicted",
    ]


@pytest.mark.parametrize(
    ("name", "enabled", "said"),
    [("Tunnel100", False, MARKED), ("Ethernet0/1", True, NOT_MARKED), ("Tunnel100", None, "")],
    ids=["the tunnel marked as shut", "the shut interface not marked", "no admin state for the tunnel"],
)
def test_the_admin_state_check_fails_when_a_reason_ends_another_way(
    root, tmp_path, capsys, name, enabled, said
):
    """One `enabled` of the recorded post is changed, which is made up. The findings are the predicted
    ones by policy, device, and path in every case, so only the WHY lines can tell these from the
    prediction."""
    run = admin_state(root, tmp_path / "run")
    path = run / "post" / "interface.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["R1"]["interfaces"][name]["enabled"] = enabled
    path.write_text(json.dumps(data), encoding="utf-8")
    code, report = _diff(root, tmp_path, run, "pre", "post", ADMIN_STATE[0])
    assert code == 1
    capsys.readouterr()
    assert _check(root, report, ADMIN_STATE[1]) == 1
    missing, unexpected, summary = capsys.readouterr().out.splitlines()
    finding = f"WHY V_OPER R1 interface.{name}.oper_status {name} must be up, is down"
    assert missing.startswith(f"missing: {finding}; the post snapshot ")
    assert unexpected == f"unexpected: {finding}{said}"
    assert summary.startswith("3 findings and 1 note in ")


# Made up, in the form of the `show interfaces` text Genie ships as test data. What R1 printed for its
# own tunnel on 2026-12-22 is not published, only the record made from it.
TUNNEL_TEXT = """\
Tunnel100 is up, line protocol is {state}
  Hardware is Tunnel
  Internet address is 172.16.100.1/30
  MTU 9976 bytes, BW 100 Kbit/sec, DLY 50000 usec,
     reliability 255/255, txload 1/255, rxload 1/255
  Encapsulation TUNNEL, loopback not set
  Keepalive not set
  Tunnel source 10.10.10.100 (Ethernet0/0), destination 1.1.1.2
  Tunnel protocol/transport GRE/IP
  Last input never, output never, output hang never
  5 minute input rate 0 bits/sec, 0 packets/sec
  5 minute output rate 0 bits/sec, 0 packets/sec
     0 packets input, 0 bytes, 0 no buffer
     0 input errors, 0 CRC, 0 frame, 0 overrun, 0 ignored, 0 abort
     0 packets output, 0 bytes, 0 underruns
"""


@pytest.mark.parametrize("state", ["up", "down"])
def test_genies_parser_gives_r1s_recorded_tunnel_record_for_the_made_up_text(state):
    """The prediction rested on this text before the run. The record it gives is the one R1's Tunnel100
    then had: up in pre, and in post down with `enabled` true."""
    parser = pytest.importorskip("genie.libs.parser.iosxe.show_interface")
    learned = parser.ShowInterfaces(device=Mock()).cli(output=TUNNEL_TEXT.format(state=state))
    records = normalize_learn("R1", "interface", learned)["R1"]["interfaces"]
    stage = "pre" if state == "up" else "post"
    path = ROOT / RECORDED / "admin-state" / stage / "interface.json"
    recorded = json.loads(path.read_text(encoding="utf-8"))
    assert records == {"Tunnel100": recorded["R1"]["interfaces"]["Tunnel100"]}


def test_the_r3_ssh_intent_gives_no_finding_on_r3s_two_recorded_captures(root, tmp_path):
    """What step 6 compares: R3 over the console and R3 over SSH."""
    run = r3_ssh(root, tmp_path / "run")
    code, report = _diff(root, tmp_path, run, "console", "ssh", R3_SSH_INTENT)
    assert code == 0
    assert json.loads(report.read_text(encoding="utf-8"))["findings"] == []


def test_the_r3_ssh_intent_gives_findings_when_r1_left_the_link_shut(root, tmp_path):
    """After a second-platform run that stopped with R1 Ethernet0/3 shut, both paths would still give the
    same data, and R3's rules would not hold. That is the exit 3 the run's header says to read at
    compare_captures.py first. R3's part of that run's recorded post, taken over the console, stands in
    for both paths here."""
    run = r3_ssh(root, tmp_path / "run")
    for path in (root / RECORDED / "second-platform-cat8000v" / "post").glob("*.json"):
        if path.name != "SOURCE.json":
            r3 = json.dumps({"R3": json.loads(path.read_text(encoding="utf-8"))["R3"]})
            for stage in ("console", "ssh"):
                (run / stage / path.name).write_text(r3, encoding="utf-8")
    code, _ = _diff(root, tmp_path, run, "console", "ssh", R3_SSH_INTENT)
    assert code == 1
    compare = _load_script(root, "compare_captures.py")
    assert compare.main(["compare_captures.py", str(run / "console"), str(run / "ssh")]) == 0


LINK_STOP = ("scripts/lab/intent-second-platform-cat8000v.yaml", "expect-link-stop.txt")


@pytest.mark.parametrize(
    ("down", "code", "lines"),
    [
        (None, 0, ["8 findings and 1 note, as {expect} predicts"]),
        (
            R3_END,
            1,
            [
                "unexpected: V_ROUTE R3 routing.vrfs.default.routes.10.1.3.0/24",
                "unexpected: NOTE R3 status GigabitEthernet1 up down",
                "9 findings and 2 notes in {report}; {expect} predicts 8 and 1",
            ],
        ),
        (
            R1_END,
            1,
            [
                "unexpected: V_OPER R1 interface.Ethernet0/3.oper_status",
                "unexpected: V_ROUTE R1 routing.vrfs.default.routes.10.1.3.0/24",
                "10 findings and 1 note in {report}; {expect} predicts 8 and 1",
            ],
        ),
    ],
    ids=["both ends stay up", "R3's end reads down", "R1's end reads down"],
)
def test_the_link_stop_prediction_and_each_other_outcome_its_header_names(
    root, tmp_path, capsys, down, code, lines
):
    """The recorded post, where both ends stayed up, gives the predicted outcome. Each of the two others
    shows as exactly the lines the expect file's header gives for it, on a post with one end changed to
    read down, which is made up."""
    run = link_stop(root, tmp_path / "run", down)
    intent, expect = LINK_STOP
    assert _diff(root, tmp_path, run, "pre", "pre", intent)[0] == 0
    exit_code, report = _diff(root, tmp_path, run, "pre", "post", intent)
    assert exit_code == 1
    capsys.readouterr()
    assert _check(root, report, expect) == code
    names = {"report": report, "expect": root / "scripts" / "lab" / expect}
    assert capsys.readouterr().out.splitlines() == [line.format(**names) for line in lines]
    header = (root / "scripts" / "lab" / expect).read_text(encoding="utf-8")
    for line in lines[:-1]:
        assert f"#      {line.removeprefix('unexpected: ')}\n" in header
    if down == R1_END:
        findings = json.loads(report.read_text(encoding="utf-8"))["findings"]
        (why,) = [finding["why"] for finding in findings if finding["policy_id"] == "V_OPER"]
        assert why == f"Ethernet0/3 must be up, is down{NOT_MARKED}"


def test_the_link_stop_findings_are_the_shut_links_less_what_only_the_shut_end_loses(root):
    """The same link goes away as in the second-platform run. What that run finds and this one does
    not is R1's own interface and its connected route."""
    check = _load_script(root, "check_findings.py")
    predicted = {}
    for name in ("expect-link-stop.txt", "expect-second-platform-cat8000v.txt"):
        text = (root / "scripts" / "lab" / name).read_text(encoding="utf-8")
        predicted[name] = check.parse_expected(text, name)
    stopped, shut = predicted.values()
    assert stopped < shut
    assert sorted(shut - stopped) == [
        ("V_OPER", "R1", "interface.Ethernet0/3.oper_status"),
        ("V_ROUTE", "R1", "routing.vrfs.default.routes.10.1.3.0/24"),
    ]
