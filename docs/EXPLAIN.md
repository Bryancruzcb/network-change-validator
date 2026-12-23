# What to say about this project

One sentence: I built a Python checker that compares network state before and after a change against a written checklist, and reports which rule broke.

The README opens with an animation of the offline demo and a one-minute summary. The flow, the
five policies, and the reports `ncv` actually wrote come after them. Point at those pictures
rather than narrating them. [PREDICTED-RUN.md](PREDICTED-RUN.md) tells one lab run from its
prediction to its result.

## What to explain

1. Intent is the checklist. Snapshots are evidence. A raw diff is not the same thing.
2. Five rules: adjacency up (OSPF neighbor FULL on its intended interface, BGP peer Established in its VRF), route present, error counters under a limit, an interface up or down when the rule names `oper_status`, config lines present or absent.
3. CI runs on saved fixtures so it does not need a live router.
4. Live capture is optional, requires `--testbed` or `--srlinux`, `--output`, and `--i-am-in-a-lab`, and is never aimed at production. Automated tests for the `--testbed` path use mocks. The `--srlinux` path reads a Nokia SR Linux lab, and its tests replay answers two SR Linux containers gave while it was written, and the captures of one recorded run. The demo snapshots in `fixtures/pre` and `fixtures/post` are synthetic. The snapshots under `fixtures/lab-2026-09-12`, `fixtures/lab-2026-09-18`, `fixtures/lab-2026-11-20`, `fixtures/lab-2026-11-21`, `fixtures/lab-2026-12-19`, `fixtures/lab-2026-12-20`, and `fixtures/lab-2026-12-22` are sanitized captures from thirteen DevNet CML runs, all in one simulated lab and reached through its console server. Every run captured two IOS XE 17.15 routers on IOL. Five also captured a third router: one running classic IOS 15.9 on IOSv, and four running IOS XE 17.15 on a Catalyst 8000V. The 2026-12-22 folder also holds one router read twice, over the console and over SSH, with the same data. `fixtures/srlinux-2026-12-23` holds the one recorded run in another lab: two Nokia SR Linux 26.7.2 routers in containers on one PC. `fixtures/always-on-2026-12-23` holds two captures of one virtual Catalyst 9000v switch, on IOS XE 17.15, that Cisco shares with everyone. They are not a run: nobody here changed anything on it. Each change comparison in the four 2026-11-21 runs, the 2026-12-19 run, the 2026-12-20 run, the three 2026-12-22 runs, and the SR Linux run gave exactly the findings predicted and merged before the run.
5. A pull request can carry a change folder: the checklist and the two snapshots. A workflow runs `ncv diff` on it and passes or fails the pull request. It reads saved files only.

## What not to say

- That it manages home Wi-Fi.
- That it ran on a company production network.
- That it is Cisco pyATS itself. It uses the same idea; the live path calls Genie if you install pyATS.
- That the demo fixtures came off a router. They did not.
- That the animation at the top of the README is a recording of a screen. A script runs the two commands and draws what they printed and wrote. The typing and the pauses are staged.
- That the ten findings of the 2026-12-20 run were a blind prediction. Nine had come back from the same change the evening before, and a replay had shown the tenth. The match is on the findings only.
- That it was tested on NX-OS. It was not: the one NX-OS node tried never loaded its system in the sandbox, and on 2026-12-23 Cisco had its always-on NX-OS sandbox under maintenance. So there is no capture and ncv has never talked to an NX-OS device, which leaves ncv on NX-OS unknown either way.
- That it was tested on Cisco switches. It read one, twice on one morning: a virtual Catalyst 9000v that Cisco shares. It read interfaces, routes, and the running configuration, and nothing of OSPF, BGP, or switching. Nothing changed between the two captures, so no rule was seen to fail there.
- That it was tested widely over SSH. It has read two devices that way. On 2026-12-22 it read one router and got the data it had just read over the console: one Catalyst 8000V image at one address, from one collector, on a router the lab scripts had configured for it. On 2026-12-23 it read that shared switch, which it has not read any other way. The CML sandbox's own two routers have not been read that way. They report SSH disabled, and their management addresses gave no answer on port 22 on 2026-11-21 and refused it on 2026-12-19, 2026-12-20, and 2026-12-22.
- That the interface status rule detects failed links, or that it was tried widely in a lab. It gave four findings in three published runs in the Cisco sandbox, on 2026-12-20 and 2026-12-22: three for an interface an operator shut, and one for a GRE tunnel that lost its route to its destination. When CML stopped a link on 2026-12-22, both ends still read `up`, so the rule passed, and only the adjacency and route rules caught it. On a Cisco router no capture holds a failed link yet. In the SR Linux run of 2026-12-23 it gave two: one for srl1's port, which was disabled, and one for srl2's, which lost its link because the far end was disabled. The second is the first link failure in published evidence. Beyond those runs the rule is checked by replaying published captures, whose `oper_status` values were captured live.
- That the report's note on interfaces whose status changed says why an interface went down, or that it has listed an interface of a Cisco router in a lab session. On the two days it ran in the Cisco sandbox, 2026-12-20 and 2026-12-22, it listed none, because a status rule named each interface that changed. So on Cisco captures a listed interface has been seen only by replay. In the SR Linux run of 2026-12-23 it listed one subinterface on each router, as predicted. Its count of interfaces that report no status is 0 on every published capture, so a count above 0 has been seen only in the tests.
- That a `V_OPER` finding says who shut an interface, or that a link failed. When the post capture holds `enabled`, the reason says whether that capture marks the interface administratively down or deleted, and nothing more. The admin-state run of 2026-12-22 showed both cases, on two interfaces of one IOL router, and the SR Linux run of 2026-12-23 showed both, on one port of each router. No published capture holds a deleted interface.
- That the runs of 2026-12-22 were all blind predictions. The ten findings of the second-platform run had come back from the same change two days before, and so had two of the admin-state run's three, on 2026-09-12 or by replaying that day's captures. The tunnel, the two reasons, and the stopped link had not been seen before.
- That `ncv` supports SR Linux widely, or that its prediction there was blind. SR Linux has one recorded run: one version, 26.7.2, in one lab of two containers on one PC, with one change. The 13 findings, 3 notes, and 2 reasons were merged before it and all came, but the collector was written from the answers of the same image, and rehearsals had given the findings first.
- That it was tested widely on Catalyst 8000V. It has four runs of one topology with two changes, a shut interface and a stopped link, and one pair of captures over the console and over SSH: one image, one simulated lab.
- That the pull request check looks at a network, or proves a snapshot is real. It compares the files in the pull request.

## Demo commands

```bash
python3 -m pip install -e ".[dev]"
python3 -m pytest
python3 -m ncv diff fixtures/pre fixtures/post --intent intents/demo.yaml --report output/demo
```

The demo exits 1 with nine findings across five classes. Open `output/demo/report.md`
or the checked-in copy at [docs/artifacts/demo-report.md](artifacts/demo-report.md).
Each report ends with a note on what the intent did not check: the devices it does not list,
a count of config lines that changed and that no rule names, and the interfaces whose status
changed and that no status rule names. An interface a rule checks the counters of is marked,
so the reader sees which rule to extend. A device with interfaces that report no status in
either snapshot gets a count of them. A device not compared says which snapshot lacks its
data. Those are notes, not findings.

Be precise: this checks post-state against intent and shows pre-state evidence. It does not prove causation, end-to-end reachability, or compatibility with a router image you have not tested.
