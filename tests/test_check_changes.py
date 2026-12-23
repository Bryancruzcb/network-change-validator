"""The change-check workflow and its script, scripts/check_changes.py.

The script runs `ncv diff` on the change folders a pull request touches. These tests hold its
calculations to plain values, its reading of a folder to real folders built here from the synthetic
fixtures, and the workflow's own command line to made-up pull requests: git repositories whose HEAD
is a merge commit, as GitHub makes one. Nothing here runs on GitHub, and no failing data is
committed.
"""

from __future__ import annotations

import importlib.util
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from ncv.intent import load_intent
from ncv.policy import evaluate
from ncv.report import report_texts
from ncv.snapshot import load_snapshot
from ncv.unchecked import not_checked

try:
    from markdown_it import MarkdownIt
except ImportError:
    if os.environ.get("CI"):  # CI installs .[dev], so a missing parser there is a failure
        raise
    MarkdownIt = None

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_changes.py"
WORKFLOWS = ROOT / ".github" / "workflows"
EXAMPLE = "changes/example-synthetic"
DEMO_INTENT = (ROOT / "intents" / "demo.yaml").read_text(encoding="utf-8")


def _script():
    spec = importlib.util.spec_from_file_location("check_changes", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolves the script's annotations through it
    spec.loader.exec_module(module)
    return module


script = _script()
Checked, NotRead = script.Checked, script.NotRead


# --- the calculations


def test_touched_names_each_change_folder_once_in_the_order_given():
    paths = ["changes/b/post/bgp.json", "docs/changes/x/a", "changes/a/intent.yaml", "changes/b/pre/bgp.json"]
    assert script.touched([*paths, "changes2/x/a", "src/a"]) == ["changes/b", "changes/a"]
    assert script.touched([]) == []


def test_touched_passes_on_a_plain_file_and_a_bare_changes_for_check_to_see():
    assert script.touched(["changes/README.md", "changes"]) == ["changes/README.md", "changes"]


@pytest.mark.parametrize(
    "name", ["a b", " a ", 'it\'s "q"', "-rf", "new\nline", "$(id)", "..x", "x..", "é", "\udcff"]
)
def test_touched_keeps_an_odd_name_exactly(name):
    assert script.touched([f"changes/{name}/intent.yaml"]) == [f"changes/{name}"]


@pytest.mark.parametrize(
    "path", ["changes/../x/intent.yaml", "changes/a/../../x", "../changes/a/x", "docs/../x"]
)
def test_touched_refuses_a_path_that_climbs(path):
    with pytest.raises(ValueError, match=r"'\.\.'"):
        script.touched(["changes/a/intent.yaml", path])


PASSED = Checked("changes/a", 0, "# A\n")
ONE = Checked("changes/b", 1, "# B\n")
TWO = Checked("changes/c", 2, "# C\n")
UNREAD = NotRead("changes/d", "no intent")


@pytest.mark.parametrize(
    ("results", "code"),
    [
        ([], 0),
        ([PASSED], 0),
        ([ONE], 1),
        ([PASSED, TWO, PASSED], 1),
        ([UNREAD], 2),
        ([TWO, UNREAD], 2),
        ([UNREAD, TWO], 2),
        ([PASSED, UNREAD], 2),
    ],
)
def test_the_exit_code_puts_a_folder_not_read_before_a_broken_rule(results, code):
    assert script.exit_code(results) == code


def test_a_verdict_says_which_of_the_three_it_is():
    assert [script.verdict(result) for result in (PASSED, ONE, TWO, UNREAD)] == [
        "passed",
        "failed, 1 finding",
        "failed, 2 findings",
        "could not be checked",
    ]


HOSTILE = [
    "::error::x",
    " ::set-output name=a::b",
    "##[error]x",
    "a\n::error::x",
    "a\r\n##[error]x",
    "a\u2028b\u0085c",
    "\udcff",
    "\u202egnp",
    'a" : "b\\',
    "",
]


def _quoted(line):
    """The JSON strings in one log line, in order, as the values they stand for."""
    return [json.loads(part) for part in re.findall(r'"(?:[^"\\]|\\.)*"', line)]


@pytest.mark.parametrize("value", HOSTILE)
def test_a_log_line_is_one_ascii_line_the_runner_takes_no_command_from(value):
    lines = script.log_lines([NotRead(value, value), Checked(value, 3, "")])
    assert [_quoted(line) for line in lines] == [[value, value], [value]]
    for line in lines:
        assert line.isascii() and line.isprintable()
        assert "##[" not in line
        assert not line.lstrip().startswith("::")


def test_the_log_says_so_when_there_is_nothing_to_check():
    (line,) = script.log_lines([])
    assert line.startswith("nothing to check")


def _bullets(text):
    """The verdict lines of a summary: its first list, before any report."""
    return [line for line in text.split("\n## ")[0].splitlines() if line.startswith("- ")]


def test_the_summary_lists_each_verdict_then_holds_each_report_as_ncv_wrote_it():
    text = script.summary([TWO, UNREAD, PASSED])
    assert _bullets(text) == [
        "- `changes/c`: failed, 2 findings",
        "- `changes/d`: could not be checked: `no intent`",
        "- `changes/a`: passed",
    ]
    assert text.endswith("\n## `changes/c`\n\n# C\n\n## `changes/a`\n\n# A\n")
    assert "It contacted no device." in text


def test_the_summary_says_so_when_there_is_nothing_to_check():
    text = script.summary([])
    assert "Nothing to check" in text and "`changes/<name>`" in text


def test_a_blank_name_or_reason_still_gives_a_line():
    assert _bullets(script.summary([NotRead("\n", "\u200b")])) == [
        "- (blank name): could not be checked: (no reason given)"
    ]


def test_a_report_that_does_not_fit_is_left_out_and_a_later_small_one_is_kept(monkeypatch):
    monkeypatch.setattr(script, "SUMMARY_LIMIT", 700)
    text = script.summary([Checked("changes/big", 9, "é" * 400), PASSED])  # 400 letters, 800 bytes
    assert len(text.encode()) <= 700
    assert "é" not in text
    assert "The report is too long for this page." in text
    assert text.endswith("\n## `changes/a`\n\n# A\n")
    assert _bullets(text) == ["- `changes/big`: failed, 9 findings", "- `changes/a`: passed"]


def test_reports_that_each_fit_are_counted_together(monkeypatch):
    monkeypatch.setattr(script, "SUMMARY_LIMIT", 700)
    text = script.summary([Checked("changes/one", 0, "1" * 300 + "\n"), Checked("changes/two", 0, "2" * 300)])
    assert len(text.encode()) <= 700
    assert "1" * 300 in text and "2" * 300 not in text
    assert text.count("The report is too long for this page.") == 1


def test_a_list_of_verdicts_that_does_not_fit_gives_one_line_that_points_at_the_log(monkeypatch):
    results = [NotRead(f"changes/{number}", "w" * 50) for number in range(20)]
    monkeypatch.setattr(script, "SUMMARY_LIMIT", 1000)
    text = script.summary(results)
    assert text == script.TOO_LONG
    assert len(text.encode()) <= 1000
    assert "job log" in text
    assert len(script.log_lines(results)) == 20
    assert script.exit_code(results) == 2


def test_the_summary_limit_is_under_the_1_mib_github_keeps():
    assert script.SUMMARY_LIMIT < 1024 * 1024


# Pieces of names and reasons. No eight of them together hold a run of more than 32 backticks, which
# the report's writer may cut or write in another form.
PIECES = [
    *("`", "``", "```\n", "\n", "\n\n# x", "\r\n- ", "    ", " ", "|", "~~", "* * *", "\\", "a"),
    *("<b>", "</details>", "<!--", "&lt;", "@me", "#1", "[a](b)", "##[error]", "::error::"),
    *("\u202e", "\udcff"),
]


def _shape(markdown):
    """What a parser makes of it, with the content of each code span left out."""
    parser = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    return [
        (
            token.type,
            token.tag,
            [
                (child.type, "" if child.type == "code_inline" else child.content)
                for child in token.children or []
            ],
        )
        for token in parser.parse(markdown)
    ]


@pytest.mark.skipif(MarkdownIt is None, reason="markdown-it-py is not installed: pip install -e '.[dev]'")
def test_no_name_or_reason_changes_the_shape_of_the_summary():
    rng = random.Random(20261222)
    report = "# R\n\nok\n"

    def results(name, why):
        return [Checked(f"changes/{name}", 2, report), NotRead(f"changes/{name}", why)]

    plain = _shape(script.summary(results("p", "q")))
    assert [child for _, _, children in plain for child in children].count(("code_inline", "")) == 4
    for _ in range(300):
        name, why = ("x" + "".join(rng.choices(PIECES, k=rng.randint(1, 8))) for _ in range(2))
        assert _shape(script.summary(results(name, why))) == plain, (name, why)


# --- one folder


def _folder(at, post="pre", intent=DEMO_INTENT):
    """A change folder made of the synthetic fixtures. `post="post"` gives the failing one."""
    shutil.copytree(ROOT / "fixtures" / "pre", at / "pre")
    shutil.copytree(ROOT / "fixtures" / post, at / "post")
    (at / "intent.yaml").write_text(intent, encoding="utf-8")
    return at


def test_the_committed_example_is_labeled_synthetic_and_passes():
    result = script.check(ROOT, EXAMPLE)
    assert (type(result), result.folder, result.findings) == (Checked, EXAMPLE, 0)
    source = (ROOT / EXAMPLE / "SOURCE.md").read_text(encoding="utf-8")
    assert "synthetic" in source.splitlines()[0]
    assert "not captured from a device" in source


def test_the_example_is_the_synthetic_fixture_with_and_without_one_line():
    """What its SOURCE.md says: `post/` is `fixtures/pre`, and `pre/` is that without r1's log line."""
    line = "logging host 192.0.2.10\n"
    fixture = load_snapshot(ROOT / "fixtures" / "pre")
    assert load_snapshot(ROOT / EXAMPLE / "post") == fixture
    pre = load_snapshot(ROOT / EXAMPLE / "pre")
    with_the_line = fixture["config"]["r1"]["running"]
    assert with_the_line.count(line) == 1
    assert pre["config"]["r1"]["running"] == with_the_line.replace(line, "")
    pre["config"]["r1"]["running"] = with_the_line
    assert pre == fixture


def test_the_example_shows_a_rule_its_change_satisfies(tmp_path):
    """With the pre snapshot on both sides, as if the change had not been made, one rule fails."""
    at = tmp_path / EXAMPLE
    shutil.copytree(ROOT / EXAMPLE, at)
    shutil.rmtree(at / "post")
    shutil.copytree(at / "pre", at / "post")
    result = script.check(tmp_path, EXAMPLE)
    assert result.findings == 1
    assert "logging host 192.0.2.10" in result.report


def test_a_broken_rule_gives_ncvs_own_count_and_report(tmp_path, capsys):
    at = _folder(tmp_path / "changes" / "fails", post="post")
    intent, pre, post = load_intent(at / "intent.yaml"), load_snapshot(at / "pre"), load_snapshot(at / "post")
    findings = evaluate(intent, pre, post)
    report = report_texts(intent.intent_id, findings, not_checked(intent, pre, post))[1]
    assert script.check(tmp_path, "changes/fails") == Checked("changes/fails", 9, report)
    assert capsys.readouterr() == ("", "")  # what ncv prints does not reach the job log


def _no_intent(at):
    (at / "intent.yaml").unlink()


def _intent_is_a_directory(at):
    (at / "intent.yaml").unlink()
    (at / "intent.yaml").mkdir()


def _intent_is_not_yaml(at):
    (at / "intent.yaml").write_text("a: [1\n", encoding="utf-8")


def _cut_short(at):
    (at / "post" / "bgp.json").write_text("{", encoding="utf-8")


UNREADABLE = {
    "no-intent": (_no_intent, "intent.yaml"),
    "intent-is-a-directory": (_intent_is_a_directory, "intent.yaml"),
    "intent-is-not-yaml": (_intent_is_not_yaml, "intent.yaml"),
    "no-pre": (lambda at: shutil.rmtree(at / "pre"), "pre"),
    "no-post": (lambda at: shutil.rmtree(at / "post"), "post"),
    "post-cut-short": (_cut_short, "post/bgp.json"),
}


@pytest.mark.parametrize("name", UNREADABLE)
def test_a_folder_that_cannot_be_read_names_the_file_from_changes_on(tmp_path, capsys, name):
    """The words around the name are ncv's and are not held here. An OSError holds its path as repr
    shows it, which on Windows doubles each backslash, so either form of the name will do and neither
    form of the checkout's own path may be left."""
    spoil, file = UNREADABLE[name]
    spoil(_folder(tmp_path / "changes" / name))
    result = script.check(tmp_path, f"changes/{name}")
    assert (type(result), result.folder) == (NotRead, f"changes/{name}")
    shown = str(Path("changes", name, file))
    assert shown in result.why or repr(shown)[1:-1] in result.why
    for here in (str(tmp_path), repr(str(tmp_path))[1:-1]):
        assert here not in result.why
    assert "ncv: error" not in result.why
    assert capsys.readouterr() == ("", "")


def test_a_crash_inside_ncv_is_not_a_broken_rule_and_its_words_are_not_quoted(tmp_path, monkeypatch):
    def crash(argv):
        raise IndexError("words from the file")

    monkeypatch.setattr(script, "ncv_main", crash)
    _folder(tmp_path / "changes" / "a")
    assert script.check(tmp_path, "changes/a") == NotRead("changes/a", "ncv stopped with IndexError")


def test_an_empty_tagged_integer_is_not_a_broken_rule(tmp_path):
    """PyYAML raises an IndexError at this one. ncv may report it as a crash or as malformed input."""
    _folder(tmp_path / "changes" / "a", intent='version: !!int ""\n')
    assert isinstance(script.check(tmp_path, "changes/a"), NotRead)


def test_a_long_reason_is_cut(tmp_path):
    _folder(tmp_path / "changes" / "a", intent=DEMO_INTENT + "q" * 900 + ": 1\n")
    why = script.check(tmp_path, "changes/a").why
    assert len(why) == script.WHY_LIMIT + len(" ...")
    assert why.endswith("q ...")


def test_a_name_with_no_folder_behind_it_is_not_checked(tmp_path):
    (tmp_path / "changes").mkdir()
    (tmp_path / "changes" / "README.md").write_text("notes\n", encoding="utf-8")
    assert script.check(tmp_path, "changes/README.md") is None
    assert script.check(tmp_path, "changes/removed") is None


def test_the_name_changes_itself_is_no_change_folder(tmp_path):
    """A pull request that turns a plain file named `changes` into the folder has `changes` among its
    changed paths. Each folder in it has paths of its own, so the bare name is not checked."""
    _folder(tmp_path / "changes" / "good")
    assert script.check(tmp_path, "changes") is None
    assert script.check(tmp_path, "changes/good").findings == 0


def _link(link, target):
    """A symbolic link, or a skip where this account may not make one, as on most Windows setups."""
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot make a symbolic link here")


# The path that becomes a link, and what it points at under `outside`.
LINKS = {
    "changes": ("changes", "changes"),
    "the folder": ("changes/a", "changes/a"),
    "a dangling folder": ("changes/a", "nowhere"),
    "post": ("changes/a/post", "changes/a/post"),
    "the intent": ("changes/a/intent.yaml", "changes/a/intent.yaml"),
    "a snapshot file": ("changes/a/pre/bgp.json", "changes/a/pre/bgp.json"),
    "a stray note": ("changes/a/notes.md", "changes/a/notes.md"),
}


@pytest.mark.parametrize("name", LINKS)
def test_a_link_anywhere_in_a_folder_is_refused_and_not_read(tmp_path, name):
    """Each link points outside the checkout, at a folder ncv can read. Its intent asks for a line that
    holds MARKER, so following a link to the intent, or to a folder that holds it, would show it."""
    marker = "MARKER from outside the checkout"
    outside = _folder(
        tmp_path / "outside" / "changes" / "a", intent=DEMO_INTENT.replace("ntp server", marker)
    )
    (outside / "notes.md").write_text(marker, encoding="utf-8")
    checkout = tmp_path / "checkout"
    _folder(checkout / "changes" / "a")
    where, target = LINKS[name]
    link = checkout / where
    if link.is_dir():
        shutil.rmtree(link)
    else:
        link.unlink(missing_ok=True)
    _link(link, tmp_path / "outside" / target)
    result = script.check(checkout, "changes/a")
    assert result == NotRead("changes/a", f"{where} is a symbolic link, and this check follows none")
    assert "MARKER" not in script.summary([result])


def test_the_name_changes_itself_as_a_link_is_refused(tmp_path):
    """A link named `changes` is one changed path, and git shows nothing of what it points at."""
    outside = _folder(tmp_path / "outside" / "a").parent
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    _link(checkout / "changes", outside)
    assert script.check(checkout, "changes") == NotRead(
        "changes", "changes is a symbolic link, and this check follows none"
    )


# --- what a pull request changes, read from git


GIT_ENV = {
    **{key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, env=GIT_ENV, stdout=subprocess.DEVNULL)


def _commit(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _pull_request(repo, change):
    """A repository whose HEAD is what GitHub checks out for a pull request: a merge commit with the
    main branch as its first parent and the pull request's branch as its second. `change` makes the
    pull request's edits. main gains `changes/other` after the branch left it, so a folder the pull
    request did not touch differs between the two parents."""
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _folder(repo / "changes" / "old")
    (repo / "changes" / "README.md").write_text("x\n", encoding="utf-8")
    _commit(repo, "base")
    _git(repo, "checkout", "-q", "-b", "proposed")
    change(repo)
    _commit(repo, "the pull request")
    _git(repo, "checkout", "-q", "main")
    (repo / "changes" / "other").mkdir()
    (repo / "changes" / "other" / "intent.yaml").write_text("on main only\n", encoding="utf-8")
    _commit(repo, "main moved on")
    _git(repo, "merge", "-q", "--no-ff", "-m", "Merge", "proposed")
    return repo


def test_changed_paths_are_the_pull_requests_and_not_the_main_branchs(tmp_path):
    def change(repo):
        (repo / "changes" / "new file.txt").write_text("1\n", encoding="utf-8")
        (repo / "changes" / "README.md").write_text("edited\n", encoding="utf-8")
        (repo / "changes" / "old" / "intent.yaml").unlink()
        (repo / "changes" / "old" / "post").rename(repo / "changes" / "old" / "after")

    names = ["bgp.json", "config.json", "interface.json", "ospf.json", "routing.json"]
    assert sorted(script.changed_paths(_pull_request(tmp_path / "repo", change))) == sorted(
        ["changes/new file.txt", "changes/README.md", "changes/old/intent.yaml"]
        + [f"changes/old/{folder}/{name}" for folder in ("post", "after") for name in names]
    )


@pytest.mark.skipif(sys.platform != "linux", reason="other systems refuse these file names")
def test_changed_paths_keep_a_name_with_a_newline_and_one_that_is_not_utf_8(tmp_path):
    names = ["new\nline", os.fsdecode(b"\xff")]

    def change(repo):
        for name in names:
            (repo / "changes" / name).write_text("1\n", encoding="utf-8")

    paths = script.changed_paths(_pull_request(tmp_path / "repo", change))
    assert sorted(paths) == sorted(f"changes/{name}" for name in names)


def test_a_commit_with_one_parent_is_refused(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _folder(repo / "changes" / "a", post="post")
    _commit(repo, "one")
    (repo / "code.py").write_text("1\n", encoding="utf-8")
    _commit(repo, "two")
    summary = tmp_path / "summary.md"
    assert script.main(["check_changes.py", str(repo), str(summary), "pull_request"]) == 2
    out, err = capsys.readouterr()
    assert "not a merge commit with two parents" in out and err == ""
    assert not summary.exists()


@pytest.mark.parametrize(
    "event", ["push", "pull_request_target", "merge_group", "", "Pull_Request", "::error::x\n##[error]y"]
)
def test_another_event_is_refused_before_git_is_started(tmp_path, monkeypatch, capsys, event):
    """A push of a merge commit looks to git just like a pull request's merge commit, so only the
    event's name keeps the script from checking the change that was merged before."""
    monkeypatch.setattr(script, "_git", lambda *args: pytest.fail("git was started"))
    summary = tmp_path / "summary.md"
    assert script.main(["check_changes.py", str(tmp_path), str(summary), event]) == 2
    out, err = capsys.readouterr()
    assert out.startswith("this check runs for the pull_request event only") and out.isascii()
    assert out.count("\n") == 1 and "##[" not in out
    assert _quoted(out) == [event]
    assert err == ""
    assert not summary.exists()


def test_a_checkout_git_cannot_read_is_refused(tmp_path, capsys):
    summary = tmp_path / "summary.md"
    assert script.main(["check_changes.py", str(tmp_path / "not-there"), str(summary), "pull_request"]) == 2
    out = capsys.readouterr().out
    assert out.startswith("cannot tell what the pull request changes: ") and out.count("\n") == 1
    assert not summary.exists()


def test_a_runner_with_no_git_is_refused(tmp_path, monkeypatch, capsys):
    def no_git(*args):
        raise FileNotFoundError(2, "No such file or directory", "git")

    monkeypatch.setattr(script, "_git", no_git)
    summary = tmp_path / "summary.md"
    assert script.main(["check_changes.py", str(tmp_path), str(summary), "pull_request"]) == 2
    out = capsys.readouterr().out
    assert out.startswith("cannot tell what the pull request changes: ") and out.count("\n") == 1
    assert not summary.exists()


def test_a_summary_that_cannot_be_written_is_not_a_broken_rule(tmp_path, monkeypatch, capsys):
    """Without a line of its own the script would stop with a traceback and exit 1, the code for a
    broken rule. The verdicts are in the log by then."""
    _folder(tmp_path / "changes" / "bad", post="post")
    monkeypatch.setattr(script, "changed_paths", lambda checkout: ["changes/bad/intent.yaml"])
    summary = tmp_path / "no-such-folder" / "summary.md"
    assert script.main(["check_changes.py", str(tmp_path), str(summary), "pull_request"]) == 2
    out, err = capsys.readouterr()
    first, second = out.splitlines()
    assert first == 'failed, 9 findings: "changes/bad"'
    assert second.startswith("cannot write the summary: ") and second.isascii()
    assert err == ""


def test_the_summary_is_added_to_what_the_file_already_holds(tmp_path, monkeypatch):
    monkeypatch.setattr(script, "changed_paths", lambda checkout: [])
    summary = tmp_path / "summary.md"
    summary.write_text("kept\n", encoding="utf-8")
    assert script.main(["check_changes.py", str(tmp_path), str(summary), "pull_request"]) == 0
    assert summary.read_text(encoding="utf-8").startswith("kept\n# Change check\n")


@pytest.mark.parametrize("count", [0, 2, 4])
def test_the_wrong_number_of_arguments_gives_the_usage_line(capsys, count):
    assert script.main(["check_changes.py", *["pull_request"] * count]) == 2
    assert capsys.readouterr() == ("", script.USAGE + "\n")


# --- as the workflow runs it


def _workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _steps():
    return [step for job in _workflow("change-check.yml")["jobs"].values() for step in job["steps"]]


def test_the_last_step_gives_the_script_its_three_arguments():
    run = _steps()[-1]["run"]
    assert shlex.split(run) == [
        "python",
        "tool/scripts/check_changes.py",
        "proposed",
        "$GITHUB_STEP_SUMMARY",
        "$GITHUB_EVENT_NAME",
    ]
    assert run.endswith(' "$GITHUB_STEP_SUMMARY" "$GITHUB_EVENT_NAME"')  # each quoted for the shell


def _run(tmp_path, change, event="pull_request", depth=2):
    """The workflow's own command line, on a clone with the workflow's depth. No shell is started: what
    a shell would put in place is put in place here. Gives the exit code, the log, and the summary, or
    None where none was written."""
    origin = tmp_path / "origin"
    if not origin.exists():
        _pull_request(origin, change)
    work = tmp_path / f"{event}-{depth}"
    work.mkdir()
    clone = ["git", "clone", "-q", f"--depth={depth}", origin.as_uri(), str(work / "proposed")]
    subprocess.run(clone, check=True, env=GIT_ENV)
    summary = work / "summary.md"
    here = {
        "python": sys.executable,
        "tool/scripts/check_changes.py": str(SCRIPT),
        "$GITHUB_STEP_SUMMARY": str(summary),
        "$GITHUB_EVENT_NAME": event,
    }
    done = subprocess.run(
        [here.get(word, word) for word in shlex.split(_steps()[-1]["run"])],
        cwd=work,
        env={**GIT_ENV, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.stderr == ""
    text = summary.read_text(encoding="utf-8") if summary.exists() else None
    return done.returncode, done.stdout.splitlines(), text


def test_a_pull_request_that_adds_the_example_passes(tmp_path):
    code, log, summary = _run(tmp_path, lambda repo: shutil.copytree(ROOT / EXAMPLE, repo / EXAMPLE))
    assert (code, log) == (0, [f'passed: "{EXAMPLE}"'])
    assert _bullets(summary) == [f"- `{EXAMPLE}`: passed"]
    assert "Findings: **0**" in summary


def test_a_pull_request_that_touches_no_change_folder_passes_and_says_so(tmp_path):
    code, log, summary = _run(tmp_path, lambda repo: (repo / "code.py").write_text("1\n", encoding="utf-8"))
    assert code == 0
    assert len(log) == 1 and log[0].startswith("nothing to check")
    assert "Nothing to check" in summary


def test_a_removed_folder_and_a_plain_file_in_changes_leave_nothing_to_check(tmp_path):
    def change(repo):
        shutil.rmtree(repo / "changes" / "old")
        (repo / "changes" / "README.md").write_text("edited\n", encoding="utf-8")

    code, log, _ = _run(tmp_path, change)
    assert code == 0
    assert len(log) == 1 and log[0].startswith("nothing to check")


def test_a_broken_rule_fails_and_a_run_that_is_not_the_pull_requests_is_refused(tmp_path):
    def change(repo):
        _folder(repo / "changes" / "bad", post="post")
        (repo / "changes" / "old" / "notes.md").write_text("an edit is enough\n", encoding="utf-8")

    code, log, summary = _run(tmp_path, change)
    assert (code, log) == (1, ['failed, 9 findings: "changes/bad"', 'passed: "changes/old"'])
    assert _bullets(summary) == ["- `changes/bad`: failed, 9 findings", "- `changes/old`: passed"]
    assert summary.count("Findings: **") == 2

    code, log, summary = _run(tmp_path, change, event="push")
    assert (code, len(log), summary) == (2, 1, None)
    assert '"push"' in log[0]

    code, log, summary = _run(tmp_path, change, depth=1)
    assert (code, len(log), summary) == (2, 1, None)
    assert "not a merge commit with two parents" in log[0]


def test_a_folder_that_cannot_be_read_is_told_from_one_that_breaks_a_rule(tmp_path):
    def change(repo):
        _folder(repo / "changes" / "bad", post="post")
        shutil.rmtree(_folder(repo / "changes" / "no-post") / "post")

    code, log, summary = _run(tmp_path, change)
    assert code == 2
    assert log[0] == 'failed, 9 findings: "changes/bad"'
    assert log[1].startswith('could not be checked: "changes/no-post": "')
    assert len(log) == 2
    bullets = _bullets(summary)
    assert bullets[0] == "- `changes/bad`: failed, 9 findings"
    assert bullets[1].startswith("- `changes/no-post`: could not be checked: `")


def test_odd_folder_names_are_each_checked_and_kept_to_one_line(tmp_path):
    names = ["a b", "-rf", "it's", "a`b", "$(id)", "##[error]x", "@me #1", "é"]
    if sys.platform == "linux":
        names += ['"q"', "<b>", "a|b", "new\nline", "::error::x", os.fsdecode(b"\xff")]

    def change(repo):
        for name in names:
            _folder(repo / "changes" / name)

    code, log, summary = _run(tmp_path, change)
    assert code == 0
    assert all(line.startswith('passed: "changes/') for line in log)
    assert sorted(_quoted(line)[0] for line in log) == sorted(f"changes/{name}" for name in names)
    assert len(_bullets(summary)) == len(names)


@pytest.mark.skipif(sys.platform != "linux", reason="git makes a plain file of a link on most Windows setups")
def test_links_in_a_pull_request_are_refused(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("MARKER\n", encoding="utf-8")

    def change(repo):
        intent = _folder(repo / "changes" / "a") / "intent.yaml"
        intent.unlink()
        intent.symlink_to(outside)
        (repo / "changes" / "b").symlink_to("old")

    code, log, summary = _run(tmp_path, change)
    assert code == 2
    assert [_quoted(line)[1].split(" is a ")[0] for line in log] == ["changes/a/intent.yaml", "changes/b"]
    assert "MARKER" not in summary


# --- the workflow file


def test_the_workflow_starts_on_a_pull_request_or_a_call_and_can_only_read():
    text = (WORKFLOWS / "change-check.yml").read_text(encoding="utf-8")
    assert "pull_request_target" not in text and "secrets." not in text
    workflow = _workflow("change-check.yml")
    assert workflow[True] == {"pull_request": None, "workflow_call": None}  # YAML 1.1 reads `on` as true
    assert workflow["permissions"] == {"contents": "read"}
    assert all("permissions" not in job for job in workflow["jobs"].values())


def test_no_run_line_holds_an_expression_and_no_checkout_keeps_its_token():
    steps = _steps()
    assert [step["run"] for step in steps if "${{" in step.get("run", "")] == []
    checkouts = [step["with"] for step in steps if step.get("uses", "").startswith("actions/checkout@")]
    assert [(with_["path"], with_["persist-credentials"]) for with_ in checkouts] == [
        ("proposed", False),
        ("tool", False),
    ]
    assert checkouts[0]["fetch-depth"] == 2
    assert "ref" not in checkouts[0]  # GitHub's own merge commit, not a commit someone names
    assert "repository" not in checkouts[0]


def test_the_only_expressions_name_where_the_workflow_file_came_from():
    """ncv and the script come from the workflow's own repository and commit. Any other expression
    could carry text from the pull request, or point the second checkout at its code."""
    text = (WORKFLOWS / "change-check.yml").read_text(encoding="utf-8")
    assert re.findall(r"\$\{\{(.*?)\}\}", text) == [" job.workflow_repository ", " job.workflow_sha "]
    tool = _steps()[1]["with"]
    assert (tool["repository"], tool["ref"], tool["path"]) == (
        "${{ job.workflow_repository }}",
        "${{ job.workflow_sha }}",
        "tool",
    )


def _uses(name):
    return {
        step["uses"] for job in _workflow(name)["jobs"].values() for step in job["steps"] if "uses" in step
    }


def test_the_workflow_uses_only_the_actions_ci_uses_at_the_same_versions():
    assert _uses("change-check.yml") == _uses("ci.yml")


def test_the_three_required_checks_keep_their_names():
    (job,) = _workflow("ci.yml")["jobs"].values()
    assert job["name"] == "${{ matrix.os }} py${{ matrix.python-version }}"
    required = [f"{row['os']} py{row['python-version']}" for row in job["strategy"]["matrix"]["include"]]
    assert required == ["ubuntu-latest py3.10", "ubuntu-latest py3.12", "windows-latest py3.11"]
    names = [job["name"] for job in _workflow("change-check.yml")["jobs"].values()]
    assert names == ["change-check"]


def test_the_doc_shows_another_repository_a_caller_that_can_only_read():
    doc = (ROOT / "docs" / "CHANGE-CHECK.md").read_text(encoding="utf-8")
    (block,) = re.findall(r"```yaml\n(.*?)```", doc, re.DOTALL)
    caller = yaml.safe_load(block)
    assert caller[True] == {"pull_request": None}
    assert caller["permissions"] == {"contents": "read"}
    (job,) = caller["jobs"].values()
    path = (WORKFLOWS / "change-check.yml").relative_to(ROOT).as_posix()
    assert job == {"uses": f"Bryancruzcb/network-change-validator/{path}@main"}
