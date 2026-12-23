# The Nokia SR Linux lab

Two Nokia SR Linux routers in containers on one PC, for `ncv snapshot --srlinux`. Nothing here
needs the Cisco sandbox, a VPN, an account, or a license: Nokia publishes the image for anyone.

This lab has one recorded run, made on 2026-12-23. It gave exactly its prediction and exited 0.
[fixtures/srlinux-2026-12-23](../../../fixtures/srlinux-2026-12-23/SOURCE.md) holds its captures, its
intent, and its expect file. The intent and the prediction in this folder are for the next run.

The whole script was rehearsed four times before that, on 2026-12-22, on live containers. The first
rehearsal gave the predicted findings and then exited 3, for the reason under "The error counter". One
limit in the intent was raised, and the second rehearsal exited 0. The third ran after the three
predicted notes were added, and it exited 0 too. The fourth ran after the captures began to hold the
admin state and the capture times. It exited 0, and its two `V_OPER` reasons ended as "The prediction"
says. The rehearsals are development, not evidence.

| File | What it is |
|---|---|
| `run-srlinux.sh` | The whole run in one command. |
| `srl.clab.yml` | The two routers and their one link, for [containerlab](https://containerlab.dev). Both images are named by version and digest. |
| `srl1.cli`, `srl2.cli` | What each router starts with: OSPF on the link and eBGP across it (AS 65001 and AS 65002), each router advertising one network of its own. |
| `devices.yaml` | Where `ncv` finds the two routers: ports 57843 and 57844 of this PC. |
| `intent-srlinux.yaml` | The rules. |
| `expect-srlinux.txt` | The findings and notes the change should give, and the two `V_OPER` reasons word for word. |

## What it needs

- WSL or Linux, with Docker running, and `ncv` installed in the checkout (`python3 -m pip install -e .`).
  Every rehearsal and the recorded run used a checkout in WSL's own file system. A checkout on a Windows drive
  (`/mnt/c/...`) was not tried.
- 5500 MB of memory free in Docker. The two routers take about 4000 MB of it. The script reads what
  is free first and starts nothing with less.
- About 3.5 GB of disk for the two images (SR Linux 3.2 GB, containerlab 272 MB). The first run
  downloads them, and says nothing while it does.

containerlab is not installed. It runs from its own image, which gets the Docker socket and this
PC's network and processes. That is full control of the machine Docker runs on, so the image is
pinned by digest.

## How to run it

The routers keep the login Nokia publishes for the image. It is in containerlab's page on SR Linux,
and not in this repository. Give it to the shell without showing it or leaving it in the history:

```bash
read -rp 'SR Linux user: ' NCV_SRL_USER && export NCV_SRL_USER
read -rsp 'SR Linux password: ' NCV_SRL_PASS && export NCV_SRL_PASS; echo
bash scripts/lab/srlinux/run-srlinux.sh
```

It took 7, 3, 3, and 2 minutes in the four rehearsals, and 3 in the recorded run. It starts the routers, waits until each uses
the other's routes, and takes the `pre` capture, which must meet the intent before anything is changed.
Then it makes its one change: it disables port `ethernet-1/1` on srl1, with SR Linux's own CLI and
not through `ncv`. It waits until both routers lost the OSPF neighbor and the BGP session, takes the
`post` capture, and compares. It enables the port again, takes the `restored` capture, and compares
that. However it ends, it destroys the two routers.

Captures go to `captures/srlinux-<stamp>/`, and the reports and the log to `output/lab/`. It exits 0
when every comparison ends as predicted and the change gives exactly the predicted findings,
reasons, and notes, 3 when the run finished but one did not, 1 when it stopped early, and 2 when it
could not start.

While the lab is up, anything running on this PC can reach the two routers, with that published
login. Nothing outside the PC can: the ports are open on its loopback address only.

## The prediction

| Comparison | Exit | Findings |
|---|---|---|
| pre vs pre | 0 | none |
| pre vs post (port disabled on srl1) | 1 | 13: `V_ADJ` for the OSPF neighbor and the BGP peer on both routers, `V_ROUTE` for three routes on each, `V_OPER` for `ethernet-1/1` on both, and `V_DRIFT` on srl1 for the missing `admin-state enable` line. And 3 notes: one config line added on srl1 that no rule names, which says the port is disabled, and `ethernet-1/1.0` going from `up` to `down` on each router |
| pre vs restored | 0 | none |

The first recorded run gave all of this. In the Cisco lab a shut port left the far end up. Here the far
end goes down as well, so srl2 loses its connected route and gives its own `V_OPER`.

The two `V_OPER` reasons should end differently, because each capture holds the port's admin state.
srl1's port was disabled, so its reason ends "; the post snapshot marks it administratively down or
deleted". srl2's port only lost its link, so its reason ends "; the post snapshot does not mark it
administratively down". The recorded run showed both, and the admin-state run of 2026-12-22 showed both
on a Cisco router (`fixtures/lab-2026-12-22`). The expect file gives both reasons word for word, in two `WHY` lines, so
the script checks them. On a match the log holds `2 reasons, word for word as predicted`, and the
reasons themselves are in the change report. When one differs, the log holds it in `missing: WHY` and
`unexpected: WHY` lines, and the run exits 3.

The two `WHY` lines are what `ncv` gave for the answers saved in `tests/data/srlinux-26.7.2`, which
are development data. They were added after the fourth rehearsal, so the recorded run was the first
that was checked against them.

The prediction was not written blind: development runs gave these findings first. The next run repeats a
result that is known. The files here may be corrected before a run, never after one, and a recorded run's
copy never changes.

The log also gives the time of each router's last configuration change, as the router says it,
before and after every capture. In all four rehearsals and in the recorded run all six pairs were equal,
so no capture changed a router's configuration.

### The error counter

The intent allows up to 10 received packets with an error on each port, and no CRC error. The first
limit was 0. In the first rehearsal of the finished script srl2 counted one such packet after the
port was enabled again. `ncv` reported it, and the run exited 3. The port was then disabled and
enabled ten times more on new routers, and neither counted one. Nor did the second, the third, or
the fourth rehearsal, two earlier ones of the script's draft, or the recorded run. So one stray packet
came in 17 such changes, and its cause is not known. The counter runs from the router's start, so one stray
packet would fail every later comparison.

## If a lab is left behind

The script refuses to start when an earlier lab is still there, and never removes one it did not
start. To destroy it, run this from the root of the checkout, in WSL or Linux:

```bash
lab=$PWD/scripts/lab/srlinux
docker run --rm --privileged --network host --pid host \
  -v /var/run/docker.sock:/var/run/docker.sock -v "$lab:$lab" -w "$lab" \
  $(sed -n 's/^CLAB=//p' "$lab/run-srlinux.sh") containerlab destroy -t srl.clab.yml --cleanup
```

That also removes the folder `clab-ncv-srl`, which holds the lab's certificate authority with its
key. The folder belongs to root, so a plain `rm` cannot remove it. Git ignores it.

## Publishing a run

- Run it from merged `main`, with the intent and the expect file as merged.
- Copy the captures with `scripts/lab/sanitize_capture.py`, then read the copy line by line: its
  SR Linux forms have met one published run, of one image. Containerlab puts the public SSH keys it
  finds in the home folder into each router's configuration, and such a key can end in a user and PC
  name.
- Put it under `fixtures/srlinux-<day>/`, not `fixtures/lab-<day>/`: those are the runs in the Cisco
  sandbox, and the tests count them. The stages, a copy of the intent and of the expect file, and a
  `SOURCE.md` go side by side there, as in `fixtures/srlinux-2026-12-23`.
- Give the run a case beside `SRLINUX_RUN` in `scripts/render_artifacts.py`, and run that script. Without
  one the test of `README_SENTENCES` in `tests/test_artifacts.py` fails on purpose: it reads every
  `SOURCE.json` under `fixtures/`. Reread those sentences, then add the run to `SENTENCES_WRITTEN_FOR`.
- Other tests fail on purpose too, until each is given the run. Some count or list the published folders
  and files. `test_every_srlinux_run_is_rendered_and_named_where_the_docs_speak_of_it`, in the same file,
  is written for one run.
- Several pages say that SR Linux has one recorded run. `ONE_SRLINUX_RUN` in
  `tests/test_lab_scripts.py` lists those sentences, and `scripts/lab/sweep.sh` finds them.
