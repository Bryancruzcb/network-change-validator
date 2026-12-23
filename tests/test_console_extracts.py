"""The published console extracts: all of the 2026-12-19 session's
(`fixtures/lab-2026-12-19/console-extracts`) and three of the 2026-12-22 session's
(`fixtures/lab-2026-12-22/console-extracts`). Which files are published and unchanged, that no secret
is in them, and what the notes say they show. For 2026-12-19, which step made each connect is read
from the table in SOURCE.md, and each row's name is held to what its files show, so the table is
tested too. The 2026-12-22 tests are at the end."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from itertools import pairwise

import pytest
from test_lab_scripts import _load_script
from test_labctl_commands import refused_transcript

LAB = ("fixtures", "lab-2026-12-19")
OPERATING_MODE = "show version | include operating mode"
INSTALL_SUMMARY = "show install summary"
MASKED = "Password: <hidden>"
# The one connect of the three failed starts that passed: R1 was already in enable mode.
PASSED = "failed-start-R1-cli-20261219T184814940.txt"
# What `LC_ALL=C sha256sum *.txt | sha256sum` prints in the folder on Linux, first computed on the files
# as they were on the collector. Every line was read before publishing; this holds what was read.
CHECKSUM = "6faf628f5d9a272162e3959e17c76c686b9a093d75d9888f6f5f3ca9f8e95095"
# The three lines the script put at the top of each file, by the file's kind.
SESSION_HEADER = (
    "# Extract of a Unicon console transcript: the connect, Unicon's own marker lines, and the two\n"
    "# connect-time commands. Device output of the capture's commands is left out, and password\n"
    "# prompts are masked.\n"
)
FAILED_START_HEADER = (
    "# Extract of a Unicon console transcript from a start that stopped at the probe: the connect and\n"
    "# Unicon's own marker lines. Device output of the probe's commands is left out, and password\n"
    "# prompts are masked.\n"
)
POLL = ["show ip ospf neighbor", "show bgp ipv4 unicast summary"]
LINK = ["show ip interface brief"] * 2
CAPTURE = ["show ip ospf", "show running-config"]
# The rows of the table in SOURCE.md, in the order the session ran the steps. For each: the
# configuration lines its extracts show, then the first and the last command Unicon ran after the
# two connect-time ones. `{n}` is the router's number.
STEP_SENT = {
    "failed start 1, 18:16": ([], []),
    "failed start 2, 18:30": ([], []),
    "failed start 3, 18:48": ([], []),
    "labctl.py probe": ([], ["show ip interface brief", "show version | include Version"]),
    "labctl.py reset": ([], ["show running-config"] * 2),
    "labctl.py setup-ospf": (["router ospf 1", "router-id {n}.{n}.{n}.{n}"], []),
    "labctl.py setup-bgp": (["router bgp 6500{n}", "bgp router-id {n}.{n}.{n}.{n}"], []),
    "labctl.py setup-r3-link": (["interface Ethernet0/3", "ip address 10.1.3.1 255.255.255.0"], LINK),
    "labctl.py wait-r3-up, before pre": ([], POLL),
    "ncv pre": ([], CAPTURE),
    "labctl.py r3-shut": (["interface Ethernet0/3", "shutdown"], LINK),
    "labctl.py wait-r3-down": ([], POLL),
    "ncv post": ([], CAPTURE),
    "labctl.py r3-noshut": (["interface Ethernet0/3", "no shutdown"], LINK),
    "labctl.py wait-r3-up, after the undo": ([], POLL),
    "ncv restored": ([], CAPTURE),
}


@pytest.fixture(scope="module")
def extracts(pytestconfig):
    """{file name: text}, with the bytes of the file decoded and no line ending translated. The
    names are in the order of their characters, `R` before `f`, whatever the platform: sorted as
    paths, Windows would put `failed-start-` first."""
    folder = pytestconfig.rootpath.joinpath(*LAB, "console-extracts")
    names = sorted(path.name for path in folder.iterdir())
    return {name: folder.joinpath(name).read_bytes().decode("ascii") for name in names}


@pytest.fixture(scope="module")
def steps(pytestconfig):
    """{step: [file name, ...]} as the table in SOURCE.md lists them, in time order."""
    note = pytestconfig.rootpath.joinpath(*LAB, "SOURCE.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| ([^|`]+) \| (`[^|]+`) \|$", note, re.MULTILINE)
    return {step: re.findall(r"`([^`]+\.txt)`", files) for step, files in rows}


def _files(steps, kind):
    return [name for step, names in steps.items() if step.startswith(kind) for name in names]


def _commands(text):
    """[(time, command), ...]: every command Unicon says it ran."""
    ran = re.findall(r"^(\S+ \S+): %UNICON-INFO: .* executing command '(.*)' \+\+\+$", text, re.MULTILINE)
    return [(datetime.strptime(when, "%Y-%m-%d %H:%M:%S,%f"), command) for when, command in ran]


def _sent(text):
    """What an extract shows of its step: the configuration lines kept in it, then the first and the
    last command Unicon ran after the two connect-time ones (the same command twice if it ran one)."""
    config = re.findall(r"^R\d\(config[^)]*\)#(.+)$", text, re.MULTILINE)
    ran = [command for _, command in _commands(text) if command not in (OPERATING_MODE, INSTALL_SUMMARY)]
    return config, ran[:1] + ran[-1:]


def _stamp(name):
    """`20261219T185211618`: when Unicon opened the transcript, as the file's name gives it."""
    return name.removesuffix(".txt")[-18:]


def _sha256(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _first_prompt(text):
    return text.split("Escape character is '^]'.\n", 1)[1].split("\n", 1)[0]


def test_source_md_lists_every_published_extract_once(extracts, steps):
    listed = [name for names in steps.values() for name in names]
    assert sorted(listed) == sorted(extracts)
    assert (len(_files(steps, "failed start")), len(_files(steps, "labctl.py"))) == (6, 14)
    assert (len(_files(steps, "ncv")), len(listed)) == (9, 29)


def test_the_table_names_each_step_by_what_its_connects_sent_and_in_the_order_they_ran(extracts, steps):
    """A row's name is held to its files, so two rows cannot swap names or files unseen. The third
    failed start's R1 passed and ran the probe's commands. A poll's extract keeps the first row of
    R1's OSPF neighbors: it is R3's in both polls that waited for R3, and not after the shutdown."""
    assert list(steps) == list(STEP_SENT)
    listed = [name for names in steps.values() for name in names]
    assert listed == sorted(listed, key=_stamp)
    for step, names in steps.items():
        for name in names:
            config, ran = STEP_SENT["labctl.py probe" if name == PASSED else step]
            number = name.removeprefix("failed-start-")[1]
            assert _sent(extracts[name]) == ([line.format(n=number) for line in config], ran), name
            if step.startswith("failed start"):
                assert step[-5:].replace(":", "") == _stamp(name)[9:13], name
            if ran == POLL:
                assert ("\n3.3.3.3 " in extracts[name]) == step.startswith("labctl.py wait-r3-up"), name


def test_each_extract_names_its_own_transcript_and_router(extracts):
    """SOURCE.md says each file was made from the transcript of the same name."""
    for name, text in extracts.items():
        stem = name.removeprefix("failed-start-").removesuffix(".txt")
        assert re.findall(r"\+\+\+ (R\d) logfile (\S+) \+\+\+", text) == [(stem[:2], f"/tmp/{stem}.log")]


def test_the_extracts_keep_their_bytes_on_every_checkout(extracts):
    """They were written with `\\n` line endings and no blank line. Git would write `\\r\\n` on a
    Windows checkout; `.gitattributes` stops it, and CI's Windows job runs this test."""
    for name, text in extracts.items():
        assert "\r" not in text, name
        assert text.endswith("\n") and "\n\n" not in text, name
    texts = extracts.values()
    # Files, lines, and bytes. SOURCE.md gives the first two.
    assert (len(texts), sum(text.count("\n") for text in texts), sum(map(len, texts))) == (29, 1392, 102007)
    # A change that keeps every length, such as one digit of a time, shows here only.
    assert _sha256("".join(f"{_sha256(text)}  {name}\n" for name, text in extracts.items())) == CHECKSUM


def test_no_extract_holds_a_password_or_anything_the_sanitizer_would_remove(root, extracts):
    """Every password prompt is masked, and what follows a prompt is another prompt or a line of
    Unicon's, so nothing typed at a prompt is on a line of its own."""
    sanitize = _load_script(root, "sanitize_capture.py").sanitize
    prompt = re.compile(r"(developer@10\.10\.20\.161's password|Password): <hidden>")
    after = re.compile(r"Password: <hidden>|R[123][>#]|\d{4}-\d\d-\d\d \S+: %UNICON-.*|")
    for name, text in extracts.items():
        assert sanitize(text) == (text, 0, 0), name
        header = FAILED_START_HEADER if name.startswith("failed-start-") else SESSION_HEADER
        assert text.startswith(header), name
        lines = text.split("\n")
        for line, following in pairwise(lines[3:]):
            if "password" in line.lower():
                assert prompt.fullmatch(line), name
                assert after.fullmatch(following), name


def test_ncvs_nine_connects_skipped_the_controller_mode_step_and_labctls_did_not(extracts, steps):
    for name in _files(steps, "ncv"):
        assert OPERATING_MODE not in extracts[name], name
        assert "show bgp all neighbors" in [command for _, command in _commands(extracts[name])], name
    for name in _files(steps, "labctl.py"):
        assert [command for _, command in _commands(extracts[name])][0] == OPERATING_MODE, name


def test_each_ncv_connect_typed_enable_twice_and_show_install_summary_first(extracts, steps):
    """And no console was at a prompt the connect guard refuses, nor asked for a password."""
    names = _files(steps, "ncv")
    assert [name[:2] for name in names] == ["R1", "R2", "R3"] * 3
    for name in names:
        text = extracts[name]
        assert text.split("\n").count("enable") == 2, name
        assert [command for _, command in _commands(text)][:2] == ["show install summary", "show ip ospf"]
        if name.startswith("R3"):
            assert "\nIMG   C    17.15.01a.0.193\n" in text
        else:
            assert "\n% Invalid input detected at '^' marker.\n" in text
            assert "%UNICON-ERROR: Could not learn the os version\n" in text
    first_prompts = [_first_prompt(extracts[name]) for name in names]
    assert first_prompts == ["R1#", "R2#", "R3>", "R1#", "R2#", "R3#", "R1#", "R2#", "R3#"]
    assert not any(MASKED in extracts[name] for name in names)


def test_each_console_showed_one_prompt_after_the_escape_line_and_unicon_went_on_in_3_seconds(extracts):
    """docs/LIVE.md reads from this that the consoles were most likely silent until Unicon pressed
    return, as a stand-in is that prints nothing before one."""
    connect = re.compile(
        r"^(\S+ \S+): %UNICON-INFO: connection to (R\d)\n"
        r"Connecting to console for \2\nConnected to CML terminalserver\.\n"
        r"Escape character is '\^\]'\.\n\2[>#]\n"
        r"(\S+ \S+): %UNICON-INFO: ",
        re.MULTILINE,
    )
    for name, text in extracts.items():
        ((start, _, went_on),) = connect.findall(text)
        started, ended = (datetime.strptime(when, "%Y-%m-%d %H:%M:%S,%f") for when in (start, went_on))
        assert 2.9 < (ended - started).total_seconds() < 3.1, name


def test_21_of_the_sessions_23_connects_found_enable_mode_and_one_was_asked(extracts, steps):
    session = _files(steps, "labctl.py") + _files(steps, "ncv")
    user_mode = [name for name in session if _first_prompt(extracts[name]).endswith(">")]
    assert (len(session), user_mode) == (
        23,
        ["R2-cli-20261219T185230136.txt", "R3-cli-20261219T185853630.txt"],
    )
    assert {name: extracts[name].count(MASKED) for name in session if MASKED in extracts[name]} == {
        "R2-cli-20261219T185230136.txt": 1
    }


def test_the_five_refused_connects_are_the_ones_labctl_reads_as_a_refused_password(root, extracts, steps):
    """The third start's R1 was already in enable mode and passed; the other five end at the third
    password prompt."""
    enable_refused = _load_script(root, "labctl.py").enable_refused
    failed = _files(steps, "failed start")
    assert [name for name in extracts if enable_refused(extracts[name])] == sorted(set(failed) - {PASSED})
    for name in failed:
        if name == PASSED:
            assert _first_prompt(extracts[name]) == "R1#" and MASKED not in extracts[name]
        else:
            assert _first_prompt(extracts[name]).endswith(">")
            assert extracts[name].endswith(f"\nenable\n{(MASKED + chr(10)) * 3}")


def test_the_refusal_written_into_the_labctl_tests_is_r1s_first_refused_connect(extracts):
    """tests/test_labctl_commands.py says its `refused_transcript` holds the lines, times, and path
    of R1's 18:16 connect, without the line that names the ssh command. The extract also has the
    three header lines and the masks."""
    kept = extracts["failed-start-R1-cli-20261219T181613419.txt"].removeprefix(FAILED_START_HEADER)
    real = [line for line in kept.split("\n") if "+++ connection to spawn: ssh " not in line]
    assert len(real) == len(kept.split("\n")) - 1
    written = refused_transcript("R1").split("\n")
    assert real == [re.sub(r"(assword[^:]*:).*", r"\1 <hidden>", line) for line in written]


def test_ncv_read_r1_about_a_minute_after_the_shutdown_and_r3_about_two(extracts, steps):
    (shut,) = _files(steps, "labctl.py r3-shut")
    before, after = extracts[shut].split("(config-if)#shutdown\n")
    when = datetime.strptime(re.findall(r"^(\S+ \S+): %UNICON", before, re.M)[-1], "%Y-%m-%d %H:%M:%S,%f")
    assert (_commands(after)[0][0] - when).total_seconds() < 2
    read = {}
    for name in _files(steps, "ncv post"):
        times = {command: time for time, command in _commands(extracts[name])}
        read[name[:2]] = [
            round((times[command] - when).total_seconds())
            for command in ("show ip ospf neighbor detail", "show bgp all neighbors")
        ]
    assert (read["R1"], read["R3"]) == ([55, 59], [129, 132])


# Three extracts of the 2026-12-22 session, as scripts/lab/keep_transcripts.py wrote them. The session
# kept 55. These are the ones the notes rest a claim on.
LAB_1222 = ("fixtures", "lab-2026-12-22")
RETRY = "R2-cli-20261222T233229373.txt"
CONSOLE = "R3-cli-20261222T232554117.txt"
SSH = "R3-cli-20261222T232628891.txt"
CHECKSUM_1222 = "7b6786e0053422fcf016b621eb8d1e7e66497efcbd6fd1f4a71c5775966fd804"


@pytest.fixture(scope="module")
def kept(pytestconfig):
    folder = pytestconfig.rootpath.joinpath(*LAB_1222, "console-extracts")
    names = sorted(path.name for path in folder.iterdir())
    return {name: folder.joinpath(name).read_bytes().decode("ascii") for name in names}


def test_the_2026_12_22_extracts_are_the_three_that_were_read_and_keep_their_bytes(kept):
    assert list(kept) == [RETRY, CONSOLE, SSH]
    texts = kept.values()
    assert all("\r" not in text and text.endswith("\n") and "\n\n" not in text for text in texts)
    assert (sum(text.count("\n") for text in texts), sum(map(len, texts))) == (326, 21287)
    assert _sha256("".join(f"{_sha256(text)}  {name}\n" for name, text in kept.items())) == CHECKSUM_1222


def test_the_2026_12_22_extracts_hold_no_login_value_and_nothing_the_sanitizer_would_remove(root, kept):
    """Every password prompt is masked. What follows one is another prompt, a refusal, or a line of
    Unicon's. R3's user, admin, is a name the scripts give it and no login that was typed."""
    header = _load_script(root, "keep_transcripts.py").HEADER
    sanitize = _load_script(root, "sanitize_capture.py").sanitize
    prompt = re.compile(
        r"(<hidden>@10\.10\.20\.161's password|\(admin@10\.10\.20\.190\) Password|Password): <hidden>"
    )
    after = re.compile(
        r"Password: <hidden>|<hidden>@10\.10\.20\.161's password: <hidden>|R[23]#|\S+ \S+: %UNICON-.*"
    )
    for name, text in kept.items():
        assert text.startswith(header) and sanitize(text) == (text, 0, 0), name
        for line, following in pairwise(text.removeprefix(header).split("\n")):
            if "password:" in line.lower():
                assert prompt.fullmatch(line) and after.fullmatch(following), (name, following)


def _connects(text):
    """The text of each connect in an extract, from the line that names its ssh command."""
    return re.split(r"^(?=.*connection to spawn: )", text, flags=re.MULTILINE)[1:]


def _when(line):
    return datetime.strptime(line[:23], "%Y-%m-%d %H:%M:%S,%f")


def test_a_try_0_or_20_s_after_a_refusal_met_the_open_prompt_and_the_next_connect_did_not(root, kept):
    """enable-retry's six connects to R2, all in one transcript. The first try 0 s and 20 s after a
    refusal met `% Bad passwords` and then the user prompt. Most likely Unicon's Return on opening was
    the third wrong answer; the extract shows no keystroke. The next connect, about 3 s later, and the
    one 40 s after the third refusal found the plain user prompt, and their `enable` was accepted."""
    asking = _load_script(root, "labctl.py").console_was_asking
    connects = _connects(kept[RETRY])
    assert [asking(text) for text in connects] == [False, True, False, True, False, False]
    shown = [text.split("Escape character is '^]'.\n", 1)[1].split("\n") for text in connects]
    assert [lines[0] for lines in shown] == ["R2#", "% Bad passwords", "R2>", "% Bad passwords", "R2>", "R2>"]
    assert [lines[1] for lines in (shown[1], shown[3])] == ["R2>", "R2>"]
    assert ["\nenable\nPassword: <hidden>\nR2#\n" in text for text in connects] == [
        True,
        False,
        True,
        False,
        True,
        True,
    ]
    # each round sends `disable`, `enable`, and two made-up answers, and leaves the third prompt open
    refusals = kept[RETRY].count("disable\nR2>\nenable\n" + "Password: <hidden>\n" * 3)
    assert refusals == 3
    opened = [_when(text) for text in connects]
    disabled = [
        _when(text[text.rindex("\n", 0, text.rindex(": disable +++")) + 1 :])
        for text in (connects[0], connects[2], connects[4])
    ]
    waits = [
        round((opened[after] - sent).total_seconds()) for sent, after in zip(disabled, (1, 3, 5), strict=True)
    ]
    assert waits == [1, 21, 41]
    assert [round((opened[n + 1] - opened[n]).total_seconds()) for n in (1, 3)] == [3, 3]


def test_ncv_read_r3_over_ssh_with_the_commands_it_sent_over_the_console(kept):
    """One connect each. The SSH one logged in as the user the day-0 configuration made and found the
    enable prompt, so `enable` asked for no password. Both sent the same commands in the same order."""
    (console,), (ssh,) = _connects(kept[CONSOLE]), _connects(kept[SSH])
    assert (
        'ssh -tt -o StrictHostKeyChecking=accept-new <hidden>@10.10.20.161 "open /default-lab/R3/0"'
        in console
    )
    assert "ssh -l admin 10.10.20.190 -p 22 " in ssh and "10.10.20.161" not in kept[SSH]
    assert "\n(admin@10.10.20.190) Password: <hidden>\nR3#\n" in ssh
    assert "\nPassword: " not in console + ssh
    commands = [command for _, command in _commands(ssh)]
    assert commands == [command for _, command in _commands(console)]
    assert (len(commands), commands[0], commands[-1]) == (46, "show install summary", "show running-config")
    assert OPERATING_MODE not in commands
