"""What a comparison did not check: devices the intent does not list, config lines that changed
with no rule naming them, and interface statuses that changed with no status rule naming them.
Calculations on snapshots built here, plus laws on the fixtures.

The calculation returns names, counts, and status words, and never a config line. A changed config
line can hold a secret, so no test here puts a config line in an assertion message: each one
compares counts, names, or statuses."""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from ncv.intent import ConfigRule, Intent, InterfaceRule, load_intent
from ncv.policy import evaluate
from ncv.report import report_texts
from ncv.snapshot import load_snapshot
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
    skipped_line,
)

NO_STATUS, NO_RECORD = Unreported.NO_STATUS, Unreported.NO_RECORD
PRE, POST, BOTH = Missing.PRE, Missing.POST, Missing.BOTH

ROOT = Path(__file__).resolve().parents[1]

BASE = [
    "hostname R1",
    "interface Ethernet0/1",
    " ip address 10.0.0.1 255.255.255.0",
    "interface Ethernet0/2",
    " shutdown",
    "router ospf 1",
    " network 10.0.0.0 0.0.0.255 area 0",
]


def _snap(configs=None, **sections):
    """A snapshot with a running-config per device (None leaves the device out of config.json),
    and any other sections given."""
    snap = {"ospf": {}, "bgp": {}, "routing": {}, "interface": {}, "config": {}}
    for device, lines in (configs or {}).items():
        if lines is not None:
            snap["config"][device] = {"running": "\n".join(lines) + "\n"}
    snap.update(sections)
    return snap


def _intent(devices=("R1",), must_include=(), must_absent=()):
    return Intent("t", 1, tuple(devices), must_include=must_include, must_absent=must_absent)


def _counts(pre_lines, post_lines, **intent):
    """(added, removed) for R1 alone."""
    result = not_checked(_intent(**intent), _snap({"R1": pre_lines}), _snap({"R1": post_lines}))
    (change,) = result.config
    assert isinstance(change, ConfigChange)
    return change.added, change.removed


# Devices the intent does not list


def test_a_device_in_either_snapshot_that_the_intent_does_not_list_is_named_once_and_sorted():
    pre = _snap({"R1": BASE, "R9": BASE}, ospf={"R1": {}, "R9": {}})
    post = _snap({"R1": BASE}, bgp={"R1": {}, "A2": {}}, interface={"M5": {}})
    result = not_checked(_intent(), pre, post)
    assert result.devices == ("A2", "M5", "R9")


def test_no_device_is_named_when_the_intent_lists_every_one():
    pre = _snap({"R1": BASE, "R2": BASE}, ospf={"R1": {}, "R2": {}})
    assert not_checked(_intent(("R1", "R2")), pre, pre).devices == ()


def test_an_intent_device_missing_from_both_snapshots_is_not_an_unlisted_device():
    pre = _snap({"R1": BASE})
    assert not_checked(_intent(("R1", "R7")), pre, pre).devices == ()


def test_an_unlisted_devices_config_is_not_counted():
    """The count is for the intent's devices. A device the intent does not list is named, and
    its config change is in no count: the report's line says "on the intent's devices"."""
    pre = _snap({"R1": BASE, "R2": BASE})
    post = _snap({"R1": BASE, "R2": [*BASE, "ntp server 192.0.2.1"]})
    assert not_checked(_intent(), pre, post) == NotChecked(
        devices=("R2",), config=(ConfigChange("R1", 0, 0),), interfaces=(InterfacesNotCompared("R1", BOTH),)
    )


# Config lines that differ and that no rule names, counted with duplicates kept


@pytest.mark.parametrize(
    "post,expected",
    [
        pytest.param([*BASE, "ntp server 192.0.2.1"], (1, 0), id="one line added"),
        pytest.param([line for line in BASE if line != "hostname R1"], (0, 1), id="one line removed"),
        pytest.param([*BASE, "ntp server 192.0.2.1", "ntp server 192.0.2.1"], (2, 0), id="added twice"),
        pytest.param([*BASE[:4], " shutdown", *BASE[4:]], (1, 0), id="shutdown beside another"),
        pytest.param(
            [BASE[0], BASE[1], BASE[3], BASE[2], *BASE[4:]], (0, 0), id="line moved to another block"
        ),
        pytest.param([line.strip() for line in BASE], (0, 0), id="indentation only"),
        pytest.param(
            [*BASE[:2], " ip address 10.0.0.9 255.255.255.0", *BASE[3:]], (1, 1), id="a value changed"
        ),
        pytest.param(list(BASE), (0, 0), id="no change"),
    ],
)
def test_changed_lines_are_counted_as_a_multiset_with_order_and_indentation_ignored(post, expected):
    assert _counts(BASE, post) == expected


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param("", id="blank"),
        pytest.param("   ", id="spaces only"),
        pytest.param("!", id="bang"),
        pytest.param(" !", id="indented bang"),
        pytest.param("! Last configuration change at 10:21:07 UTC Sat Dec 19 2026", id="change stamp"),
        pytest.param("Current configuration : 4321 bytes", id="size line"),
    ],
)
def test_a_skipped_kind_of_line_is_never_counted(extra):
    assert skipped_line(extra)
    assert _counts(BASE, [*BASE, extra]) == (0, 0)
    assert _counts([*BASE, extra], BASE) == (0, 0)


def test_the_size_line_is_skipped_whatever_the_size():
    assert _counts(
        [*BASE, "Current configuration : 1200 bytes"], [*BASE, "Current configuration : 98 bytes"]
    ) == (
        0,
        0,
    )


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param("Current configuration : many bytes", id="size line with words"),
        pytest.param("Current configuration : 4321 bytes free", id="size line with more text"),
        pytest.param("Current configuration", id="size line cut short"),
        # IOS writes the size in ASCII digits, so a size in other decimal digits is not that line.
        pytest.param("Current configuration : \u0661\u0662 bytes", id="size in Arabic-Indic digits"),
        pytest.param("Current configuration : \uff11\uff12 bytes", id="size in fullwidth digits"),
        pytest.param("Current configuration : 12\u0663 bytes", id="size ending in a non-ASCII digit"),
        pytest.param("Current configuration : +4321 bytes", id="size with a sign"),
        pytest.param("Current configuration : 4 321 bytes", id="size with a space in it"),
        pytest.param("Current configuration :  bytes", id="size line with no size"),
        pytest.param("description link to R3 !", id="bang inside"),
        pytest.param("banner motd ^C keep out! ^C", id="bang in a banner"),
    ],
)
def test_a_line_that_only_looks_like_a_skipped_kind_is_counted(extra):
    assert not skipped_line(extra)
    assert _counts(BASE, [*BASE, extra]) == (1, 0)


# Lines a config rule names


NTP = "ntp server 192.0.2.1"


@pytest.mark.parametrize("kind", ["must_include", "must_absent"])
def test_a_line_a_rule_names_for_that_device_is_left_out_when_it_appears_or_vanishes(kind):
    rule = {kind: (ConfigRule("R1", (NTP,)),)}
    assert _counts(BASE, [*BASE, NTP], **rule) == (0, 0)
    assert _counts([*BASE, NTP], BASE, **rule) == (0, 0)


def test_the_same_line_on_a_device_no_rule_names_it_for_is_counted():
    intent = _intent(("R1", "R3"), must_include=(ConfigRule("R1", (NTP,)),))
    pre = _snap({"R1": BASE, "R3": BASE})
    post = _snap({"R1": [*BASE, NTP], "R3": [*BASE, NTP]})
    assert not_checked(intent, pre, post).config == (ConfigChange("R1", 0, 0), ConfigChange("R3", 1, 0))


def test_a_second_copy_of_a_named_line_is_counted_because_the_rule_cannot_see_it():
    """A config rule compares a set of lines, so a named line that stays present in both
    snapshots, with one copy more or fewer, gives no finding. That change is counted."""
    rule = {"must_include": (ConfigRule("R1", (NTP,)),)}
    assert _counts([*BASE, NTP], [*BASE, NTP, NTP], **rule) == (1, 0)
    assert _counts([*BASE, NTP, NTP], [*BASE, NTP], **rule) == (0, 1)


# A config that is not in both snapshots is not compared, never "no change"


@pytest.mark.parametrize(
    "pre,post,missing",
    [
        pytest.param(None, BASE, PRE, id="no config in pre"),
        pytest.param(BASE, None, POST, id="no config in post"),
        pytest.param(None, None, BOTH, id="no config in either"),
    ],
)
def test_an_intent_device_without_a_running_config_in_both_snapshots_is_not_compared(pre, post, missing):
    """And the result says which snapshot lacks it."""
    intent = _intent(("R1", "R3"))
    result = not_checked(intent, _snap({"R1": BASE, "R3": pre}), _snap({"R1": BASE, "R3": post}))
    assert result.config == (ConfigChange("R1", 0, 0), ConfigNotCompared("R3", missing))


@pytest.mark.parametrize("running", [None, 42, ["hostname R3"], {"text": "hostname R3"}])
def test_a_running_config_that_is_not_text_is_not_compared(running):
    pre = _snap({"R3": BASE})
    post = _snap()
    post["config"]["R3"] = {"running": running}
    assert not_checked(_intent(("R3",)), pre, post).config == (ConfigNotCompared("R3", POST),)


@pytest.mark.parametrize("config", [None, [], ["hostname R3"], "hostname R3", 7])
def test_a_config_section_that_is_not_an_object_is_not_compared(config):
    """The snapshot loader refuses such a section. A snapshot built in code can hold one."""
    post = _snap()
    post["config"] = config
    assert not_checked(_intent(("R3",)), _snap({"R3": BASE}), post).config == (ConfigNotCompared("R3", POST),)


def test_a_snapshot_with_no_config_section_is_not_compared():
    assert not_checked(_intent(("R3",)), {}, {"ospf": {"R3": {}}}) == NotChecked(
        devices=(), config=(ConfigNotCompared("R3", BOTH),), interfaces=(InterfacesNotCompared("R3", BOTH),)
    )


def test_a_device_with_no_running_key_is_not_compared():
    post = _snap()
    post["config"]["R3"] = {}
    assert not_checked(_intent(("R3",)), _snap({"R3": BASE}), post).config == (ConfigNotCompared("R3", POST),)


def test_every_intent_device_is_reported_in_intent_order():
    intent = _intent(("R3", "R1", "R2"))
    pre = _snap({"R1": BASE, "R3": BASE})
    post = _snap({"R1": [*BASE, NTP], "R3": BASE})
    assert not_checked(intent, pre, post) == NotChecked(
        devices=(),
        config=(ConfigChange("R3", 0, 0), ConfigChange("R1", 1, 0), ConfigNotCompared("R2", BOTH)),
        interfaces=(
            InterfacesNotCompared("R3", BOTH),
            InterfacesNotCompared("R1", BOTH),
            InterfacesNotCompared("R2", BOTH),
        ),
    )


def test_the_result_holds_no_config_line():
    """No field can carry a config line: devices are snapshot keys, counts are integers. These
    snapshots hold no interface data, so the interface note compares nothing."""
    secret = "username admin secret 9 $9$made.up.hash$notreal"
    intent = _intent(("R1", "R3"))
    result = not_checked(intent, _snap({"R1": BASE}), _snap({"R1": [*BASE, secret], "R9": BASE}))
    assert result == NotChecked(
        devices=("R9",),
        config=(ConfigChange("R1", 1, 0), ConfigNotCompared("R3", BOTH)),
        interfaces=(InterfacesNotCompared("R1", BOTH), InterfacesNotCompared("R3", BOTH)),
    )
    for change in result.config:
        if isinstance(change, ConfigChange):
            assert type(change.added) is int and type(change.removed) is int


# Interfaces whose status differs and that no status rule names

ETH = "Ethernet0/3"
ABSENT = object()  # no record of the interface in that snapshot


def _statuses(records, device="R1"):
    """A snapshot in which the device holds one record per interface. A record given as text or
    None is a record with that oper_status, ABSENT leaves the interface out, and a dict is the
    record itself."""
    built = {
        name: record if isinstance(record, dict) else {"oper_status": record}
        for name, record in records.items()
        if record is not ABSENT
    }
    return _snap(interface={device: {"interfaces": built}})


def _intent_with(*rules, devices=("R1",)):
    return Intent("t", 1, tuple(devices), interfaces=tuple(rules))


def _changes(pre, post, rules=()):
    """What the interface note lists for R1, the intent's one device."""
    (entry,) = not_checked(_intent_with(*rules), pre, post).interfaces
    assert isinstance(entry, InterfaceChanges), entry
    return entry.changes


def test_a_status_that_changed_on_an_intent_device_with_no_rule_is_listed():
    result = not_checked(_intent(), _statuses({ETH: "up"}), _statuses({ETH: "down"}))
    assert result.interfaces == (InterfaceChanges("R1", (StatusChange(ETH, "up", "down"),)),)


@pytest.mark.parametrize("wanted", ["up", "down"])
def test_a_status_rule_on_the_interface_leaves_it_out_whether_the_rule_passes_or_fails(wanted):
    """A status rule reads the post status and gives V_OPER unless it matches, so the status is
    checked either way."""
    rule = InterfaceRule("R1", ETH, oper_status=wanted)
    pre, post = _statuses({ETH: "up"}), _statuses({ETH: "down"})
    assert _changes(pre, post, [rule]) == ()
    fired = [f.policy_id for f in evaluate(_intent_with(rule), pre, post) if f.policy_id == "V_OPER"]
    assert fired == (["V_OPER"] if wanted == "up" else [])


def test_a_rule_that_names_only_counters_does_not_name_the_status():
    """The interface is listed, marked as one a rule checks the counters of."""
    rule = InterfaceRule("R1", ETH, max_in_errors=0, max_crc=0)
    assert _changes(_statuses({ETH: "up"}), _statuses({ETH: "down"}), [rule]) == (
        StatusChange(ETH, "up", "down", counters_rule=True),
    )


@pytest.mark.parametrize(
    "rules,marked",
    [
        pytest.param([InterfaceRule("R1", ETH, max_crc=0)], True, id="a counters rule"),
        pytest.param([InterfaceRule("R1", ETH)], True, id="a rule that names only the interface"),
        pytest.param(
            [InterfaceRule("R1", ETH, max_crc=1), InterfaceRule("R1", ETH, max_in_errors=2)],
            True,
            id="two counters rules",
        ),
        pytest.param([], False, id="no rule"),
        pytest.param([InterfaceRule("R2", ETH, max_crc=0)], False, id="a rule on another device"),
        pytest.param(
            [InterfaceRule("R1", "ethernet0/3", max_crc=0)], False, id="the name spelled another way"
        ),
        pytest.param(
            [InterfaceRule("R1", "Ethernet0/1", max_crc=0)], False, id="a rule on another interface"
        ),
    ],
)
def test_a_listed_interface_is_marked_when_an_interface_rule_for_it_checks_its_counters(rules, marked):
    """A rule that names neither a counter nor a status checks both counters against 0, so it is
    a counters rule too. Names match exactly, as the policy's lookup does."""
    pre = _snap(interface={device: {"interfaces": {ETH: {"oper_status": "up"}}} for device in ("R1", "R2")})
    post = _snap(
        interface={device: {"interfaces": {ETH: {"oper_status": "down"}}} for device in ("R1", "R2")}
    )
    entry = not_checked(_intent_with(*rules, devices=("R1", "R2")), pre, post).interfaces[0]
    assert entry == InterfaceChanges("R1", (StatusChange(ETH, "up", "down", counters_rule=marked),))


@pytest.mark.parametrize("first_is_status", [True, False], ids=["status rule first", "counters rule first"])
def test_two_rules_on_one_interface_name_its_status_when_one_of_them_is_a_status_rule(first_is_status):
    rules = [InterfaceRule("R1", ETH, max_crc=0), InterfaceRule("R1", ETH, oper_status="up")]
    if first_is_status:
        rules.reverse()
    assert _changes(_statuses({ETH: "up"}), _statuses({ETH: "down"}), rules) == ()


def test_a_status_rule_on_another_device_does_not_name_the_interface():
    pre = _snap(interface={device: {"interfaces": {ETH: {"oper_status": "up"}}} for device in ("R1", "R2")})
    post = _snap(
        interface={device: {"interfaces": {ETH: {"oper_status": "down"}}} for device in ("R1", "R2")}
    )
    intent = _intent_with(InterfaceRule("R2", ETH, oper_status="up"), devices=("R1", "R2"))
    assert not_checked(intent, pre, post).interfaces == (
        InterfaceChanges("R1", (StatusChange(ETH, "up", "down"),)),
        InterfaceChanges("R2", ()),
    )


@pytest.mark.parametrize(
    "rule_name,key",
    [
        pytest.param("ethernet0/3", ETH, id="other case in the rule"),
        pytest.param(ETH, f" {ETH}", id="spaces around the snapshot key"),
    ],
)
def test_a_rule_that_spells_the_name_another_way_does_not_name_the_interface(rule_name, key):
    """Names match exactly, as the policy's lookup does. The interface is listed, and the rule
    finds no record under its own spelling, so it gives V_OPER for missing evidence. Both hold."""
    rule = InterfaceRule("R1", rule_name, oper_status="up")
    pre, post = _statuses({key: "up"}), _statuses({key: "down"})
    assert _changes(pre, post, [rule]) == (StatusChange(key, "up", "down"),)
    oper = [f for f in evaluate(_intent_with(rule), pre, post) if f.policy_id == "V_OPER"]
    assert [f.why for f in oper] == [f"{rule_name}: required oper_status evidence missing"]


@pytest.mark.parametrize(
    "before,after",
    [("up", " UP "), ("Down", "down"), ("down\t", "DOWN"), (" Up", "up ")],
)
def test_a_status_that_differs_only_in_case_or_spaces_is_not_listed(before, after):
    assert _changes(_statuses({ETH: before}), _statuses({ETH: after})) == ()


UNREPORTED = [
    pytest.param(None, NO_STATUS, id="null status"),
    pytest.param("", NO_STATUS, id="empty status"),
    pytest.param("  \t", NO_STATUS, id="blank status"),
    pytest.param({"in_errors": 0}, NO_STATUS, id="no status key"),
    pytest.param(ABSENT, NO_RECORD, id="no record"),
]


@pytest.mark.parametrize("record,kind", UNREPORTED)
def test_a_status_reported_on_one_side_only_is_listed_with_the_kind_of_gap(record, kind):
    other = {"Ethernet0/0": "up"}  # keeps the interface map from being empty
    assert _changes(_statuses({**other, ETH: "up"}), _statuses({**other, ETH: record})) == (
        StatusChange(ETH, "up", kind),
    )
    assert _changes(_statuses({**other, ETH: record}), _statuses({**other, ETH: "down"})) == (
        StatusChange(ETH, kind, "down"),
    )


@pytest.mark.parametrize(
    "before,after",
    [(None, None), (None, ABSENT), (ABSENT, ""), (ABSENT, ABSENT)],
    ids=["no status, no status", "no status, no record", "no record, no status", "no record, no record"],
)
def test_a_status_reported_on_neither_side_is_not_listed(before, after):
    """Two snapshots that both hold nothing do not differ, so ncv cannot tell whether it changed."""
    other = {"Ethernet0/0": "up"}
    assert _changes(_statuses({**other, ETH: before}), _statuses({**other, ETH: after})) == ()


def _unreported(pre, post, rules=()):
    (entry,) = not_checked(_intent_with(*rules), pre, post).interfaces
    assert isinstance(entry, InterfaceChanges), entry
    return entry.unreported


@pytest.mark.parametrize(
    "before,after",
    [(None, None), (None, ABSENT), (ABSENT, ""), ("  \t", {"in_errors": 0}), (7, None)],
    ids=[
        "no status, no status",
        "no status, no record",
        "no record, no status",
        "blank, no key",
        "number, null",
    ],
)
def test_an_interface_with_no_status_on_either_side_is_counted(before, after):
    """It is not listed, so the count keeps a device whose records carry no status from reading
    as unchanged. A missing record counts as no status."""
    other = {"Ethernet0/0": "up"}
    pre, post = _statuses({**other, ETH: before}), _statuses({**other, ETH: after})
    assert (_changes(pre, post), _unreported(pre, post)) == ((), 1)


def test_the_count_leaves_out_listed_interfaces_unchanged_ones_and_a_name_a_status_rule_names():
    """Each name in either interface map that no status rule names is listed, counted, or reads
    the same status on both sides. A status rule's interface is none of the three: the rule gives
    V_OPER when the post status is missing."""
    pre = _statuses({"E1": None, "E2": None, "E3": "up", "E4": "up", "E5": None, "E6": ABSENT})
    post = _statuses({"E1": None, "E2": ABSENT, "E3": "down", "E4": " UP ", "E5": None, "E6": ""})
    rule = InterfaceRule("R1", "E5", oper_status="up")
    assert _changes(pre, post, [rule]) == (StatusChange("E3", "up", "down"),)
    assert _unreported(pre, post, [rule]) == 3  # E1, E2, E6
    assert _unreported(pre, post) == 4  # and E5, once no status rule names it
    fired = [f.why for f in evaluate(_intent_with(rule), pre, post) if f.policy_id == "V_OPER"]
    assert fired == ["E5: required oper_status evidence missing"]


def test_a_device_whose_records_all_report_a_status_counts_zero():
    assert _unreported(_statuses({ETH: "up", "Loopback0": "up"}), _statuses({ETH: "down"})) == 0


def test_swapping_built_snapshots_swaps_the_missing_side_and_keeps_the_mark_and_the_count():
    rule = InterfaceRule("R1", ETH, max_crc=0)
    intent = _intent_with(rule, devices=("R1", "R2"))
    pre = _snap(interface={"R1": {"interfaces": {ETH: {"oper_status": "up"}, "E9": {}}}})
    post = _snap(
        interface={"R1": {"interfaces": {ETH: {"oper_status": "down"}}}, "R2": {"interfaces": {}}},
    )
    forward, back = not_checked(intent, pre, post), not_checked(intent, post, pre)
    assert forward.interfaces == (
        InterfaceChanges("R1", (StatusChange(ETH, "up", "down", counters_rule=True),), unreported=1),
        InterfacesNotCompared("R2", PRE),
    )
    assert forward.interfaces == tuple(_swapped(entry) for entry in back.interfaces)


@pytest.mark.parametrize(
    "record",
    [
        pytest.param({"oper_status": 7}, id="status is a number"),
        pytest.param({"oper_status": True}, id="status is a boolean"),
        pytest.param({"oper_status": ["up"]}, id="status is a list"),
        pytest.param("up", id="record is text"),
        pytest.param(None, id="record is null"),
        pytest.param(["up"], id="record is a list"),
    ],
)
def test_a_status_that_is_not_text_or_a_record_that_is_not_an_object_reads_as_no_status(record):
    """The snapshot loader refuses both. A snapshot built in code can hold them, and the policy
    reads them as missing evidence too."""
    post = _snap(interface={"R1": {"interfaces": {ETH: record}}})
    assert _changes(_statuses({ETH: "up"}), post) == (StatusChange(ETH, "up", NO_STATUS),)


def test_the_captured_text_is_trimmed_and_keeps_its_case():
    assert _changes(_statuses({ETH: " Up\t"}), _statuses({ETH: "DOWN "})) == (
        StatusChange(ETH, "Up", "DOWN"),
    )


def test_an_unlisted_devices_status_change_is_not_listed():
    """An unlisted device is named in the first note, and nothing on it is compared."""
    both = {"R1": {"interfaces": {ETH: {"oper_status": "up"}}}}
    pre = _snap(interface={**both, "R2": {"interfaces": {ETH: {"oper_status": "up"}}}})
    post = _snap(interface={**both, "R2": {"interfaces": {ETH: {"oper_status": "down"}}}})
    result = not_checked(_intent(), pre, post)
    assert result.devices == ("R2",)
    assert result.interfaces == (InterfaceChanges("R1", ()),)


@pytest.mark.parametrize(
    "before,after",
    [
        pytest.param({"enabled": True}, {"enabled": False}, id="true to false"),
        pytest.param({"enabled": False}, {"enabled": True}, id="false to true"),
        pytest.param({"enabled": None}, {"enabled": False}, id="null to false"),
        pytest.param({}, {"enabled": True}, id="an older pre capture"),
        pytest.param({"enabled": True}, {}, id="an older post capture"),
    ],
)
def test_an_admin_state_that_changes_alone_changes_no_byte_of_the_report(before, after):
    """`enabled` differs and oper_status does not, on an interface under a status rule, one under a
    counters rule, and one no rule names. The report is the one the same pair gives without it."""
    names = ("Ethernet0/1", "Ethernet0/2", ETH)
    intent = _intent_with(
        InterfaceRule("R1", "Ethernet0/1", oper_status="up"), InterfaceRule("R1", "Ethernet0/2", max_crc=0)
    )

    def side(status, **enabled):
        record = {"oper_status": status, "in_errors": 0, "crc": 0, **enabled}
        return _statuses({name: dict(record) for name in names})

    def texts(pre, post):
        return report_texts("t", evaluate(intent, pre, post), not_checked(intent, pre, post))

    pre, post = side("up", **before), side("up", **after)
    assert evaluate(intent, pre, post) == []
    assert _changes(pre, post, intent.interfaces) == ()
    assert texts(pre, post) == texts(side("up"), side("up"))


WITH_R1 = {"R1": {"interfaces": {ETH: {"oper_status": "up"}}}}


@pytest.mark.parametrize(
    "section",
    [
        pytest.param({}, id="device not in the section"),
        pytest.param(None, id="section is null"),
        pytest.param([WITH_R1], id="section is a list"),
        pytest.param({"R1": "up"}, id="node is text"),
        pytest.param({"R1": None}, id="node is null"),
        pytest.param({"R1": {"Ethernet0/3": {"oper_status": "up"}}}, id="node without interfaces"),
        pytest.param({"R1": {"interfaces": [ETH]}}, id="interfaces is a list"),
        pytest.param({"R1": {"interfaces": None}}, id="interfaces is null"),
    ],
)
@pytest.mark.parametrize("side", ["pre", "post"])
def test_an_intent_device_without_interface_records_in_both_snapshots_is_not_compared(section, side):
    """And the result says which snapshot lacks them."""
    snaps = {"pre": _snap(interface=WITH_R1), "post": _snap(interface=WITH_R1)}
    snaps[side]["interface"] = section
    missing = PRE if side == "pre" else POST
    assert not_checked(_intent(), snaps["pre"], snaps["post"]).interfaces == (
        InterfacesNotCompared("R1", missing),
    )
    snaps["pre" if side == "post" else "post"]["interface"] = section
    assert not_checked(_intent(), snaps["pre"], snaps["post"]).interfaces == (
        InterfacesNotCompared("R1", BOTH),
    )


def test_a_snapshot_with_no_interface_section_is_not_compared():
    assert not_checked(_intent(), {"ospf": {"R1": {}}}, _snap(interface=WITH_R1)).interfaces == (
        InterfacesNotCompared("R1", PRE),
    )


def test_a_capture_without_interface_data_leaves_every_intent_device_not_compared():
    """A capture taken with --features and no interface writes interface.json as {}."""
    pre, post = _snap({"R1": BASE, "R3": BASE}), _snap({"R1": BASE, "R3": BASE})
    assert (pre["interface"], post["interface"]) == ({}, {})
    assert not_checked(_intent(("R1", "R3")), pre, post).interfaces == (
        InterfacesNotCompared("R1", BOTH),
        InterfacesNotCompared("R3", BOTH),
    )


def test_an_empty_interface_map_on_both_sides_is_compared_with_no_change():
    empty = _snap(interface={"R1": {"interfaces": {}}})
    assert not_checked(_intent(), empty, empty).interfaces == (InterfaceChanges("R1", ()),)


def test_an_empty_interface_map_on_one_side_lists_every_interface_of_the_other():
    empty = _statuses({})
    full = _statuses({"Loopback0": "up", ETH: "down", "Ethernet0/1": None})
    assert _changes(empty, full) == (
        StatusChange(ETH, NO_RECORD, "down"),
        StatusChange("Loopback0", NO_RECORD, "up"),
    )
    assert _changes(full, empty) == (
        StatusChange(ETH, "down", NO_RECORD),
        StatusChange("Loopback0", "up", NO_RECORD),
    )


def test_every_intent_device_has_one_entry_in_intent_order_and_changes_are_sorted_by_name():
    """The snapshot and intent orders here are not the sorted ones, so a test that passes has
    sorted the names and kept the intent's order."""
    pre = _snap(
        interface={
            "R3": {"interfaces": {"Tunnel0": {"oper_status": "up"}, ETH: {"oper_status": "up"}}},
            "R1": {"interfaces": {"Ethernet0/10": {"oper_status": "up"}}},
        }
    )
    post = _snap(
        interface={
            "R3": {"interfaces": {"Loopback5": {"oper_status": "up"}, ETH: {"oper_status": "down"}}},
            "R1": {"interfaces": {"Ethernet0/10": {"oper_status": "down"}}},
        }
    )
    assert not_checked(_intent(("R3", "R2", "R1")), pre, post).interfaces == (
        InterfaceChanges(
            "R3",
            (
                StatusChange(ETH, "up", "down"),
                StatusChange("Loopback5", NO_RECORD, "up"),
                StatusChange("Tunnel0", "up", NO_RECORD),
            ),
        ),
        InterfacesNotCompared("R2", BOTH),
        InterfaceChanges("R1", (StatusChange("Ethernet0/10", "up", "down"),)),
    )


def test_changes_are_in_plain_string_order_of_the_interface_name():
    """Capitals come before small letters, and Ethernet0/10 before Ethernet0/2. The order does not
    follow the snapshot's, and it is not a numeric or caseless one."""
    names = ["ethernet0/1", "Loopback0", "Ethernet0/2", "Ethernet0/10", "Ethernet0/1.100"]
    changes = _changes(_statuses(dict.fromkeys(names, "up")), _statuses(dict.fromkeys(names, "down")))
    assert [change.interface for change in changes] == [
        "Ethernet0/1.100",
        "Ethernet0/10",
        "Ethernet0/2",
        "Loopback0",
        "ethernet0/1",
    ]


def test_the_interface_note_holds_interface_names_and_status_text_and_no_config_line():
    """The config changes on R1 and its secret line stay counts. The interface note carries only
    the snapshot's interface names and its oper_status text."""
    secret = "username admin secret 9 $9$made.up.hash$notreal"
    pre = _snap({"R1": BASE}, interface={"R1": {"interfaces": {ETH: {"oper_status": "up"}}}})
    post = _snap({"R1": [*BASE, secret]}, interface={"R1": {"interfaces": {ETH: {"oper_status": "down"}}}})
    result = not_checked(_intent(), pre, post)
    assert result.config == (ConfigChange("R1", 1, 0),)
    assert result.interfaces == (InterfaceChanges("R1", (StatusChange(ETH, "up", "down"),)),)
    leaked = secret in repr(result)
    assert not leaked


# Laws, on every committed snapshot


def _fixture_runs():
    """(intent, snapshot directories) for the demo, every published run in the Cisco sandbox, and every
    run of the SR Linux lab."""
    runs = [(ROOT / "intents" / "demo.yaml", [ROOT / "fixtures" / "pre", ROOT / "fixtures" / "post"])]
    for pre in sorted((ROOT / "fixtures").glob("lab-*/*/pre")):
        run = pre.parent
        runs.append(
            (
                run.parent / f"intent-{run.name}.yaml",
                [run / c for c in ("pre", "post", "restored") if (run / c).is_dir()],
            )
        )
    for srl in sorted((ROOT / "fixtures").glob("srlinux-*")):
        runs.append((srl / "intent-srlinux.yaml", [srl / c for c in ("pre", "post", "restored")]))
    return runs


def test_the_two_laws_below_read_every_published_run():
    """A published run is a folder under fixtures/ whose pre/ holds a SOURCE.json, whatever lab it is
    from. One that _fixture_runs does not find would pass both laws by in silence."""
    read = {captures[0] for _, captures in _fixture_runs()[1:]}
    assert read == {path.parent for path in (ROOT / "fixtures").rglob("pre/SOURCE.json")}


def _ids():
    """Each run's name, with its lab day in front for a published run, since two runs on
    different days share the name second-platform-cat8000v."""
    return [
        intent.stem.removeprefix("intent-")
        if intent.parent.name == "intents"
        else f"{intent.parent.name.removeprefix('lab-')}-{intent.stem.removeprefix('intent-')}"
        for intent, _ in _fixture_runs()
    ]


@pytest.mark.parametrize("intent,captures", _fixture_runs(), ids=_ids())
def test_a_snapshot_against_itself_counts_and_lists_nothing(intent, captures):
    intent = load_intent(intent)
    for capture in captures:
        snap = load_snapshot(capture)
        result = not_checked(intent, snap, snap)
        assert all(isinstance(c, ConfigChange) and (c.added, c.removed) == (0, 0) for c in result.config), (
            capture.name
        )
        assert result.interfaces == tuple(InterfaceChanges(device, ()) for device in intent.devices), (
            capture.name
        )


def _swapped(entry):
    """The entry the swapped snapshots give: before and after trade places, and so do the sides a
    device not compared lacks. The counters mark and the count of interfaces with no status stay."""
    if isinstance(entry, InterfacesNotCompared):
        return InterfacesNotCompared(entry.device, {PRE: POST, POST: PRE, BOTH: BOTH}[entry.missing])
    return InterfaceChanges(
        entry.device,
        tuple(StatusChange(c.interface, c.after, c.before, c.counters_rule) for c in entry.changes),
        entry.unreported,
    )


@pytest.mark.parametrize("intent,captures", _fixture_runs(), ids=_ids())
def test_swapping_the_snapshots_swaps_added_and_removed_and_before_and_after(intent, captures):
    intent = load_intent(intent)
    pre = load_snapshot(captures[0])
    for capture in captures[1:]:
        after = load_snapshot(capture)
        forward, back = not_checked(intent, pre, after), not_checked(intent, after, pre)
        assert forward.devices == back.devices, capture.name
        assert [(c.device, c.added, c.removed) for c in forward.config] == [
            (c.device, c.removed, c.added) for c in back.config
        ], capture.name
        assert forward.interfaces == tuple(_swapped(entry) for entry in back.interfaces), capture.name


# The note against the status rule. Each value is one record's oper_status in a snapshot: two
# words in other cases and with spaces, null, blank, no record, a third word, a number, and a
# word with an invisible character in it.
STATUS_VALUES = {
    "up": "up",
    "down": "down",
    "UP with spaces": " UP ",
    "Down": "Down",
    "null": None,
    "empty": "",
    "blank": "  ",
    "no record": ABSENT,
    "third word": "testing",
    "number": 7,
    "up with an invisible character": "up\u200b",
}


def _one(status):
    return _statuses({ETH: status})


def _word(status):
    """What a status counts as when two are compared: its word, or None when there is none."""
    return status.strip().lower() if isinstance(status, str) and status.strip() else None


@pytest.mark.parametrize(
    "before,after",
    [
        pytest.param(STATUS_VALUES[a], STATUS_VALUES[b], id=f"{a}, {b}")
        for a, b in itertools.product(STATUS_VALUES, repeat=2)
    ],
)
def test_the_note_lists_an_interface_exactly_when_a_rule_wanting_its_pre_status_fails(before, after):
    """Where the pre status reads up or down, a status-only rule can want it. The interface is
    listed exactly when that rule gives V_OPER, and with the rule in the intent the note lists
    nothing. Swapping the snapshots swaps before and after, which carries the law to a pre status
    no rule can want when the post status reads up or down. No rule reaches a pair with neither
    word, so every pair is also held to the plain reading: listed exactly when the two words
    differ."""
    listed = _changes(_one(before), _one(after))
    swapped = _changes(_one(after), _one(before))
    assert swapped == tuple(StatusChange(c.interface, c.after, c.before) for c in listed)
    assert bool(listed) == (_word(before) != _word(after))
    for status, other in ((before, after), (after, before)):
        wanted = _word(status)
        if wanted not in ("up", "down"):
            continue
        rule = InterfaceRule("R1", ETH, oper_status=wanted)
        fired = [
            f for f in evaluate(_intent_with(rule), _one(status), _one(other)) if f.policy_id == "V_OPER"
        ]
        assert bool(fired) == bool(listed)
        assert _changes(_one(status), _one(other), [rule]) == ()
