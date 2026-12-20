"""report.md as a Markdown renderer reads it, with hostile text in every place a report quotes it.

Each report is parsed with markdown-it-py: CommonMark, with tables and strikethrough turned on. The
tests read the token stream, not the HTML. They check that captured text cannot change the shape of
the report: the title is its one heading, the findings table has one row per finding with four
cells, the "Not checked" section has three top-level items and one nested item per device and per
interface, and no captured text becomes a heading, a code block, HTML, a link, emphasis,
strikethrough, or an ordered list. The text a reader sees in each item and cell is the captured
text, with control characters as spaces.

Autolinks are out of these tests. CommonMark links only an address in angle brackets, and ncv
escapes those. GitHub's renderer also links a bare `www.` or `http://` address; the README says so.
"""

from __future__ import annotations

import os
import unicodedata
from typing import Any

import pytest

from ncv import __version__
from ncv.intent import Intent, InterfaceRule
from ncv.policy import Finding, evaluate
from ncv.report import REPORT_VERSION, report_texts
from ncv.unchecked import (
    ConfigChange,
    ConfigNotCompared,
    InterfaceChanges,
    InterfacesNotCompared,
    Missing,
    NotChecked,
    StatusChange,
    Unreported,
    not_checked,
)

try:
    from markdown_it import MarkdownIt
except ImportError:
    if os.environ.get("CI"):  # CI installs .[dev], so a missing parser there is a failure
        raise
    pytest.skip("markdown-it-py is not installed: pip install -e '.[dev]'", allow_module_level=True)

PARSER = MarkdownIt("commonmark").enable(["table", "strikethrough"])

# Block tokens a report may hold. Anything else, a fence, a code block, an HTML block, a rule, a
# quote, or an ordered list, would come from captured text.
BLOCKS = {
    "heading_open",
    "heading_close",
    "paragraph_open",
    "paragraph_close",
    "inline",
    "table_open",
    "table_close",
    "thead_open",
    "thead_close",
    "tbody_open",
    "tbody_close",
    "tr_open",
    "tr_close",
    "th_open",
    "th_close",
    "td_open",
    "td_close",
    "bullet_list_open",
    "bullet_list_close",
    "list_item_open",
    "list_item_close",
}
FINDINGS_LINE = "Findings: **{}**"
FOOTER = f"_ncv {__version__}, report format {REPORT_VERSION}._"

HOSTILE = [
    "~x~",
    "~~~",
    "```",
    "# h",
    "#h",
    "- x",
    "+ x",
    "* x",
    "1. x",
    "1) x",
    "123456789. x",
    "> q",
    "<b>x</b>",
    "<!-- c -->",
    "<http://e.test>",
    "[x](y)",
    "![i](j)",
    "[x]: y",
    "*x*",
    "_x_",
    "**x**",
    "`x`",
    "    x",
    "x\n\n# y",
    "x\r\n- y",
    "|a|b|",
    "***",
    "===",
    "---",
    "\\",
    "x\\",
    "&amp;",
    "&#x41;",
    "a&b",
    'a"b',
    "http://e.test",
    "www.example.com",
    "a@b.test",
    "\u202eevil",
    "a\u2028b",
    "x\ty",
    "\x00",
    "",
    " ",
    "none",
    "(blank name)",
    "and 3 more (all in report.json)",
    "\u00e9",
    "\u200b",
    "Eth\ud800",
    "x  ",
    "~~x~~",
    "O'Brien",
    "'a' \"b\"",
]
TEXTS = HOSTILE

# More texts, tried in every place at once, twenty to a report, in the last test of this file:
# text that reads like an HTML entity, pipes and backslashes as a table cell holds them, text that
# is only spaces, rows and underlines that would make a table or a heading of the line above, and
# text that reads like a line of the report.
MORE = [
    "&#35;",
    "&lt;",
    "&gt;",
    "&",
    "&#",
    "&x;",
    "&copy;",
    "&nbsp;",
    "&quot;",
    "&#x27;",
    "&#39;",
    "&amp;amp;",
    "&lt;b&gt;",
    "AT&T",
    "\\|",
    "|",
    "||",
    "a|b",
    "\\\\|",
    "x\\|y",
    "| a | b |",
    "|---|---|",
    ":---:",
    "---|---",
    "a | b\n--- | ---\nc | d",
    "\\\\",
    "\\\\\\",
    "x\\\\",
    "x\\ ",
    "\\ x",
    "\\\n",
    "\\*x\\*",
    "\\_",
    "\\`",
    "\\~~x~~",
    "~~x~~\\",
    "   ",
    "\t",
    "\n",
    "\r\n",
    "\u00a0",
    "x\u00a0",
    "\u00a0- x",
    "\u2003x",
    "\u3000",
    "\t- x",
    "x\n===",
    "x\n---",
    "=",
    "-",
    "+",
    "*",
    "_",
    "~",
    "~~",
    "~~~~",
    "a~b",
    "x~~y~~z",
    "H~2~O",
    "|~~x~~|",
    "__x__",
    "***x***",
    "``x``",
    "~~~py",
    "######",
    "#\tx",
    "1.",
    "1)",
    "0.",
    "01. x",
    "1234567890. x",
    "- [ ] task",
    "[x][y]",
    "[^1]",
    "[x](javascript:alert(1))",
    "<javascript:alert(1)>",
    "<mailto:a@b.test>",
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "</td>",
    "<br>",
    "<![CDATA[x]]>",
    "<details>",
    ">",
    "> > x",
    "* * *",
    "- - -",
    "_ _ _",
    "\x1b[31mred\x1b[0m",
    "\ufeff",
    "\u2066x\u2069",
    "e\u0301",
    "\ud83d\ude00",
    "x" * 3000,
    "R1: not compared (its running-config is in neither snapshot)",
    "x: was up, is down (a rule checks its counters, not its status)",
    "R3: 0 (2 with no status in either snapshot could not be compared)",
    "none: 0",
]


def _spaced(text: str) -> str:
    """Captured text with control and format characters, lone surrogates, and the Unicode line
    separators as spaces."""
    return "".join(
        " " if unicodedata.category(char) in ("Cc", "Cf", "Cs") or char in "\u2028\u2029" else char
        for char in text
    )


def _visible(text: str) -> str:
    """Captured text as a reader should see it in a list item or a table cell, ends trimmed."""
    return _spaced(text).strip()


def _name(text: str) -> str:
    return _visible(text) or "(blank name)"


def _status(text: str) -> str:
    return "not reported" if not text.strip() else _visible(text) or "(blank)"


def _snapshots(interfaces: dict[str, dict], configs: dict[str, str], devices: tuple[str, ...]) -> dict:
    return {
        "ospf": {device: {} for device in devices},
        "bgp": {},
        "routing": {},
        "interface": {device: {"interfaces": records} for device, records in interfaces.items()},
        "config": {device: {"running": running} for device, running in configs.items()},
    }


def _write(intent: Intent, pre: dict, post: dict) -> tuple[str, list]:
    """The text of report.md, as report_texts builds it for write_report. Nothing is written: what
    reaches the disk is held to these texts in tests/test_report.py."""
    findings = evaluate(intent, pre, post)
    _, markdown = report_texts(intent.intent_id, findings, not_checked(intent, pre, post))
    return markdown, findings


def _everywhere(text: str) -> tuple[str, list, list[tuple[int, str]]]:
    """`text` as the intent id, the one intent device, an interface name, a status on each side,
    and so in the one finding: a status rule on Ethernet0/1 that wants `up` and reads `text`."""
    statuses = {text: ("up", "down"), "Ethernet0/1": ("up", text), "Ethernet0/2": (text, "down")}
    statuses["Ethernet0/4"] = ("up", text)
    pre, post = (
        _snapshots(
            {text: {name: {"oper_status": pair[side]} for name, pair in statuses.items()}},
            {text: "hostname R1\n" + ("logging host 192.0.2.9\n" if side else "")},
            (text,),
        )
        for side in (0, 1)
    )
    intent = Intent(text, 1, (text,), interfaces=(InterfaceRule(text, "Ethernet0/1", oper_status="up"),))
    markdown, findings = _write(intent, pre, post)
    listed = sorted(name for name in statuses if name != "Ethernet0/1")
    items = [
        (1, ""),
        (1, ""),
        (2, f"{_name(text)}: 1 added, 0 removed"),
        (1, ""),
        (2, f"{_name(text)}: 3"),
        *(
            (3, f"{_name(name)}: was {_status(statuses[name][0])}, is {_status(statuses[name][1])}")
            for name in listed
        ),
    ]
    return markdown, findings, items


def _unlisted(text: str) -> tuple[str, list, list[tuple[int, str]]]:
    """`text` as a device in the snapshots that the intent does not list."""
    pre = post = _snapshots({"R1": {}}, {"R1": "hostname R1\n"}, ("R1", text))
    markdown, findings = _write(Intent("unlisted", 1, ("R1",)), pre, post)
    return markdown, findings, [(1, ""), (2, _name(text)), (1, ""), (1, "")]


COUNTERS_MARK = " (a rule checks its counters, not its status)"


def _counters(text: str) -> tuple[str, list, list[tuple[int, str]]]:
    """`text` as an interface a counters rule names and whose status went from up to down, so the
    note marks it, beside two interfaces that report no status in either snapshot. The rule finds
    no counters in the post record, so it gives one V_ERR, whose why holds `text` too."""
    records = [
        {text: {"oper_status": status}, "Ethernet0/8": {}, "Ethernet0/9": {"oper_status": None}}
        for status in ("up", "down")
    ]
    pre, post = (_snapshots({"R1": side}, {"R1": "hostname R1\n"}, ("R1",)) for side in records)
    intent = Intent("counters", 1, ("R1",), interfaces=(InterfaceRule("R1", text, max_crc=0),))
    markdown, findings = _write(intent, pre, post)
    items = [
        (1, ""),
        (1, ""),
        (1, ""),
        (2, "R1: 1 (2 with no status in either snapshot could not be compared)"),
        (3, f"{_name(text)}: was up, is down{COUNTERS_MARK}"),
    ]
    return markdown, findings, items


def _not_compared(text: str) -> tuple[str, list, list[tuple[int, str]]]:
    """`text` as the one intent device, with its running-config and interface records in the pre
    snapshot only: each note says which snapshot lacks them, on the device's own line."""
    pre = _snapshots({text: {"Ethernet0/1": {"oper_status": "up"}}}, {text: "hostname R1\n"}, (text,))
    post = _snapshots({}, {}, (text,))
    markdown, findings = _write(Intent("gone", 1, (text,)), pre, post)
    items = [
        (1, ""),
        (1, ""),
        (2, f"{_name(text)}: not compared (its running-config is not in the post snapshot)"),
        (1, ""),
        (2, f"{_name(text)}: not compared (its interface records are not in the post snapshot)"),
    ]
    return markdown, findings, items


def _inline_text(token: Any) -> str:
    return "".join(child.content for child in token.children)


def _read(markdown: str) -> dict[str, Any]:
    """What a renderer makes of a report: its block token types, the inline token types of each
    paragraph, heading, and cell, its headings, its list items as (depth, text), and its rows."""
    tokens = PARSER.parse(markdown)
    seen: dict[str, Any] = {"blocks": set(), "inline": [], "headings": [], "items": [], "rows": []}
    depth, item, heading, row = 0, None, False, None
    for token in tokens:
        seen["blocks"].add(token.type)
        if token.type == "bullet_list_open":
            depth += 1
        elif token.type == "bullet_list_close":
            depth -= 1
        elif token.type == "list_item_open":
            item = depth
        elif token.type == "heading_open":
            heading = True
        elif token.type == "tr_open":
            row = []
        elif token.type == "tr_close":
            seen["rows"].append(row)
            row = None
        elif token.type == "inline":
            seen["inline"].append((token.content, [child.type for child in token.children]))
            text = _inline_text(token)
            if heading:
                seen["headings"].append(text)
                heading = False
            elif row is not None:
                row.append(text)
            elif item is not None:
                seen["items"].append((item, text))
                item = None
    return seen


def _assert_shape(markdown: str, findings: list, items: list[tuple[int, str]], title: str) -> None:
    seen = _read(markdown)
    assert seen["blocks"] <= BLOCKS, sorted(seen["blocks"] - BLOCKS)
    # Both sides are trimmed here: markdown-it-py 4.2 trims a no-break space off a heading's end
    # and 4.4 keeps it.
    title_shown = f"Change validation \u2014 {_spaced(title)}".strip()
    assert [heading.strip() for heading in seen["headings"]] == [title_shown]
    fixed = {FINDINGS_LINE.format(len(findings)), FOOTER}
    for content, kinds in seen["inline"]:
        if content not in fixed:
            assert set(kinds) <= {"text"}, kinds
    depths = [depth for depth, _ in seen["items"]]
    assert depths == [depth for depth, _ in items]
    assert depths.count(1) == 3
    nested = [(depth, text) for depth, text in seen["items"] if depth > 1]
    assert nested == [(depth, text) for depth, text in items if depth > 1]
    cells = [[_visible(value) for value in (f.policy_id, f.device, f.path, f.why)] for f in findings]
    if findings:
        assert seen["rows"] == [["policy", "device", "path", "why"], *cells]
    else:
        assert seen["rows"] == []
        assert ("No intent violations.", ["text"]) in seen["inline"]


@pytest.mark.parametrize("text", TEXTS)
def test_text_in_every_place_a_report_quotes_it_keeps_the_reports_shape(text):
    markdown, findings, items = _everywhere(text)
    assert [f.policy_id for f in findings] == ["V_OPER"]
    _assert_shape(markdown, findings, items, text)


@pytest.mark.parametrize("text", TEXTS)
def test_an_unlisted_device_name_keeps_the_reports_shape(text):
    markdown, findings, items = _unlisted(text)
    assert findings == []
    _assert_shape(markdown, findings, items, "unlisted")


@pytest.mark.parametrize("text", TEXTS)
def test_an_interface_a_counters_rule_names_keeps_its_mark_inside_its_own_item(text):
    markdown, findings, items = _counters(text)
    assert [f.policy_id for f in findings] == ["V_ERR"]
    _assert_shape(markdown, findings, items, "counters")


@pytest.mark.parametrize("text", TEXTS)
def test_a_device_not_compared_keeps_its_own_item_with_the_snapshot_that_lacks_its_data(text):
    markdown, findings, items = _not_compared(text)
    assert findings == []
    _assert_shape(markdown, findings, items, "gone")


EVERY_DEVICE_GONE = {
    "pre": (
        "the pre snapshot holds no running-config for any intent device",
        "the pre snapshot holds no interface records for any intent device",
    ),
    "post": (
        "the post snapshot holds no running-config for any intent device",
        "the post snapshot holds no interface records for any intent device",
    ),
    "neither": (
        "neither snapshot holds a running-config for any intent device",
        "neither snapshot holds interface records for any intent device",
    ),
}


@pytest.mark.parametrize("side", list(EVERY_DEVICE_GONE))
def test_two_devices_not_compared_for_one_reason_read_as_one_item_per_note(side):
    """Each note is one top-level item with the reason in its own text, and nothing nested."""
    devices = ("R1", "R3")
    records = {device: {"Ethernet0/1": {"oper_status": "up"}} for device in devices}
    full = _snapshots(records, dict.fromkeys(devices, "hostname R\n"), devices)
    empty = _snapshots({}, {}, devices)
    pre, post = {"pre": (empty, full), "post": (full, empty), "neither": (empty, empty)}[side]
    markdown, findings = _write(Intent("gone", 1, devices), pre, post)
    seen = _read(markdown)
    assert seen["blocks"] <= BLOCKS
    config, status = EVERY_DEVICE_GONE[side]
    assert [(depth, text.rsplit(": ", 1)[-1]) for depth, text in seen["items"]] == [
        (1, "none"),
        (1, f"not compared ({config})"),
        (1, f"not compared ({status})"),
    ]


def test_the_parser_turns_markup_into_tokens_these_tests_refuse():
    """Without ncv's escaping, the same texts make the tokens the tests above refuse, so a pass
    there means the escaping held, not that the parser ignores markup."""
    expected = {
        "# h": "heading_open",
        "```": "fence",
        "    x": "code_block",
        "1. x": "ordered_list_open",
        "<b>x</b>": "html_inline",
        "<http://e.test>": "link_open",
        "[x](y)": "link_open",
        "*x*": "em_open",
        "~~x~~": "s_open",
    }
    made = {}
    for text in expected:
        tokens = PARSER.parse(f"- {text}\n")
        made[text] = {token.type for token in tokens} | {
            child.type for t in tokens for child in t.children or []
        }
    assert {text: kind in made[text] for text, kind in expected.items()} == dict.fromkeys(expected, True)


def _crowded(texts: list[str]) -> tuple[str, list, list[tuple[int, str]]]:
    """One report with each text as an unlisted device, an intent device in both per-device notes,
    an interface name, a status on each side, and the device, path, and why of a finding. Every
    other text's device was compared, and the rest say which snapshot lacks their data."""
    findings = [Finding("V_OPER", text, text, None, None, text, "look") for text in texts]
    config: list = []
    interfaces: list = []
    items = [(1, ""), *((2, _name(text)) for text in texts), (1, "")]
    status_items = []
    for index, text in enumerate(texts):
        seen = _visible(text) or "(blank)"
        if index % 2:
            missing = list(Missing)[index // 2 % 3]
            config.append(ConfigNotCompared(text, missing))
            interfaces.append(InterfacesNotCompared(text, missing))
            gone = {
                Missing.PRE: "not in the pre",
                Missing.POST: "not in the post",
                Missing.BOTH: "in neither",
            }
            items.append((2, f"{_name(text)}: not compared (its running-config is {gone[missing]} snapshot)"))
            status_items.append(
                (2, f"{_name(text)}: not compared (its interface records are {gone[missing]} snapshot)")
            )
            continue
        config.append(ConfigChange(text, 1, 2))
        changes = (StatusChange(text, text, text, True), StatusChange("Tunnel0", Unreported.NO_RECORD, text))
        interfaces.append(InterfaceChanges(text, changes, 2))
        items.append((2, f"{_name(text)}: 1 added, 2 removed"))
        status_items += [
            (2, f"{_name(text)}: 2 (2 with no status in either snapshot could not be compared)"),
            (3, f"{_name(text)}: was {seen}, is {seen}{COUNTERS_MARK}"),
            (3, f"Tunnel0: was not in the pre snapshot, is {seen}"),
        ]
    note = NotChecked(tuple(texts), tuple(config), tuple(interfaces))
    _, markdown = report_texts("crowded", findings, note)
    return markdown, findings, [*items, (1, ""), *status_items]


def test_more_than_a_hundred_texts_twenty_to_a_report_each_keep_to_their_own_items_and_row():
    """Every text of HOSTILE and MORE, in every place a report quotes one, with nineteen other
    texts around it, so a text that reached into the next item or row would show. Each text is
    also tried alone as the intent id, which is the report's one heading."""
    texts = list(dict.fromkeys([*HOSTILE, *MORE]))
    assert len(texts) >= 150
    for start in range(0, len(texts), 20):
        markdown, findings, items = _crowded(texts[start : start + 20])
        _assert_shape(markdown, findings, items, "crowded")
    for text in MORE:
        _, markdown = report_texts(text, [], NotChecked((), (), ()))
        _assert_shape(markdown, [], [(1, ""), (1, ""), (1, "")], text)
