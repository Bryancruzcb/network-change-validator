"""scripts/lab/keep_transcripts.py, on made-up transcripts in the form of the real ones.

Every login value here is made up, and so is the lab's address, which is in 192.0.2.0/24. The
form follows the masked extracts of the 2026-12-19 session. tests/test_labctl_unicon.py runs the
tool on a transcript Unicon wrote itself, behind a made-up ssh.
"""

from __future__ import annotations

import pytest
from test_lab_scripts import _load_script
from test_labctl_commands import MOCK_REFUSAL, TYPED

BEGAN = "20261222T193755"
ADDRESS = "192.0.2.161"
LOGINS = {
    "NCV_CML_USER": "madeupuser",
    "NCV_CML_PASS": "made-up-cml-value",
    "NCV_LAB_PASS": "made-up-lab-value",
}
HEADER = """\
# Extract of a Unicon console transcript: the connect, Unicon's own marker lines, and the two
# connect-time commands. Device output of other commands is left out. Login values, and
# whatever follows a password prompt, are masked.
"""


def _stamp(second, level="INFO"):
    return f"2026-12-22 19:38:{second:02d},100: %UNICON-{level}: "


def _via(second, action):
    return f"{_stamp(second)}+++ R2 with via 'cli': {action} +++\n"


def _spawn(command=f'ssh -tt madeupuser@{ADDRESS} "open /default-lab/R2/0"'):
    return f"{_stamp(1)}+++ connection to spawn: {command}, id: 1386 +++\n"


CONNECT = (
    f"\n{_stamp(1)}+++ R2 logfile /tmp/R2-cli-20261222T193801100.log +++\n\n"
    f"{_stamp(1)}+++ Unicon plugin iosxe (unicon.plugins.iosxe) +++\n"
    f"madeupuser@{ADDRESS}'s password: \r\n"
    f"{_spawn()}\n"
    f"{_stamp(1)}connection to R2\n"
    "Connecting to console for R2\r\n"
    "Connected to CML terminalserver.\r\n"
    "Escape character is '^]'.\r\n\r\n\r\n"
    "R2>\r\n"
)
RAW = (
    CONNECT + _via(3, "enable") + "\x1b[6nenable\r\nPassword: \r\nR2#\r\n"
    f"{_stamp(3)}Learned hostname(s): 'R2'.\n"
    + _via(3, "executing command 'show version | include operating mode'")
    + "show version | include operating mode\r\nR2#\r\n"
    + _via(4, "executing command 'show running-config'")
    + "show running-config\r\nhostname R2\r\nenable secret 9 $9$kept-out\r\nR2#\r\n"
    + _via(5, "configure")
    + "R2(config)#ip vrf KEPT-OUT\r\nR2(config)#end\r\nR2#\r\n"
    + _via(6, "disable")
    + "disable\r\nR2>\r\n"
    + _via(6, "enable")
    + "enable\r\nPassword: \r\nPassword: \r\nPassword: \r\n% Bad secrets\r\n\r\nR2>\r\n"
)
EXTRACT = f"""\
{_stamp(1)}+++ R2 logfile /tmp/R2-cli-20261222T193801100.log +++
{_stamp(1)}+++ Unicon plugin iosxe (unicon.plugins.iosxe) +++
<hidden>@{ADDRESS}'s password: <hidden>
{_stamp(1)}+++ connection to spawn: ssh -tt <hidden>@{ADDRESS} "open /default-lab/R2/0", id: 1386 +++
{_stamp(1)}connection to R2
Connecting to console for R2
Connected to CML terminalserver.
Escape character is '^]'.
R2>
{_stamp(3)}+++ R2 with via 'cli': enable +++
enable
Password: <hidden>
R2#
{_stamp(3)}Learned hostname(s): 'R2'.
{_stamp(3)}+++ R2 with via 'cli': executing command 'show version | include operating mode' +++
show version | include operating mode
R2#
{_stamp(4)}+++ R2 with via 'cli': executing command 'show running-config' +++
{_stamp(5)}+++ R2 with via 'cli': configure +++
{_stamp(6)}+++ R2 with via 'cli': disable +++
disable
R2>
{_stamp(6)}+++ R2 with via 'cli': enable +++
enable
Password: <hidden>
Password: <hidden>
Password: <hidden>
% Bad secrets
R2>
"""


@pytest.fixture
def tool(root):
    return _load_script(root, "keep_transcripts.py")


@pytest.fixture
def keep(tool, tmp_path, monkeypatch, capsys):
    """keep({name: text}, ...) -> (exit, the line printed, {name: text} of the files kept). It also
    checks that the transcripts are left as they were."""

    def run(transcripts, logins=LOGINS, testbed=f"command: ssh -tt madeupuser@{ADDRESS}"):
        for name in tool.LOGINS:
            monkeypatch.delenv(name, raising=False)
        for name, value in logins.items():
            monkeypatch.setenv(name, value)
        folder, out = tmp_path / "tmp", tmp_path / "output" / "session-t-unicon"
        folder.mkdir(exist_ok=True)
        for name, text in transcripts.items():
            (folder / name).write_bytes(text.encode())
        args = [str(tmp_path / "no-such-testbed.yaml")]
        if testbed is not None:
            (tmp_path / "lab.yaml").write_text(testbed, encoding="utf-8")
            args.append(str(tmp_path / "lab.yaml"))
        code = tool.main(["keep_transcripts.py", BEGAN, str(out), str(folder), *args])
        after = {path.name: path.read_bytes() for path in folder.iterdir() if path.is_file()}
        assert after == {name: text.encode() for name, text in transcripts.items()}
        said = capsys.readouterr()
        assert said.err == ""
        kept = {path.name: path.read_text(encoding="utf-8") for path in out.iterdir()} if out.exists() else {}
        return code, said.out.replace(str(out), "OUT"), kept

    return run


NAME = "R2-cli-20261222T193801100"


def test_a_transcript_keeps_the_connect_the_markers_and_the_refusal_and_nothing_else(keep):
    assert keep({f"{NAME}.log": RAW}) == (
        0,
        "kept 1 masked console transcript in OUT\n",
        {f"{NAME}.txt": HEADER + EXTRACT},
    )


def test_the_extract_leaves_out_what_a_capture_and_a_configuration_printed(tool):
    text = "\n".join(tool.extract(RAW))
    assert "show running-config" in text and "configure" in text  # the marker lines stay
    for line in ("hostname R2", "enable secret", "KEPT-OUT", "R2(config)#"):
        assert line not in text


@pytest.mark.parametrize("prompt", ["madeupuser@192.0.2.161's password:", "Password:", "Enable password:"])
@pytest.mark.parametrize("typed", ["", " ", " typed-by-hand"])
def test_a_password_prompt_reads_the_same_whether_or_not_anything_was_typed(tool, prompt, typed):
    assert tool.extract(f"{prompt}{typed}\n") == [f"{prompt} <hidden>"]


def test_what_a_device_echoes_after_a_password_prompt_is_hidden_without_knowing_it(tool):
    """Unicon's mock device prints the typed password back. No login value is given here."""
    text = "\n".join(tool.extract(MOCK_REFUSAL))
    assert text.count("Password: <hidden>") == 3
    for typed in TYPED:
        assert typed not in text


def test_every_line_after_a_password_prompt_is_hidden_until_a_known_one(tool):
    text = "Password: \nechoed\nsecond\n% Bad secrets\nR2>\nPassword: \nechoedPassword: \nR2#\nshown\n"
    assert tool.extract(text) == [
        "Password: <hidden>",
        "<hidden>",
        "<hidden>",
        "% Bad secrets",
        "R2>",
        "Password: <hidden>",
        "<hidden> Password: <hidden>",
        "R2#",
        "shown",
    ]


@pytest.mark.parametrize(
    "marker",
    [
        "+++ R2 with via 'cli' and alias 'other': executing command 'show running-config' +++",
        "+++ R2(alias=R2) with via 'cli': executing command 'show running-config' +++",
        "+++ R2 with alias 'other': configure +++",
        "+++ R2: executing command 'show running-config' +++",
        "+++  with via 'cli': ping +++",
        "+++ R2 with via 'cli': executing command 'show connection to nowhere' +++",
    ],
)
def test_a_service_marker_in_any_of_unicons_forms_closes_the_section(tool, marker):
    """Unicon 26.8 writes this line with a via, with an alias, with both, or with neither, and
    with no host name before one is learned. The lab's transcripts hold the first form only, so
    the others are made up from Unicon's code. A form this did not know would leave the section
    open, and what a capture's command printed would be kept."""
    printed = "username someone password 0 kept-out\r\nR2(config)#kept-out too\r\nR2#\r\n"
    lines = tool.extract(CONNECT + f"{_stamp(4)}{marker}\n" + printed)
    assert lines[-1] == f"{_stamp(4)}{marker}"
    assert "kept-out" not in "\n".join(lines)


@pytest.mark.parametrize(
    "marker", ["+++ R2 with via 'cli' and alias 'other': enable +++", "+++ R2: disable +++"]
)
def test_enable_and_disable_open_the_section_in_every_form_of_the_marker(tool, marker):
    raw = _via(4, "configure") + "R2(config)#end\r\n" + f"{_stamp(5)}{marker}\n" + "typed\r\nR2#\r\n"
    assert tool.extract(raw)[1:] == [f"{_stamp(5)}{marker}", "typed", "R2#"]


# Unicon's own report of an `expect` that timed out, as Unicon 26.8 wrote it behind a made-up
# console when enable-retry's made-up answer was taken. Its lines are no marker lines, and
# `Command sent` quotes the last text Unicon sent, here an answer at a password prompt.
TIMEOUT = (
    _via(6, "disable") + "disable\r\nR2>\r\nenable\r\nPassword: \r\nPassword: \r\nR2#\r\n"
    f"{_stamp(16, 'ERROR')}Timeout occurred : Timeout value : 10\n"
    " Target: R2\n"
    " Command sent: typed-at-the-prompt\r\n"
    " Pattern: ['Password: ?']\n"
    " Got: '\\r\\nR2# what the console showed'\n"
    f"madeupuser@{ADDRESS}'s password: \r\n" + _spawn()
)


def test_unicons_timeout_report_never_shows_what_was_sent_or_what_the_console_showed(tool):
    """No login value is given: the text typed at the prompt is hidden without knowing it. The
    report's `Pattern` line holds the word password and is no prompt, so what follows it is not
    hidden as an answer would be."""
    assert tool.extract(TIMEOUT)[6:] == [
        "R2#",
        f"{_stamp(16, 'ERROR')}Timeout occurred : Timeout value : 10",
        " Target: R2",
        f" Command sent: {tool.HIDDEN}",
        " Pattern: ['Password: ?']",
        f" Got: {tool.HIDDEN}",
        f"madeupuser@{ADDRESS}'s password: {tool.HIDDEN}",
        _spawn().rstrip("\n"),
    ]


def test_a_timeout_report_that_ends_early_hides_every_line_up_to_the_next_marker(tool):
    """A command that held a line break puts lines of its own into the report."""
    raw = (
        f"{_stamp(16, 'ERROR')}Timeout occurred : Timeout value : 10\n"
        " Target: R2\n Command sent: first-line\nsecond-line\nthird-line\n"
        + _via(17, "enable")
        + "enable\nR2#\n"
    )
    assert tool.extract(raw)[1:] == [
        " Target: R2",
        f" Command sent: {tool.HIDDEN}",
        tool.HIDDEN,
        tool.HIDDEN,
        _via(17, "enable").rstrip("\n"),
        "enable",
        "R2#",
    ]


def test_a_timeout_report_in_a_section_that_is_left_out_is_left_out_too(tool):
    raw = (
        _via(4, "executing command 'show running-config'")
        + f"{_stamp(16, 'ERROR')}Timeout occurred : Timeout value : 60\n"
        " Target: R2\n Command sent: show running-config\r\n Pattern: ['R2#']\n"
        " Got: 'enable password kept-out'\n"
    )
    assert tool.extract(raw) == [
        _via(4, "executing command 'show running-config'").rstrip("\n"),
        f"{_stamp(16, 'ERROR')}Timeout occurred : Timeout value : 60",
    ]


def test_the_console_servers_own_prompt_is_shown_whole_after_a_prompt_that_was_left_open(tool):
    """One device object writes all its connects into one transcript, so the next connect's ssh
    prompt follows the password prompt enable-retry left open. Text in front of any other prompt
    there can be the echo of an answer, and stays hidden."""
    ssh = f"madeupuser@{ADDRESS}'s password:"
    assert tool.extract(f"Password: \n{ssh} \n") == ["Password: <hidden>", f"{ssh} <hidden>"]
    assert tool.extract(f"Password: \n{ssh} typed\n") == ["Password: <hidden>", "<hidden> password: <hidden>"]
    for echoed in ("echoed's password: ", f"madeupuser@{ADDRESS}'s Password: ", "a b@c's password: "):
        assert tool.extract(f"Password: \n{echoed}\n")[1].startswith("<hidden> "), echoed


def test_the_line_ios_prints_when_a_password_prompt_times_out_is_kept(tool):
    text = "enable\nPassword: \n% Password:  timeout expired!\nR2>\n"
    assert tool.extract(text) == ["enable", "Password: <hidden>", "% Password:  timeout expired!", "R2>"]


def test_an_escape_or_a_backspace_inside_a_value_does_not_hide_it_from_the_mask(tool):
    text = "\n".join(tool.extract("banner made-up\x1b[1;31m-lab\x07-value\n"))
    assert tool.mask(text, ["made-up-lab-value"]) == "banner <hidden>"


def test_login_values_are_masked_anywhere_the_longer_first(tool):
    text = "a made-up-lab-value b made-up c\n"
    assert tool.mask(text, ["made-up", "made-up-lab-value"]) == "a <hidden> b <hidden> c\n"


def test_a_secret_in_a_kept_section_is_removed_as_in_a_capture(keep):
    raw = CONNECT + "username someone privilege 15 secret 9 $9$made-up-hash\r\nR2>\r\n"
    code, _, kept = keep({f"{NAME}.log": raw})
    assert code == 0
    assert "made-up-hash" not in kept[f"{NAME}.txt"]
    assert "username someone privilege 15 secret 9 <removed>" in kept[f"{NAME}.txt"]


def test_only_this_sessions_transcripts_of_the_labs_consoles_are_taken(keep):
    """The three rules: a stamp at or after the start, a console spawned by ssh, and to an address
    a testbed names. WSL's /tmp also holds transcripts of mock devices with the lab's names."""
    mock = RAW.replace(_spawn(), _spawn("/usr/bin/python mock_device_cli --os iosxe"))
    elsewhere = RAW.replace(ADDRESS, "192.0.2.16")  # the start of the lab's address, not the address
    code, line, kept = keep(
        {
            "R1-cli-20261222T193754999.log": RAW,  # the second before the start
            "R1-cli-20261222T193755000.log": RAW,
            "R2-cli-20261222T193801100.log": mock,
            "R2-cli-20261222T193802100.log": mock,
            "R3-cli-20261222T193803100.log": elsewhere,
            "R3-cli-20261222T193804100.txt": RAW,
            "notes.log": RAW,
        }
    )
    assert code == 0
    assert list(kept) == ["R1-cli-20261222T193755000.txt"]
    assert line == (
        "kept 1 masked console transcript in OUT (newer ones left out: 2 not spawned by ssh, "
        "1 spawned by ssh to an address no testbed names)\n"
    )


def test_with_no_testbed_address_every_ssh_transcript_is_taken_and_the_line_says_so(keep):
    for testbed in (None, "no address here\n"):
        code, line, kept = keep({f"{NAME}.log": RAW}, testbed=testbed)
        assert code == 0 and list(kept) == [f"{NAME}.txt"]
        assert line == (
            "kept 1 masked console transcript in OUT (no testbed address known, so every ssh "
            "transcript was taken)\n"
        )


def test_a_session_that_reached_no_console_keeps_nothing_and_makes_no_folder(keep):
    assert keep({}) == (0, "no console transcript of this session to keep\n", {})
    mock = RAW.replace(_spawn(), _spawn("/usr/bin/python mock"))
    assert keep({f"{NAME}.log": mock}) == (
        0,
        "no console transcript of this session to keep (newer ones left out: 1 not spawned by ssh)\n",
        {},
    )


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("hidden", "Password: \nR2>\n"),  # the mask itself holds it
        ("split-value", "split-\nvalue\n"),  # two lines hold it, and no one line does
    ],
)
def test_a_value_the_masks_cannot_remove_stops_the_whole_session_from_keeping(keep, value, shown):
    clean = "R1-cli-20261222T193800100"
    transcripts = {f"{NAME}.log": CONNECT + shown}
    if value != "hidden":
        transcripts[f"{clean}.log"] = CONNECT
    code, line, kept = keep(transcripts, logins={"NCV_LAB_PASS": value})
    assert (code, kept) == (1, {})
    assert line == (
        f"keep_transcripts.py: no transcript kept: a login value was still in the masked text of {NAME}.log\n"
    )
    assert value not in line


def test_a_login_value_that_is_a_word_of_the_header_still_lets_the_file_be_kept(keep):
    code, _, kept = keep({f"{NAME}.log": RAW}, logins={"NCV_LAB_PASS": "connect"})
    assert code == 0
    body = kept[f"{NAME}.txt"].removeprefix(HEADER)
    assert body != kept[f"{NAME}.txt"]
    assert "connect" not in body


def test_a_transcript_that_cannot_be_read_is_counted_and_the_others_are_kept(keep, tmp_path):
    """Another process may take its file away between the listing and the read. A folder named like
    a transcript cannot be read on any system."""
    (tmp_path / "tmp" / "R1-cli-20261222T193800100.log").mkdir(parents=True)
    code, line, kept = keep({f"{NAME}.log": RAW})
    assert code == 1
    assert list(kept) == [f"{NAME}.txt"]
    assert line == (
        "kept 1 masked console transcript in OUT (newer ones left out: 1 that could not be read)\n"
    )


def test_an_error_prints_its_type_only(tool, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NCV_LAB_PASS", "made-up-lab-value")
    missing = tmp_path / "made-up-lab-value"
    assert tool.main(["keep_transcripts.py", BEGAN, str(tmp_path / "out"), str(missing)]) == 1
    said = capsys.readouterr()
    assert (said.out, said.err) == (
        "keep_transcripts.py: stopped before every transcript was kept: FileNotFoundError\n",
        "",
    )


def test_a_certificate_cut_short_keeps_nothing(keep):
    raw = CONNECT + "crypto pki certificate chain X\r\n certificate self-signed 01\r\n  3082\r\nR2>\r\n"
    said = "keep_transcripts.py: stopped before every transcript was kept: CertificateCut\n"
    assert keep({f"{NAME}.log": raw}) == (1, said, {})


@pytest.mark.parametrize("args", [[], ["20261222"], [BEGAN], [BEGAN, "out"], ["20261222-1937", "out", "tmp"]])
def test_bad_usage_exits_2(tool, capsys, args):
    assert tool.main(["keep_transcripts.py", *args]) == 2
    assert capsys.readouterr().err.startswith("usage: keep_transcripts.py <session start")
