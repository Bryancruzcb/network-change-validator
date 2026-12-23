#!/usr/bin/env bash
# The admin-state run on the DevNet CML default-lab in one command. It is prepared and has not run:
# its prediction is checked on published captures with a made-up tunnel added, and its steps with
# stand-ins for the lab.
#
# Two interfaces of R1 are down in one capture for two reasons, and the run checks that ncv's report
# tells them apart: the reason of a V_OPER finding ends with whether the post snapshot marks the
# interface administratively down. One operator command gives both. R1 gets a GRE tunnel, Tunnel100,
# from its Ethernet0/0 to 1.1.1.2, R2's address on the R1-R2 link. Then the run shuts R1 Ethernet0/1
# and nothing else. Ethernet0/1 is down because the operator shut it. Tunnel100 should go down
# because it lost its route to its destination, which was Ethernet0/1's connected route. The tunnel
# is not a failed link: R2 has no end for it, and no packet crosses it.
#
# Returns both routers to the shipped configuration, adds the tunnel, waits until R1 shows it up with
# its line protocol up, pre capture, no-change check, then the change: `shutdown` on R1 Ethernet0/1.
# Waits until R1 shows the tunnel up with its line protocol down, post capture and compare,
# `no shutdown`, waits for the tunnel again, restored capture and compare. Last, it returns both
# routers to the shipped configuration again, so the tunnel is gone when the run ends. The predicted
# findings of the change comparison, and the two reasons word for word, are in
# scripts/lab/expect-admin-state.txt, and scripts/lab/README.md explains them. The script exits 0
# only when every comparison exits as predicted and the change comparison gives exactly those
# findings, reasons, and notes, 3 when it ran to the end but one did not, 1 when it stopped early, the
# closing reset included, and 2 when it could not start.
#
# The log holds the checker's `2 reasons, word for word as predicted` on a match. The reasons
# themselves are in the change report, output/lab/admin-state-<stamp>-change/. There is no packet
# capture, since the run is about what R1 says of its own interfaces.
#
# Asks for the logins once, unless the NCV_* variables already hold them, so the passwords stay in
# this terminal. Captures go to captures/admin-state-<stamp>/, reports and the log to output/lab/.
# Run it from WSL or Linux with the sandbox VPN up.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. "$here/_lib.sh"
lab_takes_no_arguments "$@"
lab_init admin-state
features=routing,interface
intent=fixtures/lab-2026-12-22/intent-admin-state.yaml
undo_hint="run scripts/lab/change.sh undo, or let the next run's labctl.py reset remove it"

step "1/11 reset both routers to the shipped configuration (a reused reservation may carry an earlier run)"
lab_reset
step "2/11 set up Tunnel100 on R1, a GRE tunnel from Ethernet0/0 to 1.1.1.2 (operator setup, outside ncv)"
ctl setup-tunnel || { step "tunnel setup failed, stopping before any capture; R1 may still hold a part of Tunnel100, which the next run's labctl.py reset removes"; exit 1; }
step "3/11 wait until R1 shows Tunnel100 up with its line protocol up"
ctl wait-tunnel-up 60 || { step "Tunnel100 never came up, stopping before any capture"; exit 1; }
step "4/11 pre capture"
snap pre || { step "pre capture failed, nothing was changed"; exit 1; }
step "5/11 no-change check (must exit 0)"
compare pre pre baseline; rc=$?
expect_exit baseline 0 "$rc"
[ "$rc" -eq 0 ] || { step "no-change check exited $rc, stopping before any change"; exit 1; }
step "6/11 change: shutdown on R1 Ethernet0/1; nothing is typed on Tunnel100"
ctl shut || { step "change failed; $undo_hint"; exit 1; }
step "7/11 wait until R1 shows Tunnel100 up with its line protocol down (it has no route to 1.1.1.2 left)"
ctl wait-tunnel-down 60 || step "R1 does not show Tunnel100 up with its line protocol down, capturing anyway"
step "8/11 post capture and compare (expect exit 1)"
snap post || { step "post capture failed; R1 Ethernet0/1 is still shut down, $undo_hint"; exit 1; }
compare pre post change; expect_exit change 1 "$?"
expect_findings change "$out-change" scripts/lab/expect-admin-state.txt
step "9/11 undo: no shutdown on R1 Ethernet0/1, then wait for Tunnel100 again"
ctl noshut || { step "undo failed; $undo_hint"; exit 1; }
ctl wait-tunnel-up 60 || step "Tunnel100 is not back up yet, capturing anyway"
step "10/11 restored capture and compare (expect exit 0)"
snap restored || { step "restored capture failed"; exit 1; }
compare pre restored restored; expect_exit restored 0 "$?"
step "11/11 reset both routers again, so that Tunnel100 is gone"
ctl reset || { step "the comparisons are done, but the closing reset failed: R1 may still hold Tunnel100; run bash scripts/lab/run-session.sh reset"; exit 1; }
lab_finish
