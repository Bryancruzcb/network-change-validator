"""Intent loading rejects malformed declarations with field context."""

from __future__ import annotations

import ast

import pytest
import yaml

from ncv.intent import IntentError, InterfaceRule, load_intent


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


# A made-up value, to see where a value from the file ends up.
SECRET = "made-up-SECRET-value"
START = "intent_id: t\ndevices: [R1]\n"
ADJACENCY = START + "adjacencies:\n  - device: R1\n    neighbor: 10.0.0.2\n"
ROUTE = START + "routes:\n  - device: R1\n    prefix: "
INTERFACE = START + "interfaces:\n  - device: R1\n    name: Gi1\n"
MUST_ABSENT = START + "config:\n  must_absent:\n    - device: R1\n      lines: "


def _refusal(tmp_path, text):
    """The path of an intent file holding these bytes or this text, and the loader's error on it."""
    path = tmp_path / "intent.yaml"
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    with pytest.raises(ValueError) as error:
        load_intent(path)
    return str(path), error.value


# Each refused intent: the file, the field after the file's path, and the words.
REFUSED = [
    ("", "", "expected a mapping"),
    ("- a\n", "", "expected a mapping"),
    (START + "config: []\n", ".config", "expected a mapping"),
    ("intent_id: t\n", ".devices", "expected a list"),
    (START + "adjacencies: 3\n", ".adjacencies", "expected a list"),
    ("devices: [R1]\n", ".intent_id", "expected a non-empty string"),
    ("intent_id: t\ndevices: [1]\n", ".devices[0]", "expected a non-empty string"),
    (ADJACENCY + "    interface: 3\n", ".adjacencies[0].interface", "expected a possibly empty string"),
    (START + "version: x\n", ".version", "expected a non-negative integer"),
    (INTERFACE + "    max_crc: -1\n", ".interfaces[0].max_crc", "expected a non-negative integer"),
    (INTERFACE + f"    oper_status: {SECRET}\n", ".interfaces[0].oper_status", "expected up or down"),
    (MUST_ABSENT + "[]\n", ".config.must_absent[0].lines", "expected at least one single config line"),
    (
        MUST_ABSENT + f'["a\\n{SECRET}"]\n',
        ".config.must_absent[0].lines",
        "expected at least one single config line",
    ),
    (START + "version: 2\n", ".version", "only version 1 is supported"),
    ("intent_id: t\ndevices: []\n", ".devices", "expected a non-empty list of unique device names"),
    ("intent_id: t\ndevices: [R1, R1]\n", ".devices", "expected a non-empty list of unique device names"),
    (
        ADJACENCY + f"    protocol: {SECRET}\n",
        ".adjacencies[0].protocol",
        "only bgp and ospf adjacencies are supported",
    ),
    (ADJACENCY + f"    vrf: {SECRET}\n", ".adjacencies[0].vrf", "ospf adjacencies have no vrf"),
    (
        ADJACENCY + "    protocol: bgp\n    interface: Gi1\n",
        ".adjacencies[0].interface",
        "bgp adjacencies have no interface",
    ),
]


@pytest.mark.parametrize(("text", "field", "words"), REFUSED)
def test_a_refusal_that_names_no_value_is_its_field_and_its_words(tmp_path, text, field, words):
    path, error = _refusal(tmp_path, text)
    assert str(error) == f"{path}{field}: {words}"
    assert isinstance(error, IntentError)
    assert (error.field, error.words, error.value) == (path + field, words, None)
    assert SECRET not in str(error)


# Each refused intent whose message names a value: the file, the field, the words, the value, and
# the message after the field.
REFUSED_WITH_A_VALUE = [
    (START + "zz: 1\naa: 2\n", "", "unknown field(s)", "aa, zz", "unknown field(s): aa, zz"),
    (START + "1: 2\n", "", "unknown field(s)", "1", "unknown field(s): 1"),
    (
        START + f'"first line\\n{SECRET}": 1\n',
        "",
        "unknown field(s)",
        f"first line\n{SECRET}",
        f"unknown field(s): first line\n{SECRET}",
    ),
    (
        INTERFACE.replace("R1\n    name", f"{SECRET}\n    name"),
        ".interfaces[0].device",
        "a device not declared in devices",
        SECRET,
        f"'{SECRET}' is not declared in devices",
    ),
    (
        ROUTE + f'"{SECRET}\'s"\n',
        ".routes[0].prefix",
        "invalid network prefix",
        f"{SECRET}'s",
        f'invalid network prefix "{SECRET}\'s"',
    ),
    (
        ROUTE + "10.0.0.1/24\n",
        ".routes[0].prefix",
        "invalid network prefix",
        "10.0.0.1/24",
        "invalid network prefix '10.0.0.1/24'",
    ),
]


@pytest.mark.parametrize(("text", "field", "words", "value", "said"), REFUSED_WITH_A_VALUE)
def test_a_refusal_that_names_a_value_keeps_the_value_out_of_its_words(
    tmp_path, text, field, words, value, said
):
    path, error = _refusal(tmp_path, text)
    assert str(error) == f"{path}{field}: {said}"
    assert isinstance(error, IntentError)
    assert (error.field, error.words, error.value) == (path + field, words, value)


# Each file that is not valid YAML, and the line and column of the place YAML stopped at. YAML
# refuses a control character before it reads anything, and gives that error a position and no line.
# The byte order mark (U+FEFF) some editors write first is not part of a column.
NOT_YAML = [
    pytest.param(START + f"note: {SECRET}\nroutes:\n\t- x\n", 5, 1, id="a tab indent"),
    pytest.param(START + f"routes: [{SECRET}\n", 4, 1, id="a list never closed"),
    pytest.param(START + f"routes: *{SECRET}\n", 3, 9, id="an alias to nothing"),
    pytest.param(START + f"routes: !!python/object:{SECRET} x\n", 3, 9, id="a tag YAML will not build"),
    pytest.param(f"intent_id: t\x01{SECRET}\n", 1, 13, id="a control character on line 1"),
    pytest.param(f"\x01{SECRET}\n", 1, 1, id="a control character first"),
    pytest.param(START + f"note: \x07{SECRET}\n", 3, 7, id="a control character on line 3"),
    pytest.param(
        (START + f"note: \x07{SECRET}\n").replace("\n", "\r\n"), 3, 7, id="a control character after CR LF"
    ),
    pytest.param(f"\ufeffintent_id: t\x01{SECRET}\n", 1, 13, id="a byte order mark, on line 1"),
    pytest.param(f"\ufeffintent_id: t\nnote: \x07{SECRET}\n", 2, 7, id="a byte order mark, on line 2"),
    pytest.param(f"\ufeffroutes: *{SECRET}\n", 1, 9, id="a byte order mark, and a mark of YAML's own"),
]


@pytest.mark.parametrize(("text", "line", "column"), NOT_YAML)
def test_a_file_that_is_not_yaml_is_refused_with_the_place_and_yamls_own_message(
    tmp_path, text, line, column
):
    """YAML's message quotes the file, so it is the value. The words give the place alone."""
    path, error = _refusal(tmp_path, text)
    assert isinstance(error.__cause__, yaml.YAMLError)
    assert str(error) == f"invalid YAML in {path}: {error.__cause__}"
    assert isinstance(error, IntentError)
    assert (error.field, error.value) == (path, str(error.__cause__))
    assert error.words == f"not valid YAML at line {line}, column {column}"


def test_a_yaml_error_with_no_place_at_all_gives_none(tmp_path, monkeypatch):
    def stops(text):
        raise yaml.YAMLError(f"a new complaint about {SECRET}")

    monkeypatch.setattr(yaml, "safe_load", stops)
    path, error = _refusal(tmp_path, START)
    assert (error.field, error.words) == (path, "not valid YAML")


def test_no_refusal_can_put_a_value_from_the_file_in_its_field_or_its_words(root):
    """scripts/lab/check_inputs.py prints the field and the words of a refusal before any login, and
    an intent's config rule holds config lines, so neither part may hold a value from the file. This
    reads the loader's source: every error it raises, and the names its first two arguments use. In
    the field they are places in the file. In the words they are fixed: `protocol` is used only once
    it is known to be ospf or bgp. _not_yaml is handed the whole file, and the test above holds that
    its answer is a place alone. An error that uses another name fails here."""
    tree = ast.parse((root / "src" / "ncv" / "intent.py").read_text(encoding="utf-8"))
    raised = [node.exc for node in ast.walk(tree) if isinstance(node, ast.Raise)]
    for call in raised:
        said = ast.unparse(call)
        assert isinstance(call, ast.Call) and ast.unparse(call.func) == "IntentError", said
        assert len(call.args) >= 2 and not {k.arg for k in call.keywords} - {"value", "message"}, said
        field, words = ({n.id for n in ast.walk(a) if isinstance(n, ast.Name)} for a in call.args[:2])
        assert field <= {"where", "loc", "field_name"}, said
        fixed = words <= {"empty", "protocol", "field_name", "supported"}
        assert fixed or ast.unparse(call.args[1]) == "_not_yaml(exc, text)", said
    assert len(raised) == 14
