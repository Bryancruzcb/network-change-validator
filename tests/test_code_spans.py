"""The code spans in report.md, as markdown-it-py reads them.

A value ncv read is written as one code span, and ncv's own words as text. These tests parse the
writer's output alone, then whole reports built from seeded random values in every place a report
quotes one. Each random report is held to a twin built from plain values: with the content of
every code span swapped for one mark, the two read the same, token for token. So nothing a value
holds reaches the page outside its code span, and no value changes the report's shape.

"The cleaned value" means the value kept to one line, each run of more than MAX_BACKTICK_RUN
backticks cut to that many, and spaces around it dropped. A value with nothing left is written as a
placeholder, not as a code span, so its twin is a blank value in the same place.
"""

from __future__ import annotations

import os
import random
import re
import unicodedata
from typing import Any

import pytest
from test_policy import HOSTILE_VALUES, every_wording

from ncv import report as ncv_report
from ncv.policy import Finding, Words, evaluate
from ncv.report import MAX_BACKTICK_RUN, report_texts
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

try:
    from markdown_it import MarkdownIt
except ImportError:
    if os.environ.get("CI"):  # CI installs .[dev], so a missing parser there is a failure
        raise
    pytest.skip("markdown-it-py is not installed: pip install -e '.[dev]'", allow_module_level=True)

PARSER = MarkdownIt("commonmark").enable(["table", "strikethrough"])
MARK = "VALUE"
RANDOM_REPORTS = 300


def _cleaned(value: str) -> str:
    one_line = "".join(
        " " if unicodedata.category(char) in ("Cc", "Cf", "Cs") or char in "\u2028\u2029" else char
        for char in value
    )
    return re.sub(f"`{{{MAX_BACKTICK_RUN + 1},}}", "`" * MAX_BACKTICK_RUN, one_line).strip()


def _children(markdown: str) -> list[list[tuple[str, str]]]:
    """Each inline token's children as (kind, text), for every inline token in order."""
    return [
        [(child.type, child.content) for child in token.children]
        for token in PARSER.parse(markdown)
        if token.type == "inline"
    ]


# Values for the writer alone: every backtick shape, pipes and backslashes, and markup of each kind.
WRITER_VALUES = [
    "r1",
    "a`b",
    "a``b",
    "a`b``c```d",
    "`a",
    "a`",
    "`a`",
    "``a``",
    "`",
    "``",
    "```",
    "`" * 31,
    "`" * 32,
    "`" * 33,
    "`" * 80,
    f"R{'`' * 81}1",
    "a|b",
    "|",
    "||",
    "a\\|b",
    "a\\\\|b",
    "\\|",
    "`|`",
    "a\\",
    "\\",
    "\\`",
    "a  b",
    "  a  ",
    "a\u00a0b",
    "@octocat",
    "#1",
    "GH-1",
    "[ ] x",
    "- [ ] x",
    "$x$",
    "$",
    "http://e.test",
    "www.example.com",
    "a@b.test",
    ":smile:",
    "<b>x</b>",
    "&amp;",
    "&#x41;",
    "*x* _y_ **z**",
    "~~x~~",
    "[x](y)",
    "![i](j)",
    "# h",
    "> q",
    "1. x",
    "- x",
    "~~~",
    "[^1]",
    "<details>",
    "x\ny",
    "\u202eevil",
]
BLANK_VALUES = ["", " ", "\t", "\n", "\x00", "\u200b", "\u00a0", "\u2028", "\ud800"]


@pytest.mark.parametrize("value", WRITER_VALUES)
def test_a_value_reads_as_one_code_span_holding_the_cleaned_value_in_a_list_and_a_cell(value):
    want = [[("code_inline", _cleaned(value))]]
    assert _children(f"- {ncv_report._code(value, blank='(blank)')}\n") == want
    cell = ncv_report._code(value, blank="(blank)", cell=True)
    table = _children(f"| h |\n|---|\n| {cell} |\n")
    assert table == [[("text", "h")], *want]


@pytest.mark.parametrize("value", BLANK_VALUES)
def test_a_blank_value_reads_as_its_placeholder_text_in_a_list_and_a_cell(value):
    assert _children(f"- {ncv_report._code(value, blank='(blank name)')}\n") == [[("text", "(blank name)")]]
    cell = ncv_report._code(value, blank="(blank)", cell=True)
    assert _children(f"| h |\n|---|\n| {cell} |\n") == [[("text", "h")], [("text", "(blank)")]]


def test_ncvs_words_in_a_reason_read_back_as_the_same_text_and_text_only():
    """No value ncv reads reaches `_escape` any more, so it is tried here with what ncv's words
    would need it for if a wording ever held markup: a pipe, HTML, emphasis of both kinds, a code
    span, strikethrough, an entity, a link, and an image."""
    words = "a|b <b> *x* _y_ `z` \\ # ~~s~~ &amp; [l](u) ![i](j)"
    finding = Finding("V_OPER", "R1", "p", None, None, words, "look", why_parts=(Words(words),))
    _, markdown = report_texts("demo", [finding], NotChecked((), (), ()))
    children = _children(markdown)
    header = children.index([("text", "policy")])
    assert children[header + 4 : header + 8] == [
        [("text", "V_OPER")],
        [("code_inline", "R1")],
        [("code_inline", "p")],
        [("text", words)],
    ]


# Random values: an alphabet weighted toward what Markdown reads as markup.
ALPHABET = (
    ["`"] * 12
    + ["|"] * 6
    + ["\\"] * 6
    + list("$@#[]~*_<>&") * 2
    + list("0123456789")
    + [".", ")", "-", "+", "!", ":", "(", "=", "^", "'", '"']
    + [" "] * 6
    + ["\t", "\n", "\r", "\x00", "\x1b", "\u200b", "\u202e", "\u2028", "\u00a0"]
    + list("abcRx")
)
EXPLICIT = ["`" * 33, f"a{'`' * 80}b", "@octocat", "", "\u200b", " ` ", "a|b", "\\|", "\\"]


def _value(rng: random.Random) -> str:
    if rng.random() < 0.05:
        return rng.choice(EXPLICIT)
    return "".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 12)))


def _report(values: list[str], intent_id: str) -> str:
    """One report with the values, in order, in every place a report quotes one: a finding's device,
    path, and two values in its reason; an unlisted device; an intent device with counts, one not
    compared, and one with status changes; and an interface name with a status on each side."""
    it = iter(values)
    findings = []
    for _ in range(3):
        device, path, first, second = next(it), next(it), next(it), next(it)
        parts = (Words("required "), first, Words(" must be "), second, Words(", is down"))
        why = "".join(part.text if isinstance(part, Words) else part for part in parts)
        findings.append(Finding("V_OPER", device, path, None, None, why, "look", why_parts=parts))
    unlisted = (next(it), next(it))
    counted, gone, changed = next(it), next(it), next(it)
    changes = tuple(StatusChange(next(it), next(it), next(it), counters_rule=bool(n % 2)) for n in range(3))
    changes += (StatusChange(next(it), Unreported.NO_RECORD, next(it)),)
    note = NotChecked(
        devices=unlisted,
        config=(ConfigChange(counted, 1, 2), ConfigNotCompared(gone, Missing.PRE)),
        interfaces=(InterfaceChanges(changed, changes, 1), InterfacesNotCompared(gone, Missing.BOTH)),
    )
    _, markdown = report_texts(intent_id, findings, note)
    return markdown


VALUES_PER_REPORT = 3 * 4 + 2 + 3 + 3 * 3 + 2


def _stream(markdown: str) -> list[Any]:
    """The token stream with every code span's content swapped for MARK. Block tokens keep their
    type, tag, and nesting; inline tokens their children as (kind, text)."""
    out: list[Any] = []
    for token in PARSER.parse(markdown):
        if token.type == "inline":
            out.append([(c.type, MARK if c.type == "code_inline" else c.content) for c in token.children])
        else:
            out.append((token.type, token.tag, token.nesting))
    return out


def _code_contents(markdown: str) -> list[str]:
    return [
        c.content
        for token in PARSER.parse(markdown)
        if token.type == "inline"
        for c in token.children
        if c.type == "code_inline"
    ]


def _in_order(intent_id: str, values: list[str]) -> list[str]:
    """The values in the order the report writes them: the title, each finding's row, the unlisted
    devices, the two config devices, then the status note's device, its interfaces and statuses, and
    the device not compared."""
    findings = [values[n : n + 4] for n in range(0, 12, 4)]
    unlisted, (counted, gone, changed), rest = values[12:14], values[14:17], values[17:]
    interfaces = [rest[n : n + 3] for n in range(0, 9, 3)] + [[rest[9], rest[10]]]
    return [
        intent_id,
        *(value for row in findings for value in row),
        *unlisted,
        counted,
        gone,
        changed,
        *(value for interface in interfaces for value in interface),
        gone,
    ]


@pytest.mark.parametrize("seed", range(RANDOM_REPORTS))
def test_a_report_of_random_values_reads_as_its_twin_of_plain_values(seed):
    rng = random.Random(f"code spans {seed}")
    intent_id = _value(rng)
    values = [_value(rng) for _ in range(VALUES_PER_REPORT)]
    markdown = _report(values, intent_id)
    expected = [_cleaned(value) for value in _in_order(intent_id, values)]
    assert _code_contents(markdown) == [value for value in expected if value]
    twin = _report(["x" if _cleaned(value) else "" for value in values], "x" if _cleaned(intent_id) else "")
    assert _stream(markdown) == _stream(twin)


def _twin(finding: Finding) -> Finding:
    """The finding with a plain value in place of each one it read, and a blank one where the
    value cleans to nothing. Its policy and ncv's words are kept."""
    parts = tuple(
        part if isinstance(part, Words) else "x" if _cleaned(part) else "" for part in finding.why_parts
    )
    why = "".join(part.text if isinstance(part, Words) else part for part in parts)
    device, path = ("x" if _cleaned(value) else "" for value in (finding.device, finding.path))
    return Finding(finding.policy_id, device, path, None, None, why, "look", why_parts=parts)


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_every_wording_evaluate_gives_reads_as_its_twin_of_plain_values(value):
    """The random reports above hold findings built here by hand. These come from evaluate: all 17
    wordings, each quoting `value`. The table reads as its twin's, and the code spans hold the
    intent id, then each finding's device, path, and the values its reason quotes, in order."""
    intent, post = every_wording(value)
    findings = evaluate(intent, post, post)
    assert len(findings) == 17
    nothing = NotChecked((), (), ())
    _, markdown = report_texts(intent.intent_id, findings, nothing)
    quoted = [intent.intent_id]
    for finding in findings:
        quoted += [finding.device, finding.path]
        quoted += [part for part in finding.why_parts if isinstance(part, str)]
    assert _code_contents(markdown) == [shown for shown in map(_cleaned, quoted) if shown]
    _, twin = report_texts("x" if _cleaned(value) else "", [_twin(f) for f in findings], nothing)
    assert _stream(markdown) == _stream(twin)
