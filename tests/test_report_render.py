"""report.md as a Markdown renderer reads it, with hostile text in every place a report quotes it.

Each report is parsed with markdown-it-py: CommonMark, with tables and strikethrough turned on. The
tests read the token stream, not the HTML. They check that captured text cannot change the shape of
the report: the title is its one heading, the findings table has one row per finding with four
cells, the "Not checked" section has three top-level items and one nested item per device and per
interface, and no captured text becomes a heading, a code block, HTML, a link, emphasis,
strikethrough, or an ordered list.

Every value ncv read is code, and ncv's own words are text. A value is one code span, unless it
holds a run of more than 32 backticks: each such run is an HTML <code> element between the code
spans of the text around it. So each item, cell, and the title is checked token by token: its kinds
in order, and the text of each. A value reads as the captured text kept to one line, with spaces
around it dropped. A value with nothing to show reads `(blank name)` or `(blank)`, as text.

GitHub's own reading, which no test here can run, was tried through its Markdown API with made-up
values; the README says what it showed.
"""

from __future__ import annotations

import os
import unicodedata
from typing import Any

import pytest
import second_reading as second

from ncv import __version__
from ncv.intent import Intent, InterfaceRule
from ncv.policy import Finding, Part, Words, evaluate
from ncv.report import MAX_BACKTICK_RUN, REPORT_VERSION, report_texts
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

# Texts that only the writer's own rules for a long run of backticks and for a value that shows
# nothing meet. GitHub's limit of 80 for a fence is not one markdown-it-py has.
LONG_RUNS = [
    "`" * 33,
    f"R{'`' * 81}1",
    f"{'`' * 33} {'`' * 33}",
    f"a {'`' * 40} b",
    f"`a`{'`' * 40}|{'`' * 32}",
    f"@octocat {'`' * 100}<b>",
]
SHOWS_NOTHING = ["\u3164", "\u2800", "\ufe0f \u3164", "a\u3164", "\u2800`"]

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
    *LONG_RUNS,
    *SHOWS_NOTHING,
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
    """A value as a reader should see it: one line, ends trimmed, and nothing at all when no
    character left in it shows. The second reading says which show nothing, apart from ncv."""
    shown = _spaced(text).strip()
    return "" if all(second._shows_nothing(char) for char in shown) else shown


# What a renderer makes of one item, cell, or title: its inline tokens as (kind, text). Pieces of
# text side by side are joined into one, and so are pieces of code: ncv writes no two values side by
# side, so code that touches is one value.
Read = list[tuple[str, str]]


def _joined(pieces: Read) -> Read:
    out: Read = []
    for kind, text in pieces:
        if out and kind in ("text", "code") and out[-1][0] == kind:
            out[-1] = (kind, out[-1][1] + text)
        else:
            out.append((kind, text))
    return out


def _value(text: str, blank: str) -> Read:
    """A value ncv read: code, or its placeholder as text when it shows nothing."""
    shown = _visible(text)
    return [("code", shown)] if shown else [("text", blank)]


def _words(text: str) -> Read:
    return [("text", text)]


def _name(text: str) -> Read:
    return _value(text, "(blank name)")


def _status(text: str) -> Read:
    return _words("not reported") if not text.strip() else _value(text, "(blank)")


def _line(*pieces: Read) -> Read:
    return _joined([piece for read in pieces for piece in read])


def _parts(parts: tuple[Part, ...]) -> Read:
    """A path or a reason: ncv's words as text, and each part it read as code."""
    return _line(
        *(
            _words(_spaced(part.text)) if isinstance(part, Words) else _value(part, "(blank)")
            for part in parts
        )
    )


def _cells(finding: Finding) -> list[Read]:
    """The four cells of a finding's row."""
    return [
        [("code", finding.policy_id)],
        _value(finding.device, "(blank name)"),
        _parts(finding.path_parts),
        _parts(finding.why_parts),
    ]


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


def _everywhere(text: str) -> tuple[str, list, list[tuple[int, Read | None]]]:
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
        (1, None),
        (1, None),
        (2, _line(_name(text), _words(": 1 added, 0 removed"))),
        (1, None),
        (2, _line(_name(text), _words(": 3"))),
        *(
            (
                3,
                _line(
                    _name(name),
                    _words(": was "),
                    _status(statuses[name][0]),
                    _words(", is "),
                    _status(statuses[name][1]),
                ),
            )
            for name in listed
        ),
    ]
    return markdown, findings, items


def _unlisted(text: str) -> tuple[str, list, list[tuple[int, Read | None]]]:
    """`text` as a device in the snapshots that the intent does not list."""
    pre = post = _snapshots({"R1": {}}, {"R1": "hostname R1\n"}, ("R1", text))
    markdown, findings = _write(Intent("unlisted", 1, ("R1",)), pre, post)
    return markdown, findings, [(1, None), (2, _name(text)), (1, None), (1, None)]


COUNTERS_MARK = " (a rule checks its counters, not its status)"


def _counters(text: str) -> tuple[str, list, list[tuple[int, Read | None]]]:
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
        (1, None),
        (1, None),
        (1, None),
        (2, _line(_name("R1"), _words(": 1 (2 with no status in either snapshot could not be compared)"))),
        (
            3,
            _line(
                _name(text),
                _words(": was "),
                _name("up"),
                _words(", is "),
                _name("down"),
                _words(COUNTERS_MARK),
            ),
        ),
    ]
    return markdown, findings, items


def _not_compared(text: str) -> tuple[str, list, list[tuple[int, Read | None]]]:
    """`text` as the one intent device, with its running-config and interface records in the pre
    snapshot only: each note says which snapshot lacks them, on the device's own line."""
    pre = _snapshots({text: {"Ethernet0/1": {"oper_status": "up"}}}, {text: "hostname R1\n"}, (text,))
    post = _snapshots({}, {}, (text,))
    markdown, findings = _write(Intent("gone", 1, (text,)), pre, post)
    items = [
        (1, None),
        (1, None),
        (2, _line(_name(text), _words(": not compared (its running-config is not in the post snapshot)"))),
        (1, None),
        (
            2,
            _line(_name(text), _words(": not compared (its interface records are not in the post snapshot)")),
        ),
    ]
    return markdown, findings, items


def _inline(token: Any) -> Read:
    """An inline token's children as (kind, text). An escape or entity the parser keeps as its own
    token reads as text. A code span is `code`, and so is the one HTML element ncv writes: a <code>
    that holds a run of more than MAX_BACKTICK_RUN backticks and nothing else. Any other HTML keeps
    its own kind, which no test expects, and a <code> that holds anything else fails here."""
    kinds = {"text_special": "text", "code_inline": "code"}
    read: Read = []
    element: str | None = None
    for child in token.children:
        if element is None and (child.type, child.content) == ("html_inline", "<code>"):
            element = ""
        elif element is None:
            read.append((kinds.get(child.type, child.type), child.content))
        elif (child.type, child.content) == ("html_inline", "</code>"):
            assert set(element) == {"`"} and len(element) > MAX_BACKTICK_RUN, element
            read.append(("code", element))
            element = None
        else:
            assert kinds.get(child.type, child.type) == "text", (child.type, child.content)
            element += child.content
    assert element is None, "a <code> element is left open"
    return _joined(read)


def _text(read: Read) -> str:
    return "".join(text for _, text in read)


def _read(markdown: str) -> dict[str, Any]:
    """What a renderer makes of a report: its block token types, its headings, its list items as
    (depth, inline tokens), its rows as lists of cells, and every other paragraph."""
    tokens = PARSER.parse(markdown)
    seen: dict[str, Any] = {"blocks": set(), "paragraphs": [], "headings": [], "items": [], "rows": []}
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
            read = _inline(token)
            if heading:
                seen["headings"].append(read)
                heading = False
            elif row is not None:
                row.append(read)
            elif item is not None:
                seen["items"].append((item, read))
                item = None
            else:
                seen["paragraphs"].append((token.content, read))
    return seen


def _assert_shape(markdown: str, findings: list, items: list[tuple[int, Read | None]], title: str) -> None:
    """The report's blocks, then each title, item, and cell token by token. A top-level item and
    every other paragraph are ncv's own words, so each is one text token."""
    seen = _read(markdown)
    assert seen["blocks"] <= BLOCKS, sorted(seen["blocks"] - BLOCKS)
    assert seen["headings"] == [_line(_words("Change validation \u2014 "), _value(title, "(blank)"))]
    fixed = {FINDINGS_LINE.format(len(findings)), FOOTER}
    for content, read in seen["paragraphs"]:
        if content not in fixed:
            assert [kind for kind, _ in read] == ["text"], read
    depths = [depth for depth, _ in seen["items"]]
    assert depths == [depth for depth, _ in items]
    assert depths.count(1) == 3
    for depth, read in seen["items"]:
        if depth == 1:
            assert [kind for kind, _ in read] == ["text"], read
    nested = [(depth, read) for depth, read in seen["items"] if depth > 1]
    assert nested == [(depth, read) for depth, read in items if depth > 1]
    if findings:
        header = [_words(word) for word in ("policy", "device", "path", "why")]
        assert seen["rows"] == [header, *(_cells(f) for f in findings)]
    else:
        assert seen["rows"] == []
        assert ("No intent violations.", _words("No intent violations.")) in seen["paragraphs"]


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
    assert [(depth, _text(read).rsplit(": ", 1)[-1]) for depth, read in seen["items"]] == [
        (1, "none"),
        (1, f"not compared ({config})"),
        (1, f"not compared ({status})"),
    ]


def test_the_parser_turns_markup_into_tokens_these_tests_refuse():
    """Written as text, not in a code span, the same texts make the tokens the tests above refuse,
    so a pass there means the code spans held, not that the parser ignores markup."""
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


@pytest.mark.parametrize(
    "markdown",
    [
        pytest.param("<code>x</code>", id="text"),
        pytest.param(f"<code>x{'&#96;' * 33}</code>", id="text-beside-a-long-run"),
        pytest.param(f"<code>{'&#96;' * 32}</code>", id="a-run-a-code-span-would-hold"),
        pytest.param("<code></code>", id="nothing"),
        pytest.param(f"<code>{'&#96;' * 33}", id="left-open"),
        pytest.param(f"<code>{'&#96;' * 33}<b></code>", id="another-tag-inside"),
        pytest.param(f"<code>*{'&#96;' * 33}*</code>", id="emphasis-inside"),
    ],
)
def test_the_reader_refuses_a_code_element_that_holds_anything_but_a_long_run(markdown):
    """ncv writes one HTML element, and the reader takes that one only."""
    long = "&#96;" * 33
    (token,) = (t for t in PARSER.parse(f"- `a`<code>{long}</code>`b`\n") if t.type == "inline")
    assert _inline(token) == [("code", f"a{'`' * 33}b")]
    (token,) = (t for t in PARSER.parse(f"- {markdown}\n") if t.type == "inline")
    with pytest.raises(AssertionError):
        _inline(token)


def test_the_reader_keeps_the_kind_of_any_other_html():
    (token,) = (t for t in PARSER.parse(f"- <b>x</b></code><CODE>{'&#96;' * 33}\n") if t.type == "inline")
    kinds = [kind for kind, _ in _inline(token)]
    assert kinds == ["html_inline", "text", "html_inline", "html_inline", "html_inline", "text"]


def _crowded(texts: list[str]) -> tuple[str, list, list[tuple[int, Read | None]]]:
    """One report with each text as an unlisted device, an intent device in both per-device notes,
    an interface name, a status on each side, and in a finding its device, a name in its path, and
    two values in its reason, with markup of ncv's own words right beside each. Every other text's
    device was compared, and the rest say which snapshot lacks their data."""
    findings = [
        Finding(
            "V_OPER",
            text,
            (Words("interface."), text, Words(".oper_status")),
            None,
            None,
            (Words("in_errors_"), text, Words("_ *a_b* _"), text, Words("*_|")),
            "look",
        )
        for text in texts
    ]
    config: list = []
    interfaces: list = []
    items: list[tuple[int, Read | None]] = [(1, None), *((2, _name(text)) for text in texts), (1, None)]
    status_items: list[tuple[int, Read | None]] = []
    for index, text in enumerate(texts):
        seen = _value(text, "(blank)")
        if index % 2:
            missing = list(Missing)[index // 2 % 3]
            config.append(ConfigNotCompared(text, missing))
            interfaces.append(InterfacesNotCompared(text, missing))
            gone = {
                Missing.PRE: "not in the pre",
                Missing.POST: "not in the post",
                Missing.BOTH: "in neither",
            }
            items.append(
                (
                    2,
                    _line(
                        _name(text),
                        _words(f": not compared (its running-config is {gone[missing]} snapshot)"),
                    ),
                )
            )
            status_items.append(
                (
                    2,
                    _line(
                        _name(text),
                        _words(f": not compared (its interface records are {gone[missing]} snapshot)"),
                    ),
                )
            )
            continue
        config.append(ConfigChange(text, 1, 2))
        changes = (StatusChange(text, text, text, True), StatusChange("Tunnel0", Unreported.NO_RECORD, text))
        interfaces.append(InterfaceChanges(text, changes, 2))
        items.append((2, _line(_name(text), _words(": 1 added, 2 removed"))))
        status_items += [
            (
                2,
                _line(_name(text), _words(": 2 (2 with no status in either snapshot could not be compared)")),
            ),
            (3, _line(_name(text), _words(": was "), seen, _words(", is "), seen, _words(COUNTERS_MARK))),
            (3, _line(_name("Tunnel0"), _words(": was not in the pre snapshot, is "), seen)),
        ]
    note = NotChecked(tuple(texts), tuple(config), tuple(interfaces))
    _, markdown = report_texts("crowded", findings, note)
    return markdown, findings, [*items, (1, None), *status_items]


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
        _assert_shape(markdown, [], [(1, None), (1, None), (1, None)], text)
