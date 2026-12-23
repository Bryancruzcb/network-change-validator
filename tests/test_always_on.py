"""Two captures of a Cisco DevNet always-on sandbox: run-always-on.sh and the two tools it adds.

No sandbox is contacted for any of this, so these tests show what the scripts do and nothing about
an NX-OS or IOS XE device. The two captures the script made of one, on 2026-12-23, are replayed in
tests/test_always_on_evidence.py. scripts/lab/raw_learn.py runs on a fake device (tests/conftest.py's lab, and
no Genie), scripts/lab/intent_from_snapshot.py on every published pre capture, and the run script
under bash with the tools that would reach a device replaced. Where the lab extra is installed, more
tests put real Unicon and Genie behind a made-up `ssh` (tests/ssh_device.py) whose answers are the
sample text Genie ships for NX-OS and for IOS XE. The sanitizer's rules for this run are in
tests/test_lab_scripts.py. Bash is needed for the run script's tests, so Windows skips them.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from test_lab_scripts import _assert_the_sweep_finds, _load_script, _password_values, _session_map

from ncv.cli import main as ncv
from ncv.intent import load_intent
from ncv.live import FIRST_BOOT_REFUSAL, ConnectGuardError

TESTBEDS = {"nxos": ("always-on-nxos.yaml", "N9K"), "iosxe": ("always-on-iosxe.yaml", "XE")}


# The two testbeds.


@pytest.mark.parametrize("os_name", TESTBEDS)
def test_each_testbed_takes_all_four_answers_from_the_environment_and_names_no_address(root, os_name):
    """They are committed and used as they are, so nothing in them may be a sandbox's address or a
    login. The connection is the one of the SSH example but for the address, the port, and the user."""
    name, device = TESTBEDS[os_name]
    text = (root / "testbeds" / name).read_text(encoding="utf-8")
    testbed = yaml.safe_load(text)
    assert list(testbed["devices"]) == [device]
    entry = testbed["devices"][device]
    assert entry["os"] == os_name
    assert entry.get("platform") == ("n9k" if os_name == "nxos" else None)
    example = yaml.safe_load((root / "testbeds" / "cml-ssh.yaml.example").read_text(encoding="utf-8"))
    r1 = example["devices"]["R1"]["connections"]["cli"]
    assert entry["connections"] == {
        "cli": {**r1, "ip": "%ENV{NCV_SSH_HOST}", "port": "%ENV{NCV_SSH_PORT}"},
    }
    login = {"username": "%ENV{NCV_SSH_USER}", "password": "%ENV{NCV_SSH_PASS}"}
    enable = {"enable": {"password": "%ENV{NCV_SSH_PASS}"}} if os_name == "iosxe" else {}
    assert testbed["testbed"]["credentials"] == {"default": login, **enable}
    assert set(_password_values(testbed)) == {"%ENV{NCV_SSH_PASS}"}
    assert not re.search(r"\d+\.\d+\.\d+\.\d+|cisco\.com", text)
    assert "SENDLINE_AFTER_CRED" not in text and "settings" not in entry["connections"]["cli"]
    header = " ".join(line.lstrip("# ") for line in text.split("\ntestbed:")[0].splitlines())
    assert "Never point this at a work production network" in header
    assert "shared" in header and "ncv only reads" in header
    ignored = (root / ".gitignore").read_text(encoding="utf-8").split()
    assert "testbeds/lab-*.yaml" in ignored and not name.startswith("lab")


# scripts/lab/intent_from_snapshot.py


def _snapshot(folder, **sections):
    folder.mkdir()
    for name, section in sections.items():
        (folder / f"{name}.json").write_text(json.dumps(section), encoding="utf-8")
    return folder


def _written_intent(root, capsys, snapshot, out):
    """The intent the tool writes for a snapshot, as YAML and as ncv loads it, with the line it prints."""
    tool = _load_script(root, "intent_from_snapshot.py")
    assert tool.main(["", str(snapshot), str(out), "made-up-id"]) == 0
    return yaml.safe_load(out.read_text(encoding="utf-8")), load_intent(out), capsys.readouterr().out


def test_the_intent_asks_for_what_the_capture_shows_and_for_nothing_it_does_not(root, capsys, tmp_path):
    """One of each: what is up or down stays, FULL and Established stay, and the routes nobody learned
    stay. A status in other words, a neighbor on its way up, and a learned route get no rule."""
    ospf = {"10.0.0.2": {"state": "FULL/DR"}, "10.0.0.3": {"state": "init"}}
    bgp = {
        "192.0.2.1": {"state": "Established", "remote_as": 65001},
        "192.0.2.2": {"state": "established", "remote_as": None},
        "192.0.2.3": {"state": "idle", "remote_as": 65003},
    }
    routes = {
        "10.0.0.0/30": {"protocol": "direct"},
        "10.0.0.1/32": {"protocol": "local"},
        "10.1.0.0/16": {"protocol": "static"},
        "10.2.0.0/30": {"protocol": "connected"},
        "10.3.0.0/16": {"protocol": "bgp"},
        "10.4.0.0/16": {"protocol": None},
    }
    ports = {
        "Ethernet1/1": {"oper_status": "up"},
        "Ethernet1/2": {"oper_status": " Down "},
        "Ethernet1/3": {"oper_status": "link-flapping"},
        "Ethernet1/4": {"oper_status": None},
    }
    snapshot = _snapshot(
        tmp_path / "first",
        ospf={"N9K": {"interfaces": {"Ethernet1/1": {"neighbors": ospf}}}},
        bgp={"N9K": {"vrfs": {"blue": {"neighbors": bgp}}}},
        routing={"N9K": {"vrfs": {"default": {"routes": routes}}}},
        interface={"N9K": {"interfaces": ports}},
        config={"N9K": {"running": "hostname made-up\nusername ops password 5 made-up\n"}},
    )
    text, _, said = _written_intent(root, capsys, snapshot, tmp_path / "intent.yaml")
    device = {"device": "N9K"}
    assert text == {
        "intent_id": "made-up-id",
        "version": 1,
        "devices": ["N9K"],
        "adjacencies": [
            {**device, "protocol": "ospf", "neighbor": "10.0.0.2", "interface": "Ethernet1/1"},
            {**device, "protocol": "bgp", "neighbor": "192.0.2.1", "vrf": "blue", "remote_as": 65001},
            {**device, "protocol": "bgp", "neighbor": "192.0.2.2", "vrf": "blue"},
        ],
        "routes": [
            {**device, "vrf": "default", "prefix": prefix, "protocol": routes[prefix]["protocol"]}
            for prefix in ("10.0.0.0/30", "10.0.0.1/32", "10.1.0.0/16", "10.2.0.0/30")
        ],
        "interfaces": [
            {**device, "name": "Ethernet1/1", "oper_status": "up"},
            {**device, "name": "Ethernet1/2", "oper_status": "down"},
        ],
    }
    assert "made-up\n" not in (tmp_path / "intent.yaml").read_text(encoding="utf-8")  # no config line
    assert said == f"{tmp_path / 'intent.yaml'}: 3 neighbor, 4 route, and 2 interface rules\n"


def test_the_intent_keeps_forty_routes_of_each_device_and_says_how_many_it_left_out(root, capsys, tmp_path):
    """Forty for each device, not forty in all: the second device here would get none."""
    routes = {f"10.0.{n}.0/24": {"protocol": "static"} for n in range(43)}
    devices = {name: {"vrfs": {"default": {"routes": routes}}} for name in ("N9K", "XE")}
    snapshot = _snapshot(tmp_path / "first", routing=devices)
    _, intent, said = _written_intent(root, capsys, snapshot, tmp_path / "intent.yaml")
    assert [sum(route.device == name for route in intent.routes) for name in ("N9K", "XE")] == [40, 40]
    assert not intent.adjacencies and not intent.interfaces
    assert said.endswith(": 0 neighbor, 80 route, and 0 interface rules (6 more routes left out)\n")


def test_a_capture_with_nothing_steady_still_gives_an_intent_ncv_loads(root, capsys, tmp_path):
    snapshot = _snapshot(tmp_path / "first", routing={"N9K": {"vrfs": {"default": {"routes": {}}}}})
    _, intent, _ = _written_intent(root, capsys, snapshot, tmp_path / "intent.yaml")
    assert intent.devices == ("N9K",)


QUIET_RUNS = {"lab-2026-09-18/bgp", "lab-2026-11-20/bgp-holdtimer", "lab-2026-11-21/ospf-deadtimer"}


def _published_runs(root):
    labs = ("lab-*/*", "srlinux-*")
    return sorted(path.parent for lab in labs for path in root.glob(f"fixtures/{lab}/pre"))


def test_the_written_intent_holds_on_every_published_pre_capture_and_sees_its_change(root, capsys, tmp_path):
    """The check the run makes, on real captures: no finding against the capture it was written from.
    Against the post capture it gives findings in each run whose change took down something it has a
    rule for. The three others lost a neighbor in the flat shape older captures have, which gets no rule."""
    seen = {}
    for number, run in enumerate(_published_runs(root)):
        intent, report = tmp_path / f"{number}.yaml", tmp_path / f"{number}-report"
        _written_intent(root, capsys, run / "pre", intent)
        codes = []
        for stage in ("pre", "post"):
            command = ["diff", str(run / "pre"), str(run / stage), "--intent", str(intent)]
            codes.append(ncv([*command, "--report", str(report)]))
        assert codes[0] == 0, run
        seen[f"{run.parent.name}/{run.name}"] = codes[1]
    assert len(seen) == len(_published_runs(root)) >= 10
    assert {name for name, code in seen.items() if code == 0} == QUIET_RUNS
    assert set(seen.values()) == {0, 1}


@pytest.mark.parametrize("arguments", [[], ["a"], ["a", "b"], ["a", "b", "c", "d"]])
def test_the_intent_writer_refuses_a_wrong_number_of_arguments(root, capsys, arguments):
    tool = _load_script(root, "intent_from_snapshot.py")
    assert tool.main(["", *arguments]) == 2
    assert capsys.readouterr().err.startswith("usage: intent_from_snapshot.py ")


def test_the_intent_writer_names_a_snapshot_it_cannot_read_and_writes_nothing(root, capsys, tmp_path):
    tool = _load_script(root, "intent_from_snapshot.py")
    assert tool.main(["", str(tmp_path / "none"), str(tmp_path / "out.yaml"), "x"]) == 1
    assert "snapshot directory does not exist" in capsys.readouterr().out
    assert not (tmp_path / "out.yaml").exists()


# scripts/lab/raw_learn.py on a fake device, with a login made up for each test.

LOGINS = ("NCV_CML_USER", "NCV_CML_PASS", "NCV_LAB_PASS", "NCV_SSH_USER", "NCV_SSH_PASS")
CONFIG = "hostname r1\nend\n"


@pytest.fixture
def raw(root, fake_lab, monkeypatch, capsys, tmp_path):
    """raw_learn.py on the fake lab's one device, whose learn sends one command through its `cli`
    connection, as Genie does. `run(features, answers, learned)` gives (exit, the lines printed, the
    files kept by name): `answers` maps a command to its text or an error to raise, and `learned` a
    feature to what learn returns or raises in place of the fake lab's own."""
    device, load = fake_lab
    user, password = f"user-{secrets.token_hex(4)}", secrets.token_hex(8)
    for name in LOGINS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NCV_SSH_USER", user)
    monkeypatch.setenv("NCV_SSH_PASS", password)
    fake_learn, out = device.learn.side_effect, tmp_path / "raw"

    def run(features="interface,routing", answers=None, learned=None):
        texts = {"show running-config": CONFIG, **(answers or {})}

        def give(value):
            if isinstance(value, Exception):
                raise value
            return value

        def learn(feature):
            device.cli.execute(f"show made-up {feature}", timeout=60)
            return give((learned or {}).get(feature)) or fake_learn(feature)

        device.cli.execute = lambda command, **_: give(texts.get(command, f"the text of {command}"))
        # a connected Genie device looks `execute` up on its connection at each call
        device.execute = lambda *args, **options: device.cli.execute(*args, **options)
        device.learn.side_effect = learn
        code = _load_script(root, "raw_learn.py").main(["", "made-up.yaml", str(out), features])
        kept = {path.name: path.read_text(encoding="utf-8") for path in sorted(out.glob("*"))}
        return code, capsys.readouterr().out.splitlines(), kept

    return SimpleNamespace(run=run, device=device, load=load, user=user, password=password, out=out)


def test_raw_learn_keeps_each_command_with_its_answer_and_ends_with_the_features_that_worked(raw):
    code, said, kept = raw.run()
    assert (code, said) == (
        0,
        [
            "r1 interface: ncv can capture it (1 command kept)",
            "r1 routing: ncv can capture it (1 command kept)",
            "r1 running config: read, 2 lines",
            "features: interface,routing",
        ],
    )
    assert list(kept) == [
        "r1_config.txt",
        "r1_interface.json",
        "r1_interface.txt",
        "r1_routing.json",
        "r1_routing.txt",
    ]
    header, command, answer = kept["r1_interface.txt"].splitlines()
    assert header.startswith("# What r1 answered, interface.") and "masked" in header
    assert (command, answer) == ("===== show made-up interface", "the text of show made-up interface")
    assert json.loads(kept["r1_interface.json"])["interfaces"]["Gi1"]["oper_status"] == "up"
    assert kept["r1_config.txt"].endswith(f"===== show running-config\n{CONFIG}")


def test_raw_learn_opens_one_session_as_a_capture_does_and_configures_nothing(raw, root):
    raw.run()
    raw.device.connect.assert_called_once()
    options = raw.device.connect.call_args.kwargs
    assert options["init_exec_commands"] == options["init_config_commands"] == []
    raw.device.disconnect.assert_called_once()
    raw.device.configure.assert_not_called()
    source = (root / "scripts" / "lab" / "raw_learn.py").read_text(encoding="utf-8")
    assert "connect_for_capture(device)" in source  # so with ncv's guard, where Unicon is installed
    assert ".connect(" not in source and ".configure" not in source


@pytest.mark.parametrize(
    ("learned", "why"),
    [
        (SimpleNamespace(info=None), "learn returned no info"),
        (SimpleNamespace(info={"made-up": "shape"}), "unsupported routing data: expected vrf or vrfs"),
        (ValueError("a line the device printed"), "ValueError (1 command kept)"),
        (SimpleNamespace(info={"vrf": {"red": "a line the device printed"}}), "invalid routing VRF red"),
    ],
    ids=["nothing learned", "a shape ncv does not know", "a learn that raises", "a record of another type"],
)
def test_a_feature_that_fails_is_named_with_its_reason_and_kept_and_the_rest_goes_on(raw, learned, why):
    """ncv's own reason is printed. An error out of Genie or Unicon is named by its type, since its text
    can hold what the device printed."""
    code, said, kept = raw.run("routing,interface", learned={"routing": learned})
    assert code == 0
    assert said[0].startswith(f"r1 routing: ncv cannot capture it: {why}")
    assert said[-1] == "features: interface"
    assert "the text of show made-up routing" in kept["r1_routing.txt"]
    assert "a line the device printed" not in "\n".join(said)


def test_an_error_of_another_kind_while_ncv_reads_the_data_is_named_by_its_type(raw, monkeypatch):
    """Only a ValueError is ncv's own reason. Nothing is known of another error's text, so it is not
    printed. No data is known to raise one, so here ncv's reader is replaced by one that does."""

    def broken(*_):
        raise TypeError("a line the device printed")

    monkeypatch.setattr("ncv.normalize.normalize_learn", broken)
    code, said, kept = raw.run("routing")
    assert (code, said[0]) == (1, "r1 routing: ncv cannot capture it: TypeError (1 command kept)")
    assert "r1_routing.json" in kept  # Genie's data is kept all the same


def test_a_command_the_device_refuses_is_kept_with_what_it_said(raw):
    """In the shape of Unicon 26.8's error for one: an error inside an error, the answer its last text."""
    inner = RuntimeError("patterns matched", ["^%"], f"show x\r\n% Permission denied for {raw.user}\r\n")
    refused = RuntimeError("Command execution failed", inner)
    code, said, kept = raw.run(answers={"show made-up routing": refused})
    assert (code, said[-1]) == (0, "features: interface")
    assert "\nshow x\n% Permission denied for <hidden>\n" in kept["r1_routing.txt"]
    assert "Permission denied" not in "\n".join(said)


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ("% Permission denied for the role\n", "empty, non-text, or CLI error running-config response"),
        ("  \n", "empty, non-text, or CLI error running-config response"),
        (TimeoutError("hostname r1 and a password"), "TimeoutError"),
    ],
)
def test_with_no_running_config_no_capture_is_possible_so_the_exit_is_1_with_the_files_kept(raw, answer, why):
    code, said, kept = raw.run(answers={"show running-config": answer})
    assert code == 1
    assert said[-2:] == [f"r1 running config: not read: {why}", "features: interface,routing"]
    assert "r1_config.txt" in kept and "r1_interface.txt" in kept


def test_with_no_feature_the_exit_is_1_with_the_files_kept(raw):
    code, said, kept = raw.run("routing", learned={"routing": SimpleNamespace(info=None)})
    assert (code, said[-1]) == (1, "features: ")
    assert list(kept) == ["r1_config.txt", "r1_routing.txt"]


def test_what_is_kept_holds_no_login_value_and_no_secret_the_sanitizer_knows(raw, monkeypatch):
    """The login in an answer, in Genie's data as a key, a value, and a number, and in the error of a
    refused command; and a secret of the device itself. A quote in a password is written another way
    in JSON, so a mask over the finished file would miss it."""
    monkeypatch.setenv("NCV_LAB_PASS", 'made"up\\one')
    monkeypatch.setenv("NCV_CML_PASS", "8675309")
    route = {"source_protocol": "static", "tag": 8675309, "by": raw.user, "note": 'x made"up\\one'}
    route["when"] = [raw.password, 7, None, True]
    routes = {"vrf": {"default": {"address_family": {"ipv4": {"routes": {"10.0.0.0/8": route}}}}}}
    routes[raw.password] = {}
    config = f"username {raw.user} password 5 $5$madeup$hash role x\nusername ops sshkey ssh-rsa AAAA a@b\n"
    code, said, kept = raw.run(
        learned={"routing": SimpleNamespace(info=routes)},
        answers={
            "show running-config": config + "crypto x\n  key-string 7 madeupkey\n",
            "show made-up interface": f"logged in as {raw.user} with {raw.password}",
        },
    )
    assert code == 0
    everything = "\n".join([*said, *kept.values()])
    for value in (raw.user, raw.password, 'made"up\\one', 'made\\"up', "8675309", "$5$", "AAAA", "madeupkey"):
        assert value not in everything, value
    assert "logged in as <hidden> with <hidden>" in kept["r1_interface.txt"]
    assert "username <hidden> password 5 <removed>" in kept["r1_config.txt"]
    stored = json.loads(kept["r1_routing.json"])
    assert stored["<hidden>"] == {}
    kept_route = stored["vrf"]["default"]["address_family"]["ipv4"]["routes"]["10.0.0.0/8"]
    assert kept_route == {
        "source_protocol": "static",
        "tag": "<hidden>",
        "by": "<hidden>",
        "note": "x <hidden>",
        "when": ["<hidden>", 7, None, True],
    }


@pytest.mark.parametrize("file", ["r1_interface.txt", "r1_routing.json"])
def test_a_login_value_the_mask_cannot_take_out_keeps_nothing_at_all(raw, monkeypatch, file):
    """A value that is part of the mask itself is still there after masking, in an answer and in
    Genie's data alike."""
    monkeypatch.setenv("NCV_CML_PASS", "hidden")
    route = {"source_protocol": "static", "by": raw.user}
    routes = {"vrf": {"default": {"address_family": {"ipv4": {"routes": {"10.0.0.0/8": route}}}}}}
    in_an_answer = {"answers": {"show made-up interface": f"I am {raw.user}"}}
    in_the_data = {"learned": {"routing": SimpleNamespace(info=routes)}}
    code, said, kept = raw.run(**(in_the_data if file.endswith(".json") else in_an_answer))
    assert (code, kept) == (1, {}) and not raw.out.exists()
    assert said[-1] == f"raw_learn.py: nothing kept: a login value was still in the masked text of {file}"
    assert not any(line.startswith("features:") for line in said)


def test_a_login_value_that_is_a_word_of_the_files_first_line_still_lets_them_be_kept(raw, monkeypatch):
    monkeypatch.setenv("NCV_CML_PASS", "secrets")
    assert raw.run()[0] == 0


def test_a_login_value_that_is_a_word_of_a_command_is_hidden_there_and_the_files_are_kept(raw, monkeypatch):
    """The command is text of the file as the answer is. Left as it was, the check for a value that
    is still there would find it, and nothing would be kept."""
    monkeypatch.setenv("NCV_CML_PASS", "running")
    code, said, kept = raw.run()
    assert (code, said[-1]) == (0, "features: interface,routing")
    assert kept["r1_config.txt"].endswith(f"===== show <hidden>-config\n{CONFIG}")


def test_ncvs_own_reason_is_masked_too_since_it_can_hold_a_name_the_device_gave(raw):
    """Here a VRF is named as the login's user is, and ncv's reason for refusing its record names it."""
    odd = SimpleNamespace(info={"vrf": {raw.user: "not a record"}})
    code, said, kept = raw.run("routing,interface", learned={"routing": odd})
    assert code == 0
    assert said[0] == "r1 routing: ncv cannot capture it: invalid routing VRF <hidden> (1 command kept)"
    assert raw.user not in "\n".join([*said, *kept.values()])


def test_a_certificate_cut_short_in_an_answer_is_left_out_and_the_rest_is_kept(raw):
    cut = "crypto pki certificate chain T\n certificate ca 01\n  3082 0330\nend\n"
    code, said, kept = raw.run(answers={"show running-config": cut})
    assert code == 0
    assert "3082" not in kept["r1_config.txt"]
    assert "<left out: the certificate on line 2 has no quit before line 4>" in kept["r1_config.txt"]


def test_a_connect_that_fails_is_named_by_its_type_and_writes_nothing(raw):
    raw.device.connect.side_effect = ConnectionError(f"the console said {raw.password}")
    code, said, kept = raw.run()
    assert (code, said, kept) == (1, ["r1: could not connect: ConnectionError"], {})
    raw.device.disconnect.assert_called_once()


def test_a_connect_the_guard_stopped_gives_the_guards_own_words(raw):
    stopped = ConnectionError("failed to connect")
    stopped.__cause__ = ConnectGuardError(FIRST_BOOT_REFUSAL)
    raw.device.connect.side_effect = stopped
    assert raw.run()[1] == [f"r1: could not connect: {FIRST_BOOT_REFUSAL}"]


def test_a_testbed_that_does_not_load_or_holds_two_devices_is_named_without_its_text(raw):
    raw.load.side_effect = ValueError(f"a line with {raw.password}")
    assert raw.run()[:2] == (1, ["raw_learn.py: could not load made-up.yaml: ValueError"])
    raw.load.side_effect = None
    raw.load.return_value = SimpleNamespace(devices={"r1": raw.device, "r2": raw.device})
    assert raw.run()[:2] == (1, ["raw_learn.py: could not load made-up.yaml: ValueError"])
    raw.device.connect.assert_not_called()


@pytest.mark.parametrize(
    "arguments", [[], ["t", "d"], ["t", "d", ""], ["t", "d", "config"], ["t", "d", "bgp,x"]]
)
def test_raw_learn_refuses_bad_usage_before_it_loads_anything(root, raw, capsys, arguments):
    assert _load_script(root, "raw_learn.py").main(["", *arguments]) == 2
    assert capsys.readouterr().err.startswith("usage: raw_learn.py ")
    raw.load.assert_not_called()


def test_raw_learn_never_writes_into_a_folder_that_is_there(root, raw, capsys, tmp_path):
    assert _load_script(root, "raw_learn.py").main(["", "t", str(tmp_path), "bgp"]) == 2
    assert capsys.readouterr().err == f"raw_learn.py: {tmp_path} already exists\n"
    raw.load.assert_not_called()


# scripts/lab/run-always-on.sh, read as text.


def _code(text):
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def test_the_run_only_reads_and_is_no_run_of_the_cml_lab(root):
    text = (root / "scripts" / "lab" / "run-always-on.sh").read_text(encoding="utf-8")
    code = _code(text)
    for word in ("configure", "labctl.py", "cml_", "lab_init", "lab_reset", "ctl ", "cap_start", "set -x"):
        assert word not in code, word
    assert not re.findall(r"\$\{?NCV_\w+_PASS", code)  # no line expands a password
    assert "run-always-on.sh" not in _session_map(root).values()


def test_the_run_sets_what_the_helpers_read_before_it_calls_them(root):
    """lab_init does it for the other runs. `snap` ends the script when `intent` is not set, so it is set
    before the first one although the file is written after it."""
    text = _code((root / "scripts" / "lab" / "run-always-on.sh").read_text(encoding="utf-8"))
    first = text.index('\nstep "1/7')
    for name in ("py", "testbed", "stamp", "run", "out", "log", "intent", "unexpected", "capturing", "began"):
        assert text.index(f"\n{name}=") < first, name
    order = [
        "[[ $NCV_SSH_HOST =~",
        "lab_ask NCV_SSH_PORT",
        "[[ $NCV_SSH_PORT =~",
        "[[ $NCV_SSH_USER =~",
        "lab_ask NCV_SSH_PASS",
        "mkdir -p",
        "trap cleanup EXIT",
        "lab_tcp ",
        '"$here/raw_learn.py"',
        "\nsnap first",
        '"$here/intent_from_snapshot.py"',
        "compare first first baseline",
        'sleep "$gap"',
        "\nsnap second",
        "compare first second repeat",
        '"$here/compare_captures.py"',
        "\nlab_finish",
    ]
    positions = [text.index(step) for step in order]
    assert positions == sorted(positions)
    assert re.findall(r'^step "(\d/7)', text, re.M) == [f"{n}/7" for n in range(1, 8)]


# scripts/lab/run-always-on.sh, run. $NCV_PYTHON is the stand-in below: what would reach a device logs
# its call, and what needs none runs for real. raw_learn.py prints $T_RAW and exits with
# $T_CODES/raw_learn; the nth `ncv snapshot` copies $T_CAPTURES/<stage>, or exits with
# $T_CODES/snapshot-<n>. With T_LEAK set, raw_learn.py prints the password too. intent_from_snapshot.py
# exits with $T_CODES/intent when that is there. With T_CTRL_C set, keep_transcripts.py is sent a Ctrl-C
# as it starts, and so is the script's shell, as a second Ctrl-C from the keyboard would be.

STAND_IN = """#!/usr/bin/env bash
code() { [ ! -f "$T_CODES/$1" ] || exit "$(cat "$T_CODES/$1")"; }
tool=${1##*/}
case "$tool $3" in
  "-c "*) code import; exit 0 ;;
  "-m snapshot")
    echo "snapshot ${7##*/} $5 $9 known_hosts=$(ls output/lab | grep -c known_hosts)" >> "$T_CALLS"
    code "snapshot-$(grep -c ^snapshot "$T_CALLS")"
    mkdir -p "$7" && cp -r "$T_CAPTURES/${7##*/}/." "$7"
    exit ;;
  "-m diff") code "diff-$(basename "$9")" ;;
esac
case $tool in
  raw_learn.py)
    echo "raw_learn $2 $4" >> "$T_CALLS"
    [ -z "${T_LEAK:-}" ] || echo "the device said $NCV_SSH_PASS"
    printf '%b' "$T_RAW"
    code raw_learn; exit 0 ;;
  intent_from_snapshot.py) code intent ;;
  keep_transcripts.py)
    echo "keep_transcripts $# ${3##*-}" >> "$T_CALLS"
    [ -z "${T_CTRL_C:-}" ] || { kill -INT $PPID; kill -INT $$; } ;;
esac
exec "$T_REAL_PY" "$@"
"""
OPEN, REFUSED = "exit 0", 'echo "bash: connect: Connection refused" >&2; exit 1'
HOST, USER, PASSWORD = "192.0.2.7", "made-up-user", "made-up-password"
TYPED = f"{HOST}\n\n{USER}\n{PASSWORD}\n"
RAW = "N9K interface: ncv can capture it (5 commands kept)\\nfeatures: interface,routing\\n"
CALLS = [
    "raw_learn testbeds/always-on-nxos.yaml interface,routing,ospf,bgp",
    "snapshot first testbeds/always-on-nxos.yaml interface,routing known_hosts=0",
    "sleep 120",
    "snapshot second testbeds/always-on-nxos.yaml interface,routing known_hosts=0",
    "keep_transcripts 4 unicon",
]
WARNING = "a password value appears in output/lab/always-on-nxos-t.log; do not publish it"

needs_bash = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="needs bash; Windows has no dependable bash on PATH",
)


@pytest.fixture
def always_on(root, tmp_path):
    """Run a copy of the script. Gives the process, the calls its stand-ins logged, its log's lines, and
    the copy's folder. A transcript of a failed connect to the sandbox waits in the transcripts folder,
    stamped far ahead, as Unicon would have written it during the run."""
    clone, bin_dir, codes = tmp_path / "clone", tmp_path / "bin", tmp_path / "codes"
    shutil.copytree(root / "scripts" / "lab", clone / "scripts" / "lab")
    (clone / "testbeds").mkdir()
    for path in (root / "testbeds").iterdir():
        shutil.copy(path, clone / "testbeds" / path.name)
    bin_dir.mkdir()
    codes.mkdir()
    transcripts = tmp_path / "transcripts"
    transcripts.mkdir()
    stamp = "2999-12-31 23:59:58,000: %UNICON-INFO: "
    (transcripts / "N9K-cli-29991231T235958000.log").write_text(
        f"{stamp}+++ connection to spawn: ssh -l {USER} {HOST} -p 22, id: 1 +++\n"
        f"Unable to negotiate with {HOST} port 22: no matching host key type found. Their offer: ssh-rsa\n",
        encoding="utf-8",
    )
    fixture = root / "fixtures" / "lab-2026-12-20" / "second-platform-cat8000v"
    captures = tmp_path / "captures"
    for stage in ("first", "second"):
        shutil.copytree(fixture / "pre", captures / stage)

    def run(*arguments, typed=TYPED, port=OPEN, exits=None, second="pre", stand_ins=None, **extra):
        if second != "pre":
            shutil.rmtree(captures / "second")
            shutil.copytree(fixture / second, captures / "second")
        scripts = {
            "python": STAND_IN,
            "timeout": f'#!/bin/sh\necho "port $*" >> "$T_CALLS.port"\n{port}\n',
            "sleep": '#!/bin/sh\necho "sleep $*" >> "$T_CALLS"\n',
            **(stand_ins or {}),
        }
        for name, text in scripts.items():
            (bin_dir / name).write_text(text, encoding="utf-8")
            (bin_dir / name).chmod(0o755)
        for name, code in (exits or {}).items():
            (codes / name).write_text(str(code), encoding="utf-8")
        unset = (*LOGINS, "NCV_SSH_HOST", "NCV_SSH_PORT", "NCV_TESTBED", "NCV_GAP")
        env = {key: value for key, value in os.environ.items() if key not in unset}
        env.update(
            PATH=f"{bin_dir}{os.pathsep}{env['PATH']}",
            PYTHONPATH=os.pathsep.join(filter(None, [str(root / "src"), env.get("PYTHONPATH")])),
            NCV_PYTHON=str(bin_dir / "python"),
            NCV_STAMP="t",
            NCV_TRANSCRIPTS=str(transcripts),
            T_CALLS=str(tmp_path / "calls"),
            T_CAPTURES=str(captures),
            T_CODES=str(codes),
            T_REAL_PY=sys.executable,
            T_RAW=RAW,
        )
        env.update(extra)
        command = ["bash", str(clone / "scripts" / "lab" / "run-always-on.sh"), *(arguments or ("nxos",))]
        result = subprocess.run(command, input=typed, capture_output=True, text=True, env=env, timeout=60)

        def lines(path):
            return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

        log = lines(clone / "output" / "lab" / "always-on-nxos-t.log")
        return SimpleNamespace(result=result, calls=lines(tmp_path / "calls"), log=log, clone=clone)

    return run


def _nothing_shown(done):
    shown = "\n".join([done.result.stdout, done.result.stderr, *done.log])
    return USER not in shown and PASSWORD not in shown


@needs_bash
def test_the_run_captures_twice_compares_and_exits_0(always_on):
    done = always_on(exits=None)
    assert done.result.returncode == 0, done.result.stdout + done.result.stderr
    assert done.calls == CALLS
    text = "\n".join(done.log)
    assert f"{HOST} port 22: open" in done.log
    assert "baseline exit=0" in done.log
    assert "repeat exit=0 (0: no rule broke; 1: something that was up or present is not)" in done.log
    assert "captures/always-on-nxos-t/first and captures/always-on-nxos-t/second hold the same data" in text
    assert "same-data exit=0 (0: the same data; 1: the lines above differ)" in done.log
    assert "Not checked by this intent" in text
    assert " done: captures in " in text  # by which docs/ALWAYS-ON.md tells an exit 0 from the log alone
    assert (done.clone / "captures" / "always-on-nxos-t" / "intent.yaml").is_file()
    assert _nothing_shown(done)
    # the exit trap: the masked extract of the connect, then the password scan, which finds nothing
    (extract,) = (done.clone / "output" / "lab" / "always-on-nxos-t-unicon").iterdir()
    kept = extract.read_text(encoding="utf-8")
    assert "no matching host key type found. Their offer: ssh-rsa" in kept and USER not in kept
    assert "no testbed address known, so every ssh transcript was taken" in done.log[-1]
    assert WARNING not in text


@needs_bash
def test_iosxe_uses_its_own_testbed_and_names(always_on):
    done = always_on("iosxe", T_RAW="features: interface\\n")
    assert done.result.returncode == 0, done.result.stdout + done.result.stderr
    assert done.calls[:2] == [
        "raw_learn testbeds/always-on-iosxe.yaml interface,routing,ospf,bgp",
        "snapshot first testbeds/always-on-iosxe.yaml interface known_hosts=0",
    ]
    assert (done.clone / "output" / "lab" / "always-on-iosxe-t.log").is_file()


@needs_bash
def test_a_device_somebody_else_changed_in_between_is_recorded_and_the_exit_stays_0(always_on):
    done = always_on(second="post")
    assert done.result.returncode == 0
    text = "\n".join(done.log)
    assert "repeat exit=1 (" in text and "same-data exit=1 (" in text
    assert "V_" not in text  # the findings are in the report, not in the log
    report = done.clone / "output" / "lab" / "always-on-nxos-t-repeat" / "report.json"
    assert json.loads(report.read_text(encoding="utf-8"))["findings"]


@needs_bash
def test_a_comparison_that_fails_altogether_does_not_change_the_exit_either(always_on):
    done = always_on(exits={"diff-always-on-nxos-t-repeat": 2})
    assert done.result.returncode == 0
    assert any(line.startswith("repeat exit=2 (") for line in done.log)
    assert any(line.startswith("same-data exit=0 (") for line in done.log)


@needs_bash
@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("sandbox example.com\n", "not a host name"),
        ("192.0.2.7;id\n", "not a host name"),
        ("$(id)\n", "not a host name"),
        ("`id`\n", "not a host name"),
        ("https://sandbox.example.com\n", "not a host name"),
        ("ops@sandbox.example.com\n", "not a host name"),
        ("sandbox.example.com:22\n", "not a host name"),
        ("-oProxyCommand\n", "not a host name"),
        ("a/../../b\n", "not a host name"),
        (f"{HOST}\n22;id\n", "not a port"),
        (f"{HOST}\nssh\n", "not a port"),
        (f"{HOST}\n$(id)\n", "not a port"),
        (f"{HOST}\n-1\n", "not a port"),
        (f"{HOST}\n22\nops -oProxyCommand=id\n", "user name holds"),
        (f"{HOST}\n22\n-oProxyCommand=id\n", "user name holds"),
        (f"{HOST}\n22\nops'\n", "user name holds"),
    ],
)
def test_an_answer_that_could_mean_something_to_a_shell_or_to_ssh_is_refused_before_it_is_used(
    always_on, typed, said
):
    """lab_tcp puts the host and the port into a `bash -c` string, and Unicon splits its ssh command at
    spaces, so a user name with one would give ssh another argument (measured on Unicon 26.8)."""
    done = always_on(typed=typed + "never-asked\n" * 3)
    assert done.result.returncode == 2
    assert said in done.result.stderr.splitlines()[-1]
    assert (done.calls, done.log) == ([], [])
    assert not (done.clone / "captures").exists() and not (done.clone / "output").exists()
    assert not list(done.clone.parent.glob("calls.port"))
    assert typed.split("\n")[-2] not in done.result.stderr + done.result.stdout  # nothing is echoed


@needs_bash
def test_an_answer_set_before_the_run_is_checked_too_and_said_to_be_used(always_on):
    done = always_on(typed="", NCV_SSH_HOST="x$(id)")
    assert (done.result.returncode, done.calls) == (2, [])
    assert "NCV_SSH_HOST is already set in this terminal and is used as it is." in done.result.stderr
    login = {"NCV_SSH_HOST": HOST, "NCV_SSH_PORT": "8181", "NCV_SSH_USER": USER, "NCV_SSH_PASS": PASSWORD}
    done = always_on(typed="", **login)
    assert done.result.returncode == 0
    assert f"{HOST} port 8181: open" in done.log
    assert _nothing_shown(done)


@needs_bash
def test_an_empty_answer_is_asked_for_again_and_a_closed_input_ends_the_run(always_on):
    assert always_on(typed=f"\n\n{HOST}\n\n\n{USER}\n\n{PASSWORD}\n").result.returncode == 0
    for typed, name in (("", "HOST"), (f"{HOST}\n22\n", "USER"), (f"{HOST}\n22\n{USER}\n", "PASS")):
        done = always_on(typed=typed)
        assert done.result.returncode == 2
        assert f"no answer for NCV_SSH_{name}: the input closed" in done.result.stderr


@needs_bash
@pytest.mark.parametrize("arguments", [["ios"], ["nxos", "iosxe"], ["nxos", ""], ["../nxos"], [""]])
def test_any_other_argument_is_refused_with_the_usage(always_on, arguments):
    done = always_on(*arguments)
    assert (done.result.returncode, done.result.stdout, done.calls) == (2, "", [])
    assert done.result.stderr == "usage: run-always-on.sh nxos|iosxe\n"


@needs_bash
@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_h_prints_the_header_and_starts_nothing(always_on, root, flag):
    done = always_on(flag, typed="")
    text = (root / "scripts" / "lab" / "run-always-on.sh").read_text(encoding="utf-8")
    assert (done.result.returncode, done.result.stderr, done.calls) == (0, "", [])
    lines = done.result.stdout.splitlines()
    assert lines[0] == text.splitlines()[1].removeprefix("# ")
    assert "set -uo pipefail" not in done.result.stdout and not any(line.startswith("#") for line in lines)


@needs_bash
@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("cml-ssh.yaml.example", "run: unset NCV_TESTBED"),
        ("r3-ssh.yaml", "run: unset NCV_TESTBED"),
        ("always-on-iosxe.yaml", "run: unset NCV_TESTBED"),
        ("none.yaml", "is missing"),
    ],
)
def test_a_testbed_that_is_not_a_copy_of_this_runs_own_is_refused_before_any_question(always_on, name, said):
    """A device of the CML lab, named by a testbed left in NCV_TESTBED, would be sent the sandbox's
    login."""
    done = always_on(typed="", NCV_TESTBED=f"testbeds/{name}")
    assert (done.result.returncode, done.calls) == (2, [])
    assert said in done.result.stderr


@needs_bash
def test_the_guides_commands_make_a_copy_of_the_testbed_with_another_ssh_option_and_use_it(always_on, root):
    """The three lines docs/ALWAYS-ON.md gives for a device older than ssh accepts, run as they stand."""
    guide = (root / "docs" / "ALWAYS-ON.md").read_text(encoding="utf-8")
    copy, change, again = [line.strip() for line in guide.splitlines() if "lab-always-on.yaml" in line]
    done = always_on()  # makes the clone and its stand-ins
    subprocess.run(["bash", "-ec", f"{copy}\n{change}"], cwd=done.clone, check=True, timeout=60)
    text = (done.clone / "testbeds" / "lab-always-on.yaml").read_text(encoding="utf-8")
    committed = (root / "testbeds" / "always-on-nxos.yaml").read_text(encoding="utf-8")
    old, new = yaml.safe_load(committed), yaml.safe_load(text)
    cli = old["devices"]["N9K"]["connections"]["cli"]
    cli["ssh_options"] = f"-o HostKeyAlgorithms=+ssh-rsa {cli['ssh_options']}"
    assert new == old
    setting, command = again.split(" ", 1)
    assert command == "bash scripts/lab/run-always-on.sh nxos"
    name, testbed = setting.split("=")
    shutil.rmtree(done.clone / "captures")
    done = always_on(**{name: testbed})
    assert done.result.returncode == 0, done.result.stdout + done.result.stderr
    assert done.calls[len(CALLS)] == f"raw_learn {testbed} interface,routing,ospf,bgp"


@needs_bash
def test_what_the_run_needs_is_checked_before_the_first_question(always_on):
    done = always_on(typed="", exits={"import": 1})
    assert (done.result.returncode, done.calls) == (2, [])
    assert "cannot import pyATS and ncv" in done.result.stderr and ".venv" in done.result.stderr
    done = always_on(typed="", NCV_GAP="two minutes")
    assert (done.result.returncode, done.calls) == (2, [])
    assert "NCV_GAP must be a number of seconds" in done.result.stderr


@needs_bash
def test_ncv_gap_sets_the_wait(always_on):
    assert "sleep 5" in always_on(NCV_GAP="5").calls


@needs_bash
def test_an_old_host_key_file_is_deleted_before_the_first_connect(always_on, tmp_path):
    keys = tmp_path / "clone" / "output" / "lab" / "known_hosts"
    keys.parent.mkdir(parents=True)
    keys.write_text("an old key\n", encoding="utf-8")
    assert always_on().calls == CALLS  # each snapshot's call says how many such files it found


@needs_bash
@pytest.mark.parametrize("leak", [False, True])
@pytest.mark.parametrize(
    ("options", "code", "made", "said"),
    [
        ({"port": REFUSED}, 4, 0, "result: nothing was reached at that address and port"),
        ({"exits": {"raw_learn": 1}}, 1, 1, "stopping before any capture"),
        ({"T_RAW": "features: \\n"}, 1, 1, "stopping before any capture"),
        ({"T_RAW": "no last line\\n"}, 1, 1, "stopping before any capture"),
        ({"exits": {"snapshot-1": 2}}, 1, 2, "the first capture failed"),
        ({"exits": {"intent": 1}}, 1, 2, "no intent could be written from the first capture"),
        ({"exits": {"diff-always-on-nxos-t-baseline": 1}}, 1, 2, "a fault in these scripts"),
        ({"exits": {"snapshot-2": 2}}, 1, 4, "the second capture failed"),
    ],
    ids=["port", "raw_learn fails", "no feature", "no last line", "first", "intent", "baseline", "second"],
)
def test_every_early_way_out_keeps_the_masked_connect_and_scans_the_log(
    always_on, options, code, made, said, leak
):
    """A connect that fails is the case the extract is for: it holds ssh's own line. With `leak` the
    password reached the log, and the warning is its last line, once."""
    done = always_on(**options, **({"T_LEAK": "1"} if leak else {}))
    assert done.result.returncode == code, done.result.stdout + done.result.stderr
    assert done.calls == [*CALLS[:made], CALLS[-1]]
    steps = [line for line in done.log if line.startswith("== ")]
    leaked = leak and code != 4
    assert said in steps[-2 if leaked else -1]
    assert not any("done: captures in" in line for line in done.log)
    assert sum(WARNING in line for line in done.log) == int(leaked)
    assert not leaked or WARNING in done.log[-1]
    assert done.log[-2 if leaked else -1].startswith("kept 1 masked console transcript in ")
    assert list((done.clone / "output" / "lab" / "always-on-nxos-t-unicon").iterdir())


@needs_bash
def test_an_interrupted_wait_keeps_the_masked_connect_too(always_on):
    """Ctrl-C goes to the whole process group, so the stand-in for `sleep` sends it to the script's
    shell and to itself."""
    done = always_on(stand_ins={"sleep": "#!/bin/sh\nkill -INT $PPID\nkill -INT $$\n"})
    assert done.result.returncode in (-signal.SIGINT, 128 + signal.SIGINT)
    assert done.calls == [*CALLS[:2], CALLS[-1]]
    assert list((done.clone / "output" / "lab" / "always-on-nxos-t-unicon").iterdir())


@needs_bash
def test_a_second_ctrl_c_on_the_way_out_stops_neither_the_extract_nor_the_password_scan(always_on):
    """The exit trap ignores Ctrl-C before it starts. Without that, a second one from a person who
    does not want to wait would end the trap between its two parts, and the log would go unread."""
    done = always_on(exits={"raw_learn": 1}, T_LEAK="1", T_CTRL_C="1")
    assert done.result.returncode == 1, done.result.stdout + done.result.stderr
    assert done.calls == [CALLS[0], CALLS[-1]]
    assert list((done.clone / "output" / "lab" / "always-on-nxos-t-unicon").iterdir())
    assert WARNING in done.log[-1]


@needs_bash
def test_the_features_are_the_ones_this_run_was_given_not_an_earlier_runs_in_the_same_log(
    always_on, tmp_path
):
    """The log is added to, and the stamp in its name counts minutes, so a run that is started again
    within the minute finds the line of the one before it."""
    log = tmp_path / "clone" / "output" / "lab" / "always-on-nxos-t.log"
    log.parent.mkdir(parents=True)
    log.write_text("features: bgp\n", encoding="utf-8")
    assert always_on().calls == CALLS


# The whole run and raw_learn.py on real Unicon and Genie, behind a made-up ssh.

needs_genie = pytest.mark.skipif(
    sys.platform == "win32" or any(importlib.util.find_spec(name) is None for name in ("unicon", "genie")),
    reason="needs Unicon and Genie (the lab extra)",
)
SSH_DEVICE = Path(__file__).with_name("ssh_device.py")
NXOS_CONFIG = """!Command: show running-config
!Time: Tue Dec 22 10:05:00 2026
hostname n9k
username ops password 5 $5$madeup$hash  role network-operator
username ops sshkey ssh-rsa AAAAmadeup made.up@example.com
end
"""


@pytest.fixture
def sandbox(root, tmp_path, monkeypatch):
    """A made-up sandbox: `ssh` first on PATH is tests/ssh_device.py, which answers `show interface` and
    its companions with the sample text Genie ships for NX-OS. Its testbeds are copies of the committed
    ones with no waits after a disconnect. Its address is this machine's, so no lab session can take the
    transcripts Unicon writes to /tmp for its own. Gives the environment's additions, `become` to change
    the device, `heard` to read what reached it, the testbeds by os, and the password."""
    sample = pytest.importorskip("genie.libs.ops.interface.nxos.tests.interface_output").InterfaceOutput
    password = secrets.token_hex(8)
    answers = {
        "show interface": sample.ShowInterface_all,
        "show vrf all interface": sample.ShowVrfAllInterface_all,
        "show interface switchport": sample.ShowInterfaceSwitchport_all,
        "show ip interface vrf all": sample.ShowIpInterfaceVrfAll_all,
        "show running-config": NXOS_CONFIG,
    }
    device = tmp_path / "device.json"

    def become(**changes):
        made_up = {"password": password, "prompt": "n9k# ", "answers": answers, **changes}
        device.write_text(json.dumps(made_up), encoding="utf-8")

    become()
    typed = tmp_path / "typed.jsonl"
    typed.touch()
    ssh = tmp_path / "sandbox-bin" / "ssh"
    ssh.parent.mkdir()
    command = shlex.join([sys.executable, str(SSH_DEVICE), str(device), str(typed)])
    ssh.write_text(f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8")
    ssh.chmod(0o755)
    quick = "        settings: {POST_DISCONNECT_WAIT_SEC: 0, GRACEFUL_DISCONNECT_WAIT_SEC: 0}\n        port:"
    testbeds = {os_name: tmp_path / f"lab-{name}" for os_name, (name, _) in TESTBEDS.items()}
    for path in testbeds.values():
        text = (root / "testbeds" / path.name.removeprefix("lab-")).read_text(encoding="utf-8")
        path.write_text(text.replace("        port:", quick), encoding="utf-8")
    env = {
        "PATH": f"{ssh.parent}{os.pathsep}{os.environ['PATH']}",
        "NCV_SSH_HOST": "127.0.0.1",
        "NCV_SSH_PORT": "22",
        "NCV_SSH_USER": "made-up-user",
        "NCV_SSH_PASS": password,
    }

    def heard():
        return [json.loads(line) for line in typed.read_text(encoding="utf-8").splitlines()]

    return SimpleNamespace(env=env, testbeds=testbeds, become=become, heard=heard, password=password)


SHOWS_ONLY = re.compile(r"show |exit$")


@needs_genie
def test_raw_learn_records_genies_commands_on_a_connected_device_and_ncv_takes_the_sample(
    root, sandbox, monkeypatch, capsys, tmp_path
):
    """The trap this holds: a wrapper on `device.execute` of a connected device records nothing and raises
    nothing. Routing is a feature this device does not answer for, so it fails and is named."""
    for name, value in sandbox.env.items():
        monkeypatch.setenv(name, value)
    out = tmp_path / "raw"
    code = _load_script(root, "raw_learn.py").main(
        ["", str(sandbox.testbeds["nxos"]), str(out), "interface,routing"]
    )
    said = capsys.readouterr().out
    assert code == 0, said
    assert said.splitlines()[-1] == "features: interface"
    count = re.search(r"^N9K interface: ncv can capture it \((\d+) commands kept\)$", said, re.M)
    assert count and int(count[1]) >= 4
    text = (out / "N9K_interface.txt").read_text(encoding="utf-8")
    assert "===== show interface\n" in text and "===== show vrf all interface\n" in text
    assert "admin state is" in text
    assert "N9K routing: ncv cannot capture it: " in said
    assert "Invalid command" in (out / "N9K_routing.txt").read_text(encoding="utf-8")
    config = (out / "N9K_config.txt").read_text(encoding="utf-8")
    assert "$5$" not in config and "AAAAmadeup" not in config and "hostname n9k" in config
    everything = said + "".join(path.read_text(encoding="utf-8") for path in out.iterdir())
    assert sandbox.password not in everything and "made-up-user" not in everything
    (arguments,) = [value for kind, value in sandbox.heard() if kind == "ssh"]
    assert arguments[:5] == ["-l", "made-up-user", "127.0.0.1", "-p", "22"]
    commands = [value for kind, value in sandbox.heard() if kind == "typed"]
    assert commands and all(SHOWS_ONLY.match(command) for command in commands), commands


@needs_genie
def test_the_iosxe_testbed_connects_too_and_a_device_with_no_feature_still_leaves_its_answers(
    root, sandbox, monkeypatch, capsys, tmp_path
):
    """The other testbed through the same made-up ssh, now an IOS XE prompt already in enable mode, which
    answers for its running config and nothing else. On IOS XE Unicon's connect sends `enable`, and that is
    the one thing it sends that is no show command."""
    sandbox.become(prompt="XE#", answers={"show running-config": "hostname XE\nend\n"})
    for name, value in sandbox.env.items():
        monkeypatch.setenv(name, value)
    testbed, out = str(sandbox.testbeds["iosxe"]), tmp_path / "raw"
    code = _load_script(root, "raw_learn.py").main(["", testbed, str(out), "interface"])
    said = capsys.readouterr().out.splitlines()
    assert said[0].startswith("XE interface: ncv cannot capture it: ")
    assert (code, said[1:]) == (1, ["XE running config: read, 2 lines", "features: "])
    assert "===== show interfaces\n" in (out / "XE_interface.txt").read_text(encoding="utf-8")
    commands = {value for kind, value in sandbox.heard() if kind == "typed"}
    assert "show running-config" in commands
    assert {command for command in commands if not SHOWS_ONLY.match(command)} == {"enable"}


@pytest.fixture
def listening():
    """A port that accepts a connection, for the run's own port check."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(8)
        yield str(server.getsockname()[1])


def _whole_run(root, tmp_path, sandbox, port, os_name="nxos"):
    """run-always-on.sh with nothing replaced but ssh."""
    clone = tmp_path / "clone"
    shutil.copytree(root / "scripts" / "lab", clone / "scripts" / "lab")
    unset = (*LOGINS, "NCV_TESTBED")
    env = {key: value for key, value in os.environ.items() if key not in unset} | sandbox.env
    env |= {
        "NCV_SSH_PORT": port,
        "NCV_TESTBED": str(sandbox.testbeds[os_name]),
        "NCV_GAP": "0",
        "NCV_STAMP": "t",
    }
    env |= {"NCV_PYTHON": sys.executable}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(root / "src"), os.environ.get("PYTHONPATH")]))
    command = ["bash", str(clone / "scripts" / "lab" / "run-always-on.sh"), os_name]
    result = subprocess.run(command, input="", capture_output=True, text=True, env=env, timeout=120)
    return result, clone / "captures" / f"always-on-{os_name}-t", clone / "output" / "lab"


IOSXE_CONFIG = """Building configuration...

Current configuration : 96 bytes
!
hostname XE
username ops privilege 15 secret 9 $9$madeup$hash
end
"""


def _become_iosxe(sandbox):
    """The made-up device as an IOS XE one already in enable mode, with Genie's IOS XE sample text."""
    sample = pytest.importorskip("genie.libs.ops.interface.iosxe.tests.interface_output").InterfaceOutput
    answers = {
        "show interfaces": sample.ShowInterfaces_all,
        "show vrf": sample.ShowVrf_all,
        "show interfaces accounting": sample.ShowInterfacesAccounting_all,
        "show ip interface": sample.ShowIpInterfaces_all,
        "show ipv6 interface": sample.ShowIpv6Interfaces_all,
        "show running-config": IOSXE_CONFIG,
    }
    sandbox.become(prompt="XE#", answers=answers)


@needs_genie
@pytest.mark.parametrize(("os_name", "beside_shows"), [("nxos", set()), ("iosxe", {"enable"})])
def test_the_whole_run_on_a_made_up_sandbox_only_reads_it(
    root, tmp_path, sandbox, listening, os_name, beside_shows
):
    """Real raw_learn.py, `ncv snapshot`, Unicon, and Genie, three sessions in all, once for each
    testbed. This rehearses the scripts. The device is made up and its text is Genie's sample. On
    IOS XE Unicon's connect sends `enable`, and that is the one thing typed that is no show command."""
    if os_name == "iosxe":
        _become_iosxe(sandbox)
    device = TESTBEDS[os_name][1]
    result, captures, logs = _whole_run(root, tmp_path, sandbox, listening, os_name)
    assert result.returncode == 0, result.stdout + result.stderr
    log = (logs / f"always-on-{os_name}-t.log").read_text(encoding="utf-8")
    assert f"{device} interface: ncv can capture it (" in log and "features: interface\n" in log
    assert "baseline exit=0" in log and "repeat exit=0 (" in log and "same-data exit=0 (" in log
    for stage in ("first", "second"):
        section = json.loads((captures / stage / "interface.json").read_text(encoding="utf-8"))
        statuses = {port["oper_status"] for port in section[device]["interfaces"].values()}
        assert statuses & {"up", "down"}, statuses
    assert load_intent(captures / "intent.yaml").interfaces
    heard = sandbox.heard()
    assert [kind for kind, _ in heard].count("ssh") == 3
    typed = {value for kind, value in heard if kind == "typed"}
    assert "show running-config" in typed
    assert {value for value in typed if not SHOWS_ONLY.match(value)} == beside_shows
    folders = {name: list((logs / f"always-on-{os_name}-t-{name}").iterdir()) for name in ("raw", "unicon")}
    kept = {name: [path.read_text(encoding="utf-8") for path in paths] for name, paths in folders.items()}
    # Unicon writes to /tmp whatever is set, so another test's transcripts can be among them
    assert sum(f" 127.0.0.1 -p {listening} " in text for text in kept["unicon"]) == 3
    for text in (result.stdout, result.stderr, log, *kept["raw"], *kept["unicon"]):
        assert sandbox.password not in text and "made-up-user" not in text
    # the raw copy of the running config is masked; the captures are not, and are never published as they are
    assert not any("madeup$hash" in text or "AAAAmadeup" in text for text in kept["raw"])
    # the copy the guide tells its reader to make first, and to read line by line
    copy = tmp_path / "copy"
    assert _load_script(root, "sanitize_capture.py").main(["", str(captures), str(copy)]) == 0
    for stage in ("first", "second"):
        config = json.loads((captures / stage / "config.json").read_text(encoding="utf-8"))[device]["running"]
        copied = json.loads((copy / stage / "config.json").read_text(encoding="utf-8"))[device]["running"]
        assert "madeup$hash" in config and "hostname " in copied
        assert "madeup$hash" not in copied and "AAAAmadeup" not in copied


@needs_genie
def test_a_connect_ssh_gives_up_on_leaves_sshs_own_line_in_the_extract(root, tmp_path, sandbox, listening):
    """The case the steps for the owner end with: the two sides share no host key algorithm."""
    line = "Unable to negotiate with 127.0.0.1 port 22: no matching host key type found. Their offer: ssh-rsa"
    sandbox.become(refuses=line)
    result, captures, logs = _whole_run(root, tmp_path, sandbox, listening)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "N9K: could not connect: " in result.stdout
    assert not (logs / "always-on-nxos-t-raw").exists() and not list(captures.iterdir())
    extracts = [path.read_text(encoding="utf-8") for path in (logs / "always-on-nxos-t-unicon").iterdir()]
    assert any(line in text for text in extracts)


# The words of the docs.

# Where the repository says that the always-on run has not run on NX-OS. It ran on 2026-12-23 on an IOS XE
# sandbox. Its first run on an NX-OS one makes each of these false.
CAVEATS = {
    "scripts/lab/run-always-on.sh": ["The always-on run has not run on NX-OS"],
    "scripts/lab/raw_learn.py": ["It has not run on an NX-OS device"],
    "scripts/lab/README.md": ["The always-on run has not run on NX-OS"],
    "docs/ALWAYS-ON.md": ["The always-on run has not run on NX-OS"],
    "docs/LIVE.md": ["The always-on run has not run on NX-OS"],
    "README.md": ["The always-on run has not run on NX-OS"],
    "testbeds/always-on-nxos.yaml": ["This file has not run against a device, only against a made-up ssh."],
}


@pytest.mark.parametrize("name", sorted(CAVEATS))
def test_the_sweep_finds_each_sentence_the_first_always_on_run_on_nxos_makes_false(root, name):
    _assert_the_sweep_finds(root, name, CAVEATS[name])


def test_the_steps_for_the_owner_give_the_scripts_own_commands_and_exits(root):
    guide = (root / "docs" / "ALWAYS-ON.md").read_text(encoding="utf-8")
    flat = " ".join(guide.split())
    for os_name in TESTBEDS:
        assert f"bash scripts/lab/run-always-on.sh {os_name}\n" in guide
    script = (root / "scripts" / "lab" / "run-always-on.sh").read_text(encoding="utf-8")
    prompts = re.findall(r'^(?:ask_shown|lab_ask) NCV_\w+ "([^"(]+?)(?: \(|")', script, re.M)
    assert len(prompts) == 4
    for prompt in prompts:  # the four questions, as the script words them
        assert f"`{prompt}`" in guide, prompt
    for code in ("0", "1", "2", "4"):
        assert re.search(rf"^\| {code} \|", guide, re.M), code
    assert "one reservation at a time" in flat
    assert "every line" in flat and "other people" in flat
    assert "a line with `done: captures in` means 0" in flat
    # what a person looks for in the catalog, in the catalog's own words of 2026-12-23
    for words in ("Access type", "NX-OS Always On", "Under maintenance", "Catalyst 9000v Always On"):
        assert f"**{words}**" in flat, words
    assert "**Catalyst 8000v Always On**" in flat and "**Public URL**" in flat and "**Cat9000v Host**" in flat
    assert "Type `Nexus`" not in flat  # the NX-OS card does not hold that word
