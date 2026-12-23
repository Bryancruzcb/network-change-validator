# Lab evidence, 2026-12-19

One real capture from a Cisco DevNet sandbox, sanitized for publishing. It is the ninth live
run with published snapshots; the earlier eight are in `fixtures/lab-2026-09-12`,
`fixtures/lab-2026-09-18`, `fixtures/lab-2026-11-20`, and `fixtures/lab-2026-11-21`. What this
run adds:

- Second platform, Catalyst 8000V (`second-platform-cat8000v/`): the first capture of a
  Catalyst 8000V, as R3, beside the lab's two IOL routers. It is the same run as
  `fixtures/lab-2026-11-21/second-platform-iosv`, with another image as R3.
- The first published capture that stores OSPF neighbors by interface
  (`ospf.<device>.interfaces.<link>.neighbors`), the shape ncv has written since PR #25.
- The first real connects of several things that had been checked offline only: `add-r3`'s
  console check (PR #19), ncv's IOS XE connect with `operating_mode=True` (PR #20), and the
  sanitizer's rule for `license udi ... sn` (PR #23).

The run's intent and predicted findings were written and merged before it ran, and sit next to
the evidence as `intent-second-platform-cat8000v.yaml` and `expect-second-platform-cat8000v.txt`.
The intent was merged in PR #16, and its rules have not changed since. The expect file was
merged in PR #16, and PR #25 rewrote its two OSPF lines to the by-interface paths. PR #25 was
merged at 17:21 PT, an hour and a half before the session began; it changed where the two OSPF
findings are reported, not which findings were predicted. Only the header comments of the two
files were reworded: when they were placed here, and once more on 2026-12-22, because PR #32 had
changed the next run's files that they point to. The change comparison gave exactly the findings
of the expect file. The match is on the findings only. The comments beside the findings in the
expect file are the prediction's reasons as written before the run; this note says which of
them the capture shows. The synthetic fixtures in `fixtures/pre` and `fixtures/post` are
unchanged and remain the demo.

## Environment

- Cisco DevNet "Cisco Modeling Labs" reservable sandbox, in a new reservation: CML 2.7.2
  (`2.7.2+build.26`) with its preloaded `default-lab` topology (10 nodes, 16 links). The run's
  first reset found nothing to reset on R1 or R2.
- R1 and R2: both IOL XE running IOS XE 17.15 (`show version` says 17.15.1), joined by a direct
  link (R1 Ethernet0/1 1.1.1.1/24 to R2 Ethernet0/1 1.1.1.2/24). Each has a static route to the
  other's LAN: R1 to 20.20.20.0/24, R2 to 10.10.10.0/24.
- R3: a Catalyst 8000V node (CML node definition `cat8000v`, image `cat8000v-17-15-01a`).
  `scripts/lab/cml_lab.py add-r3 cat8000v` created it through the CML API with a day-0
  configuration, and CML kept that configuration. The same command linked R1 Ethernet0/3 to R3
  GigabitEthernet1 while R1 was running, then started R3. The node definition asks for
  4096 MiB; the controller reported 29896 MiB free. R3's captured config says `version 17.15`.
  The fuller release comes from the image name and from R3 itself: `show install summary`
  there printed `IMG C 17.15.01a.0.193`.
- R3's boot. `add-r3`'s poll, every 15 s, read STARTED at 136 s and first saw BOOTED at 151 s.
  The `cat8000v` node definition's boot timeout is 250 s, read that day from the probe's saved
  copy of CML's node definitions, so this BOOTED did not come from the timeout. `add-r3` then
  read R3's console log, as it has since PR #19, and found one of the node definition's boot
  lines, `Press RETURN to get started!`. That was the check's first run against a real CML.
  CML's lab events were not read this time, so the two poll times are all that dates the BOOTED
  state. R3's config stamp reads 02:55:37 UTC, which is 18:55:37 PT, about when the poll saw
  BOOTED. R3's config, that stamp included, is the same in all three captures, so nothing
  changed R3's configuration after that time.
- Collector: `ncv snapshot --testbed ... --features ospf,bgp,routing,interface
  --i-am-in-a-lab` from WSL with pyATS, Genie, and Unicon 26.8 on Python 3.12.14, running ncv
  0.1.0 at commit `f3bbc7f` on `main`.
- Access path: the CML console server, as on every earlier run
  (`testbeds/cml-console.yaml.example`). R3 was reached through the same console server with
  the CML login alone and `os: iosxe` (the IOS form in `testbeds/cml-console-r3.yaml.example`).
  `second-platform-cat8000v/*/SOURCE.json` names `testbeds/lab-r3.yaml`, a local file that is
  not published. The run script refuses to start unless that file gives R3 the os its platform
  needs, `iosxe` for cat8000v.
- Driver: `bash scripts/lab/run-session.sh probe second-platform:cat8000v remove-r3`, which
  asks for the lab logins once and then runs its named steps unattended.
- Session, in Pacific time from the collector's clock (the routers' clocks run on UTC and read
  20 December): 18:52:05 to 19:04:31. The probe took 46 s, the run 11 min 38 s, and removing R3
  2 s. Every step exited 0.
- Four earlier starts that evening stopped before any run and changed nothing in the lab. Three
  stopped at the probe's router connects, because the enable password typed was not the
  routers'. Unicon reports that as `CredentialsExhaustedError ... ['default']`, the error a
  wrong CML login also gives. All three had passed the CML login check. Unicon's transcripts
  of the five connects that failed show the console at its user prompt, then `enable`, then
  three `Password:` prompts and no enable prompt. In the third start R1's console was already
  in enable mode, so its connect asked for no password and passed, and only R2 failed. One
  start stopped at the CML login check with HTTP 403.

## The probe, 18:52 PT

`scripts/lab/probe.sh` is read-only. It answered the same three questions as on 2026-11-21.

1. Do the management addresses answer? Not on port 22. From the collector over the sandbox
   VPN, 10.10.20.171 (R1) and 10.10.20.172 (R2) refused port 22, accepted a connection on
   port 23, and answered both pings. On 2026-11-21 they gave no answer on either port and no
   ping reply. On the routers, `show ip ssh` still reports SSH disabled, with no RSA or EC
   host keys. So the SSH path run (`run-ssh-path.sh`) was not started, and the capture here
   went through the console server. A telnet connection to port 23 was looked at once by hand,
   outside the session: it showed IOS's `User Access Verification` and `Username:`. No login
   was tried there, and ncv has no run over telnet.
2. Is R1 Ethernet0/3 free? Yes. CML lists it as not connected, and R1 shows it
   administratively down with no address.
3. Which images exist? CML has node definitions for `iosv` (image `iosv-159-3-m9`, 512 MiB),
   `cat8000v` (`cat8000v-17-15-01a`, 4096 MiB), and `nxosv9000` (`nxosv9300-10-5-1-f`,
   12288 MiB).

## Second-platform run (`second-platform-cat8000v/`), 18:52 to 19:04 PT

1. The reset found nothing to reset on R1 or R2.
2. `cml_lab.py add-r3 cat8000v` added R3, in the step that began at 18:53:24 (see
   "Environment"). Its day-0 configuration gave R3 Loopback0 3.3.3.3/32, Loopback1
   172.16.3.1/24, and GigabitEthernet1 10.1.3.3/24 with the 1 s hello; OSPF area 0 on the link
   and Loopback0, router ID 3.3.3.3; eBGP from AS 65003 to 10.1.3.1 in AS 65001 with `timers
   3 9`, advertising 172.16.3.0/24; and a local `admin` user.
3. Operator setup outside ncv (`labctl.py setup-ospf`, `setup-bgp`, `setup-r3-link`), in the
   step that began at 18:55:56: OSPF and eBGP between R1 and R2 on default timers, then R1
   Ethernet0/3 as 10.1.3.1/24 with the 1 s hello, in OSPF, with an eBGP peer 10.1.3.3 in AS
   65003 and `timers 3 9`. At the poll at 18:57:24, R1 saw R3 as its OSPF neighbor FULL and its
   BGP peer with a prefix learned.
4. `pre` of R1, R2, and R3, from 18:57:34 to 18:59:26, then the no-change check against
   `intent-second-platform-cat8000v.yaml`: exit 0, no findings. R3's strings in that intent
   were written from Genie's IOS parsers and the platform's documentation before any capture,
   and none needed correcting. R3's first data port is `GigabitEthernet1`, as the intent said.
   - Genie's output for IOS XE on a Catalyst 8000V normalized into the same snapshot layout as
     IOS XE on IOL, with no adapter change: R3's OSPF, BGP, routing, and interface records
     have the same keys as R1's.
   - OSPF is stored by interface in all three captures. In `pre`, R1 lists neighbor 2.2.2.2
     under `Ethernet0/1` and 3.3.3.3 under `Ethernet0/3`, R2 lists 1.1.1.1 under `Ethernet0/1`,
     and R3 lists 1.1.1.1 under `GigabitEthernet1`. Each rule's `interface` named the link its
     neighbor was stored under.
5. The one change, on R1 between 18:59:27 and 18:59:44 PT: `shutdown` on Ethernet0/3. At the
   poll at 18:59:50, R1 saw R3 neither as an OSPF neighbor FULL nor as a BGP peer with a
   prefix. The script then waited 15 s more before the post capture.
6. `post`, then `ncv diff pre post`: exit 1 with nine findings.
   - On R1: `V_ADJ` for OSPF neighbor 3.3.3.3 on Ethernet0/3 (gone) and BGP peer 10.1.3.3
     (`Established` before, `Idle` after); `V_ROUTE` for 10.1.3.0/24 (was `connected`),
     3.3.3.3/32 (was `ospf`), and 172.16.3.0/24 (was `bgp`).
   - On R3: `V_ADJ` for OSPF neighbor 1.1.1.1 on GigabitEthernet1 (gone) and BGP peer 10.1.3.1
     (`Established` before, `Idle` after); `V_ROUTE` for 1.1.1.0/24 (was `ospf`) and
     10.10.10.0/24 (was `bgp`).

   R3's snapshot shows its OSPF neighbor gone and its BGP peer `Idle`. ncv read R1 about a
   minute after the shutdown and R3 about two minutes after it. The IOSv R3 of 2026-11-21 read
   `Active` in its post capture. That is what two captures read. It does not show a difference
   between the images. This run has no packet capture, so nothing shows how either side ended.
7. Why nine and not ten: R3's GigabitEthernet1 stayed up, and R3 kept 10.1.3.0/24 as a
   connected route. The prediction counted on that.
8. What gave no finding, and why.
   - R2 was not unaffected. Its own OSPF neighbor and BGP peer held, but it lost three routes
     it had learned through R1: 10.1.3.0/24 and 3.3.3.3/32 (`ospf`) and 172.16.3.0/24
     (`bgp`). There is no finding because the intent lists only R1 and R3, so ncv checked
     nothing on R2.
   - R3 lost 20.20.20.0/24 (`bgp`). The intent lists only 10.10.10.0/24 for R3.
   - R1 lost its local 10.1.3.1/32, which no rule names.
   - R1's Ethernet0/3 went down with error counters still 0. This run's intent named no
     `oper_status` (ncv had no status rule then), so its interface rules checked error counters
     only.
9. `no shutdown` in the step that began at 19:02:03; R1 saw R3 FULL and Established with a
   prefix again by the poll at 19:02:25. Then `restored` and `ncv diff pre restored`: exit 0,
   no findings. The normalized JSON of restored equals pre. R1's config differs only in its
   `Last configuration change` line, and R2's and R3's configs are the same in all three
   captures.
10. `cml_lab.py remove-r3` then stopped R3, wiped its disks, deleted its link, and deleted the
    node. The session had no reset step, so R1 and R2 kept the run's OSPF and BGP
    configuration when it ended. Every run script resets R1 and R2 before it starts.

`tests/test_lab_evidence.py` replays these comparisons on every commit. The change report the
run itself wrote on the collector, from the captures before sanitizing, is not published. It
was compared with `docs/artifacts/lab-2026-12-19-second-platform-cat8000v-post.json`, which
`scripts/render_artifacts.py` builds from these copies: the two hold the same data, and their
Markdown forms are the same text. So sanitizing changed nothing in that report.

## What ncv's connects showed

Unicon writes a transcript of each console connection on the collector. Extracts of that
evening's transcripts are in `console-extracts/` (see "The console extracts" below). What they
show about the nine connects ncv made (R1, R2, and R3 for each of the three captures):

- ncv passes `operating_mode=True` on an IOS XE connect so that Unicon skips its
  controller-mode step. None of the nine extracts holds `show version | include operating
  mode`. The connects `labctl.py` made in the same session do not pass the argument, and each
  of them ran that command. Before this run the argument had been seen to work on Unicon's
  mock devices only.
- After the login each connect typed `enable` twice and `show install summary`, then the
  capture's own commands. IOL does not have `show install summary`: R1 and R2 answer `% Invalid input
  detected`, Unicon logs `Could not learn the os version`, and the connect goes on. R3 answers
  the command and lists `17.15.01a`.
- R3's console showed `R3>` at the first connect, and `enable` gave `R3#` with no password
  prompt. The day-0 configuration sets no enable secret. At the second and third connects the
  console was already at `R3#`. No first-boot dialog appeared at any connect.
- ncv's connect guard refused none of the nine connects. That shows it does not refuse these
  healthy routers. No router was at a loader, boot-mode, first-boot, or configuration prompt,
  so the refusals themselves are still checked offline only.

## The console extracts

`console-extracts/` holds 29 text files, 1392 lines in all: one for each of the session's 23
router connects, and one for each of the six connects of the three earlier starts that stopped at
the probe. They were made that evening and added here on 2026-12-22. In time order, by the step
that made the connect:

| Step | Extracts |
|---|---|
| failed start 1, 18:16 | `failed-start-R1-cli-20261219T181613419.txt`, `failed-start-R2-cli-20261219T181627044.txt` |
| failed start 2, 18:30 | `failed-start-R1-cli-20261219T183039126.txt`, `failed-start-R2-cli-20261219T183052712.txt` |
| failed start 3, 18:48 | `failed-start-R1-cli-20261219T184814940.txt`, `failed-start-R2-cli-20261219T184836167.txt` |
| labctl.py probe | `R1-cli-20261219T185211618.txt`, `R2-cli-20261219T185230136.txt` |
| labctl.py reset | `R1-cli-20261219T185252947.txt`, `R2-cli-20261219T185308415.txt` |
| labctl.py setup-ospf | `R1-cli-20261219T185557131.txt`, `R2-cli-20261219T185612563.txt` |
| labctl.py setup-bgp | `R1-cli-20261219T185628180.txt`, `R2-cli-20261219T185643994.txt` |
| labctl.py setup-r3-link | `R1-cli-20261219T185701306.txt` |
| labctl.py wait-r3-up, before pre | `R1-cli-20261219T185719424.txt` |
| ncv pre | `R1-cli-20261219T185735476.txt`, `R2-cli-20261219T185818329.txt`, `R3-cli-20261219T185853630.txt` |
| labctl.py r3-shut | `R1-cli-20261219T185927852.txt` |
| labctl.py wait-r3-down | `R1-cli-20261219T185944700.txt` |
| ncv post | `R1-cli-20261219T190016022.txt`, `R2-cli-20261219T190057034.txt`, `R3-cli-20261219T190130994.txt` |
| labctl.py r3-noshut | `R1-cli-20261219T190204177.txt` |
| labctl.py wait-r3-up, after the undo | `R1-cli-20261219T190220118.txt` |
| ncv restored | `R1-cli-20261219T190236229.txt`, `R2-cli-20261219T190318632.txt`, `R3-cli-20261219T190354040.txt` |

Two short scripts, not kept in the repo, made each file from the transcript of the same name,
which Unicon had written to `/tmp`. One made the session's 23 files and the other the six of the
failed starts:

- Each kept every line before the first command Unicon ran, so the whole connect up to there,
  and after that every line marked as Unicon's own (`%UNICON-`, or `+++` on both sides). A
  refused connect ran no command, so its extract is the whole transcript but for the last
  bullet's changes.
- In the session's 23 files the script also kept the 13 lines of the transcript, blank ones
  included, after the marker of each of the two connect-time commands, `show version | include
  operating mode` and `show install summary`. IOL refuses the second one in a few lines, so in the
  20 files from R1 and R2 those 13 lines run on into what came next: its echo and the first two or
  three lines after it. R3's answer fills the 13 lines, so R3's three files hold nothing of what
  came next. The header in the files does not say so.
- Each left out every other line: what the routers answered to the captures', the probe's, and the
  polls' own commands, and the configuration lines the setups sent. So an extract shows which
  commands Unicon ran and when, not what they answered. Of a configuration step it shows the
  marker and, in those 13 lines, the first two lines sent.
- Each dropped blank lines and carriage returns, replaced whatever followed the colon of a
  password prompt with `<hidden>`, and put the three `#` lines at the top.

Before they were added, every line was read, and nothing more was masked or removed. No password
is in them: what follows a password prompt, if anything, is another prompt or a line of Unicon's,
never typed text. `sanitize_capture.py` changes nothing in them. The login name `developer` and
the addresses are ones this repository already names. The full transcripts were looked for on
2026-12-22 and are no longer on the collector, so the extracts cannot be made again.

`tests/test_console_extracts.py` checks the table and these claims against the files: what the
nine ncv connects met and typed (above), the five refused connects under "Environment", how long
after the shutdown ncv read R1 and R3 (step 6 of the run), and, in `scripts/lab/README.md`, that
21 of the session's 23 connects found the console in enable mode and one was asked for the
password. Each row of the table is held to what its files show the step sent, and the rows to
the order the steps ran. The test also holds one checksum of the 29 files, the one
`LC_ALL=C sha256sum *.txt | sha256sum` prints in that folder on Linux, so a later change to any
byte of them fails it.

## What was sanitized

`scripts/lab/sanitize_capture.py` made the copies of the captures. Only `config.json` was edited,
the same way in each of the three captures:

- R1, five lines: the values after `enable password`, `username cisco password 0`,
  `username admin password 0`, and the console and vty `password` lines were replaced with
  `<removed>`.
- R2, four lines: the same, without the `username admin` line.
- R3, two lines: `license udi pid C8000V sn <removed>`, where the serial number is removed,
  and `username admin privilege 15 secret 9 <removed>`, where the hash is removed and only the
  type digit is kept.
- All three routers: the certificate body was replaced with `<certificate body removed>`,
  26 lines per config. On R1 and R2 it is the self-signed certificate. On R3 it is the
  `certificate ca 01` under `crypto pki certificate chain SLA-TrustPoint`.

This is the first real capture to meet the `license udi ... sn` rule and the first to hold a
`certificate ca` body. Every config was read line by line before publishing, R3's first
because no capture had come from a Catalyst 8000V. Nothing else needed removing, and the
sanitizer needed no new rule.

Addresses, interface names, routes, and the OSPF and BGP configuration are as captured. The
configs' `Last configuration change` lines read `Sun Dec 20 2026`, because the routers' clocks
run on UTC; the directory's date is the collector's. The `raw/` directory the collector writes
is not included. `tests/test_lab_scripts.py` checks that
these configs are the sanitizer's fixed point. No packet capture was taken in this run.

## What this does not establish

- One more image only: IOS XE 17.15 on a Catalyst 8000V, as R3, beside the same IOS XE 17.15
  IOL R1 and R2. Still one simulated lab, reached through the console server, with Genie 26.8.
  Other Genie releases were not tried.
- No run used the SSH path. The management addresses refuse port 22 and the routers report SSH
  disabled. That they now accept port 23 is recorded above and was not used.
- Nothing here is evidence about ncv on NX-OS. ncv has still never talked to an NX-OS device.
- One R3 reached BOOTED before its node definition's timeout with a boot line in its console
  log. That is one boot of one image. `add-r3` printed no character count beside a boot line
  then, so its 100-character limit for a console with no boot line was not exercised. Nor were
  its branches for a missing or unreadable console log.
- OSPF by interface was captured for one neighbor per link, all in area 0. No router here
  sees the same router id on two links, a multi-area adjacency, a virtual or sham link, or the
  same link name in two VRFs.
- ncv saw results, not causes. Nothing shows how either side's OSPF adjacency or BGP session
  ended: there is no packet capture.
- The no-change check compares the pre capture with itself. It shows the pre capture met every
  rule, not that two captures agreed.
- A restored comparison with 0 findings does not mean an identical lab. R1's config differs in
  its timestamp, and ncv compares no OSPF DR or BDR role and no TCP port.
- This run's intent named no `oper_status` (ncv had no status rule then), so its interface
  rules checked error counters only. R1's Ethernet0/3 going down gave no interface finding.
- ncv checks only the devices an intent lists. R2 lost three routes with no finding.
