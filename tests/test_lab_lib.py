"""scripts/lab/_lib.sh, the helpers the newer run scripts share, run under bash.

Each test sources _lib.sh in a fresh bash and sets by hand the variables lab_init would set
(py, here, run, out, log, unexpected, capturing), so no VPN, testbed, or lab is needed and
lab_init itself is never called. Commands that would reach the lab (`ctl`, `cap`) are replaced
by shell functions that log what they were asked; `compare` runs the real ncv on published
captures, as the rehearsal of the next cat8000v run does. Other tests run run-second-platform.sh
itself up to lab_init, with `ip` replaced so the VPN check fails, to pin the checks it makes
before asking for any login. Others run run-session.sh from a copy of scripts/lab whose run
scripts are stand-ins that log how they were called and exit as a test tells them, with an
interpreter stand-in for labctl.py and cml_lab.py (only `platform-os` reaches the real
cml_lab.py, which reads its platform table without a login or a call, and check_inputs.py runs
for real on the copy's intent and expect files). The probe runs from a
copy with the same interpreter stand-in, and sweep.sh in a new repository of its own. Other tests
run a whole session, `run-session.sh probe second-platform:cat8000v remove-r3` or the command of the
2026-12-22 session as the README gives it, with every script the real one and only the lab replaced: the tools
that reach it log their calls, and `ncv snapshot` copies a published capture (tests/built_captures.py),
with a change a test makes up where it says so. The same stand-ins run run-admin-state.sh,
run-r3-ssh.sh, and run-link-stop.sh alone, and the whole of run-bgp-holdtimer.sh, which does not
source _lib.sh. The module is skipped on Windows, which has no dependable bash on PATH; the Ubuntu
CI jobs run it.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys

import pytest
from built_captures import R1_END, R3_END, RECORDED, admin_state, link_stop, r3_ssh

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="needs bash; Windows has no dependable bash on PATH",
)

LOGINS = ("NCV_CML_USER", "NCV_CML_PASS", "NCV_LAB_PASS", "NCV_SSH_USER", "NCV_SSH_PASS")
LOGINS += ("NCV_SRL_USER", "NCV_SRL_PASS")
# The step lab_warn_if_log_holds_a_password logs, for the log it names.
WARNING = (
    "a password value appears in {}; do not publish it"
    " (a short or common password also matches ordinary text)"
)
PRELUDE = """\
source "$T_LIB"
py=$T_PY here=$T_HERE run=$T_RUN out=$T_OUT log=$T_LOG unexpected=0 capturing=0
"""


def _bash(root, tmp_path, script, env=None, stdin="", trace=False):
    """Run `script` after sourcing _lib.sh; returns the completed process (text mode). The
    login variables are cleared unless `env` sets them, so the caller's shell cannot leak in."""
    run = tmp_path / "captures" / "run"
    run.mkdir(parents=True, exist_ok=True)
    base = {key: value for key, value in os.environ.items() if key not in LOGINS}
    base.update(
        T_LIB=str(root / "scripts" / "lab" / "_lib.sh"),
        T_PY=sys.executable,
        T_HERE=str(root / "scripts" / "lab"),
        T_RUN=str(run),
        T_OUT=str(tmp_path / "out"),
        T_LOG=str(tmp_path / "run.log"),
    )
    base.update(env or {})
    command = ["bash", "-x", "-c", PRELUDE + script] if trace else ["bash", "-c", PRELUDE + script]
    return subprocess.run(command, input=stdin, capture_output=True, text=True, env=base, timeout=60)


def _log(tmp_path):
    path = tmp_path / "run.log"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _pythonpath(root):
    """PYTHONPATH with this checkout's src first, so check_inputs.py, which a script runs with the
    interpreter it is given, imports this ncv however ncv was installed."""
    return os.pathsep.join(filter(None, [str(root / "src"), os.environ.get("PYTHONPATH")]))


def test_expect_exit_logs_each_exit_and_flags_only_an_unpredicted_one(root, tmp_path):
    result = _bash(
        root,
        tmp_path,
        'expect_exit baseline 0 0; echo "u=$unexpected"; expect_exit change 1 0; echo "u=$unexpected"',
    )
    logged = ["baseline exit=0", "change exit=0", "change: expected exit 1"]
    assert result.stdout.splitlines() == [logged[0], "u=0", *logged[1:], "u=1"]
    assert _log(tmp_path).splitlines() == logged


PREDICTED = [("V_ADJ", "R1", "ospf.neighbors.2.2.2.2"), ("V_ADJ", "R2", "ospf.neighbors.1.1.1.1")]


def _report_dir(tmp_path, findings):
    report = tmp_path / "out-change"
    report.mkdir()
    rows = [{"policy_id": p, "device": d, "path": path} for p, d, path in findings]
    (report / "report.json").write_text(json.dumps({"findings": rows}), encoding="utf-8")
    expect = tmp_path / "expect.txt"
    lines = [f"{p} {d} {path}\n" for p, d, path in PREDICTED]
    expect.write_text("# predicted\n" + "".join(lines), encoding="utf-8")
    return {"T_REPORT": str(report), "T_EXPECT": str(expect)}


CHECK = 'expect_findings change "$T_REPORT" "$T_EXPECT"; echo "u=$unexpected"'


def test_expect_findings_passes_when_the_change_found_exactly_the_predicted_findings(root, tmp_path):
    result = _bash(root, tmp_path, CHECK, _report_dir(tmp_path, PREDICTED))
    assert result.stdout.splitlines()[-1] == "u=0"
    assert "2 findings, as " in _log(tmp_path)


def test_expect_findings_flags_a_change_that_exited_1_with_other_findings(root, tmp_path):
    found = [PREDICTED[0], ("V_DRIFT", "R1", "config.running.must_absent")]
    result = _bash(root, tmp_path, CHECK, _report_dir(tmp_path, found))
    assert result.stdout.splitlines()[-1] == "u=1"
    log = _log(tmp_path)
    assert "missing: V_ADJ R2 ospf.neighbors.1.1.1.1" in log
    assert "unexpected: V_DRIFT R1 config.running.must_absent" in log
    assert f"change: findings, reasons, or notes are not the ones {tmp_path / 'expect.txt'} predicts" in log


def test_expect_findings_flags_a_report_that_was_never_written(root, tmp_path):
    env = _report_dir(tmp_path, PREDICTED)
    (tmp_path / "out-change" / "report.json").unlink()
    result = _bash(root, tmp_path, CHECK, env)
    assert result.stdout.splitlines()[-1] == "u=1"


@pytest.mark.parametrize("findings", [PREDICTED, PREDICTED[:1]])
def test_a_report_with_no_report_md_prints_one_line_and_leaves_the_verdict_alone(root, tmp_path, findings):
    """report.md is only what the log shows: check_findings.py reads the notes a file predicts from
    report.json. So with no report.md, unexpected is what the findings make it."""
    result = _bash(root, tmp_path, CHECK, _report_dir(tmp_path, findings))
    report = tmp_path / "out-change"
    line = f'no "Not checked by this intent" notes: {report}/report.md is missing'
    assert result.stdout.splitlines()[-2:] == [line, f"u={0 if findings == PREDICTED else 1}"]
    assert _log(tmp_path).splitlines()[-1] == line


def test_a_report_md_with_no_notes_section_prints_one_line(root, tmp_path):
    env = _report_dir(tmp_path, PREDICTED)
    report = tmp_path / "out-change"
    md = "# Change validation\n\nFindings: **2**\n\n_ncv 0.1.0, report format 1._\n"
    (report / "report.md").write_text(md, encoding="utf-8")
    result = _bash(root, tmp_path, CHECK, env)
    line = f'no "Not checked by this intent" notes: {report}/report.md has no such section'
    assert result.stdout.splitlines()[-2:] == [line, "u=0"]


NEXT_CAT8000V_EXPECT = "scripts/lab/expect-second-platform-cat8000v.txt"
NOTES = [
    "Not checked by this intent (not findings, and not a complete list):",
    "- Devices in the snapshots that the intent does not list: 1",
    "  - `R2`",
    "- Config lines on the intent's devices that differ between the snapshots and that no rule names:",
    "  - `R1`: 1 added, 0 removed",
    "- Interfaces on the intent's devices whose status differs between the snapshots and that no status"
    " rule names: none",
]

# What steps 6, 9, and 11 of run-second-platform.sh run, through the real _lib.sh, on the
# 2026-12-19 captures with the next cat8000v intent: the live path minus the lab.
REHEARSAL = """\
cd "$T_ROOT"
trap lab_cleanup EXIT
run=fixtures/lab-2026-12-19/second-platform-cat8000v
intent=scripts/lab/intent-second-platform-cat8000v.yaml
features=ospf,bgp,routing,interface
compare pre pre baseline; rc=$?
expect_exit baseline 0 "$rc"
compare pre post change; expect_exit change 1 "$?"
expect_findings change "$out-change" "$T_EXPECT"
compare pre restored restored; expect_exit restored 0 "$?"
lab_finish
"""
MADE_UP_LOGINS = {"NCV_CML_PASS": "made-up-cml", "NCV_LAB_PASS": "made-up-enable"}
# The step lab_finish logs before it exits 3.
UNPREDICTED = (
    "the run finished, but a comparison did not give the predicted exit, findings, reasons, or notes"
)


def _in_order(lines, wanted):
    positions = [lines.index(line) for line in wanted]
    return positions == sorted(positions)


def test_the_next_cat8000v_run_rehearsed_on_its_recorded_captures_exits_0_with_its_notes(root, tmp_path):
    """Parts of the next run that need no lab, on the code the session runs: ten findings and two
    notes as predicted, the report's notes after the verdict, no password warning, exit 0."""
    env = {"T_ROOT": str(root), "T_EXPECT": NEXT_CAT8000V_EXPECT, **MADE_UP_LOGINS}
    result = _bash(root, tmp_path, REHEARSAL, env)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = _log(tmp_path).splitlines()
    verdict = f"10 findings and 2 notes, as {NEXT_CAT8000V_EXPECT} predicts"
    assert _in_order(lines, ["baseline exit=0", "change exit=1", verdict, *NOTES, "restored exit=0"])
    assert lines[lines.index(verdict) + 1 : lines.index(verdict) + 1 + len(NOTES)] == NOTES
    assert lines.count(NOTES[0]) == 1
    # the person at the terminal sees the notes too, not only whoever reads the log later
    shown = result.stdout.splitlines()
    assert shown[shown.index(verdict) + 1 : shown.index(verdict) + 1 + len(NOTES)] == NOTES
    assert shown.count(NOTES[0]) == 1
    # the notes stop before the report's footer, in the log and on the terminal
    assert not any(line.startswith("_ncv ") for line in (*lines, *shown))
    run = "fixtures/lab-2026-12-19/second-platform-cat8000v"
    assert lines[-1].endswith(f"done: captures in {run}, reports and log in output/lab/")
    assert "password" not in result.stdout


def test_the_rehearsal_exits_3_when_the_prediction_lacks_r1s_status(root, tmp_path):
    expect = tmp_path / "expect.txt"
    text = (root / NEXT_CAT8000V_EXPECT).read_text(encoding="utf-8")
    kept = [line for line in text.splitlines() if not line.startswith("V_OPER ")]
    assert len(kept) == len(text.splitlines()) - 1
    expect.write_text("\n".join(kept) + "\n", encoding="utf-8")
    env = {"T_ROOT": str(root), "T_EXPECT": str(expect), **MADE_UP_LOGINS}
    result = _bash(root, tmp_path, REHEARSAL, env)
    assert result.returncode == 3
    lines = _log(tmp_path).splitlines()
    unexpected = "unexpected: V_OPER R1 interface.Ethernet0/3.oper_status"
    flagged = f"change: findings, reasons, or notes are not the ones {expect} predicts"
    assert _in_order(lines, [unexpected, flagged, *NOTES, "restored exit=0"])
    assert UNPREDICTED in lines[-1]


def test_the_rehearsal_exits_3_when_only_a_note_differs_from_the_prediction(root, tmp_path):
    """Every finding as predicted, and one note not: a file with a NOTE line predicts them all."""
    expect = tmp_path / "expect.txt"
    text = (root / NEXT_CAT8000V_EXPECT).read_text(encoding="utf-8")
    assert text.count("\nNOTE R1 config +1 -0\n") == 1
    changed = text.replace("\nNOTE R1 config +1 -0\n", "\nNOTE R1 config +2 -0\n")
    expect.write_text(changed, encoding="utf-8")
    env = {"T_ROOT": str(root), "T_EXPECT": str(expect), **MADE_UP_LOGINS}
    result = _bash(root, tmp_path, REHEARSAL, env)
    assert result.returncode == 3
    lines = _log(tmp_path).splitlines()
    verdict = [
        "missing: NOTE R1 config +2 -0",
        "unexpected: NOTE R1 config +1 -0",
        f"10 findings and 2 notes in {tmp_path / 'out'}-change/report.json; {expect} predicts 10 and 2",
        f"change: findings, reasons, or notes are not the ones {expect} predicts",
    ]
    at = lines.index("change exit=1") + 1
    assert lines[at : at + len(verdict) + 1] == [*verdict, NOTES[0]]
    assert UNPREDICTED in lines[-1]


@pytest.mark.parametrize(
    ("checks", "code"),
    [
        ("expect_exit baseline 0 0; expect_exit change 1 1; expect_exit restored 0 0", 0),
        ("expect_exit baseline 0 0; expect_exit change 1 0; expect_exit restored 0 0", 3),
        ('expect_exit change 1 1; expect_findings change "$T_REPORT" "$T_EXPECT"', 3),
    ],
)
def test_lab_finish_exits_0_only_when_every_check_passed_and_3_otherwise(root, tmp_path, checks, code):
    env = _report_dir(tmp_path, PREDICTED[:1])
    result = _bash(root, tmp_path, f"{checks}; lab_finish; echo not-reached", env)
    assert result.returncode == code
    assert "not-reached" not in result.stdout
    assert (UNPREDICTED in result.stdout) is (code == 3)


@pytest.mark.parametrize("name", ["NCV_CML_PASS", "NCV_LAB_PASS", "NCV_SSH_PASS", "NCV_SRL_PASS"])
def test_lab_finish_warns_when_a_password_appears_in_the_log_and_never_prints_it(root, tmp_path, name):
    """lab_init installs `trap lab_cleanup EXIT`, and the exit trap scans the log, once, after
    lab_finish's last line."""
    secret = "s3cr*t[x]?"  # glob characters must match only themselves
    (tmp_path / "run.log").write_text(f"login as developer with {secret}\n", encoding="utf-8")
    env = {"NCV_CML_PASS": "", "NCV_LAB_PASS": "", name: secret}  # an empty password matches nothing
    result = _bash(root, tmp_path, "trap lab_cleanup EXIT; lab_finish", env, trace=True)
    assert result.returncode == 0
    warning = WARNING.format(tmp_path / "run.log")
    assert result.stdout.count(warning) == 1
    assert result.stdout.index("done: captures in ") < result.stdout.index(warning)
    assert _log(tmp_path).count(warning) == 1
    assert secret not in result.stdout + result.stderr


def test_lab_finish_says_nothing_about_passwords_the_log_does_not_hold(root, tmp_path):
    (tmp_path / "run.log").write_text("s3cr\nt\n", encoding="utf-8")
    env = {"NCV_CML_PASS": "s3cret", "NCV_LAB_PASS": "", "NCV_SSH_PASS": "s3cr*t"}
    result = _bash(root, tmp_path, "trap lab_cleanup EXIT; lab_finish", env)
    assert result.returncode == 0
    assert "done: captures in " in result.stdout
    assert "password" not in result.stdout


@pytest.mark.parametrize(
    ("stop", "code"),
    [
        ("exit 1", 1),
        ('step "post capture failed"; exit 1', 1),
        ("lab_not_reachable port 22 refused", 4),
        ("expect_exit change 1 0; lab_finish", 3),
        ("lab_finish", 0),
        ("exit 2", 2),
        # bash's own status, as seen in WSL's bash 5.3.9: 127 here, under `bash -c` without `set -e`,
        # as this test runs it; 1 under `bash -c` after `set -euo pipefail`, and 1 from a script file.
        (': "${T_UNSET:?stopped by an unset variable}"', None),
        ("kill -INT $$; sleep 1", None),  # Ctrl-C: bash runs its exit trap, then dies of the signal
    ],
)
def test_a_run_that_stops_anywhere_scans_its_log_once_and_keeps_its_exit(root, tmp_path, stop, code):
    """A run that stops early used to leave its log unscanned. The exit trap now scans it on every
    exit after lab_init, and an exit trap that ends normally leaves the run's exit as it was: the
    status the same stop gives with no trap."""
    secret = "made-up-enable"
    (tmp_path / "run.log").write_text(f"a tool printed {secret}\n", encoding="utf-8")
    untrapped = _bash(root, tmp_path, f"{stop}; echo not-reached", {"NCV_LAB_PASS": "unused"})
    assert untrapped.returncode != 0 or code == 0
    assert code in (None, untrapped.returncode)
    (tmp_path / "run.log").write_text(f"a tool printed {secret}\n", encoding="utf-8")
    script = f"trap lab_cleanup EXIT; {stop}; echo not-reached"
    result = _bash(root, tmp_path, script, {"NCV_LAB_PASS": secret})
    assert result.returncode == untrapped.returncode
    assert "not-reached" not in result.stdout
    warning = WARNING.format(tmp_path / "run.log")
    assert result.stdout.count(warning) == 1
    assert result.stdout.rstrip().endswith(warning)
    assert secret not in result.stdout + result.stderr


def test_the_exit_trap_warns_after_the_steps_that_stop_a_running_capture(root, tmp_path):
    """cap_stop logs too, so the scan runs last and reads what the capture cleanup added."""
    secret = "made-up-enable"
    (tmp_path / "run.log").write_text(f"{secret}\n", encoding="utf-8")
    script = FAKE_CAP + 'cap_start "ip proto 89"; exit 1'
    result = _bash(root, tmp_path, script, _pcap_env(root, NCV_LAB_PASS=secret))
    assert result.returncode == 1
    log = _log(tmp_path)
    warning = "a password value appears in "
    assert log.count(warning) == 1
    assert log.index("packet timeline of ") < log.index(warning)


def test_lab_ask_asks_again_until_a_password_is_given_exports_it_and_never_traces_it(root, tmp_path):
    script = 'lab_ask NCV_CML_PASS "CML password"; set +x; printenv NCV_CML_PASS'
    result = _bash(root, tmp_path, script, stdin="\n\nhunter2\n", trace=True)
    assert result.returncode == 0
    assert result.stdout == "hunter2\n"
    assert "hunter2" not in result.stderr


@pytest.mark.parametrize(("typed", "value"), [("\n", "developer"), ("alice\n", "alice")])
def test_lab_ask_takes_the_default_user_name_on_an_empty_answer(root, tmp_path, typed, value):
    script = 'lab_ask NCV_CML_USER "CML username" developer; printenv NCV_CML_USER'
    assert _bash(root, tmp_path, script, stdin=typed).stdout == f"{value}\n"


def test_lab_ask_does_not_ask_for_a_login_already_set_and_still_exports_it(root, tmp_path):
    script = 'NCV_LAB_PASS=kept; lab_ask NCV_LAB_PASS "Router enable password"; printenv NCV_LAB_PASS'
    result = _bash(root, tmp_path, script, stdin="")
    assert (result.returncode, result.stdout) == (0, "kept\n")


def test_lab_ask_stops_with_exit_2_when_the_input_closes_before_an_answer(root, tmp_path):
    result = _bash(root, tmp_path, 'lab_ask NCV_CML_PASS "CML password"; echo not-reached', stdin="\n")
    assert result.returncode == 2
    assert "no answer for NCV_CML_PASS: the input closed" in result.stderr
    assert "not-reached" not in result.stdout


def test_lab_ask_accepts_a_last_answer_with_no_trailing_newline(root, tmp_path):
    # read returns 1 at the end of input even when it read a value, as `printf secret |` gives.
    result = _bash(
        root, tmp_path, 'lab_ask NCV_CML_PASS "CML password"; printenv NCV_CML_PASS', stdin="secret"
    )
    assert (result.returncode, result.stdout) == (0, "secret\n")


def test_lab_ask_reads_a_password_without_echoing_it(root):
    # A pipe cannot show whether -s keeps the typed password off the screen, so read the text.
    text = (root / "scripts" / "lab" / "_lib.sh").read_text(encoding="utf-8")
    body = text[text.index("lab_ask() {") : text.index("\n}\n", text.index("lab_ask() {"))]
    no_default = body[body.index("    else\n") :]
    assert 'read -rsp "$prompt: " "$name"' in no_default


def test_lab_ssh_login_asks_for_the_ssh_user_with_cisco_as_default_and_the_password(root, tmp_path):
    script = "lab_ssh_login; printenv NCV_SSH_USER NCV_SSH_PASS"
    assert _bash(root, tmp_path, script, stdin="\nsecret\n").stdout == "cisco\nsecret\n"


# A stand-in for cml_capture.py: logs what it is asked, and on `stop` saves the published
# hold-timer capture as if CML had returned it.
FAKE_CAP = """\
cap() {
  echo "cap $*" >> "$log"
  [ "$1" != stop ] || cp "$T_PCAP" "$2"
  [ "${T_CAP_FAILS:-0}" != 1 ]
}
trap lab_cleanup EXIT
"""


def _pcap_env(root, **extra):
    return {"T_PCAP": str(root / "fixtures" / "lab-2026-11-20" / "bgp-holdtimer-pcap" / "link.pcap"), **extra}


def test_a_run_that_stops_early_stops_its_capture_on_the_way_out_and_keeps_its_exit(root, tmp_path):
    result = _bash(root, tmp_path, FAKE_CAP + 'cap_start "ip proto 89"; exit 1', _pcap_env(root))
    assert result.returncode == 1
    log = _log(tmp_path)
    assert "cap start --filter ip proto 89" in log
    assert "the run stopped with a packet capture running; stopping it" in log
    assert log.count(f"cap stop {tmp_path / 'captures' / 'run' / 'link.pcap'}") == 1
    summary = root / "fixtures" / "lab-2026-11-20" / "bgp-holdtimer-pcap" / "summary.txt"
    pcap_text = (tmp_path / "out-pcap.txt").read_text(encoding="utf-8")
    assert pcap_text.splitlines() == summary.read_text(encoding="utf-8").splitlines()
    assert "no packet timeline" not in log


def test_a_capture_stopped_at_the_end_is_not_stopped_again_on_exit(root, tmp_path):
    result = _bash(root, tmp_path, FAKE_CAP + 'cap_start "ip proto 89"; cap_stop; exit 0', _pcap_env(root))
    assert result.returncode == 0
    log = _log(tmp_path)
    assert log.count("cap stop ") == 1
    assert "stopping it" not in log
    assert "no packet timeline" not in log


NO_TIMELINE = "no packet timeline: link_pcap.py exited {}, and {}-pcap.txt holds what it printed instead"


@pytest.mark.parametrize(("ending", "code"), [("cap_stop; lab_finish", 0), ("exit 1", 1)])
def test_a_capture_link_pcap_refuses_gets_one_step_that_says_so_and_the_run_keeps_its_exit(
    root, tmp_path, ending, code
):
    """link_pcap.py exits 2 on a file that is not a pcap, and its one line lands in the run's
    -pcap.txt. cap_stop then logs one step that names the exit and that file, on the screen and in
    the log, whether the run stops the capture itself and ends with lab_finish (exit 0) or stops
    early and its exit trap stops it (exit 1)."""
    not_a_pcap = tmp_path / "not-a.pcap"
    not_a_pcap.write_bytes(b"not a capture\n")
    result = _bash(
        root, tmp_path, FAKE_CAP + f'cap_start "ip proto 89"; {ending}', {"T_PCAP": str(not_a_pcap)}
    )
    assert result.returncode == code
    step = NO_TIMELINE.format(2, tmp_path / "out")
    log = _log(tmp_path)
    assert (log.count(step), result.stdout.count(step)) == (1, 1)
    assert (tmp_path / "out-pcap.txt").read_text(encoding="utf-8") == "link_pcap.py: not a pcap file\n"
    assert log.index("link_pcap.py: not a pcap file") < log.index(step)


def test_cap_stop_says_so_for_any_exit_of_link_pcap_py_but_0(root, tmp_path):
    """A tool that crashes exits 1, not the 2 of a refusal, and what it printed lands in the run's
    -pcap.txt all the same. A stand-in for link_pcap.py prints one line and exits 1."""
    here = tmp_path / "lab"
    here.mkdir()
    stand_in = 'import sys\n\nprint("link_pcap.py: stopped")\nsys.exit(1)\n'
    (here / "link_pcap.py").write_text(stand_in, encoding="utf-8")
    script = FAKE_CAP + 'cap_start "ip proto 89"; cap_stop; lab_finish'
    result = _bash(root, tmp_path, script, _pcap_env(root, T_HERE=str(here)))
    assert result.returncode == 0
    step = NO_TIMELINE.format(1, tmp_path / "out")
    log = _log(tmp_path)
    assert (log.count(step), result.stdout.count(step)) == (1, 1)
    assert (tmp_path / "out-pcap.txt").read_text(encoding="utf-8") == "link_pcap.py: stopped\n"


# Each run script ends with cap_stop whether or not a capture started, so with none running it
# must do nothing: no call to cml_capture.py and no packet timeline.
NO_CAPTURE = FAKE_CAP + 'cap_start "tcp port 179"; echo "c=$capturing"; cap_stop; exit 1'


def test_ncv_pcap_0_skips_the_capture(root, tmp_path):
    result = _bash(root, tmp_path, NO_CAPTURE, _pcap_env(root, NCV_PCAP="0"))
    assert (result.returncode, result.stdout.splitlines()[-1]) == (1, "c=0")
    assert _log(tmp_path) == ""
    assert not (tmp_path / "out-pcap.txt").exists()


def test_a_capture_that_cannot_start_lets_the_run_go_on_with_nothing_to_stop(root, tmp_path):
    result = _bash(root, tmp_path, NO_CAPTURE, _pcap_env(root, T_CAP_FAILS="1"))
    assert (result.returncode, result.stdout.splitlines()[-1]) == (1, "c=0")
    log = _log(tmp_path)
    assert "cap start --filter tcp port 179" in log
    assert "no packet capture; the run goes on without one" in log
    assert "cap stop" not in log
    assert "packet capture: stop" not in log
    assert not (tmp_path / "out-pcap.txt").exists()


def test_lab_reset_stops_the_run_when_reset_fails(root, tmp_path):
    fake = 'ctl() { echo "ctl $*" >> "$log"; return "$T_CTL"; }\n'
    failed = _bash(root, tmp_path, fake + "lab_reset; echo setup", {"T_CTL": "1"})
    assert failed.returncode == 1
    assert "setup" not in failed.stdout
    assert "reset failed: the lab may still hold an earlier run's configuration" in _log(tmp_path)
    # labctl.py alone asks for no login, so the hint names the command that does
    assert _log(tmp_path).rstrip().endswith("then run bash scripts/lab/run-session.sh reset")
    passed = _bash(root, tmp_path, fake + "lab_reset; echo setup", {"T_CTL": "0"})
    assert (passed.returncode, passed.stdout.splitlines()[-1]) == (0, "setup")


@pytest.mark.parametrize(
    ("script", "message"),
    [
        ("intent=x; snap pre", "set features before snap"),
        ("features=bgp; snap pre", "set intent before compare"),
        ("features=bgp; compare pre post change", "set intent before compare"),
    ],
)
def test_snap_and_compare_refuse_to_start_without_features_and_intent(root, tmp_path, script, message):
    result = _bash(root, tmp_path, f"{script}; echo not-reached")
    assert result.returncode != 0
    assert message in result.stderr
    assert "not-reached" not in result.stdout


# What bash prints when connect() fails at once without a reset: no route on this machine, or an
# ICMP unreachable from a router on the way. Neither means the host answered.
UNREACHABLE = """\
timeout() {
  echo "bash: connect: $T_REASON" >&2
  echo "bash: line 1: /dev/tcp/192.0.2.1/22: $T_REASON" >&2
  return 1
}
"""


def test_lab_tcp_tells_open_refused_unreachable_and_no_answer_apart(root, tmp_path):
    with socket.socket() as listening, socket.socket() as unused:
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        unused.bind(("127.0.0.1", 0))  # bound, never listening: a connect is refused
        opened, refused = listening.getsockname()[1], unused.getsockname()[1]
        script = (
            f'lab_tcp 127.0.0.1 {opened}; echo "rc=$?"; lab_tcp 127.0.0.1 {refused}; echo "rc=$?"; '
            + UNREACHABLE
            + 'lab_tcp 192.0.2.1 22; echo "rc=$?"; '
            + 'T_REASON="No route to host" lab_tcp 192.0.2.1 22; echo "rc=$?"; '
            # what timeout gives when the connect hangs: a filtered or unrouted address
            'timeout() { return 124; }; lab_tcp 192.0.2.1 22; echo "rc=$?"'
        )
        result = _bash(root, tmp_path, script, {"T_REASON": "Network is unreachable"})
    logged = [
        f"127.0.0.1 port {opened}: open",
        f"127.0.0.1 port {refused}: refused",
        "192.0.2.1 port 22: unreachable (Network is unreachable)",
        "192.0.2.1 port 22: unreachable (No route to host)",
        "192.0.2.1 port 22: no answer in 3 s",
    ]
    codes = ["rc=0", "rc=1", "rc=1", "rc=1", "rc=124"]
    assert result.stdout.splitlines() == [line for pair in zip(logged, codes, strict=True) for line in pair]
    assert _log(tmp_path).splitlines() == logged


def test_lab_not_reachable_logs_the_result_and_exits_4(root, tmp_path):
    result = _bash(
        root, tmp_path, 'lab_not_reachable "the management addresses do not both accept"; echo not-reached'
    )
    assert result.returncode == 4
    assert "not-reached" not in result.stdout
    assert "the management addresses do not both accept" in _log(tmp_path)


def _second_platform(root, tmp_path, platform, testbed):
    """run-second-platform.sh up to lab_init, with `ip` replaced by one that fails, so lab_init
    stops at its VPN check (exit 2) before it asks for anything or writes a file."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    fake_ip = bin_dir / "ip"
    fake_ip.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake_ip.chmod(0o755)
    env = {key: value for key, value in os.environ.items() if key not in LOGINS}
    env.update(
        NCV_PYTHON=sys.executable,
        NCV_TESTBED=str(testbed),
        PATH=f"{bin_dir}{os.pathsep}{env['PATH']}",
        PYTHONPATH=os.pathsep.join(filter(None, [str(root / "src"), env.get("PYTHONPATH")])),
    )
    script = root / "scripts" / "lab" / "run-second-platform.sh"
    command = ["bash", str(script), *([platform] if platform else [])]
    return subprocess.run(
        command, capture_output=True, text=True, env=env, timeout=60, stdin=subprocess.DEVNULL
    )


def _r3_testbed(root, tmp_path, r3_os=None):
    """The R3 testbed example, with R3's os changed when `r3_os` is given."""
    text = (root / "testbeds" / "cml-console-r3.yaml.example").read_text(encoding="utf-8")
    if r3_os:
        text = text.replace("  R3:\n    os: nxos\n", f"  R3:\n    os: {r3_os}\n")
    path = tmp_path / "lab-r3.yaml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("platform", ["", "csr1000v"])
def test_the_second_platform_run_refuses_an_unknown_platform_before_anything_else(root, tmp_path, platform):
    result = _second_platform(root, tmp_path, platform, tmp_path / "absent.yaml")
    assert result.returncode == 2
    assert result.stderr == "usage: run-second-platform.sh nxosv9000|cat8000v|iosv\n"
    assert "VPN" not in result.stdout


def test_the_second_platform_run_refuses_a_missing_testbed_naming_the_example(root, tmp_path):
    result = _second_platform(root, tmp_path, "iosv", tmp_path / "absent.yaml")
    assert result.returncode == 2
    assert "absent.yaml is missing: copy testbeds/cml-console-r3.yaml.example to it" in result.stderr


@pytest.mark.parametrize(("platform", "r3_os"), [("iosv", None), ("nxosv9000", "iosxe"), ("cat8000v", "ios")])
def test_the_second_platform_run_refuses_a_testbed_whose_r3_has_another_os(root, tmp_path, platform, r3_os):
    result = _second_platform(root, tmp_path, platform, _r3_testbed(root, tmp_path, r3_os))
    assert result.returncode == 2
    assert f"gives R3 os {r3_os or 'nxos'}, but {platform} needs os " in result.stderr
    assert "VPN" not in result.stdout


@pytest.mark.parametrize(("platform", "r3_os"), [("nxosv9000", None), ("cat8000v", "iosxe"), ("iosv", "ios")])
def test_the_second_platform_run_goes_on_to_lab_init_when_the_testbed_fits(root, tmp_path, platform, r3_os):
    result = _second_platform(root, tmp_path, platform, _r3_testbed(root, tmp_path, r3_os))
    assert result.returncode == 2
    assert result.stderr == ""
    assert result.stdout == "The sandbox VPN is not connected. Start openconnect first.\n"


def test_lab_testbed_os_reads_one_devices_os_and_nothing_for_a_device_it_lacks(root, tmp_path):
    testbed = tmp_path / "tb.yaml"
    testbed.write_text(
        "devices:\n  R1:\n    type: router\n    os: iosxe\n  R3:\n    connections: {}\n  R4:\n    os: nxos\n",
        encoding="utf-8",
    )
    script = 'for d in R1 R3 R4 R9; do echo "$d=$(lab_testbed_os "$T_TB" "$d")"; done'
    result = _bash(root, tmp_path, script, {"T_TB": str(testbed)})
    assert result.stdout.splitlines() == ["R1=iosxe", "R3=", "R4=nxos", "R9="]


# Every script answers -h with its header and starts nothing: `ip` fails here, so a script that
# went on would print the VPN message, and stdin is closed, so one that prompted would show it.
NO_ARGUMENT_SCRIPTS = (
    "probe.sh",
    "run-ospf-deadtimer.sh",
    "run-ibgp.sh",
    "run-bgp-vrf.sh",
    "run-admin-state.sh",
    "run-ssh-path.sh",
    "run-r3-ssh.sh",
    "run-link-stop.sh",
)


def _run_script(root, tmp_path, script, *arguments, relative=False):
    """Run a script from scripts/lab; `relative` runs it as `bash <script>` from that directory."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "ip").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (bin_dir / "ip").chmod(0o755)
    env = {key: value for key, value in os.environ.items() if key not in (*LOGINS, "NCV_TESTBED")}
    env.update(NCV_PYTHON=sys.executable, PATH=f"{bin_dir}{os.pathsep}{env['PATH']}")
    lab = root / "scripts" / "lab"
    command = ["bash", script if relative else str(lab / script), *arguments]
    return subprocess.run(
        command, capture_output=True, text=True, env=env, timeout=60, stdin=subprocess.DEVNULL, cwd=lab
    )


@pytest.mark.parametrize("script", [*NO_ARGUMENT_SCRIPTS, "run-second-platform.sh", "run-session.sh"])
@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_every_script_answers_h_with_its_header_and_starts_nothing(root, tmp_path, script, flag):
    result = _run_script(root, tmp_path, script, flag)
    header = (root / "scripts" / "lab" / script).read_text(encoding="utf-8").splitlines()[1]
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines()[0] == header.removeprefix("# ")
    assert "The sandbox VPN is not connected" not in result.stdout
    assert not any(line.startswith("#") for line in result.stdout.splitlines())
    assert "set -uo pipefail" not in result.stdout  # the header ends at the first line of code


@pytest.mark.parametrize("script", [*NO_ARGUMENT_SCRIPTS, "run-second-platform.sh", "run-session.sh"])
def test_h_finds_the_header_when_the_script_was_named_by_a_relative_path(root, tmp_path, script):
    # run-session.sh has changed to the repository root before it reads -h
    result = _run_script(root, tmp_path, script, "-h", relative=True)
    header = (root / "scripts" / "lab" / script).read_text(encoding="utf-8").splitlines()[1]
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines()[0] == header.removeprefix("# ")


@pytest.mark.parametrize("script", NO_ARGUMENT_SCRIPTS)
def test_a_script_that_takes_no_arguments_refuses_one_before_anything_else(root, tmp_path, script):
    result = _run_script(root, tmp_path, script, "ibgp")
    assert result.returncode == 2
    assert result.stderr == f"usage: {script} takes no arguments; -h prints what it does\n"
    assert result.stdout == ""


# run-session.sh: one login for a whole session. Each stand-in run script logs one line to
# $T_CALLS (its name, its arguments, its NCV_STAMP, and which logins it found set), writes two
# step lines to the log lab_init would give it, and exits with the code in $T_CODES/<name>. A
# stand-in told to fail first writes the steps lab_cleanup adds after the failing step when a
# packet capture was running, as a real run that stops early after cap_start does, and then the
# password warning lab_cleanup adds last. With $T_CODES/<name>-no-capture it writes only the
# warning, as lab_cleanup does when no capture was running. With $T_CODES/<name>-unset it turns
# on `set -u` after its two steps and reads a variable nothing set, so bash stops it there.
SESSION_RUNS = {
    "probe.sh": "probe",
    "run-ospf-deadtimer.sh": "ospf-deadtimer",
    "run-ibgp.sh": "ibgp",
    "run-bgp-vrf.sh": "bgp-vrf",
    "run-admin-state.sh": "admin-state",
    "run-ssh-path.sh": "ssh-path",
    "run-second-platform.sh": "second-platform",
    "run-r3-ssh.sh": "r3-ssh",
    "run-link-stop.sh": "link-stop",
}
STAND_IN_RUN = """#!/usr/bin/env bash
set_logins="$NCV_CML_USER/${{NCV_CML_PASS:+set}}/${{NCV_LAB_PASS:+set}}/${{NCV_SSH_PASS:+set}}"
echo "{run} $* stamp=$NCV_STAMP logins=$set_logins" >> "$T_CALLS"
mkdir -p output/lab
log="output/lab/{run}-$NCV_STAMP.log"
printf '== 12:00:00 1/2 setup\\n== 12:00:01 2/2 the step it stopped at\\n' >> "$log"
[ ! -f "$T_CODES/{run}-interrupt" ] || kill -INT "$PPID"
if [ -f "$T_CODES/{run}-unset" ]; then
  set -uo pipefail
  echo "$T_NEVER_SET"
fi
if [ -f "$T_CODES/{run}" ]; then
  if [ ! -f "$T_CODES/{run}-no-capture" ]; then
    pcap="captures/{run}-$NCV_STAMP/link.pcap"
    printf '== 12:00:02 the run stopped with a packet capture running; stopping it\\n' >> "$log"
    printf '== 12:00:03 packet capture: stop and save %s\\n' "$pcap" >> "$log"
    printf '== 12:00:04 packet timeline of %s\\n' "$pcap" >> "$log"
  fi
  warning="a password value appears in $log; do not publish it"
  printf '== 12:00:05 %s (a short or common password also matches ordinary text)\\n' "$warning" >> "$log"
  exit "$(cat "$T_CODES/{run}")"
fi
exit 0
"""
STAND_IN_PYTHON = """#!/usr/bin/env bash
script=$(basename "$1"); shift
echo "py $script $*" >> "$T_CALLS"
code() { if [ -f "$T_CODES/$1" ]; then exit "$(cat "$T_CODES/$1")"; fi; exit 0; }
case "$script $1" in
  "cml_lab.py platform-os") exec "$T_REAL_PY" "$T_REAL_LAB/cml_lab.py" "$@" ;;
  "check_inputs.py "* | "keep_transcripts.py "*) exec "$T_REAL_PY" "$T_REAL_LAB/$script" "$@" ;;
  "cml_lab.py check-login") echo "the CML login was accepted"; code check-login ;;
  "labctl.py reset") echo "R1: nothing to reset"; code reset ;;
  "labctl.py enable-retry") echo "R2: 0 s after the refusal: accepted"; code enable-retry ;;
  "labctl.py enable-check")
    echo "enable-check read ${NCV_TESTBED:-no NCV_TESTBED}"
    [ -z "${T_LEAK:-}" ] || echo "$NCV_LAB_PASS"  # a tool that printed a password by mistake
    # Ctrl-C goes to the whole process group: the session, this tool, and its tee
    [ ! -f "$T_CODES/enable-check-interrupt" ] || { kill -INT 0; sleep 5; }
    code enable-check ;;
  "cml_lab.py remove-r3") echo "R3 is not in default-lab; nothing to remove"; code remove-r3 ;;
  "cml_lab.py inspect") echo "answer: R1 Ethernet0/3 is free"; code inspect ;;
  "labctl.py probe")
    [ -z "${T_LEAK:-}" ] || echo "$NCV_LAB_PASS"
    code probe ;;
esac
exit 99
"""
TYPED = "\n\nfirst-secret\nenable-secret\n"  # the default CML user, an empty password, then both
SECRETS = ("first-secret", "enable-secret", "ssh-secret")
PREDICTED_EXITS_AND_FINDINGS = (
    "every comparison gave the predicted exit and the change comparison gave exactly the predicted findings"
)


def _session(
    root,
    tmp_path,
    names,
    codes=None,
    stdin=TYPED,
    trace=False,
    vpn=True,
    testbeds=None,
    extra_env=None,
    without=(),
    files=None,
    transcripts=None,
    runs=None,
):
    """Run a copy of run-session.sh with stand-ins; returns (process, calls, session log).
    `testbeds` maps a file name to the text to put in the copy's testbeds/; without a
    `lab.yaml` there, a session whose first run reaches R1 and R2 through it skips the enable
    check. `extra_env` adds to the environment. `without` names files left out of the copy's
    scripts/lab, `files` maps a file name to the text to put there in its place, and `runs` maps a
    run script to the text of a stand-in of the test's own.
    `transcripts` maps a file name to the text to put in the folder the session looks for
    Unicon's transcripts in, empty by default, so that no test reads the real /tmp. Only
    `platform-os`, check_inputs.py, and keep_transcripts.py reach the real scripts, and the calls
    returned leave them out."""
    lab = tmp_path / "scripts" / "lab"
    lab.mkdir(parents=True)
    (tmp_path / "testbeds").mkdir()
    for name, text in (testbeds or {}).items():
        (tmp_path / "testbeds" / name).write_text(text, encoding="utf-8")
    for name in ("run-session.sh", "_lib.sh"):
        shutil.copy(root / "scripts" / "lab" / name, lab / name)
    # what a second-platform name and link-stop need before any prompt, as the session checks it
    for pattern in ("intent-second-platform-*.yaml", "expect-second-platform-*.txt", "expect-link-stop.txt"):
        for path in (root / "scripts" / "lab").glob(pattern):
            if path.name not in without:
                shutil.copy(path, lab / path.name)
    for name, text in (files or {}).items():
        (lab / name).write_text(text, encoding="utf-8")
    for script, run in SESSION_RUNS.items():
        text = (runs or {}).get(script, STAND_IN_RUN.format(run=run))
        (lab / script).write_text(text, encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("ip", f"#!/bin/sh\nexit {0 if vpn else 1}\n"), ("python", STAND_IN_PYTHON)):
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    code_dir = tmp_path / "codes"
    code_dir.mkdir()
    for name, code in (codes or {}).items():
        (code_dir / name).write_text(str(code), encoding="utf-8")
    folder = tmp_path / "transcripts"
    folder.mkdir()
    for name, text in (transcripts or {}).items():
        (folder / name).write_text(text, encoding="utf-8")
    calls = tmp_path / "calls.txt"
    env = {key: value for key, value in os.environ.items() if key not in (*LOGINS, "NCV_TESTBED")}
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{env['PATH']}",
        NCV_PYTHON=str(bin_dir / "python"),
        NCV_STAMP="t",
        NCV_TRANSCRIPTS=str(folder),
        T_CALLS=str(calls),
        T_CODES=str(code_dir),
        T_REAL_PY=sys.executable,
        T_REAL_LAB=str(root / "scripts" / "lab"),
        PYTHONPATH=os.pathsep.join(filter(None, [str(root / "src"), env.get("PYTHONPATH")])),
    )
    env.update(extra_env or {})
    command = ["bash", *(["-x"] if trace else []), str(lab / "run-session.sh"), *names]
    # A process group of its own, so that a stand-in's Ctrl-C does not reach the test run.
    result = subprocess.run(
        command, input=stdin, capture_output=True, text=True, env=env, timeout=60, start_new_session=True
    )
    session_log = tmp_path / "output" / "lab" / "session-t.log"
    logged = session_log.read_text(encoding="utf-8") if session_log.exists() else ""
    called = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    real = ("platform-os", "check_inputs.py", "keep_transcripts.py")
    return result, [line for line in called if not any(name in line for name in real)], logged


def _row(text, name, code):
    """The table line for one run: its name, its exit, and the meaning that follows them."""
    return next(line for line in text.splitlines() if line.split()[:2] == [name, str(code)])


@pytest.mark.parametrize(
    "names",
    [["frobnicate"], ["probe", "second-platform:csr1000v"], ["second-platform"], ["second-platform:"]],
)
def test_the_session_refuses_an_unknown_name_or_platform_before_any_prompt(root, tmp_path, names):
    result, calls, logged = _session(root, tmp_path, names)
    assert result.returncode == 2
    assert "usage: run-session.sh [name ...]" in result.stderr
    assert "password" not in result.stderr.lower()
    assert (calls, logged) == ([], "")


def _lab_testbed(root):
    """The console testbed, as the session copy's testbeds/lab.yaml."""
    return {"lab.yaml": (root / "testbeds" / "cml-console.yaml.example").read_text(encoding="utf-8")}


def test_the_session_asks_once_asks_again_for_an_empty_password_and_runs_the_default_order(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, [], testbeds=_lab_testbed(root))
    assert result.returncode == 0
    # read shows no prompt when the input is not a terminal, but each hidden answer ends with a
    # newline on stderr: two for the CML password (the empty one, then the real one), one for
    # the enable password, and none for an SSH password nobody named a run for.
    assert result.stderr == "\n" * 3
    logins = "logins=developer/set/set/"
    assert calls == [
        "py cml_lab.py check-login",
        "py labctl.py enable-check",
        f"probe  stamp=t-1 {logins}",
        f"ospf-deadtimer  stamp=t-2 {logins}",
        f"ibgp  stamp=t-3 {logins}",
        f"bgp-vrf  stamp=t-4 {logins}",
        "py labctl.py reset",
    ]
    assert "the probe finished: read its three answers in its log" in _row(logged, "probe", 0)
    for name in ("ospf-deadtimer", "ibgp", "bgp-vrf"):
        assert _row(logged, name, 0).endswith(PREDICTED_EXITS_AND_FINDINGS)
    assert "log: output/lab/ibgp-t-3.log" in logged
    assert "log: output/lab/session-t.log" in logged  # reset's output is in the session log
    assert "R1: nothing to reset" in logged
    assert "matched" not in logged
    assert logged.split("session finished")[1] in result.stdout  # the table is on the screen too
    for secret in SECRETS:
        assert secret not in result.stdout + result.stderr + logged


def test_a_refused_cml_login_stops_the_session_before_any_run(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, [], {"check-login": 1})
    assert result.returncode == 2
    assert calls == ["py cml_lab.py check-login"]
    assert "the CML login did not work (see the line above); nothing ran" in logged


def test_the_session_refuses_to_start_without_the_vpn_before_any_prompt(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, [], vpn=False)
    assert (result.returncode, calls, logged) == (2, [], "")
    assert result.stdout == "The sandbox VPN is not connected. Start openconnect first.\n"
    assert "password" not in result.stderr.lower()


def _after(text, row):
    """The line under a table row."""
    lines = text.splitlines()
    return lines[lines.index(row) + 1].strip()


def test_a_run_that_stops_early_shows_where_and_the_session_goes_on(root, tmp_path):
    codes = {"ospf-deadtimer": 127, "ibgp": 1, "bgp-vrf": 3}
    result, calls, logged = _session(root, tmp_path, [], codes)
    assert result.returncode == 3
    assert [line.split()[0] for line in calls] == ["py", "probe", "ospf-deadtimer", "ibgp", "bgp-vrf", "py"]
    assert _row(logged, "ospf-deadtimer", 127).endswith("unexpected (127)")
    assert _row(logged, "ibgp", 1).endswith("stopped early")
    # the failed step, not the capture cleanup the stand-in wrote after it
    assert _after(logged, _row(logged, "ibgp", 1)) == "where it stopped: 12:00:01 2/2 the step it stopped at"
    assert _row(logged, "bgp-vrf", 3).endswith(
        "ran to the end, but a comparison, the findings, a reason, or the notes differed from the prediction:"
        " read the report"
    )
    assert "to go on" not in logged


def test_where_it_stopped_names_the_failing_step_not_the_password_warning_after_it(root, tmp_path):
    """With no packet capture running, the exit trap's password warning is the last `== ` line of
    the run's log, after the step that failed."""
    result, calls, logged = _session(root, tmp_path, ["ibgp"], {"ibgp": 1, "ibgp-no-capture": 1})
    assert result.returncode == 3
    runlog = (tmp_path / "output" / "lab" / "ibgp-t-1.log").read_text(encoding="utf-8")
    assert runlog.splitlines()[-1].startswith("== 12:00:05 a password value appears in ")
    assert "packet capture" not in runlog
    assert _after(logged, _row(logged, "ibgp", 1)) == "where it stopped: 12:00:01 2/2 the step it stopped at"


def test_a_run_that_an_unset_variable_stops_shows_as_stopped_early_with_where_it_stopped(root, tmp_path):
    """The session runs each run script as a file, and bash stops a file that reads an unset
    variable under `set -u` with exit 1, so the table reads it as any run that stopped early."""
    result, calls, logged = _session(root, tmp_path, ["ibgp"], {"ibgp-unset": 1})
    assert result.returncode == 3
    assert "T_NEVER_SET: unbound variable" in result.stderr
    (row,) = [line for line in logged.splitlines() if line.startswith("ibgp ")]
    assert row.split()[:2] == ["ibgp", "1"]
    assert row.endswith("stopped early")
    assert _after(logged, row) == "where it stopped: 12:00:01 2/2 the step it stopped at"


def test_the_session_stops_at_the_first_exit_2_and_prints_the_rest_as_a_command(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, [], {"ospf-deadtimer": 2})
    assert result.returncode == 1
    assert [line.split()[0] for line in calls] == ["py", "probe", "ospf-deadtimer"]
    assert _row(logged, "ospf-deadtimer", 2).endswith("could not start")
    command = "bash scripts/lab/run-session.sh ospf-deadtimer ibgp bgp-vrf reset"
    hint = f"to go on once the cause is fixed: {command}"
    for text in (result.stdout, logged):
        assert hint in text
        assert "the next labctl.py reset clears whatever the stopped run left on R1 and R2." in text


def test_a_failed_probe_stops_the_session(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, [], {"probe": 1})
    assert result.returncode == 1
    assert [line.split()[0] for line in calls] == ["py", "probe"]
    assert _row(logged, "probe", 1).endswith(
        "the CML login, a console connection, or the enable password failed: read its log"
    )
    # the probe ran to its end, so it has no step it stopped at
    assert _after(logged, _row(logged, "probe", 1)) == "log: output/lab/probe-t-1.log"
    assert "where it stopped" not in logged
    assert "bash scripts/lab/run-session.sh probe ospf-deadtimer ibgp bgp-vrf reset" in logged
    stop = "the probe failed: the runs need the same CML login, console connection, and enable password"
    assert f"{stop}, so the session stops" in logged


def _testbeds(root, r3_os="ios"):
    """The SSH testbed and the R3 testbed with R3's os set, as the session copy's testbeds/."""
    r3 = (root / "testbeds" / "cml-console-r3.yaml.example").read_text(encoding="utf-8")
    return {
        "lab-ssh.yaml": (root / "testbeds" / "cml-ssh.yaml.example").read_text(encoding="utf-8"),
        "lab-r3.yaml": r3.replace("  R3:\n    os: nxos\n", f"  R3:\n    os: {r3_os}\n"),
    }


def test_ssh_path_and_second_platform_get_what_they_need_and_exit_4_is_a_result(root, tmp_path):
    typed = "\nfirst-secret\nenable-secret\n\nssh-secret\n"  # the SSH user defaults to cisco
    names = ["ssh-path", "second-platform:iosv"]
    result, calls, logged = _session(
        root, tmp_path, names, {"ssh-path": 4}, stdin=typed, trace=True, testbeds=_testbeds(root)
    )
    assert result.returncode == 3
    assert calls[1:] == [
        "ssh-path  stamp=t-1 logins=developer/set/set/set",
        "second-platform iosv stamp=t-2 logins=developer/set/set/set",
    ]
    assert _row(logged, "ssh-path", 4).endswith(
        "the management addresses do not both accept TCP port 22 in this sandbox (a result)"
    )
    assert "log: output/lab/second-platform-t-2.log" in logged
    for secret in SECRETS:  # bash -x traced the whole session script
        assert secret not in result.stdout + result.stderr + logged


def test_r3_ssh_needs_no_ssh_login_and_its_exit_4_names_r3(root, tmp_path):
    """Its login is R3's admin user with the enable password, so the session asks for three logins
    and no more, and its exit 4 is about R3's address, not the routers'."""
    result, calls, logged = _session(root, tmp_path, ["r3-ssh", "r3-ssh"], {"r3-ssh": 4})
    assert result.returncode == 3
    assert calls[1:] == [
        "r3-ssh  stamp=t-1 logins=developer/set/set/",
        "r3-ssh  stamp=t-2 logins=developer/set/set/",
    ]
    said = "R3's management address does not accept TCP port 22 (a result)"
    assert _row(logged, "r3-ssh", 4).endswith(said)


def test_ctrl_c_prints_the_table_so_far_and_the_command_to_go_on(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, [], {"ibgp-interrupt": 1})
    assert result.returncode == 130
    assert [line.split()[0] for line in calls] == ["py", "probe", "ospf-deadtimer", "ibgp"]
    assert _row(logged, "ospf-deadtimer", 0)
    assert _row(logged, "ibgp", "interrupted").endswith("interrupted by Ctrl-C")
    assert "bash scripts/lab/run-session.sh ibgp bgp-vrf reset" in result.stdout


@pytest.mark.parametrize(
    ("names", "missing", "message"),
    [
        (
            ["ospf-deadtimer", "ssh-path", "reset"],
            "lab-ssh.yaml",
            "testbeds/lab-ssh.yaml is missing: copy testbeds/cml-ssh.yaml.example to it",
        ),
        (
            ["ospf-deadtimer", "second-platform:iosv", "reset"],
            "lab-r3.yaml",
            "testbeds/lab-r3.yaml is missing: copy testbeds/cml-console-r3.yaml.example to it, "
            "with R3's entry for iosv.",
        ),
        (
            ["probe", "admin-state", "link-stop", "remove-r3", "reset", "enable-retry"],
            "lab-r3.yaml",
            "testbeds/lab-r3.yaml is missing: copy testbeds/cml-console-r3.yaml.example to it, "
            "with R3's entry for cat8000v.",
        ),
    ],
)
def test_the_session_refuses_a_missing_testbed_before_any_prompt(root, tmp_path, names, missing, message):
    testbeds = {name: text for name, text in _testbeds(root).items() if name != missing}
    result, calls, logged = _session(root, tmp_path, names, testbeds=testbeds)
    assert result.returncode == 2
    assert message in result.stderr
    assert (calls, logged) == ([], "")  # not even the runs named before it


def test_the_session_refuses_an_r3_testbed_of_another_platform_before_any_prompt(root, tmp_path):
    # the example ships R3 as nxos, while the README says to try iosv first
    names = ["second-platform:iosv", "reset"]
    result, calls, logged = _session(root, tmp_path, names, testbeds=_testbeds(root, r3_os="nxos"))
    assert result.returncode == 2
    assert "testbeds/lab-r3.yaml gives R3 os nxos, but iosv needs os ios: use R3's entry" in result.stderr
    assert (calls, logged) == ([], "")


@pytest.mark.parametrize(
    "missing", ["intent-second-platform-cat8000v.yaml", "expect-second-platform-cat8000v.txt"]
)
def test_the_session_refuses_a_second_platform_run_whose_intent_or_expect_file_is_missing(
    root, tmp_path, missing
):
    """The run script refuses it too, but only after the session has asked for three logins. The
    message is the run script's own, from the helper both call."""
    names = ["probe", "second-platform:cat8000v", "remove-r3"]
    testbeds = {**_lab_testbed(root), "lab-r3.yaml": _testbeds(root, r3_os="iosxe")["lab-r3.yaml"]}
    result, calls, logged = _session(root, tmp_path, names, testbeds=testbeds, without=(missing,))
    assert result.returncode == 2
    message = f"scripts/lab/{missing} is missing, and the cat8000v run needs it; nothing was changed.\n"
    assert result.stderr == message
    assert result.stdout == ""
    assert (calls, logged) == ([], "")
    assert not (tmp_path / "output").exists()


# A second-platform file that is there but that its reader cannot read, or that does not match the
# committed file beside it, with the reason check_inputs.py gives for it after its own name and the
# file's.
REFUSED_CAT8000V_FILES = [
    pytest.param(
        "expect-second-platform-cat8000v.txt",
        "V_ADJ R1\n",
        "not an expect file check_findings.py can read (line 1: expected '<policy> <device> <path>')",
        id="a bad expect line",
    ),
    pytest.param(
        "expect-second-platform-cat8000v.txt",
        "V_ADJ R3 ospf.interfaces.Ethernet9.neighbors.1.1.1.1\n",
        "does not match scripts/lab/intent-second-platform-cat8000v.yaml"
        " (no OSPF rule there gives the path at line 1)",
        id="an interface the intent does not name",
    ),
    pytest.param(
        "intent-second-platform-cat8000v.yaml",
        "intent_id: [x\n",
        "not an intent ncv can load (not valid YAML at line 2, column 1)",
        id="a broken intent",
    ),
]


@pytest.mark.parametrize(("name", "text", "reason"), REFUSED_CAT8000V_FILES)
def test_the_session_refuses_a_second_platform_run_whose_files_cannot_be_read_or_do_not_match(
    root, tmp_path, name, text, reason
):
    """check_inputs.py reads both files after the platform check, before any prompt, and nothing
    runs after it: no login is asked for and no log is written."""
    names = ["probe", "second-platform:cat8000v", "remove-r3"]
    testbeds = {**_lab_testbed(root), "lab-r3.yaml": _testbeds(root, r3_os="iosxe")["lab-r3.yaml"]}
    result, calls, logged = _session(root, tmp_path, names, testbeds=testbeds, files={name: text})
    assert result.returncode == 2
    assert result.stderr == f"check_inputs.py: scripts/lab/{name}: {reason}\n"
    assert result.stdout == ""
    assert (calls, logged) == ([], "")
    assert (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines() == [
        "py cml_lab.py platform-os cat8000v",
        "py check_inputs.py scripts/lab/intent-second-platform-cat8000v.yaml"
        " scripts/lab/expect-second-platform-cat8000v.txt",
    ]
    assert not (tmp_path / "output").exists()


LINK_STOP_INPUTS = [
    pytest.param(
        "ios", {}, (), "gives R3 os ios, but cat8000v needs os iosxe: use R3's entry", id="another R3"
    ),
    pytest.param(
        "iosxe",
        {},
        ("expect-link-stop.txt",),
        "scripts/lab/expect-link-stop.txt is missing, and the link-stop run needs it; nothing was changed.",
        id="no expect file",
    ),
    pytest.param(
        "iosxe",
        {"expect-link-stop.txt": "V_ADJ R3 ospf.interfaces.Gi9.neighbors.1.1.1.1\n"},
        (),
        "scripts/lab/expect-link-stop.txt: does not match scripts/lab/intent-second-platform-cat8000v.yaml"
        " (no OSPF rule there gives the path at line 1)",
        id="an interface the intent does not name",
    ),
]


@pytest.mark.parametrize(("r3_os", "files", "without", "said"), LINK_STOP_INPUTS)
def test_the_session_refuses_link_stop_without_its_testbed_or_files_before_any_prompt(
    root, tmp_path, r3_os, files, without, said
):
    """Left to the run, each would be an exit 2 in the middle of the session, and the names after it
    would not run."""
    names = ["probe", "link-stop", "remove-r3", "reset", "enable-retry"]
    testbeds = {**_lab_testbed(root), "lab-r3.yaml": _testbeds(root, r3_os=r3_os)["lab-r3.yaml"]}
    result, calls, logged = _session(root, tmp_path, names, testbeds=testbeds, files=files, without=without)
    assert result.returncode == 2
    assert said in result.stderr and result.stdout == ""
    assert (calls, logged) == ([], "")
    assert not (tmp_path / "output").exists()


def test_a_link_stop_that_stopped_early_shows_the_failing_step_and_not_the_links_restart(root, tmp_path):
    names = ["link-stop"]
    testbeds = {**_lab_testbed(root), "lab-r3.yaml": _testbeds(root, r3_os="iosxe")["lab-r3.yaml"]}
    tail = "== 12:00:02 the run stopped with the R1-R3 link stopped; starting it\n"
    stand_in = (
        "#!/usr/bin/env bash\nmkdir -p output/lab\n"
        f"printf '== 12:00:01 post capture failed\\n{tail[:-1]}\\nthe R1-R3 link is STARTED\\n'"
        " > output/lab/link-stop-$NCV_STAMP.log\nexit 1\n"
    )
    result, _, logged = _session(
        root, tmp_path, names, testbeds=testbeds, runs={"run-link-stop.sh": stand_in}
    )
    assert result.returncode == 3
    assert "enable-check read testbeds/lab-r3.yaml" in logged  # the testbed the run itself uses
    assert _after(logged, _row(logged, "link-stop", 1)) == "where it stopped: 12:00:01 post capture failed"


def test_remove_r3_runs_cml_lab_py_into_the_session_log(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, ["remove-r3"])
    assert result.returncode == 0
    assert calls == ["py cml_lab.py check-login", "py cml_lab.py remove-r3"]
    assert _row(logged, "remove-r3", 0).endswith("R3 and its link are out of the lab, or were not there")
    assert "R3 is not in default-lab; nothing to remove" in logged
    assert _after(logged, _row(logged, "remove-r3", 0)) == "log: output/lab/session-t.log"


def test_a_failed_tool_says_which_tool_failed_and_has_no_step_it_stopped_at(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, ["reset", "remove-r3"], {"reset": 1, "remove-r3": 1})
    assert result.returncode == 3  # a tool that fails does not stop the session
    assert calls[1:] == ["py labctl.py reset", "py cml_lab.py remove-r3"]
    assert _row(logged, "reset", 1).endswith("labctl.py reset failed (1): read the lines above in this log")
    failed = "cml_lab.py remove-r3 failed (1): read the lines above in this log"
    assert _row(logged, "remove-r3", 1).endswith(failed)
    assert "where it stopped" not in logged


def test_enable_retry_runs_last_into_the_session_log_after_the_enable_check(root, tmp_path):
    names = ["remove-r3", "enable-retry"]
    result, calls, logged = _session(root, tmp_path, names, testbeds=_lab_testbed(root))
    assert result.returncode == 0
    assert calls == [
        "py cml_lab.py check-login",
        "py labctl.py enable-check",
        "py cml_lab.py remove-r3",
        "py labctl.py enable-retry",
    ]
    assert "enable-check read testbeds/lab.yaml" in logged
    assert "R2: 0 s after the refusal: accepted" in logged
    row = _row(logged, "enable-retry", 0)
    meaning = "R2 took the right enable password again after each refusal: read each try in this log"
    assert row.endswith(meaning)
    assert _after(logged, row) == "log: output/lab/session-t.log"


# The enable password, checked once per session. Unicon leaves a console in enable mode, so a
# connect alone usually asks for no password: on 2026-12-19, only 1 of 23 connects was asked.
# With no probe first, a wrong one could fail every run in turn, each at its own labctl.py reset.


def test_a_refused_enable_password_stops_the_session_before_any_run(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, [], {"enable-check": 1}, testbeds=_lab_testbed(root))
    assert result.returncode == 2
    assert calls == ["py cml_lab.py check-login", "py labctl.py enable-check"]
    assert "the enable check failed (see the lines above); nothing ran" in logged
    assert "do not publish it" not in logged


def test_a_failed_enable_check_still_warns_when_a_password_reached_the_log(root, tmp_path):
    env = {"T_LEAK": "1"}
    result, calls, logged = _session(
        root, tmp_path, ["ibgp"], {"enable-check": 1}, testbeds=_lab_testbed(root), extra_env=env
    )
    assert result.returncode == 2
    assert "the enable check failed (see the lines above); nothing ran" in logged
    assert logged.count("do not publish it") == 1
    assert logged.splitlines()[-1].endswith(WARNING.format("output/lab/session-t.log"))


def test_the_session_warns_once_under_its_table_when_a_password_reached_its_own_log(root, tmp_path):
    """run-session.sh's own exit trap reads the session log, where the two login checks, reset,
    remove-r3, and enable-retry write: here the enable check passes but prints the password."""
    result, calls, logged = _session(
        root, tmp_path, ["reset"], testbeds=_lab_testbed(root), extra_env={"T_LEAK": "1"}
    )
    assert result.returncode == 0
    warning = WARNING.format("output/lab/session-t.log")
    assert logged.count(warning) == 1
    assert logged.index("session t: 1 of 1 named runs ran") < logged.index(warning)
    assert logged.splitlines()[-1].endswith(warning)


# The transcripts a session keeps. The made-up one is stamped far in the future, so it is newer
# than any session's start, and its ssh goes to an address the copy's testbeds/lab.yaml names.
TRANSCRIPT = "R2-cli-29991231T235959000"
CONSOLE_ADDRESS = "192.0.2.161"
CONSOLE_TEXT = (
    "2999-12-31 23:59:59,001: %UNICON-INFO: +++ connection to spawn: "
    f'ssh -tt developer@{CONSOLE_ADDRESS} "open /default-lab/R2/0", id: 1 +++\n'
    "R2>\n2999-12-31 23:59:59,002: %UNICON-INFO: +++ R2 with via 'cli': enable +++\n"
    "enable\nPassword: \nenable-secret\n% Bad secrets\nR2>\n"
)
KEPT_LINE = "kept 1 masked console transcript in output/lab/session-t-unicon"


def _with_the_console(root):
    text = _lab_testbed(root)["lab.yaml"]
    return {"lab.yaml": f"{text}\n# the made-up console server: {CONSOLE_ADDRESS}\n"}


@pytest.mark.parametrize(
    ("names", "codes", "status"),
    [
        (["reset"], {}, 0),
        (["ibgp"], {"ibgp": 1}, 3),
        (["probe", "reset"], {"probe": 1}, 1),
        (["ibgp"], {"check-login": 1}, 2),
        (["ibgp"], {"enable-check": 1}, 2),
        (["ibgp", "reset"], {"ibgp-interrupt": 1}, 130),
        (["ibgp"], {"enable-check-interrupt": 1}, -signal.SIGINT),
    ],
)
def test_the_session_keeps_its_masked_transcripts_on_every_way_out_with_its_exit_unchanged(
    root, tmp_path, names, codes, status
):
    transcripts = {f"{TRANSCRIPT}.log": CONSOLE_TEXT, "R2-cli-20260101T000000000.log": CONSOLE_TEXT}
    result, _, logged = _session(
        root, tmp_path, names, codes, testbeds=_with_the_console(root), transcripts=transcripts
    )
    assert result.returncode == status, result.stdout + result.stderr
    kept = tmp_path / "output" / "lab" / "session-t-unicon"
    assert [path.name for path in kept.iterdir()] == [f"{TRANSCRIPT}.txt"]
    text = (kept / f"{TRANSCRIPT}.txt").read_text(encoding="utf-8")
    assert "Password: <hidden>\n<hidden>\n% Bad secrets\n" in text
    assert "developer" not in text
    for secret in SECRETS:
        assert secret not in text
    assert logged.splitlines()[-1] == KEPT_LINE
    assert (tmp_path / "transcripts" / f"{TRANSCRIPT}.log").read_text(encoding="utf-8") == CONSOLE_TEXT


def test_a_session_that_cannot_keep_its_transcripts_says_so_and_exits_as_it_would_have(root, tmp_path):
    env = {"NCV_TRANSCRIPTS": str(tmp_path / "no-such-folder")}
    result, _, logged = _session(root, tmp_path, ["reset"], testbeds=_lab_testbed(root), extra_env=env)
    assert result.returncode == 0
    said = "keep_transcripts.py: stopped before every transcript was kept: FileNotFoundError"
    assert logged.splitlines()[-1] == said
    assert not (tmp_path / "output" / "lab" / "session-t-unicon").exists()


def test_the_session_also_takes_the_consoles_that_only_ncv_testbed_names(root, tmp_path):
    other = tmp_path / "other.yaml"
    other.write_text(f"# {CONSOLE_ADDRESS}\n", encoding="utf-8")
    result, _, logged = _session(
        root,
        tmp_path,
        ["reset"],
        testbeds=_lab_testbed(root),
        extra_env={"NCV_TESTBED": str(other)},
        transcripts={f"{TRANSCRIPT}.log": CONSOLE_TEXT},
    )
    assert result.returncode == 0
    assert logged.splitlines()[-1] == KEPT_LINE


def test_the_password_warning_stays_the_last_line_under_the_transcripts_line(root, tmp_path):
    result, _, logged = _session(
        root,
        tmp_path,
        ["reset"],
        testbeds=_with_the_console(root),
        extra_env={"T_LEAK": "1"},
        transcripts={f"{TRANSCRIPT}.log": CONSOLE_TEXT},
    )
    assert result.returncode == 0
    lines = logged.splitlines()
    assert lines[-2] == KEPT_LINE
    assert lines[-1].endswith(WARNING.format("output/lab/session-t.log"))


def test_the_enable_check_runs_before_the_probe_through_the_console_testbed(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, ["probe"], testbeds=_lab_testbed(root))
    assert result.returncode == 0
    assert calls[:3] == [
        "py cml_lab.py check-login",
        "py labctl.py enable-check",
        "probe  stamp=t-1 logins=developer/set/set/",
    ]
    assert "enable-check read testbeds/lab.yaml" in logged
    assert "checking the enable password once on R1 and R2 through testbeds/lab.yaml" in logged


def test_a_session_of_remove_r3_alone_never_checks_the_enable_password(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, ["remove-r3", "remove-r3"], testbeds=_lab_testbed(root))
    assert result.returncode == 0
    assert calls == ["py cml_lab.py check-login", "py cml_lab.py remove-r3", "py cml_lab.py remove-r3"]
    assert "enable" not in logged


def test_the_enable_check_uses_the_r3_testbed_when_a_second_platform_run_reaches_the_routers_first(
    root, tmp_path
):
    names = ["remove-r3", "second-platform:iosv", "reset"]
    testbeds = {"lab-r3.yaml": _testbeds(root)["lab-r3.yaml"]}  # no testbeds/lab.yaml at all
    result, calls, logged = _session(root, tmp_path, names, testbeds=testbeds)
    assert result.returncode == 0
    assert calls[:2] == ["py cml_lab.py check-login", "py labctl.py enable-check"]
    assert "enable-check read testbeds/lab-r3.yaml" in logged


def test_ncv_testbed_picks_the_enable_checks_testbed(root, tmp_path):
    testbeds = {**_lab_testbed(root), "other.yaml": "devices: {}\n"}
    env = {"NCV_TESTBED": "testbeds/other.yaml"}
    result, calls, logged = _session(root, tmp_path, ["reset"], testbeds=testbeds, extra_env=env)
    assert result.returncode == 0
    assert "enable-check read testbeds/other.yaml" in logged


def test_the_enable_check_is_skipped_with_a_step_that_says_why_when_its_testbed_is_missing(root, tmp_path):
    result, calls, logged = _session(root, tmp_path, ["reset"])
    assert result.returncode == 0
    assert calls == ["py cml_lab.py check-login", "py labctl.py reset"]
    assert "no enable check: testbeds/lab.yaml is missing" in logged


def _second_platform_copy(root, tmp_path, platform, without, files=None):
    """run-second-platform.sh from a copy of scripts/lab with no fixtures/ beside it and the
    file `without` (a path under the copy's root) removed, up to lab_init as above. `files` maps
    a path under the copy's root to the text to put there in its place."""
    shutil.copytree(root / "scripts" / "lab", tmp_path / "copy" / "scripts" / "lab")
    (tmp_path / "copy" / without).unlink(missing_ok=True)
    for name, text in (files or {}).items():
        (tmp_path / "copy" / name).write_text(text, encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "ip").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (bin_dir / "ip").chmod(0o755)
    env = {key: value for key, value in os.environ.items() if key not in LOGINS}
    testbed = _r3_testbed(root, tmp_path, {"nxosv9000": None, "cat8000v": "iosxe", "iosv": "ios"}[platform])
    env.update(
        NCV_PYTHON=sys.executable,
        NCV_TESTBED=str(testbed),
        PATH=f"{bin_dir}{os.pathsep}{env['PATH']}",
        PYTHONPATH=os.pathsep.join(filter(None, [str(root / "src"), env.get("PYTHONPATH")])),
    )
    script = tmp_path / "copy" / "scripts" / "lab" / "run-second-platform.sh"
    return subprocess.run(
        ["bash", str(script), platform],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        stdin=subprocess.DEVNULL,
    )


@pytest.mark.parametrize("platform", ["nxosv9000", "cat8000v", "iosv"])
@pytest.mark.parametrize(
    "file", ["scripts/lab/intent-second-platform-{}.yaml", "scripts/lab/expect-second-platform-{}.txt"]
)
def test_the_second_platform_run_stops_before_any_login_when_its_intent_or_expect_file_is_missing(
    root, tmp_path, platform, file
):
    """Every platform's next run reads both files from scripts/lab; the copy has no fixtures/."""
    missing = file.format(platform)
    result = _second_platform_copy(root, tmp_path, platform, missing)
    assert result.returncode == 2
    assert result.stderr == f"{missing} is missing, and the {platform} run needs it; nothing was changed.\n"
    assert "VPN" not in result.stdout


@pytest.mark.parametrize("platform", ["nxosv9000", "cat8000v", "iosv"])
def test_the_second_platform_run_needs_nothing_from_fixtures(root, tmp_path, platform):
    """A copy of scripts/lab alone gets as far as lab_init's VPN check."""
    result = _second_platform_copy(root, tmp_path, platform, "fixtures/none")
    assert (result.returncode, result.stderr) == (2, "")
    assert result.stdout == "The sandbox VPN is not connected. Start openconnect first.\n"


@pytest.mark.parametrize(("name", "text", "reason"), REFUSED_CAT8000V_FILES)
def test_the_second_platform_run_stops_before_any_login_when_its_files_cannot_be_read_or_do_not_match(
    root, tmp_path, name, text, reason
):
    result = _second_platform_copy(root, tmp_path, "cat8000v", "fixtures/none", {f"scripts/lab/{name}": text})
    assert result.returncode == 2
    assert result.stderr == f"check_inputs.py: scripts/lab/{name}: {reason}\n"
    assert result.stdout == ""  # no VPN check, so no login either


def _iosv_pair(root, tmp_path, **texts):
    """The committed iosv intent and expect file in tmp_path's scripts/lab, with a file named in
    `texts` (by `intent` or `expect`) holding that text instead."""
    lab = tmp_path / "scripts" / "lab"
    lab.mkdir(parents=True)
    for kind, name in (
        ("intent", "intent-second-platform-iosv.yaml"),
        ("expect", "expect-second-platform-iosv.txt"),
    ):
        shutil.copy(root / "scripts" / "lab" / name, lab / name)
        if kind in texts:
            (lab / name).write_text(texts[kind], encoding="utf-8")


def test_lab_second_platform_files_names_each_missing_file_and_returns_1(root, tmp_path):
    """iosv has both files, as committed, and they can be read; cat8000v has neither."""
    _iosv_pair(root, tmp_path)
    script = (
        'cd "$T_ROOT"; lab_second_platform_files iosv; echo "rc=$?"; '
        'lab_second_platform_files cat8000v; echo "rc=$?"'
    )
    result = _bash(root, tmp_path, script, {"T_ROOT": str(tmp_path), "PYTHONPATH": _pythonpath(root)})
    assert result.stdout.splitlines() == ["rc=0", "rc=1"]
    assert result.stderr.splitlines() == [
        f"scripts/lab/{name} is missing, and the cat8000v run needs it; nothing was changed."
        for name in ("intent-second-platform-cat8000v.yaml", "expect-second-platform-cat8000v.txt")
    ]
    assert _log(tmp_path) == ""


@pytest.mark.parametrize(
    ("kind", "text", "line"),
    [
        (
            "expect",
            "V_ADJ R1 x\nV_ADJ R1\n",
            "scripts/lab/expect-second-platform-iosv.txt: not an expect file check_findings.py can read"
            " (line 2: expected '<policy> <device> <path>')",
        ),
        (
            "intent",
            "intent_id: x\n",
            "scripts/lab/intent-second-platform-iosv.yaml: not an intent ncv can load"
            " (devices: expected a list)",
        ),
    ],
)
def test_lab_second_platform_files_returns_1_with_check_inputs_line_for_a_file_it_cannot_read(
    root, tmp_path, kind, text, line
):
    _iosv_pair(root, tmp_path, **{kind: text})
    script = 'cd "$T_ROOT"; lab_second_platform_files iosv; echo "rc=$?"'
    result = _bash(root, tmp_path, script, {"T_ROOT": str(tmp_path), "PYTHONPATH": _pythonpath(root)})
    assert result.stdout.splitlines() == ["rc=1"]
    assert result.stderr == f"check_inputs.py: {line}\n"
    assert _log(tmp_path) == ""


def test_lab_second_platform_files_says_so_when_check_inputs_cannot_run(root, tmp_path):
    """An interpreter that is not there: bash gives 127, which is neither of check_inputs.py's exits."""
    _iosv_pair(root, tmp_path)
    script = 'cd "$T_ROOT"; py=$T_ROOT/no-python; lab_second_platform_files iosv; echo "rc=$?"'
    result = _bash(root, tmp_path, script, {"T_ROOT": str(tmp_path)})
    assert result.stdout.splitlines() == ["rc=1"]
    assert result.stderr.splitlines()[-1] == "could not run scripts/lab/check_inputs.py; is the .venv set up?"


def _probe(root, tmp_path, leak):
    """probe.sh from a copy of scripts/lab, with stand-ins for `ip`, `ping`, `timeout`, and the
    interpreter, the logins set, and testbeds/lab.yaml in place. With `leak` the stand-in for
    labctl.py probe prints the enable password, as a tool's error might."""
    shutil.copytree(root / "scripts" / "lab", tmp_path / "scripts" / "lab")
    (tmp_path / "testbeds").mkdir()
    (tmp_path / "testbeds" / "lab.yaml").write_text(_lab_testbed(root)["lab.yaml"], encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stand_ins = {
        "ip": "#!/bin/sh\nexit 0\n",
        "ping": '#!/bin/sh\necho "ping $*"\n',
        "timeout": "#!/bin/sh\nexit 124\n",
        "python": STAND_IN_PYTHON,
    }
    for name, text in stand_ins.items():
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    (tmp_path / "codes").mkdir()
    env = {key: value for key, value in os.environ.items() if key not in (*LOGINS, "NCV_TESTBED")}
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{env['PATH']}",
        NCV_PYTHON=str(bin_dir / "python"),
        NCV_STAMP="t",
        NCV_CML_USER="developer",
        T_CALLS=str(tmp_path / "calls.txt"),
        T_CODES=str(tmp_path / "codes"),
        **MADE_UP_LOGINS,
        **({"T_LEAK": "1"} if leak else {}),
    )
    script = tmp_path / "scripts" / "lab" / "probe.sh"
    return subprocess.run(
        ["bash", str(script)], capture_output=True, text=True, env=env, timeout=60, stdin=subprocess.DEVNULL
    )


@pytest.mark.parametrize("leak", [True, False])
def test_the_probe_scans_its_log_once_through_its_exit_trap(root, tmp_path, leak):
    """The probe used to scan its own log before its exit; the exit trap now does, so the probe
    no longer scans, or it would warn twice."""
    result = _probe(root, tmp_path, leak)
    assert result.returncode == 0, result.stdout + result.stderr
    warning = WARNING.format("output/lab/probe-t.log")
    assert result.stdout.count(warning) == (1 if leak else 0)
    last = result.stdout.splitlines()[-1]
    assert last.endswith(warning) if leak else "done: the log is output/lab/probe-t.log" in last
    log = (tmp_path / "output" / "lab" / "probe-t.log").read_text(encoding="utf-8")
    assert log.count(warning) == (1 if leak else 0)


# The interpreter of the sessions and the runs below: the lab replaced, and nothing else.
# labctl.py, cml_lab.py, and cml_capture.py log the call to $T_CALLS and exit 0, or with the code in
# $T_CODES/<command>, or in $T_CODES/<command>-<n> for the nth call of it, first printing the enable
# password when T_LEAK is set, as a tool's error text might. `ncv snapshot` copies that stage of the
# captures in $T_CAPTURES, or in its folder of the run's name when it has one, and writes the testbed
# it was given to $T_CALLS.testbeds. The nth snapshot of a test exits with $T_CODES/snapshot-<n> and
# copies nothing, when there is one. `cml_capture.py stop <file>` copies $T_PCAP to the file. What
# needs no lab runs for real: cml_lab.py platform-os, ncv diff, check_findings.py, check_inputs.py,
# bgp_pcap.py, compare_captures.py, and keep_transcripts.py.
LAB_PYTHON = """#!/usr/bin/env bash
if [ "$1" = -m ]; then
  [ "$3" = snapshot ] || exec "$T_REAL_PY" "$@"
  while [ $# -gt 1 ]; do
    [ "$1" != --output ] || stage=$2
    [ "$1" != --testbed ] || testbed=$2
    shift
  done
  echo "ncv snapshot $stage" >> "$T_CALLS"
  [ ! -f output/lab/known_hosts ] || testbed="$testbed with a known_hosts"
  echo "$stage $testbed" >> "$T_CALLS.testbeds"
  echo "a made-up key" > output/lab/known_hosts
  run=${stage%/*} run=${run##*/} captures=$T_CAPTURES
  [ ! -d "$captures/${run%-t*}" ] || captures=$captures/${run%-t*}
  code=$T_CODES/snapshot-$(grep -c "^ncv snapshot" "$T_CALLS")
  [ ! -f "$code" ] || exit "$(cat "$code")"
  mkdir -p "$stage" && cp -r "$captures/${stage##*/}/." "$stage"
  exit
fi
tool=${1##*/}
case "$tool $2" in
  "cml_lab.py platform-os" | "check_findings.py "* | "check_inputs.py "* | "bgp_pcap.py "* | \
"compare_captures.py "* | "keep_transcripts.py "*)
    exec "$T_REAL_PY" "$@" ;;
esac
shift
echo "$tool $*" >> "$T_CALLS"
[ "$tool $1" != "cml_lab.py inspect" ] || echo "answer: R1 Ethernet0/3 is free"
code=$T_CODES/$1
nth=$code-$(grep -c "^$tool $1" "$T_CALLS")
[ ! -f "$nth" ] || code=$nth
if [ -f "$code" ]; then
  [ -z "${T_LEAK:-}" ] || echo "R1: could not connect: the console said $NCV_LAB_PASS"
  exit "$(cat "$code")"
fi
[ "$tool $1" != "cml_capture.py stop" ] || exec cp "$T_PCAP" "$2"
exit 0
"""
LIVE_NAMES = ["probe", "second-platform:cat8000v", "remove-r3"]
# Every call the session and its runs make to the lab, in order: the two login checks, the probe,
# the eleven steps of run-second-platform.sh cat8000v, and remove-r3.
LIVE_CALLS = [
    "cml_lab.py check-login",
    "labctl.py enable-check",
    "cml_lab.py inspect output/lab/probe-t-1-cml",
    "labctl.py probe",
    "labctl.py reset",
    "cml_lab.py add-r3 cat8000v",
    "labctl.py setup-ospf",
    "labctl.py setup-bgp",
    "labctl.py setup-r3-link",
    "labctl.py wait-r3-up 600",
    "ncv snapshot captures/second-platform-t-2/pre",
    "labctl.py r3-shut",
    "labctl.py wait-r3-down 60",
    "ncv snapshot captures/second-platform-t-2/post",
    "labctl.py r3-noshut",
    "labctl.py wait-r3-up 300",
    "ncv snapshot captures/second-platform-t-2/restored",
    "cml_lab.py remove-r3",
]


def _without_the_lab(root, tmp_path, stand_ins, codes, **extra):
    """Put LAB_PYTHON and `stand_ins` (a name on PATH to its text) in tmp_path/bin, and the exit of
    each command in `codes` in tmp_path/codes. Returns the environment that uses them, with no login
    set and `extra` added."""
    bin_dir, code_dir = tmp_path / "bin", tmp_path / "codes"
    bin_dir.mkdir()
    code_dir.mkdir()
    for name, text in {**stand_ins, "python": LAB_PYTHON}.items():
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    for name, code in (codes or {}).items():
        (code_dir / name).write_text(str(code), encoding="utf-8")
    unset = (*LOGINS, "NCV_TESTBED", "NCV_PCAP")
    env = {key: value for key, value in os.environ.items() if key not in unset}
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{env['PATH']}",
        PYTHONPATH=os.pathsep.join(filter(None, [str(root / "src"), env.get("PYTHONPATH")])),
        NCV_PYTHON=str(bin_dir / "python"),
        T_CALLS=str(tmp_path / "calls.txt"),
        T_CODES=str(code_dir),
        T_REAL_PY=sys.executable,
        **extra,
    )
    return env


LIVE_STAND_INS = {
    "ip": "#!/bin/sh\nexit 0\n",
    "ping": '#!/bin/sh\necho "ping $*"\n',
    "timeout": "#!/bin/sh\nexit 124\n",
    "sleep": "#!/bin/sh\nexit 0\n",  # a run's fixed waits
}


def _clone(root, tmp_path):
    """A copy of scripts/lab with the two console testbeds in place, R3 a Catalyst 8000V, and the two
    committed ones of R3 alone."""
    clone = tmp_path / "clone"
    shutil.copytree(root / "scripts" / "lab", clone / "scripts" / "lab")
    (clone / "testbeds").mkdir()
    testbeds = {**_lab_testbed(root), "lab-r3.yaml": _testbeds(root, r3_os="iosxe")["lab-r3.yaml"]}
    for name, text in testbeds.items():
        (clone / "testbeds" / name).write_text(text, encoding="utf-8")
    for name in ("r3-console.yaml", "r3-ssh.yaml"):
        shutil.copy(root / "testbeds" / name, clone / "testbeds" / name)
    recorded = clone / RECORDED  # the intents run-admin-state.sh and run-r3-ssh.sh read
    recorded.mkdir(parents=True)
    for path in (root / RECORDED).glob("intent-*.yaml"):
        shutil.copy(path, recorded / path.name)
    return clone


def _live_run(root, tmp_path, run, captures, codes=None, stand_ins=None, **extra):
    """scripts/lab/run-<run>.sh alone, from start to end, with the logins typed in and only the lab
    replaced, as in _live_session, or by `stand_ins` too. Returns (process, calls, the log's
    lines)."""
    clone, stand_ins = _clone(root, tmp_path), {**LIVE_STAND_INS, **(stand_ins or {})}
    env = _without_the_lab(root, tmp_path, stand_ins, codes, NCV_STAMP="t", T_CAPTURES=str(captures), **extra)
    command = ["bash", str(clone / "scripts" / "lab" / f"run-{run}.sh")]
    result = subprocess.run(command, input=TYPED, capture_output=True, text=True, env=env, timeout=60)
    log = (clone / "output" / "lab" / f"{run}-t.log").read_text(encoding="utf-8").splitlines()
    return result, (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines(), log


def _live_session(root, tmp_path, codes=None, leak=False, names=LIVE_NAMES, captures=None, stand_ins=None):
    """`bash scripts/lab/run-session.sh probe second-platform:cat8000v remove-r3`, the 2026-12-19
    session's command, or the `names` given, from a copy of scripts/lab with the logins typed in.
    Every script is the real one: run-session.sh, probe.sh, run-second-platform.sh, and _lib.sh
    with lab_init and the exit trap it installs. Only the lab is a stand-in (LAB_PYTHON, and `ip`,
    `ping`, `timeout`, and `sleep` on PATH, or `stand_ins`), and the folder of Unicon's transcripts is
    an empty one. The snapshots are the 2026-12-19 run's, or `captures`. Returns (process, calls,
    session log, the second-platform run's log, empty when no such run is named)."""
    clone, stand_ins = _clone(root, tmp_path), {**LIVE_STAND_INS, **(stand_ins or {})}
    captures = captures or root / "fixtures" / "lab-2026-12-19" / "second-platform-cat8000v"
    transcripts = tmp_path / "transcripts"
    transcripts.mkdir()
    folders = {"T_CAPTURES": str(captures), "NCV_TRANSCRIPTS": str(transcripts)}
    leaking = {"T_LEAK": "1"} if leak else {}
    env = _without_the_lab(root, tmp_path, stand_ins, codes, NCV_STAMP="t", **folders, **leaking)
    command = ["bash", str(clone / "scripts" / "lab" / "run-session.sh"), *names]
    result = subprocess.run(command, input=TYPED, capture_output=True, text=True, env=env, timeout=120)
    calls = (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines()
    logs = clone / "output" / "lab"
    session_log = (logs / "session-t.log").read_text(encoding="utf-8")
    if "second-platform:cat8000v" not in names:
        return result, calls, session_log, ""
    run_log = logs / f"second-platform-t-{names.index('second-platform:cat8000v') + 1}.log"
    return result, calls, session_log, run_log.read_text(encoding="utf-8")


def test_the_whole_session_minus_the_lab_runs_the_next_cat8000v_run_as_predicted(root, tmp_path):
    """The 2026-12-19 session's command, end to end on that day's captures: the checks before the
    prompts pass, the run makes its eleven steps' calls in order, the change comparison gives the
    ten predicted findings and the two predicted notes, the report's notes follow the verdict once on
    the terminal and in the run's log, no password warning is printed, and the table says the
    prediction held."""
    result, calls, session_log, run_log = _live_session(root, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == LIVE_CALLS
    verdict = f"10 findings and 2 notes, as {NEXT_CAT8000V_EXPECT} predicts"
    for lines in (result.stdout.splitlines(), run_log.splitlines()):
        at = lines.index(verdict)
        assert lines[at - 1] == "change exit=1"
        assert lines[at + 1 : at + 1 + len(NOTES)] == NOTES
        assert lines.count(NOTES[0]) == 1
        assert _in_order(lines, ["baseline exit=0", verdict, "restored exit=0"])
    done = "done: captures in captures/second-platform-t-2, reports and log in output/lab/"
    assert run_log.splitlines()[-1].endswith(done)
    assert "session t: 3 of 3 named runs ran" in session_log
    assert _row(session_log, "second-platform:cat8000v", 0).endswith(PREDICTED_EXITS_AND_FINDINGS)
    assert "where it stopped" not in session_log
    assert session_log.splitlines()[-1] == "no console transcript of this session to keep"
    everything = result.stdout + result.stderr + session_log + run_log
    assert "a password value appears" not in everything
    for secret in SECRETS:
        assert secret not in everything


def test_one_start_with_one_login_runs_the_probe_the_second_platform_and_enable_retry_last(root, tmp_path):
    """The 2026-12-19 command with `enable-retry` named last. The input holds each login once, and a
    script that asked again would find it closed and exit 2. Every call of the earlier names comes as
    before, and labctl.py enable-retry is the last call, into the session log. The lab is a stand-in
    here, so this shows the scripts' order and not what a router does."""
    names = [*LIVE_NAMES, "enable-retry"]
    result, calls, session_log, _ = _live_session(root, tmp_path, names=names)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == [*LIVE_CALLS, "labctl.py enable-retry"]
    assert "session t: 4 of 4 named runs ran" in session_log
    row = _row(session_log, "enable-retry", 0)
    assert _after(session_log, row) == "log: output/lab/session-t.log"
    assert session_log.splitlines()[-1] == "no console transcript of this session to keep"


def test_the_whole_session_minus_the_lab_shows_where_a_run_stopped_and_warns_once(root, tmp_path):
    """Step 10's undo fails, and the tool's error text holds the enable password. The run exits 1
    through the exit trap lab_init installed, which scans the run's log: one warning, its last
    line. The table names the step that failed, not the warning, and the session goes on to
    remove-r3 and exits 3. The session log holds no password, so the session adds no warning."""
    result, calls, session_log, run_log = _live_session(root, tmp_path, codes={"r3-noshut": 1}, leak=True)
    assert result.returncode == 3, result.stdout + result.stderr
    assert calls == [*LIVE_CALLS[: LIVE_CALLS.index("labctl.py r3-noshut") + 1], "cml_lab.py remove-r3"]
    lines = run_log.splitlines()
    verdict = f"10 findings and 2 notes, as {NEXT_CAT8000V_EXPECT} predicts"
    assert verdict in lines  # it stopped after the change
    warning = WARNING.format("output/lab/second-platform-t-2.log")
    assert lines[-1].endswith(warning)
    assert [warning in line for line in lines].count(True) == 1
    assert result.stdout.count("a password value appears in ") == 1
    row = _row(session_log, "second-platform:cat8000v", 1)
    assert row.endswith("stopped early")
    stopped = _after(session_log, row)
    assert stopped.startswith("where it stopped: ")
    undo_hint = "run scripts/lab/change.sh r3-undo, or let the next run's labctl.py reset remove it"
    assert stopped.endswith(f"undo failed; {undo_hint}")
    assert "session t: 3 of 3 named runs ran" in session_log


def test_the_whole_session_minus_the_lab_warns_once_after_a_run_that_finished(root, tmp_path):
    """A tool prints the enable password at step 3 and still exits 0, so the run goes on to its
    end. Its exit stays 0, the prediction's verdict is unchanged, and the exit trap warns once,
    under the run's last line."""
    result, calls, session_log, run_log = _live_session(root, tmp_path, codes={"setup-bgp": 0}, leak=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == LIVE_CALLS
    lines = run_log.splitlines()
    warning = WARNING.format("output/lab/second-platform-t-2.log")
    done = "done: captures in captures/second-platform-t-2, reports and log in output/lab/"
    assert lines[-2].endswith(done) and lines[-1].endswith(warning)
    assert [warning in line for line in lines].count(True) == 1
    assert result.stdout.count("a password value appears in ") == 1
    assert _row(session_log, "second-platform:cat8000v", 0).endswith(PREDICTED_EXITS_AND_FINDINGS)
    assert "where it stopped" not in session_log


# Every call run-admin-state.sh makes to the lab, in order. The captures it gets are the ones of
# 2026-12-22 (tests/built_captures.py), and nothing answers its other calls but stand-ins, so these
# rehearse the script and its files, not a router.
ADMIN_STATE_CALLS = [
    "labctl.py reset",
    "labctl.py setup-tunnel",
    "labctl.py wait-tunnel-up 60",
    "ncv snapshot captures/admin-state-t/pre",
    "labctl.py shut",
    "labctl.py wait-tunnel-down 60",
    "ncv snapshot captures/admin-state-t/post",
    "labctl.py noshut",
    "labctl.py wait-tunnel-up 60",
    "ncv snapshot captures/admin-state-t/restored",
    "labctl.py reset",
]
ADMIN_STATE_VERDICT = [
    "3 findings and 1 note, as scripts/lab/expect-admin-state.txt predicts",
    "2 reasons, word for word as predicted",
]


def test_the_admin_state_run_minus_the_lab_gives_its_prediction_and_removes_the_tunnel(root, tmp_path):
    captures = admin_state(root, tmp_path / "built")
    result, calls, log = _live_run(root, tmp_path, "admin-state", captures)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == ADMIN_STATE_CALLS
    assert _in_order(log, ["baseline exit=0", "change exit=1", *ADMIN_STATE_VERDICT, "restored exit=0"])
    assert log[log.index(ADMIN_STATE_VERDICT[1]) + 1] == NOTES[0]
    done = "done: captures in captures/admin-state-t, reports and log in output/lab/"
    assert log[-1].endswith(done)
    # the reasons are in the report and not in the log, as the script's header says
    report = tmp_path / "clone" / "output" / "lab" / "admin-state-t-change" / "report.md"
    assert "administratively down or deleted" in report.read_text(encoding="utf-8")
    assert not any("administratively down" in line for line in log)
    for secret in SECRETS:
        assert secret not in "\n".join([result.stdout, result.stderr, *log])


@pytest.mark.parametrize(
    ("codes", "stopped_after", "said"),
    [
        ({"setup-tunnel": 1}, 2, "tunnel setup failed, stopping before any capture; R1 may still hold"),
        ({"wait-tunnel-up": 1}, 3, "Tunnel100 never came up, stopping before any capture"),
        ({"shut": 1}, 5, "change failed; run scripts/lab/change.sh undo, or let the next run's"),
        ({"noshut": 1}, 8, "undo failed; run scripts/lab/change.sh undo, or let the next run's"),
        (
            {"reset-2": 1},
            11,
            "the comparisons are done, but the closing reset failed: R1 may still hold Tunnel100;"
            " run bash scripts/lab/run-session.sh reset",
        ),
    ],
)
def test_the_admin_state_run_stops_early_with_a_step_that_says_what_may_be_left(
    root, tmp_path, codes, stopped_after, said
):
    captures = admin_state(root, tmp_path / "built")
    result, calls, log = _live_run(root, tmp_path, "admin-state", captures, codes)
    assert result.returncode == 1, result.stdout + result.stderr
    assert calls == ADMIN_STATE_CALLS[:stopped_after]
    assert said in log[-1]
    if "reset-2" in codes:
        assert _in_order(log, [*ADMIN_STATE_VERDICT, "restored exit=0"])


def test_an_admin_state_wait_that_times_out_after_the_change_is_said_and_the_run_goes_on(root, tmp_path):
    captures = admin_state(root, tmp_path / "built")
    codes = {"wait-tunnel-down": 1, "wait-tunnel-up-2": 1}
    result, calls, log = _live_run(root, tmp_path, "admin-state", captures, codes)
    assert (result.returncode, calls) == (0, ADMIN_STATE_CALLS)
    text = "\n".join(log)
    assert "R1 does not show Tunnel100 up with its line protocol down, capturing anyway" in text
    assert "Tunnel100 is not back up yet, capturing anyway" in text


def test_an_admin_state_run_whose_tunnel_reads_shut_exits_3_and_its_log_holds_both_reasons(root, tmp_path):
    """The outcome the WHY lines are for: the three findings and the note are the predicted ones, and
    only the tunnel's reason ends another way. The log then holds the words of both reasons, the
    predicted one and the report's, and its verdict names reasons. The tunnel's `enabled` false is made
    up: R1's read true."""
    captures = admin_state(root, tmp_path / "built")
    path = captures / "post" / "interface.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["R1"]["interfaces"]["Tunnel100"]["enabled"] = False
    path.write_text(json.dumps(data), encoding="utf-8")
    result, calls, log = _live_run(root, tmp_path, "admin-state", captures)
    assert (result.returncode, calls) == (3, ADMIN_STATE_CALLS)
    expect, report = "scripts/lab/expect-admin-state.txt", "output/lab/admin-state-t-change/report.json"
    reason = "WHY V_OPER R1 interface.Tunnel100.oper_status Tunnel100 must be up, is down; the post snapshot"
    assert _in_order(
        log,
        [
            "change exit=1",
            f"missing: {reason} does not mark it administratively down",
            f"unexpected: {reason} marks it administratively down or deleted",
            f"3 findings and 1 note in {report}; {expect} predicts 3 and 1",
            f"change: findings, reasons, or notes are not the ones {expect} predicts",
            "restored exit=0",
        ],
    )
    assert not any("word for word as predicted" in line for line in log)
    assert UNPREDICTED in log[-1]


# run-r3-ssh.sh. `timeout` stands in for the TCP connect of lab_tcp, and R3's two captures are the
# recorded ones of 2026-12-22 (tests/built_captures.py), so these tests reach nothing over SSH.
PORT = {
    "open": "exit 0",
    "refused": 'echo "bash: connect: Connection refused" >&2; exit 1',
    "no answer": "exit 124",
    "no route": 'echo "bash: connect: No route to host" >&2; exit 1',
}
R3_SSH_CALLS = [
    "cml_lab.py r3-management",
    "ncv snapshot captures/r3-ssh-t/console",
    "ncv snapshot captures/r3-ssh-t/ssh",
]
KEY_LINE = "answers and refuses TCP port 22, so R3's SSH server is off: the day-0 key line did not take"
NO_WAY = (
    "nothing accepts TCP port 22 at R3's management address: R3 is not up, or its address, its link, or the"
    " route back did not take"
)


def _r3_ssh(root, tmp_path, port="open", codes=None, captures=None):
    captures = captures or r3_ssh(root, tmp_path / "built")
    stand_ins = {"timeout": f"#!/bin/sh\n{PORT[port]}\n"}
    return _live_run(root, tmp_path, "r3-ssh", captures, codes, stand_ins)


def test_the_r3_ssh_run_minus_the_lab_captures_r3_through_both_testbeds_and_exits_0(root, tmp_path):
    """Each stand-in capture leaves a known_hosts behind, and the SSH one must not find the first's: a
    new R3 has a new host key, and ssh refuses a changed one."""
    result, calls, log = _r3_ssh(root, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == R3_SSH_CALLS
    assert (tmp_path / "calls.txt.testbeds").read_text(encoding="utf-8").splitlines() == [
        "captures/r3-ssh-t/console testbeds/r3-console.yaml",
        "captures/r3-ssh-t/ssh testbeds/r3-ssh.yaml",
    ]
    assert "10.10.20.190 port 22: open" in log
    same = "captures/r3-ssh-t/console and captures/r3-ssh-t/ssh hold the same data"
    assert _in_order(log, [same, "same-data exit=0", "access-path exit=0"])
    for secret in SECRETS:
        assert secret not in "\n".join([result.stdout, result.stderr, *log])


@pytest.mark.parametrize(
    ("port", "said", "never"),
    [("refused", KEY_LINE, NO_WAY), ("no answer", NO_WAY, KEY_LINE), ("no route", NO_WAY, KEY_LINE)],
)
def test_the_r3_ssh_run_exits_4_with_what_the_port_check_met_before_any_capture(
    root, tmp_path, port, said, never
):
    result, calls, log = _r3_ssh(root, tmp_path, port)
    assert result.returncode == 4, result.stdout + result.stderr
    assert calls == R3_SSH_CALLS[:1]
    assert said in log[-1] and log[-1].endswith("; the console stays the only path")
    assert never not in "\n".join(log)


def test_the_r3_ssh_run_types_nothing_at_an_address_cml_does_not_show_as_r3s(root, tmp_path):
    """add-r3 makes R3's management link only when nobody answered at the address. Without it, a
    machine that accepts port 22 there is not R3, and R3's login must not be typed at it."""
    result, calls, log = _r3_ssh(root, tmp_path, "open", {"r3-management": 1})
    assert result.returncode == 1
    assert calls == R3_SSH_CALLS[:1]
    assert "nothing was typed at 10.10.20.190: R3 has no management link that CML shows" in log[-1]
    assert not any("port 22: " in line for line in log)


def test_the_r3_ssh_run_exits_3_when_the_two_paths_give_other_data(root, tmp_path):
    captures = r3_ssh(root, tmp_path / "built")
    path = captures / "ssh" / "interface.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["R3"]["interfaces"]["GigabitEthernet1"]["in_errors"] = 7
    path.write_text(json.dumps(data), encoding="utf-8")
    result, calls, log = _r3_ssh(root, tmp_path, captures=captures)
    assert (result.returncode, calls) == (3, R3_SSH_CALLS)
    assert "interface.R3.interfaces.GigabitEthernet1.in_errors: 0 != 7" in log
    assert _in_order(log, ["same-data exit=1", "same-data: expected exit 0", "access-path exit=1"])
    assert UNPREDICTED in log[-1]


# run-link-stop.sh, on the captures of 2026-12-22. The two outcomes with one end down are made up.
LINK_STOP_CALLS = [
    "labctl.py wait-r3-up 60",
    "ncv snapshot captures/link-stop-t/pre",
    "cml_lab.py stop-r3-link",
    "labctl.py wait-r3-down 60",
    "ncv snapshot captures/link-stop-t/post",
    "cml_lab.py start-r3-link",
    "labctl.py wait-r3-up 120",
]
RESTARTED = "the run stopped with the R1-R3 link stopped; starting it"


def test_the_link_stop_run_minus_the_lab_gives_its_prediction_and_starts_the_link_again(root, tmp_path):
    result, calls, log = _live_run(root, tmp_path, "link-stop", link_stop(root, tmp_path / "built"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == LINK_STOP_CALLS
    verdict = "8 findings and 1 note, as scripts/lab/expect-link-stop.txt predicts"
    assert _in_order(log, ["baseline exit=0", "change exit=1", verdict])
    testbeds = (tmp_path / "calls.txt.testbeds").read_text(encoding="utf-8").splitlines()
    assert [line.split()[1] for line in testbeds] == ["testbeds/lab-r3.yaml"] * 2
    assert not any(RESTARTED in line for line in log)
    done = "done: captures in captures/link-stop-t, reports and log in output/lab/"
    assert log[-1].endswith(done)


@pytest.mark.parametrize("down", [R3_END, R1_END], ids=["R3's end down", "R1's end down"])
def test_a_link_stop_with_another_outcome_exits_3_with_the_link_started(root, tmp_path, down):
    captures = link_stop(root, tmp_path / "built", down)
    result, calls, log = _live_run(root, tmp_path, "link-stop", captures)
    assert (result.returncode, calls) == (3, LINK_STOP_CALLS)
    assert f"unexpected: V_ROUTE {down[0]} routing.vrfs.default.routes.10.1.3.0/24" in log


@pytest.mark.parametrize(
    ("codes", "made", "started", "said"),
    [
        ({"wait-r3-up": 1}, 1, False, "R3 is not up as R1 sees it, stopping before any capture"),
        # CML may have taken a stop it did not confirm
        ({"stop-r3-link": 1}, 3, True, "the link did not stop as asked, stopping before the post capture"),
        ({"snapshot-2": 1}, 5, True, "post capture failed"),
        ({"start-r3-link-1": 1}, 6, True, "the link did not start"),
    ],
)
@pytest.mark.parametrize("leak", [False, True])
def test_the_link_stop_run_starts_the_link_on_each_early_way_out_and_still_scans_its_log(
    root, tmp_path, codes, made, started, said, leak
):
    """Its exit trap replaces _lib.sh's, so the password scan has to be in it. With `leak` a tool prints
    the enable password on its way to failing."""
    captures = link_stop(root, tmp_path / "built")
    extra = {"T_LEAK": "1"} if leak else {}
    result, calls, log = _live_run(root, tmp_path, "link-stop", captures, codes, **extra)
    assert result.returncode == 1, result.stdout + result.stderr
    assert calls == [*LINK_STOP_CALLS[:made], *(["cml_lab.py start-r3-link"] if started else [])]
    steps = [line for line in log if line.startswith("== ")]
    warning = WARNING.format("output/lab/link-stop-t.log")
    warned = [line for line in steps if line.endswith(warning)]
    assert len(warned) == (1 if leak and "snapshot-2" not in codes else 0)
    steps = [line for line in steps if line not in warned]
    assert [RESTARTED in line for line in steps[-1:]] == [started]
    assert said in steps[-2 if started else -1]
    assert not warned or log[-1] == warned[0]


def test_an_interrupted_link_stop_starts_the_link_before_it_dies(root, tmp_path):
    """Ctrl-C while the run waits, after the stop. It goes to the whole process group, so the stand-in
    for `sleep` sends it to the run's own shell and to itself: bash goes on when the program it waited
    for did not die of the signal."""
    captures = link_stop(root, tmp_path / "built")
    interrupt = {"sleep": "#!/bin/sh\nkill -INT $PPID\nkill -INT $$\n"}
    result, calls, log = _live_run(root, tmp_path, "link-stop", captures, None, interrupt)
    assert result.returncode in (-signal.SIGINT, 128 + signal.SIGINT)
    assert calls == [*LINK_STOP_CALLS[:4], "cml_lab.py start-r3-link"]
    assert RESTARTED in [line for line in log if line.startswith("== ")][-1]


def test_a_link_that_cannot_be_started_names_the_command_that_deletes_it(root, tmp_path):
    captures = link_stop(root, tmp_path / "built")
    result, calls, log = _live_run(root, tmp_path, "link-stop", captures, {"start-r3-link": 1})
    assert result.returncode == 1
    assert calls == [*LINK_STOP_CALLS[:6], "cml_lab.py start-r3-link"]
    assert "bash scripts/lab/run-session.sh remove-r3 deletes it with R3" in log[-1]


@pytest.mark.parametrize(("r3_os", "files", "without", "said"), LINK_STOP_INPUTS)
def test_the_link_stop_run_itself_refuses_them_too_before_any_login(
    root, tmp_path, r3_os, files, without, said
):
    clone = _clone(root, tmp_path)
    testbed = _testbeds(root, r3_os=r3_os)["lab-r3.yaml"]
    (clone / "testbeds" / "lab-r3.yaml").write_text(testbed, encoding="utf-8")
    for name in without:
        (clone / "scripts" / "lab" / name).unlink()
    for name, text in files.items():
        (clone / "scripts" / "lab" / name).write_text(text, encoding="utf-8")
    env = _without_the_lab(root, tmp_path, LIVE_STAND_INS, None, T_CAPTURES="")
    command = ["bash", str(clone / "scripts" / "lab" / "run-link-stop.sh")]
    result = subprocess.run(command, input="", capture_output=True, text=True, env=env, timeout=60)
    assert result.returncode == 2
    assert said in result.stderr and "no answer for" not in result.stderr
    assert not (clone / "output").exists()


# The command of the 2026-12-22 session, read from the README, so that what is rehearsed here is what a
# person will copy for another one like it. Only the lab is replaced: the captures are the ones that
# session gave (tests/built_captures.py), and nothing is reached over SSH.
def _planned(root, first):
    """The names after `run-session.sh` in the block of "The session of 2026-12-22" that starts with
    `first`."""
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("\n## The session of 2026-12-22") :]
    section = section[: section.index("\n## ", 1)]
    blocks = section[section.index(first) :]
    command = next(line for line in blocks.splitlines() if line.startswith("    bash scripts/lab/"))
    return command.removeprefix("    bash scripts/lab/run-session.sh ").split()


def _planned_inline(root, first):
    """The same for a command that section gives inside the sentence that starts with `first`."""
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("\n## The session of 2026-12-22") :]
    sentence = " ".join(section[section.index(first) :].split())
    command = sentence[sentence.index("`bash scripts/lab/run-session.sh ") :].split("`")[1]
    return command.removeprefix("bash scripts/lab/run-session.sh ").split()


def _in_session(calls, number):
    """A run's calls, with its captures under the stamp its place in a session gives it."""
    return [call.replace("-t/", f"-t-{number}/") for call in calls]


def _session_1222(root, tmp_path, names, codes=None, r3_answers=True):
    """The names in one start, on the captures each run gave on 2026-12-22. Every port test goes unanswered
    but the one of R3's management address, which is open unless `r3_answers` is false."""
    built = tmp_path / "built"
    admin_state(root, built / "admin-state")
    r3_ssh(root, built / "r3-ssh")
    link_stop(root, built / "link-stop")
    shutil.copytree(root / RECORDED / "second-platform-cat8000v", built / "second-platform")
    answer = '#!/bin/sh\ncase "$*" in *10.10.20.190/22*) exit 0 ;; esac\nexit 124\n'
    if not r3_answers:
        answer = LIVE_STAND_INS["timeout"]
    return _live_session(root, tmp_path, codes, names=names, captures=built, stand_ins={"timeout": answer})


PROBE_CALLS = LIVE_CALLS[:2] + ["cml_lab.py inspect output/lab/probe-t-1-cml", "labctl.py probe"]
SECOND_PLATFORM_CALLS = [call.replace("-t-2/", "-t/") for call in LIVE_CALLS[4:-1]]
LAST_CALLS = ["cml_lab.py remove-r3", "labctl.py reset", "labctl.py enable-retry"]


def test_the_2026_12_22_sessions_command_minus_the_lab_runs_every_name_as_predicted(root, tmp_path):
    """One start, each login typed once, eight names, every call in order, each prediction held, and
    exit 0. A script that asked for a login again would find the input closed and exit 2, which would
    stop the session. This shows that the scripts fit together, not what a router or CML does."""
    names = _planned(root, "The command")
    assert names == [
        "probe",
        "admin-state",
        "second-platform:cat8000v",
        "r3-ssh",
        "link-stop",
        "remove-r3",
        "reset",
        "enable-retry",
    ]
    result, calls, session_log, run_log = _session_1222(root, tmp_path, names)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == [
        *PROBE_CALLS,
        *_in_session(ADMIN_STATE_CALLS, 2),
        *_in_session(SECOND_PLATFORM_CALLS, 3),
        *_in_session(R3_SSH_CALLS, 4),
        *_in_session(LINK_STOP_CALLS, 5),
        *LAST_CALLS,
    ]
    assert "session t: 8 of 8 named runs ran" in session_log
    for name in names:
        assert _row(session_log, name, 0), name
    assert "where it stopped" not in session_log
    logs = {
        name: (tmp_path / "clone" / "output" / "lab" / f"{name}-t-{number}.log").read_text(encoding="utf-8")
        for name, number in (("admin-state", 2), ("r3-ssh", 4), ("link-stop", 5))
    }
    assert _in_order(logs["admin-state"].splitlines(), ADMIN_STATE_VERDICT)
    assert f"10 findings and 2 notes, as {NEXT_CAT8000V_EXPECT} predicts" in run_log
    assert "hold the same data" in logs["r3-ssh"]
    assert "8 findings and 1 note, as scripts/lab/expect-link-stop.txt predicts" in logs["link-stop"]
    everything = "\n".join([result.stdout, result.stderr, session_log, run_log, *logs.values()])
    for secret in SECRETS:
        assert secret not in everything


def test_the_shorter_session_is_the_whole_one_without_link_stop(root, tmp_path):
    whole = _planned(root, "The command")
    shorter = _planned(root, "When time is short")
    assert shorter == [name for name in whole if name != "link-stop"]
    result, calls, session_log, _ = _session_1222(root, tmp_path, shorter)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not [call for call in calls if call.endswith(("stop-r3-link", "start-r3-link"))]
    assert calls[-3:] == LAST_CALLS
    assert "session t: 7 of 7 named runs ran" in session_log


@pytest.mark.parametrize(
    ("link", "r3_ssh_exit", "said"),
    [
        (False, 1, "nothing was typed at 10.10.20.190: R3 has no management link that CML shows"),
        (True, 4, NO_WAY),
    ],
    ids=["add-r3 stopped before R3 had its link", "R3 has its link and never booted"],
)
def test_that_session_with_an_r3_that_never_comes_up_still_cleans_up_and_times_the_retry(
    root, tmp_path, link, r3_ssh_exit, said
):
    """add-r3 stops. Without R3's management link r3-ssh ends at its link check, with exit 1. With the
    link of an R3 that never booted it ends at its port check, with exit 4 and a line that names an R3
    that is not up among the causes. link-stop finds no neighbor. Neither ends with exit 2, which would
    have cost the three names after them."""
    names = _planned(root, "The command")
    codes = {"add-r3": 1, "wait-r3-up": 1} | ({} if link else {"r3-management": 1})
    result, calls, session_log, _ = _session_1222(root, tmp_path, names, codes, r3_answers=False)
    assert result.returncode == 3, result.stdout + result.stderr
    assert calls == [
        *PROBE_CALLS,
        *_in_session(ADMIN_STATE_CALLS, 2),
        "labctl.py reset",
        "cml_lab.py add-r3 cat8000v",
        "cml_lab.py r3-management",
        "labctl.py wait-r3-up 60",
        *LAST_CALLS,
    ]
    assert "session t: 8 of 8 named runs ran" in session_log
    for name in ("second-platform:cat8000v", "link-stop"):
        assert _row(session_log, name, 1).endswith("stopped early"), name
    assert _row(session_log, "r3-ssh", r3_ssh_exit)
    r3_ssh_log = tmp_path / "clone" / "output" / "lab" / "r3-ssh-t-4.log"
    assert said in r3_ssh_log.read_text(encoding="utf-8").splitlines()[-1]
    for name in ("admin-state", "remove-r3", "reset", "enable-retry"):
        assert _row(session_log, name, 0), name


def test_the_shortest_session_needs_no_r3_and_leaves_no_tunnel(root, tmp_path):
    """The fallback the README gives for the least time: the probe, admin-state, which ends with its own
    reset, and enable-retry. No call is made to add, reach, or remove R3."""
    names = _planned_inline(root, "Shorter still")
    assert names == ["probe", "admin-state", "enable-retry"]
    result, calls, session_log, _ = _session_1222(root, tmp_path, names)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == [*PROBE_CALLS, *_in_session(ADMIN_STATE_CALLS, 2), "labctl.py enable-retry"]
    assert calls[-2] == "labctl.py reset"
    assert "session t: 3 of 3 named runs ran" in session_log


def test_the_cleanup_alone_is_the_whole_sessions_last_three_names(root, tmp_path):
    names = _planned_inline(root, "To clean up alone")
    assert names == _planned(root, "The command")[-3:]
    result, calls, session_log, _ = _session_1222(root, tmp_path, names)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == [*LIVE_CALLS[:2], *LAST_CALLS]  # both checks first, as its minutes count them
    assert "session t: 3 of 3 named runs ran" in session_log


# Every call run-bgp-holdtimer.sh makes to the lab, in order.
HOLDTIMER_CALLS = [
    "labctl.py setup-bgp-fast",
    "labctl.py wait-bgp-up 180",
    "labctl.py check-hold-time",
    "ncv snapshot captures/bgp-holdtimer-t/pre",
    "cml_capture.py start",
    "labctl.py bgp-block",
    "labctl.py wait-bgp-down 60",
    "ncv snapshot captures/bgp-holdtimer-t/post",
    "labctl.py bgp-unblock",
    "labctl.py wait-bgp-up 240",
    "ncv snapshot captures/bgp-holdtimer-t/restored",
    "cml_capture.py stop captures/bgp-holdtimer-t/link.pcap",
]
HOLDTIMER_DONE = "== t done: captures in captures/bgp-holdtimer-t, reports and log in output/lab/"


def _holdtimer(root, tmp_path, pcap, codes=None, **extra):
    """run-bgp-holdtimer.sh from start to end, from a copy of scripts/lab, with the logins typed in
    and only the lab replaced: `ncv snapshot` copies the 2026-11-20 captures, and the packet capture
    it saves is `pcap`. The script sets its stamp itself and does not read NCV_STAMP, so `date` is a
    stand-in too and prints `t` everywhere. Returns (process, calls, the log's lines, the path of the
    packet summary)."""
    clone, day = tmp_path / "clone", root / "fixtures" / "lab-2026-11-20"
    shutil.copytree(root / "scripts" / "lab", clone / "scripts" / "lab")
    (clone / "fixtures" / day.name).mkdir(parents=True)
    shutil.copy(day / "intent-bgp-holdtimer.yaml", clone / "fixtures" / day.name)
    stand_ins = {"ip": "#!/bin/sh\nexit 0\n", "date": "#!/bin/sh\necho t\n"}
    captures = str(day / "bgp-holdtimer")
    env = _without_the_lab(root, tmp_path, stand_ins, codes, T_CAPTURES=captures, T_PCAP=str(pcap), **extra)
    command = ["bash", str(clone / "scripts" / "lab" / "run-bgp-holdtimer.sh")]
    typed = "\nfirst-secret\nenable-secret\n"  # the default CML user, then both passwords
    result = subprocess.run(command, input=typed, capture_output=True, text=True, env=env, timeout=60)
    calls = (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines()
    logs = clone / "output" / "lab"
    log = (logs / "bgp-holdtimer-t.log").read_text(encoding="utf-8").splitlines()
    return result, calls, log, logs / "bgp-holdtimer-t-pcap.txt"


def test_the_holdtimer_run_minus_the_lab_ends_with_its_packet_summary(root, tmp_path):
    """The published 2026-11-20 captures and packet capture give the run's three exits and the
    published packet summary, in its own file and in the log. No login reaches the output."""
    published = root / "fixtures" / "lab-2026-11-20" / "bgp-holdtimer-pcap"
    result, calls, log, summary = _holdtimer(root, tmp_path, published / "link.pcap")
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == HOLDTIMER_CALLS
    assert _in_order(log, ["change compare exit=1", "restored compare exit=0"])
    text = (published / "summary.txt").read_text(encoding="utf-8")
    assert summary.read_text(encoding="utf-8") == text
    at = log.index("== t packet summary of captures/bgp-holdtimer-t/link.pcap")
    assert log[at - 1] == "== t packet capture: stop and save captures/bgp-holdtimer-t/link.pcap"
    assert log[at + 1 :] == [*text.splitlines(), HOLDTIMER_DONE]
    for secret in SECRETS:
        assert secret not in "\n".join([result.stdout, result.stderr, *log])


def test_the_holdtimer_run_says_so_when_its_packet_capture_cannot_be_read(root, tmp_path):
    """run-bgp-holdtimer.sh keeps its own copy of cap_stop's pipe, and takes the tool's exit on the
    line right after it. A command in between would lose the exit, and the step with it. The run
    keeps its exit 0."""
    not_a_pcap = tmp_path / "bad.pcap"
    not_a_pcap.write_bytes(b"not a capture")
    result, calls, log, summary = _holdtimer(root, tmp_path, not_a_pcap)
    assert (result.returncode, calls) == (0, HOLDTIMER_CALLS)
    said = summary.read_text(encoding="utf-8").splitlines()
    assert len(said) == 1
    assert log[-4:] == [
        "== t packet summary of captures/bgp-holdtimer-t/link.pcap",
        *said,
        "== t no packet summary: bgp_pcap.py exited 2, and output/lab/bgp-holdtimer-t-pcap.txt holds"
        " what it printed instead",
        HOLDTIMER_DONE,
    ]


@pytest.mark.parametrize(
    ("codes", "extra", "step", "not_called"),
    [
        ({"start": 1}, {}, "no packet capture; the run goes on without one", ("cml_capture.py stop",)),
        ({"stop": 1}, {}, "could not save the packet capture", ()),
        ({}, {"NCV_PCAP": "0"}, None, ("cml_capture.py",)),
    ],
    ids=["the capture cannot start", "the capture cannot be saved", "NCV_PCAP=0"],
)
def test_the_holdtimer_run_with_no_packet_capture_ends_with_no_summary(
    root, tmp_path, codes, extra, step, not_called
):
    result, calls, log, summary = _holdtimer(root, tmp_path, tmp_path / "never-read", codes, **extra)
    assert result.returncode == 0
    assert calls == [call for call in HOLDTIMER_CALLS if not call.startswith(not_called)]
    assert log[-1] == HOLDTIMER_DONE
    assert step is None or log.count(f"== t {step}") == 1
    assert not summary.exists()
    assert not [line for line in log if "packet summary" in line]


def _sweep(root, tmp_path, *words, repo=True, extra=None):
    """scripts/lab/sweep.sh from a copy inside a new repository (or a plain directory), whose
    files hold the words the sweep should and should not find. `extra` adds untracked files."""
    work = tmp_path / "work"
    (work / "scripts" / "lab").mkdir(parents=True)
    (work / "docs" / "artifacts").mkdir(parents=True)
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(tmp_path)}
    files = {
        "tracked.md": "the eight runs\n",
        "untracked.txt": "the Eighth run\n",
        "other.txt": "height and weight\n",
        "HANDOFF.md": "eight\n",
        "docs/artifacts/x.svg": "<svg>eight</svg>\n",
        **(extra or {}),
    }
    for name, text in files.items():
        (work / name).write_text(text, encoding="utf-8")
    shutil.copy(root / "scripts" / "lab" / "sweep.sh", work / "scripts" / "lab" / "sweep.sh")
    if repo:
        subprocess.run(["git", "init", "-q", str(work)], check=True, env=env)
        subprocess.run(["git", "-C", str(work), "add", "tracked.md", "HANDOFF.md"], check=True, env=env)
    return subprocess.run(
        ["bash", str(work / "scripts" / "lab" / "sweep.sh"), *words],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        cwd=tmp_path,
        stdin=subprocess.DEVNULL,
    )


def _hits(result):
    return sorted(line.split(":")[0] for line in result.stdout.splitlines())


def test_the_sweep_matches_each_word_whole_in_any_case_tracked_or_not(root, tmp_path):
    both = _sweep(root, tmp_path, "eight", "eighth")
    assert (both.returncode, both.stderr) == (0, "")
    assert _hits(both) == ["tracked.md", "untracked.txt"]  # not height, weight, HANDOFF.md, or the SVG


def test_the_sweep_does_not_match_a_word_inside_a_longer_one(root, tmp_path):
    result = _sweep(root, tmp_path, "eight")
    assert (result.returncode, _hits(result)) == (0, ["tracked.md"])


def test_the_sweep_finds_the_phrases_of_its_list_in_any_case_whatever_the_words(root, tmp_path):
    """The count words are the smaller half of the sweep. The phrase list is how it finds a
    sentence such as the status prediction's caveat once a run has made it false."""
    notes = "NX-OS HAS NOT been tried\nit is true as written\nV_OPER was checked by replay, not on a device\n"
    result = _sweep(root, tmp_path, "zebra", extra={"notes.md": notes})
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == [
        "notes.md:1:NX-OS HAS NOT been tried",
        "notes.md:3:V_OPER was checked by replay, not on a device",
    ]


def test_the_sweep_says_so_when_nothing_matches(root, tmp_path):
    result = _sweep(root, tmp_path, "zebra")
    assert (result.returncode, result.stdout, result.stderr) == (0, "no hits\n", "")


@pytest.mark.parametrize("words", [[], ["ei.ght"], ["eight", "nine9"], ["-x"]])
def test_the_sweep_refuses_bad_usage_with_exit_2(root, tmp_path, words):
    result = _sweep(root, tmp_path, *words)
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.startswith("usage: sweep.sh <word> [<word> ...]")


def test_the_sweep_passes_a_failed_search_through_rather_than_report_no_hits(root, tmp_path):
    result = _sweep(root, tmp_path, "eight", repo=False)
    assert result.returncode == 128
    assert "no hits" not in result.stdout


def test_the_sweep_prints_its_header_with_h(root, tmp_path):
    result = _sweep(root, tmp_path, "-h")
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines()[0].startswith("Sweep for sentences")
