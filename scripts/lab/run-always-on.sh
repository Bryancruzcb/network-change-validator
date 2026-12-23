#!/usr/bin/env bash
# Two captures of one Cisco DevNet always-on sandbox over SSH, a little apart, in one command.
# It ran once, on 2026-12-23, on Cisco's always-on Catalyst 9000v (fixtures/always-on-2026-12-23).
# The always-on run has not run on NX-OS: there its steps are checked with stand-ins only.
#
# Usage: run-always-on.sh nxos|iosxe
#
# It is for a platform or an image the CML lab cannot give, NX-OS above all. docs/ALWAYS-ON.md has the
# steps before and after it, for a person who is not a network engineer.
#
# An always-on sandbox is a device that Cisco keeps on for anyone to try, so other people use it at
# the same time. It is a lab, which is what `ncv snapshot` asks to be told, but not one you own.
# That is why this run only reads: it opens three sessions, each sends the show commands of a
# capture (after `enable`, which Unicon always sends on IOS XE), and nothing is configured, before,
# between, or after. It is not a CML run, so it asks for no VPN and no CML login, run-session.sh has
# no name for it, and there is no reset.
#
# First it asks for the sandbox's address, SSH port, user name, and password, which the sandbox's own
# page gives. A host that holds anything but letters, digits, dots, and hyphens, a port that is not a
# number, or a user name with a space or a sign ssh could read as something else is refused with exit
# 2 before any of them is used. NCV_SSH_HOST, NCV_SSH_PORT, NCV_SSH_USER, and NCV_SSH_PASS, when
# already set, are used without asking, and a line says so.
#
#   1. Port check: the address must accept a TCP connection on that port. If not, the script exits 4.
#   2. raw_learn.py reads the device once and keeps every command with its raw answer, masked, and
#      says which of ncv's features this device gives. Without the running config, or without any
#      feature, no capture is possible and the run stops here. The masked files are then the result.
#   3. Capture `first`, with the features step 2 named.
#   4. intent_from_snapshot.py writes intent.yaml beside it: stay as this capture is. Then the
#      no-change check of `first` against that intent, which must exit 0.
#   5. Wait, 120 s or NCV_GAP seconds.
#   6. Capture `second`.
#   7. ncv diff and compare_captures.py, first to second. Both are recorded and not judged: somebody
#      else may have changed the device in between. On NX-OS the second one should always have a line
#      to report: in Cisco's samples a running config there starts with the time it was printed.
#
# It exits 0 when it ran to the end, whatever step 7 found, 1 when it stopped early, 2 when it could
# not start, and 4 when the port does not answer. On every way out after the questions, the exit trap
# keeps a masked extract of what the SSH sessions showed at the login (keep_transcripts.py), which is
# where ssh's own reason stands when a connect fails, and then looks for the password in the log.
#
# Captures go to captures/always-on-<os>-<stamp>/, and the masked raw answers, the extract, the report,
# and the log to output/lab/always-on-<os>-<stamp>*. Both folders are gitignored. The captures are not
# masked, and the device's configuration can name other people who use it, so nothing is published
# before every line of the sanitized copy was read. NCV_TESTBED names another testbed file, for a copy
# with other ssh options. Run it from WSL or Linux, with the lab's VPN closed.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. "$here/_lib.sh"

refuse() { echo "$*" >&2; exit 2; }
# lab_ask without a default hides the answer, which suits a password and not these.
ask_shown() {
  local name=$1 prompt=$2
  while [ -z "${!name:+x}" ]; do
    if ! read -rp "$prompt: " "$name" && [ -z "${!name:+x}" ]; then
      echo >&2; refuse "no answer for $name: the input closed"
    fi
  done
  export "$name"
}

usage="usage: run-always-on.sh nxos|iosxe"
case ${1:-} in
  -h | --help) lab_print_header; exit 0 ;;
  nxos) device=N9K ;;
  iosxe) device=XE ;;
  *) refuse "$usage" ;;
esac
[ $# -eq 1 ] || refuse "$usage"
os=$1
cd "$here/../.." || exit 2

# What lab_init does for the runs on the CML lab, this run does itself: lab_init wants the VPN and the
# CML logins. The helpers of _lib.sh read these variables. Nothing is created until the last check.
py="${NCV_PYTHON:-.venv/bin/python}"
testbed="${NCV_TESTBED:-testbeds/always-on-$os.yaml}"
gap="${NCV_GAP:-120}"
[ -f "$testbed" ] || refuse "$testbed, which NCV_TESTBED names, is missing."
if [ "$(lab_testbed_os "$testbed" "$device")" != "$os" ] ||
  ! grep -Eq '^ +ip: "%ENV\{NCV_SSH_HOST\}"' "$testbed"; then
  refuse "$testbed is not testbeds/always-on-$os.yaml or a copy of it: it must give $device os $os and take its address from NCV_SSH_HOST. To use the committed file, run: unset NCV_TESTBED"
fi
[[ $gap =~ ^[0-9]+$ ]] || refuse "NCV_GAP must be a number of seconds."
"$py" -c 'import genie.testbed, ncv.live' 2>/dev/null ||
  refuse "$py cannot import pyATS and ncv. In this folder, run: python3 -m venv .venv && .venv/bin/python -m pip install -e '.[lab]'"

for name in NCV_SSH_HOST NCV_SSH_PORT NCV_SSH_USER NCV_SSH_PASS; do
  [ -z "${!name:+x}" ] || echo "$name is already set in this terminal and is used as it is." >&2
done
ask_shown NCV_SSH_HOST "Sandbox address (a name or an IP address, with nothing before or after it)"
[[ $NCV_SSH_HOST =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]] ||
  refuse "That is not a host name or an IP address: only letters, digits, dots, and hyphens, as in sandbox.example.com. Leave out https://, a user name, and the port."
lab_ask NCV_SSH_PORT "SSH port" 22
[[ $NCV_SSH_PORT =~ ^[0-9]{1,5}$ ]] || refuse "That is not a port: a number, such as 22."
ask_shown NCV_SSH_USER "Sandbox user name"
[[ $NCV_SSH_USER =~ ^[A-Za-z0-9._@+][A-Za-z0-9._@+-]*$ ]] ||
  refuse "That user name holds a space or a sign this script does not pass on to ssh."
lab_ask NCV_SSH_PASS "Sandbox password (nothing shows while you type)"

stamp="${NCV_STAMP:-$(date +%Y%m%d-%H%M)}"
run="captures/always-on-$os-$stamp"
out="output/lab/always-on-$os-$stamp"
raw="$out-raw"
log="$out.log"
intent="$run/intent.yaml"   # before the first snap, which ends the script when it is not set
unexpected=0
capturing=0
began=$(date +%Y%m%dT%H%M%S)
mkdir -p "$run" output/lab
# keep_transcripts.py gets no testbed file: with one it would know the CML lab's addresses and leave
# out every session with a sandbox. With none it takes each ssh session since $began, and says so.
cleanup() {
  trap '' INT
  "$py" "$here/keep_transcripts.py" "$began" "$out-unicon" "${NCV_TRANSCRIPTS:-/tmp}" 2>&1 | tee -a "$log"
  lab_cleanup
}
trap cleanup EXIT

step "1/7 port check: the sandbox must accept a TCP connection"
if ! lab_tcp "$NCV_SSH_HOST" "$NCV_SSH_PORT"; then
  lab_not_reachable "result: nothing was reached at that address and port, and no login was sent. Compare both with the sandbox's Instructions, close the lab's VPN if it is open, and try another network, since some block this port"
fi
rm -f output/lab/known_hosts
step "2/7 read the device once and keep each raw answer, masked, in $raw (raw_learn.py)"
"$py" "$here/raw_learn.py" "$testbed" "$raw" interface,routing,ospf,bgp 2>&1 | tee -a "$log"
rc=${PIPESTATUS[0]}
features=$(sed -n 's/^features: //p' "$log" | tail -n 1)
if [ "$rc" -ne 0 ] || [ -z "$features" ]; then
  step "stopping before any capture: the lines above say what this device did not give. What it answered is in $raw, when there is one, and what its login showed is in the folder named below"
  exit 1
fi
step "3/7 capture first, with $features"
snap first || { step "the first capture failed; read the lines above, and $raw for what the device answered"; exit 1; }
step "4/7 write $intent, stay as this capture is, and the no-change check (must exit 0)"
"$py" "$here/intent_from_snapshot.py" "$run/first" "$intent" "always-on-$os" 2>&1 | tee -a "$log"
[ "${PIPESTATUS[0]}" -eq 0 ] || { step "no intent could be written from the first capture"; exit 1; }
compare first first baseline; rc=$?
expect_exit baseline 0 "$rc"
[ "$rc" -eq 0 ] || { step "the capture does not meet the intent written from it: that is a fault in these scripts, not in the device"; exit 1; }
step "5/7 wait $gap s"
sleep "$gap"
step "6/7 capture second"
snap second || { step "the second capture failed; the first one is in $run/first"; exit 1; }
step "7/7 first against second: recorded, not judged, since other people use this device"
compare first second repeat
echo "repeat exit=$? (0: no rule broke; 1: something that was up or present is not)" | tee -a "$log"
lab_report_notes "$out-repeat"
"$py" "$here/compare_captures.py" "$run/first" "$run/second" 2>&1 | tee -a "$log"
echo "same-data exit=${PIPESTATUS[0]} (0: the same data; 1: the lines above differ)" | tee -a "$log"
step "nothing here is ready to publish: the captures are not masked, and a shared device's configuration can name other people"
lab_finish
