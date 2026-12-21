# Artifact provenance

These files are the reports `ncv` wrote from the committed fixtures, plus SVG
summaries built from those same JSON reports. They are not hand-typed findings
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
```

`python3 scripts/render_artifacts.py` runs those diffs with this checkout's `ncv`,
draws the two SVGs from the reports, and overwrites this directory with the same bytes
on every platform. `tests/test_artifacts.py` rebuilds all of it and fails when a file
here falls behind the code.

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
| `demo-findings.svg`, `lab-findings.svg` | rendered from the JSON files above |

The demo snapshots are hand-authored. The lab snapshots are sanitized copies of
captures taken on 2026-09-12, 2026-09-18, 2026-11-20, 2026-11-21, 2026-12-19, and
2026-12-20; see
[fixtures/lab-2026-09-12/SOURCE.md](../../fixtures/lab-2026-09-12/SOURCE.md),
[fixtures/lab-2026-09-18/SOURCE.md](../../fixtures/lab-2026-09-18/SOURCE.md),
[fixtures/lab-2026-11-20/SOURCE.md](../../fixtures/lab-2026-11-20/SOURCE.md),
[fixtures/lab-2026-11-21/SOURCE.md](../../fixtures/lab-2026-11-21/SOURCE.md),
[fixtures/lab-2026-12-19/SOURCE.md](../../fixtures/lab-2026-12-19/SOURCE.md), and
[fixtures/lab-2026-12-20/SOURCE.md](../../fixtures/lab-2026-12-20/SOURCE.md).
Password and certificate bodies were stripped before publish. The collector's
`raw/` directory is not in this repository.
