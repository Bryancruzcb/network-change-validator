"""scripts/lab/srlinux: the files of the SR Linux run agree, and its script does what it says.

No router, no Docker, and no network. The prediction is checked against the answers of the
development rehearsal (tests/data/srlinux-26.7.2, see SOURCE.md there), which is not the recorded
run: test_srlinux_evidence.py reads that one's captures. The script is run under bash, from a copy, with
a stand-in `docker` that logs its calls and answers as SR Linux's CLI does, and an interpreter stand-in
that gives `ncv snapshot` those saved answers. Those tests are skipped on Windows, which has no
dependable bash on PATH; the Ubuntu CI jobs run them.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml
from srlinux_answers import DATA, devices_file, replay, saved

from ncv.cli import main
from ncv.intent import load_intent
from ncv.srlinux import load_devices, snapshot_srlinux

LAB = "scripts/lab/srlinux"
NODES = {"srl1": 57843, "srl2": 57844}

needs_bash = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="needs bash; Windows has no dependable bash on PATH",
)


EXPECT = f"{LAB}/expect-srlinux.txt"
# The two lines check_findings.py prints when a report is exactly what the expect file predicts.
AS_PREDICTED = "13 findings and 3 notes, as {} predicts"
REASONS_AS_PREDICTED = "2 reasons, word for word as predicted"


def _check_findings(root):
    """scripts/lab/check_findings.py, which the run script calls: the reader of an expect file."""
    path = root / "scripts" / "lab" / "check_findings.py"
    spec = importlib.util.spec_from_file_location("check_findings", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- the files agree with each other -------------------------------------------------------


def test_the_devices_file_names_the_ports_the_topology_opens_on_loopback_only(root):
    topology = yaml.safe_load((root / LAB / "srl.clab.yml").read_text(encoding="utf-8"))
    nodes = topology["topology"]["nodes"]
    assert {name: node["ports"] for name, node in nodes.items()} == {
        name: [f"127.0.0.1:{port}:443"] for name, port in NODES.items()
    }
    devices = load_devices(root / LAB / "devices.yaml")
    assert {device.name: (device.host, device.port) for device in devices} == {
        name: ("127.0.0.1", port) for name, port in NODES.items()
    }
    ca_file = str(root / LAB / "clab-ncv-srl" / ".tls" / "ca" / "ca.pem")
    assert {device.ca_file for device in devices} == {ca_file}
    assert topology["topology"]["kinds"]["nokia_srlinux"]["certificate"] == {"sans": ["127.0.0.1"]}


def test_both_images_are_named_by_tag_and_digest(root):
    pinned = re.compile(r"ghcr\.io/[a-z/-]+:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}")
    topology = yaml.safe_load((root / LAB / "srl.clab.yml").read_text(encoding="utf-8"))
    assert pinned.fullmatch(topology["topology"]["kinds"]["nokia_srlinux"]["image"])
    script = (root / LAB / "run-srlinux.sh").read_text(encoding="utf-8")
    assert pinned.fullmatch(re.search(r"^CLAB=(\S+)$", script, re.MULTILINE).group(1))


def test_the_names_of_the_lab_all_start_the_same_way(root):
    """The script looks for leftovers, and destroys, by this prefix only."""
    topology = yaml.safe_load((root / LAB / "srl.clab.yml").read_text(encoding="utf-8"))
    assert (topology["name"], topology["prefix"]) == ("ncv-srl", "__lab-name")
    assert topology["mgmt"]["network"] == "ncv-srl-mgmt"


# --- the prediction, on the development answers --------------------------------------------


def _compare(root, tmp_path, before, after, intent=None):
    """`ncv diff`'s exit code and report for two ways to answer the collector's questions."""
    devices = devices_file(tmp_path, *NODES)
    for name, ask in (("before", before), ("after", after)):
        snapshot_srlinux(devices, tmp_path / name, True, ask=ask)
    out = tmp_path / "report"
    stages = [str(tmp_path / "before"), str(tmp_path / "after")]
    intent = intent or root / LAB / "intent-srlinux.yaml"
    code = main(["diff", *stages, "--intent", str(intent), "--report", str(out)])
    return code, json.loads((out / "report.json").read_text(encoding="utf-8"))


def test_the_intent_holds_before_the_change(root, tmp_path):
    assert load_intent(root / LAB / "intent-srlinux.yaml").intent_id == "srlinux-two-node-lab"
    code, report = _compare(root, tmp_path, replay("pre"), replay("pre"))
    assert (code, report["findings"]) == (0, [])


def test_the_change_gives_the_predicted_findings_and_notes_and_no_other(root, tmp_path, monkeypatch, capsys):
    check = _check_findings(root)
    text = (root / EXPECT).read_text(encoding="utf-8")
    predicted = check.parse_expected(text, EXPECT)
    assert len(predicted) == 13
    # Named by no rule: the added line that says the port is disabled, and the subinterfaces.
    assert check.parse_expected_notes(text, EXPECT) == {
        ("NOTE", "srl1", "config", "+1", "-0"),
        ("NOTE", "srl1", "status", "ethernet-1/1.0", "up", "down"),
        ("NOTE", "srl2", "status", "ethernet-1/1.0", "up", "down"),
    }
    code, report = _compare(root, tmp_path, replay("pre"), replay("post"))
    assert code == 1
    found = {(item["policy_id"], item["device"], item["path"]) for item in report["findings"]}
    assert (found, len(report["findings"])) == (predicted, 13)
    # The check the run script makes, on the same two files.
    capsys.readouterr()
    monkeypatch.chdir(root)
    report_json = str(tmp_path / "report" / "report.json")
    assert check.main(["check_findings.py", report_json, EXPECT]) == 0
    assert capsys.readouterr().out == f"{AS_PREDICTED.format(Path(EXPECT))}\n{REASONS_AS_PREDICTED}\n"
    written = (tmp_path / "report" / "report.md").read_text(encoding="utf-8")
    assert "  - `srl1`: 1 added, 0 removed\n" in written
    assert written.count("    - `ethernet-1/1.0`: was `up`, is `down`\n") == 2


MARKED = "; the post snapshot marks it administratively down or deleted"
NOT_MARKED = "; the post snapshot does not mark it administratively down"


def test_the_two_status_reasons_tell_the_disabled_port_from_the_one_that_lost_its_link(root, tmp_path):
    """The expect file predicts the two reasons word for word, and README.md in the lab's folder
    gives the two endings."""
    _, report = _compare(root, tmp_path, replay("pre"), replay("post"))
    reasons = {item["device"]: item["why"] for item in report["findings"] if item["policy_id"] == "V_OPER"}
    down = "ethernet-1/1 must be up, is down"
    assert reasons == {"srl1": down + MARKED, "srl2": down + NOT_MARKED}
    text = (root / EXPECT).read_text(encoding="utf-8")
    assert _check_findings(root).parse_expected_reasons(text, EXPECT) == {
        ("WHY", "V_OPER", device, "interface.ethernet-1/1.oper_status", *why.split())
        for device, why in reasons.items()
    }
    readme = " ".join((root / LAB / "README.md").read_text(encoding="utf-8").split())
    assert f'srl1\'s port was disabled, so its reason ends "{MARKED}"' in readme
    assert f'srl2\'s port only lost its link, so its reason ends "{NOT_MARKED}"' in readme


def test_the_lab_scripts_page_speaks_of_why_lines_in_its_own_files_only(root):
    """scripts/lab/README.md says which expect file holds WHY lines. It says so of the files beside
    it, which its table row names: this lab's file holds two as well."""
    check, lab = _check_findings(root), root / "scripts" / "lab"
    holders = [
        path.name
        for path in sorted(lab.glob("expect-*.txt"))
        if check.parse_expected_reasons(path.read_text(encoding="utf-8"), path.name)
    ]
    assert holders == ["expect-admin-state.txt"]
    readme = " ".join((lab / "README.md").read_text(encoding="utf-8").split())
    assert "word for word; of the files here only the admin-state one holds any." in readme
    assert "only the admin-state file holds any" not in readme


def test_a_status_rule_on_the_subinterface_does_not_say_that_nobody_shut_it(root, tmp_path):
    """No rule of the lab's intent names one. srl1's went down because an operator disabled its
    port, and it reads `enable` all the same, so its reason leaves the admin state out."""
    text = (root / LAB / "intent-srlinux.yaml").read_text(encoding="utf-8")
    rule = "name: ethernet-1/1, max_in_errors: 10, max_crc: 0, oper_status: up"
    assert text.count(rule) == 2
    intent = tmp_path / "intent.yaml"
    intent.write_text(text.replace(rule, "name: ethernet-1/1.0, oper_status: up"), encoding="utf-8")
    _, report = _compare(root, tmp_path, replay("pre"), replay("post"), intent)
    reasons = {item["device"]: item["why"] for item in report["findings"] if item["policy_id"] == "V_OPER"}
    down = "ethernet-1/1.0 must be up, is down"
    assert reasons == {"srl1": down, "srl2": down + NOT_MARKED}


def test_a_note_the_file_does_not_predict_fails_the_check(root, tmp_path, capsys):
    """The same report against the file with one NOTE line taken out: the findings still match, and
    the note that line predicted is now one too many."""
    check = _check_findings(root)
    _compare(root, tmp_path, replay("pre"), replay("post"))
    line = "NOTE srl2 status ethernet-1/1.0 up down\n"
    text = (root / EXPECT).read_text(encoding="utf-8")
    assert text.count(line) == 1
    fewer = tmp_path / "expect.txt"
    fewer.write_text(text.replace(line, ""), encoding="utf-8")
    capsys.readouterr()
    assert check.main(["check_findings.py", str(tmp_path / "report" / "report.json"), str(fewer)]) == 1
    assert capsys.readouterr().out.splitlines()[0] == f"unexpected: {line.strip()}"


@pytest.mark.parametrize(("limit", "findings"), [(10, []), (0, [("V_ERR", "srl2")])])
def test_one_error_packet_after_the_port_came_back_is_no_finding(root, tmp_path, limit, findings):
    """What the first rehearsal met: srl2's interfaces as they answered after the undo, and the
    rest as before the change. With the limit of 0 the intent had then, it is a finding."""

    def restored(device, question, reply):
        if (device, question) == ("srl2", "interface"):
            return {"result": saved("restored", device, question)}

    text = (root / LAB / "intent-srlinux.yaml").read_text(encoding="utf-8")
    assert text.count("max_in_errors: 10,") == 2
    intent = tmp_path / "intent.yaml"
    intent.write_text(text.replace("max_in_errors: 10,", f"max_in_errors: {limit},"), encoding="utf-8")
    code, report = _compare(root, tmp_path, replay("pre"), replay("pre", restored), intent)
    assert code == (1 if findings else 0)
    assert [(item["policy_id"], item["device"]) for item in report["findings"]] == findings


# --- no login in the repository ------------------------------------------------------------

# The SHA-256 of the login password Nokia publishes for this image, and its length. The files say
# where to look it up and do not hold it.
PUBLISHED_LENGTH = 10
PUBLISHED_SHA256 = "098d659361a5c98b61e12973ea3bb966a8b0920f2fcf9d7a5e2459cd83505ef9"


def test_no_file_of_this_collector_or_its_run_holds_the_images_published_password(root):
    files = [root / "src" / "ncv" / "srlinux.py", root / "README.md", *(root / "docs").glob("*.md")]
    recorded = [path for path in (root / "fixtures").glob("srlinux-*/**/*") if path.is_file()]
    assert len(recorded) == 3 * 6 + 3
    files += [*recorded, *(root / "docs" / "artifacts").glob("srlinux-*")]
    files += [root / "scripts" / "lab" / "README.md", root / "scripts" / "lab" / "_lib.sh"]
    files += (root / "tests").glob("*srlinux*.py")
    files += [path for path in (root / LAB).glob("*") if path.is_file()]
    files += [path for path in DATA.rglob("*") if path.is_file()]
    assert len(files) > 25
    for path in files:
        data = path.read_bytes()
        windows = {data[index : index + PUBLISHED_LENGTH] for index in range(len(data))}
        assert not any(hashlib.sha256(window).hexdigest() == PUBLISHED_SHA256 for window in windows), path


# --- the script, with nothing real behind it -----------------------------------------------

# A stand-in `docker`. It logs each call in $T_STATE/calls. The link between the routers is up
# until the change disables the port, and the CLI lines are the ones SR Linux 26.7.2 printed in
# development; a path that matches nothing prints nothing there too.
DOCKER = r"""#!/usr/bin/env bash
echo "$*" >> "$T_STATE/calls"
link=$(cat "$T_STATE/link" 2>/dev/null || echo "${T_LINK:-up}")
path=${*: -1}; path=${path#info flat from state }
answer() { echo "${path/#\//\/ }$1"; }
case "$*" in
  info) exit "${T_INFO:-0}" ;;
  "ps -a "*) printf '%s' "${T_CONTAINERS:-}" ;;
  "network ls "*) printf '%s' "${T_NETWORKS:-}" ;;
  "run "*"--name ncv-srl-memory "*) echo "MemAvailable:    ${T_FREE_KB:-6291456} kB" ;;
  *" containerlab deploy "*) mkdir -p clab-ncv-srl; echo "made-up deploy line"; exit "${T_DEPLOY:-0}" ;;
  *" containerlab destroy "*) exit "${T_DESTROY:-0}" ;;
  *" admin-state disable") echo down > "$T_STATE/link" ;;
  *" admin-state enable") echo up > "$T_STATE/link" ;;
  *" last-change") answer " \"2026-12-23T04:29:43.073Z ($RANDOM seconds ago)\"" ;;
  *" session-state") [ "$link" = up ] && answer " established" || answer " active" ;;
  *" adjacency-state") [ "$link" = down ] || answer " full" ;;
  *" active-routes") [ "$link" = up ] && answer " 1" || answer " 0" ;;
  *" active") [ "$link" = down ] || answer " true" ;;
  *) echo "unexpected docker call: $*" >&2; exit 99 ;;
esac
"""
# The interpreter stand-in: `ncv snapshot` gets the saved answers in place of the network, by the
# name of the stage it writes, and everything else goes to the real interpreter.
PYTHON = r"""#!/usr/bin/env bash
if [ "${1:-} ${2:-} ${3:-}" = "-m ncv snapshot" ]; then
  shift 2
  exec "$T_PYTHON" "$T_STATE/snapshot.py" "$@"
fi
exec "$T_PYTHON" "$@"
"""
SNAPSHOT = """import sys
from pathlib import Path
from srlinux_answers import replay
import ncv.srlinux
from ncv.cli import main
stage = "post" if Path(sys.argv[sys.argv.index("--output") + 1]).name == "post" else "pre"
ncv.srlinux.https_ask = lambda user, password: replay(stage)
ncv.srlinux._require_ca_files = lambda *args: None
sys.exit(main(sys.argv[1:]))
"""


class _Lab:
    """A copy of scripts/lab with the two stand-ins, and what a run of its script needs."""

    def __init__(self, root, tmp_path):
        self.copy, self.state = tmp_path / "copy", tmp_path / "state"
        shutil.copytree(
            root / "scripts" / "lab",
            self.copy / "scripts" / "lab",
            ignore=shutil.ignore_patterns("clab-*", "__pycache__"),
        )
        self.state.mkdir()
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        for path, text in (
            (bin_dir / "docker", DOCKER),
            (bin_dir / "py", PYTHON),
            (self.state / "snapshot.py", SNAPSHOT),
        ):
            path.write_text(text, encoding="utf-8")
            path.chmod(0o755)
        path = [str(root / "src"), str(root / "tests"), os.environ.get("PYTHONPATH")]
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "PYTHONPATH": os.pathsep.join(filter(None, path)),
            "NCV_PYTHON": str(bin_dir / "py"),
            "NCV_SRL_USER": "made-up-user",
            "NCV_SRL_PASS": "made-up-pass",
            "NCV_STAMP": "test",
            "T_PYTHON": sys.executable,
            "T_STATE": str(self.state),
        }

    def start(self, *args, **env):
        merged = {name: value for name, value in {**self.env, **env}.items() if value is not None}
        return subprocess.Popen(
            ["bash", str(self.copy / LAB / "run-srlinux.sh"), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            env=merged,
            # A test runner started in the background hands SIGINT on ignored, and bash cannot trap that.
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
        )

    def run(self, *args, **env):
        process = self.start(*args, **env)
        out, err = process.communicate(timeout=120)
        return process.returncode, out, err

    def calls(self, word=""):
        path = self.state / "calls"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [line for line in lines if word in line]

    def made(self):
        return [name for name in ("captures", "output") if (self.copy / name).exists()]


@pytest.fixture
def lab(root, tmp_path):
    return _Lab(root, tmp_path)


@needs_bash
def test_the_script_run_on_the_saved_answers_ends_with_the_prediction(lab):
    """Every line of the script, with no router: the waits, the three captures, the comparisons,
    the undo, and the destroy at the end."""
    code, out, err = lab.run()
    assert code == 0, out + err
    assert err == ""
    assert AS_PREDICTED.format(EXPECT) in out.splitlines()
    assert REASONS_AS_PREDICTED in out.splitlines()
    for line in ("baseline exit=0", "change exit=1", "restored exit=0"):
        assert line in out.splitlines()
    kept = re.findall(
        r"^(srl[12]) last changed its configuration at (\S+) before the (\S+) capture, (\S+) after it$",
        out,
        re.M,
    )
    assert [(node, stage) for node, _, stage, _ in kept] == [
        (node, stage) for stage in ("pre", "post", "restored") for node in NODES
    ]
    assert {time for _, before, _, after in kept for time in (before, after)} == {"2026-12-23T04:29:43.073Z"}
    log = (lab.copy / "output" / "lab" / "srlinux-test.log").read_text(encoding="utf-8")
    assert "made-up deploy line" in log
    assert "made-up-pass" not in out + log
    for stage in ("pre", "post", "restored"):
        source = lab.copy / "captures" / "srlinux-test" / stage / "SOURCE.json"
        captured = json.loads(source.read_text(encoding="utf-8"))["captured"]
        assert [(node, list(times)) for node, times in captured.items()] == [
            (node, ["start", "end"]) for node in NODES
        ]
    changes = [line for line in lab.calls("set / ")]
    assert changes == [
        f"exec ncv-srl-srl1 sr_cli -e -c set / interface ethernet-1/1 admin-state {word}"
        for word in ("disable", "enable")
    ]
    assert len(lab.calls("containerlab deploy")) == 1
    assert lab.calls()[-1].endswith("containerlab destroy --cleanup -t srl.clab.yml")
    assert len(lab.calls("containerlab destroy")) == 1


@needs_bash
def test_a_run_whose_two_reasons_end_the_other_way_round_exits_3(lab):
    """The findings and the notes are the predicted ones, by rule, router, and path. Only the two
    reasons differ: the copy's expect file has their endings the other way round. The answers are
    the saved ones, so this is the script's check and no router's behavior."""
    path = lab.copy / EXPECT
    text = path.read_text(encoding="utf-8")
    swapped = text.replace(MARKED, "@").replace(NOT_MARKED, MARKED).replace("@", NOT_MARKED)
    assert swapped != text
    path.write_text(swapped, encoding="utf-8")
    code, out, err = lab.run()
    assert code == 3, out + err
    lines = out.splitlines()
    why = "WHY V_OPER {} interface.ethernet-1/1.oper_status ethernet-1/1 must be up, is down{}"
    differences = [
        "missing: " + why.format("srl1", NOT_MARKED),
        "missing: " + why.format("srl2", MARKED),
        "unexpected: " + why.format("srl1", MARKED),
        "unexpected: " + why.format("srl2", NOT_MARKED),
    ]
    assert [line for line in lines if line.startswith(("missing:", "unexpected:"))] == differences
    assert f"change: findings, reasons, or notes are not the ones {EXPECT} predicts" in lines
    assert REASONS_AS_PREDICTED not in lines
    log = (lab.copy / "output" / "lab" / "srlinux-test.log").read_text(encoding="utf-8").splitlines()
    assert all(line in log for line in differences)
    # The run still went to the end: it undid the change, compared, and destroyed the lab.
    assert "restored exit=0" in lines
    assert len(lab.calls("containerlab destroy")) == 1


@needs_bash
def test_help_prints_the_header_and_asks_docker_nothing(lab):
    code, out, err = lab.run("-h")
    assert (code, err, lab.calls(), lab.made()) == (0, "", [], [])
    assert out.startswith("The Nokia SR Linux run in one command")


REFUSALS = [
    pytest.param({"NCV_SRL_USER": None}, "NCV_SRL_USER is not set.", 0, id="no user"),
    pytest.param({"NCV_SRL_PASS": ""}, "NCV_SRL_PASS is not set.", 0, id="empty password"),
    pytest.param({"NCV_PYTHON": "/nonexistent"}, "/nonexistent cannot import ncv.srlinux.", 0, id="no ncv"),
    pytest.param({"T_INFO": "1"}, "Docker does not answer.", 1, id="no docker"),
    pytest.param(
        {"T_CONTAINERS": "ncv-srl-srl1\n"}, "An earlier SR Linux lab is still there", 3, id="containers"
    ),
    pytest.param({"T_NETWORKS": "ncv-srl-mgmt\n"}, "An earlier SR Linux lab is still there", 3, id="network"),
    pytest.param({"T_FREE_KB": str(5499 * 1024)}, "Docker has 5499 MB of memory free", 4, id="memory"),
    pytest.param({"T_FREE_KB": "none"}, "Docker has 0 MB of memory free", 4, id="memory unknown"),
]


@needs_bash
@pytest.mark.parametrize(("env", "said", "calls"), REFUSALS)
def test_the_script_starts_nothing_and_exits_2_when_a_check_fails(lab, env, said, calls):
    """`calls` is how many times docker was asked: never before the login and the files are there."""
    code, out, err = lab.run(**env)
    assert code == 2, out + err
    assert out == ""
    assert err.startswith(said) and err.count("\n") == 1
    assert len(lab.calls()) == calls
    assert lab.calls("containerlab") == []  # an earlier lab is not destroyed either
    assert lab.made() == []


@needs_bash
def test_the_folder_of_an_earlier_lab_is_refused_and_kept(lab):
    left = lab.copy / LAB / "clab-ncv-srl"
    left.mkdir()
    code, _, err = lab.run()
    assert (code, lab.calls("containerlab"), left.is_dir()) == (2, [], True)
    assert err.startswith("An earlier SR Linux lab is still there")


@needs_bash
def test_an_intent_or_expect_file_that_is_missing_stops_the_script(lab):
    (lab.copy / LAB / "expect-srlinux.txt").unlink()
    code, _, err = lab.run()
    assert (code, lab.calls()) == (2, [])
    assert "scripts/lab/srlinux/expect-srlinux.txt" in err


@needs_bash
def test_a_deploy_that_fails_exits_1_and_what_it_started_is_destroyed(lab):
    code, out, _ = lab.run(T_DEPLOY="1")
    assert code == 1
    assert "the lab did not start" in out
    assert len(lab.calls("containerlab destroy")) == 1
    assert lab.calls("exec ") == []


@needs_bash
def test_a_destroy_that_fails_is_told(lab):
    code, out, _ = lab.run(T_DEPLOY="1", T_DESTROY="1")
    assert code == 1
    assert "could not destroy the lab" in out


@needs_bash
@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM"])
def test_a_run_that_is_interrupted_destroys_the_lab_once_and_exits_1(lab, name):
    """The routers never find each other here, so the script is in its first wait."""
    process = lab.start(T_LINK="down")
    deadline = time.monotonic() + 60
    while not lab.calls(" adjacency-state"):
        assert process.poll() is None and time.monotonic() < deadline
        time.sleep(0.05)
    process.send_signal(getattr(signal, name))
    out, err = process.communicate(timeout=60)
    assert process.returncode == 1, out + err
    assert "destroy the lab" in out
    assert len(lab.calls("containerlab destroy")) == 1
    assert not (lab.copy / "captures" / "srlinux-test" / "pre").exists()
