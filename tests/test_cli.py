"""Exit codes and argument handling for the `ncv` command line."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from importlib.metadata import version

import pytest
from srlinux_answers import devices_file, replay

from ncv import __version__
from ncv.cli import main
from ncv.report import finding_identity
from scripts.check_demo_findings import main as check_findings


def test_version_flag_prints_the_package_version(capsys):
    with pytest.raises(SystemExit) as error:
        main(["--version"])
    assert error.value.code == 0
    assert capsys.readouterr().out.strip() == f"ncv {__version__}"


def test_packaging_metadata_matches_the_module_version():
    # The two versions are declared in different files; a report that stamps one of
    # them is only useful while they agree.
    assert version("network-change-validator") == __version__


def test_diff_demo_exits_one(tmp_path, root):
    code = main(
        [
            "diff",
            str(root / "fixtures" / "pre"),
            str(root / "fixtures" / "post"),
            "--intent",
            str(root / "intents" / "demo.yaml"),
            "--report",
            str(tmp_path / "report"),
        ]
    )
    assert code == 1
    report_json = tmp_path / "report" / "report.json"
    assert report_json.exists()
    got = json.loads(report_json.read_text(encoding="utf-8"))["findings"]
    expected_path = root / "docs" / "artifacts" / "demo-report.json"
    expected = json.loads(expected_path.read_text(encoding="utf-8"))["findings"]
    assert [finding_identity(row) for row in got] == [finding_identity(row) for row in expected]
    assert check_findings(["check_demo_findings.py", str(report_json), str(expected_path)]) == 0


def _diff_demo(root, tmp_path, post):
    report = tmp_path / "report"
    code = main(
        [
            "diff",
            str(root / "fixtures" / "pre"),
            str(root / "fixtures" / post),
            "--intent",
            str(root / "intents" / "demo.yaml"),
            "--report",
            str(report),
        ]
    )
    return code, report


NOT_CHECKED_NONE = [
    "Not checked by this intent (not findings, and not a complete list):",
    "",
    "- Devices in the snapshots that the intent does not list: none",
    "- Config lines on the intent's devices that differ between the snapshots and that no rule names: none",
    "- Interfaces on the intent's devices whose status differs between the snapshots"
    " and that no status rule names: none",
]
STATUS_HEADING = NOT_CHECKED_NONE[-1].removesuffix(" none")


@pytest.mark.parametrize("post,code,count", [("post", 1, 9), ("pre", 0, 0)])
def test_diff_writes_the_not_checked_section_and_keeps_its_exit_code_and_output(
    tmp_path, root, capsys, post, code, count
):
    """The section is a note, not a finding: the exit code and what ncv diff prints are what they
    were before it. The demo's two changed config lines are both named by rules, and so is r2's
    interface that went down, by a status rule, so nothing is left to list on either pair."""
    got, report = _diff_demo(root, tmp_path, post)
    assert got == code
    assert json.loads(capsys.readouterr().out) == {
        "report": str(report / "report.json"),
        "finding_count": count,
    }
    payload = json.loads((report / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"] == {
        "devices": [],
        "config_lines": {"r1": {"added": 0, "removed": 0}, "r2": {"added": 0, "removed": 0}},
        "interface_status": {"r1": {}, "r2": {}},
        "interface_status_unreported": {"r1": 0, "r2": 0},
        "not_compared": {"config_lines": {}, "interface_status": {}},
    }
    md = (report / "report.md").read_text(encoding="utf-8")
    assert "\n".join(NOT_CHECKED_NONE) + "\n\n_ncv " in md


SECRET = "s3cr3t-made-up-0d9f"
NOT_CHECKED_LINE = re.compile(
    r"Not checked by this intent \(not findings, and not a complete list\):"
    r"|- Devices in the snapshots that the intent does not list: (none|[0-9]+)"
    r"|  - `R2`"
    r"|- Config lines on the intent's devices that differ between the snapshots"
    r" and that no rule names:( none)?"
    r"|  - `R[13]`: [0-9]+ added, [0-9]+ removed"
    r"|  - `R3`: not compared \(its running-config is in neither snapshot\)"
    r"|- Interfaces on the intent's devices whose status differs between the snapshots"
    r" and that no status rule names: not compared"
    r" \(neither snapshot holds interface records for any intent device\)"
)


def _write_snapshot(path, running_r1):
    path.mkdir()
    sections = {
        "ospf": {"R1": {"neighbors": {}}, "R2": {"neighbors": {}}},
        "config": {"R1": {"running": running_r1}},
    }
    for name, section in sections.items():
        (path / f"{name}.json").write_text(json.dumps(section), encoding="utf-8")


def test_a_changed_config_line_that_holds_a_secret_reaches_no_output(tmp_path, capsys):
    """A made-up secret sits in a line that changes between the snapshots, on a device the intent
    lists. The report counts the change, and the secret is in neither report file, nor in what
    ncv prints. Each check reads a flag, so a failure cannot print the line either."""
    base = "hostname R1\ninterface Ethernet0/1\n ip address 10.0.0.1 255.255.255.0\n"
    _write_snapshot(tmp_path / "pre", base + f"username ops secret 9 {SECRET}-old\n")
    _write_snapshot(tmp_path / "post", base + f"username ops secret 9 {SECRET}-new\n")
    intent = tmp_path / "intent.yaml"
    intent.write_text("intent_id: secret\nversion: 1\ndevices: [R1, R3]\n", encoding="utf-8")
    report = tmp_path / "report"
    code = main(
        [
            "diff",
            str(tmp_path / "pre"),
            str(tmp_path / "post"),
            "--intent",
            str(intent),
            "--report",
            str(report),
        ]
    )
    assert code == 1  # R3, listed and in neither snapshot, is a V_DRIFT finding
    printed = capsys.readouterr()
    outputs = {
        "report.json": (report / "report.json").read_text(encoding="utf-8"),
        "report.md": (report / "report.md").read_text(encoding="utf-8"),
        "stdout": printed.out,
        "stderr": printed.err,
    }
    leaked = sorted(name for name, text in outputs.items() if SECRET in text)
    assert leaked == [], "the made-up secret reached these outputs"
    not_checked = json.loads(outputs["report.json"])["not_checked"]
    assert set(not_checked) == {
        "devices",
        "config_lines",
        "interface_status",
        "interface_status_unreported",
        "not_compared",
    }
    assert not_checked["devices"] == ["R2"]
    assert not_checked["config_lines"] == {"R1": {"added": 1, "removed": 1}, "R3": None}
    for counts in not_checked["config_lines"].values():
        assert counts is None or all(type(value) is int for value in counts.values())
    # The snapshots hold no interface data, so neither intent device is compared, and one line says so.
    assert not_checked["interface_status"] == {"R1": None, "R3": None}
    neither = {"in_pre": False, "in_post": False}
    assert not_checked["not_compared"] == {
        "config_lines": {"R3": neither},
        "interface_status": {"R1": neither, "R3": neither},
    }
    md = outputs["report.md"].split("\n")
    section = md[md.index(NOT_CHECKED_NONE[0]) : md.index(f"_ncv {__version__}, report format 1._") - 1]
    shapes = [bool(line == "" or NOT_CHECKED_LINE.fullmatch(line)) for line in section]
    assert shapes == [True] * len(section) and len(section) == 8


def _write_sections(path, sections):
    path.mkdir()
    for name, section in sections.items():
        (path / f"{name}.json").write_text(json.dumps(section), encoding="utf-8")


def _diff(tmp_path, before, after, intent_text):
    intent = tmp_path / "intent.yaml"
    intent.write_text(intent_text, encoding="utf-8")
    report = tmp_path / f"report-{before}-{after}"
    code = main(
        [
            "diff",
            str(tmp_path / before),
            str(tmp_path / after),
            "--intent",
            str(intent),
            "--report",
            str(report),
        ]
    )
    return code, report


def _interfaces(status):
    return {
        "R1": {"interfaces": {"Ethernet0/3": {"oper_status": status}, "Loopback0": {"oper_status": "up"}}}
    }


def test_a_status_change_no_rule_names_is_listed_and_changes_neither_the_exit_code_nor_the_output(
    tmp_path, capsys
):
    """The same intent against an unchanged pair and against a pair where Ethernet0/3 went down:
    the exit code and what ncv diff prints differ only in the report's path."""
    config = {"R1": {"running": "hostname R1\n"}}
    _write_sections(tmp_path / "pre", {"interface": _interfaces("up"), "config": config})
    _write_sections(tmp_path / "post", {"interface": _interfaces("down"), "config": config})
    intent = "intent_id: status\nversion: 1\ndevices: [R1]\n"
    results = []
    for after in ("pre", "post"):
        code, report = _diff(tmp_path, "pre", after, intent)
        printed = json.loads(capsys.readouterr().out)
        results.append((code, printed["finding_count"], printed["report"] == str(report / "report.json")))
    assert results == [(0, 0, True), (0, 0, True)]
    payload = json.loads((report / "report.json").read_text(encoding="utf-8"))
    assert payload["finding_count"] == 0
    assert payload["not_checked"]["interface_status"] == {
        "R1": {
            "Ethernet0/3": {
                "before": "up",
                "after": "down",
                "in_pre": True,
                "in_post": True,
                "counters_rule": False,
            }
        }
    }
    md = (report / "report.md").read_text(encoding="utf-8").split("\n")
    start = md.index(STATUS_HEADING)
    assert md[start + 1 : start + 4] == ["  - `R1`: 1", "    - `Ethernet0/3`: was `up`, is `down`", ""]


def test_snapshots_with_no_interface_file_leave_every_intent_device_not_compared(tmp_path):
    """The same pair with and without interface.json gives the same exit code. Without it, every
    intent device reads not compared, never none, and one line says so for all of them."""
    sections = {
        "ospf": {"R1": {"neighbors": {}}, "R3": {"neighbors": {}}},
        "config": {"R1": {"running": "hostname R1\n"}, "R3": {"running": "hostname R3\n"}},
    }
    interface = {"R1": {"interfaces": {}}, "R3": {"interfaces": {}}}
    _write_sections(tmp_path / "with", {**sections, "interface": interface})
    _write_sections(tmp_path / "without", sections)
    intent = "intent_id: nofeat\nversion: 1\ndevices: [R1, R3]\n"
    code_with, report_with = _diff(tmp_path, "with", "with", intent)
    code_without, report = _diff(tmp_path, "without", "without", intent)
    assert (code_with, code_without) == (0, 0)
    with_json = json.loads((report_with / "report.json").read_text(encoding="utf-8"))
    assert with_json["not_checked"]["interface_status"] == {"R1": {}, "R3": {}}
    payload = json.loads((report / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"]["interface_status"] == {"R1": None, "R3": None}
    md = (report / "report.md").read_text(encoding="utf-8").split("\n")
    gone = f"{STATUS_HEADING} not compared (neither snapshot holds interface records for any intent device)"
    assert md[md.index(gone) + 1 :][:2] == ["", f"_ncv {__version__}, report format 1._"]


def test_a_device_key_that_utf8_cannot_write_does_not_stop_the_report(tmp_path, capsys):
    """A snapshot file can name a device with a lone surrogate, written `\\ud800` in its JSON. The
    intent does not list it, so it goes into report.md, which is UTF-8. `ncv diff` still exits 0
    and writes both files; the name's unwritable character reads as a space in the Markdown."""
    for name in ("pre", "post"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "config.json").write_text(
            '{"R1": {"running": "hostname R1\\n"}}', encoding="utf-8"
        )
        (tmp_path / name / "ospf.json").write_text('{"R1": {}, "X\\ud800Y": {}}', encoding="utf-8")
    intent = tmp_path / "intent.yaml"
    intent.write_text("intent_id: odd-key\nversion: 1\ndevices: [R1]\n", encoding="utf-8")
    report = tmp_path / "report"
    code = main(
        [
            "diff",
            str(tmp_path / "pre"),
            str(tmp_path / "post"),
            "--intent",
            str(intent),
            "--report",
            str(report),
        ]
    )
    assert (code, capsys.readouterr().err) == (0, "")
    md = (report / "report.md").read_text(encoding="utf-8").split("\n")
    assert md[md.index(NOT_CHECKED_NONE[0]) + 2 :][:2] == [
        "- Devices in the snapshots that the intent does not list: 1",
        "  - `X Y`",
    ]
    assert json.loads((report / "report.json").read_text(encoding="utf-8"))["not_checked"]["devices"] == [
        "X\ud800Y"
    ]


@pytest.mark.parametrize("field", ["device", "path", "why"])
def test_demo_lock_rejects_a_swapped_field(tmp_path, root, field):
    expected_path = root / "docs" / "artifacts" / "demo-report.json"
    report = json.loads(expected_path.read_text(encoding="utf-8"))
    report["findings"][0][field], report["findings"][1][field] = (
        report["findings"][1][field],
        report["findings"][0][field],
    )
    swapped = tmp_path / "report.json"
    swapped.write_text(json.dumps(report), encoding="utf-8")
    assert check_findings(["check_demo_findings.py", str(swapped), str(expected_path)]) == 1


def test_diff_clean_exits_zero(tmp_path, root):
    code = main(
        [
            "diff",
            str(root / "fixtures" / "pre"),
            str(root / "fixtures" / "pre"),
            "--intent",
            str(root / "intents" / "demo.yaml"),
            "--report",
            str(tmp_path / "report"),
        ]
    )
    assert code == 0


def test_invalid_input_cli_is_exit_two_without_traceback(tmp_path, root, capsys):
    assert (
        main(
            [
                "diff",
                str(tmp_path),
                str(tmp_path),
                "--intent",
                str(root / "intents/demo.yaml"),
                "--report",
                str(tmp_path / "report"),
            ]
        )
        == 2
    )
    captured = capsys.readouterr()
    assert "no snapshot device data" in captured.err
    assert "Traceback" not in captured.err
    assert not (tmp_path / "report").exists()


def test_features_is_refused_for_a_directory_copy(tmp_path, root, capsys):
    code = main(
        [
            "snapshot",
            "--from-dir",
            str(root / "fixtures/pre"),
            "--output",
            str(tmp_path / "out"),
            "--features",
            "ospf",
        ]
    )
    assert code == 2
    assert "--features applies to a --testbed or --srlinux capture only" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("source", ["--testbed", "--srlinux"])
@pytest.mark.parametrize("value", ["", ",", " , "])
def test_an_empty_features_list_is_refused(tmp_path, capsys, value, source):
    out = tmp_path / "out"
    code = main(
        ["snapshot", source, "lab.yaml", "--output", str(out), "--features", value, "--i-am-in-a-lab"]
    )
    assert code == 2
    assert "--features needs at least one of ospf, bgp, routing, interface" in capsys.readouterr().err
    assert not out.exists()


def test_a_repeated_feature_is_learned_once(tmp_path, fake_lab):
    device, _ = fake_lab
    out = tmp_path / "out"
    code = main(
        [
            "snapshot",
            "--testbed",
            "lab.yaml",
            "--output",
            str(out),
            "--features",
            "interface, interface",
            "--i-am-in-a-lab",
        ]
    )
    assert code == 0
    assert [call.args[0] for call in device.learn.call_args_list] == ["interface"]


def test_a_repeated_feature_is_read_once_from_sr_linux(tmp_path, monkeypatch):
    asked = []
    ask = replay("pre", lambda device, question, reply: asked.append(question))
    monkeypatch.setattr("ncv.srlinux.https_ask", lambda user, password: ask)
    monkeypatch.setenv("NCV_SRL_USER", "made-up-user")
    monkeypatch.setenv("NCV_SRL_PASS", "made-up-pass")
    source = ["--srlinux", str(devices_file(tmp_path, "srl1")), "--features", "interface, interface"]
    assert main(["snapshot", *source, "--output", str(tmp_path / "out"), "--i-am-in-a-lab"]) == 0
    assert asked == ["version", "interface", "config"]


@pytest.mark.parametrize(
    "sources",
    [
        [],
        ["--from-dir", "fixtures/pre", "--testbed", "lab.yaml"],
        ["--from-dir", "fixtures/pre", "--srlinux", "devices.yaml"],
        ["--testbed", "lab.yaml", "--srlinux", "devices.yaml"],
    ],
)
def test_snapshot_requires_exactly_one_source(tmp_path, sources):
    with pytest.raises(SystemExit) as error:
        main(["snapshot", "--output", str(tmp_path / "out"), *sources])
    assert error.value.code == 2
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("source", ["--from-dir", "--testbed", "--srlinux"])
@pytest.mark.parametrize("flag", [[], ["--i-am-in-a-lab"]])
def test_an_empty_source_is_an_error_for_that_source_and_no_traceback(
    tmp_path, monkeypatch, capsys, source, flag
):
    """An empty string is false, so a test of truth sent `--testbed ""` to the directory copy,
    which ended in a TypeError traceback."""
    monkeypatch.chdir(tmp_path)
    assert main(["snapshot", source, "", "--output", "out", *flag]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("ncv: error: ") and "Traceback" not in captured.err
    refused = {"--testbed": "pointing the testbed at", "--srlinux": "pointing the devices file at"}
    if source in refused and not flag:
        assert refused[source] in captured.err
    if source == "--testbed" and flag:  # pyATS's own words may take a second line
        assert "pyATS/Genie is not installed" in captured.err or "cannot load lab testbed" in captured.err
    if source == "--from-dir":
        assert "no snapshot device data" in captured.err
    assert not (tmp_path / "out").exists()


def test_an_sr_linux_capture_needs_the_lab_flag_before_anything_else(tmp_path, monkeypatch, capsys):
    """The devices file does not exist and no login is set, and neither is what the refusal says."""
    monkeypatch.delenv("NCV_SRL_USER", raising=False)
    monkeypatch.delenv("NCV_SRL_PASS", raising=False)
    out = tmp_path / "out"
    assert main(["snapshot", "--srlinux", str(tmp_path / "missing.yaml"), "--output", str(out)]) == 2
    assert capsys.readouterr().err == (
        "ncv: error: live snapshot refused: pass --i-am-in-a-lab after pointing the devices file"
        " at a lab you own\n"
    )
    assert list(tmp_path.iterdir()) == []


def test_each_live_path_works_without_the_other(tmp_path, monkeypatch, root, fake_lab):
    """None in sys.modules makes an import fail: with ncv.srlinux gone the Genie path and the copy
    still work, and with ncv.live, genie, and pyats gone the SR Linux path does."""
    lab = ["--i-am-in-a-lab"]
    with monkeypatch.context() as without:
        without.setitem(sys.modules, "ncv.srlinux", None)
        assert main(["snapshot", "--testbed", "lab.yaml", "--output", str(tmp_path / "genie"), *lab]) == 0
        copied = ["--from-dir", str(root / "fixtures" / "pre")]
        assert main(["snapshot", *copied, "--output", str(tmp_path / "copy")]) == 0
    for name in ("ncv.live", "genie", "genie.testbed", "pyats"):
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setattr("ncv.srlinux.https_ask", lambda user, password: replay("pre"))
    monkeypatch.setenv("NCV_SRL_USER", "made-up-user")
    monkeypatch.setenv("NCV_SRL_PASS", "made-up-pass")
    devices = ["--srlinux", str(devices_file(tmp_path, "srl1", "srl2"))]
    assert main(["snapshot", *devices, "--output", str(tmp_path / "srlinux"), *lab]) == 0


def test_the_command_line_loads_neither_live_path_until_one_is_asked_for():
    """A fresh interpreter: another test may have loaded both in this one."""
    code = "import sys, ncv.cli; print([name for name in ('ncv.live', 'ncv.srlinux') if name in sys.modules])"
    loaded = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert (loaded.stdout.strip(), loaded.stderr) == ("[]", "")


@pytest.mark.parametrize(("path", "other"), [("ncv.srlinux", "ncv.live"), ("ncv.live", "ncv.srlinux")])
def test_neither_live_path_loads_the_other(path, other):
    """What the two share is in ncv.snapshot. A fresh interpreter, for the same reason."""
    code = f"import sys, {path}; print({other!r} in sys.modules)"
    loaded = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert (loaded.stdout.strip(), loaded.stderr) == ("False", "")
