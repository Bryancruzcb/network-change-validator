"""Reports keep JSON evidence verbatim, and report.md writes every value ncv read as code."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from ncv import __version__
from ncv import report as ncv_report
from ncv.cli import main
from ncv.policy import Finding, Words
from ncv.report import MAX_BACKTICK_RUN, REPORT_VERSION, write_report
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

NO_STATUS, NO_RECORD = Unreported.NO_STATUS, Unreported.NO_RECORD
PRE, POST, BOTH = Missing.PRE, Missing.POST, Missing.BOTH
NOTHING = NotChecked(devices=(), config=(), interfaces=())
HEADING = "Not checked by this intent (not findings, and not a complete list):"
UNLISTED = "- Devices in the snapshots that the intent does not list:"
UNNAMED = "- Config lines on the intent's devices that differ between the snapshots and that no rule names:"
STATUS = (
    "- Interfaces on the intent's devices whose status differs between the snapshots"
    " and that no status rule names:"
)
# What a device not compared reads, by the snapshot that lacks its data.
CONFIG_GONE = {
    PRE: "not compared (its running-config is not in the pre snapshot)",
    POST: "not compared (its running-config is not in the post snapshot)",
    BOTH: "not compared (its running-config is in neither snapshot)",
}
STATUS_GONE = {
    PRE: "not compared (its interface records are not in the pre snapshot)",
    POST: "not compared (its interface records are not in the post snapshot)",
    BOTH: "not compared (its interface records are in neither snapshot)",
}
NOT_COMPARED = STATUS_GONE[BOTH]
COUNTERS_MARK = " (a rule checks its counters, not its status)"
ETH = "Ethernet0/3"
# The line for ETH when its status went from up to down.
ETH_UP_DOWN = "    - `Ethernet0/3`: was `up`, is `down`"


def test_report_quotes_what_it_read_as_code_spans_and_keeps_json_evidence(tmp_path):
    why = (Words("line present: "), "line\nbreak | <script>")
    finding = Finding("V_DRIFT", "r|1", (Words("config."), "a|b"), None, "<tag>", why, "review")
    path = write_report(tmp_path, "demo\n# injected", [finding], NOTHING)
    assert json.loads(path.read_text())["findings"][0]["after"] == "<tag>"
    md = (tmp_path / "report.md").read_text(encoding="utf-8").split("\n")
    assert md[0] == "# Change validation — `demo # injected`"
    assert "| `V_DRIFT` | `r\\|1` | config.`a\\|b` | line present: `line break \\| <script>` |" in md
    assert [line for line in md if line.lstrip().startswith("#")] == [md[0]]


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
    config=(ConfigChange("R4", 1, 0), ConfigNotCompared("R3", POST), ConfigChange("R1", 0, 0)),
    interfaces=(),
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
        "interface_status": {},
        "interface_status_unreported": {},
        "not_compared": {"config_lines": {"R3": {"in_pre": True, "in_post": False}}, "interface_status": {}},
    }
    assert list(payload["not_checked"]["config_lines"]) == ["R4", "R3", "R1"]


def test_the_markdown_lists_unlisted_devices_changed_counts_and_devices_not_compared(tmp_path):
    assert _section(tmp_path, SOME) == [
        HEADING,
        "",
        f"{UNLISTED} 1",
        "  - `R2`",
        UNNAMED,
        "  - `R4`: 1 added, 0 removed",
        f"  - `R3`: {CONFIG_GONE[POST]}",
        f"{STATUS} none",
    ]


@pytest.mark.parametrize(
    "change,shown",
    [
        pytest.param(ConfigChange("R1", 3, 0), "3 added, 0 removed", id="lines added only"),
        pytest.param(ConfigChange("R1", 0, 2), "0 added, 2 removed", id="lines removed only"),
    ],
)
def test_a_device_that_only_gained_or_only_lost_lines_is_listed(tmp_path, change, shown):
    section = _section(
        tmp_path, NotChecked(devices=(), config=(change, ConfigChange("R2", 0, 0)), interfaces=())
    )
    assert section[3:] == [UNNAMED, f"  - `R1`: {shown}", f"{STATUS} none"]


def test_the_markdown_says_none_three_times_when_there_is_nothing_to_list(tmp_path):
    clean = NotChecked(
        devices=(),
        config=(ConfigChange("R1", 0, 0), ConfigChange("R2", 0, 0)),
        interfaces=(InterfaceChanges("R1", ()), InterfaceChanges("R2", ())),
    )
    assert _section(tmp_path, clean) == [
        HEADING,
        "",
        f"{UNLISTED} none",
        f"{UNNAMED} none",
        f"{STATUS} none",
    ]


def test_the_section_follows_the_findings_table_and_precedes_the_footer(tmp_path):
    finding = Finding("V_ADJ", "R1", (Words("ospf"),), None, None, (Words("down"),), "look")
    write_report(tmp_path, "demo", [finding], SOME)
    md = (tmp_path / "report.md").read_text(encoding="utf-8").split("\n")
    table_end = max(n for n, line in enumerate(md) if line.startswith("| "))
    assert md[table_end + 1 : table_end + 3] == ["", HEADING]
    assert md[-2].startswith("_ncv ") and md[-3] == ""


INJECTING_NAMES = [
    pytest.param("r|1", "`r|1`", id="pipe"),
    pytest.param("r`1", "``r`1``", id="backtick"),
    pytest.param("r1\n- R9", "`r1 - R9`", id="newline"),
    pytest.param("r1\r\n## R9", "`r1  ## R9`", id="carriage return"),
    pytest.param("[x](http://e.test)", "`[x](http://e.test)`", id="link"),
    pytest.param("<b>r1</b>", "`<b>r1</b>`", id="html"),
]

BLOCK_OPENING_NAMES = [
    pytest.param("- R9", "`- R9`", id="list item"),
    pytest.param("-", "`-`", id="bare dash"),
    pytest.param("---", "`---`", id="rule"),
    pytest.param("+ R9", "`+ R9`", id="plus list item"),
    pytest.param("~~~", "`~~~`", id="code fence"),
    pytest.param("1. R9", "`1. R9`", id="ordered list item"),
    pytest.param("1) R9", "`1) R9`", id="ordered list item with a bracket"),
    pytest.param("7.", "`7.`", id="bare ordered marker"),
    pytest.param("    R9", "`R9`", id="indented code"),
    pytest.param("\tR9", "`R9`", id="tab"),
    pytest.param("R9  ", "`R9`", id="trailing spaces"),
]


@pytest.mark.parametrize("name,shown", INJECTING_NAMES)
def test_a_device_name_cannot_inject_markdown_in_any_list(tmp_path, name, shown):
    """The same hostile name as an unlisted device, as an intent device with counts or with a
    status change, and as an intent device that was not compared: each stays the one sub-bullet
    under its line."""
    hostile = NotChecked(
        devices=(name,),
        config=(ConfigChange(name, 1, 2), ConfigNotCompared(name, BOTH)),
        interfaces=(
            InterfaceChanges(name, (StatusChange(ETH, "up", "down"),)),
            InterfacesNotCompared(name, BOTH),
        ),
    )
    assert _section(tmp_path, hostile)[2:] == [
        f"{UNLISTED} 1",
        f"  - {shown}",
        UNNAMED,
        f"  - {shown}: 1 added, 2 removed",
        f"  - {shown}: {CONFIG_GONE[BOTH]}",
        STATUS,
        f"  - {shown}: 1",
        ETH_UP_DOWN,
        f"  - {shown}: {NOT_COMPARED}",
    ]


@pytest.mark.parametrize("name,shown", BLOCK_OPENING_NAMES)
def test_a_device_name_cannot_open_a_block_of_its_own_in_any_list(tmp_path, name, shown):
    """Opening a list item as text, such a name would be a nested list, a rule, a code fence, or a
    code block, and the device, or its counts, would not read as one sub-bullet. This file cannot
    render Markdown, so it holds the text: the name trimmed and in a code span, so the item opens
    with a backtick and no marker."""
    hostile = NotChecked(
        devices=(name,),
        config=(ConfigChange(name, 1, 2),),
        interfaces=(InterfaceChanges(name, (StatusChange(ETH, "up", "down"),)),),
    )
    assert _section(tmp_path, hostile)[2:] == [
        f"{UNLISTED} 1",
        f"  - {shown}",
        UNNAMED,
        f"  - {shown}: 1 added, 2 removed",
        STATUS,
        f"  - {shown}: 1",
        ETH_UP_DOWN,
    ]


@pytest.mark.parametrize("name", ["10.0.0.1", "1.5", "2001:db8::1", "R-1", "a - b", "r1.example"])
def test_a_plain_device_name_is_written_as_it_is(tmp_path, name):
    """An address or a dotted or hyphenated name is written as it is, in a code span."""
    section = _section(
        tmp_path, NotChecked(devices=(name,), config=(ConfigChange(name, 1, 2),), interfaces=())
    )
    assert (section[3], section[5]) == (f"  - `{name}`", f"  - `{name}`: 1 added, 2 removed")


@pytest.mark.parametrize(
    "char",
    ["\x00", "\x07", "\t", "\x0b", "\x0c", "\x1b", "\x7f", "\x85", "\u2028", "\u2029"],
    ids=["nul", "bell", "tab", "vt", "ff", "esc", "del", "nel", "line-sep", "para-sep"],
)
def test_control_characters_and_unicode_line_separators_become_spaces(tmp_path, char):
    section = _section(tmp_path, NotChecked(devices=(f"r{char}1",), config=(), interfaces=()))
    assert section[3] == "  - `r 1`"


@pytest.mark.parametrize(
    "char",
    ["\u202e", "\u2066", "\u200b", "\u200f", "\ufeff"],
    ids=["right-to-left-override", "isolate", "zero-width-space", "right-to-left-mark", "bom"],
)
def test_invisible_format_characters_become_spaces(tmp_path, char):
    """A format character draws nothing, and a bidirectional override reorders how the text after
    it is shown, so a device name could read as another one. They become spaces, as control
    characters do."""
    section = _section(tmp_path, NotChecked(devices=(f"r{char}1",), config=(), interfaces=()))
    assert section[3] == "  - `r 1`"


def test_a_lone_surrogate_in_a_device_name_becomes_a_space_and_the_report_is_written(tmp_path):
    """JSON can hold a lone surrogate (`"\\ud800"`) and UTF-8 cannot write one. Before the names
    reached report.md this could not stop a report; left alone it would end `ncv diff` with exit 2
    and an empty report.md beside a new report.json."""
    name = "r\ud8001"
    section = _section(
        tmp_path, NotChecked(devices=(name,), config=(ConfigNotCompared(name, PRE),), interfaces=())
    )
    assert section[3] == "  - `r 1`"
    assert section[5] == f"  - `r 1`: {CONFIG_GONE[PRE]}"
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"] == {
        "devices": [name],
        "config_lines": {name: None},
        "interface_status": {},
        "interface_status_unreported": {},
        "not_compared": {"config_lines": {name: {"in_pre": False, "in_post": True}}, "interface_status": {}},
    }


@pytest.mark.parametrize(
    "name,shown",
    [
        pytest.param("none", "`none`", id="named none"),
        pytest.param("", "(blank name)", id="empty"),
        pytest.param("   ", "(blank name)", id="spaces only"),
        pytest.param("\n\t", "(blank name)", id="control characters only"),
        pytest.param("\u00a0", "(blank name)", id="no-break space only"),
        pytest.param("\u2003 \u3000", "(blank name)", id="wide spaces only"),
        pytest.param("\u3164", "(blank name)", id="hangul filler only"),
        pytest.param("R1; R2", "`R1; R2`", id="semicolon"),
        pytest.param("R1, R2", "`R1, R2`", id="comma"),
    ],
)
def test_an_odd_device_name_still_reads_as_one_device(tmp_path, name, shown):
    """The count says how many, and each device has a sub-bullet of its own, so a name that reads
    as none, as nothing, or as a list is still one device. A name with nothing to show is written
    `(blank name)`: a sub-bullet left empty is a bare `-` under a line of text, which Markdown
    reads as that line's heading underline, and the bullet would be gone."""
    section = _section(
        tmp_path, NotChecked(devices=(name,), config=(ConfigNotCompared(name, BOTH),), interfaces=())
    )
    assert section[2:] == [
        f"{UNLISTED} 1",
        f"  - {shown}",
        UNNAMED,
        f"  - {shown}: {CONFIG_GONE[BOTH]}",
        f"{STATUS} none",
    ]


def test_an_intent_device_named_none_is_listed_under_the_config_line(tmp_path):
    section = _section(
        tmp_path, NotChecked(devices=(), config=(ConfigNotCompared("none", POST),), interfaces=())
    )
    assert section[2:] == [
        f"{UNLISTED} none",
        UNNAMED,
        f"  - `none`: {CONFIG_GONE[POST]}",
        f"{STATUS} none",
    ]


def test_more_than_twenty_unlisted_devices_list_twenty_and_point_at_the_json(tmp_path):
    names = tuple(f"S{n:02}" for n in range(23))
    section = _section(tmp_path, NotChecked(devices=names, config=(), interfaces=()))
    assert section[2] == f"{UNLISTED} 23"
    assert section[3:23] == [f"  - `S{n:02}`" for n in range(20)]
    assert section[23:] == ["  - and 3 more (all in report.json)", f"{UNNAMED} none", f"{STATUS} none"]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"]["devices"] == list(names)


def test_exactly_twenty_unlisted_devices_are_all_listed(tmp_path):
    names = tuple(f"S{n:02}" for n in range(20))
    section = _section(tmp_path, NotChecked(devices=names, config=(), interfaces=()))
    assert section[3:] == [*(f"  - `{name}`" for name in names), f"{UNNAMED} none", f"{STATUS} none"]


# Interfaces whose status differs and that no status rule names. As above, the intent's order is
# not the sorted one.
ALL = NotChecked(
    devices=("R2",),
    config=(ConfigChange("R4", 1, 0), ConfigNotCompared("R3", POST), ConfigChange("R1", 0, 0)),
    interfaces=(
        InterfaceChanges(
            "R4",
            (
                StatusChange(ETH, "up", "down", counters_rule=True),
                StatusChange("Ethernet0/9", NO_STATUS, "down"),
                StatusChange("Loopback5", NO_RECORD, "up"),
                StatusChange("Tunnel0", "up", NO_RECORD),
            ),
            unreported=2,
        ),
        InterfacesNotCompared("R3", PRE),
        InterfaceChanges("R1", ()),
    ),
)


def test_the_json_gives_each_intent_devices_status_changes_in_the_order_of_the_config_counts(tmp_path):
    """`{}` is a device compared with nothing to list, and null a device not compared. Each
    interface has the same five keys: the status text, or null when there is none, whether each
    snapshot holds a record of it, and whether an interface rule checks its counters. Beside
    them, each intent device's count of interfaces with no status in either snapshot, and, for
    each device not compared, which snapshot holds its data."""
    not_checked = json.loads(write_report(tmp_path, "demo", [], ALL).read_text())["not_checked"]
    assert list(not_checked) == [
        "devices",
        "config_lines",
        "interface_status",
        "interface_status_unreported",
        "not_compared",
    ]
    assert not_checked["interface_status"] == {
        "R4": {
            ETH: {"before": "up", "after": "down", "in_pre": True, "in_post": True, "counters_rule": True},
            "Ethernet0/9": {
                "before": None,
                "after": "down",
                "in_pre": True,
                "in_post": True,
                "counters_rule": False,
            },
            "Loopback5": {
                "before": None,
                "after": "up",
                "in_pre": False,
                "in_post": True,
                "counters_rule": False,
            },
            "Tunnel0": {
                "before": "up",
                "after": None,
                "in_pre": True,
                "in_post": False,
                "counters_rule": False,
            },
        },
        "R3": None,
        "R1": {},
    }
    assert not_checked["interface_status_unreported"] == {"R4": 2, "R3": None, "R1": 0}
    assert not_checked["not_compared"] == {
        "config_lines": {"R3": {"in_pre": True, "in_post": False}},
        "interface_status": {"R3": {"in_pre": False, "in_post": True}},
    }
    assert (
        list(not_checked["interface_status"])
        == list(not_checked["interface_status_unreported"])
        == list(not_checked["config_lines"])
        == ["R4", "R3", "R1"]
    )
    for record in not_checked["interface_status"]["R4"].values():
        assert list(record) == ["before", "after", "in_pre", "in_post", "counters_rule"]
    for sides in (
        *not_checked["not_compared"]["config_lines"].values(),
        *not_checked["not_compared"]["interface_status"].values(),
    ):
        assert list(sides) == ["in_pre", "in_post"]


def test_the_markdown_lists_the_three_notes_in_order_and_each_device_in_intent_order(tmp_path):
    """A device compared with nothing to list has no line. One not compared says so."""
    assert _section(tmp_path, ALL) == [
        HEADING,
        "",
        f"{UNLISTED} 1",
        "  - `R2`",
        UNNAMED,
        "  - `R4`: 1 added, 0 removed",
        f"  - `R3`: {CONFIG_GONE[POST]}",
        STATUS,
        "  - `R4`: 4 (2 with no status in either snapshot could not be compared)",
        f"{ETH_UP_DOWN}{COUNTERS_MARK}",
        "    - `Ethernet0/9`: was not reported, is `down`",
        "    - `Loopback5`: was not in the pre snapshot, is `up`",
        "    - `Tunnel0`: was `up`, is not in the post snapshot",
        f"  - `R3`: {STATUS_GONE[PRE]}",
    ]


def _status_lines(tmp_path, *changes, device="R1"):
    """The interface note's lines under its heading, for one device with these changes."""
    section = _section(
        tmp_path, NotChecked(devices=(), config=(), interfaces=(InterfaceChanges(device, changes),))
    )
    return section[section.index(STATUS) + 1 :]


@pytest.mark.parametrize(
    "before,after,shown",
    [
        pytest.param("up", "down", "was `up`, is `down`", id="two statuses"),
        pytest.param(NO_STATUS, "up", "was not reported, is `up`", id="no status before"),
        pytest.param(NO_RECORD, "up", "was not in the pre snapshot, is `up`", id="no record before"),
        pytest.param("down", NO_STATUS, "was `down`, is not reported", id="no status after"),
        pytest.param("down", NO_RECORD, "was `down`, is not in the post snapshot", id="no record after"),
    ],
)
def test_each_side_reads_as_its_status_or_says_what_is_missing(tmp_path, before, after, shown):
    assert _status_lines(tmp_path, StatusChange(ETH, before, after)) == [
        "  - `R1`: 1",
        f"    - `{ETH}`: {shown}",
    ]


def test_twenty_one_interfaces_list_twenty_and_point_at_the_json_with_the_full_count(tmp_path):
    names = [f"Ethernet0/{n:02}" for n in range(21)]
    lines = _status_lines(tmp_path, *(StatusChange(name, "up", "down") for name in names))
    assert lines == [
        "  - `R1`: 21",
        *(f"    - `{name}`: was `up`, is `down`" for name in names[:20]),
        "    - and 1 more (all in report.json)",
    ]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert list(payload["not_checked"]["interface_status"]["R1"]) == names


def test_exactly_twenty_interfaces_are_all_listed(tmp_path):
    names = [f"Ethernet0/{n:02}" for n in range(20)]
    lines = _status_lines(tmp_path, *(StatusChange(name, "up", "down") for name in names))
    assert lines == ["  - `R1`: 20", *(f"    - `{name}`: was `up`, is `down`" for name in names)]


@pytest.mark.parametrize("name,shown", [*INJECTING_NAMES, *BLOCK_OPENING_NAMES])
def test_an_interface_name_cannot_inject_markdown_or_open_a_block_of_its_own(tmp_path, name, shown):
    """The device names' two tables, used as an interface name. It is written the same way, and
    opens its own list item under the device's."""
    assert _status_lines(tmp_path, StatusChange(name, "up", "down")) == [
        "  - `R1`: 1",
        f"    - {shown}: was `up`, is `down`",
    ]


@pytest.mark.parametrize(
    "status,shown",
    [
        pytest.param("u|p", "`u|p`", id="pipe"),
        pytest.param("u`p", "``u`p``", id="backtick"),
        pytest.param("up\n- R9", "`up - R9`", id="newline"),
        pytest.param("up\r\n## R9", "`up  ## R9`", id="carriage return"),
        pytest.param("[x](http://e.test)", "`[x](http://e.test)`", id="link"),
        pytest.param("<b>up</b>", "`<b>up</b>`", id="html"),
        pytest.param("- R9", "`- R9`", id="list item"),
        pytest.param("1. R9", "`1. R9`", id="ordered list item"),
        pytest.param("    up\t", "`up`", id="spaces around"),
        pytest.param(
            "up\nx\n    - Fake0: was up, is down", "`up x     - Fake0: was up, is down`", id="fake item"
        ),
    ],
)
def test_a_status_stays_inside_its_interfaces_list_item(tmp_path, status, shown):
    """A status is a code span after `was` or `is`, kept to one line, so a marker in it is text."""
    assert _status_lines(
        tmp_path, StatusChange(ETH, status, "down"), StatusChange("Tunnel0", "up", status)
    ) == [
        "  - `R1`: 2",
        f"    - `{ETH}`: was {shown}, is `down`",
        f"    - `Tunnel0`: was `up`, is {shown}",
    ]


@pytest.mark.parametrize("status", ["\u200b", "\u202e\u2066", "\x00", " \t ", "\u2800", "\u3164 \u3164"])
def test_a_status_with_nothing_visible_reads_blank(tmp_path, status):
    """Without a word there the line would read `was , is down`."""
    assert _status_lines(tmp_path, StatusChange(ETH, status, "down")) == [
        "  - `R1`: 1",
        f"    - `{ETH}`: was (blank), is `down`",
    ]


@pytest.mark.parametrize(
    "name,shown",
    [
        pytest.param("none", "`none`", id="named none"),
        pytest.param("", "(blank name)", id="empty"),
        pytest.param("\u00a0\u2003", "(blank name)", id="no-break and wide spaces only"),
    ],
)
def test_an_intent_device_named_none_or_with_no_name_is_listed_under_the_interface_line(
    tmp_path, name, shown
):
    """The heading's `none` comes from the list being empty, so a device whose name reads as
    none, or as nothing, still has its line."""
    section = _section(
        tmp_path, NotChecked(devices=(), config=(), interfaces=(InterfacesNotCompared(name, BOTH),))
    )
    assert section[-2:] == [STATUS, f"  - {shown}: {NOT_COMPARED}"]


def test_a_status_that_reads_not_reported_is_text_in_the_json_and_a_missing_one_is_null(tmp_path):
    """In the Markdown the status read is a code span and ncv's words are not, so the two read
    apart. report.json holds the exact values."""
    lines = _status_lines(tmp_path, StatusChange(ETH, "not reported", NO_STATUS))
    assert lines == ["  - `R1`: 1", f"    - `{ETH}`: was `not reported`, is not reported"]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"]["interface_status"]["R1"][ETH] == {
        "before": "not reported",
        "after": None,
        "in_pre": True,
        "in_post": True,
        "counters_rule": False,
    }


def test_a_lone_surrogate_in_an_interface_name_or_a_status_becomes_a_space_and_the_report_is_written(
    tmp_path,
):
    name, status = "Eth\ud8000/3", "u\udc00p"
    assert _status_lines(tmp_path, StatusChange(name, status, "down")) == [
        "  - `R1`: 1",
        "    - `Eth 0/3`: was `u p`, is `down`",
    ]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"]["interface_status"] == {
        "R1": {
            name: {"before": status, "after": "down", "in_pre": True, "in_post": True, "counters_rule": False}
        }
    }


SECTION_LINE = re.compile(
    r"Not checked by this intent \(not findings, and not a complete list\):"
    r"|"
    r"- Devices in the snapshots that the intent does not list: (none|\d+)"
    r"|"
    r"- Config lines on the intent's devices that differ between the snapshots"
    r" and that no rule names:( none| not compared \((the (pre|post) snapshot holds no|neither snapshot"
    r" holds a) running-config for any intent device\))?"
    r"|"
    r"- Interfaces on the intent's devices whose status differs between the snapshots"
    r" and that no status rule names:( none| not compared \((the (pre|post) snapshot holds no|neither"
    r" snapshot holds) interface records for any intent device\))?"
    r"|"
    # A nested item opens with a name's code span, with `(blank name)`, or says how many more.
    r"(  |    )- (`[^\n]*|\(blank name\)[^\n]*|and \d+ more \(all in report\.json\))"
)


def test_every_line_of_the_section_has_one_of_the_fixed_shapes(tmp_path):
    many = NotChecked(
        devices=(),
        config=(),
        interfaces=(InterfaceChanges("R1", tuple(StatusChange(f"E{n}", "up", "down") for n in range(21))),),
    )
    gone = NotChecked(
        devices=(),
        config=(ConfigNotCompared("R1", BOTH), ConfigNotCompared("R3", BOTH)),
        interfaces=(InterfacesNotCompared("R1", PRE), InterfacesNotCompared("R3", PRE)),
    )
    for not_checked in (NOTHING, SOME, ALL, many, gone):
        for line in _section(tmp_path, not_checked):
            assert line == "" or SECTION_LINE.fullmatch(line), line


def test_an_interface_a_counters_rule_names_is_marked_and_the_json_says_so(tmp_path):
    lines = _status_lines(
        tmp_path, StatusChange(ETH, "up", "down", counters_rule=True), StatusChange("Tunnel0", "up", "down")
    )
    assert lines == [
        "  - `R1`: 2",
        f"{ETH_UP_DOWN}{COUNTERS_MARK}",
        "    - `Tunnel0`: was `up`, is `down`",
    ]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    listed = payload["not_checked"]["interface_status"]["R1"]
    assert {name: record["counters_rule"] for name, record in listed.items()} == {ETH: True, "Tunnel0": False}


@pytest.mark.parametrize("missing", [PRE, POST, BOTH], ids=["pre", "post", "both"])
def test_a_device_not_compared_says_which_snapshot_lacks_its_data_in_both_reports(tmp_path, missing):
    """One intent device: its own line in each note, and the JSON says which snapshot holds what."""
    section = _section(
        tmp_path,
        NotChecked(
            devices=(),
            config=(ConfigNotCompared("R3", missing),),
            interfaces=(InterfacesNotCompared("R3", missing),),
        ),
    )
    assert section[3:] == [
        UNNAMED,
        f"  - `R3`: {CONFIG_GONE[missing]}",
        STATUS,
        f"  - `R3`: {STATUS_GONE[missing]}",
    ]
    not_checked = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["not_checked"]
    sides = {"in_pre": missing is POST, "in_post": missing is PRE}
    assert not_checked["config_lines"] == not_checked["interface_status"] == {"R3": None}
    assert not_checked["interface_status_unreported"] == {"R3": None}
    assert not_checked["not_compared"] == {"config_lines": {"R3": sides}, "interface_status": {"R3": sides}}


EVERY_DEVICE_GONE = {
    PRE: (
        "not compared (the pre snapshot holds no running-config for any intent device)",
        "not compared (the pre snapshot holds no interface records for any intent device)",
    ),
    POST: (
        "not compared (the post snapshot holds no running-config for any intent device)",
        "not compared (the post snapshot holds no interface records for any intent device)",
    ),
    BOTH: (
        "not compared (neither snapshot holds a running-config for any intent device)",
        "not compared (neither snapshot holds interface records for any intent device)",
    ),
}


@pytest.mark.parametrize("devices", [("R1", "R3"), ("R1", "R2", "R3")], ids=["two", "three"])
@pytest.mark.parametrize("missing", [PRE, POST, BOTH], ids=["pre", "post", "both"])
def test_every_intent_device_not_compared_for_one_reason_reads_as_one_line(tmp_path, missing, devices):
    """A capture taken without `interface` leaves every intent device not compared, for the same
    reason. One line says so in place of one per device. The JSON still names each device."""
    section = _section(
        tmp_path,
        NotChecked(
            devices=(),
            config=tuple(ConfigNotCompared(device, missing) for device in devices),
            interfaces=tuple(InterfacesNotCompared(device, missing) for device in devices),
        ),
    )
    config, status = EVERY_DEVICE_GONE[missing]
    assert section[3:] == [f"{UNNAMED} {config}", f"{STATUS} {status}"]
    not_checked = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["not_checked"]
    assert list(not_checked["not_compared"]["config_lines"]) == list(devices)
    assert list(not_checked["not_compared"]["interface_status"]) == list(devices)


def test_one_line_needs_every_device_not_compared_and_each_for_the_same_reason(tmp_path):
    """Two devices that lack their data from different snapshots, or one compared and one not:
    one line per device not compared, as with one intent device."""
    section = _section(
        tmp_path,
        NotChecked(
            devices=(),
            config=(ConfigNotCompared("R1", PRE), ConfigNotCompared("R3", POST)),
            interfaces=(InterfaceChanges("R1", ()), InterfacesNotCompared("R3", BOTH)),
        ),
    )
    assert section[3:] == [
        UNNAMED,
        f"  - `R1`: {CONFIG_GONE[PRE]}",
        f"  - `R3`: {CONFIG_GONE[POST]}",
        STATUS,
        f"  - `R3`: {STATUS_GONE[BOTH]}",
    ]


def test_with_no_intent_device_each_note_reads_none(tmp_path):
    """The loader refuses an intent with no devices. A NotChecked built in code with none still
    reads `none` three times: every one of zero devices is not compared, which is not one line."""
    assert _section(tmp_path, NOTHING)[2:] == [f"{UNLISTED} none", f"{UNNAMED} none", f"{STATUS} none"]


@pytest.mark.parametrize(
    "name,shown",
    [pytest.param("none", "`none`", id="named none"), pytest.param(" ", "(blank name)", id="blank")],
)
def test_a_device_named_none_or_blank_that_is_not_compared_still_has_its_line(tmp_path, name, shown):
    section = _section(
        tmp_path,
        NotChecked(
            devices=(), config=(ConfigNotCompared(name, PRE),), interfaces=(InterfacesNotCompared(name, PRE),)
        ),
    )
    assert section[3:] == [
        UNNAMED,
        f"  - {shown}: {CONFIG_GONE[PRE]}",
        STATUS,
        f"  - {shown}: {STATUS_GONE[PRE]}",
    ]


@pytest.mark.parametrize(
    "changes,shown",
    [
        pytest.param((), [], id="no change"),
        pytest.param((StatusChange(ETH, "up", "down"),), [ETH_UP_DOWN], id="one change"),
    ],
)
def test_a_device_with_interfaces_that_report_no_status_on_either_side_is_listed_with_their_count(
    tmp_path, changes, shown
):
    """Such interfaces are not listed, so without the count `none` could hide a device whose
    records carry no status at all."""
    section = _section(
        tmp_path,
        NotChecked(devices=(), config=(), interfaces=(InterfaceChanges("R3", changes, unreported=2),)),
    )
    assert section[3:] == [
        f"{UNNAMED} none",
        STATUS,
        f"  - `R3`: {len(changes)} (2 with no status in either snapshot could not be compared)",
        *shown,
    ]
    not_checked = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["not_checked"]
    assert not_checked["interface_status_unreported"] == {"R3": 2}
    assert list(not_checked["interface_status"]["R3"]) == [change.interface for change in changes]


@pytest.mark.parametrize("text", ["~~x~~", "~x~"])
def test_a_tilde_is_written_as_it_is_in_a_code_span_in_a_name_a_status_and_a_findings_why(tmp_path, text):
    """Two tildes around text strike it through in GitHub's Markdown, and one in some renderers.
    In a code span a tilde is text, so it needs no backslash."""
    finding = Finding(
        "V_OPER",
        text,
        (Words("interface."), text, Words(".oper_status")),
        "up",
        text,
        (text, Words(" must be up")),
        "look",
    )
    not_checked = NotChecked(
        devices=(text,),
        config=(),
        interfaces=(InterfaceChanges("R1", (StatusChange(text, "up", text),)),),
    )
    section = _section(tmp_path, not_checked, [finding])
    assert section[3] == f"  - `{text}`"
    assert section[6:] == ["  - `R1`: 1", f"    - `{text}`: was `up`, is `{text}`"]
    md = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert f"| `V_OPER` | `{text}` | interface.`{text}`.oper_status | `{text}` must be up |" in md.split("\n")


@pytest.mark.parametrize("text", ["O'Brien", 'say "up"', "'\"'"], ids=["apostrophe", "double quotes", "both"])
def test_quotes_are_written_as_they_are_typed_in_a_name_a_status_and_a_findings_why(tmp_path, text):
    """A quote needs no escape in a code span, and an entity for one would show there as text."""
    finding = Finding(
        "V_OPER",
        text,
        (Words("interface."), text, Words(".oper_status")),
        "up",
        text,
        (text, Words(" must be up")),
        "look",
    )
    not_checked = NotChecked(
        devices=(text,),
        config=(),
        interfaces=(InterfaceChanges(text, (StatusChange(text, "up", text),)),),
    )
    section = _section(tmp_path, not_checked, [finding])
    assert section[3] == f"  - `{text}`"
    assert section[6:] == [f"  - `{text}`: 1", f"    - `{text}`: was `up`, is `{text}`"]
    md = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert f"| `V_OPER` | `{text}` | interface.`{text}`.oper_status | `{text}` must be up |" in md.split("\n")
    assert "&#x27;" not in md and "&quot;" not in md


# The code span writer alone, as exact text: (value, in a list item, in a table cell). The parsed
# reading of the same values is in tests/test_report_render.py.
CODE_SPANS = [
    pytest.param("r1", "`r1`", "`r1`", id="plain"),
    pytest.param("a`b", "``a`b``", "``a`b``", id="one backtick"),
    pytest.param("a```b", "````a```b````", "````a```b````", id="a run"),
    pytest.param("a`b``c", "```a`b``c```", "```a`b``c```", id="two runs"),
    pytest.param("`a", "`` `a ``", "`` `a ``", id="leading backtick"),
    pytest.param("a`", "`` a` ``", "`` a` ``", id="trailing backtick"),
    pytest.param("`", "`` ` ``", "`` ` ``", id="one backtick only"),
    pytest.param("```", "```` ``` ````", "```` ``` ````", id="backticks only"),
    pytest.param("a|b", "`a|b`", "`a\\|b`", id="pipe"),
    pytest.param("|", "`|`", "`\\|`", id="pipe only"),
    pytest.param("a\\|b", "`a\\|b`", "`a\\\\|b`", id="backslash before a pipe"),
    pytest.param("a\\", "`a\\`", "`a\\`", id="trailing backslash"),
    pytest.param("\\", "`\\`", "`\\`", id="backslash only"),
    pytest.param("  a  b  ", "`a  b`", "`a  b`", id="inner spaces kept"),
    pytest.param("a\nb\tc", "`a b c`", "`a b c`", id="one line"),
    pytest.param("<b>&amp;", "`<b>&amp;`", "`<b>&amp;`", id="no entity"),
    pytest.param("@octocat #1 [ ] x", "`@octocat #1 [ ] x`", "`@octocat #1 [ ] x`", id="mention"),
    pytest.param("~~x~~ *y* _z_", "`~~x~~ *y* _z_`", "`~~x~~ *y* _z_`", id="emphasis marks"),
    pytest.param(" `|` ", "`` `|` ``", "`` `\\|` ``", id="pipe between backticks"),
    # Characters that show nothing, beside one that shows: the value is written as it is.
    pytest.param("a\u3164", "`a\u3164`", "`a\u3164`", id="a filler beside a letter"),
    pytest.param("\u2800-\u2800", "`\u2800-\u2800`", "`\u2800-\u2800`", id="a dash between fillers"),
    # Some fonts draw these alone, so they are not taken for nothing.
    pytest.param("\u0301", "`\u0301`", "`\u0301`", id="a combining mark alone"),
    pytest.param("\ue000", "`\ue000`", "`\ue000`", id="a private use character"),
    pytest.param("\U0001d159", "`\U0001d159`", "`\U0001d159`", id="the null notehead"),
]


@pytest.mark.parametrize("value,listed,cell", CODE_SPANS)
def test_a_value_is_written_as_one_code_span(value, listed, cell):
    assert ncv_report._code(value, blank="(blank)") == listed
    assert ncv_report._code(value, blank="(blank)", cell=True) == cell


@pytest.mark.parametrize(
    "value",
    [
        *("", " ", "\t\n", "\x00", "\u200b", "\u202e\u2066", "\u00a0\u3000", "\ud800"),
        pytest.param("\u3164", id="hangul filler"),
        pytest.param("\u115f\u1160\uffa0", id="the other hangul fillers"),
        pytest.param("\u2800", id="blank braille pattern"),
        pytest.param("\ufe0f", id="variation selector"),
        pytest.param("\U000e0100", id="supplementary variation selector"),
        pytest.param("\u034f", id="grapheme joiner"),
        pytest.param(" \u3164 \u2800\n\ufe0f ", id="a mix with spaces"),
    ],
)
@pytest.mark.parametrize("cell", [False, True])
def test_a_value_with_nothing_visible_is_its_placeholder_and_no_code_span(value, cell):
    assert ncv_report._code(value, blank="(blank name)", cell=cell) == "(blank name)"
    assert ncv_report._code(value, blank="(blank)", cell=cell) == "(blank)"


def _long(run):
    """A run of more than MAX_BACKTICK_RUN backticks as report.md writes it."""
    return f"<code>{'&#96;' * run}</code>"


@pytest.mark.parametrize("run", [1, 31, 32])
def test_a_run_of_up_to_32_backticks_is_written_in_a_code_span_with_a_fence_one_longer(run):
    assert MAX_BACKTICK_RUN == 32
    ticks, fence = "`" * run, "`" * (run + 1)
    assert ncv_report._code(ticks, blank="(blank)") == f"{fence} {ticks} {fence}"
    assert ncv_report._code(f"R{ticks}1", blank="(blank)") == f"{fence}R{ticks}1{fence}"
    two = ncv_report._code(f"{ticks}a{ticks}", blank="(blank)", cell=True)
    assert two == f"{fence} {ticks}a{ticks} {fence}"


@pytest.mark.parametrize("run", [33, 79, 80, 81, 1000])
def test_a_longer_run_of_backticks_is_written_exactly_in_an_html_element(run):
    """GitHub reads no fence longer than 80 backticks, so a long run goes in a <code> element as
    entities, and the text on each side of it stays in code spans. A space next to the run needs a
    space of padding on each side of its span, since Markdown drops one from each end. A span that
    holds only spaces needs none, since Markdown keeps those. A no-break space is not such a space,
    so a span with one between two spaces is padded."""
    ticks, long = "`" * run, _long(run)
    written = {
        ticks: long,
        f"R{ticks}1": f"`R`{long}`1`",
        f"{ticks}a{ticks}": f"{long}`a`{long}",
        f"{ticks} {ticks}": f"{long}` `{long}",
        f"{ticks}  {ticks}": f"{long}`  `{long}",
        f"{ticks}\u200b{ticks}": f"{long}` `{long}",
        f"{ticks} \u00a0 {ticks}": f"{long}`  \u00a0  `{long}",
        f"{ticks}\u00a0{ticks}": f"{long}`\u00a0`{long}",
        f"a {ticks} b": f"` a  `{long}`  b `",
        f"`a`{ticks[1:]}b": f"`` `a ``{long}`b`",
        f"`x` {ticks}": f"`` `x`  ``{long}",
        f" {ticks} ": long,
        f"\u3164{ticks}": f"`\u3164`{long}",
        f"<b>{ticks}&amp;": f"`<b>`{long}`&amp;`",
    }
    for value, shown in written.items():
        assert ncv_report._code(value, blank="(blank)") == shown
        assert ncv_report._code(value, blank="(blank)", cell=True) == shown
    assert ncv_report._code(f"a|{ticks}|", blank="(blank)") == f"`a|`{long}`|`"
    assert ncv_report._code(f"a|{ticks}|", blank="(blank)", cell=True) == f"`a\\|`{long}`\\|`"


LONG_RUNS = [f"{'`' * run}" for run in (31, 32, 33, 79, 80, 81, 1000)]
LONG_RUNS += [f"R{'`' * run}1 @octocat #1" for run in (31, 32, 33, 79, 80, 81, 1000)]


def test_no_line_of_a_report_holds_a_run_of_backticks_longer_than_the_limit_and_its_fence():
    """No parser here sees GitHub's limit of 80, so the text is pinned instead: with long runs in
    every place a report quotes a value, no run in any line is longer than the longest one a code
    span holds, plus one for its fence."""
    findings = [
        Finding("V_OPER", text, (Words("a."), text), None, None, (text, Words(" is "), text), "look")
        for text in LONG_RUNS
    ]
    note = NotChecked(
        devices=tuple(LONG_RUNS),
        config=tuple(ConfigChange(text, 1, 0) for text in LONG_RUNS),
        interfaces=(InterfaceChanges("R1", tuple(StatusChange(text, text, text) for text in LONG_RUNS)),),
    )
    for intent_id in LONG_RUNS:
        _, markdown = ncv_report.report_texts(intent_id, findings, note)
        runs = [len(run) for run in re.findall("`+", markdown)]
        assert max(runs) == MAX_BACKTICK_RUN + 1


def _row(finding):
    """The one row of the findings table in a report of this finding."""
    _, markdown = ncv_report.report_texts("demo", [finding], NOTHING)
    lines = markdown.split("\n")
    return lines[lines.index("|---|---|---|---|") + 1]


def test_a_path_and_a_reason_of_one_value_are_one_code_span_each():
    """A part nobody marked as ncv's words is quoted whole, so nothing it holds is taken for them."""
    finding = Finding("V_OPER", "R1", ("a.b_c",), None, None, ("Eth0/1 is @octocat",), "look")
    assert _row(finding) == "| `V_OPER` | `R1` | `a.b_c` | `Eth0/1 is @octocat` |"


def test_the_words_of_a_path_and_a_reason_are_text_and_their_values_are_code_spans_in_a_table_cell():
    path = (Words("x|"), "p|q", Words(".*.oper_status"))
    why = ("a|b", Words(" must be up | now, is "), "`x`", Words(" [y]"))
    finding = Finding("V_OPER", "R|1", path, None, None, why, "look")
    assert _row(finding) == (
        "| `V_OPER` | `R\\|1` | x\\|`p\\|q`.\\*.oper_status "
        "| `a\\|b` must be up \\| now, is `` `x` `` \\[y\\] |"
    )


def test_a_dot_beside_a_name_in_a_path_is_text_whatever_the_name_holds():
    """The dots are ncv's, and a name can hold dots, backticks, and pipes of its own."""
    path = (Words("ospf.interfaces."), "Gi0/1.100", Words(".neighbors."), "`a|.b`")
    finding = Finding("V_ADJ", "R1", path, None, None, (Words("w"),), "look")
    assert _row(finding) == "| `V_ADJ` | `R1` | ospf.interfaces.`Gi0/1.100`.neighbors.`` `a\\|.b` `` | w |"


def test_a_blank_device_name_in_a_path_value_or_intent_id_reads_as_its_placeholder():
    """The title and the table trim each value they read and give a value with nothing visible a
    placeholder in place of an empty code span. A blank name inside a path keeps its place."""
    path = (Words("interface."), "\u200b", Words(".oper_status"))
    finding = Finding("V_OPER", " ", path, None, None, ("", Words(" must be up")), "look")
    _, markdown = ncv_report.report_texts("\t", [finding], NOTHING)
    lines = markdown.split("\n")
    assert lines[0] == "# Change validation — (blank)"
    assert "| `V_OPER` | (blank name) | interface.(blank).oper_status | (blank) must be up |" in lines
    unseen = Finding("V_OPER", "\u3164", (Words("a."), "\u2800"), None, None, ("\ufe0f",), "look")
    assert _row(unseen) == "| `V_OPER` | (blank name) | a.(blank) | (blank) |"


def test_ncvs_own_words_get_a_backslash_or_an_entity_for_each_markup_character():
    """No value ncv read reaches `_escape`, and none of ncv's wordings holds most of these
    characters. So each character it escapes is pinned here as exact text, one at a time."""
    escaped = {
        "\\": "\\\\",
        "`": "\\`",
        "*": "\\*",
        "[": "\\[",
        "]": "\\]",
        "|": "\\|",
        "#": "\\#",
        "~": "\\~",
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        "\n": " ",
        "\u200b": " ",
        "\u2028": " ",
        "\ud800": " ",
        "'": "'",
        '"': '"',
    }
    for char, shown in escaped.items():
        assert ncv_report._escape(f"a{char}b") == f"a{shown}b", repr(char)
    assert ncv_report._escape("&#x41; <b>\\|</b>") == "&amp;\\#x41; &lt;b&gt;\\\\\\|&lt;/b&gt;"


@pytest.mark.parametrize(
    "words,written",
    [
        ("a_b", "a_b"),
        (" errors in_errors=", " errors in_errors="),
        (".oper_status", ".oper_status"),
        ("1_2_Z", "1_2_Z"),
        ("_", "\\_"),
        ("_a", "\\_a"),
        ("a_", "a\\_"),
        ("a _b", "a \\_b"),
        ("a_ b", "a\\_ b"),
        ("a__b", "a\\_\\_b"),
        ("._a", ".\\_a"),
        ("a_.", "a\\_."),
        ("\u00e9_b", "\u00e9\\_b"),
        ("a_\u00e9", "a\\_\u00e9"),
        ("a\n_b", "a \\_b"),
        ("&_b", "&amp;\\_b"),
    ],
)
def test_an_underscore_in_ncvs_words_gets_a_backslash_unless_a_letter_or_a_digit_is_on_each_side(
    words, written
):
    """Between two ASCII letters or digits an underscore cannot open or close emphasis, so
    `oper_status` stays as it is. Anywhere else it can, also where ncv's words end at a code span."""
    assert ncv_report._escape(words) == written


def test_a_pipe_gets_a_backslash_only_inside_a_table_cell():
    finding = Finding("V_OPER", "a|b", (Words("p"),), None, None, (Words("w"),), "look")
    note = NotChecked(devices=("a|b",), config=(), interfaces=())
    _, markdown = ncv_report.report_texts("a|b", [finding], note)
    lines = markdown.split("\n")
    assert lines[0] == "# Change validation — `a|b`"
    assert "| `V_OPER` | `a\\|b` | p | w |" in lines
    assert "  - `a|b`" in lines


# Writing the pair. write_report builds both texts first with report_texts, writes each to a
# temporary file beside its report, reads the previous report.md, and renames report.md and then
# report.json into place. When the second rename fails with a file error, it puts the previous
# report.md back, or removes the new one when there was none, before that error is raised.
FINDING = Finding(
    "V_OPER",
    "R1",
    (Words("interface."), ETH, Words(".oper_status")),
    "up",
    "down",
    (ETH, Words(" is "), "down"),
    "look",
)
OLD = {"report.json": b'{"old": true}\n', "report.md": b"# old\n"}


def _old_pair(folder):
    folder.mkdir()
    for name, content in OLD.items():
        (folder / name).write_bytes(content)
    return folder


def _files(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def _written(text):
    """What a text file opened with encoding="utf-8" holds on this platform's disk."""
    return text.replace("\n", os.linesep).encode("utf-8")


def test_each_report_holds_its_text_with_this_platforms_line_ends(tmp_path):
    report_json, report_md = ncv_report.report_texts("demo", [FINDING], SOME)
    assert json.loads(report_json)["finding_count"] == 1
    assert report_md.startswith("# Change validation") and report_md.endswith("._\n")
    write_report(tmp_path, "demo", [FINDING], SOME)
    assert _files(tmp_path) == {"report.json": _written(report_json), "report.md": _written(report_md)}


@pytest.mark.parametrize("failing", ["report.json", "report.md"])
def test_a_write_that_fails_leaves_the_previous_pair_as_it_was_and_no_temporary_file(
    tmp_path, monkeypatch, failing
):
    """The disk fills half way through one temporary file, so that file is there and cut short."""
    out = _old_pair(tmp_path / "out")
    real = ncv_report._write_new

    def full_disk(path, text):
        if path.name != f"{failing}.tmp":
            return real(path, text)
        real(path, text[: len(text) // 2])
        raise OSError("no space left on device")

    monkeypatch.setattr(ncv_report, "_write_new", full_disk)
    with pytest.raises(OSError, match="no space left"):
        write_report(out, "demo", [FINDING], SOME)
    assert _files(out) == OLD


@pytest.mark.parametrize("failing", ["report.json.tmp", "report.md.tmp"])
def test_a_temporary_file_that_cannot_be_made_leaves_the_previous_pair_as_it_was(
    tmp_path, monkeypatch, failing
):
    out = _old_pair(tmp_path / "out")
    real = Path.open

    def refused(self, *args, **kwargs):
        if self.name == failing:
            raise PermissionError("the report directory takes no new file")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", refused)
    with pytest.raises(PermissionError, match="takes no new file"):
        write_report(out, "demo", [FINDING], SOME)
    monkeypatch.undo()
    assert _files(out) == OLD


def test_a_run_stopped_by_something_other_than_a_file_error_leaves_no_temporary_file(tmp_path, monkeypatch):
    """Ctrl-C between the writes and the renames: both temporary files are there and are removed."""
    out = _old_pair(tmp_path / "out")

    def interrupted(source, target):
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", interrupted)
    with pytest.raises(KeyboardInterrupt):
        write_report(out, "demo", [FINDING], SOME)
    assert _files(out) == OLD


def test_a_failure_while_building_the_texts_writes_nothing(tmp_path, monkeypatch):
    out = _old_pair(tmp_path / "out")

    def broken(not_checked):
        raise RuntimeError("cannot build the section")

    monkeypatch.setattr(ncv_report, "_not_checked_markdown", broken)
    with pytest.raises(RuntimeError, match="cannot build"):
        write_report(out, "demo", [FINDING], SOME)
    assert _files(out) == OLD
    with pytest.raises(RuntimeError, match="cannot build"):
        write_report(tmp_path / "new" / "reports", "demo", [FINDING], SOME)
    assert not (tmp_path / "new").exists()  # the texts are built before the directory is made


def test_a_directory_named_report_md_stops_the_run_before_report_json_changes(tmp_path, root, capsys):
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.json").write_bytes(OLD["report.json"])
    (out / "report.md").mkdir()
    pair = [str(root / "fixtures" / "pre"), str(root / "fixtures" / "post")]
    code = main(["diff", *pair, "--intent", str(root / "intents" / "demo.yaml"), "--report", str(out)])
    assert code == 2
    assert capsys.readouterr().err.startswith("ncv: error: ")
    assert sorted(path.name for path in out.iterdir()) == ["report.json", "report.md"]
    assert (out / "report.json").read_bytes() == OLD["report.json"]


def _second_rename_refused(monkeypatch, error=PermissionError):
    """os.replace refuses report.json, as when another program holds it open, and works for every
    other target. Returns the list of targets it was asked for."""
    real, asked = os.replace, []

    def refused(source, target):
        asked.append(Path(target).name)
        if Path(target).name == "report.json":
            raise error("report.json is open in another program")
        return real(source, target)

    monkeypatch.setattr(os, "replace", refused)
    return asked


def test_when_the_second_rename_fails_the_previous_report_md_is_put_back(tmp_path, monkeypatch):
    """The pair is the previous one again, byte for byte, the rename's own error is the one raised,
    and no temporary file is left."""
    out = _old_pair(tmp_path / "out")
    asked = _second_rename_refused(monkeypatch)
    with pytest.raises(PermissionError, match="open in another program"):
        write_report(out, "demo", [FINDING], SOME)
    assert _files(out) == OLD
    assert asked == ["report.md", "report.json", "report.md"]  # the put-back is a rename too


def test_when_the_second_rename_fails_with_no_previous_report_md_the_new_one_is_removed(
    tmp_path, monkeypatch
):
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.json").write_bytes(OLD["report.json"])
    _second_rename_refused(monkeypatch)
    with pytest.raises(PermissionError, match="open in another program"):
        write_report(out, "demo", [FINDING], SOME)
    assert _files(out) == {"report.json": OLD["report.json"]}


def _tree(folder):
    """Each entry of a folder: a file's bytes, or a directory's own entries."""
    return {path.name: _tree(path) if path.is_dir() else path.read_bytes() for path in folder.iterdir()}


@pytest.mark.parametrize("previous", [True, False])
def test_a_directory_named_report_json_fails_the_second_rename_and_report_md_goes_back(tmp_path, previous):
    """A real failure, no mock: no platform renames a file over a directory that holds a file.
    report.md is the previous one again, or is gone when there was none, and the directory and
    its file are as they were."""
    out = tmp_path / "out"
    (out / "report.json").mkdir(parents=True)
    (out / "report.json" / "kept.txt").write_bytes(b"kept\n")
    if previous:
        (out / "report.md").write_bytes(OLD["report.md"])
    with pytest.raises(OSError):
        write_report(out, "demo", [FINDING], SOME)
    before = {"report.json": {"kept.txt": b"kept\n"}}
    assert _tree(out) == ({**before, "report.md": OLD["report.md"]} if previous else before)


def test_when_the_put_back_fails_too_the_new_report_md_stays_and_the_renames_error_is_raised(
    tmp_path, monkeypatch
):
    """The one mixed pair a run that ends with an error can still leave, as the README says.
    Neither file is empty or cut short, and no temporary file is left."""
    out = _old_pair(tmp_path / "out")
    _second_rename_refused(monkeypatch)

    def full_disk(md_path, md_temp, previous):
        raise OSError("disk full")

    monkeypatch.setattr(ncv_report, "_put_back", full_disk)
    with pytest.raises(PermissionError, match="open in another program"):
        write_report(out, "demo", [FINDING], SOME)
    _, report_md = ncv_report.report_texts("demo", [FINDING], SOME)
    assert _files(out) == {"report.json": OLD["report.json"], "report.md": _written(report_md)}


@pytest.mark.parametrize(
    "error", [pytest.param(KeyboardInterrupt, id="Ctrl-C"), pytest.param(RuntimeError, id="another error")]
)
def test_an_error_at_the_second_rename_that_is_not_a_file_error_is_not_put_back(tmp_path, monkeypatch, error):
    """Only a file error is put back. Ctrl-C can come just after the rename has returned, and a
    put-back then would leave the previous report.md beside the new report.json. So an interrupt,
    like any error that is not an OSError, leaves the new report.md beside the previous
    report.json, and no temporary file."""
    out = _old_pair(tmp_path / "out")
    asked = _second_rename_refused(monkeypatch, error=error)
    with pytest.raises(error):
        write_report(out, "demo", [FINDING], SOME)
    _, report_md = ncv_report.report_texts("demo", [FINDING], SOME)
    assert _files(out) == {"report.json": OLD["report.json"], "report.md": _written(report_md)}
    assert asked == ["report.md", "report.json"]


def test_a_previous_report_md_that_cannot_be_read_stops_the_run_before_either_rename(tmp_path, monkeypatch):
    """A report the run cannot read is one it could not put back, so nothing is renamed."""
    out = _old_pair(tmp_path / "out")
    real_read, asked = Path.read_bytes, []

    def unreadable(self):
        if self.name == "report.md":
            raise PermissionError("report.md cannot be read")
        return real_read(self)

    monkeypatch.setattr(Path, "read_bytes", unreadable)
    monkeypatch.setattr(os, "replace", lambda source, target: asked.append(target))
    with pytest.raises(PermissionError, match="cannot be read"):
        write_report(out, "demo", [FINDING], SOME)
    monkeypatch.undo()
    assert asked == []
    assert _files(out) == OLD


def test_the_put_back_replaces_a_temporary_file_that_is_there_and_never_appends_to_it(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    md_path, md_temp = out / "report.md", out / "report.md.tmp"
    md_path.write_bytes(b"# new\n")
    md_temp.write_bytes(b"left by a killed run\n")
    ncv_report._put_back(md_path, md_temp, OLD["report.md"])
    assert _files(out) == {"report.md": OLD["report.md"]}
    ncv_report._put_back(md_path, md_temp, None)
    assert _files(out) == {}


def test_a_temporary_file_a_killed_run_left_does_not_stop_the_next_run(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.md.tmp").write_bytes(b"left by a killed run\n" * 100)
    (out / "report.json.tmp").write_bytes(b"{")
    write_report(out, "demo", [FINDING], SOME)
    report_json, report_md = ncv_report.report_texts("demo", [FINDING], SOME)
    assert _files(out) == {"report.json": _written(report_json), "report.md": _written(report_md)}


def test_a_temporary_name_taken_again_before_the_write_stops_the_run(tmp_path, monkeypatch):
    """The file is made new, never opened over what is there: if the name is taken again between
    the removal and the write, the run stops and the previous pair stays."""
    out = _old_pair(tmp_path / "out")
    (out / "report.json.tmp").write_bytes(b"taken")
    real, skipped = Path.unlink, []

    def too_late(self, *args, **kwargs):
        if self.name == "report.json.tmp" and not skipped:
            skipped.append(self)  # as if the name were taken again right after this removal
            return None
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", too_late)
    with pytest.raises(FileExistsError):
        write_report(out, "demo", [FINDING], SOME)
    assert _files(out) == OLD


def test_a_first_run_makes_the_directory_and_writes_both_reports(tmp_path):
    out = tmp_path / "new" / "reports"
    assert write_report(out, "demo", [FINDING], SOME) == out / "report.json"
    assert sorted(path.name for path in out.iterdir()) == ["report.json", "report.md"]


def _link(link, target):
    """A symbolic link, or a skip where this account may not make one, as on most Windows setups."""
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot make a symbolic link here")


@pytest.mark.parametrize("name", ["report.json.tmp", "report.md.tmp"])
def test_a_symbolic_link_under_a_temporary_name_is_removed_and_never_written_through(tmp_path, name):
    out = _old_pair(tmp_path / "out")
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_bytes(b"not a report\n")
    _link(out / name, elsewhere)
    write_report(out, "demo", [FINDING], SOME)
    report_json, report_md = ncv_report.report_texts("demo", [FINDING], SOME)
    assert elsewhere.read_bytes() == b"not a report\n"
    assert [path.name for path in out.iterdir() if path.is_symlink()] == []
    assert _files(out) == {"report.json": _written(report_json), "report.md": _written(report_md)}


def test_a_put_back_report_md_that_was_a_symbolic_link_is_a_plain_file_and_its_target_is_left(tmp_path):
    """The previous bytes are read through the link and come back as a plain file, renamed into
    place, so the put-back never writes through the link."""
    out = tmp_path / "out"
    (out / "report.json").mkdir(parents=True)
    (out / "report.json" / "kept.txt").write_bytes(b"kept\n")
    kept = tmp_path / "kept-report.md"
    kept.write_bytes(OLD["report.md"])
    _link(out / "report.md", kept)
    with pytest.raises(OSError):
        write_report(out, "demo", [FINDING], SOME)
    assert not (out / "report.md").is_symlink()
    assert _tree(out) == {"report.json": {"kept.txt": b"kept\n"}, "report.md": OLD["report.md"]}
    assert kept.read_bytes() == OLD["report.md"]


def test_a_report_md_that_links_to_a_file_that_is_not_there_counts_as_none_and_is_not_put_back(tmp_path):
    """Reading through the link finds no file, so there are no bytes to put back. The new report.md
    is removed, and the link, which the first rename replaced, does not come back."""
    out = tmp_path / "out"
    (out / "report.json").mkdir(parents=True)
    (out / "report.json" / "kept.txt").write_bytes(b"kept\n")
    _link(out / "report.md", tmp_path / "not-there.md")
    with pytest.raises(OSError):
        write_report(out, "demo", [FINDING], SOME)
    assert _tree(out) == {"report.json": {"kept.txt": b"kept\n"}}
    assert not (tmp_path / "not-there.md").exists()


@pytest.mark.parametrize("name", ["report.json", "report.md"])
def test_a_report_that_is_a_symbolic_link_becomes_a_plain_file_and_its_target_is_left(tmp_path, name):
    out = tmp_path / "out"
    out.mkdir()
    kept = tmp_path / f"kept-{name}"
    kept.write_bytes(OLD[name])
    _link(out / name, kept)
    write_report(out, "demo", [FINDING], SOME)
    report_json, report_md = ncv_report.report_texts("demo", [FINDING], SOME)
    assert kept.read_bytes() == OLD[name]
    assert [path.name for path in out.iterdir() if path.is_symlink()] == []
    assert _files(out) == {"report.json": _written(report_json), "report.md": _written(report_md)}
