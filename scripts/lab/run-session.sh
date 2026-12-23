#!/usr/bin/env bash
# A whole lab session with one login: the newer runs in order, asking for the logins once.
#
# Usage: run-session.sh [name ...]
#
# On 2026-11-20 every script asked for the three logins again, and a password pasted into a
# hidden prompt in an embedded terminal did not arrive, so each run cost several attempts. This
# script checks the VPN, asks once for NCV_CML_USER, NCV_CML_PASS, and NCV_LAB_PASS (again until
# each is not empty), plus NCV_SSH_USER and NCV_SSH_PASS when ssh-path is named, checks the CML
# login once with `cml_lab.py check-login`, checks the enable password once with
# `labctl.py enable-check`, and runs each named run's script with bash. The scripts' own lab_init
# then finds the logins set and does not ask again.
#
# The enable check asks R1 and R2 for the enable password with `disable` and then `enable`, one
# exec command more than a connect sends, and no configuration. A connect alone seldom asks:
# Unicon leaves a console in enable mode, so in the session that worked on 2026-12-19, 21 of 23
# connects found `#` and only one was asked. Earlier that day a wrong enable password stopped
# three starts at the probe; with no probe first, each run could fail in turn at its own
# labctl.py reset. The check runs before probe too, through NCV_TESTBED when it is set, else
# testbeds/lab-r3.yaml when the first name that reaches a router is second-platform:<platform>
# or link-stop, else testbeds/lab.yaml. It is skipped when every name is remove-r3, and, with a
# step that says so, when that file is missing. Run by hand on Unicon's mock devices, the check took 25 to
# 29 s, most of it Unicon's 10 s wait after each disconnect, and a mock device that refused was
# left in user mode at its password prompt. It first ran against the lab on 2026-12-20: it
# printed that the enable password was accepted, once for R1 and once for R2. It first met a
# refusal on real routers on 2026-12-21, when the routers refused the enable password in three
# starts: each time it printed the refusal line for R1 and R2, and nothing ran. About 46 to 48 s
# after a refusal each console was back at its plain user prompt, not at a password prompt.
# A start sooner than that may find the prompt still open. On 2026-12-22 R2's was, 0 and 20 s after
# a refusal: that connect failed, the next one was accepted, and a line of its own says to start
# again (scripts/lab/README.md has the details).
#
# Every name is checked before any prompt. For second-platform:<platform> that is the platform,
# the testbed file it needs (R3's os included), and the platform's intent and expect file in
# scripts/lab, which must exist and which check_inputs.py must be able to read, with the expect
# file's OSPF lines at paths the intent's rules give; for link-stop, the same testbed for a
# Catalyst 8000V and its own expect file; for ssh-path, testbeds/lab-ssh.yaml. The logins last
# only while this script runs, so the follow-up commands that need them are names here too: reset
# and remove-r3. So is enable-retry.
# -h prints this header.
#
# Names, run in the order given:
#   probe                       probe.sh: read-only; run it first on a new reservation
#   ospf-deadtimer              run-ospf-deadtimer.sh
#   ibgp                        run-ibgp.sh
#   bgp-vrf                     run-bgp-vrf.sh
#   admin-state                 run-admin-state.sh: it has not run in a lab, so it is in no default
#   ssh-path                    run-ssh-path.sh: only once the probe says port 22 answers
#   second-platform:<platform>  run-second-platform.sh <platform>: only once the probe says R1
#                               Ethernet0/3 is free and the platform has an image
#   r3-ssh                      run-r3-ssh.sh: right after second-platform:cat8000v, whose R3 it
#                               captures over SSH. It has not run in a lab
#   link-stop                   run-link-stop.sh: after second-platform:cat8000v too, before any
#                               reset or remove-r3. Optional. It has not run in a lab
#   reset                       labctl.py reset on R1 and R2; R3 stays (remove-r3 takes it out)
#   remove-r3                   cml_lab.py remove-r3: R3 and its link out of the lab; between two
#                               second-platform runs, since add-r3 refuses an R3 of another platform
#   enable-retry                labctl.py enable-retry: gives R2 made-up enable passwords on purpose,
#                               three times, and times when the right one is taken again. About 2
#                               minutes. No default and no run calls it; name it last. It ran on
#                               R2 on 2026-12-22
# With no names it runs `probe ospf-deadtimer ibgp bgp-vrf reset`: the runs that need nothing
# beyond the three logins the earlier runs used. ssh-path and second-platform are named on
# purpose, because each needs something the probe has to confirm first.
#
# A run that fails does not stop the session: every run script but run-r3-ssh.sh and
# run-link-stop.sh starts with labctl.py reset, so the next one starts clean. Those two use what
# second-platform left, reset nothing, and say so when there is nothing to use. Two things do stop
# it, because every later run would fail the same way: a run that could not start (exit 2: the VPN
# dropped, a testbed file or a login is missing) and a probe that failed (the CML login, a console
# connection, or the enable password). It then prints the names still to run as a ready command;
# Ctrl-C prints the table so far and the same command.
#
# Each run gets its own NCV_STAMP (<session stamp>-<n>), so its log is
# output/lab/<run>-<session stamp>-<n>.log. At the end a table goes to the screen and to
# output/lab/session-<stamp>.log: each name, its exit status and what it means, where it
# stopped when it stopped early (the last step before what a run's exit trap adds: a capture
# cleanup, a link started again, and a password warning), and where its log is; reset, remove-r3,
# and enable-retry write into the session log.
#
# On every way out after the login prompts, a failed check and Ctrl-C included, an exit trap runs
# keep_transcripts.py. It keeps masked extracts of the console transcripts Unicon wrote during
# this session in output/lab/session-<stamp>-unicon and says in one line how many it kept and
# left out; when a login value is still in one, it keeps none. The transcripts themselves stay in
# /tmp, where Unicon puts them (NCV_TRANSCRIPTS names another folder, for the tests). Then the
# trap scans the session log for the passwords.
#
# The passwords never reach a log line, and this script never traces itself. It exits 0 only when
# every named run exited 0, 3 when it ran every name but one did not exit 0, 1 when it stopped
# before the last name, 2 when it could not start, and 130 on Ctrl-C. Run it from the WSL clone
# with the sandbox VPN up.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. "$here/_lib.sh"

usage() {
  cat >&2 <<'EOF'
usage: run-session.sh [name ...]
names: probe, ospf-deadtimer, ibgp, bgp-vrf, admin-state, ssh-path,
  second-platform:<platform>, r3-ssh, link-stop, reset, remove-r3, enable-retry
  with no names: probe ospf-deadtimer ibgp bgp-vrf reset
  ssh-path needs the probe to say the management addresses answer on port 22, and
  testbeds/lab-ssh.yaml; second-platform:<platform> (nxosv9000, cat8000v, or iosv) needs the
  probe to say R1 Ethernet0/3 is free and the platform has an image, and testbeds/lab-r3.yaml
  with R3's entry for that platform.
  r3-ssh and link-stop go right after second-platform:cat8000v and use the R3 it leaves.
  reset does not remove R3: remove-r3 does. enable-retry has R2 refuse a login on purpose, to
  time a retry: name it last. -h prints what this script does.
EOF
}

# The one place a session name meets its script: "<script> [argument]". A run script's log is
# output/lab/<name without the platform>-<stamp>.log, because that is the name it gives lab_init.
session_script() {
  case $1 in
    probe) echo "probe.sh" ;;
    ospf-deadtimer) echo "run-ospf-deadtimer.sh" ;;
    ibgp) echo "run-ibgp.sh" ;;
    bgp-vrf) echo "run-bgp-vrf.sh" ;;
    admin-state) echo "run-admin-state.sh" ;;
    ssh-path) echo "run-ssh-path.sh" ;;
    second-platform:*) echo "run-second-platform.sh ${1#second-platform:}" ;;
    r3-ssh) echo "run-r3-ssh.sh" ;;
    link-stop) echo "run-link-stop.sh" ;;
    reset) echo "labctl.py reset" ;;
    remove-r3) echo "cml_lab.py remove-r3" ;;
    enable-retry) echo "labctl.py enable-retry" ;;
    *) return 1 ;;
  esac
}

# A name that runs one of the Python tools rather than a run script: it runs with this session's
# interpreter, writes into this session's log, and has no log or steps of its own.
runs_a_tool() {
  local script
  read -r script _ <<<"$(session_script "$1")"
  [ "${script%.py}" != "$script" ]
}

# What an exit status means, in the session table. Only exit 0 of a run with a prediction says
# the prediction held, and even then the table never calls it a match.
meaning() {
  if runs_a_tool "$1" && [ "$2" != 0 ]; then
    echo "$(session_script "$1") failed ($2): read the lines above in this log"
    return
  fi
  case $1:$2 in
    probe:0) echo "the probe finished: read its three answers in its log" ;;
    probe:1) echo "the CML login, a console connection, or the enable password failed: read its log" ;;
    reset:0) echo "labctl.py reset sent R1 and R2 what they needed to return to the shipped configuration" ;;
    remove-r3:0) echo "R3 and its link are out of the lab, or were not there" ;;
    enable-retry:0) echo "R2 took the right enable password again after each refusal: read each try in this log" ;;
    ssh-path:0) echo "both comparisons gave exit 0: the two paths gave the same data" ;;
    r3-ssh:0) echo "both comparisons gave exit 0: R3 gave the same data over the console and over SSH" ;;
    r3-ssh:4) echo "R3's management address does not accept TCP port 22 (a result)" ;;
    *:0) echo "every comparison gave the predicted exit and the change comparison gave exactly the predicted findings" ;;
    *:3) echo "ran to the end, but a comparison, the findings, a reason, or the notes differed from the prediction: read the report" ;;
    *:1) echo "stopped early" ;;
    *:2) echo "could not start" ;;
    *:4) echo "the management addresses do not both accept TCP port 22 in this sandbox (a result)" ;;
    *:interrupted) echo "interrupted by Ctrl-C" ;;
    *) echo "unexpected ($2)" ;;
  esac
}

names=("$@")
[ ${#names[@]} -gt 0 ] || names=(probe ospf-deadtimer ibgp bgp-vrf reset)
cd "$here/../.." || exit 2
py="${NCV_PYTHON:-.venv/bin/python}"

# Every name, and the testbed file each run needs, before any prompt: a run that cannot start
# exits 2, which stops the session, so a mistake here would cost the runs named after it.
for name in "${names[@]}"; do
  if [ "$name" = -h ] || [ "$name" = --help ]; then lab_print_header; exit 0; fi
  if ! session_script "$name" >/dev/null; then
    echo "run-session.sh: unknown name: $name" >&2; usage; exit 2
  fi
  case $name in
    ssh-path)
      if [ ! -f testbeds/lab-ssh.yaml ]; then
        echo "testbeds/lab-ssh.yaml is missing: copy testbeds/cml-ssh.yaml.example to it, and run scripts/lab/probe.sh first." >&2
        exit 2
      fi
      ;;
    second-platform:*)
      platform=${name#second-platform:}
      r3_os=$("$py" "$here/cml_lab.py" platform-os "$platform" 2>/dev/null)
      case $? in
        0)
          lab_r3_testbed_fits "$platform" "$r3_os" || exit 2
          lab_second_platform_files "$platform" || exit 2
          ;;
        2) echo "run-session.sh: unknown platform in $name" >&2; usage; exit 2 ;;
        *) echo "run-session.sh: could not run scripts/lab/cml_lab.py; is the .venv set up?" >&2; exit 2 ;;
      esac
      ;;
    link-stop) lab_link_stop_fits || exit 2 ;;
  esac
done

lab_vpn_up
lab_logins
ssh_named=0
for name in "${names[@]}"; do [ "$name" != ssh-path ] || ssh_named=1; done
[ "$ssh_named" -eq 0 ] || lab_ssh_login

stamp="${NCV_STAMP:-$(date +%Y%m%d-%H%M)}"
log="output/lab/session-$stamp.log"
mkdir -p output/lab
began=$(date +%Y%m%dT%H%M%S)  # as Unicon stamps its transcripts; $stamp may be set from outside

# On every way out from here. It changes no exit status. The testbed files are read for the
# lab's addresses only; with none in testbeds/, the pattern itself is passed and ignored.
session_cleanup() {
  trap '' INT
  "$py" "$here/keep_transcripts.py" "$began" "output/lab/session-$stamp-unicon" \
    "${NCV_TRANSCRIPTS:-/tmp}" testbeds/*.yaml ${NCV_TESTBED:+"$NCV_TESTBED"} 2>&1 | tee -a "$log"
  lab_warn_if_log_holds_a_password
}
trap session_cleanup EXIT

step "session: ${names[*]}"
step "checking the CML login once (it is also the console server's login, so a wrong one fails every run)"
"$py" "$here/cml_lab.py" check-login 2>&1 | tee -a "$log"
if [ "${PIPESTATUS[0]}" -ne 0 ]; then
  step "the CML login did not work (see the line above); nothing ran"
  exit 2
fi

# The enable password, once, through the testbed the first run that reaches a router will use.
check_testbed=
for name in "${names[@]}"; do
  case $name in
    remove-r3) continue ;;
    second-platform:* | link-stop) check_testbed=testbeds/lab-r3.yaml ;;
    *) check_testbed=testbeds/lab.yaml ;;
  esac
  break
done
if [ -n "$check_testbed" ]; then
  check_testbed=${NCV_TESTBED:-$check_testbed}
  if [ ! -f "$check_testbed" ]; then
    step "no enable check: $check_testbed is missing, so the runs that use it cannot reach the routers either"
  else
    step "checking the enable password once on R1 and R2 through $check_testbed (disable, then enable; a wrong one could fail every run)"
    NCV_TESTBED=$check_testbed "$py" "$here/labctl.py" enable-check 2>&1 | tee -a "$log"
    if [ "${PIPESTATUS[0]}" -ne 0 ]; then
      step "the enable check failed (see the lines above); nothing ran"
      exit 2
    fi
  fi
fi

rows=()  # one "<name>|<exit>|<log>" per run that finished

row_log() {  # <name> <n>: the run's own log, or this session's log for a tool
  if runs_a_tool "$1"; then echo "$log"; else echo "output/lab/${1%%:*}-$stamp-$2.log"; fi
}

# The step a run stopped at: the last "== " line of its log before lab_cleanup's own steps,
# which the run's exit trap writes after the step that failed: the capture cleanup when a packet
# capture was running, or the start of the R1-R3 link when link-stop had stopped it, then the
# password warning when a password value reached the log.
stopped_at() {  # <run log>
  sed -e '/^== [0-9:]* the run stopped with a packet capture running/,$d' \
    -e '/^== [0-9:]* the run stopped with the R1-R3 link stopped/,$d' \
    -e '/^== [0-9:]* a password value appears in /d' "$1" | grep '^== ' | tail -n 1
}

print_table() {
  local row name status runlog last
  echo "session $stamp: ${#rows[@]} of ${#names[@]} named runs ran"
  printf '%-27s %-5s %s\n' name exit meaning
  for row in "${rows[@]}"; do
    IFS='|' read -r name status runlog <<<"$row"
    printf '%-27s %-5s %s\n' "$name" "$status" "$(meaning "$name" "$status")"
    # A probe that exits 1 ran to its end, and its meaning already says what failed.
    if [ "$status" = 1 ] && [ -f "$runlog" ] && [ "$name" != probe ] && ! runs_a_tool "$name"; then
      last=$(stopped_at "$runlog")
      printf '%-33s where it stopped: %s\n' "" "${last#== }"
    fi
    if [ -f "$runlog" ]; then
      printf '%-33s log: %s\n' "" "$runlog"
    else
      printf '%-33s log: none (%s stopped before writing one)\n' "" "$name"
    fi
  done
}

go_on_hint() {  # <index of the first name still to run>
  echo "to go on once the cause is fixed: bash scripts/lab/run-session.sh ${names[*]:$1}"
  echo "the next labctl.py reset clears whatever the stopped run left on R1 and R2."
}

finish() {  # <session exit> [<index of the first name still to run>]
  print_table | tee -a "$log"
  [ $# -lt 2 ] || go_on_hint "$2" | tee -a "$log"
  exit "$1"
}

on_interrupt() {
  rows+=("${names[current]}|interrupted|$(row_log "${names[current]}" "$((current + 1))")")
  step "interrupted during ${names[current]}"
  finish 130 "$current"
}

trap on_interrupt INT
failed=0
for current in "${!names[@]}"; do
  name=${names[current]}
  n=$((current + 1))
  read -r script argument <<<"$(session_script "$name")"
  step "$n/${#names[@]} $name: $script${argument:+ $argument}"
  if runs_a_tool "$name"; then
    "$py" "$here/$script" "$argument" 2>&1 | tee -a "$log"
    status=${PIPESTATUS[0]}
  else
    NCV_STAMP="$stamp-$n" bash "$here/$script" ${argument:+"$argument"}
    status=$?
  fi
  rows+=("$name|$status|$(row_log "$name" "$n")")
  [ "$status" -eq 0 ] || failed=1
  if [ "$status" -eq 2 ]; then
    step "$name could not start; every later run would fail the same way, so the session stops"
    finish 1 "$current"
  fi
  if [ "$name" = probe ] && [ "$status" -ne 0 ]; then
    step "the probe failed: the runs need the same CML login, console connection, and enable password, so the session stops"
    finish 1 "$current"
  fi
done
trap - INT
step "session finished"
[ "$failed" -eq 0 ] && finish 0
finish 3
