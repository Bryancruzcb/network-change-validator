#!/usr/bin/env bash
# What the lab run scripts share. Sourced, not run: a new run script starts with
#
#   here=$(cd "$(dirname "$0")" && pwd)
#   . "$here/_lib.sh"
#   lab_init <run-name>
#   features=bgp,routing,interface
#   intent=scripts/lab/intent-<run>.yaml
#
# and ends with lab_finish. Once a run is recorded, its intent and its prediction are kept next
# to its evidence in fixtures/lab-<day>, as made, and the prediction for its next run stays here
# in scripts/lab. The OSPF dead-timer, iBGP, and BGP VRF runs read their recorded intent, as in
# intent=fixtures/lab-2026-11-21/intent-ibgp.yaml. The second-platform run reads its next run's
# intent from here too, because that intent names a status rule the recorded ones do not. The
# four runs recorded before this file existed (run-lab.sh, run-ospf.sh, run-bgp.sh,
# run-bgp-holdtimer.sh) keep their own copy of these lines: they reproduce recorded runs.
# srlinux/run-srlinux.sh sources this file too but never calls lab_init, since its lab is on this
# PC: it sets the same variables itself and has its own checks, snap, and exit trap. Neither does
# run-always-on.sh, whose device is one of Cisco's shared sandboxes and needs no VPN and no CML login.
#
# lab_init <run-name>
#   cd to the repository root, refuse with exit 2 unless the sandbox VPN (tun0) is up and the
#   testbed file exists (naming the example to copy), then ask for each login that is unset or
#   empty: NCV_CML_USER (default developer), NCV_CML_PASS, and NCV_LAB_PASS, plus NCV_SSH_USER
#   (default cisco) and NCV_SSH_PASS when the testbed mentions NCV_SSH_PASS. So run-session.sh
#   can ask once and run several runs. Sets py (NCV_PYTHON or .venv/bin/python), testbed
#   (NCV_TESTBED or testbeds/lab.yaml, exported so labctl.py uses the same file), stamp
#   (NCV_STAMP, or the time to the minute), run=captures/<run-name>-<stamp>,
#   out=output/lab/<run-name>-<stamp>, log=$out.log, unexpected=0, and capturing=0, creates the
#   directories, and installs `trap lab_cleanup EXIT`.
#   These variables are globals on purpose: the helpers below read them, so lab_init assigns
#   them plainly and must never declare them `local`.
# lab_ask <variable> <prompt> [default]
#   Asks for one login until it is non-empty, unless it already is, and exports it. With a
#   default (the user names) the answer shows and an empty one takes the default; without one
#   (the passwords) nothing is echoed. It reads straight into the variable and tests it with
#   ${!name:+x}, so `bash -x` never prints a value. Closed input with nothing typed is exit 2,
#   not an endless prompt.
# lab_vpn_up                           refuse with exit 2 unless the sandbox VPN (tun0) is up
# lab_logins                           lab_ask for NCV_CML_USER, NCV_CML_PASS, and NCV_LAB_PASS
# lab_ssh_login                        lab_ask for NCV_SSH_USER (default cisco) and NCV_SSH_PASS
# lab_tcp <host> <port>
#   A TCP connect test with a 3 s timeout. Logs "<host> port <port>: " and one of four outcomes:
#   "open" (returns 0); "refused" (returns 1), only when bash's connect error says Connection
#   refused, so something at that address, the host or a filter in front of it, sent a reset;
#   "unreachable (<bash's reason>)" (returns 1), for any other connect error, for example
#   Network is unreachable or No route to host, where this machine or a router on the way said
#   there is no path; and "no answer in 3 s" (returns 124), where nothing came back at all, so
#   the packets were dropped on the way or never routed. Which of these it is was the question
#   the 2026-09-12 attempt to reach the management addresses left open. The probe answered it on
#   2026-11-21: every test of ports 22 and 23 gave "no answer in 3 s". On 2026-12-19, in a new
#   reservation, port 22 gave "refused" and port 23 "open", the first time lab_tcp gave either
#   on the sandbox. On 2026-12-20 and 2026-12-22 both ports gave the same there. On 2026-12-22 port 22
#   of R3's management address was "open", the first port 22 to be.
# step <text>                          a timestamped line on the terminal and in the log
# ctl <args>                           labctl.py, logged, returning its exit code
# cap <args>                           cml_capture.py, logged, returning its exit code
# cml <args>                           cml_lab.py, logged, returning its exit code
# snap <name>                          ncv snapshot of $features into $run/<name>, logged
# compare <before> <after> <label>     ncv diff of two captures against $intent, report in $out-<label>
#   The calling script sets features and intent before it calls snap or compare; both refuse
#   to start without them.
# lab_reset
#   labctl.py reset; when it fails, says the lab may still hold an earlier run's configuration
#   and exits 1, before any setup meets what the earlier run left. Its hint names
#   `run-session.sh reset`, which asks for the logins; labctl.py alone does not.
# cap_start <filter>
#   Starts a packet capture of the R1-R2 link with that filter and sets capturing=1. NCV_PCAP=0
#   skips it; when it cannot start, the run goes on without one.
# cap_stop
#   When a capture is running: saves it as $run/link.pcap, sets capturing=0, and prints
#   link_pcap.py's reading of it to $out-pcap.txt and the log. When link_pcap.py exits with
#   anything but 0, as it does with 2 for a capture it refuses, it then logs a step that says
#   there is no packet timeline, with the tool's exit and that file, and the run goes on.
# lab_cleanup
#   The EXIT trap: stops a capture that is still running, so a run that stops early never
#   leaves one running on the link for the next run to trip over. Then, last, because cap_stop
#   logs too, lab_warn_if_log_holds_a_password. So every exit after lab_init scans the log once,
#   that of a run that stops early included. A trap that ends normally leaves the exit status
#   as it was.
# lab_warn_if_log_holds_a_password
#   When the value of NCV_CML_PASS, NCV_LAB_PASS, NCV_SSH_PASS, or NCV_SRL_PASS is in the
#   log, logs a step
#   that says so and not to publish the log, without printing the value; otherwise says
#   nothing. The scan looks for the exact value anywhere in the log, so a short or common
#   password also matches ordinary text, and the step says that too. run-session.sh calls it
#   too, last in an exit trap of its own.
# expect_exit <label> <wanted> <got>
#   Logs "<label> exit=<got>"; when it is not the predicted exit, logs that too and sets
#   unexpected=1. Call it after each comparison: baseline 0, change 1, restored 0.
# expect_findings <label> <report dir> <expected file>
#   Runs check_findings.py on <report dir>/report.json and the expected file, logs what it
#   prints, and sets unexpected=1 unless the findings are exactly the predicted ones, with the
#   reason each WHY line of the file gives, and, when the file holds NOTE lines, the notes are too.
#   An exit code alone cannot say that: a change comparison exits 1 whatever it found. Then it calls
#   lab_report_notes on the same report.
# lab_report_notes <report dir>
#   Prints the "Not checked by this intent" section of <report dir>/report.md to the terminal
#   and the log, unchanged and without its blank lines: from its heading to the line before the
#   report's footer (_ncv <version>, report format <n>._). It holds counts, device and interface
#   names, and interface statuses, never a config line. Each name and status keeps the backticks
#   of its Markdown code span. A report.md that is missing or has no such section gives one line
#   saying so.
#   It never sets unexpected: check_findings.py judges the notes a file predicts, from report.json.
# lab_finish
#   Logs where the captures and reports are. Then exits 0 when every expect_exit and
#   expect_findings passed, and 3 when one did not, so run-session.sh can tell a run whose exits,
#   findings, and predicted reasons and notes came out as predicted from one that finished but did
#   not. Exit 1 stays "stopped early" and exit 2 "could not start", as in the existing scripts. The
#   exit trap then scans the log.
# lab_takes_no_arguments "$@"
#   For a run script that takes no arguments, called right after this file is sourced: -h or
#   --help prints the script's header (lab_print_header) and exits 0; any other argument prints
#   a one-line usage to stderr and exits 2; no argument returns. So `-h` never starts a run.
# lab_print_header
#   Prints the calling script's header comment: the lines after the shebang up to the first
#   line that is not a comment, without the leading "# ". Every script answers -h with it. It
#   reads the script through $here, which every script sets before it sources this file,
#   because $0 may be a relative path and run-session.sh has changed directory by then.
# lab_testbed_os <file> <device>
#   Prints the pyATS os the testbed file gives that device, or nothing.
# lab_r3_testbed_fits <platform> <os>
#   True when the R3 testbed (NCV_TESTBED, default testbeds/lab-r3.yaml) exists and gives R3
#   that os; otherwise says which of the two is wrong on stderr and returns 1.
#   run-second-platform.sh and run-session.sh both call it before any login is asked for.
# lab_inputs_fit <run> <intent> <expect file>
#   True when both files exist, read from the repository root, and can be read, and the expect
#   file's OSPF lines are paths the intent's rules give: check_inputs.py loads the intent with
#   ncv's loader and reads the expect file with check_findings.py's reader. Otherwise it returns
#   1: a missing file is named on stderr, with the run that needs it, and nothing is read, and a
#   file that cannot be read or does not match gets check_inputs.py's line, which names the file and
#   the reason and quotes nothing from it. When check_inputs.py cannot run at all, one line says so.
# lab_second_platform_files <platform>
#   lab_inputs_fit on scripts/lab/intent-second-platform-<platform>.yaml and
#   scripts/lab/expect-second-platform-<platform>.txt. The run first reads them after R3 has booted,
#   so run-second-platform.sh and run-session.sh both call it after lab_r3_testbed_fits, before any
#   login is asked for.
# lab_link_stop_fits
#   True when run-link-stop.sh has what it needs: an R3 testbed for a Catalyst 8000V, whose
#   interface the expect file names, and its intent and expect file, as lab_inputs_fit reads them.
#   run-link-stop.sh and run-session.sh both call it before any login is asked for: a run that finds
#   this out later exits 2 in the middle of a session and stops it.
# lab_not_reachable <text>
#   Logs the text and exits 4: a run whose devices cannot be reached on the path it tests
#   (run-ssh-path.sh when the management addresses refuse or ignore port 22, run-r3-ssh.sh when
#   R3's does, and run-always-on.sh when the sandbox's does). That is a result about the lab, recorded before anything is captured or changed,
#   not a run that stopped early, so a session table must not report it as exit 1 would be.

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  echo "scripts/lab/_lib.sh is sourced by the run scripts; it does nothing on its own." >&2
  exit 2
fi
set -uo pipefail

lab_ask() {
  local name=$1 prompt=$2 default=${3:-}
  while [ -z "${!name:+x}" ]; do
    if [ -n "$default" ]; then
      if ! read -rp "$prompt [$default]: " "$name" && [ -z "${!name:+x}" ]; then
        echo >&2; echo "no answer for $name: the input closed" >&2; exit 2
      fi
      [ -n "${!name:+x}" ] || printf -v "$name" '%s' "$default"
    else
      if ! read -rsp "$prompt: " "$name" && [ -z "${!name:+x}" ]; then
        echo >&2; echo "no answer for $name: the input closed" >&2; exit 2
      fi
      echo >&2
    fi
  done
  export "$name"
}

lab_vpn_up() {
  ip -brief addr show tun0 >/dev/null 2>&1 || { echo "The sandbox VPN is not connected. Start openconnect first."; exit 2; }
}

lab_logins() {
  lab_ask NCV_CML_USER "CML username" developer
  lab_ask NCV_CML_PASS "CML password (the developer one)"
  lab_ask NCV_LAB_PASS "Router enable password (the cisco one)"
}

lab_ssh_login() {
  lab_ask NCV_SSH_USER "Router SSH username" cisco
  lab_ask NCV_SSH_PASS "Router SSH password"
}

lab_init() {
  local name=${1:?lab_init needs a run name}
  here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
  cd "$here/../.." || exit 2
  lab_vpn_up
  testbed="${NCV_TESTBED:-testbeds/lab.yaml}"
  if [ ! -f "$testbed" ]; then
    if [ "$testbed" = testbeds/lab.yaml ]; then
      echo "testbeds/lab.yaml is missing: copy testbeds/cml-console.yaml.example to it and adjust it if the lab differs." >&2
    else
      echo "$testbed, which NCV_TESTBED names, is missing." >&2
    fi
    exit 2
  fi
  export NCV_TESTBED="$testbed"
  lab_logins
  if grep -q NCV_SSH_PASS "$testbed"; then lab_ssh_login; fi

  py="${NCV_PYTHON:-.venv/bin/python}"
  stamp="${NCV_STAMP:-$(date +%Y%m%d-%H%M)}"
  run="captures/$name-$stamp"
  out="output/lab/$name-$stamp"
  log="$out.log"
  unexpected=0
  capturing=0
  mkdir -p "$run" output/lab
  trap lab_cleanup EXIT
}

step() { echo "== $(date +%T) $*" | tee -a "$log"; }
ctl() { "$py" "$here/labctl.py" "$@" 2>&1 | tee -a "$log"; return "${PIPESTATUS[0]}"; }
cap() { "$py" "$here/cml_capture.py" "$@" 2>&1 | tee -a "$log"; return "${PIPESTATUS[0]}"; }
cml() { "$py" "$here/cml_lab.py" "$@" 2>&1 | tee -a "$log"; return "${PIPESTATUS[0]}"; }
snap() {
  : "${features:?set features before snap}" "${intent:?set intent before compare}"
  "$py" -m ncv snapshot --testbed "$testbed" --output "$run/$1" \
    --features "$features" --i-am-in-a-lab 2>&1 | tee -a "$log"
  return "${PIPESTATUS[0]}"
}
compare() {
  : "${features:?set features before snap}" "${intent:?set intent before compare}"
  "$py" -m ncv diff "$run/$1" "$run/$2" --intent "$intent" --report "$out-$3" 2>&1 | tee -a "$log"
  return "${PIPESTATUS[0]}"
}

lab_tcp() {
  local host=$1 port=$2 rc outcome err
  err=$(timeout 3 bash -c "</dev/tcp/$host/$port" 2>&1)
  rc=$?
  case $rc in
    0) outcome=open ;;
    124) outcome="no answer in 3 s" ;;
    *)
      rc=1
      case $err in
        *"Connection refused"*) outcome=refused ;;
        *) outcome="unreachable (${err##*: })" ;;  # bash's reason ends its last line
      esac
      ;;
  esac
  echo "$host port $port: $outcome" | tee -a "$log"
  return "$rc"
}

lab_print_header() {
  awk 'NR == 1 { next } !/^#/ { exit } { sub(/^# ?/, ""); print }' "$here/${0##*/}"
}

lab_takes_no_arguments() {
  [ $# -gt 0 ] || return 0
  case $1 in
    -h | --help) lab_print_header; exit 0 ;;
  esac
  echo "usage: $(basename "$0") takes no arguments; -h prints what it does" >&2
  exit 2
}

lab_testbed_os() {
  awk -v device="  $2:" '
    substr($0, 1, length(device)) == device { found = 1; next }
    found && /^  [^ ]/ { exit }
    found && /^    os:/ { print $2; exit }
  ' "$1"
}

lab_r3_testbed_fits() {
  local platform=$1 os=$2 r3_testbed=${NCV_TESTBED:-testbeds/lab-r3.yaml} testbed_os
  if [ ! -f "$r3_testbed" ]; then
    echo "$r3_testbed is missing: copy testbeds/cml-console-r3.yaml.example to it, with R3's entry for $platform." >&2
    return 1
  fi
  testbed_os=$(lab_testbed_os "$r3_testbed" R3)
  if [ "$testbed_os" != "$os" ]; then
    echo "$r3_testbed gives R3 os ${testbed_os:-none}, but $platform needs os $os: use R3's entry for it from testbeds/cml-console-r3.yaml.example." >&2
    return 1
  fi
}

lab_inputs_fit() {
  local name=$1 intent_file=$2 expect_file=$3 file missing=0
  for file in "$intent_file" "$expect_file"; do
    [ -f "$file" ] || { echo "$file is missing, and the $name run needs it; nothing was changed." >&2; missing=1; }
  done
  [ "$missing" -eq 0 ] || return 1
  "${py:-${NCV_PYTHON:-.venv/bin/python}}" "$here/check_inputs.py" "$intent_file" "$expect_file"
  case $? in
    0) return 0 ;;
    2) return 1 ;;
    *) echo "could not run scripts/lab/check_inputs.py; is the .venv set up?" >&2; return 1 ;;
  esac
}

lab_second_platform_files() {
  lab_inputs_fit "$1" "scripts/lab/intent-second-platform-$1.yaml" "scripts/lab/expect-second-platform-$1.txt"
}

lab_link_stop_fits() {
  lab_r3_testbed_fits cat8000v iosxe &&
    lab_inputs_fit link-stop scripts/lab/intent-second-platform-cat8000v.yaml scripts/lab/expect-link-stop.txt
}

lab_not_reachable() {
  step "$*"
  exit 4
}

lab_reset() {
  ctl reset && return 0
  step "reset failed: the lab may still hold an earlier run's configuration; read the lines above, then run bash scripts/lab/run-session.sh reset"
  exit 1
}

cap_start() {
  local filter=${1:?cap_start needs a capture filter}
  [ "${NCV_PCAP:-1}" != 0 ] || return 0
  step "packet capture: start capturing $filter on the R1-R2 link through the CML API"
  if cap start --filter "$filter"; then
    capturing=1
  else
    step "no packet capture; the run goes on without one"
  fi
}

cap_stop() {
  local rc
  [ "$capturing" -eq 1 ] || return 0
  capturing=0
  step "packet capture: stop and save $run/link.pcap"
  cap stop "$run/link.pcap" || step "could not save the packet capture"
  if [ -f "$run/link.pcap" ]; then
    step "packet timeline of $run/link.pcap"
    "$py" "$here/link_pcap.py" "$run/link.pcap" 2>&1 | tee "$out-pcap.txt" | tee -a "$log"
    rc=${PIPESTATUS[0]}
    [ "$rc" -eq 0 ] || step "no packet timeline: link_pcap.py exited $rc, and $out-pcap.txt holds what it printed instead"
  fi
}

lab_cleanup() {
  if [ "${capturing:-0}" -eq 1 ]; then
    step "the run stopped with a packet capture running; stopping it"
    cap_stop
  fi
  lab_warn_if_log_holds_a_password
}

expect_exit() {
  local label=$1 wanted=$2 got=$3
  echo "$label exit=$got" | tee -a "$log"
  if [ "$got" != "$wanted" ]; then
    echo "$label: expected exit $wanted" | tee -a "$log"
    unexpected=1
  fi
}

expect_findings() {
  local label=$1 report=$2 expected=$3 rc
  "$py" "$here/check_findings.py" "$report/report.json" "$expected" 2>&1 | tee -a "$log"
  rc=${PIPESTATUS[0]}
  if [ "$rc" -ne 0 ]; then
    echo "$label: findings, reasons, or notes are not the ones $expected predicts" | tee -a "$log"
    unexpected=1
  fi
  lab_report_notes "$report"
}

# Every line of the section starts with "Not", "- ", or spaces, so none can pass for a "== "
# step line, and report.py turns control characters in a name into spaces, so a name cannot add
# a line of its own. The section's own wording, cap, and code spans are kept as written, so the
# log shows the backticks around each name and status.
lab_report_notes() {
  local md=$1/report.md
  if [ ! -f "$md" ]; then
    echo "no \"Not checked by this intent\" notes: $md is missing" | tee -a "$log"
  elif ! grep -q '^Not checked by this intent' "$md"; then
    echo "no \"Not checked by this intent\" notes: $md has no such section" | tee -a "$log"
  else
    awk '/^Not checked by this intent/ { on = 1 } /^_ncv .*report format/ { on = 0 } on && NF' "$md" | tee -a "$log"
  fi
  return 0
}

# True when the value of a non-empty password variable appears in the log. Shell builtins
# only, so no external command carries a password in its arguments, and with tracing off, so
# `bash -x` does not print the value either.
lab_log_holds_a_password() {
  local - name text
  set +x
  [ -f "$log" ] || return 1
  text=$(<"$log")
  for name in NCV_CML_PASS NCV_LAB_PASS NCV_SSH_PASS NCV_SRL_PASS; do
    [ -n "${!name:+x}" ] || continue
    case $text in *"${!name}"*) return 0 ;; esac
  done
  return 1
}

lab_warn_if_log_holds_a_password() {
  if lab_log_holds_a_password; then
    step "a password value appears in $log; do not publish it (a short or common password also matches ordinary text)"
  fi
}

lab_finish() {
  step "done: captures in $run, reports and log in output/lab/"
  if [ "$unexpected" -ne 0 ]; then
    step "the run finished, but a comparison did not give the predicted exit, findings, reasons, or notes"
    exit 3
  fi
  exit 0
}
