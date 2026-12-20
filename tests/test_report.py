"""Reports keep JSON evidence verbatim and neutralise Markdown injection."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from ncv import __version__
from ncv import report as ncv_report
from ncv.cli import main
from ncv.policy import Finding
from ncv.report import REPORT_VERSION, write_report
from ncv.unchecked import (
    ConfigChange,
    ConfigNotCompared,
    InterfaceChanges,
    InterfacesNotCompared,
    NotChecked,
    StatusChange,
    Unreported,
)

NO_STATUS, NO_RECORD = Unreported.NO_STATUS, Unreported.NO_RECORD
NOTHING = NotChecked(devices=(), config=(), interfaces=())
HEADING = "Not checked by this intent (not findings, and not a complete list):"
UNLISTED = "- Devices in the snapshots that the intent does not list:"
UNNAMED = "- Config lines on the intent's devices that differ between the snapshots and that no rule names:"
STATUS = (
    "- Interfaces on the intent's devices whose status differs between the snapshots"
    " and that no status rule names:"
)
NOT_COMPARED = "not compared (its interfaces are not in both snapshots)"
ETH = "Ethernet0/3"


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
    assert section[3:] == [UNNAMED, f"  - R1: {shown}", f"{STATUS} none"]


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
    finding = Finding("V_ADJ", "R1", "ospf", None, None, "down", "look")
    write_report(tmp_path, "demo", [finding], SOME)
    md = (tmp_path / "report.md").read_text(encoding="utf-8").split("\n")
    table_end = max(n for n, line in enumerate(md) if line.startswith("| "))
    assert md[table_end + 1 : table_end + 3] == ["", HEADING]
    assert md[-2].startswith("_ncv ") and md[-3] == ""


INJECTING_NAMES = [
    pytest.param("r|1", "r\\|1", id="pipe"),
    pytest.param("r`1", "r\\`1", id="backtick"),
    pytest.param("r1\n- R9", "r1 - R9", id="newline"),
    pytest.param("r1\r\n## R9", "r1  \\#\\# R9", id="carriage return"),
    pytest.param("[x](http://e.test)", "\\[x\\](http://e.test)", id="link"),
    pytest.param("<b>r1</b>", "&lt;b&gt;r1&lt;/b&gt;", id="html"),
]

BLOCK_OPENING_NAMES = [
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
]


@pytest.mark.parametrize("name,shown", INJECTING_NAMES)
def test_a_device_name_cannot_inject_markdown_in_any_list(tmp_path, name, shown):
    """The same hostile name as an unlisted device, as an intent device with counts or with a
    status change, and as an intent device that was not compared: each stays the one sub-bullet
    under its line."""
    hostile = NotChecked(
        devices=(name,),
        config=(ConfigChange(name, 1, 2), ConfigNotCompared(name)),
        interfaces=(InterfaceChanges(name, (StatusChange(ETH, "up", "down"),)), InterfacesNotCompared(name)),
    )
    assert _section(tmp_path, hostile)[2:] == [
        f"{UNLISTED} 1",
        f"  - {shown}",
        UNNAMED,
        f"  - {shown}: 1 added, 2 removed",
        f"  - {shown}: not compared (its running-config is not in both snapshots)",
        STATUS,
        f"  - {shown}: 1",
        f"    - {ETH}: was up, is down",
        f"  - {shown}: {NOT_COMPARED}",
    ]


@pytest.mark.parametrize("name,shown", BLOCK_OPENING_NAMES)
def test_a_device_name_cannot_open_a_block_of_its_own_in_any_list(tmp_path, name, shown):
    """Opening a list item, such a name would be a nested list, a rule, a code fence, or a code
    block, and the device, or its counts, would not read as one sub-bullet. This file
    cannot render Markdown, so it holds the escaped text: a backslash before the marker, and
    no spaces around the name."""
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
        f"    - {ETH}: was up, is down",
    ]


@pytest.mark.parametrize("name", ["10.0.0.1", "1.5", "2001:db8::1", "R-1", "a - b", "r1.example"])
def test_a_plain_device_name_is_written_as_it_is(tmp_path, name):
    """An address or a dotted or hyphenated name opens no block, so it gets no backslash."""
    section = _section(
        tmp_path, NotChecked(devices=(name,), config=(ConfigChange(name, 1, 2),), interfaces=())
    )
    assert (section[3], section[5]) == (f"  - {name}", f"  - {name}: 1 added, 2 removed")


@pytest.mark.parametrize(
    "char",
    ["\x00", "\x07", "\t", "\x0b", "\x0c", "\x1b", "\x7f", "\x85", "\u2028", "\u2029"],
    ids=["nul", "bell", "tab", "vt", "ff", "esc", "del", "nel", "line-sep", "para-sep"],
)
def test_control_characters_and_unicode_line_separators_become_spaces(tmp_path, char):
    section = _section(tmp_path, NotChecked(devices=(f"r{char}1",), config=(), interfaces=()))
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
    section = _section(tmp_path, NotChecked(devices=(f"r{char}1",), config=(), interfaces=()))
    assert section[3] == "  - r 1"


def test_a_lone_surrogate_in_a_device_name_becomes_a_space_and_the_report_is_written(tmp_path):
    """JSON can hold a lone surrogate (`"\\ud800"`) and UTF-8 cannot write one. Before the names
    reached report.md this could not stop a report; left alone it would end `ncv diff` with exit 2
    and an empty report.md beside a new report.json."""
    name = "r\ud8001"
    section = _section(
        tmp_path, NotChecked(devices=(name,), config=(ConfigNotCompared(name),), interfaces=())
    )
    assert section[3] == "  - r 1"
    assert section[5] == "  - r 1: not compared (its running-config is not in both snapshots)"
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"] == {"devices": [name], "config_lines": {name: None}, "interface_status": {}}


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
    section = _section(
        tmp_path, NotChecked(devices=(name,), config=(ConfigNotCompared(name),), interfaces=())
    )
    assert section[2:] == [
        f"{UNLISTED} 1",
        f"  - {shown}",
        UNNAMED,
        f"  - {shown}: not compared (its running-config is not in both snapshots)",
        f"{STATUS} none",
    ]


def test_an_intent_device_named_none_is_listed_under_the_config_line(tmp_path):
    section = _section(tmp_path, NotChecked(devices=(), config=(ConfigNotCompared("none"),), interfaces=()))
    assert section[2:] == [
        f"{UNLISTED} none",
        UNNAMED,
        "  - none: not compared (its running-config is not in both snapshots)",
        f"{STATUS} none",
    ]


def test_more_than_twenty_unlisted_devices_list_twenty_and_point_at_the_json(tmp_path):
    names = tuple(f"S{n:02}" for n in range(23))
    section = _section(tmp_path, NotChecked(devices=names, config=(), interfaces=()))
    assert section[2] == f"{UNLISTED} 23"
    assert section[3:23] == [f"  - S{n:02}" for n in range(20)]
    assert section[23:] == ["  - and 3 more (all in report.json)", f"{UNNAMED} none", f"{STATUS} none"]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"]["devices"] == list(names)


def test_exactly_twenty_unlisted_devices_are_all_listed(tmp_path):
    names = tuple(f"S{n:02}" for n in range(20))
    section = _section(tmp_path, NotChecked(devices=names, config=(), interfaces=()))
    assert section[3:] == [*(f"  - {name}" for name in names), f"{UNNAMED} none", f"{STATUS} none"]


# Interfaces whose status differs and that no status rule names. As above, the intent's order is
# not the sorted one.
ALL = NotChecked(
    devices=("R2",),
    config=(ConfigChange("R4", 1, 0), ConfigNotCompared("R3"), ConfigChange("R1", 0, 0)),
    interfaces=(
        InterfaceChanges(
            "R4",
            (
                StatusChange(ETH, "up", "down"),
                StatusChange("Ethernet0/9", NO_STATUS, "down"),
                StatusChange("Loopback5", NO_RECORD, "up"),
                StatusChange("Tunnel0", "up", NO_RECORD),
            ),
        ),
        InterfacesNotCompared("R3"),
        InterfaceChanges("R1", ()),
    ),
)


def test_the_json_gives_each_intent_devices_status_changes_in_the_order_of_the_config_counts(tmp_path):
    """`{}` is a device compared with nothing to list, and null a device not compared. Each
    interface has the same four keys: the status text, or null when there is none, and whether
    each snapshot holds a record of it."""
    not_checked = json.loads(write_report(tmp_path, "demo", [], ALL).read_text())["not_checked"]
    assert list(not_checked) == ["devices", "config_lines", "interface_status"]
    assert not_checked["interface_status"] == {
        "R4": {
            ETH: {"before": "up", "after": "down", "in_pre": True, "in_post": True},
            "Ethernet0/9": {"before": None, "after": "down", "in_pre": True, "in_post": True},
            "Loopback5": {"before": None, "after": "up", "in_pre": False, "in_post": True},
            "Tunnel0": {"before": "up", "after": None, "in_pre": True, "in_post": False},
        },
        "R3": None,
        "R1": {},
    }
    assert list(not_checked["interface_status"]) == list(not_checked["config_lines"]) == ["R4", "R3", "R1"]
    for record in not_checked["interface_status"]["R4"].values():
        assert list(record) == ["before", "after", "in_pre", "in_post"]


def test_the_markdown_lists_the_three_notes_in_order_and_each_device_in_intent_order(tmp_path):
    """A device compared with nothing to list has no line. One not compared says so."""
    assert _section(tmp_path, ALL) == [
        HEADING,
        "",
        f"{UNLISTED} 1",
        "  - R2",
        UNNAMED,
        "  - R4: 1 added, 0 removed",
        "  - R3: not compared (its running-config is not in both snapshots)",
        STATUS,
        "  - R4: 4",
        f"    - {ETH}: was up, is down",
        "    - Ethernet0/9: was not reported, is down",
        "    - Loopback5: was not in the pre snapshot, is up",
        "    - Tunnel0: was up, is not in the post snapshot",
        f"  - R3: {NOT_COMPARED}",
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
        pytest.param("up", "down", "was up, is down", id="two statuses"),
        pytest.param(NO_STATUS, "up", "was not reported, is up", id="no status before"),
        pytest.param(NO_RECORD, "up", "was not in the pre snapshot, is up", id="no record before"),
        pytest.param("down", NO_STATUS, "was down, is not reported", id="no status after"),
        pytest.param("down", NO_RECORD, "was down, is not in the post snapshot", id="no record after"),
    ],
)
def test_each_side_reads_as_its_status_or_says_what_is_missing(tmp_path, before, after, shown):
    assert _status_lines(tmp_path, StatusChange(ETH, before, after)) == ["  - R1: 1", f"    - {ETH}: {shown}"]


def test_twenty_one_interfaces_list_twenty_and_point_at_the_json_with_the_full_count(tmp_path):
    names = [f"Ethernet0/{n:02}" for n in range(21)]
    lines = _status_lines(tmp_path, *(StatusChange(name, "up", "down") for name in names))
    assert lines == [
        "  - R1: 21",
        *(f"    - {name}: was up, is down" for name in names[:20]),
        "    - and 1 more (all in report.json)",
    ]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert list(payload["not_checked"]["interface_status"]["R1"]) == names


def test_exactly_twenty_interfaces_are_all_listed(tmp_path):
    names = [f"Ethernet0/{n:02}" for n in range(20)]
    lines = _status_lines(tmp_path, *(StatusChange(name, "up", "down") for name in names))
    assert lines == ["  - R1: 20", *(f"    - {name}: was up, is down" for name in names)]


@pytest.mark.parametrize("name,shown", [*INJECTING_NAMES, *BLOCK_OPENING_NAMES])
def test_an_interface_name_cannot_inject_markdown_or_open_a_block_of_its_own(tmp_path, name, shown):
    """The device names' two tables, used as an interface name. It goes through the same escape,
    and opens its own list item under the device's."""
    assert _status_lines(tmp_path, StatusChange(name, "up", "down")) == [
        "  - R1: 1",
        f"    - {shown}: was up, is down",
    ]


@pytest.mark.parametrize(
    "status,shown",
    [
        pytest.param("u|p", "u\\|p", id="pipe"),
        pytest.param("u`p", "u\\`p", id="backtick"),
        pytest.param("up\n- R9", "up - R9", id="newline"),
        pytest.param("up\r\n## R9", "up  \\#\\# R9", id="carriage return"),
        pytest.param("[x](http://e.test)", "\\[x\\](http://e.test)", id="link"),
        pytest.param("<b>up</b>", "&lt;b&gt;up&lt;/b&gt;", id="html"),
        pytest.param("- R9", "- R9", id="list item"),
        pytest.param("1. R9", "1. R9", id="ordered list item"),
        pytest.param("    up\t", "up", id="spaces around"),
        pytest.param(
            "up\nx\n    - Fake0: was up, is down", "up x     - Fake0: was up, is down", id="fake item"
        ),
    ],
)
def test_a_status_stays_inside_its_interfaces_list_item(tmp_path, status, shown):
    """A status never opens a line, so it only needs the escape that keeps it to one line. A
    marker in it is plain text after `was` or `is`."""
    assert _status_lines(
        tmp_path, StatusChange(ETH, status, "down"), StatusChange("Tunnel0", "up", status)
    ) == [
        "  - R1: 2",
        f"    - {ETH}: was {shown}, is down",
        f"    - Tunnel0: was up, is {shown}",
    ]


@pytest.mark.parametrize("status", ["\u200b", "\u202e\u2066", "\x00", " \t "])
def test_a_status_with_nothing_visible_reads_blank(tmp_path, status):
    """Without a word there the line would read `was , is down`."""
    assert _status_lines(tmp_path, StatusChange(ETH, status, "down")) == [
        "  - R1: 1",
        f"    - {ETH}: was (blank), is down",
    ]


@pytest.mark.parametrize(
    "name,shown",
    [pytest.param("none", "none", id="named none"), pytest.param("", "(blank name)", id="empty")],
)
def test_an_intent_device_named_none_or_with_no_name_is_listed_under_the_interface_line(
    tmp_path, name, shown
):
    """The heading's `none` comes from the list being empty, so a device whose name reads as
    none, or as nothing, still has its line."""
    section = _section(tmp_path, NotChecked(devices=(), config=(), interfaces=(InterfacesNotCompared(name),)))
    assert section[-2:] == [STATUS, f"  - {shown}: {NOT_COMPARED}"]


def test_a_status_that_reads_not_reported_is_text_in_the_json_and_a_missing_one_is_null(tmp_path):
    """The Markdown cannot keep the two apart. report.json holds the exact values."""
    lines = _status_lines(tmp_path, StatusChange(ETH, "not reported", NO_STATUS))
    assert lines == ["  - R1: 1", f"    - {ETH}: was not reported, is not reported"]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"]["interface_status"]["R1"][ETH] == {
        "before": "not reported",
        "after": None,
        "in_pre": True,
        "in_post": True,
    }


def test_a_lone_surrogate_in_an_interface_name_or_a_status_becomes_a_space_and_the_report_is_written(
    tmp_path,
):
    name, status = "Eth\ud8000/3", "u\udc00p"
    assert _status_lines(tmp_path, StatusChange(name, status, "down")) == [
        "  - R1: 1",
        "    - Eth 0/3: was u p, is down",
    ]
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert payload["not_checked"]["interface_status"] == {
        "R1": {name: {"before": status, "after": "down", "in_pre": True, "in_post": True}}
    }


SECTION_LINE = re.compile(
    r"Not checked by this intent \(not findings, and not a complete list\):"
    r"|"
    r"- Devices in the snapshots that the intent does not list: (none|\d+)"
    r"|"
    r"- Config lines on the intent's devices that differ between the snapshots"
    r" and that no rule names:( none)?"
    r"|"
    r"- Interfaces on the intent's devices whose status differs between the snapshots"
    r" and that no status rule names:( none)?"
    r"|"
    r"  - [^\n]*"
    r"|"
    r"    - [^\n]*"
)


def test_every_line_of_the_section_has_one_of_the_fixed_shapes(tmp_path):
    many = NotChecked(
        devices=(),
        config=(),
        interfaces=(InterfaceChanges("R1", tuple(StatusChange(f"E{n}", "up", "down") for n in range(21))),),
    )
    for not_checked in (NOTHING, SOME, ALL, many):
        for line in _section(tmp_path, not_checked):
            assert line == "" or SECTION_LINE.fullmatch(line), line


# Writing the pair. write_report builds both texts first with report_texts, writes each to a
# temporary file beside its report, and renames report.md and then report.json into place.
FINDING = Finding(
    "V_OPER", "R1", "interface.Ethernet0/3.oper_status", "up", "down", "Ethernet0/3 is down", "look"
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
    """What Path.write_text(text, encoding="utf-8") puts on disk on this platform."""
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
    out = _old_pair(tmp_path / "out")
    real = Path.write_text

    def full_disk(self, *args, **kwargs):
        if self.name.startswith(failing):
            raise OSError("no space left on device")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", full_disk)
    with pytest.raises(OSError, match="no space left"):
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


def test_when_the_second_rename_fails_the_new_report_md_sits_beside_the_old_report_json(
    tmp_path, monkeypatch
):
    """The one mixed pair a failed run can leave, as the README says. Neither file is empty or cut
    short, and no temporary file is left."""
    out = _old_pair(tmp_path / "out")
    real = os.replace

    def refused(source, target):
        if Path(target).name == "report.json":
            raise PermissionError("report.json is open in another program")
        return real(source, target)

    monkeypatch.setattr(os, "replace", refused)
    with pytest.raises(PermissionError):
        write_report(out, "demo", [FINDING], SOME)
    _, report_md = ncv_report.report_texts("demo", [FINDING], SOME)
    assert _files(out) == {"report.json": OLD["report.json"], "report.md": _written(report_md)}


def test_a_temporary_file_a_killed_run_left_does_not_stop_the_next_run(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.md.tmp").write_bytes(b"left by a killed run\n" * 100)
    (out / "report.json.tmp").write_bytes(b"{")
    write_report(out, "demo", [FINDING], SOME)
    report_json, report_md = ncv_report.report_texts("demo", [FINDING], SOME)
    assert _files(out) == {"report.json": _written(report_json), "report.md": _written(report_md)}


def test_a_first_run_makes_the_directory_and_writes_both_reports(tmp_path):
    out = tmp_path / "new" / "reports"
    assert write_report(out, "demo", [FINDING], SOME) == out / "report.json"
    assert sorted(path.name for path in out.iterdir()) == ["report.json", "report.md"]
