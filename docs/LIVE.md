# Optional live lab capture

CI uses saved synthetic fixtures and never connects to devices. This path is for
an isolated lab you own or are authorized to use. Every capture requires
`--i-am-in-a-lab`; that acknowledgement does not verify network isolation.
Never point it at production.

Most of this page is about Cisco labs, read through pyATS and Genie with `--testbed`. A Nokia
SR Linux lab is read another way, with `--srlinux`: see [Nokia SR Linux](#nokia-sr-linux).

## Setup and capture

Use a trusted testbed and device plugins with an authorized CML, reserved sandbox, or
physical lab. The whole sequence, which the runbook below walks through one step at a
time:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e '.[dev,lab]'
cp testbeds/lab.yaml.example testbeds/lab.yaml   # edit addresses, keep it out of git
cp intents/lab.yaml.example intents/lab.yaml     # edit to match the PRE capture
export NCV_LAB_USER=... NCV_LAB_PASS=...
python3 -m ncv snapshot --testbed testbeds/lab.yaml --output captures/pre --i-am-in-a-lab
# Add --features ospf,interface (for example) if a device does not run every feature.
# Make your planned change manually in the isolated lab.
python3 -m ncv snapshot --testbed testbeds/lab.yaml --output captures/post --i-am-in-a-lab
python3 -m ncv diff captures/pre captures/post --intent intents/lab.yaml --report output/live
```

A diff exits 1 for findings, 0 for a compliant post-state, or 2 for an execution or
input error. Capture outputs must be new or empty directories; use separate paths for
reruns. Both `testbeds/lab.yaml` and `intents/lab.yaml` are gitignored.

## Runbook: a first capture against a Cisco DevNet sandbox

This is the path the first live run followed on 2026-09-12 (evidence in
`fixtures/lab-2026-09-12`), written so it can be followed in order.

**Before anything else: pyATS does not install on native Windows.** Run the live path
from WSL, Linux, or macOS. The offline path in this repo runs fine on Windows, and CI
proves that on every commit; only the `lab` extra is the problem.

1. **Pick a sandbox with more than one router.** At
   [developer.cisco.com/site/sandbox](https://developer.cisco.com/site/sandbox), an
   always-on sandbox is a single device: enough for interface counters and config
   drift, but it has no neighbor, so no adjacency rule can pass or fail there. A
   reserved sandbox with a multi-node topology (the Modeling Labs ones) is what an
   adjacency check needs. Reserved sandboxes are time-boxed and reached over VPN with
   the credentials in the reservation mail.
2. **Install the lab extra in the environment that will do the capturing.**

   ```bash
   python3 -m venv .venv
   ./.venv/bin/python -m pip install -e '.[lab]'
   ```

3. **Write the testbed, keep the password out of it.**

   ```bash
   cp testbeds/lab.yaml.example testbeds/lab.yaml   # gitignored
   # Edit the device names, addresses, and ports to match the sandbox topology.
   export NCV_LAB_USER=... NCV_LAB_PASS=...
   ssh "$NCV_LAB_USER"@<device-address>             # prove reachability by hand first
   ```

   Device names must be letters, digits, `_`, or `-`. Console ports on a Modeling Labs
   topology are terminal-server ports, not always 22; take them from the topology page.

4. **Capture the pre-change state.**

   ```bash
   ./.venv/bin/python -m ncv snapshot --testbed testbeds/lab.yaml        --output captures/pre --i-am-in-a-lab
   ```

   Leave out every protocol the lab does not run: `--features ospf,routing,interface`
   without BGP, `--features routing,interface` with neither OSPF nor BGP. A learned
   feature the device does not run fails the capture and names that feature.

5. **Write the intent from that capture, not from memory.**

   ```bash
   cp intents/lab.yaml.example intents/lab.yaml    # gitignored
   cat captures/pre/ospf.json captures/pre/bgp.json captures/pre/routing.json
   ```

   Copy the neighbor addresses, interface names, and VRF names exactly as the device
   reported them.

6. **Prove the intent matches reality before changing anything.**

   ```bash
   ./.venv/bin/python -m ncv diff captures/pre captures/pre        --intent intents/lab.yaml --report output/lab-baseline
   ```

   This must exit **0**. If it exits 1, the intent is wrong, not the network. Fix the
   intent here, where nothing has changed yet, or every later finding is suspect.

7. **Make one change by hand in the lab.** One is the point: `shutdown` on the link
   interface, or clearing a neighbor. `ncv` has no configuration push and never will.

8. **Capture the post-change state and compare.**

   ```bash
   ./.venv/bin/python -m ncv snapshot --testbed testbeds/lab.yaml        --output captures/post --i-am-in-a-lab
   ./.venv/bin/python -m ncv diff captures/pre captures/post        --intent intents/lab.yaml --report output/lab
   ```

   Expect exit **1**, and expect the findings to name the thing you changed. A finding
   you cannot explain is the interesting result: read `output/lab/report.md`, then the
   evidence in `captures/post/`.

9. **Undo the change and re-capture** if you want the clean pass on record too.

### Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `lab capture failed ... during learn <feature>: learn returned no info` | The device does not run that feature, or its show commands did not parse; Genie reports both the same way. If the lab does not run it, leave it out of `--features`. |
| `unsupported <feature> data` | Genie learned a shape the adapter does not know. Keep the raw capture and extend the adapter with a test, the way PR #5 did for interfaces. |
| `--features needs at least one of ...` | The value was empty. Name at least one feature, or drop the flag to learn all four. |
| `ambiguous OSPF neighbor` / `ambiguous BGP neighbor` | The same OSPF router id appears twice under one link name, in two VRFs, instances, or areas, or the same BGP peer address appears twice in one VRF (two instances). One router id on two different links, or one BGP address in two different VRFs, is kept apart, not refused; an intent adjacency that names no `vrf` checks the one in the default VRF. The adapter refuses to guess; narrow the topology or extend the adapter with evidence. |
| `OSPF neighbor ... is not under an interface, virtual link, or sham link` | Genie listed an OSPF neighbor outside any link. ncv keys OSPF neighbors by the link they are seen on and will not guess one. Keep the raw capture and extend the adapter with a test. |
| `unsupported lab device name` | Testbed device names allow letters, digits, `_`, and `-` only. |
| Connect timeouts | VPN down, wrong port, or a console that needs a terminal-server port. Prove `ssh` works by hand first. |
| `snapshot output must be a new or empty directory` | Captures are never overwritten. Use `captures/pre-2`, and keep the first one. |

### What the sandbox runs needed

The first real run followed this runbook with a few differences worth knowing:

- The reservation email showed one VPN password web-encoded: `%3C` stood for `<`.
- From WSL, `openconnect --useragent="AnyConnect Linux_64 4.7.00136"` connected when run as
  root (`wsl -u root`). Leave that terminal open for the whole session.
- The sandbox's preloaded `default-lab` (CML 2.7.2) has IOL XE routers whose management
  addresses did not answer over the VPN, while the CML controller did. The routers were
  reached through the CML console server with
  [testbeds/cml-console.yaml.example](../testbeds/cml-console.yaml.example). The 2026-11-21,
  2026-12-19, 2026-12-20, and 2026-12-22 probes, below, recorded what the management addresses did.
- `default-lab` runs static routes and neither OSPF nor BGP, so the first run captured
  `--features routing,interface`. For the adjacency check, a second run set up OSPF area 0
  on the R1-R2 link with pinned router IDs and captured `--features ospf,routing,interface`.
  R2 kept its neighbor until its dead timer expired, so that run waited for both neighbor
  entries to clear before the post capture.
- The first real interface learn exposed an adapter gap, fixed in PR #5.
- A third run, on 2026-09-18 in a fresh reservation of the same sandbox, set up eBGP between R1
  and R2 and captured `--features bgp,routing,interface`. The real BGP learn normalized with no
  adapter change, and an administrative `neighbor 1.1.1.2 shutdown` on R1 showed up as `V_ADJ`
  on both routers plus `V_DRIFT` on R1, the findings predicted the day before
  (`fixtures/lab-2026-09-18/SOURCE.md`).
- A fourth run, on 2026-11-20, lost the same session to a hold-timer expiry instead
  (`fixtures/lab-2026-11-20/SOURCE.md`). The sandbox had changed how it hands out logins,
  and three things cost time before the run worked:
  - The reservation's **Access Details** list two logins. The VPN user is generated per
    reservation; the CML login, which the console-server path uses, is still `developer`,
    with its own password. Giving the VPN login at the CML prompt fails with
    `CredentialsExhaustedError ... ['default']` before anything changes. On 2026-12-19 a
    refused enable password gave the same error at the probe's router connects (below). For
    that case `scripts/lab/labctl.py` now prints `R1: the router refused the enable password
    (NCV_LAB_PASS)`, with the reason it knows the CML login worked, read from the shape of
    Unicon's console transcript. `run-session.sh` asks R1 and R2 for the enable password once,
    with `labctl.py enable-check`, before any run. That check first ran against the lab on
    2026-12-20, where it printed that the enable password was accepted, once for R1 and once
    for R2. It first met a refusal on real routers on 2026-12-21 (below). A wrong CML login
    still prints the generic `could not connect` line.
  - Pasting a password into a hidden prompt in an embedded terminal did not deliver it;
    typing it, or pasting in Windows Terminal, did. Prove the CML login by hand first:
    `ssh -tt developer@10.10.20.161 "open /default-lab/R1/0"` should reach `R1>`. Keep the
    `-tt`: on 2026-12-19 the same command without it got only `Can't use tty, is there one?`
    from the console server.
  - Closing the terminal that runs openconnect ends the VPN; the run scripts then stop at
    their tunnel check.
  - With the VPN inside WSL, a Windows browser cannot reach the CML web UI, so its capture
    button is out of reach. `scripts/lab/cml_capture.py` captures the link through the CML
    API instead, and `run-bgp-holdtimer.sh` calls it.
- Runs five to eight, on 2026-11-21, used the same reservation as 2026-11-20
  (`fixtures/lab-2026-11-21/SOURCE.md`). What that day showed:
  - `scripts/lab/run-session.sh` asks for the lab logins once, checks the CML login, and then
    runs its named steps unattended, each with its own log, ending with a table of exit
    statuses. Three sessions ran (Pacific time, from the collector's clock):
    - `run-session.sh` with its default steps, `probe ospf-deadtimer ibgp bgp-vrf reset`:
      12:58:57 to 13:27:03, about 28 minutes. The probe took about a minute, and the three runs
      about 7, 10, and 9 minutes.
    - `run-session.sh second-platform:iosv reset`: 13:34:25 to 13:49:46, about 15 minutes, of
      which adding and booting R3 took about 3.
    - `run-session.sh remove-r3 second-platform:nxosv9000 reset`: 21:18:27 to 21:40:02, about
      22 minutes.
  - The VPN tunnel had been up since about 12:51. Its last lab traffic was the second session,
    which ended at 13:49:46. openconnect then printed that the server had disconnected it with
    the reason `Idle Timeout`, 1 h 38 min after it connected, so about 40 minutes after that
    session ended. The session logs do not record this; it was read from openconnect's own
    output. Check the tunnel before the next session; `run-session.sh` checks it before it asks
    for any login.
  - The probe (`scripts/lab/probe.sh`, read-only) answered the management-address question.
    10.10.20.171 (R1) and 10.10.20.172 (R2) gave no answer on ports 22 and 23 within 3 s, and
    no ping reply, over the VPN. On the routers, `show ip ssh` reports SSH disabled, with no
    RSA or EC host keys. So the SSH path run (`run-ssh-path.sh`) was not started. The probe
    also found R1 Ethernet0/3 free, and node definitions for `iosv`, `cat8000v`, and
    `nxosv9000` that ask for 512, 4096, and 12288 MiB.
  - `scripts/lab/cml_lab.py add-r3 iosv` created R3 through the CML API with a day-0
    configuration, which CML kept, and linked R1 Ethernet0/3 to R3 GigabitEthernet0/0 while R1
    was running. `add-r3`'s poll saw R3 BOOTED after 181 s. CML's lab events, read later, put
    BOOTED 177 s after R3 started (181 s after it was queued); the `iosv` node definition's boot
    timeout is 180 s. ncv connected to R3's console through the same console server with the
    CML login alone, and captured it three times with no connect error.
  - The NX-OS attempt. `cml_lab.py remove-r3` ran for the first time and worked: it stopped
    the IOSv R3, wiped its disks, deleted its link, and deleted the node. `add-r3 nxosv9000`
    then created R3 (12288 MiB asked, 29757 MiB free). CML kept the day-0 configuration,
    linked R1 Ethernet0/3 to R3 Ethernet1/1, and `add-r3`'s poll saw R3 BOOTED after 483 s and
    the link STARTED. R1's side was configured and R1 Ethernet0/3 was up/up, but for 600 s R1
    saw no OSPF neighbor and no BGP peer on that link, and R1's CDP table listed only R2. The
    run stopped before any capture (exit 1), and ncv never connected to R3. R3 was left in the
    lab.
  - A read-only look at that R3 afterwards, about 36 to 44 minutes after CML started it,
    showed that its virtual machine never loaded NX-OS. Two ad-hoc scripts outside the repo
    made that look: GET calls to the CML API, and one console connection made the way ncv
    makes it. They configured nothing.
    - CML's lab events put BOOTED 478 s after R3 started (481 s after it was queued). The
      `nxosv9000` node definition's boot timeout is 480 s, so BOOTED came from the timeout, not
      from a console line.
    - 44 minutes after its start, R3's virtual machine had read 512 bytes from its disk,
      written none, kept one of its two virtual CPUs busy, and sent no packet on the R1-R3
      link. CML's console log for R3 held 12 characters.
    - The console connection timed out with an empty buffer.
    - So the day-0 configuration, the link, and ncv are not the cause. NX-OS reads its day-0
      configuration only once it runs, the link was up, and ncv never reached a prompt.
    - Inference, not proven here: the machine is stuck in its firmware, before the NX-OS boot
      loader. The likely reason is that the sandbox's CML host has an AMD processor. A Cisco
      employee wrote on the Cisco Community on 2024-12-04 that some CML reference platform
      images, NX-OSv 9000 among them, have boot issues on AMD
      ([thread](https://community.cisco.com/t5/cisco-modeling-labs-discussions/which-cml-nodes-are-not-compatible-with-amd/m-p/5232504)).
    - Still open: whether NX-OS 9000v can boot in this sandbox at all, after one attempt, and
      everything about ncv on NX-OS: the console login with two credentials, a first-boot
      dialog, and Genie's NX-OS output through the adapter.
- The ninth run, on 2026-12-19, used a new reservation (`fixtures/lab-2026-12-19/SOURCE.md`).
  It was the second-platform run with a Catalyst 8000V as R3. What that day showed:
  - Four starts that evening stopped before any run and changed nothing in the lab. Three
    stopped at the probe's router connects, because the enable password typed was not the
    routers'. Unicon reported that as `CredentialsExhaustedError ... ['default']`, the same
    error a wrong CML login gives, so the error alone does not say which login was wrong. One
    stopped at the CML login check with HTTP 403. The by-hand console check above also failed
    without `-tt`.
  - The session that worked, `run-session.sh probe second-platform:cat8000v remove-r3`, ran
    from 18:52:05 to 19:04:31 (Pacific time, from the collector's clock). The probe took 46 s,
    the run 11 min 38 s, and removing R3 2 s. Every step exited 0.
  - The probe found the management addresses changed since 2026-11-21. 10.10.20.171 (R1) and
    10.10.20.172 (R2) refused port 22, accepted a connection on port 23, and answered both
    pings. `show ip ssh` still reported SSH disabled with no host keys, so the SSH path run was
    not started. A telnet connection to port 23 was looked at once by hand, outside the
    session: it showed IOS's `User Access Verification` and `Username:`. No login was tried,
    and ncv has no run over telnet. The probe also found R1 Ethernet0/3 free and the same three
    node definitions.
  - `cml_lab.py add-r3 cat8000v` created R3 (4096 MiB asked, 29896 MiB free). CML kept the
    day-0 configuration and linked R1 Ethernet0/3 to R3 GigabitEthernet1 while R1 was running.
    `add-r3`'s poll read STARTED at 136 s and first saw BOOTED at 151 s. Its console check then
    met a real CML for the first time and printed that R3's console log holds CML's boot line
    `Press RETURN to get started!`. CML's lab events were not read this time.
  - The no-change check exited 0: the intent written before any Catalyst 8000V capture needed
    no correction. The change comparison gave exactly the nine predicted findings, and the
    restored comparison exited 0.
  - ncv connected nine times, to R1, R2, and R3 for each capture, through the console server.
    What its console transcripts show is under "Collection behavior" below.
  - `remove-r3` then stopped R3, wiped its disks, deleted its link, and deleted the node. The
    session had no `reset` step, so R1 and R2 kept the run's OSPF and BGP configuration. Every
    run script resets R1 and R2 before it starts.
- The tenth run, on 2026-12-20, used the same reservation (`fixtures/lab-2026-12-20/SOURCE.md`).
  It was the 2026-12-19 run again, with one line more in its intent: R1 `Ethernet0/3` must be
  `up`. What that day showed:
  - One start, `run-session.sh probe second-platform:cat8000v remove-r3`, from 19:57:15 to
    20:10:00 (Pacific time, from the collector's clock). The probe took 43 s and the run
    11 min 28 s. Every step exited 0.
  - Before the probe, `labctl.py enable-check` ran against the lab for the first time. It
    printed that the enable password was accepted, once for R1 and once for R2. No router
    refused it.
  - The probe read what it read on 2026-12-19: port 22 refused, port 23 open, both pings
    answered, SSH disabled with no host keys, R1 Ethernet0/3 free, and the same three node
    definitions.
  - The run's first reset found the 2026-12-19 session's configuration on R1 and R2 and removed
    it.
  - `cml_lab.py add-r3 cat8000v` created R3 (4096 MiB asked, 29791 MiB free). Its poll read
    STARTED at 121 s and BOOTED at 136 s. Its console check printed that R3's console log held
    11670 characters besides whitespace, among them the boot line `Press RETURN to get
    started!`.
  - The comparisons exited 0, 1, and 0, and the change comparison gave exactly the ten
    predicted findings. The tenth is a `V_OPER`, R1 Ethernet0/3 `up` before and `down` after:
    the status rule's first finding from a device, for an interface an operator shut.
  - After the change comparison's verdict, the log printed its report's notes: R2 not listed,
    one config line added on R1, and no interface listed.
  - `remove-r3` took R3 out, and there was again no `reset` step.
- A check with no capture, on 2026-12-21, used the same reservation. It was the first time
  `labctl.py enable-check` met a refusal on real routers. `scripts/lab/README.md` has the full
  account, under "A whole session with one login".
  - `run-session.sh probe` was started three times, at 12:29, 12:30, and 12:50 (Pacific time,
    from the collector's clock). Each time the CML login was accepted and the routers refused
    the enable password. Each log reads the refusal line for R1 and R2, then `the enable check
    failed (see the lines above); nothing ran`. The probe never ran, nothing in the lab was
    changed, and no capture was taken.
  - For the first start a made-up password was typed on purpose. For the second and third the
    operator was asked to type the routers' enable password, and the routers refused what was
    typed. What was typed is not known, so why they refused is not known either.
  - In the first start `enable-check` sent `disable` and then `enable`, and each console
    printed `Password:` three times with no enable prompt. About 46 to 48 s after that
    refusal, at the second start's connect, each console was back at its plain user prompt,
    not at a password prompt, and Unicon's own connect met the same three prompts. The third
    start, about 20 minutes after the second, went the same way.
  - Not shown: a start right after a refusal whose password is accepted, since no start that
    day had its password accepted; a retry sooner than about 46 s after a refusal, which R2 met
    on 2026-12-22 (below); and anything on R3, on IOSv, or on NX-OS.
- The eleventh, twelfth, and thirteenth runs, on 2026-12-22, used a new reservation
  (`fixtures/lab-2026-12-22/SOURCE.md`). One session made all three, and read R3 over SSH. What
  that day showed:
  - The session that made the published captures, `run-session.sh probe admin-state
    second-platform:cat8000v r3-ssh link-stop remove-r3 reset enable-retry`, ran from 23:07:56 to
    23:33:58 (Pacific time, from the collector's clock). Every step exited 0, and every finding,
    note, and reason came as predicted.
  - The probe read what it read on 2026-12-20: port 22 refused, port 23 open, both pings answered,
    SSH disabled with no host keys, R1 Ethernet0/3 free, and the same three R3 images.
  - The admin-state run was the first with a tunnel. R1's image took the five lines, and
    Tunnel100, a GRE tunnel with no end on R2, came up with its line protocol up. After the
    `shutdown` on R1 Ethernet0/1 took its route to its destination, the first poll read its line
    protocol down. The report marked Ethernet0/1 as administratively down and Tunnel100 as not.
  - `cml_lab.py add-r3 cat8000v` created R3 with a management address and SSH (4096 MiB asked,
    29899 MiB free). Its poll read STARTED at 136 s and BOOTED at 151 s, and its console log held
    12896 characters besides whitespace, the boot line among them. It linked R3's management
    interface to the lab's `unmanaged-switch-0`, and printed CML's packet counts for the R1-R3 link
    for the first time.
  - `ncv` captured R3 through the console server and then over SSH to 10.10.20.190, its first
    capture over SSH. The two hold the same data. R3's prompt was `R3#` right after the login, and
    `enable` asked for nothing.
  - `cml_lab.py stop-r3-link` stopped the R1-R3 link, and CML gave the link's state as `STOPPED`.
    At the polls 7 s and 13 s later R1 had lost its OSPF neighbor and then its BGP peer. Both ends
    of the link still read `up`, so no interface rule gave a finding. Cisco's CML 2.7 page says that
    of IOL interfaces. Here R3's end, on a Catalyst 8000V, stayed up too. That is one link and one
    run. On a Cisco router no capture holds a failed link yet.
  - `labctl.py enable-retry` had R2 refuse made-up enable passwords and timed the right one after
    each refusal. `scripts/lab/README.md` has its lines, under "What a retry soon after a refusal
    meets".
  - A short session at 23:49 ran `probe admin-state` again. "Collection behavior" below says why.
- The scripts that drove the runs, and the sanitizer that prepared their evidence for
  publishing, are in [scripts/lab](../scripts/lab/README.md).
- Two captures on 2026-12-23 came from another sandbox, Cisco's always-on Catalyst 9000v switch
  ([what was captured](../fixtures/always-on-2026-12-23/SOURCE.md)). They are not a run. Such a sandbox is
  shared and is not a lab you own, so `run-always-on.sh` configures nothing there. What they showed:
  - The login landed at the enable prompt, `enable` asked for nothing, and the login could read the
    running config.
  - Genie returned nothing for OSPF and BGP, which the switch does not run. So the captures asked for
    `interface` and `routing` only.
  - Each capture took 13 seconds, and the two hold the same data.
  - The always-on run has not run on NX-OS: that morning Cisco's catalog showed the NX-OS card under
    maintenance. [ALWAYS-ON.md](ALWAYS-ON.md) has the steps for both.

### When CML says BOOTED

A node definition's boot section names console lines that mean the boot is done, and a
timeout. CML also marks the node BOOTED when that timeout runs out before any of those lines
has appeared on the console. In this controller's node definitions the timeout is 180 s for
`iosv`, 480 s for `nxosv9000`, and 250 s for `cat8000v`. The NX-OS R3 on 2026-11-21 shows it:
CML's events put its BOOTED 478 s after it started, and it never loaded its system. The IOSv R3
went BOOTED 177 s after it started by CML's events, 181 s after it was queued, so its BOOTED
may have come from the timeout too. That is an inference from the timing only: its console log
was not read before the node was deleted. That R3 did run: R1 saw it as its OSPF neighbor and
BGP peer, and ncv captured it. So BOOTED is not proof that a node booted, and the
`R3 BOOTED` line of `cml_lab.py add-r3`'s poll says only what CML's state was.

Not every BOOTED comes from the timeout. On 2026-12-19 `add-r3`'s poll read a Catalyst 8000V
R3 STARTED at 136 s and first saw BOOTED at 151 s, well before the `cat8000v` timeout of 250 s,
and `add-r3` found the boot line `Press RETURN to get started!` in its console log. The 250 s
timeout and the boot lines were read that day from the probe's saved copy of the node
definitions; `cml_lab.py inspect` now prints both on each node definition's line, so the
probe's log holds them. CML's lab events were not read, so the two poll times are all that dates that
BOOTED. On 2026-12-20 the poll read another Catalyst 8000V R3 STARTED at 121 s and BOOTED at
136 s, and on 2026-12-22 a third one STARTED at 136 s and BOOTED at 151 s. Each console log held the
same boot line. That is three boots of one image.

Two GET calls of the CML 2.7.2 API show what a node has done:

- `GET /labs/{lab_id}/simulation_stats` returns each node's disk bytes read and written and
  its CPU and memory use, and each link's packet counts. The NX-OS R3 had sent no packet on its
  link to R1 after 44 minutes. Disk bytes alone do not tell a running node: R1 and R2, which run
  as IOL processes, showed 0 bytes read and written, while R3's virtual machine showed 512 bytes
  read, none written, and one of its two virtual CPUs busy. No booted virtual-machine node was
  sampled for comparison.
- `GET /labs/{lab_id}/nodes/{node_id}/consoles/{console_id}/log` returns what the node printed
  on that console. For the NX-OS R3 it returned 12 characters on each of its two consoles; for
  R1 and R2 it returned over a million each.

In those samples the console log and the link counters told the stuck node from the running
ones.

The `developer` login gets HTTP 403 from the `/diagnostics` calls, so it cannot see the
hypervisor's view of a node. The 2026-11-21 checks were ad-hoc read-only scripts outside the
repo.

Since then, `cml_lab.py add-r3` makes the console log call, for console 0, once CML says R3 is
BOOTED and before it starts R3's link. It never prints, saves, or logs the log, which can hold
configuration lines with passwords. It counts the characters R3 printed, whitespace not counted,
and looks for the node definition's boot lines (the `boot` section of `/node_definitions/`):

- a boot line in the log: it names the line and the count, and goes on;
- fewer than 100 characters and no boot line: it stops with exit 1, saying that R3 has not
  booted, that its console log holds only that many characters, and that CML sets BOOTED at the
  node definition's boot timeout too, followed by the `remove-r3` hint. The stuck NX-OS R3 would
  most likely have stopped there instead of costing the run's ten-minute wait on R1: its log
  held 12 characters when it was read, about 36 minutes after the start; what it held at the
  boot timeout was not read;
- more output but no boot line: it says so, that CML also sets BOOTED at the boot timeout, and
  that R3 may still be starting, and goes on;
- a log it cannot read, a reply cut short included: it says so, and that CML's BOOTED is all
  that is known, and goes on. An HTTP 404, which CML's API description gives for a console with
  no log, is one of these, so a node that printed nothing at all may pass.

It does not wait for a boot line. Once the link is STARTED it also makes the statistics call, again
every 15 s until a packet is counted and for at most 60 s, and prints one line with the link's
packet counts. That line never stops it: that `readpackets` counts what R1 sent and `writepackets`
what R3 sent is inferred from two samples, each with one end silent. The stuck NX-OS R3 above had
sent nothing. On 2026-12-22, the first time `add-r3` made the call, it read `writepackets` 8 and
`readpackets` 0 while R1's end of the link was still shut. A new R3 that passes ends with `R3 is
BOOTED and linked to R1 Ethernet0/3`, BOOTED being CML's state. `scripts/lab/README.md` has its
exact messages. On 2026-12-19 `add-r3` made the console log call once, on CML 2.7.2, and found the
boot line `Press RETURN to get started!` in a Catalyst 8000V R3's console log. It printed no
character count beside a boot line then. On 2026-12-20 and 2026-12-22 it printed one: a Catalyst
8000V R3's console log held 11670 and then 12896 characters besides whitespace when CML said BOOTED,
the boot line among them. That is two counts from two boots. Still UNVERIFIED on a real CML: the
refusal below 100 characters, the 404 case, and the branches for a log with no boot line or one that
cannot be read. The 100-character limit rests on the one stuck node whose console log was read,
whose consoles held 12 each, and on an assumption that a booting Cisco image prints far more than
that.

### After a real run

Raw captures hold credentials and real addressing. `captures/` and `output/` are
gitignored; keep them that way until you have read what is in them.

If you decide to publish lab evidence, run it through `scripts/lab/sanitize_capture.py`,
read what it left, put it in its own directory such as `fixtures/lab-2026-10-01/`, and
write a `SOURCE.md` beside it recording the
environment, the collection date, and exactly what was sanitized. Never relabel the
synthetic fixtures as a capture.

The 2026-09-12, 2026-09-18, 2026-11-20, 2026-11-21, 2026-12-19, 2026-12-20, and 2026-12-22 runs are recorded that way.
When a new run adds evidence, update the places that describe it: `README.md` (the evidence bullet and the paragraph on what the tests
establish), this file, and `HANDOFF.md`. Say what actually happened, with the image and
platform named. A capture against one image is evidence about that image, not about
routers in general.

## Collection behavior

This section is about `--testbed`. [Nokia SR Linux](#nokia-sr-linux) has its own.

The collector learns `ospf`, `bgp`, `routing`, and `interface`, then executes
`show running-config`. It has no configuration push or fault-application path.
`--features` narrows the learned set, for example `--features ospf,interface` on a
lab with no BGP; `show running-config` is always collected, and an empty value is
refused. A device that does not run a learned feature fails the capture during that
learn: Genie returns nothing for it, exactly as it does when every show command for the
feature fails to parse, and `ncv` does not guess which happened or record the
feature as empty. Leave such a feature out of `--features`.
A capture without `interface` writes `interface.json` as `{}`, so the report's note on
interface status reads every intent device as not compared. When the intent lists two or
more devices and each lacks its interface records from the same snapshot, or each from both,
the note says so on one line, which names that snapshot or says that neither holds them.
Otherwise each device has a line of its own, which says which snapshot lacks its records.
Unicon's initialization command lists are set to empty, including overrides in
connection arguments, to avoid default configuration initialization.

Unicon's connect also acts on some prompts by itself. `ncv` passes it a guard, a dialog
Unicon consults before its own answers and before its state machine acts on a prompt. Unicon
matches the guard's patterns as it matches its own, over the last 8192 characters of output: a
pattern that ends in `$` and holds no `\r` or `\n` against the last line of those only, and any
other pattern, the Tcl and IOS XE shell rows included, anywhere in them. When the device shows
one of the prompts below, the capture fails at connect with the message in the last column, and
nothing is sent at the prompt. The returns Unicon can press before the guard has seen a prompt
are under "What the guard does not stop".

| The device is at | Unicon alone would | `ncv` fails with `lab capture failed for <device> during connect:` |
|---|---|---|
| a first-boot setup dialog: NX-OS POAP, its secure-password question or admin-password prompt, the IOS setup dialog, its management-setup question, `Enter enable secret`, or the closing `Enter your selection` | answer it: abort POAP, type a password or an enable secret, or save the dialog's configuration with `2` | `device is at a first-boot setup dialog; ncv will not answer it` |
| a ROMMON prompt at the end of the output: `rommon >`, `grub>`, or `switch:`, whatever comes before it on its line, so also a healthy router whose user prompt ends like `rommon>` or `grub>`, such as `lab-rommon>`; but not a login or password prompt such as `Password for switch:` | on IOS XE list the flash and send `boot`; on IOS send `boot` | `device is at a ROMMON prompt (rommon >, grub> or switch:); ncv will not boot it` |
| `Do you want to enable admin vdc` | answer `no` | `device is at the question "Do you want to enable admin vdc"; ncv will not answer it` |
| `Enable the SNMP port?` | press return | `device is at the question "Enable the SNMP port?"; ncv will not answer it` |
| `Boot up system with default vdc` | answer `yes` | `device is at the question "Boot up system with default vdc"; ncv will not answer it` |
| `Enter new password` or `Confirm password` | type the login's password | `device is at a new-password prompt (Enter new password or Confirm password); ncv will not set a password` |
| a Tcl shell continuation prompt, `+>` | type `}` | `device is at a Tcl shell continuation prompt (+>); ncv will not type into it` |

The messages are `ncv`'s own words; no device output goes into them. The middle column is
what Unicon 26.8 sent in offline runs with no guard, to its own mock devices (to a stand-in
device for the Tcl prompt). With the guard, `tests/test_live_unicon.py` connects to the same
mock devices and checks that the capture fails with the message above and that not one byte
was typed at the device. That module also reads Unicon's connect dialog for the `nxos`,
`iosxe`, and `ios` plugins and fails if a statement in it answers a prompt the guard does not
refuse. With Unicon's own matcher, it checks over example and made-up outputs that the ROMMON
row refuses wherever Unicon's ROMMON state would act first and nowhere its login or password
statement would, and that the matching rules `tests/test_live.py` reads the guard by are
Unicon's. It runs where the `lab` extra is installed and is skipped in CI. All of this is
offline: no real device has been at any of these prompts with `ncv` connected. On 2026-11-21
`ncv` connected to an IOSv console with the CML login alone and captured it three times with
no connect error. On 2026-12-19 it made nine connects through the console server, to R1, R2,
and a Catalyst 8000V R3 for each of three captures, and the guard refused none. That shows it
does not refuse those healthy routers. No router was at a loader, boot-mode, first-boot, or
configuration prompt, so the refusals are still checked offline only. R3's console showed
`R3>` at the first connect, and `enable` gave `R3#` with no password prompt, since the day-0
configuration sets no enable secret; at the second and third connects the console was already
at `R3#`. No first-boot dialog appeared. On 2026-12-22 the guard ran on 29 more connects to R1, R2,
and a Catalyst 8000V R3, 23 in the session whose captures are published, one of those over SSH, and 6
in a short one after it. It refused none, and again no router was at a prompt it refuses. On
2026-12-23 it ran on three connects over SSH to a healthy Catalyst 9000v switch and refused none. The nine
connects of 2026-12-20 are not counted here, since that session's transcripts are gone and nobody read
them. `ncv` has not reached an NX-OS console; one ad-hoc read-only connection to the NX-OS R3's
console got an empty buffer.

The question rows (first boot, new password, and the three NX-OS questions) are wider than the
statements Unicon's own connect dialog uses for the same prompts, find their words anywhere in
the output, and apply to every platform, on purpose. Unicon presses return at a question nothing
answers, and a return takes the default the question shows (that is how the question reads, not
something measured on a real device). Each case below was measured on the mock devices with the
guard's row narrowed or left out. Unicon's prompt recovery, whose keys differ by plugin, typed a
return, Ctrl-U, Ctrl-Z, a second return, and Ctrl-^ at a setup-dialog question in a form Unicon's
own pattern misses, `(yes/no) [no]:`, and the IOS XE plugin's return, Ctrl-^, and Ctrl-C at an
NX-OS question on a device whose testbed says `iosxe`. With a row anchored at the end of the
output, a syslog line after the question let keys through: Unicon pressed return twice below
`Enable the SNMP port?` (its syslog statement, which comes before its own SNMP statement, presses
return at a syslog line), and its own setup statement, which has no end anchor, typed `no` below
the setup dialog's question. Read from Unicon's code, not measured: its password handler also
takes forms its new-password statement misses, such as `Confirm password for admin:`, and types
the login password there. The cost is that those words anywhere in a healthy device's connect
output fail the capture, with nothing sent.

The ROMMON row is the pattern of the ROMMON state in Unicon's base `generic`, `ios`, and `iosxe`
plugins, less the output Unicon's login and password statements take first. Unicon answers those
statements before its state machine looks, and the row, the statements, and the state all end in
`$` and hold no `\r` or `\n`, so all three see the same last line. At `Password for switch:`
Unicon types the login password, and the guard leaves that alone: on the mock devices only the
password (and on IOS XE then the plugin's `enable`, twice, and `show install summary`) was typed
there, also below `User Access Verification`. Anywhere else a `switch:` at the end of the output
is refused, whatever comes before it on its line: on the mock devices Unicon typed `dir
bootflash:` and `boot` at an IOS XE `switch:` that followed an escape sequence, at `Username for
switch:`, and at `Password for switch:` followed by a line break. The row applies to every
platform. On NX-OS, whose plugin has no `rommon>`, `grub>`, or `switch:` state, such a prompt is
refused too; so is `lab-rommon>` on the `iosv` platform, which has no ROMMON state, and on IOS
XE's `stack` chassis type, whose ROMMON pattern takes only `switch:`, though Unicon would not
boot it there.

A device can also be left in a mode, and Unicon's connect leaves a mode by itself to reach
enable. The guard has rows for those modes too. Which rows a capture uses depends on the
device's `os` in the testbed, because the same prompt means different things on different
platforms: on NX-OS `switch(maint-mode)#` is an ordinary enable prompt, and a capture still
reads that switch, while on IOS XE `Router(maint-mode)#` is a mode Unicon would end. In the same
way `R1(boot)#` is an ordinary enable prompt on IOS XE and IOS, and boot mode on NX-OS. In each
mode below the capture fails at connect with the message in the last column, and nothing is
sent at the mode's prompt:

| `os` | The device is in | Unicon alone would send | `ncv` fails with `lab capture failed for <device> during connect:` |
|---|---|---|---|
| `nxos` | the loader, `loader >`, or the text `loader>` anywhere in the connect output, such as `core-uploader>` or a boot log above a healthy prompt | `boot` | `device is at a loader prompt (loader >); ncv will not boot it` |
| `nxos` | boot mode: `switch(boot)#`, or its configuration mode, `switch(boot)(config)#` | `load-nxos` (from the configuration mode, `end` first) | `device is at a boot-mode prompt (switch(boot)#); ncv will not load NX-OS from it` |
| `nxos`, `iosxe`, `ios` | configuration mode: a prompt like `(config)#` or `(config-if)#`, NX-OS's `(config-dual-stage)#`, IOS XE's `(config-pki-hexmode)#`, or on IOS XE and IOS `R1(boot)(config)#` | `end`, and then `no` if the device asks whether to commit uncommitted changes; into the certificate prompt, a return and a show command | `device is in configuration mode (a prompt like (config)#); ncv will not leave it` |
| `iosxe` | maintenance mode, `Router(maint-mode)#` | a return, `stop maintenance`, then `yes` | `device is in maintenance mode ((maint-mode)#); ncv will not stop maintenance` |
| `nxos`, `iosxe` | a Linux shell: bash (`bash-4.2$`, `[Router_RP_0:/]$`) or the guest shell | `exit` | `device is at a Linux shell prompt (bash or guest shell); ncv will not exit it` |
| `nxos` | a line card: `module-1#`, its ELAM modes, or `root@lc1:~#` | `exit`, more than once from a nested prompt | `device is at a line card prompt (module-1# or root@lc1); ncv will not exit it` |
| `nxos` | a debug prompt: `Linux(debug)#`, `sqlite>`, or `L2RIBCLIENT-...>` | `exit`, twice from the L2RIB client, and after `.exit` from sqlite | `device is at a debug prompt (Linux(debug)#, sqlite> or L2RIBCLIENT>); ncv will not exit it` |
| `iosxe` | the Tcl shell, `Router(tcl)#` | a return, then `exit` | `device is in the Tcl shell ((tcl)#); ncv will not exit it` |
| `iosxe` | a configlet mode: `(acm)#`, `(syntax)#`, or `(rules)#` | a return, then `end` | `device is in a configlet mode ((acm)#, (syntax)# or (rules)#); ncv will not leave it` |
| `iosxe` | a macro prompt: `{..} >` or `then.else.fi>` | a return and a show command, typed into the macro | `device is at a macro prompt ({..} > or then.else.fi>); ncv will not type into it` |

The third column is what Unicon 26.8 typed at its own mock devices before these rows existed
(at a stand-in device for the commit questions). Each row's pattern follows the one Unicon's
state machine uses for that state, without its hostname part, and a row matches every prompt
in Unicon's mock data that Unicon takes for that state. That `end` at `R1(boot)(config)#` on IOS
XE and IOS is read from Unicon's patterns; no mock device shows that prompt.

The rows have costs. Unicon takes a healthy NX-OS switch whose hostname ends like `module-1` or
`bash-1` for a line card or a shell and sends it `exit`, so `ncv` refuses that switch as well; it
cannot be captured under that name. The loader row has no end anchor, as Unicon's loader pattern
has none, so the text `loader>` anywhere in an NX-OS connect output fails the capture: on a mock
NX-OS device that printed a boot log with `loader>` in it above a healthy `R3#`, Unicon, with the
row left out, sent `boot`. The ROMMON row in the first table refuses, on every platform, a router
whose user prompt ends like a ROMMON prompt, such as `lab-rommon>` or `lab-grub>`; on the base
IOS and IOS XE plugins Unicon would send it `boot`. User mode is not a row: Unicon types `enable`
there, which a capture needs when a console was left at `Router>`. A device whose `os` is not
one of the three gets no mode rows. To capture a device that was refused, leave the mode by hand
on its console, then run the capture again.

`tests/test_live_unicon.py` connects to a mock device in each of those modes and checks the
message and that not one byte was typed. It captures a mock NX-OS switch at `R3(maint-mode)#`
whole, with only show commands typed. It also reads the state machine of the `nxos` (platform
`n9k`), `iosxe`, and `ios` plugins and every prompt in the mock data Unicon ships for them: a
prompt that any state other than enable or user mode takes must be refused, no guard row may
touch a prompt that only enable or user mode take, and a state Unicon adds later fails the
test until it is classified. Like the rest of that module this is offline. No real device has
been in any of these modes with `ncv` connected.

On IOS XE `ncv` also passes `operating_mode=True` to Unicon's connect. Without it, Unicon's
IOS XE plugin presses return on every connect, runs `show version | include operating mode`,
and, when the answer is `Controller-Managed`, sends `pnpa service discovery stop`. On Unicon's
mock of a controller-managed ISR the device received exactly that, followed by `show version`,
`show inventory`, and `uname -a`. The plugin skips the whole step when the connection's
`operating_mode` is already set, and with the argument the mock received none of it.
`operating_mode` is an attribute the plugin keeps for itself, not a documented argument, so a
Unicon release can change it; the test on that mock would then fail. The IOS XE captures
recorded before 2026-12-19 (R1 and R2, IOL IOS XE 17.15) connected without this argument, so
their connects also sent that return and show command. The 2026-12-19 captures were the first
with it on real devices. Extracts of that session's console transcripts are in
`fixtures/lab-2026-12-19/console-extracts` (`run-session.sh` now also keeps masked extracts of its
session's transcripts, in `output/lab/session-<stamp>-unicon`, and three of the 2026-12-22 session's
are in `fixtures/lab-2026-12-22/console-extracts`): none of the nine `ncv` connects
holds `show version | include operating mode`, while the connects `labctl.py` made in the same
session, which do not pass the argument, each ran it.

`ncv` also adds the guard's patterns to a Unicon setting, `ESCAPE_CHAR_PROMPT_PATTERN`. It names
the output at which Unicon presses no return after a console server's `Escape character is` line,
which CML's console server prints on every connect. Unicon's own value holds login prompts only,
and at that step Unicon does not ask the guard. On a stand-in console, without the added
patterns, a `rommon 1 >` that came up 1.1 to 1.5 seconds after that line got a return about a
second later, and an NX-OS POAP question at the end of six seconds of boot output got seven. With
them neither got a keystroke, and `ncv` refused both. Unicon runs the same step after a line
`Password OK`, and the setting holds the return there too. A testbed's own value of the setting
is kept and added to. One the guard's patterns cannot follow stays as it is: under the flag
`(?x)` the two together are no pattern, and Unicon would raise at the escape line. For a console
whose output matches no row of the guard, nothing changes.
`tests/test_live_unicon.py` runs Unicon's own step at every example prompt the guard refuses and
checks that nothing is typed. It also connects to a stand-in console that shows a ROMMON prompt,
and to one that shows the POAP question, once Unicon is at that step, and to a healthy one that
shows nothing until it gets a return.

Real routers have met this setting at a healthy console only. On 2026-12-22, from 23:49 to 23:55
Pacific time, a short session ran `probe admin-state` at `7f8dc2c`, the first start on real routers
with the patterns added. `ncv` made six console connects in it, to R1 and R2 for each of three
captures. Each showed one prompt after the escape line, and Unicon went on 3.0 to 3.3 seconds after
it started `ssh`. In the session of 23:07 to 23:34, without the added patterns, `ncv`'s 22 console
connects took 3.0 to 3.2 seconds. So a healthy console connected as before. No router was at a
guarded prompt, so the held return itself has met no device. The run gave the three findings, the
note, and the two reasons of the published one, and its captures are not published. These times were
measured on the two sessions' masked extracts, of which three are published.

Unicon searches all the output with that setting, and not the last line alone. So it also holds
the return at a ROMMON prompt, or a mode prompt such as `R1(config)#`, with a blank line below it,
which the guard does not refuse. Such a device gets nothing until `connection_timeout` runs out.
Then, with prompt recovery on, as in the console examples, it gets that recovery's return and is
refused. With prompt recovery off, the connect fails with Unicon's own `failed to connect`.

What the guard does not stop:

- **A return before the prompt is on the screen.** The guard sees a prompt only once the device
  has printed it, and Unicon presses return to get one. These are the returns measured with Unicon
  26.8 on a stand-in console:
  - A console that has printed nothing at all gets one return after 2 seconds (Unicon's
    `TRANSITION_WAIT` setting) plus a fifth of `connection_timeout`: 14 seconds at 60, Unicon's
    default for R1 and R2 in the example testbeds, and 26 at the 120 the R3 example sets. Any
    output before that, even a blank line, means no such return. With the `ssh` command of the
    console examples the first output is `ssh`'s own password prompt, so this wait ends there. A
    testbed can set `TRANSITION_WAIT` higher; a console that needs the return then waits that long
    for it.
  - A console that stays silent after the console server's `Escape character is` line gets a return
    about 1.5 seconds after it, and then up to six more, 1, 2, 3, 4, 5, and 6 seconds apart, until it
    prints something. While boot output is still coming, Unicon waits for half a second without
    any. If that does not come, it gives up and presses return into the output: 12.0 seconds after
    the line with a boot line every 0.1 seconds, and 13.4 with one every 0.45.
  - Output that holds the word `Connected` and at least one more character gets a return at once,
    unless the escape line came in the same read. CML's console server prints `Connected to CML
    terminalserver.` right above its escape line. When Unicon reads the two together, the step
    for the escape line runs. When it reads the `Connected` line first, it presses return at once,
    and the setting `ncv` adds to does not hold that return.
  - `Press any key to continue.` on the last line of the output also gets a return at once.
    `Press RETURN to get started`, `Hit Enter to proceed:`, and `Press Ctrl+x to Exit the session`
    get one after half a second.
  - If no prompt Unicon knows has come when `connection_timeout` runs out, prompt recovery, where it
    is on, types its keys, a return first.

  `ncv` does not refuse a silent console instead, because a healthy router's console can need that
  return. In each of the 29 console extracts of 2026-12-19 the router showed one prompt after the
  escape line, and Unicon went on 3.0 seconds after it started `ssh`. Of the 59 console connects of
  the session published for 2026-12-22, 57 did the same, in 3.0 to 3.2 seconds, and the other two
  met a password prompt left open (below). A stand-in that prints nothing until a return behaves the
  same way, so those consoles were most likely silent until Unicon's return. The extracts do not
  show the return itself. CML's `Connected` line most likely came in the same read as its escape
  line each time, since a stand-in that got its return at the `Connected` line was connected in
  under half a second. So on that path a device that sits quietly at a guarded prompt gets one
  return before `ncv` refuses it. At a question that shows a default in brackets, a bare return
  takes that default; at a loader, boot-mode, or password prompt it is an empty line. That is how
  those prompts read. For one of them a real router has shown as much: on 2026-12-22 `labctl.py`
  left R2's console at its third `Password:` prompt after `enable`, and a connect to it, which sent
  nothing else, was followed by `% Bad passwords` and the user prompt. That is what an empty answer
  gives. It happened twice, on one router on one evening. A loader prompt, a boot-mode prompt, and a
  question with a default have not been met on a real device.

  No example testbed sets Unicon's `SENDLINE_AFTER_CRED`, which presses return right after a
  password, before Unicon has read what the device shows: on the mock devices that return reached
  a first-boot question the guard would otherwise have refused untouched.
- **A return below a syslog line.** A ROMMON prompt, the Tcl continuation prompt, and most mode
  prompts count only at the end of the output. On the stand-in, an `R1(config)#` that arrived
  together with a syslog line below it got one return about a second later, and was refused when
  the prompt came back. The question rows find their words anywhere, so they do not have this gap.
- **A testbed that names the wrong `os`.** The mode rows follow the testbed's `os`. An NX-OS
  switch at `loader >` whose testbed says `iosxe` is not refused: the IOS XE plugin has no
  loader state, so nothing takes the prompt, and on a mock device its prompt recovery typed a
  return, Ctrl-^, and Ctrl-C there, no `boot`, before the connect failed.
- **Modes Unicon leaves on its way to enable.** The rows above refuse the modes of three plugins,
  read from Unicon 26.8: `nxos` (checked as platform `n9k`), `iosxe`, and `ios`. A platform plugin
  that adds states of its own, and any other `os`, is not covered. Unicon still moves a device from
  user mode to enable with `enable`. On the IOS XE mock device a connect at `Router>` or at
  `Router#` typed `enable` twice and `show install summary`, and nothing else. The 2026-12-19
  connects to real IOS XE routers typed the same before the capture's own commands, and so did the
  two of 2026-12-22 whose extracts are published, to a Catalyst 8000V over the console and over SSH.
  IOL does not have `show install summary`: R1 and R2 answered `% Invalid input detected`, Unicon
  logged `Could not learn the os version`, and the connect went on. The Catalyst 8000V answered the
  command. A mode whose prompt is not on the screen gets the return described in the first item
  before the guard sees it; in a macro or a certificate prompt that return would be an empty line of
  input, which is how those prompts read and was not measured. A console that says `Standby console
  disabled` is not refused by name: Unicon has no way out of that state, typed nothing at it on a
  stand-in mock device, and the capture fails with Unicon's own `failed to connect`. Connecting with
  `mit=True` and then allowing only enable and user mode was measured and is not used: with it
  Unicon still typed `end` at a configuration prompt on all three plugins, with hostname learning on
  or off, and its IOS XE plugin still typed `enable` and the operating-mode command.

Device plugins and testbeds are trusted executable dependencies: this is not a security
boundary against arbitrary custom plugins.

Connection, learning, unsupported normalization, and config-read errors abort the
capture. When the `show running-config` read itself fails, the error names only the
exception's type: Unicon's timeout and failure messages quote the device's output so
far, and during that read the output is a running config with its passwords. Connections are
disconnected on success or failure, and a failed capture does not publish a partial
snapshot. Missing individual counters remain unknown
and produce `V_ERR` when requested by intent. NX-OS interface records that carry no
status (ports only `show vrf all interface` lists, and switchport-only records) are
kept as interfaces whose status is unknown, and a rule that names `oper_status` gives
`V_OPER` for one, as missing evidence; that was prepared from Genie's NX-OS test data and has
not yet been seen in a capture. The report's note on interface status reads such a status as
`not reported`. An interface that has none in either snapshot is not listed. The device's
line counts those that no status rule names, and `report.json` gives the same count under
`interface_status_unreported`. That is checked on snapshots built in the tests, not on a
capture. Raw collected data is saved alongside
normalized JSON and `SOURCE.json` only after successful collection.

An interface record also holds `enabled`, the admin state. What a `--srlinux` capture stores there
is under [What each field means](#what-each-field-means). A `--testbed` capture stores what Genie
reads from the interface's status line: in `show interfaces` on IOS XE and IOS, which share one
parser, and in `show interface` on NX-OS.

- On IOS XE and IOS, `false` means that the line says `administratively down` or `deleted`, and
  what Genie's learn returns does not tell the two apart. `true` means only that the line says
  neither: `Ethernet0/3 is down, line protocol is down` gives `true`.
- On NX-OS, `false` means that the line says `administratively down`, as the status or as the
  reason in parentheses. `true` does not mean that nobody shut the port. Genie gives `true` for
  `Ethernet1/3 is down (XCVR not inserted)` even when the line `admin state is down` follows.
- `null` means that Genie gave no value, as for an NX-OS port that only `show vrf all interface`
  lists.
- The two facts are read apart. On IOS XE `pseudowire1 is up` gives `true` and no status, and
  `Tunnel0 is administratively down, line protocol is up` gives `false` with the status `up`.

This was read in Genie 26.8's source, and its parsers were run on status lines made up in
`tests/test_normalize.py`.

The captures of 2026-12-22 are the first published ones that hold the field. In them `enabled` is
`false` on exactly the interfaces whose running config holds `shutdown`, and every one of those
reads `down`. That is IOS XE 17.15 on IOL and on a Catalyst 8000V. None holds `null`, and no
interface was deleted. A capture made before the field was added has no `enabled` and loads as
before. The policy details in the root README say how a `V_OPER` reason reads it.

The admin-state run of that day has both values on interfaces that went down in one capture of R1:
`false` on Ethernet0/1, which the operator shut, and `true` on Tunnel100, a GRE tunnel that lost its
route to its destination. Both ends of the link that CML stopped read `up` and `true`. The SR Linux
captures of 2026-12-23 hold the field too, `null` included: see
[What each field means](#what-each-field-means).

The two captures of a shared Catalyst 9000v switch, also of 2026-12-23, hold `false` on exactly the nine
interfaces whose running config holds `shutdown`. Its Vlan1 reads `down` and `true`: its running
config does not shut it, and the captures do not say why it is down.

`SOURCE.json` also says, under `captured`, when each device was read. The times here are made up:

```json
"captured": {
  "R1": {"start": "2026-12-24T04:05:42+00:00", "end": "2026-12-24T04:06:12+00:00"},
  "R2": {"start": "2026-12-24T04:06:42+00:00", "end": "2026-12-24T04:07:12+00:00"}
}
```

`start` is read just before `ncv` connects to the device, or asks an SR Linux router its first
question, and `end` when its running config has come back. So every answer `ncv` stored for that
device came between the two readings. Both are
written in UTC, to the whole second. The fraction of a second is cut off, not rounded, so an
answer can have come up to a second after the written `end`. They are the collector's clock, the
clock of the machine that runs `ncv`, not the device's. `ncv` checks neither clock, and a
collector's clock set back during a capture can give an `end` before its `start`. A router's
`! Last configuration change at` line is the router's own clock, so setting it beside these times
compares two clocks. The lab run scripts' `== HH:MM:SS` log lines are the collector's clock too,
in local time.

The captures of 2026-12-22 are the first published ones that hold these times. In them a device took
9 to 33 seconds to read, the next one began about 10 seconds after it, and each run's change fell
between the last router of `pre` and the first of `post` (`fixtures/lab-2026-12-22/SOURCE.md`). In
the SR Linux captures of 2026-12-23 a router took 4 to 7 seconds, and the next one began in the
second the first ended. The tests also use fake devices, saved SR Linux answers, and a clock passed
in by the test. Older captures have no `captured` and load as before. `ncv diff` does not read
`SOURCE.json`.

The adapter handles a limited set of Genie shapes. OSPF neighbors are keyed by the link they are
seen on (`interfaces.<link>.neighbors.<router id>`), with Genie's interface, virtual link, or sham
link name as the key; that shape was prepared from Genie 26.8's Ops model and its shipped test data
for IOS XE, IOS, NX-OS, and IOS XR. The published captures in it are the ones from 2026-12-19 on
that hold OSPF. The Cisco ones, IOS XE on IOL and on a Catalyst 8000V, hold the same neighbors, and
the SR Linux ones hold their own two routers'. In all of them each neighbor sits on exactly one link,
all in area 0. One router id on two links, virtual and sham
links, and IOS 15.9 or NX-OS in that shape are still test data only. So one router id on two links
is two records. There is no VRF, instance, or area level, which leaves two rare cases: a virtual
link repeated across VRFs or instances aborts the capture as ambiguous, and two sham links with the
same name in two VRFs would share one key (the capture aborts if both list the same router id, and
their records are filed under one name if not). A multi-area adjacency (one interface in two areas)
is untested: Genie ships no such data. BGP neighbors are keyed by VRF
(`vrfs.<vrf>.neighbors.<address>`); that shape was prepared from Genie 26.8's Ops model and its
shipped test data. The 2026-11-21 iBGP capture was the first in that layout, the bgp-vrf capture the
first with peers in two VRFs (vrf NCV beside the default, on IOS XE), and the 2026-11-21
second-platform capture wrote it for IOSv too, as the later ones did for a Catalyst 8000V. In it, an
intent adjacency that names no `vrf` is checked in the default VRF, as routes are; in older flat
snapshots it matches the address whatever VRF its record names. A real router image may require
adapter adjustments backed by sanitized evidence and offline regression tests. Classic IOS 15.9 on
IOSv needed none: Genie's output for it normalized into the same snapshot layout as IOS XE. Nor did
IOS XE 17.15 on a Catalyst 8000V, read by the same `iosxe` plugin as R1 and R2, or on a Catalyst 9000v,
for which Genie returned interfaces and routes only. Live-capture tests use mocks; `tests/test_lab_evidence.py` replays
sanitized captures from real CML sessions, and `tests/test_always_on_evidence.py` the two of the switch.

## Nokia SR Linux

`--srlinux` captures a Nokia SR Linux lab over the router's JSON-RPC interface. It writes the
same five section files, so the rules and the report read them unchanged. It needs nothing beyond
`ncv` itself: no pyATS and no Genie.

It was written from the answers of one version, SR Linux 26.7.2, in two containers on one PC.
SR Linux has one recorded run, of 2026-12-23, in the same lab
([what was captured](../fixtures/srlinux-2026-12-23/SOURCE.md)): port `ethernet-1/1` was disabled on srl1,
and the change comparison gave the 13 findings, 3 notes, and 2 reasons merged before it.
[scripts/lab/srlinux](../scripts/lab/srlinux/README.md) holds the lab, its intent, and the prediction for
the next run.

```bash
read -rp 'SR Linux user: ' NCV_SRL_USER && export NCV_SRL_USER
read -rsp 'SR Linux password: ' NCV_SRL_PASS && export NCV_SRL_PASS; echo
python3 -m ncv snapshot --srlinux devices.yaml --output captures/pre --i-am-in-a-lab
```

The login comes from those two environment variables only. It has no option on the command line,
and a devices file with a `password:` in it is refused without repeating the value.

The devices file lists each router:

```yaml
devices:
  srl1: {host: 127.0.0.1, port: 57843, ca_file: clab-ncv-srl/.tls/ca/ca.pem}
  srl2: {host: srl2.lab.example}
```

`host` is a name or an IPv4 address. `port` is 443 when left out. `ca_file` is the certificate of
the authority that signed the router's certificate, relative to the devices file's folder; without
it the system's own certificate store is used.

### What it sends

Six questions a device, all of them in one table in `src/ncv/srlinux.py`: the software version,
OSPF, BGP, routes, interfaces, and the running configuration. The first five are JSON-RPC `get`
requests on the `state` datastore. The last is the CLI command `info flat from running`, which
prints the configuration. JSON-RPC's `set` is not in the table, and a test reads what goes over the
wire and fails on anything but these. In four rehearsals and in the recorded run each router gave the same
time for its last configuration change before and after every capture.

"Read-only" describes what `ncv` sends. The login itself may be able to change the device: no
read-only SR Linux role was tried.

`--features` narrows the set as it does for `--testbed`; the version and the configuration are
always read. SR Linux answers an empty object, with no error, for a path that matches nothing. So
a device that does not run OSPFv2 or BGP fails the capture with a message that says which feature
to leave out, while a device whose last neighbor is gone gives an empty section, which is what a
lost neighbor should look like. Any failed question fails the whole capture, and nothing is
published. When the configuration question fails, the message holds `ncv`'s own words or the kind of
error only, since the device's text can hold passwords.

### TLS

`ncv` reads SR Linux over HTTPS only. It checks the certificate and the host name, sends the login
only after both pass, and has no option to skip the check. In the lab, containerlab makes the
certificate authority when the lab starts, so the check shows that the answer came from a node of
that lab and no more. The authority's key lies in the same folder. That is fine for a throwaway lab
and nothing else.

One test makes its own certificates and refuses a wrong authority, a wrong name, and a wrong
address before anything is sent. It needs the `openssl` command and is skipped where that cannot
make them. Other tests check on every platform that the two checks are turned on.

### What each field means

| Snapshot field | SR Linux source | Note |
|---|---|---|
| OSPF neighbor and state | `adjacency-state` of each neighbor | Keyed by link and router id, as for `--testbed`. A link is a subinterface, such as `ethernet-1/1.0`. OSPFv2 instances only. |
| BGP neighbor, state, and remote AS | `session-state`, `peer-as` | The VRF is the network instance's name. SR Linux calls the main one `default`, as `ncv` does. |
| route and protocol | `route-type` of each active IPv4 route | `local` is written `connected` and `ospfv2` is written `ospf`. Every other type keeps SR Linux's own word. |
| interface status | `oper-state` of each port and each subinterface | Kept as reported. |
| `enabled`, the admin state | `admin-state` of each port and each subinterface | `enable` is `true` and `disable` is `false`. See below for a subinterface whose port is disabled. |
| `in_errors` | the port's `in-error-packets` | Nokia's model: "Corresponds to ifInErrors from the IF-MIB". |
| `crc` | the port's `in-crc-error-frames` | Nokia's model: "Number of receive error events due to FCS/CRC check failure". |
| running config | the text of `info flat from running` | Unchanged. |

The two quoted lines are in `srl_nokia-interfaces.yang`, in the 26.7.2 image, and the meaning rests
on them. In development `in-error-packets` counted one packet, once, on a port whose link had just
come back, and nothing showed what was wrong with that packet. `in-crc-error-frames` was never above
0. In the recorded run both read 0 on both ports in every capture. The same statistics hold
`in-fcs-error-packets`, which `ncv` does not read.

`admin-state` is, in the same model, "The configured, desired state of the interface", and a
subinterface has one of its own. The `post` capture of the recorded run holds four of the values below:
`false` for srl1's port, `null` for its subinterface, and `true` for srl2's port and its subinterface. What
the two containers answered in development:

- **`false` on a port** means that the port is disabled. It does not say that somebody shut it: a
  port that the configuration does not name reads `disable` too.
- **`true` on a port** means that the port itself is not disabled. When srl1's end of the link was
  disabled, srl2's port read `enable` and `down`. The model has an `oper-down-reason` for a port,
  and some of its words name something else an operator can disable, such as `lag-admin-disabled`.
  `ncv` does not read it. It stays in the raw answer.
- **A subinterface keeps its own `admin-state` when its port is disabled.** srl1's then read
  `enable` and `down`, with the reason `port-down`. So did srl2's, whose port had only lost its
  link. So `enabled` is `null` for a subinterface that reads `enable` under a port that does not,
  and a `V_OPER` reason for it leaves the admin state out. Name the port in a rule to get it. A
  subinterface that is disabled itself is `false`, whatever its port reads.

A `V_OPER` reason uses the same words for every collector. For `false` it says that the snapshot
marks the interface "administratively down or deleted". For SR Linux that means `disable`: `deleted`
is a state IOS and IOS XE show, and the model gives `admin-state` two words only. An answer with a
third word fails the capture, and a record with no `admin-state` gives `null`. Neither was seen.

Three things to know when writing an intent for SR Linux:

- **Route words.** Write `connected` for a subnet of the router's own. `local`, which is IOS's word
  for the router's own address, matches nothing here. SR Linux says `host` for the router's own
  addresses, for a loopback's /32, and for each subnet's broadcast address, and `ncv` keeps that
  word because no one Genie word fits all three.
- **Counter rules go on the port**, such as `ethernet-1/1`. A subinterface, a loopback, and a port
  that was never enabled have no such counters, so a counter rule on one gives `V_ERR`, as missing
  evidence does. On some hardware Nokia's model gives a subinterface an `in-error-packets` that
  counts something else, so `ncv` never reads a subinterface's counters.
- **A config rule names one whole line.** The text is one `set / ...` statement a line, except
  inside a value that holds line breaks. In the lab those are the certificate and the login banner.
  The report's count of changed config lines skipped nothing in the lab's text, which held no blank
  line, no line starting with `!`, and no size line.

### What it leaves out

- IPv6 routes, OSPFv3, and routes the router lists but does not use. In the lab the management
  subnet was in the table twice, once from Linux and not in use.
- Anything ambiguous in a snapshot is refused: one router id twice on one link, and one active
  prefix twice in one network instance.
- Not seen on a device: a static route (the word `static` comes from Nokia's model), a second
  network instance with BGP or OSPF, one router id on two links, and a multi-area adjacency. The
  tests for those use made-up answers.
- Two deployments of the lab have a different key, certificate, and SNMP community in their
  configuration. Do not compare captures from before and after a new deployment.

## Evidence handling

Running configs and raw captures can contain credentials and sensitive addressing.
Keep testbeds and captures out of git until reviewed and sanitized. Preserve the
bundled synthetic fixtures and their provenance. If you later add real lab evidence,
use a separate, clearly labeled directory and record the environment, collection
date, and sanitization performed. Do not relabel synthetic fixtures as CML captures.
