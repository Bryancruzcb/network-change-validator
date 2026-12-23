"""The readers every rule and note shares: a device's running-config lines, its interface
records, and an interface record's reported status and admin state.

Snapshots here are built in code, so they can hold shapes the loader refuses. Each reader reads
such a shape as no evidence. No assertion here prints a config line of a published capture.
"""

from __future__ import annotations

import pytest

from ncv.evidence import interface_records, marked_enabled, reported_status, running_lines
from ncv.policy import _config_lines


@pytest.mark.parametrize(
    "running,lines",
    [
        pytest.param("a\nb\n", ["a", "b"], id="newline"),
        pytest.param("a\r\nb", ["a", "b"], id="crlf"),
        pytest.param("a\rb", ["a", "b"], id="carriage return"),
        pytest.param("a\x0cb", ["a", "b"], id="form feed"),
        pytest.param("a\u2028b", ["a", "b"], id="line separator"),
        pytest.param("a\x85b", ["a", "b"], id="next line"),
        pytest.param("  a  \n\tb\n \n", ["a", "b", ""], id="trimmed"),
        pytest.param("b\na\nb", ["b", "a", "b"], id="order and copies kept"),
        pytest.param("", [], id="empty"),
    ],
)
def test_running_lines_splits_where_str_splitlines_does_and_trims_each_line(running, lines):
    snap = {"config": {"R1": {"running": running}}}
    assert running_lines(snap, "R1") == lines
    assert running_lines(snap, "R1") == [line.strip() for line in running.splitlines()]


ODD_CONFIG = [
    pytest.param({}, id="no config section"),
    pytest.param({"config": None}, id="section null"),
    pytest.param({"config": ["R1"]}, id="section a list"),
    pytest.param({"config": "R1"}, id="section text"),
    pytest.param({"config": {}}, id="device absent"),
    pytest.param({"config": {"R1": None}}, id="node null"),
    pytest.param({"config": {"R1": "hostname R1"}}, id="node text"),
    pytest.param({"config": {"R1": ["running"]}}, id="node a list"),
    pytest.param({"config": {"R1": {}}}, id="no running key"),
    pytest.param({"config": {"R1": {"running": None}}}, id="running null"),
    pytest.param({"config": {"R1": {"running": 5}}}, id="running a number"),
    pytest.param({"config": {"R1": {"running": ["hostname R1"]}}}, id="running a list"),
]


@pytest.mark.parametrize("snap", ODD_CONFIG)
def test_a_snapshot_with_no_running_config_text_for_the_device_gives_no_lines(snap):
    assert running_lines(snap, "R1") is None
    assert _config_lines(snap, "R1") is None


def test_the_policys_config_reader_is_the_set_of_the_shared_lines():
    snap = {"config": {"R1": {"running": " b\na \nb\n"}}}
    assert _config_lines(snap, "R1") == {"a", "b"} == set(running_lines(snap, "R1"))


ODD_INTERFACES = [
    pytest.param({}, id="no interface section"),
    pytest.param({"interface": None}, id="section null"),
    pytest.param({"interface": ["R1"]}, id="section a list"),
    pytest.param({"interface": "R1"}, id="section text"),
    pytest.param({"interface": {}}, id="device absent"),
    pytest.param({"interface": {"R1": None}}, id="node null"),
    pytest.param({"interface": {"R1": "Ethernet0/1"}}, id="node text"),
    pytest.param({"interface": {"R1": {}}}, id="no interfaces key"),
    pytest.param({"interface": {"R1": {"interfaces": None}}}, id="interfaces null"),
    pytest.param({"interface": {"R1": {"interfaces": ["Ethernet0/1"]}}}, id="interfaces a list"),
    pytest.param({"interface": {"R1": {"interfaces": "Ethernet0/1"}}}, id="interfaces text"),
]


@pytest.mark.parametrize("snap", ODD_INTERFACES)
def test_a_snapshot_with_no_map_of_interface_records_for_the_device_gives_none(snap):
    assert interface_records(snap, "R1") is None


def test_interface_records_are_the_map_as_captured():
    records = {"Ethernet0/1": {"oper_status": "up"}, "Ethernet0/2": "odd"}
    assert interface_records({"interface": {"R1": {"interfaces": records}}}, "R1") is records
    assert interface_records({"interface": {"R1": {"interfaces": {}}}}, "R1") == {}


@pytest.mark.parametrize(
    "record,status",
    [
        pytest.param({"oper_status": "up"}, "up", id="up"),
        pytest.param({"oper_status": " Down "}, "Down", id="trimmed, case kept"),
        pytest.param({"oper_status": "admin-down"}, "admin-down", id="another word"),
        pytest.param({"oper_status": "\u200b"}, "\u200b", id="an invisible character is text"),
        pytest.param({"oper_status": None}, None, id="null"),
        pytest.param({"oper_status": ""}, None, id="empty"),
        pytest.param({"oper_status": " \t "}, None, id="blank"),
        pytest.param({"oper_status": 1}, None, id="a number"),
        pytest.param({"oper_status": ["up"]}, None, id="a list"),
        pytest.param({}, None, id="no status key"),
        pytest.param(None, None, id="record null"),
        pytest.param("up", None, id="record text"),
        pytest.param(["up"], None, id="record a list"),
    ],
)
def test_reported_status_is_the_trimmed_text_or_none(record, status):
    assert reported_status(record) == status


@pytest.mark.parametrize(
    "record,enabled",
    [
        pytest.param({"oper_status": "up", "enabled": True}, True, id="true"),
        pytest.param({"oper_status": "down", "enabled": False}, False, id="false"),
        pytest.param({"enabled": False}, False, id="false with no status"),
        pytest.param({"enabled": None}, None, id="null"),
        pytest.param({"oper_status": "down"}, None, id="no enabled key"),
        pytest.param({"enabled": "false"}, None, id="text"),
        pytest.param({"enabled": 0}, None, id="the number 0"),
        pytest.param({"enabled": 1}, None, id="the number 1"),
        pytest.param({"enabled": [False]}, None, id="a list"),
        pytest.param(None, None, id="record null"),
        pytest.param("enabled", None, id="record text"),
        pytest.param(["enabled"], None, id="record a list"),
    ],
)
def test_marked_enabled_is_the_records_own_true_or_false_or_none(record, enabled):
    assert marked_enabled(record) is enabled
