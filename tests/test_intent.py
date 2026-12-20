"""Intent loading rejects malformed declarations with field context."""

from __future__ import annotations

import pytest
import yaml

from ncv.intent import InterfaceRule, load_intent


@pytest.mark.parametrize(
    "change,match",
    [
        ({"devices": "r1"}, "expected a list"),
        ({"version": 2}, "only version 1"),
        ({"rouets": []}, "unknown field"),
        ({"exclude_volatile": ["uptime"]}, "unknown field"),
        ({"interfaces": [{"device": "r1", "name": "Gi1", "max_crc": -1}]}, "non-negative"),
        ({"interfaces": [{"device": "r1", "name": "Gi1", "max_crc": True}]}, "non-negative"),
        ({"routes": [{"device": "r3", "prefix": "10.0.0.0/24"}]}, "not declared"),
        ({"routes": [{"device": "r1", "prefix": "bad"}]}, "invalid network"),
        ({"adjacencies": [{"device": "r1", "protocol": "isis", "neighbor": "1.1.1.1"}]}, "only bgp and ospf"),
        (
            {"adjacencies": [{"device": "r1", "protocol": "bgp", "neighbor": "1.1.1.1", "interface": "Gi1"}]},
            "bgp adjacencies have no interface",
        ),
        (
            {"adjacencies": [{"device": "r1", "neighbor": "1.1.1.1", "remote_as": 65000}]},
            "ospf adjacencies have no remote_as",
        ),
        (
            {"adjacencies": [{"device": "r1", "protocol": "bgp", "neighbor": "1.1.1.1", "remote_as": -1}]},
            "non-negative",
        ),
    ],
)
def test_invalid_intent_has_field_context(tmp_path, change, match):
    path = tmp_path / "intent.yaml"
    path.write_text(yaml.safe_dump({"intent_id": "test", "devices": ["r1"], **change}))
    with pytest.raises(ValueError, match=match) as error:
        load_intent(path)
    assert str(path) in str(error.value)


def test_bgp_adjacency_keeps_its_discriminators(tmp_path):
    path = tmp_path / "intent.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "intent_id": "test",
                "devices": ["r1"],
                "adjacencies": [
                    {
                        "device": "r1",
                        "protocol": "BGP",
                        "neighbor": "203.0.113.1",
                        "vrf": "default",
                        "remote_as": 65100,
                    }
                ],
            }
        )
    )
    (adjacency,) = load_intent(path).adjacencies
    assert (adjacency.protocol, adjacency.vrf, adjacency.remote_as) == ("bgp", "default", 65100)
    assert adjacency.interface == ""


def _interface_rule(tmp_path, **fields):
    path = tmp_path / "intent.yaml"
    rule = {"device": "r1", "name": "Gi1", **fields}
    path.write_text(yaml.safe_dump({"intent_id": "test", "devices": ["r1"], "interfaces": [rule]}))
    (loaded,) = load_intent(path).interfaces
    return loaded


@pytest.mark.parametrize("raw,wanted", [("up", "up"), ("down", "down"), ("UP", "up"), ("  Down ", "down")])
def test_an_interface_rule_may_name_the_oper_status_it_wants(tmp_path, raw, wanted):
    assert _interface_rule(tmp_path, oper_status=raw).oper_status == wanted


def test_an_interface_rule_that_names_no_oper_status_checks_none(tmp_path):
    assert _interface_rule(tmp_path).oper_status is None


@pytest.mark.parametrize("raw", ["shut", "", "  ", None, True, 1])
def test_an_oper_status_other_than_up_or_down_is_refused(tmp_path, raw):
    with pytest.raises(ValueError) as error:
        _interface_rule(tmp_path, oper_status=raw)
    assert str(error.value) == f"{tmp_path / 'intent.yaml'}.interfaces[0].oper_status: expected up or down"


@pytest.mark.parametrize("word", ["on", "yes", "off"])
def test_a_yaml_boolean_is_not_a_status(tmp_path, word):
    """YAML 1.1 reads these words as booleans, so a rule that writes them unquoted is refused."""
    path = tmp_path / "intent.yaml"
    rule = f"  - device: r1\n    name: Gi1\n    oper_status: {word}\n"
    path.write_text(f"intent_id: test\ndevices: [r1]\ninterfaces:\n{rule}")
    with pytest.raises(ValueError, match=r"\.interfaces\[0\]\.oper_status: expected up or down$"):
        load_intent(path)


@pytest.mark.parametrize(
    "fields,limits",
    [
        pytest.param({}, (0, 0), id="no-field"),
        pytest.param({"max_crc": 5}, (0, 5), id="one-limit"),
        pytest.param({"oper_status": "up"}, None, id="status-only"),
        pytest.param({"oper_status": "up", "max_in_errors": 3}, (3, 0), id="status-and-a-limit"),
        pytest.param({"oper_status": "down", "max_crc": 0}, (0, 0), id="status-and-a-limit-of-0"),
    ],
)
def test_an_interface_rule_checks_the_counters_unless_it_names_only_a_status(tmp_path, fields, limits):
    """A rule that names a limit checks both counters, the unnamed one against 0, as does a rule
    that names nothing. A rule that names only oper_status checks the status alone: it has no
    counter limits. A limit of 0 is still a named limit. The loaded rule holds what the file
    named and nothing else, so it equals the rule built in code from the same fields."""
    rule = _interface_rule(tmp_path, **fields)
    assert rule.counter_limits == limits
    assert rule == InterfaceRule("r1", "Gi1", **fields)


@pytest.mark.parametrize("field", ["max_in_errors", "max_crc", "oper_status"])
def test_a_null_field_is_named_and_refused_not_read_as_left_out(tmp_path, field):
    """`max_crc: null` beside a status would otherwise turn a counter rule into a status-only one."""
    with pytest.raises(ValueError, match=rf"\.interfaces\[0\]\.{field}: expected "):
        _interface_rule(tmp_path, **{"oper_status": "up", field: None})


def test_bundled_intents_load(root):
    # The template rots silently unless something loads it; the demo is the CI gate's
    # input, so it is exercised anyway, and pairing them keeps the reason visible.
    for name in ("demo.yaml", "lab.yaml.example"):
        assert load_intent(root / "intents" / name).devices
