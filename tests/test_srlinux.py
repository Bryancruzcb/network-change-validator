"""The Nokia SR Linux collector: what it sends, when it refuses, and how it maps the answers.

Nothing here reaches a router. The mapping runs on answers two SR Linux 26.7.2 containers gave
during development (tests/data/srlinux-26.7.2, see SOURCE.md there); where a test needs a shape
those nodes did not give, it says the data is made up. The requests are judged on a server this
file starts on loopback.
"""

from __future__ import annotations

import base64
import http.client
import http.server
import importlib.util
import json
import shutil
import socket
import ssl
import subprocess
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from srlinux_answers import DATA, FEATURES, VERSION, devices_file, replay, saved

from ncv.evidence import running_lines
from ncv.schema import SECTIONS
from ncv.snapshot import load_snapshot
from ncv.srlinux import (
    REQUESTS,
    Device,
    answers,
    https_ask,
    load_devices,
    normalize_srlinux,
    snapshot_srlinux,
)
from ncv.unchecked import skipped_line

QUESTIONS = ("version", *FEATURES, "config")
INFO = ["info flat from running"]


@pytest.fixture(autouse=True)
def no_login(monkeypatch):
    """The caller's shell must not lend these tests a login."""
    monkeypatch.delenv("NCV_SRL_USER", raising=False)
    monkeypatch.delenv("NCV_SRL_PASS", raising=False)


# --- a stand-in device on loopback ---------------------------------------------------------


@contextmanager
def _serving(reply, context=None):
    """An HTTP server on 127.0.0.1 that records each request as (method, path, headers, body) and
    answers with reply(body), a (status, headers, bytes) triple. With an SSL context it speaks
    TLS. Yields its port and the list of requests."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _any(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen.append((self.command, self.path, dict(self.headers), body))
            status, headers, answer = reply(body)
            self.send_response(status)
            for name, value in {**headers, "Content-Length": str(len(answer))}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(answer)

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _any

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    if context is not None:
        server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], seen
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def plain_http(monkeypatch):
    """Let the collector talk to a loopback server without TLS, after checking that the context it
    made would have checked the certificate and the host name. Yields the contexts it checked."""
    checked = []

    class Plain(http.client.HTTPConnection):
        def __init__(self, host, port, *, timeout, context):
            assert context.verify_mode == ssl.CERT_REQUIRED
            assert context.check_hostname is True
            checked.append(context)
            super().__init__(host, port, timeout=timeout)

    monkeypatch.setattr(http.client, "HTTPSConnection", Plain)
    return checked


def _saved_reply(body):
    """The saved `pre` answer to the question a request body asks."""
    question = next(name for name in QUESTIONS if REQUESTS[name] == json.loads(body))
    return 200, {}, json.dumps({"jsonrpc": "2.0", "id": 1, "result": saved("pre", "srl1", question)}).encode()


def _devices(tmp_path, port):
    path = tmp_path / "devices.yaml"
    path.write_text(f"devices:\n  srl1: {{host: 127.0.0.1, port: {port}}}\n", encoding="utf-8")
    return path


# --- read-only -----------------------------------------------------------------------------


def _assert_only_reads(request):
    """One request reads and does nothing else. It is judged by what it says, not by REQUESTS, so
    a `set` added to that table is caught here too."""
    assert set(request) == {"jsonrpc", "id", "method", "params"}
    if request["method"] == "cli":
        assert request["params"] == {"commands": INFO, "output-format": "text"}
        return
    assert request["method"] == "get"
    assert set(request["params"]) == {"commands"}
    assert request["params"]["commands"]
    for command in request["params"]["commands"]:
        assert set(command) == {"path", "datastore"}
        assert command["path"].startswith("/")
        assert command["datastore"] == "state"


def test_every_request_in_the_table_only_reads():
    assert tuple(REQUESTS) == QUESTIONS
    for request in REQUESTS.values():
        _assert_only_reads(request)
    assert [name for name, request in REQUESTS.items() if request["method"] == "cli"] == ["config"]


def test_nothing_can_be_added_to_the_table_at_run_time():
    with pytest.raises(TypeError):
        REQUESTS["set"] = {"method": "set"}


def test_a_capture_sends_the_six_questions_and_nothing_else(tmp_path, monkeypatch, plain_http):
    """What went over the wire, request by request."""
    monkeypatch.setenv("NCV_SRL_USER", "made-up-user")
    monkeypatch.setenv("NCV_SRL_PASS", "made-up-pass")
    with _serving(_saved_reply) as (port, seen):
        snapshot_srlinux(_devices(tmp_path, port), tmp_path / "out", True)
    assert [(method, path) for method, path, _, _ in seen] == [("POST", "/jsonrpc")] * 6
    sent = [json.loads(body) for _, _, _, body in seen]
    for request in sent:
        _assert_only_reads(request)
    assert [request["method"] for request in sent] == ["get"] * 5 + ["cli"]
    assert len(plain_http) == 6


def test_a_question_outside_the_table_sends_nothing(plain_http):
    with _serving(_saved_reply) as (port, seen):
        ask = https_ask("made-up-user", "made-up-pass")
        with pytest.raises(KeyError):
            ask(Device("srl1", "127.0.0.1", port), "set")
    assert (seen, plain_http) == ([], [])


# --- the login and TLS ---------------------------------------------------------------------


@pytest.mark.parametrize("login", [(None, None), ("u", None), (None, "p"), ("", "p"), ("u", "")])
def test_a_login_that_is_unset_or_empty_is_refused_by_name(tmp_path, monkeypatch, login):
    for name, value in zip(("NCV_SRL_USER", "NCV_SRL_PASS"), login, strict=True):
        if value is not None:
            monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match="^set NCV_SRL_USER and NCV_SRL_PASS to the lab's SR Linux login$"):
        snapshot_srlinux(devices_file(tmp_path, "srl1"), tmp_path / "out", True)
    assert not (tmp_path / "out").exists()


SECRET = "made-up-Secret-1"
TOKEN = base64.b64encode(f"made-up-user:{SECRET}".encode()).decode()


@pytest.fixture
def login(monkeypatch):
    monkeypatch.setenv("NCV_SRL_USER", "made-up-user")
    monkeypatch.setenv("NCV_SRL_PASS", SECRET)


def test_the_login_goes_in_the_request_header_and_into_no_file(tmp_path, login, plain_http):
    with _serving(_saved_reply) as (port, seen):
        snapshot_srlinux(_devices(tmp_path, port), tmp_path / "out", True)
    assert {headers["Authorization"] for _, _, headers, _ in seen} == {f"Basic {TOKEN}"}
    files = [path for path in (tmp_path / "out").rglob("*") if path.is_file()]
    assert len(files) == len(SECTIONS) + 1 + len(FEATURES) + 1  # sections, SOURCE.json, raw/
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert SECRET not in text and TOKEN not in text and "made-up-user" not in text, path


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        ((401, {}, b""), "the device refused the login (HTTP 401)"),
        ((500, {}, b"made-up body"), "the device answered HTTP 500"),
        ((200, {}, b"<html>"), "Expecting value: line 1 column 1 (char 0)"),
    ],
    ids=["401", "500", "not JSON"],
)
def test_an_http_answer_that_is_not_a_result_fails_the_capture(tmp_path, login, plain_http, reply, said):
    with _serving(lambda body: reply) as (port, seen), pytest.raises(RuntimeError) as raised:
        snapshot_srlinux(_devices(tmp_path, port), tmp_path / "out", True)
    assert str(raised.value) == f"lab capture failed for srl1 during read version: {said}"
    assert len(seen) == 1
    assert not (tmp_path / "out").exists()


def test_a_redirect_is_refused_and_not_followed(tmp_path, login, plain_http):
    """The login must not travel to wherever a redirect points."""
    with _serving(_saved_reply) as (other, elsewhere):
        target = {"Location": f"http://127.0.0.1:{other}/jsonrpc"}
        with _serving(lambda body: (307, target, b"")) as (port, seen), pytest.raises(RuntimeError) as raised:
            snapshot_srlinux(_devices(tmp_path, port), tmp_path / "out", True)
    assert str(raised.value).endswith("during read version: the device answered HTTP 307")
    assert (len(seen), elsewhere) == (1, [])


def test_a_device_that_speaks_no_tls_gets_no_login(tmp_path, login):
    """ncv starts TLS before it sends anything. This says nothing about the certificate check: a
    client with that check turned off fails here just the same. The tests that use `plain_http`
    look at the setting, and the next test at refusals."""
    got = []
    with socket.create_server(("127.0.0.1", 0)) as listener:

        def answer_in_the_clear():
            link, _ = listener.accept()
            with link:
                got.append(link.recv(65536))
                link.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")

        thread = threading.Thread(target=answer_in_the_clear, daemon=True)
        thread.start()
        with pytest.raises(RuntimeError, match="^lab capture failed for srl1 during read version: "):
            snapshot_srlinux(_devices(tmp_path, listener.getsockname()[1]), tmp_path / "out", True)
        thread.join(timeout=10)
    assert got[0][:1] == b"\x16"  # a TLS handshake record
    assert TOKEN.encode() not in got[0] and b"jsonrpc" not in got[0]
    assert not (tmp_path / "out").exists()


def _certificate(folder, name, subject):
    """A throwaway key and self-signed certificate, made by the openssl command for this test."""
    key, certificate = folder / f"{name}.key", folder / f"{name}.pem"
    command = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key)]
    command += ["-out", str(certificate), "-days", "2", "-subj", "/CN=ncv-test"]
    command += ["-addext", f"subjectAltName={subject}"]
    made = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if made.returncode != 0:
        pytest.skip(f"this openssl cannot make the test's certificate: {made.stderr.strip()[-200:]}")
    return key, certificate


@pytest.mark.skipif(shutil.which("openssl") is None, reason="needs the openssl command")
def test_a_certificate_that_does_not_fit_is_refused_before_anything_is_sent(tmp_path):
    """Real TLS on loopback, with certificates made for this test. The Ubuntu CI jobs run it, and
    so does WSL. It is skipped where the openssl command is missing or cannot make them, as Git for
    Windows' 3.5.6 could not on the PC this was written on."""
    right = _certificate(tmp_path, "right", "IP:127.0.0.1")
    other = _certificate(tmp_path, "other", "IP:127.0.0.1")
    named = _certificate(tmp_path, "named", "DNS:example.test")
    ask = https_ask("made-up-user", SECRET)

    def served(pair):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=pair[1], keyfile=pair[0])
        return _serving(_saved_reply, context)

    with served(right) as (port, seen):
        reply = ask(Device("srl1", "127.0.0.1", port, str(right[1])), "version")
        assert reply["result"] == [VERSION]
        assert len(seen) == 1
        for host, trusted, why in [
            ("127.0.0.1", str(other[1]), "certificate verify failed"),  # another authority
            ("127.0.0.1", None, "certificate verify failed"),  # the system's own store
            ("localhost", str(right[1]), "Hostname mismatch"),  # a name the certificate does not hold
        ]:
            with pytest.raises(ssl.SSLCertVerificationError, match=why):
                ask(Device("srl1", host, port, trusted), "version")
        assert len(seen) == 1
    with served(named) as (port, seen):
        with pytest.raises(ssl.SSLCertVerificationError, match="IP address mismatch"):
            ask(Device("srl1", "127.0.0.1", port, str(named[1])), "version")
        assert seen == []


# --- the devices file ----------------------------------------------------------------------


def test_a_devices_file_gives_each_device_with_its_certificate_beside_the_file(tmp_path):
    path = tmp_path / "devices.yaml"
    path.write_text(
        "devices:\n  srl1: {host: srl1.lab, port: 57843, ca_file: tls/ca.pem}\n  srl2: {host: 192.0.2.2}\n",
        encoding="utf-8",
    )
    assert load_devices(path) == (
        Device("srl1", "srl1.lab", 57843, str(tmp_path / "tls" / "ca.pem")),
        Device("srl2", "192.0.2.2", 443, None),
    )


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("", ": expected a devices mapping"),
        ("- srl1\n", ": expected a devices mapping"),
        ("devices: {}\n", ": expected a devices mapping"),
        ("devices:\n  a: {host: h}\nlogin: hunter2\n", ": expected a devices mapping"),
        ("devices:\n  a: [hunter2\n", "invalid YAML in "),
        ("devices:\n  a:\n", ".devices.a: expected host, and optionally port and ca_file"),
        ("devices:\n  a: {port: 443}\n", ".devices.a: expected host, and optionally port and ca_file"),
        ("devices:\n  a: {host: h, password: hunter2}\n", ".devices.a: expected host, and optionally port"),
        ("devices:\n  a: {host: h, username: hunter2}\n", ".devices.a: expected host, and optionally port"),
        ("devices:\n  a.b: {host: h}\n", "unsupported lab device name 'a.b'"),
        ("devices:\n  ../a: {host: h}\n", "unsupported lab device name '../a'"),
        ("devices:\n  1: {host: h}\n", "unsupported lab device name 1"),
        ("devices:\n  a: {host: 127}\n", ".devices.a.host: expected a host name"),
        ("devices:\n  a: {host: 'https://h'}\n", ".devices.a.host: expected a host name"),
        ("devices:\n  a: {host: 'h:80'}\n", ".devices.a.host: expected a host name"),
        ("devices:\n  a: {host: 'h/x'}\n", ".devices.a.host: expected a host name"),
        ("devices:\n  a: {host: h, port: true}\n", ".devices.a.port: expected a port number"),
        ("devices:\n  a: {host: h, port: '443'}\n", ".devices.a.port: expected a port number"),
        ("devices:\n  a: {host: h, port: 0}\n", ".devices.a.port: expected a port number"),
        ("devices:\n  a: {host: h, port: 65536}\n", ".devices.a.port: expected a port number"),
        ("devices:\n  a: {host: h, ca_file: ''}\n", ".devices.a.ca_file: expected a file name"),
        ("devices:\n  a: {host: h, ca_file: 5}\n", ".devices.a.ca_file: expected a file name"),
    ],
)
def test_a_devices_file_ncv_cannot_use_is_refused_and_no_value_is_printed(tmp_path, text, said):
    path = tmp_path / "devices.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError) as raised:
        load_devices(path)
    assert said in str(raised.value)
    assert "hunter2" not in str(raised.value)


def test_a_certificate_file_that_is_not_there_is_named_before_the_login_is_read(tmp_path):
    path = tmp_path / "devices.yaml"
    path.write_text("devices:\n  srl1: {host: h, ca_file: tls/ca.pem}\n", encoding="utf-8")
    with pytest.raises(ValueError) as raised:
        snapshot_srlinux(path, tmp_path / "out", True)
    missing = tmp_path / "tls" / "ca.pem"
    assert str(raised.value) == f"{path}.devices.srl1.ca_file: {missing} does not exist; is the lab started?"
    assert not (tmp_path / "out").exists()


# --- the order of the checks, and publishing -----------------------------------------------


def _never(device, question):
    raise AssertionError("a device was asked")


def test_without_the_lab_flag_nothing_is_read_or_opened(tmp_path):
    with pytest.raises(PermissionError, match="pass --i-am-in-a-lab after pointing the devices file"):
        snapshot_srlinux(tmp_path / "missing.yaml", tmp_path / "out", False, features=("nope",), ask=_never)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("features", [(), ("ospf", "config"), ("nope",)])
def test_an_unknown_or_empty_feature_list_is_refused_first(tmp_path, features):
    with pytest.raises(ValueError, match="^features must be a non-empty subset of ospf, bgp, routing"):
        snapshot_srlinux(tmp_path / "missing.yaml", tmp_path / "out", True, features=features, ask=_never)


def test_an_output_directory_that_holds_something_is_refused_before_any_question(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "kept").write_text("mine", encoding="utf-8")
    with pytest.raises(ValueError, match="new or empty directory"):
        snapshot_srlinux(devices_file(tmp_path, "srl1"), out, True, ask=_never)
    assert [path.name for path in out.iterdir()] == ["kept"]


def _step(question):
    return "read running config" if question == "config" else f"read {question}"


@pytest.mark.parametrize("question", QUESTIONS)
def test_a_failure_at_any_question_publishes_nothing_and_names_it(tmp_path, question):
    """The second device fails, so the first one's answers were already in hand."""

    def fail(device, asked, reply):
        if (device, asked) == ("srl2", question):
            raise TimeoutError("timed out")

    out = tmp_path / "out"
    with pytest.raises(RuntimeError) as raised:
        snapshot_srlinux(devices_file(tmp_path, "srl1", "srl2"), out, True, ask=replay("pre", fail))
    assert str(raised.value).startswith(f"lab capture failed for srl2 during {_step(question)}: ")
    assert ("timed out" in str(raised.value)) is (question != "config")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["devices.yaml"]


def _refusal(tmp_path, question, result):
    """What a capture says when one question gets this result, after checking it published nothing."""
    out = tmp_path / "out"
    other = replay("pre", lambda device, asked, reply: {"result": result} if asked == question else None)
    with pytest.raises(RuntimeError) as raised:
        snapshot_srlinux(devices_file(tmp_path, "srl1"), out, True, ask=other)
    assert not out.exists()
    start = f"lab capture failed for srl1 during {_step(question)}: "
    assert str(raised.value).startswith(start)
    return str(raised.value)[len(start) :]


@pytest.mark.parametrize("answer", [{}, "", "  ", 26, None, ["v26"]])
def test_an_answer_that_is_no_version_fails_the_capture(tmp_path, answer):
    """`{}` is what SR Linux answers, with no error, for a path that matches nothing."""
    assert _refusal(tmp_path, "version", [answer]) == "the answer holds no version"


@pytest.mark.parametrize(
    ("question", "result", "said"),
    [
        (
            "ospf",
            [{}, {}],
            "the device runs no OSPFv2 instance; if the lab does not run it, leave ospf out of --features",
        ),
        (
            "bgp",
            [{}, {}],
            "the device runs no BGP; if the lab does not run it, leave bgp out of --features",
        ),
        ("routing", [{}, {}], "the device lists no network instance"),
        ("interface", [{}], "the device lists no interface"),
        ("config", [""], "the answer holds no `set /` line"),
        ("config", ["Error: made up\n"], "the answer holds no `set /` line"),
        ("config", [{}], "the answer holds no `set /` line"),
    ],
)
def test_a_section_that_comes_back_empty_fails_the_capture(tmp_path, question, result, said):
    assert _refusal(tmp_path, question, result) == said


@pytest.mark.parametrize("question", QUESTIONS)
@pytest.mark.parametrize("reply", [None, "text", {}, {"result": None}, {"result": []}, {"result": [1, 2, 3]}])
def test_a_reply_without_a_result_for_each_command_is_refused(question, reply):
    asked = len(REQUESTS[question]["params"]["commands"])
    with pytest.raises(ValueError, match=rf"^unsupported JSON-RPC answer: expected a list of {asked} result"):
        answers(reply, question)


@pytest.mark.parametrize("question", QUESTIONS)
def test_a_json_rpc_error_is_told_except_for_the_config_question(question):
    """The device's words can quote its configuration there, and that can hold a password."""
    reply = {"jsonrpc": "2.0", "id": 1, "error": {"code": -1, "message": "made-up words"}}
    with pytest.raises(ValueError) as raised:
        answers(reply, question)
    told = "" if question == "config" else ": made-up words"
    assert str(raised.value) == f"the device refused the request{told}"


def test_a_config_read_that_fails_shows_nothing_the_device_sent(tmp_path, login, plain_http):
    """A body that is not JSON. Python's error for it keeps the whole body, so only the kind of
    error is shown."""

    def reply(body):
        if json.loads(body)["method"] == "cli":
            return 200, {}, b"set / system snmp community hunter2\n\xff"
        return _saved_reply(body)

    with _serving(reply) as (port, _), pytest.raises(RuntimeError) as raised:
        snapshot_srlinux(_devices(tmp_path, port), tmp_path / "out", True)
    assert str(raised.value) == (
        "lab capture failed for srl1 during read running config: UnicodeDecodeError"
        " (details withheld: the device's answer can hold passwords)"
    )


# --- the mapping, on the saved answers -----------------------------------------------------


NOON = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)  # made up


@pytest.fixture
def capture(tmp_path):
    """Both saved stages through the whole collector, loaded as `ncv diff` loads them. The clock
    stands still."""
    devices = devices_file(tmp_path, "srl1", "srl2")
    return {
        stage: load_snapshot(
            snapshot_srlinux(devices, tmp_path / stage, True, ask=replay(stage), clock=lambda: NOON)
        )
        for stage in ("pre", "post")
    }


def test_the_capture_says_where_it_came_from_and_keeps_the_raw_answers(tmp_path, capture):
    noon = {"start": "2026-12-24T12:00:00+00:00", "end": "2026-12-24T12:00:00+00:00"}
    source = {
        "source": "live-srlinux-json-rpc",
        "devices_file": str(tmp_path / "devices.yaml"),
        "devices": ["srl1", "srl2"],
        "features": [*FEATURES, "config"],
        "versions": {"srl1": VERSION, "srl2": VERSION},
        "captured": {"srl1": noon, "srl2": noon},
    }
    # Compared as text, so that the order of the keys counts.
    written = (tmp_path / "pre" / "SOURCE.json").read_text(encoding="utf-8")
    assert written == json.dumps(source, indent=2) + "\n"
    raw = tmp_path / "pre" / "raw"
    for device in ("srl1", "srl2"):
        for feature in FEATURES:
            kept = json.loads((raw / f"{device}_{feature}.json").read_text(encoding="utf-8"))
            assert kept == saved("pre", device, feature)
        assert (raw / f"{device}_config.txt").read_text(encoding="utf-8") == saved("pre", device, "config")[0]


def test_the_clock_is_read_before_a_devices_first_question_and_after_its_last_answer(tmp_path):
    """So every answer ncv stored for a device came between the two readings. This clock is eight
    hours behind UTC, steps 30 s at each reading, and stands at the end of a second: the fraction
    is cut off, not rounded."""
    events = []
    first = datetime(2026, 12, 23, 20, 5, 42, 999999, tzinfo=timezone(timedelta(hours=-8)))
    readings = (first + timedelta(seconds=30 * step) for step in range(9))

    def clock():
        events.append("clock")
        return next(readings)

    ask = replay("pre", lambda device, question, reply: events.append(f"{question} {device}"))
    devices = devices_file(tmp_path, "srl2", "srl1")
    out = snapshot_srlinux(devices, tmp_path / "out", True, ("interface",), ask, clock)
    assert events == [
        event
        for name in ("srl2", "srl1")
        for event in ("clock", f"version {name}", f"interface {name}", f"config {name}", "clock")
    ]
    captured = json.loads((out / "SOURCE.json").read_text(encoding="utf-8"))["captured"]
    assert list(captured.items()) == [
        ("srl2", {"start": "2026-12-24T04:05:42+00:00", "end": "2026-12-24T04:06:12+00:00"}),
        ("srl1", {"start": "2026-12-24T04:06:42+00:00", "end": "2026-12-24T04:07:12+00:00"}),
    ]


def test_the_capture_times_come_from_the_collectors_own_clock_by_default(tmp_path):
    before = datetime.now(timezone.utc).replace(microsecond=0)
    out = snapshot_srlinux(devices_file(tmp_path, "srl1"), tmp_path / "out", True, ask=replay("pre"))
    captured = json.loads((out / "SOURCE.json").read_text(encoding="utf-8"))["captured"]["srl1"]
    start, end = (datetime.fromisoformat(captured[name]) for name in ("start", "end"))
    assert start.utcoffset() == end.utcoffset() == timedelta(0)
    assert before <= start <= end <= datetime.now(timezone.utc)


def test_only_the_named_features_are_asked_for(tmp_path):
    asked = []
    ask = replay("pre", lambda device, question, reply: asked.append(question))
    out = snapshot_srlinux(devices_file(tmp_path, "srl1"), tmp_path / "out", True, ("interface",), ask)
    assert asked == ["version", "interface", "config"]
    assert load_snapshot(out)["ospf"] == {}


def test_before_the_change_both_sessions_are_up(capture):
    assert capture["pre"]["ospf"] == {
        "srl1": {"interfaces": {"ethernet-1/1.0": {"neighbors": {"2.2.2.2": {"state": "full"}}}}},
        "srl2": {"interfaces": {"ethernet-1/1.0": {"neighbors": {"1.1.1.1": {"state": "full"}}}}},
    }
    assert capture["pre"]["bgp"] == {
        "srl1": {
            "vrfs": {"default": {"neighbors": {"10.1.12.2": {"state": "established", "remote_as": 65002}}}}
        },
        "srl2": {
            "vrfs": {"default": {"neighbors": {"10.1.12.1": {"state": "established", "remote_as": 65001}}}}
        },
    }


def test_after_the_change_ospf_is_there_and_empty_and_bgp_is_not_established(capture):
    """A lost OSPF neighbor vanishes from SR Linux's answer. The section must still be there, so
    the finding says the neighbor is gone and not that nothing was captured."""
    assert capture["post"]["ospf"] == {"srl1": {"interfaces": {}}, "srl2": {"interfaces": {}}}
    for device, peer in (("srl1", "10.1.12.2"), ("srl2", "10.1.12.1")):
        record = capture["post"]["bgp"][device]["vrfs"]["default"]["neighbors"][peer]
        assert record["state"] in ("active", "connect", "idle")


def test_routes_use_genies_word_where_one_means_the_same(capture):
    routes = capture["pre"]["routing"]["srl1"]["vrfs"]["default"]["routes"]
    words = {prefix: record["protocol"] for prefix, record in routes.items()}
    assert words == {
        "1.1.1.1/32": "host",
        "2.2.2.2/32": "ospf",
        "10.1.12.0/24": "connected",
        "10.1.12.1/32": "host",
        "10.1.12.255/32": "host",
        "172.16.1.0/24": "connected",
        "172.16.1.1/32": "host",
        "172.16.1.255/32": "host",
        "172.16.2.0/24": "bgp",
    }


def test_a_route_the_router_does_not_use_is_left_out(capture):
    """The management network is in the table twice: once from Linux and not active, and once as
    the router's own connected subnet."""
    (vrf,) = [
        vrf
        for vrf in saved("pre", "srl1", "routing")[1]["srl_nokia-network-instance:network-instance"]
        if vrf["name"] == "mgmt"
    ]
    table = vrf["route-table"]["srl_nokia-ip-route-tables:ipv4-unicast"]["route"]
    twice = [
        (record["active"], record["route-type"])
        for record in table
        if record["ipv4-prefix"] == "172.20.20.0/24"
    ]
    assert sorted(twice) == [(False, "srl_nokia-common:linux"), (True, "srl_nokia-common:local")]
    routes = capture["pre"]["routing"]["srl1"]["vrfs"]["mgmt"]["routes"]
    assert routes["172.20.20.0/24"] == {"protocol": "connected"}


def test_counters_are_numbers_on_a_port_and_null_where_there_are_none(capture):
    """ethernet-1/2 was never enabled and has empty statistics. A subinterface has statistics, and
    no error counter among them."""
    records = capture["pre"]["interface"]["srl1"]["interfaces"]
    up, none = {"oper_status": "up", "enabled": True}, {"in_errors": None, "crc": None}
    assert records["ethernet-1/1"] == {**up, "in_errors": 0, "crc": 0}
    assert records["ethernet-1/2"] == {"oper_status": "down", "enabled": False, **none}
    assert records["lo0"] == {**up, **none}
    assert records["ethernet-1/1.0"] == {**up, **none}
    # The order Genie's records have, so the two collectors' files read alike.
    assert list(records["ethernet-1/1.0"]) == ["oper_status", "enabled", "in_errors", "crc"]
    assert list(records["ethernet-1/1"]) == ["oper_status", "enabled", "in_errors", "crc"]


def test_a_counter_above_zero_is_read_as_a_number():
    """srl2 counted one received packet with an error after its link came back."""
    section = normalize_srlinux("srl2", "interface", saved("restored", "srl2", "interface"))
    record = section["srl2"]["interfaces"]["ethernet-1/1"]
    assert record == {"oper_status": "up", "enabled": True, "in_errors": 1, "crc": 0}


def test_a_port_the_change_disabled_keeps_its_counters(capture):
    """The prediction in scripts/lab/srlinux leans on this: with no counters the run would give
    V_ERR findings too. The whole record is held: the two differ in the admin state alone."""
    for device, enabled in (("srl1", False), ("srl2", True)):
        record = capture["post"]["interface"][device]["interfaces"]["ethernet-1/1"]
        assert record == {"oper_status": "down", "enabled": enabled, "in_errors": 0, "crc": 0}


def test_the_admin_state_tells_the_port_the_change_disabled_from_the_far_end(capture):
    """Both ports went down, and srl1's alone was disabled. Its subinterface still reads `enable`,
    as srl2's does, though an operator's change took it down, so its admin state is unknown."""

    def states(stage, device):
        records = capture[stage]["interface"][device]["interfaces"]
        assert set(records) == {
            f"{name}{end}" for name in ("ethernet-1/1", "lo0", "mgmt0") for end in ("", ".0")
        } | {"ethernet-1/2"}
        return {name: record["enabled"] for name, record in records.items()}

    before = {name: name != "ethernet-1/2" for name in states("pre", "srl1")}
    assert states("pre", "srl1") == states("pre", "srl2") == states("post", "srl2") == before
    assert states("post", "srl1") == {**before, "ethernet-1/1": False, "ethernet-1/1.0": None}
    raw = saved("post", "srl1", "interface")[0]["srl_nokia-interfaces:interface"]
    (sub,) = next(port for port in raw if port["name"] == "ethernet-1/1")["subinterface"]
    assert (sub["admin-state"], sub["oper-down-reason"]) == ("enable", "port-down")


def test_a_port_the_configuration_does_not_name_reads_false(capture):
    """So false does not say that somebody shut the port, and docs/LIVE.md says so. The saved
    configuration holds no line for ethernet-1/2. The statements cut from it start with `set / acl`."""
    assert "ethernet-1/2" not in capture["pre"]["config"]["srl1"]["running"]
    record = capture["pre"]["interface"]["srl1"]["interfaces"]["ethernet-1/2"]
    assert (record["oper_status"], record["enabled"]) == ("down", False)


@pytest.mark.parametrize("stage", ["pre", "post"])
@pytest.mark.parametrize("device", ["srl1", "srl2"])
def test_a_config_is_one_statement_a_line_except_inside_a_quoted_value(capture, stage, device):
    """docs/LIVE.md says so, and that the report's count skips no line of it. The two values that
    hold line breaks are the TLS certificate, whose body was cut from the saved text, and the
    login banner."""
    text = capture[stage]["config"][device]["running"]
    inside, broken = False, []
    for line in text.splitlines():
        assert inside or line.startswith("set / "), line
        if not inside and line.count('"') % 2:
            broken.append(line.split(' "')[0])
        inside ^= line.count('"') % 2 == 1
    assert not inside
    assert broken == [
        "set / system tls profile clab-profile certificate",
        "set / system banner login-banner",
    ]
    lines = running_lines(capture[stage], device)
    assert not any(skipped_line(line) for line in lines)


def test_the_saved_configs_hold_no_secret_the_sanitizer_knows(root):
    """Sanitizing them again changes nothing and counts nothing."""
    path = root / "scripts" / "lab" / "sanitize_capture.py"
    spec = importlib.util.spec_from_file_location("sanitize_capture", path)
    sanitizer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sanitizer)
    configs = sorted(DATA.rglob("*_config.txt"))
    assert len(configs) == 4
    for config in configs:
        text = config.read_text(encoding="utf-8")
        assert sanitizer.sanitize(text) == (text, 0, 0), config
        assert text.count("<removed>") == 3 and text.count(sanitizer.CERT_REMOVED) == 1, config


# --- the mapping, on made-up answers -------------------------------------------------------


def _vrf(name="default", **rest):
    return {"srl_nokia-network-instance:network-instance": [{"name": name, **rest}]}


def _ospf(*instances, vrf="default"):
    return _vrf(vrf, protocols={"srl_nokia-ospf:ospf": {"instance": list(instances)}})


def _instance(name, *neighbors, link="ethernet-1/1.0", area="0.0.0.0"):
    records = [{"router-id": peer, "adjacency-state": "srl_nokia-ospf-types:full"} for peer in neighbors]
    interface = {"interface-name": link, "neighbor": records}
    return {"name": name, "area": [{"area-id": area, "interface": [interface]}]}


def _runs(name, version="ospf-v2"):
    return {"name": name, "version": f"srl_nokia-ospf-types:{version}"}


def test_an_ospfv3_instance_is_left_out():
    """Made up: the lab ran no OSPFv3. Genie's OSPF is version 2, and so is ncv's rule."""
    versions = _ospf(_runs("main"), _runs("six", "ospf-v3"))
    neighbors = _ospf(_instance("main", "2.2.2.2"), _instance("six", "3.3.3.3"))
    section = normalize_srlinux("srl1", "ospf", [versions, neighbors])
    assert section["srl1"]["interfaces"] == {"ethernet-1/1.0": {"neighbors": {"2.2.2.2": {"state": "full"}}}}
    with pytest.raises(ValueError, match="runs no OSPFv2 instance"):
        normalize_srlinux("srl1", "ospf", [_ospf(_runs("six", "ospf-v3")), {}])


def test_one_router_id_on_two_links_is_kept_apart_and_twice_on_one_link_is_refused():
    """Made up. A snapshot has no instance or area level to tell the second case apart."""
    versions = _ospf(_runs("a"), _runs("b"))
    apart = _ospf(_instance("a", "2.2.2.2"), _instance("b", "2.2.2.2", link="ethernet-1/2.0"))
    links = normalize_srlinux("srl1", "ospf", [versions, apart])["srl1"]["interfaces"]
    assert sorted(links) == ["ethernet-1/1.0", "ethernet-1/2.0"]
    twice = _ospf(_instance("a", "2.2.2.2"), _instance("b", "2.2.2.2"))
    with pytest.raises(ValueError, match="^ambiguous OSPF neighbor 2.2.2.2 on ethernet-1/1.0"):
        normalize_srlinux("srl1", "ospf", [versions, twice])


def test_an_ospf_instance_that_gave_no_version_is_refused():
    """Made up: nothing says whether its neighbors are OSPFv2."""
    neighbors = _ospf(_instance("other", "2.2.2.2"))
    with pytest.raises(ValueError, match="^OSPF instance other in network instance default gave no version$"):
        normalize_srlinux("srl1", "ospf", [_ospf(_runs("main")), neighbors])


def test_bgp_peers_are_kept_apart_by_network_instance():
    """Made up: one address in two network instances, and one that runs BGP with no peer."""
    listed = [{"name": name, "protocols": {"bgp": {"oper-state": "up"}}} for name in ("default", "red", "x")]
    peers = [
        {"name": name, "protocols": {"bgp": {"neighbor": [{"peer-address": "192.0.2.1", "peer-as": number}]}}}
        for name, number in (("default", 65001), ("red", 65002))
    ]
    section = normalize_srlinux("srl1", "bgp", [{"network-instance": listed}, {"network-instance": peers}])[
        "srl1"
    ]
    assert section == {
        "vrfs": {
            "default": {"neighbors": {"192.0.2.1": {"state": None, "remote_as": 65001}}},
            "red": {"neighbors": {"192.0.2.1": {"state": None, "remote_as": 65002}}},
            "x": {"neighbors": {}},
        }
    }


def _route(prefix, kind="local", active=True):
    return {"ipv4-prefix": prefix, "route-type": f"srl_nokia-common:{kind}", "active": active}


def _table(*routes, vrf="default"):
    return _vrf(vrf, **{"route-table": {"srl_nokia-ip-route-tables:ipv4-unicast": {"route": list(routes)}}})


def test_a_route_type_with_no_equal_word_keeps_sr_linuxs_own():
    """Made up. `static` is the same word in both, and the lab had no static route."""
    kinds = ("static", "isis", "linux", "host", "a-new-one")
    table = _table(*(_route(f"192.0.2.{index}/32", kind) for index, kind in enumerate(kinds)))
    routes = normalize_srlinux("srl1", "routing", [_vrf(), table])["srl1"]["vrfs"]["default"]["routes"]
    assert [record["protocol"] for record in routes.values()] == list(kinds)


def test_two_active_routes_for_one_prefix_are_refused_and_an_inactive_one_is_not_counted():
    """Made up."""
    spare = _table(_route("192.0.2.0/24"), _route("192.0.2.0/24", "linux", active=False))
    routes = normalize_srlinux("srl1", "routing", [_vrf(), spare])["srl1"]["vrfs"]["default"]["routes"]
    assert routes == {"192.0.2.0/24": {"protocol": "connected"}}
    both = _table(_route("192.0.2.0/24"), _route("192.0.2.0/24", "bgp"))
    with pytest.raises(ValueError, match="^ambiguous duplicate route 192.0.2.0/24$"):
        normalize_srlinux("srl1", "routing", [_vrf(), both])


def test_a_subinterfaces_own_counter_is_never_read():
    """Made up. The model gives a subinterface an `in-error-packets` on some hardware, and there
    it counts IP errors, which is not what in_errors means."""
    sub = {"name": "ethernet-1/1.0", "oper-state": "up", "statistics": {"in-error-packets": "7"}}
    state = {"oper_status": "up", "enabled": None}  # neither record gives an admin-state
    port = {
        "name": "ethernet-1/1",
        "oper-state": "up",
        "statistics": {"in-error-packets": "3"},
        "ethernet": {"statistics": {"in-crc-error-frames": "2"}},
        "subinterface": [sub],
    }
    section = normalize_srlinux("srl1", "interface", [{"srl_nokia-interfaces:interface": [port]}])
    assert section["srl1"]["interfaces"] == {
        "ethernet-1/1": {**state, "in_errors": 3, "crc": 2},
        "ethernet-1/1.0": {**state, "in_errors": None, "crc": None},
    }


@pytest.mark.parametrize(
    ("port", "sub", "enabled"),
    [
        ("enable", "enable", (True, True)),
        ("enable", "disable", (True, False)),
        ("disable", "disable", (False, False)),
        ("disable", "enable", (False, None)),
        (None, "enable", (None, None)),
        (None, "disable", (None, False)),
        ("enable", None, (True, None)),
        ("disable", None, (False, None)),
    ],
)
def test_a_subinterfaces_admin_state_is_known_when_it_is_disabled_or_its_port_is_not(port, sub, enabled):
    """Made-up answers. Two development containers gave the first four pairs of words on
    2026-12-22. An answer without the word was not seen."""

    def record(name, word, **rest):
        return {"name": name, "oper-state": "down", **({"admin-state": word} if word else {}), **rest}

    listed = record("ethernet-1/1", port, subinterface=[record("ethernet-1/1.0", sub)])
    records = normalize_srlinux("srl1", "interface", [{"interface": [listed]}])["srl1"]["interfaces"]
    assert (records["ethernet-1/1"]["enabled"], records["ethernet-1/1.0"]["enabled"]) == enabled


@pytest.mark.parametrize("word", ["up", "Enable", "", True, 1, {}, ["enable"]])
@pytest.mark.parametrize("where", ["port", "subinterface"])
def test_an_admin_state_that_is_neither_word_is_refused(where, word):
    """Made up. Nokia's model gives `enable` and `disable` only. A third read as null would hide
    that ncv does not know the answer's form."""
    sub = {"name": "e.0", "admin-state": word if where == "subinterface" else "enable"}
    port = {"name": "e", "admin-state": word if where == "port" else "enable", "subinterface": [sub]}
    with pytest.raises(ValueError) as raised:
        normalize_srlinux("srl1", "interface", [{"interface": [port]}])
    said = "unsupported SR Linux data: an admin-state is neither enable nor disable"
    assert str(raised.value) == said


UNSUPPORTED = [
    pytest.param("interface", [[]], "an answer or a record is not an object", id="answer is a list"),
    pytest.param("interface", [{"interface": {}}], "interface is not a list", id="list is an object"),
    pytest.param("interface", [{"interface": ["x"]}], "a record of interface is not an object", id="row"),
    pytest.param("interface", [{"interface": [{"oper-state": "up"}]}], "a record has no name", id="no name"),
    pytest.param("interface", [{"interface": [{"name": 5}]}], "a record has no name", id="name not text"),
    pytest.param(
        "interface",
        [{"interface": [{"name": "e", "statistics": "x"}]}],
        "statistics is not an object",
        id="statistics",
    ),
    pytest.param(
        "interface",
        [{"interface": [{"name": "e", "srl_nokia-a:mtu": 1, "srl_nokia-b:mtu": 2}]}],
        "two models give one object the name mtu",
        id="one name from two models",
    ),
    pytest.param("ospf", [_ospf({"version": "ospf-v2"}), {}], "a record has no name", id="ospf instance"),
    pytest.param(
        "bgp",
        [_vrf(), _vrf(protocols={"bgp": {"neighbor": [{"peer-as": 1}]}})],
        "a record has no peer-address",
        id="bgp peer",
    ),
    pytest.param(
        "routing", [_vrf(), _table({"active": True})], "a record has no ipv4-prefix", id="route prefix"
    ),
]


@pytest.mark.parametrize(("feature", "result", "said"), UNSUPPORTED)
def test_a_shape_the_mapping_does_not_know_is_refused_in_plain_words(feature, result, said):
    """Made up, each one. The message names the field, where a bare KeyError would not."""
    with pytest.raises(ValueError) as raised:
        normalize_srlinux("srl1", feature, result)
    assert str(raised.value) == f"unsupported SR Linux data: {said}"


@pytest.mark.parametrize(
    ("feature", "second"),
    [("bgp", _vrf("other", protocols={"bgp": {"neighbor": []}})), ("routing", _table(vrf="other"))],
)
def test_a_network_instance_only_the_second_result_holds_is_refused(feature, second):
    """Made up."""
    with pytest.raises(ValueError, match="^network instance other is in the second result and not in the"):
        normalize_srlinux("srl1", feature, [_vrf(), second])


@pytest.mark.parametrize("value", ["-1", "many", 1.5, True])
def test_a_counter_that_is_no_count_is_refused_by_the_schema(value):
    """Made up."""
    port = {"name": "ethernet-1/1", "statistics": {"in-error-packets": value}}
    with pytest.raises(ValueError, match="ethernet-1/1.in_errors: expected a non-negative integer or null"):
        normalize_srlinux("srl1", "interface", [{"interface": [port]}])
