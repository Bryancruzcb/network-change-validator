"""The console extracts of the 2026-12-19 session, `fixtures/lab-2026-12-19/console-extracts`: which
files are published and unchanged, that no secret is in them, and what the notes say they show.
Which step made each connect is read from the table in SOURCE.md, so the table is tested too."""

from __future__ import annotations

import re
from datetime import datetime
from itertools import pairwise

import pytest
from test_lab_scripts import _load_script
from test_labctl_commands import refused_transcript

LAB = ("fixtures", "lab-2026-12-19")
OPERATING_MODE = "show version | include operating mode"
MASKED = "Password: <hidden>"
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


@pytest.fixture(scope="module")
def extracts(pytestconfig):
    """{file name: text}, with the bytes of the file decoded and no line ending translated."""
    folder = pytestconfig.rootpath.joinpath(*LAB, "console-extracts")
    return {path.name: path.read_bytes().decode("ascii") for path in sorted(folder.iterdir())}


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


def _first_prompt(text):
    return text.split("Escape character is '^]'.\n", 1)[1].split("\n", 1)[0]


def test_source_md_lists_every_published_extract_once(extracts, steps):
    listed = [name for names in steps.values() for name in names]
    assert sorted(listed) == sorted(extracts)
    assert (len(_files(steps, "failed start")), len(_files(steps, "labctl.py"))) == (6, 14)
    assert (len(_files(steps, "ncv")), len(listed)) == (9, 29)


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
    passed = "failed-start-R1-cli-20261219T184814940.txt"
    assert [name for name in extracts if enable_refused(extracts[name])] == sorted(set(failed) - {passed})
    for name in failed:
        if name == passed:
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
