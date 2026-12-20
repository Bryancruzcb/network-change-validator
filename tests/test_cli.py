"""Exit codes and argument handling for the `ncv` command line."""

from __future__ import annotations

import json
import re
from importlib.metadata import version

import pytest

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
]


@pytest.mark.parametrize("post,code,count", [("post", 1, 9), ("pre", 0, 0)])
def test_diff_writes_the_not_checked_section_and_keeps_its_exit_code_and_output(
    tmp_path, root, capsys, post, code, count
):
    """The section is a note, not a finding: the exit code and what ncv diff prints are what they
    were before it. The demo's two changed config lines are both named by rules, so nothing is
    left to count on either pair."""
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
    }
    md = (report / "report.md").read_text(encoding="utf-8")
    assert "\n".join(NOT_CHECKED_NONE) + "\n\n_ncv " in md


SECRET = "s3cr3t-made-up-0d9f"
NOT_CHECKED_LINE = re.compile(
    r"Not checked by this intent \(not findings, and not a complete list\):"
    r"|- Devices in the snapshots that the intent does not list: (none|[0-9]+)"
    r"|  - R2"
    r"|- Config lines on the intent's devices that differ between the snapshots"
    r" and that no rule names:( none)?"
    r"|  - R[13]: [0-9]+ added, [0-9]+ removed"
    r"|  - R[13]: not compared \(its running-config is not in both snapshots\)"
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
    assert set(not_checked) == {"devices", "config_lines"}
    assert not_checked["devices"] == ["R2"]
    assert not_checked["config_lines"] == {"R1": {"added": 1, "removed": 1}, "R3": None}
    for counts in not_checked["config_lines"].values():
        assert counts is None or all(type(value) is int for value in counts.values())
    md = outputs["report.md"].split("\n")
    section = md[md.index(NOT_CHECKED_NONE[0]) : md.index(f"_ncv {__version__}, report format 1._") - 1]
    shapes = [bool(line == "" or NOT_CHECKED_LINE.fullmatch(line)) for line in section]
    assert shapes == [True] * len(section) and len(section) == 7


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
        "  - X Y",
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
    assert "--features applies to a --testbed capture only" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("value", ["", ",", " , "])
def test_an_empty_features_list_is_refused(tmp_path, capsys, value):
    out = tmp_path / "out"
    code = main(
        ["snapshot", "--testbed", "lab.yaml", "--output", str(out), "--features", value, "--i-am-in-a-lab"]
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


@pytest.mark.parametrize("sources", [[], ["--from-dir", "fixtures/pre", "--testbed", "lab.yaml"]])
def test_snapshot_requires_exactly_one_source(tmp_path, sources):
    with pytest.raises(SystemExit) as error:
        main(["snapshot", "--output", str(tmp_path / "out"), *sources])
    assert error.value.code == 2
    assert not (tmp_path / "out").exists()
