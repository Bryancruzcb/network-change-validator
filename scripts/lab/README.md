# Lab scripts

The operator side of the 2026-09-12, 2026-09-18, 2026-11-20, 2026-11-21, 2026-12-19,
2026-12-20, and 2026-12-22 lab runs, kept here so the evidence under `fixtures/lab-*` can be
reproduced and its sanitization rerun. They are written for the Cisco DevNet "Cisco Modeling Labs"
sandbox and its preloaded `default-lab` (R1 and R2 joined on Ethernet0/1), for an isolated lab you
are authorized to use, and they are deliberately outside `ncv`: `ncv` never pushes configuration,
and these scripts do. They set each run up, make the one planned change the captures are meant to catch, and
`labctl.py reset` removes what they added. One more thing changes the lab itself rather than a
router's configuration: `cml_lab.py add-r3` adds a third router and its link to `default-lab` for
the second-platform run, and `cml_lab.py remove-r3` takes them out again. The link-stop run also
stops that link for a few minutes.

[srlinux/](srlinux/README.md) is a lab of its own: two Nokia SR Linux routers in containers on one
PC, with no sandbox and no VPN. It has its own run script, intent, and prediction, and one recorded run,
in `fixtures/srlinux-2026-12-23`. `run-always-on.sh` reads a third kind of device, one that Cisco shares with
everyone. It made two captures, in `fixtures/always-on-2026-12-23`, which are no run. The rest of this page is
about the Cisco lab, and "published" and "recorded" mean that lab's runs.

| Script | What it does |
|---|---|
| `run-lab.sh` | The static-route run in one command: pre capture, no-change check, `shutdown` on R1 Ethernet0/1, post capture and compare, `no shutdown`, restored capture and compare. |
| `run-ospf.sh` | The OSPF run: sets up OSPF area 0 on the R1-R2 link, waits for FULL, then the same sequence, waiting for both neighbor entries to clear before the post capture. |
| `run-bgp.sh` | The BGP run: sets up eBGP between R1 and R2, waits for Established, then the same sequence around `neighbor 1.1.1.2 shutdown` on R1. |
| `run-bgp-holdtimer.sh` | The hold-timer run: eBGP with a 9 s hold time, then the same sequence around an inbound ACL on R1 that drops BGP from R2. |
| `run-ospf-deadtimer.sh` | The OSPF dead-timer run, recorded on 2026-11-21 (`fixtures/lab-2026-11-21/ospf-deadtimer`): OSPF with a 1 s hello (so a 4 s dead interval), then the same sequence around an inbound ACL on R1 that drops OSPF from R2, with a packet capture of `ip proto 89`. It sources `_lib.sh` and exits 0 only when every comparison exits as predicted and the change comparison finds exactly the findings, and the note, its `expect-*.txt` file predicts. |
| `run-ibgp.sh` | The iBGP run, recorded on 2026-11-21 (`fixtures/lab-2026-11-21/ibgp`): iBGP between the routers' loopbacks, which reach each other only over OSPF, then the same sequence around the dead-timer run's OSPF ACL on R1, with a packet capture of `ip proto 89 or tcp port 179`. It sources `_lib.sh` and exits 0 only when every comparison exits as predicted and the change comparison finds exactly the findings, and the note, its `expect-*.txt` file predicts. |
| `run-bgp-vrf.sh` | The BGP VRF run, recorded on 2026-11-21 (`fixtures/lab-2026-11-21/bgp-vrf`): the hold-timer run's eBGP session plus a second one to the same peer address in vrf NCV on the dot1Q subinterface Ethernet0/1.100, then the same sequence around `shutdown` on R1's subinterface, with a packet capture of `tcp port 179 or (vlan and tcp port 179)`. It sources `_lib.sh` and exits 0 only when every comparison exits as predicted and the change comparison finds exactly the findings in its `expect-*.txt` file. |
| `run-admin-state.sh` | The admin-state run, recorded on 2026-12-22 (`fixtures/lab-2026-12-22/admin-state`): R1 gets a GRE tunnel, Tunnel100, whose route to its destination is Ethernet0/1's, then the same sequence around `shutdown` on R1 Ethernet0/1, so that one capture holds an interface the operator shut and one nobody shut, both down. It sources `_lib.sh` and exits 0 only when every comparison exits as predicted and the change comparison gives exactly the findings, the reasons, and the note its `expect-*.txt` file predicts. It ends with `labctl.py reset`, so no tunnel is left. |
| `run-second-platform.sh` | The second-platform run, recorded on 2026-11-21 with R3 on IOSv (`fixtures/lab-2026-11-21/second-platform-iosv`) and on 2026-12-19 with R3 on Catalyst 8000V (`fixtures/lab-2026-12-19/second-platform-cat8000v`), and again on 2026-12-20, with a status rule on R1 Ethernet0/3 (`fixtures/lab-2026-12-20/second-platform-cat8000v`), and on 2026-12-22, with a management address on R3 too (`fixtures/lab-2026-12-22/second-platform-cat8000v`); an NX-OS attempt on 2026-11-21 stopped before any capture: `run-second-platform.sh nxosv9000\|cat8000v\|iosv` adds R3, a router of that platform, with `cml_lab.py add-r3`, links it to R1 Ethernet0/3, sets up OSPF and eBGP between R1 and R3, then the same sequence around `shutdown` on R1 Ethernet0/3, captured on all three routers. It reads every platform's intent and prediction for its next run from `scripts/lab`. It refuses an unknown platform, a testbed whose R3 has another `os`, or a platform whose intent or `expect-*.txt` file is missing, cannot be read, or does not match the other (`check_inputs.py`), before asking for any login. It sources `_lib.sh`, exits 0 only when every comparison exits as predicted and the change comparison finds exactly the findings, and any notes, its platform's `expect-*.txt` file predicts, and leaves R3 in the lab. |
| `run-ssh-path.sh` | The SSH path run, prepared and not run (the 2026-11-21 probe found port 22 silent on both management addresses, and the 2026-12-19, 2026-12-20, and 2026-12-22 probes found it refused): captures the routers through the console server and then over SSH to their management addresses, and expects `compare_captures.py` and `ncv diff` against the shipped lab's intent to find no difference between the two. It exits 4, a result rather than a failure, when the management addresses do not both accept TCP port 22. Its only change to the lab is `labctl.py reset`. |
| `run-r3-ssh.sh` | R3 over SSH, whose two captures of 2026-12-22 hold the same data (`fixtures/lab-2026-12-22/r3-ssh`): right after a Catalyst 8000V second-platform run, it captures R3 through the console server and then over SSH to its management address, 10.10.20.190, and expects `compare_captures.py` and `ncv diff` against `intent-r3-ssh.yaml` to find no difference between the two. It stops before it types a password at that address when CML shows no link on R3's management interface, and exits 4, a result rather than a failure, when the address does not accept TCP port 22. It configures nothing and has no reset. |
| `run-link-stop.sh` | The link-stop run, recorded on 2026-12-22 (`fixtures/lab-2026-12-22/link-stop`), and optional in a session: after a Catalyst 8000V second-platform run, CML stops the link between R1 and R3 and no router gets a command. On that day both ends still read up. It checks its testbed and files before asking for any login, takes a pre and a post capture, and checks the change comparison against `expect-link-stop.txt`. Once it has asked for the stop, every way out starts the link again. |
| `run-always-on.sh` | The always-on run, made once, on 2026-12-23, on a shared Catalyst 9000v (`fixtures/always-on-2026-12-23`): `run-always-on.sh nxos\|iosxe` captures one of Cisco's always-on DevNet sandboxes twice over SSH, a little apart, and compares the two. It is not a run of the CML lab: it needs no VPN, `run-session.sh` has no name for it, and it configures nothing (see "An always-on sandbox"). |
| `probe.sh` | The read-only probe: from this machine, the VPN route, a TCP test of ports 22 and 23, and a ping to both management addresses; then `cml_lab.py inspect`; then `labctl.py probe` on both routers; then three answers, each with the line it came from. It changes nothing on any device or in CML. |
| `run-session.sh` | A whole session with one login: `run-session.sh [name ...]` checks every name and the VPN, asks for the logins once (the routers' SSH login only when `ssh-path` is named), checks the CML login with `cml_lab.py check-login` and the enable password with `labctl.py enable-check`, then runs `probe`, `ospf-deadtimer`, `ibgp`, `bgp-vrf`, `admin-state`, `ssh-path`, `second-platform:<platform>`, `r3-ssh`, `link-stop`, `reset`, `remove-r3`, or `enable-retry` in the order given (by default `probe ospf-deadtimer ibgp bgp-vrf reset`), and ends with a table of each run's exit status, what it means, and where its log is. On every way out after the logins, its exit trap keeps masked extracts of the session's console transcripts with `keep_transcripts.py`. Before any prompt it also checks the testbed file each named run needs and, for `second-platform:<platform>` and `link-stop`, that the run's intent and `expect-*.txt` file exist, can be read, and match (`check_inputs.py`). `reset`, `remove-r3`, and `enable-retry` run `labctl.py reset`, `cml_lab.py remove-r3`, and `labctl.py enable-retry` with the logins it asked for. It drove the three sessions of 2026-11-21 and the sessions of 2026-12-19, 2026-12-20, and 2026-12-22. |
| `capture.sh` | One capture (`pre`, `post`, or `restored`) for a run driven by hand. |
| `change.sh` | The planned change by hand: `apply` shuts R1 Ethernet0/1 and `undo` brings it back; `bgp-apply` shuts the R1 peer and `bgp-undo` brings it back; `holdtimer-apply` adds the BGP ACL and `holdtimer-undo` removes it; `deadtimer-apply` adds the OSPF ACL and `deadtimer-undo` removes it; `vrf-apply` shuts R1 Ethernet0/1.100 and `vrf-undo` brings it back; `r3-apply` shuts R1 Ethernet0/3, the link to R3, and `r3-undo` brings it back. |
| `_lib.sh` | Sourced, not run: what new run scripts share. `lab_init` checks the VPN and the testbed file, asks for each login that is not set (through `lab_vpn_up` and `lab_logins`, which `run-session.sh` uses too) (again until it is not empty, and without `bash -x` printing it; the routers' SSH login too when the testbed names `NCV_SSH_PASS`), sets the capture and report paths (`NCV_STAMP` fixes the stamp), and installs an exit trap that stops a packet capture an early exit left running and then, on every exit, warns if a password value reached the log (`lab_warn_if_log_holds_a_password`, which `run-session.sh` calls too, from an exit trap of its own). Then `step`, `ctl`, `cap`, `cml`, `snap`, `compare`, `lab_reset` (stops the run when `labctl.py reset` fails, naming `run-session.sh reset` as the way to retry it), `cap_start` and `cap_stop`, `expect_exit` and `expect_findings` (which then prints the report's "Not checked by this intent" section through `lab_report_notes`), `lab_tcp` (a 3 s TCP test whose four outcomes are `open`, `refused`, `unreachable (<bash's reason>)`, and `no answer in 3 s`), `lab_takes_no_arguments` (`-h` prints the script's header and exits 0, any other argument exits 2), `lab_testbed_os`, `lab_r3_testbed_fits`, and `lab_second_platform_files` (the R3 testbed and second-platform file checks `run-second-platform.sh` and `run-session.sh` share; the file check, `lab_inputs_fit`, runs `check_inputs.py`), `lab_link_stop_fits` (the same two checks for `run-link-stop.sh`), `lab_not_reachable` (exit 4: the devices cannot be reached on the path a run tests), and `lab_finish`, which ends a run with exit 0 when every comparison gave its predicted exit and the change comparison its predicted findings, and notes where the file predicts them, and 3 when one did not. The four runs recorded before `_lib.sh` existed keep their own copy, since they reproduce recorded runs. |
| `check_findings.py` | Compares a report's findings, as (policy, device, path), with the expected file, and, when that file holds them, its `WHY` lines with the reasons of the findings they name, word for word, and its `NOTE` lines with the report's "Not checked by this intent" notes: exit 0 when they are the same, 1 with a `missing:` or `unexpected:` line for each difference, 2 on bad usage or input it cannot read. `_lib.sh`'s `expect_findings` runs it. |
| `check_inputs.py` | Reads a run's intent with ncv's loader and its expect file with `check_findings.py`'s reader, then checks that each OSPF line that names an interface is a path the intent's rules give, and contacts nothing: exit 0 when both can be read and match, 2 with one line for each file that cannot be read or for a pair that does not match, naming the file and the reason and quoting nothing from it. `_lib.sh`'s `lab_inputs_fit` runs it before any login. |
| `compare_captures.py` | Whether two snapshots hold the same data: exit 0 when they do, 1 with a `<section>.<path>: <a> != <b>` line per difference (at most 40, then the count), 2 on bad usage or a section file it cannot read. It ignores `SOURCE.json` and `raw/`, compares running configs line by line, and never prints a config line that may hold a secret. |
| `expect-ospf-deadtimer.txt`, `expect-ibgp.txt`, `expect-admin-state.txt`, `expect-link-stop.txt`, `expect-second-platform-<platform>.txt` | The predicted findings of each run's next change comparison, one `<policy> <device> <path>` per line, written before any capture exists. A path cannot hold a space, so a finding at a virtual or sham link, whose name holds one, cannot be written here. A line such as `NOTE R1 config +1 -0` predicts one note of the report's "Not checked by this intent" section, here one config line added on R1 that no rule names; `check_findings.py` lists the other forms. A file with one `NOTE` line predicts every note, and a file with none predicts findings only. A line `WHY <policy> <device> <path> <reason>` gives the reason of one finding the file predicts, word for word; of the files here only the admin-state one holds any. Every file here holds `NOTE` lines but the nxosv9000 one, since no NX-OS capture shows what R3's notes would be. New captures key OSPF neighbors by interface, so each file is its recorded run's prediction with every OSPF path at the interface the intent names (for nxosv9000 and cat8000v, the IOSv run's, with R3's own interface). Each second-platform file also predicts `V_OPER R1 interface.Ethernet0/3.oper_status`, from its intent's status rule: ten findings where the 2026-11-21 and 2026-12-19 runs predicted and gave nine. The Catalyst 8000V runs of 2026-12-20 and 2026-12-22 predicted and gave the ten. With an IOSv or NX-OS R3 that finding is checked on synthetic snapshots and by replay only. The run script checks its report against its file, and `tests/test_lab_scripts.py` reads the same file to pin the prediction and checks each OSPF line against the intent. A recorded run's prediction stays as made beside its evidence in `fixtures/lab-2026-11-21/`, `fixtures/lab-2026-12-19/`, `fixtures/lab-2026-12-20/`, or `fixtures/lab-2026-12-22/`. |
| `intent-second-platform-<platform>.yaml` | The intent each platform's next second-platform run reads. For cat8000v it is the intent the 2026-12-20 and 2026-12-22 runs read, whose copy stays beside each run's evidence. The link-stop run reads the cat8000v one too. For iosv it is the recorded run's intent with one line added: `oper_status: up` on R1's Ethernet0/3 rule. The nxosv9000 one is a draft, written from Genie's NX-OS data with no capture to copy from, and names the same status. Each may be corrected before a run, never after one. |
| `raw_learn.py` | Reads one device once, through the connect a capture uses, and keeps for each feature every command Genie sent, the raw answer, and Genie's data, with the login values and the secrets `sanitize_capture.py` knows masked. It says which features ncv can capture; exit 0 when at least one and the running config can be. When a login value is still in the masked text it keeps nothing. `run-always-on.sh` runs it before its first capture, since a failed `ncv snapshot` keeps nothing. |
| `intent_from_snapshot.py` | Writes an intent that says "stay as this snapshot is": each interface that reads up or down, each neighbor that is FULL or Established, and the first 40 routes a device has of its own. It writes no config rule, since a config line can hold a secret. `run-always-on.sh` uses it on a device nobody here set up. |
| `sweep.sh` | `sweep.sh <word> [<word> ...]` searches the repository for sentences a published run may have made false: each word given (the old count word and its ordinal) as a whole word, and a fixed list of phrases, in any case, untracked files included, leaving out `HANDOFF.md`, the SVGs under `docs/artifacts`, and itself. Exit 0 with the hits, or with `no hits`; 2 on bad usage; any other failure of `git grep` passes through. See "Publishing a run", step 11. |
| `labctl.py` | The lab actions the scripts above call: `setup-ospf`, `shut`, `noshut`, `wait-full`, `wait-gone`, `setup-bgp`, `bgp-shut`, `bgp-noshut`, `wait-bgp-up`, `wait-bgp-down`, `setup-bgp-fast`, `check-hold-time`, `bgp-block`, `bgp-unblock`, `setup-ospf-fast`, `check-dead-time`, `ospf-block`, `ospf-unblock`, `wait-ospf-lost`, `setup-ibgp`, `wait-ibgp-up`, `wait-ibgp-down`, `check-ibgp-hold-time`, `wait-vrf-gone`, `setup-vrf`, `wait-vrf-bgp-up`, `wait-vrf-bgp-down`, `check-vrf-hold-time`, `vrf-shut`, `vrf-noshut`, `setup-r3-link`, `wait-r3-up`, `wait-r3-down`, `r3-shut`, `r3-noshut`, `setup-tunnel`, `wait-tunnel-up`, `wait-tunnel-down`, `reset`, which removes what these scripts add from both routers, `probe`, which only reads, `enable-retry`, which gives R2 made-up enable passwords on purpose to time a retry (see "What a retry soon after a refusal meets"), and `enable-check`, which asks each router for the enable password by sending disable and then enable and first ran against the lab on 2026-12-20, where R1 and R2 accepted the password. `enable-check` first met a refusal on real routers on 2026-12-21, when the routers refused the enable password in three starts. When a router refuses the enable password, or its console was still at a password prompt from an earlier refusal, every command says so in one line and exits 1 (see "A whole session with one login"). The R3 commands touch R1 alone: R3 is configured only by the day-0 configuration cml_lab.py gives it when it adds the node. |
| `sanitize_capture.py` | Copies a run's stage directories (`pre/`, `post/`, `restored/`, or the SSH path run's `console/` and `ssh/`: each subdirectory holding a `config.json`) for publishing with passwords, keys, communities, and certificate bodies replaced and `raw/` left out. It exits 2 with its usage when the run holds no stage, and checks the source before it creates anything, so a refused run leaves no half-made destination; a certificate body with no `quit`, or a `-----BEGIN` block with no `-----END`, refuses the run the same way, by line number only. Besides the forms the sandbox routers carried, it knows the IOS, IOS XE, and NX-OS secret forms listed in its docstring, written from Cisco's documentation (the docstring names the two that rest on weaker sources), and under any other keyword it replaces a hash, a type 7 string that holds a letter, a type 6 string that ends in `AAB`, any quoted string after a `7` that stands alone as a word, and a long quoted base64 string after such a `6`. It also removes what lies between `-----BEGIN` and `-----END` markers, and the hashes whose mark is a word, such as `$y$`: SR Linux writes its secrets so, and on its captures of 2026-12-23 the two rules replaced three values and one certificate body in each configuration. A plaintext secret under a keyword it does not know still passes, as does a type 7 string of digits only there, so read every copy before publishing it. Of those forms three have met a capture: `license udi`, on the Catalyst 8000V R3 of 2026-12-19, where it removed the serial, and on the shared Catalyst 9000v of 2026-12-23 the key of a `tacacs server` block and the user that made the last configuration change. It keeps addresses, so two of that switch's were taken out by hand (`fixtures/always-on-2026-12-23/SOURCE.md`). The 2026-11-21 NX-OS attempt stopped before any capture. On the IOSv R3 of 2026-11-21 and the Catalyst 8000V R3 of 2026-12-19, its `username ... secret` rule replaced the `username admin` line, and on the Catalyst 8000V R3 its certificate rule removed the body of the `certificate ca 01` under `SLA-TrustPoint`. |
| `keep_transcripts.py` | `run-session.sh` calls it on its way out: it keeps masked extracts of the console transcripts Unicon wrote to `/tmp` during that session, in `output/lab/session-<stamp>-unicon` (see "The console transcripts a session keeps"). It masks every login value, hides what follows a password prompt, leaves out what a capture's commands printed, and applies `sanitize_capture.py`'s rules; then it checks its own result, and when a login value is still in it, it keeps nothing. It never changes or deletes a transcript. Standard library only. |
| `bgp_pcap.py` | Lists the BGP messages in a pcap of the lab link: TCP flags, each message by name, with NOTIFICATION error codes spelled out, and retransmissions. A segment is marked `(retransmission)` when all its payload bytes sit at sequence positions seen before on the same flow (VLAN, addresses, and ports) in the capture and equal the bytes first seen there, also when TCP resent them in a larger segment, and `(retransmission of N of M bytes)` when only some do. A segment with a byte that differs from the one first seen at its position is marked `(overlap: N of M bytes at positions seen before, D of them different, the first at byte K)` instead, where K counts the bytes of the segment's payload from 1. No published capture holds an overlap mark. A SYN or FIN without payload is marked `(retransmission)` when the same one came before at the sequence number it uses, also when it first rode on a segment with payload. A FIN on a segment with payload gets a mark of its own after the payload's: `(FIN seen before)`, or `(new FIN)` when the payload has a mark and the FIN was not seen. No published capture holds such a FIN. It stops with exit 2 at a frame the capture cut short. It reads no IPv4 fragment and ends with a line that counts the fragments of TCP and gives their frame numbers, when there are any. |
| `link_pcap.py` | One timeline of the OSPF packets and BGP segments in a pcap of the lab link: each OSPF packet by type (a hello's timers, DR, BDR, and neighbor list; a database description's flags; an update's LSA count) and each BGP segment as `bgp_pcap.py` shows it, tagged with its VLAN when it has one. It reads no IPv4 fragment and ends with a line for each of TCP and OSPF that counts its fragments and gives their frame numbers, when there are any. |
| `regen_summaries.py` | Checks or rewrites every published `summary.txt` with the tool that wrote it. Its table lists each `fixtures/lab-*/<run>-pcap` directory with that tool. `--check` exits 0 when each summary is what its tool reads from its `link.pcap`, and 1 naming each one that is not; without `--check` it rewrites only those. It exits 2, writing nothing, when a tool refuses a capture, a directory in the table has no `link.pcap`, or a `fixtures/lab-*/*-pcap` directory that holds a `link.pcap` is not in the table. |
| `cml_capture.py` | Starts and saves a packet capture of the R1-R2 link through the CML API (`start [--filter "<bpf expression>"]`, default `tcp port 179`, and `stop <file.pcap>`), with the CML login the run scripts already hold. |
| `cml_lab.py` | The CML side of the lab. `inspect [<output dir>]` and `check-login` only read: the inventory gives the controller's version, node and image definitions (with each node definition's boot timeout and boot lines), memory and CPU in use, and default-lab's nodes, interfaces, and links, ending with whether R1 Ethernet0/3 is free and which of `nxosv9000`, `cat8000v`, and `iosv` are available; after the login (a POST to `/authenticate`), every call is a GET, and configurations, notes, descriptions, canvas annotations, and VNC keys are dropped before anything is printed or saved. `check-login` exits 0 when CML accepts the login and 1 when it does not. `add-r3 <platform>` and `remove-r3` change the lab's topology: they add R3 with its day-0 configuration, link it to R1 Ethernet0/3, and boot it (`add-r3` then reads R3's console log once CML says it is `BOOTED`, and stops if that console is silent; last it says in one line how many packets CML counts from R3 on the link, which never stops it), or stop, wipe, and delete it and its links. A Catalyst 8000V R3 also gets a management link for SSH, whose failure is said in one line and never stops `add-r3`. `r3-management` only reads: it exits 0 when CML shows that link and 1 when it does not. `stop-r3-link` and `start-r3-link` stop and start the R1-R3 link, and exit 1 when CML does not then show the state asked for. `platform-os <platform>` prints the pyATS `os` R3's testbed entry needs, with no login and no call. |

Every recorded run keeps its intent beside its evidence
(`fixtures/lab-2026-09-12/intent-routes.yaml` and `intent-ospf.yaml`,
`fixtures/lab-2026-09-18/intent-bgp.yaml`, `fixtures/lab-2026-11-20/intent-bgp-holdtimer.yaml`, in
`fixtures/lab-2026-11-21/` `intent-ospf-deadtimer.yaml`, `intent-ibgp.yaml`,
`intent-bgp-vrf.yaml`, and `intent-second-platform-iosv.yaml`,
`fixtures/lab-2026-12-19/intent-second-platform-cat8000v.yaml`,
`fixtures/lab-2026-12-20/intent-second-platform-cat8000v.yaml`, and in `fixtures/lab-2026-12-22/`
`intent-admin-state.yaml`, `intent-second-platform-cat8000v.yaml`, and `intent-link-stop.yaml`; the
ones from 2026-11-21 on each have their run's predicted findings beside them as
`expect-<run>.txt`, kept as made). `intent-r3-ssh.yaml` sits beside the two captures of R3 of
2026-12-22, which are no run: it holds R3's rules of the Catalyst 8000V intent, and predicts two
exits of 0, so it has no expect file.

Every run script but two compares against that recorded intent, so a rerun on the same sandbox is
checked against the same rules. The two are the second-platform run and the link-stop run, which
uses its cat8000v intent. The second-platform run reads every platform's next intent from here in
`scripts/lab` (`intent-second-platform-<platform>.yaml`): for cat8000v, the intent the 2026-12-20
and 2026-12-22 runs used; for iosv, the recorded intent with R1's status added; for nxosv9000, a
draft, since no run on it is recorded. The predictions a rerun is checked against sit here too: new
captures key OSPF neighbors by interface, so `expect-ospf-deadtimer.txt`, `expect-ibgp.txt`, and
`expect-second-platform-<platform>.txt` for all three platforms hold the recorded findings with each
OSPF path at the interface the intent names, for example
`V_ADJ R1 ospf.interfaces.Ethernet0/1.neighbors.2.2.2.2`. The second-platform files add the `V_OPER`
finding of R1's status rule. `expect-admin-state.txt` and `expect-link-stop.txt` hold the lines the
2026-12-22 runs gave. The BGP VRF run has no OSPF finding and still reads its recorded
`expect-bgp-vrf.txt`.

## The BGP run

`run-bgp.sh` sets up eBGP between R1 (AS 65001, router-id 1.1.1.1) and R2 (AS 65002,
router-id 2.2.2.2) over the 1.1.1.0/24 link, each router advertising its own LAN, waits for
Established, takes the pre capture with `--features bgp,routing,interface`, and checks it
against the intent before anything changes. The static routes the lab ships with outrank the
learned prefixes, so the routing table does not change with the session. The planned change
is `neighbor 1.1.1.2 shutdown` on R1: an administrative peer shutdown rather than a link
shutdown, so both routers drop the session at once, the routes and interfaces stay
compliant, and the findings isolate the BGP path.

The script, the intent, and this table were written on 2026-09-17, before any BGP capture
existed, and `tests/test_lab_scripts.py` pinned the table on synthetic snapshots. The run on
2026-09-18 matched it (`fixtures/lab-2026-09-18/SOURCE.md`):

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (`neighbor 1.1.1.2 shutdown` on R1) | 1 | `V_ADJ` R1 neighbor 1.1.1.2, `V_ADJ` R2 neighbor 1.1.1.1, `V_DRIFT` R1 (the forbidden line is present) |
| pre vs restored | 0 | none |

## The hold-timer run

The BGP run ended the session with a command, so both routers knew at once. The hold-timer
run ends it the way a broken path does: nothing is shut down, BGP from R2 just stops reaching
R1, and R1 gives up when its hold timer runs out.

`run-bgp-holdtimer.sh` sets up the same eBGP session with `neighbor <peer> timers 3 9` on both
routers (a 3 s keepalive and a 9 s hold time, in place of IOS's 60 s and 180 s), waits for
Established, and runs `labctl.py check-hold-time`, which stops the run unless both sessions
negotiated the 9 s hold time. New timers apply only when a session starts, so use a fresh
reservation, or clear the session if BGP was already up. The no-change check then runs against
`intent-bgp-holdtimer.yaml`, which requires the timers line on both routers.

The planned change is `labctl.py bgp-block`, on R1:

    ip access-list extended NCV-BLOCK-BGP
     deny tcp host 1.1.1.2 host 1.1.1.1 eq bgp
     deny tcp host 1.1.1.2 eq bgp host 1.1.1.1
     permit ip any any
    interface Ethernet0/1
     ip access-group NCV-BLOCK-BGP in

The two deny lines cover both directions of the TCP session, since either router may have
opened it. An inbound ACL also filters traffic addressed to the router itself, so R1 never
sees R2's keepalives; R2 still hears R1. IOS stores the ACL with sequence numbers
(`10 deny ...`). The script, the intent, and this table were merged before the run (PR #13),
with the table pinned on synthetic snapshots in `tests/test_lab_scripts.py`. The run on
2026-11-20 matched it (`fixtures/lab-2026-11-20/SOURCE.md`):

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (the ACL on R1) | 1 | `V_ADJ` R1 neighbor 1.1.1.2, `V_ADJ` R2 neighbor 1.1.1.1 |
| pre vs restored | 0 | none |

No rule names the ACL, so unlike the BGP run there is no `V_DRIFT`: the adjacency rules have
to catch a cause the intent did not anticipate. The static routes still outrank the learned
prefixes, and dropped packets are not interface errors, so the route and counter rules should
stay compliant, and they did. The run also confirmed the two things only a run could: IOS
writes the timers line exactly as `neighbor 1.1.1.2 timers 3 9`, and `check-hold-time` read
the negotiated 9 s hold time from IOS XE 17.15's `show bgp ipv4 unicast neighbors`. The
sessions left Established within about ten seconds of the ACL going on and came back about
30 seconds after it came off. That run took no packet capture; a second run did (below).

### Packet evidence

ncv reads what the routers report. A packet capture shows what crossed the wire, which is the
other half of the story: the capture point is on the link, outside R1, so it also sees the
packets R1's ACL throws away.

The CML web UI can capture a link, but with the sandbox VPN running inside WSL a Windows
browser cannot reach it. So right before the change the script runs `cml_capture.py start`,
which logs in to the CML API with the CML login given at the prompts, finds the R1-R2 link of
`default-lab`, and starts a capture filtered to `tcp port 179`. At the end, `cml_capture.py
stop` saves `captures/bgp-holdtimer-<stamp>/link.pcap`, and the script runs

    .venv/bin/python scripts/lab/bgp_pcap.py captures/bgp-holdtimer-<stamp>/link.pcap

which prints one line per BGP segment: time, endpoints, TCP flags, and the messages, with a
NOTIFICATION's error code by name. If the capture cannot start, the run goes on without one;
`NCV_PCAP=0` skips it. The second run on 2026-11-20 captured this way and showed R1 sending
`NOTIFICATION 4/0 Hold Timer Expired`, about nine seconds after the last keepalive it could
have heard, and R2 sending none (`fixtures/lab-2026-11-20/SOURCE.md`); the BGP run's admin
shutdown would have shown `6/2 Cease: Administrative Shutdown`. `bgp_pcap.py` reads classic
pcap, which is what CML 2.7 returns; convert a pcapng with `editcap -F pcap`, which comes with
Wireshark. Open the same file in Wireshark to compare the two views. Publish a pcap only after
checking it holds nothing but lab addresses.

`bgp_pcap.py` and `link_pcap.py` refuse a capture that holds a frame the capture cut short. A
pcap record holds both the bytes captured and the frame's length on the wire. When the first is
smaller, the tool prints one line that names the frame and both lengths, and exits 2. A lab run
pipes the tool into `output/lab/<run>-<stamp>-pcap.txt` and goes on whatever it exits with
(`cap_stop` in `_lib.sh`, and `run-bgp-holdtimer.sh`), so after a refusal that file holds the
one refusal line. Both then log one step, "no packet timeline" from `cap_stop` and "no packet
summary" from `run-bgp-holdtimer.sh`, that gives the tool's exit and names that file. No
published capture holds a cut frame: each has a snap length of 65,535 bytes and no frame over
187. The refusal is for a pcap taken or trimmed by another tool.

Neither tool puts IPv4 fragments together. A fragment is a packet with its more-fragments flag
set or a fragment offset above 0 (RFC 791, section 3.1). A fragment after the first does not
begin with a TCP or OSPF header, and the first holds only part of its segment or packet, so no
fragment is read. Each is counted instead, and the report ends with one line for each protocol
that had any, such as `IPv4 fragments of TCP, whatever their ports, left out because this tool
does not put fragments together: 3 (frames 2, 3, 7)`. `bgp_pcap.py` counts fragments of TCP, and
`link_pcap.py` those of TCP and of OSPF. A TCP fragment is counted whatever its ports, since a
later one shows none, so the count can hold fragments that are not BGP. The exit code stays 0.
The frame numbers are Wireshark's: every frame of the file counts, from 1. The line gives the
first ten and then how many more there are. To list them all in Wireshark, use the display
filter `(ip.flags.mf == 1 || ip.frag_offset > 0) && ip.proto == 6 && !icmp`, with 89 in place of
6 for OSPF. The `!icmp` is there because an ICMP error quotes the header of the packet it
reports, and Wireshark reads the quoted header too. On 2026-12-22 TShark 5.0.0 listed the same
frames as the tools with this filter on two captures built for the check, with untagged and
VLAN-tagged frames. On a third, it listed more than the tools count: a TCP fragment carried
inside another IPv4 packet (IP in IP, and GRE) and one under two VLAN tags. The tools read only
the outer IPv4 header, under one VLAN tag at most, so they count neither. The filter has met no
lab capture. No published capture holds a fragment, so the fragment line is checked on frames
built in the tests only.

## The OSPF dead-timer run

The OSPF twin of the hold-timer run. The 2026-09-12 OSPF run ended the adjacency by shutting
the link, so both routers saw an interface go down. This run shuts nothing: OSPF from R2 just
stops reaching R1, and R1 gives up when its dead timer runs out.

`run-ospf-deadtimer.sh` first runs `labctl.py reset`, so a reused reservation starts from the
shipped configuration, then `setup-ospf-fast`: OSPF area 0 on the R1-R2 link as before, with
`ip ospf hello-interval 1` on Ethernet0/1 of both routers ahead of the `router ospf 1` lines,
so the adjacency forms with the fast timers. IOS then sets the dead interval to four hellos by
itself, 4 s in place of 40 s, and writes only the hello line into the running config, so no
dead interval is configured. After `wait-full`, `labctl.py check-dead-time` reads
`show ip ospf interface Ethernet0/1` on both routers and stops the run unless both report
Hello 1, Dead 4. The no-change check then runs against
`fixtures/lab-2026-11-21/intent-ospf-deadtimer.yaml`, which requires the hello line on both
routers.

The planned change is `labctl.py ospf-block`, on R1:

    ip access-list extended NCV-BLOCK-OSPF
     deny ospf host 1.1.1.2 any
     permit ip any any
    interface Ethernet0/1
     ip access-group NCV-BLOCK-OSPF in

The one deny line covers every destination R2's OSPF uses: the 224.0.0.5 and 224.0.0.6
multicast groups and R1's own address. The prediction, from RFC 2328 sections 10.3 and 10.5:
R1's inactivity timer for 2.2.2.2 runs out within about 4 s and R1 deletes the neighbor. R2
still hears R1, but R1's hellos stop listing 2.2.2.2, so R2 moves its neighbor 1.1.1.1 from
FULL to INIT and keeps it there while the ACL stands. That is why the script waits with
`wait-ospf-lost` (neither router has its peer FULL) and not `wait-gone`, which would never
finish. The link stays up, so no route in the intent changes (its routes are static and
connected), and dropped packets are not interface errors.

Predicted findings, pinned on synthetic snapshots in `tests/test_lab_scripts.py` and merged with
the script and the intent before the run (PR #16). The run on 2026-11-21 matched them
(`fixtures/lab-2026-11-21/SOURCE.md`):

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (the ACL on R1) | 1 | `V_ADJ` R1 neighbor 2.2.2.2 (gone), `V_ADJ` R2 neighbor 1.1.1.1 (listed, not FULL) |
| pre vs restored | 0 | none |

The next run's file also predicts the report's one note, `NOTE R1 config +4 -0`: the ACL's four
config lines, which no rule names. It comes from a replay of the 2026-11-21 captures.
This note prediction has not run in a lab.

On 2026-11-21, R1's neighbor 2.2.2.2 was gone and R2 still listed 1.1.1.1 on Ethernet0/1, as
`init`. Interfaces kept their status and zero error counters, the routing tables did not
change (this OSPF carries only 1.1.1.0/24, connected on both routers), and no rule names the
ACL lines in R1's post config. The restored comparison gave 0 findings, but the lab did not
return to an identical state: the DR and BDR roles swapped after recovery, and ncv does not
compare roles.

The two sides differ, which the BGP runs could not show: one router has no record, the other
has a record in the wrong state; the test asserts that evidence too, and builds its OSPF
sections by passing Genie-shaped data through ncv's own adapter. No rule names the ACL, so
there is no `V_DRIFT`. The recorded prediction is
`fixtures/lab-2026-11-21/expect-ospf-deadtimer.txt`, kept as made. The next run's is
`scripts/lab/expect-ospf-deadtimer.txt`: the same two findings, each at
`ospf.interfaces.Ethernet0/1.neighbors.<router id>`, since new captures key OSPF neighbors by
interface. The test reads that file and the script checks its report against it: it exits 0
only when all three comparisons give the exits in this table and the change comparison finds
exactly those two findings, 3 when it ran to the end but one did not, and 1 when it stopped
early. If a run stops with the ACL in place, `change.sh deadtimer-undo` removes
it, or the next run's `labctl.py reset` does.

Packet evidence: right before the change the script starts `cml_capture.py start --filter
"ip proto 89"`, and at the end it saves `captures/ospf-deadtimer-<stamp>/link.pcap` and prints
`link_pcap.py`'s timeline of it. The prediction: hellos every second from both routers; after
the ACL goes on, R2's hellos keep arriving on the wire and keep listing 1.1.1.1, while R1's
hellos list no neighbor from about 4 s on; after the ACL comes off, database description, link
state request, update, and acknowledgment packets as the adjacency forms again. The DR and BDR
fields are not part of the prediction: with a 4 s wait timer the router configured first is
likely DR before the change, and 2.2.2.2 wins after recovery; ncv does not compare them.

The capture (`fixtures/lab-2026-11-21/ospf-deadtimer-pcap/`) fits the prediction as far as the
wire can show it: when the ACL took effect is not on the wire. R2's Hellos stayed on the wire through the block and kept listing 1.1.1.1. R1's Hellos listed
`neighbors none` from 10.134 s. The database description exchange started at 112.237 s, when
the adjacency formed again. R1 was DR before the change and R2 after recovery. That R1
discarded R2's Hellos and timed R2 out on its dead interval is inferred from the Hello times,
not shown on the wire.

What only the run could confirm, and what the 2026-11-21 run showed:

- that IOS writes the hello line as `ip ospf hello-interval 1` and derives a 4 s dead interval:
  yes. `check-dead-time` read `Hello 1, Dead 4` on both routers, and neither config has a
  dead-interval line;
- that `check-dead-time` reads this IOS version's `show ip ospf interface`: yes, on IOS XE
  17.15, from the line `Timer intervals configured, Hello 1, Dead 4, Wait 4, Retransmit 5`;
- that an inbound ACL drops OSPF addressed to the router, as it dropped BGP on 2026-11-20: R1
  lost the neighbor while R2's Hellos were still on the wire, which fits a drop; the drop
  itself happens inside R1 and is not shown;
- that Genie reports R2's neighbor as `init` rather than leaving it out (its parser needs the
  `Neighbor priority is N, State is X, N state changes` line): yes;
- that CML accepts `ip proto 89` as a capture filter: yes; the capture holds 476 OSPF packets
  and nothing else.

## The iBGP run

Every BGP run before this one was eBGP between directly connected addresses. This one is iBGP
the way it is usually built: the session runs between the routers' loopbacks, and the loopbacks
are reachable only through OSPF. So BGP depends on OSPF, and one cause should produce findings in
three layers: the OSPF adjacencies, the routes OSPF carried, and the BGP sessions with the
routes they carried.

| | R1 | R2 |
|---|---|---|
| Loopback0, in OSPF, the iBGP endpoint | 10.255.255.1/32 | 10.255.255.2/32 |
| Loopback1, originated into BGP only | 172.16.1.1/24 | 172.16.2.1/24 |

None of these overlaps the lab's own subnets. A router runs one BGP process, so this setup
cannot sit on top of the eBGP one (AS 65001 and 65002): `run-ibgp.sh` starts with
`labctl.py reset`, and stops if the reset fails. Then `labctl.py setup-ibgp` sends each router
(R1 shown; R2 mirrors it):

    interface Loopback0
     ip address 10.255.255.1 255.255.255.255
    interface Loopback1
     ip address 172.16.1.1 255.255.255.0
    interface Ethernet0/1
     ip ospf hello-interval 1
    router ospf 1
     router-id 1.1.1.1
     network 1.1.1.0 0.0.0.255 area 0
     network 10.255.255.1 0.0.0.0 area 0
    router bgp 65010
     bgp router-id 1.1.1.1
     bgp log-neighbor-changes
     neighbor 10.255.255.2 remote-as 65010
     neighbor 10.255.255.2 update-source Loopback0
     neighbor 10.255.255.2 timers 3 9
     address-family ipv4
      network 172.16.1.0 mask 255.255.255.0
      neighbor 10.255.255.2 activate
      neighbor 10.255.255.2 soft-reconfiguration inbound
     exit-address-family

The OSPF part is `setup-ospf-fast`'s lines with Loopback0 added to area 0, and the timers are
the hold-timer run's. `update-source Loopback0` makes each router open the session from its
own loopback, the address the other router names as its neighbor. Loopback1 exists to give BGP
a prefix to originate and is not part of the underlay, so it is not in OSPF. The lab's static
routes do not cover 172.16.0.0/16, so unlike the earlier BGP runs the learned prefix is
installed, and its loss is visible.

The script waits for FULL and runs `check-dead-time`, then waits with `wait-ibgp-up` and runs
`check-ibgp-hold-time` against the loopback peers. `wait-ibgp-up` waits for each session to
have learned at least one prefix, not only for Established: a session that has just come up can
show a prefix count of 0, and the pre capture follows the wait closely. The no-change check then
runs against `fixtures/lab-2026-11-21/intent-ibgp.yaml`. It names both OSPF adjacencies, both
iBGP sessions (`vrf: default`, `remote_as: 65010`), and each router's two learned routes (the
peer's Loopback0 through OSPF, its Loopback1 prefix through BGP), and requires the hello,
`router bgp 65010`, `remote-as`, `update-source`, and timers lines. A setup that never learned
the BGP prefix, say because a `network` statement was forgotten, fails that check and stops
the run.

The planned change is `labctl.py ospf-block` on R1, the dead-timer run's ACL. Nothing about BGP
is touched. The prediction: R1 loses its OSPF neighbor within about 4 s and with it the route
to 10.255.255.2, and R2 drops to INIT and loses the route to 10.255.255.1. The iBGP sessions do
not reset at once: fast external fallover covers only directly connected eBGP, and
`neighbor ... fall-over` is not configured. Each router's 9 s hold timer runs out about 10 to
14 s after the ACL, and the BGP-learned prefix goes then, or a few seconds earlier when
next-hop tracking finds its next hop unreachable. The script waits with `wait-ospf-lost`, then
`wait-ibgp-down`.

Predicted findings, pinned on synthetic snapshots in `tests/test_lab_scripts.py` (the BGP
paths are in the by-VRF form new captures use) and merged with the script and the intent before
the run (PR #16). The run on 2026-11-21 matched them (`fixtures/lab-2026-11-21/SOURCE.md`):

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (the ACL on R1) | 1 | eight: `V_ADJ` ospf R1 neighbor 2.2.2.2 and R2 neighbor 1.1.1.1; `V_ROUTE` R1 10.255.255.2/32 and R2 10.255.255.1/32 (the peer loopbacks, ospf); `V_ADJ` bgp R1 neighbor 10.255.255.2 and R2 neighbor 10.255.255.1; `V_ROUTE` R1 172.16.2.0/24 and R2 172.16.1.0/24 (bgp) |
| pre vs restored | 0 | none |

The next run's file also predicts the report's one note, `NOTE R1 config +4 -0`: the ACL's four
config lines, which no rule names. It comes from a replay of the 2026-11-21 captures.
This note prediction has not run in a lab.

On 2026-11-21 both iBGP sessions went from `Established` to `Idle`, Genie labelled the loopback
routes `ospf` and the Loopback1 prefixes `bgp`, and the restored comparison gave 0 findings. As
in the dead-timer run, the DR and BDR roles swapped after recovery, and the iBGP session came
back on a new TCP connection; ncv compares neither.

No rule names the ACL, so there is no `V_DRIFT`, and the static and connected routes and the
link counters should not move; they did not. The synthetic snapshots are built by passing Genie-shaped
data through ncv's own adapter, so the test also fails if the adapter files a neighbor under
the wrong key. The recorded prediction is `fixtures/lab-2026-11-21/expect-ibgp.txt`, kept as
made. The next run's is `scripts/lab/expect-ibgp.txt`: the same eight findings, with the two
OSPF ones at `ospf.interfaces.Ethernet0/1.neighbors.<router id>`. The test reads that file and
the script checks its change report against it: it exits 0 only when all three comparisons give
the exits in this table and the change comparison finds exactly those eight, 3 when it ran to
the end but one did not, and 1 when it stopped early. If a run stops with the ACL in place, `change.sh deadtimer-undo` removes it, or the next run's
`labctl.py reset` does.

Packet evidence: right before the change the script starts `cml_capture.py start --filter
"ip proto 89 or tcp port 179"`, and at the end it saves `captures/ibgp-<stamp>/link.pcap` and
prints `link_pcap.py`'s timeline of it. The prediction: OSPF hellos every second from both
routers, and BGP keepalives every 3 s between the loopbacks, carried over the link. After the
ACL goes on, R2's hellos keep arriving on the wire while R1's stop listing 2.2.2.2; the
keepalives stop once each router has lost its route to the other's loopback, and no
NOTIFICATION follows. When the hold timer runs out, each router has no route to its peer, so
the NOTIFICATION it logs cannot be sent. That is the opposite of the 2026-11-20 run, where R1
still had the connected route to R2 and its `NOTIFICATION 4/0` was on the wire. After the ACL
comes off: the OSPF exchange, then a new BGP connection (SYN, OPEN with hold time 9, UPDATE,
KEEPALIVE), perhaps after resets answering segments of the old one. As in the dead-timer run,
the hellos' DR and BDR fields are not predicted, and ncv does not compare them.

The packet prediction did not hold (`fixtures/lab-2026-11-21/ibgp-pcap/`). During the outage
the link showed what it said: the last port-179 segment was at 10.111 s, and no NOTIFICATION,
FIN, RST, or SYN followed until R1 opened a new connection at 160.533 s, after the undo. But
R2's `NOTIFICATION 4/0 Hold Timer Expired` did reach the wire. At 172.029 s, with the new
session already open, R2 sent one segment on the old connection, to port 64623: three
KEEPALIVEs, an UPDATE, and the NOTIFICATION. R1 answered with a reset. R1's own NOTIFICATION
never appeared. That R2's segment had waited out the outage in its queue is inferred, not
shown.

What only the run could confirm, and what the 2026-11-21 run showed:

- the timings and their order: the polls cannot time them (R1 had lost OSPF at the poll at
  13:12:19, and neither session was Established at the poll at 13:12:50). On the wire, the last
  port-179 segment was at 10.111 s and R1's first Hello with no neighbor at 11.492 s; no BGP
  message marks the moment either router gave its session up;
- whether Genie labels the learned route `bgp` and the loopback route `ospf`: yes;
- which state Genie captures for the downed sessions: `Idle`, on both routers;
- whether IOS writes each required line as the intent has it: yes, the no-change check passed;
- whether one console session can still reach both routers while the control plane is down:
  yes, the post capture of both succeeded.

## The BGP VRF run

Before this run, every BGP capture had one session, in the global table. This run adds a
second session to the same peer address inside a VRF, then breaks only that one. It is the live test of ncv
keeping BGP neighbors by VRF: the same address in two VRFs must be captured as two neighbors,
and a change to one must be reported for that one only.

The base is the hold-timer run's eBGP session in the global table (R1 AS 65001, R2 AS 65002,
`timers 3 9`), unchanged and untagged on Ethernet0/1. `run-bgp-vrf.sh` starts with
`labctl.py reset` and stops if it fails. IOS deletes a VRF in the background and refuses its
route distinguisher until it has finished, so on a reservation that already had vrf NCV the
script then waits with `labctl.py wait-vrf-gone 90`, which polls `show vrf` on both routers
until NCV is no longer listed. Then `setup-bgp-fast`, and `labctl.py setup-vrf`, which adds to
the same BGP process (R1 shown; R2 mirrors it with 1.1.1.2, `rd 65002:100`, Loopback100
172.16.102.1/24, neighbor 1.1.1.1 remote-as 65001, and network 172.16.102.0):

    vrf definition NCV
     rd 65001:100
     address-family ipv4
     exit-address-family
    interface Ethernet0/1.100
     encapsulation dot1Q 100
     vrf forwarding NCV
     ip address 1.1.1.1 255.255.255.0
     no shutdown
    interface Loopback100
     vrf forwarding NCV
     ip address 172.16.101.1 255.255.255.0
    router bgp 65001
     address-family ipv4 vrf NCV
      neighbor 1.1.1.2 remote-as 65002
      neighbor 1.1.1.2 timers 3 9
      neighbor 1.1.1.2 activate
      neighbor 1.1.1.2 soft-reconfiguration inbound
      network 172.16.101.0 mask 255.255.255.0
     exit-address-family

The order is forced at three points. IOS takes no address on a LAN subinterface before it has
its `encapsulation dot1Q`. `vrf forwarding` strips any address already on the interface, and
in the global table `ip address 1.1.1.1 255.255.255.0` would be refused as overlapping
Ethernet0/1, so `vrf forwarding` comes before `ip address`. And BGP refuses a VRF address
family until the VRF has an `rd`. The subinterface deliberately reuses the global link's
addresses, so 1.1.1.2 is a BGP neighbor twice on R1, once in each table, and 1.1.1.0/24 is
connected twice. Nothing is imported or exported between the tables, so no route target is set.
`no shutdown` ends the subinterface block because IOS can bring a deleted subinterface back with
its old state, and a stopped run's `labctl.py reset` deletes it while it is shut down; without
it the next setup could leave the VRF link down. The line never shows in a running config.

`show bgp ipv4 unicast summary` lists only the global table, so the VRF commands read
`show bgp vpnv4 unicast vrf NCV summary` and `show bgp vpnv4 unicast vrf NCV neighbors <peer>`
with the parsers the global commands use. The script waits with `wait-bgp-up` and
`wait-vrf-bgp-up`, which waits for each VRF session to have learned at least one prefix, since
the intent names a BGP-learned prefix in the VRF. Then `check-hold-time` and
`check-vrf-hold-time`, and the no-change check against
`fixtures/lab-2026-11-21/intent-bgp-vrf.yaml`. It names four BGP adjacencies, two per router,
one per VRF; the hold-timer run's routes in the default VRF and, in vrf NCV, each router's connected
1.1.1.0/24 and the other router's Loopback100 network through BGP; Ethernet0/1's counters (not
the subinterface's, which IOS XE does not report); and the hold-timer run's required lines plus
`vrf definition NCV`, `encapsulation dot1Q 100`, and `address-family ipv4 vrf NCV`. The
`remote-as` and `timers` lines appear twice in each running config, and ncv matches a line
without its block, so those rules prove only that one copy exists; `check-vrf-hold-time` is what
proves the VRF session's timers. If the pre capture fails with
`ambiguous BGP neighbor ...: multiple VRFs or instances`, the ncv in that clone predates BGP
neighbors keyed by VRF, and the script says to update it.

The planned change is `labctl.py vrf-shut`: `shutdown` on R1 `interface Ethernet0/1.100`. The
prediction: R1 resets its VRF session at once, because the neighbor is directly connected eBGP
and its interface went down, and it loses the VRF's connected 1.1.1.0/24 and the prefix it
learned. R2's subinterface stays up, since link state belongs to the physical link, so R2 keeps
the session until its 9 s hold timer runs out, then loses the prefix it learned. Both global
sessions stay Established throughout. The script waits with `wait-vrf-bgp-down`.

Predicted findings, pinned on synthetic snapshots in `tests/test_lab_scripts.py` and merged with
the script and the intent before the run (PR #16). The run on 2026-11-21 matched them
(`fixtures/lab-2026-11-21/SOURCE.md`):

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (`shutdown` on R1 Ethernet0/1.100) | 1 | five, all in vrf NCV: `V_ADJ` R1 neighbor 1.1.1.2 and R2 neighbor 1.1.1.1; `V_ROUTE` R1 1.1.1.0/24 (connected) and 172.16.102.0/24 (bgp); `V_ROUTE` R2 172.16.101.0/24 (bgp) |
| pre vs restored | 0 | none |

On 2026-11-21 R1's VRF session went to `Idle` and R2's to `Active`, and the global session stayed
Established on both routers in all three captures. R2 kept 1.1.1.0/24 as connected in vrf NCV,
since its own subinterface stayed up. The restored comparison gave 0 findings; the VRF session
came back on a new TCP connection.

Nothing for the default VRF: the same neighbor address there is still Established, and the same
1.1.1.0/24 there is still connected. The synthetic BGP sections are built by passing a
Genie-shaped dict with the same address under `vrf.default` and `vrf.NCV` through ncv's own
adapter, so the test also fails if the adapter merges or drops the VRF neighbor; a mirror test
takes the global sessions down instead and gets findings for the default VRF only. The five
findings live in `expect-bgp-vrf.txt`, which the test reads and the script checks its change
report against: it exits 0 only when all three comparisons give the exits in this table and
the change comparison finds exactly those five, 3 when it ran to the end but one did not, and 1
when it stopped early. If a run stops with the
subinterface shut, `change.sh vrf-undo` brings it back, or the next run's `labctl.py reset`
removes it.

Packet evidence: right before the change the script starts `cml_capture.py start --filter
"tcp port 179 or (vlan and tcp port 179)"` (a plain `tcp port 179` would not match a tagged
frame), and at the end it saves `captures/bgp-vrf-<stamp>/link.pcap` and prints
`link_pcap.py`'s timeline, which marks the VRF session's segments `vlan 100`. The prediction:
two TCP sessions between the same two addresses, told apart only by the tag. The untagged one
keeps exchanging keepalives. On the tagged one R2 retransmits, then sends
`NOTIFICATION 4/0 Hold Timer Expired`; this time it is R2's NOTIFICATION that reaches the wire,
because R2's side is up, while R1 sends nothing on the tag because its subinterface is down.

The capture (`fixtures/lab-2026-11-21/bgp-vrf-pcap/`) matched what the wire can show of that.
R1's last frame on VLAN 100 was a KEEPALIVE at 3.709 s, and R1 sent nothing more on the tag
until its SYN at 117.336 s, after the undo. R2 retransmitted its unanswered keepalive, then sent
`NOTIFICATION 4/0 Hold Timer Expired` at 13.312 s, 9.6 s after R1's last keepalive, and closed
with FIN. The summary lists a second NOTIFICATION at 21.189 s, marked `(retransmission)`: TCP
resent R2's unacknowledged bytes in one segment, the first NOTIFICATION included. R2's SYNs
from 21.509 s went unanswered. The untagged session ran on with
keepalives about every 3 s and no NOTIFICATION.

What only the run could confirm, and what the 2026-11-21 run showed:

- that IOL accepts a dot1Q subinterface on Ethernet0/1 and the CML link carries the tag: yes;
  the capture shows the VRF session's frames tagged `vlan 100`;
- that IOS accepts the same neighbor address in the global table and in the VRF: yes;
- how Genie files the VRF neighbor: its IOS XE test data puts it under
  `instance.default.vrf.<name>.neighbor`, which is what ncv expects, and whether the
  per-neighbor commands Genie runs cope with one address in two VRFs: they did, and ncv wrote
  `bgp.vrfs.NCV.neighbors.1.1.1.2` beside the same address under `default`;
- that `show bgp vpnv4 unicast vrf NCV summary` and `... neighbors 1.1.1.2` print the formats
  the parsers expect: yes, `wait-vrf-bgp-up` and `check-vrf-hold-time` passed. That `show vrf`
  lists NCV while IOS is still deleting it was not exercised: the first poll after the reset
  found no vrf NCV;
- that R1's session resets at once and R2's on its hold timer: R2's NOTIFICATION came 9.6 s
  after R1's last keepalive, against a 9 s hold time. How R1 ended its session is not shown: R1
  fell silent on the tag, and its snapshot shows `Idle`;
- that CML accepts the `vlan` capture filter: yes.

## The second-platform run

Until this run, everything published came from one image, IOS XE 17.15 on IOL. This run adds a third
router, R3, on another platform, joined to R1, and breaks the link from R1's end: an adjacency lost
and seen from both ends, one end on each platform. It tests ncv's adapter on Genie data shaped by
another platform. It was recorded on 2026-11-21 with R3 on IOSv
(`fixtures/lab-2026-11-21/second-platform-iosv`), on 2026-12-19 with R3 on Catalyst 8000V
(`fixtures/lab-2026-12-19/second-platform-cat8000v`), on 2026-12-20 with R3 on Catalyst 8000V again
and a status rule on R1 Ethernet0/3 (`fixtures/lab-2026-12-20/second-platform-cat8000v`), and on
2026-12-22 with a management address on R3 too (`fixtures/lab-2026-12-22/second-platform-cat8000v`).
An attempt with R3 on NX-OS on the evening of 2026-11-21 stopped before any capture. Each unknown is
written to fail early with a message that says what to look at; the list at the end of this section
says which ones the five attempts settled and which stay open.

The topology change is `cml_lab.py add-r3 <platform>`, through the CML API, stopping with exit 1
and a one-line reason at the first thing that is not as it needs:

1. the platform's node definition exists and has an image;
2. no node is labelled R3 (one that is already `BOOTED` with the same node definition goes on to
   steps 8 and 9, one still starting is waited for first, anything else is refused, naming
   `remove-r3`);
3. R1 Ethernet0/3 exists in the topology and is not connected;
4. free memory, from `/system_stats`, is not plainly short of the node definition's RAM (it
   prints both numbers, and skips the check when either is missing);
5. it creates the node with its day-0 configuration
   (`POST /labs/{id}/nodes?populate_interfaces=true`), reads it back once with its configuration
   (`GET /labs/{id}/nodes/{id}?exclude_configurations=false`, the query Cisco's virl2_client
   2.7.1 sends), and checks that CML kept the configuration (its `hostname R3` line, read as a
   boolean and never printed);
6. it links R3's first data interface to R1 Ethernet0/3 (`POST /labs/{id}/links`), and for a
   Catalyst 8000V its management interface to the lab's management switch (below), which is the one
   step that never stops it;
7. it starts R3 and polls its state every 15 s, printing each, for at most 20 minutes, giving up
   after 3 minutes still `QUEUED` or `DEFINED_ON_CORE` (`CML has not started R3`) or `STOPPED`
   (`R3 is still STOPPED ... after the start`), since CML does not boot a stopped node by itself;
8. once R3 is `BOOTED`, it reads R3's console log once
   (`GET /labs/{id}/nodes/{id}/consoles/0/log`, console 0 being R3's first serial line), prints
   one line on what it shows, and stops if the console is silent (below);
9. it starts the link if it is not `STARTED` and stops if it still is not.

`BOOTED` is CML's state, and it is not proof that R3 booted. CML also sets it when the node
definition's boot timeout runs out: 180 s for `iosv`, 480 s for `nxosv9000`, and 250 s for
`cat8000v`, all well inside `add-r3`'s 20 minutes. On 2026-11-21 CML's events put the NX-OS R3's
`BOOTED` 478 s after its start, at that timeout, and that R3 never loaded NX-OS. They put the IOSv
R3's `BOOTED` 177 s after its start; that R3's console log was not read, so that this was the
timeout too is inferred from the timing only. The IOSv R3 was up by the first `wait-r3-up` poll, at
13:39:35 PT, when R1 saw it as its OSPF neighbor and BGP peer. So `add-r3`'s `R3 BOOTED` line can be
a timeout. It is not always one: on 2026-12-19 `add-r3`'s poll read the Catalyst 8000V R3 `STARTED`
at 136 s and first saw `BOOTED` at 151 s, before the 250 s timeout, and the console check below
found a boot line in its log. On 2026-12-20 the poll read `STARTED` at 121 s and `BOOTED` at 136 s,
on 2026-12-22 `STARTED` at 136 s and `BOOTED` at 151 s, and each time the console check found a boot
line again.

In the samples taken after the NX-OS attempt, two read-only calls told the stuck R3 from the
running R1 and R2: CML's console log for each node (12 characters for R3, over a million each
for R1 and R2) and the counters of the R1-R3 link (R3 had sent no packet). The disk counter
alone did not: R1 and R2, which run as IOL processes, showed 0 bytes read and written, and R3's
virtual machine 512 bytes read and none written, with one of its two virtual CPUs busy. No
booted virtual-machine node was sampled to compare with.

So once CML says R3 is `BOOTED`, `add-r3` reads R3's console log, on a new R3 and on one that
already existed, before it starts the link. It counts the characters R3 printed, whitespace not
counted, and looks in the log for the node definition's boot lines: the console lines CML waits
for, from the `boot` section of the `/node_definitions/` listing `add-r3` already reads. The log
can hold configuration lines with passwords, so it is never printed, saved, or logged; only the
count and a boot line, which comes from the node definition, are. One line says which of four
cases it met:

- **A boot line is in the log.** `R3's console log holds <N> characters besides whitespace,
  among them CML's boot line "<line>"`, and `add-r3` goes on. The count includes the line. A
  boot line found settles it whatever the count: R3 printed a line CML takes as booted.
- **Silent: fewer than 100 characters and no boot line.** `add-r3` stops with exit 1:
  `R3 has not booted: its console log holds only <N> characters besides whitespace; CML sets
  BOOTED when the node definition's boot timeout runs out, not only on a boot line`, followed by
  `; R3 was created; cml_lab.py remove-r3 removes it` for a new R3, or by
  `; cml_lab.py remove-r3 removes it` for one that already existed. `run-second-platform.sh`
  then stops at its step 2, before the 600 s wait for R1 to see R3. The stuck NX-OS R3 of
  2026-11-21 would most likely have stopped here: its log held 12 characters when it was read,
  about 36 minutes after the start; what it held at the boot timeout was not read. Running
  `add-r3` again reads the log again: it finds R3 and checks its console as for one that already
  existed, so an R3 that was only slow then passes. If R3 answers on its console (ssh to the
  console server, `open /default-lab/R3/0`) and is still refused, the limit is wrong: set
  `SILENT_CHARACTERS` to 0 in `cml_lab.py` for that session, which turns the refusal off, and
  record the count `add-r3` printed.
- **Output but no boot line.** `R3's console log holds <N> characters besides whitespace and none
  of CML's boot lines; CML also sets BOOTED when the node definition's boot timeout runs out, so
  R3 may still be starting`, and `add-r3` goes on. When the node definition lists no boot lines,
  the line is instead `R3's console log holds <N> characters besides whitespace, but the node
  definition lists no boot lines, so whether CML's BOOTED came from one or from the boot timeout
  is unknown`; a silent console is still refused then.
- **The log cannot be read** (an HTTP error, named by its code only, another network error, a
  reply cut short, or a reply that is not JSON or not a string). `R3's console log could not be
  read (GET <path>: <reason>); CML's BOOTED is all that is known of its boot`, and `add-r3` goes
  on. That includes HTTP 404, which CML's API description gives for a console with no log, so a
  node that printed nothing at all may pass here rather than be refused; which of the two a real
  CML does is not known.

Whatever the case, a new R3 that passes ends with `R3 is BOOTED and linked to R1 Ethernet0/3;
cml_lab.py remove-r3 takes it out`: `BOOTED` there is CML's state, not a boot the console showed.

Before that last line, once the link is `STARTED`, `add-r3` asks CML for its statistics
(`GET /labs/{id}/simulation_stats`) and says in one line what they count on the R1-R3 link. It
does the same for an R3 that already existed. It reads them every 15 s until a packet is counted,
for at most 60 s. The line is one of these:

    R3 has sent 12 packets on its link to R1, as CML counts them (writepackets 12 from R3, the link's end B; readpackets 0 from R1)
    CML counts no packet under writepackets, which this script reads as R3's, and 37 under readpackets, which it reads as R1's: R3 has sent nothing, or the two names are the other way round (that reading rests on two samples); going on
    CML counts no packet on the R1-R3 link after 60 s (readpackets 0, writepackets 0): R3 may not be up yet, whatever BOOTED says; going on
    CML's statistics hold no packet count for the R1-R3 link; going on without one
    CML's statistics could not be read (GET <path>: <reason>); going on without them

It never stops `add-r3`. Which of CML's two names counts R3's packets rests on two samples that
agree, each with one end silent and R1 as the link's end A. On 2026-11-21 R1 had sent hellos, the
NX-OS R3 had not loaded its system, and CML gave `readpackets` 760 and `writepackets` 0, the same
again 32 s later. On 2026-12-22 a Catalyst 8000V R3 had just booted and R1 Ethernet0/3 was still
shut, as it is whenever `run-second-platform.sh` calls `add-r3`, and CML gave `writepackets` 8 and
`readpackets` 0. So `readpackets` is read as what end A sent. No sample has both ends sending. A
refusal built on a wrong reading would cost the session, and going on costs at most the 600 s wait
for R1 to see R3. That second sample is the one time `add-r3` made this call to a real CML: the line
it printed is the first of the five, with 8 packets, at its first reading, within 5 s of `BOOTED`.
The other four are UNVERIFIED there.

What it still does not do: it reads the log once and does not wait for a boot line, so an R3 with
output but no boot line is left to `wait-r3-up`. On 2026-12-19 `add-r3` made the console log call
once, on CML 2.7.2, and found the boot line `Press RETURN to get started!` in the Catalyst 8000V
R3's console log. It printed no character count beside a boot line then. On 2026-12-20 and
2026-12-22 it printed one: a Catalyst 8000V R3's console log held 11670 and then 12896 characters
besides whitespace when CML said BOOTED, the boot line among them. That is two counts from two
boots. Still UNVERIFIED on a real CML: the refusal below 100 characters, the 404 case, and the cases
of a log with no boot line and of one that cannot be read. The call, its reply (one JSON string),
and where the listing keeps the boot lines come from CML 2.7.2's API description and the one read of
the stuck R3's log, made outside the repo. The 100-character limit rests on that one stuck console,
which held 12, and on an assumption that a Cisco image prints far more than 100 characters before
its boot timeout. Those two counts are the only ones known for a node that had just booted, both of
one image. A slow image that printed fewer than 100 would be refused wrongly. Whether CML matches
its boot lines as plain text in the log, as `add-r3` does, is not known either. Whether CML empties
a node's console log when the node is started again is not known; if it does not, a boot line from
an earlier boot of an existing R3 would pass a later boot that stuck. `add-r3` reads the whole log,
so that a boot line printed early is not missed; for an R3 that has run a long time that can be
megabytes (R1's was over a million characters).

Every failure after the node exists ends with `R3 was created; cml_lab.py remove-r3 removes it`.
The day-0 configuration holds R3's admin password (`NCV_LAB_PASS`), so it is echoed with
`<removed>` in its place, the node POST's response is never printed, and every message passes
through one `redact` function. `cml_lab.py remove-r3` reads R3's state, stops it unless it is
already stopped, waits up to 3 minutes for `STOPPED` (or `DEFINED_ON_CORE`, the state a node
that never started returns to), wipes its disks unless it never started, deletes its links and
then the node, and treats a missing R3, or a 404 on the way, as already gone. The run leaves R3 in
the lab; `remove-r3` is a separate step.

The platforms, from `cml_lab.py`'s table:

| Platform | Node definition | pyATS `os` | R3's first data interface | Connected routes |
|---|---|---|---|---|
| NX-OS 9000v | `nxosv9000` | `nxos` | Ethernet1/1 | `direct` |
| Catalyst 8000V | `cat8000v` | `iosxe` | GigabitEthernet1 | `connected` |
| IOSv | `iosv` | `ios` | GigabitEthernet0/0 | `connected` |

R3's day-0 configuration on NX-OS, as `add-r3` echoes it (the IOS form is the same router in IOS
syntax: `network` statements for OSPF, `neighbor 10.1.3.1 timers 3 9`, no dead-interval line,
since IOS derives 4 s from the 1 s hello, and no console login):

    hostname R3
    no password strength-check
    username admin password <removed> role network-admin
    feature ospf
    feature bgp
    interface loopback0
      ip address 3.3.3.3/32
      ip router ospf 1 area 0.0.0.0
    interface loopback1
      ip address 172.16.3.1/24
    interface Ethernet1/1
      no switchport
      ip address 10.1.3.3/24
      ip ospf hello-interval 1
      ip ospf dead-interval 4
      ip router ospf 1 area 0.0.0.0
      no shutdown
    router ospf 1
      router-id 3.3.3.3
    router bgp 65003
      router-id 3.3.3.3
      address-family ipv4 unicast
        network 172.16.3.0/24
      neighbor 10.1.3.1
        remote-as 65001
        timers 3 9
        address-family ipv4 unicast

A Catalyst 8000V R3 gets more, after the lines it shares with IOSv: a management interface in a VRF of
its own, on the subnet of R1's and R2's management ports, and last an SSH host key.

    vrf definition NCV-MGMT
     address-family ipv4
     exit-address-family
    interface GigabitEthernet2
     vrf forwarding NCV-MGMT
     ip address 10.10.20.190 255.255.255.0
     no shutdown
    ip route vrf NCV-MGMT 0.0.0.0 0.0.0.0 10.10.20.254
    ip domain name ncv.example
    crypto key generate rsa modulus 2048

They are for `run-r3-ssh.sh` ("R3 over SSH", below). The second-platform run does not use them, and its
prediction does not change: no rule names that interface, and it is the same in pre and post. Before R3
starts, `add-r3` also links the interface to the switch that R1's and R2's management ports are on: the
one unmanaged switch with a link to an external connector, at its free port with the lowest number. It
says so in one line, or says why it did not, and goes on either way:

    R3 gets a management address, 10.10.20.190: linked its GigabitEthernet2 to unmanaged-switch-0 port9
    10.10.20.190 already answers a ping: no management link for R3, so r3-ssh cannot reach it; going on

It pings the address first, because nothing here knows every machine on that subnet. The default
lab's own nodes are said to use 10.10.20.170 to .178, which is a community answer and not Cisco's
documentation. On 2026-12-22 all of it ran: R3 took the lines from its day-0 configuration, `add-r3`
printed the first of those two, and R3 accepted SSH at that address ("R3 over SSH", below).

R3 is never configured after that: `labctl.py` configures R1's side only, so no NX-OS
configuration dialect enters it. `labctl.py setup-r3-link` adds to the processes `setup-ospf`
and `setup-bgp` create:

    interface Ethernet0/3
     ip address 10.1.3.1 255.255.255.0
     ip ospf hello-interval 1
     no shutdown
    router ospf 1
     network 10.1.3.0 0.0.0.255 area 0
    router bgp 65001
     neighbor 10.1.3.3 remote-as 65003
     neighbor 10.1.3.3 timers 3 9
     address-family ipv4
      neighbor 10.1.3.3 activate
      neighbor 10.1.3.3 soft-reconfiguration inbound
     exit-address-family

Set up: `cp testbeds/cml-console-r3.yaml.example testbeds/lab-r3.yaml` (gitignored). It reaches R1
and R2 as `cml-console.yaml.example` does and R3 through the same console server (`open
/default-lab/R3/0`). NX-OS asks for its own login after the CML one, so R3's connection lists
`login_creds: [default, nxos]` next to `command:` (under `arguments:` Unicon ignores it), with the
`nxos` credential the admin user `add-r3` created; the example's header shows the IOS form for the
other two platforms, whose console has no login. On 2026-11-21 ncv reached the IOSv R3 that way,
with the CML login alone, and captured it three times with no connect error. On 2026-12-19 it
reached the Catalyst 8000V R3 the same way, with `os: iosxe`, and captured it three times, as it did
with a new one on 2026-12-20 and on 2026-12-22. ncv has made no connection to an NX-OS R3. ncv's
capture fails at connect, with nothing sent at the prompt, when R3's console shows a first-boot
setup dialog (NX-OS POAP, its admin-password prompt, the IOS setup dialog), a loader or ROMMON
prompt, or NX-OS's boot-mode prompt: Unicon would otherwise answer the dialog or boot the device
during a capture. `docs/LIVE.md`, "Collection behavior", lists every such prompt with its message.

`run-second-platform.sh <platform>` first checks the platform against `cml_lab.py`'s table,
that `testbeds/lab-r3.yaml` (or `NCV_TESTBED`) gives R3 that platform's `os`, and that
`scripts/lab/intent-second-platform-<platform>.yaml` and
`scripts/lab/expect-second-platform-<platform>.txt` exist and can be read, before it asks for
any login. `check_inputs.py` reads them: the intent with ncv's loader and the expect file with
`check_findings.py`'s reader. When both can be read, each OSPF line of the expect file that names
an interface must be a path an OSPF rule of the intent gives, so a corrected R3 interface that is
in one of the two files only is refused too, with
`does not match <intent> (no OSPF rule there gives the path at line <n>)`.
The run first reads the intent at step 6 and the prediction at
step 9, after R3 has booted, so a missing one, or one that cannot be read, is named on stderr
now, with exit 2, and nothing is changed. The line for a file that cannot be read gives the
reason, such as a YAML error's line and column or the number of an expect line that is neither
`<policy> <device> <path>` nor a `NOTE` line, and quotes nothing from the file.
`run-session.sh` makes the same
file check, through the same `_lib.sh` helper, before its own prompts, so a file that is missing,
cannot be read, or does not match costs no typed login there either. Then:

1. `labctl.py reset` on R1 and R2, which also returns Ethernet0/3 to what ships;
2. `cml_lab.py add-r3 <platform>`, stopping if it refuses;
3. `setup-ospf`, `setup-bgp`, `setup-r3-link`;
4. `wait-r3-up 600`, judged from R1 only: OSPF neighbor 3.3.3.3 FULL and BGP neighbor 10.1.3.3
   Established with at least one prefix received. On a timeout it prints R1's
   `show interfaces Ethernet0/3 | include line protocol` and `show cdp neighbors`, which tell a
   link that never came up from an R3 whose configuration is wrong;
5. pre capture of all three routers with `ospf,bgp,routing,interface`;
6. the no-change check against `intent-second-platform-<platform>.yaml`, which must exit 0;
7. the change: `labctl.py r3-shut`, `shutdown` on R1 Ethernet0/3;
8. `wait-r3-down 60`, then a fixed 15 s for R3's own 4 s dead interval and 9 s hold time;
9. post capture and compare, expecting exit 1 and the platform's expected findings and notes, then the
   report's "Not checked by this intent" section, printed to the terminal and the log;
10. `r3-noshut` and `wait-r3-up 300`;
11. restored capture and compare, expecting exit 0.

There is one intent per platform, because the strings differ. Each names devices R1 and R3; the OSPF
adjacencies (R1 neighbor 3.3.3.3 on Ethernet0/3, R3 neighbor 1.1.1.1 on its first data interface)
and the BGP ones (R1 neighbor 10.1.3.3 remote AS 65003, R3 neighbor 10.1.3.1 remote AS 65001, both
in vrf default); R1's routes 10.1.3.0/24 connected, 3.3.3.3/32 ospf, and 172.16.3.0/24 bgp, and R3's
10.1.3.0/24 (`direct` on NX-OS, `connected` on IOS), 1.1.1.0/24 ospf, and 10.10.10.0/24 bgp; the
counters of R1 Ethernet0/3 and R3's first data interface, and R1 Ethernet0/3's status, which must be
`up`; R1's lines `ip address 10.1.3.1 255.255.255.0`, `network 10.1.3.0 0.0.0.255 area 0`, `neighbor
10.1.3.3 remote-as 65003`, and `neighbor 10.1.3.3 timers 3 9`, and for R3 only `router bgp 65003`,
since no capture existed to copy its lines from when the intents were written. The three files
differ only in R3's interface name and its connected-route string. R3's interface rule names no
status, since R3's records on NX-OS may carry none. ncv does not alias `direct` to `connected` or
fold `Mgmt0` to `mgmt0`: an intent copies what the device's capture says. These strings came from
Genie's parsers and test data, not from a device. The IOSv and Catalyst 8000V ones held: the
no-change check showed that the first pre capture of each met every rule, so the intents those runs
used, kept as made in `fixtures/lab-2026-11-21/` and `fixtures/lab-2026-12-19/`, needed no
correction. Those two recorded intents name no status. The intent of the 2026-12-20 and 2026-12-22
runs, kept beside each, names R1 Ethernet0/3's, and both pre captures met every rule too. The next
runs read `scripts/lab/intent-second-platform-<platform>.yaml`. For Catalyst 8000V that is the
intent those two runs read. For IOSv it is the recorded intent plus `oper_status: up` on R1's
Ethernet0/3 rule, and for NX-OS the draft with the same line. The NX-OS one may still need
correcting, and the no-change check is what will say so; the script then says to compare the intent
with `captures/second-platform-<stamp>/pre`, correct a draft intent, and rerun. R3's interface also
appears in R3's OSPF line of `scripts/lab/expect-second-platform-<platform>.txt`, so a corrected
interface goes there too, or `check_inputs.py` refuses the pair before any login; a test checks that
each OSPF line names the interface its intent does. Every platform's intent in `scripts/lab` may be
corrected the same way before a run, never after one. The recorded intents under `fixtures/` are
evidence: their rules stay as they are.

Predicted findings, pinned on synthetic snapshots in `tests/test_lab_scripts.py` and merged with the
script and the intent before the run (PR #16; PR #25 then rewrote the Catalyst 8000V file's OSPF
lines for the by-interface shape, before its run). The IOSv run on 2026-11-21 and the Catalyst 8000V
run on 2026-12-19 matched them, and the Catalyst 8000V runs on 2026-12-20 and 2026-12-22 matched
them with R1's `V_OPER` added (`fixtures/lab-2026-11-21/SOURCE.md`,
`fixtures/lab-2026-12-19/SOURCE.md`, `fixtures/lab-2026-12-20/SOURCE.md`,
`fixtures/lab-2026-12-22/SOURCE.md`):

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (`shutdown` on R1 Ethernet0/3) | 1 | nine: `V_ADJ` ospf and bgp on R1 (neighbors 3.3.3.3 and 10.1.3.3) and on R3 (neighbors 1.1.1.1 and 10.1.3.1); `V_ROUTE` R1 10.1.3.0/24, 3.3.3.3/32, and 172.16.3.0/24; `V_ROUTE` R3 1.1.1.0/24 and 10.10.10.0/24 |
| pre vs restored | 0 | none |

That table is the prediction of the 2026-11-21 and 2026-12-19 runs. The prediction since PR #32 is
those nine plus `V_OPER` R1 `interface.Ethernet0/3.oper_status`, from R1's status rule: ten in all.
The Catalyst 8000V runs on 2026-12-20 and 2026-12-22 gave exactly the ten. With an IOSv or NX-OS R3
it is pinned on synthetic snapshots and by replay only. Replayed with the next cat8000v intent and
prediction, the 2026-12-19 captures give no finding in pre vs pre and pre vs restored and exactly
the ten in pre vs post, and `check_findings.py` exits 0. The 2026-11-21 captures store OSPF in the
flat shape, so the next iosv prediction cannot match them; with the next iosv intent they give the
recorded run's nine, in that shape, plus the `V_OPER`. In that replay of the 2026-12-19 captures,
the report's "Not checked by this intent" section, which the run prints after its verdict, lists R2
as a device the intent does not list, one config line added on R1 (the `shutdown`), and no
interface, since a status rule now names Ethernet0/3. Since 2026-12-22 the next cat8000v and iosv
files predict the first two as `NOTE` lines, so any other note is unexpected. The 2026-12-22
Catalyst 8000V run was checked against its two and gave exactly them, the notes the 2026-12-20 run's
log had printed after its verdict. With an IOSv R3 the note prediction has not run in a lab.

R3's own 10.1.3.0/24 stays: the nine assume R3's interface stays up when R1 shuts its end, because
CML does not pass carrier across a link. If it does go down, R3 also loses that route and the run
gives ten (eleven with the next run's `V_OPER`); the expected files say so in their comments. On
IOSv it stayed up: R3's GigabitEthernet0/0 kept its status, R3 kept 10.1.3.0/24 as connected, and
the run gave nine. On the Catalyst 8000V the same held for GigabitEthernet1, and that run gave nine
too. On 2026-12-20 and 2026-12-22 it stayed up again, and those runs gave ten. The recorded
predictions are `fixtures/lab-2026-11-21/expect-second-platform-iosv.txt` and, for Catalyst 8000V,
`expect-second-platform-cat8000v.txt` in `fixtures/lab-2026-12-19/`, `fixtures/lab-2026-12-20/`, and
`fixtures/lab-2026-12-22/`, kept as made. The next run's prediction for each platform is
`scripts/lab/expect-second-platform-<platform>.txt`, which the test reads and the script checks its
change report against. New captures key OSPF neighbors by interface, and each holds the `V_OPER`
line, so the three files are the same except R3's OSPF line, which names R3's interface on that
platform (`GigabitEthernet0/0` on IOSv, `GigabitEthernet1` on Catalyst 8000V, `Ethernet1/1` on
NX-OS); R1's names `Ethernet0/3`. The synthetic snapshots are built through ncv's own adapter from
Genie's shapes, R3's as each platform writes them (on NX-OS: lowercase BGP states, `direct`, and
interface records that carry no status, which ncv keeps as unknown), and a further test shows that
an R3 capture saying `connected` fails the NX-OS draft's no-change check with one `V_ROUTE`: the
platform's strings are part of the intent. If a run stops with Ethernet0/3 shut, `change.sh r3-undo`
brings it back, or the next run's `labctl.py reset` puts the port back as it ships.

What the IOSv run showed beyond the nine. Genie's output for classic IOS normalized into the
same snapshot layout as IOS XE, with no adapter change: R3's OSPF, BGP, routing, and interface
records have the same keys as R1's. R3's snapshot shows its OSPF neighbor gone and its BGP peer
`Active`; the run takes no packet capture, so nothing shows how R3's side ended. R2 was not
unaffected: it lost three routes it had learned through R1 (10.1.3.0/24, 3.3.3.3/32, and
172.16.3.0/24) with no finding, because the intent lists only R1 and R3. The captures record R3
as IOS `version 15.9`; the fuller 15.9(3)M9 comes only from the image name, `iosv-159-3-m9`.
The restored comparison gave 0 findings.

What the first Catalyst 8000V run showed beyond the nine. Unicon and Genie read R3 with the same
`iosxe` plugin as R1 and R2, and its output normalized into the same snapshot layout as IOS XE
on IOL, with no adapter change. It is the first published capture that stores OSPF by
interface: in `pre`, R1 lists 2.2.2.2 under Ethernet0/1 and 3.3.3.3 under Ethernet0/3, R2 lists
1.1.1.1 under Ethernet0/1, and R3 lists 1.1.1.1 under GigabitEthernet1, one neighbor per link.
In `post` both BGP ends read `Idle`, where the IOSv R3 had read `Active`. That is what two
captures read. It does not show a difference between the images, and with no packet capture
nothing shows how either side ended. R2 again lost three routes it had learned through R1, with
no finding, and R3 also lost 20.20.20.0/24 (`bgp`), which the intent does not name. The captures
record R3 as `version 17.15`; `show install summary` on R3 printed `IMG C 17.15.01a.0.193`. R3's
config is the same in all three captures. The restored comparison gave 0 findings.

What the second Catalyst 8000V run showed, on 2026-12-20, in the same reservation. Its intent's R1
Ethernet0/3 rule also wanted the interface `up`, and the change comparison gave the nine of
2026-12-19 and that `V_OPER`, `up` before and `down` after: the status rule's first finding from a
device. Its captures hold the same data as the 2026-12-19 ones, and its nine configs differ from
them only in their `Last configuration change` line. Its log printed the report's notes: R2 not
listed, one config line added on R1, and no interface listed. Its first reset found the 2026-12-19
session's configuration on R1 and R2 and removed it. The restored comparison gave 0 findings.

What the third Catalyst 8000V run showed, on 2026-12-22, in a new reservation. It gave the same ten
findings, and the two notes its prediction held: the first time a note prediction of this run was
checked in a lab. R3 had its management interface, and nothing else in the comparison moved: the
OSPF and BGP files equal those of 2026-12-20, the routing files differ by R3's three routes in vrf
NCV-MGMT, and the interface files by `enabled`, which captures now hold, and by R3's
GigabitEthernet2, which is up. The two later steps of that session read R3 over SSH and stopped its
link ("R3 over SSH" and "The link-stop run", below).

Assumptions the attempts had to check, each with how it fails and what 2026-11-21, 2026-12-19,
2026-12-20, and 2026-12-22 showed:

- **Try the platforms in the order `iosv`, `cat8000v`, `nxosv9000`.** IOSv is light and needs
  neither a licence nor a boot line; NX-OS 9000v is the heaviest. `probe.sh` says which have a
  node definition and an image first. `add-r3` refuses an R3 of another platform, so remove each
  R3 before the next platform: `bash scripts/lab/run-session.sh second-platform:iosv remove-r3`,
  then put R3's `cat8000v` entry into `testbeds/lab-r3.yaml` and run
  `bash scripts/lab/run-session.sh second-platform:cat8000v remove-r3`. One session cannot hold
  two platforms, because each needs its own R3 entry and the session checks it before any prompt.
  On 2026-11-21 IOSv ran first, and NX-OS next, in a session that began with `remove-r3`.
  Catalyst 8000V ran on 2026-12-19, in a new reservation, in a session that ended with
  `remove-r3`, on 2026-12-20, in the same reservation, with the same session command, and on
  2026-12-22, in another ("The session of 2026-12-22", below).
- **The image exists.** `add-r3` refuses before any change: `the controller has no node
  definition <platform>` or `node definition <platform> has no image`. The probe found all
  three on CML 2.7.2, on 2026-11-21 and on each day since, up to 2026-12-22: `iosv-159-3-m9`,
  `cat8000v-17-15-01a`, and `nxosv9300-10-5-1-f`.
- **R1 Ethernet0/3 is in the topology and free.** `add-r3` refuses, naming the link that uses
  it. The probe found it free on each day.
- **CML can add a link to R1 while it runs.** R1 Ethernet0/3 already exists, so no interface is
  hot-added. If CML refuses, the link POST fails (`could not link R1 Ethernet0/3 to R3: ...`),
  and R3 is left for `remove-r3`. Settled on CML 2.7.2: with R1 running, it linked R1
  Ethernet0/3 to the IOSv R3's GigabitEthernet0/0, and later to the NX-OS R3's Ethernet1/1, and
  reported each link STARTED. On 2026-12-19 it did the same with the Catalyst 8000V R3's
  GigabitEthernet1, and again on 2026-12-20 and 2026-12-22.
- **The form of `configuration` the API accepts.** `add-r3` sends one string; Cisco's client also
  sends a list of named files. If CML drops it, `add-r3` stops with `CML did not keep the day-0
  configuration` before starting R3. If CML keeps it but R3 boots without applying it, R3 comes up
  unconfigured and `wait-r3-up` times out with R1's line protocol up and no OSPF. CML kept the one
  string for all five R3s. The IOSv R3 applied it: at the first poll R1 saw it as an OSPF neighbor
  FULL and a BGP peer with a prefix learned. So did the Catalyst 8000V R3 of 2026-12-19, by the poll
  at 18:57:24 PT, the one of 2026-12-20, by the poll at 20:02:50 PT, and the one of 2026-12-22, by
  the poll at 23:18:42 PT. The NX-OS attempt timed out in `wait-r3-up` with R1 Ethernet0/3 up/up, no
  OSPF neighbor, no BGP peer, and only R2 in R1's CDP table. A read-only look afterwards showed that
  this R3 never loaded NX-OS, so it never read its configuration (the NX-OS attempt, below). Whether
  an NX-OS R3 applies the one string is still open.
- **The image's `boot nxos bootflash:...` line.** A custom day-0 configuration may replace CML's
  template, which carries that line and the management VRF. Symptom: R3's console sits at
  `loader>` and the boot never completes. `add-r3`'s poll does not catch that, because CML
  reports `BOOTED` at the node definition's 480 s boot timeout anyway; only R3's console shows
  it. The console check after the poll stops `add-r3` there only when the console printed fewer
  than 100 characters, and how much a boot that stops at `loader>` prints is not known; with
  more and no boot line, it says that CML also sets `BOOTED` at the boot timeout, and goes on.
  Not settled: `add-r3`'s poll saw the NX-OS R3 BOOTED after 483 s; CML's own event was 478 s
  after its start, at that timeout, not a boot. That R3 never loaded NX-OS, and CML's console
  log for it held 12 characters, with no `loader>` prompt. CML's own default day-0 configuration
  for `nxosv9000` carries a workaround for a boot that stops at `loader>` (an EEM applet that
  sets `boot nxos`); the one `add-r3` sends does not.
- **The interface labels.** `Ethernet1/1`, `GigabitEthernet1`, and `GigabitEthernet0/0` come from
  CML's documentation. If R3 has no interface by that label, `add-r3` stops and lists the labels it
  has. `GigabitEthernet0/0` (IOSv) and `Ethernet1/1` (NX-OS) were on the nodes `add-r3` created on
  2026-11-21, and `GigabitEthernet1` (Catalyst 8000V) on the ones it created on 2026-12-19,
  2026-12-20, and 2026-12-22.
- **Boot time and memory.** `add-r3` refuses up front when free memory is plainly short; CML may
  still refuse the start (`CML has not started R3 (memory or licence; see cml_lab.py inspect)` after
  3 minutes), or a slow boot may outlast the 20-minute wait. The `iosv` node definition asks for 512
  MiB; with 29783 MiB free, `add-r3`'s poll saw that R3 BOOTED after 181 s (CML's events: 177 s
  after its start). The `nxosv9000` one asks for 12288 MiB; with 29757 MiB free, the poll saw BOOTED
  after 483 s (CML's events: 478 s). Neither number is a boot time. The NX-OS one is the node
  definition's 480 s boot timeout; the IOSv one fits the `iosv` timeout of 180 s, an inference from
  the timing, since that R3's console log was not read. The IOSv R3 was up by the first `wait-r3-up`
  poll, at 13:39:35 PT, when R1 saw it as its OSPF neighbor and BGP peer; the NX-OS R3 never loaded
  NX-OS. The `cat8000v` node definition asks for 4096 MiB; with 29896 MiB free on 2026-12-19, the
  poll read that R3 STARTED at 136 s and first saw it BOOTED at 151 s, before the `cat8000v` timeout
  of 250 s, and its console log held a boot line. CML's lab events were not read that day, so the
  two poll times are all that dates that BOOTED. On 2026-12-20, with 29791 MiB free, the poll read
  R3 STARTED at 121 s and BOOTED at 136 s, and its console log held 11670 characters besides
  whitespace, a boot line among them. On 2026-12-22, with 29899 MiB free, it read STARTED at 136 s
  and BOOTED at 151 s, with 12896 characters and a boot line. CML's lab events were not read on
  those days either.
- **The console path and login chain for R3.** `open /default-lab/R3/0`, then for NX-OS the
  admin login. If either is wrong, the pre capture fails at connect for R3 with Unicon's own
  message (`failed to connect to R3`); a device left at a first-boot dialog fails it too, with
  `lab capture failed for R3 during connect: device is at a first-boot setup dialog; ncv will not answer it`,
  and one left at a loader or boot-mode prompt fails it with a message that names that prompt.
  The R3 entry sets no `SENDLINE_AFTER_CRED`, so a prompt already on the screen gets nothing
  after the CML password; a console that prints nothing still gets Unicon's return about 1.5
  seconds after the console server's escape line, and more until it prints something
  (`docs/LIVE.md`, "What the guard does not stop"). For IOSv the path worked: ncv connected to
  R3's console with the CML
  login alone and captured it three times with no connect error. For the Catalyst 8000V on
  2026-12-19 it worked too, with `os: iosxe`: R3's console showed `R3>` at the first connect,
  `enable` gave `R3#` with no password prompt, and at the second and third connects it was
  already at `R3#`. No first-boot dialog appeared, and the connect guard refused none of the
  nine connects that day, nor any of 2026-12-22's. The NX-OS admin login and
  these refusals are still checked against Unicon's mock devices only: ncv never
  connected to the NX-OS R3. After the attempt, an ad-hoc read-only script outside the repo
  opened that R3's console the way ncv does; Unicon timed out with an empty buffer, and CML's
  console log for that R3 held only 12 characters.
- **What the console server shows when a console is opened.** If it replays old console output, a
  first-boot dialog or a loader prompt from R3's boot could still be in that history, and ncv would
  refuse a healthy R3 at connect with the message for that prompt. Open R3's console by hand (`ssh
  -tt developer@10.10.20.161 "open /default-lab/R3/0"`; without `-tt` the console server answers
  `Can't use tty, is there one?`) to see what it shows now. Still open: no connect to an IOSv or a
  Catalyst 8000V R3 has raised a first-boot refusal, and no by-hand look at R3's console is
  recorded. The one later connection to the NX-OS R3's console got nothing back, but that R3 had
  printed only 12 characters to replay.
- **Genie's NX-OS shapes on a real 9000v.** Taken from Genie's test data. A shape the adapter
  does not handle fails the pre capture at a named learn; a string that differs (`direct`, an
  interface name, a state) is named by the no-change check. Still open: no NX-OS capture exists.
  Classic IOS on IOSv needed no adapter change, nor did IOS XE on a Catalyst 8000V.
- **R3's interface stays up when R1 shuts its end.** If not, the change comparison has one finding
  more than predicted, and `check_findings.py` names it as unexpected. Where the file holds `NOTE`
  lines, R3's interface status is then an unexpected note too. On IOSv and on the Catalyst 8000V it
  stayed up, and each run gave nine. On 2026-12-20 and 2026-12-22 it stayed up again, and those runs
  gave their ten.
- **An R3 capture must be read line by line before it is published.** `sanitize_capture.py`'s
  NX-OS rules (`username ... password <type> <hash> role ...` and `snmp-server user ... auth
  ... localizedkey`) were written from NX-OS's documented forms, not from a capture. The IOSv
  capture was read that way: its one secret line, `username admin privilege 15 secret 9` and a
  hash, was replaced by the `username` rule the sandbox routers already needed. The Catalyst
  8000V capture was read the same way: the `username` rule replaced the same line there, the
  `license udi` rule removed its serial (the first capture to meet that rule), and the
  certificate rule removed the body of its `certificate ca 01` under `SLA-TrustPoint`. Nothing
  else needed removing, and the sanitizer needed no new rule. Each config of the 2026-12-20
  capture was compared by script with the published 2026-12-19 one, and differs from it in its
  `Last configuration change` line only. R3's of 2026-12-22 has new lines, so it was read line by line
  again: they are the ones `add-r3` sends, and none is a secret. The NX-OS rules are still untried.

`cml_lab.py remove-r3` ran for the first time at the start of the NX-OS session. It stopped the IOSv
R3, wiped its disks, deleted its link to R1 Ethernet0/3, and deleted the node. On 2026-12-19 it took
the Catalyst 8000V R3 out the same way at the end of the session, and on 2026-12-20 and 2026-12-22
it took that day's Catalyst 8000V R3 out again, on the last day with its management link.

The NX-OS attempt, 21:18 to 21:40 PT (`fixtures/lab-2026-11-21/SOURCE.md` has the details):
`add-r3 nxosv9000` created R3, CML kept its day-0 configuration, `add-r3` linked R1 Ethernet0/3
to R3 Ethernet1/1, and its poll saw R3 BOOTED after 483 s and the link STARTED. R1's side was configured
and R1 Ethernet0/3 was up/up. For 600 s R1 saw no OSPF neighbor and no BGP peer on that link,
and R1's CDP table listed only R2. The run stopped before any capture (exit 1), and nothing from
it is published. ncv never connected to R3, so it is not evidence about ncv on NX-OS. The reset
returned R1 and R2 to the shipped configuration; R3, the NX-OS node, was left in the lab; it was
still there at 22:03 PT.

A read-only look at that R3 afterwards, 21:55 to 22:03 PT, showed why R1 saw nothing. It was two
ad-hoc scripts outside the repo: GET calls to the CML API and one console connection made the
way ncv makes it. They configured nothing, and their logs are not published. What they saw:

- CML's events put R3's `BOOTED` 478 s after its start. That is the `nxosv9000` node
  definition's 480 s boot timeout, not a console line.
- 44 minutes after the start, R3's virtual machine had read 512 bytes from its disk and written
  none, kept one of its two virtual CPUs busy, and sent no packet on the link.
- CML's console log for R3 held 12 characters; the same call returned over a million for each
  of R1 and R2.
- The console connection timed out with an empty buffer.

So that R3 never loaded NX-OS, and CML's `BOOTED` is not proof that a node booted. The day-0
configuration is not the cause, since NX-OS reads it only once NX-OS runs; neither are the link
or ncv. The rest is inference, not proven here: the machine is stuck in its firmware, and the
likely reason is that the sandbox's CML host has an AMD processor. A Cisco employee wrote on the
Cisco Community on 2024-12-04 that some CML reference images, NX-OSv 9000 among them, have boot
issues on AMD
(https://community.cisco.com/t5/cisco-modeling-labs-discussions/which-cml-nodes-are-not-compatible-with-amd/m-p/5232504).

Still open: whether NX-OS 9000v can boot in this sandbox at all (there was one attempt);
everything about ncv on NX-OS, that is the console login with two credentials, a first-boot
dialog, and Genie's NX-OS output. One more item was found on the evening of 2026-11-21,
offline against Unicon 26.8's mock n9k device only: with ncv's connect arguments, Unicon's
NX-OS plugin answered a device at a loader prompt by sending `boot`, and one at a boot-mode
prompt by sending `load-nxos`. No real device was affected. ncv's capture now refuses both
prompts at connect and sends nothing, which is also checked against the mock devices only.

## The admin-state run

An interface an operator shut and one that is down for another reason both read `down`. Since
2026-12-22 a capture also stores what Genie calls `enabled`, and the reason of a `V_OPER` finding ends
with it: whether the post snapshot marks the interface administratively down. This run shows both
endings in one comparison, from one operator command. It was recorded on 2026-12-22
(`fixtures/lab-2026-12-22/admin-state`), and gave its prediction word for word. It ran a second time that
evening, with the same result; those captures are not published.

R1 gets a GRE tunnel from its own Ethernet0/0 to 1.1.1.2, R2's address on the R1-R2 link.
`labctl.py setup-tunnel` sends R1:

    interface Tunnel100
     ip address 172.16.100.1 255.255.255.252
     tunnel source Ethernet0/0
     tunnel destination 1.1.1.2
     no shutdown

The planned change is `labctl.py shut`, the static-route run's `shutdown` on R1 Ethernet0/1, and
nothing else. R1's only route to 1.1.1.2 is that interface's connected 1.1.1.0/24, so it goes too. That
was known from the 2026-09-12 run, which made the same change: its post capture leaves R1's global table
with 10.10.10.0/24 and 10.10.10.100/32, and no default route. Cisco's technote 118361 gives a missing
route to a tunnel's destination as one of three reasons for a tunnel that is up with its line protocol
down. So:

- Ethernet0/1 is down because the operator shut it.
- Tunnel100 is a GRE tunnel that lost its route to its destination. Nobody shut it.

It is not a failed link. R2 has no end for the tunnel, no packet crosses it, and nothing here says what
a cut cable or a dead neighbor looks like.

The script resets both routers, sets up the tunnel, and waits with `wait-tunnel-up` until R1's
`show interfaces Tunnel100` says up and up. If that never comes it stops before any capture. Then the
usual sequence, with `wait-tunnel-down` after the change: it wants `up` with the line protocol `down`,
and not `administratively down`. Each wait prints the two words R1 gave, so the log keeps them. The run
ends with a second `labctl.py reset`, so the tunnel is gone; if only that reset fails, the run says that
the comparisons are done and exits 1.

The prediction, in `scripts/lab/expect-admin-state.txt`:

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (`shutdown` on R1 Ethernet0/1) | 1 | three: `V_OPER R1 interface.Ethernet0/1.oper_status`; `V_OPER R1 interface.Tunnel100.oper_status`; `V_ROUTE R1 routing.vrfs.default.routes.1.1.1.0/24` |
| pre vs restored | 0 | none |

The two `V_OPER` findings differ only in the interface, so the file also gives their reasons, word for
word, in `WHY` lines:

    Ethernet0/1 must be up, is down; the post snapshot marks it administratively down or deleted
    Tunnel100 must be up, is down; the post snapshot does not mark it administratively down

and the report's one note, `NOTE R1 config +1 -0`: the `shutdown` line, which no rule names. On a match
the run's log holds `2 reasons, word for word as predicted`. `ncv diff` prints only a count of findings,
so the reasons themselves are in `output/lab/admin-state-<stamp>-change/report.md` and `report.json`. On
a mismatch the log holds them, in `missing: WHY` and `unexpected: WHY` lines.

What only the run could confirm, and what it showed on R1, IOS XE 17.15 on IOL:

- whether R1's image takes the tunnel's lines: it took all five. If one is refused, `setup-tunnel`
  fails and the run stops before any capture. A part of the tunnel may then be left, and the next
  run's `labctl.py reset` removes it;
- whether the tunnel comes up with no end on R2, as a GRE tunnel without keepalives should: it did,
  by the first poll;
- whether R1 takes its line protocol down when the route goes, and how soon: it was down at the
  first poll, 22 s after the change began. After the undo it was up again within 24 s;
- what Genie's parser makes of a tunnel's `show interfaces`: the record it had given for made-up
  text, up and then down with `enabled` true both times.

## The probe

Two things decide what the next runs can do, and nothing here may guess them: whether the
routers' management addresses (10.10.20.171 and .172, on Ethernet0/2 in vrf Mgmt-intf) answer
over the sandbox VPN, and which node images the controller has. On 2026-09-12 the management
addresses did not answer, and nobody recorded why; the probe recorded what they did on
2026-11-21, 2026-12-19, 2026-12-20, and 2026-12-22 (below). `probe.sh` asks, and changes nothing: it
sends no configuration to any device, every CML call after the login (a POST to
`/authenticate`) is a GET, and `show running-config` is not among the router commands.

1. From this machine: `ip -brief addr show tun0`, `ip route get 10.10.20.171`, and for each
   management address a TCP test of ports 22 and 23 and `ping -c 2 -W 2`. The TCP test has
   four outcomes, and the difference is the question 2026-09-12 left open: `open`; `refused`,
   only when bash's connect error says `Connection refused` (something at that address, the
   host or a filter in front of it, sent a reset); `unreachable (<bash's reason>)` for any
   other connect error, such as `Network is unreachable` or `No route to host` (this machine or
   a router on the way said there is no path); and `no answer in 3 s` (nothing came back:
   dropped on the way or never routed). On 2026-11-21 all four tests gave `no answer in 3 s`.
   On 2026-12-19, and again on 2026-12-20 and 2026-12-22, both port 22 tests gave `refused` and both
   port 23 tests gave `open`.
2. `cml_lab.py inspect output/lab/probe-<stamp>-cml`: the CML version, the node and image
   definitions (each node definition with its boot timeout and boot lines, or `no boot
   section`), memory and CPU in use, and default-lab's nodes, interfaces, and links. Each
   response is saved there as JSON, without configurations, notes, descriptions, canvas
   annotations, or VNC keys. Several response shapes are unverified, so a missing field prints
   as unknown and a call that fails is reported and skipped.
3. `labctl.py probe`, through the console testbed: on R1 and then R2, the management path
   (`show ip interface brief`, `show vrf`, the Mgmt-intf route and ARP tables, `show ip ssh`,
   `show users`, and pings in vrf Mgmt-intf to the gateway 10.10.20.254 and the controller
   10.10.20.161), what Ethernet0/0 and Ethernet0/3 connect to (`show cdp neighbors`,
   `show interfaces Ethernet0/3`), and `show version | include Version`. A command the router
   rejects is printed with its error and the probe goes on. It asks nothing about OSPF or BGP:
   a fresh or reset lab runs neither, and the gate commands print that text during the runs.
4. Three answers, each with the line it came from: do the management addresses answer on port
   22; is R1 Ethernet0/3 free; which of `nxosv9000`, `cat8000v`, and `iosv` have a node
   definition and at least one image.

Everything goes to the screen and to `output/lab/probe-<stamp>.log`, and on its way out its
exit trap warns if a password value reached that log. It exits 1 when the CML
login or the console connection to a router fails, or a router refuses the enable password when
its connect asks for it, since every run needs all three, and 0 otherwise. A console already in
enable mode is asked for no password, so a probe that passes does not prove the enable password;
`run-session.sh` checks it first with `labctl.py enable-check`.

It ran on 2026-11-21, from 12:58 to 13:00 PT, and answered all three questions
(`fixtures/lab-2026-11-21/SOURCE.md`). The management addresses did not answer: no answer on
port 22 or 23 within 3 s and no ping reply, and on both routers `show ip ssh` reported SSH
disabled, with no RSA or EC host keys. R1 Ethernet0/3 was free. CML 2.7.2 had node definitions
for `iosv` (image `iosv-159-3-m9`, 512 MiB), `cat8000v` (`cat8000v-17-15-01a`, 4096 MiB), and
`nxosv9000` (`nxosv9300-10-5-1-f`, 12288 MiB). Each node's image field printed as unknown.

It ran again on 2026-12-19, in a new reservation, from 18:52:05 to 18:52:51 PT
(`fixtures/lab-2026-12-19/SOURCE.md`). This time the management addresses refused port 22,
accepted a connection on port 23, and answered both pings. On both routers `show ip ssh` still
reported SSH disabled with no host keys, so the answer to the first question was still no. A
telnet connection to port 23 was looked at once by hand, outside the session: it showed IOS's
`User Access Verification` and `Username:`. No login was tried there, and ncv has no run over
telnet. R1 Ethernet0/3 was free, and the same three node definitions were there with the same
images and memory.

It ran again on 2026-12-20, in the same reservation, from 19:57:48 to 19:58:31 PT
(`fixtures/lab-2026-12-20/SOURCE.md`), and read the same: port 22 refused, port 23 open, both
pings answered, SSH disabled with no host keys, R1 Ethernet0/3 free, and the same three node
definitions and images. On 2026-12-22, in a new reservation, it ran from 23:08:28 to 23:09:11 PT
(`fixtures/lab-2026-12-22/SOURCE.md`) and read the same again.

## The SSH path (prepared, not run)

Every capture of R1 and R2 reached them through the CML console server. `run-ssh-path.sh` tests one
claim: the access path does not change the evidence. `run-r3-ssh.sh` has tested it on R3 ("R3 over
SSH", below). This run captures R1 and R2 twice in a row, through the console server and then over
SSH to their management addresses, and changes nothing in the lab except `labctl.py reset`, which
returns a used reservation to the shipped configuration.

It has not run. On 2026-11-21 the probe found that neither management address answers on port
22, which would end this run with exit 4 at its port check, and both routers report SSH disabled
with no host keys. So the session did not start it. On 2026-12-19 both addresses refused port
22, and SSH was still disabled, so that session did not start it either. On 2026-12-20 and 2026-12-22
the probe read the same, and neither session started it.

Set up: `cp testbeds/cml-ssh.yaml.example testbeds/lab-ssh.yaml` (gitignored). It reaches R1 at
10.10.20.171 and R2 at 10.10.20.172 on port 22, logs in as the router's local user
(`NCV_SSH_USER`, default `cisco`, and `NCV_SSH_PASS`), and answers the `enable` prompt Unicon
always sends on IOS XE with `NCV_LAB_PASS`. Host keys go to `output/lab/known_hosts`, which the
run deletes before its SSH capture: a new reservation gives the routers new keys, and ssh
refuses a changed one. With that file in place, the runs that capture through
`_lib.sh` (`run-ospf-deadtimer.sh`, `run-ibgp.sh`, `run-bgp-vrf.sh`, and `run-admin-state.sh`) can be
pointed at it
with `NCV_TESTBED=testbeds/lab-ssh.yaml`, and `_lib.sh` then asks for the SSH login. None of them has
gone over SSH. The others use their own testbed: `run-lab.sh`, `run-ospf.sh`, `run-bgp.sh`,
`run-bgp-holdtimer.sh`, and `capture.sh` always capture through `testbeds/lab.yaml`,
`run-ssh-path.sh` and `run-r3-ssh.sh` set their two testbeds themselves, and
`run-second-platform.sh` and `run-link-stop.sh` need a testbed with R3, which `lab-ssh.yaml` does not
have.

The steps:

1. Check that `testbeds/lab-ssh.yaml` exists and ask for the logins, the SSH one included.
2. Port check: both management addresses must accept TCP port 22. If not, the script exits 4
   before anything is reset or captured.
3. `labctl.py reset` through the console testbed, so the routers carry the configuration the
   published intent describes. If it fails, the run stops as the other runs do.
4. Capture `console` through `testbeds/lab.yaml`, with `routing,interface`.
5. Capture `ssh` through `testbeds/lab-ssh.yaml`, with the same features.
6. `compare_captures.py captures/ssh-path-<stamp>/console captures/ssh-path-<stamp>/ssh`.
7. `ncv diff` of the two against `fixtures/lab-2026-09-12/intent-routes.yaml`, the intent of
   the shipped lab.

Then an unnumbered `finish` step, and the log says where the captures and reports are. The
numbers are the ones the script prints, so step N in the log is step N here.

There is no draft intent: the run reuses that published one and makes no change. The prediction:

| Comparison | Exit | Findings |
|---|---|---|
| `compare_captures.py` console vs ssh | 0 | none: the same data in all five sections |
| `ncv diff` console vs ssh, against `intent-routes.yaml` | 0 | none |

The script exits 0 only when both give 0, 3 when it ran to the end but one did not, 4 when the
management addresses do not both accept TCP port 22, 1 when it stopped early, and 2 when it
could not start.
`tests/test_compare_captures.py` pins the comparison on invented snapshots, and
`tests/test_lab_scripts.py` pins the testbed example and the order of the steps; no capture of R1 or R2
over SSH exists.

If the port check fails, the result is "not reachable in this sandbox". That is a finding about
the sandbox, not a failure of the script: run `probe.sh` to record its reasons in the log, as
on 2026-11-21 and each day since, and the console server stays the only path to R1 and R2.

What only the run can confirm, and what the probe has answered already:

- whether the management addresses answer over the VPN at all: on 2026-11-21 they did not; on
  2026-12-19, 2026-12-20, and 2026-12-22 they answered ping and port 23 and refused port 22;
- whether the routers' SSH server accepts the client's key exchange and host key algorithms:
  not askable now, since both routers report SSH disabled with no host keys, and no script here
  enables it on them;
- whether the local user lands in user EXEC and needs `enable`, and whether Unicon handles it
  with the `enable` credential as it did against a mock;
- whether the two captures are identical, or differ in some field the console path renders
  differently. R3's two were identical.

## R3 over SSH

`run-ssh-path.sh` cannot run in this sandbox while R1 and R2 have SSH off. R3 is ours to build, so it can
have SSH on from its first boot: `add-r3 cat8000v` gives it a management address, 10.10.20.190, and an
SSH host key (see "The second-platform run"). `run-r3-ssh.sh` tests the same claim as the SSH path run on
that one router: the access path does not change the evidence. It ran on 2026-12-22, and the claim held
for that router: `fixtures/lab-2026-12-22/r3-ssh` holds the two captures, ncv's first over SSH among them,
with the same data. It made no change, so it is not counted as a run in the root README.

Run it right after `second-platform:cat8000v`, which leaves R3 in the lab with its OSPF and BGP up. It
changes nothing. It has no `labctl.py reset`, because a reset would take R1's side of those away. It
needs no testbed of yours: `testbeds/r3-console.yaml` and `testbeds/r3-ssh.yaml` are committed and ready,
since nothing in them depends on your copy of the lab. R3's login is the admin user `add-r3` made, with
the enable password, so there is no new login to type.

1. `cml_lab.py r3-management`: CML must show a link on R3's management interface. `add-r3` makes that link
   only when nobody answered at the address. Without it the address may be another machine's, so the run
   stops here with exit 1, before it types R3's password there. It stops the same way when no R3 is in
   the lab. What this cannot see is a machine at that address that answers no ping.
2. Port check: 10.10.20.190 must accept TCP port 22. If not, the run exits 4 with one of two lines. A
   refusal means that R3 answers and its SSH server is off, so the day-0 key line did not take. Anything
   else means that R3 is not up, or that its address, its link, or the route back did not take. CML shows
   the link of an R3 that never booted too.
3. Capture `console` through `testbeds/r3-console.yaml`, with `ospf,bgp,routing,interface`.
4. Capture `ssh` through `testbeds/r3-ssh.yaml`, with a fresh `output/lab/known_hosts`: every new R3 has a
   new host key, and ssh refuses a changed one.
5. `compare_captures.py` on the two. This is the run's result.
6. `ncv diff` of the two against `fixtures/lab-2026-12-22/intent-r3-ssh.yaml`, R3's rules of the Catalyst 8000V
   intent.

| Comparison | Exit | Findings |
|---|---|---|
| `compare_captures.py` console vs ssh | 0 | none: the same data in all five sections |
| `ncv diff` console vs ssh, against `intent-r3-ssh.yaml` | 0 | none |

The script exits 0 only when both give 0, 3 when it ran to the end but one did not, 4 as above, 1 when it
stopped early, and 2 when it could not start. Read an exit 3 at step 5 first. Step 6's rules want R3's
OSPF and BGP with R1 up. After a second-platform run that stopped with R1 Ethernet0/3 still shut, step 6
gives findings while step 5 can still give 0, and step 5 is what the run is for.

What the run of 2026-12-22 showed, on a Catalyst 8000V with IOS XE 17.15.1 in this CML:

- R3 took the key line from its day-0 configuration, port 22 was open when the run asked, about nine
  minutes after `BOOTED`, and packets came back through the VRF's default route.
- The login as `admin` landed at `R3#`, and `enable` asked for nothing. ncv sent the same 46 commands as
  over the console (`fixtures/lab-2026-12-22/console-extracts`).
- `compare_captures.py` found no difference in the five section files, the running config included.

That is one image, one address, and one collector, on a router these scripts configured for it. It
says nothing of R1, R2, or a router whose SSH somebody else set up. When the key, the address, or
the way back does not take, the run ends with exit 4 within a few seconds of its port check, and no
other run is touched.

## The link-stop run

Each interface that went down in a published capture of this lab was one an operator shut, but for the
admin-state run's tunnel. This run takes the link away instead: CML stops the link between R1 Ethernet0/3 and R3
GigabitEthernet1, and no router gets a command. It was recorded on 2026-12-22
(`fixtures/lab-2026-12-22/link-stop`) and gave its prediction. It is optional in a session: leave it out
first when time is short.

Do not expect an interface that is down. Cisco's CML 2.7 page on IOL nodes says that turning a link off
"stops forwarding packets, but there's no link loss", and that the interface is still shown as up. The run
showed that on both ends: R1's, an IOL interface, and R3's, a Catalyst 8000V one. Every interface rule
passed, and only the adjacency and route rules saw that the link was gone. So on a Cisco router
no capture holds a failed link yet, and this run will not give one while CML behaves so.

`cml_lab.py stop-r3-link` finds R3 and its link to R1, sends `PUT /labs/{id}/links/{id}/state/stop`,
and reads the link's state until it is `STOPPED`, for at most 15 s. `start-r3-link` does the same
with `start` and `STARTED`. The paths are the ones Cisco's client virl2_client 2.7 uses, and CML
2.7.2 took both on 2026-12-22.

Run it after `second-platform:cat8000v`, before any `reset` or `remove-r3`: it uses the R3, the OSPF,
and the BGP that run leaves, with that run's testbed and intent. It has no `labctl.py reset`, which
would take them away.

1. `wait-r3-up 60`: R1 must see R3 as its OSPF neighbor FULL and its BGP peer with a prefix learned. If
   not, it stops with exit 1 before any capture.
2. Pre capture of all three routers and the no-change check.
3. The change: `cml_lab.py stop-r3-link`.
4. `wait-r3-down 60`, then a fixed 15 s for R3's own timers.
5. Post capture and compare, against `scripts/lab/expect-link-stop.txt`.
6. `cml_lab.py start-r3-link`, then `wait-r3-up 120`. There is no restored capture.

Once step 3 has asked for the stop, every way out starts the link again, a failed step and Ctrl-C
included. If that fails too, `remove-r3` deletes the link with R3, and `add-r3` starts one that it finds
stopped.

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (the R1-R3 link stopped in CML) | 1 | eight: `V_ADJ` ospf and bgp on R1 (neighbors 3.3.3.3 and 10.1.3.3) and on R3 (neighbors 1.1.1.1 and 10.1.3.1); `V_ROUTE` R1 3.3.3.3/32 and 172.16.3.0/24; `V_ROUTE` R3 1.1.1.0/24 and 10.10.10.0/24 |

and one note, `NOTE R2 unlisted`, since no config line changes on any router. Those are the
second-platform run's ten less two, R1's `V_OPER` and its own connected 10.1.3.0/24.

Before the run this prediction was weaker than the others. Cisco's page speaks for an IOL interface,
which is R1's end. Of the others it says one sentence, that the behavior "matches that of other node
types in CML", and R3 is a virtual machine. The predicted outcome came, on one link and once. That
does not rule out the two others, and the header of `expect-link-stop.txt` still gives the exact
lines of each. R3's end can read down, the likelier surprise: one finding and one note more. Or R1's
can: two findings more, one of them a `V_OPER` whose reason ends that the snapshot does not mark the
interface administratively down. With either the run exits 3. That is a result, not a failed run.

`tests/test_next_runs.py` checks all three outcomes: the first on the recorded captures, and the other two
on those with one end changed to read down, which is made up.

## An always-on sandbox

Every other run here is for the CML lab, which one person reserves and changes. `run-always-on.sh` reads
one of the devices Cisco keeps on for everyone, for evidence that lab cannot give: NX-OS above all, whose
node never loaded there. [docs/ALWAYS-ON.md](../../docs/ALWAYS-ON.md) has the steps for the person who runs it,
from finding the sandbox to reading how the run ended.

It ran on 2026-12-23 on Cisco's always-on Catalyst 9000v, a virtual switch on IOS XE, and went to its end in
three and a half minutes. Both captures hold the same data. They are published in
`fixtures/always-on-2026-12-23` and are no run. The always-on run has not run on NX-OS: that morning Cisco's
catalog showed the NX-OS card under maintenance.

What makes it another kind of run:

- **It only reads.** The device is shared, so there is no change, no reset, and no prediction. It captures
  `first`, writes an intent from that capture with `intent_from_snapshot.py`, waits 120 s (`NCV_GAP`),
  captures `second`, and compares. The capture against its own intent must exit 0. What differs between
  `first` and `second` can be anyone's change, so it is recorded and never changes the run's exit.
- **`raw_learn.py` goes first.** One feature Genie cannot learn fails a whole `ncv snapshot`, which then
  keeps nothing. So this reads the device once, keeps the raw answers, masked, and names the features the
  captures can ask for.
- **It has checks of its own in place of `lab_init`.** `lab_init` wants the VPN and the CML logins. The
  address, port, and user name are typed by a person, and two of them reach a shell string and all three
  the `ssh` command, so anything but a plain host name, a number, and a plain user name is refused with
  exit 2 before it is used.
- **It gives `keep_transcripts.py` no testbed.** The testbeds here hold the CML lab's addresses, and with
  one that tool would leave out every session with a sandbox. The extract is kept on every way out after
  the questions: when a connect fails, it is where ssh's own reason stands.

It exits 0 when it ran to the end, 1 when it stopped early, 2 when it could not start, and 4 when the
port does not answer. The testbeds, `testbeds/always-on-nxos.yaml` and `testbeds/always-on-iosxe.yaml`,
are committed and hold no address. `tests/test_always_on.py` runs the whole of it with real Unicon and
Genie against a made-up `ssh` that answers with Genie's sample text, once as an NX-OS device and once
as an IOS XE one. That rehearses the scripts and says nothing of a sandbox. `tests/test_always_on_evidence.py`
replays the two published captures.

On NX-OS `compare_captures.py` should always report a config line or two, since a running config there
starts, in Cisco's samples, with comment lines that hold the time it was printed. The notes in ncv's
report leave comment lines out.

## Running a session

Run from WSL or Linux: pyATS does not install on native Windows, and the VPN check uses
`ip`. The scripts find the repository root from their own location, so any working
directory works.

1. Reserve the sandbox, connect its VPN, and confirm the console server answers.
   `docs/LIVE.md` has the steps and the traps.
2. `cp testbeds/cml-console.yaml.example testbeds/lab.yaml` (gitignored) and adjust it if
   the lab differs.
3. `.venv/bin/python -m pip install -e '.[dev,lab]'` once. The scripts use
   `.venv/bin/python`; set `NCV_PYTHON` to use another interpreter.
4. `bash scripts/lab/run-lab.sh`, `run-ospf.sh`, `run-bgp.sh`, `run-bgp-holdtimer.sh`, `run-ospf-deadtimer.sh`, `run-ibgp.sh`, `run-bgp-vrf.sh`, or `run-admin-state.sh`. Each asks for the CML
   username and password and the routers' enable password (`NCV_CML_USER`, `NCV_CML_PASS`,
   `NCV_LAB_PASS`), unless they are already set; the logins last only while that script runs.
   Each stops before touching the lab if the no-change check is not clean. A run that sources
   `_lib.sh` exits 0 when every comparison gave its predicted exit and the change comparison its predicted findings, and notes where the file predicts them, 3 when it ran to
   the end but did not, 1 when it stopped early, and 2 when it could not start (no VPN, no
   testbed file, or no answer to a login prompt). One that stops early still stops and saves
   its packet capture on the way out, and every exit after the logins scans the log for a
   password value. To run the newer runs one after another with one
   login, use `bash scripts/lab/run-session.sh` instead (see "A whole session with one login"
   below). The nine run scripts that source `_lib.sh`, `probe.sh`, and `run-session.sh` print
   their header with `-h` and start nothing; those that take no argument refuse any other with exit 2.

`probe.sh` takes the same logins and is safe to run first on any reservation: it only reads.
`run-r3-ssh.sh` and `run-link-stop.sh` need the R3 that a Catalyst 8000V second-platform run leaves.
`run-ssh-path.sh` also needs `testbeds/lab-ssh.yaml` and asks for the routers' SSH login, and
its exit 4 means the management addresses do not both accept TCP port 22 in this sandbox, a
result recorded
before anything is reset or captured, not a run that stopped early.
`run-second-platform.sh <platform>` needs `testbeds/lab-r3.yaml`, adds R3 to the lab, and
leaves it there: `bash scripts/lab/run-session.sh remove-r3` takes it out, asking for the
logins. Neither `cml_lab.py` nor `labctl.py` asks for a login, so `run-session.sh remove-r3`
and `run-session.sh reset` are the way to run them after a script has ended. To run one
directly, set the logins with prompts that keep the passwords out of shell history first
(`labctl.py` also needs the enable password):

    read -rp 'CML user: ' NCV_CML_USER; read -rsp 'CML password: ' NCV_CML_PASS; export NCV_CML_USER NCV_CML_PASS
    read -rsp 'Enable password: ' NCV_LAB_PASS; export NCV_LAB_PASS
    .venv/bin/python scripts/lab/cml_lab.py remove-r3
    .venv/bin/python scripts/lab/labctl.py reset

`NCV_TESTBED` picks another testbed file for `labctl.py` (a relative path is read from the
repository root), and `labctl.py reset` returns a reused reservation to the shipped
configuration: it removes only what these scripts add (the `NCV-` ACLs, `router bgp` 65001,
65002, and 65010, `router ospf 1`, the link's shutdown and OSPF timers, Loopback0, Loopback1,
Loopback100, Ethernet0/1.100, Tunnel100, a reused Ethernet0/3, and vrf NCV), and never touches the
management path or the
static routes. It never touches R3 either; `run-session.sh remove-r3` removes it. The gate commands `check-hold-time`, `check-dead-time`, `check-ibgp-hold-time`,
and `check-vrf-hold-time` print each router's show command and the raw output they parsed
before their reading, so the run log keeps the real text: no snapshot holds it. The 2026-11-21
logs hold it (for example `Hello 1, Dead 4` from IOS XE 17.15), but run logs are not published.

Captures land in `captures/<run>/`, reports and the log in `output/lab/`. Both directories
are gitignored, and the captures hold the lab's running configs.

## A whole session with one login

On 2026-11-20 every script asked for the three logins again, and a password pasted into a
hidden prompt in an embedded terminal did not arrive, so each run cost several attempts.
`run-session.sh` asks once and runs the named runs in order:

    bash scripts/lab/run-session.sh [name ...]

The names are `probe`, `ospf-deadtimer`, `ibgp`, `bgp-vrf`, `admin-state`, `ssh-path`,
`second-platform:<platform>`, `r3-ssh`, `link-stop`, `reset`, `remove-r3`, and `enable-retry`. `reset` runs
`labctl.py reset`, `remove-r3` runs `cml_lab.py remove-r3`, and `enable-retry` runs
`labctl.py enable-retry`, each with the logins the session asked for, since the logins last only
while a script runs. `enable-retry` is in no default and no run calls it; "What a retry soon
after a refusal meets" below says what it does. Run it from the WSL clone
(`~/network-change-validator`), which must be on current `main`, with `testbeds/lab.yaml` in place
and `testbeds/lab-ssh.yaml` or `testbeds/lab-r3.yaml` copied there when `ssh-path`,
`second-platform:<platform>`, or `link-stop` is named. It refuses an unknown name, a platform
`cml_lab.py`'s table does not have, a missing `testbeds/lab-ssh.yaml` when `ssh-path` is named,
a missing `testbeds/lab-r3.yaml` (or `NCV_TESTBED`) or one whose R3 has another `os` when
`second-platform:<platform>` is named, and a
`scripts/lab/intent-second-platform-<platform>.yaml` or
`scripts/lab/expect-second-platform-<platform>.txt` for that platform that is missing or that
`check_inputs.py` cannot read, or a pair whose OSPF lines do not match, all before any prompt,
with the messages the run scripts
themselves give. `link-stop` is refused in the same way without an R3 testbed for a Catalyst 8000V, or
when its intent and expect file cannot be read or do not match. Then it checks the VPN, asks for `NCV_CML_USER`, `NCV_CML_PASS`, and
`NCV_LAB_PASS` until each is not empty (and for `NCV_SSH_USER` and `NCV_SSH_PASS` only when
`ssh-path` is named), and checks the CML login once with `cml_lab.py check-login`: that password
is also the console server's login, so a wrong one would fail every run. Each run's own
`lab_init` then finds the logins set and does not ask again.

Then it checks the enable password once with `labctl.py enable-check`: on R1 and then R2 it
connects, sends `disable` and then `enable`, and disconnects. That is one exec command more than
a connect sends, and no configuration. A connect alone seldom asks for the password: Unicon
leaves a console in enable mode, and in the session that worked on 2026-12-19, 21 of 23
connects found `#` and only one was asked for it. Earlier that day a wrong enable password
stopped three starts at the probe; with no probe first, each run could have failed in turn at
its own `labctl.py reset`. The check goes through `NCV_TESTBED` when it is set, else
`testbeds/lab-r3.yaml` when the first name that reaches a router is
`second-platform:<platform>` or `link-stop`, else `testbeds/lab.yaml`. It runs before `probe` too. It is
skipped when every name is `remove-r3`, and skipped with a step that says so when its testbed
file is missing, since the runs that use that file cannot reach the routers either. For each
router that passes it prints `R1: the enable password was accepted` (or `R2`). When either
fails, the session prints `the enable check failed (see the lines above); nothing ran` and exits
2; its exit trap then warns if a password value reached its log. Run by hand on Unicon's mock devices it took
25 to 29 s: two connects of a few seconds each, and Unicon's 10 s wait after each disconnect.
`tests/test_labctl_unicon.py` runs it on those mocks with that wait set to 0. It first ran
against the lab on 2026-12-20, where it printed `R1: the enable password was accepted` and the
same line for R2. It first met a refusal there on 2026-12-21, in the check described below.

When a router refuses the enable password, every `labctl.py` command prints one line in place of
Unicon's error, for example ``R1: the router refused the enable password (NCV_LAB_PASS). Its console
answered and asked for it after `enable`, so the CML login worked.`` Unicon reports a refusal as
`CredentialsExhaustedError ... ['default']`, the error a wrong CML login also gives, so the line is
chosen from the console transcript Unicon keeps: after the last `enable` Unicon sent, the console
showed password prompts and nothing else, the shape of the five refused connects of 2026-12-19
(`fixtures/lab-2026-12-19/console-extracts`). The transcript itself is never printed, since a device
that echoes what is typed would put the password in it. One other failed connect has a line of its
own, a console that was still at a password prompt when it was opened: ``R1: its console was already
at a password prompt when it was opened, most likely left there by an enable password refused a
moment ago. This connect never asked for the enable password, so it does not say whether
NCV_LAB_PASS is right. Start again: on the one router where this was seen, the next connect was
accepted. If this line comes back, wait a minute first.`` It is chosen from the text this connect
added to the transcript, since Unicon writes every connect of one device into one file: after the
console server's `Escape character is` line, a `Password:` prompt or a refusal such as `% Bad
passwords` came before any device prompt. R2 gave that shape twice on 2026-12-22 ("What a retry soon
after a refusal meets", below), and before that a stand-in console did, made up from what IOS
documents (`tests/ios_console.py`). Any other failed connect prints the error as before, `R1: could
not connect: <type>: <message>`, and `reset`, the setups, and the waits now end with that line and
exit 1 instead of a traceback. The message is Unicon's own text, and the transcript rule does not
cover it: on a mock it ran to a second line that quoted the output of a connect-time command. The
password scan is what watches it. Every script that sources `_lib.sh` and calls `lab_init`, the
probe included, scans its log once on its way out, through its exit trap, whatever its exit: a run
that stops early scans its log too. `run-session.sh` has an exit trap of its own that scans the
session log, after a refused CML login, a failed enable check, and Ctrl-C too. Each warns when a
password value is in the log, without printing it. No transcript of a refused CML login exists, so
that case keeps the generic line.

The scan looks for the exact value anywhere in the log, so a short or common password also
matches ordinary text, and the warning says so. With the password "wrong", the session's own
step "a wrong one fails every run" is enough. The warning still stands then: the log holds the
value, and the warning line tells a reader so. A log with no warning is not proved clean: the
scan cannot see a value that a tool split across two lines or encoded.

On 2026-12-21 the check met a refusal on real routers for the first time. In the reservation
the 2026-12-19 and 2026-12-20 sessions used, `bash scripts/lab/run-session.sh probe` was started
three times, in the lab clone at `8974c33` on `main` (ncv 0.1.0; Genie, Unicon, and pyATS 26.8
on Python 3.12.14). For the first start the operator typed a made-up password on purpose. For
the second and third the operator was asked to type the routers' enable password, and the
routers refused what was typed both times. What was typed is not known, so why the second and
third starts were refused is not known either. No start that day had its enable password
accepted. Each start's log is seven lines: the session and CML login steps, `the CML login was
accepted`, the enable check step, ``R1: the router refused the enable password (NCV_LAB_PASS).
Its console answered and asked for it after `enable`, so the CML login worked.``, the same line
for R2, and `the enable check failed (see the lines above); nothing ran`. The probe never ran,
nothing in the lab was changed, and no capture was taken. The times are Pacific time, from the
collector's clock:

| Start | Log | Session began | Enable check |
|---|---|---|---|
| 1 | `session-20261221-1229.log` | 12:29:19 | 12:29:20 to 12:29:52, 32 s |
| 2 | `session-20261221-1230.log` | 12:30:13 | 12:30:14 to 12:30:42, 28 s |
| 3 | `session-20261221-1250.log` | 12:50:39 | 12:50:39 to 12:51:08, 29 s |

No log holds a password warning. The session then ran its password scan on this path before its
last step, and the scan prints only when it finds a value, so no line shows that it ran. The
script exits 2 after that step; the logs do not record the exit.

Unicon's six console transcripts (not published) were read through a filter that showed a line
only when it was a bare prompt, a prompt with a known command, a password prompt, or one of
Unicon's own banner lines, and showed every other line as its length. No password was read.

- Start 1, 56 lines for each router. On connect each console was already in enable mode, at
  `R1#` (`R2#`), where the 2026-12-20 session had left it. Unicon's connect sent `enable`, was
  asked for nothing, and ran its own setup commands. `enable-check` sent `disable`, and the
  prompt became `R1>` (`R2>`). It sent `enable`, and the console printed `Password:` three
  times with no `#` prompt after. The transcript ends at the third `Password:`, and it holds no
  line beginning `%`, such as `% Bad secrets`: Unicon stopped reading at the third prompt.
- Starts 2 and 3, 27 lines for each router. On connect each console was at its plain user
  prompt, `R1>` (`R2>`), not at a password prompt. Unicon's own connect sent `enable`, and the
  console printed `Password:` three times with no `#` prompt after. So these refusals came at
  the connect, before `enable-check` sent anything, and it printed the same refusal line.
- In every transcript the lines the device printed end with CR LF, and Unicon's own lines end
  with LF.

What was seen after a refusal is not the same on the mocks and on these routers. On the mocks it was
seen at a connect right after the refusal, and on the routers about 46 to 48 s after it. On Unicon's
mock devices a device that refuses is left in user mode at its password prompt, where a connect that
passed leaves it in enable mode. Against an IOS-like mock, a connect right after a refusal met that
prompt and failed with the generic line, whatever password it was given. When the prompt was the
third one and showed only after a key was pressed, the error was `UniconAuthenticationError: Bad
Password sent to device`. In the three other cases tried, it was `CredentialsExhaustedError ...
['default']` again. R1's start 1 transcript was last written at 12:29:26 and its next connect opened
at 12:30:14, about 48 s later. R2's was last written at 12:29:42 and its next connect opened at
12:30:28, about 46 s later. Each console was then back at its plain user prompt, and that start,
with a password the routers also refused, was refused at the connect with the same line. Start 3
came about 20 minutes after start 2 and went the same way. So that day no connect met a console left
at its password prompt, and neither error was seen. That does not disprove what the mocks showed,
and R2 did show it on 2026-12-22, below. Both start 1 transcripts end at the third `Password:`, and
what the routers printed after it is not known. So how long a real console stays at that prompt is
not known from that day: the next thing seen is the plain user prompt, about 46 to 48 s later. On
2026-12-19 the first retry came 14 minutes later and found `R1>` and `R2>`. The second came 18
minutes after that and found `R2>`, with R1 already in enable mode at `R1#`. The check left both
consoles in user mode, where the earlier sessions had left them in enable mode. No run depends on
the mode, since every connect sends `enable`.

What the 2026-12-21 check does not show: a start right after a refusal whose password is
accepted, since all three starts were refused; a retry sooner than about 46 s after a refusal;
what the routers printed after the third `Password:`; the password warning, since no log has
one and the made-up password matched no log text; anything on R3, on IOSv, or on NX-OS, since
only R1 and R2 were in the lab; and why the second and third starts were refused.

On 2026-12-22, in a new reservation, a start after a refusal worked: R1 and R2 refused the enable
password in the start of 19:37:55 and accepted it in the start of 19:40:04, about two minutes after
R1's refusal.

So after a refusal, check the password and start again. There is no need to wait first. If the line
about a password prompt comes, that connect found the prompt of the refusal before it, and most
likely ended it, so start once more. If the line comes back, wait a minute: about 46 to 48 s after a
refusal both consoles were free on 2026-12-21, and 40 s after one R2's was on 2026-12-22. This rests
on R2 on one evening, and on R1 for the last wait only.

### What a retry soon after a refusal meets

`enable-retry` is there to say whether a right enable password is accepted right after a refused
one, and what a start sooner than 46 s after a refusal meets. It ran on R2 on 2026-12-22, at the end
of that day's session, and answered both for that router on that evening.

    bash scripts/lab/run-session.sh probe enable-retry

Name it last, since it refuses R2 a password on purpose. It works on R2 alone, which the runs
change least. First it asks R2 for the typed enable password, and stops when that is refused.
Then, three times, it sends `disable`, `enable`, and two made-up answers, leaves the third
`Password:` prompt open as Unicon does when it has no more passwords, and closes the connection.
It then connects with the right password. The first try comes 0, 20, and 40 s after a refusal, a
different wait each time. When that try fails it tries again at once, and for the last time 60 s
after the refusal. It prints one line for each try. On 2026-12-22 it printed:

    R2: the enable password was accepted; now made-up ones are sent on purpose, 3 times
    R2: refusal 1 of 3: two made-up passwords refused; the right one is tried 0 s later
    R2: 0 s after the refusal: not accepted: its console was still at a password prompt (UniconAuthenticationError)
    R2: 3 s after the refusal: accepted
    R2: refusal 2 of 3: two made-up passwords refused; the right one is tried 20 s later
    R2: 20 s after the refusal: not accepted: its console was still at a password prompt (UniconAuthenticationError)
    R2: 23 s after the refusal: accepted
    R2: refusal 3 of 3: two made-up passwords refused; the right one is tried 40 s later
    R2: 40 s after the refusal: accepted
    R2: done; its console is at its enable prompt

Those are the lines the stand-in console had given. The transcript of these six connects is
published (`fixtures/lab-2026-12-22/console-extracts/R2-cli-20261222T233229373.txt`), and it shows
more than the lines do:

- The two tries that were not accepted met `% Bad passwords` and then `R2>`. `labctl.py` had sent
  nothing since the connection opened. Most likely the Return Unicon sends to a silent console was
  the third wrong answer, and it ended the prompt. The extract does not show the Return itself. The
  stand-in had printed `% Bad secrets`. R2's configuration holds an `enable password` line and no
  `enable secret`, so the stand-in prints R2's words now.
- The next connect opened about 3 s after those and found `R2>`. `enable` then asked for the password once
  and took it.
- 40 s after the third refusal the console was at `R2>` already.

What is not known: when an open prompt ends by itself, since R2's was there after 20 s and gone after 40;
what R2 prints then; and what R1, R3, or any other image does.

The seconds are when the try began; the connect itself takes a few more. A try that is not
accepted ends in one of three ways: `not accepted`, when the console was still at a password
prompt; `refused`, when it asked for the enable password and did not take it; and `no answer`,
for anything else. The error's type follows in brackets, never its message. Exit 0 means that
every round ended with the right password accepted, whatever the first tries met: the lines are
the result, so read them. When R2 does not take the right password again, or the made-up answers
do not go as expected, it says so, stops, and exits 1. It sends no configuration, prints no
password, and leaves R2 at its enable prompt when it exits 0.

It takes about 2 minutes on top of the session's login checks: 90 s on R2, and 80 to 90 s on the
stand-in. It can take about 4 when every round needs its last try. A session that names it alone
adds about half a minute for the enable check. It gives R2 wrong answers: six made-up ones, and one
more in each round whose first try finds the prompt still open, because Unicon's Return on opening
is an empty answer there. That made eight on the stand-in, and most likely on R2. When the console
shows `Password:` again on opening, Unicon types the CML password there too. Three rounds were
chosen to keep that number small. Ctrl-C closes the connection and does not wait, so the console may
be left at the open prompt; the next connect most likely ends it.

The order a first session should use:

1. `bash scripts/lab/run-session.sh probe`, then read its three answers: whether the
   management addresses answer on port 22, whether R1 Ethernet0/3 is free, and which
   second-platform images exist.
2. `bash scripts/lab/run-session.sh ospf-deadtimer ibgp bgp-vrf reset`: the runs that need
   nothing beyond the three logins. With no names, the script runs `probe` and then these.
3. `ssh-path` only if the probe says both management addresses answer on port 22, and
   `second-platform:<platform>` only if it says R1 Ethernet0/3 is free and that platform has an
   image. `reset` returns R1 and R2 to the shipped configuration but does not remove R3;
   `remove-r3` does, for example `bash scripts/lab/run-session.sh second-platform:iosv
   remove-r3`.

The 2026-11-21 sessions went this way: `probe ospf-deadtimer ibgp bgp-vrf reset`, then
`second-platform:iosv reset`, then `remove-r3 second-platform:nxosv9000 reset`. `ssh-path` was not
named, because the probe found port 22 silent. The 2026-12-19 session was `probe
second-platform:cat8000v remove-r3`, with no `reset` at its end, so R1 and R2 kept that run's OSPF
and BGP configuration; `ssh-path` was not named, because the probe found port 22 refused and SSH
disabled. The 2026-12-20 session was the same command, again with no `reset` at its end. `ssh-path`
was not named, and the probe again found port 22 refused and SSH disabled. "The session of
2026-12-22", below, has the next one.

A run that fails does not stop the session: every run script but `run-r3-ssh.sh` and
`run-link-stop.sh` starts with `labctl.py reset`, so the next one starts clean. Those two use what the
second-platform run left, reset nothing, and say so when there is nothing to use. Two things stop it, because every later run would fail the same way:
a run that could not start (exit 2: the VPN dropped, or a testbed file or a login is missing)
and a failed probe (the CML login, a console connection, or the enable password). The script
then prints the names still to run as a ready command, for example
`bash scripts/lab/run-session.sh ibgp bgp-vrf reset`; Ctrl-C prints the table so far and the
same command. A stopped run may leave its change on R1. `change.sh ...-undo` removes it but
asks for the logins again; the next run's `labctl.py reset` removes it just as well.

Each run gets its own `NCV_STAMP`, `<session stamp>-<n>`, so its log is
`output/lab/<run>-<session stamp>-<n>.log`. At the end a table goes to the screen and to
`output/lab/session-<stamp>.log`, with each name, its exit status, what that means, and where
its log is:

| Exit | Meaning in the table |
|---|---|
| 0 | every comparison gave the predicted exit and the change comparison gave exactly the predicted findings (for `probe`: it finished, read its three answers; for `ssh-path` and `r3-ssh`: both comparisons gave exit 0; for `reset`: it sent what R1 and R2 needed; for `remove-r3`: R3 and its link are out of the lab, or were not there; for `enable-retry`: R2 took the right enable password again after each refusal) |
| 3 | ran to the end, but a comparison, the findings, a reason, or the notes differed from the prediction: read the report |
| 1 | stopped early, shown with where it stopped: the last `== ` line of its log before what the run's exit trap adds, the steps that stop a packet capture left running or start the link `link-stop` stopped, and the password warning (for `probe`: the CML login, a console connection, or the enable password failed; it ran to its end, so no line says where it stopped) |
| 2 | could not start |
| 4 | from `ssh-path`: the management addresses do not both accept TCP port 22 in this sandbox; from `r3-ssh`: R3's management address does not accept TCP port 22 (a result, both times) |
| `interrupted` | Ctrl-C during that run |
| anything else | unexpected (N) |

For `reset`, `remove-r3`, and `enable-retry`, any exit but 0, Ctrl-C included, reads
`labctl.py reset failed (N)`, `cml_lab.py remove-r3 failed (N)`, or
`labctl.py enable-retry failed (N)`, and their output is in the session log.

The session exits 0 only when every named run exited 0, 3 when it ran every name but one did not, 1
when it stopped before the last name, 2 when it could not start, and 130 on Ctrl-C. No log line
holds a password, and the script never traces itself. `tests/test_lab_lib.py` runs it with stand-in
run scripts, and it drove the three sessions of 2026-11-21 and the sessions of 2026-12-19,
2026-12-20, and 2026-12-22. Two tests there also run `probe second-platform:cat8000v remove-r3` with
the real `probe.sh` and `run-second-platform.sh` and only the lab replaced: the tools that reach it
log their calls, and `ncv snapshot` copies the 2026-12-19 capture. That is a rehearsal of the
scripts, not a lab run. The whole command of the 2026-12-22 session is rehearsed there the same way
("The session of 2026-12-22", below). Other tests there run the whole of `run-bgp-holdtimer.sh` the
same way, on the 2026-11-20 captures.

### The console transcripts a session keeps

Unicon writes everything a console shows during a connection to a transcript in `/tmp`, and WSL
empties `/tmp` when it restarts. A transcript is the only record of what a router printed at a
password prompt. So on every way out after the login prompts, a failed check and Ctrl-C included,
the session's exit trap runs `keep_transcripts.py`, which writes a masked extract of each of this
session's transcripts to `output/lab/session-<stamp>-unicon` and says so in one line of this
form:

    kept 6 masked console transcripts in output/lab/session-<stamp>-unicon (newer ones left out: 9 not spawned by ssh)

- **Which transcripts.** The stamp in the name is at or after the session's start, Unicon spawned
  the console with ssh, and that ssh went to an address a testbed names (`testbeds/*.yaml`, and
  `NCV_TESTBED` when it is set). A name and a time are not enough, because the test suite's mock
  devices leave transcripts with the lab's names in the same folder. The line counts the newer
  ones it left out, and why. It cannot tell a transcript that something else wrote through ssh to
  a lab address during the session. When the count is not what the session did, copy
  `/tmp/R*-cli-*.log` aside before WSL restarts.
- **What an extract holds.** Every marker line Unicon wrote itself, and what the console showed
  while it was opened, at `enable` and `disable`, and at the two connect-time commands. What any
  other command printed is left out, `show running-config` included: the marker line of any other
  service closes the kept part, in each of the forms Unicon writes that line.
- **What is hidden.** Every login value, the user names included, reads `<hidden>`, and so does
  whatever follows a password prompt, whether or not anything was typed there. After a password
  prompt a line the script does not know is hidden too, so a `<hidden>` alone on a line can be a
  console message that is no secret: the transcript in `/tmp` still has it. When an `expect` times
  out, Unicon writes a report of its own under its marker line, and the report quotes the last
  text Unicon sent and what the console showed after it: `Command sent` and `Got` read `<hidden>`
  there. `enable-retry` is the one command here that calls `expect`, so the text sent would be a
  made-up answer, but an extract shows no answer at a password prompt, whatever it was. That
  report was seen on the stand-in console only, when it was made to take a made-up answer.
- **The check.** Before it writes, the script looks for every login value in the masked text,
  also over line breaks. If one is left it keeps nothing for the whole session, and says so
  without printing it.

It changes neither the session's exit nor any transcript. The transcripts in `/tmp` are not masked,
and a capture's holds the routers' configuration with its passwords. An extract still holds
addresses, host names, and banners, so read it before you publish it. The exit trap first ran on the
lab at the end of the session of 2026-12-22. It kept 55 extracts, one for each device a command
connected to, and left out 108 newer transcripts that Unicon had not spawned with ssh: the test
suite's mock devices had written them on the same machine that evening. Three of the 55 are
published, in `fixtures/lab-2026-12-22/console-extracts`. Before that the script had been run on
copies of that evening's earlier transcripts: it kept the six of the three starts and left out the
eleven others that were newer than the start time it was given.

On 2026-12-22 a whole `run-session.sh enable-retry` also ran offline. R1 and R2 were stand-in
consoles (`tests/ios_console.py`) behind a made-up `ssh`, and the CML login check was a stand-in
too; `labctl.py`, Unicon 26.8, and the exit trap were the real ones. It took 109 s and exited 0,
and the trap kept three extracts: the enable check's R1 and R2, and the one transcript
`enable-retry` wrote for all its connects. In a second run the stand-in was made to take a made-up
answer: `enable-retry` printed `R2: sending the made-up passwords did not go as expected
(SubCommandFailure); stopping, with one more connect in 60 s`, got back in, and the session exited
3. That is a rehearsal of the scripts, not a lab run.

## The session of 2026-12-22

One start with one login, from 23:07:56 to 23:33:58 PT, on `main` at `ae886dd`. All eight steps exited 0,
and every finding, note, and reason came as predicted. `fixtures/lab-2026-12-22/SOURCE.md` has the record.
The command, from `~/network-change-validator` in a real WSL terminal, with the sandbox VPN up:

    bash scripts/lab/run-session.sh probe admin-state second-platform:cat8000v r3-ssh link-stop remove-r3 reset enable-retry

Another session like it is the same command. `tests/test_lab_lib.py` runs it with only the lab replaced:
every script is the real one, the tools that would reach the lab write down their calls, and the captures
are the ones this session gave.

| Step | Minutes | May be left out | What it showed |
|---|---|---|---|
| the login and enable checks | 0.5 | no | CML, R1, and R2 took the passwords |
| `probe` | 0.7 | no | R1 Ethernet0/3 free, the three R3 images there, port 22 refused on R1 and R2 |
| `admin-state` | 4.9 | no | both endings of a `V_OPER` reason in one report, and a tunnel in a capture |
| `second-platform:cat8000v` | 11.8 | no | the ten findings again and the two predicted notes, R3's management link, and `add-r3`'s packet line |
| `r3-ssh` | 1.1 | no, but it may end within seconds | R3 takes the SSH key line, and gives the same data over SSH |
| `link-stop` | 4.9 | yes, first | both ends of a stopped CML link stay up |
| `remove-r3` | 0.1 (it took 2 s) | no | the lab without R3 |
| `reset` | 0.6 | no | R1 and R2 as they ship |
| `enable-retry` | 1.5, and at most 4 | no | a right password soon after a refusal ("What a retry soon after a refusal meets", above) |

About 26 minutes when everything goes as predicted. Plan 40: a wait that never comes true runs to its
limit. The minutes are this session's, from its log.

When time is short, leave `link-stop` out. That is about 21 minutes:

    bash scripts/lab/run-session.sh probe admin-state second-platform:cat8000v r3-ssh remove-r3 reset enable-retry

Shorter still, `bash scripts/lab/run-session.sh probe admin-state enable-retry` needs no R3 and takes
about 8 minutes. `admin-state` ends with its own reset. With time to spare, `ospf-deadtimer` (7 minutes)
can go between `remove-r3` and `reset`, for its first capture with OSPF by interface and its `NOTE` line.

A second start followed the same evening, from 23:49 to 23:55 PT at `7f8dc2c`: `probe admin-state`, 6.3
minutes with its checks, both exits 0, and the admin-state result again. It was there for a change to how
`ncv` connects, and its captures are not published (`docs/LIVE.md`, "Collection behavior").

Why this order. `probe` first, since it stops the session when nothing could work. `admin-state` next: it
was the most wanted and needs no R3. `r3-ssh` and `link-stop` need the R3 and the sessions that
`second-platform:cat8000v` leaves, and `link-stop` comes second because it disturbs them. `reset` after
`remove-r3`, so both leave the lab as it shipped. `enable-retry` last, because it can leave R2's console at
a password prompt.

A run that fails does not stop the ones after it. When R3 never comes up, `r3-ssh` and `link-stop` end
early, `r3-ssh` at its link check or its port check and `link-stop` at its first step, and the last three
names still run. Only a failed probe and a run that exits 2 stop the session, and `link-stop`'s testbed
and files are checked before the first prompt so that it cannot do that halfway. If the session is cut
short, use the command it prints. To clean up alone:
`bash scripts/lab/run-session.sh remove-r3 reset enable-retry`, about 3 minutes with its checks.

Before such a session: pull `main` in the lab clone. It needs `testbeds/lab.yaml` and a
`testbeds/lab-r3.yaml` whose R3 is `os: iosxe`, and the session checks the second before it asks for
anything. Have the CML password and the routers' enable password ready to type. There is no third
password: R3's SSH login uses the enable password. The lab should hold no R3 when the session
starts: `add-r3` leaves an R3 it finds as it is and gives it no management link, so with an R3 made
before PR #52 `r3-ssh` would stop at its first step. If one is there, name `remove-r3` right after
`probe`.

After it, read these first, under `output/lab/`:

- `session-<stamp>.log`: the table at its end, then the lines of `enable-retry`, which are its result;
- `admin-state-<stamp>-2.log`: `2 reasons, word for word as predicted`, or the `WHY` lines that differ;
- `second-platform-<stamp>-3.log`: the line on R3's management address, the packet line, and the verdict
  with its notes;
- `r3-ssh-<stamp>-4.log`: the port check, then `same-data exit=0`;
- `link-stop-<stamp>-5.log`: the verdict. With exit 3, `expect-link-stop.txt` says which outcome it was.

Then publish what ran ("Publishing a run", below).

## Publishing a run

Publish a run in these steps. The 2026-11-21 runs were published this way, except that their
expect files were moved next to the evidence, not copied. The 2026-12-19 run was published this
way, except that its intent was moved, and steps 5, 10, and 11 are what it had to find by hand.
Since then the second-platform run keeps its next intent in `scripts/lab`, so its intent is
copied, as step 4 says, and step 5's repointing does not apply to it. The 2026-12-20 run was the
first published with its intent copied, as step 4 says. The session of 2026-12-22 was published this way,
three runs and a pair of captures at once: the admin-state and `r3-ssh` intents moved, and the
second-platform intent and all three expect files were copied. The two captures of an always-on sandbox of
2026-12-23 are no run. They took steps 1, 2, 8, 10, 11, and 12, an entry in `PAIRS_WITH_NO_CHANGE` (step 6),
and "Before anything is published" in `docs/ALWAYS-ON.md`. Of step 9 they took the config counts, a list of
their own in `tests/test_policy.py`, `docs/LIVE.md`, and `HANDOFF.md`.

1. Sanitize each run's stages into a directory named after the run (with the platform added for
   the second-platform run, whose report name is the same for every platform):

       .venv/bin/python scripts/lab/sanitize_capture.py captures/<run>-<stamp> fixtures/lab-<date>/<run>

   A run that `run-session.sh` started has the session's suffix in its stamp, for example
   `captures/ibgp-20261121-1258-3`. The SSH path run would be published the same way from
   `captures/ssh-path-<stamp>`, whose stages are `console/` and `ssh/`, as `r3-ssh`'s were.
2. Read the copy before committing it, line by line for a platform with no published capture
   yet, as the IOSv and Catalyst 8000V R3s' configs were checked.
3. The sanitizer does not copy a packet capture. After checking that it holds only lab addresses
   and no authentication data, copy `captures/<run>-<stamp>/link.pcap` and
   `output/lab/<run>-<stamp>-pcap.txt` (`link_pcap.py`'s reading, as the run wrote it) to
   `fixtures/lab-<date>/<run>-pcap/link.pcap` and `summary.txt`. Add the new directory to
   `SUMMARIES` in `regen_summaries.py`, with the tool that wrote its summary. While a `*-pcap`
   directory is missing from that table, `tests/test_lab_evidence.py` fails and
   `regen_summaries.py` exits 2 naming it. If the run's log holds a "no packet timeline" or "no
   packet summary" step, that file is not a summary: do not copy it.
4. Keep the run's intent and expect file next to its evidence, their rules, findings, and notes
   unchanged; only the header comments change, to say which run used them, or later to correct a
   sentence that a newer change made out of date. When a run gives a platform's first notes, add
   them to its next expect file as `NOTE` lines. For the second-platform run, copy both:
   `scripts/lab` holds the next run's intent and prediction, the run script keeps reading both
   there, and nothing is repointed after a run. For a run whose intent is still in `scripts/lab`,
   and whose next prediction names no rule that intent lacks, move the intent with `git mv` and copy
   the expect file. Its run script then reads the recorded intent and keeps checking the prediction
   in `scripts/lab`, which stays as the next run's, as `run-ospf-deadtimer.sh`, `run-ibgp.sh`, and
   `run-admin-state.sh` do. A run that reads another run's intent, as `link-stop` does, gets a copy
   under its own name, `intent-<run>.yaml`, which is how the tests find it.
5. For a run whose intent moved, point every place that reads it by path at its new directory:
   the run script's `intent=` line and the intent's path in `tests/test_lab_scripts.py`. Name the
   recorded intent and prediction in the headers of the files that stay in `scripts/lab`.
6. Register the run in `LAB_RUNS` in `scripts/render_artifacts.py`, and run that script to write the
   run's report into `docs/artifacts`. `tests/test_artifacts.py` fails while a
   `fixtures/lab-<date>/<run>/pre` has no `LAB_RUNS` case. Three sentences of the chart are written
   by hand, as `R3_SENTENCE` (how many runs have R3), `CLEAN_SENTENCE` (which comparisons were
   clean), and `IMAGES_SENTENCE` (which images the runs used). `tests/test_artifacts.py` checks them
   against the fixtures, and fails while a run in `LAB_RUNS` is missing from its list of the runs
   they were written for. The root README also says things of every run at once, such as that each
   made one change and that they come from two simulated labs: `README_SENTENCES` in that test file.
   Reread all of them, then add the run to that list. A run published without a case in the renderer
   fails the test of `README_SENTENCES`. `SRLINUX_RUN` is the case of the run from the SR Linux lab,
   which the chart leaves out. The same file has two lists
   of exceptions: a pair of captures with no change between them is no run and goes in
   `PAIRS_WITH_NO_CHANGE`, and `NO_RESTORED` names the run that took no `restored` capture.
7. Add replay tests to `tests/test_lab_evidence.py`: the change comparison gives exactly the
   expect file's findings, and its notes when it has `NOTE` lines, the no-change and restored
   comparisons give no finding, and each
   `summary.txt` is what `link_pcap.py` reads from its `link.pcap`. The last holds once the
   directory is in `regen_summaries.py`'s table (step 3), which a test checks with `--check`.
8. Write a `SOURCE.md` beside the runs recording the environment, the date, what each run did
   and showed, and exactly what was removed, as `fixtures/lab-2026-11-21/SOURCE.md` does. Take
   the time each device was read from `captured` in each stage's `SOURCE.json` (UTC, by the
   collector's clock). The time of the change is in the run's log, by the same clock in local
   time.
9. Update the places that count or list the runs: the count in the root README's summary, its
   live-lab count and table (`tests/test_lab_evidence.py` holds both counts, and
   `tests/test_artifacts.py` holds the rows and their report links to `LAB_RUNS`), the config counts
   in `tests/test_lab_scripts.py`, the OSPF shape lists in `tests/test_policy.py` (a new
   `fixtures/lab-<date>` must be named in one of them), `docs/artifacts/SOURCE.md`'s commands and
   file table, `docs/LIVE.md`, and `HANDOFF.md`. `tests/test_artifacts.py` also fails until a new
   day is in each list of the days (the links in the root README's live-lab section,
   `docs/EXPLAIN.md`, `docs/LIVE.md`, `docs/artifacts/SOURCE.md`, and the first paragraph of this
   file) and each run has its command, finding count, and file row in `docs/artifacts/SOURCE.md`. No
   test reads the sentences around those lists. The 2026-12-20 run also had to find these by hand:
   the two tables of what each report's notes count and the counts of runs, intents, expect files,
   and configs in `tests/test_lab_evidence.py`, the list of expect files in
   `tests/test_check_findings.py`, the two counts of reports and expect files in
   `tests/test_artifacts.py`, and the headers and comments under `scripts/lab` that name the
   recorded runs. Since then `tests/test_check_inputs.py` also fails until the run's expect file and
   intent are in its list of pairs. `tests/test_second_reading.py` and `tests/test_unchecked.py`
   replay every run too, from the tables in `tests/test_lab_evidence.py` and from the fixtures: a
   run with no `restored` capture broke both on 2026-12-22.
10. When a sanitizer rule written from documentation meets a real capture for the first time,
    say so in `sanitize_capture.py`'s docstring, in the docstring of `tests/test_lab_scripts.py` and
    the comment above `SECRET_CASES` there, and in this README. The sweep has no phrase for these.
11. Sweep for sentences the run has made false, and for each hit either update it or confirm it
    is still true as written:

        bash scripts/lab/sweep.sh <old count word> <its ordinal>

    for example `bash scripts/lab/sweep.sh thirteen thirteenth` once a fourteenth run is
    published. Count words change with the number of runs, so give the old count's words each time.
    The script
    runs `git grep` case-insensitively over everything but `HANDOFF.md`, the SVGs under
    `docs/artifacts`, and itself, untracked files included, so new files are searched before
    they are committed. It matches each word as a whole word, so `eight` does not match
    `height` or `weight`; no suffix rule could stand in for the ordinal, since `ninth` is not
    `nine` plus a suffix. It also searches for each of these phrases, in any case:

        has not (run|been tried)|was not tried|not been tried|no recorded run|still untried|no capture holds|have no capture|No capture has|no capture has held|flat shape|keep the flat shape|the same day|that evening|three sessions|UNVERIFIED|no .?add-r3.? has|do not answer|no answer on ports|not yet|only against|mock devices only|so far\)|the only one|in one run|last (two|three) runs|on a device|has not happened|never run|only by replay|replay only|by replaying|no lab session|one simulated lab|from one lab|not known here|one recorded run|prepared(,| and) not run

    The seven from `not yet` to `last (two|three) runs` are how this repository says something
    has run only on mocks, not yet in the lab, or in only some of the runs so far. The seven from
    `on a device` to `no lab session` are how it says a rule or a prediction has been checked by
    replay and not in the lab, as it said of the `V_OPER` prediction until a run checked it. The next
    four are how it says what the evidence covers: one lab, the platforms seen so far, and the one
    recorded run of SR Linux. The first run of a second lab made such sentences false, and the list
    had no phrase for them. The last is how it says that a script is ready and has not been started. The
    always-on run made two such sentences false on 2026-12-23, and the list missed them.
    `tests/test_lab_scripts.py` holds that list to the one in `sweep.sh`. With no hits it prints
    `no hits` and exits 0. A failed search, for example outside a repository, exits with
    `git grep`'s own status, never as a clean sweep.
12. Search for the last published day, for example `git grep -n 2026-12-22 -- . ':!HANDOFF.md'`
    once a run of a later day is published, and read each hit. Every list of the days must name
    the new day too, and every sentence that names the last day alone must still be about that
    day only. On 2026-12-20 this search found a list of days in `check_findings.py` that neither
    the sweep nor the tests had found.
13. After a later change to the decoder, check each published `summary.txt` against the tool
    that wrote it, with `.venv/bin/python scripts/lab/regen_summaries.py --check`. It names
    each summary that differs. Rewrite those with the same command without `--check`, never by
    hand: it runs `link_pcap.py` for the 2026-11-21 captures and `bgp_pcap.py` for the
    2026-11-20 one, and writes each file with LF line endings. Then explain each changed line
    in that capture's `SOURCE.md`.

The sanitizer knows the forms the sandbox routers carried: `enable password|secret`,
`username ... password|secret`, the indented `password` of a console or vty line, and the
body of a `certificate self-signed|ca` block. For an NX-OS R3 it also replaces the hash in
`username <name> password <type> <hash> role ...` and everything from `auth` on in
`snmp-server user ... localizedkey`, forms written from NX-OS's documentation rather than a
capture, so read an NX-OS capture line by line. On the IOSv R3 the `username ... secret` rule
replaced its one secret line. On the Catalyst 8000V R3 it replaced the same line, the
`license udi` rule removed the serial from `license udi pid C8000V sn <serial>`, the first
capture to meet that rule, and the certificate rule removed the body of the `certificate ca 01`
under `crypto pki certificate chain SLA-TrustPoint`. The 2026-12-22 captures, R3's new lines among them,
needed no other rule. On the shared Catalyst 9000v of 2026-12-23 two rules met their first real line: the
`key` of a `tacacs server` block, and the user after `! Last configuration change at ... by`. Its enable and
`username` lines were the first that held type 7 strings. The sanitizer changes nothing else, and it keeps
addresses: two of that switch's were taken out by hand.
`tests/test_lab_scripts.py` pins the rules and checks that the published configs are the
script's own fixed point.
