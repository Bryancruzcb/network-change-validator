"""scripts/lab/check_inputs.py: a run's intent and expect file, read before any prompt.

It loads the intent with ncv's loader and reads the expect file with check_findings.py's reader.
These tests run it on the committed pairs, which it accepts with no output, and on files each
reader refuses. For each of those it prints one line that names the file and the reason, and
quotes nothing from the file. Where a reader's own message would quote a line or a value, the bad
file here holds a made-up secret there, and the line printed must not hold it.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from test_lab_scripts import _load_script

SECRET = "made-up-SECRET-value"
PLATFORMS = ("iosv", "cat8000v", "nxosv9000")
NOT_AN_INTENT = "not an intent ncv can load"
NOT_AN_EXPECT_FILE = "not an expect file check_findings.py can read"
USAGE = "usage: check_inputs.py <intent.yaml> <expected file>\n"
GOOD_START = "intent_id: t\ndevices: [R1]\n"
# What reading a directory or a missing file gives, as the platform words it.
UNREADABLE = ("cannot be read: Permission denied", "cannot be read: Is a directory")


@pytest.fixture
def check(root):
    return _load_script(root, "check_inputs.py")


def _pair(root, platform):
    lab = root / "scripts" / "lab"
    return (
        str(lab / f"intent-second-platform-{platform}.yaml"),
        str(lab / f"expect-second-platform-{platform}.txt"),
    )


def _file(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return str(path)


def _run(check, capsys, intent, expect):
    """main's exit and what it wrote to stderr; it writes nothing to stdout."""
    code = check.main(["check_inputs.py", intent, expect])
    out, err = capsys.readouterr()
    assert out == ""
    return code, err


@pytest.mark.parametrize("platform", PLATFORMS)
def test_each_committed_pair_is_read_with_no_output_and_exit_0(root, check, capsys, platform):
    assert _run(check, capsys, *_pair(root, platform)) == (0, "")


BAD_INTENTS = [
    pytest.param(b"", "expected a mapping", id="empty"),
    pytest.param("intent_id: t\n", "devices: expected a list", id="no devices"),
    pytest.param(
        GOOD_START + f"interfaces:\n  - device: R1\n    name: Gi1\n    oper_status: {SECRET}\n",
        "interfaces[0].oper_status: expected up or down",
        id="a wrong oper_status",
    ),
    pytest.param(GOOD_START + f"{SECRET}: 1\n", "unknown field(s)", id="an unknown field"),
    pytest.param(
        GOOD_START + f"interfaces:\n  - device: {SECRET}\n    name: Gi1\n",
        "interfaces[0].device: a device not declared in devices",
        id="an undeclared device",
    ),
    pytest.param(
        GOOD_START + f"routes:\n  - device: R1\n    prefix: {SECRET}\n",
        "routes[0].prefix: invalid network prefix",
        id="a bad prefix",
    ),
    pytest.param("intent_id: t\ndevices:\n\t- R1\n", "not valid YAML at line 3, column 1", id="a tab indent"),
    pytest.param(
        GOOD_START
        + f'config:\n  must_include:\n    - device: R1\n      lines: ["snmp-server community {SECRET} RO"\n',
        "not valid YAML at line 7, column 1",
        id="broken YAML after a config line",
    ),
    pytest.param(
        GOOD_START + f"routes: [{SECRET}\n",
        "not valid YAML at line 4, column 1",
        id="broken YAML",
    ),
    pytest.param(
        GOOD_START
        + f"config:\n  must_include:\n    - device: R1\n      lines: [!!python/object:{SECRET} x]\n",
        "not valid YAML at line 6, column 15",
        id="a tag YAML will not build",
    ),
    pytest.param(f"intent_id: t\x01{SECRET}\n", "not valid YAML", id="a character YAML refuses"),
    pytest.param(
        b"intent_id: t\xff\ndevices: [R1]\n", "not UTF-8 text: byte 13 does not decode", id="not UTF-8"
    ),
]


@pytest.mark.parametrize(("content", "reason"), BAD_INTENTS)
def test_an_intent_the_loader_refuses_gives_one_line_with_the_reason_and_nothing_from_the_file(
    root, check, capsys, tmp_path, content, reason
):
    intent = _file(tmp_path, "intent.yaml", content)
    expect = _pair(root, "iosv")[1]
    code, err = _run(check, capsys, intent, expect)
    assert code == 2
    assert err == f"check_inputs.py: {intent}: {NOT_AN_INTENT} ({reason})\n"
    assert SECRET not in err


BAD_EXPECT_FILES = [
    pytest.param(f"V_ADJ R1 ospf.neighbors.x\nV_ADJ {SECRET}\n", "line 2", id="two fields"),
    pytest.param(f"# a comment\n\nV_ADJ R1 a {SECRET}  # four\n", "line 3", id="four fields"),
]


@pytest.mark.parametrize(("content", "where"), BAD_EXPECT_FILES)
def test_an_expect_line_the_reader_refuses_is_named_by_its_number_and_not_quoted(
    root, check, capsys, tmp_path, content, where
):
    expect = _file(tmp_path, "expect.txt", content)
    code, err = _run(check, capsys, _pair(root, "iosv")[0], expect)
    assert code == 2
    reason = f"{where}: expected '<policy> <device> <path>'"
    assert err == f"check_inputs.py: {expect}: {NOT_AN_EXPECT_FILE} ({reason})\n"
    assert SECRET not in err


def test_an_expect_file_that_is_not_utf_8_is_refused_by_byte_number(root, check, capsys, tmp_path):
    expect = _file(tmp_path, "expect.txt", b"V_ADJ R1 \xff\n")
    code, err = _run(check, capsys, _pair(root, "iosv")[0], expect)
    assert code == 2
    assert (
        err == f"check_inputs.py: {expect}: {NOT_AN_EXPECT_FILE} (not UTF-8 text: byte 10 does not decode)\n"
    )


@pytest.mark.parametrize("which", ["intent", "expect"])
def test_a_directory_or_a_missing_file_cannot_be_read(root, check, capsys, tmp_path, which):
    folder = tmp_path / "a-directory"
    folder.mkdir()
    for path, words in (
        (str(folder), UNREADABLE),
        (str(tmp_path / "absent"), ("cannot be read: No such file or directory",)),
    ):
        files = list(_pair(root, "iosv"))
        files[which == "expect"] = path
        code, err = _run(check, capsys, *files)
        kind = NOT_AN_INTENT if which == "intent" else NOT_AN_EXPECT_FILE
        assert code == 2
        assert err in [f"check_inputs.py: {path}: {kind} ({reason})\n" for reason in words]


def test_both_files_refused_give_two_lines_the_intent_first(check, capsys, tmp_path):
    intent = _file(tmp_path, "intent.yaml", "intent_id: t\n")
    expect = _file(tmp_path, "expect.txt", "V_ADJ R1\n")
    code, err = _run(check, capsys, intent, expect)
    assert code == 2
    assert err.splitlines() == [
        f"check_inputs.py: {intent}: {NOT_AN_INTENT} (devices: expected a list)",
        f"check_inputs.py: {expect}: {NOT_AN_EXPECT_FILE} (line 1: expected '<policy> <device> <path>')",
    ]


@pytest.mark.parametrize("arguments", [[], ["intent.yaml"], ["a", "b", "c"]])
def test_bad_usage_prints_the_usage_and_exits_2(check, capsys, arguments):
    assert check.main(["check_inputs.py", *arguments]) == 2
    assert capsys.readouterr() == ("", USAGE)


def _program(root, *arguments, flags=()):
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    script = str(root / "scripts" / "lab" / "check_inputs.py")
    command = [sys.executable, *flags, script, *arguments]
    return subprocess.run(command, capture_output=True, text=True, env=env, timeout=60, cwd=root)


def test_run_as_a_program_it_exits_0_on_a_good_pair_and_2_on_a_bad_one(root, tmp_path):
    good = _program(root, *_pair(root, "cat8000v"))
    assert (good.returncode, good.stdout, good.stderr) == (0, "", "")
    bad_expect = _file(tmp_path, "expect.txt", f"V_ADJ {SECRET}\n")
    bad = _program(root, _pair(root, "cat8000v")[0], bad_expect)
    assert (bad.returncode, bad.stdout) == (2, "")
    assert bad.stderr == (
        f"check_inputs.py: {bad_expect}: {NOT_AN_EXPECT_FILE} (line 1: expected '<policy> <device> <path>')\n"
    )


def test_an_interpreter_that_cannot_import_ncv_gets_one_line_and_exit_2(root):
    """-I drops PYTHONPATH and -S the installed packages, so neither ncv nor yaml is there."""
    result = _program(root, *_pair(root, "iosv"), flags=("-I", "-S"))
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.startswith("check_inputs.py: this interpreter cannot import ncv (No module named ")
    assert result.stderr.count("\n") == 1
