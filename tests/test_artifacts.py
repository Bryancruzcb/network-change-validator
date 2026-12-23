"""docs/artifacts: the reports ncv writes for the committed fixtures, and the SVG summaries and
the animation drawn from them.

The README shows these files, so they must stay what the current code produces. The test
rebuilds them with scripts/render_artifacts.py and compares every file, which fails when a
change to ncv, a fixture, or the renderer leaves a checked-in copy behind. Rebuild with
`python3 scripts/render_artifacts.py`.
"""

from __future__ import annotations

import html
import importlib.util
import json
import re
import shutil
import sys
from xml.etree import ElementTree

import pytest
from conftest import ROOT

from ncv.cli import main
from ncv.intent import load_intent
from ncv.policy import POLICY_IDS
from ncv.report import report_texts
from ncv.unchecked import (
    ConfigNotCompared,
    InterfaceChanges,
    InterfacesNotCompared,
    Missing,
    NotChecked,
    StatusChange,
)


def _renderer(root):
    path = root / "scripts" / "render_artifacts.py"
    spec = importlib.util.spec_from_file_location("render_artifacts", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolves the script's annotations through it
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Every file the renderer makes, built once for this module."""
    return _renderer(ROOT).build_artifacts(tmp_path_factory.mktemp("artifacts"))


def test_checked_in_artifacts_are_what_the_code_produces(root, built):
    art = root / "docs" / "artifacts"
    assert sorted([*built, "SOURCE.md"]) == sorted(path.name for path in art.iterdir())
    for name, content in built.items():
        checked_in = (art / name).read_text(encoding="utf-8")
        assert content == checked_in, (
            f"docs/artifacts/{name} is stale: run python3 scripts/render_artifacts.py"
        )


# Glyph width as a share of the font size, for DejaVu Sans, the widest of the fonts the SVG's
# sans-serif stack falls back to that were measured. Summing that font's advance widths over each
# line of the chart built on 2026-12-19 gave shares from 0.50 to 0.534 for regular text and from
# 0.59 to 0.622 for bold (Segoe UI: at most 0.47 and 0.53). The two numbers round the largest up,
# so for those lines the estimate is an upper bound in that font. It is still an estimate, not a
# layout engine: a line of wider letters could measure more.
REGULAR_WIDTH, BOLD_WIDTH = 0.54, 0.63


@pytest.mark.parametrize("name", ["lab-findings.svg", "demo-animation.svg"])
def test_no_line_of_a_picture_runs_past_its_right_edge(built, name):
    """An estimate taken from DejaVu Sans: start x + characters x font size x 0.54 (0.63 for
    bold) stays within the SVG's width. Only start-anchored lines are checked; a line with a
    `text-anchor` is placed by its middle or end, which this estimate does not model. A line with a
    `textLength` is drawn at that length in any font, so its end needs no estimate."""
    svg = built[name]
    width = int(re.search(r'viewBox="0 0 (\d+) ', svg).group(1))
    lines = re.findall(r"<text ([^>]*)>(.*?)</text>", svg)
    assert lines
    for attributes, text in lines:
        if "text-anchor=" in attributes:
            continue
        x = float(re.search(r'\bx="([\d.]+)"', attributes).group(1))
        size = float(re.search(r'font-size="([\d.]+)"', attributes).group(1))
        share = BOLD_WIDTH if 'font-weight="700"' in attributes else REGULAR_WIDTH
        fixed = re.search(r'textLength="([\d.]+)"', attributes)
        end = x + (float(fixed.group(1)) if fixed else len(html.unescape(text)) * size * share)
        assert end <= width, (round(end), text)


def _shown(svg):
    """The animation's texts in the order they are drawn: (whether it is monospace, the text)."""
    texts = ElementTree.fromstring(svg.encode()).iter("{http://www.w3.org/2000/svg}text")
    return [("monospace" in text.get("font-family"), text.text) for text in texts]


def test_the_animation_shows_what_the_two_demo_commands_print_and_write(
    root, built, tmp_path, monkeypatch, capsys
):
    """Both commands are lines of the README and of docs/artifacts/SOURCE.md. They run here through
    main(), in a folder of their own. What the animation shows in a terminal's font is each command
    and every line it printed, in order, and nothing else. Neither command prints an error line, which
    a terminal would show and the picture would not. Its other words hold each exit code, and between
    the two commands each finding of the first one's report, in the report's order."""
    readme = (root / "README.md").read_text(encoding="utf-8").splitlines()
    notes = (root / "docs" / "artifacts" / "SOURCE.md").read_text(encoding="utf-8")
    shutil.copytree(root / "fixtures" / "pre", tmp_path / "fixtures" / "pre")
    shutil.copytree(root / "fixtures" / "post", tmp_path / "fixtures" / "post")
    shutil.copytree(root / "intents", tmp_path / "intents")
    monkeypatch.chdir(tmp_path)
    renderer = _renderer(root)
    terminal, codes = [], []
    for command, _ in renderer.DEMO_COMMANDS:
        assert command in readme and f"\n{command}\n" in notes
        python, dash_m, ncv, *arguments = command.split()
        assert [python, dash_m, ncv] == ["python3", "-m", "ncv"]
        codes.append(main(arguments))
        printed = capsys.readouterr()
        assert printed.err == "", command
        terminal += ["$", command, *printed.out.replace("\\\\", "/").splitlines()]
    assert codes == [1, 0]
    shown = _shown(built["demo-animation.svg"])
    assert [text for monospace, text in shown if monospace] == terminal
    words = [text for monospace, text in shown if not monospace]
    ends = [next(i for i, text in enumerate(words) if text.startswith(f"exit code {c}: ")) for c in codes]
    report = json.loads((tmp_path / "output" / "demo" / "report.json").read_text(encoding="utf-8"))
    rows = [text for f in report["findings"] for text in (f["policy_id"], f["device"], f["why"])]
    # between the two exit codes: the second heading, the findings, and the third heading
    assert words[ends[0] + 2 : ends[1] - 1] == rows
    # the picture's last line says what in it is real and what is staged, and so do the notes
    assert all(part in words[-1] for part in ("are real", "made up", "staged"))
    assert "What is staged: the typing, the pauses" in " ".join(notes.split())


def test_the_animation_fills_up_and_then_rests_on_a_frame_that_holds_all_of_it(root, built):
    """Read from the file's own CSS. What appears stays: no element is hidden again before the loop
    starts over. Things appear in the order they are drawn. The full picture then stands for at least
    a third of the loop, and the loop is under a minute. Each command is typed from the moment it
    appears, one step for each of its characters, and its answer comes only after the last one.
    Without its animations, as for a reader who asks for reduced motion, the file shows everything:
    only the two covers that the typing takes away are transparent then."""
    renderer = _renderer(root)
    svg = built["demo-animation.svg"]
    style = re.search(r"<style>(.*)</style>", svg).group(1)
    assert style.startswith(f"[class]{{animation:{renderer.LOOP}s step-end infinite}}")
    assert style.endswith("@media (prefers-reduced-motion:reduce){[class]{animation:none}}")
    keyframes = dict(re.findall(r"@keyframes (\w+)\{(.*?\})\}", style))
    drawn = re.findall(r'<(\w+) ([^>]*)class="(\w+)"', svg)
    assert {name for _, _, name in drawn} == set(keyframes)
    covers = [name for _, attributes, name in drawn if 'opacity="0"' in attributes]
    assert len(covers) == len(renderer.DEMO_COMMANDS) and svg.count("opacity=") == len(covers)
    starts, typed = [], []
    for _, _, name in drawn:
        if name in covers:
            begin, steps, end = re.fullmatch(
                r"0%\{opacity:1\}([\d.]+)%\{opacity:1;transform:none;animation-timing-function:steps\((\d+)\)\}"
                r"([\d.]+)%,to\{opacity:1;transform:scaleX\(0\)\}",
                keyframes[name],
            ).groups()
            # a cover is drawn right after its command, and the next thing to appear is the answer
            assert float(begin) / 100 * renderer.LOOP == starts[-1]
            typed.append((int(steps), float(end) / 100 * renderer.LOOP, len(starts)))
        else:
            only = re.fullmatch(r"0%\{opacity:0\}([\d.]+)%\{opacity:1\}", keyframes[name])
            starts.append(float(only.group(1)) / 100 * renderer.LOOP)
    assert [steps for steps, _, _ in typed] == [len(command) for command, _ in renderer.DEMO_COMMANDS]
    assert all(starts[answer - 1] < end < starts[answer] for _, end, answer in typed)
    assert starts == sorted(starts)
    assert starts[-1] <= renderer.LOOP * 2 / 3 and renderer.LOOP < 60
    notes = (root / "docs" / "artifacts" / "SOURCE.md").read_text(encoding="utf-8")
    assert f"One loop lasts {renderer.LOOP} seconds." in " ".join(notes.split())


def test_the_animation_needs_nothing_but_itself(built):
    """GitHub serves a repository's SVG with `default-src 'none'; style-src 'unsafe-inline'`, and an
    image in a page runs no script and fetches nothing. So the file holds its own style and no more."""
    svg = built["demo-animation.svg"].replace('xmlns="http://www.w3.org/2000/svg"', "", 1)
    assert not re.search(r"<script|href|url\(|@import|@font-face|https?:|\son\w+=", svg)


def test_the_readme_opens_with_the_animation_and_its_text_alternative(root, built):
    """The image's alternative text is the label inside the file, which the renderer writes from the
    two runs. So the counts and exit codes a screen reader gives cannot fall behind."""
    readme = (root / "README.md").read_text(encoding="utf-8")
    label = html.unescape(re.search(r'aria-label="([^"]+)"', built["demo-animation.svg"]).group(1))
    first = re.search(r"!\[([^\]]*)\]\(([^)]+)\)", readme)
    assert first.groups() == (label, "docs/artifacts/demo-animation.svg")
    assert first.start() < readme.index("\n## ")


def _anchors(text):
    """The anchor GitHub gives each heading: lower case, spaces as hyphens, other marks dropped."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return {
        re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")
        for heading in re.findall(r"^#+ (.+)$", text, re.M)
    }


@pytest.mark.parametrize(
    "name",
    [
        "README.md",
        "docs/ALWAYS-ON.md",
        "docs/CHANGE-CHECK.md",
        "docs/EXPLAIN.md",
        "docs/LIVE.md",
        "docs/PREDICTED-RUN.md",
        "docs/artifacts/SOURCE.md",
    ],
)
def test_every_link_to_a_file_or_a_heading_of_this_repository_leads_somewhere(root, name):
    page = root / name
    links = re.findall(r"\]\(([^)\s]+)\)", page.read_text(encoding="utf-8"))
    local = [link for link in links if not re.match(r"[a-z]+:", link)]
    assert local
    for link in local:
        path, _, anchor = link.partition("#")
        target = (page.parent / path).resolve() if path else page
        assert target.exists(), link
        if anchor:
            assert anchor in _anchors(target.read_text(encoding="utf-8")), link


def test_every_lab_run_in_the_fixtures_is_rendered_and_has_a_readme_row(root):
    """A run's evidence is a fixtures/lab-<day>/<run>/pre directory. Each one is a LAB_RUNS case,
    so its report and its block in lab-findings.svg are built, and the README's live-lab table has
    one row per case, in the same order, each starting with that case's day and ending with a link
    to its report. Nothing else ties a newly published run to the renderer or the README."""
    renderer = _renderer(root)
    published = {path.relative_to(root).as_posix() for path in (root / "fixtures").glob("lab-*/*/pre")}
    rendered = {case.pre.relative_to(renderer.ROOT).as_posix() for case, _, _ in renderer.LAB_RUNS}
    assert rendered == published
    readme = (root / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("### Live lab") :]
    table = section[section.index("| Date | Change |") :].split("\n\n")[0]
    rows = [line for line in table.splitlines() if re.match(r"\| \d{4}-\d{2}-\d{2} ", line)]
    assert len(rows) == len(renderer.LAB_RUNS)
    linked = [re.search(r"\[report\]\(docs/artifacts/([^)]+)\.md\) \|$", row) for row in rows]
    assert [link and link.group(1) for link in linked] == [case.name for case, _, _ in renderer.LAB_RUNS]
    assert [row.split()[1] for row in rows] == [
        case.pre.parents[1].name.removeprefix("lab-") for case, _, _ in renderer.LAB_RUNS
    ]


def test_every_srlinux_run_is_rendered_and_named_where_the_docs_speak_of_it(root):
    """A run of the SR Linux lab is a fixtures/srlinux-<day> folder. The renderer has a case for it, the
    README's SR Linux section has its row and links its note, docs/artifacts/SOURCE.md has its command with
    the finding count, its file row, and its link, and the pages that say what was recorded name it."""
    case = _renderer(root).SRLINUX_RUN
    folders = [path.name for path in (root / "fixtures").glob("srlinux-*")]
    assert folders == [case.pre.parent.name] and case.name == f"{folders[0]}-post"
    folder = f"fixtures/{folders[0]}"
    readme, explain, live, artifacts, lab_readme, srl_readme = (
        (root / name).read_text(encoding="utf-8") for name in (*DAY_LISTS, "scripts/lab/srlinux/README.md")
    )
    section = readme[readme.index("### Nokia SR Linux lab") : readme.index("## How the pieces fit")]
    assert f"[{folder}]({folder}/SOURCE.md)" in section
    (row,) = re.findall(r"^\| \d{4}-\d{2}-\d{2} \|.*$", section, re.M)
    assert row.startswith(f"| {folders[0].removeprefix('srlinux-')} |")
    assert f"exit 1, {case.findings} findings: " in row
    assert row.endswith(f"[report](docs/artifacts/{case.name}.md) |")
    intent = f"--intent {folder}/intent-srlinux.yaml"
    words = (f"python3 -m ncv diff {folder}/pre", f"{folder}/post", intent, "--report ")
    command = re.escape(" \\\n  ".join(words))
    documented = re.search(command + r"\S+\n# exit 1, finding_count (\d+)\n", artifacts)
    assert documented and int(documented.group(1)) == case.findings
    assert f"| `{case.name}.*` |" in artifacts
    assert f"[{folder}/SOURCE.md](../../{folder}/SOURCE.md)" in artifacts
    assert f"`{folder}`" in explain and f"(../{folder}/SOURCE.md)" in live
    assert f"`{folder}`" in lab_readme and f"[{folder}](../../../{folder}/SOURCE.md)" in srl_readme


DAY_LISTS = (
    "README.md",
    "docs/EXPLAIN.md",
    "docs/LIVE.md",
    "docs/artifacts/SOURCE.md",
    "scripts/lab/README.md",
)


def test_every_fixture_day_and_rendered_run_is_named_where_the_docs_list_them(root):
    """A new fixtures/lab-<day> has to join each list of the days: the SOURCE.md links in the README
    and in docs/artifacts/SOURCE.md, and the lists in docs/EXPLAIN.md, docs/LIVE.md, and the opening
    of scripts/lab/README.md. Each LAB_RUNS case has its command in docs/artifacts/SOURCE.md, with
    the finding count the case must produce, and its row in the file table there. This holds the
    lists only: the sentences around them are still for a reader to check."""
    renderer = _renderer(root)
    readme, explain, live, artifacts, lab_readme = (
        (root / name).read_text(encoding="utf-8") for name in DAY_LISTS
    )
    recorded = re.search(r"\nThe ([\d, and-]+) runs are recorded that way\.", live)
    assert recorded, "docs/LIVE.md no longer lists the recorded days"
    days = sorted(path.name for path in (root / "fixtures").glob("lab-*") if path.is_dir())
    assert days == sorted({case.pre.parents[1].name for case, _, _ in renderer.LAB_RUNS})
    for day in days:
        date = day.removeprefix("lab-")
        assert (root / "fixtures" / day / "SOURCE.md").is_file(), day
        assert f"[fixtures/{day}](fixtures/{day}/SOURCE.md)" in readme, day
        assert f"[fixtures/{day}/SOURCE.md](../../fixtures/{day}/SOURCE.md)" in artifacts, day
        assert f"`fixtures/{day}`" in explain, day
        assert date in recorded.group(1), day
        assert date in lab_readme.split("\n\n")[1], day
    for case, _, _ in renderer.LAB_RUNS:
        pre, post, intent = (
            path.relative_to(renderer.ROOT).as_posix() for path in (case.pre, case.post, case.intent)
        )
        command = re.escape(f"python3 -m ncv diff {pre} \\\n  {post} \\\n  --intent {intent} \\\n  --report ")
        documented = re.search(command + r"\S+\n# exit 1, finding_count (\d+)\n", artifacts)
        assert documented and int(documented.group(1)) == case.findings, case.name
        assert f"| `{case.name}.*` |" in artifacts, case.name


def _demo_report(root):
    art = root / "docs" / "artifacts"
    report = json.loads((art / "demo-report.json").read_text(encoding="utf-8"))
    return report, (art / "demo-report.md").read_text(encoding="utf-8")


def test_the_readme_shows_the_demo_report_ncv_wrote(root):
    """The README's demo report block is docs/artifacts/demo-report.md, byte for byte, and the
    sentence above the chart gives that report's count and its count per policy. No backslash is in
    the file, so it reads the same as it is and as a renderer shows it."""
    report, markdown = _demo_report(root)
    assert "| `V_ADJ` | `r1` | ospf.neighbors.`10.0.12.2` |" in markdown and "\\" not in markdown
    readme = (root / "README.md").read_text(encoding="utf-8")
    shown = re.search(r"```markdown\n(.*?)```", readme, re.S)
    assert shown and shown.group(1) == markdown
    counts = ", ".join(f"`{policy}` {count}" for policy, count in report["by_policy"].items())
    assert f"That run produced **{report['finding_count']} findings** —\n{counts}:" in readme


def test_the_readme_shows_one_finding_of_the_demo_json_and_names_the_keys_of_its_parts(root):
    """The README's JSON excerpt is one finding of docs/artifacts/demo-report.json, with every key
    in the same order. The text after it names `why_parts` and the two keys its entries have."""
    report, _ = _demo_report(root)
    readme = (root / "README.md").read_text(encoding="utf-8")
    link = "From [docs/artifacts/demo-report.json](docs/artifacts/demo-report.json):"
    shown = re.search(r"```json\n(.*?)```\n\n(.*?)\n\n", readme[readme.index(link) :], re.S)
    assert shown
    findings = [json.dumps(finding) for finding in report["findings"]]
    assert json.dumps(json.loads(shown.group(1))) in findings
    keys = {key for finding in report["findings"] for entry in finding["why_parts"] for key in entry}
    assert keys == {"words", "value"}
    assert [key for key in ("why_parts", "why", *keys) if f"`{key}`" not in shown.group(2)] == []


def test_every_policy_has_a_readme_row_and_a_chip_color_and_the_demo_fires_each_one(root):
    """POLICY_IDS lists the policies in the order ncv checks them. The README's policy table and
    the renderer's palette list the same ones in that order: a policy missing from PALETTE still
    renders, as a slate chip, with no error. The demo gives a finding of every policy, so its
    report counts them all, in that order too."""
    report, _ = _demo_report(root)
    readme = (root / "README.md").read_text(encoding="utf-8")
    table = readme[readme.index("| Policy | Question it answers |") :].split("\n\n")[0]
    assert re.findall(r"^\| `(V_[A-Z]+)` \|", table, re.M) == list(POLICY_IDS)
    assert list(_renderer(root).PALETTE) == list(POLICY_IDS)
    assert list(report["by_policy"]) == list(POLICY_IDS)


def test_every_policy_id_in_a_checked_in_report_or_an_expect_file_is_one_of_the_five(root):
    """An expect file is read before a lab session, so a typo in its policy field fails here
    first. A line's first field is its policy, once a `#` comment is cut off, except in a line that
    predicts a note or gives a reason: its first field is NOTE or WHY, and check_findings.py holds it
    to a known form."""
    reports = sorted((root / "docs" / "artifacts").glob("*.json"))
    expect_files = sorted(
        [*(root / "fixtures").glob("*/expect-*.txt"), *(root / "scripts" / "lab").rglob("expect-*.txt")]
    )
    assert len(reports) == 15 and len(expect_files) == 18
    seen = {}
    for path in reports:
        report = json.loads(path.read_text(encoding="utf-8"))
        seen[path.name] = {f["policy_id"] for f in report["findings"]} | set(report["by_policy"])
    for path in expect_files:
        lines = path.read_text(encoding="utf-8").splitlines()
        seen[path.relative_to(root).as_posix()] = {
            line.split("#", 1)[0].split()[0] for line in lines if line.split("#", 1)[0].split()
        } - {"NOTE", "WHY"}
    assert {name: sorted(ids - set(POLICY_IDS)) for name, ids in seen.items()} == dict.fromkeys(seen, [])
    assert all(seen.values())


# The runs the hand-written sentences about every run were last reread for. When a run is added,
# reread R3_SENTENCE and IMAGES_SENTENCE in scripts/render_artifacts.py and README_SENTENCES
# below, then add it here.
SENTENCES_WRITTEN_FOR = [
    "lab-2026-09-12-routes-post",
    "lab-2026-09-12-ospf-post",
    "lab-2026-09-18-bgp-post",
    "lab-2026-11-20-bgp-holdtimer-post",
    "lab-2026-11-21-ospf-deadtimer-post",
    "lab-2026-11-21-ibgp-post",
    "lab-2026-11-21-bgp-vrf-post",
    "lab-2026-11-21-second-platform-iosv-post",
    "lab-2026-12-19-second-platform-cat8000v-post",
    "lab-2026-12-20-second-platform-cat8000v-post",
    "lab-2026-12-22-admin-state-post",
    "lab-2026-12-22-second-platform-cat8000v-post",
    "lab-2026-12-22-link-stop-post",
    "srlinux-2026-12-23-post",
]
COUNT_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
TIMES = {1: "once", 2: "twice", 3: "three times", 4: "four times", 5: "five times"}
# The one run that took no restored capture: its script starts the link again and compares no more.
NO_RESTORED = "fixtures/lab-2026-12-22/link-stop"
# Pairs of captures that are no run, because nobody here changed anything between the two: one router read
# over two paths, and a shared Cisco switch read twice.
PAIRS_WITH_NO_CHANGE = {
    "fixtures/lab-2026-12-22/r3-ssh": {"console", "ssh"},
    "fixtures/always-on-2026-12-23": {"first", "second"},
}


def test_the_lab_charts_three_written_sentences_match_the_fixtures_and_were_reread_for_every_run(root):
    """The header says how many runs have R3, on which image, and which comparisons were clean, and
    the footer names the IOS versions. All are written by hand. The count is the runs whose intent
    lists R3, each image is told by the version line of R3's published pre capture, and the footer's
    numbers are the version lines of every router. The run the header says took no restored capture is
    the one with none."""
    renderer = _renderer(root)
    assert [case.name for case in renderer.CASES[1:]] == SENTENCES_WRITTEN_FOR, (
        "reread R3_SENTENCE, IMAGES_SENTENCE, and README_SENTENCES, then update this list"
    )
    versions, r3 = set(), []
    for case, _, _ in renderer.LAB_RUNS:
        config = json.loads((case.pre / "config.json").read_text(encoding="utf-8"))
        assert ("R3" in config) == ("R3" in load_intent(case.intent).devices), case.name
        for device, node in config.items():
            found = re.findall(r"^version (\S+)$", node["running"], re.M)
            versions |= set(found)
            r3 += found if device == "R3" else []
    on_iosv, on_cat8000v = TIMES[r3.count("15.9")], TIMES[r3.count("17.15")]
    said = f"{COUNT_WORDS[len(r3)]} runs have R3 too: IOSv {on_iosv}, Catalyst 8000V {on_cat8000v}."
    assert renderer.R3_SENTENCE.lower() == said.lower()
    without = [
        case.pre.parent.relative_to(renderer.ROOT).as_posix()
        for case, _, _ in renderer.LAB_RUNS
        if not (case.pre.parent / "restored").is_dir()
    ]
    assert without == [NO_RESTORED]
    assert renderer.CLEAN_SENTENCE.endswith(" link stop took no restored capture.")
    assert versions == {"17.15", "15.9"}
    assert set(re.findall(r"\d+\.\d+", renderer.IMAGES_SENTENCE)) == versions
    svg = (root / "docs" / "artifacts" / "lab-findings.svg").read_text(encoding="utf-8")
    for sentence in (renderer.R3_SENTENCE, renderer.CLEAN_SENTENCE, renderer.IMAGES_SENTENCE):
        assert html.escape(sentence) in svg, sentence


# What the README says of every published run at once: "What is proven" and "What it is not" in its
# summary, and one line under "What the lab evidence covers, and what it does not". And what it says of
# every run in the Cisco sandbox: the live-lab link in the summary, and the lab chart's alternative text.
README_SENTENCES = (
    "Each run made one change. `ncv` found nothing before it and named the rules that failed after it."
    " All but one took one more capture after the change was undone, and `ncv` found nothing there.",
    "The live evidence comes from two simulated labs, one virtual switch that Cisco shares with everyone, and"
    " two vendors, Cisco and Nokia, not from real hardware or a company's network. One of the labs is two"
    " containers on one PC.",
    ": every run in the Cisco sandbox, with its report.",
    "![Findings ncv wrote from the sanitized captures of every run in the Cisco sandbox]"
    "(docs/artifacts/lab-findings.svg)",
    "Two simulated labs, a Cisco sandbox and two Nokia containers on one PC, and one shared Cisco switch."
    " Every capture in the sandbox but one went through the CML console server. The one other read R3 over"
    " SSH. The Nokia routers were read over HTTPS from the same PC, and the switch over SSH at its public"
    " address.",
)


def test_what_the_readme_says_of_every_run_holds_for_every_capture_in_the_fixtures(root, tmp_path, capsys):
    """A capture is a directory under fixtures/ that holds a SOURCE.json, whatever its parent is
    called, so a run from another lab or with other steps counts here too. Every one belongs to a
    LAB_RUNS case, all from the one DevNet lab, or to SRLINUX_RUN, or is in PAIRS_WITH_NO_CHANGE, which
    holds no run. Each run has a pre, a post, and, but for one, a restored capture. Compared with the run's
    pre capture, only post gives findings. That each run made one change, and the two labs, are read by a
    person: see SENTENCES_WRITTEN_FOR."""
    readme = " ".join((root / "README.md").read_text(encoding="utf-8").split())
    assert [sentence for sentence in README_SENTENCES if sentence not in readme] == []
    published = {}
    for path in (root / "fixtures").rglob("SOURCE.json"):
        published.setdefault(path.parents[1].relative_to(root).as_posix(), set()).add(path.parent.name)
    cases = _renderer(root).CASES[1:]
    runs = {case.pre.parent.relative_to(root).as_posix() for case in cases}
    stages = {run: {"pre", "post"} if run == NO_RESTORED else {"pre", "post", "restored"} for run in runs}
    assert published == stages | PAIRS_WITH_NO_CHANGE, (
        "a published run has no case in the renderer or has other captures: reread README_SENTENCES"
    )
    for case in cases:
        codes = {}
        captures = [path.name for path in case.pre.parent.iterdir() if path.is_dir()]
        for capture in captures:
            after = str(case.pre.parent / capture)
            report = str(tmp_path / case.name / capture)
            codes[capture] = main(
                ["diff", str(case.pre), after, "--intent", str(case.intent), "--report", report]
            )
        assert codes == {capture: int(capture == "post") for capture in captures}, case.name
    capsys.readouterr()


def _quoted(text):
    """A text as the README quotes it in a code span: in single backticks, or, when it holds a
    backtick itself, in two with a space inside each end."""
    return f"`` {text} ``" if "`" in text else f"`{text}`"


def test_the_readme_gives_every_wording_of_the_notes_and_every_key_under_not_checked(root):
    """The README quotes what a reader can meet in a report: each "not compared" line, for one
    device and for every device, by the snapshot that lacks the data, the counters mark, and the
    count of interfaces with no status. It names each key under `not_checked` and each key of a
    listed interface. The wordings and keys are read from reports built here, so a new one fails
    this test until the README has it."""
    readme = " ".join((root / "README.md").read_text(encoding="utf-8").split())
    said, keys = set(), set()
    for missing in Missing:
        for devices in (("R1",), ("R1", "R3")):
            config = tuple(ConfigNotCompared(device, missing) for device in devices)
            interfaces = tuple(InterfacesNotCompared(device, missing) for device in devices)
            report_json, report_md = report_texts("readme", [], NotChecked((), config, interfaces))
            said |= set(re.findall(r"not compared \([^)]*\)", report_md))
            keys |= set(json.loads(report_json)["not_checked"])
    assert len(said) == 12
    marked = StatusChange("Ethernet0/3", "up", "down", counters_rule=True)
    for entry in (InterfaceChanges("R3", (), unreported=2), InterfaceChanges("R1", (marked,))):
        report_json, report_md = report_texts("readme", [], NotChecked((), (), (entry,)))
        said.add(report_md.split("\n")[-4].strip(" -").removeprefix("`Ethernet0/3`: was `up`, is `down` "))
        for changes in json.loads(report_json)["not_checked"]["interface_status"].values():
            keys |= {key for change in changes.values() for key in change}
    assert said >= {
        "`R3`: 0 (2 with no status in either snapshot could not be compared)",
        "(a rule checks its counters, not its status)",
    }
    assert sorted(text for text in said if _quoted(text) not in readme) == []
    assert len(keys) == 10 and sorted(key for key in keys if f"`{key}`" not in readme) == []


def test_the_artifact_notes_give_the_demo_count(root):
    report, _ = _demo_report(root)
    notes = (root / "docs" / "artifacts" / "SOURCE.md").read_text(encoding="utf-8")
    documented = re.search(
        r"--intent intents/demo\.yaml --report \S+\n# exit 1, finding_count (\d+)\n", notes
    )
    assert documented and int(documented.group(1)) == report["finding_count"]
