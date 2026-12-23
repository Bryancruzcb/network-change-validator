from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Literal, get_args

from .evidence import interface_records, marked_enabled, reported_status, running_lines
from .intent import Adjacency, Intent

# The policies, in the order evaluate checks them and a report counts them.
PolicyId = Literal["V_ADJ", "V_ROUTE", "V_ERR", "V_OPER", "V_DRIFT"]
POLICY_IDS: tuple[str, ...] = get_args(PolicyId)


@dataclass(frozen=True)
class Words:
    """ncv's own wording inside a path or a reason. Any other part is text ncv read."""

    text: str


# One piece of a finding's path or of its reason. A bare str is text ncv read from an intent or a
# snapshot, and report.md quotes it as code. Words is ncv's own wording, and report.md writes it as
# text. So a part nobody marked is quoted as a value, never written as ncv's words. What ncv uses
# where the intent names nothing, the VRF `default` or a counter limit of 0, is a value too, so it
# reads the same whether the intent spelled it or left it out.
Part = str | Words


@dataclass(frozen=True)
class Finding:
    """One finding. Its path and its reason are held in parts, so a report can tell ncv's words from
    the values they quote, and a finding without them cannot be built. `path` and `why` are the same
    two as plain strings, as report.json holds them."""

    policy_id: PolicyId
    device: str
    path_parts: tuple[Part, ...]
    before: Any
    after: Any
    why_parts: tuple[Part, ...]
    action: str

    def __post_init__(self) -> None:
        # The annotations check nothing at run time, so a policy id and the parts are checked here.
        if self.policy_id not in POLICY_IDS:
            raise ValueError(f"unknown policy id: {self.policy_id!r}")
        _check_parts("path_parts", self.path_parts)
        _check_parts("why_parts", self.why_parts)

    @property
    def path(self) -> str:
        return _join(self.path_parts)

    @property
    def why(self) -> str:
        return _join(self.why_parts)


def _join(parts: tuple[Part, ...]) -> str:
    """The text the parts spell, as one string."""
    return "".join(part.text if isinstance(part, Words) else part for part in parts)


def _check_parts(name: str, parts: tuple[Part, ...]) -> None:
    """Refuse a path or a reason that is not in parts, or that report.md could not write safely.
    A bare string is refused too: it would be read letter by letter. Two values side by side would
    be two code spans with nothing between them, which merge."""
    if not isinstance(parts, tuple) or not parts:
        raise ValueError(f"{name} must be a tuple of parts with at least one, not {parts!r}")
    for part in parts:
        if isinstance(part, Words):
            if not isinstance(part.text, str) or not part.text:
                raise ValueError(f"a Words part must hold text: {part!r}")
        elif not isinstance(part, str):
            raise ValueError(f"a part must be a str or Words, not {type(part).__name__}")
    for left, right in zip(parts, parts[1:], strict=False):
        if isinstance(left, str) and isinstance(right, str):
            raise ValueError(f"two values side by side: {left!r}, {right!r}")
    if _reads_as_math(parts):
        raise ValueError(f"ncv's words put a $ on both sides of a value: {_join(parts)!r}")


def _reads_as_math(parts: tuple[Part, ...]) -> bool:
    """Whether GitHub would read math over a value: a `$` in ncv's words right before one, and a
    `$` in ncv's words right after that value or a later one. A `$` on one side only is not math,
    and neither is a `$` inside a value.

    This looks at the parts, not at what the values hold, and at one path or one reason at a time,
    since no two cells of a table row join. Math that covers no value is not refused: `$x$` in
    ncv's words alone, or `$(blank) or 5$`, where a blank value's placeholder is plain text. No
    wording holds a `$` today."""
    opened = False
    for left, right in zip(parts, parts[1:], strict=False):
        if isinstance(left, Words) and isinstance(right, str):
            opened = opened or left.text.endswith("$")
        elif opened and isinstance(left, str) and isinstance(right, Words) and right.text.startswith("$"):
            return True
    return False


def _say(template: str, *values: Any) -> tuple[Part, ...]:
    """The parts of a path or a reason: the template's text is ncv's words, and each `{}` in it is
    one value, in order, as `str(value)`. Empty word pieces are dropped. Two results join with
    `+`."""
    pieces = template.split("{}")
    if len(pieces) != len(values) + 1:
        raise ValueError(f"{template!r} has {len(pieces) - 1} holes for {len(values)} values")
    if "{}{}" in template:
        raise ValueError(f"{template!r} puts two values side by side")
    parts: list[Part] = []
    for words, value in zip(pieces[:-1], values, strict=True):
        if words:
            parts.append(Words(words))
        parts.append(str(value))
    if pieces[-1]:
        parts.append(Words(pieces[-1]))
    return tuple(parts)


def evaluate(intent: Intent, pre: dict[str, Any], post: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(_devices(intent, pre, post))
    findings.extend(_adjacencies(intent, pre, post))
    findings.extend(_routes(intent, pre, post))
    findings.extend(_errors(intent, pre, post))
    findings.extend(_oper_status(intent, pre, post))
    findings.extend(_drift(intent, pre, post))
    return findings


def _devices(intent: Intent, pre: dict[str, Any], post: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    present_pre = _device_set(pre)
    present_post = _device_set(post)
    for dev in intent.devices:
        if dev not in present_post:
            parts = _say("intent device missing from post snapshot")
            out.append(
                Finding(
                    policy_id="V_DRIFT",
                    device=dev,
                    path_parts=_say("devices"),
                    before=dev in present_pre,
                    after=False,
                    why_parts=parts,
                    action="confirm the device is in the testbed and reachable in lab",
                )
            )
    return out


def _device_set(snap: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for section in snap.values():
        if isinstance(section, dict):
            names.update(section.keys())
    return names


# How a rule reads one snapshot's OSPF data: the flat (legacy) record, the record on the link the
# rule names, or the records on every link that lists the router id.
OspfReading = Literal["flat", "named_link", "every_link"]


def _ospf_node(snap: dict[str, Any], device: str) -> dict[str, Any]:
    return (snap.get("ospf") or {}).get(device) or {}


def _ospf_keyed_by_interface(node: dict[str, Any]) -> bool:
    # Only the older flat snapshots hold a "neighbors" map directly under the device. Anything
    # else, an "interfaces" map, an empty object, or a device missing from the section, is read by
    # interface, so a rule for a device with no data gets the same path a current capture gives it.
    return "neighbors" not in node


def _full(record: dict[str, Any] | None) -> bool:
    """FULL, with or without the DR role IOS writes after a slash (FULL/DR, FULL/BDR, FULL/  -)."""
    return str((record or {}).get("state", "")).lower().split("/")[0].strip() == "full"


def _ospf_compliant(adj: Adjacency, after: dict[str, Any] | None) -> bool:
    """A flat (legacy) record carries its interface inside it, so a named interface is checked here."""
    record = after or {}
    return _full(record) and (not adj.interface or record.get("interface") == adj.interface)


def _link_neighbors(links: dict[str, Any], link: str) -> dict[str, Any]:
    return (links.get(link) or {}).get("neighbors") or {}


def _ospf_evidence(snap: dict[str, Any], adj: Adjacency) -> tuple[Any, tuple[Part, ...], OspfReading]:
    """What one snapshot holds for an OSPF adjacency rule: (evidence, path in parts, how it was
    read).

    By interface, a rule that names an interface reads only that link's record, so a record for
    the same router id on another link never changes its outcome. A rule that names none reads
    every link that lists the router id, as {"interfaces": {link: record}}, or None when no link
    does. The evidence and the path depend only on the rule and this snapshot's own data.
    """
    node = _ospf_node(snap, adj.device)
    if not _ospf_keyed_by_interface(node):
        record = (node.get("neighbors") or {}).get(adj.neighbor)
        return record, _say("ospf.neighbors.{}", adj.neighbor), "flat"
    links = node.get("interfaces") or {}
    if adj.interface:
        record = _link_neighbors(links, adj.interface).get(adj.neighbor)
        path = _say("ospf.interfaces.{}.neighbors.{}", adj.interface, adj.neighbor)
        return record, path, "named_link"
    listed = {
        link: _link_neighbors(links, link)[adj.neighbor]
        for link in links
        if adj.neighbor in _link_neighbors(links, link)
    }
    evidence = {"interfaces": listed} if listed else None
    return evidence, _say("ospf.interfaces.*.neighbors.{}", adj.neighbor), "every_link"


def _ospf_rule_compliant(adj: Adjacency, after: Any, reading: OspfReading) -> bool:
    if reading == "flat":
        return _ospf_compliant(adj, after)
    if reading == "named_link":
        return _full(after)
    # Listed on at least one link, and FULL on every link that lists it.
    return after is not None and all(_full(record) for record in after["interfaces"].values())


def _ospf_why(adj: Adjacency, reading: OspfReading) -> tuple[Part, ...]:
    """A flat record and a named link keep the wording the rule always had."""
    if reading == "every_link":
        return _say(
            "required OSPF neighbor {} must be listed, and FULL on every interface that lists it",
            adj.neighbor,
        )
    return _say("required OSPF neighbor {} must be FULL", adj.neighbor) + (
        _say(" on {}", adj.interface) if adj.interface else ()
    )


def _bgp_session_compliant(adj: Adjacency, record: dict[str, Any] | None) -> bool:
    """A record selected by its VRF key: Established, and the remote AS if the intent names one."""
    rec = record or {}
    if str(rec.get("state", "")).strip().lower() != "established":
        return False
    return adj.remote_as is None or rec.get("remote_as") == adj.remote_as


def _bgp_compliant(adj: Adjacency, after: dict[str, Any] | None) -> bool:
    """A flat (legacy) record carries its VRF inside it, so a named VRF is checked here."""
    if adj.vrf and (after or {}).get("vrf") != adj.vrf:
        return False
    return _bgp_session_compliant(adj, after)


def _bgp_node(snap: dict[str, Any], device: str) -> dict[str, Any]:
    return (snap.get("bgp") or {}).get(device) or {}


def _bgp_keyed_by_vrf(node: dict[str, Any]) -> bool:
    # Only the older flat snapshots hold a "neighbors" map directly under the device. Anything
    # else, a "vrfs" map, an empty object, or a device missing from the section, is read by VRF,
    # so a rule for a device with no data gets the same path a current capture would give it.
    return "neighbors" not in node


def _vrf_neighbors(vrfs: dict[str, Any], vrf: str) -> dict[str, Any]:
    return (vrfs.get(vrf) or {}).get("neighbors") or {}


def _bgp_evidence(snap: dict[str, Any], adj: Adjacency) -> tuple[Any, tuple[Part, ...], str | None]:
    """What one snapshot holds for a BGP adjacency rule: (record or None, path in parts, vrf
    checked).

    By VRF, an adjacency that names no vrf is checked in the default VRF, as routes are, so the
    record and the path never depend on which other VRFs hold the address. A flat record carries
    its VRF inside it, so the vrf checked is None and the record's own field is compared instead.
    """
    node = _bgp_node(snap, adj.device)
    if not _bgp_keyed_by_vrf(node):
        record = (node.get("neighbors") or {}).get(adj.neighbor)
        return record, _say("bgp.neighbors.{}", adj.neighbor), None
    vrf = adj.vrf or "default"
    record = _vrf_neighbors(node.get("vrfs") or {}, vrf).get(adj.neighbor)
    return record, _say("bgp.vrfs.{}.neighbors.{}", vrf, adj.neighbor), vrf


def _bgp_rule_compliant(adj: Adjacency, after: Any, vrf: str | None) -> bool:
    return _bgp_compliant(adj, after) if vrf is None else _bgp_session_compliant(adj, after)


def _bgp_why(adj: Adjacency, vrf: str | None) -> tuple[Part, ...]:
    """By VRF the why names the VRF that was checked; a flat record keeps the wording it always had."""
    checked = adj.vrf if vrf is None else vrf
    return (
        _say("required BGP neighbor {} must be Established", adj.neighbor)
        + (_say(" in vrf {}", checked) if checked else ())
        + (_say(" with remote AS {}", adj.remote_as) if adj.remote_as is not None else ())
    )


def _adjacencies(intent: Intent, pre: dict[str, Any], post: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    for adj in intent.adjacencies:
        # For both protocols the path comes from the post snapshot; the pre evidence is looked up
        # against the pre snapshot's own shape, since a legacy pre can meet a current post.
        if adj.protocol == "ospf":
            before, _, _ = _ospf_evidence(pre, adj)
            after, path, reading = _ospf_evidence(post, adj)
            if _ospf_rule_compliant(adj, after, reading):
                continue
            parts = _ospf_why(adj, reading)
            action = "inspect peer state and interface configuration in the lab"
        else:
            before, _, _ = _bgp_evidence(pre, adj)
            after, path, vrf = _bgp_evidence(post, adj)
            if _bgp_rule_compliant(adj, after, vrf):
                continue
            parts = _bgp_why(adj, vrf)
            action = "inspect the peer session, its vrf, and its remote AS in the lab"
        out.append(
            Finding(
                policy_id="V_ADJ",
                device=adj.device,
                path_parts=path,
                before=before,
                after=after,
                why_parts=parts,
                action=action,
            )
        )
    return out


def _route_rec(snap: dict[str, Any], device: str, vrf: str, prefix: str) -> dict[str, Any] | None:
    node = (snap.get("routing") or {}).get(device) or {}
    vrfs = node.get("vrfs") or {}
    routes = (vrfs.get(vrf) or {}).get("routes") or {}
    rec = routes.get(prefix)
    return rec if isinstance(rec, dict) else None


def _routes(intent: Intent, pre: dict[str, Any], post: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    for rt in intent.routes:
        before = _route_rec(pre, rt.device, rt.vrf, rt.prefix)
        after = _route_rec(post, rt.device, rt.vrf, rt.prefix)
        if after is None:
            parts = _say("required prefix {} missing from {} vrf {}", rt.prefix, rt.device, rt.vrf)
            out.append(
                Finding(
                    policy_id="V_ROUTE",
                    device=rt.device,
                    path_parts=_say("routing.vrfs.{}.routes.{}", rt.vrf, rt.prefix),
                    before=None if before is None else before.get("protocol"),
                    after=None,
                    why_parts=parts,
                    action="in lab, restore the originating advertisement and re-learn routing",
                )
            )
            continue
        if rt.protocol and str(after.get("protocol", "")).lower() != rt.protocol.lower():
            parts = _say(
                "prefix {} present but protocol is {}, intent {}",
                rt.prefix,
                after.get("protocol"),
                rt.protocol,
            )
            out.append(
                Finding(
                    policy_id="V_ROUTE",
                    device=rt.device,
                    path_parts=_say("routing.vrfs.{}.routes.{}.protocol", rt.vrf, rt.prefix),
                    before=None if before is None else before.get("protocol"),
                    after=after.get("protocol"),
                    why_parts=parts,
                    action="check redistribution / protocol source in lab only",
                )
            )
    return out


def _iface(snap: dict[str, Any], device: str, name: str) -> dict[str, Any]:
    rec = (interface_records(snap, device) or {}).get(name)
    return rec if isinstance(rec, dict) else {}


def _errors(intent: Intent, pre: dict[str, Any], post: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    for lim in intent.interfaces:
        limits = lim.counter_limits
        if limits is None:
            continue
        max_in_errors, max_crc = limits
        rec = _iface(post, lim.device, lim.name)
        before = {key: _iface(pre, lim.device, lim.name).get(key) for key in ("in_errors", "crc")}
        after = {key: rec.get(key) for key in ("in_errors", "crc")}
        missing = any(value is None for value in after.values())
        if missing or after["in_errors"] > max_in_errors or after["crc"] > max_crc:
            parts = (
                _say("{}: required counter evidence missing", lim.name)
                if missing
                else _say(
                    "{} errors in_errors={} (max {}), crc={} (max {})",
                    lim.name,
                    after["in_errors"],
                    max_in_errors,
                    after["crc"],
                    max_crc,
                )
            )
            out.append(
                Finding(
                    policy_id="V_ERR",
                    device=lim.device,
                    path_parts=_say("interface.{}.counters", lim.name),
                    before=before,
                    after=after,
                    why_parts=parts,
                    action="inspect interface counters and cabling in the lab",
                )
            )
    return out


def _admin_state(record: dict[str, Any]) -> tuple[Part, ...]:
    """How a V_OPER reason ends when the post record holds the admin state, and nothing when it does
    not. A finding says it and no rule checks it. The words say what the snapshot holds, not who
    shut the interface or why it is down."""
    enabled = marked_enabled(record)
    if enabled is None:
        return ()
    if enabled:
        return _say("; the post snapshot does not mark it administratively down")
    return _say("; the post snapshot marks it administratively down or deleted")


def _oper_status(intent: Intent, pre: dict[str, Any], post: dict[str, Any]) -> list[Finding]:
    """Each rule that names oper_status wants the post record in that state, case and spaces
    ignored. A status that is null, blank, or absent, or no record at all, is missing evidence,
    so it is a finding whichever state the rule wants. The pre status is context only."""
    out: list[Finding] = []
    for rule in intent.interfaces:
        if rule.oper_status is None:
            continue
        record = _iface(post, rule.device, rule.name)
        before = _iface(pre, rule.device, rule.name).get("oper_status")
        after = record.get("oper_status")
        captured = (reported_status(record) or "").lower()
        if captured == rule.oper_status:
            continue
        parts = (
            _say("{} must be {}, is {}", rule.name, rule.oper_status, after)
            if captured
            else _say("{}: required oper_status evidence missing", rule.name)
        ) + _admin_state(record)
        out.append(
            Finding(
                policy_id="V_OPER",
                device=rule.device,
                path_parts=_say("interface.{}.oper_status", rule.name),
                before=before,
                after=after,
                why_parts=parts,
                action="inspect the interface and its configuration in the lab",
            )
        )
    return out


def _config_lines(snap: dict[str, Any], device: str) -> set[str] | None:
    """The device's running-config lines as a set, since a config rule asks only whether a line is
    there. None when the snapshot holds no text for the device."""
    found = running_lines(snap, device)
    return None if found is None else set(found)


def _drift(intent: Intent, pre: dict[str, Any], post: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    missing_devices: set[str] = set()
    # Split each device's running-config once per snapshot and reuse it across every
    # rule group in this evaluation. The caches are local, so a later evaluation of the
    # same snapshots re-reads them rather than trusting stale evidence.
    pre_lines: dict[str, set[str] | None] = {}
    post_lines: dict[str, set[str] | None] = {}

    def lines(snap: dict[str, Any], cache: dict[str, set[str] | None], device: str) -> set[str] | None:
        if device not in cache:
            cache[device] = _config_lines(snap, device)
        return cache[device]

    for kind, rules in (("must_include", intent.must_include), ("must_absent", intent.must_absent)):
        for rule in rules:
            before = lines(pre, pre_lines, rule.device)
            after = lines(post, post_lines, rule.device)
            if after is None:
                if rule.device not in missing_devices:
                    parts = _say("running-config evidence missing; config rules cannot be checked")
                    out.append(
                        Finding(
                            "V_DRIFT",
                            rule.device,
                            _say("config.running"),
                            before is not None,
                            None,
                            parts,
                            "capture running-config from the lab device and retry",
                        )
                    )
                    missing_devices.add(rule.device)
                continue
            for line in rule.lines:
                present = line in after
                if present == (kind == "must_include"):
                    continue
                parts = (
                    _say("required line missing: {}", line)
                    if kind == "must_include"
                    else _say("forbidden line present: {}", line)
                )
                out.append(
                    Finding(
                        "V_DRIFT",
                        rule.device,
                        _say(f"config.running.{kind}"),
                        None if before is None else line in before,
                        present,
                        parts,
                        "review the intended configuration in the lab",
                    )
                )
    return out


# The keys of one finding in report.json that hold a field or a property as it is, in order.
# `why_parts` comes after them, written by `_parts_json`.
JSON_FIELDS = ("policy_id", "device", "path", "before", "after", "why", "action")


def findings_to_dicts(findings: list[Finding]) -> list[dict[str, Any]]:
    """Each finding as report.json holds it. The evidence is copied, so a caller that changes a
    returned dict cannot reach into a finding."""
    return [
        {
            **{key: copy.deepcopy(getattr(f, key)) for key in JSON_FIELDS},
            "why_parts": _parts_json(f.why_parts),
        }
        for f in findings
    ]


def _parts_json(parts: tuple[Part, ...]) -> list[dict[str, str]]:
    """The parts in order, one key to each: `words` for ncv's own wording and `value` for text it
    read. Joined, they spell the reason. Two pieces of wording side by side are one entry, so the
    two keys take turns and how the code split a wording does not show."""
    entries: list[dict[str, str]] = []
    for part in parts:
        if not isinstance(part, Words):
            entries.append({"value": part})
        elif entries and "words" in entries[-1]:
            entries[-1]["words"] += part.text
        else:
            entries.append({"words": part.text})
    return entries
