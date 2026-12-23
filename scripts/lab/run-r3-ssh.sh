#!/usr/bin/env bash
# R3 over SSH, on the DevNet CML default-lab in one command. This is what gave the two captures
# recorded in fixtures/lab-2026-12-22/r3-ssh, which hold the same data.
#
# But for the second of those, every recorded capture of this lab went through the CML console server. This
# captures one router twice in a row, once that way and once over SSH, and tests one claim: the access
# path does not change the evidence.
# R1 and R2 cannot be used for it, since both report SSH disabled with no host keys. R3 can: on a
# Catalyst 8000V, cml_lab.py add-r3 gives it a management address, 10.10.20.190, and an SSH host key
# in its day-0 configuration. So run this right after `second-platform:cat8000v`, which leaves R3 in
# the lab with its OSPF and BGP up. It changes nothing: it has no reset, since a reset would take
# R1's side of those away, and it configures no router.
#
#   1. cml_lab.py r3-management: CML must show a link on R3's management interface. Without one the
#      address may be another machine's, and the run stops before it types a password there.
#   2. Port check: 10.10.20.190 must accept TCP port 22. If not, the script exits 4, with a line that
#      tells a refusal from no answer. That is a result about R3, its day-0 configuration, and the way
#      to it, not an error in the script.
#   3. Capture `console` through testbeds/r3-console.yaml.
#   4. Delete output/lab/known_hosts (every new R3 has a new host key, and ssh refuses a changed one),
#      then capture `ssh` through testbeds/r3-ssh.yaml.
#   5. scripts/lab/compare_captures.py on the two: predicted exit 0, the same data. This is the run's
#      result.
#   6. ncv diff of the two against fixtures/lab-2026-12-22/intent-r3-ssh.yaml: predicted exit 0. Its
#      rules want R3's OSPF and BGP with R1 up, as a finished second-platform run leaves them. After one
#      that stopped with R1 Ethernet0/3 still shut, this step gives findings and the run exits 3 while
#      step 5 still gave 0. So read an exit 3 at step 5 first.
#   Then `finish`: where the captures and reports are, and the exit status below.
#
# It exits 0 only when both comparisons exit 0, 3 when it ran to the end but one did not, 4 when R3's
# management address does not accept TCP port 22, 1 when it stopped early, and 2 when it could not
# start. Asks for the logins once, unless the NCV_* variables already hold them; R3's own is `admin`
# with NCV_LAB_PASS, so there is none to add. Captures go to captures/r3-ssh-<stamp>/, reports and the
# log to output/lab/. Run it from WSL or Linux with the sandbox VPN up.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. "$here/_lib.sh"
lab_takes_no_arguments "$@"
# Before lab_init, which checks the file it names and takes its testbed from it: this run never uses
# testbeds/lab.yaml.
export NCV_TESTBED=testbeds/r3-console.yaml
lab_init r3-ssh
features=ospf,bgp,routing,interface
intent=fixtures/lab-2026-12-22/intent-r3-ssh.yaml
address=10.10.20.190
ssh_testbed=testbeds/r3-ssh.yaml

step "1/6 CML must show a link on R3's management interface"
cml r3-management || { step "nothing was typed at $address: R3 has no management link that CML shows (see the line above); second-platform:cat8000v makes one"; exit 1; }
step "2/6 port check: $address must accept TCP port 22"
if ! lab_tcp "$address" 22; then
  case $(tail -n 1 "$log") in
    *": refused")
      lab_not_reachable "result: R3's management address answers and refuses TCP port 22, so R3's SSH server is off: the day-0 key line did not take; the console stays the only path" ;;
    *)
      lab_not_reachable "result: nothing accepts TCP port 22 at R3's management address: R3 is not up, or its address, its link, or the route back did not take; the console stays the only path" ;;
  esac
fi
step "3/6 capture console through $testbed"
snap console || { step "console capture failed"; exit 1; }
step "4/6 capture ssh through $ssh_testbed, with a fresh output/lab/known_hosts"
rm -f output/lab/known_hosts
testbed=$ssh_testbed
snap ssh || { step "SSH capture failed: the port answered, but the login or the capture did not work; read the lines above"; exit 1; }
step "5/6 compare_captures.py console ssh (expect exit 0, the same data): this is the run's result"
"$py" "$here/compare_captures.py" "$run/console" "$run/ssh" 2>&1 | tee -a "$log"
expect_exit same-data 0 "${PIPESTATUS[0]}"
step "6/6 ncv diff console ssh against $intent (expect exit 0)"
compare console ssh access-path; expect_exit access-path 0 "$?"
step "finish"
lab_finish
