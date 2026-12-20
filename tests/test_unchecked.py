"""What a comparison did not check: devices the intent does not list, and config lines that changed
with no rule naming them. Calculations on snapshots built here, plus one law on the fixtures.

The calculation returns names and counts only. A changed config line can hold a secret, so no test
here puts a config line in an assertion message: each one compares counts or names."""

from __future__ import annotations

from pathlib import Path

import pytest

from ncv.intent import ConfigRule, Intent, load_intent
from ncv.snapshot import load_snapshot
from ncv.unchecked import ConfigChange, ConfigNotCompared, NotChecked, not_checked, skipped_line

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
        devices=("R2",), config=(ConfigChange("R1", 0, 0),)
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
    "pre,post",
    [
        pytest.param(None, BASE, id="no config in pre"),
        pytest.param(BASE, None, id="no config in post"),
        pytest.param(None, None, id="no config in either"),
    ],
)
def test_an_intent_device_without_a_running_config_in_both_snapshots_is_not_compared(pre, post):
    intent = _intent(("R1", "R3"))
    result = not_checked(intent, _snap({"R1": BASE, "R3": pre}), _snap({"R1": BASE, "R3": post}))
    assert result.config == (ConfigChange("R1", 0, 0), ConfigNotCompared("R3"))


@pytest.mark.parametrize("running", [None, 42, ["hostname R3"], {"text": "hostname R3"}])
def test_a_running_config_that_is_not_text_is_not_compared(running):
    pre = _snap({"R3": BASE})
    post = _snap()
    post["config"]["R3"] = {"running": running}
    assert not_checked(_intent(("R3",)), pre, post).config == (ConfigNotCompared("R3"),)


@pytest.mark.parametrize("config", [None, [], ["hostname R3"], "hostname R3", 7])
def test_a_config_section_that_is_not_an_object_is_not_compared(config):
    """The snapshot loader refuses such a section. A snapshot built in code can hold one."""
    post = _snap()
    post["config"] = config
    assert not_checked(_intent(("R3",)), _snap({"R3": BASE}), post).config == (ConfigNotCompared("R3"),)


def test_a_snapshot_with_no_config_section_is_not_compared():
    assert not_checked(_intent(("R3",)), {}, {"ospf": {"R3": {}}}) == NotChecked(
        devices=(), config=(ConfigNotCompared("R3"),)
    )


def test_a_device_with_no_running_key_is_not_compared():
    post = _snap()
    post["config"]["R3"] = {}
    assert not_checked(_intent(("R3",)), _snap({"R3": BASE}), post).config == (ConfigNotCompared("R3"),)


def test_every_intent_device_is_reported_in_intent_order():
    intent = _intent(("R3", "R1", "R2"))
    pre = _snap({"R1": BASE, "R3": BASE})
    post = _snap({"R1": [*BASE, NTP], "R3": BASE})
    assert not_checked(intent, pre, post) == NotChecked(
        devices=(),
        config=(ConfigChange("R3", 0, 0), ConfigChange("R1", 1, 0), ConfigNotCompared("R2")),
    )


def test_the_result_holds_names_and_counts_only():
    """No field can carry a config line: devices are snapshot keys, counts are integers."""
    secret = "username admin secret 9 $9$made.up.hash$notreal"
    intent = _intent(("R1", "R3"))
    result = not_checked(intent, _snap({"R1": BASE}), _snap({"R1": [*BASE, secret], "R9": BASE}))
    assert result == NotChecked(devices=("R9",), config=(ConfigChange("R1", 1, 0), ConfigNotCompared("R3")))
    for change in result.config:
        if isinstance(change, ConfigChange):
            assert type(change.added) is int and type(change.removed) is int


# Laws, on every committed snapshot


def _fixture_runs():
    """(intent, snapshot directories) for the demo and every published lab run."""
    runs = [(ROOT / "intents" / "demo.yaml", [ROOT / "fixtures" / "pre", ROOT / "fixtures" / "post"])]
    for pre in sorted((ROOT / "fixtures").glob("lab-*/*/pre")):
        run = pre.parent
        runs.append((run.parent / f"intent-{run.name}.yaml", [run / c for c in ("pre", "post", "restored")]))
    return runs


def _ids():
    return [intent.stem.removeprefix("intent-") for intent, _ in _fixture_runs()]


@pytest.mark.parametrize("intent,captures", _fixture_runs(), ids=_ids())
def test_a_snapshot_against_itself_counts_nothing(intent, captures):
    intent = load_intent(intent)
    for capture in captures:
        snap = load_snapshot(capture)
        result = not_checked(intent, snap, snap)
        assert all(isinstance(c, ConfigChange) and (c.added, c.removed) == (0, 0) for c in result.config), (
            capture.name
        )


@pytest.mark.parametrize("intent,captures", _fixture_runs(), ids=_ids())
def test_swapping_the_snapshots_swaps_added_and_removed(intent, captures):
    intent = load_intent(intent)
    pre = load_snapshot(captures[0])
    for capture in captures[1:]:
        after = load_snapshot(capture)
        forward, back = not_checked(intent, pre, after), not_checked(intent, after, pre)
        assert forward.devices == back.devices, capture.name
        assert [(c.device, c.added, c.removed) for c in forward.config] == [
            (c.device, c.removed, c.added) for c in back.config
        ], capture.name
