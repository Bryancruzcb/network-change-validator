"""Copying a snapshot validates input and never publishes a partial directory."""

from __future__ import annotations

import json

import pytest

from ncv.snapshot import copy_snapshot, load_snapshot, write_sections


def test_snapshot_copy_validates_and_preserves_evidence(tmp_path, root, pre_snapshot):
    out = tmp_path / "copy"
    copy_snapshot(root / "fixtures/pre", out)
    assert load_snapshot(out) == pre_snapshot
    with pytest.raises(ValueError, match="new or empty"):
        copy_snapshot(root / "fixtures/post", out)
    assert load_snapshot(out) == pre_snapshot
    with pytest.raises(ValueError, match="does not exist"):
        copy_snapshot(tmp_path / "missing", tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def _source(tmp_path, records):
    """A snapshot directory with one device's interface records and nothing else."""
    source = tmp_path / "source"
    source.mkdir()
    section = {"r1": {"interfaces": records}}
    (source / "interface.json").write_text(json.dumps(section), encoding="utf-8")
    return source


def test_a_copy_keeps_each_admin_state_in_its_place_and_adds_none(tmp_path):
    counters = {"in_errors": 0, "crc": 0}
    records = {
        "Ethernet0/1": {"oper_status": "up", "enabled": True, **counters},
        "Ethernet0/2": {"oper_status": None, "enabled": None, **counters},
        "Ethernet0/3": {"oper_status": "down", "enabled": False, **counters},
        "Ethernet1/0": {"oper_status": "down", **counters},  # from before ncv stored `enabled`
    }
    copy = copy_snapshot(_source(tmp_path, records), tmp_path / "copy")
    # Compared as text, so that the order of the keys counts.
    copied = json.loads((copy / "interface.json").read_text(encoding="utf-8"))
    assert json.dumps(copied) == json.dumps({"r1": {"interfaces": records}})


CAPTURED = {"r1": {"start": "2026-12-24T04:05:42+00:00", "end": "2026-12-24T04:06:12+00:00"}}  # made up


@pytest.mark.parametrize(
    "provenance",
    [
        pytest.param(b'{"source": "live-pyats",\r\n  "devices": ["r1"]}', id="without capture times"),
        pytest.param(json.dumps({"captured": CAPTURED}).encode(), id="with capture times"),
        pytest.param(None, id="no SOURCE.json"),
    ],
)
def test_a_copy_keeps_source_json_byte_for_byte_and_writes_none_of_its_own(tmp_path, provenance):
    source = _source(tmp_path, {"Ethernet0/1": {"oper_status": "up"}})
    if provenance is not None:
        (source / "SOURCE.json").write_bytes(provenance)
    copied = copy_snapshot(source, tmp_path / "copy") / "SOURCE.json"
    assert (copied.read_bytes() if copied.exists() else None) == provenance


def test_a_bgp_section_keyed_by_vrf_survives_a_write_and_load(tmp_path):
    section = {
        "r1": {
            "vrfs": {
                "default": {"neighbors": {"198.51.100.1": {"state": "Established", "remote_as": 65010}}},
                "NCV": {"neighbors": {"198.51.100.1": {"state": "Idle", "remote_as": None}}},
            }
        }
    }
    write_sections(tmp_path, {"bgp": section})
    assert load_snapshot(tmp_path)["bgp"] == section


def test_an_ospf_section_keyed_by_interface_survives_a_write_and_load(tmp_path):
    section = {
        "r1": {
            "interfaces": {
                "Ethernet0/1": {"neighbors": {"2.2.2.2": {"state": "FULL"}}},
                "0.0.0.1 2.2.2.2": {"neighbors": {"2.2.2.2": {"state": None}}},
            }
        },
        "r2": {"interfaces": {}},
    }
    write_sections(tmp_path, {"ospf": section})
    assert load_snapshot(tmp_path)["ospf"] == section
