"""ncv's report against a second reading written apart from ncv (tests/second_reading.py).

The second reading works out the not_checked notes, the V_OPER findings, and the report.md section
from an intent and two snapshots by its own code. Three kinds of test hold ncv to it: seeded random
cases in memory, seeded random cases through `ncv diff` with files, and a recount of every
published run against its checked-in report and the tables pinned in tests/test_lab_evidence.py.
Three more tests hold the two writers of a value to each other: on many more values with backticks,
pipes, and characters that show nothing than the random snapshots hold, on every character alone,
and on every character Unicode lists as shown as nothing.

The random snapshots are ones the loader accepts. Their config text is made up, and no assertion
here prints a config line: each one compares counts, names, statuses, or a case number.
"""

from __future__ import annotations

import ast
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import second_reading as second
import yaml
from test_lab_evidence import (
    SECOND_PLATFORM,
    UNNAMED_CONFIG_CHANGES,
    UNNAMED_STATUS_CHANGES,
    WITH_RESTORED,
    _run_ids,
)

from ncv import report as ncv_report
from ncv.cli import main
from ncv.intent import ConfigRule, Intent, InterfaceRule
from ncv.policy import evaluate
from ncv.report import report_texts
from ncv.schema import SECTIONS, validate_section
from ncv.unchecked import not_checked

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "docs" / "artifacts"

MEMORY_CASES = 2000
FILE_CASES = 40

DEVICES = ["R1", "R2", "R3", "r 4", "none", "1. R5", "- R6", "R|7", "\u00e98", "~R9"]
DEVICES += ["R`6", "``", "`" * 33 + "7", "\u3164"]
NAMES = [
    "Ethernet0/1",
    "Ethernet0/1.100",
    "Ethernet0/3",
    "Loopback0",
    " Ethernet0/3",
    "ethernet0/3",
    "Eth\ud800",
    "- x",
    "1. x",
    "",
    " ",
    "none",
    "a|b",
    "x\ny",
    "\u202eevil",
    "<b>",
    "~~~",
    "\\",
    "(blank name)",
    "\u00e9",
    "\u200b",
    "and 3 more (all in report.json)",
    "# h",
    "[x](y)",
    "`",
    "a`b``c",
    "`a|b`",
    f"R{'`' * 40}1",
    "\u2800",
]
STATUSES = [
    "up",
    "down",
    " UP ",
    "Down",
    None,
    "",
    "  ",
    "testing",
    "admin-down",
    "up\u200b",
    "\u200b",
    "u\udc00p",
    "not reported",
    "- x",
    "x\n    - Fake0: was up, is down",
    "UP\t",
    "dOwN",
    "\u00a0up",
    "\uff55\uff50",
    "\u0130",
    "\u00df",
    "#1 *x*",
    "`up`",
    "do``wn`",
    "`" * 81,
    "\u3164 \u2800",
]
# Made-up config lines: the kinds the count skips, the kinds it counts, and near misses of the size line.
LINES = [
    "hostname R1",
    "interface Ethernet0/1",
    " shutdown",
    "shutdown",
    "  shutdown  ",
    "no shutdown",
    "!",
    " !",
    "! Last configuration change at 10:00:00 UTC Mon Dec 1 2026",
    "",
    "   ",
    "Current configuration : 1234 bytes",
    "Current configuration : \u0661\u0662 bytes",
    "Current configuration :  bytes",
    "current configuration : 12 bytes",
    "Current configuration : 12 bytes!",
    "ntp server 192.0.2.1",
    "ip access-list extended NCV-BLOCK",
    " 10 deny ospf any any",
    "logging host 192.0.2.9",
    "\tdescription uplink",
]
RULE_LINES = sorted({line.strip() for line in LINES if line.strip()} | {"ntp server 192.0.2.2"})
SEPARATORS = ["\n", "\r\n", "\r", "\x0c", "\u2028", "\x85"]


def _records(rng: random.Random) -> dict[str, Any]:
    records = {}
    for name in rng.sample(NAMES, rng.randint(0, 6)):
        record: dict[str, Any] = {}
        if rng.random() < 0.85:
            record["oper_status"] = rng.choice(STATUSES)
        if rng.random() < 0.4:
            record["in_errors"] = rng.randint(0, 2)
            record["crc"] = rng.choice([0, 1, None])
        records[name] = record
    return records


def _changed_records(rng: random.Random, records: dict[str, Any]) -> dict[str, Any]:
    changed = {}
    for name, record in records.items():
        roll = rng.random()
        if roll < 0.1:
            continue
        record = dict(record)
        if roll < 0.4:
            record["oper_status"] = rng.choice(STATUSES)
        elif roll < 0.45:
            record.pop("oper_status", None)
        changed[name] = record
    return {**changed, **_records(rng)} if rng.random() < 0.3 else changed


def _changed_lines(rng: random.Random, lines: list[str]) -> list[str]:
    changed = [line for line in lines if rng.random() > 0.15]
    for _ in range(rng.choice([0, 0, 1, 2])):
        changed.insert(rng.randint(0, len(changed)), rng.choice(LINES))
    return changed


def _wide(pre: dict[str, Any], post: dict[str, Any], device: str) -> list[str]:
    """More than 20 of everything report.md cuts short: unlisted devices, and listed interfaces."""
    for index in range(1, 24):
        name = f"GigabitEthernet0/0/{index}"
        pre["interface"][device]["interfaces"][name] = {"oper_status": "up"}
        post["interface"][device]["interfaces"][name] = {"oper_status": "down"}
    return [f"X{index:02}" for index in range(1, 23)]


def _case(rng: random.Random, *, raw: bool, wide: bool = False) -> tuple[dict, dict, dict]:
    """A loader-valid intent (as its YAML mapping) and two snapshots. With raw, the intent also
    holds what only the loader trims or lowercases: spaces around names and lines, and ` UP `."""
    devices = rng.sample(DEVICES, rng.randint(1, 4))
    everything = devices + rng.sample([name for name in DEVICES if name not in devices], rng.randint(0, 2))
    pre, post = ({name: {} for name in SECTIONS} for _ in range(2))
    for device in everything:
        for snap in (pre, post):
            if rng.random() < 0.9:
                snap["ospf"][device] = {}
        before = _records(rng)
        sides = ((pre, before), (post, _changed_records(rng, before)))
        for snap, records in sides:
            roll = rng.random()
            if roll < 0.06:
                continue
            snap["interface"][device] = {} if roll < 0.12 else {"interfaces": records}
        lines = rng.choices(LINES, k=rng.randint(0, 10))
        for snap, these in ((pre, lines), (post, _changed_lines(rng, lines))):
            roll = rng.random()
            if roll < 0.05:
                continue
            if roll < 0.09:
                snap["config"][device] = {}
            elif roll < 0.12:
                snap["config"][device] = {"running": None}
            else:
                text = rng.choice(SEPARATORS).join(these) + rng.choice(["", "\n"])
                snap["config"][device] = {"running": text}
    for snap in (pre, post):
        for name in ("interface", "config"):
            if rng.random() < 0.04:
                snap[name] = {}
        snap["ospf"].setdefault(everything[0], {})  # the loader refuses a snapshot with no device data
    if wide:
        device = devices[0]
        for snap in (pre, post):
            snap["interface"][device] = {"interfaces": {}}
        for extra in _wide(pre, post, device):
            pre["ospf"][extra] = {}
    intent = _intent(rng, devices, pre, post, raw=raw)
    _mark_admin_state(random.Random(f"enabled {rng.random()}"), pre, post)
    return intent, pre, post


def _mark_admin_state(rng: random.Random, *snaps: dict[str, Any]) -> None:
    """Gives some records an `enabled`: true, false, or null. The others hold none, as every record
    from before ncv stored it. Drawn apart from the rest of the case, and for each record alone, so
    it also differs between two snapshots whose status is the same."""
    for snap in snaps:
        for node in snap["interface"].values():
            for record in node.get("interfaces", {}).values():
                if rng.random() < 0.8:
                    record["enabled"] = rng.choice([True, True, False, False, None])


def _intent(rng: random.Random, devices: list[str], pre: dict, post: dict, *, raw: bool) -> dict[str, Any]:
    seen = sorted(
        {
            name.strip()
            for snap in (pre, post)
            for device in devices
            for name in (snap["interface"].get(device) or {}).get("interfaces", {})
            if name.strip()
        }
        | {"Ethernet0/9"}
    )
    spaced = (lambda text: rng.choice(["", " ", "  "]) + text + rng.choice(["", " "])) if raw else str
    rules = []
    for _ in range(rng.randint(0, 4)):
        rule: dict[str, Any] = {"device": spaced(rng.choice(devices)), "name": spaced(rng.choice(seen))}
        roll = rng.random()
        if roll < 0.65:
            wanted = rng.choice(["up", "down"])
            rule["oper_status"] = (
                rng.choice([wanted, f" {wanted.upper()} ", wanted.title()]) if raw else wanted
            )
        if 0.45 <= roll < 0.85:
            rule["max_crc" if rng.random() < 0.5 else "max_in_errors"] = rng.randint(0, 2)
        rules.append(rule)
    config = {
        kind: [
            {
                "device": spaced(rng.choice(devices)),
                "lines": [spaced(line) for line in rng.sample(RULE_LINES, rng.randint(1, 3))],
            }
            for _ in range(rng.choice([0, 0, 1, 2]))
        ]
        for kind in ("must_include", "must_absent")
    }
    return {
        "intent_id": "random",
        "version": 1,
        "devices": [spaced(device) for device in devices],
        "interfaces": rules,
        "config": config,
    }


def _built(intent: dict[str, Any]) -> Intent:
    """The Intent the loader makes from a mapping that holds nothing it would trim or lowercase."""
    return Intent(
        intent["intent_id"],
        intent["version"],
        tuple(intent["devices"]),
        interfaces=tuple(
            InterfaceRule(
                rule["device"],
                rule["name"],
                max_in_errors=rule.get("max_in_errors"),
                max_crc=rule.get("max_crc"),
                oper_status=rule.get("oper_status"),
            )
            for rule in intent["interfaces"]
        ),
        must_include=tuple(
            ConfigRule(rule["device"], tuple(rule["lines"])) for rule in intent["config"]["must_include"]
        ),
        must_absent=tuple(
            ConfigRule(rule["device"], tuple(rule["lines"])) for rule in intent["config"]["must_absent"]
        ),
    )


def _ordered(value: Any) -> Any:
    """A JSON value with each object as a list of pairs, so that equality also holds the key order."""
    if isinstance(value, dict):
        return [[key, _ordered(item)] for key, item in value.items()]
    if isinstance(value, list):
        return [_ordered(item) for item in value]
    return value


def _section(markdown: str) -> list[str]:
    start = markdown.index(second.HEADING)
    return markdown[start : markdown.index("\n_ncv ", start)].rstrip("\n").split("\n")


def _v_oper_rows(markdown: str) -> list[str]:
    return [row for row in markdown.split("\n") if row.startswith("| `V_OPER` |")]


def _v_oper(findings: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    return [(f["device"], f["path"], f["why"]) for f in findings if f["policy_id"] == "V_OPER"]


# What the random cases must exercise, with how many of the 2000 in-memory cases at least.
SHAPES = {
    "unlisted device": 100,
    "config not compared": 100,
    "config lines counted": 100,
    "interfaces not compared": 100,
    "interface listed": 100,
    "no record on one side": 100,
    "V_OPER": 100,
    "V_OPER on a record marked administratively down": 100,
    "V_OPER on a record not marked administratively down": 100,
    "V_OPER on a record that holds no admin state": 100,
    "counters rule on a listed interface": 100,
    "no status on either side": 100,
    "not compared on one side only": 100,
    "not compared in either snapshot": 100,
    "every device not compared for one reason": 20,
    "backtick in a note": 100,
    "long run of backticks in a note": 100,
    "nothing to show in a note": 100,
    "backtick in a V_OPER row": 100,
    "long run of backticks in a V_OPER row": 100,
    "nothing to show in a V_OPER row": 100,
}


def _shapes(note: dict[str, Any], v_oper_cells: list[tuple]) -> set[str]:
    """What one case exercised, so that a test can show its cases are not all alike. The values a
    report.md writes come from the notes and from the V_OPER findings, each a list of its own."""
    config, status = list(note["config_lines"].values()), list(note["interface_status"].values())
    listed = [change for changes in status if changes for change in changes.values()]
    gone = [
        sides
        for kind in ("config_lines", "interface_status")
        for sides in note["not_compared"][kind].values()
    ]
    whole = [
        second._all_gone(list(note[kind]), note["not_compared"][kind])
        for kind in ("config_lines", "interface_status")
    ]
    noted = [*note["devices"], *(name for changes in status if changes for name in changes)]
    noted += [change[side] for change in listed for side in ("before", "after") if change[side]]
    quoted = [value for cells in v_oper_cells for value in cells[:4] if value is not None]
    found = {
        "unlisted device": bool(note["devices"]),
        "config not compared": None in config,
        "config lines counted": any(counts and (counts["added"] or counts["removed"]) for counts in config),
        "interfaces not compared": None in status,
        "interface listed": bool(listed),
        "no record on one side": any(not (change["in_pre"] and change["in_post"]) for change in listed),
        "V_OPER": bool(v_oper_cells),
        "V_OPER on a record marked administratively down": any(cells[4] is False for cells in v_oper_cells),
        "V_OPER on a record not marked administratively down": any(
            cells[4] is True for cells in v_oper_cells
        ),
        "V_OPER on a record that holds no admin state": any(cells[4] is None for cells in v_oper_cells),
        "counters rule on a listed interface": any(change["counters_rule"] for change in listed),
        "no status on either side": any(note["interface_status_unreported"].values()),
        "not compared on one side only": any(sides["in_pre"] != sides["in_post"] for sides in gone),
        "not compared in either snapshot": any(not (sides["in_pre"] or sides["in_post"]) for sides in gone),
        "every device not compared for one reason": any(whole),
        "backtick in a note": any("`" in value for value in noted),
        "long run of backticks in a note": any("`" * 33 in value for value in noted),
        "nothing to show in a note": any(map(_unseen, noted)),
        "backtick in a V_OPER row": any("`" in value for value in quoted),
        "long run of backticks in a V_OPER row": any("`" * 33 in value for value in quoted),
        "nothing to show in a V_OPER row": any(map(_unseen, quoted)),
    }
    return {kind for kind, seen in found.items() if seen}


def _unseen(value: str) -> bool:
    """A value that shows nothing and that `strip` alone would keep."""
    return bool(value.strip()) and not value.strip("\u3164\u2800 ")


def _word(record: Any) -> str | None:
    """A record's status as two are compared: trimmed and lowercased, or None when there is none."""
    status = record.get("oper_status") if isinstance(record, dict) else None
    if not isinstance(status, str):
        return None
    return status.strip().lower() or None


def _assert_every_name_is_accounted_for(intent: dict[str, Any], pre: dict, post: dict, note: dict) -> None:
    """For each compared device: the interfaces listed, plus those counted as reporting no status
    on either side, plus those with the same status on both sides, are the names in either
    snapshot's interface map that no status rule names. A device not compared has null in both."""
    watched = {
        (rule["device"].strip(), rule["name"].strip())
        for rule in intent["interfaces"]
        if "oper_status" in rule
    }
    for device, listed in note["interface_status"].items():
        silent = note["interface_status_unreported"][device]
        if listed is None:
            assert silent is None, device
            continue
        before, after = (snap["interface"][device]["interfaces"] for snap in (pre, post))
        names = {name for name in before.keys() | after.keys() if (device, name) not in watched}
        words = [(_word(before.get(name)), _word(after.get(name))) for name in names]
        same = sum(1 for was, now in words if was is not None and was == now)
        assert len(listed) + silent + same == len(names), device


@pytest.mark.parametrize(
    ("line", "left_out"),
    [
        ("Current configuration : 4321 bytes", True),
        ("Current configuration : \u0661\u0662 bytes", False),
        ("Current configuration : \uff11\uff12 bytes", False),
        ("Current configuration : 12\u0663 bytes", False),
        ("Current configuration : many bytes", False),
        ("Current configuration : +4321 bytes", False),
        ("Current configuration : 4 321 bytes", False),
        ("Current configuration :  bytes", False),
    ],
)
def test_the_second_reading_leaves_out_the_size_line_only_with_ascii_digits(line, left_out):
    """Its own copy of the rule, written apart from ncv's: IOS writes the size in ASCII digits."""
    assert second._left_out(line) is left_out


@pytest.mark.parametrize(
    ("held", "enabled", "ending"),
    [
        ({"enabled": False}, False, "; the post snapshot marks it administratively down or deleted"),
        ({"enabled": True}, True, "; the post snapshot does not mark it administratively down"),
        ({"enabled": None}, None, ""),
        ({}, None, ""),
        ({"enabled": 0}, None, ""),
        ({"enabled": 1}, None, ""),
        ({"enabled": "false"}, None, ""),
        ({"enabled": []}, None, ""),
    ],
)
def test_the_second_reading_takes_only_true_and_false_as_an_admin_state(held, enabled, ending):
    """Its own copy of the rule, written apart from ncv's. The random snapshots cannot show it,
    since the loader refuses the last four."""
    post = {"interface": {"R1": {"interfaces": {"Ethernet0/3": {"oper_status": "down", **held}}}}}
    (cell,) = second._v_oper_cells([("R1", "Ethernet0/3", "up")], post)
    assert cell[:4] == ("R1", "Ethernet0/3", "up", "down") and cell[4] is enabled
    assert second._v_oper(*cell)[2] == "Ethernet0/3 must be up, is down" + ending


def test_the_second_reading_imports_nothing_from_ncv_and_reads_ncvs_sections():
    tree = ast.parse((ROOT / "tests" / "second_reading.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert sorted(name for name in imported if name.split(".")[0] == "ncv") == []
    assert second.SECTIONS == SECTIONS


# The random snapshots below hold a few names and statuses with backticks and with characters that
# show nothing. Here the two writers of a value, ncv's and the second reading's, are held to each
# other on many more: the length of the fence, the space inside each end, where a long run starts
# and ends, and which characters show nothing.
SPAN_VALUES = [
    "r1",
    "`",
    "``",
    "`a",
    "a`",
    "`a`",
    "a`b",
    "a`b``c```d",
    "` `",
    " ` ",
    "`\u200b",
    "\u00a0`a`\u00a0",
    "a|b",
    "`|`",
    "|`",
    "a\\|b",
    "a\\",
    "\\`",
    "",
    " ",
    "\u200b",
    "x\ny",
    *("`" * run for run in (31, 32, 33, 34, 79, 80, 81, 1000)),
    *(f"R{'`' * run}1" for run in (31, 32, 33, 34, 80, 1000)),
    *(f"{'`' * run} {'`' * run}" for run in (32, 33, 80)),
    *(f"{'`' * 40}{between}{'`' * 40}" for between in ("  ", " a", "a ", " a ", "|", " ` ")),
    *(f"{'`' * 40}{between}{'`' * 40}" for between in (" \u00a0 ", "\u00a0", " \u3164 ", "\u00a0 ")),
    f"{'`' * 40}\u200b{'`' * 40}",
    f"a{'`' * 33}",
    f"{'`' * 33}a",
]
# The edges of each run of characters that show nothing, and the character just outside each end:
# alone, beside a letter, and beside a space.
EDGES = [chr(code) for ends in second.SHOWS_NOTHING for end in ends for code in (end - 1, end, end + 1)]
SPAN_VALUES += [
    f"{before}{char}{after}" for char in EDGES for before, after in (("", ""), ("a", ""), (" ", " "))
]
SPAN_ALPHABET = ["`"] * 12 + ["|", "\\", " "] * 4 + list("ab$@#-1.")
SPAN_ALPHABET += ["\t", "\n", "\u200b", "\u202e", "\u00a0", "\ud800", "\u2028", "\u3164", "\u2800"]
RANDOM_SPANS = 3000


def test_the_two_readings_agree_on_every_character_that_shows_nothing():
    """ncv's pattern against the second reading's list, over every code point: white space and 4,135
    more, among them U+3164, the Hangul filler, and U+2800, the blank Braille pattern."""
    every = "".join(map(chr, range(0x110000)))
    shown = set(ncv_report._SHOWS_NOTHING.sub("", every))
    unseen = {chr(code) for first, last in second.SHOWS_NOTHING for code in range(first, last + 1)}
    assert len(unseen) == 4135 and {"\u3164", "\u2800"} <= unseen
    assert set(every) - shown == unseen | {char for char in every if char.isspace()}


# Unicode's Default_Ignorable_Code_Point property as DerivedCoreProperties.txt of Unicode 17.0 lists
# it: 4,174 code points. `unicodedata` does not give the property, so it is written out. Neither
# reading lists the format characters among them, U+200B for one: each turns those into spaces.
DEFAULT_IGNORABLE = [(0xAD, 0xAD), (0x34F, 0x34F), (0x61C, 0x61C), (0x115F, 0x1160), (0x17B4, 0x17B5)]
DEFAULT_IGNORABLE += [(0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F)]
DEFAULT_IGNORABLE += [(0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0)]
DEFAULT_IGNORABLE += [(0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF)]


def test_every_character_unicode_lists_as_shown_as_nothing_reads_its_placeholder():
    """The README says a value made only of such characters reads its placeholder. Which of them are
    format characters is read from this Python's own Unicode tables, and CI runs three versions of
    them, so every member is tried here, alone and all in one value, in both readings. The second
    reading's list holds nothing but members and U+2800, as its comment says."""
    members = [chr(code) for first, last in DEFAULT_IGNORABLE for code in range(first, last + 1)]
    assert len(members) == len(set(members)) == 4174
    writers = (
        lambda text: ncv_report._code(text, blank="(blank)"),
        lambda text: second._span(text, "(blank)"),
    )
    for writer in writers:
        assert [f"U+{ord(char):04X}" for char in members if writer(char) != "(blank)"] == []
        assert writer("".join(members)) == "(blank)"
        assert writer("".join(members) + "a") != "(blank)"
    listed = {chr(code) for first, last in second.SHOWS_NOTHING for code in range(first, last + 1)}
    assert listed - set(members) == {"\u2800"}


def test_the_second_readings_code_is_ncvs_on_backticks_pipes_long_runs_and_unseen_characters():
    rng = random.Random("code spans")
    values = list(SPAN_VALUES)
    for _ in range(RANDOM_SPANS):
        values.append("".join(rng.choice(SPAN_ALPHABET) for _ in range(rng.randint(0, 12))))
    # Long runs, built on purpose: a value drawn from the alphabet never holds 33 backticks in a row.
    for _ in range(200):
        pieces = [rng.choice(["`" * rng.randint(1, 100), "a", " ", "|", "\u200b"]) for _ in range(5)]
        values.append("".join(pieces))
    for value in values:
        for blank in ("(blank)", "(blank name)"):
            for cell in (False, True):
                ours = ncv_report._code(value, blank=blank, cell=cell)
                assert second._span(value, blank, cell=cell) == ours, (value, cell)
    # The values reach each thing the writers do, so the comparison is not of plain names alone.
    long = f"<code>{'&#96;' * 33}"
    written = [ncv_report._code(value, blank="(blank)", cell=True) for value in values]
    assert sum(text == "(blank)" for text in written) > 50
    assert sum(text.startswith("`` ") or text.startswith("``` ") for text in written) > 200
    assert sum("\\|" in text for text in written) > 200
    assert sum(long in text for text in written) > 100
    assert sum(long in text and "`" in text for text in written) > 100
    assert sum(text.count(long) > 1 for text in written) > 20


def test_ncvs_report_texts_are_the_second_readings_on_random_snapshots_in_memory():
    """The two texts write_report writes, built in memory: report.json's not_checked and V_OPER
    findings, and report.md's section and V_OPER rows. Each case is seeded by its number, so a
    failure names a case that reruns alone."""
    shapes: Counter = Counter()
    for case in range(MEMORY_CASES):
        intent, pre, post = _case(random.Random(f"memory {case}"), raw=False, wide=case % 100 == 0)
        for snap in (pre, post):
            for name, section in snap.items():
                validate_section(name, section, name)
        built = _built(intent)
        want = second.reading(intent, pre, post)
        findings = evaluate(built, pre, post)
        report_json, report_md = report_texts("random", findings, not_checked(built, pre, post))
        payload = json.loads(report_json)
        assert _ordered(payload["not_checked"]) == _ordered(want["not_checked"]), f"case {case}"
        assert _v_oper(payload["findings"]) == want["v_oper"], f"case {case}"
        assert _section(report_md) == second.markdown(want["not_checked"]), f"case {case}"
        assert _v_oper_rows(report_md) == second.v_oper_rows(want["v_oper_cells"]), f"case {case}"
        _assert_every_name_is_accounted_for(intent, pre, post, payload["not_checked"])
        shapes.update(_shapes(want["not_checked"], want["v_oper_cells"]))
    assert {kind: shapes[kind] for kind, least in SHAPES.items() if shapes[kind] < least} == {}, shapes


def _write_case(folder: Path, rng: random.Random, intent: dict, pre: dict, post: dict) -> Path:
    """Writes the two snapshots and the intent. An empty section's file is left out half the time."""
    for side, snap in (("pre", pre), ("post", post)):
        (folder / side).mkdir()
        for name, section in snap.items():
            if section or rng.random() < 0.5:
                (folder / side / f"{name}.json").write_text(json.dumps(section), encoding="utf-8")
    text = yaml.safe_dump(intent, allow_unicode=True)
    assert yaml.safe_load(text) == intent  # the case itself is sound
    (folder / "intent.yaml").write_text(text, encoding="utf-8")
    return folder / "intent.yaml"


@pytest.mark.parametrize("case", range(FILE_CASES))
def test_ncv_diffs_report_is_the_second_readings_on_random_snapshot_files(tmp_path, capsys, case):
    """Through `ncv diff`, with what only the loader sees: names and lines with spaces around them,
    a status rule that asks for ` UP `, and section files left out. The exit code is 1 exactly when
    there are findings, and nothing is printed to stderr."""
    rng = random.Random(f"files {case}")
    intent, pre, post = _case(rng, raw=True, wide=case % 10 == 0)
    intent_path = _write_case(tmp_path, rng, intent, pre, post)
    report = tmp_path / "report"
    args = ["diff", str(tmp_path / "pre"), str(tmp_path / "post"), "--intent", str(intent_path)]
    code = main([*args, "--report", str(report)])
    printed = capsys.readouterr()
    payload = json.loads((report / "report.json").read_text(encoding="utf-8"))
    assert (code, printed.err) == (1 if payload["finding_count"] else 0, "")
    assert json.loads(printed.out)["finding_count"] == payload["finding_count"]
    want = second.read(intent_path, tmp_path / "pre", tmp_path / "post")
    assert _ordered(payload["not_checked"]) == _ordered(want["not_checked"])
    assert _v_oper(payload["findings"]) == want["v_oper"]
    _assert_every_name_is_accounted_for(intent, pre, post, payload["not_checked"])
    markdown = (report / "report.md").read_text(encoding="utf-8")
    assert _section(markdown) == second.markdown(want["not_checked"])
    assert _v_oper_rows(markdown) == second.v_oper_rows(want["v_oper_cells"])


PUBLISHED = list(UNNAMED_CONFIG_CHANGES)


def _published(lab: str, run: str, after: str) -> dict[str, Any]:
    folder = ROOT / "fixtures" / lab
    return second.read(folder / f"intent-{run}.yaml", folder / run / "pre", folder / run / after)


def _checked_in(name: str) -> tuple[dict[str, Any], str]:
    report = json.loads((ART / f"{name}.json").read_text(encoding="utf-8"))
    return report, (ART / f"{name}.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("lab,run", PUBLISHED, ids=_run_ids(PUBLISHED))
def test_the_second_reading_of_each_published_run_is_its_checked_in_report_and_the_pinned_tables(lab, run):
    want = _published(lab, run, "post")
    report, markdown = _checked_in(f"{lab}-{run}-post")
    assert _ordered(report["not_checked"]) == _ordered(want["not_checked"])
    assert _v_oper(report["findings"]) == want["v_oper"]
    assert _section(markdown) == second.markdown(want["not_checked"])
    note = want["not_checked"]
    assert note["devices"] == (["R2"] if (lab, run) in SECOND_PLATFORM else [])
    assert note["config_lines"] == {
        device: {"added": added, "removed": removed}
        for device, (added, removed) in UNNAMED_CONFIG_CHANGES[(lab, run)].items()
    }
    statuses = {
        device: {name: (change["before"], change["after"]) for name, change in changes.items()}
        for device, changes in note["interface_status"].items()
    }
    assert statuses == UNNAMED_STATUS_CHANGES[(lab, run)]
    assert all(
        change["in_pre"] and change["in_post"]
        for changes in note["interface_status"].values()
        for change in changes.values()
    )
    # Every interface record in the published captures reports a status, and every intent device
    # has both its running-config and its interface records in both snapshots.
    assert note["interface_status_unreported"] == dict.fromkeys(UNNAMED_STATUS_CHANGES[(lab, run)], 0)
    assert note["not_compared"] == {"config_lines": {}, "interface_status": {}}


@pytest.mark.parametrize("lab,run", WITH_RESTORED, ids=_run_ids(WITH_RESTORED))
def test_the_second_reading_of_each_published_run_against_restored_counts_and_lists_nothing(lab, run):
    want = _published(lab, run, "restored")
    note = want["not_checked"]
    assert note["devices"] == (["R2"] if (lab, run) in SECOND_PLATFORM else [])
    assert note["config_lines"] == {
        device: {"added": 0, "removed": 0} for device in UNNAMED_CONFIG_CHANGES[(lab, run)]
    }
    assert note["interface_status"] == {device: {} for device in UNNAMED_STATUS_CHANGES[(lab, run)]}
    assert note["interface_status_unreported"] == dict.fromkeys(UNNAMED_STATUS_CHANGES[(lab, run)], 0)
    assert note["not_compared"] == {"config_lines": {}, "interface_status": {}}
    assert want["v_oper"] == []


def test_no_published_capture_leans_on_what_the_two_readings_share():
    """ncv and the second reading both split a running-config where `str.splitlines` does, trim
    names and statuses with `str.strip`, and match names exactly. On the published captures none
    of that decides a count or a list: every running-config breaks its lines with a newline only,
    every interface name is already trimmed, and every status is `up` or `down` as written."""
    configs = sorted((ROOT / "fixtures").glob("**/config.json"))
    interfaces = sorted((ROOT / "fixtures").glob("**/interface.json"))
    assert len(configs) >= 29 and len(interfaces) >= 29
    other_breaks = set("\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")
    for path in configs:
        for node in json.loads(path.read_text(encoding="utf-8")).values():
            assert not other_breaks & set(node["running"]), path
    names, statuses = set(), set()
    for path in interfaces:
        for node in json.loads(path.read_text(encoding="utf-8")).values():
            names |= set(node["interfaces"])
            statuses |= {record["oper_status"] for record in node["interfaces"].values()}
    assert names and all(name == name.strip() for name in names)
    assert statuses == {"up", "down"}


def test_the_second_reading_of_the_srlinux_run_is_its_checked_in_report_with_its_two_v_opers():
    folder = ROOT / "fixtures" / "srlinux-2026-12-23"
    want = second.read(folder / "intent-srlinux.yaml", folder / "pre", folder / "post")
    report, markdown = _checked_in(f"{folder.name}-post")
    assert _ordered(report["not_checked"]) == _ordered(want["not_checked"])
    assert _v_oper(report["findings"]) == want["v_oper"] and len(want["v_oper"]) == 2
    assert _section(markdown) == second.markdown(want["not_checked"])
    assert _v_oper_rows(markdown) == second.v_oper_rows(want["v_oper_cells"])


def test_the_second_reading_of_the_demo_is_its_checked_in_report_with_its_one_v_oper():
    want = second.read(ROOT / "intents" / "demo.yaml", ROOT / "fixtures" / "pre", ROOT / "fixtures" / "post")
    report, markdown = _checked_in("demo-report")
    assert _ordered(report["not_checked"]) == _ordered(want["not_checked"])
    assert _v_oper(report["findings"]) == want["v_oper"] != []
    assert _section(markdown) == second.markdown(want["not_checked"])
    assert _v_oper_rows(markdown) == second.v_oper_rows(want["v_oper_cells"])
