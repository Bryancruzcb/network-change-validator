# Nokia SR Linux lab evidence, 2026-12-23

One run on two Nokia SR Linux routers, srl1 and srl2, in containers on one PC, sanitized for publishing.
It ran from 00:04:30 to 00:07:45 PT on 2026-12-23. The capture times below are UTC, eight hours ahead.
This is the first recorded run of the lab in `scripts/lab/srlinux`, and it is not counted with the runs in
the Cisco sandbox, which are in the `fixtures/lab-<day>` folders.

| Stage | What it is | Compared with `pre` |
|---|---|---|
| `pre/` | before the change | no findings |
| `post/` | after port `ethernet-1/1` was disabled on srl1 | 13 findings, 3 notes, and 2 reasons, as predicted |
| `restored/` | after the port was enabled again | no findings |

What this run adds:

- The first published captures of a router that is not Cisco's, and the first made with `--srlinux`.
- The first link failure in published evidence: srl2's port lost its link, because the far end, srl1's
  port, was disabled.
- The first interface that a run's own report listed under "Not checked by this intent": the subinterface
  `ethernet-1/1.0`, on each router.

## The prediction

`intent-srlinux.yaml` and `expect-srlinux.txt` sit beside the stages. Both were merged before the run:

| What | Commit | Merged (PT) |
|---|---|---|
| the intent and the 13 findings | `9bb1c95` | PR #49, 2026-12-22 21:50:36 |
| the 3 notes | `36f2fb0` | PR #49, the same merge |
| the 2 reasons of the `V_OPER` findings, word for word | `6172864` | PR #55, 2026-12-23 00:03:59 |

PR #51, merged on 2026-12-22 at 22:45:56, made an SR Linux capture hold the admin state, which the two
reasons read. The run used `main` at `3bf2320`, the last commit of PR #55. Its first step began 31 seconds
after that merge.

It was not a blind prediction. `ncv`'s SR Linux collector was written from the answers of this same image.
On 2026-12-22 two rehearsals of the script's draft and four of the whole script gave the 13 findings first,
and what they showed was corrected in the intent and in the expect file. `scripts/lab/srlinux/README.md`
has that account. The notes were added after the second rehearsal of the whole script, and the reasons
after the fourth. So this run shows that the files merged before it matched it. It does not show that the
result was unknown.

Only comments were changed when the two files were copied here: the header of each, and in the intent the
path to the lab's README. Below its header, the expect file's comments are as written before the run.

## Environment

- Routers: two containers of `ghcr.io/nokia/srlinux:26.7.2`, digest
  `sha256:0096fe3ebcafabb7253492e2060425fe027a168e0e066766d1e85efbb0b48be8`. Each gives its version as
  `v26.7.2-519-g94fbd638fa8` (`versions` in each `SOURCE.json`). Nokia publishes the image for anyone.
- The lab: one link, port `ethernet-1/1` on both ends, 10.1.12.1/24 on srl1 (AS 65001) and 10.1.12.2/24 on
  srl2 (AS 65002). OSPF runs on the link, area 0.0.0.0, with a 1 s hello and a 4 s dead interval, and
  carries each router's loopback, 1.1.1.1/32 and 2.2.2.2/32. eBGP runs across the link with a 9 s hold
  time. Over it each router advertises one network of its own, 172.16.1.0/24 and 172.16.2.0/24.
- How it runs: `scripts/lab/srlinux/run-srlinux.sh` starts both containers with containerlab 0.83.0, which
  runs from its own image (`ghcr.io/srl-labs/clab:0.83.0`, digest
  `sha256:402d4b75a5217aa3fde1d944f2b14745c83b151556cc41589517885760ead01d`), and destroys them at the end.
  Docker had 6111 MB of memory free at the start. No sandbox, no VPN, and no account was used.
- Collector: `ncv` 0.1.0 at `3bf2320` on `main`, in the lab clone in WSL on the same PC. Its Python, read
  after the run, is 3.12.14.
- Access path: JSON-RPC over HTTPS, on ports 57843 and 57844 of the PC's loopback address, with each
  router's certificate checked.
- The run was started once, and it exited 0.

## The run, 00:04 to 00:07 PT

The times are the run log's step lines, by the collector's clock.

1. 00:04:30, both containers started. The wait for the two routers began at 00:06:12. By 00:06:25 each was
   FULL with the other and used the routes it had learned over OSPF and BGP.
2. 00:06:25, `pre`, then the no-change check: exit 0, no findings.
3. 00:06:44, the one change: `set / interface ethernet-1/1 admin-state disable` on srl1, with SR Linux's
   own CLI and not through `ncv`.
4. 00:06:45, the wait for both routers to lose the OSPF neighbor and the BGP session. It was over by
   00:06:49.
5. 00:06:49, `post`, then `ncv diff pre post`: exit 1 with 13 findings. The log reads `13 findings and 3
   notes, as scripts/lab/srlinux/expect-srlinux.txt predicts` and `2 reasons, word for word as predicted`.
6. 00:07:05, the port was enabled again. 00:07:29, `restored`, then `ncv diff pre restored`: exit 0, no
   findings.
7. 00:07:42, the end of the script's steps. Both routers were destroyed by 00:07:45.

## When each router was read

From `captured` in each stage's `SOURCE.json`: UTC, by the collector's clock.

| Capture | srl1 | srl2 |
|---|---|---|
| `pre` | 08:06:30 to 08:06:37 | 08:06:37 to 08:06:42 |
| `post` | 08:06:51 to 08:06:55 | 08:06:55 to 08:07:01 |
| `restored` | 08:07:31 to 08:07:36 | 08:07:36 to 08:07:40 |

Before and after each capture the script asked both routers when they last changed their configuration.
Each pair of answers was equal, so no capture changed a router. UTC, by each router's clock, from the log:

| Capture | srl1 | srl2 |
|---|---|---|
| `pre` | 08:06:04.925 | 08:06:05.643 |
| `post` | 08:06:45.558 | 08:06:05.643 |
| `restored` | 08:07:06.673 | 08:06:05.643 |

srl1's second and third stamps are the change and the undo. srl2 got no command.

## The findings

In report order:

1. `V_ADJ` srl1 `ospf.interfaces.ethernet-1/1.0.neighbors.2.2.2.2`: `full` before, gone after.
2. `V_ADJ` srl2 `ospf.interfaces.ethernet-1/1.0.neighbors.1.1.1.1`: `full` before, gone after.
3. `V_ADJ` srl1 `bgp.vrfs.default.neighbors.10.1.12.2`: `established` before, `active` after.
4. `V_ADJ` srl2 `bgp.vrfs.default.neighbors.10.1.12.1`: `established` before, `active` after.
5. `V_ROUTE` srl1 `routing.vrfs.default.routes.10.1.12.0/24`: was `connected`, missing after.
6. `V_ROUTE` srl1 `routing.vrfs.default.routes.2.2.2.2/32`: was `ospf`, missing after.
7. `V_ROUTE` srl1 `routing.vrfs.default.routes.172.16.2.0/24`: was `bgp`, missing after.
8. `V_ROUTE` srl2 `routing.vrfs.default.routes.10.1.12.0/24`: was `connected`, missing after.
9. `V_ROUTE` srl2 `routing.vrfs.default.routes.1.1.1.1/32`: was `ospf`, missing after.
10. `V_ROUTE` srl2 `routing.vrfs.default.routes.172.16.1.0/24`: was `bgp`, missing after.
11. `V_OPER` srl1 `interface.ethernet-1/1.oper_status`: `ethernet-1/1 must be up, is down; the post snapshot
    marks it administratively down or deleted`.
12. `V_OPER` srl2 `interface.ethernet-1/1.oper_status`: `ethernet-1/1 must be up, is down; the post snapshot
    does not mark it administratively down`.
13. `V_DRIFT` srl1 `config.running.must_include`: `required line missing: set / interface ethernet-1/1
    admin-state enable`.

The three notes: one config line added on srl1 that no rule names, which says that the port is disabled,
and `ethernet-1/1.0` going from `up` to `down` on each router.

What the captures hold beside that:

- Of the 65 interface records on each router, only the port's and its subinterface's changed. In `post`
  `enabled` is `false` for srl1's port and `true` for srl2's. For srl1's subinterface it is `null`, which is
  what `ncv` writes for a subinterface that reads `enable` under a port that does not (`docs/LIVE.md`).
- Each router lost two more routes, the `host` routes for its own address and the broadcast address in
  10.1.12.0/24. No rule names them. No route was gained.
- The one config line that changed is srl1's. srl2's configuration is the same in all three stages.
- `restored` equals `pre` in every section file, the configuration included. Only the times in
  `SOURCE.json` differ.
- Both error counters of both ports read 0 in every capture.

## The reports

The three reports the run wrote on the collector, from the captures before sanitizing, were compared with
the ones built from these copies. `report.json` and `report.md` hold the same text in all three. So
sanitizing changed nothing in them. The published one is `docs/artifacts/srlinux-2026-12-23-post.*`.
`tests/test_srlinux_evidence.py` replays every comparison on every commit.

## What was sanitized

`scripts/lab/sanitize_capture.py` made these copies on 2026-12-23. The script at the run's commit and the
one on `main` at `b7657ef` gave the same files. Only `config.json` was edited, the same way in all six
configurations:

- Three values read `<removed>`: the key of the TLS profile `clab-profile`, the password hash of
  `linuxadmin`, and the SNMP community.
- The 21 lines of one certificate's body were replaced with `<certificate body removed>`.

All of them were made for a lab that no longer exists. Then every line of every file here was read. The six
configurations are three texts of 702 lines each. srl1's of `pre` was read in full, and the others by their
difference from it: srl2's differs in the 11 lines that hold its own addresses, router id, AS numbers, and
description, and srl1's of `post` in the one line that disables the port. 537 of the 702 lines are the
access lists, and the one policer they use, that come with SR Linux and containerlab.

No configuration holds a public SSH key. containerlab adds the ones it finds in the home folder, and it ran
from its own image. The addresses are the lab's own, the Docker network's 172.20.20.0/24, and
192.168.65.7, the name server of Docker Desktop. The login is the one Nokia publishes for the image. No
file here holds it, and `tests/test_srlinux_lab.py` checks that. The `raw/` directory that the collector
writes and the run's log are not included. No packet capture was taken.

## What this does not establish

- One version of one image, one topology, one change, and one run, with both routers on one PC. Nothing here
  is about SR Linux on hardware, or about another version of it.
- srl2's port lost its link because the far end was disabled. No capture here holds a link that failed by
  itself.
- The prediction matched, and it was not blind (see "The prediction").
- `ncv` saw results, not causes, and there is no packet capture.
- Two deployments of this lab have a different key, certificate, and SNMP community. These captures can be
  compared with each other, not with those of another deployment.
