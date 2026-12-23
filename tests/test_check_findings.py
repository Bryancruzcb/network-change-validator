"""scripts/lab/check_findings.py: a run's change report against the findings it predicted.

A run script checks its change comparison's report.json against an expected file: the
prediction for its next run in scripts/lab, or, for the BGP VRF run, which has no OSPF finding,
the recorded one beside its evidence. tests/test_lab_scripts.py reads the same files. A file may
also predict the report's "Not checked by this intent" notes, in NOTE lines, and the reason of a
finding it names, word for word, in WHY lines. These tests pin the parser and the comparison on
small inputs, then the command line's exit codes and output. The notes and the reasons they compare
are ones ncv's own report writer wrote.
"""

from __future__ import annotations

import json
import re

import pytest
from test_lab_scripts import _load_script

from ncv.policy import Finding, Words
from ncv.report import report_texts
from ncv.unchecked import (
    ConfigChange,
    ConfigNotCompared,
    InterfaceChanges,
    InterfacesNotCompared,
    Missing,
    NotChecked,
    StatusChange,
    Unreported,
)

EXPECTED = """\
# predicted findings of a change comparison
V_ADJ R1 ospf.neighbors.2.2.2.2  # gone

V_ADJ R2 ospf.neighbors.1.1.1.1
"""
TRIPLES = {("V_ADJ", "R1", "ospf.neighbors.2.2.2.2"), ("V_ADJ", "R2", "ospf.neighbors.1.1.1.1")}


@pytest.fixture
def check(root):
    return _load_script(root, "check_findings.py")


def _report(findings):
    return {"findings": [{"policy_id": p, "device": d, "path": path, "why": "w"} for p, d, path in findings]}


def test_the_expected_file_skips_comments_and_blank_lines(check):
    assert check.parse_expected(EXPECTED, "expect.txt") == TRIPLES
    assert check.parse_expected("", "expect.txt") == frozenset()
    assert check.parse_expected("# only a comment\n\n   \n", "expect.txt") == frozenset()


@pytest.mark.parametrize(
    "line",
    ["V_ADJ R1", "V_ADJ R1 ospf.neighbors.2.2.2.2 extra", "V_ADJ", "V_ADJ R1 # path commented out"],
)
def test_a_line_that_is_not_three_fields_is_refused_with_its_file_and_line_number(check, line):
    with pytest.raises(ValueError, match=r"^expect\.txt:3: expected '<policy> <device> <path>'"):
        check.parse_expected(f"# header\n\n{line}\n", "expect.txt")


def test_the_report_gives_policy_device_and_path_of_each_finding(check):
    assert check.report_findings(_report(sorted(TRIPLES)), "report.json") == TRIPLES
    assert check.report_findings({"findings": []}, "report.json") == frozenset()


@pytest.mark.parametrize(
    "report",
    [
        [],
        {"summary": {}},
        {"findings": {}},
        {"findings": [{"device": "R1", "path": "p"}]},
        {"findings": ["x"]},
    ],
)
def test_something_that_is_not_an_ncv_report_is_refused_with_its_file(check, report):
    with pytest.raises(ValueError, match=r"^report\.json: "):
        check.report_findings(report, "report.json")


def test_equal_sets_have_no_differences_and_order_does_not_matter(check):
    assert check.differences(frozenset(TRIPLES), frozenset(TRIPLES)) == []


def test_a_predicted_finding_not_found_is_missing_and_an_extra_one_is_unexpected(check):
    got = {("V_ADJ", "R1", "ospf.neighbors.2.2.2.2"), ("V_DRIFT", "R1", "config.running.must_absent")}
    assert check.differences(frozenset(got), frozenset(TRIPLES)) == [
        "missing: V_ADJ R2 ospf.neighbors.1.1.1.1",
        "unexpected: V_DRIFT R1 config.running.must_absent",
    ]


def _files(tmp_path, findings, expected=EXPECTED):
    report, expect = tmp_path / "report.json", tmp_path / "expect.txt"
    report.write_text(json.dumps(_report(findings)), encoding="utf-8")
    expect.write_text(expected, encoding="utf-8")
    return str(report), str(expect)


def test_cli_exits_0_when_the_report_finds_exactly_the_predicted_findings(check, tmp_path, capsys):
    assert check.main(["check_findings.py", *_files(tmp_path, sorted(TRIPLES))]) == 0
    assert capsys.readouterr().out.startswith("2 findings, as ")


def test_cli_exits_1_and_names_each_difference(check, tmp_path, capsys):
    report, expect = _files(tmp_path, [("V_ADJ", "R1", "ospf.neighbors.2.2.2.2"), ("V_ROUTE", "R1", "r")])
    assert check.main(["check_findings.py", report, expect]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == ["missing: V_ADJ R2 ospf.neighbors.1.1.1.1", "unexpected: V_ROUTE R1 r"]
    assert out[2] == f"2 findings in {report}; {expect} predicts 2"


def test_cli_exits_1_when_a_change_found_nothing(check, tmp_path, capsys):
    assert check.main(["check_findings.py", *_files(tmp_path, [])]) == 1
    assert capsys.readouterr().out.count("missing: ") == 2


@pytest.mark.parametrize("argv", [["check_findings.py"], ["check_findings.py", "a"], ["c", "a", "b", "c"]])
def test_cli_bad_usage_exits_2(check, argv, capsys):
    assert check.main(argv) == 2
    assert capsys.readouterr().err.strip() == check.USAGE


def test_cli_unreadable_or_malformed_input_exits_2_naming_the_file(check, tmp_path, capsys):
    report, expect = _files(tmp_path, sorted(TRIPLES))
    missing = str(tmp_path / "no-such-report.json")
    assert check.main(["check_findings.py", missing, expect]) == 2
    assert missing in capsys.readouterr().err
    (tmp_path / "report.json").write_text("not json", encoding="utf-8")
    assert check.main(["check_findings.py", report, expect]) == 2
    assert f"{report}: not JSON" in capsys.readouterr().err
    report, expect = _files(tmp_path, sorted(TRIPLES), EXPECTED + "V_ADJ R3\n")
    assert check.main(["check_findings.py", report, expect]) == 2
    assert f"{expect}:5: expected" in capsys.readouterr().err


@pytest.mark.parametrize(
    "name",
    [
        "fixtures/lab-2026-11-21/expect-ospf-deadtimer.txt",
        "fixtures/lab-2026-11-21/expect-ibgp.txt",
        "fixtures/lab-2026-11-21/expect-bgp-vrf.txt",
        "scripts/lab/expect-second-platform-nxosv9000.txt",
        "scripts/lab/expect-second-platform-cat8000v.txt",
        "fixtures/lab-2026-11-21/expect-second-platform-iosv.txt",
        "fixtures/lab-2026-12-19/expect-second-platform-cat8000v.txt",
        "fixtures/lab-2026-12-20/expect-second-platform-cat8000v.txt",
        "fixtures/lab-2026-12-22/expect-admin-state.txt",
        "fixtures/lab-2026-12-22/expect-second-platform-cat8000v.txt",
        "fixtures/lab-2026-12-22/expect-link-stop.txt",
        "scripts/lab/expect-ospf-deadtimer.txt",
        "scripts/lab/expect-ibgp.txt",
        "scripts/lab/expect-second-platform-iosv.txt",
        "scripts/lab/expect-admin-state.txt",
        "scripts/lab/expect-link-stop.txt",
    ],
)
def test_each_expected_file_parses_and_says_it_is_a_prediction(check, root, name):
    path = root.joinpath(*name.split("/"))
    text = path.read_text(encoding="utf-8")
    assert check.parse_expected(text, str(path))
    assert "written before any capture exists" in " ".join(text.replace("#", " ").split())


RECORDED = [
    "fixtures/lab-2026-11-21/expect-ospf-deadtimer.txt",
    "fixtures/lab-2026-11-21/expect-ibgp.txt",
    "fixtures/lab-2026-11-21/expect-bgp-vrf.txt",
    "fixtures/lab-2026-11-21/expect-second-platform-iosv.txt",
    "fixtures/lab-2026-12-19/expect-second-platform-cat8000v.txt",
    "fixtures/lab-2026-12-20/expect-second-platform-cat8000v.txt",
]


@pytest.mark.parametrize("name", RECORDED)
def test_a_file_recorded_before_notes_could_be_predicted_predicts_none(check, root, name):
    """These six stay as made, so check_findings.py reads no note for them."""
    path = root.joinpath(*name.split("/"))
    assert check.parse_expected_notes(path.read_text(encoding="utf-8"), str(path)) == frozenset()


# Every kind of note ncv writes, and what it writes none for: a device whose config did not change,
# and one with no interface left out of the count.
EVERY_NOTE = NotChecked(
    devices=("R2", "R9"),
    config=(
        ConfigChange("R1", 4, 0),
        ConfigChange("R3", 0, 0),
        ConfigChange("R4", 0, 12),
        ConfigNotCompared("R5", Missing.POST),
    ),
    interfaces=(
        InterfaceChanges(
            "R1",
            (
                StatusChange("Ethernet0/3", "up", "down", counters_rule=True),
                StatusChange("Tunnel0", Unreported.NO_RECORD, "up"),
                StatusChange("Vlan1", "Up", Unreported.NO_STATUS),
            ),
        ),
        InterfaceChanges("R3", (), 5),
        InterfaceChanges("R4", ()),
        InterfacesNotCompared("R5", Missing.PRE),
    ),
)
EVERY_NOTE_LINE = """\
NOTE R1 config +4 -0
NOTE R1 status Ethernet0/3 up down
NOTE R1 status Tunnel0 - up
NOTE R1 status Vlan1 Up -
NOTE R2 unlisted
NOTE R3 unreported 5
NOTE R4 config +0 -12
NOTE R5 config not-compared
NOTE R5 status not-compared
NOTE R9 unlisted
"""
NO_NOTES = NotChecked(
    devices=(), config=(ConfigChange("R1", 0, 0),), interfaces=(InterfaceChanges("R1", ()),)
)
ONE_NOTE = NotChecked(
    devices=("R2",), config=(ConfigChange("R1", 0, 0),), interfaces=(InterfaceChanges("R1", ()),)
)


def _noted(notes, findings=()):
    """The report.json ncv writes for these notes, as data, with these findings in it."""
    return {**json.loads(report_texts("t", [], notes)[0]), **_report(findings)}


def _lines(notes):
    return "".join(f"{' '.join(note)}\n" for note in sorted(notes))


def test_every_note_ncv_writes_is_one_line_the_reader_takes_back(check):
    got = check.report_notes(_noted(EVERY_NOTE), "report.json")
    assert _lines(got) == EVERY_NOTE_LINE
    assert check.parse_expected_notes(EVERY_NOTE_LINE, "expect.txt") == got
    assert check.parse_expected(EVERY_NOTE_LINE, "expect.txt") == frozenset()


def test_a_report_with_nothing_to_note_has_no_note(check):
    assert check.report_notes(_noted(NO_NOTES), "report.json") == frozenset()


def test_every_section_of_the_notes_is_read_or_says_which_snapshot_lacks_the_data(check):
    """report_notes reads four sections. The fifth, not_compared, only says which snapshot lacks a
    device's data, and the null in the other sections already gives that device's note. A section
    ncv gains later fails here, so its notes cannot go unread."""
    assert set(_noted(EVERY_NOTE)["not_checked"]) == {
        "devices",
        "config_lines",
        "interface_status",
        "interface_status_unreported",
        "not_compared",
    }


def test_findings_and_notes_are_read_from_one_file_and_kept_apart(check):
    text = EXPECTED + "NOTE R2 unlisted  # in every capture\n\nNOTE   R1  config +4   -0\n"
    assert check.parse_expected(text, "expect.txt") == TRIPLES
    notes = {("NOTE", "R2", "unlisted"), ("NOTE", "R1", "config", "+4", "-0")}
    assert check.parse_expected_notes(text, "expect.txt") == notes


def test_each_form_the_docstring_lists_is_one_the_reader_takes(check):
    """The message for a bad NOTE line points at that list."""
    forms = re.findall(r"^  (NOTE \S+(?: \S+)*)  ", check.__doc__, re.MULTILINE)
    assert len(forms) == 6
    assert len(check.parse_expected_notes("\n".join(forms), "expect.txt")) == 6


@pytest.mark.parametrize(
    "line",
    [
        "NOTE",
        "NOTE R1",
        "NOTE R1 confg +1 -0",
        "NOTE R1 config",
        "NOTE R1 config +1",
        "NOTE R1 config 4 0",
        "NOTE R1 config +04 -0",
        "NOTE R1 config +\u0661 -0",  # a digit, but not an ASCII one
        "NOTE R1 config +0 -0",  # no change gives no note, so this could never match
        "NOTE R1 status Ethernet0/3 up",
        "NOTE R1 status Ethernet0/3 up down down",
        "NOTE R1 unreported 0",
        "NOTE R1 unlisted R2",
        "note R1 unlisted",  # three fields, so it would pass for a finding
        "Note R1 unlisted",
    ],
)
def test_a_note_line_in_no_known_form_is_refused_with_its_file_and_line_number(check, line):
    for parse in (check.parse_expected, check.parse_expected_notes):
        with pytest.raises(check.BadLine) as error:
            parse(f"# header\n\n{line}\n", "expect.txt")
        wanted = "a NOTE line in a form check_findings.py lists"
        assert str(error.value) == f"expect.txt:3: expected {wanted}, got {line!r}"
        assert (error.value.number, error.value.wanted) == (3, wanted)


def test_a_bad_finding_line_keeps_its_message_and_gives_its_number(check):
    with pytest.raises(check.BadLine) as error:
        check.parse_expected("V_ADJ R1\n", "expect.txt")
    assert str(error.value) == "expect.txt:1: expected '<policy> <device> <path>', got 'V_ADJ R1'"
    assert (error.value.number, error.value.wanted) == (1, "'<policy> <device> <path>'")


def _noted_files(tmp_path, notes, expected):
    report, expect = _files(tmp_path, [], EXPECTED + expected)
    (tmp_path / "report.json").write_text(json.dumps(_noted(notes, sorted(TRIPLES))), encoding="utf-8")
    return report, expect


@pytest.mark.parametrize(
    ("notes", "expected", "said"),
    [(ONE_NOTE, "NOTE R2 unlisted\n", "1 note"), (EVERY_NOTE, EVERY_NOTE_LINE, "10 notes")],
)
def test_cli_exits_0_when_the_report_gives_the_predicted_findings_and_notes(
    check, tmp_path, capsys, notes, expected, said
):
    report, expect = _noted_files(tmp_path, notes, expected)
    assert check.main(["check_findings.py", report, expect]) == 0
    assert capsys.readouterr().out == f"2 findings and {said}, as {expect} predicts\n"


def test_cli_exits_1_and_names_each_note_that_differs_after_the_findings(check, tmp_path, capsys):
    report, expect = _noted_files(tmp_path, ONE_NOTE, "V_OPER R1 x\nNOTE R1 config +1 -0\n")
    assert check.main(["check_findings.py", report, expect]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "missing: V_OPER R1 x",
        "missing: NOTE R1 config +1 -0",
        "unexpected: NOTE R2 unlisted",
        f"2 findings and 1 note in {report}; {expect} predicts 3 and 1",
    ]


def test_cli_exits_1_on_a_note_beyond_the_predicted_ones(check, tmp_path, capsys):
    report, expect = _noted_files(tmp_path, EVERY_NOTE, EVERY_NOTE_LINE.replace("NOTE R9 unlisted\n", ""))
    assert check.main(["check_findings.py", report, expect]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "unexpected: NOTE R9 unlisted",
        f"2 findings and 10 notes in {report}; {expect} predicts 2 and 9",
    ]


def test_cli_exits_1_when_no_predicted_note_is_there(check, tmp_path, capsys):
    report, expect = _noted_files(tmp_path, NO_NOTES, "NOTE R2 unlisted\n")
    assert check.main(["check_findings.py", report, expect]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "missing: NOTE R2 unlisted",
        f"2 findings and 0 notes in {report}; {expect} predicts 2 and 1",
    ]


def test_cli_reads_no_notes_for_a_file_that_predicts_none(check, tmp_path, capsys):
    """The recorded files, and the next run's file for a platform with no capture, predict findings
    only. The output is what it was before notes could be predicted, whether the report has notes or,
    as an older ncv wrote it, no not_checked at all."""
    report, expect = _noted_files(tmp_path, EVERY_NOTE, "")
    assert check.main(["check_findings.py", report, expect]) == 0
    assert capsys.readouterr().out == f"2 findings, as {expect} predicts\n"
    report, expect = _files(tmp_path, sorted(TRIPLES))
    assert check.main(["check_findings.py", report, expect]) == 0
    assert capsys.readouterr().out == f"2 findings, as {expect} predicts\n"
    report, expect = _files(tmp_path, [])
    assert check.main(["check_findings.py", report, expect]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"0 findings in {report}; {expect} predicts 2"


def _with(section, value):
    """The notes of a report that holds one note, with one section replaced."""
    return {**_noted(ONE_NOTE)["not_checked"], section: value}


def _status(before):
    return {"R1": {"Gi1": {"before": before, "after": "up"}}}


NOT_NOTES = [
    pytest.param(None, id="null"),
    pytest.param([], id="a-list"),
    pytest.param({}, id="no-sections"),
    pytest.param(_with("devices", "R2"), id="devices-as-one-string"),
    pytest.param(_with("devices", [2]), id="a-device-that-is-a-number"),
    pytest.param(_with("devices", [["R2"]]), id="a-device-that-is-a-list"),
    pytest.param(_with("config_lines", []), id="config-as-a-list"),
    pytest.param(_with("config_lines", {"R1": 1}), id="a-config-entry-that-is-a-number"),
    pytest.param(_with("config_lines", {"R1": {"added": 1}}), id="a-count-that-is-missing"),
    pytest.param(_with("config_lines", {"R1": {"added": "x", "removed": 0}}), id="a-count-that-is-text"),
    pytest.param(_with("config_lines", {"R1": {"added": 0, "removed": True}}), id="a-count-that-is-true"),
    pytest.param(_with("interface_status", None), id="statuses-as-null"),
    pytest.param(_with("interface_status", {"R1": ["Gi1"]}), id="a-status-entry-that-is-a-list"),
    pytest.param(_with("interface_status", {"R1": {"Gi1": "up"}}), id="a-change-that-is-text"),
    pytest.param(_with("interface_status", _status(1)), id="a-status-that-is-a-number"),
    pytest.param(_with("interface_status", _status(False)), id="a-status-that-is-false"),
    pytest.param(_with("interface_status_unreported", {"R1": "5"}), id="an-unreported-count-that-is-text"),
    pytest.param(_with("interface_status_unreported", {"R1": True}), id="an-unreported-count-that-is-true"),
]


@pytest.mark.parametrize("notes", NOT_NOTES)
def test_notes_in_a_shape_ncv_does_not_write_give_one_line_and_exit_2(check, tmp_path, capsys, notes):
    report, expect = _files(tmp_path, sorted(TRIPLES), EXPECTED + "NOTE R2 unlisted\n")
    (tmp_path / "report.json").write_text(
        json.dumps({**_report(sorted(TRIPLES)), "not_checked": notes}), encoding="utf-8"
    )
    assert check.main(["check_findings.py", report, expect]) == 2
    line = f"check_findings.py: {report}: no not_checked notes in the shape ncv writes\n"
    assert capsys.readouterr() == ("", line)


def test_a_report_with_no_not_checked_gives_exit_2_when_the_file_predicts_notes(check, tmp_path, capsys):
    report, expect = _files(tmp_path, sorted(TRIPLES), EXPECTED + "NOTE R2 unlisted\n")
    assert check.main(["check_findings.py", report, expect]) == 2
    line = f"check_findings.py: {report}: no not_checked notes in the shape ncv writes\n"
    assert capsys.readouterr() == ("", line)


# WHY lines: the reason of a finding the same file names, word for word. Two interfaces that are down
# for two reasons give two findings with one policy, so only the reason tells them apart.
SHUT = "Ethernet0/1 must be up, is down; the post snapshot marks it administratively down or deleted"
NOT_SHUT = "Tunnel100 must be up, is down; the post snapshot does not mark it administratively down"
SHUT_PATH, NOT_SHUT_PATH = "interface.Ethernet0/1.oper_status", "interface.Tunnel100.oper_status"
WHY_EXPECTED = f"""\
V_OPER R1 {SHUT_PATH}
V_OPER R1 {NOT_SHUT_PATH}
WHY V_OPER R1 {SHUT_PATH} {SHUT}
WHY V_OPER R1 {NOT_SHUT_PATH} {NOT_SHUT}
"""
WHY_WANTED = "'WHY <policy> <device> <path> <the reason, word for word>' for a finding this file predicts"


def _oper(name, why):
    """The finding ncv writes for a status rule on `name`, with `why` for its reason."""
    parts = (Words("interface."), name, Words(".oper_status"))
    return Finding("V_OPER", "R1", parts, "up", "down", (Words(why),), "look")


def _why_files(tmp_path, reasons, expected=WHY_EXPECTED):
    """report.json as ncv writes it for a V_OPER per interface in `reasons`, and an expect file."""
    findings = [_oper(name, why) for name, why in reasons.items()]
    report, expect = tmp_path / "report.json", tmp_path / "expect.txt"
    report.write_text(report_texts("t", findings, NO_NOTES)[0], encoding="utf-8")
    expect.write_text(expected, encoding="utf-8")
    return str(report), str(expect)


BOTH = {"Ethernet0/1": SHUT, "Tunnel100": NOT_SHUT}


def test_a_why_line_is_neither_a_finding_nor_a_note(check):
    text = f"{WHY_EXPECTED}NOTE R2 unlisted\n"
    assert check.parse_expected(text, "e") == {
        ("V_OPER", "R1", SHUT_PATH),
        ("V_OPER", "R1", NOT_SHUT_PATH),
    }
    assert check.parse_expected_notes(text, "e") == {("NOTE", "R2", "unlisted")}
    assert check.parse_expected_reasons(text, "e") == {
        ("WHY", "V_OPER", "R1", SHUT_PATH, *SHUT.split()),
        ("WHY", "V_OPER", "R1", NOT_SHUT_PATH, *NOT_SHUT.split()),
    }
    assert check.parse_expected_reasons(EXPECTED, "e") == frozenset()


def test_a_why_line_may_come_before_its_finding_and_runs_of_spaces_count_as_one(check):
    text = f"WHY V_OPER R1 {SHUT_PATH}   Ethernet0/1  must be up  # the shut one\nV_OPER R1 {SHUT_PATH}\n"
    assert check.parse_expected_reasons(text, "e") == {
        ("WHY", "V_OPER", "R1", SHUT_PATH, "Ethernet0/1", "must", "be", "up")
    }


@pytest.mark.parametrize(
    "line",
    [
        "WHY",
        f"WHY V_OPER R1 {SHUT_PATH}",  # no words
        f"WHY V_OPER R1 {SHUT_PATH} # words commented out",
        f"why V_OPER R1 {SHUT_PATH} {SHUT}",
        "Why V_OPER R1",  # three fields, so it would pass for a finding
        f"WHY V_OPER R2 {SHUT_PATH} {SHUT}",  # the file predicts it on R1 only
        f"WHY V_ERR R1 {SHUT_PATH} {SHUT}",
        "WHY V_OPER R1 interface.Ethernet0/9.oper_status down",
    ],
)
def test_a_why_line_of_no_predicted_finding_or_with_no_words_is_refused_by_its_number(check, line):
    for parse in (check.parse_expected, check.parse_expected_notes, check.parse_expected_reasons):
        with pytest.raises(check.BadLine) as error:
            parse(f"# header\nV_OPER R1 {SHUT_PATH}\n{line}\n", "expect.txt")
        assert (error.value.number, error.value.wanted) == (3, WHY_WANTED)
        assert str(error.value).startswith(f"expect.txt:3: expected {WHY_WANTED}, got '")


def test_the_docstring_gives_the_form_of_a_why_line(check):
    assert "  WHY <policy> <device> <path> <the reason, word for word>\n" in check.__doc__


def test_cli_exits_0_and_counts_the_reasons_when_each_is_the_predicted_one(check, tmp_path, capsys):
    report, expect = _why_files(tmp_path, BOTH)
    assert check.main(["check_findings.py", report, expect]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"2 findings, as {expect} predicts",
        "2 reasons, word for word as predicted",
    ]
    one = "\n".join(WHY_EXPECTED.splitlines()[:3])
    report, expect = _why_files(tmp_path, BOTH, one)  # the other finding's reason is not read
    assert check.main(["check_findings.py", report, expect]) == 0
    assert capsys.readouterr().out.splitlines()[1:] == ["1 reason, word for word as predicted"]


def test_cli_exits_1_and_names_both_reasons_when_the_two_endings_are_swapped(check, tmp_path, capsys):
    """The findings are the predicted ones by policy, device, and path, so before WHY lines this
    report passed."""
    (shut, marked), (not_shut, unmarked) = (why.split("; ") for why in (SHUT, NOT_SHUT))
    swapped = {"Ethernet0/1": f"{shut}; {unmarked}", "Tunnel100": f"{not_shut}; {marked}"}
    report, expect = _why_files(tmp_path, swapped)
    assert check.main(["check_findings.py", report, expect]) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"missing: WHY V_OPER R1 {SHUT_PATH} {SHUT}",
        f"missing: WHY V_OPER R1 {NOT_SHUT_PATH} {NOT_SHUT}",
        f"unexpected: WHY V_OPER R1 {SHUT_PATH} {swapped['Ethernet0/1']}",
        f"unexpected: WHY V_OPER R1 {NOT_SHUT_PATH} {swapped['Tunnel100']}",
        f"2 findings in {report}; {expect} predicts 2",
    ]


def test_cli_gives_a_missing_finding_one_line_and_none_for_its_reason(check, tmp_path, capsys):
    report, expect = _why_files(tmp_path, {"Ethernet0/1": SHUT})
    assert check.main(["check_findings.py", report, expect]) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"missing: V_OPER R1 {NOT_SHUT_PATH}",
        f"1 findings in {report}; {expect} predicts 2",
    ]


@pytest.mark.parametrize("why", [None, 5, ["Ethernet0/1"], {}])
def test_a_reason_that_is_not_text_gives_one_line_and_exit_2(check, tmp_path, capsys, why):
    report, expect = _why_files(tmp_path, BOTH)
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    data["findings"][0]["why"] = why
    (tmp_path / "report.json").write_text(json.dumps(data), encoding="utf-8")
    assert check.main(["check_findings.py", report, expect]) == 2
    assert capsys.readouterr() == ("", f"check_findings.py: {report}: a finding's why is not text\n")
    del data["findings"][0]["why"]
    (tmp_path / "report.json").write_text(json.dumps(data), encoding="utf-8")
    assert check.main(["check_findings.py", report, expect]) == 2
    assert capsys.readouterr() == ("", f"check_findings.py: {report}: a finding's why is not text\n")


def test_cli_reads_no_reason_for_a_file_that_predicts_none(check, tmp_path, capsys):
    """Every file made before WHY lines: the same output as before, whatever the reasons are."""
    report, expect = _why_files(tmp_path, BOTH, "\n".join(WHY_EXPECTED.splitlines()[:2]))
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    data["findings"][0]["why"] = None
    (tmp_path / "report.json").write_text(json.dumps(data), encoding="utf-8")
    assert check.main(["check_findings.py", report, expect]) == 0
    assert capsys.readouterr().out == f"2 findings, as {expect} predicts\n"
