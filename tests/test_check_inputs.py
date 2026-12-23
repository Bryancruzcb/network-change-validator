"""scripts/lab/check_inputs.py: a run's intent and expect file, read before any prompt.

It loads the intent with ncv's loader and reads the expect file with check_findings.py's reader,
then checks that each OSPF line that names an interface is a path the intent's rules give.
These tests run it on the committed pairs, which it accepts with no output, on files each
reader refuses, and on pairs that do not match. For each of those it prints one line that names the
file and the reason, and quotes nothing from the file. Where a reader's own message would quote a
line or a value, the bad file here holds a made-up secret there, and the line printed must not hold it.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from test_lab_scripts import _load_script

from ncv.intent import IntentError, load_intent
from ncv.policy import evaluate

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


# Every expect file in the repository, each with the intent its run reads or read. A newly published
# run's pair is added here.
RECORDED = "fixtures/lab-2026-11-21"
LAB_1222 = "fixtures/lab-2026-12-22"
COMMITTED_PAIRS = {
    **{
        f"{RECORDED}/expect-{run}.txt": f"{RECORDED}/intent-{run}.yaml"
        for run in ("ospf-deadtimer", "ibgp", "bgp-vrf", "second-platform-iosv")
    },
    **{
        f"fixtures/{lab}/expect-second-platform-cat8000v.txt": (
            f"fixtures/{lab}/intent-second-platform-cat8000v.yaml"
        )
        for lab in ("lab-2026-12-19", "lab-2026-12-20")
    },
    # the next dead-timer and iBGP runs read their recorded intents
    **{
        f"scripts/lab/expect-{run}.txt": f"{RECORDED}/intent-{run}.yaml" for run in ("ospf-deadtimer", "ibgp")
    },
    **{
        f"scripts/lab/expect-second-platform-{platform}.txt": (
            f"scripts/lab/intent-second-platform-{platform}.yaml"
        )
        for platform in PLATFORMS
    },
    "scripts/lab/expect-admin-state.txt": f"{LAB_1222}/intent-admin-state.yaml",
    **{
        f"{LAB_1222}/expect-{run}.txt": f"{LAB_1222}/intent-{run}.yaml"
        for run in ("admin-state", "second-platform-cat8000v", "link-stop")
    },
    # the link-stop run uses the R3 a cat8000v run leaves, and its intent
    "scripts/lab/expect-link-stop.txt": "scripts/lab/intent-second-platform-cat8000v.yaml",
    # the SR Linux lab: its recorded run, and its next one
    **{
        f"{folder}/expect-srlinux.txt": f"{folder}/intent-srlinux.yaml"
        for folder in ("fixtures/srlinux-2026-12-23", "scripts/lab/srlinux")
    },
}


def test_the_pairs_below_are_every_expect_file_in_the_repository(root):
    paths = [*root.glob("fixtures/*/expect-*.txt"), *root.glob("scripts/lab/**/expect-*.txt")]
    assert {path.relative_to(root).as_posix() for path in paths} == set(COMMITTED_PAIRS)
    assert len(COMMITTED_PAIRS) == 18


@pytest.mark.parametrize("expect", sorted(COMMITTED_PAIRS))
def test_each_committed_pair_is_read_and_matches_with_no_output_and_exit_0(root, check, capsys, expect):
    assert _run(check, capsys, str(root / COMMITTED_PAIRS[expect]), str(root / expect)) == (0, "")


@pytest.mark.parametrize("platform", PLATFORMS)
def test_r3s_interface_corrected_in_the_intent_alone_names_r3s_ospf_line(
    root, check, capsys, tmp_path, platform
):
    """What the no-change check asks a person to correct: the interface string of a draft intent. It
    is in R3's OSPF line of the expect file too, and a pair with one of the two corrected would run
    to its end and exit 3."""
    intent, expect = _pair(root, platform)
    (rule,) = [a for a in load_intent(intent).adjacencies if (a.device, a.protocol) == ("R3", "ospf")]
    with open(intent, encoding="utf-8") as file:
        text = file.read()
    assert rule.interface in text
    corrected = _file(tmp_path, "intent.yaml", text.replace(rule.interface, "Ethernet9/9"))
    with open(expect, encoding="utf-8") as file:
        (number,) = [n for n, line in enumerate(file, start=1) if line.startswith("V_ADJ R3 ospf.")]
    code, err = _run(check, capsys, corrected, expect)
    assert code == 2
    assert err == (
        f"check_inputs.py: {expect}: does not match {corrected}"
        f" (no OSPF rule there gives the path at line {number})\n"
    )


# Two OSPF rules: one that names its interface, and one that does not, whose finding ncv writes with
# `*` there. The BGP rule gives no OSPF path.
SMALL_INTENT = """\
intent_id: t
devices: [R1, R2]
adjacencies:
  - {device: R1, neighbor: 2.2.2.2, interface: Gi1}
  - {device: R2, neighbor: 1.1.1.1}
  - {device: R1, protocol: bgp, neighbor: 3.3.3.3}
"""


@pytest.mark.parametrize(
    ("lines", "where"),
    [
        pytest.param("V_ADJ R1 ospf.interfaces.Gi1.neighbors.2.2.2.2\n", None, id="the named interface"),
        pytest.param("V_ADJ R2 ospf.interfaces.*.neighbors.1.1.1.1\n", None, id="no interface in the rule"),
        pytest.param("V_ADJ R1 ospf.interfaces.Gi2.neighbors.2.2.2.2\n", "line 1", id="another interface"),
        pytest.param("V_ADJ R1 ospf.interfaces.Gi1.neighbors.2.2.2.9\n", "line 1", id="another neighbor"),
        pytest.param("V_ADJ R2 ospf.interfaces.Gi1.neighbors.2.2.2.2\n", "line 1", id="another device"),
        pytest.param("V_ADJ R1 ospf.interfaces.*.neighbors.2.2.2.2\n", "line 1", id="a rule that names one"),
        pytest.param(
            "V_ADJ R2 ospf.interfaces.Gi1.neighbors.1.1.1.1\n", "line 1", id="a rule that names none"
        ),
        pytest.param(
            "V_ADJ R1 ospf.interfaces.Gi1.neighbors.3.3.3.3\n", "line 1", id="a bgp rule's neighbor"
        ),
        # The bgp rule names no interface. Read as an OSPF rule, it would give this path.
        pytest.param(
            "V_ADJ R1 ospf.interfaces.*.neighbors.3.3.3.3\n", "line 1", id="a bgp rule is not an OSPF rule"
        ),
        pytest.param(f"V_ADJ R1 ospf.interfaces.{SECRET}.neighbors.2.2.2.2\n", "line 1", id="a secret"),
        pytest.param("V_ADJ R1 ospf.neighbors.9.9.9.9\n", None, id="a flat path names no interface"),
        pytest.param("V_ROUTE R1 routing.vrfs.default.routes.9.9.9.0/24\n", None, id="not an OSPF path"),
        pytest.param("NOTE R1 status ospf.interfaces.Gi2 up down\n", None, id="a note"),
        pytest.param(
            "V_ADJ ospf.interfaces.Gi2 p\nWHY V_ADJ ospf.interfaces.Gi2 p gone\n", None, id="a reason"
        ),
        pytest.param(
            "# two of the three\nV_ADJ R1 ospf.interfaces.Gi2.neighbors.2.2.2.2\n"
            "V_ADJ R1 ospf.interfaces.Gi1.neighbors.2.2.2.2\n\n"
            "V_ADJ R2 ospf.interfaces.Gi1.neighbors.1.1.1.1\n",
            "lines 2, 5",
            id="two lines",
        ),
    ],
)
def test_an_ospf_line_no_rule_of_the_intent_gives_is_named_by_its_number_and_not_quoted(
    check, capsys, tmp_path, lines, where
):
    """The paths a rule gives are the ones ncv's V_ADJ writes. Only the OSPF lines that name an
    interface are held to the intent: the other lines are read and no more."""
    intent = _file(tmp_path, "intent.yaml", SMALL_INTENT)
    expect = _file(tmp_path, "expect.txt", lines)
    reason = f"does not match {intent} (no OSPF rule there gives the path at {where})"
    wanted = (2, f"check_inputs.py: {expect}: {reason}\n") if where else (0, "")
    code, err = _run(check, capsys, intent, expect)
    assert (code, err) == wanted
    assert SECRET not in err


@pytest.mark.parametrize(
    "rules",
    ["", "adjacencies:\n  - {device: R1, protocol: bgp, neighbor: 2.2.2.2}\n"],
    ids=["no adjacency rule", "a bgp rule only"],
)
def test_an_ospf_line_is_refused_when_the_intent_has_no_ospf_rule(check, capsys, tmp_path, rules):
    """No rule gives the path, so no finding of that intent can have it."""
    intent = _file(tmp_path, "intent.yaml", "intent_id: t\ndevices: [R1]\n" + rules)
    expect = _file(tmp_path, "expect.txt", "V_ADJ R1 ospf.interfaces.Gi1.neighbors.2.2.2.2\n")
    reason = f"does not match {intent} (no OSPF rule there gives the path at line 1)"
    assert _run(check, capsys, intent, expect) == (2, f"check_inputs.py: {expect}: {reason}\n")


def test_a_pair_is_matched_only_when_both_files_can_be_read(check, capsys, tmp_path):
    """One line says what to correct first. The other file's lines may be right once it is."""
    bad_line = "V_ADJ R1 ospf.interfaces.Gi2.neighbors.2.2.2.2\n"
    intent = _file(tmp_path, "intent.yaml", SMALL_INTENT)
    broken_intent = _file(tmp_path, "broken.yaml", "intent_id: t\n")
    expect = _file(tmp_path, "expect.txt", bad_line)
    broken_expect = _file(tmp_path, "broken.txt", bad_line + "V_ADJ R1\n")
    assert _run(check, capsys, broken_intent, expect) == (
        2,
        f"check_inputs.py: {broken_intent}: {NOT_AN_INTENT} (devices: expected a list)\n",
    )
    reason = "line 2: expected '<policy> <device> <path>'"
    assert _run(check, capsys, intent, broken_expect) == (
        2,
        f"check_inputs.py: {broken_expect}: {NOT_AN_EXPECT_FILE} ({reason})\n",
    )


def test_the_paths_the_check_accepts_are_the_ones_ncv_gives_for_the_same_rules(check, tmp_path):
    """Both small OSPF rules fail on a snapshot with no data, and each finding's path is accepted as
    a predicted line. So a path ncv writes in another way fails here, not before a lab session."""
    intent = load_intent(_file(tmp_path, "intent.yaml", SMALL_INTENT))
    nothing = {"ospf": {}, "bgp": {}, "routing": {}, "interface": {}, "config": {}}
    found = [f for f in evaluate(intent, nothing, nothing) if f.path.startswith("ospf.")]
    paths = [(f.device, f.path) for f in found]
    assert paths == [
        ("R1", "ospf.interfaces.Gi1.neighbors.2.2.2.2"),
        ("R2", "ospf.interfaces.*.neighbors.1.1.1.1"),
    ]
    lines = [(n, ("V_ADJ", *path)) for n, path in enumerate(paths, start=1)]
    assert check.unmatched_ospf_lines(intent, lines) == []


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
        "unknown field(s)",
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
    # YAML's error for a control character has no line of its own; ncv works it out.
    pytest.param(
        f"intent_id: t\x01{SECRET}\n",
        "not valid YAML at line 1, column 13",
        id="a character YAML refuses",
    ),
    pytest.param(
        GOOD_START + f"note: {SECRET}\x07\n",
        f"not valid YAML at line 3, column {len('note: ' + SECRET) + 1}",
        id="a character YAML refuses, after a line end",
    ),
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
    assert check.problems(intent, expect, stops, IntentError) == [
        f"check_inputs.py: {intent}: {NOT_AN_INTENT} (ncv's loader stopped with RuntimeError)"
    ]


def test_an_error_of_the_loader_with_no_parts_gives_its_type_and_none_of_its_text(check):
    """Only an IntentError says which of its words are fixed. The text of any other ValueError may
    quote a value, so none of it is printed, though it names the file and a field the same way."""
    error = ValueError(f"intent.yaml.devices[0]: {SECRET!r} is too long")
    reason = check.intent_reason("intent.yaml", error, IntentError)
    assert reason == "ncv's loader stopped with ValueError"


def test_the_value_a_refusal_of_the_loader_names_is_not_printed(check):
    """The words of an IntentError hold no value from the file (tests/test_intent.py holds that), so
    the reason is its field and its words, and neither its message nor its value."""
    path = "intent.yaml"
    for field, reason in ((".devices[0]", "devices[0]: too long"), ("", "too long")):
        error = IntentError(path + field, "too long", SECRET, f"{path}{field}: {SECRET!r} is too long")
        assert check.intent_reason(path, error, IntentError) == reason


A_FINDING = "'<policy> <device> <path>'"
A_NOTE = "a NOTE line in a form check_findings.py lists"
A_REASON = "'WHY <policy> <device> <path> <the reason, word for word>' for a finding this file predicts"
BAD_EXPECT_FILES = [
    pytest.param(f"V_ADJ R1 ospf.neighbors.x\nV_ADJ {SECRET}\n", 2, A_FINDING, id="two fields"),
    pytest.param(f"# a comment\n\nV_ADJ R1 a {SECRET}  # four\n", 3, A_FINDING, id="four fields"),
    pytest.param(f"NOTE R1 unlisted\nNOTE {SECRET}\n", 2, A_NOTE, id="a note in no known form"),
    pytest.param(f"V_ADJ R1 a\nWHY V_ADJ R1 b {SECRET}\n", 2, A_REASON, id="a reason of no finding"),
]


@pytest.mark.parametrize(("content", "number", "wanted"), BAD_EXPECT_FILES)
def test_an_expect_line_the_reader_refuses_is_named_by_its_number_and_not_quoted(
    root, check, capsys, tmp_path, content, number, wanted
):
    expect = _file(tmp_path, "expect.txt", content)
    code, err = _run(check, capsys, _pair(root, "iosv")[0], expect)
    assert code == 2
    reason = f"line {number}: expected {wanted}"
    assert err == f"check_inputs.py: {expect}: {NOT_AN_EXPECT_FILE} ({reason})\n"
    assert SECRET not in err


def test_an_error_of_the_expect_reader_in_other_words_is_not_printed(check):
    """The reader's one complaint is a BadLine, which holds the line's number and the form wanted
    there. An error of another kind may quote the line, so its words are not printed."""
    error = ValueError(f"expect.txt:1: a new complaint about {SECRET}")
    assert check.expect_reason(error) == "check_findings.py's reader refused it"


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
