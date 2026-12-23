"""scripts/lab/cml_lab.py: the read-only inventory of the CML controller, against a fake CML.

The inventory below is invented. The probe of 2026-11-21 read a real listing from the
sandbox's CML 2.7.2 (node definitions iosv, cat8000v, and nxosv9000, each with an image, and
default-lab's nodes and links), but that listing is not published and nothing here copies it;
every node's image printed as unknown there, so several response shapes are still unverified.
Only the field names cml_capture.py already relies on (lab_title, label, interface_a and
interface_b) come from the controller's own API description. The report must therefore print
"unknown" where a field is missing and say so where a response has another shape, never raise.
Every test runs with urllib's urlopen replaced by one that fails the test, so none can reach a
controller; the HTTP calls go through a fake `request` passed to main.
"""

from __future__ import annotations

import http.client
import importlib.util
import io
import json
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

LAB = "lab-1"
TOPOLOGY = f"/labs/{LAB}/topology?exclude_configurations=true"
# Invented values; the words "hunter2" and "vpn-login" stand for secrets that must never be
# printed or saved, in the places CML could carry them.
SECRET = "hunter2"
INVENTORY = {
    "/labs": ["lab-0", LAB],
    "/labs/lab-0": {"id": "lab-0", "lab_title": "someone-else"},
    f"/labs/{LAB}": {"id": LAB, "lab_title": "default-lab", "lab_notes": f"vpn-login {SECRET}"},
    "/system_information": {"version": "2.7.2", "ready": True},
    "/system_stats": {"all": {"cpu": {"percent": 12.5}, "memory": {"used": 8, "total": 32}}},
    "/licensing": {"registration": {"status": "COMPLETED"}, "authorization": {"status": "IN_COMPLIANCE"}},
    "/node_definitions/": [
        {
            "id": "iol-xe",
            "description": f"default login {SECRET}",
            "sim": {"linux_native": {"ram": 768, "cpus": 1}},
            "device": {
                "interfaces": {"physical": ["Ethernet0/0", "Ethernet0/1", "Ethernet0/2", "Ethernet0/3"]}
            },
            "boot": {"timeout": 30, "completed": ["an invented boot line", "another invented one"]},
        },
        {"id": "cat8000v", "sim": {"linux_native": {"ram": 4096, "cpus": 1}}},
        "iosv",
    ],
    "/image_definitions/": [
        {"id": "iol-xe-17-12-01", "node_definition_id": "iol-xe"},
        {"id": "cat8000v-17-13-01", "node_definition": "cat8000v"},
    ],
    TOPOLOGY: {
        "lab": {"title": "default-lab", "notes": f"console {SECRET}", "description": SECRET},
        # a text annotation on the canvas, where a lab's author can write a login
        "annotations": [{"type": "text", "text_content": f"login cisco/{SECRET}"}],
        "nodes": [
            {
                "id": "n1",
                "label": "R1",
                "node_definition": "iol-xe",
                "image_definition": "iol-xe-17-12-01",
                "configuration": f"enable password {SECRET}",
                "vnc_key": SECRET,
                "interfaces": [
                    {"id": "i1-1", "label": "Ethernet0/1", "slot": 1},
                    {"id": "i1-3", "label": "Ethernet0/3", "slot": 3},
                ],
            },
            {"id": "n2", "label": "R2", "node_definition": "iol-xe", "configuration": [{"content": SECRET}]},
        ],
        # interfaces listed at the top level, as the other form CML may use
        "interfaces": [{"id": "i2-1", "node": "n2", "label": "Ethernet0/1", "slot": 1}],
        "links": [{"id": "l1", "interface_a": "i2-1", "interface_b": "i1-1"}],
    },
    f"/labs/{LAB}/nodes/n1/state": {"state": "BOOTED"},
    f"/labs/{LAB}/nodes/n2/state": {"state": "BOOTED"},
}
REPORT = [
    "CML version: 2.7.2",
    "licensing: registration COMPLETED, authorization IN_COMPLIANCE",
    "controller memory: 8 used of 32, as the API counts it",
    "controller CPU in use: 12.5 %",
    "node definition iol-xe: RAM 768, CPUs 1, interfaces Ethernet0/0 to Ethernet0/3 (4), boot timeout 30 s, "
    'boot lines "an invented boot line", "another invented one"',
    "node definition cat8000v: RAM 4096, CPUs 1, interfaces unknown, no boot section",
    "node definition iosv: RAM unknown, CPUs unknown, interfaces unknown, boot unknown",
    "image definition iol-xe-17-12-01: node definition iol-xe",
    "image definition cat8000v-17-13-01: node definition cat8000v",
    "lab default-lab: 2 nodes, 1 links",
    "node R1: node definition iol-xe, image iol-xe-17-12-01, state BOOTED",
    "node R2: node definition iol-xe, image unknown, state BOOTED",
    "interface R1 Ethernet0/1: slot 1, connected",
    "interface R1 Ethernet0/3: slot 3, not connected",
    "interface R2 Ethernet0/1: slot 1, connected",
    "link R2 Ethernet0/1 - R1 Ethernet0/1",
    "answer: R1 Ethernet0/3 is free: yes (interface R1 Ethernet0/3: slot 3, not connected)",
    "answer: nxosv9000 available: no (no node definition nxosv9000; images naming it: none)",
    "answer: cat8000v available: yes (node definition cat8000v; images cat8000v-17-13-01)",
    "answer: iosv available: no (node definition iosv, but no image definition names it)",
]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("a test tried to reach a CML controller")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("a test tried to run a program"))


@pytest.fixture
def cml_lab(root, monkeypatch):
    path = root / "scripts" / "lab" / "cml_lab.py"
    spec = importlib.util.spec_from_file_location("cml_lab", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "cml_lab", module)
    spec.loader.exec_module(module)
    monkeypatch.setenv("NCV_CML_USER", "developer")
    monkeypatch.setenv("NCV_CML_PASS", "cml-login-value")
    for name in ("NCV_CML_HOST", "NCV_CML_LAB"):
        monkeypatch.delenv(name, raising=False)
    return module


def _fake(responses=None, fail=(), login_refused=False):
    """A fake transport: the list of (method, path) it was sent, and the request function.
    A path in `fail` raises the way an unreachable or refusing controller does."""
    responses = INVENTORY if responses is None else responses
    sent = []

    def request(host, method, path, token=None, body=None):
        sent.append((method, path))
        if path == "/authenticate":
            if login_refused:
                raise urllib.error.HTTPError(f"https://{host}/api/v0{path}", 403, "Forbidden", None, None)
            return b'"session-token"'
        if path in fail or path not in responses:
            raise urllib.error.URLError("timed out")
        return json.dumps(responses[path]).encode()

    return sent, request


def test_the_report_from_an_invented_inventory(cml_lab, capsys):
    sent, request = _fake()
    assert cml_lab.main(["cml_lab.py", "inspect"], request) == 0
    assert capsys.readouterr().out.splitlines() == REPORT


def test_every_call_is_a_get_and_none_asks_for_a_node_or_its_configuration(cml_lab):
    sent, request = _fake()
    cml_lab.main(["cml_lab.py", "inspect"], request)
    assert sent[0] == ("POST", "/authenticate")
    assert {method for method, _ in sent[1:]} == {"GET"}
    paths = [path for _, path in sent]
    assert TOPOLOGY in paths
    assert not [p for p in paths if p.startswith(f"/labs/{LAB}/nodes/") and not p.endswith("/state")]
    assert not [p for p in paths if "topology" in p and p != TOPOLOGY]


def test_missing_fields_print_as_unknown_instead_of_raising(cml_lab):
    data = {
        "lab": {"id": LAB, "title": "default-lab"},
        "system_information": {},
        "system_stats": {"all": "busy"},
        "licensing": [],
        "node_definitions": [{}],
        "image_definitions": [{}],
        "topology": {"nodes": [{"id": "n1", "interfaces": [{"id": "i1"}]}]},
        "node_states": {},
    }
    assert cml_lab.describe_inventory(data) == [
        "CML version: unknown",
        "licensing: registration unknown, authorization unknown",
        "controller memory: unknown used of unknown, as the API counts it",
        "controller CPU in use: unknown %",
        "node definition unknown: RAM unknown, CPUs unknown, interfaces unknown, no boot section",
        "image definition unknown: node definition unknown",
        "lab default-lab: 1 nodes, unknown links",
        "node unknown: node definition unknown, image unknown, state unknown",
        "interface unknown unknown: slot unknown, connection unknown",
        "answer: R1 Ethernet0/3 is free: unknown (the topology lists 0 interfaces Ethernet0/3 on R1)",
        "answer: nxosv9000 available: no (no node definition nxosv9000; images naming it: none)",
        "answer: cat8000v available: no (no node definition cat8000v; images naming it: none)",
        "answer: iosv available: no (no node definition iosv; images naming it: none)",
    ]


def test_each_node_definition_line_names_its_boot_timeout_and_boot_lines_or_says_what_is_missing(cml_lab):
    """The probe's log keeps what decides when CML calls a node BOOTED: on 2026-12-19 the 250 s
    and the boot lines were read by hand from the saved node_definitions.json. They are CML's own
    text, not a device's, so they may be printed."""
    definitions = [
        {"id": "a", "boot": {"timeout": 250, "completed": ["Press RETURN to get started!"]}},
        {"id": "b", "boot": {"completed": ["only lines"]}},
        {"id": "c", "boot": {"timeout": 480}},
        {"id": "d", "boot": {"timeout": "soon", "completed": "not a list"}},
        {"id": "e", "boot": None},
    ]
    lines = cml_lab.describe_inventory({"lab": {"id": LAB}, "node_definitions": definitions})
    boot = [line.split("interfaces unknown, ")[1] for line in lines if line.startswith("node definition ")]
    assert boot == [
        'boot timeout 250 s, boot lines "Press RETURN to get started!"',
        'boot timeout unknown, boot lines "only lines"',
        "boot timeout 480 s, boot lines unknown",
        "boot timeout unknown, boot lines unknown",
        "no boot section",
    ]


def test_a_response_of_another_shape_is_named_instead_of_a_traceback(cml_lab):
    data = {
        "lab": {"id": LAB, "title": "default-lab"},
        "node_definitions": {"iol-xe": {}},
        "image_definitions": [],
        "topology": ["not", "an", "object"],
        "node_states": {},
    }
    lines = cml_lab.describe_inventory(data)
    assert "unexpected response shape from /node_definitions/" in lines
    assert lines.count(f"unexpected response shape from {TOPOLOGY}") == 2
    assert lines[-3:] == ["unexpected response shape from /node_definitions/ or /image_definitions/"] * 3


def test_a_failed_call_is_reported_and_the_inventory_goes_on(cml_lab, capsys):
    sent, request = _fake(fail={"/licensing", "/image_definitions/", f"/labs/{LAB}/nodes/n2/state"})
    assert cml_lab.main(["cml_lab.py", "inspect"], request) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:3] == [
        "/licensing: <urlopen error timed out>",
        "/image_definitions/: <urlopen error timed out>",
        f"/labs/{LAB}/nodes/n2/state: <urlopen error timed out>",
    ]
    assert "licensing: registration unknown, authorization unknown" in out
    assert "image definitions: unknown" in out
    assert "node R2: node definition iol-xe, image unknown, state unknown" in out
    assert "CML version: 2.7.2" in out
    assert out[-1] == ("answer: iosv available: unknown (no response from /image_definitions/)")


def test_a_used_spare_port_is_not_free_and_the_link_is_the_evidence(cml_lab):
    topology = json.loads(json.dumps(INVENTORY[TOPOLOGY]))
    topology["links"].append({"id": "l2", "interface_a": "i1-3", "interface_b": "i2-1"})
    data = {"lab": {"id": LAB}, "topology": topology, "node_states": {}}
    assert (
        cml_lab.spare_port_answer(data)
        == "answer: R1 Ethernet0/3 is free: no (link R1 Ethernet0/3 - R2 Ethernet0/1)"
    )
    assert cml_lab.spare_port_answer({}) == "answer: R1 Ethernet0/3 is free: unknown (no topology response)"


def test_scrub_drops_configuration_notes_and_descriptions_at_any_depth(cml_lab):
    response = {
        "id": "n1",
        "configuration": "enable password x",
        "notes": "x",
        "description": "x",
        "lab_notes": "x",
        "lab_description": "x",
        "nodes": [{"label": "R1", "configuration": [{"content": "x"}], "tags": ["notes"]}],
        "lab": {"title": "t", "notes": "x", "inner": {"description": "x", "keep": 1}},
    }
    assert cml_lab.scrub(response) == {
        "id": "n1",
        "nodes": [{"label": "R1", "tags": ["notes"]}],
        "lab": {"title": "t", "inner": {"keep": 1}},
    }
    assert response["configuration"] == "enable password x"  # the argument is left as it was


def test_scrub_drops_annotations_and_vnc_keys_at_any_depth(cml_lab):
    response = {
        "annotations": [{"type": "text", "text_content": "login cisco/x"}],
        "vnc_key": "x",
        "nodes": [
            {"label": "R1", "vnc_key": "x", "inner": {"annotations": [{"text_content": "x"}], "keep": 1}}
        ],
        "lab": {"title": "t"},
    }
    assert cml_lab.scrub(response) == {
        "nodes": [{"label": "R1", "inner": {"keep": 1}}],
        "lab": {"title": "t"},
    }


def test_no_secret_reaches_the_output_or_the_saved_files(cml_lab, capsys, tmp_path):
    out_dir = tmp_path / "probe-cml"
    sent, request = _fake()
    assert cml_lab.main(["cml_lab.py", "inspect", str(out_dir)], request) == 0
    printed = capsys.readouterr().out
    assert printed.endswith(f"saved 8 responses to {out_dir}\n")
    assert sorted(path.name for path in out_dir.iterdir()) == [
        "image_definitions.json",
        "licensing.json",
        "node-n1-state.json",
        "node-n2-state.json",
        "node_definitions.json",
        "system_information.json",
        "system_stats.json",
        "topology.json",
    ]
    saved = "".join(path.read_text(encoding="utf-8") for path in out_dir.iterdir())
    for text in (printed, saved):
        assert SECRET not in text
        assert "configuration" not in text
        assert "session-token" not in text and "cml-login-value" not in text
    assert json.loads((out_dir / "system_information.json").read_text(encoding="utf-8"))["version"] == "2.7.2"


@pytest.mark.parametrize("args", [[], ["inventory"], ["inspect", "a", "b"], ["check-login", "extra"]])
def test_bad_usage_exits_2_before_any_call(cml_lab, capsys, args):
    sent, request = _fake()
    assert cml_lab.main(["cml_lab.py", *args], request) == 2
    assert capsys.readouterr().out == cml_lab.USAGE + "\n"
    assert sent == []


@pytest.mark.parametrize("missing", ["NCV_CML_USER", "NCV_CML_PASS"])
def test_a_missing_login_exits_2_before_any_call(cml_lab, monkeypatch, capsys, missing):
    monkeypatch.delenv(missing)
    sent, request = _fake()
    assert cml_lab.main(["cml_lab.py", "inspect"], request) == 2
    assert capsys.readouterr().out == f"cml_lab.py: {missing} is not set\n"
    assert sent == []


def test_check_login_exits_0_when_cml_accepts_the_login_and_asks_for_nothing_else(cml_lab, capsys):
    sent, request = _fake()
    assert cml_lab.main(["cml_lab.py", "check-login"], request) == 0
    assert capsys.readouterr().out == "the CML login was accepted\n"
    assert sent == [("POST", "/authenticate")]


@pytest.mark.parametrize("action", ["check-login", "inspect"])
def test_a_refused_login_exits_1_without_the_password_or_the_reply(cml_lab, capsys, action):
    sent, request = _fake(login_refused=True)
    assert cml_lab.main(["cml_lab.py", action], request) == 1
    out = capsys.readouterr().out
    assert out == "the CML login was not accepted (HTTP 403)\n"
    assert sent == [("POST", "/authenticate")]


def test_a_lab_that_cannot_be_found_exits_1(cml_lab, monkeypatch, capsys):
    monkeypatch.setenv("NCV_CML_LAB", "no-such-lab")
    sent, request = _fake()
    assert cml_lab.main(["cml_lab.py", "inspect"], request) == 1
    assert "expected one lab titled 'no-such-lab', found 0" in capsys.readouterr().out


# add-r3 and remove-r3 against an invented controller that changes as it is told. The node
# definition ids and interface labels are from CML's documentation. On the sandbox's CML 2.7.2 on
# 2026-11-21, add-r3 created an IOSv R3 with GigabitEthernet0/0 and an NX-OS R3 with Ethernet1/1,
# and remove-r3 took the IOSv one out. On 2026-12-19 add-r3 created a Catalyst 8000V R3 with
# GigabitEthernet1 and remove-r3 took it out, and on 2026-12-22 one with a management link too. A real
# controller may still differ in any field read with .get().
LAB_PASS = "r3-admin-value"
NODES = f"/labs/{LAB}/nodes?populate_interfaces=true"
R3_STATE = f"/labs/{LAB}/nodes/n3/state"
R3_START = f"/labs/{LAB}/nodes/n3/state/start"
# How add-r3 reads the new node back: with its configuration, the way virl2_client 2.7.1 reads one.
READBACK = f"/labs/{LAB}/nodes/n3?exclude_configurations=false"
# R3's console log once CML says BOOTED: console 0, its first serial line.
CONSOLE_LOG = f"/labs/{LAB}/nodes/n3/consoles/0/log"
# CML's statistics, which hold the packet counts of each link.
STATS = f"/labs/{LAB}/simulation_stats"
# The boot lines of three node definitions, as the sandbox's CML 2.7.2 lists them in each node
# definition's boot section at /node_definitions/; no test here reads a real listing.
BOOT_LINES = {
    "nxosv9000": ["There is no admin password in the bootstrap file", "User Access Verification"],
    "iosv": ["%PLATFORM-5-SIGNATURE_VERIFIED:", "Would you like to enter the initial configuration dialog?"],
    "cat8000v": [
        "Would you like to enter the initial configuration dialog?",
        "Press RETURN to get started!",
        "%CVAC-4-CONFIG_DONE:",
    ],
}
# The 12 characters, on one line, that CML's console log held for the stuck NX-OS R3 on 2026-11-21.
STUCK_LOG = "|0000000000|"
# Invented console output with none of the boot lines: 30 lines of 22 printed characters.
CHATTER = "\r\n".join(f"invented boot output {n:04d}" for n in range(30)) + "\r\n"
# An invented console log of a node that booted: output, then one of the nxosv9000 boot lines.
HEALTHY_LOG = CHATTER + "User Access Verification\r\nR3 login: "
SILENT = (
    "R3 has not booted: its console log holds only 12 characters besides whitespace; CML sets "
    "BOOTED when the node definition's boot timeout runs out, not only on a boot line"
)


def _boot_line_said(printed, line="User Access Verification"):
    held = f"R3's console log holds {printed} characters besides whitespace"
    return f'{held}, among them CML\'s boot line "{line}"'


# HEALTHY_LOG's count: CHATTER's 660, the boot line's 22, and `R3login:`'s 8.
BOOT_LINE_SAID = _boot_line_said(690)
TIMEOUT_SAID = (
    "R3's console log holds 660 characters besides whitespace and none of CML's boot lines; CML "
    "also sets BOOTED when the node definition's boot timeout runs out, so R3 may still be starting"
)
# add-r3's last line on a new R3 that passed, whatever its console showed: BOOTED is CML's state.
LINKED = "R3 is BOOTED and linked to R1 Ethernet0/3; cml_lab.py remove-r3 takes it out\n"


# add-r3's line for the counts FakeCML gives unless a test asks for others.
SENT = (
    "R3 has sent 12 packets on its link to R1, as CML counts them "
    "(writepackets 12 from R3, the link's end B; readpackets 0 from R1)"
)


def _stats(read, write):
    """CML's statistics for a link l3, in the shape CML 2.7.2 gave on 2026-11-21."""
    counts = {"drops": 0, "readbytes": 0, "readpackets": read, "writebytes": 0, "writepackets": write}
    return {"nodes": {}, "links": {"l3": counts}}


R3_SENDS = (_stats(0, 12),)


def _unread(reason):
    return (
        f"R3's console log could not be read (GET {CONSOLE_LOG}: {reason}); "
        "CML's BOOTED is all that is known of its boot"
    )


MANAGEMENT_LINK = f"/labs/{LAB}/links/l4"


def _with_the_management_switch(inventory, ports=3, used=2, outside=1):
    """The part of default-lab R3's management interface joins, in the shape the sandbox's CML listed
    it on 2026-12-22: an unmanaged switch, an external connector on its port0, and R1's and R2's
    management ports on the ones after that. `outside` is how many such switches there are."""
    topology = inventory[TOPOLOGY]
    for n in range(outside):
        switch, connector = f"s{n}", f"x{n}"
        slots = [{"id": f"{switch}-{p}", "label": f"port{p}", "slot": p} for p in range(ports)]
        topology["nodes"] += [
            {
                "id": switch,
                "label": f"unmanaged-switch-{n}",
                "node_definition": "unmanaged_switch",
                # listed out of order, as CML may
                "interfaces": slots[::-1],
            },
            {
                "id": connector,
                "label": f"ext-conn-{n}",
                "node_definition": "external_connector",
                "interfaces": [{"id": f"{connector}-0", "label": "port", "slot": 0}],
            },
        ]
        ends = [f"{connector}-0", *(f"r{p}-2" for p in range(1, used))]
        topology["links"] += [
            {"id": f"m{n}-{p}", "interface_a": f"{switch}-{p}", "interface_b": end}
            for p, end in enumerate(ends)
        ]
    return inventory


def _r3_inventory():
    """INVENTORY plus what add-r3 reads: an nxosv9000 definition with its RAM, its boot section,
    and an image, and the controller's memory in bytes (32 GiB, 8 GiB used)."""
    inventory = json.loads(json.dumps(INVENTORY))
    inventory["/node_definitions/"].append(
        {
            "id": "nxosv9000",
            "sim": {"linux_native": {"ram": 10240}},
            "boot": {"timeout": 480, "completed": BOOT_LINES["nxosv9000"]},
        }
    )
    inventory["/image_definitions/"].append({"id": "nxosv9000-10-4-3", "node_definition_id": "nxosv9000"})
    inventory["/system_stats"] = {"all": {"memory": {"used": 8 * 2**30, "total": 32 * 2**30}}}
    return inventory


class FakeCML:
    """A controller for add-r3 and remove-r3. It records every (method, path, body) it is sent,
    answers GETs from its table, and changes the table as the POSTs and DELETEs ask. R3's state
    answers come from `states` in turn (the last repeats), the link's from `link_states`.
    `errors` maps (method, path) to the HTTP status to fail with, or to an exception. With
    `as_files`, the node keeps its configuration as a list of named files, the other form CML may
    store it in. R3's console log is `console`, a healthy one unless a test gives another; bytes
    are sent as they are, for a reply that is not JSON. The statistics come from `stats` in turn;
    by default R3, the link's end B, has sent 12 packets. A second link, R3's management one, is
    `l4`, and its state answers come from `management_states`."""

    def __init__(
        self,
        inventory=None,
        states=("BOOTED",),
        link_states=("STARTED",),
        errors=None,
        keeps=True,
        as_files=False,
        console=HEALTHY_LOG,
        stats=R3_SENDS,
        management_states=("STARTED",),
    ):
        self.table = inventory or _r3_inventory()
        self.management_states = list(management_states)
        self.states, self.link_states = list(states), list(link_states)
        self.errors, self.keeps, self.as_files = errors or {}, keeps, as_files
        self.console = console
        self.stats = list(stats)
        self.sent = []

    @property
    def topology(self):
        return self.table[TOPOLOGY]

    def add_r3_node(self, definition="nxosv9000", first="Ethernet1/1", linked=True, r3_is_a=False):
        """An R3 already in the lab, as an earlier add-r3 would have left it. add-r3 makes the link
        from R1, so R3 is its end B; with `r3_is_a`, a link someone drew from R3."""
        self.topology["nodes"].append(
            {
                "id": "n3",
                "label": "R3",
                "node_definition": definition,
                "interfaces": [
                    {"id": "i3-0", "label": "GigabitEthernet2" if definition == "cat8000v" else "mgmt0"},
                    {"id": "i3-1", "label": first},
                ],
            }
        )
        if linked:
            a, b = ("i3-1", "i1-3") if r3_is_a else ("i1-3", "i3-1")
            self.topology["links"].append({"id": "l3", "interface_a": a, "interface_b": b})

    def _next(self, answers):
        return answers.pop(0) if len(answers) > 1 else answers[0]

    def request(self, host, method, path, token=None, body=None):
        self.sent.append((method, path, body))
        if path == "/authenticate":
            return b'"session-token"'
        error = self.errors.get((method, path))
        if isinstance(error, Exception):
            raise error
        if error:
            raise urllib.error.HTTPError(f"https://{host}/api/v0{path}", error, "refused", None, None)
        reply = self._answer(method, path, body)
        if isinstance(reply, bytes):
            return reply
        return b"" if reply is None else json.dumps(reply).encode()

    def _answer(self, method, path, body):
        if (method, path) == ("POST", NODES):
            config = body["configuration"] if self.keeps else ""
            if self.as_files:
                config = [{"name": "Main", "content": config}]
            self.table[READBACK] = {"id": "n3", "label": "R3", "configuration": config}
            firsts = {"cat8000v": "GigabitEthernet1", "iosv": "GigabitEthernet0/0"}
            definition = body["node_definition"]
            self.add_r3_node(definition, firsts.get(definition, "Ethernet1/1"), linked=False)
            return {"id": "n3", "label": "R3", "configuration": body["configuration"]}  # an echo
        if (method, path) == ("POST", f"/labs/{LAB}/links"):
            link_id = "l3" if body["src_int"] == "i1-3" else "l4"
            link = {"id": link_id, "interface_a": body["src_int"], "interface_b": body["dst_int"]}
            self.topology["links"].append(link)
            return {"id": link_id, "label": f"{body['src_int']}-{body['dst_int']}"}
        if method == "GET" and path == R3_STATE:
            return {"state": self._next(self.states)}
        if method == "GET" and path == f"/labs/{LAB}/links/l3":
            return {"id": "l3", "state": self._next(self.link_states)}
        if method == "GET" and path == MANAGEMENT_LINK:
            return {"id": "l4", "state": self._next(self.management_states)}
        if method == "GET" and path == CONSOLE_LOG:
            return self.console
        if method == "GET" and path == STATS:
            return self._next(self.stats)
        if method == "GET":
            if path not in self.table:
                raise urllib.error.URLError("timed out")
            return self.table[path]
        return None  # a PUT or DELETE that succeeds answers with nothing this script reads


class Clock:
    """Replaces time.sleep and time.monotonic: sleeping moves the clock, not the test."""

    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def time(self):
        return self.now


@pytest.fixture
def r3_env(cml_lab, monkeypatch):
    """With NCV_LAB_PASS set, and the ping that looks for a taken address answered by nobody."""
    monkeypatch.setenv("NCV_LAB_PASS", LAB_PASS)
    monkeypatch.setattr(cml_lab, "answers_ping", lambda address: False)
    return cml_lab


def _r3(cml_lab, fake, *args, answers=None):
    clock = Clock()
    code = cml_lab.main(["cml_lab.py", *args], fake.request, clock.sleep, clock.time, answers)
    return code, clock


def _calls(fake):
    """What the fake was sent, without the bodies and without the login."""
    return [(method, path) for method, path, _ in fake.sent if path != "/authenticate"]


def _writes(fake):
    return [(method, path) for method, path in _calls(fake) if method != "GET"]


@pytest.mark.parametrize("platform", ["nxosv9000", "cat8000v", "iosv"])
def test_day0_config_holds_what_the_run_depends_on_and_its_echo_never_the_password(r3_env, platform):
    entry = r3_env.PLATFORM_TABLE[platform]
    config = r3_env.day0_config(platform, LAB_PASS).splitlines()
    stripped = [line.strip() for line in config]
    assert config[0] == "hostname R3"
    assert f"interface {entry.first_interface}" in config
    assert "ip ospf hello-interval 1" in stripped
    assert "router bgp 65003" in config
    if platform == "nxosv9000":
        for line in ("feature ospf", "feature bgp", "no switchport", "ip address 10.1.3.3/24", "no shutdown"):
            assert line in stripped
        assert "ip ospf dead-interval 4" in stripped
        # R1 learns 3.3.3.3/32 over OSPF only, and every platform's prediction expects that route
        assert stripped[stripped.index("ip address 3.3.3.3/32") + 1] == "ip router ospf 1 area 0.0.0.0"
        assert stripped[-4:-1] == ["neighbor 10.1.3.1", "remote-as 65001", "timers 3 9"]
        assert "network 172.16.3.0/24" in stripped
        assert f"username admin password {LAB_PASS} role network-admin" in config
    else:
        for line in ("ip address 10.1.3.3 255.255.255.0", "no shutdown", "network 10.1.3.0 0.0.0.255 area 0"):
            assert line in stripped
        assert "network 3.3.3.3 0.0.0.0 area 0" in stripped  # the route every prediction expects
        assert "neighbor 10.1.3.1 remote-as 65001" in stripped
        assert "neighbor 10.1.3.1 timers 3 9" in stripped
        assert "network 172.16.3.0 mask 255.255.255.0" in stripped
        assert f"username admin privilege 15 secret {LAB_PASS}" in config
        assert not [line for line in config if line.startswith("line con")]  # no console login
    echoed = r3_env.day0_config(platform, "<removed>")
    assert LAB_PASS not in echoed and echoed.count("<removed>") == 1


def test_the_platform_table_names_the_interface_and_os_each_testbed_needs(r3_env):
    table = {name: (p.node_definition, p.os, p.first_interface) for name, p in r3_env.PLATFORM_TABLE.items()}
    assert table == {
        "nxosv9000": ("nxosv9000", "nxos", "Ethernet1/1"),
        "cat8000v": ("cat8000v", "iosxe", "GigabitEthernet1"),
        "iosv": ("iosv", "ios", "GigabitEthernet0/0"),
    }
    assert r3_env.PLATFORMS == ("nxosv9000", "cat8000v", "iosv")


def test_redact_replaces_every_occurrence_and_an_empty_secret_changes_nothing(cml_lab):
    assert cml_lab.redact("a hunter2 b hunter2", "hunter2") == "a <removed> b <removed>"
    assert cml_lab.redact("a hunter2", "") == "a hunter2"


def test_platform_os_prints_the_os_without_a_login_or_a_call(cml_lab, monkeypatch, capsys):
    monkeypatch.delenv("NCV_CML_PASS")
    fake = FakeCML()
    assert cml_lab.main(["cml_lab.py", "platform-os", "iosv"], fake.request) == 0
    assert capsys.readouterr().out == "ios\n"
    assert cml_lab.main(["cml_lab.py", "platform-os", "csr1000v"], fake.request) == 2
    assert capsys.readouterr().out == cml_lab.USAGE + "\n"
    assert fake.sent == []


def test_add_r3_needs_the_admin_password_before_any_call(cml_lab, monkeypatch, capsys):
    monkeypatch.delenv("NCV_LAB_PASS", raising=False)
    fake = FakeCML()
    assert cml_lab.main(["cml_lab.py", "add-r3", "nxosv9000"], fake.request) == 2
    assert capsys.readouterr().out == "cml_lab.py: NCV_LAB_PASS is not set\n"
    assert fake.sent == []


def test_add_r3_issues_the_calls_in_order_with_the_right_bodies(r3_env, capsys):
    fake = FakeCML(states=("DEFINED_ON_CORE", "STARTED", "BOOTED"))
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 0
    assert _calls(fake) == [
        ("GET", "/labs"),
        ("GET", "/labs/lab-0"),
        ("GET", f"/labs/{LAB}"),
        ("GET", "/node_definitions/"),
        ("GET", "/image_definitions/"),
        ("GET", TOPOLOGY),
        ("GET", "/system_stats"),
        ("POST", NODES),
        ("GET", READBACK),
        ("GET", TOPOLOGY),
        ("POST", f"/labs/{LAB}/links"),
        ("PUT", f"/labs/{LAB}/nodes/n3/state/start"),
        ("GET", R3_STATE),
        ("GET", R3_STATE),
        ("GET", R3_STATE),
        ("GET", CONSOLE_LOG),
        ("GET", f"/labs/{LAB}/links/l3"),
        ("GET", STATS),
    ]
    bodies = {path: body for method, path, body in fake.sent if method == "POST" and path != "/authenticate"}
    assert bodies[NODES] == {
        "label": "R3",
        "node_definition": "nxosv9000",
        "x": 0,
        "y": 300,
        "configuration": r3_env.day0_config("nxosv9000", LAB_PASS),
    }
    assert bodies[f"/labs/{LAB}/links"] == {"src_int": "i1-3", "dst_int": "i3-1"}
    assert clock.sleeps == [15, 15]
    out = capsys.readouterr().out
    assert LAB_PASS not in out
    assert "  username admin password <removed> role network-admin\n" in out
    assert "controller memory free: 24576 MiB; the nxosv9000 node definition asks for 10240 MiB\n" in out
    assert "R3 DEFINED_ON_CORE after 0 s\nR3 STARTED after 15 s\nR3 BOOTED after 30 s\n" in out
    assert out.endswith(
        f"R3 BOOTED after 30 s\n{BOOT_LINE_SAID}\nthe R1-R3 link is STARTED\n{SENT}\n{LINKED}"
    )


# R3's management interface, on a Catalyst 8000V only, and SSH on it. Everything here is a stand-in:
# no R3 has had a management link, and no Catalyst 8000V has been given the key line.
MANAGEMENT_LINES = [
    "vrf definition NCV-MGMT",
    " address-family ipv4",
    " exit-address-family",
    "interface GigabitEthernet2",
    " vrf forwarding NCV-MGMT",
    " ip address 10.10.20.190 255.255.255.0",
    " no shutdown",
    "ip route vrf NCV-MGMT 0.0.0.0 0.0.0.0 10.10.20.254",
    "ip domain name ncv.example",
    "crypto key generate rsa modulus 2048",
]
# iosv's day-0 configuration, whole, as it was before R3 could have a management address.
IOSV_DAY0 = f"""\
hostname R3
username admin privilege 15 secret {LAB_PASS}
interface Loopback0
 ip address 3.3.3.3 255.255.255.255
interface Loopback1
 ip address 172.16.3.1 255.255.255.0
interface GigabitEthernet0/0
 ip address 10.1.3.3 255.255.255.0
 ip ospf hello-interval 1
 no shutdown
router ospf 1
 router-id 3.3.3.3
 network 10.1.3.0 0.0.0.255 area 0
 network 3.3.3.3 0.0.0.0 area 0
router bgp 65003
 bgp router-id 3.3.3.3
 bgp log-neighbor-changes
 neighbor 10.1.3.1 remote-as 65001
 neighbor 10.1.3.1 timers 3 9
 address-family ipv4
  network 172.16.3.0 mask 255.255.255.0
  neighbor 10.1.3.1 activate
 exit-address-family
line vty 0 4
 login local
 transport input ssh telnet
"""


def test_only_the_catalyst_8000v_gets_a_management_address_and_its_key_line_is_last(r3_env):
    """The key line comes last, so trouble there cannot cost an OSPF or a BGP line."""
    assert r3_env.day0_config("iosv", LAB_PASS) == IOSV_DAY0
    shared = IOSV_DAY0.replace("GigabitEthernet0/0", "GigabitEthernet1").splitlines()
    assert r3_env.day0_config("cat8000v", LAB_PASS).splitlines() == [*shared, *MANAGEMENT_LINES]
    assert "10.10.20." not in r3_env.day0_config("nxosv9000", LAB_PASS)
    managed = {name: p.management for name, p in r3_env.PLATFORM_TABLE.items()}
    assert managed == {"nxosv9000": None, "cat8000v": "GigabitEthernet2", "iosv": None}


def _port_on(cml_lab, inventory):
    return cml_lab.management_port(*cml_lab._parts(inventory[TOPOLOGY]))


def test_the_management_port_is_the_lowest_free_one_of_the_switch_with_the_outside_link(cml_lab):
    assert _port_on(cml_lab, _with_the_management_switch(_r3_inventory())) == "s0-2"
    assert _port_on(cml_lab, _with_the_management_switch(_r3_inventory(), ports=12, used=9)) == "s0-9"
    # port10 comes after port9, and a port whose slot is no number is left alone
    odd = _with_the_management_switch(_r3_inventory(), ports=11, used=9)
    odd[TOPOLOGY]["nodes"][-2]["interfaces"].append({"id": "s0-x", "label": "port", "slot": None})
    odd[TOPOLOGY]["links"].append({"id": "m", "interface_a": "s0-9", "interface_b": "z"})
    assert _port_on(cml_lab, odd) == "s0-10"


def test_there_is_no_management_port_without_exactly_one_such_switch_with_a_free_port(cml_lab):
    assert _port_on(cml_lab, _r3_inventory()) is None  # no switch at all
    assert _port_on(cml_lab, _with_the_management_switch(_r3_inventory(), ports=2)) is None  # full
    assert _port_on(cml_lab, _with_the_management_switch(_r3_inventory(), outside=2)) is None
    inside = _with_the_management_switch(_r3_inventory())
    inside[TOPOLOGY]["links"] = [ln for ln in inside[TOPOLOGY]["links"] if ln["id"] != "m0-0"]
    assert _port_on(cml_lab, inside) is None  # a switch with no way out of the lab
    nodes, interfaces, _ = cml_lab._parts(inside[TOPOLOGY])
    assert cml_lab.management_port(nodes, interfaces, None) is None


LINKED_MANAGEMENT = (
    "R3 gets a management address, 10.10.20.190: linked its GigabitEthernet2 to unmanaged-switch-0 port2\n"
)
NO_MANAGEMENT = "no management link for R3, so r3-ssh cannot reach it; going on\n"
CAT_LINKED = LINKED.replace("Ethernet1/1", "GigabitEthernet1")


def test_add_r3_on_a_catalyst_8000v_also_links_its_management_interface(r3_env, capsys):
    fake = FakeCML(_with_the_management_switch(_r3_inventory()))
    asked = []

    def answers(address):
        asked.append((address, _writes(fake)))
        return False

    assert _r3(r3_env, fake, "add-r3", "cat8000v", answers=answers)[0] == 0
    # asked once, once R3 exists and before it could take the address itself
    assert asked == [("10.10.20.190", [("POST", NODES), ("POST", f"/labs/{LAB}/links")])]
    assert _calls(fake)[-9:] == [
        ("GET", TOPOLOGY),
        ("POST", f"/labs/{LAB}/links"),
        ("POST", f"/labs/{LAB}/links"),
        ("PUT", R3_START),
        ("GET", R3_STATE),
        ("GET", CONSOLE_LOG),
        ("GET", f"/labs/{LAB}/links/l3"),
        ("GET", MANAGEMENT_LINK),
        ("GET", STATS),
    ]
    links = [body for method, path, body in fake.sent if (method, path) == ("POST", f"/labs/{LAB}/links")]
    assert links == [{"src_int": "i1-3", "dst_int": "i3-1"}, {"src_int": "s0-2", "dst_int": "i3-0"}]
    out = capsys.readouterr().out
    assert f"linked R1 Ethernet0/3 to R3 GigabitEthernet1\n{LINKED_MANAGEMENT}started R3;" in out
    assert out.endswith(f"the R1-R3 link is STARTED\n{SENT}\n{CAT_LINKED}")  # a good link says no more
    assert "  crypto key generate rsa modulus 2048\n" in out and LAB_PASS not in out


@pytest.mark.parametrize("platform", ["nxosv9000", "iosv"])
def test_no_other_platform_is_linked_to_the_management_switch_or_pinged_for(r3_env, capsys, platform):
    fake = FakeCML(_with_the_management_switch(_r3_inventory()))
    fake.table["/node_definitions/"] = [
        *(d for d in fake.table["/node_definitions/"] if d != "iosv"),
        {"id": "iosv", "sim": {"linux_native": {"ram": 512}}},
    ]
    fake.table["/image_definitions/"].append({"id": "iosv-1", "node_definition_id": "iosv"})
    answers = lambda address: pytest.fail("it asked whether an address was in use")  # noqa: E731
    assert _r3(r3_env, fake, "add-r3", platform, answers=answers)[0] == 0
    assert _writes(fake).count(("POST", f"/labs/{LAB}/links")) == 1
    assert "management" not in capsys.readouterr().out


def _raises(error):
    def answers(address):
        raise error

    return answers


def _refused_management_link(fake):
    """CML takes the link to R1 and refuses the second one."""
    answer = fake._answer

    def refusing(method, path, body):
        if (method, path) == ("POST", f"/labs/{LAB}/links") and body["src_int"] != "i1-3":
            raise urllib.error.HTTPError("https://cml", 400, "refused", None, None)
        return answer(method, path, body)

    fake._answer = refusing


def _cut_short(fake):
    """The reply to the second link breaks off, which http.client raises as no OSError."""
    answer = fake._answer

    def cut(method, path, body):
        if (method, path) == ("POST", f"/labs/{LAB}/links") and body["src_int"] != "i1-3":
            raise http.client.IncompleteRead(b"x", 9)
        return answer(method, path, body)

    fake._answer = cut


def _no_link_id(fake):
    answer = fake._answer

    def silent(method, path, body):
        reply = answer(method, path, body)
        return {} if (method, path) == ("POST", f"/labs/{LAB}/links") and body["src_int"] != "i1-3" else reply

    fake._answer = silent


@pytest.mark.parametrize(
    ("inventory", "change", "answers", "why"),
    [
        (_with_the_management_switch, None, lambda a: True, "10.10.20.190 already answers a ping"),
        (
            _with_the_management_switch,
            None,
            _raises(FileNotFoundError("ping")),
            "whether 10.10.20.190 is in use could not be checked (FileNotFoundError)",
        ),
        (
            _with_the_management_switch,
            None,
            _raises(subprocess.TimeoutExpired("ping", 10)),
            "whether 10.10.20.190 is in use could not be checked (TimeoutExpired)",
        ),
        (lambda i: i, None, None, "no free port on one switch that leads out of the lab"),
        (
            _with_the_management_switch,
            _refused_management_link,
            None,
            f"POST /labs/{LAB}/links: HTTP 400",
        ),
        (_with_the_management_switch, _no_link_id, None, f"POST /labs/{LAB}/links gave no link id"),
        (_with_the_management_switch, _cut_short, None, "IncompleteRead"),
    ],
    ids=["taken", "no ping", "ping hangs", "no port", "refused", "no id", "a reply cut short"],
)
def test_a_management_link_that_cannot_be_made_is_said_and_add_r3_goes_on(
    r3_env, capsys, inventory, change, answers, why
):
    fake = FakeCML(inventory(_r3_inventory()))
    if change:
        change(fake)
    assert _r3(r3_env, fake, "add-r3", "cat8000v", answers=answers)[0] == 0
    out = capsys.readouterr().out
    assert f"linked R1 Ethernet0/3 to R3 GigabitEthernet1\n{why}: {NO_MANAGEMENT}started R3;" in out
    assert out.endswith(f"the R1-R3 link is STARTED\n{SENT}\n{CAT_LINKED}")
    assert ("GET", MANAGEMENT_LINK) not in _calls(fake)


def test_an_r3_without_its_management_interface_gets_no_management_link(r3_env, capsys):
    fake = FakeCML(_with_the_management_switch(_r3_inventory()))
    add = fake.add_r3_node

    def without(*args, **kwargs):
        add(*args, **kwargs)
        fake.topology["nodes"][-1]["interfaces"].pop(0)

    fake.add_r3_node = without
    assert _r3(r3_env, fake, "add-r3", "cat8000v")[0] == 0
    assert f"R3 has no interface GigabitEthernet2: {NO_MANAGEMENT}" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("states", "error", "said"),
    [
        (("DEFINED_ON_CORE", "STARTED"), None, ""),
        (
            ("STOPPED",),
            None,
            "r3-ssh may not reach R3: R3's management link is still STOPPED after a start; going on\n",
        ),
        (("STOPPED",), 500, f"r3-ssh may not reach R3: GET {MANAGEMENT_LINK}: HTTP 500; going on\n"),
        (
            ("STOPPED",),
            http.client.IncompleteRead(b"x", 9),
            "r3-ssh may not reach R3: IncompleteRead; going on\n",
        ),
    ],
)
def test_a_management_link_that_is_not_started_is_started_once_and_never_stops_add_r3(
    r3_env, capsys, states, error, said
):
    fake = FakeCML(
        _with_the_management_switch(_r3_inventory()),
        management_states=states,
        errors={("GET", MANAGEMENT_LINK): error} if error else None,
    )
    assert _r3(r3_env, fake, "add-r3", "cat8000v")[0] == 0
    started = _writes(fake).count(("PUT", f"{MANAGEMENT_LINK}/state/start"))
    assert started == (0 if error else 1)
    out = capsys.readouterr().out
    assert out.endswith(f"the R1-R3 link is STARTED\n{said}{SENT}\n{CAT_LINKED}")


def test_remove_r3_deletes_the_management_link_with_the_other(r3_env, capsys):
    fake = FakeCML(_with_the_management_switch(_r3_inventory()), states=("STOPPED",))
    fake.add_r3_node("cat8000v", "GigabitEthernet1")
    fake.topology["links"].append({"id": "l4", "interface_a": "s0-2", "interface_b": "i3-0"})
    assert _r3(r3_env, fake, "remove-r3")[0] == 0
    deleted = [path for method, path in _writes(fake) if method == "DELETE"]
    assert deleted == [f"/labs/{LAB}/links/l3", MANAGEMENT_LINK, f"/labs/{LAB}/nodes/n3"]


def test_answers_ping_sends_two_and_raises_when_ping_itself_fails(cml_lab, monkeypatch):
    """ping exits 0 on a reply, 1 on none, and 2 on anything else, which says nothing of the address."""
    sent, code = [], [0]

    def run(command, **kwargs):
        sent.append((command, kwargs["timeout"]))
        return subprocess.CompletedProcess(command, code[0])

    monkeypatch.setattr(subprocess, "run", run)
    assert cml_lab.answers_ping("192.0.2.1") is True
    code[0] = 1
    assert cml_lab.answers_ping("192.0.2.1") is False
    code[0] = 2
    with pytest.raises(OSError, match="ping exited 2"):
        cml_lab.answers_ping("192.0.2.1")
    assert sent == [(["ping", "-n", "-c", "2", "-W", "2", "192.0.2.1"], 10)] * 3


# r3-management: what run-r3-ssh.sh asks before it types R3's password at that address.


def test_r3_management_says_the_link_and_exits_0_when_cml_shows_one(r3_env, capsys):
    fake = FakeCML(_with_the_management_switch(_r3_inventory()))
    fake.add_r3_node("cat8000v", "GigabitEthernet1")
    fake.topology["links"].append({"id": "l4", "interface_a": "s0-2", "interface_b": "i3-0"})
    assert _r3(r3_env, fake, "r3-management")[0] == 0
    said = "R3's management address is 10.10.20.190: link unmanaged-switch-0 port2 - R3 GigabitEthernet2\n"
    assert capsys.readouterr().out == said
    assert _writes(fake) == []


@pytest.mark.parametrize(
    ("node", "said"),
    [
        (None, "no node labelled R3 in default-lab\n"),
        (
            ("cat8000v", "GigabitEthernet1"),
            "R3 has no management link: add-r3 says why when it makes R3, and 10.10.20.190 may be another"
            " machine's\n",
        ),
        (
            ("iosv", "GigabitEthernet0/0"),
            "R3 has no management link: add-r3 says why when it makes R3, and 10.10.20.190 may be another"
            " machine's\n",
        ),
    ],
)
def test_r3_management_exits_1_without_an_r3_or_its_link(r3_env, capsys, node, said):
    fake = FakeCML(_with_the_management_switch(_r3_inventory()))
    if node:
        fake.add_r3_node(*node)
    assert _r3(r3_env, fake, "r3-management")[0] == 1
    assert capsys.readouterr().out == said
    assert _writes(fake) == []


def test_r3_management_exits_1_when_the_topology_cannot_be_read(r3_env, capsys):
    fake = FakeCML(errors={("GET", TOPOLOGY): 503})
    assert _r3(r3_env, fake, "r3-management")[0] == 1
    assert capsys.readouterr().out == f"GET {TOPOLOGY}: HTTP 503\n"


# stop-r3-link and start-r3-link, for run-link-stop.sh. The two paths are virl2_client 2.7's. On
# 2026-12-22 both worked on CML 2.7.2, which gave the states STOPPED and STARTED.
R3_LINK_PATH = f"/labs/{LAB}/links/l3"


@pytest.mark.parametrize(
    ("command", "verb", "state"),
    [("stop-r3-link", "stop", "STOPPED"), ("start-r3-link", "start", "STARTED")],
)
def test_the_r3_link_commands_send_one_change_and_read_the_state_back(r3_env, capsys, command, verb, state):
    fake = FakeCML(_with_the_management_switch(_r3_inventory()), link_states=(state,))
    fake.add_r3_node("cat8000v", "GigabitEthernet1")
    # R3's management link is left alone
    fake.topology["links"].append({"id": "l4", "interface_a": "s0-2", "interface_b": "i3-0"})
    code, clock = _r3(r3_env, fake, command)
    assert (code, clock.sleeps) == (0, [])
    assert _writes(fake) == [("PUT", f"{R3_LINK_PATH}/state/{verb}")]
    assert _calls(fake)[-1] == ("GET", R3_LINK_PATH)
    assert capsys.readouterr().out == f"the R1-R3 link is {state}\n"


def test_a_link_that_takes_a_moment_to_stop_is_read_again_and_one_that_never_does_exits_1(r3_env, capsys):
    fake = FakeCML(link_states=("STARTED", "STARTED", "STOPPED"))
    fake.add_r3_node()
    code, clock = _r3(r3_env, fake, "stop-r3-link")
    assert (code, clock.sleeps) == (0, [3, 3])
    assert _writes(fake) == [("PUT", f"{R3_LINK_PATH}/state/stop")]
    capsys.readouterr()
    fake = FakeCML(link_states=("STARTED",))
    fake.add_r3_node()
    code, clock = _r3(r3_env, fake, "stop-r3-link")
    assert (code, clock.now) == (1, 15)
    assert capsys.readouterr().out == "the R1-R3 link is still STARTED 15 s after a stop\n"


@pytest.mark.parametrize("command", ["stop-r3-link", "start-r3-link"])
@pytest.mark.parametrize(
    ("setup", "said"),
    [
        (lambda fake: None, "no node labelled R3 in default-lab\n"),
        (lambda fake: fake.add_r3_node(linked=False), "no link joins R1 Ethernet0/3 and R3\n"),
        (lambda fake: fake.add_r3_node("csr1000v"), "no link joins R1 Ethernet0/3 and R3\n"),
    ],
    ids=["no R3", "no link", "a node definition add-r3 does not use"],
)
def test_the_r3_link_commands_change_nothing_without_r3s_link(r3_env, capsys, command, setup, said):
    fake = FakeCML()
    setup(fake)
    assert _r3(r3_env, fake, command)[0] == 1
    assert _writes(fake) == []
    assert capsys.readouterr().out == said


def test_a_stop_cml_refuses_exits_1_with_the_call_and_its_code(r3_env, capsys):
    fake = FakeCML(errors={("PUT", f"{R3_LINK_PATH}/state/stop"): 403})
    fake.add_r3_node()
    assert _r3(r3_env, fake, "stop-r3-link")[0] == 1
    assert capsys.readouterr().out == f"PUT {R3_LINK_PATH}/state/stop: HTTP 403\n"


def _no_image(fake):
    images = fake.table["/image_definitions/"]
    fake.table["/image_definitions/"] = [image for image in images if "nxos" not in image["id"]]


def _connected(fake):
    fake.topology["links"].append({"id": "l9", "interface_a": "i1-3", "interface_b": "i2-1"})


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_no_image, "node definition nxosv9000 has no image\n"),
        (lambda fake: fake.add_r3_node("iosv", "GigabitEthernet0/0"), "R3 exists with node definition iosv"),
        (lambda fake: fake.add_r3_node(), None),  # the right platform, but stopped: see below
        (_connected, "R1 Ethernet0/3 is already connected (link R1 Ethernet0/3 - R2 Ethernet0/1)\n"),
    ],
)
def test_each_refusal_stops_before_any_post(r3_env, capsys, change, reason):
    fake = FakeCML(states=("STOPPED",))
    change(fake)
    code, _ = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1
    assert _writes(fake) == []
    out = capsys.readouterr().out
    stopped = "R3 exists with node definition nxosv9000 in state STOPPED; cml_lab.py remove-r3"
    assert (reason or stopped) in out
    assert "R3 was created" not in out


def test_a_controller_without_the_node_definition_is_refused(r3_env, capsys):
    fake = FakeCML()
    fake.table["/node_definitions/"] = [d for d in fake.table["/node_definitions/"] if d != "iosv"]
    code, _ = _r3(r3_env, fake, "add-r3", "iosv")
    assert code == 1
    assert capsys.readouterr().out.splitlines()[-1] == "the controller has no node definition iosv"
    assert _writes(fake) == []


def test_plainly_short_memory_is_refused_with_both_numbers_before_the_post(r3_env, capsys):
    fake = FakeCML()
    fake.table["/system_stats"]["all"]["memory"]["used"] = 26 * 2**30
    code, _ = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1
    assert _writes(fake) == []
    assert capsys.readouterr().out.splitlines()[-1] == (
        "controller memory free: 6144 MiB; the nxosv9000 node definition asks for 10240 MiB: "
        "not enough to start R3"
    )


def test_missing_memory_figures_skip_the_check_and_say_so(r3_env, capsys):
    fake = FakeCML(errors={("GET", "/system_stats"): urllib.error.URLError("timed out")})
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    assert "memory check skipped: /system_stats: <urlopen error timed out>\n" in capsys.readouterr().out
    assert r3_env.memory_check({}, "iosv", None) == (
        "memory check skipped: no /system_stats memory or iosv's RAM in the responses",
        False,
    )


def test_a_login_that_may_not_change_the_lab_is_told_so(r3_env, capsys):
    fake = FakeCML(errors={("POST", NODES): 403})
    code, _ = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        "this login may not change default-lab, or the licence's node limit is reached"
    )
    assert _writes(fake) == [("POST", NODES)]


def test_a_node_whose_day0_configuration_cml_dropped_is_not_started(r3_env, capsys):
    fake = FakeCML(keeps=False)
    code, _ = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1
    assert _writes(fake) == [("POST", NODES)]
    assert capsys.readouterr().out.splitlines()[-1] == (
        "CML did not keep the day-0 configuration; R3 was created; cml_lab.py remove-r3 removes it"
    )


def test_a_node_kept_as_a_list_of_files_counts_as_kept(r3_env, capsys):
    fake = FakeCML(as_files=True)
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    assert "CML kept the day-0 configuration\n" in capsys.readouterr().out


def test_kept_day0_reads_the_hostname_from_a_string_or_a_list_of_files(cml_lab):
    day0 = cml_lab.day0_config("iosv", LAB_PASS)
    assert cml_lab.kept_day0({"configuration": day0})
    assert cml_lab.kept_day0({"configuration": [{"name": "Main", "content": day0}]})
    assert cml_lab.kept_day0(
        {"configuration": [{"name": "a", "content": "x"}, {"name": "b", "content": day0}]}
    )
    assert not cml_lab.kept_day0({"configuration": [{"name": "Main", "content": "hostname R1\n"}]})
    assert not cml_lab.kept_day0({"configuration": None})
    assert not cml_lab.kept_day0({})
    assert not cml_lab.kept_day0(None)


# A real CML does not always look like this fake. On 2026-11-21 CML marked an NX-OS R3 BOOTED when
# the nxosv9000 node definition's 480 s boot timeout ran out (its events: 478 s after STARTED), and
# that R3 had never loaded NX-OS. An IOSv R3 was marked BOOTED 177 s after STARTED, which fits the
# iosv 180 s timeout (its console log was not read); add-r3's poll first saw it at 181 s. So
# add-r3 can get BOOTED whether the node booted or not, well before this 20-minute limit. On
# 2026-12-19 add-r3's poll first saw a Catalyst 8000V R3 BOOTED at 151 s, before the cat8000v
# 250 s timeout, with a boot line in its console log: not every BOOTED comes from the timeout.
def test_a_node_that_never_boots_times_out_with_exit_1(r3_env, capsys):
    fake = FakeCML(states=("STARTED",))
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1
    assert clock.now == 20 * 60 and set(clock.sleeps) == {15}
    assert capsys.readouterr().out.splitlines()[-1] == (
        "R3 did not boot within 20 minutes (last state STARTED); "
        "R3 was created; cml_lab.py remove-r3 removes it"
    )


def test_a_node_cml_never_starts_is_given_up_after_3_minutes(r3_env, capsys):
    fake = FakeCML(states=("QUEUED",))
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1
    assert clock.now == 3 * 60
    assert capsys.readouterr().out.splitlines()[-1] == (
        "CML has not started R3 (memory or licence; see cml_lab.py inspect); "
        "R3 was created; cml_lab.py remove-r3 removes it"
    )


def test_a_node_left_defined_on_core_after_the_start_is_given_up_after_3_minutes(r3_env, capsys):
    fake = FakeCML(states=("DEFINED_ON_CORE",))
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1 and clock.now == 3 * 60
    assert capsys.readouterr().out.splitlines()[-1] == (
        "CML has not started R3 (memory or licence; see cml_lab.py inspect); "
        "R3 was created; cml_lab.py remove-r3 removes it"
    )


def test_a_node_that_stays_stopped_after_the_start_is_given_up_after_3_minutes(r3_env, capsys):
    fake = FakeCML(states=("DEFINED_ON_CORE", "QUEUED", "STOPPED"))
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1 and clock.now == 3 * 60
    assert capsys.readouterr().out.splitlines()[-1] == (
        "R3 is still STOPPED 180 s after the start; CML does not boot a stopped node by itself; "
        "R3 was created; cml_lab.py remove-r3 removes it"
    )


def test_a_brief_stopped_state_at_the_start_does_not_end_the_wait(r3_env):
    fake = FakeCML(states=("STOPPED", "STOPPED", "STARTED", "BOOTED"))
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 0 and clock.sleeps == [15, 15, 15]


def test_cml_refusing_the_start_exits_1_naming_remove_r3(r3_env, capsys):
    fake = FakeCML(errors={("PUT", R3_START): 400})
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    assert _writes(fake)[-1] == ("PUT", R3_START)
    assert capsys.readouterr().out.splitlines()[-1] == (
        f"PUT {R3_START}: HTTP 400; R3 was created; cml_lab.py remove-r3 removes it"
    )


@pytest.mark.parametrize(
    ("method", "path"), [("POST", NODES), ("POST", f"/labs/{LAB}/links"), ("PUT", R3_START)]
)
def test_an_http_error_whose_body_echoes_the_password_prints_neither(r3_env, capsys, method, path):
    """CML's error body can quote the configuration it was sent; only the status is printed."""
    body = f'{{"description": "rejected: username admin password {LAB_PASS}"}}'.encode()
    error = urllib.error.HTTPError(f"https://cml/api/v0{path}", 422, "Unprocessable", None, io.BytesIO(body))
    fake = FakeCML(errors={(method, path): error})
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    out = capsys.readouterr().out
    assert LAB_PASS not in out
    assert "rejected" not in out and "Unprocessable" not in out
    assert "HTTP 422" in out.splitlines()[-1]


def test_a_link_that_is_not_started_is_started_once_and_refused_if_it_stays_down(r3_env, capsys):
    fake = FakeCML(link_states=("DEFINED_ON_CORE", "STARTED"))
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    assert _writes(fake)[-1] == ("PUT", f"/labs/{LAB}/links/l3/state/start")
    out = capsys.readouterr().out
    assert "the R1-R3 link is DEFINED_ON_CORE; starting it\nthe R1-R3 link is STARTED\n" in out
    fake = FakeCML(link_states=("STOPPED",))
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        "the R1-R3 link is still STOPPED after a start; R3 was created; cml_lab.py remove-r3 removes it"
    )


def test_an_error_that_echoes_the_password_is_printed_without_it(r3_env, capsys):
    """A CML validation error can quote the field it rejected; the link POST here does."""
    echo = urllib.error.URLError(f"rejected configuration 'username admin password {LAB_PASS}'")
    fake = FakeCML(errors={("POST", f"/labs/{LAB}/links"): echo})
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    out = capsys.readouterr().out
    assert LAB_PASS not in out
    assert "username admin password <removed>" in out
    assert out.splitlines()[-1].endswith("; R3 was created; cml_lab.py remove-r3 removes it")


def test_an_existing_r3_that_is_booted_is_done_and_one_still_starting_is_waited_for(r3_env, capsys):
    fake = FakeCML(states=("BOOTED",))
    fake.add_r3_node()
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    assert _writes(fake) == []
    assert "R3 (nxosv9000) is already BOOTED\n" in capsys.readouterr().out
    fake = FakeCML(states=("STARTED", "STARTED", "BOOTED"))
    fake.add_r3_node()
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 0 and clock.sleeps == [15]
    assert _writes(fake) == []
    assert "R3 (nxosv9000) is STARTED; waiting for it to boot\n" in capsys.readouterr().out


def test_an_existing_booted_r3_whose_link_is_down_gets_the_link_started(r3_env, capsys):
    fake = FakeCML(states=("BOOTED",), link_states=("STOPPED", "STARTED"))
    fake.add_r3_node()
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    assert _writes(fake) == [("PUT", f"/labs/{LAB}/links/l3/state/start")]
    assert "the R1-R3 link is STOPPED; starting it\nthe R1-R3 link is STARTED\n" in capsys.readouterr().out


def test_a_booted_r3_of_another_platform_is_refused_with_no_write(r3_env, capsys):
    fake = FakeCML(states=("BOOTED",))
    fake.add_r3_node("iosv", "GigabitEthernet0/0")
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    assert _writes(fake) == []
    assert capsys.readouterr().out.splitlines()[-1] == (
        "R3 exists with node definition iosv in state BOOTED; cml_lab.py remove-r3 removes it"
    )


@pytest.mark.parametrize("args", [["add-r3", "nxosv9000"], ["remove-r3"]])
def test_two_nodes_labelled_r3_are_refused_with_no_write(r3_env, capsys, args):
    fake = FakeCML()
    fake.add_r3_node()
    fake.topology["nodes"].append({"id": "n4", "label": "R3", "node_definition": "iosv", "interfaces": []})
    assert _r3(r3_env, fake, *args)[0] == 1
    assert _writes(fake) == []
    assert capsys.readouterr().out.splitlines()[-1] == (
        "2 nodes are labelled R3; remove the extra ones in the CML UI first"
    )


def test_an_existing_r3_without_its_link_is_refused(r3_env, capsys):
    fake = FakeCML(states=("BOOTED",))
    fake.add_r3_node(linked=False)
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    assert "no link joins R1 Ethernet0/3 and its Ethernet1/1; cml_lab.py remove-r3" in capsys.readouterr().out


# R3's console once CML says BOOTED. The call, its reply (one JSON string), and the 12-character
# log are from 2026-11-21, read outside add-r3. On 2026-12-19 add-r3 made this call once on a real
# CML and found the boot line `Press RETURN to get started!` in a Catalyst 8000V R3's log. It
# printed no character count beside a boot line then. The two counts known for a node that did boot are
# of Catalyst 8000V R3s at BOOTED: 11670 on 2026-12-20 and 12896 on 2026-12-22.
@pytest.mark.parametrize(
    ("log", "printed"),
    [
        (STUCK_LOG, 12),
        ("x" * 99, 99),
        ("x" * 100, 100),
        (" \r\n\t \r\n", 0),
        ("", 0),
        ("a b\r\n c\t", 3),
    ],
)
def test_console_reading_counts_what_the_node_printed_without_whitespace(cml_lab, log, printed):
    assert cml_lab.console_reading(log, BOOT_LINES["nxosv9000"]) == (printed, None)


@pytest.mark.parametrize(
    ("log", "silent"),
    [(STUCK_LOG, True), ("x" * 99, True), ("x" * 100, False), (" \r\n\t ", True), ("", True)],
)
def test_a_console_below_the_silent_limit_is_refused_and_one_at_it_is_not(cml_lab, log, silent):
    assert cml_lab.SILENT_CHARACTERS == 100
    lines = tuple(BOOT_LINES["nxosv9000"])
    line, refused = cml_lab.console_report(cml_lab.console_reading(log, lines), lines)
    assert refused is silent
    printed = cml_lab.console_reading(log, lines).printed
    if silent:
        assert line == SILENT.replace("holds only 12 ", f"holds only {printed} ")
    else:
        assert line == TIMEOUT_SAID.replace("holds 660 ", f"holds {printed} ")
    if log == STUCK_LOG:
        assert line == SILENT


@pytest.mark.parametrize(
    ("definition", "line"), [(name, line) for name, lines in BOOT_LINES.items() for line in lines]
)
def test_each_boot_line_of_each_node_definition_is_found(cml_lab, definition, line):
    lines = BOOT_LINES[definition]
    reading = cml_lab.console_reading(f"{CHATTER}{line}\r\n", lines)
    assert reading.completed == line
    # CHATTER's 660 printed characters, then the line's own
    printed = 660 + sum(not char.isspace() for char in line)
    assert cml_lab.console_report(reading, tuple(lines)) == (_boot_line_said(printed, line), False)


def test_a_boot_line_in_an_otherwise_short_log_counts_as_booted(cml_lab):
    lines = tuple(BOOT_LINES["nxosv9000"])
    reading = cml_lab.console_reading("\r\nUser Access Verification\r\n", lines)
    assert reading == (22, "User Access Verification")
    assert reading.printed < cml_lab.SILENT_CHARACTERS
    assert cml_lab.console_report(reading, lines) == (_boot_line_said(22), False)


def test_a_boot_line_after_a_timestamp_is_found(cml_lab):
    """A boot line counts anywhere in the log, not only at the start of a line: IOS prints its
    syslog lines after a timestamp."""
    lines = tuple(BOOT_LINES["iosv"])
    log = (
        f"{CHATTER}*Nov 21 10:00:00.123: %PLATFORM-5-SIGNATURE_VERIFIED: "
        "Cisco IOS image signature verification\r\n"
    )
    reading = cml_lab.console_reading(log, lines)
    assert reading.completed == "%PLATFORM-5-SIGNATURE_VERIFIED:"
    assert cml_lab.console_report(reading, lines) == (
        _boot_line_said(744, "%PLATFORM-5-SIGNATURE_VERIFIED:"),
        False,
    )


def test_of_two_boot_lines_in_the_log_the_node_definitions_first_is_named(cml_lab):
    log = "User Access Verification\r\nThere is no admin password in the bootstrap file\r\n"
    reading = cml_lab.console_reading(log, BOOT_LINES["nxosv9000"])
    assert reading.completed == "There is no admin password in the bootstrap file"


def test_a_silent_limit_of_0_turns_the_refusal_off(cml_lab, monkeypatch):
    monkeypatch.setattr(cml_lab, "SILENT_CHARACTERS", 0)
    lines = tuple(BOOT_LINES["nxosv9000"])
    for log in (STUCK_LOG, ""):
        reading = cml_lab.console_reading(log, lines)
        line, refused = cml_lab.console_report(reading, lines)
        assert refused is False
        assert line == TIMEOUT_SAID.replace("holds 660 ", f"holds {reading.printed} ")


def test_boot_lines_come_from_the_node_definitions_boot_section_or_are_none(cml_lab):
    listing = _r3_inventory()["/node_definitions/"]
    assert cml_lab.boot_lines(listing, "nxosv9000") == tuple(BOOT_LINES["nxosv9000"])
    assert cml_lab.boot_lines(listing, "iosv") is None  # listed as a bare id
    assert cml_lab.boot_lines(listing, "cat8000v") is None  # no boot section
    assert cml_lab.boot_lines(listing, "csr1000v") is None  # not listed
    assert cml_lab.boot_lines([{"id": "x", "boot": {"completed": "User Access"}}], "x") is None
    assert cml_lab.boot_lines([{"id": "x", "boot": {"completed": []}}], "x") is None
    assert cml_lab.boot_lines([{"id": "x", "boot": {"completed": ["ok", 7]}}], "x") is None


def _console_lines(out):
    return [line for line in out.splitlines() if line.startswith(("R3's console log", "R3 has not booted:"))]


def test_a_new_r3_whose_console_is_silent_is_refused_and_its_link_is_not_started(r3_env, capsys):
    fake = FakeCML(console=STUCK_LOG, link_states=("STOPPED",))
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == f"{SILENT}; R3 was created; cml_lab.py remove-r3 removes it"
    assert out.splitlines()[-2] == "R3 BOOTED after 0 s"
    assert _calls(fake)[-2:] == [("GET", R3_STATE), ("GET", CONSOLE_LOG)]
    assert _writes(fake)[-1] == ("PUT", R3_START)
    assert ("GET", f"/labs/{LAB}/links/l3") not in _calls(fake)
    assert "R3 is BOOTED and linked" not in out


def test_a_new_r3_whose_console_holds_a_boot_line_says_which(r3_env, capsys):
    fake = FakeCML()
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    out = capsys.readouterr().out
    assert _console_lines(out) == [BOOT_LINE_SAID]
    assert f"R3 BOOTED after 0 s\n{BOOT_LINE_SAID}\nthe R1-R3 link is STARTED\n" in out


def test_a_new_r3_with_output_but_no_boot_line_passes_with_the_timeout_said(r3_env, capsys):
    fake = FakeCML(console=CHATTER)
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    out = capsys.readouterr().out
    assert _console_lines(out) == [TIMEOUT_SAID]
    assert out.endswith(LINKED)


# Each way the console log can fail to be read; none stops add-r3.
UNREADABLE = [
    ({"errors": {("GET", CONSOLE_LOG): 404}}, _unread("HTTP 404")),
    (
        {"errors": {("GET", CONSOLE_LOG): urllib.error.URLError("timed out")}},
        _unread("<urlopen error timed out>"),
    ),
    ({"errors": {("GET", CONSOLE_LOG): TimeoutError("read timed out")}}, _unread("read timed out")),
    # A reply cut short: http.client raises it from the read, and it is not an OSError.
    ({"errors": {("GET", CONSOLE_LOG): http.client.IncompleteRead(b"x", 9)}}, _unread("IncompleteRead")),
    ({"console": b"|0000000000"}, _unread("the reply is not JSON")),
    ({"console": {"log": STUCK_LOG}}, _unread("the reply is not a string")),
    ({"console": [STUCK_LOG]}, _unread("the reply is not a string")),
    ({"console": None}, _unread("the reply is not a string")),
]


@pytest.mark.parametrize(("options", "said"), UNREADABLE)
def test_a_new_r3_whose_console_log_cannot_be_read_passes_with_that_said(r3_env, capsys, options, said):
    fake = FakeCML(**options)
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    out = capsys.readouterr().out
    assert _console_lines(out) == [said]
    assert f"R3 BOOTED after 0 s\n{said}\nthe R1-R3 link is STARTED\n" in out
    assert out.endswith(LINKED)
    assert "|0000000000" not in out


def _no_boot_section(fake):
    for entry in fake.table["/node_definitions/"]:
        if isinstance(entry, dict):
            entry.pop("boot", None)


def test_without_boot_lines_a_console_with_output_passes_and_a_silent_one_is_still_refused(r3_env, capsys):
    """The node definition's boot lines tell a boot line from the timeout; a silent console
    needs none of them to show that R3 has not booted."""
    fake = FakeCML()
    _no_boot_section(fake)
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    assert _console_lines(capsys.readouterr().out) == [
        "R3's console log holds 690 characters besides whitespace, but the node definition lists no "
        "boot lines, so whether CML's BOOTED came from one or from the boot timeout is unknown"
    ]
    fake = FakeCML(console=STUCK_LOG)
    _no_boot_section(fake)
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        f"{SILENT}; R3 was created; cml_lab.py remove-r3 removes it"
    )


EXISTING_CALLS = [
    ("GET", "/labs"),
    ("GET", "/labs/lab-0"),
    ("GET", f"/labs/{LAB}"),
    ("GET", "/node_definitions/"),
    ("GET", "/image_definitions/"),
    ("GET", TOPOLOGY),
    ("GET", R3_STATE),
    ("GET", CONSOLE_LOG),
    ("GET", f"/labs/{LAB}/links/l3"),
    ("GET", STATS),
]


@pytest.mark.parametrize(
    ("options", "said"),
    [({}, BOOT_LINE_SAID), ({"console": CHATTER}, TIMEOUT_SAID), *UNREADABLE],
)
def test_an_existing_booted_r3_gets_its_console_read_before_its_link(r3_env, capsys, options, said):
    fake = FakeCML(states=("BOOTED",), **options)
    fake.add_r3_node()
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    assert _calls(fake) == EXISTING_CALLS
    assert capsys.readouterr().out.endswith(
        f"R3 (nxosv9000) is already BOOTED\n{said}\nthe R1-R3 link is STARTED\n{SENT}\n"
    )


def test_an_existing_booted_r3_whose_console_is_silent_is_refused_naming_remove_r3(r3_env, capsys):
    fake = FakeCML(states=("BOOTED",), console=STUCK_LOG, link_states=("STOPPED",))
    fake.add_r3_node()
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
    assert _calls(fake) == EXISTING_CALLS[:-2]
    assert _writes(fake) == []
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == f"{SILENT}; cml_lab.py remove-r3 removes it"
    assert "R3 was created" not in out


def test_an_existing_r3_still_starting_gets_its_console_read_once_booted(r3_env, capsys):
    fake = FakeCML(states=("STARTED", "STARTED", "BOOTED"), console=STUCK_LOG)
    fake.add_r3_node()
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    assert code == 1 and clock.sleeps == [15]
    assert _calls(fake)[-3:] == [("GET", R3_STATE), ("GET", R3_STATE), ("GET", CONSOLE_LOG)]
    assert capsys.readouterr().out.endswith(
        f"R3 BOOTED after 15 s\n{SILENT}; cml_lab.py remove-r3 removes it\n"
    )


MARKER = "console-secret-marker"


@pytest.mark.parametrize(
    "console",
    [
        f"{HEALTHY_LOG}\r\nusername admin password {MARKER} role network-admin\r\n",
        f"{CHATTER}username admin password {MARKER}\r\n",
        f"pw {MARKER}",  # short enough to count as silent
        f"User Access Verification {MARKER}",
    ],
)
@pytest.mark.parametrize("existing", [False, True])
def test_nothing_the_console_log_says_reaches_the_output(r3_env, capsys, console, existing):
    fake = FakeCML(console=console)
    if existing:
        fake.add_r3_node()
    _r3(r3_env, fake, "add-r3", "nxosv9000")
    out = capsys.readouterr().out
    assert len(_console_lines(out)) == 1
    assert MARKER not in out
    assert "invented boot output" not in out


def test_packets_sent_reads_each_ends_count_and_gives_none_for_anything_it_cannot_read(cml_lab):
    """The numbers are CML 2.7.2's own on 2026-11-21, for the link of the NX-OS R3 that never
    loaded its system. R1 was the link's end A. That readpackets is what end A sent is inferred from
    that sample, in which R1 had sent hellos and R3 had not booted, and one of 2026-12-22, in which a
    Catalyst 8000V R3 had booted and R1's end was still shut: readpackets 0 and writepackets 8."""
    counts = {"drops": 0, "readbytes": 83117, "readpackets": 760, "writebytes": 0, "writepackets": 0}
    stats = {"links": {"l3": counts}}
    assert cml_lab.packets_sent(stats, "l3", False) == (0, 760)
    assert cml_lab.packets_sent(stats, "l3", True) == (760, 0)
    later = {"links": {"l3": {"readpackets": 0, "writepackets": 8}}}
    assert cml_lab.packets_sent(later, "l3", False) == (8, 0)
    assert cml_lab.packets_sent(stats, "l9", False) is None
    assert cml_lab.packets_sent({"links": {"l3": {"readpackets": 760}}}, "l3", False) is None
    for bad in (None, True, "760", [760]):
        reply = {"links": {"l3": {**counts, "writepackets": bad}}}
        assert cml_lab.packets_sent(reply, "l3", False) is None, bad
    for reply in (None, [], "text", {}, {"links": None}, {"links": []}, {"links": {"l3": None}}):
        assert cml_lab.packets_sent(reply, "l3", False) is None, reply


@pytest.mark.parametrize(
    ("counts", "r3_is_a", "line"),
    [
        ((12, 0), False, SENT),
        (
            (1, 8),
            True,
            "R3 has sent 1 packet on its link to R1, as CML counts them "
            "(readpackets 1 from R3, the link's end A; writepackets 8 from R1)",
        ),
        (
            (0, 37),
            False,
            "CML counts no packet under writepackets, which this script reads as R3's, and 37 under "
            "readpackets, which it reads as R1's: R3 has sent nothing, or the two names are the other "
            "way round (that reading rests on two samples); going on",
        ),
        (
            (0, 37),
            True,
            "CML counts no packet under readpackets, which this script reads as R3's, and 37 under "
            "writepackets, which it reads as R1's: R3 has sent nothing, or the two names are the other "
            "way round (that reading rests on two samples); going on",
        ),
        (
            (0, 0),
            False,
            "CML counts no packet on the R1-R3 link after 60 s (readpackets 0, writepackets 0): "
            "R3 may not be up yet, whatever BOOTED says; going on",
        ),
        (
            (0, 0),
            True,
            "CML counts no packet on the R1-R3 link after 60 s (readpackets 0, writepackets 0): "
            "R3 may not be up yet, whatever BOOTED says; going on",
        ),
    ],
)
def test_the_packet_line_prints_both_of_cmls_names_and_never_says_more_than_the_counts(
    cml_lab, counts, r3_is_a, line
):
    assert cml_lab.packet_line(counts, r3_is_a, 60) == line


def test_the_readme_gives_the_packet_lines_as_add_r3_prints_them(cml_lab, root):
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    printed = {line.strip() for line in readme.splitlines() if line.startswith("    ")}
    assert {cml_lab.packet_line(c, False, 60) for c in ((12, 0), (0, 37), (0, 0))} | {
        NO_COUNT,
        "CML's statistics could not be read (GET <path>: <reason>); going on without them",
    } <= printed
    assert f"for at most {cml_lab.PACKET_SECONDS} s" in " ".join(readme.split())


def _packet_lines(out):
    return [line for line in out.splitlines() if "packet" in line or line.startswith("CML's statistics")]


NO_COUNT = "CML's statistics hold no packet count for the R1-R3 link; going on without one"


@pytest.mark.parametrize(
    ("stats", "sleeps", "line"),
    [
        (
            (_stats(0, 0), _stats(0, 0), _stats(0, 5)),
            [15, 15],
            SENT.replace("12", "5"),
        ),
        (
            (_stats(0, 0),),
            [15, 15, 15, 15],
            "CML counts no packet on the R1-R3 link after 60 s (readpackets 0, writepackets 0): "
            "R3 may not be up yet, whatever BOOTED says; going on",
        ),
        (
            (_stats(37, 0),),  # either name ends the wait: the two may be the other way round
            [],
            "CML counts no packet under writepackets, which this script reads as R3's, and 37 under "
            "readpackets, which it reads as R1's: R3 has sent nothing, or the two names are the other "
            "way round (that reading rests on two samples); going on",
        ),
        (({"links": {}}, _stats(0, 12)), [15], SENT),  # a new link may have no count yet
        (({"links": {}},), [15, 15, 15, 15], NO_COUNT),
        ((["not", "an", "object"],), [15, 15, 15, 15], NO_COUNT),
    ],
)
def test_add_r3_waits_for_a_packet_on_the_link_for_at_most_a_minute_and_never_refuses(
    r3_env, capsys, stats, sleeps, line
):
    fake = FakeCML(stats=stats)
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    out = capsys.readouterr().out
    assert code == 0 and clock.sleeps == sleeps
    assert _packet_lines(out) == [line]
    assert out.endswith(f"the R1-R3 link is STARTED\n{line}\n{LINKED}")


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ({"errors": {("GET", STATS): 404}}, "HTTP 404"),
        ({"errors": {("GET", STATS): urllib.error.URLError("timed out")}}, "<urlopen error timed out>"),
        ({"errors": {("GET", STATS): http.client.IncompleteRead(b"x", 9)}}, "IncompleteRead"),
        ({"stats": (b'{"links": ',)}, "the reply is not JSON"),
    ],
)
def test_statistics_that_cannot_be_read_are_said_once_and_add_r3_goes_on(r3_env, capsys, failure, reason):
    fake = FakeCML(**failure)
    code, clock = _r3(r3_env, fake, "add-r3", "nxosv9000")
    out = capsys.readouterr().out
    assert code == 0 and clock.sleeps == []
    assert _calls(fake).count(("GET", STATS)) == 1
    line = f"CML's statistics could not be read (GET {STATS}: {reason}); going on without them"
    assert out.endswith(f"the R1-R3 link is STARTED\n{line}\n{LINKED}")


def test_a_resumed_r3_at_the_links_end_a_is_read_under_the_other_name(r3_env, capsys):
    fake = FakeCML(stats=(_stats(12, 0),))
    fake.add_r3_node(r3_is_a=True)
    assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 0
    assert _packet_lines(capsys.readouterr().out) == [
        "R3 has sent 12 packets on its link to R1, as CML counts them "
        "(readpackets 12 from R3, the link's end A; writepackets 0 from R1)"
    ]


def test_a_refused_link_or_console_reads_no_statistics(r3_env):
    for options in ({"console": STUCK_LOG}, {"link_states": ("STOPPED",)}):
        fake = FakeCML(**options)
        assert _r3(r3_env, fake, "add-r3", "nxosv9000")[0] == 1
        assert ("GET", STATS) not in _calls(fake)


@pytest.mark.parametrize("state", ["BOOTED", "STARTED"])  # booted, and still booting
def test_remove_r3_stops_a_running_node_waits_wipes_and_deletes_its_link_then_the_node(r3_env, capsys, state):
    fake = FakeCML(states=(state, "STARTED", "STOPPED"))
    fake.add_r3_node()
    code, clock = _r3(r3_env, fake, "remove-r3")
    assert code == 0
    node = f"/labs/{LAB}/nodes/n3"
    assert _writes(fake) == [
        ("PUT", f"{node}/state/stop"),
        ("PUT", f"{node}/wipe_disks"),
        ("DELETE", f"/labs/{LAB}/links/l3"),
        ("DELETE", node),
    ]
    assert clock.sleeps == [15]
    assert capsys.readouterr().out.endswith(
        "deleted link R1 Ethernet0/3 - R3 Ethernet1/1\ndeleted R3 from default-lab\n"
    )


def test_remove_r3_of_a_node_that_never_started_neither_stops_nor_wipes_it(r3_env):
    fake = FakeCML(states=("DEFINED_ON_CORE",))
    fake.add_r3_node()
    assert _r3(r3_env, fake, "remove-r3")[0] == 0
    assert _writes(fake) == [("DELETE", f"/labs/{LAB}/links/l3"), ("DELETE", f"/labs/{LAB}/nodes/n3")]


def test_remove_r3_of_a_queued_node_that_stops_into_defined_on_core_removes_it_in_one_run(r3_env, capsys):
    fake = FakeCML(states=("QUEUED", "DEFINED_ON_CORE"))
    fake.add_r3_node()
    code, clock = _r3(r3_env, fake, "remove-r3")
    assert code == 0 and clock.sleeps == []
    node = f"/labs/{LAB}/nodes/n3"
    assert _writes(fake) == [  # no wipe: a node that never started has no disks
        ("PUT", f"{node}/state/stop"),
        ("DELETE", f"/labs/{LAB}/links/l3"),
        ("DELETE", node),
    ]
    assert capsys.readouterr().out.endswith("deleted R3 from default-lab\n")


def test_remove_r3_with_no_r3_does_nothing(r3_env, capsys):
    fake = FakeCML()
    assert _r3(r3_env, fake, "remove-r3")[0] == 0
    assert _writes(fake) == []
    assert capsys.readouterr().out == "no node labelled R3 in default-lab; nothing to remove\n"


def test_remove_r3_treats_a_node_already_gone_as_removed(r3_env):
    node = f"/labs/{LAB}/nodes/n3"
    gone = {("DELETE", f"/labs/{LAB}/links/l3"): 404, ("DELETE", node): 404}
    fake = FakeCML(states=("STOPPED",), errors=gone)
    fake.add_r3_node()
    assert _r3(r3_env, fake, "remove-r3")[0] == 0
    assert _writes(fake) == [
        ("PUT", f"{node}/wipe_disks"),
        ("DELETE", f"/labs/{LAB}/links/l3"),
        ("DELETE", node),
    ]


def test_remove_r3_that_will_not_stop_gives_up_after_3_minutes(r3_env, capsys):
    fake = FakeCML(states=("BOOTED",))
    fake.add_r3_node()
    code, clock = _r3(r3_env, fake, "remove-r3")
    assert code == 1 and clock.now == 3 * 60
    assert _writes(fake) == [("PUT", f"/labs/{LAB}/nodes/n3/state/stop")]
    assert "did not stop within 3 minutes (last state BOOTED)" in capsys.readouterr().out


@pytest.mark.parametrize(
    "args",
    [
        ["add-r3"],
        ["add-r3", "csr1000v"],
        ["remove-r3", "now"],
        ["r3-management", "now"],
        ["stop-r3-link", "now"],
        ["start-r3-link", "now"],
    ],
)
def test_add_and_remove_bad_usage_exits_2_before_any_call(r3_env, capsys, args):
    fake = FakeCML()
    assert r3_env.main(["cml_lab.py", *args], fake.request) == 2
    assert capsys.readouterr().out == r3_env.USAGE + "\n"
    assert fake.sent == []
