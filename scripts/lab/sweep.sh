#!/usr/bin/env bash
# Sweep for sentences a published run may have made false: step 11 of "Publishing a run" in
# scripts/lab/README.md.
#
# Usage: sweep.sh <word> [<word> ...]
#
# Give the old count word and its ordinal, for example `sweep.sh thirteen thirteenth` once a
# fourteenth run is published. Each word is letters only and is matched as a whole word, so `eight`
# does not match height or weight. The search also looks for each phrase in the list below, which the
# README's step 11 shows too; a test holds the two lists together. It runs git grep
# case-insensitively over the repository, untracked files included, and leaves out HANDOFF.md, the
# SVGs under docs/artifacts, and this script, whose own list would match itself. Each hit is
# printed as <file>:<line>:<text>; update it or confirm it is still true as written.
#
# Exits 0 with the hits, or with the line "no hits" when there are none. Exits 2 on bad usage.
# Any other failure of git grep, such as no repository, passes through with git's exit status,
# so a search that failed never reads as a clean sweep. It changes nothing. -h prints this
# header.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
usage="usage: sweep.sh <word> [<word> ...]: the old count word and its ordinal, letters only, for example sweep.sh thirteen thirteenth"

case ${1:-} in
  -h | --help) awk 'NR == 1 { next } !/^#/ { exit } { sub(/^# ?/, ""); print }' "$here/${0##*/}"; exit 0 ;;
esac
[ $# -gt 0 ] || { echo "$usage" >&2; exit 2; }
for word in "$@"; do
  [[ $word =~ ^[A-Za-z]+$ ]] || { echo "$usage" >&2; exit 2; }
done
cd "$here/../.." || exit 2

# Extended regular expressions, matched in any case.
phrases=(
  'has not (run|been tried)'
  'was not tried'
  'not been tried'
  'no recorded run'
  'still untried'
  'no capture holds'
  'have no capture'
  'No capture has'
  'no capture has held'
  'flat shape'
  'keep the flat shape'
  'the same day'
  'that evening'
  'three sessions'
  'UNVERIFIED'
  'no .?add-r3.? has'
  'do not answer'
  'no answer on ports'
  'not yet'
  'only against'
  'mock devices only'
  'so far\)'
  'the only one'
  'in one run'
  'last (two|three) runs'
  'on a device'
  'has not happened'
  'never run'
  'only by replay'
  'replay only'
  'by replaying'
  'no lab session'
  'one simulated lab'
  'from one lab'
  'not known here'
  'one recorded run'
  'prepared(,| and) not run'
)

pattern=
for word in "$@"; do pattern+="\\b$word\\b|"; done
pattern+=$(IFS='|'; echo "${phrases[*]}")

git grep -n -i -I --untracked -E "$pattern" -- . ':!HANDOFF.md' ':!docs/artifacts/*.svg' ':!scripts/lab/sweep.sh'
rc=$?
if [ "$rc" -eq 1 ]; then
  echo "no hits"
  exit 0
fi
exit "$rc"
