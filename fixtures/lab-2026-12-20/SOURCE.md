# Lab evidence, 2026-12-20

One real capture from a Cisco DevNet sandbox, sanitized for publishing. It is the tenth live run
with published snapshots; the earlier nine are in `fixtures/lab-2026-09-12`,
`fixtures/lab-2026-09-18`, `fixtures/lab-2026-11-20`, `fixtures/lab-2026-11-21`, and
`fixtures/lab-2026-12-19`. It is the same run as
`fixtures/lab-2026-12-19/second-platform-cat8000v`, a day later, in the same reservation of the
sandbox, with one line more in its intent. What this run adds:

- The first `V_OPER` finding from a device. The intent's status rule wants R1 Ethernet0/3 `up`,
  the operator shut that interface, and the change comparison gave `V_OPER`, `up` before and
  `down` after. It is one finding of one rule, for an interface an operator shut.
- The first lab session whose reports hold the "Not checked by this intent" section, and whose
  log printed it. The 2026-12-19 session ran at a commit from before that section existed.
- The first run of `labctl.py enable-check` against the lab. It printed that the enable
  password was accepted, once for R1 and once for R2. No router refused it.
- The first character count `add-r3` printed beside a boot line: 11670, for one Catalyst 8000V
  boot. The refusal below 100 characters still has not run on a real CML.
- Two session checks that PR #32 added, as far as the log shows them. The session went on past
  its file check to its prompts, and no log holds a password warning. The exit trap's password
  scan prints only when it finds a value, so no line shows that it ran.

The run's intent and predicted findings were merged before it ran, in PR #32, and sit next to
the evidence as `intent-second-platform-cat8000v.yaml` and `expect-second-platform-cat8000v.txt`.
The run read both from `scripts/lab`, in the lab clone at `8827097` on `main`, which holds
PR #32's commit `ed2f49f`. The intent is the 2026-12-19 run's intent with one line added,
`oper_status: up` on R1's Ethernet0/3 rule. The prediction is the 2026-12-19 run's nine
findings and one more, `V_OPER R1 interface.Ethernet0/3.oper_status`. That tenth finding was not
a blind prediction: PR #32 added it after the 2026-12-19 run, and before this run a replay of the
2026-12-19 captures with the new intent had already shown it. So the live match shows that the
rule fires on a device as it does on replay. Only the header comments of the two files were
reworded when they were placed here. The comments beside the findings are the prediction's
reasons as written before the run. The synthetic fixtures in `fixtures/pre` and `fixtures/post`
are unchanged and remain the demo.

## Environment

- Cisco DevNet "Cisco Modeling Labs" reservable sandbox, in the reservation the 2026-12-19
  session used: CML `2.7.2+build.26` with its preloaded `default-lab` topology (10 nodes,
  16 links, before R3 was added). The 2026-12-19 session ended with no reset, so R1 and R2 still
  held its OSPF and BGP configuration, and R1 its Ethernet0/3 configuration. This run's first
  reset found that and removed it.
- R1 and R2: both IOL XE running IOS XE 17.15 (`show version` says 17.15.1), joined by a direct
  link (R1 Ethernet0/1 1.1.1.1/24 to R2 Ethernet0/1 1.1.1.2/24).
- R3: a Catalyst 8000V node (CML node definition `cat8000v`, image `cat8000v-17-15-01a`).
  `scripts/lab/cml_lab.py add-r3 cat8000v` created it through the CML API with a day-0
  configuration, and CML kept that configuration. The same command linked R1 Ethernet0/3 to R3
  GigabitEthernet1, then started R3. The node definition asks for 4096 MiB; the controller
  reported 29791 MiB free. R3's captured config says `version 17.15`.
- R3's boot. `add-r3`'s poll, every 15 s, read QUEUED at 0 s, STARTED from 15 s to 121 s, and
  `R3 BOOTED after 136 s`. On 2026-12-19 the poll last read STARTED at 136 s. The `cat8000v`
  node definition's boot timeout is 250 s, read from the probe's log, so this BOOTED did not
  come from the timeout. `add-r3` then printed that R3's console log held 11670 characters
  besides whitespace, among them CML's boot line `Press RETURN to get started!`, and that the
  R1-R3 link was STARTED.
- R3's config stamp reads 04:01:10 UTC, which is 20:01:10 PT. R3's config, that stamp included,
  is the same in all three captures, so nothing changed R3's configuration between that time
  and the restored capture.
- Collector: ncv 0.1.0 at commit `8827097` on `main`, in the lab clone in WSL.
- Access path: the CML console server, as on every earlier run.
  `second-platform-cat8000v/*/SOURCE.json` names `testbeds/lab-r3.yaml`, a local file that is
  not published. Its `os` and connection lines were read on 2026-12-20, and no credential line
  was. It gives R1, R2, and R3 `os: iosxe` and one connection each, which opens that node's
  console through the console server, as in `testbeds/cml-console-r3.yaml.example`.
- Driver: `bash scripts/lab/run-session.sh probe second-platform:cat8000v remove-r3`, which
  asks for the lab logins once and then runs its named steps unattended. It was the only start
  that day; no earlier start failed.
- Session, in Pacific time from the collector's clock (the routers' clocks run on UTC and read
  21 December): 19:57:15 to 20:10:00. The probe took 43 s and the run 11 min 28 s. Every step
  exited 0.
- Before the probe the session checked the CML login, which was accepted, and ran
  `labctl.py enable-check` on R1 and R2 through `testbeds/lab.yaml`. The log reads
  `R1: the enable password was accepted` and `R2: the enable password was accepted`.

## The probe, 19:57 PT

`scripts/lab/probe.sh` is read-only. It ran from 19:57:48 to 19:58:31 and answered the same
three questions as on 2026-12-19, with the same answers.

1. Do the management addresses answer on port 22? No. 10.10.20.171 (R1) and 10.10.20.172 (R2)
   each refused port 22, were open on port 23, and answered 2 of 2 pings. On R1 and on R2,
   `show ip ssh` printed `SSH Disabled - version 2.0`, a line asking for EC or RSA keys, and no
   host keys (`NONE`). The SSH path run was not named in this session.
2. Is R1 Ethernet0/3 free? Yes. CML lists it as slot 3, not connected.
3. Which images exist? CML has node definitions for `nxosv9000` (image
   `nxosv9300-10-5-1-f`), `cat8000v` (`cat8000v-17-15-01a`), and `iosv` (`iosv-159-3-m9`), and
   each is available. The `cat8000v` definition gives RAM 4096, 1 CPU, interfaces
   GigabitEthernet1 to GigabitEthernet26, and the 250 s boot timeout.

CML's licensing call answered HTTP 403. The probe reported the registration and authorization
as unknown and went on.

## Second-platform run (`second-platform-cat8000v/`), 19:58 to 20:09 PT

1. 19:58:31, the reset. It found the 2026-12-19 session's configuration and removed it: on R1
   `no router bgp 65001`, `no router ospf 1`, `default interface Ethernet0/3`, and `shutdown` on
   Ethernet0/3; on R2 `no router bgp 65002` and `no router ospf 1`.
2. 19:59:04, `cml_lab.py add-r3 cat8000v` added R3 (see "Environment"). Its day-0
   configuration was the same as on 2026-12-19: Loopback0 3.3.3.3/32, Loopback1
   172.16.3.1/24, and GigabitEthernet1 10.1.3.3/24 with the 1 s hello; OSPF area 0, router ID
   3.3.3.3; eBGP from AS 65003 to 10.1.3.1 in AS 65001 with `timers 3 9`, advertising
   172.16.3.0/24; and a local `admin` user.
3. 20:01:22, operator setup outside ncv (`labctl.py setup-ospf`, `setup-bgp`,
   `setup-r3-link`), the same commands as on 2026-12-19. R1 Ethernet0/3 then held 10.1.3.1 and
   was up/up.
4. 20:02:44, the wait. At the poll at 20:02:50, R1 saw R3 as its OSPF neighbor FULL and its BGP
   peer with one prefix learned.
5. 20:03:01, `pre` of R1, R2, and R3, then the no-change check against
   `intent-second-platform-cat8000v.yaml`: exit 0, no findings, at 20:04:54.
6. 20:04:54, the one change, on R1: `shutdown` on Ethernet0/3, which then read administratively
   down. At the poll at 20:05:17, R1 saw R3 neither as an OSPF neighbor FULL nor as a BGP peer
   with a prefix. The script then waited 15 s more.
7. 20:05:42, `post`, then `ncv diff pre post`: exit 1 with ten findings. The log reads
   `10 findings, as scripts/lab/expect-second-platform-cat8000v.txt predicts`.
8. 20:07:32, `no shutdown`. R1 Ethernet0/3 was up/up again, and at the poll at 20:07:54 R1 saw
   R3 FULL and its BGP peer with one prefix.
9. 20:08:05, `restored`, then `ncv diff pre restored`: exit 0, no findings. The run ended at
   20:09:59.
10. 20:09:59, `cml_lab.py remove-r3` stopped R3 (STOPPED after 0 s), wiped its disks, deleted
    its link, and deleted the node. The session again had no reset step, and no step after the
    restored capture changes R1's or R2's configuration. That capture still holds the run's
    OSPF and BGP configuration on R1 and R2, and nothing in the session read R1 or R2 after it.

## The ten findings

In report order, as the change report gave them (`intent_id`
`devnet-default-lab-second-platform`; `V_ADJ` 4, `V_ROUTE` 5, `V_OPER` 1):

1. `V_ADJ` R1 `ospf.interfaces.Ethernet0/3.neighbors.3.3.3.3`: FULL before, gone after.
2. `V_ADJ` R3 `ospf.interfaces.GigabitEthernet1.neighbors.1.1.1.1`: FULL before, gone after.
3. `V_ADJ` R1 `bgp.vrfs.default.neighbors.10.1.3.3`: `Established` before, `Idle` after.
4. `V_ADJ` R3 `bgp.vrfs.default.neighbors.10.1.3.1`: `Established` before, `Idle` after.
5. `V_ROUTE` R1 `routing.vrfs.default.routes.10.1.3.0/24`: was `connected`, missing after.
6. `V_ROUTE` R1 `routing.vrfs.default.routes.3.3.3.3/32`: was `ospf`, missing after.
7. `V_ROUTE` R1 `routing.vrfs.default.routes.172.16.3.0/24`: was `bgp`, missing after.
8. `V_ROUTE` R3 `routing.vrfs.default.routes.1.1.1.0/24`: was `ospf`, missing after.
9. `V_ROUTE` R3 `routing.vrfs.default.routes.10.10.10.0/24`: was `bgp`, missing after.
10. `V_OPER` R1 `interface.Ethernet0/3.oper_status`: `up` before, `down` after.

The first nine are the 2026-12-19 run's nine, in the same order. Why ten and not eleven: R3's
GigabitEthernet1 stayed up, and R3 kept 10.1.3.0/24 as a connected route, as on 2026-12-19.

The change report the run wrote on the collector, at `8827097`, from the captures before
sanitizing, is not published. Its `report.json` is byte for byte the JSON that
`scripts/render_artifacts.py` built from these copies when they were published, at `a53c7bc`. So
sanitizing changed nothing in that report. Each finding in
`docs/artifacts/lab-2026-12-20-second-platform-cat8000v-post.json` has since gained one key,
`why_parts`; without it the two are still byte for byte the same. The run's `report.md` was
written before reports gave each value as a code span, so the published Markdown, built by the
current code, differs from it in markup only: code spans and backslashes. The text a renderer
shows is the same. The run's own no-change and restored reports each hold no findings.
`tests/test_lab_evidence.py` replays these comparisons on every commit.

## What gave no finding, and the notes

- R2 lost three routes it had learned through R1: 10.1.3.0/24 and 3.3.3.3/32 (`ospf`) and
  172.16.3.0/24 (`bgp`). Its own OSPF neighbor and BGP peer held. There is no finding because
  the intent lists only R1 and R3.
- R3 lost 20.20.20.0/24 (`bgp`). The intent lists only 10.10.10.0/24 for R3.
- R1 lost its local 10.1.3.1/32, which no rule names.

The change report's "Not checked by this intent" section names R2 as a device the intent does
not list, counts one config line added and none removed on R1 (the `shutdown`), and none on
R3, and lists no interface whose status changed with no status rule naming it. It lists none
because the intent's status rule names R1 Ethernet0/3, the one interface whose status changed.
On the 2026-12-19 captures, whose intent names no status, the same note lists that interface,
marked as one whose counters a rule checks. The no-change and restored reports name R2 too,
and count nothing.

After the change comparison's verdict, the run's log printed that section: R2 not listed,
`R1: 1 added, 0 removed`, and the interface note `none`. It is in the format of ncv at
`8827097`, with plain names and no code spans.

## How it compares with 2026-12-19

The captures hold the same data as the 2026-12-19 ones. In all three stages, `SOURCE.json` and
the `ospf`, `bgp`, `routing`, and `interface` files are the same, and the nine running-configs
are the same line for line except their `! Last configuration change at` line. The stamps
here read Mon Dec 21 2026, UTC: R3 04:01:10 in all three captures, R2 04:02:16 in all three,
and R1 04:02:34 in `pre`, 04:05:00 in `post`, and 04:07:38 in `restored`.
`tests/test_lab_evidence.py` holds this, comparing the files as parsed JSON.

What differed in the session:

- The same reservation, so the first reset had the 2026-12-19 session's configuration to
  remove. On 2026-12-19 it found nothing.
- One start, and no failed start. On 2026-12-19 four starts stopped before any run.
- 29791 MiB free on the controller, where it was 29896.
- R3 read BOOTED at 136 s, where it was 151 s.
- One line more in the intent and one finding more: ten, where 2026-12-19 gave nine.
- The report's notes, printed in the log, and `add-r3`'s character count, printed beside the
  boot line. Neither was in the code the 2026-12-19 session ran.

## What was sanitized

`scripts/lab/sanitize_capture.py`, at `8827097` in the lab clone, made these copies. Only
`config.json` was edited, the same way in each of the three captures, as on 2026-12-19:

- R1, five lines: the values after `enable password`, `username cisco password 0`,
  `username admin password 0`, and the console and vty `password` lines were replaced with
  `<removed>`.
- R2, four lines: the same, without the `username admin` line.
- R3, two lines: `license udi pid C8000V sn <removed>`, where the serial number is removed,
  and `username admin privilege 15 secret 9 <removed>`, where the hash is removed and only the
  type digit is kept.
- All three routers: the certificate body was replaced with `<certificate body removed>`,
  26 lines per config.

The sanitizer printed those counts for each capture. Every sanitized config was then compared
with the published 2026-12-19 one by script: each differs in its stamp line only. So these
copies hold nothing the 2026-12-19 ones did not, except nine time stamps. The sanitizer needed
no new rule.

Addresses, interface names, routes, and the OSPF and BGP configuration are as captured. The
`raw/` directory the collector writes is not included. `tests/test_lab_scripts.py` checks that
these configs are the sanitizer's fixed point. No packet capture was taken in this run.

## What this does not establish

- One status rule, wanting `up`, on one interface an operator shut. Not a failed link, not a
  rule that wants `down`, and not R3's end of the link.
- The report's interface note listed no interface in a live report. A listed interface, the
  counters mark, a "not compared" line, and a count of interfaces with no status above 0 have
  not been seen in a lab session.
- `enable-check` met no refusal. What it does when a router refuses is checked on Unicon's mock
  devices and against the text of the 2026-12-19 transcripts only. It says "accepted" when
  Unicon reached enable mode. On 2026-12-21, in three starts that took no capture, the routers
  refused the enable password and `enable-check` printed its refusal line for each router; the
  enable-check part of `scripts/lab/README.md` records that check.
- One character count from one boot of one image. The refusal below 100 characters and the
  branches for a missing or unreadable console log have not run on a real CML.
- No new image and no new topology. A second capture of the same data adds no new shape: OSPF
  by interface is still one neighbor per link, all in area 0.
- Unicon's transcripts of this session, R3's `show install summary`, and CML's lab events were
  not read. Nothing here says what ncv's connects showed or what the connect guard did. The
  transcripts were looked for on the collector on 2026-12-22 and are gone.
- No run used the SSH path, and nothing here is evidence about ncv on NX-OS.
- ncv saw results, not causes, and there is no packet capture. A restored comparison with 0
  findings does not mean an identical lab: R1's config differs in its timestamp, and ncv
  compares no OSPF DR or BDR role and no TCP port.
- ncv checks only the devices an intent lists. R2 lost three routes with no finding.
