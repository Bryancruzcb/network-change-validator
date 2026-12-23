# Lab evidence, 2026-12-22

Three runs and one pair of captures from a Cisco DevNet sandbox, sanitized for publishing. All four
come from one session, 23:07 to 23:34 PT on 2026-12-22. The routers' clocks and the capture times run
on UTC and read 23 December. These are the eleventh, twelfth, and thirteenth live runs with published
snapshots; the earlier ten are in `fixtures/lab-2026-09-12`, `fixtures/lab-2026-09-18`,
`fixtures/lab-2026-11-20`, `fixtures/lab-2026-11-21`, `fixtures/lab-2026-12-19`, and
`fixtures/lab-2026-12-20`.

| Folder | What it is | Result |
|---|---|---|
| `admin-state/` | run: `shutdown` on R1 Ethernet0/1, with a GRE tunnel on R1 whose route uses that interface | three findings, as predicted, two of them with their reasons |
| `second-platform-cat8000v/` | run: `shutdown` on R1 Ethernet0/3, the link to R3 | ten findings, as predicted |
| `link-stop/` | run: CML stopped the R1-R3 link, and no router got a command | eight findings, as predicted |
| `r3-ssh/` | not a run: R3 read twice, over the console and over SSH, with no change between | the same data |

A run here is one planned change with a capture before it and one after it. `r3-ssh` has no change, so
it is not counted as a run. `link-stop` has no `restored` capture: its script starts the link again,
waits for R3, and compares no more.

What this session adds:

- The first published captures that hold `enabled`, the admin state, and `captured`, the time each device
  was read.
- Both endings of a `V_OPER` reason in one report, from one operator command.
- The first capture `ncv` made over SSH.
- The first captures around a link that CML stopped. Both ends still read `up`.
- The first check of a run's `NOTE` lines and reasons against the report the run had just written.
- The first look at what a connect sooner than 46 s after a refused enable password meets on a router.

## The predictions

Each intent and each expect file was merged before the run that read it. The session ran at `ae886dd` on
`main`, which PR #52 had brought there at 22:47 PT, 21 minutes before the session began. PR #52 holds the
admin-state and link-stop predictions and the `r3-ssh` intent. The ten findings of the second-platform
run are those of PR #32, and its two `NOTE` lines are from PR #44.

They were not all blind:

- The second-platform run made the same change as the runs of 2026-12-19 and 2026-12-20. Its ten findings
  are those of 2026-12-20. What was new to a lab was the check of the two notes.
- In the admin-state run, Ethernet0/1 going down, the lost 1.1.1.0/24, and the one config line had been
  seen on 2026-09-12, after the same command. New were the tunnel and the ends of both reasons.
- No capture of a stopped link existed. That prediction rested on one page of Cisco's about IOL nodes,
  and its header names two other outcomes. Neither came.

`intent-<run>.yaml` and `expect-<run>.txt` sit beside the evidence. `intent-link-stop.yaml` is a copy of
the second-platform intent, which that run reads. `r3-ssh` has an intent and no expect file: it predicts
two exits of 0. Only header comments were changed when the files were placed here.

## Environment

- Cisco DevNet "Cisco Modeling Labs" reservable sandbox, in a reservation that began on 2026-12-22 and
  was booked until 2026-12-24: CML `2.7.2+build.26` with its preloaded `default-lab` topology (10 nodes, 16 links,
  before R3 was added).
- R1 and R2: both IOL XE running IOS XE 17.15 (`show version` says 17.15.1), joined by a direct link (R1
  Ethernet0/1 1.1.1.1/24 to R2 Ethernet0/1 1.1.1.2/24).
- R3: a Catalyst 8000V node (CML node definition `cat8000v`, image `cat8000v-17-15-01a`), created by
  `cml_lab.py add-r3 cat8000v` with a day-0 configuration, which CML kept. New since 2026-12-20 are its
  last lines: a management interface in vrf NCV-MGMT, 10.10.20.190/24, a route in that VRF, a domain name,
  and an RSA key. `add-r3` linked that interface, GigabitEthernet2, to port9 of the lab's
  `unmanaged-switch-0`.
- R3's boot: `add-r3`'s poll read QUEUED at 0 s, STARTED from 15 s to 136 s, and BOOTED at 151 s, before
  the node definition's 250 s timeout. Its console log then held 12896 characters besides whitespace,
  among them CML's boot line `Press RETURN to get started!`. The controller reported 29899 MiB free.
- CML's packet counts for the R1-R3 link, read by `add-r3` within 5 s of BOOTED: `writepackets` 8 and
  `readpackets` 0. R1's end was still shut, so the eight were R3's. That is how `add-r3` reads the names.
- Collector: ncv 0.1.0 at commit `ae886dd` on `main`, in the lab clone in WSL. Its environment, read after
  the session, holds Genie, Unicon, and pyATS 26.8 on Python 3.12.14. No capture file records a version.
- Access path: the CML console server for every capture but `r3-ssh/ssh`, which went to R3's management
  address over the sandbox VPN. `r3-ssh/*/SOURCE.json` names the two committed testbeds.
- Driver: `bash scripts/lab/run-session.sh probe admin-state second-platform:cat8000v r3-ssh link-stop
  remove-r3 reset enable-retry`, one start with one login. All eight steps exited 0.

| Step | Began (PT) | Took |
|---|---|---|
| the login and enable checks | 23:07:56 | 32 s |
| `probe` | 23:08:28 | 43 s |
| `admin-state` | 23:09:11 | 4 min 53 s |
| `second-platform:cat8000v` | 23:14:04 | 11 min 48 s |
| `r3-ssh` | 23:25:52 | 1 min 5 s |
| `link-stop` | 23:26:57 | 4 min 56 s |
| `remove-r3` | 23:31:53 | 2 s |
| `reset` | 23:31:55 | 33 s |
| `enable-retry` | 23:32:28 | 1 min 30 s |

The session ended at 23:33:58. The probe read what it had read on 2026-12-20: port 22 refused and port 23
open on R1's and R2's management addresses, both pings answered, SSH disabled with no host keys, R1
Ethernet0/3 free, and the same three R3 images.

## When each router was read

From `captured` in each stage's `SOURCE.json`: UTC, by the collector's clock.

| Capture | R1 | R2 | R3 |
|---|---|---|---|
| `admin-state/pre` | 07:10:16 to 07:10:28 | 07:10:38 to 07:10:47 | |
| `admin-state/post` | 07:11:31 to 07:11:42 | 07:11:53 to 07:12:02 | |
| `admin-state/restored` | 07:12:48 to 07:12:59 | 07:13:09 to 07:13:20 | |
| `second-platform-cat8000v/pre` | 07:18:53 to 07:19:26 | 07:19:36 to 07:20:02 | 07:20:12 to 07:20:35 |
| `second-platform-cat8000v/post` | 07:21:34 to 07:22:05 | 07:22:15 to 07:22:41 | 07:22:51 to 07:23:13 |
| `second-platform-cat8000v/restored` | 07:23:57 to 07:24:30 | 07:24:40 to 07:25:06 | 07:25:16 to 07:25:41 |
| `r3-ssh/console` | | | 07:25:54 to 07:26:17 |
| `r3-ssh/ssh` | | | 07:26:28 to 07:26:46 |
| `link-stop/pre` | 07:27:14 to 07:27:46 | 07:27:56 to 07:28:23 | 07:28:33 to 07:28:57 |
| `link-stop/post` | 07:29:46 to 07:30:17 | 07:30:27 to 07:30:54 | 07:31:04 to 07:31:26 |

The changes, from the run logs' step lines, which are the same clock in local time, eight hours behind:

| Run | The change began | The undo began |
|---|---|---|
| `admin-state` | 23:10:58 PT | 23:12:13 PT |
| `second-platform-cat8000v` | 23:20:46 PT | 23:23:24 PT |
| `link-stop` | 23:29:07 PT | 23:31:36 PT |

So each change falls between the last router of `pre` and the first of `post`. R1's own stamp of the
shutdown, by its clock, is 07:11:04 in the first run and 07:20:51 in the second. In `link-stop` no
router's stamp moves between `pre` and `post`, since none got a command.

## Admin-state run (`admin-state/`), 23:09 to 23:14 PT

R1 got a GRE tunnel, Tunnel100, from its own Ethernet0/0 to 1.1.1.2, R2's address on the R1-R2 link. R1's
only route to 1.1.1.2 is Ethernet0/1's connected 1.1.1.0/24. R2 has no end for the tunnel and no packet
crosses it. So this is a GRE tunnel that loses its route to its destination. It is not a failed link.

1. 23:09:11, the reset found nothing to remove. 23:09:43, `setup-tunnel`: R1 took all five lines, and at
   23:10:05 `show interfaces Tunnel100` read up with its line protocol up.
2. 23:10:15, `pre`, then the no-change check: exit 0, no findings.
3. 23:10:58, the one change: `shutdown` on R1 Ethernet0/1. At 23:11:20, the first poll, Tunnel100 read up
   with its line protocol down.
4. 23:11:30, `post`, then `ncv diff pre post`: exit 1 with three findings. The log reads `3 findings and 1
   note, as scripts/lab/expect-admin-state.txt predicts` and `2 reasons, word for word as predicted`.
5. 23:12:13, `no shutdown`. At 23:12:37 the tunnel was up again.
6. 23:12:47, `restored`, then `ncv diff pre restored`: exit 0, no findings. 23:13:30, a last reset took the
   tunnel off R1.

The findings, in report order:

1. `V_ROUTE` R1 `routing.vrfs.default.routes.1.1.1.0/24`: was `connected`, missing after.
2. `V_OPER` R1 `interface.Ethernet0/1.oper_status`: `Ethernet0/1 must be up, is down; the post snapshot
   marks it administratively down or deleted`.
3. `V_OPER` R1 `interface.Tunnel100.oper_status`: `Tunnel100 must be up, is down; the post snapshot does
   not mark it administratively down`.

The one note counts one config line added on R1, the `shutdown`. R1 also lost four routes that no rule
names: 20.20.20.0/24 (`static`), 172.16.100.0/30 (`connected`), and its local 1.1.1.1/32 and
172.16.100.1/32.

## Second-platform run (`second-platform-cat8000v/`), 23:14 to 23:25 PT

The 2026-12-20 run again, with `scripts/lab`'s intent and prediction, on a new R3.

1. 23:14:04, the reset found nothing to remove. 23:14:37, `add-r3` (see "Environment"). 23:17:13, the same
   operator setup as on 2026-12-20. At 23:18:42 R1 saw R3 as its OSPF neighbor FULL and its BGP peer with
   one prefix.
2. 23:18:52, `pre`, then the no-change check: exit 0, no findings.
3. 23:20:46, the one change: `shutdown` on R1 Ethernet0/3. At 23:21:08 R1 saw R3 in neither protocol, and
   the script waited 15 s more.
4. 23:21:33, `post`, then `ncv diff pre post`: exit 1 with ten findings. The log reads `10 findings and 2
   notes, as scripts/lab/expect-second-platform-cat8000v.txt predicts`.
5. 23:23:24, `no shutdown`. 23:23:56, `restored`, then `ncv diff pre restored`: exit 0, no findings.

The ten findings are those of `fixtures/lab-2026-12-20`, in the same order, with one difference: the
`V_OPER` reason now ends `; the post snapshot marks it administratively down or deleted`. The two notes
are R2, which the intent does not list, and one config line added on R1. Both BGP ends read `Idle` in
`post`, as on 2026-12-19 and 2026-12-20. R3's GigabitEthernet1 stayed up. R2 lost three routes, with no
finding, as before.

The OSPF and BGP files of all three stages are equal to those of 2026-12-20. The routing files differ by
R3's three routes in vrf NCV-MGMT. The interface files differ by `enabled` on every record and by R3's
GigabitEthernet2, which is `up` now and was shut and `down` then.

## R3 over SSH (`r3-ssh/`), 23:25 to 23:26 PT

1. CML showed the link on R3's management interface, and 10.10.20.190 accepted TCP port 22.
2. 23:25:52, `console`: R3 alone, through the CML console server.
3. 23:26:28, `ssh`: R3 alone, over SSH to 10.10.20.190, with a fresh `known_hosts`.
4. `compare_captures.py`: `hold the same data`, exit 0. That covers the `ospf`, `bgp`, `routing`, and
   `interface` files and the running config, line by line. Only `SOURCE.json` differs: the testbed and the
   times.
5. `ncv diff console ssh` with `intent-r3-ssh.yaml`: exit 0, no findings.

Nothing was changed on R3 between the two, and nothing in this session changed R3 after its first boot.
R3's config stamp, 07:17:00 UTC, is the same in all seven captures of it.

## Link-stop run (`link-stop/`), 23:26 to 23:31 PT

1. 23:27:13, `pre` of R1, R2, and R3, then the no-change check: exit 0, no findings.
2. 23:29:07, the one change: `cml_lab.py stop-r3-link`. CML gave the link's state as `STOPPED` within a
   second. No router got a command, and none of the three configs changed.
3. At 23:29:14 R1 no longer had R3 as its OSPF neighbor FULL, and its BGP session with R3 still held. At
   23:29:20 that was gone too. The script then waited 15 s for R3's own timers.
4. 23:29:45, `post`, then `ncv diff pre post`: exit 1 with eight findings. The log reads `8 findings and 1
   note, as scripts/lab/expect-link-stop.txt predicts`.
5. 23:31:36, `start-r3-link`: `STARTED`. At 23:31:43 R1 saw R3 in both protocols again. No capture was
   taken after that.

The findings, in report order:

1. `V_ADJ` R1 `ospf.interfaces.Ethernet0/3.neighbors.3.3.3.3`: FULL before, gone after.
2. `V_ADJ` R3 `ospf.interfaces.GigabitEthernet1.neighbors.1.1.1.1`: FULL before, gone after.
3. `V_ADJ` R1 `bgp.vrfs.default.neighbors.10.1.3.3`: `Established` before, `Idle` after.
4. `V_ADJ` R3 `bgp.vrfs.default.neighbors.10.1.3.1`: `Established` before, `Active` after.
5. `V_ROUTE` R1 `routing.vrfs.default.routes.3.3.3.3/32`: was `ospf`, missing after.
6. `V_ROUTE` R1 `routing.vrfs.default.routes.172.16.3.0/24`: was `bgp`, missing after.
7. `V_ROUTE` R3 `routing.vrfs.default.routes.1.1.1.0/24`: was `ospf`, missing after.
8. `V_ROUTE` R3 `routing.vrfs.default.routes.10.10.10.0/24`: was `bgp`, missing after.

Both ends of the stopped link read `up` with `enabled` true, and each router kept its connected
10.1.3.0/24. The intent wants R1 Ethernet0/3 `up`, and that rule passed. So on this link only the adjacency
and route rules caught the change. R2 lost 3.3.3.3/32 and 172.16.3.0/24, with no finding, because
the intent does not list it.

## The reports

The change report each run wrote on the collector at `ae886dd`, from the captures before sanitizing, was
compared with the one built from these copies when they were published. `report.json` and `report.md` were
byte for byte the same for all three runs, and the code that writes them was the same too. So sanitizing
changed nothing in them. The published ones are `docs/artifacts/lab-2026-12-22-*-post.*`.
`tests/test_lab_evidence.py` replays every comparison on every commit.

## A second start the same evening

A short session followed, from 23:49 to 23:55 PT: `bash scripts/lab/run-session.sh probe admin-state`, at
`7f8dc2c`. That commit holds PR #53, which changes how `ncv` connects through a console server, and this
was its first start on real routers. The admin-state run gave the same three findings, the same note, and
the same two reasons, with exits 0, 1, and 0. Its captures are not published and it is not counted as a
run here: it repeated a run begun 41 minutes before, and its result was known. What it showed of the
connect is in `docs/LIVE.md`, under "Collection behavior".

## The console extracts

The session's exit trap kept a masked extract of each of its 55 console transcripts
(`scripts/lab/keep_transcripts.py`). Three are published in `console-extracts/`, 326 lines in all, because
the notes rest a claim on each:

| File | What it is |
|---|---|
| `R2-cli-20261222T233229373.txt` | `enable-retry`'s six connects to R2 |
| `R3-cli-20261222T232554117.txt` | `r3-ssh`'s capture over the console |
| `R3-cli-20261222T232628891.txt` | `r3-ssh`'s capture over SSH |

The first line of each file calls it a console transcript. That is the script's fixed text, and the third
file is a login over SSH.

Every line of the three was read before they were added. They are as the script wrote them: login values,
and whatever follows a password prompt, read `<hidden>`, and what the captures' commands printed is left
out. The name `admin` in the SSH one is the user the day-0 configuration makes.

What they show:

- In each of three rounds `enable-retry` sent R2 `enable` and two made-up passwords, and left the third
  `Password:` prompt open. A connect opened at once, and one opened 20 s later, met `% Bad passwords` and
  then `R2>`. The extract shows no keystroke between, and `labctl.py` had sent nothing. Most likely the
  Return that Unicon sends to a silent console was the third wrong answer, and it ended the prompt. The
  connect about 3 s after each of those found `R2>`, and the right password was accepted. In the third
  round the first connect came 40 s later. It found `R2>` at once, and the password was accepted.
- So an open prompt was still there after 20 s on R2 and was gone after 40 s. Nothing shows when it ended
  or what R2 printed then.
- Over SSH, R3 asked `(admin@10.10.20.190) Password:` once and gave `R3#`. `enable` asked for nothing. Both
  captures sent the same 46 commands in the same order.

`tests/test_console_extracts.py` holds these claims, the masks, and one checksum of the three files.

## What was sanitized

`scripts/lab/sanitize_capture.py` made these copies on 2026-12-23, in the lab clone at `3bf2320`. The script
had not changed since `ae886dd`, the session's commit. Only `config.json` was edited, the same way in each
capture:

- R1, five lines: the enable line, the two `username` lines, and the one line under the console and the one
  under the vty lines keep their keywords, and what followed them reads `<removed>`.
- R2, four lines: the same, with one `username` line.
- R3, two lines: `license udi pid C8000V sn <removed>`, where the serial number is removed, and `username
  admin privilege 15 secret 9 <removed>`, where the hash is removed and only the type digit is kept.
- All three routers: the certificate body was replaced with `<certificate body removed>`, 26 lines per
  config.

Then every config was read. The 23 texts are nine different ones: six of R1, two of R2, and one of R3. R3's
and one each of R1's and R2's were read line by line, and the others by their difference from those. Against
each router's configs published before this session, the new lines are the size and stamp lines; on R1 the
four lines of Tunnel100; and on R3 the VRF NCV-MGMT, the domain name `ncv.example`, GigabitEthernet2's VRF
and address, and the VRF's default route to 10.10.20.254. But for the size and the stamp, the scripts in this
repository sent all of them. R3 also has one line fewer than on 2026-12-20, ` length 0` under `line vty 0 4`.
Nothing here explains that, and no claim rests on it. `tests/test_lab_evidence.py` holds the count of texts
and these lines to the configs. The RSA key is not in a running config. The sanitizer needed no new rule. The
`raw/` directory the collector writes is not included. No packet capture was taken.

## What this does not establish

- SSH: one capture, of one router of one image at one address, from one collector. The lab scripts gave that
  router its address, its key, and its user. R1 and R2 still have SSH off, and the `ssh-path` run, which
  would read them, has not run.
- No capture here holds a failed link. A GRE tunnel that lost its route to its destination is not one, and a
  link that CML stopped left both of its ends `up`. What a cut cable or a dead neighbor looks like is not
  shown here.
- `enabled` `false` was seen only on interfaces whose config holds `shutdown`. The word `deleted` was not
  seen, and no record held `null`.
- What a console does soon after a refusal is one router's behavior on one evening: R2, in three rounds. R1
  and R3 were not tried.
- One stopped link, between an IOL router and a Catalyst 8000V, in CML 2.7.2.
- ncv saw results, not causes, and there is no packet capture. A restored comparison with 0 findings does
  not mean an identical lab, and `link-stop` has no restored capture.
- Nothing here is evidence about ncv on NX-OS.
