#!/usr/bin/env bash
# The Nokia SR Linux run in one command: two routers in containers on this PC, joined by one link.
# It needs Docker, 5500 MB of free memory there, and no sandbox, VPN, account, or license.
#
# containerlab, itself run from its container image, starts srl1 (AS 65001) and srl2 (AS 65002)
# with OSPF on the link and eBGP across it (srl.clab.yml, srl1.cli, srl2.cli). The script waits
# until each router has the other's routes, takes the pre capture, and checks it against
# intent-srlinux.yaml. Then the change: it disables port ethernet-1/1 on srl1 with SR Linux's own
# CLI, outside ncv, which only reads. It waits until both routers lost both sessions, takes the
# post capture, compares, enables the port again, waits, and takes the restored capture. At the
# end, however it ends, it destroys the two routers. The predicted findings and notes of the change
# comparison, and the two status reasons word for word, are in expect-srlinux.txt. The first recorded run,
# on 2026-12-23, gave exactly those: fixtures/srlinux-2026-12-23.
#
# Around each capture it logs when each router last changed its configuration, as the router says
# it, so the log shows whether a capture changed one.
#
# Set NCV_SRL_USER and NCV_SRL_PASS to the image's login first; README.md, beside this file, says
# how. Captures go to captures/srlinux-<stamp>/, reports and the log to output/lab/. Exit 0 when
# every comparison exits as predicted and the change comparison gives exactly the predicted
# findings, reasons, and notes, 3 when the run went to the end but one did not, 1 when it stopped
# early, and 2 when it could not start; then nothing was started. Run it from WSL or Linux.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. "$here/../_lib.sh"
lab_takes_no_arguments "$@"
lab=$here
here=$(cd "$lab/.." && pwd)   # the helpers of _lib.sh look for check_findings.py here
cd "$here/../.." || exit 2

CLAB=ghcr.io/srl-labs/clab:0.83.0@sha256:402d4b75a5217aa3fde1d944f2b14745c83b151556cc41589517885760ead01d
NEEDED_MB=5500
features=ospf,bgp,routing,interface
intent=scripts/lab/srlinux/intent-srlinux.yaml
expect=scripts/lab/srlinux/expect-srlinux.txt
py="${NCV_PYTHON:-.venv/bin/python}"

# What lab_init checks for the sandbox runs has no meaning here, so this run has its own checks.
# Nothing is started, created, or removed until all of them pass.
refuse() { echo "$*" >&2; exit 2; }
for name in NCV_SRL_USER NCV_SRL_PASS; do
  [ -n "${!name:+x}" ] || refuse "$name is not set. scripts/lab/srlinux/README.md says how to set the login."
done
"$py" -c "import ncv.srlinux" 2>/dev/null ||
  refuse "$py cannot import ncv.srlinux. Run python3 -m pip install -e . in this checkout, or set NCV_PYTHON and PYTHONPATH=\$PWD/src."
"$py" "$here/check_inputs.py" "$intent" "$expect" || exit 2
docker info >/dev/null 2>&1 || refuse "Docker does not answer. Start it first."
left=$(docker ps -a --filter name=^ncv-srl- --format '{{.Names}}'; docker network ls --filter name=^ncv-srl- --format '{{.Name}}')
[ -z "$left" ] && [ ! -e "$lab/clab-ncv-srl" ] ||
  refuse "An earlier SR Linux lab is still there: containers or networks (${left//$'\n'/, }), or scripts/lab/srlinux/clab-ncv-srl. scripts/lab/srlinux/README.md says how to destroy it."
free_mb=$(docker run --rm --name ncv-srl-memory --network none --entrypoint cat "$CLAB" /proc/meminfo |
  awk '/^MemAvailable:/ { print int($2 / 1024) }')
[ "${free_mb:-0}" -ge "$NEEDED_MB" ] ||
  refuse "Docker has ${free_mb:-an unknown number of} MB of memory free, and the two routers need $NEEDED_MB."

stamp="${NCV_STAMP:-$(date +%Y%m%d-%H%M)}"
run="captures/srlinux-$stamp"
out="output/lab/srlinux-$stamp"
log="$out.log"
unexpected=0
capturing=0
mkdir -p "$run" output/lab

# containerlab joins the routers with a link in the host's network, so its container gets the
# Docker socket and the host's network and processes: full control of the machine Docker runs on.
clab() {
  docker run --rm --name ncv-srl-clab --privileged --network host --pid host \
    -v /var/run/docker.sock:/var/run/docker.sock -v "$lab:$lab" -w "$lab" \
    "$CLAB" containerlab "$@" -t srl.clab.yml 2>&1 | tee -a "$log"
  return "${PIPESTATUS[0]}"
}
cleanup() {
  trap '' INT TERM   # a second Ctrl-C must not skip the lines below
  step "destroy the lab"
  clab destroy --cleanup ||
    step "could not destroy the lab: its containers and network may still be there; scripts/lab/srlinux/README.md says how to destroy it"
  lab_cleanup
}

# The waits ask the routers themselves, in SR Linux's own CLI, so ncv is not used to judge ncv.
# A path that matches nothing prints nothing.
says() { docker exec "ncv-srl-$1" sr_cli "info flat from state $2" 2>/dev/null; }
OSPF="/network-instance default protocols ospf instance main area 0.0.0.0 interface ethernet-1/1.0 neighbor"
BGP="/network-instance default protocols bgp neighbor"
ROUTE="/network-instance default route-table ipv4-unicast route"
# <node> <the peer's router id> <the peer's address>: the peer is FULL and its loopback is in the
# table from OSPF, and one route learned over BGP is in use.
has_peer() {
  [[ $(says "$1" "$OSPF $2 adjacency-state") == *" adjacency-state full"* ]] &&
    [[ $(says "$1" "$ROUTE $2/32 id * route-type ospfv2 route-owner * origin-network-instance * active") == *" active true"* ]] &&
    [[ $(says "$1" "$BGP $3 afi-safi ipv4-unicast active-routes") == *" active-routes 1"* ]]
}
# The BGP peer stays listed when its session is down, so its line also shows the router answered.
lost_peer() {
  local session
  session=$(says "$1" "$BGP $3 session-state")
  [ -z "$(says "$1" "$OSPF $2 adjacency-state")" ] &&
    [[ $session == *" session-state "* && $session != *" session-state established"* ]]
}
is_up() { has_peer srl1 2.2.2.2 10.1.12.2 && has_peer srl2 1.1.1.1 10.1.12.1; }
is_down() { lost_peer srl1 2.2.2.2 10.1.12.2 && lost_peer srl2 1.1.1.1 10.1.12.1; }
wait_until() {
  local what=$1 limit=$((SECONDS + $2))
  until "$what"; do
    [ "$SECONDS" -lt "$limit" ] || return 1
    sleep 2
  done
}
port() {
  docker exec ncv-srl-srl1 sr_cli -e -c "set / interface ethernet-1/1 admin-state $1" 2>&1 | tee -a "$log"
  return "${PIPESTATUS[0]}"
}

# The time of the router's last commit, without the words the CLI prints after it.
last_change() { says "$1" "/system configuration last-change" | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z'; }
snap() {
  local rc node before after before1 before2
  before1=$(last_change srl1) before2=$(last_change srl2)
  "$py" -m ncv snapshot --srlinux scripts/lab/srlinux/devices.yaml --output "$run/$1" \
    --features "$features" --i-am-in-a-lab 2>&1 | tee -a "$log"
  rc=${PIPESTATUS[0]}
  for node in srl1 srl2; do
    after=$(last_change "$node")
    [ "$node" = srl1 ] && before=$before1 || before=$before2
    echo "$node last changed its configuration at ${before:-(no answer)} before the $1 capture, ${after:-(no answer)} after it" | tee -a "$log"
    [ "$before" = "$after" ] || step "$node's last configuration change is not the same before and after the $1 capture"
  done
  return "$rc"
}

trap cleanup EXIT
trap 'exit 1' INT TERM

step "1/8 start srl1 and srl2 ($free_mb MB of memory free)"
clab deploy || { step "the lab did not start"; exit 1; }
step "2/8 wait until each router is FULL with the other and uses its OSPF and BGP routes"
wait_until is_up 240 || { step "the routers never had each other's routes, stopping before any capture"; exit 1; }
step "3/8 pre capture and no-change check (must exit 0)"
snap pre || { step "pre capture failed, nothing was changed"; exit 1; }
compare pre pre baseline; rc=$?
expect_exit baseline 0 "$rc"
[ "$rc" -eq 0 ] || { step "no-change check exited $rc, stopping before any change"; exit 1; }
step "4/8 change: disable port ethernet-1/1 on srl1 (SR Linux's CLI, outside ncv)"
port disable || { step "change failed"; exit 1; }
step "5/8 wait until both routers lost the OSPF neighbor and the BGP session"
wait_until is_down 60 || step "a router still shows a neighbor or a session, capturing anyway"
step "6/8 post capture and compare (expect exit 1)"
snap post || { step "post capture failed"; exit 1; }
compare pre post change; expect_exit change 1 "$?"
expect_findings change "$out-change" "$expect"
step "7/8 undo: enable the port again, and wait for the same as in step 2"
port enable || { step "undo failed"; exit 1; }
wait_until is_up 240 || step "the routers do not have each other's routes yet, capturing anyway"
step "8/8 restored capture and compare (expect exit 0)"
snap restored || { step "restored capture failed"; exit 1; }
compare pre restored restored; expect_exit restored 0 "$?"
lab_finish
