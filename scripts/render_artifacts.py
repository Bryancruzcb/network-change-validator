#!/usr/bin/env python3
"""Rebuild docs/artifacts from the committed fixtures.

    python3 scripts/render_artifacts.py

Runs `ncv diff` from this checkout's src/ on the demo pair and on every recorded run (see LAB_RUNS and
SRLINUX_RUN), copies each report into docs/artifacts, and draws the two SVG summaries from those
reports. It also runs the demo's two commands as a reader would, and draws the animation at
the top of the README from what they print and from the report they write. The files come out
byte for byte the same on every platform, and tests/test_artifacts.py fails when a checked-in
file falls behind what this builds.
"""

from __future__ import annotations

import html
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "docs" / "artifacts"
FIXTURES = ROOT / "fixtures"

SANS = "ui-sans-serif, system-ui, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, monospace"
WIDTH = 980
PALETTE = {
    "V_ADJ": "#b45309",
    "V_ROUTE": "#1d4ed8",
    "V_ERR": "#b91c1c",
    "V_OPER": "#0f766e",
    "V_DRIFT": "#6d28d9",
}


@dataclass(frozen=True)
class Case:
    """One `ncv diff` whose report is checked in, and the finding count it must produce."""

    name: str
    pre: Path
    post: Path
    intent: Path
    findings: int


def lab_case(day: str, run: str, intent: str, findings: int) -> Case:
    lab = FIXTURES / f"lab-{day}"
    return Case(f"lab-{day}-{run}-post", lab / run / "pre", lab / run / "post", lab / intent, findings)


DEMO = Case("demo-report", FIXTURES / "pre", FIXTURES / "post", ROOT / "intents" / "demo.yaml", 9)
# (case, title, the one change the operator made)
LAB_RUNS = (
    (
        lab_case("2026-09-12", "routes", "intent-routes.yaml", 2),
        "2026-09-12 routes",
        "shutdown R1 Ethernet0/1",
    ),
    (
        lab_case("2026-09-12", "ospf", "intent-ospf.yaml", 4),
        "2026-09-12 OSPF",
        "same shutdown after OSPF area 0",
    ),
    (
        lab_case("2026-09-18", "bgp", "intent-bgp.yaml", 3),
        "2026-09-18 BGP",
        "neighbor 1.1.1.2 shutdown on R1",
    ),
    (
        lab_case("2026-11-20", "bgp-holdtimer", "intent-bgp-holdtimer.yaml", 2),
        "2026-11-20 BGP hold timer",
        "inbound ACL on R1 drops BGP from R2",
    ),
    (
        lab_case("2026-11-21", "ospf-deadtimer", "intent-ospf-deadtimer.yaml", 2),
        "2026-11-21 OSPF dead timer",
        "inbound ACL on R1 drops OSPF from R2",
    ),
    (
        lab_case("2026-11-21", "ibgp", "intent-ibgp.yaml", 8),
        "2026-11-21 iBGP over OSPF",
        "inbound ACL on R1 drops OSPF from R2",
    ),
    (
        lab_case("2026-11-21", "bgp-vrf", "intent-bgp-vrf.yaml", 5),
        "2026-11-21 BGP in vrf NCV",
        "shutdown on R1 subinterface Ethernet0/1.100",
    ),
    (
        lab_case("2026-11-21", "second-platform-iosv", "intent-second-platform-iosv.yaml", 9),
        "2026-11-21 second platform, R3 on IOSv",
        "shutdown on R1 Ethernet0/3, the link to R3",
    ),
    (
        lab_case("2026-12-19", "second-platform-cat8000v", "intent-second-platform-cat8000v.yaml", 9),
        "2026-12-19 second platform, R3 on Catalyst 8000V",
        "shutdown on R1 Ethernet0/3, the link to R3",
    ),
    (
        lab_case("2026-12-20", "second-platform-cat8000v", "intent-second-platform-cat8000v.yaml", 10),
        "2026-12-20 second platform, R3 on Catalyst 8000V, with a status rule",
        "shutdown on R1 Ethernet0/3, the link to R3",
    ),
    (
        lab_case("2026-12-22", "admin-state", "intent-admin-state.yaml", 3),
        "2026-12-22 admin state",
        "shutdown on R1 Ethernet0/1, which also takes away the route of R1's Tunnel100",
    ),
    (
        lab_case("2026-12-22", "second-platform-cat8000v", "intent-second-platform-cat8000v.yaml", 10),
        "2026-12-22 second platform, R3 on Catalyst 8000V, with a management address and SSH",
        "shutdown on R1 Ethernet0/3, the link to R3",
    ),
    (
        lab_case("2026-12-22", "link-stop", "intent-link-stop.yaml", 8),
        "2026-12-22 link stop, R3 on Catalyst 8000V",
        "CML stopped the R1-R3 link; no router got a command",
    ),
)
# The recorded run of the Nokia SR Linux lab. It has a report and no block in the lab chart, whose words
# are about the DevNet CML runs above.
SRLINUX = FIXTURES / "srlinux-2026-12-23"
SRLINUX_RUN = Case(
    f"{SRLINUX.name}-post", SRLINUX / "pre", SRLINUX / "post", SRLINUX / "intent-srlinux.yaml", 13
)
CASES = (DEMO, *(case for case, _, _ in LAB_RUNS), SRLINUX_RUN)

# The two commands of the demo animation, as the README gives them, and each one's finding count.
# The animation shows these words, and run_demo runs these words.
DEMO_COMMANDS = (
    ("python3 -m ncv diff fixtures/pre fixtures/post --intent intents/demo.yaml --report output/demo", 9),
    ("python3 -m ncv diff fixtures/pre fixtures/pre --intent intents/demo.yaml --report output/clean", 0),
)
# How long one loop of the animation lasts, in seconds, and the size of its card.
LOOP = 40
CARD_WIDTH = 838  # the README's column on a GitHub repository page, in a window 1280 px wide or more
CHAR = 7.8  # the width given to each monospace character, whatever font a reader has

# Three sentences of the lab chart that state facts about the runs: which runs have R3, which images
# the runs used, and which comparisons were clean. They are written by hand. tests/test_artifacts.py
# checks them against the fixtures, and fails when a run joins LAB_RUNS until all have been reread.
R3_SENTENCE = "Five runs have R3 too: IOSv once, Catalyst 8000V four times."
CLEAN_SENTENCE = (
    "pre vs pre was clean (exit 0) on every run, and so was every pre vs restored."
    " link stop took no restored capture."
)
IMAGES_SENTENCE = (
    "Three images (IOS XE 17.15 on IOL and on Catalyst 8000V, IOS 15.9 on IOSv), one simulated lab"
    " — not routers in general."
)


def run_ncv_diff(case: Case, dest: Path) -> tuple[str, str]:
    """Write the case's report into dest and return the text of report.json and report.md."""
    from ncv.cli import main as ncv

    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ncv(
            ["diff", str(case.pre), str(case.post), "--intent", str(case.intent), "--report", str(dest)]
        )
    expected = 1 if case.findings else 0
    if code != expected:
        raise RuntimeError(f"{case.name}: expected exit {expected}, got {code} {err.getvalue().strip()}")
    report_json = (dest / "report.json").read_text(encoding="utf-8")
    count = json.loads(report_json)["finding_count"]
    if count != case.findings:
        raise RuntimeError(f"{case.name}: expected {case.findings} findings, got {count}")
    return report_json, (dest / "report.md").read_text(encoding="utf-8")


def esc(value: object) -> str:
    return html.escape("" if value is None else str(value))


def summarize_state(val: object) -> str:
    if val is None:
        return "missing"
    if isinstance(val, dict):
        if "state" in val:
            extra = []
            if val.get("interface"):
                extra.append(str(val["interface"]))
            if val.get("vrf"):
                extra.append(f"vrf {val['vrf']}")
            if val.get("remote_as") is not None:
                extra.append(f"AS {val['remote_as']}")
            return str(val["state"]) + ((" · " + ", ".join(extra)) if extra else "")
        if "in_errors" in val or "crc" in val:
            parts = []
            if "in_errors" in val:
                parts.append(f"in_errors={val['in_errors']}")
            if "crc" in val:
                parts.append(f"crc={val['crc']}")
            return ", ".join(parts)
        return ", ".join(f"{key}={item}" for key, item in val.items())
    if val is True:
        return "true"
    if val is False:
        return "false"
    return str(val)


def _svg(height: int, label: str, fill: str, body: list[str], width: int = WIDTH) -> str:
    head = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"'
        f' viewBox="0 0 {width} {height}" role="img" aria-label="{esc(label)}">',
        f'  <rect width="{width}" height="{height}" fill="{fill}"/>',
    ]
    return "\n".join([*head, *body, "</svg>"]) + "\n"


def findings_svg(report: dict[str, Any], title: str, subtitle: str) -> str:
    """One row per finding: policy chip, device and evidence path, why, and before -> after."""
    findings = report["findings"]
    row_h, header_h, footer_h = 44, 92, 36
    height = header_h + 28 + len(findings) * row_h + footer_h
    chips = "   ".join(f"{key} {value}" for key, value in (report.get("by_policy") or {}).items())
    body = [
        f'  <rect x="0" y="0" width="{WIDTH}" height="{header_h}" fill="#0f172a"/>',
        f'  <text x="24" y="36" font-size="20" font-family="{SANS}" fill="#f8fafc"'
        f' font-weight="700">{esc(title)}</text>',
        f'  <text x="24" y="60" font-size="13" font-family="{SANS}" fill="#cbd5e1">{esc(subtitle)}</text>',
        f'  <text x="24" y="80" font-size="12" font-family="{SANS}" fill="#94a3b8">'
        f"ncv {esc(report.get('ncv_version'))} · report format {esc(report.get('report_version'))}"
        f" · intent {esc(report.get('intent_id'))} · {chips}</text>",
    ]
    y = header_h + 8
    for i, finding in enumerate(findings):
        bg = "#f8fafc" if i % 2 == 0 else "#ffffff"
        color = PALETTE.get(finding["policy_id"], "#334155")
        before = summarize_state(finding.get("before"))
        after = summarize_state(finding.get("after"))
        body += [
            f'  <rect x="16" y="{y}" width="{WIDTH - 32}" height="{row_h - 6}" rx="8" fill="{bg}"'
            ' stroke="#e2e8f0"/>',
            f'  <rect x="28" y="{y + 10}" width="86" height="22" rx="6" fill="{color}"/>',
            f'  <text x="71" y="{y + 26}" text-anchor="middle" font-size="11" font-family="{SANS}"'
            f' fill="#fff" font-weight="700">{esc(finding["policy_id"])}</text>',
            f'  <text x="128" y="{y + 18}" font-size="12" font-family="{MONO}" fill="#0f172a">'
            f"{esc(finding['device'])} · {esc(finding['path'])}</text>",
            f'  <text x="128" y="{y + 34}" font-size="11" font-family="{SANS}" fill="#334155">'
            f"{esc(finding['why'])}</text>",
            f'  <text x="{WIDTH - 28}" y="{y + 26}" text-anchor="end" font-size="11" font-family="{SANS}"'
            f' fill="#475569">{esc(before)} → {esc(after)}</text>',
        ]
        y += row_h
    body.append(
        f'  <text x="24" y="{height - 14}" font-size="11" font-family="{SANS}" fill="#64748b">'
        "Generated from the committed fixtures by python3 -m ncv diff. Not a mock.</text>"
    )
    return _svg(height, title, "#ffffff", body)


def lab_svg(runs: list[tuple[str, str, dict[str, Any]]]) -> str:
    """One block per lab run, (title, change, report), listing the findings of pre vs post."""
    header_h, block_gap = 108, 16
    height = header_h + 8 + sum(48 + 26 * len(report["findings"]) + block_gap for _, _, report in runs) + 44
    first = runs[0][2]
    body = [
        f'  <rect x="0" y="0" width="{WIDTH}" height="{header_h}" fill="#0f172a"/>',
        f'  <text x="24" y="34" font-size="20" font-family="{SANS}" fill="#f8fafc"'
        f' font-weight="700">Lab evidence — {len(runs)} DevNet CML runs</text>',
        f'  <text x="24" y="56" font-size="13" font-family="{SANS}" fill="#cbd5e1">'
        "R1 and R2 are IOS XE 17.15 IOL in Cisco Modeling Labs 2.7.2 default-lab."
        f" {esc(R3_SENTENCE)}</text>",
        f'  <text x="24" y="76" font-size="13" font-family="{SANS}" fill="#cbd5e1">'
        "Sanitized captures replayed by tests/test_lab_evidence.py.</text>",
        f'  <text x="24" y="96" font-size="12" font-family="{SANS}" fill="#94a3b8">'
        f"{esc(CLEAN_SENTENCE)}"
        f" ncv {esc(first.get('ncv_version'))}, report format {esc(first.get('report_version'))}.</text>",
    ]
    y = header_h + 8
    for title, change, report in runs:
        count = report["finding_count"]
        block_h = 48 + 26 * len(report["findings"])
        body += [
            f'  <rect x="16" y="{y}" width="{WIDTH - 32}" height="{block_h}" rx="10" fill="#ffffff"'
            ' stroke="#e2e8f0"/>',
            f'  <text x="32" y="{y + 22}" font-size="15" font-family="{SANS}" font-weight="700"'
            f' fill="#0f172a">{esc(title)} — {count} finding{"s" if count != 1 else ""}</text>',
            f'  <text x="32" y="{y + 40}" font-size="12" font-family="{SANS}" fill="#475569">'
            f"Change: {esc(change)} · intent {esc(report['intent_id'])}</text>",
        ]
        fy = y + 58
        for finding in report["findings"]:
            color = PALETTE.get(finding["policy_id"], "#334155")
            body += [
                f'  <rect x="32" y="{fy - 12}" width="72" height="18" rx="5" fill="{color}"/>',
                f'  <text x="68" y="{fy + 1}" text-anchor="middle" font-size="10" font-family="{SANS}"'
                f' fill="#fff" font-weight="700">{esc(finding["policy_id"])}</text>',
                f'  <text x="114" y="{fy + 2}" font-size="12" font-family="{SANS}" fill="#0f172a">'
                f"{esc(finding['device'])} — {esc(finding['why'])}</text>",
            ]
            fy += 26
        y += block_h + block_gap
    body += [
        f'  <text x="24" y="{height - 26}" font-size="11" font-family="{SANS}" fill="#64748b">'
        "Rows are the findings ncv wrote from the sanitized captures under fixtures/lab-*.</text>",
        f'  <text x="24" y="{height - 10}" font-size="11" font-family="{SANS}" fill="#64748b">'
        f"{esc(IMAGES_SENTENCE)}</text>",
    ]
    return _svg(height, "Lab evidence findings", "#f8fafc", body)


@dataclass(frozen=True)
class DemoRun:
    """One demo command as it ran: its words, the lines it printed, its exit code, and its report."""

    command: str
    printed: tuple[str, ...]
    code: int
    report: dict[str, Any]


def run_demo(folder: Path) -> list[DemoRun]:
    """Run each demo command in a folder that holds copies of the demo's files, as a reader would."""
    for name in ("pre", "post"):
        shutil.copytree(FIXTURES / name, folder / "fixtures" / name)
    (folder / "intents").mkdir()
    shutil.copy(DEMO.intent, folder / "intents")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    runs = []
    for command, findings in DEMO_COMMANDS:
        words = [sys.executable, *shlex.split(command)[1:]]
        done = subprocess.run(words, cwd=folder, env=env, capture_output=True, encoding="utf-8")
        # On Windows the printed report path has backslashes, which JSON doubles.
        printed = done.stdout.replace("\\\\", "/")
        if done.returncode != (1 if findings else 0):
            raise RuntimeError(f"{command}: got exit {done.returncode} {done.stderr.strip()}")
        report = json.loads((folder / json.loads(printed)["report"]).read_text(encoding="utf-8"))
        if report["finding_count"] != findings:
            raise RuntimeError(f"{command}: expected {findings} findings, got {report['finding_count']}")
        runs.append(DemoRun(command, tuple(printed.splitlines()), done.returncode, report))
    return runs


def demo_animation(change: DemoRun, clean: DemoRun) -> str:
    """The README's opening picture: both demo commands typed and answered, and the findings of the
    first one's report between them, in a loop. Nothing leaves the picture once it is there, so its
    last frame holds all of it. That frame is also what the file says without its animations: every
    element shows by default, and the animations only hide it until its time. A reader who asks for
    reduced motion gets that frame, and so does a viewer that does not run CSS."""
    rules: list[str] = []
    body: list[str] = []
    dark, light, dim = "#020617", "#f8fafc", "#94a3b8"

    def appears(at: float) -> str:
        """The class of what is hidden until `at` seconds into the loop."""
        name = f"a{len(rules)}"
        rules.append(f"@keyframes {name}{{0%{{opacity:0}}{at / LOOP:.2%}{{opacity:1}}}}")
        rules.append(f".{name}{{animation-name:{name}}}")
        return f' class="{name}"'

    def typed(start: float, end: float, chars: int, right: float) -> str:
        """The class of a cover that gives way to the right, one character at a time."""
        name = f"a{len(rules)}"
        rules.append(
            f"@keyframes {name}{{0%{{opacity:1}}"
            f"{start / LOOP:.2%}{{opacity:1;transform:none;animation-timing-function:steps({chars})}}"
            f"{end / LOOP:.2%},to{{opacity:1;transform:scaleX(0)}}}}"
        )
        rules.append(f".{name}{{animation-name:{name};transform-origin:{right:.1f}px 0}}")
        return f' class="{name}"'

    def text(x: float, y: int, words: str, fill: str, size: int = 13, more: str = "") -> None:
        body.append(
            f'  <text x="{x}" y="{y}" font-size="{size}" font-family="{SANS}" fill="{fill}"{more}>'
            f"{esc(words)}</text>"
        )

    def mono(y: int, line: str, fill: str, more: str = "", x: int = 46) -> None:
        body.append(
            f'  <text x="{x}" y="{y}" font-size="13" font-family="{MONO}" fill="{fill}"'
            f' textLength="{len(line) * CHAR:.1f}" xml:space="preserve"{more}>{esc(line)}</text>'
        )

    def terminal(top: int, run: DemoRun, start: float) -> tuple[int, float]:
        """Draw one command from `start` on. Returns the box's bottom, and when its answer came."""
        height = 18 * (1 + len(run.printed)) + 14
        width = len(run.command) * CHAR
        body.append(
            f'  <rect x="16" y="{top}" width="{CARD_WIDTH - 32}" height="{height}" rx="6" fill="{dark}"'
            ' stroke="#334155"/>'
        )
        y = top + 20
        done = start + len(run.command) / 32
        mono(y, "$", dim, x=28)
        mono(y, run.command, light, appears(start))
        body.append(
            f'  <rect x="46" y="{y - 13}" width="{width:.1f}" height="18" fill="{dark}" opacity="0"'
            f"{typed(start, done, len(run.command), 46 + width)}/>"
        )
        answered = done + 1.2
        shown = appears(answered)
        for line in run.printed:
            y += 18
            mono(y, line, "#cbd5e1", shown)
        failed = run.code != 0
        text(
            CARD_WIDTH - 28,
            y,
            f"exit code {run.code}: {'at least one rule failed' if failed else 'no rule failed'}",
            "#fca5a5" if failed else "#86efac",
            more=f' text-anchor="end" font-weight="700"{shown}',
        )
        return top + height, answered

    def caption(y: int, words: str) -> None:
        text(16, y, words, light, 14, ' font-weight="700"')

    caption(26, "1. Compare snapshots from before and after a change with a written checklist.")
    bottom, when = terminal(37, change, 1.0)
    caption(bottom + 24, "2. The report names each rule that failed, the router, and the reason.")
    y = bottom + 35
    when += 1.5
    for finding in change.report["findings"]:
        when += 0.8
        row = appears(when)
        color = PALETTE[finding["policy_id"]]
        body.append(
            f'  <rect x="16" y="{y}" width="{CARD_WIDTH - 32}" height="22" rx="5" fill="{light}"{row}/>'
        )
        body.append(f'  <rect x="18" y="{y + 2}" width="70" height="18" rx="4" fill="{color}"{row}/>')
        chip = f' text-anchor="middle" font-weight="700"{row}'
        text(53, y + 15, finding["policy_id"], "#ffffff", 11, chip)
        text(100, y + 16, finding["device"], "#0f172a", more=f' font-weight="700"{row}')
        text(126, y + 16, finding["why"], "#0f172a", more=row)
        y += 24
    bottom = y - 2
    caption(bottom + 24, "3. Compare the snapshot from before the change with itself. No rule fails.")
    bottom, _ = terminal(bottom + 35, clean, when + 2.0)
    note = (
        "The commands, output, exit codes, and findings are real. The snapshots are made up. The typing and"
        " the pauses are staged."
    )
    text(16, bottom + 20, note, dim, 12)
    label = (
        "Animated demo of ncv on made-up snapshots. Comparing the snapshots from before and after a change"
        f" gives {change.report['finding_count']} findings and exit code {change.code}. The report names each"
        " rule that failed, the router, and the reason. Comparing the snapshot from before the change with"
        f" itself gives {clean.report['finding_count']} findings and exit code {clean.code}."
    )
    style = (
        f"  <style>[class]{{animation:{LOOP}s step-end infinite}}{''.join(rules)}"
        "@media (prefers-reduced-motion:reduce){[class]{animation:none}}</style>"
    )
    return _svg(bottom + 32, label, "#0f172a", [style, *body], CARD_WIDTH)


def build_artifacts(workdir: Path) -> dict[str, str]:
    """Run every case under workdir and return each docs/artifacts file name with its content."""
    files: dict[str, str] = {}
    reports: dict[str, dict[str, Any]] = {}
    for case in CASES:
        report_json, report_md = run_ncv_diff(case, workdir / case.name)
        files[f"{case.name}.json"] = report_json
        files[f"{case.name}.md"] = report_md
        reports[case.name] = json.loads(report_json)
    demo = reports[DEMO.name]
    files["demo-findings.svg"] = findings_svg(
        demo,
        f"Offline demo — {demo['finding_count']} findings",
        "fixtures/pre vs fixtures/post against intents/demo.yaml (synthetic snapshots)",
    )
    files["lab-findings.svg"] = lab_svg(
        [(title, change, reports[case.name]) for case, title, change in LAB_RUNS]
    )
    files["demo-animation.svg"] = demo_animation(*run_demo(workdir / "demo-animation"))
    return files


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))  # render with this checkout's ncv, installed or not
    try:
        with tempfile.TemporaryDirectory(prefix="ncv-render-") as workdir:
            files = build_artifacts(Path(workdir))
    except RuntimeError as exc:
        print(f"render_artifacts: {exc}", file=sys.stderr)
        return 1
    for name, content in files.items():
        (ART / name).write_text(content, encoding="utf-8", newline="\n")
        print(f"wrote docs/artifacts/{name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
