"""scripts/lab/check_inputs.py: a run's intent and expect file, read before any prompt.

It loads the intent with ncv's loader and reads the expect file with check_findings.py's reader.
These tests run it on the committed pairs, which it accepts with no output, and on files each
reader refuses. For each of those it prints one line that names the file and the reason, and
quotes nothing from the file. Where a reader's own message would quote a line or a value, the bad
file here holds a made-up secret there, and the line printed must not hold it.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys

import pytest
import yaml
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
    # The loader's message would put the second line of this name on a line of its own.
    pytest.param(
        GOOD_START + f'"first line\\n{SECRET}": 1\n',
        "a value it refused",
        id="an unknown field that holds a line end",
    ),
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
    pytest.param(
        GOOD_START + f"adjacencies:\n  - device: R1\n    protocol: {SECRET}\n    neighbor: 10.0.0.2\n",
        "adjacencies[0].protocol: only bgp and ospf adjacencies are supported",
        id="an unknown protocol",
    ),
    pytest.param(
        GOOD_START + f"adjacencies:\n  - device: R1\n    neighbor: 10.0.0.2\n    vrf: {SECRET}\n",
        "adjacencies[0].vrf: ospf adjacencies have no vrf",
        id="a field the protocol does not take",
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
    # YAML reads this as a date and stops with a ValueError of its own, which names no file.
    pytest.param(
        GOOD_START + f"since: 2001-13-45\nnote: {SECRET}\n",
        "ncv's loader stopped with ValueError",
        id="a date YAML cannot build",
    ),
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


def test_any_other_error_of_the_loader_gives_its_type_and_none_of_its_text(root, check):
    """The run could not read an intent whose loader stops for any reason, as YAML does with a
    RecursionError on a file nested too deep. The line names the kind of error and nothing else."""

    def stops(path):
        raise RuntimeError(f"stopped while reading {SECRET}")

    intent, expect = _pair(root, "iosv")
    assert check.problems(intent, expect, stops, yaml.YAMLError) == [
        f"check_inputs.py: {intent}: {NOT_AN_INTENT} (ncv's loader stopped with RuntimeError)"
    ]


def test_a_complaint_of_the_loader_in_other_words_that_quotes_a_value_is_not_printed(check):
    """The loader quotes a value in two complaints today, and each has its rule. A complaint it may
    gain later that quotes one the same way loses the value too."""
    error = ValueError(f"intent.yaml.devices[0]: {SECRET!r} is too long")
    reason = check.intent_reason("intent.yaml", error, yaml.YAMLError)
    assert reason == "devices[0]: a value it refused"


def test_each_value_the_loader_puts_in_a_complaint_is_one_this_tool_takes_out(root):
    """check_inputs.py prints the loader's own words for a complaint, so a complaint that holds a
    value from the file needs a rule here that takes the value out. This reads the loader's source:
    each message it raises, and the names each one formats. The four that hold a value from the
    file are the unknown field names, the undeclared device, the bad prefix, and YAML's own error,
    and each has a bad intent above. Every other name is the place in the file or a fixed word:
    `protocol` is formatted only once it is known to be ospf or bgp. A complaint that formats a new
    name fails here, so it cannot start printing a value unseen."""
    tree = ast.parse((root / "src" / "ncv" / "intent.py").read_text(encoding="utf-8"))
    messages = [node.exc for node in ast.walk(tree) if isinstance(node, ast.Raise)]
    formatted = set()
    for raised in messages:
        assert isinstance(raised, ast.Call) and isinstance(raised.func, ast.Name), ast.dump(raised)
        assert raised.func.id == "ValueError" and len(raised.args) == 1, ast.dump(raised)
        for part in ast.walk(raised.args[0]):
            if isinstance(part, ast.FormattedValue):
                formatted |= {name.id for name in ast.walk(part.value) if isinstance(name, ast.Name)}
    places_and_fixed_words = {"where", "loc", "path", "field_name", "protocol", "empty"}
    helpers = {"sorted", "map", "str", "ADJACENCY_FIELDS"}
    assert len(messages) == 14
    assert formatted - places_and_fixed_words - helpers == {"unknown", "device", "prefix", "exc"}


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


def test_an_error_of_the_expect_reader_in_other_words_is_not_printed(check):
    """The reader has one complaint today. Words it may gain later are not printed either, since
    they could quote the line."""
    error = ValueError(f"expect.txt:1: a new complaint about {SECRET}")
    assert check.expect_reason("expect.txt", error) == "check_findings.py's reader refused it"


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
