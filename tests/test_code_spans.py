"""The code in report.md, as markdown-it-py reads it.

A value ncv read is written as code, and ncv's own words as text. A value is one code span, unless
it holds a run of more than MAX_BACKTICK_RUN backticks: each such run is an HTML <code> element
between the code spans of the text around it. These tests parse the writer's output alone, then
whole reports built from seeded random values in every place a report quotes one. Each random report
is held to a twin built from plain values: with the content of every value swapped for one mark,
the two read the same, token for token. So nothing a value holds reaches the page outside its code,
and no value changes the report's shape.

"The cleaned value" means the value kept to one line, with spaces around it dropped. A value with
nothing to show is written as a placeholder, not as code, so its twin is a blank value in the same
place.
"""

from __future__ import annotations

import os
import random
import re
from typing import Any

import pytest
import second_reading as second
from test_policy import HOSTILE_VALUES, every_wording
from test_report_render import _inline
from test_report_render import _visible as _cleaned

from ncv import report as ncv_report
from ncv.policy import Finding, Part, Words, evaluate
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


def _children(markdown: str) -> list[list[tuple[str, str]]]:
    """Each inline token's children as (kind, text), for every inline token in order, with the
    pieces of one value joined."""
    return [_inline(token) for token in PARSER.parse(markdown) if token.type == "inline"]


def _code_spans(markdown: str) -> list[str]:
    """What each code span holds, one entry to a span, leaving out <code> elements."""
    tokens = (child for token in PARSER.parse(markdown) for child in token.children or [])
    return [child.content for child in tokens if child.type == "code_inline"]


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
    f"`{'`' * 32} {'`' * 33}",
    f"a {'`' * 40}  b`",
    f"{'`' * 40} | {'`' * 40}",
    f"a|{'`' * 1000}\\",
    f"&#96;{'`' * 33}</code>",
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
    "a\u3164",
    "\u2800b\ufe0f",
]
BLANK_VALUES = ["", " ", "\t", "\n", "\x00", "\u200b", "\u00a0", "\u2028", "\ud800"]
BLANK_VALUES += ["\u3164", "\u2800", "\ufe0f", "\u3164 \u2800\n", "\U000e0100"]


@pytest.mark.parametrize("value", WRITER_VALUES)
def test_a_value_reads_as_code_holding_the_cleaned_value_in_a_list_and_a_cell(value):
    """The whole value and nothing else, and one code span unless it holds a long run: then the
    spans hold what is around the runs."""
    want = [[("code", _cleaned(value))]]
    around = [piece for piece in re.split(f"`{{{MAX_BACKTICK_RUN + 1},}}", _cleaned(value)) if piece]
    item = f"- {ncv_report._code(value, blank='(blank)')}\n"
    assert (_children(item), _code_spans(item)) == (want, around)
    table = f"| h |\n|---|\n| {ncv_report._code(value, blank='(blank)', cell=True)} |\n"
    assert (_children(table), _code_spans(table)) == ([[("text", "h")], *want], around)


@pytest.mark.parametrize("value", [f"{'`' * 40}x", f"{'`' * 33}", f"a{'`' * 33}"])
def test_a_long_run_at_the_start_of_a_line_opens_no_html_block(value):
    """A line that opens with an HTML tag can be a block of raw HTML. A <code> tag with text after
    it on the line is not one, in a list item, in a paragraph, or after a heading's words."""
    written = ncv_report._code(value, blank="(blank)")
    for opening, block in (("- ", "list_item_open"), ("", "paragraph_open"), ("# w ", "heading_open")):
        tokens = PARSER.parse(f"{opening}{written}\n")
        assert "html_block" not in {token.type for token in tokens}
        assert block in {token.type for token in tokens}
        (inline,) = (token for token in tokens if token.type == "inline")
        assert _inline(inline)[-1] == ("code", value)


# CommonMark drops one space from each end of a code span unless the span holds only spaces, and a
# space there is U+0020 and no other white space. markdown-it-py 4.4.0 reads it so, and GitHub's
# Markdown API did on 2026-12-22. markdown-it-py 4.2.0 takes any white space for a space, so it reads
# a span of white space that is not all U+0020 with the writer's two padding spaces still in it.
SPACE_IS_U0020 = PARSER.parseInline("` \u00a0 `")[0].children[0].content == "\u00a0"


@pytest.mark.parametrize("between", [" \u00a0 ", "\u00a0 ", " \u00a0", " \u2003 ", " \u3000"])
def test_white_space_beside_a_long_run_is_padded_for_a_parser_that_reads_as_commonmark_says(between):
    """Only beside a long run can a code span start or end with a space, since the ends of a whole
    value are trimmed. The writer pads for CommonMark's rule. Where the parser has the other rule,
    this holds what it then reads, so the comment above stays a measured one."""
    run = "`" * 40
    read = between if SPACE_IS_U0020 else f" {between} "
    item = f"- {ncv_report._code(run + between + run, blank='(blank)')}\n"
    table = f"| h |\n|---|\n| {ncv_report._code(run + between + run, blank='(blank)', cell=True)} |\n"
    assert _children(item) == [[("code", run + read + run)]]
    assert _children(table) == [[("text", "h")], [("code", run + read + run)]]


@pytest.mark.parametrize("value", BLANK_VALUES)
def test_a_blank_value_reads_as_its_placeholder_text_in_a_list_and_a_cell(value):
    assert _children(f"- {ncv_report._code(value, blank='(blank name)')}\n") == [[("text", "(blank name)")]]
    cell = ncv_report._code(value, blank="(blank)", cell=True)
    assert _children(f"| h |\n|---|\n| {cell} |\n") == [[("text", "h")], [("text", "(blank)")]]


def _row(finding: Finding) -> list[list[tuple[str, str]]]:
    """The four cells of the finding's row, as a renderer reads them."""
    _, markdown = report_texts("demo", [finding], NotChecked((), (), ()))
    children = _children(markdown)
    header = children.index([("text", "policy")])
    return children[header + 4 : header + 8]


def test_ncvs_words_in_a_path_and_a_reason_read_back_as_the_same_text_and_text_only():
    """No value ncv reads reaches `_escape`, so it is tried here with what ncv's words would need it
    for if a wording ever held markup: a pipe, HTML, emphasis of both kinds, a code span,
    strikethrough, an entity, a link, and an image."""
    words = "a|b <b> *x* _y_ `z` \\ # ~~s~~ &amp; [l](u) ![i](j)"
    finding = Finding("V_OPER", "R1", (Words(words),), None, None, (Words(words),), "look")
    assert _row(finding) == [[("code", "V_OPER")], [("code", "R1")], [("text", words)], [("text", words)]]


@pytest.mark.parametrize("value", ["x", "`x`", "`" * 40, "\u3164", "_x_"])
def test_an_underscore_of_ncvs_words_beside_a_value_is_text_and_makes_no_emphasis(value):
    """An underscore that ncv's words end or start with, right beside a value's code, would open or
    close emphasis without its backslash. One inside a word, as in `in_errors`, needs none."""
    parts = (Words("_in_errors_"), value, Words("_ a_b _"), value, Words("_c_"))
    shown = ("code", value) if _cleaned(value) else ("text", "(blank)")
    want = [("text", "_in_errors_"), shown, ("text", "_ a_b _"), shown, ("text", "_c_")]
    if not _cleaned(value):
        want = [("text", "".join(text for _, text in want))]
    assert _row(Finding("V_OPER", "R1", parts, None, None, parts, "look"))[2:] == [want, want]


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
    + ["`" * 33, "`" * 40, "\u3164", "\u2800", "\ufe0f"]
    + list("abcRx")
)
EXPLICIT = ["`" * 33, f"a{'`' * 80}b", "@octocat", "", "\u200b", " ` ", "a|b", "\\|", "\\"]
EXPLICIT += [f"{'`' * 50} x {'`' * 50}", "\u3164", "\u2800 \u2800", "\ufe0f"]


def _value(rng: random.Random) -> str:
    if rng.random() < 0.05:
        return rng.choice(EXPLICIT)
    return "".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 12)))


def _report(values: list[str], intent_id: str) -> str:
    """One report with the values, in order, in every place a report quotes one: a finding's device,
    two names in its path, and two values in its reason; an unlisted device; an intent device with
    counts, one not compared, and one with status changes; and an interface name with a status on
    each side."""
    it = iter(values)
    findings = []
    for _ in range(3):
        device, link, neighbor, first, second = (next(it) for _ in range(5))
        path = (Words("ospf.interfaces."), link, Words(".neighbors."), neighbor)
        why = (Words("required in_errors="), first, Words(" must be "), second, Words(", is down"))
        findings.append(Finding("V_OPER", device, path, None, None, why, "look"))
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


VALUES_PER_REPORT = 3 * 5 + 2 + 3 + 3 * 3 + 2


def _stream(markdown: str) -> list[Any]:
    """The token stream with the content of all code swapped for MARK. Block tokens keep their
    type, tag, and nesting; inline tokens their children as (kind, text)."""
    out: list[Any] = []
    for token in PARSER.parse(markdown):
        if token.type == "inline":
            out.append([(kind, MARK if kind == "code" else text) for kind, text in _inline(token)])
        else:
            out.append((token.type, token.tag, token.nesting))
    return out


def _code_contents(markdown: str) -> list[str]:
    return [text for read in _children(markdown) for kind, text in read if kind == "code"]


def _in_order(intent_id: str, values: list[str]) -> list[str]:
    """The values in the order the report writes them: the title, each finding's row after its
    policy id, the unlisted devices, the two config devices, then the status note's device, its
    interfaces and statuses, and the device not compared."""
    findings = [values[n : n + 5] for n in range(0, 15, 5)]
    unlisted, (counted, gone, changed), rest = values[15:17], values[17:20], values[20:]
    interfaces = [rest[n : n + 3] for n in range(0, 9, 3)] + [[rest[9], rest[10]]]
    return [
        intent_id,
        *(value for row in findings for value in ("V_OPER", *row)),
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


def test_the_random_reports_hold_long_runs_and_values_that_show_nothing():
    """A value drawn letter by letter would hold a run of 33 backticks almost never."""
    rngs = [random.Random(f"code spans {seed}") for seed in range(RANDOM_REPORTS)]
    values = [_value(rng) for rng in rngs for _ in range(VALUES_PER_REPORT + 1)]
    long = [value for value in values if "`" * (MAX_BACKTICK_RUN + 1) in value]
    unseen = [value for value in values if value.strip() and not _cleaned(value)]
    assert len(long) > 500 and sum(_cleaned(value).strip("`") != "" for value in long) > 500
    assert len(unseen) > 100 and sum(second._shows_nothing(char) for value in values for char in value) > 500


def _plain(parts: tuple[Part, ...]) -> tuple[Part, ...]:
    return tuple(part if isinstance(part, Words) else "x" if _cleaned(part) else "" for part in parts)


def _twin(finding: Finding) -> Finding:
    """The finding with a plain value in place of each one it read, and a blank one where the
    value shows nothing. Its policy and ncv's words are kept."""
    device = "x" if _cleaned(finding.device) else ""
    path, why = _plain(finding.path_parts), _plain(finding.why_parts)
    return Finding(finding.policy_id, device, path, None, None, why, "look")


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_every_wording_evaluate_gives_reads_as_its_twin_of_plain_values(value):
    """The random reports above hold findings built here by hand. These come from evaluate: all 21
    wordings, each quoting `value`. The table reads as its twin's, and the code holds the intent id,
    then each finding's policy id, its device, the names in its path, and the values its reason
    quotes, in order."""
    intent, post = every_wording(value)
    findings = evaluate(intent, post, post)
    assert len(findings) == 21
    nothing = NotChecked((), (), ())
    _, markdown = report_texts(intent.intent_id, findings, nothing)
    quoted = [intent.intent_id]
    for finding in findings:
        quoted += [finding.policy_id, finding.device]
        quoted += [part for part in (*finding.path_parts, *finding.why_parts) if isinstance(part, str)]
    assert _code_contents(markdown) == [shown for shown in map(_cleaned, quoted) if shown]
    _, twin = report_texts("x" if _cleaned(value) else "", [_twin(f) for f in findings], nothing)
    assert _stream(markdown) == _stream(twin)
