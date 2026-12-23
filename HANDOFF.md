# Handoff

Working notes for whoever picks this up next, human or AI. Everything described here is on `main`.
"Start here" is the short version. "Current state" has one bullet for each pull request from #16
on, "What landed" has the full notes, "Invariants" says what must not change, and "Open" says what
is not known.

## Start here (2026-12-23)

**What this is.** `ncv` is a small Python command-line tool. It takes a snapshot of a network from
before a change, one from after it, and a checklist written before the change. It names each rule
that failed, on which router, and why. A snapshot is up to five JSON files. They come from a Cisco
lab through pyATS and Genie, from a Nokia SR Linux lab through a collector of its own, or from a
folder. `ncv` configures no device, and its live capture is for labs only. `README.md` opens with a
one-minute summary, and `docs/EXPLAIN.md` says what may and may not be said of the project.

**What is done.** Everything asked for. The last request was step 14, on 2026-12-22: "I want all of
this done. Every single one done." It had 38 items. PRs #41 to #61 built them, or dropped them with
a recorded reason. The published evidence is thirteen runs in a Cisco DevNet CML sandbox, one router
there read over the console and over SSH, one run of two Nokia SR Linux routers in containers on one
PC, and two captures of a virtual switch that Cisco shares with everyone, which are no run. The twelve
runs from 2026-09-18 on had their findings predicted and merged first, and each gave exactly those.
There are 4363 tests.

**What is left.** Nothing is owed. An NX-OS capture is possible later. `ncv` has never talked to an
NX-OS device: on 2026-12-23 Cisco's catalog showed its always-on NX-OS sandbox under maintenance, with
no date for its return, so the always-on run was made on an IOS XE one (PR #61). If Cisco brings the
card back, `docs/ALWAYS-ON.md` has the steps. Only Bryan can run it, with his Cisco account.

**How to go on**, if the NX-OS card can be started:

1. Bryan follows `docs/ALWAYS-ON.md`, which is written for a person who is not a network engineer.
   In the end it is `git pull` and `bash scripts/lab/run-always-on.sh nxos` in the lab clone in WSL.
   Then he gives the exit number and the name of the log.
2. After exit 0, publish the two captures by "Before anything is published" in that file, as PR #61
   did. The device is shared, so read every line first. A configuration that names a person is not
   published.
3. After exit 1, start from what the run kept: the masked raw answers in
   `output/lab/always-on-<os>-<stamp>-raw` and the masked login in the folder that ends in `-unicon`.
4. Either way, correct the sentences the run made false. `CAVEATS` in `tests/test_always_on.py`
   lists the ones that say it has not run on NX-OS, and `scripts/lab/sweep.sh` finds them. The sweep
   leaves this file out, so search it by hand for `NX-OS` and `always-on`.

"Open" lists limits to know about, not work somebody waits for. The file ends with ideas that nobody
has asked for. Ask Bryan before building one.

The rest of this section is for whoever does the work.

**Decisions already made.** Do not reopen these:

- Everything under "Invariants -- do not regress".
- The guard, not Unicon's `mit=True` (PR #18); mode rows per `os` (PR #20); question rows wider
  than Unicon's own statements (PR #21); `SENDLINE_AFTER_CRED` out of the example testbeds. A silent
  console still gets Unicon's return, because a healthy router can need it (PR #53).
- A run's intent and `expect-<run>.txt` are written and merged before it runs. A run that misses
  its prediction is still published, with what happened, and its expect file stays as made. Only
  its header comments may be corrected later. An always-on capture has no prediction, because
  nobody here changes anything on a shared device.
- `main` takes fast-forwards: push a branch, let the three CI jobs pass on that exact commit, then
  fast-forward `main` to it. PRs #13 to #61 went in this way (#54 was closed unmerged), so their
  hashes match on `main`.
- The ten ideas under "Looked at and left", near the end of "Open", stay out.
- OSPF DR and BDR roles and TCP connections stay out of the comparison (step 7 of "The steps so
  far").
- The second brand is Nokia SR Linux, and the README's demo is a silent animation drawn from the
  tool's real output. Arista and a recording of Bryan's own were the other choices he was offered.
- Read every line of a capture, a console extract, or a log before it is published, and stop and
  ask Bryan if anything in it looks sensitive.

**Gotchas.**

- Clones. `%USERPROFILE%\git\network-change-validator` is the Windows working clone.
  `~/network-change-validator` inside WSL is the lab clone: it has `.venv` with Unicon 26.8, the
  gitignored testbeds, and past runs' `captures/` and `output/lab/`, which are not sanitized. Pull it
  before a session. `%USERPROFILE%\network-change-validator` is a stale clone at PR #12; do not use
  it.
- Leftovers that may be deleted: the test clones in WSL under `~/ncv-wt`, one for each branch of
  step 14, the older one at `~/ncv-verify`, the worktrees in `%USERPROFILE%\git\ncv-worktrees`, and
  any local `wip/` or `try/` branch left in the Windows clone. Two of the WSL clones, `srlinux` and
  `srl-state`, hold captures of SR Linux rehearsals, which are development data and not evidence.
  Nothing in `main` reads any of these.
- Testing a branch in WSL without touching the lab clone: make a second clone with
  `git clone ~/network-change-validator <folder>` and
  `ln -s ~/network-change-validator/.venv <folder>/.venv`. For each check, in that clone:
  `git fetch /mnt/c/Users/<user>/git/network-change-validator <branch>`,
  `git checkout --detach FETCH_HEAD`, then
  `PYTHONPATH=$PWD/src .venv/bin/python -m pytest -o addopts="" -q`. Two builders at once need
  two such clones.
- Windows has no `python3`: use `.venv/Scripts/python.exe`. On Windows 439 tests skip, among them
  `tests/test_live_unicon.py`, `tests/test_lab_lib.py`, and the replays of Genie's own OSPF data;
  run those in WSL.
- `tests/test_live_unicon.py` takes about 140 s in one process. Its tests are independent, so split
  them into eight shards by test id and run those together: about 35 s. A shell that starts pytest
  in the background needs `set -m`, or two Ctrl-C tests in `tests/test_lab_lib.py` fail. A mock
  device that stays alive and prints nothing holds its test for about seven minutes.
- While the lab's VPN is open in WSL, its name server does not answer, and every test that uses
  Unicon's mock devices waits on it: on 2026-12-22 `tests/test_live_unicon.py` timed out on every
  branch for that hour. Close the VPN before a WSL suite, or run it with
  `RES_OPTIONS="timeout:1 attempts:1"`. The always-on sandboxes need no VPN, so close it for that
  run too.
- Do not run the test suite in WSL while a lab session or the SR Linux lab runs. Unicon's mock
  devices write transcripts named like the lab's (`R1-cli-*`) into the same `/tmp`, and the two SR
  Linux containers take about 4 GB of a WSL that has about 7.
- A session asks for three things: the CML username, the CML password, and the routers' enable
  password. The last is not the CML or VPN password. Bryan does not know it by heart, and he sets
  `NCV_LAB_PASS` in his own terminal before a session, so nothing is typed or shown. Never print it,
  put it in a chat, or copy it into this repo.
- When the routers refuse the enable password, a session says so before any run and stops. Check
  the password and start again; there is no need to wait first. If the line about a console at a
  password prompt comes back a second time, wait a minute. What this rests on is in
  `scripts/lab/README.md`, "What a retry soon after a refusal meets".
- On 2026-11-20 a password pasted into a hidden prompt in an embedded terminal did not arrive.
  Type logins in a real terminal.
- A second start of `run-always-on.sh` inside the same minute stops at step 2 with `already exists`.
  Start it again a minute later.
- The by-hand console check needs a terminal: `ssh -tt developer@10.10.20.161 "open
  /default-lab/R1/0"`. Without `-tt` the console server answers `Can't use tty` and disconnects.
- Unicon writes its console transcripts to `/tmp` in WSL, where a restart can clear them. Since PR
  #47 a session keeps masked extracts of its own in `output/lab/session-<stamp>-unicon`. Those of
  2026-12-19 and three of 2026-12-22 are published. The transcripts of 2026-12-20 are gone.
- Docker Desktop answers inside WSL since 2026-12-22, and the SR Linux lab needs nothing else
  installed. Check with `wsl -e docker ps`.
- Tests hold `scripts/lab/README.md`, `docs/`, and `docs/artifacts` to the code and to the published
  runs, so a script, a report change, or a new run fails them until the page follows. "Publishing a
  run" in `scripts/lab/README.md` and in `scripts/lab/srlinux/README.md` lists most of them. No test
  reads this file. On Windows check `docs/artifacts` with `git diff`, not `git status` (CRLF), and
  restore the checkout with `git checkout -- docs/artifacts` afterwards.
- When a session's own folder is not this repo, the first Bash call that commits or pushes
  here is refused once with "Repeat the identical Bash call once now". Send the same call
  again.
- Parallel builders work in git worktrees outside the repo, and run the tests with the main
  clone's Python and `PYTHONPATH=src`. Merge one branch at a time: rebase the next one onto the
  new `main`, run the tests again, then push. A note written before the last rebase names commits
  that are not on `main`; the notes of PRs #41 to #55 still do in places.

**How to run and test.** "Verify" below, on Windows through `.venv/Scripts/python.exe`. In WSL,
`.venv/bin/python -m pytest` runs all 4363. The `dev` extra now holds `markdown-it-py`. In an
environment made before PR #34, run `pip install -e ".[dev]"` again, or the tests that parse
`report.md` skip (`tests/test_report_render.py` and `tests/test_code_spans.py`). In CI they fail in
place of skipping. Lab runs: "Running a session" in `scripts/lab/README.md`, and
`scripts/lab/srlinux/README.md` for the SR Linux lab.

**Model plan.** For step 14 Bryan asked for a swarm: builders on Opus at extra-high effort
(`model: 'opus'`, `effort: 'xhigh'`), and Fable to review and fix. One plan review and one code
review for each PR, both on Fable at high effort. Run 3 to 6 agents at a time and never more than
15. Sonnet at low effort does sweeps and runs commands. No Haiku. Report the model mix after each
run. Until PR #39, Opus built at high effort.

**Skills to load.** `loop-engineering` for the build and review loop, `merge-it` for each PR, and
`unslop` for every note. Read the paradigm rulebooks before any code.

## Current state

- Everything below is on `main`. PRs [#1](https://github.com/Bryancruzcb/network-change-validator/pull/1)
  through [#11](https://github.com/Bryancruzcb/network-change-validator/pull/11) went in as
  fast-forwards, so every hash quoted in these notes is the hash the commit carries on
  `main`. Six commits on 2026-09-18 went straight to `main` without a PR (see "Direct
  commits"). No open PRs, no open issues, and every merged branch is deleted.
- PR #12 went in as a squash (`e539627`). PRs #13, #14, and #15 went in as fast-forwards, so
  `ee58e95`, `017541c`, and `914431e` are the hashes their commits carry on `main`.
- PR [#16](https://github.com/Bryancruzcb/network-change-validator/pull/16) holds eight pieces
  of prepared work and two rounds of fixes, one after a design review and one after an
  examination of the whole branch, described below from "PR #16, BGP neighbors keyed by VRF"
  on. It went in as a fast-forward, 17 commits on top of `914431e`. Four of its runs ran on
  2026-11-21.
- PR #17 publishes those four runs: their sanitized captures in `fixtures/lab-2026-11-21`, three
  link captures, their reports in `docs/artifacts`, and each run's intent and expect file moved
  beside its evidence. See "PR #17, the 2026-11-21 evidence".
- PR #18 makes a capture refuse a device at a loader, ROMMON, or boot-mode prompt, and at every
  question the connect dialogs of Unicon 26.8's `nxos`, `iosxe`, and `ios` plugins would
  answer, with nothing sent. Unicon still presses return where no prompt is on the screen yet:
  `docs/LIVE.md`, "What the guard does not stop", says when and how often. Its refusals are checked
  against Unicon's mock devices only. It refused none of nine connects to healthy routers on
  2026-12-19, and none of 29 on 2026-12-22. See "PR #18, the connect guard at
  loader, boot-mode, and other unanswered prompts".
- PR #20 makes a capture refuse a device left in a mode that Unicon's connect would leave by
  itself: configuration mode, a shell, IOS XE maintenance mode, and the others in
  `GUARDED_MODES`, chosen by the device's `os`, with nothing sent. An IOS XE connect also no
  longer runs the plugin's controller-mode step. The mode rows are checked against Unicon's mock
  devices only. On 2026-12-19 nine real IOS XE connects passed `operating_mode=True` and none
  ran the controller-mode step. See "PR #20, modes refused at connect".
- PR #19 makes `cml_lab.py add-r3` read R3's console log once CML says R3 is BOOTED, and stop
  when that console is silent. It ran against a real CML on 2026-12-19, 2026-12-20, and
  2026-12-22, and found a boot line each time. See "PR #19, a console check after CML's BOOTED".
- PRs #18, #20, and #19 went in as fast-forwards, in that order: `68f85d8` is PR #18's commit
  on `main`, PR #20's two commits follow it, and PR #19's one commit follows those.
- PR #21 makes the guard refuse a healthy router at `lab-rommon>` and an NX-OS switch at
  `core-uploader>`, where Unicon would send `boot`, and keeps its question rows wider than
  Unicon's own statements, a decision measured on the mock devices. It went in as a
  fast-forward. See "PR #21, the guard's ROMMON and loader rows, and why its question rows
  stay wide".
- PR #22 fixes what a second examination of PR #21 found: the guard refuses a `switch:`
  boot-loader prompt after other text on its line, where Unicon would boot, except where Unicon's
  login or password statement answers first; tests pin the question rows' reach past a following
  syslog line and the loader row's missing end anchor; the notes give the prompt-recovery keys
  measured in each case; and the notes and tests now follow how Unicon really matches, the last
  line only for a pattern that ends in `$` and holds no `\r` or `\n`. Checked against Unicon's
  mock devices and its own matcher only. It went in as a fast-forward. See "PR #22, what a
  second examination of PR #21 found".
- PR #23 closes the capture sanitizer's known gaps: `scripts/lab/sanitize_capture.py` now
  redacts the secret forms the "Open" section listed, catches a hash or a type 7 or type 6
  string under any keyword, and refuses a run whose certificate body has no `quit`. Checked on
  made-up lines only, until its `license udi` rule met a real line on 2026-12-19. It went in as
  a fast-forward. See "PR #23, the sanitizer's gaps closed".
- PR #24 closes what a closer look at PR #23 found: four secret forms on PR #23's list still
  passed (a key of digits only, a `radius server` block's key-wrap keys, an IKEv2 profile's own
  key, NX-OS's community map), and its `snmp-server host` rule blanked NX-OS lines that hold no
  community. It also adds the HSRP, VRRP, and GLBP passwords, an Easy VPN client's key, and
  `client <address> key` under dynamic-author, which were on no list, and says what is still not
  caught. Checked on made-up lines only. It went in as a fast-forward. See "PR #24, what a closer
  look at PR #23 found".
- PR #25 keys OSPF neighbors by the link Genie lists them under, so one router id on two links is
  two records and no longer aborts the capture. Snapshots published before it keep the flat
  shape and report the same findings at the same paths. Each prediction with an OSPF finding has
  a next-run copy in `scripts/lab` with the new paths. It was checked on Genie 26.8's own data
  only. The 2026-12-19 capture is the first in the new shape. It went in as a fast-forward. See
  "PR #25, OSPF neighbors keyed by interface".
- PR #26 makes the pcap summaries mark a retransmission that TCP sent as a larger segment, so
  R2's one NOTIFICATION in the BGP VRF summary no longer reads as two. Two published summaries
  changed, by five lines, each gaining only the mark. It went in as a fast-forward. See "PR #26,
  retransmissions that TCP repacketized".
- PR #27 publishes the 2026-12-19 run: the same third-router run as 2026-11-21's, with R3 on a
  Catalyst 8000V. Its sanitized captures are in `fixtures/lab-2026-12-19`, its reports in
  `docs/artifacts`, and its intent beside its evidence. The run gave exactly the nine findings
  predicted. It went in as a fast-forward. See "PR #27, the 2026-12-19 evidence".
- PR #28 makes the lab scripts say that a router refused the enable password, where they used
  to print the error a wrong CML login also gives, and makes a session check that password
  before any run. It also rewords `run-ssh-path.sh`'s exit 4, stops the second-platform run
  before any login when its intent or expect file is missing, and prints two things the
  2026-12-19 note had to read by hand: the console's character count beside a boot line, and
  each node definition's boot timeout and boot lines. Checked offline and on Unicon's mock
  devices only then. The password check and the count have met the lab since (PRs #36 and #39). It
  went in as a fast-forward. See "PR #28, a refused enable password said plainly".
- PR #29 adds an interface status rule. An intent's interface rule may say `oper_status: up` or
  `oper_status: down`, and a post capture that disagrees gives a `V_OPER` finding. No recorded
  intent named it then, so no published lab finding changed. The demo intent names it, and the demo
  now gives 9 findings in five classes. Checked by replaying the published captures. It went in
  as a fast-forward. See "PR #29, an interface status rule".
- PR #30 adds a section to every report, "Not checked by this intent". It names the devices in
  the snapshots that the intent does not list, and counts, per intent device, the config lines
  that differ between the two snapshots and that no rule names. These are not findings: the
  exit code and the findings do not change. It gives counts and never lines. The ten reports in
  `docs/artifacts` were rebuilt; the charts did not change. The report format stays 1. It went
  in as a fast-forward. See "PR #30, what the intent did not cover".
- PR #31 adds a third note to that section. For each intent device it lists the interfaces
  whose status differs between the two snapshots and that no status rule names, with the
  status each snapshot reports. It is not a finding: the exit code and the findings do not
  change. Replayed on the published captures, five post comparisons list the one R1 interface
  the operator shut, and every other comparison lists none. The ten reports in `docs/artifacts`
  were rebuilt; the charts did not change. The report format stays 1. It went in as a
  fast-forward. See "PR #31, interfaces whose status changed with no status rule".
- PR #32 prepares the next lab session and touches no lab. The next second-platform run reads
  its intent from `scripts/lab` on every platform, and that intent adds one rule to the
  recorded one: R1 `Ethernet0/3` must be `up`. Each prediction gains `V_OPER R1
  interface.Ethernet0/3.oper_status`, which makes ten findings. A run's log now prints the
  report's "Not checked by this intent" notes after the findings check, every exit after
  `lab_init` scans the log for a password value, a session checks a second-platform run's
  intent and expect file before any prompt, and `scripts/lab/sweep.sh` holds the stale-claim
  search. No recorded file, report, or chart changed. It went in as a fast-forward. See
  "PR #32, the next run predicts a status finding".
- PR #33 makes the pcap tools compare bytes. `bgp_pcap.py` marks a segment
  `(retransmission)` only when its bytes equal the bytes first seen at those positions, and a
  segment whose bytes differ gets an `(overlap: ...)` mark. A frame the capture cut short is
  refused with exit 2. `scripts/lab/regen_summaries.py` lists every published capture with the
  tool that wrote its summary, and checks or rewrites them in one command. No published
  summary changed. It went in as a fast-forward. See "PR #33, pcap marks that compare bytes".
- PR #34 makes the report's notes say more, and keeps two checks in the repo that reviews had
  run by hand. A listed interface whose counters a rule checks is marked. "Not compared" says
  which snapshot lacks the data. Interfaces with no status in either snapshot are counted, so
  `none` cannot hide them. `~` is escaped and quotes stay as typed. `report.json` gains three
  keys, and the format stays 1. Underneath, `policy.py` and `unchecked.py` read snapshots
  through one module, policy ids are checked, and the report pair is written through
  temporary files. A second reading that imports nothing from ncv, and a parse of
  `report.md` with a Markdown library, are tests now. It went in as a fast-forward. See
  "PR #34, notes that say more".
- PR #35 writes every value ncv read as a Markdown code span in `report.md`: the intent id in
  the title, a finding's device and path, each value its reason quotes, and each name and
  status in the notes. ncv's own words stay plain text. A reason now comes in parts
  (`Finding.why_parts`) that tell the two apart. A run of more than 32 backticks is cut to
  32, because GitHub reads no code span fence longer than 80. `report.json` is the same byte
  for byte, and the format stays 1. PR #46 changed the path, the policy id, and the cut. It went in
  as a fast-forward. See "PR #35, values as
  code spans".
- PR #36 publishes the 2026-12-20 session as `fixtures/lab-2026-12-20`, the tenth live run:
  the 2026-12-19 Catalyst 8000V run again, with a status rule on R1 `Ethernet0/3`. The change
  comparison gave exactly the ten findings predicted, the tenth the first `V_OPER` from a
  device. Its captures hold the same data as the 2026-12-19 ones: only nine configuration
  time stamps are new. The sweep script knows seven more phrases, and "Publishing a run" has
  a step to search for the last published day. It went in as a fast-forward. See "PR #36,
  the 2026-12-20 evidence".
- PR #37 builds four small ideas for the pcap decoder. A SYN or FIN that rides on payload is
  recorded at the number it uses, so the same flag sent again alone is marked. The overlap
  mark says where the first differing byte is. No IPv4 fragment is read as a packet: each is
  left out and counted. And tests hold where the signed sequence distance changes sign. No
  published summary changed. It went in as a fast-forward. See "PR #37, pcap marks for
  flags, a byte position, and fragments".
- PR #38 builds eleven small ideas. A second-platform run's intent and expect file are read
  before any login, by `scripts/lab/check_inputs.py`, and a bad one stops the session with
  one line that never quotes the file. A refused packet capture is a step in the log. The
  password warning says a short or common password also matches ordinary text, and matches
  what it always did. `write_report` puts the previous `report.md` back when `report.json`
  cannot be replaced. The config size line takes ASCII digits only. `report.json` is the
  same byte for byte. It went in as a fast-forward. See "PR #38, small ideas for the session
  scripts, the report writer, and the tests".
- PR #39 records a lab check of 2026-12-21 with no capture. In three starts of
  `run-session.sh probe` R1 and R2 refused the enable password, the first typed wrong on
  purpose. `enable-check` printed its refusal line each time and nothing ran: its first
  refusal on real routers. About 46 to 48 s after a refusal each console was back at its
  plain user prompt, where a mock device read right after its refusal was at its password
  prompt. No start that day
  had its password accepted. It went in as a fast-forward. See "PR #39, a refused enable
  password on real routers".
- PR #40 changes this file only. It writes down what Bryan asked for on 2026-12-22, step 14
  of "The steps so far": every idea that was left, in four lists.
- PR #41 publishes the 2026-12-19 session's 29 console extracts, held by one checksum, and corrects
  three comments in recorded files. No script changed. See "PR #41, the 2026-12-19 console extracts
  and three recorded comments".
- PR #42 adds a workflow, `change-check`, that runs `ncv diff` on each change folder
  (`changes/<name>`) a pull request adds or edits, and passes or fails it. It reads saved snapshots
  only. It has passed and, on the throwaway PR #54, failed on GitHub. See "PR #42, change folders
  checked in a pull request".
- PR #43 builds six small ideas for the pcap tools and their tests: the fragment line gives frame
  numbers, a FIN on payload has a mark of its own, and the seeded test's floors hold on seeds 0 to
  999. No published summary changed. See "PR #43, pcap fragment frames, FIN marks, and floors that
  hold".
- PR #44 lets an expect file predict the report's notes in `NOTE` lines, refuses a second-platform
  pair whose OSPF lines do not match its intent before any login, and gives a refused intent its
  field, words, and value (`IntentError`). See "PR #44, predictions that cover the notes, and checks
  before a login".
- PR #45 stores two new facts in a capture: each interface's admin state, `enabled`, and each
  device's capture times, `captured`. A `V_OPER` reason says which case it is when the post record
  holds `enabled`. Older snapshots load and read as before. See "PR #45, admin state and capture
  times".
- PR #46 writes a finding's path in parts and its policy id as a code span in `report.md`, writes a
  long run of backticks exactly, and adds `why_parts` to `report.json`. The format stays 1. The
  published reports were rebuilt. See "PR #46, report values in parts".
- PR #47 adds four helpers for a lab session: a line for a console left at a password prompt,
  `enable-retry`, masked extracts of the session's transcripts, and CML's packet count on R3's link.
  Built offline. The last three ran on 2026-12-22, and R2 showed the console the first one looks for.
  See "PR #47, lab helpers for the next session".
- PR #48 changes notes only: this file and `docs/CHANGE-CHECK.md`.
- PR #49 adds a second collector, `ncv snapshot --srlinux`, which reads a Nokia SR Linux lab over
  HTTPS JSON-RPC with no new dependency, and a containerlab lab for it. The rules and the report did
  not change. See "PR #49, a second router brand, Nokia SR Linux".
- PR #50 opens the README with an animation of the offline demo and a one-minute summary, and tells
  the 2026-12-20 run on one page, `docs/PREDICTED-RUN.md`. See "PR #50, the top of the README".
- PR #51 gives an SR Linux capture the admin state and the capture times, before its first recorded
  run. See "PR #51, SR Linux admin state and capture times".
- PR #52 prepares three pieces of the next session, `admin-state`, `r3-ssh`, and `link-stop`, with
  their predictions and the one command that runs them, and adds `WHY` lines, which predict a
  finding's reason word for word. See "PR #52, the runs for the next lab session".
- PR #53 keeps Unicon from pressing return at a guarded prompt that comes up after a console
  server's escape line, and stops the guard's tests from failing on a busy PC. It has met real
  routers at healthy consoles only. See "PR #53, the return Unicon presses before the guard sees a
  prompt".
- PR #54 was a throwaway, closed unmerged. It gave `change-check` a folder that breaks nine rules and
  one it cannot read, and the run on GitHub failed and named both (run 51281476776).
- PR #55 predicts the two status reasons of the SR Linux run word for word. See "PR #55, the two
  status reasons of the SR Linux run".
- PR #56 changes notes only: this file and `docs/CHANGE-CHECK.md`.
- PR #57 prepares two read-only captures of a Cisco always-on sandbox, NX-OS or IOS XE, over SSH,
  with steps for a person in `docs/ALWAYS-ON.md`, and adds seven sanitizer rules. It ran on an IOS XE
  one on 2026-12-23 (PR #61), and has met no NX-OS one. See "PR #57, an always-on sandbox, prepared".
- PR #58 publishes the 2026-12-22 session as `fixtures/lab-2026-12-22`: the eleventh, twelfth, and
  thirteenth runs, all as predicted, and R3 read over the console and over SSH with the same data.
  See "PR #58, the 2026-12-22 evidence".
- PR #59 publishes the first recorded SR Linux run as `fixtures/srlinux-2026-12-23`: 13 findings, 3
  notes, and 2 reasons, as predicted, and not blind. See "PR #59, the first recorded SR Linux run".
- PR #60 brings this file up to date and gives one prompt the same words in seven lab scripts.
- PR #61 publishes two captures of Cisco's always-on Catalyst 9000v, a shared virtual switch on IOS XE,
  as `fixtures/always-on-2026-12-23`. They hold the same data and are no run. See "PR #61, two captures
  of a shared Cisco switch".
- PRs #41 to #61 went in as fast-forwards, but for #54.
- `main` is protected: a commit reaches it only after the three CI jobs passed on that
  exact commit, admins included, and force pushes and deletion are refused. Push a
  branch, let CI finish, then fast-forward `main` to it (or merge the PR).
- CI runs Ruff, pytest, and the fixture gates on Ubuntu 3.10, Ubuntu 3.12, and Windows
  3.11, with pyATS and Genie absent. Each job publishes its findings table to the run
  summary. A second workflow, `change-check`, runs on pull requests only and is not one of the
  three jobs `main` requires.
- The oldest work here is built on `11ee5bd` ("Harden offline validation and fail
  incomplete lab captures").

## The steps so far

The numbered steps this work went through, oldest first. Every one is done. Older notes point at these
numbers.

1. *OSPF neighbors keyed by interface* (no lab). Done in PR #25.
2. *Mark repacketized retransmissions in the pcap summaries* (no lab). Done in PR #26.
3. *Prepare the lab session.* Done on 2026-12-19: the WSL clone was at `f3bbc7f` and its
   `testbeds/lab-r3.yaml` gave R3 `os: iosxe`.
4. *The lab session.* Done on 2026-12-19. See "PR #27, the 2026-12-19 evidence".
5. *Publish the result.* Done in PR #27.
6. *Script fixes the session asked for* (no lab). Done in PR #28. See "PR #28, a refused enable
   password said plainly".
7. *Bring Bryan the decision* on what ncv does not compare. Done. He was given one
   recommendation each, with its cost, and answered "Build both": the interface status rule (PR
   #29), and the two report notes (PR #30), which name the devices the intent does not list and
   count the config lines no rule names. OSPF DR and BDR roles and TCP connections and ports stay
   out, as recommended. A third note, which a reviewer had suggested and which was left out
   because he chose two, was brought to him after that. He answered "Build it" (PR #31).
8. *Parked until another lab existed:* NX-OS evidence, the SSH path, and `add-r3`'s link-packet
   check. The packet check was built in PR #47 and has read CML's counts once. SSH was read on R3
   on 2026-12-22 (PR #58), and R1 and R2 still have it off. NX-OS still has no capture (PR #61).
9. *The next lab session.* Prepared in PR #32, run by Bryan on 2026-12-20 from 19:57 to 20:10
   PT, and published in PR #36 as `fixtures/lab-2026-12-20`. The change comparison gave exactly the
   ten findings predicted.
10. *The small ideas the reviews left* (no lab). He said "do what is left". Done in PRs #32, #33,
    and #34 where they needed no lab and no decision of his.
11. *Values as code spans* (no lab). The first of the ideas that were his call. He was asked, and
    answered "Use code spans", then "Build code spans". Done in PR #35.
12. *The small ideas, again* (no lab). He said "yes" on 2026-12-21. Done in PRs #37 and #38.
13. *The wrong-password lab check.* He ran it on 2026-12-21, before that reservation ended at 17:37.
    Recorded in PR #39.
14. *Build everything left* (asked on 2026-12-22, all of it approved by Bryan, written down in PR
    #40). Four lists, 38 items. The ten ideas under "Looked at and left" stayed out. Lists 2, 3, and 4
    were the six, seven, and eighteen ideas at the end of "Open", and what became of each is
    recorded there. List 1 was what helps a reader of the project most:
    - (a) a two-minute demo at the top of the README, (b) a short plain summary above the long
      README, and (g) a write-up of the run whose ten predicted findings all matched: PR #50.
    - (c) A second router brand: Nokia SR Linux, PR #49, with one recorded run, PR #59.
    - (d) A finding that tells an interface an operator shut from one that is down for another
      reason: PR #45, and PR #51 for SR Linux. The runs of 2026-12-22 and 2026-12-23 showed both
      (PRs #58 and #59).
    - (e) A workflow that runs ncv when a change is proposed, and passes or fails it: PR #42.
    - (f) Evidence over SSH and on NX-OS. SSH: prepared in PR #52, published in PR #58. NX-OS:
      prepared in PR #57 as a capture of an always-on sandbox. Cisco had that sandbox under maintenance,
      so its IOS XE one was captured (PR #61), and NX-OS has no evidence.

## What landed

### PR #1, on top of `11ee5bd`

1. **Refactor + tests** -- section validation extracted to `ncv/schema.py` (shared by
   the snapshot loader and the Genie normalizer); `_to_dict` renamed
   `learned_to_mapping` now that live capture calls it across modules; each device's
   running-config is split once per snapshot and reused across every config rule group
   in an evaluation, with the caches local so a later evaluation re-reads its evidence.
   Tests reorganized to mirror the module under test, with shared fixtures in
   `tests/conftest.py`. Two policy regressions added:
   `test_config_rules_share_evidence_but_not_across_evaluations` and
   `test_missing_config_is_reported_once_across_rule_groups` -- both verified to fail
   when the cache or the dedupe is removed.
2. **Ruff + CI** -- Ruff added to the `dev` extra and configured in `pyproject.toml`;
   `ruff format` applied in its own commit so the reformatting is separate from the
   refactor. CI widened from one Ubuntu 3.12 job to Ubuntu 3.10/3.12 plus Windows 3.11,
   `fail-fast: false`, running both Ruff checks, pytest, and the fixture gates with
   pyATS and Genie absent. The exit-code gate is pinned to `shell: bash` because the
   Windows runner defaults to PowerShell.
3. **CI action majors** -- `actions/checkout` and `actions/setup-python` moved off the
   versions that target the deprecated Node 20, so the jobs no longer lean on the
   runner's Node 24 fallback. The matrix, `fail-fast: false`, and the bash-pinned gate
   are untouched.

### PR #2, BGP adjacencies and feature selection

`V_ADJ` was OSPF-shaped. An intent adjacency now takes `protocol: bgp` with `vrf` and
`remote_as`, both optional discriminators checked only when declared, the way
`interface` already worked for OSPF; a field belonging to the other protocol is
rejected by name. Snapshots gained a `bgp.json` section mirroring `ospf.json`, and the
Genie adapter walks the instance/vrf/neighbor shape, refusing the same peer seen in two
VRFs. It also claimed a device with no BGP normalizes to no neighbors; that held only for
a hand-built empty mapping, and PR #11 corrected it.

That raised the question the old code could not answer -- what happens in a lab that
does not run BGP -- so `snapshot --testbed` takes `--features` to narrow the learned
set. `show running-config` is always collected, an unknown or empty set is refused
before the testbed loads, and the flag is an error on a `--from-dir` copy.

The demo fixtures plant a peer that falls back to Idle, so the demo reports 8 findings
instead of 7, still across the same four classes. (Since PR #29 it reports 9, in five.)

### PR #3, report provenance and the CI summary

`report.json` opens with `report_version` and `ncv_version`, `report.md` ends with the
same pair, and `ncv --version` prints what a reader compares against. A test asserts
the packaging metadata and the module constant agree. Each CI job appends its own
findings table to the run summary instead of leaving it in a log.

### PR #4, the live runbook

`docs/LIVE.md` gained a step-by-step runbook for a first capture against a reserved
Cisco DevNet sandbox.

### PR #5, the interface shape Genie actually learns

The first real interface learn could not normalize: Genie's iosxe Interface ops key
their info by interface name and add a `vrf` summary, while the adapter only accepted a
hand-authored `interfaces` mapping. The adapter now accepts that shape, skips the `vrf`
summary, and still rejects records that do not look like interfaces. Two tests.

### PR #6, lab evidence

The first live run, on 2026-09-12, captured two IOS XE 17.15 IOL routers in a DevNet CML
sandbox through the CML console server. The sanitized captures live in
`fixtures/lab-2026-09-12` with a `SOURCE.md`, and `tests/test_lab_evidence.py` replays
them: shutting R1 Ethernet0/1 yields exactly two `V_ROUTE` findings on R1, and the
no-change and restored comparisons are clean. `testbeds/cml-console.yaml.example`
documents the console-server path, and the README, `docs/LIVE.md`, and this file now say
what happened.

### PR #7, OSPF adjacency evidence

A second run in the same sandbox set up OSPF area 0 on the R1-R2 link with pinned router IDs.
Shutting R1 Ethernet0/1 yielded `V_ADJ` on both routers plus the two R1 route findings, and
the no-change and restored comparisons were clean. The sanitized captures are in
`fixtures/lab-2026-09-12/ospf` with `intent-ospf.yaml`, and three more tests replay them.

### PR #8, the lab scripts

The scripts that drove the 2026-09-12 runs from WSL, and the sanitizer that prepared the
evidence for publishing, moved from a home directory into `scripts/lab/` with a README.
On the way in they learned to find the repository root from their own location, to compare
against the intents recorded with the evidence, and to log under `output/lab/`; the three
copies of the shut/no shut step became one `labctl.py` command. They push configuration
to the lab by design, which `ncv` never does, and the README says so.
`tests/test_lab_scripts.py` pins the sanitizer's rules on a synthetic config and checks
that every published `config.json` is the sanitizer's own fixed point. `.gitattributes`
keeps the shell scripts LF on Windows checkouts.

### PR #9, the BGP run, prepared and not run

`scripts/lab/run-bgp.sh`, new `labctl.py` commands (`setup-bgp`, `bgp-shut`, `bgp-noshut`,
`wait-bgp-up`, `wait-bgp-down`), and `scripts/lab/intent-bgp.yaml` prepare the one live path
with no evidence yet: eBGP between R1 and R2 over the 1.1.1.0/24 link, with an
administrative `neighbor 1.1.1.2 shutdown` on R1 as the planned change. `labctl.py` now
imports Genie only when a command runs, so its show-output parsers are tested without the
lab extra, and `change.sh` gained `bgp-apply|bgp-undo`. Three tests pin the parsers, the
draft intent, and the predicted findings on synthetic snapshots (`V_ADJ` on both routers
plus `V_DRIFT` on R1). Nothing was run against a lab and no document claims otherwise;
`scripts/lab/README.md` says what happens when it is run and recorded.

### PR #10, BGP evidence

The BGP run happened on 2026-09-18 in a fresh reservation of the same sandbox, driven by
`run-bgp.sh` unattended. Genie's BGP learn normalized with no adapter change, the no-change
check was clean, `neighbor 1.1.1.2 shutdown` on R1 yielded `V_ADJ` on both routers plus
`V_DRIFT` on R1, and the restored comparison was clean: the findings PR #9 predicted. The
sanitized captures are in `fixtures/lab-2026-09-18/bgp` with `intent-bgp.yaml` and a
`SOURCE.md`, and three more tests replay them.

### Direct commits on 2026-09-18, README and artifacts

Six commits went straight to `main` between 19:50 and 20:07 PT, without a PR: the README
now leads with the flow, the four policies, and the reports `ncv` wrote; `EXPLAIN.md`
names the lab evidence; `docs/artifacts` holds the four reports and two SVG summaries;
and `scripts/render_artifacts.py` rebuilds them. The last commit failed Ruff on all three
CI jobs, so `main` stayed red until PR #11.

### PR #11, review fixes

- `scripts/render_artifacts.py` passes Ruff again. It reads and writes UTF-8 with LF
  endings, so it runs on Windows (it used to crash writing the first SVG there), works in
  a temporary directory instead of a hard-coded `/tmp`, runs this checkout's `ncv`
  in-process without `PYTHONPATH`, and keeps building the files apart from writing them.
  Its output is the checked-in files byte for byte.
- `tests/test_artifacts.py` rebuilds every file in `docs/artifacts` and fails when one
  falls behind the code.
- A learn that returns no `info` now fails the capture with a message that names the
  feature and says to leave it out of `--features`. Genie 26.8's own ops test harness
  showed that a device which does not run BGP or OSPF returns an ops object with no
  `info`, and the adapter used to fall back to that object's internals and report an
  "unsupported" shape. Recording "no neighbors" instead would be unsafe: Genie cannot tell
  "not configured" from "every show command failed to parse". The empty-BGP special case
  that only a hand-built `{}` could reach is gone, and LIVE.md says what really happens.
- An empty `--features` value is refused instead of quietly learning all four features,
  and a repeated name is learned once.
- README and `EXPLAIN.md` no longer hard-code a test count, `fixtures/lab-2026-09-12/SOURCE.md`
  notes the unexplained configuration timestamps in the route run's pre capture, and
  `main` is protected (see "Current state").

### PR #13, the hold-timer run, prepared and not run

The fourth live path, prepared the way PR #9 prepared the BGP run, and merged before it ran.

- `labctl.py setup-bgp-fast` is `setup-bgp` plus `neighbor <peer> timers 3 9` on both
  routers, and `check-hold-time` reads the negotiated timers from `show bgp ipv4 unicast
  neighbors` and stops the run unless both sessions run a 9 s hold time. Timers take effect
  only when a session starts, so this matters on a reservation where BGP was already up.
  `setup-bgp`'s lines moved into `bgp_setup_lines()`, and a test pins them to what the
  2026-09-18 run sent.
- The change is `labctl.py bgp-block`: an inbound ACL, `NCV-BLOCK-BGP`, on R1 Ethernet0/1
  that drops TCP port 179 from R2 in both directions of the session and permits everything
  else. Nothing is shut down, so R1 stops hearing R2's keepalives and its hold timer
  expires. `bgp-unblock` unbinds and deletes the ACL; `change.sh holdtimer-apply|holdtimer-undo`
  does either by hand.
- `run-bgp-holdtimer.sh` drives it, against `intent-bgp-holdtimer.yaml` (the BGP intent plus
  the timers line on both routers), drafted in `scripts/lab/` and moved beside its evidence
  by the next PR. It pauses before the change and at
  the end so the operator can run a packet capture on the R1-R2 link in the CML UI.
- `scripts/lab/bgp_pcap.py` lists the BGP messages in a classic pcap (standard library only,
  outside ncv): TCP flags, retransmissions, OPEN timers, and NOTIFICATION codes by name. It
  is the packet side of the evidence: the hold-timer run should show NOTIFICATION code 4,
  where the admin shutdown would show code 6. Whether the DevNet sandbox lets a reservation
  capture on a link had not been checked then; PR #15 showed that it does.
- Predicted findings, pinned on synthetic snapshots: `V_ADJ` on both routers and nothing
  else. No rule names the ACL, so the config rules stay clean; that the adjacency rules
  catch a cause no rule anticipated is the point of the run.

### PR #14, hold-timer evidence

The run happened on 2026-11-20 in a fresh reservation of the same sandbox (CML 2.7.2,
IOS XE 17.15 IOL), driven by `run-bgp-holdtimer.sh` at `ee58e95`, and matched PR #13's
prediction: the no-change check clean, `V_ADJ` on both routers with both peers `Idle` after
the ACL, nothing else, and the restored comparison clean. `check-hold-time` read the
negotiated 9 s hold time from real output, and IOS wrote the timers line exactly as the
intent requires. No packet capture was taken on that run.

The sanitized captures are in `fixtures/lab-2026-11-20/bgp-holdtimer` with the intent and a
`SOURCE.md`; `tests/test_lab_evidence.py` replays them in four more tests;
`docs/artifacts/lab-2026-11-20-bgp-holdtimer-post.*` and a fourth block in
`lab-findings.svg` come from `render_artifacts.py`. `docs/LIVE.md` records what the new
sandbox logins cost: the CML login is `developer` from Access Details, not the per-reservation
VPN user, and passwords pasted into a hidden prompt in an embedded terminal did not arrive.

### PR #15, the hold-timer run's packet capture

A Windows browser cannot reach the CML web UI while the sandbox VPN runs inside WSL, so
`scripts/lab/cml_capture.py` starts and saves a capture of the R1-R2 link through the CML 2.7
API (field names checked against the sandbox's own OpenAPI description), and
`run-bgp-holdtimer.sh` calls it in place of the two manual pauses. `NCV_PCAP=0` skips it, and
a capture that cannot start does not stop the run. A second run on 2026-11-20 used it:
`fixtures/lab-2026-11-20/bgp-holdtimer-pcap/link.pcap` shows R1 sending NOTIFICATION 4/0 Hold
Timer Expired and retransmitting it, R2 sending none, the SYN backoff while the ACL stood, and
both OPENs carrying a 9 s hold time after it came off. `summary.txt` is `bgp_pcap.py`'s
reading of it (rewritten by the tool in PR #26, which marked three resends), and
`.gitattributes` keeps pcaps binary. 6 more tests: 5 for `cml_capture.py`
against a fake CML, and 1 that replays the pcap.

### PR #16, BGP neighbors keyed by VRF

`normalize_learn` now writes BGP as `{device: {"vrfs": {vrf: {"neighbors": {address: {state,
remote_as}}}}}}`, with the VRF as the key instead of a field. The same peer address in two VRFs
is two records; before, it aborted the whole capture with `ambiguous BGP neighbor`. Two cases
are still refused: the same address twice in one VRF (`ambiguous BGP neighbor <addr> in vrf
<vrf>: multiple instances`) and a neighbor outside any VRF (`not under a vrf`). The schema
refuses a node that holds both `neighbors` and `vrfs`, and a `vrf` field inside a by-VRF record
("the vrf is the key, not a field").

The flat shape every published fixture uses is still read and never written, and those
fixtures report the same findings at the same `bgp.neighbors.<address>` paths; `docs/artifacts`
did not change. Policy looks each snapshot up against its own shape, so a flat pre can meet a
by-VRF post. In a by-VRF snapshot an adjacency checks `bgp.vrfs.<vrf>.neighbors.<address>`, and
one that names no `vrf` checks the default VRF, as routes already did; the `why` names the VRF
it checked. Flat snapshots keep the old rule and wording.

The shape was prepared from Genie 26.8's Ops model and its own IOS XE and NX-OS test data,
which normalize to their `default` and `VRF1` peers. No lab capture of a non-default-VRF peer
existed then; the 2026-11-21 BGP VRF run is the first (PR #17).

### PR #16, the lab script foundation

- `labctl.py` looks commands up in one table, `COMMANDS`, and builds `USAGE` from it. Bad usage
  prints `USAGE` and exits 2 before Genie is imported. `NCV_TESTBED` picks another testbed file.
  Every command that existed sends the same lines to the same router as before;
  `tests/test_labctl_commands.py` runs each one through `main()` against a fake R1 and R2 that
  record one ordered log, and compares the whole log.
- `labctl.py reset` returns a reused reservation to the shipped configuration, so runs whose
  setups conflict can share one. The pure `reset_lines` removes only what the scripts add: the
  `NCV-` ACLs and their bindings, `router bgp` 65001, 65002, and 65010, `router ospf 1`, the
  link's shutdown and OSPF timers, Loopback0, Loopback1, Loopback100, Ethernet0/1.100, a reused
  Ethernet0/3, and vrf NCV. It never touches the management path or the static routes. It is
  pinned on the published configs and on configs built in the tests. It first ran on the routers
  on 2026-11-21, at the start of every run and as a session step, and exited 0 each time. IOS
  keeps listing a subinterface it deleted, so the captures after the VRF run show
  Ethernet0/1.100 down with empty counters; no config holds it and no rule reads it.
- `scripts/lab/_lib.sh` is what the new run scripts source. It asks for each login only when it
  is unset, again until it is not empty, without `bash -x` printing it. It holds the shared
  steps (`lab_reset`, `cap_start`/`cap_stop` with an exit trap that stops a capture an early
  exit left running, `expect_exit`, `expect_findings`, `lab_finish`). A prepared run exits 0
  when every comparison gave its predicted exit and the change comparison found exactly the
  findings in its `expect-<run>.txt` (in `scripts/lab/` until the run is recorded, then beside
  its evidence; PR #25 changed that for three runs), 3 when it ran to the end but did not, 1
  when it stopped early, and 2 when it
  could not start. `scripts/lab/check_findings.py` does the findings check, and the tests read
  the same expected files. The four run scripts written before `_lib.sh` are unchanged.

### PR #16, the OSPF dead-timer run

`scripts/lab/run-ospf-deadtimer.sh` is the OSPF twin of the hold-timer run. It resets both
routers, sets up OSPF with a 1 s hello (`setup-ospf-fast`; IOS derives the 4 s dead interval),
and stops unless `check-dead-time` reads Hello 1, Dead 4 on both. The change is an inbound ACL
on R1, `NCV-BLOCK-OSPF`, that drops OSPF from R2 (`ospf-block`; `change.sh
deadtimer-apply|deadtimer-undo` by hand), and `wait-ospf-lost` waits for it, because R2 keeps
its entry. The packet capture filters `ip proto 89`, and the new `scripts/lab/link_pcap.py`
prints OSPF packets and BGP segments on one timeline; on the published hold-timer pcap it
prints exactly `summary.txt`. The intent was drafted in `scripts/lab/` and now sits beside the
evidence as `fixtures/lab-2026-11-21/intent-ospf-deadtimer.yaml`.

Predicted findings of the change comparison, pinned on synthetic snapshots built through ncv's
adapter: `V_ADJ` R1 2.2.2.2 (gone) and `V_ADJ` R2 1.1.1.1 (listed in INIT), and no `V_DRIFT`.
The run happened on 2026-11-21 and matched the prediction (PR #17).

### PR #16, the iBGP run

`scripts/lab/run-ibgp.sh` builds iBGP the usual way. `setup-ibgp` gives each router Loopback0
(10.255.255.x/32, in OSPF, the iBGP endpoint) and Loopback1 (172.16.x.1/24, originated into BGP
only), OSPF with a 1 s hello, and iBGP in AS 65010 between the Loopback0s with `update-source
Loopback0` and `timers 3 9`. `wait-ibgp-up` waits for a learned prefix, not only Established.
The change is the dead-timer run's OSPF ACL; nothing about BGP is touched. The capture filters
`ip proto 89 or tcp port 179`. The intent now sits beside the evidence as
`fixtures/lab-2026-11-21/intent-ibgp.yaml`.

Predicted findings, pinned the same way: eight from one cause, in three layers. `V_ADJ` ospf on
R1 and R2, `V_ROUTE` for each peer loopback /32, `V_ADJ` bgp at
`bgp.vrfs.default.neighbors.<loopback>`, and `V_ROUTE` for each 172.16.x.0/24. The packet
prediction was that no NOTIFICATION would reach the wire, the opposite of 2026-11-20. The run
happened on 2026-11-21 and the eight findings matched. The packet prediction held only during
the outage: R2's NOTIFICATION reached the wire after the undo, on the old TCP connection (PR #17).

### PR #16, the BGP VRF run

`scripts/lab/run-bgp-vrf.sh` is the live test of BGP neighbors keyed by VRF. After `reset` it
waits with `wait-vrf-gone`, because IOS deletes a VRF in the background. `setup-bgp-fast` builds
the hold-timer run's global session, and `setup-vrf` adds a second eBGP session to the same
peer address in vrf NCV, on the dot1Q subinterface Ethernet0/1.100, which reuses 1.1.1.1/24 and
1.1.1.2/24. The change is `shutdown` on R1 Ethernet0/1.100 (`change.sh vrf-apply|vrf-undo`).
The capture filters `tcp port 179 or (vlan and tcp port 179)`. The intent now sits beside the
evidence as `fixtures/lab-2026-11-21/intent-bgp-vrf.yaml`.

Predicted findings, pinned on snapshots built through the adapter from a Genie-shaped dict with
the same address under `default` and `NCV`: five, all in vrf NCV. `V_ADJ` R1 1.1.1.2 and R2
1.1.1.1, `V_ROUTE` R1 1.1.1.0/24 and 172.16.102.0/24, and `V_ROUTE` R2 172.16.101.0/24, with
nothing for the default VRF. The run happened on 2026-11-21 and matched the prediction (PR #17).

### PR #16, fixes after a design review

Three reviewers read the designs before any run. What changed:

- By VRF, an adjacency that names no `vrf` is checked in the default VRF. The earlier rule
  ("match the address in exactly one VRF, several is a finding") let a new VRF neighbor change
  a rule about the default session.
- `reset` removes only the BGP processes and interfaces the scripts create, so a reservation
  that ships with another loopback or BGP process keeps it.
- `check-hold-time`, `check-dead-time`, `check-ibgp-hold-time`, and `check-vrf-hold-time` print
  each router's show command and the raw output before their reading, so the first run's log
  records the real text.
- `link_pcap.py` ends an OSPF body at the OSPF packet length, so an LLS block (RFC 5613) is not
  read as neighbors. One Hello is spelled out byte by byte from RFC 2328 A.3.2 in the tests.
- Each prepared run keeps its predicted findings in `expect-<run>.txt` and checks its change
  report against it, instead of trusting the exit code alone.
- `_lib.sh` gained the re-asking prompts, `lab_reset` (a failed reset stops the run), and the
  capture exit trap.

### PR #16, a read-only probe and the SSH path run

`scripts/lab/probe.sh` asks what the sandbox answers and changes nothing. From this machine it
gives the VPN route, a TCP test of ports 22 and 23 on both management addresses that tells
`open`, `refused` (only when bash's connect error says `Connection refused`), `unreachable
(<bash's reason>)` (any other connect error, such as `No route to host`), and `no answer in 3 s`
apart, and a ping. Then `scripts/lab/cml_lab.py inspect`, an inventory of the controller
(after the login, a POST to `/authenticate`, every call is a GET), saved without
configurations, notes, descriptions, canvas annotations, or VNC keys, and `labctl.py probe`, a fixed list of read-only commands on R1 and R2. It ends
with three answers, each with its evidence line: do the management addresses answer on port
22, is R1 Ethernet0/3 free, and which of `nxosv9000`, `cat8000v`, and `iosv` are available.
`cml_lab.py check-login` checks the CML login alone.

The probe ran on 2026-11-21 from 12:58 to 13:00 PT and gave three definite answers. The
management addresses 10.10.20.171 and .172 gave no answer on port 22 or port 23 within 3 s, and
no ping reply over the VPN; the routers themselves report SSH disabled, with no host keys. R1
Ethernet0/3 is free: CML lists it as not connected. All three images exist: `iosv`
(`iosv-159-3-m9`, 512 MiB), `cat8000v` (`cat8000v-17-15-01a`, 4096 MiB), and `nxosv9000`
(`nxosv9300-10-5-1-f`, 12288 MiB).

`scripts/lab/run-ssh-path.sh` tests that the access path does not change the evidence. After a
port check and `reset`, it captures the routers through the console server and then over SSH
(`testbeds/cml-ssh.yaml.example`, copied to the gitignored `testbeds/lab-ssh.yaml`), and
expects `scripts/lab/compare_captures.py` and `ncv diff` against
`fixtures/lab-2026-09-12/intent-routes.yaml` to both exit 0. When the management addresses do
not accept port 22 it exits 4, "not reachable in this sandbox": a result, not a run that
stopped early.

Prediction: both comparisons exit 0, with no difference between the two paths. The run was not
started, because of the probe's first answer. Running it needs another lab whose management
addresses answer, or SSH enabled with host keys on these routers, a configuration change that no
lab script makes and that ncv must not make. No capture has gone over SSH.

### PR #16, the second-platform run

`scripts/lab/run-second-platform.sh nxosv9000|cat8000v|iosv` adds a third router, R3, on another
platform, and breaks the link from R1's end. `cml_lab.py add-r3 <platform>` checks the image,
the free R1 Ethernet0/3, and the memory, creates R3 with a day-0 configuration (OSPF with a 1 s
hello, eBGP AS 65003 with `timers 3 9`, and an admin login whose password is `NCV_LAB_PASS` and
is never printed), checks that CML kept it, links R3, boots it, and starts the link. Every
failure after the node exists names `cml_lab.py remove-r3`. `labctl.py` configures R1's side
only. The testbed is `testbeds/cml-console-r3.yaml.example`, copied to `testbeds/lab-r3.yaml`.
The run leaves R3 in the lab. One intent and one expected-findings file per platform differ
only in R3's interface and its connected-route string (`direct` on NX-OS). The iosv pair now sits
beside its evidence in `fixtures/lab-2026-11-21/` and, since PR #27, the cat8000v pair in
`fixtures/lab-2026-12-19/`; the nxosv9000 pair stays in `scripts/lab/`, and the script picks the
intent's directory per platform with one `case`.

In ncv: NX-OS interface records that carry no status are kept with unknown status, as long as
one record in the learn reports a status (checked against Genie 26.8's NX-OS test data). A
device at a first-boot setup dialog fails the capture at connect instead of Unicon answering it,
and the error names the dialog (checked against Unicon's mock devices only).

Predicted findings, pinned on synthetic snapshots built through the adapter from each
platform's Genie shapes: nine. `V_ADJ` ospf and bgp on R1 and on R3, `V_ROUTE` R1 10.1.3.0/24,
3.3.3.3/32, and 172.16.3.0/24, and `V_ROUTE` R3 1.1.1.0/24 and 10.10.10.0/24.

The `iosv` form ran on 2026-11-21 and its nine findings matched the prediction (PR #17).
`add-r3`'s poll saw R3 BOOTED at 181 s (CML's events put it 177 s after STARTED), and R3's
strings in the intent, written before any capture, needed no correction: the no-change check
showed the pre capture met every rule. ncv connected to R3's console with the CML login alone
and captured it three times with no connect error. R3's GigabitEthernet0/0 stayed up and R3 kept
its connected 10.1.3.0/24, so there was no tenth finding.

The `nxosv9000` form was tried that evening, from 21:18 to 21:40 PT, and stopped before any
capture (exit 1). `remove-r3` first took the IOSv R3 out. `add-r3 nxosv9000` then created R3
(image `nxosv9300-10-5-1-f`, 12288 MiB asked with 29757 MiB free), CML kept the day-0
configuration, R1 Ethernet0/3 was linked to R3 Ethernet1/1, and `add-r3` printed R3 BOOTED after
483 s and the link STARTED. R1's side was configured and R1 Ethernet0/3 was up/up, but for 600 s
R1 saw no OSPF neighbor and no BGP peer on that link, and R1's CDP table listed only R2. ncv never
connected to R3. R3, the NX-OS node, was still in the lab when the session ended.

Two read-only checks looked at R3 afterwards, from 21:55 to 22:03 PT. They were ad-hoc scripts
outside the repo: GET calls to the CML API and one console connection made the way ncv makes it.
Nothing was configured. What they showed: CML's events put R3's BOOTED 478 s after STARTED (481 s
after QUEUED), at the `nxosv9000` node definition's 480 s boot timeout, not after a console line.
CML's console log for R3 held 12 characters, against over a million each for R1 and R2, and 44
minutes after the start R3 had sent no packet on its link. Those two set it apart. Its disk
counter did not: R3's virtual machine had read 512 bytes and written none, but R1 and R2, which
run as IOL processes, showed 0 bytes read and written. R3 also kept one of its two virtual CPUs
busy. No booted virtual-machine node was sampled for comparison. The console connection timed
out with an empty buffer.

What follows: R3's virtual machine never loaded NX-OS, and CML's BOOTED state is not proof that a
node booted. (The IOSv R3's BOOTED, 177 s after STARTED in CML's events, most likely came from its
node definition's 180 s timeout too. That is inferred from the timing only: its console log was
not read before the node was deleted. That R3 did boot, as its captures show.) The day-0
configuration, the link, and ncv are not the cause: NX-OS reads its day-0 configuration only once
it runs, the link was up, and ncv never reached a prompt.

Inferred, not proven here: the machine is stuck in its firmware. The likely reason is that the
sandbox's CML host has an AMD processor; a Cisco employee wrote on the Cisco Community on
2024-12-04 that some CML reference images, NX-OSv 9000 among them, have boot issues on AMD. The
attempt says nothing about ncv on NX-OS, which has still never talked to an NX-OS device. The
NX-OS section of `fixtures/lab-2026-11-21/SOURCE.md` has the detail and the Cisco Community link.

The `cat8000v` form was not tried on 2026-11-21. It ran on 2026-12-19: see "PR #27, the
2026-12-19 evidence".

### PR #16, one login for a whole session

`scripts/lab/run-session.sh [name ...]` asks for the logins once and runs the named runs in
order: `probe`, `ospf-deadtimer`, `ibgp`, `bgp-vrf`, `ssh-path`, `second-platform:<platform>`,
`reset`, and `remove-r3` (by default `probe ospf-deadtimer ibgp bgp-vrf reset`). The logins last
only while a script runs, so `reset` and `remove-r3` run `labctl.py reset` and `cml_lab.py
remove-r3` with the logins the session asked for. It refuses an unknown name or platform, a
missing testbed file a named run needs, or an R3 testbed whose `os` does not fit the platform,
before any prompt, asks again until each password is not empty (the routers' SSH login only when
`ssh-path` is named), and checks the CML login once with `cml_lab.py check-login`. Each run gets
its own `NCV_STAMP`, so the closing table, on the screen and in
`output/lab/session-<stamp>.log`, names each run's log and, for a run that stopped early, its
last step before the capture cleanup. A failed run does not stop the session, since the next
run starts with `reset`; a run that could not start (exit 2) or a failed probe does, and the
script prints the names still to run as a ready command. Ctrl-C prints the table so far and the
same command. Besides the stand-in run scripts in `tests/test_lab_lib.py`, it drove three real
sessions on 2026-11-21: `probe ospf-deadtimer ibgp bgp-vrf reset` and `second-platform:iosv
reset`, with every run exit 0, and in the evening `remove-r3 second-platform:nxosv9000 reset`.
There the NX-OS run stopped early (exit 1), the table named its last step, and the reset still
ran. The logs show the logins were accepted; they do not show whether they were typed at the
`read -rsp` prompt or already set.

### PR #16, fixes after an examination of the whole branch

Once the eight pieces above were built, the whole branch was examined again before any run, and
a second set of fixes followed. None of it had run against a lab when it merged. What changed:

- **The tool**: the capture's first-boot guard also refuses NX-OS's `Do you want to enforce
  secure password standard` question. A failed `show running-config` read names only the
  exception's type, because Unicon's timeout and failure messages quote the device's output so
  far, and during that read the output is a running config with its passwords. A connect the
  guard stopped says `device is at a first-boot setup dialog; ncv will not answer it`:
  Unicon reports it as its own `failed to connect`, with the guard's reason only in the chain
  of causes, so ncv looks for its own exception type there.
- **The lab scripts**: `labctl.py reset` prints `<router>: show running-config failed (<type>)`
  and exits 1 when that read fails, with no device output. `vrf_listed` counts IOS's `* NCV` row
  for a VRF still being deleted, and `setup-vrf` ends the subinterface block with `no shutdown`.
  `compare_captures.py` also withholds lines with `authentication`, `snmp-server host`, or
  `psk`. `sanitize_capture.py` copies every stage directory a run holds (any subdirectory with
  a `config.json`, so the SSH path run's `console/` and `ssh/` too), exits 2 with its usage when
  there is none, and checks the source before it creates anything; for `pre/ post/ restored/`
  its output is unchanged. Every prepared script answers `-h` with its header and starts
  nothing, and the five that take no argument refuse any other with exit 2. `lab_tcp` tells `open`,
  `refused` (only `Connection refused`), `unreachable (<bash's reason>)`, and `no answer in 3 s`
  apart. `run-ssh-path.sh` numbers its steps 1/7 to 7/7 as the README does, and a failed reset
  points at `run-session.sh reset`.
- **The CML client**: `add-r3` gives up 3 minutes after the start on an R3 still `STOPPED`
  instead of polling for 20 minutes, and reads the new node back with
  `?exclude_configurations=false`, the query Cisco's virl2_client 2.7.1 sends. `remove-r3` also
  accepts `DEFINED_ON_CORE` after the stop, so one run removes a node that never started. The
  inventory also drops canvas annotations and VNC keys, and a 403 on the node POST also names
  the licence's node limit. On 2026-11-21 `add-r3` created R3 twice, and each time the read-back
  said CML kept the day-0 configuration; `remove-r3` ran once and took out the booted IOSv R3.
- **The session script**: `remove-r3` is a session name, run like `reset` with the logins the
  session asked for, since the logins last only while a script runs. The session refuses a
  missing `testbeds/lab-ssh.yaml` or R3 testbed, or an R3 `os` that does not fit the platform,
  before any prompt. "Where it stopped" is the last step before the capture cleanup, and a
  failed probe has none.
- **The documents**: `scripts/lab/README.md` names the three runs that can be pointed at
  `testbeds/lab-ssh.yaml` instead of saying every run can; the R3 testbed example says what
  `SENDLINE_AFTER_CRED` is for; `docs/LIVE.md` says the first-boot guard was checked against
  Unicon's mock devices only; the README counts four live runs; the publishing steps under
  "Open" say where a run's packet capture goes; and the second-platform assumptions add a
  console server that replays old output, whose first-boot dialog ncv would refuse, and say
  that one Enter can reach such a dialog before ncv stops the connect. New tests hold
  `scripts/lab/README.md` to the code: the SSH sentence, each prediction table against its
  expected file, and each configuration block against its builder.

### PR #17, the 2026-11-21 evidence

Four of the runs PR #16 prepared happened on 2026-11-21, in the same reservation as the 2026-11-20
runs (CML 2.7.2, R1 and R2 on IOS XE 17.15 IOL), driven by `run-session.sh` at `630402c` in two
sessions: the probe, the OSPF dead-timer, iBGP, and BGP VRF runs, and a reset, from 12:58 to 13:27
PT; then the second-platform run with R3 on IOSv, and a reset, from 13:34 to 13:49 PT. Every step
exited 0. All four change comparisons matched the prediction: each gave exactly the findings of
its expect file, written and merged before the run (PR #16), and each no-change check and
restored comparison gave 0 findings. The packet predictions are a separate matter: the iBGP one
did not hold (see below).

- **OSPF dead timer**: 2 findings, `V_ADJ` on R1 (2.2.2.2 gone) and on R2 (1.1.1.1 in `init`). An
  inbound ACL on R1 denied OSPF from R2; nothing was shut down.
- **iBGP over OSPF**: 8 findings from the same ACL. `V_ADJ` for both OSPF neighbors and both iBGP
  peers (`Established` to `Idle`), and `V_ROUTE` for each peer's Loopback0 /32 (`ospf`) and
  Loopback1 /24 (`bgp`). It is the first capture written in the by-VRF BGP layout.
- **BGP in vrf NCV**: 5 findings, all in vrf NCV, and none for the global session to the same
  address, which stayed Established. It is the first real capture with peers in two VRFs.
- **Second platform, R3 on IOSv**: 9 findings, on R1 and R3. The captures record R3 as IOS
  `version 15.9`; `15.9(3)M9` comes from the CML image name `iosv-159-3-m9`. Genie's output for
  classic IOS normalized into the same snapshot layout as IOS XE with no adapter change. R3's
  GigabitEthernet0/0 stayed up and R3 kept its connected 10.1.3.0/24, which is why there are nine
  findings and not ten. R2 was not unaffected: it lost three routes it had learned through R1,
  with no finding because the intent does not list R2. This run has no packet capture, so R3's
  snapshot shows its OSPF neighbor gone and its BGP peer `Active`, not why.

The no-change check compares each pre capture with itself, so it shows the pre capture met every
rule. In all four runs the normalized JSON of restored equals pre, but the lab did not return to
an identical state: config text differs in timestamps and stray blank lines, the OSPF DR and BDR
roles swapped after recovery in the two runs whose OSPF was captured on the wire, and the BGP
sessions came back on new TCP ports. ncv compares none of those.

The three R1-R2 runs captured their link through `cml_capture.py`. What the pcaps added:

- **OSPF dead timer**: R2's Hellos stayed on the wire through the block while R1's Hellos stopped
  listing R2, 4.0 s after an R2 Hello. That R1 timed R2 out on its dead interval is inferred, not
  shown.
- **iBGP**: the written packet prediction did not hold. During the outage no NOTIFICATION was on
  the link, only 150.4 s with no port-179 segment at all. But R2's "Hold Timer Expired"
  NOTIFICATION reached the wire after the undo, on the old TCP connection, and R1 answered it with
  a reset. R1's own NOTIFICATION never appears.
- **BGP VRF**: the VRF session rode 802.1Q VLAN 100, so a CML link capture keeps the tag. R1 went
  silent on VLAN 100. R2 sent one NOTIFICATION 4/0 Hold Timer Expired at 13.3 s, 9.6 s after R1's
  last keepalive, and retransmitted it at 21.2 s. `summary.txt` shows two NOTIFICATION lines,
  and since PR #26 the second is marked `(retransmission)`. The untagged global session ran on
  untouched.

Not recorded: the SSH path run, never started because the probe showed the management addresses
do not answer (see "PR #16, a read-only probe and the SSH path run"); the NX-OS attempt that
evening, which stopped before any capture because R3 never loaded NX-OS (see "PR #16, the
second-platform run"); and Catalyst 8000V, not tried that day (it ran on 2026-12-19: see "PR #27,
the 2026-12-19 evidence").

The sanitized captures are in `fixtures/lab-2026-11-21`, one directory per run (`ospf-deadtimer`,
`ibgp`, `bgp-vrf`, `second-platform-iosv`), with a `SOURCE.md` that tells each run step by step,
what was sanitized, and what the evidence does not establish. The pcaps and their `summary.txt`
are in `ospf-deadtimer-pcap`, `ibgp-pcap`, and `bgp-vrf-pcap`. `tests/test_lab_evidence.py`
replays the captures and the pcaps (see "Test count"). `docs/artifacts/lab-2026-11-21-<run>-post.*`
and four more blocks in `lab-findings.svg` come from `render_artifacts.py`. The README,
`docs/LIVE.md`, `docs/EXPLAIN.md`, and `scripts/lab/README.md` say what ran.

What moved: each recorded run's intent and expect file went from `scripts/lab/` to
`fixtures/lab-2026-11-21/`, with their rules and findings unchanged and only their headers
reworded, as `intent-bgp-holdtimer.yaml` moved in PR #14. The run scripts and the tests read them
from there. `run-second-platform.sh` picks the directory per platform with one `case`: `iosv` from
`fixtures/lab-2026-11-21`, `nxosv9000` and `cat8000v` from `scripts/lab`, which had no recorded
run then (PR #27 points `cat8000v` at `fixtures/lab-2026-12-19`). Since PR #25 that `case` picks
the intent only, and three runs read their prediction from `scripts/lab` again (see "PR #25, OSPF
neighbors keyed by interface").

### PR #18, the connect guard at loader, boot-mode, and other unanswered prompts

This closes the item the 2026-11-21 evening left open, offline only. Nothing here touched a lab.

What was reproduced. `snapshot_live` at `e8d130c` was pointed at Unicon 26.8's mock n9k device
in its `n9k_loader` state, behind a wrapper that logs every byte typed at the device. The device
received `boot`. The same way it received `load-nxos` at `switch(boot)#`, `end` at
`switch(boot)(config)#`, `no` at `Do you want to enable admin vdc`, a bare return at `Enable
the SNMP port?`, `yes` at `Boot up system with default vdc`, and the login's password at `Enter
new password` and at `Confirm password`. Reading the statements of Unicon's connect dialog and
the states of its state machines for the `nxos`, `iosxe`, and `ios` plugins found more of the
same kind, and each was then seen on a mock device: a flash listing and `boot` at an IOS or IOS
XE ROMMON prompt (`rommon >`, `grub>`, `switch:`), the login's password at `Confirm the password
for "admin"`, an enable secret at `Confirm enable secret`, Ctrl-C at `Would you like to enter
basic management setup?`, and `2` at `Enter your selection [2]:`, which saves the setup dialog's
configuration, and at `Enter your encryption selection [2]:`. At a Tcl shell continuation prompt,
`+>`, Unicon typed `}`. That one was seen on a stand-in device that prints the bare prompt: the
mock devices print an escape sequence before each prompt, and there Unicon took `+>` for a user
prompt and typed `enable`.

What changed in `src/ncv/live.py`. The guard is a table, `GUARDED_PROMPTS`, of prompt patterns
and refusals, and `connect_guard()` (it was `first_boot_guard()`) builds one Unicon statement
per row. The first-boot pattern gained the five setup-dialog prompts above. Eight rows are new,
each with its own refusal that names the prompt; the table in `docs/LIVE.md`, "Collection
behavior", lists them. The loader, ROMMON, and boot-mode patterns are the ones Unicon's state
machines use for those states (PR #20 moved the boot-mode row into `GUARDED_MODES`, for NX-OS
only), with one difference: they match only where a prompt starts, as the Tcl continuation
pattern does, so a router named `core-uploader` is not refused at `core-uploader>`. The cost
is a healthy router whose hostname ends like `rommon` or `grub`: the guard leaves it to
Unicon, which on the mock devices sent it `boot` (PR #21 changed this; see "PR #21, the guard's
ROMMON and loader rows, and why its question rows stay wide"). `ConnectGuardError` (it was
`FirstBootDialogError`) carries the refusal, `cause_of` (it was `caused_by`) finds it in
Unicon's chain of causes, and `failure_detail` prints it: ncv's own sentence, never the device's
output. `connect_for_capture(device)` is the connect step moved out of `snapshot_live`
unchanged, so that a test can run it alone.

Why the guard and not `mit=True`. Both were run against the mock devices. `mit=True` does keep
Unicon from sending `boot` and `load-nxos`, but with it Unicon still answered `Do you want to
enable admin vdc` with `no`: that answer comes from its connect dialog, not from a state change,
so the guard had to grow in either case. What `mit` does also depends on the plugin: the IOS XE
plugin still sent `enable` and a show command with it. And it would change the connect of every
device, the recorded IOS XE path included, which cannot be checked again without a lab. The guard
changes nothing for a device at an ordinary prompt: on the mock devices an NX-OS connect at an
enable prompt types nothing, and an IOS XE connect at `Router>` still types `enable` and reaches
enable.

`SENDLINE_AFTER_CRED`. `testbeds/cml-console-r3.yaml.example` no longer sets it. On a mock of
the two-credential login the example's R3 entry logs in without it and types only the CML
password, `admin`, and the device password. With it, a return went out right after the CML
password and reached a first-boot question before the guard had seen the question. A console
left at a stale `Password:` prompt, the case the setting was added for, did not log in with it
or without it on that mock.

Tests. `tests/test_live.py` checks the table on a fake Unicon. The new
`tests/test_live_unicon.py` runs real Unicon against its own mock devices, each behind
`tests/console_tap.py`, which logs what is typed at the device (see "Test count"). It needs the
`lab` extra, so CI and Windows skip it. In the WSL virtualenv, which has Unicon 26.8, all 28
pass. Against `e8d130c`'s `src/` 23 of them fail: the 17 prompts the old guard did not cover,
each with Unicon's keystrokes in the device's log, and 6 that use names this change adds. With
the table cut back to the old pattern, 25 tests in `tests/test_live.py` fail.

Not verified: anything on a real device. See "Open".

### PR #20, modes refused at connect

This closes the item "Modes Unicon leaves at connect", offline only. Nothing here touched a lab.

What was reproduced. The state machines of Unicon 26.8's `nxos` (platform `n9k`), `iosxe`, and
`ios` plugins were read, and a mock device was started in each state other than enable and
user mode, behind `tests/console_tap.py`, with ncv's connect arguments. What each received:

- NX-OS: `end` in configuration mode, and then `no` when a stand-in device asked whether to
  commit uncommitted dual-stage changes; `exit` in bash, the guest shell, a line card module,
  and the debug prompt, twice from `module-1(TAH-elam-insel9)#` and from `root@lc1:~#`;
  `.exit` and `exit` at `sqlite>`; `exit` twice at an L2RIB client prompt.
- IOS XE: `end` in configuration mode, and `no` at a stand-in device's `Uncommitted changes
  found, commit them?`; a return, `stop maintenance`, and `yes` in maintenance mode; `exit` in
  bash and the guest shell; a return and `exit` in the Tcl shell; a return and `end` in the
  `(acm)#`, `(syntax)#`, and `(rules)#` modes; a return and `show version | include operating
  mode` typed into a macro prompt and into `(config-pki-hexmode)#`.
- IOS: `end` in configuration mode.
- Nothing at `switch#`, at NX-OS's `switch(maint-mode)#`, or at a stand-in console showing
  `Standby console disabled`, a state Unicon has no path out of.
- `exit` to a healthy NX-OS switch at its enable prompt when its hostname was `leaf-module-1`
  or `lab-bash-1`: Unicon takes those prompts for a line card and a shell.
- On Unicon's mock of a controller-managed ISR (`isr_exec_1`): `show version | include
  operating mode`, `pnpa service discovery stop`, `show version`, `show inventory`, and
  `uname -a`.

What changed in `src/ncv/live.py`. `GUARDED_MODES` holds, per `os`, the patterns and refusals
of those modes: five rows for `nxos`, six for `iosxe`, one for `ios`, with nine refusals that
each name the mode; the table in `docs/LIVE.md`, "Collection behavior", lists them.
`guarded_prompts(os)` is `GUARDED_PROMPTS` followed by that platform's rows, `connect_guard(os)`
builds its statements from it, and `connect_for_capture` asks for the guard of the device's
`os`. Each pattern follows Unicon's own pattern for the state without its hostname part, and
the configuration pattern keeps to the prompt's own line. A row therefore matches every prompt
in Unicon's mock data that Unicon takes for that state, and the `leaf-module-1` switch, which ncv
now refuses where Unicon would log it out. `CONNECT_ARGUMENTS` adds `operating_mode=True` for
`iosxe`, and `connect_arguments(os)` is what `connect_for_capture` passes, both in the testbed's
arguments and as keyword arguments.

The boot-mode row moved into `GUARDED_MODES["nxos"]` from `GUARDED_PROMPTS`, where PR #18 had
put it for every platform, and it is anchored at the end of the output like the other mode
rows. On IOS XE and IOS, Unicon's enable pattern takes `R1(boot)#` for an ordinary enable
prompt, so on those platforms the row refused a healthy router with a message about NX-OS, and
without an anchor it matched `(boot)#` anywhere in the connect's output. On IOS XE and IOS the
configuration row now takes `R1(boot)(config)#` too, where Unicon's patterns say it would
send `end` (read from the patterns: no mock device shows that prompt); on NX-OS that prompt
stays with the boot-mode row. A device with no `os`, or another one, has no mode rows, so it
no longer gets the boot-mode refusal either. `_PROMPT_START` also accepts a private-mode escape
sequence, such as `ESC[?25h`, before a loader, ROMMON, or Tcl continuation prompt.

Why rows by `os` and not a connect that makes no state change. Both were run against the mock
devices. With `mit=True` Unicon still typed `end` at a configuration prompt on all three
plugins, with `learn_hostname` on and off, and its IOS XE plugin still typed `enable` and the
operating-mode command. `goto_enable=False` did the same. Both left a shell alone. So 26.8 has
no connect argument that keeps Unicon in the state it found, and a check of the state after
the connect would come after `end` had been sent. The rows are data, Unicon consults them
before its state machine sees the prompt (a Unicon dialog acts on the first statement that
matches, which was checked), and they change nothing for a device at an ordinary prompt. They
are per `os` because `(maint-mode)#` is an enable prompt on NX-OS and a mode on IOS XE.

The controller-mode step. `IosxeSingleRpConnectionProvider.learn_tokens`, in
`unicon/plugins/iosxe/connection_provider.py`, runs its first block when token learning is
off, which is the default, and the connection's `operating_mode` is not set. The block presses
return, goes to enable, runs `show version | include operating mode`, and on
`Controller-Managed` sends `pnpa service discovery stop` and learns the device's tokens.
Unicon accepts `operating_mode` as a connect argument, and with `operating_mode=True` the
block is skipped: the controller-managed mock then received `enable`, `enable`, and `show
install summary`, and nothing else. This takes the return and the operating-mode command out
of every IOS XE connect, the recorded path included. The mock at `Router>` received a return,
`enable` twice, the operating-mode command, `enable`, and `show install summary` before, and
`enable`, `enable`, and `show install summary` now. `operating_mode` is an attribute the plugin
keeps for itself, not a documented argument, so the mock test is what holds it.

Tests. `tests/test_live.py` checks the two tables and the two calculations on a fake Unicon, and
`tests/test_live_unicon.py` runs the capture against a mock device in each mode (see "Test
count"). In the WSL virtualenv, which has Unicon 26.8, all 73 of that module pass. Against
`68f85d8`'s `src/`, a run of 65 of them had 35 failures: 31 modes, each with Unicon's keystrokes
in the device's log, the controller-managed mock with the operating-mode command, `pnpa service
discovery stop`, and three more commands in its log, and the three state-machine tests, which
use names this change adds. The other 30 passed, among them the two NX-OS maintenance-mode
tests, which hold a path that already worked. Four modes were left out of that run
(`config_session`, `bash_root`, `syntax_check`, `acm_rules`): the mock device does not act on
what Unicon types there, and without the guard Unicon retries for minutes; the reproduction's
log has `end` or `exit` typed at each. With `GUARDED_MODES` and `CONNECT_ARGUMENTS` emptied,
73 of the 219 tests `tests/test_live.py` then collects fail.

A whole capture on a mock device needs `learn_hostname: False` and a prompt that carries the
testbed's device name. The mock devices print an escape sequence before each prompt, Unicon
learns it as part of the hostname, and its first command then fails on a prompt pattern that
no longer compiles (`bad character range`).

Found and not changed. The ROMMON row of `GUARDED_PROMPTS` matches only where a prompt starts,
so that a router named `lab-rommon` is not refused at `lab-rommon>`. On the mock devices, with
the guard as it is, Unicon took a healthy IOS XE router at `lab-rommon>` or `lab-grub>` for
ROMMON and typed `dir bootflash:` and `boot`, and typed `boot` at an IOS one. It is the same
kind of case as `leaf-module-1#`. PR #21 changed this; see its section.

Not verified: anything on a real device. See "Open".

### PR #19, a console check after CML's BOOTED

On 2026-11-21 CML set the NX-OS R3 BOOTED at its node definition's 480 s boot timeout, although
its virtual machine never loaded NX-OS, and the run then waited ten minutes on R1 for a router
that never ran (see "PR #16, the second-platform run"). Now, once CML says R3 is BOOTED,
`cml_lab.py add-r3` reads R3's console log with one GET of
`/labs/{lab_id}/nodes/{node_id}/consoles/0/log`, before it starts the R1-R3 link. It does so for
a new R3 and for one that already existed, whether that one was BOOTED already or was waited for.

Three calculations with no I/O sit apart from the call, which is passed in as the other CML
calls are. `boot_lines` takes the node definition's boot lines, the console lines CML waits for,
from the `boot` section of the `/node_definitions/` listing `add-r3` already reads.
`console_reading` counts the characters R3 printed, whitespace not counted, and finds the first
boot line in the log. `console_report` turns that into one line and whether to refuse:

- a boot line in the log: `R3's console log holds CML's boot line "<line>"`, and `add-r3` goes
  on, whatever the count;
- fewer than `SILENT_CHARACTERS` (100) characters and no boot line: exit 1 with `R3 has not
  booted: its console log holds only <N> characters besides whitespace; CML sets BOOTED when the
  node definition's boot timeout runs out, not only on a boot line`, followed by the `remove-r3`
  hint (running `add-r3` again reads the log again, and `SILENT_CHARACTERS = 0` turns the
  refusal off);
- more output and no boot line: `... and none of CML's boot lines; CML also sets BOOTED when the
  node definition's boot timeout runs out, so R3 may still be starting`, and `add-r3` goes on
  (when the node definition lists no boot lines, the line says that whether BOOTED came from one
  or from the timeout is unknown, and a silent console is still refused);
- a log that cannot be read (an HTTP error, named by its code only, another network error, a
  reply cut short, or a reply that is not JSON or not a string): `R3's console log could not be
  read (...); CML's BOOTED is all that is known of its boot`, and `add-r3` goes on. An HTTP 404,
  which CML's API description gives for a console with no log, is one of these, so a node that
  printed nothing at all may pass.

The log never reaches the output: it can hold configuration lines with passwords, so only the
count and a boot line, which comes from the node definition, leave `console_reading`. An
existing R3 that is BOOTED now prints `R3 (<definition>) is already BOOTED` instead of `is
already booted`, since the console check comes after that line. For the same reason a new R3
that passes now ends with `R3 is BOOTED and linked to R1 Ethernet0/3; cml_lab.py remove-r3 takes
it out` instead of `R3 is booted ...`, whatever its console showed: `BOOTED` there is CML's
state. `_wait_booted` and every other refusal, message, and exit code are unchanged. `add-r3`
still does not read CML's statistics, so the link's packet counters are not checked, and it
reads the log once rather than waiting for a boot line.

When this PR merged, no `add-r3` had made the call on a real CML. One has since: on 2026-12-19
the check found a boot line in a Catalyst 8000V R3's console log (see "PR #27, the 2026-12-19
evidence"). The call, its reply (one JSON string), and the place of the boot lines in the
listing came from CML 2.7.2's API description and the one read of the stuck R3's log, made
outside the repo. The 100-character limit rests on that
stuck console, which held 12 characters, and on an assumption that a booting Cisco image prints
far more; no console log of a virtual-machine node that had just booted has been read, so a slow
image could be refused wrongly. Whether CML matches its boot lines as plain text, as `add-r3`
does, is not known. Whether CML empties a node's console log when the node is started again is
not known; if it does not, a boot line from an earlier boot of an existing R3 would pass a later
boot that stuck. The whole log is read, so for an R3 that has run a long time it can be
megabytes. `scripts/lab/README.md` and `docs/LIVE.md` describe the check.

### PR #21, the guard's ROMMON and loader rows, and why its question rows stay wide

This closes the two guard items "Open" listed after PR #20, offline only. Nothing here touched a
lab.

What changed in `src/ncv/live.py`. The ROMMON row of `GUARDED_PROMPTS` is now the pattern of the
ROMMON state of Unicon 26.8's base generic, IOS, and IOS XE plugins (the `iosv` platform and the
`stack` chassis type differ), `^(.*?)(rommon[\s\d]*>|switch:|grub>)\s*(\x1b\S+)?$`, written as
`(rommon[\s\d]*>|grub>)\s*(\x1b\S+)?$` without the `^(.*?)`. So a healthy router at
`lab-rommon>`, `lab-rommon1>`, or `lab-grub>` is refused where Unicon would send `boot`. One part
stayed narrower than Unicon's: the bare `switch:` of a Catalyst boot loader still had to start a
line, so that a login prompt such as `Password for switch:` was not refused. That part carried
`_PROMPT_START`'s line break, so Unicon searched the whole row over the whole output, and the row
also refused a ROMMON prompt with a blank line after it, which Unicon's state does not take (PR
#22 replaced the row with Unicon's own precedence). The loader row
moved into `GUARDED_MODES["nxos"]` as the pattern of Unicon's NX-OS loader state, `[Ll]oader\s*>`
found anywhere, which has no end anchor. Unicon's other plugins have no loader state, so on IOS
XE and IOS a router named `loader` or `core-uploader` is no longer refused, while on NX-OS the
text `core-uploader>`, which Unicon takes for the loader, is refused (a real NX-OS exec prompt
ends in `#`). Against `main` at `d963881`, the three new mock-device tests failed with Unicon's
keystrokes in the device's log: `dir bootflash:` and more at an IOS XE `lab-rommon>`, `boot` at an
IOS one, and `boot` at an NX-OS `core-uploader>`.

Why the question rows stay wider than Unicon's. The first-boot, new-password, and NX-OS question
rows match their words anywhere, and on every platform, while Unicon's own statements for those
prompts are longer and only the NX-OS plugin has the NX-OS ones. Narrowing the rows was measured,
on Unicon 26.8's mock devices with the guard changed for each case, and it lets keys through. With
the setup-dialog part of the first-boot row narrowed to Unicon's own pattern, a question that
pattern misses, `Would you like to enter the initial configuration dialog? (yes/no) [no]:`, got a
return, Ctrl-U, Ctrl-Z, a second return, and Ctrl-^ from Unicon's prompt recovery. With the
admin-VDC row left out, the NX-OS question on a device whose testbed says `iosxe` got a return,
Ctrl-^, and Ctrl-C, the IOS XE plugin's own recovery keys. A return, as the question reads, takes
its default. With the new-password row narrowed to Unicon's `^(Enter new password|Confirm
password):\s*$`, a `Confirm password:` below another line was still refused with nothing typed,
so that case shows no gap: Unicon matches a pattern that ends in `$` and holds no `\r` or `\n`
against the output's last line only (see "PR #22, what a second examination of PR #21 found").
The row stays wide because Unicon's password handler, `^.*[Pp]assword( for )?(\S+)?: ?$`, also
takes forms such as `Confirm password for admin:` and would type the login password there, which
is read from the pattern, not measured. So the rows stay as they are, and tests pin each
narrowing measured above (PR #22 added
the cases that pin their reach past a following line). Their cost stays too: those words anywhere
in a healthy device's connect output fail the capture, with nothing sent. No recorded device
output matches any row.

Tests. `tests/test_live.py` matched the guard's patterns anywhere with `re.DOTALL` (PR #22
replaced that with Unicon's own matching rules) and pins each new decision: each of 10 mutations
of the rows, applied one at a time to a copy of `src/`, fails at least one test in
`tests/test_live.py`. The mutations restore the old ROMMON row, match `switch:` anywhere, narrow
three question rows to Unicon's patterns (the setup-dialog part of the first-boot row, the
new-password row, and the admin-VDC row), drop the NX-OS loader row, put the loader row back on
every platform or hold it to a prompt start, and so on. `tests/test_live_unicon.py` has five
more mock-device cases, the three hostnames above and the two questions measured above, and its
check of Unicon's mock data now holds every guard row, not only the mode rows, away from a prompt
that only enable or user mode take (see "Test count").

Not verified: anything on a real device. What a real NX-OS console prints around a loader prompt,
and whether a real login prompt ends in `switch:` at the start of a line, are not known.

### PR #22, what a second examination of PR #21 found

A second examination of PR #21, made after it merged, found wrong or loose statements in the
docs, a `switch:` case the guard missed, and decisions no test pinned. Following it up showed
that these notes and the tests had Unicon's matching wrong as well. This fixes all of it,
offline only. Nothing here touched a lab.

How Unicon matches. Since PR #18 these notes and `tests/test_live.py` assumed that Unicon finds
every pattern anywhere in the output, with `re.DOTALL`. Unicon 26.8's matcher does not, as its
own docstring says and probes of it showed. Only the last 8192 characters of output count. A
pattern that ends in `$` and holds no `\r` or `\n` is matched against the last line of those
only, with its line end; for one that ends in `\s*$`, once trailing whitespace is stripped. Any
other pattern, the Tcl and IOS XE shell rows among them, is found anywhere in those 8192
characters, with `re.DOTALL` either way. The guard's rows are matched by
the same rules, and each row keeps the shape of the Unicon pattern it follows where that
matters, so the guard and Unicon still see the same text. Two points of the examination rested
on the old model and were dropped: Unicon's configuration patterns do not match across lines
(they end in `$`, so of `Nexus (tm) software\r\ncon-sw1(maint-mode)# ` Unicon's matcher reads
only the last line, which they do not match), and PR #21's narrowed new-password row did see the
`Confirm password:` below another line, since that is the last line. `tests/test_live.py` now
reads the guard by these rules (`unicon_finds`), and `tests/test_live_unicon.py` holds that copy
to Unicon's own matcher.

What changed in `src/ncv/live.py`. The ROMMON row is now Unicon's ROMMON state pattern whole,
`rommon >`, `grub>`, or `switch:` at the end of the last line, less what Unicon's login and
password statements, `^.*([Uu]sername|(?<!Last )[Ll]ogin): ?$` and `^.*[Pp]assword( for
)?(\S+)?: ?$`, take first: the row is `\A`, a negative lookahead for each of those two
statements, and then `[\s\S]*(rommon[\s\d]*>|grub>|switch:)\s*(\x1b\S+)?$`. Unicon answers
those statements before its state machine looks, so this is Unicon's own
precedence. The statements hold no hostname, so the guard can copy them exactly, and the row,
the statements, and the state all end in `$` with no `\r` or `\n`, so Unicon matches all of them
against the same last line. PR #21's row needed `switch:` to start a line, and Unicon's state
does not: on the mock devices, with that row, Unicon typed `dir bootflash:` and `boot` at an IOS
XE `switch:` after a save-cursor escape sequence (`\x1b7`), at `Username for switch:`, and at
`Password for switch:` followed by a line break. With the new row each was refused with nothing
typed, the first on IOS too, while `Password for switch:`, also below `User Access
Verification`, still got only the login password (and on IOS XE then the plugin's `enable`,
twice, and `show install summary`). Read with Unicon's own matcher, in the order its connect
dialog lists its statements and then its states, over 1995 made-up outputs for each of the
generic, IOS, IOS XE, and NX-OS plugins: no output that Unicon's ROMMON state takes first is left
alone, and none that its login or password statement takes first is refused. Without the login
lookahead, 72 outputs per plugin, each with an escape sequence glued to a login prompt such as
`switch:\x1b[0mUsername:`, were refused where Unicon logs in. The extra refusals are outputs whose
first match in Unicon is its `User Access Verification`, escape-character, or `Connected.`
statement rather than its ROMMON state, and on NX-OS, whose plugin has no such state, every
ROMMON-like ending. The comments around the tables now give Unicon's matching rules, say that
the recovery keys differ by plugin (`docs/LIVE.md` gives the keys measured in each case), and
name the platforms the ROMMON row follows.

Measured and kept. The loader row keeps its missing end anchor: with the row left out, Unicon
sent `boot` to a mock NX-OS device that printed a boot log with `loader>` in it above a healthy
`R3# `, which a row anchored at the end would not have matched either. The loader row stays
NX-OS only: an NX-OS switch at `loader >` whose testbed says `iosxe` got the IOS XE plugin's
prompt recovery, a return, Ctrl-^, and Ctrl-C, and no `boot`, before the connect failed;
`docs/LIVE.md` lists that under what the guard does not stop. The question rows keep their
reach: with the SNMP row anchored at the end of the output, a syslog line after the question let
Unicon press return twice, and with the setup-dialog row anchored the same way, Unicon's own setup
statement typed `no`.

Docs. `docs/LIVE.md` gave the generic prompt-recovery keys, return, Ctrl-U, Ctrl-Z, and Ctrl-^,
for both measured questions, while on IOS XE they were a return, Ctrl-^, and Ctrl-C; each case
now has its own keys. It also states Unicon's matching rules, splits the question rows' paragraph
from the ROMMON row's, labels the password-handler sentence as read from Unicon's code and the
default a return takes as how the question reads, gives the loader row's reach as the text
`loader>` anywhere, says that on IOS Unicon sends `boot` without listing the flash, and lists a
testbed that names the wrong `os` under what the guard does not stop. In this file the PR #18
and PR #20 sections point at PR #21 instead of "Open", and the PR #21 section's accounts of the
mutation runs and `core-uploader>` are corrected.

Tests (see "Test count"). `tests/test_live.py` pins what was unpinned: each question row's words
with a syslog line after them, for every row and for more than one form of the first-boot and
new-password rows; `switch:` below another line, with escape sequences after it, and after other
text on its line; `switch:` endings near a login word that Unicon's login and password
statements do not take (`Username for switch:`, two spaces in `Password  for`, `PASSWORD`,
`Password for` above a line break), and login and password prompts the row leaves alone, glued
ones in either case included; a ROMMON prompt with a blank line after it, which neither the row
nor Unicon's state takes; the Tcl row after a bare CR, a CSI sequence with an uppercase final,
and a private-mode escape sequence; the loader row's missing end anchor and its spacing; and
Unicon's matching rules. 31 of 32 mutations, each applied alone to a copy of `src/` or of the
test's matcher, fail at least one test in `tests/test_live.py`: each question row anchored at the
end; PR #21's `switch:` row restored; either lookahead, or `\A`, dropped; the login lookahead
held to `Username` or to `login`; the ROMMON tail's escape dropped or narrowed to CSI, its `\s*`
made `\s?`, or its `$` made `\Z`; the rommon spacing narrowed; `switch:` in either case; the
password lookahead widened four ways or narrowed to a capital `P`; the Tcl row held to LF, to CSI
sequences without `?`, or to a lowercase final; the loader row anchored or its spacing narrowed;
and the matcher reading the whole output, dropping `re.DOTALL`, or stripping trailing whitespace
for every or no `$` pattern. The thirty-second, dropping the Tcl row's line-break branch, fails no
test and changes only what Unicon would not answer either: the row would then end in `$` with no
`\r` or `\n` and be matched against the last line, which still holds every prompt it refuses
now, except a `+>` with a blank line after it, which Unicon's own Tcl statement does not take.
`tests/test_live_unicon.py` adds the escaped `switch:`, the SNMP and setup-dialog questions with a
syslog line after them, and a login at `Password for switch:` on IOS XE and IOS, alone and below
`User Access Verification`. It checks the ROMMON row against Unicon's precedence for the
generic, IOS, and IOS XE plugins, and `unicon_finds` against Unicon's matcher for every guard
row, both over every output `tests/test_live.py` reads the guard at and 1170 made-up outputs,
1361 in all. Its checks of Unicon's mock data and connect dialog now use Unicon's matcher itself.

Not verified: anything on a real device. Whether a real Catalyst prints anything before `switch:`
on its line is not known.

### PR #23, the sanitizer's gaps closed

`scripts/lab/sanitize_capture.py` copies a run's captures for publishing, and the repository is
public, so a secret form it did not know would have been published by the next capture that held
one. "Open" listed those forms; this closes them. Nothing here touched a lab, and no capture has
held any of the new forms: every rule was written from Cisco's IOS, IOS XE, and NX-OS command
references and tried on made-up lines only.

What it redacts now. A rule keeps a line's keywords, and the encryption type where it comes before
the secret, and replaces the rest of the line with `<removed>`, as the old rules did. New: `enable`
and `username` with `algorithm-type`, `view`, `privilege`, or another keyword before `password` or
`secret`; BGP `neighbor <address> password`; a key chain's `key-string`; OSPF's
`authentication-key` and `message-digest-key` on an interface, on an IOS virtual link, and in
NX-OS's virtual-link mode (the type before or after `md5`), and OSPFv3's `authentication|encryption
ipsec spi <n>`; TACACS+ and RADIUS keys in `tacacs-server`/`radius-server` lines (NX-OS's quoted
form too), in a `tacacs server` or `radius server` block (`key`, `pac key`), after
`server-private`, and as `server-key`; `snmp-server community`, `snmp-server host <address>`
(whose next words hold the community), `snmp mib community-map`, and `snmp-server user ... auth`
in its IOS form, with the group and `v3` before `auth`; `ntp authentication-key <n> <algorithm>`,
whose type follows the key; `crypto isakmp key`, every `pre-shared-key` (a keyring, an IKEv2
keyring peer), and the `key` of an ISAKMP client group; `ppp chap password` and `ppp pap
sent-username ... password`; the serial in `license udi pid <pid> sn`; and the user after `by` in
`! Last configuration change` and `! NVRAM config last updated`. An indented `key` is redacted
only in the sections that hold a server key, read from the section's first line, so a key
chain's `key 1` stays. Every certificate body in a `crypto pki certificate chain` goes, an
enrolled `certificate <serial>` included.

The catch-all. A secret under a keyword no rule names would still leak, so three shapes are
replaced wherever they appear, the string only, so the line still shows which keyword held it: a
crypt hash (`$<n>$...`); a type 7 string after ` 7 `, two decimal digits from 00 to 15 and then
hex pairs, either case, with at least one letter, or NX-OS's quoted `7 "..."`; and a type 6
string after ` 6 `, written in letters and ``[\]^_` `` and ending in `AAB` as Cisco's samples are.
The letter requirement is the trade made for false positives: `random-detect precedence 7 1000
2000` stays (`Ethernet0/7 1000` stays for another reason: no space comes before its `7`), and the
price is that a type 7 string of digits only is caught only where a rule names its keyword. That
is not rare: PR #24 measured it. A type 6 string that does not end in `AAB`, a type 4 hash, and a
plaintext secret under an unknown keyword still pass.

A certificate with no `quit`. The old copy stayed in the body to the end of the config, so a
capture cut inside a certificate lost every line after it with nothing said. Now a body line must
be hex (or blank), and a line that is neither that nor `quit`, or the end of the config, raises
`CertificateCut`. The run is refused with exit 2 before anything is created, as a missing file
refuses it, with a line such as `sanitize_capture.py: post/R2: the certificate on line 2 has no
quit before line 4`: line numbers only, never the line. Failing was chosen over carrying on: the
line that ends a body early is the only sign the capture is damaged, and a copy published from a
damaged capture should be looked at first.

The report line now says `secret lines replaced`, since the count covers keys and communities.
Run over every published `config.json` (55 device configs in 26 files), the new script changes
nothing: none of them holds a new form, and the published `! Last configuration change` lines
name no user. `scripts/lab/README.md`'s row says what the script knows.

Tests (see "Test count"). Each new form has a case whose made-up value is plaintext, so the
catch-all cannot stand in for a missing rule, and each fails on `main`'s sanitizer; each case's
output is its own fixed point; a harmless line beside each form stays; and a test leaves out each
rule, section rule, and catch-all pattern alone in turn and checks that some case then leaks.

Not verified: any of the new forms in a real capture; the IOS key-chain `key-string`, the TACACS+
`key` in a `tacacs server` block, `server-private`, `server-key`, `snmp mib community-map`, IKEv2's
`pre-shared-key`, and `certificate ca`, `rollover`, and RA lines were not found in the reference
pages read and follow other platforms' forms or examples; IOS does not show `snmp-server user`
lines with `auth` in its running config at all, by its reference.

### PR #24, what a closer look at PR #23 found

PR #23 said every form on the old "Sanitizer gaps" list was closed. Run against more of each
command's documented forms, four still passed, and one new rule changed lines that hold no
secret. `main` before PR #23 passed all four too, so nothing here was a step back; the claim was
wrong. Nothing touched a lab: every line below is made up, and the forms are from Cisco's command
references and configuration guides, except two that are named where they come up: one from a
Cisco technote and one from examples outside Cisco's pages.

What still passed, and the fix:

- **A key of digits only.** A rule keeps the encryption type before a secret, and the type was
  written as any run of digits. So `crypto isakmp key 24681357 address 192.0.2.9` came out as
  `crypto isakmp key 24681357 <removed>`: the key was taken for a type and kept, and only the
  address went. The same kept `12345` in `tacacs-server host 192.0.2.9 key 12345
  single-connection` (the reference puts those options after the key), and the first word of a
  RADIUS key with a space in it when that word was digits (the reference allows spaces in a
  key). A type is now one digit. What is left: a secret whose first word is a single digit, with
  more words after it, keeps that digit.
- **RADIUS key-wrap keys in a `radius server` block.** ` key-wrap encryption-key 0 <key>
  message-auth-code-key 0 <key> format ascii` matched no rule; only the old one-line
  `radius-server host ... key-wrap` did. A rule now replaces from the first key on. The block
  form is in one Cisco technote ("Configure RADIUS KeyWrap in ISE"), not in the command reference
  read, whose `radius server` entry does not list `key-wrap`.
- **An IKEv2 profile's own key.** ` authentication local|remote pre-share key [0|6] <key>` passed,
  since the only rule was for a keyring's `pre-shared-key`. A section rule for `crypto ikev2
  profile` now replaces after `pre-share key`, and after `password`, which the profile's
  `authentication local eap ... password` and `keyring aaa <list> ... password` lines hold.
- **NX-OS's community map.** NX-OS writes `snmp-server mib community-map <community> context
  <context>`, where IOS writes `snmp mib community-map`. The rule named IOS's spelling only, so on
  NX-OS the community that the `snmp-server community` rule hid was printed one line later.

What was changed that holds no secret: NX-OS gives a host's VRF and source interface on
`snmp-server host` lines of their own (`snmp-server host <address> use-vrf <vrf>`, `filter-vrf
<vrf>`, `source-interface <interface>`, each with an optional `udp-port`), and the rule replaced
everything after the address on all of them. Those lines now stay, in the hyphen and the
underscore spelling NX-OS's references both use, and with the interface as one word (`mgmt0`) or
as a name with no digit and then a number (`ethernet 1/2`). A `source-interface` line that goes on
to `traps version 2c <community>` is still replaced, as is a line whose only word after the
address is the community, and a line with any other word after a one-word interface.

Added, from no list. The same look showed forms that were on no list and passed on `main` too:

- `key-string` in the middle of a line: `standby|vrrp <group> authentication md5 key-string [0|7]
  <key> [timeout <seconds>]`, GLBP's line without the timeout, and NX-OS's `authentication md5
  key-string` inside an `hsrp` group. The rule matched `key-string` only where it starts a line,
  as in a key chain.
- The text password of the same protocols: `standby|vrrp|glbp [<group>] authentication [text]
  <string>` on IOS, with or without the word `text` (VRRP's reference gives both; for HSRP only
  examples outside Cisco's pages show the running config dropping it), and `authentication text
  <string>` inside an NX-OS `hsrp`, `vrrp`, or `glbp` group. `authentication md5 key-chain <name>`
  names no secret and stays.
- An Easy VPN client (`crypto ipsec client ezvpn <name>`): ` group <name> key <key>`, replaced
  from `key` on with no type kept, since no type is documented there, and its indented ` username
  <name> password <password>`, which a running config in Cisco's guide prints with two spaces
  after `password`. The `username` rule now takes an indented line too.
- `client <address> key <key>` under `aaa server radius dynamic-author`, the short form the
  reference's own example uses. `ignore server-key` stays. That mode has no line that starts with
  `key`, but the section rule for such a line still covers every `aaa server radius` section,
  and must: `aaa server radius proxy` holds a key at its own level and one under each `client`
  (ISG's RADIUS proxy guide). Two cases now need that rule there; none did before.
- In the catch-all: after a ` 6 `, a quoted string of 20 or more base64 characters, as NX-OS's
  one sample of a type 6 string is. A short quoted word after a 6 stays, where any quoted string
  after a ` 7 ` goes, as before. And a crypt hash inside double quotes no longer takes the closing
  quote with it.

Wording. The script's docstring and `scripts/lab/README.md` said a type 7 or type 6 string is
replaced under any keyword. The code needs a letter in a type 7 string and `AAB` at the end of a
type 6 one, and both texts now say so. A type 7 string of digits only is common for a short
password, not just for one or two characters as PR #23's section said: of 100,000 random
letter-and-digit passwords of each length, encoded with a random salt from 0 to 15, the share
that came out as digits only was 62% at one character, 39% at two, 14% at four, 5.0% at six, and
1.8% at eight.

Measured and kept:

- A certificate line with no body, such as the `certificate self-signed 01 nvram:<file>` pointer
  a startup config holds, refuses the run with "has no quit". `main` before PR #23 dropped the
  rest of the config there without a word, so the refusal is the safer of the two; a running
  config prints the body.
- A rule replaces to the end of its line wherever its words stand, so free text loses what follows
  them: ` description uses server-key rotation weekly` comes out as ` description uses server-key
  <removed>`, and ` description cabinet 7 0123AB` as ` description cabinet 7 <removed>`. Now that
  `key-string` is matched anywhere on a line, a banner line or an `alias` command that holds the
  word loses what follows it too. Keeping the rule wide was chosen over naming the three
  protocols: a command not thought of that takes `key-string` in the middle of its line is then
  covered, and what is lost is text, not evidence of a route or a session.
- A run with both a missing section file and a cut certificate reports the missing file only, and
  the certificate on the next run. Nothing is created either time.
- `crypto pki certificate pool` is a real section: Cisco's PKI trustpool guide shows `certificate
  ca` bodies under it.

Tests (see "Test count"). PR #23's test leaves out each whole rule in turn; it did not notice a
rule losing one of its parts. More parts now have a case that needs them: the second spelling of
the comment line, OSPFv3's `encryption`, a type before and after `md5`, a virtual-link key after
another option, the type each rule keeps, key numbers of two digits, a password that holds the
word `secret`, a section that is not the config's first line, `crypto ca certificate chain`, and
a certificate under a section line the script does not know. Harmless lines pin what each part of
a catch-all pattern leaves alone, `password encryption aes`, a rule's words with nothing after
them, a key chain after a server block, and commands that start with `authentication` and hold
no password.

Not every part is pinned. Of 225 single edits to the script's patterns and branches (one
alternative dropped, an optional part dropped, an anchor dropped or added, `\s*` for `\s+`, a
lazy match made greedy, a look-around removed), each replayed against every sanitizer case, 165
fail some case and 60 fail none. Most of the 60 change nothing a config line shows: a different
width of space on a command that is always indented, or a greedy match where the keyword does not
come twice. Among those that could matter and that no case sees: a section rule read under a
wider section line (`aaa `, `crypto ikev2`, `crypto ipsec `); `pool` in the certificate section
line, since a trustpool's `certificate ca` lines start a body under any section; the NTP rule's
optional `password` word, which PR #23 wrote and no reference read here shows; a tab where a
space is expected, between a certificate body's hex words or as a line's indent; and the order
in which rules, section rules, and the catch-all run.

Not verified: any of these forms in a real capture. How a running config prints an HSRP, VRRP, or
GLBP line or an IKEv2 profile's key was not found on a Cisco page; those rules follow the command
syntax and Cisco's typed examples. Of an Easy VPN client's two lines, the `username` one is from
a running config in Cisco's guide and the `group` one from typed examples. Whether NX-OS prints
`use-vrf` or `use_vrf` is not known, so both stay.

### PR #25, OSPF neighbors keyed by interface

`normalize_learn` kept one OSPF record per router id and refused the same router id on a second
link, which aborted the whole capture. It now keeps one record per link and router id, the way
PR #16 keyed BGP by VRF.

The shape. A capture writes `{device: {"interfaces": {link: {"neighbors": {router id:
{state}}}}}}`. The link is the key Genie's Ops model lists the neighbor under: an interface
name, a virtual link's `<transit area> <router id>`, or a sham link's `<local> <remote>`. That
key is the only source of the name, and a record's own `interface` field is not read. Genie 26.8
puts every neighbor at `vrf.<vrf>.address_family.ipv4.instance.<instance>.areas.<area>.
{interfaces|virtual_links|sham_links}.<link>.neighbors.<router id>` on IOS XE, IOS, NX-OS, and
IOS XR, and none of its neighbor records carries an `interface`. A device with no neighbors
writes `{"interfaces": {}}`, and a link whose neighbor map is empty is left out, as an empty VRF
is for BGP.

Why the interface and not the VRF. Step 1 left the key open. An interface sits in one VRF and
one OSPF instance, so its name already tells two neighbors apart, and an intent adjacency
already names an `interface`. A VRF, instance, or area level would add a key that no rule reads.
The cost is three rare cases, which `docs/LIVE.md` lists: a virtual link repeated across VRFs or
instances is refused as ambiguous, two sham links of one name in two VRFs share a key, and a
multi-area adjacency (one interface in two areas) is untested because Genie ships no such data.

Two refusals: `OSPF neighbor <id> is not under an interface, virtual link, or sham link`, since
guessing a link would hide a change in Genie's shape, and `ambiguous OSPF neighbor <id> on
<link>: in more than one vrf, instance, or area` for the same router id twice under one link
name. The schema refuses a node that holds both `neighbors` and `interfaces`, and an `interface`
field inside a by-interface record ("the interface is the key, not a field").

Old snapshots. A device node that holds `neighbors` is the flat shape every fixture published
before 2026-12-19 uses. It is still read and never written, at the same `ospf.neighbors.<router id>` paths and with
the same wording. Anything else is read by interface, including an empty node, a device missing
from the section, and a missing section, so a rule for a device with no data gets the path a
current capture gives it. Policy reads each snapshot in its own shape, so a flat pre can meet a
by-interface post, and the path and the outcome come from the post snapshot.

The rule on a by-interface snapshot. An adjacency that names an `interface` reads that link's
record only, at `ospf.interfaces.<interface>.neighbors.<router id>`, and passes when it is FULL.
A record for the same router id on another link never changes it. An adjacency that names none
reads every link that lists the router id, at `ospf.interfaces.*.neighbors.<router id>`, and
passes when at least one link lists it and every one that does is FULL. That second form has a
blind spot: with two links to one neighbor, it still passes when the entry is gone from one link
while the other is FULL. The README says to name the interface. `interface` stays optional in
the intent, because requiring it would break intents that leave it out.

Predictions. A new capture reports an OSPF finding at a new path, so every prediction with an
OSPF finding changed for its next run, and the recorded ones had to stay as made:

- `fixtures/lab-2026-11-21/expect-ospf-deadtimer.txt`, `expect-ibgp.txt`, and
  `expect-second-platform-iosv.txt` keep every finding line. Only their header comments changed.
- `scripts/lab/` has new files of the same three names, the next run's predictions: the recorded
  findings with each OSPF path at the interface the intent names, such as `V_ADJ R1
  ospf.interfaces.Ethernet0/1.neighbors.2.2.2.2`. `run-ospf-deadtimer.sh`, `run-ibgp.sh`, and
  `run-second-platform.sh` check their reports against these. `run-bgp-vrf.sh` still reads its
  recorded file, which has no OSPF finding.
- `scripts/lab/expect-second-platform-cat8000v.txt` and `expect-second-platform-nxosv9000.txt`
  have the new paths too. The three platforms' files used to be the same. They now differ in one
  line, R3's OSPF finding, which names R3's interface on that platform: `GigabitEthernet0/0` on
  IOSv, `GigabitEthernet1` on Catalyst 8000V, `Ethernet1/1` on NX-OS.
- So a wrong interface string in a draft intent must now be corrected in the expect file as
  well, or the rerun exits 3. (Since PR #44 a second-platform pair whose two files disagree is
  refused before any login.) `run-second-platform.sh` says so when the no-change check stops
  it, and a test holds each OSPF line to the interface its intent names.
- Publishing a run now copies its expect file beside the evidence and leaves the one in
  `scripts/lab` as the next run's. The 2026-11-21 files were moved, which is why three of them
  had to be written again here.

Checked, all offline:

- The demo and the eight lab runs, every ordered pair of pre, post, and restored, 76 comparisons,
  evaluated with the code before and after: every field of every finding is the same. Rebuilding
  `docs/artifacts` gives the same bytes for all 20 files.
- Genie 26.8's seven OSPF Ops datasets (IOS XE, IOS, NX-OS, and IOS XR) normalize to one record
  for each link and router id in the raw data, 26 in all, and none is refused. A test replays
  them where Genie is installed.
- No Ops dataset holds one router id on two links. Genie's NX-OS parser data for `show ip ospf
  neighbors detail` does: 10.64.4.4 on two interfaces and a virtual link, and 10.4.1.1 on two
  interfaces. `main` before this PR refused it with `ambiguous OSPF neighbor 10.4.1.1: multiple
  interfaces/VRFs`; it now gives nine records, and a second test replays it. That data is what
  the Ops model is built from, not Ops output.
- A made-up Catalyst 8000V run, built through `normalize_learn` and run through `ncv diff` and
  `check_findings.py` with the real intent and expect file: the nine findings equal the
  prediction line for line. With R3 on another interface the no-change check exits 1, so the
  run would stop before any change.
- Single edits to the three source files and the expect files, each run against the full suite
  on a copy. Every edit that breaks the design fails a test. Four survive and change nothing
  for Genie's shapes: a link map nested inside a link record, a link not carried below a key
  that is not a link map, a link key that is not a string, and the `adj_state` spelling of the
  state, which no test covered before this PR either.

Not verified: any device or capture in the new shape; `GigabitEthernet1` as the Catalyst 8000V
R3's interface, which comes from Genie's data and `cml_lab.py`; and a multi-area adjacency. The
2026-12-19 run settled the first two (see "PR #27, the 2026-12-19 evidence").

Kept as they are:

- A virtual or sham link's name holds a space, and an expect line is three fields split on
  spaces, so a finding on such a link cannot be predicted in an expect file.
- The schema accepts a link with no `neighbors` level, which then reads as no neighbor. BGP's
  by-VRF branch is as loose.
- The OSPF and BGP helpers in `policy.py` and `schema.py` are near twins. Merging them would
  touch reviewed BGP code to save about ten lines.

### PR #26, retransmissions that TCP repacketized

`bgp_pcap.py` marked a segment `(retransmission)` only when the same segment had come before:
the same sequence number, length, and SYN or FIN flag. TCP often resends its unacknowledged
bytes as one larger segment, and that went unmarked. So in the BGP VRF summary R2's one
NOTIFICATION read as two.

The mark now goes by sequence position. For each flow, one direction of one connection (VLAN,
addresses, and ports), `describe_segments` keeps the positions whose payload the capture has
shown:

- A segment whose payload positions were all shown before is marked `(retransmission)`, the
  same words as before.
- One with some of them shown before is marked `(retransmission of N of M bytes)`.
- One with none is not marked.
- A SYN or FIN with no payload keeps the old rule, the same one again. A bare ACK is never
  marked.
- A SYN with a new sequence number is a new connection on the same ports and starts the flow
  over.

Positions count from the first segment the capture shows on the flow and wrap at 2^32, so a
segment that starts below that first number, or crosses the wrap, is still counted byte for
byte. The VLAN is now part of the flow, which it was not before. `link_pcap.py` prints BGP
through `bgp_pcap.py`, so both tools changed together.

The summaries. Each was rewritten by the tool that wrote it, never by hand:

- `fixtures/lab-2026-11-21/bgp-vrf-pcap/summary.txt`: two lines gained the mark, R2's three
  keepalives resent in one segment at 13.164, and the same three with the NOTIFICATION at
  21.189. That second line is the doubled NOTIFICATION.
- `fixtures/lab-2026-11-20/bgp-holdtimer-pcap/summary.txt`: three lines gained it, R1's resend
  at 13.166, R2's at 13.668, and R1's keepalives with its NOTIFICATION at 21.190.
- The OSPF dead-timer and iBGP summaries come out the same. In the iBGP capture R2's late
  NOTIFICATION at 172.029 stays unmarked, and should: none of its 133 bytes were on the link
  before.

Nothing else in those files changed. Each `SOURCE.md` says which lines changed and why.
`scripts/lab/README.md` has a new publishing step: after a change to the decoder, regenerate
every published `summary.txt` with its tool and explain each changed line.

Checked:

- A test builds a repacketized retransmission byte by byte, and others pin a hole filled
  later (not a retransmission), the same numbers in the other direction, the same flow on
  another VLAN, a new SYN, a FIN sent again, and a bare ACK.
- `tests/test_lab_evidence.py` pins which segments are marked in both captures, and checks
  that each of the five carries exactly the bytes its flow sent before at those positions. The
  tool itself did not compare bytes then. Since PR #33 it does.
- The code review worked the five lines out again from the pcaps' sequence numbers, compared
  the tool with a brute-force model on random segments, and ran 35 single edits against the
  suite. What it found unpinned now has a test: a FIN and a bare ACK, two flows that differ only
  by an address, and a SYN after data on a flow first seen mid-way.

What the mark cannot say:

- It compared positions, not content: a segment that reused positions with other bytes would
  still have been marked. PR #33 changed that.
- A capture cannot count bytes it never showed. A resend of bytes sent before the capture began,
  or whose first copy never reached the capture point, gets no mark, or a partial one when the
  segment also holds bytes the capture did show.
- A partial mark does not say which bytes are new. No published summary has one.
- The mark is per segment and covers the payload only, not a SYN or FIN on the same segment.

### PR #27, the 2026-12-19 evidence

The Catalyst 8000V form of the second-platform run happened on 2026-12-19, in a new reservation
of the same sandbox (CML 2.7.2, R1 and R2 on IOS XE 17.15 IOL), driven by `run-session.sh` at
`f3bbc7f` in one session: the probe, the run with R3 on a Catalyst 8000V, and `remove-r3`, from
18:52 to 19:04 PT. Every step exited 0. The change comparison gave exactly the nine findings of
its expect file, and the no-change check and the restored comparison gave 0 findings. The intent
was merged in PR #16 and its rules never changed. PR #25 rewrote the expect file's two OSPF
lines to the by-interface paths, and was merged 90 minutes before the session. That changed
where the two findings are reported, not which findings were predicted.

- **The findings**: nine, on R1 and R3. `V_ADJ` for each side's OSPF neighbor (gone) and BGP
  peer, and `V_ROUTE` for three routes on R1 and two on R3. They are the IOSv run's nine, with
  the OSPF paths by interface. Both BGP ends read `Idle` in the post capture, where the IOSv R3
  read `Active`. That is what two captures read. It does not show a difference between the
  images, and this run has no packet capture, so nothing shows how either side ended.
- **Why nine and not ten**: R3's GigabitEthernet1 stayed up and R3 kept its connected
  10.1.3.0/24, as the prediction said.
- **What gave no finding**: R2 lost three routes it had learned through R1, R3 lost
  20.20.20.0/24, R1 lost its local 10.1.3.1/32, and R1's Ethernet0/3 went down with its error
  counters at 0. The intent lists R1 and R3 only, and no rule names those routes or the
  interface's state.

What the session was the first real check of:

- **A third image.** Genie's output for IOS XE on a Catalyst 8000V normalized into the same
  snapshot layout as IOS XE on IOL, with no adapter change. Unicon and Genie read R3 with the
  same `iosxe` plugin as R1 and R2, so the evidence is three images of two operating systems.
  R3's strings in the intent were written from Genie's parsers before any capture, and none
  needed correcting, `GigabitEthernet1` among them.
- **OSPF by interface (PR #25).** All three captures store each neighbor under its link. Each
  neighbor sits on exactly one link, in area 0.
- **`operating_mode=True` (PR #20).** None of ncv's nine connects ran `show version | include
  operating mode`. `labctl.py`'s connects in the same session do not pass the argument, and each
  ran that command. Each ncv connect typed `enable` twice and `show install summary`. IOL does
  not have that command, so on R1 and R2 Unicon logs `Could not learn the os version` and goes
  on. R3 answered it with `IMG C 17.15.01a.0.193`.
- **The connect guard (PRs #18, #20, #21, #22).** It refused none of the nine connects. No
  router was at a prompt it refuses, so its refusals are still checked offline only.
- **`add-r3`'s console check (PR #19).** `add-r3`'s poll first saw BOOTED at 151 s, before the
  `cat8000v` node definition's 250 s boot timeout, and R3's console log held the boot line
  `Press RETURN to get started!`. `console_report` printed only the boot-line message when it
  found one (it prints the count too since PR #28), so the console's character count is not
  known.
- **The sanitizer (PRs #23, #24).** R3's config held `license udi pid C8000V sn`, the first real
  line for that rule, and a `certificate ca 01` body, the first that is not self-signed. All
  nine configs were read line by line. Nothing else needed removing, and no rule was added.

The probe gave new answers about the management addresses. 10.10.20.171 and 10.10.20.172
answered ping and accepted TCP port 23, and refused port 22. On 2026-11-21 they gave no answer
at all. The routers still report SSH disabled with no host keys, so the SSH path run still
cannot start. ncv has no run over telnet.

Four earlier starts that evening stopped before any run and changed nothing in the lab. Three
stopped at the probe's router connects, because the enable password typed was not the routers'.
Unicon's transcripts of the five connects that failed show `enable`, then three `Password:`
prompts and no enable prompt. In the third start R1's console was already in enable mode, so R1
passed and only R2 failed. One start stopped at the CML login check with HTTP 403. The first
kind is why step 6 of "The steps so far" exists.

The sanitized captures are in `fixtures/lab-2026-12-19/second-platform-cat8000v`, with a
`SOURCE.md` that tells the run step by step, what ncv's connects showed, what was sanitized, and
what the evidence does not establish. `tests/test_lab_evidence.py` replays the captures (see
"Test count"). `docs/artifacts/lab-2026-12-19-second-platform-cat8000v-post.*` and one more
block in `lab-findings.svg` come from `render_artifacts.py`. The chart's footer is now two
lines: the one-line footer already ran past the chart's 980 px width in DejaVu Sans. The README,
`docs/LIVE.md`, `docs/EXPLAIN.md`, and `scripts/lab/README.md` say what ran.

What moved: `intent-second-platform-cat8000v.yaml` went from `scripts/lab/` to
`fixtures/lab-2026-12-19/`, with its rules unchanged and only its header reworded.
`expect-second-platform-cat8000v.txt` was copied there, findings unchanged. The copy in
`scripts/lab` stays as the next run's prediction, and a test holds the two to the same findings.
`run-second-platform.sh` and the tests read the cat8000v intent from its new place.

Three tests are new in kind, two from the plan review and one from the code review. The plan
review showed that with the evidence in place and every document left stale, no test failed.
Now a published run that `render_artifacts.py` does not list fails a test, and the README's
table must have a row for every listed run, linked to that run's report. Every fixture day must
be named where the documents list the days, with each run's command and finding count in
`docs/artifacts/SOURCE.md`. And every fixture day must be classed as flat or by-interface OSPF.
The sentences around those lists are still held by the sweep alone. "Publishing a run" in
`scripts/lab/README.md` gained the steps this PR had to find by hand, with the search that finds
stale claims.

Not verified: anything about ncv on NX-OS; the SSH path; any guard refusal on a real device;
`add-r3`'s 100-character limit, its 404 case, and its branches for a console with no boot line
or a log it cannot read; one router id on two OSPF links, a multi-area adjacency, or a virtual
or sham link on a device; how either side's sessions ended; and any other Genie release.

### PR #28, a refused enable password said plainly

On 2026-12-19 three session starts stopped at the probe with `R1: could not connect:
CredentialsExhaustedError: The following credentials have been tried without success :
['default']`. The enable password typed was not the routers'. A wrong CML login gives the same
error, so the line read as a failed CML login. This PR changes six things in the lab scripts.
Nothing under `src/ncv` changed, and nothing here touched a lab.

- **The line.** `labctl.py` now reads Unicon's console transcript when a connect fails. When it
  ends at a refused enable password, it prints `R1: the router refused the enable password
  (NCV_LAB_PASS). Its console answered and asked for it after `enable`, so the CML login
  worked.` Anything else keeps the old line. `enable_refused` is a calculation over the
  transcript's text: after Unicon's last `enable` marker it wants the line `enable`, then
  `Password:` prompts, the last line being one. It strips the terminal escapes a pty adds. It
  returns a bool, so no transcript line can reach a message. A transcript can hold a typed
  password when the far end echoes it. Unicon's mock device echoes, and its transcript showed
  that Unicon types the CML password at the enable prompt after the enable one fails. A real
  router echoes nothing there.
- **Every command.** `connect()` raises `ConnectError` with that one line. `probe` prints it and
  goes on to the next router. `main` prints it and returns 1, so `reset`, the setups, and the
  waits end with the line and no traceback. Exit codes did not change.
- **The session check.** `labctl.py enable-check` connects to R1 and then R2, sends `disable`
  and then `enable`, and says `R1: the enable password was accepted` or the refusal line.
  `run-session.sh` runs it once after the CML login check and exits 2 with "nothing ran" when
  it fails. A connect alone seldom asks for the password: Unicon leaves a console in enable
  mode, and in the session that worked 21 of 23 connects found `#` and only one was asked for
  it. So the check sends `disable` first, one exec command more than a connect sends, and no
  configuration. It checks both routers, because at 18:48 that evening R1 was already in enable
  mode and passed while R2 failed. It runs before `probe` too, and is skipped when every name
  is `remove-r3`. It uses `NCV_TESTBED` when set, else `testbeds/lab-r3.yaml` when the first
  name that reaches a router is `second-platform:<platform>`, else `testbeds/lab.yaml`.
- **Exit 4.** `run-ssh-path.sh` and the session table now say the management addresses "do not
  both accept TCP port 22 in this sandbox". "Do not answer" stopped being true on 2026-12-19,
  when they answered ping and port 23. The probe's `answer:` line keeps its words: published
  notes quote it, and the `from:` lines under it give the exact outcome.
- **The file check.** `run-second-platform.sh` exits 2 before `lab_init` when the platform's
  intent or its expect file is missing. It used to read the intent first at step 6 of 11,
  after R3 had booted. Run alone, that is before any login. Under `run-session.sh` the session
  has already asked for the logins, but nothing has touched the lab.
- **Two printed facts.** `add-r3` prints the console's character count beside a boot line (`R3's
  console log holds <n> characters besides whitespace, among them CML's boot line "<line>"`),
  so the next `add-r3` measures what a healthy console holds. `cml_lab.py inspect` adds each
  node definition's boot timeout and boot lines to its `node definition` line, so a figure like
  the Catalyst 8000V's 250 s is in the probe's log.

Checked, all offline:

- `enable_refused` on the shape of the five real transcripts of 2026-12-19, written into the
  tests as text, and on eight shapes that must give False. Before the build, the plan review
  ran the rule over the 29 transcript extracts kept from that evening: True for the five
  connects that failed and False for the other 24. The code review ran the built function over
  the same 29, also with `\r\n` and bare `\r` line endings, with the same result.
- `enable-check` against Unicon 26.8's own `iosxe` mock device, with a made-up wrong password
  and with the mock's own, behind the pty the other Unicon tests use. The plan review ran
  fourteen more cases by hand on mocks, among them an `ios` and an `nxos` device, a console
  already in enable mode, and a login refused before any enable.
- The session step with a stand-in for `labctl.py`: it runs before the probe, picks each of
  the three testbeds, stops the session with exit 2, and warns when a password value reached
  the log.

Not verified: `enable-check` on the lab. No real router has been sent `disable` and `enable`
by it, and its 25 to 29 s (two connects, and Unicon's 10 s wait after each disconnect) was
measured by hand on mocks. A router that refuses is left in user mode at its password prompt,
also seen on mocks only. How long a real router holds that prompt after a refusal is not
known: on 2026-12-19 the first retry came 14 minutes later and found `R1>` and `R2>`, and the
second 18 minutes after that, with R1 already at `R1#`. All
three have met the lab since: `enable-check` and the console count on 2026-12-20, and a
refusal on 2026-12-21 (see "PR #36, the 2026-12-20 evidence" and "PR #39, a refused enable
password on real routers"). When this was written, the
new console count had not been printed by a real run. The boot facts have not either; the
PR's review ran them over the probe's saved node definitions of 2026-12-19, which gave 250 s
for `cat8000v`, 180 s for `iosv`, 480 s for `nxosv9000`, and 30 s for `iol-xe`.

One limit the review found and left: the generic line `R1: could not connect: <type>:
<message>` carries Unicon's own message. On a mock that message ran to a second line that
quoted the output of a connect-time command, so it is not covered by "no transcript line can
reach a message". In the review's mock cases it never held a typed password. The password
scan watches for one, but a run that stops early does not scan its log.

### PR #29, an interface status rule

On 2026-11-21 and 2026-12-19 R1 Ethernet0/3 went down in a post capture and ncv said nothing
about it: its interface rules read error counters only. Every snapshot already stored the
interface's `oper_status`. Bryan chose this rule from the list under "What ncv does not
compare".

- **The intent.** An interface rule may carry `oper_status: up` or `oper_status: down`, in any
  case. Anything else is refused with `expected up or down`. `InterfaceLimit` is now
  `InterfaceRule`, and the field is `Literal["up", "down"] | None`. The rule holds what the
  file named, with `None` for a field it left out, the two limits included. A field is named
  when its key is present, so `max_crc: null` is refused, not read as left out.
- **The finding.** `_oper_status` in `policy.py` gives `V_OPER` at
  `interface.<name>.oper_status` when the post capture's value, trimmed and with case ignored,
  is not the wanted word. A null or blank status, or no record, is missing evidence and a
  finding for either wanted state: a `down` rule does not pass when the interface is gone.
  `before` is the pre capture's value, shown as context. It sits after `V_ERR` and before
  `V_DRIFT`. Its action is "inspect the interface and its configuration in the lab". The
  build said "and its link"; the code review changed it for the reason the name changed, and
  because all five captured cases were a `shutdown` line in the configuration.
- **A rule checks what it names.** A rule that names `oper_status` and neither limit checks the
  status only. A rule that names a limit checks both counters, the unnamed one against 0, as
  before. A rule that names none of the three checks both counters against 0, as before. The
  plan review found why this matters: `Ethernet0/1.100` has null counters in all 12 of its
  published records, so a status rule on it that also checked counters gave `V_ERR` in pre
  against pre, and its no-change check could never pass. What a rule checks is worked out
  from its three fields by `InterfaceRule.counter_limits`, which is `None` for a status-only
  rule. The build stored a `check_counters` flag beside the fields instead. The code review
  removed it: a rule built in code could hold a status, no limit, and the flag set, which no
  file can say, and one test had passed on exactly that rule; and a rule with no status and
  the flag off checked nothing. Now no rule can check nothing, and a rule built in code
  checks what the same rule checks when loaded from a file.
- **The name.** The plan said `V_LINK`. The review changed it: "link" already means the OSPF
  link key and the R1-R2 link captures here, a loopback or subinterface is not a link, and in
  all five captured changes the far end stayed up. The evidence shows an interface an operator
  shut, never a failed link. Do not describe the rule as link-failure detection.
- **The demo.** `intents/demo.yaml` names `oper_status: up` on both interface rules. r2's
  interface is down in `fixtures/post`, which nothing reported before, so the demo gives 9
  findings: `V_ADJ` 3, `V_ROUTE` 2, `V_ERR` 1, `V_OPER` 1, `V_DRIFT` 2. The demo's three files
  in `docs/artifacts` were rebuilt. `intents/lab.yaml.example` names the field too.
- **No recorded evidence changed.** No intent or expect file under `fixtures/lab-*` or
  `scripts/lab` names `oper_status` or `V_OPER`, and a test holds that (since the code
  review it reads `scripts/lab` and the expect files too, not only the nine recorded intents).
  Six sentences in the 2026-11-21 and 2026-12-19 run notes said the interface rules "check
  counters only"; they now say so in the past tense, for that run's intent.

Checked: on replay, with `oper_status` set on the recorded rule, the rule gives exactly one
`V_OPER` in post, and none in pre or restored, for each of the five times an operator shut an
interface down in a published run: R1 Ethernet0/1 on 2026-09-12 (two runs), R1 Ethernet0/1.100
on 2026-11-21, and R1 Ethernet0/3 on 2026-11-21 and 2026-12-19. That is three interfaces in
five runs. No recorded intent names `Ethernet0/1.100`, so there the test adds a status-only
rule. R3's interface, wanted `up`, gives none in any stage. The plan review also put a status
rule on every interface of every intent device in all nine runs, wanting its pre status: 0
findings in pre, 5 in post, 0 in restored. The code review made that a test, so the README's
sentence on the replay is held by the suite and not by a scratch build. The published captures
hold only `up` (205 records) and `down` (77); the same test holds the two words, on every
device and capture, and not the counts. A third word is a finding for either wanted state,
checked on a built snapshot only.

Three tests now hold the demo's documents to its report, because the plan review showed that
nothing failed when they were stale: the README's embedded report (the artifact with its
Markdown escapes removed) and its count sentence, the README's policy table and the chart's
`PALETTE` against the report's policy ids, and the demo count in `docs/artifacts/SOURCE.md`.

Not verified: the rule in a live session. No intent named `oper_status` before a run, so no
`V_OPER` finding was ever predicted. Any status word other than `up` and `down`: no capture
holds one. NX-OS, as everywhere.

### PR #30, what the intent did not cover

In both second-platform runs R2 lost three routes with no finding, because the intent lists R1
and R3. And in every run but 2026-09-18 the operator's own change is config lines no rule
names. Bryan chose to have the report say both, as notes and not as findings.

- **The calculation.** `not_checked(intent, pre, post)` in `src/ncv/unchecked.py` returns a
  frozen `NotChecked`: the devices in either snapshot that the intent does not list, and for
  each intent device the number of config lines added and removed. It returns counts only. No
  config line leaves it, because a changed line can hold a secret.
- **What is counted.** Lines are trimmed and counted with duplicates kept. A set is wrong: in
  three published runs (2026-09-12 routes and ospf, 2026-11-21 bgp-vrf) the added line is
  `shutdown` under one interface while another already has it. Left out: blank lines, lines
  that start with `!`, and the line `Current configuration : <n> bytes`. Those are the lines
  that change by themselves in the published IOS and IOS XE captures. With them left out, every
  restored comparison counts 0.
- **Lines a rule names.** A named line is left out only when the rule could see the change,
  which means the line appeared or vanished. The config rules compare a set, so a second copy
  of a named line is invisible to them, and the count keeps that. The plan review found the
  case in a published config: in 2026-11-21 bgp-vrf, `neighbor 1.1.1.2 remote-as 65002` is
  named by a rule and sits twice in R1's config, and removing one copy gives no `V_DRIFT`.
- **A missing config is not "no change".** An intent device whose running-config is not in both
  snapshots is reported as not compared: `null` in the JSON, and "not compared" in the
  Markdown. The plan's first form printed `none` there. It is a type of its own,
  `ConfigNotCompared`, beside `ConfigChange`, so it cannot pass for two zero counts.
  `NotChecked.config` holds one of the two for every intent device, in intent order.
- **The report.** `report.json` gains one key, `not_checked`, with `devices` and
  `config_lines`. `report.md` gains the section after the findings, with one sub-bullet per
  device. Its second line says "on the intent's devices": an unlisted device's config is in no
  count, so without those words `none` could be false. `none` is chosen from the data being
  empty, never from the text, so a device named `none` cannot fake it. More than 20 unlisted
  devices are cut short in the Markdown with a count; the JSON holds them all. `write_report`
  takes the new argument with no default. `REPORT_VERSION` stays 1: a key was added and none
  changed, and a test pins the key list.
- **Device names in the Markdown.** They are snapshot keys and so untrusted. Each goes through
  `_escape`, which now also turns control characters, invisible format characters (Unicode
  category Cf, a bidirectional override among them, which could make one name read as
  another), the line separators U+2028 and U+2029, and lone surrogates into spaces. UTF-8 cannot write a lone surrogate, and one in a snapshot
  key would have ended `ncv diff` with exit 2 and an empty `report.md`. In the section a name
  also goes through `_name`, because the first text of a list item can open a block of its
  own. A blank name reads `(blank name)`: left empty, the bare `-` turned the line above it
  into a heading and the bullet was gone. A leading `-`, `+`, or `~`, or a number with `.` or
  `)`, is escaped: it started a nested list, a rule, or a code fence, and `~~~` hid the
  device's counts. Spaces around a name are dropped, since four started a code block. The
  code review found these by rendering the section with pandoc's `gfm` reader and with
  markdown-it; the tests hold the escaped text, since they cannot render Markdown.
- **What did not change.** The exit code, what `ncv diff` prints, the findings, and both
  charts. CI's demo check and `scripts/lab/check_findings.py` read findings by key and pass on
  the new reports.

On the published runs: R2 is the one unlisted device, in the two second-platform runs. In post,
R1 counts 1 added line in five runs (the `shutdown`), 0 in 2026-09-18 bgp (a rule names its
`neighbor ... shutdown`), 5 in 2026-11-20 and 4 in the two 2026-11-21 ACL runs. Every other
device and every restored comparison counts 0. The demo counts 0: rules name both of its
changed lines. A test holds every one of these numbers.

Not verified: a config from any platform but IOS XE and IOS, as the "Open" bullet says. How
GitHub itself renders a hostile name: the two renderers above are not GitHub's. Inside its one
sub-bullet a name can still render as more than text: one that looks like a URL as a link, and
with pandoc `:smile:` as an emoji and `$x$` as math.

### PR #31, interfaces whose status changed with no status rule

In five published runs R1's interface went down with no finding, because no recorded intent
names `oper_status`. A reviewer of PR #29 suggested a note for it. Bryan first chose two other
notes (PR #30) and then asked for this one. It is the third note in the report's "Not checked
by this intent" section, and it is not a finding.

- **The calculation.** `not_checked` in `src/ncv/unchecked.py` gains a third field,
  `NotChecked.interfaces`, with one entry for every intent device in intent order. An entry is
  `InterfaceChanges`, which holds a `StatusChange` for each listed interface sorted by name, or
  `InterfacesNotCompared` when the device's interface records are not in both snapshots. The
  field has no default, so no caller can leave the comparison out.
- **What is listed.** An interface in either snapshot whose status differs between them and
  that no status rule names. Statuses are compared trimmed and lowercased, as `_oper_status` in
  `policy.py` compares them. A status rule is an interface rule that names `oper_status`. A
  rule that names only counters does not count. Four of the five listed interfaces have one,
  which is why the heading says "no status rule names". A named interface is left out whatever
  the rule's outcome, because the rule gives `V_OPER` unless the post status matches. A test
  holds the note and the rule together over 121 pairs of statuses.
- **Two kinds of unreported.** `Unreported.NO_STATUS` is a record with no status: null, blank,
  or not text. `Unreported.NO_RECORD` is a snapshot that does not hold the interface. The
  plan's first form had one `None` for both, and a loopback the operator created would have
  read "was not reported", which says it was there. Unreported on both sides is not a
  difference, whatever the mix.
- **Not compared is not "none".** A device with no interface records in one snapshot reads
  "not compared" in the Markdown and `null` in the JSON. A capture taken with `--features` and
  no `interface` writes `interface.json` as `{}`, so every intent device reads that way.
- **The report.** `report.json` gains `not_checked.interface_status`. For each intent device it
  holds a map from interface name to `before`, `after`, `in_pre`, and `in_post`, or `{}` when
  nothing is listed, or `null` when the device was not compared. `report.md` gains one
  top-level bullet. Under it each listed device has a sub-bullet with its count, and each
  interface a sub-bullet of its own, such as `Ethernet0/3: was up, is down`. A side with no
  status reads `not reported`. A side with no record reads `not in the pre snapshot` or `not in
  the post snapshot`. A status with nothing visible reads `(blank)`. At most 20 interfaces per
  device are listed, then a count. Names go through `_name` and statuses through `_escape`.
  `REPORT_VERSION` stays 1.
- **What did not change.** The exit code, what `ncv diff` prints, the findings, both charts,
  `cli.py`, and every recorded intent, expect file, and capture.

On the published runs, by replay: five post comparisons list one R1 interface each, up then
down. They are Ethernet0/1 in 2026-09-12 routes and ospf, Ethernet0/1.100 in 2026-11-21
bgp-vrf, and Ethernet0/3 in both second-platform runs. The other four post comparisons, all
nine restored comparisons, and the demo list none. The demo's r2 GigabitEthernet0/1 goes down
and its intent names that status, so it is a `V_OPER` finding and not a note. Every intent
device is compared in every published comparison. A test holds each of these.

The reviews. The plan review found that the plan named none of the 60 existing test cases the
new line breaks, that one `None` for both kinds of unreported made a new interface read as if
it had been there, and that "every restored report" spoke of reports that are not published.
The code review found no bug in `src/`. With mutants run on a copy it found three gaps in the
tests: none compared a status word other than up or down, none pinned the plain string order,
and none held the README's "four of five". All three are held now. Of 57 mutants 56 are caught.
The survivor swaps `lower()` for `casefold()`, which is the same for every ASCII status. The
code review also ran 2100 random `ncv diff` runs against a second reading that imports nothing
from ncv, with no disagreement, no exit 2, and no empty `report.md`. That check is not in the
repo.

Not verified: the note in a lab session, and any platform but IOS XE and IOS, whose captures
hold `up` and `down` only. How GitHub renders a hostile name or status: pandoc's `gfm` and
`commonmark` readers kept the three-level list for 125 hostile texts in five positions, and
pandoc is not GitHub. Inside its own list item a name or status can still render as more than
text: a URL, `www.` text, or an email address as a link, `~~x~~` struck through, `:smile:` as
an emoji, and `$x$` as math. PR #34 tried GitHub's own renderer and stopped the strikethrough.
PR #35 wrote every value as a code span, which stops the rest: see "How GitHub renders a
value in a report" under "Open".

### PR #32, the next run predicts a status finding

`V_OPER` had been checked by replay only: no intent named `oper_status` before a run. On
2026-12-20 Bryan said "do what is left", with a sandbox reservation that ends 2026-12-21 at
17:37, so the next lab run was prepared first. Nothing here touched a lab.

- **The prediction.** `scripts/lab` now holds the next run's intent for all three platforms of
  the second-platform run. Each is the recorded intent's rules plus one line, `oper_status: up`
  on R1 `Ethernet0/3`, the interface the run shuts. Each
  `scripts/lab/expect-second-platform-<platform>.txt` gains `V_OPER R1
  interface.Ethernet0/3.oper_status`: ten findings, eleven if R3's interface goes down too.
  `run-second-platform.sh` reads every platform's intent from `scripts/lab`, and its
  per-platform `case` is gone. The recorded intents and predictions under `fixtures/` did not
  change, and `docs/artifacts` still renders from them.
- **The rule this sets.** For the second-platform run, `scripts/lab` holds the next run's intent
  and prediction, and a recorded run gets a copy of both beside its evidence. Nothing is
  repointed after a run. The other runs still read their recorded intents, because their next
  prediction names no new rule.
- **The notes in a run's log.** After `expect_findings` prints its verdict, `lab_report_notes`
  in `_lib.sh` prints the report's "Not checked by this intent" section, from its heading to
  the line before the footer, to the terminal and the log. It is not part of the prediction
  and never sets `unexpected`. A report with no `report.md`, or with no such section, prints
  one line that says so.
- **The password scan on every exit.** `lab_warn_if_log_holds_a_password` owns the warning.
  `lab_cleanup`, the exit trap `lab_init` installs, calls it last, so a run that stops early
  scans its log too. `lab_finish` and `probe.sh` no longer scan on their own, so no run warns
  twice. `stopped_at` in `run-session.sh` drops the warning line, so the session table still
  names the step that failed.
- **Two files checked before any prompt.** `lab_second_platform_files` in `_lib.sh` says which
  of a platform's intent and expect file is missing. `run-second-platform.sh` and
  `run-session.sh` both call it before a login is asked for.
- **`scripts/lab/sweep.sh`.** It holds the stale-claim search of "Publishing a run": `bash
  scripts/lab/sweep.sh nine ninth` searches for its phrase list and for each word given, whole.
  No hits is exit 0 with a line that says so, and a failed search passes its exit through.

By replay on the 2026-12-19 captures with the new cat8000v intent: the three comparisons exit
0, 1, and 0, the change comparison gives exactly the ten predicted findings, and the notes read
R2 not listed, one config line added on R1, and no interface listed, since a status rule now
names `Ethernet0/3`. The iosv intent on the 2026-11-21 captures gives the recorded nine findings
and the `V_OPER` one. Those captures hold OSPF in the flat shape, so the next iosv expect file,
which keys OSPF by interface, does not match them line for line, and the test says so.

The reviews. The plan review found the iosv replay claim wrong for that reason, that `probe.sh`
scans its log too and would have warned twice, that no suffix rule covers `ninth`, and 14
existing test cases the change breaks. It added a rehearsal test that runs what steps 6, 9, and
11 of the run script run, through the real `_lib.sh`, on the recorded captures. The code review
traced `run-session.sh probe second-platform:cat8000v remove-r3` line by line and found no
behavior to fix. It found that `sweep.sh` matched only 4 of the 14 sentences the next run makes
false, and added seven phrases with a test that holds each sentence to the list. Of 58 bugs
planted on a copy, 4 survived, all on the live path, and each is caught now. Three tests run
that whole session command with every script real and only the lab replaced.

Not verified: anything on a device. `V_OPER` is predicted for the next run, and that run has
not happened. The notes print, the exit trap's scan, and the file check ran on stand-ins and on
recorded captures only. One thing the plan had wrong about bash: a stop on an unset variable
exits 127 on bash 5.3, not 1, so the session table calls such a run `unexpected (127)` and
names no step.

### PR #33, pcap marks that compare bytes

`bgp_pcap.py` marked a segment `(retransmission)` when its payload sat at sequence positions
its flow had already shown. It did not compare the bytes. Tests rebuilt the bytes of five
published marks, and a new capture's marks would have gone unchecked. PR #33 makes the tool
compare. Nothing here touched a lab, and no published summary changed.

- **The mark.** For each flow the tool keeps the bytes first seen at each position
  (`Flow.first`: sorted pieces that never overlap, with touching pieces joined). A segment
  whose every payload byte sits at a position seen before and equals the byte first seen there
  is marked `(retransmission)`. One that repeats some bytes that way and adds new ones is
  marked `(retransmission of N of M bytes)`. One with any byte that differs is marked
  `(overlap: N of M bytes at positions seen before, D of them different)` and is not called a
  retransmission. The bytes first seen stay the reference.
- **A SYN's payload.** A SYN uses one sequence number itself, so its payload counts from the
  number above it (RFC 9293, section 3.1). The first build put it one position too low. The
  code review found that with a model of its own that followed the RFC. No published segment
  is a SYN with payload.
- **A cut-short frame is refused.** `pcap_frames` stops with exit 2 when a record holds fewer
  bytes than the frame had on the wire, and names the frame and both lengths. It covers every
  frame, because one cut inside its headers could not be told apart. `link_pcap.py` reads
  through the same function. No frame in the four published captures is cut: the snap length
  is 65,535 bytes and the largest frame is 187.
- **The keep-alive text.** The docstring said a TCP keep-alive probe repeats one old byte. RFC
  9293 section 3.8.4 says it carries no data, or one garbage byte. The text and its test now
  follow the RFC.
- **`scripts/lab/regen_summaries.py`.** One table of every published `<run>-pcap` directory
  and the tool that wrote its `summary.txt`. `--check` exits 0 when each summary is what its
  tool reads today, and 1 with the name of each that is not. Without `--check` it rewrites
  those. It exits 2 and writes nothing when a tool refuses a capture, when a table row has no
  `link.pcap`, or when a `*-pcap` directory with a `link.pcap` is not in the table. It
  compares bytes, and takes CRLF for LF because a Windows checkout has CRLF working files.

The four published summaries came out byte for byte as published: 28 marked lines, 11 on
payload and 17 on bare SYNs, and none with the overlap mark. Each `SOURCE.md` beside the
captures gained a few words and one dated sentence that say so.

The reviews. The plan review counted the 28 marks where the plan said five, found that tests
already held every summary to its tool, measured that no published frame is cut short, and
showed that a plain random generator let 10 of 19 single edits survive, all of which a
generator that forces the rare cases caught. The code review found the SYN bug above, and
that an unreadable or unwritable summary ended in a traceback with exit 1, the exit that
means a summary differs. It ran 40,000 random cases against the fixed tool with a model of
its own, with no mismatch. Of 98 bugs planted on a copy, 11 survived the first suite. One is
equivalent, and the other 10 have tests now.

Not verified: the overlap mark and the refusal on a real capture. No published capture holds
either case.

### PR #34, notes that say more

The reviews of PRs #27, #29, #30, and #31 left small ideas about the report and its tests.
PR #34 builds the ones that needed no lab and no decision of Bryan's. Nothing here touched a
lab. The report format stays 1: keys are only added.

Tests kept in the repo (first commit, on the reports as they were):

- **A second reading.** `tests/second_reading.py` imports nothing from ncv. From an intent's
  YAML and two snapshots it works out the three notes and the `V_OPER` findings by its own
  code. A seeded test holds ncv to it over 2000 cases in memory and 40 through `ncv.cli.main`.
  A recount holds the nine published runs and the demo to it: each checked-in report's notes,
  and both pinned tables in `tests/test_lab_evidence.py`.
- **`report.md` as a renderer reads it.** `tests/test_report_render.py` parses reports with
  `markdown-it-py`, a new dev dependency, and checks the shape with hostile text in every
  place a report quotes: one heading, one table row of four cells per finding, three
  top-level items, one nested item per device and per interface, and nothing else made from
  captured text.

Internals (second commit, no report byte changed):

- **One reader of the evidence.** `src/ncv/evidence.py` holds `running_lines`,
  `interface_records`, and `reported_status`. `policy.py` and `unchecked.py` both read through
  it. For a snapshot the loader accepts, nothing changed. A snapshot built in code with a
  section that is null or a list used to raise in `policy.py` and now reads as missing
  evidence.
- **Policy ids are checked.** `PolicyId` and `POLICY_IDS` in `policy.py`, and a `Finding` with
  another id raises `ValueError`. The README's table, the chart's colors, and the first field
  of every expect line are held to `POLICY_IDS`.
- **The report pair is written together.** `report_texts` builds both texts, a calculation.
  `write_report` writes `report.md.tmp` and `report.json.tmp`, each created new, then renames
  `report.md` and then `report.json`. A run that fails while writing leaves the previous pair
  as it was.
- **The lab chart's two sentences.** They are constants now, `R3_SENTENCE` and
  `IMAGES_SENTENCE`, and a test fails until both are reread when `LAB_RUNS` changes. They are
  not generated: a tenth run that adds R3 would overflow the chart's line.

The notes (third commit):

- **A mark on a listed interface whose counters a rule checks.** `StatusChange.counters_rule`.
  The line reads `Ethernet0/3: was up, is down (a rule checks its counters, not its status)`,
  so the reader sees which rule to extend. `report.json` gains `counters_rule` for each listed
  interface.
- **Which snapshot lacks the data.** `ConfigNotCompared` and `InterfacesNotCompared` hold a
  `Missing` value: `PRE`, `POST`, or `BOTH`. A line reads `not compared (its interface records
  are not in the post snapshot)`, with the same three forms for a running-config.
  `report.json` gains `not_checked.not_compared`, with `in_pre` and `in_post` for each such
  device.
- **One line when nothing was compared.** When the intent lists two or more devices and every
  one is not compared for the same reason, the note is one line, such as `not compared (the
  post snapshot holds no interface records for any intent device)`. A capture taken with
  `--features` and no `interface` reads that way.
- **Interfaces with no status are counted.** `InterfaceChanges.unreported` is the number of
  interfaces no status rule names that report no status in either snapshot. A device with any
  is listed even with no change: `R3: 0 (2 with no status in either snapshot could not be
  compared)`. `report.json` gains `not_checked.interface_status_unreported`. So `none` no
  longer hides a device whose records carry no status. Every published comparison counts 0.
- **Escaping.** `~` is escaped, so `~~x~~` is not struck through. Quotes stay as typed: an
  apostrophe used to show as the text `&#x27;`, because `_escape` made the entity and then
  escaped its `#`. The builder of the second commit found that.

On the published runs, by replay: four report lines gained the mark (Ethernet0/1 in 2026-09-12
routes and ospf, Ethernet0/3 in both second-platform runs), five JSON files hold
`counters_rule`, and all ten gained the two new keys. Deleting the three added keys from each
JSON gives the bytes it had before. Both charts are byte for byte.

What changes for a caller of `ncv diff`. On Windows a `report.json` or `report.md` that
another program holds open with a lock now stops the run with exit 2, where it used to be
overwritten. A report file that is a symbolic link is replaced by a file, where the link's
target used to be written. One limit is left and the README states it: if the second rename
fails, a new `report.md` sits beside the old `report.json`. That happens with a directory
named `report.json`, or on Windows with a `report.json` that is read-only or held open.
Since PR #38 the previous `report.md` is put back then, so the mixed pair is left only when
the put-back fails too.

The reviews. The plan review measured each item alone: it found the plan's "no test edit"
false for one monkeypatched name, a type annotation that checked nothing without a runtime
check, and that generating the chart's sentences was not worth its grammar. It set the three
commits, with the kept tests first, so the refactor landed under a test that could catch it.
The code review proved the second commit changed nothing: 23 artifact files and 38 raw
`ncv diff` files are byte-identical before and after. It found that a symbolic link left
under a temporary name was written through, so its target was overwritten, and fixed it. It
ran 279 hostile texts in 13 positions through the renderer, 3,627 reports, and the shape held.
Of 86 bugs planted on a copy, 81 were caught and one is equivalent. Two survivors have tests
now, and two do not matter (`casefold` for `lower`, and a rule's name trimmed at lookup). It
listed what the second reading shares with ncv: Python's `splitlines`, `strip`, and `lower`,
exact name matching, the skipped-line rule, what "not compared" means, the cap of 20, and the
set of escaped characters.

GitHub's own renderer, tried by the orchestrator through GitHub's Markdown API with made-up
names: see "How GitHub renders a value in a report" under "Open", which PR #35 rewrote.

Not verified: any note in a lab session. A page GitHub serves, as against its API.

### PR #35, values as code spans

Since then: PR #46 made the policy id a code span, wrote a finding's path in parts, and stopped
cutting a run of more than 32 backticks. This section says what was so with PR #35.

On 2026-12-20 Bryan was asked whether to write names as code spans, the first idea under
"Bryan's call". He asked what a code span is and what the real benefit is. He was told: a
report pasted into a GitHub comment, PR, or job summary can then never ping a person, link to
an issue, or show a checkbox because of how a device is named; ordinary names such as `R1`
never did that anyway; the look of every report changes; and `report.json` does not change. He
answered "Build code spans".

The rule. In `report.md`, every value ncv read from an intent or a snapshot is one Markdown
code span: the intent id in the title, a finding's device, each value its reason quotes, an
unlisted device's name, and each device name, interface name, and status in the notes. A
finding's path is one code span too, because a path can hold a name ncv read. ncv's own words
stay plain text, escaped as before: the headings, the policy id, the fixed words of a reason,
counts, `none`, `not compared (...)`, `not reported`, the counters mark, `(blank)`, and
`(blank name)`. `report.json` is the same byte for byte, the format stays 1, and `ncv diff`
prints and exits as before.

How it is built:

- `src/ncv/policy.py`. A reason is still one string, `Finding.why`. A finding now also holds
  it in parts, `Finding.why_parts`: a `Words` part is ncv's own wording, and a bare `str` part
  is text ncv read. The mark is on ncv's words, so a part somebody forgets to mark becomes one
  more code span, never plain text. `_say(template, *values)` builds the parts from a template
  with `{}` holes, and `_join` gives `why`. All 17 reason wordings are built this way and read
  as they did. `why_parts` is left out of equality and of `repr`. A `Finding` built with a bare
  `why` has no parts, and its whole reason is written as one code span.
- `Finding.__post_init__` refuses parts that `report.md` could not write safely: parts that do
  not join to `why`, parts that are not a tuple, a part that is neither `str` nor `Words`, a
  `Words` with no text or with text that is not a `str`, two values side by side (two code
  spans with nothing between them merge), and a `Words` that puts `$` against a value (GitHub
  reads `$`, a code span, `$` as math). No reason `evaluate` builds can meet a refusal: no
  template has two holes side by side, and no wording holds `$`.
- `findings_to_dicts` writes the seven keys by name (`JSON_FIELDS`) and still deep-copies the
  evidence, so `why_parts` never reaches `report.json`.
- `src/ncv/report.py`. `_code(value, blank=..., cell=...)` writes one value: kept to one line,
  each run of more than `MAX_BACKTICK_RUN` (32) backticks cut to 32, trimmed, then a fence one
  backtick longer than the longest run inside, a space on each side when the value starts or
  ends with a backtick, and in a table cell a backslash before each `|`. A value with nothing
  left reads `blank` as plain text. `_one_line` is the cleaning `_escape` used to do first,
  shared by both. `_row` writes a finding's row. `_name` is a one-line wrapper. `_escape` is
  now for ncv's own words only. The rule for a leading `-`, `+`, or number is gone: a list
  item opens with a backtick now.
- `tests/second_reading.py` has its own code span writer, a loop that counts backticks, and
  writes the notes and the `V_OPER` rows with it.

What changes for a reader besides the code spans: a blank device reads `(blank name)` and a
blank path, intent id, or quoted value reads `(blank)`, in the title and the table as in the
notes; each value is trimmed on its own; and a run of more than 32 backticks is cut. A status
that holds the note's own words, such as `not reported`, now reads apart from them.

What was tried on GitHub, always through its Markdown API with made-up values, in both of its
modes (plain Markdown, and GitHub Flavored Markdown with `octocat/Hello-World` as context):

- Before the plan: 58 values as code spans in a heading, a table row, and three levels of
  list, 116 renders. Every render held its 12 code spans with the value as its text, and no
  mention, issue or commit link, math, checkbox, footnote, emoji, link, strikethrough, or
  image. The same values as plain text gave mentions, issue links, math, checkboxes, and
  links, so the check can fail.
- The plan review: 122 more values, the long runs, and colours, in 48 renders. It found the
  one way out: GitHub reads no code span fence longer than 80 backticks, so a value with a
  run of 80 or more broke out, and in the second mode the rest of it rendered mentions and
  issue links. markdown-it-py reads any length, so no local test could see it. The cut at 32
  closes it: runs of 33, 80, and 200 then stayed inside. It also found that a code span
  holding a colour (`#0969DA`, `rgb(9, 105, 218)`) gets a small swatch in the second mode,
  which is no link and no mention.
- After the build: 118 whole reports from ncv's own code at `7b18cbd`, holding 3,540 code
  spans, 236 renders. 86 put one text in every place a status-rule report quotes it. 32 put
  one text in every rule and snapshot value of a report with 14 findings over 13 reason
  wordings. Each `<code>` text GitHub returned equals what markdown-it-py reads, in order; the
  counts of headings, tables, rows, cells, lists, and items match; and none of the forms
  above appeared. The texts include mentions, issue and commit references, `$x$`, `[ ] x`,
  pipes, backslashes, and runs of 31, 32, 33, 79, 80, and 200 backticks.
- The code review: 8 renders. Lone backslashes in a table's code spans read right. Math
  needs `$` on both sides of a code span, so the refusal is a little stricter than needed.
  One report of 493 findings with 1,927 code spans read the same as markdown-it-py reads it.

What the reviews found. The plan review (Fable) found the 80-backtick limit; that
`_code(x, blank="(blank name)")` inside an f-string is a syntax error on Python 3.10 and 3.11,
which CI runs; that marking the values would fail open where marking ncv's words fails
closed; and the tests and README lines the plan had not named. The code review (Fable) found
no wrong output and no crash. It planted 127 bugs, one at a time, in a copy outside the repo.
Ten real ones passed the builder's suite: a refusal planted inside `_say` for a value holding
`$` (no test sent hostile values through `evaluate` for every wording), three in the second
reading's writer (its random pools hold no backtick), five in `_escape` (no value reaches it
now), and one type check. It also found an assertion that could not fail and three sentences
that were not exact. Commit `5d1d67f` closes all of them, and every real planted bug fails
the final suite. The review also built 2,880 hostile reports through `evaluate`: no exception,
every finding had parts, and `report.json` equalled `main`'s byte for byte, as it did on 209
replays of the demo and of every published day's snapshots with every intent there.

Checked on both sides: Windows 2590 passed and 230 skipped, WSL 2820 passed, lint clean, and
the artifacts rebuild rewrites nothing. The ten `docs/artifacts/*.md` reports changed by code
spans only, and no `.json` or `.svg` changed. Commit 1 alone (`1eec605`) changes no report
byte: 2121 passed on Windows and 2351 in WSL.

Not verified: a page GitHub serves. The API is not one. CI appends the demo `report.md` to
each job's summary, which is such a page, and it shows ordinary names only. One page was
looked at after the merge: see "How GitHub renders a value in a report" under "Open". Nor any renderer
other than markdown-it-py 4.4.0 and that API. Nothing here touched a lab.

Model mix for this step: 1 opus (the build), 2 fable (the plan review, and the code review
with its fixes).

### PR #36, the 2026-12-20 evidence

Bryan ran the session PR #32 prepared, on 2026-12-20 from 19:57:15 to 20:10:00 PT, in the
reservation the 2026-12-19 session used: `bash scripts/lab/run-session.sh probe
second-platform:cat8000v remove-r3`, in the WSL lab clone at `8827097`, in one start. The
probe took 43 s and the run 11 min 28 s. Every step exited 0. PR #36 publishes it as
`fixtures/lab-2026-12-20`, the tenth live run, and touched no lab itself. The full record is
`fixtures/lab-2026-12-20/SOURCE.md`.

What the run is. The 2026-12-19 Catalyst 8000V run again, with one line more in its intent:
R1's `Ethernet0/3` rule also wants the interface `up` (PR #32). The comparisons exited 0, 1,
and 0, and the change comparison gave exactly the ten findings predicted: the nine of
2026-12-19 and one `V_OPER`, R1 `Ethernet0/3` `up` before and `down` after.

What it was the first run on a device of, and nothing beyond this:

- A `V_OPER` finding. It is one rule on one interface an operator shut, on IOS XE, not a
  failed link. A replay of the 2026-12-19 captures had already shown the finding, so the run
  shows the rule fires on a device as it does on replay. It was not a blind prediction.
- Reports that hold the "Not checked by this intent" section, and a log that prints it. The
  2026-12-19 run ran at `f3bbc7f`, before PR #30. The notes read: R2 not listed, `R1: 1 added,
  0 removed`, and no interface listed, because the status rule names the one that changed.
- `labctl.py enable-check`: it printed that the enable password was accepted, once for R1 and
  once for R2. It has met no refusal on a device.
- `add-r3`'s character count beside a boot line: 11670 for one Catalyst 8000V boot. The poll
  read STARTED at 121 s and BOOTED at 136 s.

What the logs show of the other two things PR #32 added: the session went on to its prompts,
so the file check before them found both files, and no log holds a password warning. The
exit-trap scan prints only when it finds a value, so no log line shows it running.

Not shown on a device, and not to be claimed: a listed interface, the counters mark, a "not
compared" line, a count of interfaces with no status, the status prediction with an IOSv or
an NX-OS R3, and a refusal by `enable-check`. Not read for this session: Unicon's transcripts,
R3's `show install summary`, and CML's lab events, so nothing about the connect guard or
`operating_mode` is said of it.

How little is new in the evidence. Of the 18 capture files, 15 are byte for byte the blobs
already published under `fixtures/lab-2026-12-19`, `SOURCE.json` included. The three
`config.json` files differ only in the nine `! Last configuration change at` lines. The
sanitizer replaced 5 secret lines on R1, 4 on R2, and 2 on R3 in each stage, and removed 26
certificate lines from each config, as on 2026-12-19. The change `report.json` ncv wrote
during the run, from the captures as taken, was byte for byte the one rebuilt from the
sanitized captures (4201 bytes), and PR #46 has added a key to the published one since.
The reset at the run's start removed OSPF, BGP, and R1's
`Ethernet0/3` configuration, which the 2026-12-19 session had left, since no reset ran at its
end. No reset ran at the end of this session either.

How it was published. The sanitizer ran in the lab clone and wrote into a scratch folder, so
the lab clone was not changed. The intent and the expect file were copied beside the
evidence with new headers, and the files in `scripts/lab` stay as the next run's.
`LAB_RUNS` gained the run, the chart's sentence was rewritten to fit ("The last three runs
add R3: IOSv once, Catalyst 8000V twice."), and the replay tests run on both Catalyst 8000V
days. A second commit names each run's day in the test ids, widens `sweep.sh` by seven
phrases it had missed, and adds a step to "Publishing a run": search for the last published
day and read each hit.

What the reviews found. The plan review (Fable) found two wrong facts in the plan, a fifth
"first" the plan had missed (`add-r3`'s count), and that the sweep misses several stale
sentences; its 77 amendments named each sentence the run made false, with file, line, and new
words, and the tests whose meaning changed. It also read the sanitized files a second time.
One amendment was not taken: rewording a stale comment inside a recorded 2026-12-19 file,
which stays Bryan's call.
The code review (Fable) found no leak and no rewritten evidence: each of the 18 capture blobs
equals the sanitizer's file byte for byte, and it read a whole new `config.json` line by line.
It found six sentences that said more than the logs or captures show, and fixed each. The note
said the notes section and `add-r3`'s count did not exist on 2026-12-19, where both were only
missing from the code that session ran. It said R1 and R2 kept the run's configuration when it
ended, which no log shows; the note now says no step after the restored capture changes it.
It said nothing changed R3's configuration after its stamp, which the three equal configs show
only up to the restored capture. Five places said the routers printed that the enable password
was accepted, where `labctl.py` printed it. A comment said the 100-character assumption ended
on 2026-12-20, where one count from one boot does not end it. And the `scripts/lab` intent's
header said the run read the file as it is, where the header had changed since. It also fixed
four stale sentences and one missed test id. It planted 50 bugs on a copy: 11 passed the
builder's tests, ten of them wrong counts in `README.md` and `docs/EXPLAIN.md` that no test
held. Commit `bcc99b0` adds three tests and tightens one, and all 50 fail now.

Checked on both sides: Windows 2613 passed and 230 skipped, WSL 2843 passed, lint clean, and
the artifacts rebuild rewrites nothing. `git diff` against `main` shows, under `fixtures`, the
new folder and one dated line in `fixtures/lab-2026-11-21/SOURCE.md`. No intent rule and no
expect finding in `scripts/lab` changed.

Not verified: the session's logs by anyone but the orchestrator, who read them into a facts
file that the builder and both reviewers took as given. The orchestrator also read the
`os` and connection lines of `testbeds/lab-r3.yaml`, and no credential line, to confirm that
all three routers were reached through the console server.

Model mix for this step: 1 opus (the publication), 2 fable (the plan review, and the code
review with its fixes).

### PR #37, pcap marks for flags, a byte position, and fragments

On 2026-12-21 Bryan was told what was left: the small ideas at the end of "Open", and one
lab check. He answered "yes". This PR builds the four ideas for the pcap decoder, all from
PR #33's reviews. Nothing here touched a lab, and no published `summary.txt` changed.

- **A SYN or FIN that rides on payload is recorded.** `flag_positions` gives each flag the
  sequence number it uses: a SYN at the segment's number, a FIN at that number plus one for a
  SYN plus the payload's length, modulo 2**32 (RFC 9293 sections 3.1 and 3.4). A segment with
  payload keeps its payload mark and records its flags. A segment without payload that
  carries a SYN or a FIN is marked `(retransmission)` when each one it carries was recorded
  before. Before this, only a flag on a segment with no payload was recorded, under one key
  for the segment's number and both bits. One more behavior changed with it: a segment with
  both SYN and FIN is now two keys, so a SYN alone at the same number after it is marked.
- **The overlap mark says where.** It now reads `(overlap: N of M bytes at positions seen
  before, D of them different, the first at byte K)`, with K counted from 1 in the segment's
  payload.
- **No fragment is read as a packet.** `bgp_pcap.py` leaves out every IPv4 fragment of TCP,
  and `link_pcap.py` every fragment of TCP and of OSPF, the first fragment too, because
  neither tool puts fragments together (RFC 791 section 3.1: more-fragments set, or an offset
  above 0). A last line for each protocol counts them, for example `IPv4 fragments of TCP left
  out, because this tool does not put fragments together: 2`. Before this, a first fragment
  was read with a cut payload that fed the marks, a later one could print as a nonsense
  segment, and a first OSPF fragment printed `OSPF (malformed)`. The handoff note had asked
  only for fragments after the first. Leaving out the first too is the plan review's design,
  taken by the orchestrator for Bryan to overrule.
- **Tests only: the sign change and the flow key.** The plan had asked for a 2^31 window in
  the seeded generator. The plan review showed that such a window either fails the correct
  tool or shows nothing, because the test's model keys bytes by absolute number and the tool
  counts a signed distance. What was really open is that no test held where that distance
  changes sign: the threshold could move to 2**16 and every test passed. Two hand tests pin
  it now. The generator also gained flows that differ only by the destination port or the
  destination address, with a floor for each of the five key fields.

What the reviews found. The plan review (Fable) corrected the plan's account of today's
code, replaced the far-window idea, found that `link_pcap.py` had the same fragment fault,
and prototyped all four ideas on a copy to show that no published summary changes. The RFC
sentences it wrote from memory were then read by the orchestrator at rfc-editor.org and
matched. The code review (Fable) found no wrong mark, no crash, and no changed output for
captures without the new cases: the four published captures and 3,300 random ones print the
same bytes as before. It wrote its own model of which segments are retransmissions, apart
from the tests' model, and compared it with the tool on 36 hand cases and 33,000 random ones
with no mismatch. It planted 88 bugs on a copy. Twenty passed the builder's tests, three of
them a uniform shift that changes no mark. The other seventeen were test gaps: a fragment
mask that lost one middle offset bit, fragments inside a VLAN tag, `bgp_pcap.py` counting
OSPF fragments, a header with IPv4 options, and a FIN added to bytes seen before. The review
commit closes all seventeen with tests and changes no tool code. It also removed a test
docstring's claim that no RFC sets the 2**31 edge, which nobody had read every RFC to say.
The orchestrator reworded the same claim in one unpushed commit message.

Checked: Windows 2660 passed and 230 skipped, WSL 2890 passed, lint clean,
`regen_summaries.py --check` exits 0, and nothing under `fixtures/` changed.

Not verified: any of the new code on a real capture. Of the 2,065 published frames, 42 carry
a SYN and 3 a FIN, none with payload and none with both; no line carries the overlap mark;
and no frame is a fragment. The tools' docstrings and `scripts/lab/README.md` say so.

Model mix for this step: 1 opus (the build), 2 fable (the plan review, and the code review
with its fixes).

### PR #38, small ideas for the session scripts, the report writer, and the tests

The second half of what Bryan said "yes" to on 2026-12-21: eleven small ideas from the
reviews of PRs #32 to #36. Nothing here touched a lab. The session-script changes are checked
on stand-ins for the lab only, and `report.json` is the same byte for byte.

The session scripts:

- **A run's two files are read before any login.** `scripts/lab/check_inputs.py <intent>
  <expect>` loads the intent with ncv's own loader and reads the expect file with
  `check_findings.py`'s reader. `lab_second_platform_files` calls it after it finds both
  files, so it runs before the prompts of `run-session.sh` and before `lab_init` when
  `run-second-platform.sh` is started alone. A file that cannot be read stops the session with
  exit 2 and one line, such as `check_inputs.py: <file>: not an intent ncv can load (not valid
  YAML at line 4, column 2)`. The line never quotes the file. The readers' own messages do
  quote it (a whole expect line, a YAML snippet, a device name), so the tool builds its
  reasons from the error: fixed words for the three loader messages that carry a value, a
  line and column for YAML, a line number for the expect file, and "a value it refused" for
  any other message that holds a quote. A test reads `src/ncv/intent.py` and fails when a
  message formats a name the tool does not know. (Since PR #44 the loader raises `IntentError`
  with its parts, and the tool reads those and no message text.)
- **No row for exit 127.** The note that asked for one rested on a wrong fact. In WSL's bash
  5.3.9 and in Git Bash 5.3.9, a script file stopped by an unset variable exits 1, and so
  does `bash -c` after `set -e`. Only `bash -c` without `set -e` exits 127, which is how one
  test helper runs. A run script is a file, so the session table shows `1 stopped early`. A
  test now holds that, and the old comment was reworded.
- **The password warning says more and matches the same.** No design was found that gives
  fewer false warnings without missing a real leak: whole-word matching, a minimum length,
  skipping the scripts' own step lines, and context words each miss one, and the plan review
  gave a password and a log line for each. So the scan is untouched and the line now reads `a
  password value appears in $log; do not publish it (a short or common password also matches
  ordinary text)`. No count of matching lines is printed, because that would write a number
  made from the password into the log.
- **A refused capture is a step in the log.** `cap_stop` and `run-bgp-holdtimer.sh` read the
  pcap tool's exit and, for anything but 0, log `no packet timeline: link_pcap.py exited <n>,
  and <file> holds what it printed instead` (or `no packet summary` for `bgp_pcap.py`). The
  run goes on as before. `cap_stop` now returns 0 where it returned the tool's exit; its three
  callers and the exit trap do not read it, and no script uses `set -e`.
- **Smaller things.** `sweep.sh`'s usage example is `ten tenth`, and a test holds the
  examples to the count of published runs. Four comments on the probe gained one dated
  sentence: on 2026-12-20, in the same reservation, both management addresses again refused
  port 22, accepted port 23, and answered ping, and SSH was still disabled with no host keys.

The report writer:

- **The previous `report.md` is put back.** `write_report` reads the previous `report.md`
  before it renames anything. If the second rename, of `report.json`, raises an `OSError`,
  it puts the previous `report.md` back through a temporary file, or removes the new one when
  there was none, and raises the first error. It catches `OSError` only: an interrupt can
  arrive just after the second rename returned, and a put-back then would leave the old
  `report.md` beside the new `report.json`. What is not promised: when the put-back fails
  too, for example while a reader holds the new `report.md` open on Windows, the mixed pair
  stays. A `report.md` that is a symbolic link to a missing file reads as no previous report.
  Tried for real on Windows with a read-only `report.json`, one held open by this and by
  another process, a directory in its place, and a link to a directory: each time the old
  `report.md` came back byte for byte and no temporary file was left.
- **The config size line's rule takes ASCII digits only.** `Current configuration : N bytes`
  was skipped for any Unicode digits. ncv's rule is now `[0-9]+`, and the second reading's
  copy `isascii() and isdecimal()`. On 22,376 lines the two agree on every one.

The tests: the run-count tables go from 2 to 20, the day is in two more sets of test ids, and
the cleaned-value helper has one home (`tests/second_reading.py` keeps its own).

What the reviews found. The plan review (Fable) found the wrong fact about 127, that ncv has
no command for `check_inputs.py` to reuse, that no password design is safe, and that the
put-back cannot promise "never a mixed pair". The builder then found that the readers'
messages quote the file, and built the fixed reasons. The code review (Fable) found no wrong
result, crash, leak, or unnamed change to a lab run. It planted 39 bugs on copies. Twelve
passed the builder's tests, six of them on the leak side of `check_inputs.py`, such as the
quote fallback removed. Its commit closes all twelve with tests, bounds one comment to the
facts of 2026-12-20, and states the dangling-link edge in the docstring. It ran 49 hostile
files through `check_inputs.py` with a secret planted in each: none leaked, none gave a
traceback, and the tool accepted exactly the files the run's own readers accept.

Checked: Windows 2723 passed and 241 skipped, WSL 2964 passed, lint and `bash -n` clean, the
artifacts rebuild rewrites nothing, and nothing under `fixtures/` or `docs/artifacts/`
changed. The demo's `report.json` and `report.md` equal `main`'s byte for byte.

Not verified: anything in a lab session. `run-bgp-holdtimer.sh`'s new lines are held by
their text only, since that script cannot run under test. CI's Python 3.10 and 3.12 ran the
new test that reads `intent.py`'s source for the first time on the PR.

Model mix for this step: 1 opus (the build), 2 fable (the plan review, and the code review
with its fixes).

### PR #39, a refused enable password on real routers

The lab check that the notes had listed as worth two minutes: type a wrong enable password on
purpose and start again at once. Bryan ran it on 2026-12-21, in the last hours of the
reservation the 2026-12-19 and 2026-12-20 sessions used. PR #39 records it and brings the
sentences that said "mock devices only" up to date. It changes comments, docstrings, and docs.
No script does anything it did not do before, and no capture was taken, so nothing was
sanitized or published but the facts below. The full account is in `scripts/lab/README.md`,
under "A whole session with one login".

What was run. `bash scripts/lab/run-session.sh probe`, three times, in the lab clone at
`8974c33`. Each start stopped at the enable check, so the probe never ran and nothing in the
lab was changed.

| Start | Session began | Enable check |
|---|---|---|
| 1 | 12:29:19 | 12:29:20 to 12:29:52, 32 s |
| 2 | 12:30:13 | 12:30:14 to 12:30:42, 28 s |
| 3 | 12:50:39 | 12:50:39 to 12:51:08, 29 s |

Each log is the same seven lines: the CML login was accepted, then `R1: the router refused the
enable password (NCV_LAB_PASS). Its console answered and asked for it after `enable`, so the
CML login worked.`, the same for R2, and `the enable check failed (see the lines above);
nothing ran`. No log holds a password warning.

Who typed what. For the first start Bryan typed a made-up password on purpose. For the second
and third he was asked for the routers' own enable password, and the routers refused what was
typed. What was typed is not known, so why those two were refused is not known. No start that
day had its password accepted.

What the six console transcripts show. They were read through a filter that shows only
prompts, known commands, and Unicon's own banner lines, and every other line as its length,
so no password was read.

- Start 1: on connect each console was in enable mode, where the 2026-12-20 session had left
  it. `enable-check` sent `disable`, then `enable`, and the console printed `Password:` three
  times with no enable prompt. That is the shape the 2026-12-19 transcripts of failed connects
  had.
- Starts 2 and 3: on connect each console was at its plain user prompt, not at a password
  prompt. Unicon's own connect sent `enable` and met the same three prompts, so the refusal
  came at the connect, and the script printed the same refusal line for it.
- R1's next connect opened about 48 s after its refusal, and R2's about 46 s after.
- The device's lines end with CR LF, and Unicon's own lines with LF.

What it settles. `enable-check` has met a refusal on real routers (IOL, IOS XE 17.15), and
printed what it was built to print. On Unicon's mock devices a refusal left the console at
its password prompt, and a retry right after failed with `UniconAuthenticationError: Bad
Password sent to device` or with `CredentialsExhaustedError`. On R1 and R2 neither that prompt
nor that error was seen 46 s and more after a refusal. What was seen differs in its timing: a
mock was read right after its refusal, and the routers 46 s and more after theirs. So the
routers' result does not disprove what the mocks showed, and how long a real console stays at
its password prompt is not known.

Not shown: a start after a refusal whose password is accepted, a minute later or sooner; a
retry sooner than about 46 s; what the routers printed after the third `Password:`; anything on R3, on IOSv, or
on NX-OS. After the check both consoles were in user mode. The reservation ended on
2026-12-21 at 17:37, so none of this can be tried again there.

What the review found. The review (Fable) held every sentence to the facts file and fixed
five in a second commit. The record had said that what follows a refusal "differs between the
mocks and these routers". That says more than was seen: a mock was read at a connect right
after its refusal, and the routers about 46 to 48 s after theirs, and both start 1
transcripts end at a password prompt, as a mock's does. The record now says what was seen on
each and when, that the routers' result does not disprove what the mocks showed, and that how
long a real console stays at that prompt is not known. The advice to wait a minute did not
say what it rests on. It now does: the reason to wait rests on the mocks, the length of the
wait on R1 and R2, and neither on a start that worked, since no start that day was accepted,
a minute later or sooner. Two sentences read as if a right password had been refused, and now
say the routers refused what was typed. A phrase that described the made-up password was cut.
And a sentence that said the consoles "are" in user mode became past tense.

Checked: Windows 2723 passed and 241 skipped, WSL 2964 passed, lint clean, and `bash -n` on
`run-session.sh`. The test count did not change: no test pinned a sentence that changed, and
one test docstring was reworded. Under `fixtures/` one dated sentence was added, in
`fixtures/lab-2026-12-20/SOURCE.md`, so that its "mock devices only" does not read as true
today.

Not verified: the logs and transcripts by anyone but the orchestrator, who read them into a
facts file that the builder and the reviewer took as given. Not read from them: whether Unicon
sent anything after the third `Password:`.

Model mix for this step: 1 opus (the record), 1 fable (the review of its wording against the
facts). No plan review: the change is sentences, and the facts file was the plan.

### PR #41, the 2026-12-19 console extracts and three recorded comments

Bryan decided on 2026-12-22 to publish the console extracts of the 2026-12-19 session and to correct three comments in recorded files. No lab was used. No script and nothing under `src/` changed: this is evidence, docs, comments, and tests. The branch is PR #41's branch, three commits, head `ff4fb20`.

What was published. `fixtures/lab-2026-12-19/console-extracts` holds 29 text files, 1392 lines: one for each of the session's 23 router connects, and one for each of the six connects of the three starts that stopped at the probe. They are the files that were in the WSL clone, unchanged. That run's `SOURCE.md` has a new section, "The console extracts". It lists each file by the step that made it, and says how the files were made from Unicon's transcripts and what was left out. It also says one thing the files' own headers do not: in the 20 files from R1 and R2, the 13 lines kept after `show install summary` run on into the next command.

How they were checked before publishing. The planner, the plan's reviewer, the builder, and the code reviewer each read every line. All password prompts are masked, and nothing typed at a prompt is in the files. `sanitize_capture.py` changes nothing in them, and no added line holds a login value. Every address and the login name `developer` were in the repo already. Nothing was masked or left out for publishing, and nothing needs Bryan.

Line endings. Git would have written CR LF into these files on a Windows checkout. `.gitattributes` now stops that for `fixtures/lab-*/console-extracts/*.txt`. A fresh clone with `core.autocrlf=true` passes the byte test, so CI's Windows job checks it too.

What the extracts now support, held by `tests/test_console_extracts.py` (11 tests):

- None of ncv's nine connects ran `show version | include operating mode`, and each of the 14 `labctl.py` connects ran it first.
- Each ncv connect typed `enable` twice, then `show install summary`. Each console was at a plain user or enable prompt, and none asked for a password.
- 21 of the session's 23 connects found enable mode, and one was asked for the password.
- `labctl.py` reads the five refused connects as a refused enable password, and no other file.
- After the shutdown, ncv read R1's OSPF and BGP at 55 and 59 s, and R3's at 129 and 132 s. That is `SOURCE.md`'s "about a minute" and "about two minutes".
- Each row of the table in `SOURCE.md` is named for what its files show the step sent, and the rows are in the order the steps ran.
- One checksum covers the 29 files: `6faf628f5d9a272162e3959e17c76c686b9a093d75d9888f6f5f3ca9f8e95095`, what `LC_ALL=C sha256sum *.txt | sha256sum` prints in the folder on Linux. It was computed on the WSL source and on the committed files.

What the code review found and fixed. The builder's tests counted files, lines, and bytes, so a change that kept every length passed: one digit of a time, a neighbor's state, two lines swapped. The checksum closes that. Two rows of the table could also swap their names with every test passing. A new test closes that. The fixture sorted paths, which Windows orders differently from Linux. It now sorts names.

Two sentences turned out wrong and were corrected. `scripts/lab/README.md` said both retries of 2026-12-19 found `R1>` and `R2>`. The second one found R1 already at `R1#`. A comment in `tests/test_labctl_commands.py` said its times and path were made up. They are those of R1's 18:16 connect, and a test now holds that.

The three comments. Two recorded intents said they differ from the NX-OS draft "only in those two strings", and the 2026-12-19 prediction said the next one "today holds the same findings". PR #32 made both false. Each comment now says what was so when its run was recorded and what PR #32 added, and points at the next run's file for the rest. So a later change to that file does not make the comment false again. No rule and no finding changed: the parsed files and every non-comment line are the same as before. `scripts/lab/README.md` now says that a recorded file's header comment may be corrected later.

Dropped: sentences about what ncv's 2026-12-20 connects showed. They need that session's transcripts, which were in `/tmp` in WSL. They were looked for twice on 2026-12-22 and are gone. `fixtures/lab-2026-12-20/SOURCE.md` says so and claims nothing more.

How it was tested. The new tests failed before the change. Eleven broken copies made by the builder, and thirteen more made in the review, were each caught. Among them: CR LF endings, an unmasked prompt, a missing file, two files swapped, one changed digit, and table rows swapped. On Windows 2735 passed and 241 skipped. In WSL 2976 passed, on `ff4fb20`.

Still open:

- The full 2026-12-19 transcripts are gone too, so those extracts cannot be made again. PR #47 built the session step that keeps masked ones.
- `~/network-change-validator/output/lab/raw-unicon-20261222` in WSL holds 18 raw transcripts of today's session. They are not masked. Nothing from there was read or published here. Mask and read them before any of it is published.
- For the 2026-12-19 run the extracts show when ncv read each router. The other runs before PR #45 have no such evidence.

### PR #42, change folders checked in a pull request

Since then: a run on GitHub that fails was tried on 2026-12-23, on PR #54, and it named both folders with
exit 2.

Step 14, list 1, item (e). `ci.yml` tests ncv. Nothing showed a team how to use ncv on its own network changes. The new workflow `.github/workflows/change-check.yml` does. A pull request that adds or edits `changes/<name>`, holding `intent.yaml`, `pre/`, and `post/`, gets `ncv diff` run on that folder. Each report goes to the run's summary. The run passes with no finding, fails with exit 1 on a broken rule and exit 2 on a folder that could not be read, and names the folder and which of the two it was. With no change folder touched it passes and says so. It reads saved snapshots only and contacts no device.

The logic is in `scripts/check_changes.py` (standard library plus ncv), and the YAML only calls it. `changes/example-synthetic` is a made-up example that passes: r1 gains a log server line, and without that line one rule fails. `docs/CHANGE-CHECK.md` holds the layout, the results, use from another repository, the limits, and what was tried.

Branch PR #42's branch, two commits: `a0e53dd` (the builder) and `b2e31a5` (the review's fixes).

Decisions, with their reasons:

- What the pull request changes is GitHub's merge commit against its first parent. So the workflow needs no branch name, title, or hash from the pull request.
- The script refuses every event but `pull_request`. A push of a merge commit looks the same to git, and the script would then check the change that was merged before. A merge queue (`merge_group`) is refused too, so merge queues are not supported.
- The script calls `ncv.cli.main` in its own process. A crash in a child process would exit 1, the code for a broken rule.
- Any symbolic link in the folder, or on the way to it, is refused, so nothing outside the folder is read.
- Names and reasons are code spans in the summary, through `ncv.report._code`, a private name. In the job log they are JSON strings with `#` escaped, because the runner takes `##[command]` anywhere in a line.
- There is no `paths:` filter, because a required check that a filter skipped stays pending. It is not a required check here, and the three required names are unchanged.
- (review) When the summary file cannot be written, the script prints one line and exits 2. Before, it stopped with a traceback and exit 1, the code for a broken rule.
- (review) The bare name `changes` among the changed paths is skipped, unless it is a link, which is refused. A pull request that turns a plain file named `changes` into the folder changes that name too. Before, the script ran ncv on it and failed the run.
- (review) The workflow's only two `${{ }}` expressions are `job.workflow_repository` and `job.workflow_sha`, and a test holds that. Any other expression fails the test, also a harmless one in `env:`. Change the test on purpose if one is ever needed.

GitHub's contexts page was read again on 2026-12-22. It lists `job.workflow_ref`, `job.workflow_sha`, `job.workflow_repository`, and `job.workflow_file_path`, says they are not on GitHub Enterprise Server, and shows this same checkout as its example.

Changed from the plan: a snapshot that lacks one of its five files is not "could not be checked". ncv compares it, and a rule that needs the missing data gives a finding. The doc says that. The doc also warns that `.gitignore` here skips a change folder named `build`, `dist`, `output`, or `captures`.

How it was checked. There are 97 new tests. Windows: 2818 passed, 243 skipped. WSL: 3061 passed, on the first run. Both on `b2e31a5`, with ruff clean. The tests run the workflow's own command line on made-up pull requests with a depth-2 clone. The builder reported 36 planted breaks, on copies, that each made a test fail. The review planted 7 others that the builder's 88 tests let through: `size +=` dropped in `summary`, `CalledProcessError` or `OSError` dropped in `main`, the summary opened with "w", the second checkout's `ref` set to the pull request's head, an `env:` expression with the pull request's title, and a changed hostname in the example. Each now fails a test. 10 breaks on copies of the final tree each failed exactly one test. In WSL the last step was run by hand on `b2e31a5` with this branch as a pull request of its own and an installed copy of ncv: it passed the example, and refused the same checkout as a push. The new tests also pass on Windows against the `src`, `fixtures`, and `intents` of `wip/report` at `2af086c`, `wip/checks` at `2fed8f5`, and `wip/snapshot` at `b8b8f11`. `README.md` and `docs/EXPLAIN.md` are the files another branch also edits.

Tried and dropped: a second workflow file that calls the first inside this repository. It would try a local call only, not a call from another repository.

What stays open:

- The workflow first ran on GitHub on 2026-12-22, on PR #42 (run 51249615824): both checkouts took the pull request's merge commit, `pip install ./tool` worked as written, and the example passed. On PR #47, which touches no change folder, it said it had nothing to check. The logs were read, the summary page was not.
- Not tried: a call from another repository, a pull request from a fork, activity types other than the default (such as `closed`), and how GitHub shows a hostile folder name in a summary. Nothing here checks GitHub's own workflow schema, because `actionlint` is not on this PC.
- A bug in ncv, left alone here and still there: `version: !!int ""` in an intent makes `ncv diff` stop with `IndexError` and exit 1, where the README promises exit 2. This workflow reports such a folder as could not be checked either way.
- On Windows an `OSError` shows its path with each backslash doubled. A script that cuts a path out of an error message has to cut both forms.
- Any other crash inside the script itself would still exit 1 with a traceback. Only the summary write is guarded. The log would then hold no `failed` line, so a reader can tell.
- Some test ids hold `##[error]`. If one of those tests fails in CI, the runner shows a stray error annotation. It changes no result.
- The Unicon mock-device tests can fail at random in WSL when the PC is busy. The builder's first full WSL run had 22 failures, and the ones read were in those tests. The review's full WSL run passed all 3061 on the first try.
- The new tests start git often. Alone on Windows the file takes about 12 to 20 s, and about a minute when other suites run.

### PR #43, pcap fragment frames, FIN marks, and floors that hold

Six small items for the packet decoder, all built, none dropped. `bgp_pcap.py` and `link_pcap.py` changed, with their tests and `scripts/lab/README.md`. No published `summary.txt` changed, and nothing under `fixtures/` did. Branch PR #43's branch, four commits, head 3d4a4a5. A review on Fable read the whole diff, ran every measurement below again, and added the last commit.

What changed in the tools:

- The fragment line says what it counted and where: `IPv4 fragments of TCP, whatever their ports, left out because this tool does not put fragments together: 3 (frames 2, 3, 7)`. The numbers count every record of the file from 1, as Wireshark does. The line names the first ten and then says how many more there are. The OSPF line is the same without the words about ports.
- A FIN on a segment with payload has a mark of its own, after the payload's: `(FIN seen before)`, or `(new FIN)` when the payload has a mark and the FIN was not seen. The payload's mark did not change, so `(retransmission)` still means payload bytes only. With no mark, the payload and the FIN are both new.
- Four places said a later fragment holds no TCP or OSPF header. With a first fragment of 8 bytes, the second one holds the rest of the header. They now say it does not begin with one.

What changed in the tests:

- The seeded generator draws segments with both a SYN and a FIN, with and without payload. Seven new kinds of case are counted.
- A seeded run has 1200 cases, up from 400, and each floor is half the lowest count that seeds 0 to 999 gave, or a little less. On main, 4 of those 1000 seeds were under a floor (the review measured this again). Now none is. The loop is `_model_run(bgp_pcap, seed)`, and the comment above `MODEL_FLOORS` says how to measure again. The test takes about a second. Any change to `_model_case` means measuring again.
- Two tests in `tests/test_lab_evidence.py` pin that no published line carries a FIN mark or a fragment line. A later capture that holds one will fail there, and then the "no published capture" sentences need a change.
- `test_a_fragment_in_a_tunnel_or_under_two_vlan_tags_is_not_counted` holds that the tools read only the outer IPv4 header under one VLAN tag at most. The review added it.

How it was checked. The two pcap test files hold 128 tests, 19 more than before. They also pass on Python 3.10.21, CI's lowest version, and the seeded counts are the same on 3.10.21, 3.11.9, and 3.12.14 for three seeds. The floors were measured on this branch over 1000 seeds: the tool and the model agreed on all 1,200,000 cases, and every lowest count was at least 2.0 times its floor. On 24,000 random cases, main's tool and the new one differ only in the FIN endings. On a wider generator than the test's, the tool and the model agreed on 2,967,668 lines. 35 planted bugs in copies of the tools were all caught, each by at least one hand test. The full suites on 3d4a4a5 gave 2742 passed and 241 skipped on Windows, and 2983 passed in WSL.

The builder's first WSL run failed 8 tests, all `test_the_capture_refuses_a_guarded_prompt_and_sends_nothing` in `tests/test_live_unicon.py`. Unicon had typed a return at the mock device. That module's docstring names the cause: a mock device that takes about ten seconds to start on a busy machine. Run alone, the test then passed 29 of 29 on the base commit and failed 2 of 29 on this branch. The next full run on the same commit passed. This branch touches nothing that test reads. Load is the likely cause, and it was not proven. The review ran the WSL suite twice more, on 5fe012f and on 3d4a4a5, with other suites waiting on the lock: both passed at the first try.

What the review found and fixed (all low):

- The README gave the display filter and said it matched the tools on two built captures. It did not say where the two differ. With TShark 5.0.0 on a third built capture, the filter also lists a TCP fragment carried inside another IPv4 packet (IP in IP, and GRE) and one under two VLAN tags. The tools count none of them. The README now says so, and the new test holds the tools' side. Four planted bugs that read through a tunnel or a second tag passed all 504 tests of the four files that load the tools before, and fail the new test now.
- "The exit code stays 0" had moved to after the TShark sentences, where it read as TShark's. It is back with the sentences about the count.

What was tried and dropped:

- Counting only fragments that could be BGP. A later fragment shows no ports, so the count would drop the first fragment of an SSH packet and keep its second.
- Naming every frame number. A capture full of fragments would end in one huge line. The README gives a Wireshark display filter that lists them all.
- A display filter without `!icmp`. It also lists ICMP errors, because Wireshark reads the header they quote. The plan's review found this, and the code review measured it again: frames 2, 3, 4 without it, frame 2 with it.
- The first set of tests for frame numbers. Two planted bugs passed it: numbers that ran on from the first one, and numbers that counted only IPv4 frames. The plan's review found this too, and a test now holds both.

What stays open:

- None of the new output has met a capture. The four published captures hold 2065 frames, no fragment, and no SYN or FIN with payload. The marks and the fragment line are checked on frames built in the tests. The display filter was checked with TShark 5.0.0 on three built captures only.
- A SYN sent again with bytes the capture had not shown gets no mark. The docstring says so and a test holds it.
- The tools do not read a frame under two VLAN tags or a packet inside a tunnel at all, so a BGP segment there is left out without a line. That was so before this PR. Only the fragment side is now stated and tested.

### PR #44, predictions that cover the notes, and checks before a login

Since then: the runs of 2026-12-22 and 2026-12-23 were checked against their `NOTE` lines, and all came as
predicted (PRs #58 and #59).

Paradigm: FP. The new code is calculations over data, and only the `main` functions and `problems` read files and print.

**What changed**

- An expect file can now predict the report's "Not checked by this intent" notes, with lines such as `NOTE R1 config +1 -0`. `check_findings.py` lists the six forms and reads the notes from `not_checked` in `report.json`. A file with one `NOTE` line predicts every note, so an extra note is unexpected. A file with none works as before.
- The next cat8000v, iosv, dead-timer, and iBGP expect files predict their notes. The nxosv9000 file does not, because no NX-OS capture exists.
- `check_inputs.py` now also refuses a second-platform pair, before any login, when an OSPF line of the expect file names an interface path that no OSPF rule of the intent gives. It prints the line number and quotes neither file.
- `ncv.intent` raises `IntentError`, a `ValueError` with `field`, `words`, and `value`. `check_inputs.py` prints the field and the words and no longer matches message texts.
- A YAML error with no mark, such as a control character, now gives its line and column.
- `run-bgp-holdtimer.sh` is run from start to end under test with only the lab replaced. The test that held three of its lines by their text is gone.
- The reader of a refused enable password has a test with CR LF and LF in one transcript, as the real ones of 2026-12-21 had.

**Why**

- A config line or an interface could change in a way nobody expected and the run still exited 0, because the notes were only printed.
- An R3 interface corrected in the intent alone gave a run that went to its end and then exited 3.

**How it was checked**

- Both suites pass on `d10322b`: 2859 passed and 249 skipped on Windows, 3108 passed in WSL.
- The predicted notes are what replays of the published captures give. The dead-timer, iBGP, and 2026-12-20 Catalyst 8000V published reports hold the same notes. Every note in every published report can be written as a `NOTE` line.
- The loader's messages were compared with the old loader's, by the builder before the change and by the review after it on 62 intent texts. None changed.
- The builder broke scratch copies in 19 ways, and the tests caught 18. The other one, dropping the rule that skips `NOTE` lines in the pair check, changes nothing that can be seen, because a note's third field is always one of four fixed words. A copy of the hold-timer script that loses the tool's exit is caught too.
- The review broke scratch copies in 13 ways, four of them the builder's again. Two were not caught: the pair check taking a path from a BGP rule, and the pair check skipped for an intent with no OSPF rule. `d10322b` adds a test for each. `check_inputs.py` itself was right and did not change.
- No lab was contacted. No run has been checked against a `NOTE` line.

**What to know before the next run**

- The next run of the four files with `NOTE` lines is stricter. One extra note gives exit 3 where it gave 0 before.
- The iosv notes rest on one replay only. The published report of that run was made with an older intent, so it also lists R1 Ethernet0/3.
- Each of the four files says that it has not run with its `NOTE` lines, and `scripts/lab/README.md` says so as well. `sweep.sh` finds these sentences, and the first published run with `NOTE` lines makes them false.

**Tried and dropped**

- No `NOTE` line was added to the recorded expect files. They stay as made.
- The pair check was not added to the other runs in `run-session.sh`. These notes already list that as dropped, with the reason.

**Still open**

- `run-bgp-vrf.sh` still reads its recorded expect file. So the one published run whose report lists an interface that no rule names (R1 Ethernet0/1.100, up to down) has no note prediction.
- No expect file can say that a report must have no notes at all.
- A path in the older flat form, `ospf.neighbors.<router id>`, names no interface and is not checked against the intent.
- An intent that holds `version: !!int ""` makes `load_intent` stop with an uncaught `IndexError`. It did so before this change.
- `check_findings.py` still stops with a traceback on a finding whose policy, device, or path is a number, with or without `NOTE` lines. It did so before this change. `report_notes` checks each value it reads, and `report_findings` does not.
- An expect file that starts with a byte order mark is read wrongly, as before this change: a first line `NOTE R2 unlisted` passes for a finding, and a comment first line is refused as a bad finding line.
- An `IntentError` and a `BadLine` cannot be pickled. Nothing in ncv pickles one.
- On the first WSL run of `d10322b`, 4 cases of `test_the_capture_refuses_a_guarded_prompt_and_sends_nothing` in `tests/test_live_unicon.py` failed with one return typed at a ROMMON or loader prompt of the mock device. WSL was overloaded by other suites at that time, and the rerun passed. This change does not touch those tests or `src/ncv/live.py`. PR #53 found the cause: Unicon presses return when a mock device starts later than its wait for a first output.

### PR #45, admin state and capture times

Since then: the captures of 2026-12-22 and 2026-12-23 hold both facts, and both endings of the reason were
shown (PRs #58 and #59). PR #51 gave the SR Linux collector the same.

A snapshot holds two new facts. An interface record stores Genie's `enabled` beside `oper_status`, as `true`, `false`, or `null`. A live capture's `SOURCE.json` stores when each device was read, under `captured`. The branch is PR #45's branch at `f44ffca`, two commits on `556cc10`.

**The admin state.** When the post record holds `enabled`, a `V_OPER` reason ends with what it says. For `false` that is `; the post snapshot marks it administratively down or deleted`. For `true` it is `; the post snapshot does not mark it administratively down`. The path, `before`, `after`, action, and which rules fire are as before. No rule reads the field. A snapshot without it, or with `null`, gives the same words as before. The loader refuses any other value, and so does a capture, since `normalize_learn` validates what it returns.

The words follow what Genie 26.8 does, read in its source and run on made-up status lines. On IOS XE and IOS, which share one parser, `false` means the status line says administratively down or deleted, and what the learn returns does not tell the two apart. On NX-OS, `true` does not prove that nobody shut the port: `Ethernet1/3 is down (XCVR not inserted)` gives `true` even when `admin state is down` follows. So the words claim no more than the field shows.

**The capture times.** `start` is read just before ncv connects and `end` when the running config is back, so every answer ncv stored for that device came between the two. Both are UTC to the whole second, with the fraction cut off, so an answer can have come up to a second after the written `end`. They are the collector's clock, not the router's. `snapshot_live` takes the clock as an argument. `copy_snapshot` and `sanitize_capture.py` already copied `SOURCE.json` byte for byte, and tests now hold them to it.

**How it was checked.** Both suites pass on `f44ffca`: 2803 passed and 253 skipped on Windows, 3056 passed in WSL with Genie and Unicon. Twelve made-up status lines go through Genie's own parsers there. The second reading has its own copy of the rule. `docs/artifacts` and the fixtures did not change.

Broken copies were tried in the scratch folder, never in the real files. The builder tried thirteen and each failed at least one test. The review tried nine more. Five failed a test at once. Two passed every test on Windows: `enabled` written last in a record, and `enabled` dropped from a record that has no status. Only the Genie parser test caught the second, and that test is skipped where Genie is not installed, as in CI. The second commit adds tests for both, a test that a learn with an `enabled` that is not true, false, or null fails, and a test that holds the `captured` example in `docs/LIVE.md` to what a capture writes. It also makes two README sentences exact: a `null` leaves the reason as it was, and the demo fixtures hold no `enabled` either.

**The WSL suite and load.** The full WSL suite failed in four of five runs during the review: 9 and 3 tests on `b8b8f11`, then 4 and 12 on `f44ffca`. Every failure was in `tests/test_live_unicon.py`, in the tests that a capture is refused and nothing is typed. Each time the refusal was the right one and one return had been typed at the mock device. The branch changes neither that file nor the connect path. The failed tests passed when run alone. The whole file passed in eight parts side by side, on `main` at `2b6db91` and on `f44ffca`. In the failing runs the slow parts took 85 to 108 s and the load was 8 to 17. During the last one, `docker ps` showed the SR Linux branch's SR Linux containers in the same WSL, with about 1.7 GB of memory available. What else ran during the first three was not looked at. The passing run came after the containers were gone, and its slow parts took 33 to 49 s. Why Unicon typed the return was not examined.

**Tried and dropped.** Saying the admin state in the report's note on changed interfaces. It would need a new key in `report.json`, so published reports would change or the shape would differ from report to report. The next second-platform intents name the status of the interface that changes, so the finding says it there. The planner's prototype of the second reading took `0` and `1` for false and true and stopped with an error on text or a list. It was rewritten.

**Not shown.** No lab session has shown either ending or written the times, and the docs say so. Four sentences with the words "No lab session" are held by `NOT_YET_CAPTURED` in `tests/test_lab_scripts.py`, so `sweep.sh` finds them. The next capture of any run makes the two in `docs/LIVE.md` false. The ones in `README.md` and `docs/EXPLAIN.md` wait for a `V_OPER` from a capture that holds the field. When a sentence is rewritten, its entry goes with it.

**For the next lab session.**
- The lab clone must be on code that holds this change before the first capture, or the captures lack both facts. Right after the first capture, look for `captured` in `pre/SOURCE.json` and `enabled` in `pre/interface.json`. Neither file holds a secret. If either is missing, stop before the change step and update the clone.
- The times are the WSL clock, which is known to fall behind after the PC sleeps (not measured here). Compare `date -u` in WSL with the Windows clock before the session.
- The next second-platform run can show the "marks it" ending only. The other needs a link that is down without being shut.
- A test that compares a new run's `SOURCE.json` with an older run's, as `tests/test_lab_evidence.py` does for 2026-12-19 and 2026-12-20, must leave `captured` out.

**Open.**
- `report.finding_identity` includes the reason, so a `V_OPER` from a capture with `enabled` and the same one without it are two identities. Only the demo lock in CI uses it, and the demo fixtures hold no `enabled`. A later tool that matches findings across captures should use policy, device, and path, as `check_findings.py` does.
- On NX-OS, Genie also sets `enabled` true from a later `admin state is up` line. The made-up pair `Ethernet1/3 is down (Administratively down)` and `admin state is up` gives true (run in WSL). So the docstring of `evidence.marked_enabled`, "True when it does not", is not exact for that pair. `docs/LIVE.md` claims only what false means on NX-OS, which holds. Left as it is: no test line covers the pair.
- Idea, not built: the admin state in the report's note on changed interfaces, once PR #46's branch has landed.

Paradigm: FP. The reader, the ending, and the time format are calculations. The clock is an action passed in at the edge (FP-01, FP-02, FP-03, FP-11).

### PR #46, report values in parts

`report.md` now shows a finding's policy id as a code span, so the file reads `V_ADJ` where it read `V\_ADJ`. A finding's path is written in parts, as its reason already was: ncv's own words are plain text, and only the names it read are code. The README's demo block is `docs/artifacts/demo-report.md` byte for byte, and a test holds that.

`Finding` holds `path_parts` and `why_parts`, and both are required. `path` and `why` are read from them and are the same strings as before. A bare string for either is refused, as are two values side by side. ncv's words may now hold a `$` on one side of a value. They are refused only with one on both sides, which is where GitHub reads math. No wording holds a `$` today.

`report.json` gains one key in each finding, `why_parts`: the reason in order, with `words` for ncv's wording and `value` for text it read, always as a string. The format stays 1. A `value` can also be a default ncv used where the intent names nothing: the VRF `default`, or a counter limit of `0`. These were already code in a reason since PR #35. The README says so now, and a test holds it. The 11 published JSON reports and their 11 Markdown files were rebuilt. The JSON files grew by about 37 to 77 percent (the demo from 3,908 to 6,636 bytes). The 2026-12-20 run's own `report.json` is no longer the published file byte for byte. It is still the same once `why_parts` is taken out. `SOURCE.md` says so and names `a53c7bc` as the commit where the two were the same. A test holds it by checksum. On a version bump or a changed wording that test fails: change the sentence in `SOURCE.md` first, and do not paste a new checksum.

A run of more than 32 backticks is written exactly, in an HTML `<code>` element with one `&#96;` per backtick, where it was cut to 32. A value made only of characters that show nothing reads `(blank name)` or `(blank)`. The set is Unicode's Default_Ignorable_Code_Point property plus U+2800. It is not every character that can look blank: a combining mark alone, a private use character, and U+1D159 are left out, because some fonts draw them. The writer lists only the members of the property that are not format characters. It takes the other 138 from Python's own tables, so a test now tries all 4,174 members on whatever Python runs it.

How it was checked. The second reading has its own version of each rule, and its random names and statuses now hold backticks, long runs, and characters that show nothing, so all its seeded cases shifted. The builder ran 21 broken copies of the source, one change each, and all failed the tests. The review ran 25 more. Two passed: a code span of mixed white space beside a long run that lost its padding, and a format character of the property left as it is. Tests were added for both, and each copy now fails. On 2026-12-22 the builder sent six reports holding 41 made-up values through GitHub's Markdown API in both modes. The review then sent 54 whole reports that `evaluate` wrote, each with one made-up value in every place its 17 wordings quote one: 4,408 code values in the titles and tables in each mode, every one exact, with no link, no math, no mention, and no checkbox. It also sent 12 values with white space beside a long run, and each read exactly. The README records the builder's run only. The API is not a page GitHub serves, so a file view and a job summary are still untried with such values. Nothing here was tested on a device.

One renderer differs. markdown-it-py 4.2.0, which the WSL lab environment has, takes any white space for a space when it drops one from each end of a code span. CommonMark says U+0020 alone, and markdown-it-py 4.4.0 and GitHub read it so. The writer follows CommonMark. So 4.2.0 reads a padded span that holds only white space, not all of it U+0020, with the two padding spaces still in it. Only a value with a run of more than 32 backticks beside such white space meets this. `tests/test_code_spans.py` asks the installed parser which rule it has and holds what it reads. The seeded random reports there pass on both versions today. A new seed or alphabet could meet the difference in WSL only.

Both suites pass on the last commit, `cb2a724`: 2930 passed and 241 skipped on Windows, 3171 passed in WSL. The first WSL run of the review failed 49 tests, all in `tests/test_live_unicon.py`, where Unicon typed one Enter at a mock device that answered late, with each slow part taking about five minutes in place of one. The builder saw the same on the commit before this change. After the shared suite script got a resolver timeout, three runs had no failure in that file.

What other code should know. `ncv.report._code` keeps its name and signature, but it can now return `<code>` markup, and a placeholder for a name that shows nothing. `scripts/check_changes.py` on the change-check branch writes its result into a job summary. Any branch that builds a `Finding` with bare strings fails loudly after the merge. This branch merges with `main` at `2b6db91` without a conflict, and the Windows suite passes on that merged tree. The change-check, checks, lab-helpers, and srlinux branches also merge without a conflict as text; their suites were not run on the merged result. The snapshot branch conflicts in four test files: `tests/second_reading.py`, `tests/test_code_spans.py`, `tests/test_policy.py`, and `tests/test_second_reading.py`. Its change to `policy.py` merges and fits: it adds words after a V_OPER reason with `+`, and two wordings side by side become one entry in `why_parts`. If the 2026-12-20 captures hold the admin state, that branch changes the published `why`, and the checksum test fails, as it is meant to.

Tried and dropped: `path_parts` in `report.json`. Nobody asked for it, and `path` is enough to find a record. The comment in `scripts/lab/_lib.sh` was left alone. The terminal section it prints would show the `<code>` tags of a long run as they are.

Paradigm: FP. `policy.py` and `report.py` stay calculations over frozen data, and `write_report` stays the one action (FP-01, FP-02, FP-04, FP-10, FP-11, FP-12).

### PR #47, lab helpers for the next session

Since then: `enable-retry`, the exit trap, and the packet count ran in the lab on 2026-12-22, and PR #58 has
what they showed. PR #52's command replaced the one start below.

Four helpers for the lab scripts, built and reviewed offline on 2026-12-22 so that one start with one login can settle what the last sessions left open. None of them has met a router or a CML server yet. The full account is in `scripts/lab/README.md`, under "A whole session with one login", "What a retry soon after a refusal meets", and "The console transcripts a session keeps".

What changed.

- `labctl.py` has a line of its own for a console that was still at a password prompt when a connect opened it. Before, that printed Unicon's generic error. The line says that this connect does not show whether the enable password is right. It is chosen only from the text the failed connect added to the transcript.
- `run-session.sh enable-retry` (`labctl.py enable-retry`) gives R2 two made-up enable passwords on purpose, three times, and tries the right one 0, 20, and 40 s after a refusal, at once again if that fails, and last at 60 s. It prints one line for each try, sends no configuration, and prints no password. No default and no other run calls it. It takes about 2 minutes, usually at most about 4, and longer if a connect hangs. It gives R2 six made-up answers and up to nine wrong ones in all; it was eight on the stand-in.
- `run-session.sh` has an exit trap. It runs the new `keep_transcripts.py`, which keeps masked extracts of the session's Unicon transcripts in `output/lab/session-<stamp>-unicon`, and then scans the session log for a password. So a refused CML login and a Ctrl-C during the two checks are now scanned too. The session's exit does not change.
- `cml_lab.py add-r3` reads CML's `simulation_stats` once the R1-R3 link is started and says in one line how many packets CML counts from R3 and from R1. It waits at most 60 s for a first packet and never refuses.

Why. On 2026-12-22 the transcripts of a refused start had to be copied out of `/tmp` by hand, and two questions were still open: whether a right enable password is accepted right after a refused one, and what a start sooner than 46 s after a refusal meets. The stuck NX-OS R3 of 2026-11-21 had sent no packet on its link, and nothing in the run looked at that.

What the review changed (commits `c8c0afe`, `bae79b1`, `601e3e7`).

- `keep_transcripts.py` closes the kept part of an extract at any service marker. Unicon 26.8 writes that line with a via, with an alias, with both, or with neither, and the tool knew the first form only. The lab's transcripts hold that form only, so no real extract was affected.
- Unicon's report of an `expect` that timed out is read as Unicon's own. Its `Command sent` and `Got` read `<hidden>`.
- ssh's own prompt is shown whole when it follows a prompt that was left open, which is how `enable-retry`'s one transcript reads.
- A test runs the start below, with `enable-retry` named last, on the stand-in lab.

How it was checked. Both suites pass on `601e3e7`: 2831 passed and 256 skipped on Windows, 3087 passed in WSL. The console line and `enable-retry` ran with the real Unicon 26.8 against `tests/ios_console.py`, a stand-in console made up from what IOS documents. A whole `run-session.sh enable-retry` ran offline with the real `labctl.py`, Unicon, and exit trap, on stand-in consoles behind a made-up `ssh` in a private `/tmp`: 109 s, exit 0, three extracts kept, no login value in any output file. With a made-up answer taken it stopped, got back in, and the session exited 3. A start with a wrong enable password and then one at once with the right one printed the refusal line and then the waiting-console line for R1 and R2. `keep_transcripts.py` ran on made-up transcripts, on one that Unicon wrote behind a made-up `ssh`, and on copies of the 2026-12-22 transcripts, where it kept the six of that day's starts. The packet check ran on made-up replies and on the numbers of CML 2.7.2's own reply of 2026-11-21. Thirty-three breaks, each made in a scratch copy of the scripts, were each caught by a test.

New facts.

- On 2026-12-22 R1 and R2 refused the enable password in the start of 19:37:55 and accepted it in the start of 19:40:04, about two minutes after R1's refusal. R1's refused transcript shows three `Password:` prompts after `enable` and nothing after them, so Unicon answered twice and left the third open. That is the state `enable-retry` leaves.
- Unicon's transcript folder is fixed at `/tmp`. Only `connect(logfile=)` moves a transcript.
- One device object writes all its connects into one transcript, so a reader must look only at what a connect added.
- When an `expect` times out, Unicon writes a report into the transcript: a `Timeout occurred` marker line, then plain lines ` Target:`, ` Command sent:`, ` Pattern:`, ` Got:`. `Command sent` is the last text it sent. A connect and the enable service that time out write no such report, and their error text did not hold the password (measured with a console that goes silent after the password).
- A connect that fails leaves no console process behind: 0 children, and `is_connected` is False.
- On the stand-in, an `expect` that timed out raised `SubCommandFailure`, not `TimeoutError`.
- Unicon's mock devices leave transcripts named like the lab's in the same folder, so a name and a time do not tell which are a session's. The extracts take only consoles that Unicon spawned with ssh to an address a testbed names. A transcript that something else wrote through ssh to a lab address during the session cannot be told apart.
- `output/lab/raw-unicon-20261222` in the lab clone holds 18 files, and only six are that day's starts'. Nothing was removed from it.

Tried and dropped.

- A refusal in `add-r3` when R3 has sent no packet. Which of CML's two names counts R3's packets rests on one sample, and a wrong refusal would cost the session.
- Waiting for R3's name alone. If the reading is the wrong way round, that waits the whole minute beside a count that shows packets. Either name now ends the wait.
- Checking an extract together with its header. A password that is a word of the header would then stop every session from keeping anything.

Still open until a session runs them.

- What a real console does at a third password prompt that was left open, and which error a connect that meets it raises.
- Whether the right password is accepted right after a refusal, and what a retry sooner than 46 s meets.
- Whether CML's console server accepts a reconnect with no wait after a disconnect.
- How soon a new packet shows in CML's statistics, and which way `readpackets` points.
- The exit trap on a real session.

One start for all of it, with the lab clone on the new `main` first, about 16 minutes:

    bash scripts/lab/run-session.sh probe second-platform:cat8000v remove-r3 enable-retry

Then read the lines of `enable-retry`, the packet line of `add-r3`, and the session's last lines, which say how many transcripts were kept and left out. If that count is not what the session did, copy `/tmp/R*-cli-*.log` aside before WSL restarts. A `<hidden>` alone on a line can be a console message the filter does not know; the transcript in `/tmp` still has it.

Paradigm: FP for `scripts/lab`, with calculations apart from the actions.

### PR #49, a second router brand, Nokia SR Linux

Since then: PR #51 added the admin state and the capture times, PR #55 the two reasons, and PR #59 published
the first recorded run.

`ncv snapshot --srlinux devices.yaml` now reads a Nokia SR Linux lab. It writes the same five section files as `--testbed`, so the rules and the report did not change. The point is to show that the rules are not tied to Cisco. It needs no pyATS and no new dependency.

**What it does.** `src/ncv/srlinux.py` asks each router six questions over HTTPS JSON-RPC: version, OSPF, BGP, routes, interfaces, and the running configuration. All six are in one table, and a test fails if anything else goes over the wire. It needs `--i-am-in-a-lab`. The login comes from `NCV_SRL_USER` and `NCV_SRL_PASS` only. The certificate and the host name are always checked, with no option to skip that. One failed question fails the capture, and nothing is published. `docs/LIVE.md` has the field table and what is left out.

**The lab.** `scripts/lab/srlinux` holds two SR Linux 26.7.2 containers with OSPF and BGP, a run script, an intent, and a prediction: 13 findings and 3 notes. containerlab runs from its own image, so nothing is installed in WSL. Both images are pinned by tag and digest.

**The sanitizer** (its own commit) now removes hashes marked with a word, such as `$aes1$`, and the body of PEM blocks. A PEM block with no end refuses the copy. Every published configuration still comes out unchanged.

**How it was checked.** The whole script was rehearsed three times on 2026-12-22, on live containers. The first rehearsal gave the 13 predicted findings and then exited 3: after the port was enabled again, srl2 counted one received packet with an error, and the intent allowed none. The port was then disabled and enabled ten more times, and neither router counted another. The intent now allows up to 10 such packets and still no CRC error, and a test holds both limits against the saved answer. The second rehearsal exited 0. The third ran on commit fcc2e55, after the review put the branch on top of the newer `main` and added the notes: 0 findings, then 13 findings and 3 notes as predicted, then 0, exit 0 in 160 s, lowest free memory 2279 MB, nothing left behind. After it only docs and comments changed. That is one stray packet in 15 such port changes, counting the two rehearsals of the draft, and its cause is not known. In all three rehearsals each router gave the same time for its last configuration change before and after every capture. 29 faults planted in scratch copies were all caught (22 by the builder, 7 by the review). The real TLS test ran in WSL, and on Windows with OpenSSL 4.0.1. Both suites pass on 51f9d26: Windows 3555 passed and 298 skipped, WSL 3853 passed.

**What the review changed.** It rebased the branch onto `main` 5855173, so the builder's commits are now fea8647 and 9bb1c95, and it added four commits. 46fddfc fixes the sanitizer's count for a line that holds one whole PEM block and the start of another. 36f2fb0 adds the three notes to `expect-srlinux.txt`: `NOTE srl1 config +1 -0`, `NOTE srl1 status ethernet-1/1.0 up down`, and `NOTE srl2 status ethernet-1/1.0 up down`. 969fdb3 says in the docs what an SR Linux capture does not store yet. 51f9d26 records the third rehearsal and words "no recorded run" so `sweep.sh` finds it.

**No run is recorded.** The answers in `tests/data/srlinux-26.7.2` are development data from the first rehearsal, and `SOURCE.md` says so.

**Also fixed.** `ncv snapshot --testbed ""` gives an error message. It used to end in a traceback.

**What stays open.**

- The recorded run, from merged `main`, with the intent and the expect file as merged. Set the login with the two `read` lines in `scripts/lab/srlinux/README.md`. Hold both suite slots (`~/ncv-wt/lock` and `~/ncv-wt/lock2`) or run when no suite is running: the two routers take about 4000 MB. Publish under `fixtures/srlinux-<day>/`, not `fixtures/lab-<day>/`, after reading the sanitized copy line by line. containerlab puts the public SSH keys of the home folder into the router's configuration, and a key can end in a user and PC name. Run from its image it found none in the three rehearsals.
- A recorded run makes these sentences false, and `scripts/lab/sweep.sh` finds each by "no recorded run": the SR Linux bullet in `README.md`, "SR Linux has no recorded run" in `docs/LIVE.md`, the bullet in "What not to say" in `docs/EXPLAIN.md`, "no recorded run yet" in `scripts/lab/README.md`, "This lab has no recorded run yet" in `scripts/lab/srlinux/README.md`, and the header of `expect-srlinux.txt`. Three more in `docs/EXPLAIN.md` and the README stop being true too: that the report's interface note never listed an interface in a lab session, that `V_OPER` gave one finding in one live run, and that every interface that went down was one an operator shut (srl2's port goes down because the far end was shut).
- Before the recorded run, in a small PR of its own: map SR Linux's `admin-state` to `enabled`, and write the capture times into `SOURCE.json`, as `main` does for `--testbed`. This branch does neither. The test data already holds `admin-state` and `oper-down-reason` for every port. Read the `V_OPER` wording first: "administratively down or deleted" is what Genie's IOS parser folds together, not SR Linux. When that lands, two sentences become false: "A `--srlinux` capture does not have it yet either" in `README.md`, and the first bullet under "What it leaves out" in `docs/LIVE.md`.
- Not seen on a device: a static route, a second network instance with OSPF or BGP, one router id on two links, a multi-area adjacency, and a login that can only read. A checkout under `/mnt/c` was not tried either.

Paradigm: FP. The mapping is calculations over data, and the HTTPS call, the files, and the environment are actions at the edge (FP-01, FP-02, FP-03, FP-11).

### PR #50, the top of the README

Since then: PR #59 published a run of a second lab and rewrote the sentences on how many labs there are.

Bryan approved three items for a reader with a minute or two: an animated demo at the top of the README, a short plain summary above the long text, and one page on the run whose ten predicted findings all matched. They are (a), (b), and (g) of list 1 in step 14. No lab was used. Nothing under `src/` changed, and there is no new dependency. The branch is PR #50's branch, two commits, `7bc9f18` (the change) and `515574f` (the review's fixes), on `main` at `51f9d26`.

The SR Linux change merged first, so the branch was rebased onto it. `README.md` conflicted in two places, and nothing else did. At the top, this side was taken: the three bullets are gone, and what the "Live (optional)" bullet said of SR Linux stays in SR Linux's own sentence under "Optional live path and limitations". Under "Tests use synthetic data ...", SR Linux's three lines on its tests were kept, and the sentence that counted the runs day by day was dropped. The animation's bytes did not change. The summary says nothing of SR Linux, because it has no recorded run.

What changed.

- `docs/artifacts/demo-animation.svg` is the README's first picture. `scripts/render_artifacts.py` runs the offline demo's two commands, each as a process of its own in an empty folder with copies of the inputs. It draws what they printed, their exit codes, and the findings of the first one's `report.json`. The typing, the pauses, and the headings are staged. The picture says so, and so does `docs/artifacts/SOURCE.md` under "The animation".
- Nothing leaves the picture once it is there, so its last frame holds all of it. One loop lasts 40 seconds, and the full picture stands for the last 20. A reader who asks for reduced motion gets that last frame, still.
- "In one minute" in the README says what ncv is, why it is useful, what is proven, and what it is not. Every limit the old top gave is still in the README. The six links to the recorded days moved to the live-lab section, and the sentence that counted the runs day by day is gone, because the table lists them by date.
- `docs/PREDICTED-RUN.md` tells the 2026-12-20 run to a reader who is not a network engineer. It says the run was not a blind test: nine of the ten findings had come back the evening before, and a replay had shown the tenth. Its first command reads the repository's history, and the page says so.
- `docs/EXPLAIN.md` gained two things not to say: that the animation is a screen recording, and that the ten findings were a blind prediction.

What a later run must update, and the test that says so.

- The run count in the summary, and the sentence on the eight runs whose findings were merged before they ran: `test_the_readme_and_explain_count_runs_configs_and_r3s_as_the_fixtures_hold_them`. The eight-run sentence names a closed range of days, so a new run leaves it true. The test also reads each of those days' `SOURCE.md` for the prediction having been merged first. Since the review it also fails when the README counts its runs in a third place. The README counts them twice, in the summary and at the start of the live-lab section, and each is held.
- `README_SENTENCES` in `tests/test_artifacts.py` holds what the README says of every run at once. It has five entries: "Each run made one change ...", "The live evidence comes from one simulated lab ...", "every lab run, with its report" in the summary's list, the lab chart's alternative text, and "Still one simulated lab ...". Its test reads every `SOURCE.json` under `fixtures/`, whatever the folder is called, and replays every run. The reviewed plan did not have this test.
- The first recorded SR Linux run, under `fixtures/srlinux-<day>/`, fails that test on purpose. `scripts/lab/srlinux/README.md`, "Publishing a run", now says so. "The live evidence comes from one simulated lab" is then false and must be rewritten, and the test must be given the new run by hand. That each run made one change, and that all runs come from one lab, are facts a person rereads. The test only stops until that is done.

How it was checked. The builder's new tests failed before the code and docs were written. The suites pass on `515574f` with 3570 passed and 298 skipped on Windows, and 3868 passed in WSL, 15 tests more than `main`. The picture came out byte for byte the same on Windows (Python 3.11) and in WSL (3.12), and before the last rebase in a build under Python 3.10 (SHA-256 starts `3d0576102deb7f36`). One thing was broken at a time in scratch copies, 37 breaks in all, and each was caught. The review planted eight of them. Six passed the builder's tests and fail now: an error line from a demo command, an answer shown before its command was typed out, typing that starts late, a third count of the runs, and a reworded "every lab run" in two places. The animation was watched in Chromium at README width, on a light and a dark page, with the headers GitHub sends for an SVG, moving and with reduced motion. The added lines hold no login value.

Tried and dropped. A GIF of the same animation was 50 KB against 12 KB, needed a font and an encoder, could not have the same bytes on every platform, and always moves. SMIL, SVG's own animation, cannot read a reader's reduced-motion setting, so the file uses CSS. A cover that slid to the right to show the typing stuck out of the terminal box, so it shrinks instead.

Three traps. Playwright's `reducedMotion` option does not reach an SVG inside an `<img>`: it shows the moving picture, which looks like a failure and is not one. Start Chromium with `--force-prefers-reduced-motion`. A copy made with `git archive` on this Windows clone gets CR LF endings and fails eight tests of `tests/test_live_unicon.py` in WSL for that reason alone. Use `git -c core.autocrlf=false archive`, or a clone. And a screenshot taken a set time after the page was asked for can be 2 seconds behind the loop on a busy PC. To see an exact moment, open the SVG as a page of its own and set every animation's `currentTime` through the debugger, as `exact.cjs` in the review's scratch folder does.

What stays open.

- Nobody has seen the animation on GitHub's own page yet. That it plays there is inferred from GitHub's headers. After the push, open the branch's README in light and dark and watch one loop.
- It was not tried in Firefox or Safari. A viewer that runs no CSS shows the full last frame.
- On a phone the picture's text is about 5 px high. A tap opens it, and the alternative text and the "Offline demo" section carry the same content. The loop has no pause button.
- `test_the_predicted_run_page_dates_each_commit_as_git_does` skips on CI, whose clone is shallow. It ran on Windows and in WSL.

### PR #51, SR Linux admin state and capture times

Since then: PR #55 added the two reasons to the prediction, and the recorded run showed both endings
(PR #59).

An SR Linux capture now holds the two facts a `--testbed` capture has held since PR #45. They went in before the first recorded SR Linux run, because the collector is fixed once a run is recorded. The branch is PR #51's branch at `0342744`, three commits on `51f9d26`. The third is the review's and changes one test only.

**The admin state.** SR Linux's `admin-state` is stored as `enabled` beside `oper_status`, for each port and each subinterface. `disable` is `false` and `enable` is `true`. On the saved development answers, srl1's port that the change disabled reads `false`, and srl2's port, which only lost its link, reads `true`. So the two `V_OPER` reasons of that comparison end differently: "marks it administratively down or deleted" on srl1 and "does not mark it administratively down" on srl2.

A subinterface is the exception. It keeps `enable` when its port is disabled. It then answers `enable`, `down`, `port-down`, which is exactly what the far end's subinterface answers after a lost link. `true` would make an interface that an operator's change took down look like one that lost its link, and `false` would claim a mark SR Linux did not give. So a subinterface that reads `enable` under a port that does not is `null`, and a `V_OPER` reason for it leaves the admin state out. A subinterface that is disabled itself is `false`. This was checked on two live containers with the routers' own CLI, in all four combinations of port and subinterface.

A record with no `admin-state` gives `null`. A word other than the two fails the capture, since Nokia's model has only these two. Neither was seen. `false` on a port does not prove that somebody shut it: a port the configuration does not name reads `disable` too. `docs/LIVE.md` says all of this under "What each field means".

**The wording.** The `false` ending was reread, as PR #45's notes asked. "Deleted" is a state of IOS and IOS XE only. The words stay the same for every collector, as decided, and `policy.py` did not change. The README and `docs/LIVE.md` say where "deleted" comes from. The item "By its plan, the SR Linux branch's collector writes neither fact" under PR #45 is done.

**The capture times.** `SOURCE.json` ends with `captured`, in the same shape as a `--testbed` capture's. `start` is read just before a router's first question and `end` when its configuration is back. The two functions behind it, `utc_now` and `capture_times`, moved from `live.py` to `snapshot.py`, so nothing is written twice and neither collector loads the other. What `live.py` writes did not change, and `tests/test_live.py` passes untouched.

**How it was checked.** Both suites pass on `0342744`: 3586 passed and 298 skipped on Windows, 3884 passed in WSL with Genie and Unicon. That is 31 tests more than before: 26 in `tests/test_srlinux.py`, 2 in `tests/test_srlinux_lab.py`, 2 in `tests/test_cli.py`, and 1 in `tests/test_lab_scripts.py`. Five older tests that compare whole records or the whole `SOURCE.json` now expect the new fields. Merged with `main` at `515574f` in a scratch clone, the Windows suite passes with 3601. The added lines hold no login value.

Faults were planted in copies of the source, never in the real files. The builder planted twenty. Nineteen failed a test. The other, a clock with no time zone, gives the same output and is no fault. The review planted fourteen more, and each failed a test. A fifteenth passed: one more key written into the record of a port that is enabled and down. One of the five older tests had stopped comparing whole records and read three fields only. The third commit makes it compare both whole records again, each with its own admin state, and the same copy now fails it.

**What the review read again.** The two quoted descriptions of `admin-state` and its two-word type, in the model of the pinned image, with no network and no lab started. The description of the port's leaf goes on with a sentence about optical transceivers, and the docs quote its first sentence. The model's default is `enable`, and a port the configuration does not name still answers `disable`, so the docs rest that on the answers. The rehearsal's captures and log, with `check_rehearsal.py`: no bad line. The two `WHY` lines that PR #55 added since, on the rehearsal's report. The merges with `main`, PR #53's branch, and PR #52's branch.

**The rehearsal.** The whole lab script ran once more on live containers, on 2026-12-22 at 22:21, with commit `7b339e8`. It was one try, with stamp `rehearsal4`. It exited 0 in 125 s: 0 findings, then the 13 predicted findings and the 3 predicted notes, then 0. The two reasons ended as predicted, and all three stages held `captured` for both routers. Each router gave the same time for its last configuration change before and after every capture. Both ports counted 0 for `in_errors` and `crc` in all three stages. All 61 ports and all 4 subinterfaces of both routers gave an `admin-state` each time. Nothing was left behind. This is development and not a recorded run, and the docs say so. They now count four rehearsals of the script and one stray error packet in 16 port changes. No code changed after `7b339e8`, so the rehearsal stands for the head's collector. The captures are in the WSL clone's ignored folder and nothing from them was published.

**Tried and dropped.** The saved answers in `tests/data/srlinux-26.7.2` were not refreshed, because no request changed and they already hold both words. `oper-down-reason` is not read, since the task was the admin state. It stays in the raw answer, and the docs name it. The rule for a subinterface was not carried up to a port under a disabled LAG or line card, because no device showed one.

**Open.**

- Not seen on a device: an answer with no `admin-state`, a third word, a LAG, a breakout port, and a disabled line card.

Paradigm: FP. `_enabled`, `_interface`, and `capture_times` are calculations over data. The clock is an action passed in at the edge (FP-01, FP-02, FP-03, FP-11).

### PR #52, the runs for the next lab session

Since then: Bryan ran the command on 2026-12-22, from 23:07 to 23:34 PT, a day earlier than planned. All
eight steps exited 0, everything came as predicted, and it took 26 minutes (PR #58).

Three new lab runs, their predictions, and the one command that runs them. Nothing here has run on a device. The reservation ends on 2026-12-24 at 19:11 PT. There are five commits: one for each run, so that an earlier one can merge without a later one, one for the session, and one with the review's fixes, which touches all parts. The branch sits on PR #47's branch (1f2c613), so that one merges first.

The command, from the WSL lab clone on merged `main`, with the VPN up:

    bash scripts/lab/run-session.sh probe admin-state second-platform:cat8000v r3-ssh link-stop remove-r3 reset enable-retry

About 29 minutes when everything goes as predicted; plan 40. By step: the login and enable checks 0.6, `probe` 0.8, `admin-state` 6 (estimate), `second-platform:cat8000v` 11.5 and up to 1 more, `r3-ssh` 1.5 (estimate), `link-stop` 6 (estimate), `remove-r3` 0.1, `reset` 0.6, `enable-retry` 2 (estimate, at most 4). When time is short, leave `link-stop` out: about 23 minutes. The shortest useful start is `probe admin-state enable-retry`, about 10 minutes and no R3. Cleanup alone is `remove-r3 reset enable-retry`, about 4 minutes. `scripts/lab/README.md`, "The next session", gives why the order is this one and which lines of which log to read first. The lab should hold no R3 at the start: `add-r3` gives an R3 it finds no management link, and `r3-ssh` would then stop at its first step. The topology saved on 2026-12-22 holds none. If one is there, name `remove-r3` right after `probe`.

**`admin-state`.** R1 gets a GRE tunnel, Tunnel100, from its Ethernet0/0 to 1.1.1.2, and the run then shuts R1 Ethernet0/1 and nothing else. Ethernet0/1's connected route is the tunnel's only route to its destination. So one capture should hold an interface the operator shut and a tunnel nobody shut, both down. The tunnel is a GRE tunnel that lost its route to its destination and not a failed link: R2 has no end for it and no packet crosses it. `labctl.py` gains `setup-tunnel`, `wait-tunnel-up`, and `wait-tunnel-down`, and `reset` removes Tunnel100. The run ends with a reset of its own.

**`WHY` lines.** Those two findings differ only in how the reason ends, and `check_findings.py` compared the policy, the device, and the path. An expect file can now hold `WHY <policy> <device> <path> <reason>`, word for word, for a finding the same file predicts. A file with none gives the output it gave before. Only `expect-admin-state.txt` has any. The second-platform files must not get them while their published captures hold no `enabled`. A run's verdict lines and the session table's row for exit 3 now name reasons too.

**`r3-ssh`.** `cml_lab.py add-r3 cat8000v` now adds a management interface in vrf NCV-MGMT, 10.10.20.190, and last an SSH host key to R3's day-0 configuration. It links that interface to the lowest free port of the lab's management switch. It pings the address first. Whatever goes wrong with that link is said in one line and never stops `add-r3`. IOSv's and NX-OS's configurations are unchanged. `run-r3-ssh.sh` captures R3 through the console server and then over SSH, and its result is `compare_captures.py`'s exit. The two testbeds, `testbeds/r3-console.yaml` and `testbeds/r3-ssh.yaml`, are committed and need no copy. Exit 4 is a result: port 22 is closed, with one line for a refusal (the key line did not take) and one for no answer (R3 is not up, or its address, its link, or the route back did not take).

**`link-stop`, optional.** CML stops the R1-R3 link and no router gets a command. Cisco's CML 2.7 page on IOL nodes says that a stopped link does not take the interface down, so eight adjacency and route findings are predicted and no interface that is down. That page speaks for R1's end only. The header of `expect-link-stop.txt` names the two other outcomes with the exact lines each would give. Either one exits 3 and is a result. Once the stop has been asked for, every way out starts the link again, Ctrl-C included.

**What the plan had wrong or left out.**

- The plan's `r3-ssh` would have typed R3's password at whatever machine holds 10.10.20.190 when `add-r3` had found the address taken. It now asks CML first, with the new read-only `cml_lab.py r3-management`, whether R3 has its management link, and stops with exit 1 when it has not. A machine that answers no ping would still be missed. CML shows the link of an R3 that never booted too, so the no-answer line still names an R3 that is not up.
- `stop-r3-link` and `start-r3-link` read the link's state for up to 15 s, not once, since CML's own client waits after both calls.
- The session's estimates were counted again from the recorded logs: `admin-state` 6 minutes and not 5.5, `r3-ssh` 1.5 and not 2, `link-stop` 6 and not 5.
- The session's hint to go on said that the next run's reset clears what a stopped run left. Two runs now have no reset, so it says that the next `labctl.py reset` does.
- The review found five small things and fixed them in the last commit: verdict lines that left reasons out, the no-answer line's missing cause, the two shorter starts with no test, the README's silence on an R3 left in the lab, and a testbed comment that said the enable credential would help a login that lands in user mode. R3's day-0 configuration sets no enable password, so it would not.

**How it was checked.** Tests were written first. `admin-state` is rehearsed on the published 2026-09-12 captures with a made-up tunnel, `link-stop` on captures built from the 2026-12-20 ones in all three outcomes, and `r3-ssh` with one published capture standing in for both paths (`tests/built_captures.py`, `tests/test_next_runs.py`). `tests/test_lab_lib.py` reads the session's command out of the README and runs it with only the lab replaced: one start, each login typed once, every call in order. It does the same for the command without `link-stop`, the shortest start, and the cleanup. Two more cases have R3 never come up, with and without its management link, and the last three names still run. Another runs `admin-state` on a capture whose tunnel reads shut: exit 3, both reasons in the log. Genie's parser was given made-up tunnel text, and Unicon 26.8 connected through both R3 testbeds behind a made-up `ssh`. Each of the first three commits passes the whole suite alone. The builder broke sixteen copies of the scripts and the review twenty-five more, one change each, and a test caught every one. `management_port` gives `unmanaged-switch-0 port9` on the topology the probe saved on 2026-12-22. The added lines hold no login value. Suites on the head, 1ce6307: Windows 3507 passed and 336 skipped, WSL 3843 passed.

**Tried and dropped.** Turning SSH on at R1 and R2: a key is not in a running config, so `reset` could not see it. A stopped CML link, a stopped R3, or a shut far end as the second case of `admin-state`: each should leave, or has left, the interface up.

**Open until the session.** Whether R1's image takes the tunnel lines and what `show interfaces` prints for a tunnel that is down. Whether IOS XE 17.15.1 takes the key line from the day-0 configuration. The chance is put at about four in five, on documents (vrnetlab's C8000V and a published CML bootstrap for 17.7) and a stand-in, not on a test on a device. Whether .190 is free and routed. What a stopped CML link does to a Catalyst 8000V's port, and that CML calls the state `STOPPED`. The sentences that say a run has not run are held to `sweep.sh` by tests, so publishing step 11 finds them. Do not run the test suite in WSL while the session runs: it writes transcripts named like the lab's into `/tmp`. The always-on sandbox run is not part of this.

Paradigm: FP. The new decisions are calculations; connecting, HTTP, ping, and waiting stay in the commands and the shell.

### PR #53, the return Unicon presses before the guard sees a prompt

Since then: a session of 2026-12-22, from 23:49 PT, was the first on real routers with this change. Six
connects to healthy consoles took 3.0 to 3.3 s. No router was at a guarded prompt (PR #58).

On 2026-12-22, while WSL was very busy, 3 to 12 tests of the connect guard failed in a run. Each refusal was right, but a return had been typed at the mock device.

That return is the known limit. Unicon 26.8 waits for a console's first output for `TRANSITION_WAIT` (2 seconds) plus a fifth of `connection_timeout`, which is 14 seconds in those tests, and then presses return. A mock device that starts later gets the return before it has shown its prompt. With every mock device started 16 seconds late on a quiet PC, 13 of a sample of 16 tests failed that way.

The deliberate delays also showed a case the guard did miss. After a console server's `Escape character is` line Unicon waits for the output to go quiet, then presses return up to seven times, and it does not ask the guard. On a stand-in console a ROMMON prompt shown 1.1 to 1.5 seconds after that line got one return, and an NX-OS POAP question at the end of six seconds of boot output got seven. CML's console server prints that line on every connect. Unicon's mock devices do not, so this is not what failed on the busy PC.

What changed:

- `connect_for_capture` adds the guard's patterns for the device's `os` to the Unicon setting `ESCAPE_CHAR_PROMPT_PATTERN`, which names the output at which Unicon presses no return at that step. Unicon's own value, or the testbed's, is kept and comes first. The guard then refuses the prompt with nothing typed. A testbed value the guard's patterns cannot follow, one under the flag `(?x)`, stays as it is: with the rows behind it, it was no pattern any more and Unicon would have raised.
- The testbeds in `tests/test_live_unicon.py` make Unicon wait five minutes for a first output. The tests still ask for not one byte typed.
- `docs/LIVE.md`, "What the guard does not stop", gives each return Unicon can press before a prompt is on the screen, with the measured times. It had said "somewhere between 10 and 25 seconds", and that nothing is sent when the prompt is already on the screen, which was not always true.

How it was checked, all offline:

- The end-to-end test of the held return does not depend on timing. It wraps Unicon's wait at that step: the console shows its prompt once Unicon is there, and Unicon looks with the prompt on the screen. It fails on a copy of `live.py` without the setting, with one return typed after the prompt was shown, and passes now, also with the console 0 to 6 seconds late on purpose. The builder's first form printed the prompt 1.2 seconds after the escape line. With the fix in place, a script 0.36 to 0.38 seconds late failed it with that same return, so it was rewritten in review.
- Another test runs Unicon's own step at every example output the guard refuses.
- With the mock devices 16 seconds late, the same 16 tests pass. With four rows taken out of a copy of the guard, their four tests still fail.
- A healthy stand-in behind CML's three lines got the same keys in the same time with the old and the new code, on `iosxe`, `nxos` and `ios`. Three rows hold a healthy console that is silent until a return, behind those lines, with prompt recovery off; one is on `iosxe`. On a copy that held every return they fail. With prompt recovery on, two of them had passed on that copy after a minute, because prompt recovery's return stood in. A test that needs no Unicon holds that the pattern finds nothing in a console server's lines alone, with blank lines, a syslog line, or a healthy prompt below.
- Both suites pass, also on the branch merged into `main` at `ae886dd` (4146 tests in WSL). The added lines hold no login value.

Tried and dropped:

- Refusing a silent console instead. In all 29 console extracts of 2026-12-19 the router showed one prompt after the escape line and Unicon went on about 3.0 seconds after it started `ssh`. A stand-in that prints nothing until a return behaves the same way, so R1, R2 and R3 were most likely silent until Unicon's return. The extracts do not show the return itself. Refusing would have failed those captures.
- Waiting longer before the return. An idle router prints nothing however long ncv waits.
- Allowing one return in the mock tests. At `Enable the SNMP port?` a broken guard types exactly that.

What stays open:

- A device that sits quietly at a guarded prompt behind the CML console server still gets one return before ncv refuses it. At a question with a default in brackets, that takes the default, as the question reads.
- When Unicon reads CML's `Connected to CML terminalserver.` line before the escape line has arrived, it presses return at once. The setting does not hold that return.
- At a ROMMON or mode prompt with a blank line below it, which the guard does not refuse, the return is now held. The connect waits for `connection_timeout`. Then, with prompt recovery on, it gets one return and the refusal; with it off, Unicon's own `failed to connect` and no keystroke. Before, it got a return and the refusal in about 3 seconds. Measured again in review at a timeout of 20: 20.2 to 20.9 seconds, against 2.8 to 3.6 before.
- A mock device that stays alive and prints nothing now holds its test for about seven minutes, and no runner has a timeout. One that exits still fails at once.
- The two rows of a console that has printed nothing at all keep prompt recovery on, because the tap drops a return typed before it has started. They would also pass if Unicon's first return never came.

For the next lab session: this change has met no real device. In the transcripts the session makes anyway, R1, R2 and R3 should still connect in about 3 seconds with one prompt after the escape line. A testbed cannot switch the setting off, and a PR here lands as one commit, so there is no commit to revert for the connect change alone. To switch it off, change one line of `connect_for_capture` in `src/ncv/live.py`: `unicons_held_return = _unicons_held_return()` becomes `unicons_held_return = None`. A copy with that line connected healthy stand-ins with the same keys in the same time. The tests of the setting then fail, as they should: five in `tests/test_live.py`, and in `tests/test_live_unicon.py` the two end-to-end rows and the three rows of Unicon's own step.

Keep: the return itself, since the real consoles most likely needed it; `TRANSITION_WAIT` high and "nothing typed" in the mock tests; prompt recovery off in the rows behind a console server's lines, so that no later return can stand in; and no inline flag at the start of a guard row and no numbered back-reference in one, since each row is also a part of the longer pattern.

### PR #55, the two status reasons of the SR Linux run

Since then: the recorded run gave both reasons word for word (PR #59).

**What changed.** `scripts/lab/srlinux/expect-srlinux.txt` now predicts the reasons of its two `V_OPER` findings word for word, in two `WHY` lines. The run disables srl1's port `ethernet-1/1`, so that reason ends "the post snapshot marks it administratively down or deleted". srl2's port only loses its link, so that reason ends "the post snapshot does not mark it administratively down". The lab's README and the header of `run-srlinux.sh` say that the run checks the reasons too. No command in the script changed. In `scripts/lab/README.md`, the sentence that only the admin-state file holds `WHY` lines now says "of the files here", and the next sentence names `NOTE` lines where it said "them".

**Why.** Before this, the script compared findings by rule, router, and path only. A run whose two endings were swapped would have exited 0. The prediction may be corrected before a recorded run and never after one, so the lines had to come first.

**Where the words come from.** They were not typed. A replay of the answers in `tests/data/srlinux-26.7.2` through `ncv diff` gave both lines, and the review's own replay gave the same two. Those answers are development data. The change report of the fourth rehearsal (`srlinux-rehearsal4-change/report.json`, in the WSL clone of the srl-state branch) holds the same two reasons, but the lines were added after it, so no rehearsal was checked against them. The expect file and the README say so.

**How it was checked.** `tests/test_srlinux_lab.py` holds the file's `WHY` lines to the reasons the replay gives. It also wants `2 reasons, word for word as predicted` from the checker and from the whole script, which runs under bash with a stand-in `docker`. `check_inputs.py` accepts the intent and the new file. The review added two tests, 29 in that file now. One runs the whole script from a copy whose expect file has the two endings swapped: exit 3, two `missing: WHY` and two `unexpected: WHY` lines in the output and the log, and the lab still destroyed. No test of this script ended with exit 3 before, and a scratch copy of the script that ends with `exit 0` in place of `lab_finish` fails only this test. The other holds the sentence in `scripts/lab/README.md` to the files. In scratch runs, a file without `WHY` lines exits 0 and reads no reason, one differing reason gives one pair of lines and exit 3, and a `WHY` line for a router the file does not predict, and one that starts with `why`, are each refused with exit 2 before `docker` is called. Both suites pass on the committed head, 75772a8: 3729 passed and 357 skipped on Windows, 4086 passed in WSL.

**Tried and dropped.** Nothing. The builder had left the swapped-endings run of the whole script out of the tests, because `tests/test_check_findings.py` has that case for the checker. The review added it, because nothing held this script to exit 3.

**Open.** The SR Linux lab has no recorded run. The first one should be made from merged `main` with this file as merged. If it ends a reason another way it exits 3: record that, and do not change the file afterwards. The README of the lab still says "No recorded run has shown either ending yet.", and `NOT_YET_CAPTURED` in `tests/test_lab_scripts.py` holds that sentence. It speaks of every recorded run, so publishing the admin-state run makes it false too, not only an SR Linux run. Two lines may conflict with the publish branch: that sentence's line in `scripts/lab/srlinux/README.md`, whose end this branch changed, and the expect-file row of the table in `scripts/lab/README.md`. In both, keep this branch's words about `WHY` lines and take the other branch's edits around them.

Paradigm: FP. No code unit changed: the prediction is data, and check_findings.py reads it as it is.

### PR #57, an always-on sandbox, prepared

Since then: the run was made on 2026-12-23 on Cisco's always-on Catalyst 9000v, on IOS XE, and its two
captures are published (PR #61). It has not run on NX-OS.

This prepares item (f) of step 14: evidence from one of Cisco's always-on DevNet sandboxes, NX-OS
above all, over SSH. The always-on run has not run, and no sandbox was contacted. Six commits on
`d63192f`, `4b0234f` to `b7657ef`.

**The run.** `scripts/lab/run-always-on.sh nxos|iosxe` asks for the sandbox's address, SSH port,
user name, and password, checks the port, and reads the device in three SSH sessions. An always-on
sandbox is shared, so nothing is configured, there is no reset, and nothing is predicted. It
captures `first`, writes an intent from that capture, checks the capture against it (must exit 0),
waits 120 s (`NCV_GAP`), captures `second`, and compares. What differs between the two is recorded
and never changes the run's exit, since anyone can have changed the device in between. Exit 0 is a
run that got to the end, 1 one that stopped early, 2 one that could not start, and 4 a port that did
not answer. `run-session.sh` has no name for it, and two tests in `tests/test_lab_scripts.py` except
it by name.

**Two new tools.** `raw_learn.py` runs before the first capture, because a failed `ncv snapshot`
keeps nothing. It keeps every command Genie sent with its raw answer, masked, in the gitignored
output folder, and names the features ncv can capture. It wraps `device.cli.execute`: a wrapper on
a connected device's own `execute` records nothing and raises nothing. When a login value is still
in the masked text it writes nothing at all. `intent_from_snapshot.py` writes "stay as this capture
is". It gave no finding against its own capture on the ten runs published then, and findings against
the post capture in seven. The other three lost a neighbor in the flat shape older captures have,
which gets no rule.

**Checks of its own.** The script does for itself what `lab_init` does for the CML runs, since
`lab_init` wants the VPN and the CML logins. The host, the port, and the user name are refused with
exit 2 before any of them is used. The user name check was not in the plan: Unicon 26.8 splits its
ssh command at spaces, so a user name with one gives ssh another argument (measured in the build and
again in review). A testbed left in `NCV_TESTBED` that is not a copy of this run's own is refused
too. The exit trap gives `keep_transcripts.py` no testbed, because the testbeds here name the CML
lab's addresses and would leave out every session with a sandbox.

**The sanitizer** has seven new rules, and a MACsec key chain's `key-octet-string` joins the rule for
`key-string`: NX-OS's `username ... sshkey`, `sshkey2`, and `ssh-cert-dn`, IOS's `key-hash`,
`ldap-server ... password`, `vtp password`, `snmp-server contact`, `ip pim hello-authentication
ah-md5`, and `ip msdp password` in its NX-OS and IOS forms. The NX-OS forms were checked against
Cisco's pages. For PIM and MSDP those were the Nexus 9000 multicast guide, the Nexus 5500 command
reference, and an API page, because the Nexus 9000 command reference was cut off before those
entries. The IOS forms rest on search summaries of Cisco's references. No capture has held one of
these lines.

**The steps.** `docs/ALWAYS-ON.md` is for a person who is not a network engineer: finding the
sandbox by the catalog's own card names, what to do when the NX-OS one cannot be started, the four
answers, how each exit reads, and that nothing is published before every line was read, since a
shared device's configuration can name other people.

**What the review changed.** The guide's steps for finding the sandbox were wrong for today's
catalog and are rewritten: it said to search for `Nexus`, and the NX-OS card does not hold that
word. Eight behaviours had no test that noticed them broken, and each has one now. The whole run is
rehearsed for IOS XE as well as NX-OS, and each rehearsal ends with the sanitized copy the guide asks
for.

**How it was checked.** Tests were written for each part. 54 broken copies, 31 in the build and 23 in
review, are each caught by at least one test now. The whole script is rehearsed with real Unicon
26.8 and Genie against a made-up `ssh` (`tests/ssh_device.py`) that answers with Genie's own sample
text for interfaces, once as an NX-OS device and once as an IOS XE one. That shows what the scripts
do and nothing about a sandbox. In a check that is not a test in the repository, the intent writer
gave 0 findings against its own snapshot on Genie's Ops sample data for NX-OS and IOS XE: OSPF, BGP,
interfaces, and routes with IPv6. Windows 3840 passed and 439 skipped, WSL 4279 passed. The added
lines hold no login value.

**What Cisco's pages said** on 2026-12-22, and again the day after: one reservation at a time over
all sandboxes, always-on ones included, and one in an error state counts too; no VPN; a login made
for each reservation; the address and port under Instructions and the login under Access Details,
both behind "Open sandbox".

**What the catalog showed** on 2026-12-23, read in a browser without signing in, with nothing
launched: 29 sandboxes, 8 of them always on. `NX-OS Always On` was under maintenance, with no date
for its return. `Catalyst 9000v Always On` (its page names IOS XE 17.15.01) and `Catalyst 8000v
Always On` (IOS XE 17.12.02) were not, and showed free places. Each of the three pages gives a
public host name and SSH port 22, and says that the login is made for each reservation, that the
device is shared, and that each user has full admin rights. The two Catalyst pages say Launch starts
the sandbox now, for six hours. No address is in the repository: Bryan reads it from the page.

Left out: an on-demand sandbox, which most often needs a VPN of its own that these steps do not
cover.

Measured and left as they are: a sandbox password that is itself pyATS markup, such as
`%ENV{HOME}`, does not reach the device as typed (2 of 15 odd passwords tried; the 13 others, with
signs, did). And a second start inside the same minute, after the first already wrote its raw
folder, stops at step 2 with `already exists`.

Open:

- The run itself. It will most likely be an IOS XE one first, since the NX-OS sandbox was under
  maintenance on 2026-12-23. NX-OS waits until its card can be started.
- Whether a sandbox's login may read the running config. The pages say each user has full admin
  rights, which makes it likely. Without it no ncv capture is possible, and the run says so at step
  2.
- `compare_captures.py` should always report a config line or two on NX-OS, since a running config
  there starts, in Cisco's samples, with comment lines that hold the time it was printed. On made-up
  captures that differ in that line alone it reported the line and exited 1, and ncv's notes listed
  no config line.
- NX-OS 10.3(2)F and later have `show running-config sanitized`, by a search summary of Cisco's
  guide. ncv does not use it.
- Routing, OSPF, and BGP have been through the rehearsals only as features the made-up device does
  not answer for.

Paradigm: FP. The two tools are calculations over data with the actions at their edges, and the
shell script holds actions only. Nothing under `src/` changed.

### PR #58, the 2026-12-22 evidence

The lab session of 2026-12-22, 23:07 to 23:34 PT, on `main` at `ae886dd`, is published in
`fixtures/lab-2026-12-22`: `admin-state`, `second-platform-cat8000v`, `link-stop`, and `r3-ssh`.
Every finding, note, and reason came as predicted, and every prediction had been merged before the
session (PR #52, and PRs #32 and #44 for the second-platform run). Nothing under `src/` changed, and
this work contacted no lab. Seven commits on `b7657ef`, `5cb87cb` to `ed29c7f`. The full record is
`fixtures/lab-2026-12-22/SOURCE.md`.

**What the evidence shows.**

- `admin-state`: one `shutdown` left two interfaces of R1 down, and the report told them apart.
  Ethernet0/1 is marked administratively down. Tunnel100, a GRE tunnel that lost its route to its
  destination, is not.
- `second-platform-cat8000v`: the ten findings of 2026-12-20 again, and the first note prediction of
  that run checked in a lab.
- `link-stop`: CML stopped the R1-R3 link, both ends still read `up`, and eight adjacency and route
  findings came.
- `r3-ssh`: ncv's first capture over SSH holds the same data as the console one taken before it.

**What it does not show.** SSH is one image at one address, from one collector, on a router our own
script configured. No capture of a Cisco router holds a failed link yet: a tunnel that lost its route
is not one, and a stopped CML link left both ends up. NX-OS still has no capture. R1 and R2 still
have SSH off.

**The count is thirteen runs, not fourteen.** The README says that each run made one change, and
`r3-ssh` made none, so it is published beside the runs and not counted. The README now gives the
definition: one planned change with a capture before it and one after it. `link-stop` took no
`restored` capture, so sentences that said "restored" of every run say twelve. In
`tests/test_artifacts.py`, `NO_RESTORED` and `ACCESS_PATHS` are the two exceptions a new capture
folder may use.

**The files.** The `admin-state` and `r3-ssh` intents moved beside the evidence, and their scripts
read them there. The second-platform intent and the three expect files were copied, since
`scripts/lab` keeps the next run's. `link-stop` has its own copy of the intent it read, because the
tests find an intent as `intent-<run>.yaml`. Three of the session's 55 masked console extracts are
published, the ones the notes rest a claim on. `enable-retry` wrote all six of its connects into one
of them.

**A refused enable password.** `enable-retry` ran on a router for the first time, on R2. Tries 0 s
and 20 s after a refusal met an open password prompt, and the next connect about 3 s later was
accepted. A try 40 s after a refusal was accepted at once. The extract shows `% Bad passwords` and
then `R2>`, and no keystroke, so the docs say that Unicon's return on opening was most likely the
third wrong answer. The line `labctl.py` prints for such a console now says to start again, and to
wait a minute only if it comes back. This is one router on one evening.

**The second start that evening**, 23:49 to 23:55 PT at `7f8dc2c`, is named in `SOURCE.md` and
`docs/LIVE.md` and not published as a run. It was the first on real routers with PR #53's change. It
began 41 minutes after the published admin-state run began. Six ncv connects to healthy consoles took
3.0 to 3.3 s, and 22 had taken 3.0 to 3.2 s in the session of 23:07 without the change. No router was
at a guarded prompt, so the held return has met no device.

**How it was checked.** The captures were sanitized three times, by the planner, the builder, and the
reviewer, with the same result. R3's config was read line by line, one each of R1's and R2's too, and
every other text by its difference from those. The added lines hold no login value. Each run's own
`report.json` and `report.md` from the collector are byte for byte the published ones. Tests replay
every comparison, hold the SSH capture equal to the console one, and hold `SOURCE.md`'s times, finding
lists, and config claims to the captures. The review read the logs against `SOURCE.md` and found every
time and number as written. Of 20 deliberate breaks in a scratch copy, 19 fail a test. The one left is
the count of 29 guarded connects, which no published file can prove. Windows 3883 passed and 439
skipped, WSL 4322 passed, and each of the seven commits passes both suites alone.

**What the review changed.** It added two tests in `tests/test_lab_evidence.py`. One holds what
`SOURCE.md` says reading the configs found: nine texts, the lines no earlier config holds, R3's lost
line, R3's stamp, and that `labctl.py` and `cml_lab.py` hold every new line. The other holds
`docs/LIVE.md`'s "9 to 33 seconds". `SOURCE.md` had set the new lines against the configs of
2026-12-20, and against those alone R1 has one more, so it now says "each router's configs published
before this session".

**Tried and dropped.** Counting fourteen runs. A hash test of the collector's own reports, since the
2026-12-20 one has to change whenever the report format does. The made-up tunnel, SSH capture, and
stopped link in `tests/built_captures.py`: the rehearsals use the recorded captures now, and only the
two outcomes of a stopped link that did not come stay made up.

**What stays open.**

- When an open password prompt ends by itself (R2's was there after 20 s and gone after 40), and what
  R1, R3, or another image does.
- Which of CML's two packet counters is whose rests on two samples, each with one end silent.
- Still unverified on a real CML: the refusal below 100 console characters, the 404 case, a log with
  no boot line, a management address that is taken, and a link that does not take the state asked
  for.
- R3's config lost one line since 2026-12-20, ` length 0` under `line vty 0 4`, and nothing explains
  it.
- The connect times come from extracts of which only three are published, and the step times from logs
  that are not published, so no test holds them.
- Between the first commit and the sixth, `docs/LIVE.md` and some lab scripts still say "has not run"
  beside the published reports.

Paradigm: FP. The change is data, calculations in the renderer and the tests, and words. No action
was added.

### PR #59, the first recorded SR Linux run

`fixtures/srlinux-2026-12-23` holds the first recorded run of the lab in `scripts/lab/srlinux`: the
three sanitized stages, the intent, the expect file, and `SOURCE.md`. The run was made on 2026-12-23
from 00:04:30 to 00:07:45 PT, on `main` at `3bf2320`. Port `ethernet-1/1` was disabled on srl1. The
change gave the 13 findings, the 3 notes, and the 2 `V_OPER` reasons merged before it, and `pre` and
`restored` were clean. The report is `docs/artifacts/srlinux-2026-12-23-post.*`, which
`scripts/render_artifacts.py` builds from a new case, `SRLINUX_RUN`. The README has a section "Nokia
SR Linux lab" with one row. Nothing under `src/` changed. Two commits on `ed29c7f`, `7fbb052` and
`a449b6f`.

**What it adds.** These are the first published captures of a router that is not Cisco's. srl2's port
lost its link because the far end was disabled, and that is the first link failure in published
evidence. It is also the first run whose own report listed an interface in its note.

**What it is not.** The prediction was not blind: two rehearsals of the script's draft and four of the
whole script had given the findings first. `SOURCE.md`, the README, and `docs/EXPLAIN.md` say so. It
is one version of one image, one topology, and one change, with both routers on one PC.

**Choices.** The sandbox count stays thirteen, and the run is not in `LAB_RUNS` or in the lab chart,
whose words are about the CML runs. The stages sit directly in the day's folder. The configs are kept
whole, 702 lines each, though 537 of them are the access lists and their policer. The recorded expect
file has a new header and then every comment as merged before the run. The run's log is not published,
because it names things of the PC it ran on. `SOURCE.md` carries its times.

**Sentences made false.** The pages that said one lab, no recorded run, or no capture of a failed link
are corrected. The last is now said of Cisco routers only. `sweep.sh` and step 11 of "Publishing a
run" have four more phrases: `one simulated lab`, `from one lab`, `not known here`, `one recorded
run`. `ONE_SRLINUX_RUN` in `tests/test_lab_scripts.py` lists the sentences the next SR Linux run makes
false.

**How it was checked.** The sanitized copy was made again by the builder and by the review of the
build. Each time it equals the one the first review read, and every line of it was read once more.
The sanitizers of `3bf2320` and `b7657ef` give the same files. With the evidence and the tests only,
17 tests failed, each on a sentence, a count, or a report that was not there yet.
`tests/test_srlinux_evidence.py` has 13 tests. They replay the run and hold the capture times, the
counts, and the finding list in `SOURCE.md` to the files. Thirteen breaks, each in a throwaway copy,
were each caught. All three reports built from the published captures have the same text as the ones
the run wrote before sanitizing. The step times, the six config stamps, and the 6111 MB were compared
with the log, and the three merge times with GitHub. The added lines hold no login value. Windows 3908
passed and 439 skipped, WSL 4347 passed.

**What the build changed in the reviewed plan.** Many tests that say "every published" read
`fixtures/lab-*` only and would have passed this run by in silence. The plan widened most of them. The
intent writer's test in `tests/test_always_on.py` was missed, and it reads this run now. The lab's
README named one test that fails on purpose at the next run. A simulated second run failed seven, so
it now says that others fail too.

**What the review of the build changed** (`a449b6f`, three test files). `tests/test_unchecked.py`
named the one SR Linux folder, so the next run of that lab would have passed the two laws of the notes
by in silence. It reads every `fixtures/srlinux-*` folder now, and
`test_the_two_laws_below_read_every_published_run` holds the runs it reads to every folder under
`fixtures/` whose `pre/` holds a `SOURCE.json`. A comment in `tests/test_policy.py` said that no
published capture holds `enabled`, which was false since the 2026-12-22 captures. The sweep's phrase
`no capture holds` does not match "no published capture holds".

**Tried and dropped.** A nested run folder under the day, because it would only repeat the day's name.
A test that holds the run's own reports by hash: `SOURCE.md` says that the texts were equal, and both
the build and its review compared them again.

**Open.**

- Not seen on a device: a static route, a second network instance with OSPF or BGP, one router id on
  two links, an OSPF adjacency across areas, a LAG, a read-only login, and another SR Linux version.
- On a Cisco router no capture holds a failed link, and no report of a sandbox run has listed an
  interface in its note.
- The step times and the 6111 MB in `SOURCE.md` come from the log, which is not published. The tests
  read two of those times, the change and the undo.
- No test holds the commits and merge times in `SOURCE.md`'s prediction table, the README's "Four
  images of three operating systems", or the sentences that say the prediction was not blind. All were
  checked by hand.
- The next SR Linux run fails seven tests on purpose,
  `test_every_srlinux_run_is_rendered_and_named_where_the_docs_speak_of_it` among them, which is
  written for one run. `tests/test_second_reading.py` and `tests/test_lab_evidence.py` name this run's
  folder and must be given the next one by hand.

Paradigm: FP. The renderer's new case and the tests are data and calculations. No code under `src/`
changed.

### PR #61, two captures of a shared Cisco switch

`fixtures/always-on-2026-12-23` holds the two captures that `scripts/lab/run-always-on.sh iosxe`
made on 2026-12-23, from 10:26:50 to 10:30:15 PT, on `main` at `b5f969d`: `first`, `second`, the
intent the script wrote from the first, and `SOURCE.md`. The device is Cisco's always-on Catalyst
9000v, a virtual switch on IOS XE 17.15 that Cisco shares with everyone. It ends step 14. Nothing
under `src/` changed.

**It is not a run.** Nobody here changed anything, and nothing was predicted. So the run counts
stay, it has no row, no report, and no block in the chart, and the README describes it beside the
runs, as it does the `r3-ssh` pair. Against `first`, both captures give no finding, and the two hold
the same data.

**What it adds.** The first Cisco switch ncv has read, the first device outside a lab this project
set up or reserved for itself, the second SSH path a capture has gone over, and IOS XE on a third
kind of image. It is one virtual switch, on one morning. It runs neither OSPF nor BGP, so the
captures hold interfaces, routes, and the running config. Its Vlan1 reads `down` with `enabled`
true: down, not shut, and with no reason given.

**NX-OS** was the first choice, and Cisco's catalog showed its card under maintenance that morning.

**What was removed.** The sanitizer replaced four lines and two certificate bodies in each config.
Two of its rules met their first real line: the key of a `tacacs server` block, and the user of the
last configuration change. Two addresses inside Cisco's own network, the TACACS+ server's and the
NTP server's, were taken out by hand with one `sed` command, which `SOURCE.md` gives. No rule was
added for it: which addresses may stay depends on the device, and the CML captures need theirs.
`tests/test_always_on_evidence.py` holds both lines and that no other IPv4 address stands in the
folder.

**What the first run met.** The guide did not say where the address is well enough, said eight
minutes for what took three and a half, and did not say that the run goes on without a feature the
device does not give. Its table of kept files left out the report of `first` against itself. Nobody
wrote down the exit number, and the log shows it by its line `done: captures in`.
`docs/ALWAYS-ON.md` says all of it now.

**Sentences made false.** `CAVEATS` in `tests/test_always_on.py` listed the ones that said the run
had not run. They say so of NX-OS now, and the list holds those. The sweep missed two that said
`prepared and not run`, so its list has that phrase too. It has none for which sanitizer rules have met
a capture: the docstring of `tests/test_lab_scripts.py` named one, and was found by hand. Step 10 of
"Publishing a run" names that docstring now. The counts of
images, of configs (94), and of devices read over SSH were corrected. In `tests/test_artifacts.py`,
`ACCESS_PATHS` is now `PAIRS_WITH_NO_CHANGE`, since the new pair is not one device read over two paths.

**How it was checked.** The sanitized copy was made five times, by the main session, the plan, its
review, the build, and the review of the build, and came out the same each time. Every line of it
was read each time. The two reports built from the published captures are byte for byte the ones the
script wrote before sanitizing. With the evidence alone on `b5f969d`, two tests failed on Windows,
each on a list the folder was not in. `tests/test_always_on_evidence.py` has 15 tests. The builder
tried twelve breaks, each in a throwaway copy, and each was caught: eleven of the evidence, and a
sanitizer that takes out the NTP server's address. The added lines hold no login value. Windows 3924
passed and 439 skipped, WSL 4363 passed.

**What the review of the build found**, all low, and fixed in `c3e440d`. The test that keeps
addresses from outside the switch's subnet out of the folder printed the address it found, where its
docstring said it never does. It also missed an address at the start of a config line: JSON writes a
line break as `\n`, and the pattern's word boundary does not stand between that `n` and a digit. The
check is now a function that gives a count, and a new test holds it on made-up addresses, and holds
that a failure shows a file's name and a count only. Four breaks of the new check, in a copy, each
failed that test. The review tried seventeen breaks of the evidence. On the build's head sixteen
failed a test of what they broke, and the address at a line's start failed only the count of the
config's lines. On `c3e440d` all seventeen fail a test of what they break. The test that the two
captures hold the same data now names the section that differs and prints no config line. The caveat
in `raw_learn.py` was held by three words that did not name NX-OS, and names it now. The guide's list
of what the first run met has the table row too, and "Publishing a run" says which parts of step 9
the pair took.

**Open.**

- NX-OS, by the same guide, if Cisco brings the card back.
- The step times, the device's prompt, and what it refused come from the log, the masked raw answers,
  and the masked extracts, which are not published. No test holds them.
- Nobody recorded whether the reservation of the CML sandbox was ended before this one began. The
  guide keeps Cisco's written rule, one reservation at a time.
- A capture of this switch on another day can hold something else, since anyone may change it.

Paradigm: FP. The new tests are calculations over saved data. No code under `src/` changed.

## Test count

**4363 tests** on 2026-12-23. This section says where they came from, in the order they were
added, up to PR #38 in detail.

The 50 that existed at `11ee5bd` all survive the reorganization, plus
the 2 policy regressions from PR #1, the 21 that came with BGP support and feature
selection, 3 covering report provenance and the version flag, 1 that loads both
bundled intents so the lab template cannot rot unnoticed, 2 covering the interface shape
Genie actually learns, 6 that replay the lab evidence, 2 that pin the lab sanitizer, 3
that pin the BGP run's parsers, intent, and predicted findings, 3 that replay the BGP
evidence, and 12 more from PR #11 (13 new, one replaced): the artifact rebuild, a learn
with no `info` in the adapter and in a capture, a BGP shape with no neighbors in place of
the old empty-mapping test, an empty mapping refused for each of the five feature names,
three empty `--features` values, and a repeated feature. PR #12 brought `main` to 109. The
hold-timer branch adds 12: 6 in `tests/test_lab_scripts.py` (the timers parser, the setup,
block, and unblock lines, the draft intent, the predicted findings, and a pre capture without
the timers failing the no-change check) and 6 in `tests/test_bgp_pcap.py` on captures built
byte by byte. PR #14 adds 4 that replay the hold-timer captures, and PR #15 6, which made 131.

PR #16 adds 448, in build order: 20 for BGP keyed by VRF (in `tests/test_normalize.py`,
`test_schema.py`, `test_policy.py`, and `test_snapshot.py`); 40 for the script foundation (7 in
`tests/test_lab_scripts.py` pinning `reset`, 33 in the new `tests/test_labctl_commands.py`
fake lab); 46 for the OSPF dead-timer run (`test_lab_scripts.py`, `test_labctl_commands.py`,
`test_cml_capture.py`, and the new `tests/test_link_pcap.py`); 19 for the iBGP run and 26 for
the BGP VRF run (`test_lab_scripts.py` and `test_labctl_commands.py`); 74 in the review fixes
(18 in `test_policy.py` and `test_schema.py` for the default-VRF rule, 7 for the OSPF timers
parser, the fake lab's order and printouts, and the OSPF decoder, and 49 in the new `tests/test_check_findings.py` and
`tests/test_lab_lib.py` with the expected-file reads in `test_lab_scripts.py`); 37 for the probe
and the SSH path (the new `tests/test_cml_lab.py` and `tests/test_compare_captures.py`, plus
`test_labctl_commands.py`, `test_lab_scripts.py`, `test_cml_capture.py`, and
`test_lab_lib.py`); 89 for the second-platform run (`test_normalize.py`, `test_live.py`,
`test_cml_lab.py`, `test_labctl_commands.py`, `test_lab_scripts.py`, `test_lab_lib.py`, and
`test_check_findings.py`); 15 for the session script (12 in `test_lab_lib.py`, 3 in
`test_lab_scripts.py`); and 82 in the second set of fixes: 25 for the tool and the Python lab
scripts (`test_live.py`, `test_labctl_commands.py`, `test_lab_scripts.py`,
`test_compare_captures.py`, and `test_schema.py`), 15 for the CML client (`test_cml_lab.py`), 35
for the shell (34 in `test_lab_lib.py`, 1 in `test_lab_scripts.py`), and 7 that hold the README
to the code (6 in `test_lab_scripts.py`, 1 in `test_lab_evidence.py`). The 80 tests in
`tests/test_lab_lib.py` run the shell scripts under bash and are skipped on Windows; the Ubuntu
CI jobs run them.

PR #17 adds 30 in `tests/test_lab_evidence.py` (15 before, 45 now), for the four 2026-11-21
runs: each change comparison gives exactly its recorded findings, and those equal its expect
file; each no-change and restored comparison is clean; each post capture holds the change and
the states `SOURCE.md` names (the ACL or shutdown lines, the neighbor and session states, the
routes lost, in the second-platform run only R2's, and in three runs the status of both ends of
the changed link); restored equals pre outside the config text; and each of the three link
summaries is what `link_pcap.py` reads from its pcap, with the timeline facts `SOURCE.md` relies
on pinned (the Hello neighbor lists and the DR/BDR swap, the iBGP gap, the late NOTIFICATION and
the reset, and the VLAN 100 NOTIFICATION and its retransmission). `tests/test_lab_scripts.py`
and `tests/test_check_findings.py` read the moved intent and expect files from their new place,
with the same number of tests as before. That made 609.

PR #18 adds 88. 60 are in `tests/test_live.py` (41 before, 101 now), on a
fake Unicon: 30 prompts that each get exactly their own refusal (6 before), 15 ordinary prompts
the guard leaves alone, among them hostnames that end like a loader prompt (5 before), each of
the nine refusals reaching the capture's error through either link of Unicon's chain of causes
(18, 2 before) and from its own statement's action (9, 1 before), the wording of the nine
refusals, and no refusal holding the device's output. 28 are in the new
`tests/test_live_unicon.py`, on real Unicon and its mock devices: 21 prompts where the capture
fails with the prompt's refusal and nothing was typed at the device, an NX-OS connect at an
enable prompt that types nothing, an IOS XE connect at a user prompt that still reaches enable,
the R3 example's two-credential login, the same login with a first-boot question on the screen,
and Unicon's connect dialog for each of three plugins. Those 28 need Unicon and Genie and are
skipped without them, so CI skips them and so does Windows, where the 80 in
`tests/test_lab_lib.py` are skipped too. That made 697.

PR #20 adds 201. 156 are in `tests/test_live.py` (101 before, 257 now), on a fake Unicon:
44 mode prompts that each get exactly their mode's refusal from their platform's rows, among
them NX-OS's boot-mode prompts and IOS XE's and IOS's `(boot)(config)#`; 40 prompts a
platform's rows leave alone, among them NX-OS's `switch(maint-mode)#`, IOS XE's and IOS's
`R1(boot)#`, and 14 buffers, one or two per mode row, with that mode's prompt left behind by an
earlier command and an ordinary prompt after it, so that each row's end anchor is pinned; 3 more such
buffers for the ROMMON and Tcl continuation rows; each of the 26 configuration keywords of the
three platforms refused; the guarded prompts keeping exactly one refusal under each
platform's rows (3); the capture passing the guard and the connect arguments of the device's
`os` (4) and of a device with no `os` (1); `operating_mode` for `iosxe` only, new command lists
per connect, the guard as the prompts followed by a platform's modes, and the wording of the
mode refusals (4); the tests that ran once, once per refusal, or once per guard row, which now
also run for each platform and for the mode rows (33 more); and, net, 2 fewer guarded-prompt
examples: the three boot-mode ones became NX-OS mode examples, and a ROMMON prompt after a
private-mode escape sequence was added. 45 are in `tests/test_live_unicon.py` (28 before, 73
now), on real Unicon and its mock devices: 35 modes where the capture fails with the mode's
refusal and nothing was typed, two of them a healthy switch whose hostname Unicon takes for a
mode; an NX-OS connect at `switch(maint-mode)#` that types nothing; a whole capture of a mock
NX-OS switch at `R3(maint-mode)#`; a controller-managed IOS XE mock that is sent no `pnpa
service discovery stop`; an IOS connect at a user prompt that types only `enable` and bare
returns; and, for each of three plugins, every state of Unicon's state machine classified with
every prompt in Unicon's mock data checked against the guard (3), and every keyword of Unicon's
configuration pattern refused (3). Those 73 are skipped without Unicon and Genie. That made 898.

PR #19 adds 55 in `tests/test_cml_lab.py` (65 before, 120 now): the count without
whitespace, the 100-character limit on both sides, a limit of 0 turning the refusal off, each
boot line of the `nxosv9000`, `iosv`, and `cat8000v` node definitions found, one after a
timestamp found, the node definition's first of two boot lines named, a boot line in a short
log counted as booted, the boot lines read from the listing or none; on a new R3 and on an
existing one, a silent console refused with the `remove-r3` hint and its link not started, a
boot line named, output without a boot line let pass with the timeout said, and each kind of
unreadable log, a reply cut short included, let pass; an existing R3 still starting read once
BOOTED; a node definition without boot lines, where output passes and silence is still refused;
and that nothing the console log says reaches the output. Two existing tests were changed
because their pinned output changed: the call order now has the console GET between the boot
poll and the link, with the `R3 is BOOTED and linked` closing line, and the `already BOOTED`
line. That made 953.

PR #21 adds 20. 15 are in `tests/test_live.py` (257 before, 272 now), on a fake Unicon: 8 more
guarded-prompt examples, 11 new less the three loader examples that moved to the NX-OS modes
(`lab-rommon>`, `lab-rommon1>`, and `lab-grub>`; a `switch:` after a private-mode escape
sequence; a ROMMON prompt below another line and one followed by an escape sequence; the
setup-dialog question and three NX-OS questions in forms Unicon's own patterns miss; and
`Confirm password for admin:`); 4 NX-OS loader examples among the mode prompts, one of them
`core-uploader>`; and 3 prompts IOS XE and IOS leave alone, `loader>`, `core-uploader>`, and
`Loader >`. Among the prompts no prompt row refuses (a device with no `os`), `loader>` and
`Password for switch:` took the place of `lab-rommon>` and `lab-grub>`. 5 are in
`tests/test_live_unicon.py` (73 before, 78 now), on real Unicon and its mock devices: a healthy
router at `lab-rommon>` on IOS XE and on IOS, an NX-OS switch at `core-uploader>`, the
setup-dialog question on IOS, and the NX-OS admin-VDC question on a device whose testbed says
`iosxe`, each refused with nothing typed. Those 78 are skipped without Unicon and Genie. That made
973.

PR #22 adds 73. 62 are in `tests/test_live.py` (272 before, 334 now), on a fake Unicon that now
matches by Unicon's rules: 31 more guarded-prompt examples (8 questions with a syslog line after
them, one for each question row and three more forms; 4 `switch:` prompts below another line or
after other text on their line; 6 ROMMON prompts with escape sequences, a line end, or extra
spaces; 8 `switch:` endings near a login word that Unicon's login and password statements do not
take; and 5 Tcl continuation prompts); 3 NX-OS loader examples; 12 prompts the guard leaves alone
(login and password prompts that end in or follow a ROMMON-like ending, glued ones in either case
included, `Switch:`, and two ROMMON prompts with a blank line after them); and 16 on Unicon's
matching rules (15 examples, and the guard read by them). 11 are in `tests/test_live_unicon.py`
(78 before, 89 now), on real Unicon and its mock
devices: an IOS XE `switch:` after a save-cursor escape sequence, the SNMP question and the
setup-dialog question with a syslog line after each, all refused with nothing typed (3); a login at
`Password for switch:` on IOS XE and IOS, alone and below `User Access Verification`, with only
the password and the plugin's own commands typed (4); the ROMMON row against Unicon's precedence
for three plugins (3); and `unicon_finds` against Unicon's matcher (1). Those 89 are skipped
without Unicon and Genie. That made 1046.

PR #23 adds 60 in `tests/test_lab_scripts.py`, on the sanitizer: 33 new secret forms, each
replaced and a fixed point of its own output (28 rule cases, 5 catch-all cases); 21 harmless
lines beside them left alone; an enrolled certificate's body removed; 3 that leave out each rule,
section rule, and catch-all pattern in turn; and 2 certificates with no `quit`, refused by line
number with nothing created. The copy test's report lines now say `secret lines replaced`. That
made 1106.

PR #24 adds 78 in the same file: 57 secret cases, 51 on rules and 6 on the catch-all; 17 harmless
cases; and 4 certificate bodies under the other section lines. Of the 57, 25 fail on PR #23's
sanitizer (the forms that still passed and the forms from no list) and 32 pass on it: they are
there for a part of a rule that no case needed before. One of the 17 harmless cases fails on it,
the NX-OS `snmp-server host` lines. The test that leaves out each rule now counts 27 rules, 4
section rules, and 4 catch-all patterns. That made 1184.

PR #25 adds 92. In `tests/test_policy.py`, 47: what each kind of rule reads from each shape and
at which path, the wording, the FULL states and the others, a record on another link, two rules
on two links, a flat pre against a by-interface post and the reverse, the rule that names no
interface with its blind spot, and a check that the six published sets of OSPF evidence are all
flat. In `tests/test_normalize.py`, 22: the new shape, the two refusals, the ignored `interface`
field, virtual and sham links, and 8 replays of Genie's own data, 7 of its Ops datasets and 1 of
its NX-OS parser data. Those 8 are skipped without Genie. In `tests/test_schema.py`, 13. In
`tests/test_lab_scripts.py`, 6: each next-run prediction against its recorded twin, and the stop
message that names the expect file. In `tests/test_check_findings.py`, 3, the new expect files.
In `tests/test_snapshot.py`, 1, a round trip of the new shape. Two older tests in
`tests/test_normalize.py` were rewritten for the new shape, and the fake lab in
`tests/conftest.py` gained a Genie-shaped OSPF neighbor. That made 1276.

PR #26 adds 15. In `tests/test_bgp_pcap.py`, 14: a repacketized retransmission built byte by
byte, 3 on the range helpers, a hole filled later, a resend below the first sequence number
seen and one across the wrap, the other direction, another VLAN, a new SYN, a FIN and a bare
ACK, flows that differ only by an address, a SYN after data on a flow first seen mid-way, and a
one-byte TCP keepalive. In `tests/test_link_pcap.py`, 1: the same retransmission on a VLAN,
through `link_pcap.py`. The replays in `tests/test_lab_evidence.py` now pin the marked lines and
compare their bytes; their number did not change. One older test in `tests/test_bgp_pcap.py`
used a made-up sequence number that overlapped the segment before it, 69 after a segment that
ended at 79. It is now 79, with the same assertions. That made 1291.

PR #27 adds 14. In `tests/test_lab_evidence.py`, 7, the replay of the 2026-12-19 run: its
change comparison gives exactly the nine recorded findings, pre against pre and pre against
restored give none (2), the findings are the ones its expect file predicted, the post capture
holds R3 and the shut link in the by-interface OSPF shape, restored equals pre outside one
line of R1's config, and the note's counts of sanitized lines are the configs' own. In `tests/test_artifacts.py`, 3: no line of the lab chart runs past its
right edge, by an estimate of each line's width; every run under `fixtures/lab-*` is a case in
`render_artifacts.py` with a row in the README's table that links its report; and every fixture
day is named where the README, `docs/EXPLAIN.md`, `docs/LIVE.md`, `docs/artifacts/SOURCE.md`,
and `scripts/lab/README.md` list the days, with each run's command, finding count, and file row
in `docs/artifacts/SOURCE.md`. In `tests/test_policy.py`, 2: the 2026-12-19 OSPF files are all
by interface, and every fixture directory is classed as flat or by interface. In
`tests/test_lab_scripts.py`, 1: the next Catalyst 8000V prediction holds the recorded run's
findings. In `tests/test_check_findings.py`, 1, the recorded expect file. The capture helpers in
`tests/test_lab_evidence.py` gained a `lab` argument, and two counts in
`tests/test_lab_scripts.py` follow the three new config files: 24 became 27 and 52 became 61.
That made 1305.

PR #28 adds 47. In `tests/test_labctl_commands.py`, 31: `enable_refused` on the real refusal for
R1 and for R2, on the mock's with its escapes and echo, with `\r\n` and bare `\r` line endings,
with a console line before `enable`, with two enable markers, and on eight shapes that give
False, among them the CML console server's own prompt after `enable`; the line for a refusal, for a
wrapped error, and for three other failures; that no typed password in a transcript reaches the
line; that reading the transcript never raises; `probe`, `reset`, and a wait with a router that
refuses; `probe` keeping the old line when there is no transcript to read (2); and
`enable-check` passing, failing on R2 alone, going on after R1 fails at connect,
naming only the type of another failure, and printing nothing a transcript holds. In
`tests/test_lab_lib.py`, 10, in bash: the session stops before any run on a refusal and still
warns about a password in the log, the check runs before the probe, a session of `remove-r3`
alone skips it, the three testbed choices, the skip when the testbed is missing, and the
second-platform run stopping before any login for a missing recorded intent, a missing draft
intent, and a missing expect file. In `tests/test_labctl_unicon.py`, a new file, 3, against Unicon's mock: a wrong enable
password from a user prompt and from an enable prompt, and the right one. In
`tests/test_cml_lab.py`, 1, the boot facts on each node definition line. In
`tests/test_lab_scripts.py`, 2: the words for exit 4, and for a failed probe, wherever a script
or the README explains them. That made 1352.

PR #29 adds 62, 15 of them from the code review. In `tests/test_intent.py`, 22: the field loads
as `up` or `down` in any case, a rule without it checks no status, six other values are refused
with one message, three unquoted YAML booleans are refused, five cases of which rules check
counters (each also equal to the same rule built in code), and a null in any of the three
fields is refused. In `tests/test_policy.py`, 24: the wanted state passes in any case, the other
state gives the exact finding, an interface gone from post is missing evidence for either wanted
state, so is a null or blank status, a third word is a finding for either wanted state, a rule
with no status gives no `V_OPER`, a status-only rule checks no counters, seven cases of a limit
left out being 0, and a rule with a limit and a status gives both findings, also when the
interface is gone. In `tests/test_lab_evidence.py`, 13: the replay on the five shutdowns, R3's
end in both second-platform runs and all three stages, a status-only rule on every interface of
every intent device in all nine runs, and that no recorded or prepared intent names the field
and no expect file predicts `V_OPER`. In `tests/test_artifacts.py`, 3, the demo's documents. One
existing test was renamed for five classes and one selects its `V_ERR` finding. That made 1414.

PR #30 adds 154. In `tests/test_unchecked.py`, a new file, 64: unlisted devices from either
snapshot, sorted and named once, and an unlisted device's config in no count; the count as a
multiset with order and indentation ignored (8 cases); the three skipped kinds (6) and five
lines that only look like one; a named line left out when it appears or vanishes, counted on a
device no rule names it for, and counted as a second copy; a device with no running-config, one
that is not text, or a config section that is missing or not an object (6), not compared; intent
order; and two laws over the demo and the nine runs, that a snapshot against itself counts
nothing and that swapping the snapshots swaps added and removed. In `tests/test_report.py`, 56:
the pinned JSON keys, the JSON and Markdown forms in an intent order that is not the sorted
one, a device that only gained or only lost lines (2), `none` twice, the section's place,
hostile device names in both lists (6), names that would open a block of their own (11) and
six plain names left as written, control characters and line separators (10), invisible
format characters (5), a lone surrogate, six odd names that must still read as one device, the cut at 20, and that every line
of the section has a fixed shape. In `tests/test_cli.py`, 4: `ncv diff` writes the section with
its exit code and output unchanged, a changed config line that holds a made-up secret reaches
no output, and a device key UTF-8 cannot write does not stop the report. In
`tests/test_lab_evidence.py`, 30: every published run's counts and unlisted devices, post and
restored; that each R1 count is the change the operator made; that every line the count skips in
the 60 published configs is one of the three kinds; and the second copy of a named line in
2026-11-21 bgp-vrf. That made 1568.

PR #31 adds 232. In `tests/test_unchecked.py`, 174: a status that changed with no rule; a status
rule that leaves the interface out whether it passes or fails; a counters-only rule, two rules
on one interface, a rule on another device, and a rule that spells the name another way, none of
which name the status unless one is a status rule on that interface; a difference in case or
spaces only; the two kinds of unreported, on one side and on both; a status that is not text;
trimmed text with its case kept; an unlisted device; every form of not compared, a `--features`
capture with no interface data among them; an empty interface map on both sides and on one;
intent order and plain string order; that the result holds no config line; and the law that ties
the note to `V_OPER`, over 121 pairs of statuses. The two laws over the demo and the nine runs
now cover the interface note too. In `tests/test_report.py`, 44: the JSON's four keys and its
device order, the three notes in order, the six wordings of a side, the cut at 20 with the full
count, hostile interface names and statuses that must stay one list item, a status with nothing
visible, a device named `none` or with no name, a status of `not reported` against a missing
one, and a lone surrogate. In `tests/test_cli.py`, 2: an unnamed status change is listed with
the exit code and output unchanged, and two snapshots with no `interface.json` read not
compared. In `tests/test_lab_evidence.py`, 12: the pinned table of the five post changes for
every published run, that they are the five interfaces an operator shut, that a counters rule
names four of them and no rule the fifth, and that a status rule on each listed interface
empties the note and adds one `V_OPER` each, in all nine runs. One existing test was renamed
for three notes, two for any list, and one for what the result holds. That made 1800.

PR #32 adds 59. In `tests/test_lab_lib.py`, 40, all under bash: the notes printed after the
verdict from a report ncv wrote, and the one line for a report without them; the rehearsal of
the next cat8000v run on its recorded captures, and its exit 3 when the prediction lacks R1's
status; one scan on every exit with the status kept, after the steps that stop a capture; the
session table naming the failing step and not the warning; the file check before any prompt in
both scripts; the probe's one scan; three runs of the whole session command with only the lab
replaced; and `sweep.sh`'s words, phrases, exits, and header. In `tests/test_lab_scripts.py`, a
net 16: each next intent is its recorded twin plus R1's status; the next cat8000v prediction is
the recorded findings plus that one; the notes' heading and footer are the report's own; one
function owns the warning and the trap calls it last; one helper checks the two files in both
scripts; and the README's sweep step and the caveats the next run makes false are held to the
script's list. In `tests/test_lab_evidence.py`, a net 3: no recorded intent or prediction names
a status, the three next predictions name exactly one, and the two replays. On Windows the 40
bash tests skip. That made 1859.

PR #33 adds 29. In `tests/test_bgp_pcap.py`, a net 20: the mark for the same positions with
the same bytes and with a byte changed; the first bytes staying the reference; a resend across
the middle of the sequence space; flows that differ only by a port; a SYN's payload counted
from the number above it; a SYN or FIN sent again; the keep-alive probe by the byte it
carries; a cut-short frame refused, and a record whose original length is below its captured
length still read; the seeded check against a brute-force model, with a floor for each rare
case; and pieces that touch joined, counted across holes, and left unchanged, in place of
three tests of the range helpers that are gone. In `tests/test_link_pcap.py`, 1: the refusal
through `link_pcap.py`. In `tests/test_lab_evidence.py`, 8: the script's table equals the
published `*-pcap` directories, every published summary is what its tool reads, and on
temporary copies its rewrite, its line endings, a missing summary, a directory not in the
table, an unreadable file, and a refused capture. That made 1888.

PR #34 adds 402. `tests/test_report_render.py` is new, 221: each hostile text as the intent
id, a device, an interface, a status, and so in a finding, and as an unlisted device, with the
report's shape read from the parser's tokens; the mark and the "not compared" lines in that
shape; and quotes and `~~x~~` as text. `tests/test_second_reading.py` is new, 62: the seeded
cases in memory and through `main`, a floor for each rare shape the generator must reach,
the law that listed, unreported, and unchanged interfaces add up, and the recount of the
nine runs and the demo. `tests/test_evidence.py` is new, 47: each reader over odd shapes, and
where `running_lines` splits. In `tests/test_report.py`, 40: the pair written together and
each way a write can fail, the twelve "not compared" wordings, the count of unreported
interfaces, the mark, and the new keys and their order. In `tests/test_unchecked.py`, 15:
the mark for a counters rule and for no
rule, each `Missing` value, and the unreported count. In `tests/test_policy.py`, 14: an
unknown policy id refused, and missing evidence in place of an exception for odd shapes. In
`tests/test_artifacts.py`, 3: every policy id in a checked-in report or an expect line is one
of the five, the guard on the chart's two sentences, and the README's wordings and keys held
to built reports. That made 2290.

PR #35 adds 530. `tests/test_code_spans.py` is new, 392: the writer alone read back through
the parser, in a list and in a table cell; 300 seeded random reports, each read against its
twin built from plain values, so that nothing a value holds reaches the page outside a code
span or changes the shape; every reason wording with 26 hostile values in every quoted place;
and ncv's own words, when they hold markup, read back as text. In `tests/test_policy.py`, 88:
the 17 reason wordings pinned as literals (written first, and green on `main`), their parts,
each refusal, `_say`, the seven keys of `findings_to_dicts` and its copying, and the same 17
wordings from hostile values. In `tests/test_report.py`, 49: the exact text `_code` writes,
the placeholders, a bare `why` as one code span, no line with a run of more than 33 backticks,
and `_escape` one character at a time. In `tests/test_second_reading.py`, 1: the second
reading's writer held to `_code` on 3,242 values. That made 2820.

PR #36 adds 23, net. In `tests/test_lab_evidence.py`, 20: the replay of the 2026-12-20 run
(the change comparison gives the expect file's ten findings, the no-change and restored
comparisons give none), the published report's ten findings, order, and notes, the recorded
intent held to the `scripts/lab` one and to the 2026-12-19 one plus R1's status, the captures
held to the 2026-12-19 data but for each config's stamp line, the note's stamps and findings
held to the files, the README's and `docs/EXPLAIN.md`'s counts held to the fixtures, and the
Catalyst 8000V tests that now run for both days. In `tests/test_unchecked.py` and
`tests/test_second_reading.py`, 2 each, and in `tests/test_policy.py` and
`tests/test_check_findings.py`, 1 each: the new run in their lists. In
`tests/test_lab_scripts.py`, 3 fewer: three sentences that said a thing had run by replay
only are no longer held, because the run made them false and they were rewritten. That made
2843.

PR #37 adds 47. In `tests/test_bgp_pcap.py`, 44: each flag case built by hand with its
sequence numbers written out, the first differing byte in each overlap shape, each bit of the
flags and offset word alone, fragments with and without a VLAN tag and with IPv4 options, the
count lines, the sign change of the distance at its edges and through the marks, and the
seeded test's floors for each flow key field. In `tests/test_link_pcap.py`, 3: fragments of
TCP and of OSPF left out and counted on one timeline. That made 2890.

PR #38 adds 74. `tests/test_check_inputs.py` is new, 34: each kind of bad intent and bad
expect file with the one line it gets, that no line quotes the file, the exits, and the test
that reads `src/ncv/intent.py` for a message the tool does not know. In `tests/test_lab_lib.py`,
11, all bash: the helper stopping before any prompt, the session table's `1 stopped early`
for an unset variable, the warning's new words, and `cap_stop`'s step for any exit but 0. In
`tests/test_report.py`, 10: the put-back at each failure point, the error that is not a file
error, and the dangling link. In `tests/test_second_reading.py` and `tests/test_unchecked.py`,
8 and 6: the ASCII digit rule in both readings. In `tests/test_lab_scripts.py`, 4, and in
`tests/test_lab_evidence.py`, 1: the usage examples held to the run count, the tables from 2
to 20, and the scripts' new lines by their text. That made 2964.

From PR #41 on, each PR's note above says which tests it brought. By the whole suite in WSL after each
merge they add: #41 12, #42 97, #43 19, #44 144, #45 92, #46 207, #47 123, #49 195, #50 15, #51 31,
#52 185, #53 62, #55 2, #57 131, #58 43, #59 25, and #61 16. That is 1399, which makes 4363. PRs #39,
#40, #48, #56, and #60 add none.

## Verify

```bash
python3 -m pip install -e ".[dev]"
python3 -m ruff check .
python3 -m ruff format --check .
python3 -m pytest                      # on Windows: 3924 passed, 439 skipped;
                                       # with the lab extra installed, in WSL: 4363 passed
git diff --check                       # clean
python3 scripts/render_artifacts.py    # rewrites docs/artifacts with identical bytes
git status --short docs/artifacts      # lists nothing (on Windows, run git diff instead;
                                       # the rewrite swaps a CRLF checkout for LF)

python3 -m ncv diff fixtures/pre fixtures/post --intent intents/demo.yaml --report output/ci
# exits 1, 9 findings: V_ADJ 3, V_ROUTE 2, V_ERR 1, V_OPER 1, V_DRIFT 2

python3 -m ncv diff fixtures/pre fixtures/pre --intent intents/demo.yaml --report output/clean
# exits 0, 0 findings
```

The Windows machine has no `python3` and no `py` launcher on `PATH` -- only the
Microsoft Store `python`, which cannot see an editable install. Build a virtualenv and
run the commands through it, substituting `.venv/Scripts/python.exe` for `python3`:

```bash
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -e ".[dev]"
```

## Invariants -- do not regress

- **Offline-first.** `genie`/`pyats` are imported inside `snapshot_live` only, after the
  lab flag check. The suite must pass with neither installed, and CI asserts their absence.
- **Live capture is opt-in.** `--i-am-in-a-lab` is mandatory; `snapshot_live` raises
  `PermissionError` without it, before importing Genie and before creating output, and
  `snapshot_srlinux` raises it before it reads the devices file or opens a connection.
- **No configuration push.** There is no `configure`/push path, and the fake-lab test
  asserts `device.configure` is never called. ncv does not let Unicon's connect change the
  device either: `connect_for_capture` empties Unicon's initialization commands and passes it a
  `connect_reply` guard that fails the connection, with nothing sent, at every prompt in
  `GUARDED_PROMPTS`: a first-boot setup dialog, a ROMMON prompt, the admin-VDC,
  SNMP-port, and default-VDC questions, a new-password prompt, and a Tcl continuation prompt.
  The guard also fails the connection at every mode `GUARDED_MODES` lists for the device's
  `os`: configuration mode, a shell, a line card or debug prompt, the NX-OS loader and boot
  mode, and on IOS XE maintenance mode, the Tcl shell, the configlet modes, and a macro prompt.
  Unicon would otherwise boot the device, answer the prompt, or leave the mode during a capture.
  On IOS XE the connect also passes `operating_mode=True`, which keeps Unicon's plugin from
  sending `pnpa service discovery stop` to a device in controller mode. A new prompt goes into
  `GUARDED_PROMPTS` and a new mode into `GUARDED_MODES`, each with its own refusal. The
  question rows stay wider than Unicon's own statements, find their words anywhere, and apply to
  every `os`: Unicon's prompt recovery and syslog statement pressed return at forms its
  statements miss and below a following syslog line (measured), and its password handler types
  the login password at some (read from its code); see "PR #21, the guard's ROMMON and loader
  rows, and why its question rows stay wide" and "PR #22, what a second examination of PR #21
  found". The ROMMON row stays Unicon's ROMMON pattern less what Unicon's login and password
  statements take first, so that `Password for switch:` still logs in. Unicon matches a pattern
  that ends in `$` and holds no `\r` or `\n` against the output's last line only, and the
  guard's rows are matched the same way: `tests/test_live.py` reads them by those rules
  (`unicon_finds`), which `tests/test_live_unicon.py` holds to Unicon's own matcher. The mode
  rows stay per `os`:
  NX-OS's `switch(maint-mode)#` and IOS XE's and IOS's `R1(boot)#` are enable prompts and must
  stay capturable. `tests/test_live_unicon.py` must still pass where the `lab` extra is
  installed.
  Keep `SENDLINE_AFTER_CRED` out of the example testbeds: it presses return before the guard
  has seen the prompt.
  `connect_for_capture` also adds the guard's rows to Unicon's `ESCAPE_CHAR_PROMPT_PATTERN` (PR
  #53). Without that, Unicon presses return at a guarded prompt that comes up while it waits after
  a console server's escape line. So no row may start with an inline flag or hold a numbered
  back-reference, since each is also a part of that longer pattern.
  The SR Linux collector sends the questions in its `REQUESTS` table and nothing else, and every one
  of them reads. It checks the certificate and the host name before it sends the login, with no way
  to skip that. Tests read what goes over the wire.
- **A learn that returns nothing fails the capture.** Never turn a missing Genie `info`
  into an empty section: it would hide a parser failure as a lost neighbor.
- **`docs/artifacts` is what the code writes.** Rebuild it with
  `scripts/render_artifacts.py` whenever a report changes; `tests/test_artifacts.py`
  enforces it.
- **Old snapshots stay readable.** The flat BGP and OSPF shapes in the older published fixtures, and
  records without `enabled`, keep loading and reporting the same findings and paths. A
  recorded run's expect file stays as the prediction that was made; a changed path goes into a next-run file in `scripts/lab`.
- **Claims match the evidence.** Thirteen live runs with published snapshots have happened in a
  DevNet CML sandbox, all with R1 and R2 on IOS XE 17.15 IOL in its `default-lab`, and Genie 26.8:
  two on 2026-09-12 (`fixtures/lab-2026-09-12`), one on static routes and one with OSPF; one on
  2026-09-18 (`fixtures/lab-2026-09-18`) with eBGP lost to an administrative shutdown; one on
  2026-11-20 (`fixtures/lab-2026-11-20`) with the same session lost to a hold-timer expiry; four on
  2026-11-21 (`fixtures/lab-2026-11-21`): an OSPF adjacency lost to an inbound ACL, iBGP over OSPF,
  BGP in vrf NCV, and a third router, R3, on IOSv (classic IOS 15.9); one on 2026-12-19
  (`fixtures/lab-2026-12-19`): the same third-router run with R3 on a Catalyst 8000V (IOS XE 17.15);
  one on 2026-12-20 (`fixtures/lab-2026-12-20`): that run again, with a status rule on R1
  `Ethernet0/3`; and three on 2026-12-22 (`fixtures/lab-2026-12-22`): a shut interface beside a GRE
  tunnel that lost its route, the 2026-12-20 run again, and an R1-R3 link that CML stopped. The lab
  clone's Genie, Unicon, and pyATS read 26.8 on Python 3.12.14 after the 2026-12-20 and 2026-12-22
  sessions. One more run, on 2026-12-23 (`fixtures/srlinux-2026-12-23`), was of two Nokia SR Linux
  26.7.2 routers in containers on one PC, read by `ncv`'s own collector, and it is not counted with
  the thirteen. Two captures of 2026-12-23 (`fixtures/always-on-2026-12-23`) are of a virtual Catalyst
  9000v switch on IOS XE 17.15 that Cisco shares with everyone. That is five images of three operating
  systems, in two simulated labs and one shared sandbox.
  A run is one planned change with a capture before it and one after it. Every capture in the
  sandbox went through the CML console server but one: on 2026-12-22 R3, a Catalyst 8000V that the
  lab scripts had configured for it, was read over the console and then over SSH, with the same data.
  That pair has no change and is no run. Neither is the pair of the shared switch, read twice over SSH at
  its public address: nobody here changed anything on it, nothing was predicted, and the two hold the
  same data. It is one virtual switch, on one morning, with interfaces, routes, and the running config.
  The evidence covers no NX-OS capture (the one attempt in CML stopped before any, and Cisco's always-on
  NX-OS sandbox was under maintenance), no SSH to R1 or R2, no routing protocol beyond IPv4 unicast, no
  switching state, no real hardware, and no other Genie release. OSPF neighbors are stored by
  interface from 2026-12-19 on, with each neighbor on exactly one link. The no-change check shows a
  pre capture met every rule, not that two captures agreed; a restored comparison with 0 findings is
  not an identical lab, and the link-stop run took no restored capture.
  Four recorded intents in the sandbox named `oper_status`: the 2026-12-20 run's and the three of
  2026-12-22. They gave four `V_OPER` findings, three for an interface an operator shut and one for
  the tunnel. On the stopped link both ends read `up`, so the rule passed. On a Cisco router no capture
  holds a failed link. The SR Linux run gave two `V_OPER`: one for the port that was disabled, and one
  for the port at the far end, which lost its link because of that. That is the first link failure in
  published evidence, and it is not a link that failed by itself. The shared switch's intent names a
  status for all 11 interfaces, and every rule passed. In every other published run the
  interface rules checked error counters only, and beyond these findings `V_OPER` is checked by replay.
  The captures of 2026-12-22 and 2026-12-23 hold the admin state, and none holds an interface marked
  deleted. The shared switch's Vlan1 reads `down` and is not marked shut, and that is not a failed
  link. The report's interface note has listed an interface in one run's own report, the SR Linux
  one; on Cisco captures a listed interface is checked by replay only. The SR Linux prediction was
  not blind, and neither were all those of 2026-12-20 and 2026-12-22: those `SOURCE.md` files say
  what had been seen before.
  A mechanism such as a timer expiry or a NOTIFICATION is claimed only where a pcap shows it. Nothing
  in the repo may claim more than that evidence shows, and synthetic fixtures are never relabeled as
  captures. The answers in `tests/data/srlinux-26.7.2` are development data, not evidence.

## Open

Nothing here is owed. Each bullet says what is not known or not shown, so that no page claims more.

- **NX-OS has no capture, and an always-on sandbox is the way that is prepared.** On 2026-11-21 the
  NX-OS R3's virtual machine never loaded NX-OS (see "PR #16, the second-platform run"). Whether
  NX-OS 9000v can boot in the CML sandbox at all rests on that one attempt. `run-always-on.sh`
  (PR #57) reads one of Cisco's shared always-on sandboxes over SSH. It has run on an IOS XE one (PR
  #61) and not on NX-OS: on 2026-12-23 Cisco had that card under maintenance. Everything about ncv on
  NX-OS is still open: the login, a first-boot dialog, whether a sandbox's login may read the running
  config, and Genie's NX-OS output through the adapter. ncv has never talked to an NX-OS device, so
  its NX-OS handling rests on Genie's test data and Unicon's mock devices.
- **One Cisco switch has been read, twice on one morning** (PR #61). It is virtual and shared, it runs
  neither OSPF nor BGP, and nothing changed between the two captures. So no rule has been seen to fail
  on it, and ncv reads no switching state. Why its Vlan1 is down is not in the captures.
- **`add-r3`'s checks have met three healthy boots.** On 2026-12-19, 2026-12-20, and 2026-12-22, on
  CML 2.7.2, the console check found the boot line `Press RETURN to get started!` in a Catalyst 8000V
  R3's console log. It printed a character count beside it on the last two days, 11670 and 12896
  besides whitespace. Those are two counts of one image. The refusal below 100 characters has not run
  on a real CML. That limit rests on one stuck console (12 characters) and those two healthy counts,
  and a slow image that prints less by its boot timeout would be refused wrongly. Not exercised
  either: the 404 case, and the branches for a console with no boot line and for a log it cannot
  read. A console with 100 or more characters and no boot line still passes, so an R3 that printed
  that much and then stuck (perhaps at `loader>`; how much that prints is not known) is left to
  `wait-r3-up`'s ten minutes.
  The check of the packets R3 sends on its link was built in PR #47. It never refuses. On 2026-12-22 it
  read a real CML's counts for the first time: `writepackets` 8 and `readpackets` 0, while R1's end
  was shut. That fits its reading of the two names. The reading rests on that sample and the one of
  2026-11-21, each with one end silent. Its four other lines have not been printed for a real CML,
  and the case of a management address that is taken has not come up.
- **The connect guard's refusals are checked offline only** (`src/ncv/live.py`): every refusal in
  "PR #18, the connect guard at loader, boot-mode, and other unanswered prompts" was seen against
  Unicon 26.8's mock devices, the Tcl continuation prompt on a stand-in device. No real device has
  been at a loader, boot-mode, or first-boot prompt with ncv connected. The guard refused none of
  nine connects to healthy routers on 2026-12-19, none of 29 on 2026-12-22, one of those over SSH,
  and none of three over SSH to a healthy switch on 2026-12-23. That shows only that it lets those
  through. The NX-OS prompts need the device the first item asks for.
- **The return the guard holds has met no device at a guarded prompt** (PR #53). After a console
  server's escape line, Unicon now presses no return while a guarded prompt is on the screen. On
  2026-12-22, from 23:49, six connects to healthy consoles took 3.0 to 3.3 s with that change, and 22
  had taken 3.0 to 3.2 s before it. Unicon still presses return on a console that shows nothing, at
  CML's `Connected` line when it reads that line first, and in prompt recovery. `docs/LIVE.md`, "What
  the guard does not stop", has each case with its times. A device that sits quietly at a question
  with a default in brackets behind CML's console server still gets one return before ncv refuses it.
- **The mode rows are checked offline only, for three plugins** (`src/ncv/live.py`):
  `GUARDED_MODES` covers the states of Unicon 26.8's `nxos` (read as platform `n9k`), `iosxe`,
  and `ios` plugins, each seen on a mock device (see "PR #20, modes refused at connect"). Not
  verified: any real device in any of those modes; a platform plugin with states of its own,
  such as ACI or SD-WAN, or a dual-RP connection; and any other `os`, which gets no mode rows. A Unicon
  release that adds a state fails `tests/test_live_unicon.py` where the `lab` extra is
  installed, and nowhere else. An NX-OS switch whose hostname ends like `module-1` or `bash-1`,
  or whose connect output holds the text `loader>` anywhere, and an IOS or IOS XE router whose
  user prompt ends like `rommon>` or `grub>`, cannot be captured: Unicon would log it out or boot
  it (on the base IOS and IOS XE plugins), so ncv refuses it. The ROMMON row applies to every
  platform, so on NX-OS, where Unicon has no such state, such a prompt is refused too. The guard
  cannot protect a device whose testbed names the wrong `os` (`docs/LIVE.md`, "Collection
  behavior").
- **`operating_mode=True` has met no device in controller mode** (`src/ncv/live.py`): on
  2026-12-19 nine IOS XE connects passed it, three each to R1, R2, and the Catalyst 8000V R3,
  and none sent `show version | include operating mode`. `labctl.py`'s connects in the same
  session, without the argument, each sent it. The two published R3 extracts of 2026-12-22 show the
  same of ncv's connect, over the console and over SSH. `operating_mode` is the plugin's own
  attribute, not a documented argument, and no real device in controller mode has been connected to.
- **OSPF keyed by interface has met one Cisco topology and one SR Linux one** (`src/ncv/normalize.py`,
  `src/ncv/srlinux.py`, `src/ncv/policy.py`). The Cisco captures are the second-platform ones of
  2026-12-19, 2026-12-20, and 2026-12-22, and that day's link-stop and `r3-ssh` ones, on IOS XE only.
  In every one each neighbor sits on exactly one link, all in area 0. Not verified on a device: one
  router id on two links, a multi-area adjacency, a virtual or sham link, the same link name in two
  VRFs, and IOS 15.9 or NX-OS in this shape. Those rest on Genie 26.8's Ops model and its own test
  data (see "PR #25, OSPF neighbors keyed by interface"), and for SR Linux on made-up answers. The
  next-run predictions in `scripts/lab` assume a physical interface keeps the name the intent gives
  it. A rule that names no `interface` passes when a neighbor's entry is gone from one of two links
  while the other is FULL.
- **SSH has read two devices.** On 2026-12-23 it read a shared switch twice, at its public address
  (PR #61), and no other path to that switch was tried. On 2026-12-22 `r3-ssh` captured R3, a
  Catalyst 8000V, over the console and then over SSH, and the two hold the same data. That is one
  image at one address, from one collector, on a router the lab scripts gave its key, address, and
  user. The `ssh-path` run, which would read R1 and R2, cannot run in this sandbox: their management
  addresses gave no answer on 2026-11-21, and on 2026-12-19, 2026-12-20, and 2026-12-22 they
  answered ping, accepted TCP port 23, and refused port 22. Each time the routers reported SSH
  disabled with no host keys. Turning it on is a configuration change no lab script makes, and ncv
  must not make it.
- **Most of the sanitizer's rules have met no capture.** PRs #23, #24, and #57 wrote them from Cisco's
  pages, or search summaries of them, and tried them on made-up lines only. Those that have met a real
  line since: `license udi pid C8000V sn` and a certificate body that is not self-signed, both on
  2026-12-19, SR Linux's marked hashes and PEM bodies, on 2026-12-23 (PR #49's rules), and, on the shared
  switch of that day, the key of a `tacacs server` block and the user of the last configuration change.
  No rule takes out an address: two of that switch's were taken out by hand (PR #61).
  Still not caught: a plaintext secret under a keyword no rule names, or under a rule's keyword
  where the rule does not look for it. These were run and passed: `ip ftp password <password>`,
  `mpls ldp neighbor <address> password <password>`, `ip nhrp authentication <string>`, and
  IS-IS's `isis password`, `area-password`, and `domain-password`. Also not caught: under a
  keyword no rule names, a type 7 string of digits only (about one four-character password in
  seven gives one) and a type 6 string that does not end in `AAB`; a type 4 hash; the first word
  of a secret when that word is a single digit and more words follow; and any key the platforms
  not yet captured write in a form of their own. No rule knows a person's name: a user name, a
  description, a banner, a host name, or the comment of an SSH key in an SR Linux configuration stays.
  A rule also replaces free text that follows its words, as in a description. Read every new
  capture's configs before publishing it, line by line for a platform no capture has come from yet or
  a device others share.
- **What a pcap summary's retransmission mark cannot say** (`scripts/lab/bgp_pcap.py`): since
  PR #33 it compares the bytes first seen at each position, so a segment that reuses positions
  with other bytes gets the `(overlap: ...)` mark and not `(retransmission)`. It still cannot
  mark a resend of bytes the capture never showed. And `(retransmission)` is what a resend
  looks like, not proof of one: a BGP KEEPALIVE is the same 19 bytes every time, so a new one
  at old positions reads the same. Since PR #37 a SYN or FIN is recorded at the number it
  uses, on a segment with payload too, so the same flag sent again alone is marked. Since PR #43 a
  FIN on payload has a mark of its own. A SYN sent again with bytes the capture had not shown gets no
  mark. Positions count as a signed 32-bit distance from a flow's first sequence number, so a segment
  2**31 or more past it is read as lying before it; two tests hold that edge. Since PR #37 no IPv4
  fragment is read: each is left out and counted, whatever its ports, and since PR #43 the line gives
  frame numbers. The tools read the outer IPv4 header under one VLAN tag at most, so a segment in a
  tunnel or under two tags is left out with no line. No published line carries the overlap mark or a
  FIN mark, no published frame is cut short or is a fragment, and no published SYN or FIN has payload,
  so those paths have met no capture. See "PR #33, pcap marks that compare bytes", "PR #37, pcap marks
  for flags, a byte position, and fragments", and "PR #43, pcap fragment frames, FIN marks, and floors
  that hold".
- **What ncv does not compare**: OSPF DR and BDR roles, TCP connections and ports, config lines
  no rule names, and devices the intent does not list. An interface's up or down state is
  compared only where an interface rule names `oper_status` (PR #29). Five recorded intents do: the
  2026-12-20 run's, the three of 2026-12-22, and the SR Linux one.
  Where no rule names it, the report lists a status that differs between the snapshots, as a
  note and not a finding (PR #31).
  On 2026-11-21 each of these changed with no finding: the roles swapped after recovery, R1
  Ethernet0/3 went down, sessions came back on new ports, the ACL lines appeared, and R2 lost
  three routes in the second-platform run. R2 has lost those three with no finding in every
  second-platform run since. Bryan's decision: the roles and the TCP connections stay out. A role swap
  after recovery is normal OSPF, and a new port after a reset is expected. If the question behind the
  second is "did a session reset between pre and post while Established in both", that is another rule
  (session uptime or a reset counter), and it waits for a lab because Genie's fields for it are not
  checked. The last two are not rules either: since PR #30 the report names them in its "Not checked
  by this intent" section, as a list of devices and a count of lines, and they give no finding.
- **What the report's config count cannot see** (`src/ncv/unchecked.py`): a line moved to
  another interface or block counts as nothing, because lines are trimmed and order is ignored;
  a changed value counts as one added and one removed; a banner line that starts with `!` is
  skipped with the comment lines; and in a sanitized capture a secret reads `<removed>` on both
  sides, so a changed password is invisible there. The three kinds of skipped line (blank,
  starting with `!`, and `Current configuration : <n> bytes`) come from IOS and IOS XE captures.
  The six SR Linux configs hold none of them. A config from another platform may hold other lines that
  change by themselves, and those would be counted until a capture shows them.
- **What the report's interface note cannot see** (`src/ncv/unchecked.py`): in the sandbox it ran on
  2026-12-20 and 2026-12-22 and listed no interface, because a status rule named each one that
  changed. In the SR Linux run it listed the subinterface `ethernet-1/1.0` on each router, as
  predicted. On a Cisco capture a listed interface, and on any capture the counters mark, have been
  seen by replay and on built snapshots only. A "not compared" line and a count above 0 of interfaces
  with no status have been seen on built snapshots only. An interface with no status in either
  snapshot is not listed, also when only one snapshot holds it, because ncv cannot tell whether it
  changed; since PR #34 the report counts those for each device. The note is about status, not about
  which interfaces exist: a new or removed interface is listed only when one side reports a status.
  Names match exactly, so an interface spelled two ways in the two snapshots is listed twice. A shut
  interface and a failed link both read `down`, and the note does not say the admin state. A device
  the intent does not list is not compared. The published captures hold `up` and `down` only, from IOS
  XE, IOS, and SR Linux. Since PR #44 an expect file can predict the notes, in `NOTE` lines. It cannot
  say that a report must have none, and the BGP VRF run still has no note prediction.
- **How GitHub renders a value in a report** (`src/ncv/report.py`): since PR #35 every value
  ncv read is a code span, so on GitHub it shows as the text it holds. Since PR #46 there is one
  exception: a run of more than 32 backticks is written in an HTML `<code>` element, because GitHub
  reads no fence longer than 80, and a renderer that takes no HTML would show the tags. A value made
  only of characters that show nothing reads `(blank name)` or `(blank)`. Tried through GitHub's
  Markdown API with made-up values, in both of its modes, on 2026-12-20 and 2026-12-22; the counts are
  in "PR #35, values as code spans" and "PR #46, report values in parts". What is left open. The API
  is not the site. One page GitHub serves was looked at on 2026-12-20, after the merge of PR #35 and
  signed out: the file view of `docs/artifacts/lab-2026-12-19-second-platform-cat8000v-post.md` on
  `main` showed 50 code elements, 9 table rows, 7 list items, and no link. It holds ordinary names
  only, so no page GitHub serves has shown a hostile value, and a job summary was not looked at. A
  code span that holds a colour gets a small swatch in the comment-style mode. No renderer but
  markdown-it-py 4.2.0 and 4.4.0 and that API was tried. The two versions read a padded span of white
  space other than U+0020 differently, and the writer follows CommonMark, as 4.4.0 and GitHub do.
- **`V_OPER` has six findings from devices.** In the sandbox: R1 `Ethernet0/3`, shut by the operator,
  on 2026-12-20 and again on 2026-12-22, and on 2026-12-22 R1 `Ethernet0/1`, shut, and R1 `Tunnel100`,
  a GRE tunnel that lost its route. In the SR Linux run: srl1's port, which was disabled, and srl2's,
  which lost its link because of that. Each came as predicted, and those of 2026-12-22 and 2026-12-23
  with the reason word for word where the expect file gives one. Not shown on a device: a failed link
  at a Cisco router, an interface marked deleted, a status other than `up` and `down`, and the
  prediction with an IOSv or an NX-OS R3. The one link CML stopped did not give a failed link: both ends
  read `up`.
- **What a connect soon after a refused enable password meets is known for one router.** On 2026-12-21
  `enable-check` printed its refusal line for R1 and R2 in three starts, and 46 to 48 s after a
  refusal both consoles were at their plain user prompt. On 2026-12-22 a start about two minutes after
  a refusal was accepted. That evening `enable-retry` asked R2 three times: 0 s and 20 s after a
  refusal the console was still at the open prompt, and the next connect about 3 s later was accepted;
  40 s after one it was accepted at once. Still open: when an open prompt ends by itself, what R2
  prints then, and what R1, R3, or another image does. One more limit: the check says "accepted" when
  Unicon got into enable mode, and Unicon tries the CML password after the enable one, so a router
  whose two passwords are the same would pass with a wrong `NCV_LAB_PASS`. The runs would pass on it
  too. See "PR #39, a refused enable password on real routers" and "PR #58, the 2026-12-22 evidence".
- **SR Linux has one recorded run** (`src/ncv/srlinux.py`): one version, 26.7.2, in two containers, one
  change, and a prediction that was not blind. SR Linux answers an empty object for a path that
  matches nothing. The collector stores the version it reads and does not check it, so a path renamed
  in another release could read as a lost neighbor. In 17 disable-and-enable changes of a port, one
  stray packet with an error came, and its cause is not known, so the intent allows 10. Not seen on a
  device: see "PR #59, the first recorded SR Linux run".
- **The change check has run on this repository only** (`docs/CHANGE-CHECK.md`): on GitHub it has
  passed a folder, said it had nothing to check, and failed two folders made to fail. Not tried: a call
  from another repository, and a pull request from a fork.
- **A small bug, left alone:** an intent that holds `version: !!int ""` makes `ncv diff` stop with an
  `IndexError` from PyYAML and exit 1, where the README promises 2 for an intent it cannot read.
- **The README's animation has not been seen on GitHub's own page.** That it plays there is inferred
  from the headers GitHub sends. It was watched in Chromium only.

What the 2026-11-21 sessions settled among the assumptions PR #16 listed as most likely to differ
from each prediction:

- **Probe**: all three answers came back definite, and CML lists R1 Ethernet0/3 as not connected.
  The per-node image still prints as `unknown`.
- **OSPF dead timer**: after the inbound ACL went on, R2's Hellos stayed on the wire and R1 lost
  its neighbor; Genie reported R2's neighbor in `init` rather than leaving it out; and CML
  accepted `ip proto 89` as a capture filter.
- **iBGP**: both sessions were out of Established at the poll at 13:12:50, inside `wait-ibgp-down
  60`, and Genie labeled the routes `ospf` and `bgp`.
- **BGP VRF**: IOL accepted the dot1Q subinterface, the CML link carried the VLAN 100 tag and the
  link capture kept it, and Genie filed the VRF neighbor under vrf NCV.
- **SSH path**: the management addresses gave no answer on port 22 within 3 s, and the routers
  report SSH disabled with no host keys. Whether their SSH server would accept the client's key
  exchange and host key algorithms was not reached.
- **Second platform**: the sandbox has all three images, with 29783 MiB free before the IOSv run;
  this login may add nodes; CML kept a day-0 configuration sent as one string; CML linked R1 while
  it ran; `add-r3`'s poll saw the IOSv R3 BOOTED after 181 s; and the IOSv R3's interface
  stayed up when R1 shut its end, so there was no tenth finding. For NX-OS, `add-r3` printed R3
  BOOTED after 483 s, but CML's events put that state 478 s after STARTED, at the node
  definition's 480 s boot timeout: R3's virtual machine never loaded NX-OS. The IOSv R3's BOOTED,
  177 s after STARTED in CML's events, most likely came from its node definition's 180 s timeout
  too; that is inferred from the timing only.
- **The session script**: it drove three real sessions (see "PR #16, one login for a whole
  session").

What the 2026-12-19 session settled:

- **Probe**: the management addresses answer ping and accept TCP port 23, and refuse port 22. R1
  Ethernet0/3 was free again, and CML still lists the three images.
- **Catalyst 8000V**: the controller had 29896 MiB free and the node asks for 4096 MiB; CML kept
  the day-0 configuration; `add-r3`'s poll first saw R3 BOOTED at 151 s, before the node
  definition's 250 s timeout, with a boot line in its console log; the console was at `R3>`, and
  `enable` asked for no password; no first-boot dialog appeared; R3's first data port is
  `GigabitEthernet1`; and R3's interface stayed up when R1 shut its end, so there was no tenth
  finding.
- **IOS XE connects**: `operating_mode=True` kept Unicon from sending `show version | include
  operating mode` on real IOL and Catalyst 8000V consoles, and the guard let all nine connects
  through.
- **OSPF by interface**: Genie listed each neighbor under the physical link the intent names,
  `Ethernet0/3` on R1 and `GigabitEthernet1` on R3, so the next-run prediction's paths held.
- **The sanitizer**: its `license udi` rule and its certificate rule did their work on a real
  Catalyst 8000V config.
- **The session script**: it drove a fourth real session.

What the 2026-12-20 session settled:

- **The status rule**: it gave its first finding from a device, the one predicted.
- **The notes**: a lab session's reports hold them and its log printed them. The interface
  note read `none`.
- **`enable-check`**: R1 and R2 accepted the password. No router refused.
- **`add-r3`'s count**: 11670 characters beside the boot line, for one Catalyst 8000V boot.
- **The reset**: it found what the 2026-12-19 session had left on R1 and R2, and removed it.
- **The session script**: it drove a fifth real session, in one start.

What the 2026-12-21 check settled:

- **A refusal by `enable-check`**: on R1 and R2 it printed its refusal line, and the session
  stopped with `the enable check failed (see the lines above); nothing ran`.
- **What a refusal leaves**: 46 s and more after one, the console was at its plain user
  prompt. The password prompt and the errors a mock gave were not seen.
- **A transcript's line endings**: CR LF for the device's lines, LF for Unicon's own.

What the 2026-12-22 session settled (`fixtures/lab-2026-12-22`):

- **The admin state**: every capture holds `enabled` and `captured`. One report showed both endings of
  a `V_OPER` reason, on a shut interface and on a tunnel that lost its route.
- **The `NOTE` and `WHY` lines**: each run's log checked them against the report the run had just
  written, and all came as predicted.
- **SSH**: R3 took its key line from the day-0 configuration, port 22 was open, and ncv's capture over
  SSH holds the same data as the console one.
- **A stopped CML link**: CML calls the state `STOPPED`, both ends stay `up`, and only the adjacency and
  route rules see it.
- **`add-r3`**: it linked R3's management interface to the lab's switch, printed 12896 characters beside
  the boot line, and read CML's packet counts.
- **A retry soon after a refusal**: on R2, not at 0 s or 20 s, at the next connect about 3 s after
  those, and at once at 40 s. Earlier that evening R1 and R2 had accepted the password in a start
  about two minutes after a refusal.
- **The exit trap**: it kept 55 masked extracts on its first real session.
- **The connect guard**: it refused none of 23 connects, one of them over SSH, nor of 6 more in the
  second start at 23:49, the first with PR #53's change.
- **The session script**: it drove a sixth real session, eight steps in 26 minutes, and a short one
  after it.

What the SR Linux run of 2026-12-23 settled (`fixtures/srlinux-2026-12-23`):

- **A second brand**: the rules and the report read a Nokia SR Linux capture unchanged.
- **The prediction**: the 13 findings, 3 notes, and 2 reasons came, and it was not blind.
- **A lost link**: srl2's port read `down` with its admin state enabled, since the far end was disabled.
- **The interface note**: a run's own report listed an interface for the first time.
- **The sanitizer**: its rules for marked hashes and PEM blocks did their work on a capture to publish.
- **Read-only**: neither router's last configuration change moved during any capture.

A run that came out as predicted is published as PRs #17, #27, #36, and #58 did, by "Publishing a
run" in `scripts/lab/README.md`, which has every step: sanitize its captures into
`fixtures/lab-<date>/<run>` with `scripts/lab/sanitize_capture.py`, read them, put its intent and its
expect file beside them with a `SOURCE.md`, add the run to `scripts/render_artifacts.py` and the tests
that replay it, and update the pages that count or list the runs, this file and "Claims match the
evidence" among them. An SR Linux run goes under `fixtures/srlinux-<date>`, by the same heading in
`scripts/lab/srlinux/README.md`, as PR #59 did. If the run saved a packet capture, copy it by hand after
checking that it holds only lab addresses, as PR #15 published the hold-timer pcap;
`sanitize_capture.py` does not copy it. A run that did not come out as predicted is published the same
way, with what happened: its `SOURCE.md` and the README say which part of the prediction was wrong, and
the expected file stays as the prediction that was made.

Still open from the design review and the examination of PR #16's branch, which nothing since has
settled:

- Whether CML allows two captures on one link at once; no run has tried. The
  capture exit trap stops a capture a run leaves behind after an ordinary early exit, but not
  after a killed shell or a VPN drop.
- Whether `show vrf` lists NCV while IOS is still deleting it; the BGP VRF run's own reset found
  no NCV to wait for.
- `SENDLINE_AFTER_CRED` for R1 and R2 in `testbeds/cml-console.yaml.example`. It was verified
  offline to clear a leftover `Password:` prompt, a possible second cause of the 2026-11-20
  `CredentialsExhaustedError` failures, and not adopted there, because the published path works
  without it. No example testbed sets it now: the NX-OS R3 entry in
  `testbeds/cml-console-r3.yaml.example` dropped it in PR #18, because it
  presses return before the guard has seen the device's prompt.
- The exit trap warns when a password value appears in a run log. A short or common password also
  matches ordinary text, whatever the lab, and since PR #38 the warning says so. A log with no warning
  is not proved clean: the scan cannot see a value that a tool split or encoded.

What became of the ideas the reviews had left. They stood here in four lists. On 2026-12-22 Bryan
asked for three of them to be built, 31 ideas (step 14 of "The steps so far"), and all are done or
dropped:

- *Bryan's call*, six, all built: the policy id as code and a finding's path in parts (PR #46), a
  prediction that covers the notes (PR #44), each device's capture times (PR #45), and the 2026-12-19
  console extracts and three comments in recorded files (PR #41).
- *Waits for a lab*, seven, all built: the admin state (PR #45), the line for a console at a
  password prompt, the timed retry after a refusal, the masked extracts, and the packet check (PR
  #47), and the check of the expect file's OSPF lines before any login (PR #44). The seventh, an
  always-on sandbox, was prepared in PR #57 and read in PR #61, on IOS XE and not on NX-OS.
- *Small and still open*, eighteen, seventeen of them built: seven for the report (PR #46), six for the
  pcap tools and their tests (PR #43), and four for the intent loader and the lab scripts' tests (PR
  #44). Dropped: the connect guard's sentences for 2026-12-20, because that session's transcripts are
  gone (PR #41).

Looked at and left, each for its reason:

- An expect line that can hold a path with a space, for a finding on a virtual link. It would
  loosen the three-field check that catches typos, and no run has such a finding. From PR
  #25's review.
- A summary of the `{"interfaces": ...}` evidence in `render_artifacts.py`. No published
  report holds a rule that names no interface. From PR #25's review.
- A mark per BGP message in place of one per segment. It rewrites the published summaries and
  answers no question a run has asked. From PR #26's reviews.
- The lab chart's two sentences built from `LAB_RUNS`. A tenth run that adds R3 overflows the
  chart's line, so a person rewrites it anyway. PR #34 added a test that fails until both
  sentences are reread. From PR #27's reviews.
- A shorter generic line for a refused login, Unicon's first line and the chain's type names
  without the quoted output. It would lose Unicon's own summary. From PR #28's reviews.
- The other runs' intent and expect files checked by `run-session.sh` before its prompts.
  Their paths live in their own scripts, and a copy in `run-session.sh` would be a second
  place to keep in step. From PR #28's reviews.
- The names of the interfaces with no status in `report.json`, not only their count. A new
  key changes every published `report.json`, and `fixtures/lab-2026-12-20/SOURCE.md` says the
  run's own `report.json` is byte for byte the published one. From PR #34's reviews.
- `markdown-it-py` pinned. The suite passes on 4.2, which the WSL lab environment has, and on
  4.4, which Windows and CI have, so a pin would only put the lab environment out of range.
  From PR #34's reviews.
- A password scan that gives fewer false warnings for a common word. Every design tried could
  miss a real leak, so only the warning's words changed (PR #38). From PR #32's reviews.
- The second reading extended from the `V_OPER` rows to every reason form. It would be a
  second implementation of every policy, and the 17 pinned wordings with hostile values
  already hold the reasons. From PR #35's reviews.

The list is as it was written on 2026-12-21. One reason in it has aged: since PR #46 the 2026-12-20
run's own `report.json` equals the published one only once `why_parts` is taken out, and that
`SOURCE.md` says so. A new key would still change every published `report.json`.

Ideas nobody has asked for, the best of what the reviews of PRs #41 to #59 left. None is owed:

- Exit 2, not a traceback and exit 1, for an intent that holds `version: !!int ""`.
- Have the SR Linux collector name, or refuse, a version it was not written from.
- A dry start of the always-on run: ask the four questions, check the port, and send no login.
- Seconds in the always-on run's stamp, so that two starts in one minute never share a folder.
- Run `raw_learn.py` on an NX-OS R3 before its first capture, to keep an answer Genie cannot read.
- Refuse, before any login, an expect line whose first word is no policy id (`NOTES` for `NOTE`).
- A `NOTE none` line, for a prediction that the report has no notes.
- Look for a failed link at a Cisco router in CML: stop the R3 node, or delete the link. Neither was tried.
- End the link-stop run with a `restored` capture, so that no run is an exception.
- Say the admin state in the report's note on interfaces whose status changed.
- Pin both GitHub actions to full commit hashes, in both workflows.
- Give `change-check` inputs for the folder name and the Python version, and support a merge queue.
- Write the Unicon tests' transcripts under `tmp_path`, not `/tmp`, where a session looks for its own.
- One definition of a published run for all tests, so that no test passes a new run by in silence.
- Publish the 2026-12-22 session's logs, read and masked, so that tests can hold the step times.
