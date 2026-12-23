"""docs/artifacts: the reports ncv writes for the committed fixtures, and the SVG summaries
drawn from them.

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
import sys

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


def test_checked_in_artifacts_are_what_the_code_produces(root, tmp_path):
    built = _renderer(root).build_artifacts(tmp_path)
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


def test_no_line_of_the_lab_svg_runs_past_its_right_edge(root, tmp_path):
    """An estimate taken from DejaVu Sans: start x + characters x font size x 0.54 (0.63 for
    bold) stays within the SVG's width. Only start-anchored lines are checked; a line with a
    `text-anchor` is placed by its middle or end, which this estimate does not model."""
    renderer = _renderer(root)
    svg = renderer.build_artifacts(tmp_path)["lab-findings.svg"]
    lines = re.findall(r"<text ([^>]*)>(.*?)</text>", svg)
    assert lines
    for attributes, text in lines:
        if "text-anchor=" in attributes:
            continue
        x = float(re.search(r'\bx="([\d.]+)"', attributes).group(1))
        size = float(re.search(r'font-size="([\d.]+)"', attributes).group(1))
        share = BOLD_WIDTH if 'font-weight="700"' in attributes else REGULAR_WIDTH
        end = x + len(html.unescape(text)) * size * share
        assert end <= renderer.WIDTH, (round(end), text)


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
    predicts a note: its first field is NOTE, and check_findings.py holds it to a known form."""
    reports = sorted((root / "docs" / "artifacts").glob("*.json"))
    expect_files = sorted(
        [*(root / "fixtures").glob("lab-*/expect-*.txt"), *(root / "scripts" / "lab").glob("expect-*.txt")]
    )
    assert len(reports) == 11 and len(expect_files) == 11
    seen = {}
    for path in reports:
        report = json.loads(path.read_text(encoding="utf-8"))
        seen[path.name] = {f["policy_id"] for f in report["findings"]} | set(report["by_policy"])
    for path in expect_files:
        lines = path.read_text(encoding="utf-8").splitlines()
        seen[path.name] = {
            line.split("#", 1)[0].split()[0] for line in lines if line.split("#", 1)[0].split()
        } - {"NOTE"}
    assert {name: sorted(ids - set(POLICY_IDS)) for name, ids in seen.items()} == dict.fromkeys(seen, [])
    assert all(seen.values())


# The runs the chart's two hand-written sentences were last reread for. When a run is added,
# reread R3_SENTENCE and IMAGES_SENTENCE in scripts/render_artifacts.py, then add it here.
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
]
COUNT_WORDS = {2: "two", 3: "three", 4: "four", 5: "five"}


def test_the_lab_charts_two_written_sentences_match_the_fixtures_and_were_reread_for_every_run(root):
    """The header says which runs add R3, and the footer names the IOS versions. Both are written
    by hand. The runs whose intent lists R3 must be the last ones, as many as the header says, and
    the version lines of every published pre capture must give the footer's version numbers."""
    renderer = _renderer(root)
    assert [case.name for case, _, _ in renderer.LAB_RUNS] == SENTENCES_WRITTEN_FOR, (
        "reread R3_SENTENCE and IMAGES_SENTENCE, then update this list"
    )
    with_r3 = ["R3" in load_intent(case.intent).devices for case, _, _ in renderer.LAB_RUNS]
    count = sum(with_r3)
    assert with_r3 == [False] * (len(with_r3) - count) + [True] * count
    assert renderer.R3_SENTENCE.startswith(f"The last {COUNT_WORDS[count]} runs add R3: ")
    versions = set()
    for case, _, _ in renderer.LAB_RUNS:
        config = json.loads((case.pre / "config.json").read_text(encoding="utf-8"))
        for node in config.values():
            versions |= set(re.findall(r"^version (\S+)$", node["running"], re.M))
    assert versions == {"17.15", "15.9"}
    assert set(re.findall(r"\d+\.\d+", renderer.IMAGES_SENTENCE)) == versions
    svg = (root / "docs" / "artifacts" / "lab-findings.svg").read_text(encoding="utf-8")
    assert html.escape(renderer.R3_SENTENCE) in svg and html.escape(renderer.IMAGES_SENTENCE) in svg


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
