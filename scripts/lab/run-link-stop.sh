#!/usr/bin/env bash
# The link-stop run on the DevNet CML default-lab in one command. It is prepared and has not run: its
# prediction is checked on captures built from the 2026-12-20 ones, and its steps with stand-ins.
#
# CML stops the link between R1 and R3, and no router gets a command. The link then carries nothing,
# and most likely both ends still read up, so an interface rule passes and only the adjacency and
# route rules catch it. The prediction and its doubt are in scripts/lab/expect-link-stop.txt, which
# names the two other outcomes. With one of those the run exits 3, and that is a result.
#
# Run it after `second-platform:cat8000v`, or after `r3-ssh` when that follows it, before any reset or
# remove-r3: it uses the R3, the OSPF, and the BGP that run leaves, so it does not start with a reset.
# It is optional. It reads the Catalyst 8000V intent, and refuses an R3 testbed (NCV_TESTBED, default
# testbeds/lab-r3.yaml) for another platform, with its intent and prediction read before any login.
#
# Checks that R1 sees R3 as its OSPF neighbor FULL and its BGP peer with a prefix learned, pre capture
# of all three routers, no-change check, then the change: cml_lab.py stop-r3-link. Waits until R1 has
# neither OSPF nor BGP with R3, then 15 s for R3's own timers, post capture and compare. Then it starts
# the link again and waits for R3. There is no restored capture. Once the stop has been asked for,
# every way out starts the link first, Ctrl-C included, from an exit trap that then does what
# _lib.sh's does. If that start fails too, run-session.sh remove-r3 deletes the link with R3.
#
# The script exits 0 only when both comparisons exit as predicted and the change comparison gives
# exactly the predicted findings and note, 3 when it ran to the end but one did not, 1 when it stopped
# early, and 2 when it could not start. Asks for the logins once, unless the NCV_* variables already
# hold them. Captures go to captures/link-stop-<stamp>/, reports and the log to output/lab/. Run it
# from WSL or Linux with the sandbox VPN up.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. "$here/_lib.sh"
lab_takes_no_arguments "$@"
cd "$here/../.." || exit 2
export NCV_TESTBED="${NCV_TESTBED:-testbeds/lab-r3.yaml}"
lab_link_stop_fits || exit 2

lab_init link-stop
features=ospf,bgp,routing,interface
intent=scripts/lab/intent-second-platform-cat8000v.yaml

# lab_init has set `trap lab_cleanup EXIT`, and this replaces it, so it ends with the same call.
stopped=0
start_link_then_cleanup() {
  if [ "$stopped" -eq 1 ]; then
    step "the run stopped with the R1-R3 link stopped; starting it"
    cml start-r3-link || step "the link could not be started; bash scripts/lab/run-session.sh remove-r3 deletes it with R3"
  fi
  lab_cleanup
}
trap start_link_then_cleanup EXIT

step "1/6 R3 must be up as R1 sees it, as second-platform:cat8000v leaves it"
ctl wait-r3-up 60 || { step "R3 is not up as R1 sees it, stopping before any capture; run second-platform:cat8000v first"; exit 1; }
step "2/6 pre capture of R1, R2, and R3, and the no-change check (must exit 0)"
snap pre || { step "pre capture failed, nothing was changed"; exit 1; }
compare pre pre baseline; rc=$?
expect_exit baseline 0 "$rc"
[ "$rc" -eq 0 ] || { step "no-change check exited $rc, stopping before any change"; exit 1; }
step "3/6 change: stop the R1-R3 link through CML (cml_lab.py stop-r3-link); no router gets a command"
stopped=1  # before the call: a stop that fails may still have been taken
cml stop-r3-link || { step "the link did not stop as asked, stopping before the post capture"; exit 1; }
step "4/6 wait until R1 has neither OSPF nor BGP with R3, then 15 s for R3's own 4 s dead interval and 9 s hold time"
ctl wait-r3-down 60 || step "R1 still shows R3 FULL or Established, capturing anyway"
sleep 15
step "5/6 post capture and compare (expect exit 1)"
snap post || { step "post capture failed"; exit 1; }
compare pre post change; expect_exit change 1 "$?"
expect_findings change "$out-change" scripts/lab/expect-link-stop.txt
step "6/6 undo: start the link again, then wait for R3"
cml start-r3-link || { step "the link did not start"; exit 1; }
stopped=0
ctl wait-r3-up 120 || step "R3 is not back as R1 sees it; the comparisons above stand"
lab_finish
