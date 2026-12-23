"""Shared fixtures: repository paths, the demo intent/snapshots, and a fake pyATS lab."""

from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from ncv.intent import Intent, load_intent
from ncv.snapshot import load_snapshot

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def root() -> Path:
    return ROOT


@pytest.fixture
def demo_intent() -> Intent:
    return load_intent(ROOT / "intents/demo.yaml")


@pytest.fixture
def pre_snapshot() -> dict[str, Any]:
    return load_snapshot(ROOT / "fixtures/pre")


@pytest.fixture
def post_snapshot() -> dict[str, Any]:
    return load_snapshot(ROOT / "fixtures/post")


@pytest.fixture
def fake_lab(monkeypatch):
    """One Genie-shaped device behind a fake testbed; never touches a real lab."""
    device = Mock()
    device.connections = {"cli": {"arguments": {"init_config_commands": ["hostname unwanted"]}}}
    device.learn.side_effect = lambda feature: SimpleNamespace(
        info={
            "ospf": {
                "vrf": {
                    "default": {
                        "address_family": {
                            "ipv4": {
                                "instance": {
                                    "1": {
                                        "areas": {
                                            "0.0.0.0": {
                                                "interfaces": {
                                                    "Gi1": {
                                                        "neighbors": {
                                                            "10.0.0.2": {
                                                                "state": "full",
                                                                "address": "10.0.0.2",
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            "bgp": {
                "instance": {
                    "default": {
                        "vrf": {"default": {"neighbor": {"203.0.113.1": {"session_state": "established"}}}}
                    }
                }
            },
            "routing": {"vrf": {"default": {"address_family": {"ipv4": {"routes": {}}}}}},
            "interface": {
                "interfaces": {"Gi1": {"oper_status": "up", "counters": {"in_errors": 0, "in_crc_errors": 0}}}
            },
        }[feature]
    )
    device.execute.return_value = "hostname r1\n"
    module = ModuleType("genie.testbed")
    module.load = Mock(return_value=SimpleNamespace(devices={"r1": device}))
    monkeypatch.setitem(sys.modules, "genie", ModuleType("genie"))
    monkeypatch.setitem(sys.modules, "genie.testbed", module)
    # Unicon is absent unless a test fakes it (tests/test_live.py does), so the capture connects
    # with exactly the arguments these tests pin, whether or not the real Unicon is installed.
    # The submodules too: once an earlier test has imported them, Python's import finds them in
    # sys.modules without looking at `unicon`. A test that fakes Unicon asks for `fake_unicon`
    # after `fake_lab`, so that the fake replaces these.
    for name in (
        "unicon",
        "unicon.eal",
        "unicon.eal.dialogs",
        "unicon.plugins",
        "unicon.plugins.generic",
        "unicon.plugins.generic.settings",
    ):
        monkeypatch.setitem(sys.modules, name, None)
    return device, module.load
