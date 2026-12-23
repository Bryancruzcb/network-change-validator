# Artifact provenance

These files are the reports `ncv` wrote from the committed fixtures, plus SVG
summaries and one animation built from what `ncv` wrote. They are not hand-typed findings
and not a live capture taken while writing the README.

## Commands

From the repository root, with `ncv` 0.1.0 on the `PYTHONPATH` (or installed
editable):

```bash
python3 -m ncv --version
# 0.1.0

python3 -m ncv diff fixtures/pre fixtures/post \
  --intent intents/demo.yaml --report output/artifacts-demo
# exit 1, finding_count 9

python3 -m ncv diff fixtures/lab-2026-09-12/routes/pre \
  fixtures/lab-2026-09-12/routes/post \
  --intent fixtures/lab-2026-09-12/intent-routes.yaml \
  --report output/artifacts-routes
# exit 1, finding_count 2

python3 -m ncv diff fixtures/lab-2026-09-12/ospf/pre \
  fixtures/lab-2026-09-12/ospf/post \
  --intent fixtures/lab-2026-09-12/intent-ospf.yaml \
  --report output/artifacts-ospf
# exit 1, finding_count 4

python3 -m ncv diff fixtures/lab-2026-09-18/bgp/pre \
  fixtures/lab-2026-09-18/bgp/post \
  --intent fixtures/lab-2026-09-18/intent-bgp.yaml \
  --report output/artifacts-bgp
# exit 1, finding_count 3

python3 -m ncv diff fixtures/lab-2026-11-20/bgp-holdtimer/pre \
  fixtures/lab-2026-11-20/bgp-holdtimer/post \
  --intent fixtures/lab-2026-11-20/intent-bgp-holdtimer.yaml \
  --report output/artifacts-bgp-holdtimer
# exit 1, finding_count 2

python3 -m ncv diff fixtures/lab-2026-11-21/ospf-deadtimer/pre \
  fixtures/lab-2026-11-21/ospf-deadtimer/post \
  --intent fixtures/lab-2026-11-21/intent-ospf-deadtimer.yaml \
  --report output/artifacts-ospf-deadtimer
# exit 1, finding_count 2

python3 -m ncv diff fixtures/lab-2026-11-21/ibgp/pre \
  fixtures/lab-2026-11-21/ibgp/post \
  --intent fixtures/lab-2026-11-21/intent-ibgp.yaml \
  --report output/artifacts-ibgp
# exit 1, finding_count 8

python3 -m ncv diff fixtures/lab-2026-11-21/bgp-vrf/pre \
  fixtures/lab-2026-11-21/bgp-vrf/post \
  --intent fixtures/lab-2026-11-21/intent-bgp-vrf.yaml \
  --report output/artifacts-bgp-vrf
# exit 1, finding_count 5

python3 -m ncv diff fixtures/lab-2026-11-21/second-platform-iosv/pre \
  fixtures/lab-2026-11-21/second-platform-iosv/post \
  --intent fixtures/lab-2026-11-21/intent-second-platform-iosv.yaml \
  --report output/artifacts-second-platform-iosv
# exit 1, finding_count 9

python3 -m ncv diff fixtures/lab-2026-12-19/second-platform-cat8000v/pre \
  fixtures/lab-2026-12-19/second-platform-cat8000v/post \
  --intent fixtures/lab-2026-12-19/intent-second-platform-cat8000v.yaml \
  --report output/artifacts-second-platform-cat8000v
# exit 1, finding_count 9

python3 -m ncv diff fixtures/lab-2026-12-20/second-platform-cat8000v/pre \
  fixtures/lab-2026-12-20/second-platform-cat8000v/post \
  --intent fixtures/lab-2026-12-20/intent-second-platform-cat8000v.yaml \
  --report output/artifacts-second-platform-cat8000v-2026-12-20
# exit 1, finding_count 10

python3 -m ncv diff fixtures/lab-2026-12-22/admin-state/pre \
  fixtures/lab-2026-12-22/admin-state/post \
  --intent fixtures/lab-2026-12-22/intent-admin-state.yaml \
  --report output/artifacts-admin-state
# exit 1, finding_count 3

python3 -m ncv diff fixtures/lab-2026-12-22/second-platform-cat8000v/pre \
  fixtures/lab-2026-12-22/second-platform-cat8000v/post \
  --intent fixtures/lab-2026-12-22/intent-second-platform-cat8000v.yaml \
  --report output/artifacts-second-platform-cat8000v-2026-12-22
# exit 1, finding_count 10

python3 -m ncv diff fixtures/lab-2026-12-22/link-stop/pre \
  fixtures/lab-2026-12-22/link-stop/post \
  --intent fixtures/lab-2026-12-22/intent-link-stop.yaml \
  --report output/artifacts-link-stop
# exit 1, finding_count 8

python3 -m ncv diff fixtures/srlinux-2026-12-23/pre \
  fixtures/srlinux-2026-12-23/post \
  --intent fixtures/srlinux-2026-12-23/intent-srlinux.yaml \
  --report output/artifacts-srlinux
# exit 1, finding_count 13
```

`python3 scripts/render_artifacts.py` runs those diffs with this checkout's `ncv`,
draws the two SVG summaries from the reports, runs the two demo commands for the animation,
and overwrites this directory with the same bytes on every platform. `tests/test_artifacts.py`
rebuilds all of it and fails when a file here falls behind the code.

## What each file is

| File | Source |
|---|---|
| `demo-report.json`, `demo-report.md` | synthetic `fixtures/pre` vs `fixtures/post` |
| `lab-2026-09-12-routes-post.*` | sanitized CML capture, route run |
| `lab-2026-09-12-ospf-post.*` | sanitized CML capture, OSPF run |
| `lab-2026-09-18-bgp-post.*` | sanitized CML capture, BGP run |
| `lab-2026-11-20-bgp-holdtimer-post.*` | sanitized CML capture, BGP hold-timer run |
| `lab-2026-11-21-ospf-deadtimer-post.*` | sanitized CML capture, OSPF dead-timer run |
| `lab-2026-11-21-ibgp-post.*` | sanitized CML capture, iBGP over OSPF run |
| `lab-2026-11-21-bgp-vrf-post.*` | sanitized CML capture, BGP in vrf NCV run |
| `lab-2026-11-21-second-platform-iosv-post.*` | sanitized CML capture, second-platform run with R3 on IOSv |
| `lab-2026-12-19-second-platform-cat8000v-post.*` | sanitized CML capture, second-platform run with R3 on Catalyst 8000V |
| `lab-2026-12-20-second-platform-cat8000v-post.*` | sanitized CML capture, second-platform run with R3 on Catalyst 8000V and a status rule on R1 Ethernet0/3 |
| `lab-2026-12-22-admin-state-post.*` | sanitized CML capture, admin-state run |
| `lab-2026-12-22-second-platform-cat8000v-post.*` | sanitized CML capture, second-platform run with R3 on Catalyst 8000V, with a management address and SSH on R3 |
| `lab-2026-12-22-link-stop-post.*` | sanitized CML capture, link-stop run |
| `srlinux-2026-12-23-post.*` | sanitized capture of two Nokia SR Linux containers on one PC |
| `demo-findings.svg`, `lab-findings.svg` | rendered from the JSON files above; the second draws the CML runs only |
| `demo-animation.svg` | the two demo commands, run by the script; see below |

## The animation

`demo-animation.svg` is the picture at the top of the README. It is not a recording of a screen.
`scripts/render_artifacts.py` copies `fixtures/pre`, `fixtures/post`, and `intents/demo.yaml` into
an empty folder, runs these two commands there, each as a process of its own, and draws what came
back. Only `python3` is replaced, by the Python that runs the script:

```bash
python3 -m ncv diff fixtures/pre fixtures/post --intent intents/demo.yaml --report output/demo
python3 -m ncv diff fixtures/pre fixtures/pre --intent intents/demo.yaml --report output/clean
```

What is real: the text of each command, every line it printed, its exit code, and the rule, router,
and reason of each finding, in order, from the `report.json` the first command wrote. On Windows
`ncv` prints the report's path with backslashes, and the script turns them into `/`, so the file is
the same on every platform.

What is staged: the typing, the pauses, the headings, and the words beside each exit code. One loop
lasts 40 seconds. The tool is faster than the picture: the first command took about 0.2 seconds in
Linux on 2026-12-22. The findings come in one by one so that a reader can follow, while
`report.json` holds them all at once. The picture leaves out each finding's path, which
`demo-report.md` has.

Nothing leaves the picture once it is there, so its last frame holds all of it. A reader whose
system asks for reduced motion gets that frame with no motion. This was checked in Chromium on
2026-12-22, and not in Firefox or Safari.

## Where the snapshots come from

The demo snapshots are hand-authored. The lab snapshots are sanitized copies of
captures taken on 2026-09-12, 2026-09-18, 2026-11-20, 2026-11-21, 2026-12-19,
2026-12-20, and 2026-12-22 in the Cisco sandbox, and on 2026-12-23 from two Nokia SR Linux containers; see
[fixtures/lab-2026-09-12/SOURCE.md](../../fixtures/lab-2026-09-12/SOURCE.md),
[fixtures/lab-2026-09-18/SOURCE.md](../../fixtures/lab-2026-09-18/SOURCE.md),
[fixtures/lab-2026-11-20/SOURCE.md](../../fixtures/lab-2026-11-20/SOURCE.md),
[fixtures/lab-2026-11-21/SOURCE.md](../../fixtures/lab-2026-11-21/SOURCE.md),
[fixtures/lab-2026-12-19/SOURCE.md](../../fixtures/lab-2026-12-19/SOURCE.md),
[fixtures/lab-2026-12-20/SOURCE.md](../../fixtures/lab-2026-12-20/SOURCE.md),
[fixtures/lab-2026-12-22/SOURCE.md](../../fixtures/lab-2026-12-22/SOURCE.md), and
[fixtures/srlinux-2026-12-23/SOURCE.md](../../fixtures/srlinux-2026-12-23/SOURCE.md).
Passwords, keys, and certificate bodies were stripped before publish. The collector's
`raw/` directory is not in this repository. The two captures of a shared Cisco switch of 2026-12-23
([SOURCE.md](../../fixtures/always-on-2026-12-23/SOURCE.md)) give no finding, so no report of them is here.
