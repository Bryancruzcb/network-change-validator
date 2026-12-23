from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from ipaddress import ip_network
from pathlib import Path
from typing import Any, Literal

import yaml


@dataclass(frozen=True)
class Adjacency:
    device: str
    protocol: str
    neighbor: str
    interface: str = ""
    vrf: str = ""
    remote_as: int | None = None


# An OSPF neighbor is identified by the interface it is seen on; a BGP peer by its
# VRF and remote AS. Offering the wrong pair is a mistake worth naming, not ignoring.
ADJACENCY_FIELDS = {"ospf": ("interface",), "bgp": ("vrf", "remote_as")}


@dataclass(frozen=True)
class Route:
    device: str
    vrf: str
    prefix: str
    protocol: str


OperStatus = Literal["up", "down"]


@dataclass(frozen=True)
class InterfaceRule:
    """One interface rule: what the intent named, with None for a field it left out.

    A rule checks what it names. One that names only oper_status checks the status and no
    counters. Any other rule checks both counters, and a limit it left out is 0, so a rule that
    names none of the three checks both against 0. counter_limits works that out from the three
    fields. No flag beside them says what to check, so no rule can check nothing, and a rule
    built in code checks what the same rule checks when it is loaded from a file."""

    device: str
    name: str
    max_in_errors: int | None = None
    max_crc: int | None = None
    oper_status: OperStatus | None = None

    @property
    def counter_limits(self) -> tuple[int, int] | None:
        """(max in_errors, max crc) to hold the post counters to, or None for a status-only rule."""
        named = (self.max_in_errors, self.max_crc)
        if self.oper_status is not None and named == (None, None):
            return None
        return (self.max_in_errors or 0, self.max_crc or 0)


@dataclass(frozen=True)
class ConfigRule:
    device: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Intent:
    intent_id: str
    version: int
    devices: tuple[str, ...]
    adjacencies: tuple[Adjacency, ...] = field(default_factory=tuple)
    routes: tuple[Route, ...] = field(default_factory=tuple)
    interfaces: tuple[InterfaceRule, ...] = field(default_factory=tuple)
    must_include: tuple[ConfigRule, ...] = field(default_factory=tuple)
    must_absent: tuple[ConfigRule, ...] = field(default_factory=tuple)


class IntentError(ValueError):
    """An intent ncv refuses. Its text is the message a person reads. The parts are for a program
    that must not quote the file: `field` is where, the file's path first, as in
    `<path>.devices[0]`; `words` says what is wrong and never holds a value from the file; `value`
    is the value the message names, or None when it names none."""

    def __init__(self, field: str, words: str, value: str | None = None, message: str | None = None) -> None:
        super().__init__(message or f"{field}: {words}")
        self.field, self.words, self.value = field, words, value


def _not_yaml(error: yaml.YAMLError, text: str) -> str:
    """That the text is not valid YAML, and the line and column of the place. YAML's own error marks
    it, except for a character it refuses before it reads anything: that error has a position in the
    text and no mark. A line is counted at each line feed there, and not at the rarer characters YAML
    also ends a line at, such as U+2028."""
    mark = getattr(error, "problem_mark", None) or getattr(error, "context_mark", None)
    position = getattr(error, "position", None)
    if mark:
        line, column = mark.line + 1, mark.column + 1
    elif position is not None:
        line, column = text.count("\n", 0, position) + 1, position - text.rfind("\n", 0, position)
        if line == 1 and text.startswith("\ufeff"):  # a byte order mark, which YAML's marks leave out
            column -= 1
    else:
        return "not valid YAML"
    return f"not valid YAML at line {line}, column {column}"


_ADJACENCY_KEYS = {field for fields in ADJACENCY_FIELDS.values() for field in fields}


def _mapping(raw: Any, where: str, allowed: set[str]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise IntentError(where, "expected a mapping")
    unknown = set(raw) - allowed
    if unknown:
        names = ", ".join(sorted(map(str, unknown)))
        raise IntentError(where, "unknown field(s)", names, f"{where}: unknown field(s): {names}")
    return raw


def _list(raw: Any, where: str) -> list[Any]:
    if not isinstance(raw, list):
        raise IntentError(where, "expected a list")
    return raw


def _text(raw: Any, where: str, *, empty: bool = False) -> str:
    if not isinstance(raw, str) or (not empty and not raw.strip()):
        raise IntentError(where, f"expected a {'possibly empty ' if empty else 'non-empty '}string")
    return raw.strip()


def _integer(raw: Any, where: str) -> int:
    if type(raw) is not int or raw < 0:
        raise IntentError(where, "expected a non-negative integer")
    return raw


def _oper_status(raw: Any, where: str) -> OperStatus:
    """up or down, in any case and with spaces around it. Anything else is refused with one
    message: another word, an empty string, null, a number, or a YAML boolean such as on or yes."""
    wanted = raw.strip().lower() if isinstance(raw, str) else None
    if wanted in ("up", "down"):
        return wanted
    raise IntentError(where, "expected up or down")


def _named(item: dict[str, Any], key: str, parse: Callable[[Any, str], Any], loc: str) -> Any:
    """The parsed value of a field the rule names, or None for one it leaves out. A field is named
    when its key is present, whatever its value, so `max_crc: null` and `oper_status: null` are
    refused, not read as left out."""
    return parse(item[key], f"{loc}.{key}") if key in item else None


def _device(raw: Any, where: str, devices: tuple[str, ...]) -> str:
    device = _text(raw, where)
    if device not in devices:
        message = f"{where}: {device!r} is not declared in devices"
        raise IntentError(where, "a device not declared in devices", device, message)
    return device


def _rules(raw: Any, where: str, devices: tuple[str, ...]) -> tuple[ConfigRule, ...]:
    out = []
    for index, item in enumerate(_list(raw, where)):
        loc = f"{where}[{index}]"
        item = _mapping(item, loc, {"device", "lines"})
        lines = tuple(
            _text(line, f"{loc}.lines[{i}]")
            for i, line in enumerate(_list(item.get("lines"), f"{loc}.lines"))
        )
        if not lines or any("\n" in line or "\r" in line for line in lines):
            raise IntentError(f"{loc}.lines", "expected at least one single config line")
        out.append(ConfigRule(_device(item.get("device"), f"{loc}.device", devices), lines))
    return tuple(out)


def load_intent(path: str | Path) -> Intent:
    where = str(path)
    text = Path(path).read_text(encoding="utf-8")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise IntentError(where, _not_yaml(exc, text), str(exc), f"invalid YAML in {path}: {exc}") from exc
    data = _mapping(
        data,
        where,
        {
            "intent_id",
            "version",
            "devices",
            "adjacencies",
            "routes",
            "interfaces",
            "config",
        },
    )
    version = _integer(data.get("version", 1), f"{where}.version")
    if version != 1:
        raise IntentError(f"{where}.version", "only version 1 is supported")
    devices = tuple(
        _text(d, f"{where}.devices[{i}]")
        for i, d in enumerate(_list(data.get("devices"), f"{where}.devices"))
    )
    if not devices or len(set(devices)) != len(devices):
        raise IntentError(f"{where}.devices", "expected a non-empty list of unique device names")
    adjacencies = []
    for i, a in enumerate(_list(data.get("adjacencies", []), f"{where}.adjacencies")):
        loc = f"{where}.adjacencies[{i}]"
        a = _mapping(a, loc, {"device", "protocol", "neighbor", *_ADJACENCY_KEYS})
        protocol = _text(a.get("protocol", "ospf"), f"{loc}.protocol").lower()
        if protocol not in ADJACENCY_FIELDS:
            supported = " and ".join(sorted(ADJACENCY_FIELDS))
            raise IntentError(f"{loc}.protocol", f"only {supported} adjacencies are supported")
        for field_name in _ADJACENCY_KEYS - set(ADJACENCY_FIELDS[protocol]):
            if field_name in a:
                raise IntentError(f"{loc}.{field_name}", f"{protocol} adjacencies have no {field_name}")
        remote_as = a.get("remote_as")
        adjacencies.append(
            Adjacency(
                device=_device(a.get("device"), f"{loc}.device", devices),
                protocol=protocol,
                neighbor=_text(a.get("neighbor"), f"{loc}.neighbor"),
                interface=_text(a.get("interface", ""), f"{loc}.interface", empty=True),
                vrf=_text(a.get("vrf", ""), f"{loc}.vrf", empty=True),
                remote_as=None if remote_as is None else _integer(remote_as, f"{loc}.remote_as"),
            )
        )
    routes = []
    for i, r in enumerate(_list(data.get("routes", []), f"{where}.routes")):
        loc = f"{where}.routes[{i}]"
        r = _mapping(r, loc, {"device", "vrf", "prefix", "protocol"})
        prefix = _text(r.get("prefix"), f"{loc}.prefix")
        try:
            prefix = str(ip_network(prefix))
        except ValueError as exc:
            message = f"{loc}.prefix: invalid network prefix {prefix!r}"
            raise IntentError(f"{loc}.prefix", "invalid network prefix", prefix, message) from exc
        routes.append(
            Route(
                _device(r.get("device"), f"{loc}.device", devices),
                _text(r.get("vrf", "default"), f"{loc}.vrf"),
                prefix,
                _text(r.get("protocol", ""), f"{loc}.protocol", empty=True).lower(),
            )
        )
    interfaces = []
    for i, item in enumerate(_list(data.get("interfaces", []), f"{where}.interfaces")):
        loc = f"{where}.interfaces[{i}]"
        item = _mapping(item, loc, {"device", "name", "max_in_errors", "max_crc", "oper_status"})
        interfaces.append(
            InterfaceRule(
                _device(item.get("device"), f"{loc}.device", devices),
                _text(item.get("name"), f"{loc}.name"),
                max_in_errors=_named(item, "max_in_errors", _integer, loc),
                max_crc=_named(item, "max_crc", _integer, loc),
                oper_status=_named(item, "oper_status", _oper_status, loc),
            )
        )
    cfg = _mapping(data.get("config", {}), f"{where}.config", {"must_include", "must_absent"})
    return Intent(
        intent_id=_text(data.get("intent_id"), f"{where}.intent_id"),
        version=version,
        devices=devices,
        adjacencies=tuple(adjacencies),
        routes=tuple(routes),
        interfaces=tuple(interfaces),
        must_include=_rules(cfg.get("must_include", []), f"{where}.config.must_include", devices),
        must_absent=_rules(cfg.get("must_absent", []), f"{where}.config.must_absent", devices),
    )
