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
    one row per case, in the same order, each ending with a link to that case's report. Nothing
    else ties a newly published run to the renderer or the README."""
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


# What ncv.report._escape adds to a Markdown cell, undone. The README shows the demo report without
# those backslashes, so it reads `V_ADJ` where docs/artifacts/demo-report.md has `V\_ADJ`.
MARKDOWN_ESCAPE = re.compile(r"\\([\\`*_\[\]|#])")


def _demo_report(root):
    art = root / "docs" / "artifacts"
    report = json.loads((art / "demo-report.json").read_text(encoding="utf-8"))
    return report, (art / "demo-report.md").read_text(encoding="utf-8")


def test_the_readme_shows_the_demo_report_ncv_wrote(root):
    """The README's demo report block is docs/artifacts/demo-report.md without its Markdown
    escapes, and the sentence above the chart gives that report's count and its count per policy."""
    report, markdown = _demo_report(root)
    readme = (root / "README.md").read_text(encoding="utf-8")
    shown = re.search(r"```markdown\n(.*?)```", readme, re.S)
    assert shown and shown.group(1) == MARKDOWN_ESCAPE.sub(r"\1", markdown)
    counts = ", ".join(f"`{policy}` {count}" for policy, count in report["by_policy"].items())
    assert f"That run produced **{report['finding_count']} findings** —\n{counts}:" in readme


def test_every_policy_the_demo_reports_has_a_readme_row_and_a_chip_color(root):
    """The demo gives a finding of every policy, so its report lists them all, in the order ncv
    checks them. The README's policy table and the renderer's palette must list the same ones in
    that order: a policy missing from PALETTE still renders, as a slate chip, with no error."""
    report, _ = _demo_report(root)
    readme = (root / "README.md").read_text(encoding="utf-8")
    table = readme[readme.index("| Policy | Question it answers |") :].split("\n\n")[0]
    assert re.findall(r"^\| `(V_[A-Z]+)` \|", table, re.M) == list(report["by_policy"])
    assert list(_renderer(root).PALETTE) == list(report["by_policy"])


def test_the_artifact_notes_give_the_demo_count(root):
    report, _ = _demo_report(root)
    notes = (root / "docs" / "artifacts" / "SOURCE.md").read_text(encoding="utf-8")
    documented = re.search(
        r"--intent intents/demo\.yaml --report \S+\n# exit 1, finding_count (\d+)\n", notes
    )
    assert documented and int(documented.group(1)) == report["finding_count"]
