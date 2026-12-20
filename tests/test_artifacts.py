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


# Average glyph width as a share of the font size, for DejaVu Sans, the widest of the fonts the
# SVG's sans-serif stack falls back to that were measured. An estimate, not a layout engine.
REGULAR_WIDTH, BOLD_WIDTH = 0.52, 0.60


def test_no_line_of_the_lab_svg_runs_past_its_right_edge(root, tmp_path):
    """An estimate taken from DejaVu Sans: start x + characters x font size x 0.52 (0.60 for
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
    one row per case. Nothing else ties a newly published run to the renderer or the README."""
    renderer = _renderer(root)
    published = {path.relative_to(root).as_posix() for path in (root / "fixtures").glob("lab-*/*/pre")}
    rendered = {case.pre.relative_to(renderer.ROOT).as_posix() for case, _, _ in renderer.LAB_RUNS}
    assert rendered == published
    readme = (root / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("### Live lab") :]
    table = section[section.index("| Date | Change |") :].split("\n\n")[0]
    rows = [line for line in table.splitlines() if re.match(r"\| \d{4}-\d{2}-\d{2} ", line)]
    assert len(rows) == len(renderer.LAB_RUNS)
