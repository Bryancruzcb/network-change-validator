"""Reports keep JSON evidence verbatim and neutralise Markdown injection."""

from __future__ import annotations

import json
import re

import pytest

from ncv import __version__
from ncv.policy import Finding
from ncv.report import REPORT_VERSION, write_report
from ncv.unchecked import ConfigChange, ConfigNotCompared, NotChecked

NOTHING = NotChecked(devices=(), config=())
HEADING = "Not checked by this intent (not findings, and not a complete list):"
UNLISTED = "- Devices in the snapshots that the intent does not list:"
UNNAMED = "- Config lines on the intent's devices that differ between the snapshots and that no rule names:"


def test_report_escapes_markdown_and_keeps_json_evidence(tmp_path):
    finding = Finding("V_DRIFT", "r|1", "config", None, "<tag>", "line\nbreak | <script>", "review")
    path = write_report(tmp_path, "demo\n# injected", [finding], NOTHING)
    assert json.loads(path.read_text())["findings"][0]["after"] == "<tag>"
    md = (tmp_path / "report.md").read_text()
    assert "r\\|1" in md and "&lt;script&gt;" in md
    assert "\n# injected" not in md


def test_report_records_the_format_and_tool_that_produced_it(tmp_path):
    path = write_report(tmp_path, "demo", [], NOTHING)
    payload = json.loads(path.read_text())
    assert (payload["report_version"], payload["ncv_version"]) == (REPORT_VERSION, __version__)
    markdown = (tmp_path / "report.md").read_text()
    assert f"_ncv {__version__}, report format {REPORT_VERSION}._" in markdown
    assert "No intent violations." in markdown


def test_the_report_format_stays_1_and_the_json_keys_are_pinned(tmp_path):
    """The not_checked key was added without a version bump: an added key is not a change a reader
    must notice. Any other change to this list is."""
    payload = json.loads(write_report(tmp_path, "demo", [], NOTHING).read_text())
    assert REPORT_VERSION == 1
    assert list(payload) == [
        "report_version",
        "ncv_version",
        "intent_id",
        "finding_count",
        "by_policy",
        "not_checked",
        "findings",
    ]


# The intent's order here is not the sorted one, so a test that passes has kept it.
SOME = NotChecked(
    devices=("R2",),
    config=(ConfigChange("R4", 1, 0), ConfigNotCompared("R3"), ConfigChange("R1", 0, 0)),
)


def _section(tmp_path, not_checked, findings=()):
    write_report(tmp_path, "demo", list(findings), not_checked)
    md = (tmp_path / "report.md").read_text(encoding="utf-8")
    start = md.index(HEADING)
    return md[start : md.index("\n_ncv ", start)].rstrip("\n").split("\n")


def test_the_json_names_unlisted_devices_and_counts_every_intent_device_in_intent_order(tmp_path):
    payload = json.loads(write_report(tmp_path, "demo", [], SOME).read_text())
    assert payload["not_checked"] == {
        "devices": ["R2"],
        "config_lines": {"R4": {"added": 1, "removed": 0}, "R3": None, "R1": {"added": 0, "removed": 0}},
    }
    assert list(payload["not_checked"]["config_lines"]) == ["R4", "R3", "R1"]


def test_the_markdown_lists_unlisted_devices_changed_counts_and_devices_not_compared(tmp_path):
    assert _section(tmp_path, SOME) == [
        HEADING,
        "",
        f"{UNLISTED} 1",
        "  - R2",
        UNNAMED,
        "  - R4: 1 added, 0 removed",
        "  - R3: not compared (its running-config is not in both snapshots)",
    ]


@pytest.mark.parametrize(
    "change,shown",
    [
        pytest.param(ConfigChange("R1", 3, 0), "3 added, 0 removed", id="lines added only"),
        pytest.param(ConfigChange("R1", 0, 2), "0 added, 2 removed", id="lines removed only"),
    ],
)
def test_a_device_that_only_gained_or_only_lost_lines_is_listed(tmp_path, change, shown):
    section = _section(tmp_path, NotChecked(devices=(), config=(change, ConfigChange("R2", 0, 0))))
    assert section[3:] == [UNNAMED, f"  - R1: {shown}"]


def test_the_markdown_says_none_twice_when_there_is_nothing_to_list(tmp_path):
    clean = NotChecked(devices=(), config=(ConfigChange("R1", 0, 0), ConfigChange("R2", 0, 0)))
    assert _section(tmp_path, clean) == [HEADING, "", f"{UNLISTED} none", f"{UNNAMED} none"]


def test_the_section_follows_the_findings_table_and_precedes_the_footer(tmp_path):
    finding = Finding("V_ADJ", "R1", "ospf", None, None, "down", "look")
    write_report(tmp_path, "demo", [finding], SOME)
    md = (tmp_path / "report.md").read_text(encoding="utf-8").split("\n")
    table_end = max(n for n, line in enumerate(md) if line.startswith("| "))
    assert md[table_end + 1 : table_end + 3] == ["", HEADING]
    assert md[-2].startswith("_ncv ") and md[-3] == ""


@pytest.mark.parametrize(
    "name,shown",
    [
        pytest.param("r|1", "r\\|1", id="pipe"),
        pytest.param("r`1", "r\\`1", id="backtick"),
        pytest.param("r1\n- R9", "r1 - R9", id="newline"),
        pytest.param("r1\r\n## R9", "r1  \\#\\# R9", id="carriage return"),
        pytest.param("[x](http://e.test)", "\\[x\\](http://e.test)", id="link"),
        pytest.param("<b>r1</b>", "&lt;b&gt;r1&lt;/b&gt;", id="html"),
    ],
)
def test_a_device_name_cannot_inject_markdown_in_either_list(tmp_path, name, shown):
    """The same hostile name as an unlisted device, as an intent device with counts, and as an
    intent device that was not compared: each stays the one sub-bullet under its line."""
    hostile = NotChecked(devices=(name,), config=(ConfigChange(name, 1, 2), ConfigNotCompared(name)))
    assert _section(tmp_path, hostile)[2:] == [
        f"{UNLISTED} 1",
        f"  - {shown}",
        UNNAMED,
        f"  - {shown}: 1 added, 2 removed",
        f"  - {shown}: not compared (its running-config is not in both snapshots)",
    ]


@pytest.mark.parametrize(
    "name,shown",
    [
        pytest.param("- R9", "\\- R9", id="list item"),
        pytest.param("-", "\\-", id="bare dash"),
        pytest.param("---", "\\---", id="rule"),
        pytest.param("+ R9", "\\+ R9", id="plus list item"),
        pytest.param("~~~", "\\~~~", id="code fence"),
        pytest.param("1. R9", "1\\. R9", id="ordered list item"),
        pytest.param("1) R9", "1\\) R9", id="ordered list item with a bracket"),
        pytest.param("7.", "7\\.", id="bare ordered marker"),
        pytest.param("    R9", "R9", id="indented code"),
        pytest.param("\tR9", "R9", id="tab"),
        pytest.param("R9  ", "R9", id="trailing spaces"),
    ],
)
def test_a_device_name_cannot_open_a_block_of_its_own_in_either_list(tmp_path, name, shown):
    """Opening a list item, such a name would be a nested list, a rule, a code fence, or a code
    block, and the device, or its counts, would not read as one sub-bullet. This file
    cannot render Markdown, so it holds the escaped text: a backslash before the marker, and
    no spaces around the name."""
    hostile = NotChecked(devices=(name,), config=(ConfigChange(name, 1, 2),))
    assert _section(tmp_path, hostile)[2:] == [
        f"{UNLISTED} 1",
        f"  - {shown}",
        UNNAMED,
        f"  - {shown}: 1 added, 2 removed",
    ]


@pytest.mark.parametrize("name", ["10.0.0.1", "1.5", "2001:db8::1", "R-1", "a - b", "r1.example"])
def test_a_plain_device_name_is_written_as_it_is(tmp_path, name):
    """An address or a dotted or hyphenated name opens no block, so it gets no backslash."""
    section = _section(tmp_path, NotChecked(devices=(name,), config=(ConfigChange(name, 1, 2),)))
    assert (section[3], section[5]) == (f"  - {name}", f"  - {name}: 1 added, 2 removed")


@pytest.mark.parametrize(
    "char",
    ["\x00", "\x07", "\t", "\x0b", "\x0c", "\x1b", "\x7f", "\x85", "\u2028", "\u2029"],
    ids=["nul", "bell", "tab", "vt", "ff", "esc", "del", "nel", "line-sep", "para-sep"],
)
def test_control_characters_and_unicode_line_separators_become_spaces(tmp_path, char):
    section = _section(tmp_path, NotChecked(devices=(f"r{char}1",), config=()))
    assert section[3] == "  - r 1"


@pytest.mark.parametrize(
    "char",
    ["\u202e", "\u2066", "\u200b", "\u200f", "\ufeff"],
    ids=["right-to-left-override", "isolate", "zero-width-space", "right-to-left-mark", "bom"],
)
def test_invisible_format_characters_become_spaces(tmp_path, char):
    """A format character draws nothing, and a bidirectional override reorders how the text after
    it is shown, so a device name could read as another one. They become spaces, as control
    characters do."""
    section = _section(tmp_path, NotChecked(devices=(f"r{char}1",), config=()))
    assert section[3] == "  - r 1"


def test_a_lone_surrogate_in_a_device_name_becomes_a_space_and_the_report_is_written(tmp_path):
    """JSON can hold a lone surrogate (`"\\ud800"`) and UTF-8 cannot write one. Before the names
    reached report.md this could not stop a report; left alone it would end `ncv diff` with exit 2
    and an empty report.md beside a new report.json."""
    name = "r\ud8001"
    section = _section(tmp_path, NotChecked(devices=(name,), config=(ConfigNotCompared(name),)))
    assert section[3] == "  - r 1"
    assert section[5] == "  - r 1: not compared (its running-config is not in both snapshots)"
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"] == {"devices": [name], "config_lines": {name: None}}


@pytest.mark.parametrize(
    "name,shown",
    [
        pytest.param("none", "none", id="named none"),
        pytest.param("", "(blank name)", id="empty"),
        pytest.param("   ", "(blank name)", id="spaces only"),
        pytest.param("\n\t", "(blank name)", id="control characters only"),
        pytest.param("R1; R2", "R1; R2", id="semicolon"),
        pytest.param("R1, R2", "R1, R2", id="comma"),
    ],
)
def test_an_odd_device_name_still_reads_as_one_device(tmp_path, name, shown):
    """The count says how many, and each device has a sub-bullet of its own, so a name that reads
    as none, as nothing, or as a list is still one device. A name with nothing to show is written
    `(blank name)`: a sub-bullet left empty is a bare `-` under a line of text, which Markdown
    reads as that line's heading underline, and the bullet would be gone."""
    section = _section(tmp_path, NotChecked(devices=(name,), config=(ConfigNotCompared(name),)))
    assert section[2:] == [
        f"{UNLISTED} 1",
        f"  - {shown}",
        UNNAMED,
        f"  - {shown}: not compared (its running-config is not in both snapshots)",
    ]


def test_an_intent_device_named_none_is_listed_under_the_config_line(tmp_path):
    section = _section(tmp_path, NotChecked(devices=(), config=(ConfigNotCompared("none"),)))
    assert section[2:] == [
        f"{UNLISTED} none",
        UNNAMED,
        "  - none: not compared (its running-config is not in both snapshots)",
    ]


def test_more_than_twenty_unlisted_devices_list_twenty_and_point_at_the_json(tmp_path):
    names = tuple(f"S{n:02}" for n in range(23))
    section = _section(tmp_path, NotChecked(devices=names, config=()))
    assert section[2] == f"{UNLISTED} 23"
    assert section[3:23] == [f"  - S{n:02}" for n in range(20)]
    assert section[23:] == ["  - and 3 more (all in report.json)", f"{UNNAMED} none"]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"]["devices"] == list(names)


def test_exactly_twenty_unlisted_devices_are_all_listed(tmp_path):
    names = tuple(f"S{n:02}" for n in range(20))
    section = _section(tmp_path, NotChecked(devices=names, config=()))
    assert section[3:] == [*(f"  - {name}" for name in names), f"{UNNAMED} none"]


SECTION_LINE = re.compile(
    r"Not checked by this intent \(not findings, and not a complete list\):"
    r"|"
    r"- Devices in the snapshots that the intent does not list: (none|\d+)"
    r"|"
    r"- Config lines on the intent's devices that differ between the snapshots"
    r" and that no rule names:( none)?"
    r"|"
    r"  - [^\n]*"
)


def test_every_line_of_the_section_has_one_of_the_fixed_shapes(tmp_path):
    for not_checked in (NOTHING, SOME):
        for line in _section(tmp_path, not_checked):
            assert line == "" or SECTION_LINE.fullmatch(line), line
