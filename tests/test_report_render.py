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
from ncv.policy import evaluate
from ncv.report import REPORT_VERSION, write_report
from ncv.unchecked import not_checked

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
]
TEXTS = [
    *HOSTILE,
    pytest.param(
        "O'Brien",
        marks=pytest.mark.xfail(
            strict=True,
            reason="`_escape` escapes the `#` of the `&#x27;` that html.escape makes, so it shows as text",
        ),
    ),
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


def _write(tmp_path, intent: Intent, pre: dict, post: dict) -> tuple[str, list]:
    findings = evaluate(intent, pre, post)
    write_report(tmp_path, intent.intent_id, findings, not_checked(intent, pre, post))
    return (tmp_path / "report.md").read_text(encoding="utf-8"), findings


def _everywhere(tmp_path, text: str) -> tuple[str, list, list[tuple[int, str]]]:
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
    markdown, findings = _write(tmp_path, intent, pre, post)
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


def _unlisted(tmp_path, text: str) -> tuple[str, list, list[tuple[int, str]]]:
    """`text` as a device in the snapshots that the intent does not list."""
    pre = post = _snapshots({"R1": {}}, {"R1": "hostname R1\n"}, ("R1", text))
    markdown, findings = _write(tmp_path, Intent("unlisted", 1, ("R1",)), pre, post)
    return markdown, findings, [(1, ""), (2, _name(text)), (1, ""), (1, "")]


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
    assert seen["headings"] == [f"Change validation \u2014 {_spaced(title)}".strip()]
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
def test_text_in_every_place_a_report_quotes_it_keeps_the_reports_shape(tmp_path, text):
    markdown, findings, items = _everywhere(tmp_path, text)
    assert [f.policy_id for f in findings] == ["V_OPER"]
    _assert_shape(markdown, findings, items, text)


@pytest.mark.parametrize("text", TEXTS)
def test_an_unlisted_device_name_keeps_the_reports_shape(tmp_path, text):
    markdown, findings, items = _unlisted(tmp_path, text)
    assert findings == []
    _assert_shape(markdown, findings, items, "unlisted")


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
