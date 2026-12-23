# network-change-validator

**A checklist for a network change.** You write the rules you care about. The tool
compares saved before/after snapshots to that checklist and names every rule that
failed.

![Animated demo of ncv on made-up snapshots. Comparing the snapshots from before and after a change gives 9 findings and exit code 1. The report names each rule that failed, the router, and the reason. Comparing the snapshot from before the change with itself gives 0 findings and exit code 0.](docs/artifacts/demo-animation.svg)

The same run as text is under [Offline demo](#offline-demo-synthetic-fixtures). A script draws the
animation from what the tool prints and writes ([how](docs/artifacts/SOURCE.md#the-animation)).

## In one minute

**What it is.** `ncv` is a small Python command-line tool. The checklist says what must be true
after a network change: which routers stay connected, which routes and configuration lines are
there, which interfaces are up. `ncv` checks a snapshot saved after the change against it and
names each rule that failed.

**Why it is useful.** Comparing two snapshots line by line shows everything that moved, and a
person has to spot what matters. Here that is written down before the change. A broken rule gives
exit code 1, so a script or a [pull request check](#check-a-change-in-a-pull-request) can stop
on it.

**What is proven.** The tests replay sanitized captures from thirteen live runs against a Cisco
DevNet CML sandbox, a lab of simulated routers, and from one recorded run of two Nokia SR Linux
routers in containers on one PC. Each run made one change. `ncv` found nothing before it and named
the rules that failed after it. All but one took one more capture after the change was undone, and
`ncv` found nothing there. For the twelve runs from 2026-09-18 to 2026-12-23, the expected findings
were merged here before the run, and each run gave exactly those. The tests also replay two captures
of [a shared Cisco switch](#a-shared-switch), where nobody here changed anything.

**What it is not.** It is not a production change tool or a home Wi-Fi tool, and it has no command
that changes a device. The animation uses made-up snapshots. The live evidence comes from two
simulated labs, one virtual switch that Cisco shares with everyone, and two vendors, Cisco and Nokia,
not from real hardware or a company's network. One of the labs is two containers on one PC. A finding
does not prove that the change was the cause.

**Where to look next.**

- [One lab run, predicted before it happened](docs/PREDICTED-RUN.md): one page, for any reader.
- [Offline demo](#offline-demo-synthetic-fixtures): run it yourself, with no router.
- [Live lab](#live-lab-cisco-devnet-cml): every run in the Cisco sandbox, with its report.
- [A shared Cisco switch](#a-shared-switch): two captures with no change between them.
- [Nokia SR Linux lab](#nokia-sr-linux-lab): the one recorded run on another vendor's routers.
- [What the lab evidence covers, and what it does not](#optional-live-path-and-limitations).
- [How the pieces fit](#how-the-pieces-fit): for a reader of the code.

## What it checks

```mermaid
flowchart LR
    A["1. Intent<br/>YAML checklist"] --> D[ncv diff]
    B["2. Pre snapshot<br/>OSPF / BGP / routes / iface / config"] --> D
    C["3. Post snapshot<br/>same five files after the change"] --> D
    D --> E["4. Report<br/>which rule failed, on which device"]
    E --> F["exit 0  clean"]
    E --> G["exit 1  findings"]
```

| Policy | Question it answers |
|---|---|
| `V_ADJ` | Is the required OSPF neighbor **FULL** on that interface? Is the required BGP peer **Established**? |
| `V_ROUTE` | Is the required prefix still in the VRF (and via that protocol, if you named one)? |
| `V_ERR` | Are the named interface counters at or under their limits? |
| `V_OPER` | Is the named interface `up`, or `down`, as the rule asks? Checked only when the rule names `oper_status`. |
| `V_DRIFT` | Are the required config lines present, and the forbidden ones gone? |

Rules judge **post-state against intent**. Pre-state is shown as context. A finding is
not proof that the change *caused* the break.

## Results you can replay

The animation at the top and the pictures and tables below come from what `ncv` 0.1.0 wrote for
the committed fixtures. They are checked in under [docs/artifacts](docs/artifacts/SOURCE.md).
Rebuild them with `python3 scripts/render_artifacts.py`; `tests/test_artifacts.py`
fails when a checked-in copy falls behind the code.

### Offline demo (synthetic fixtures)

The two snapshots are synthetic, written by hand ([provenance](fixtures/SOURCE.md)), so this needs
no router, no SSH, and no pyATS.

```bash
python3 -m pip install -e ".[dev]"
python3 -m pytest
python3 -m ncv diff fixtures/pre fixtures/post --intent intents/demo.yaml --report output/demo
```

The last command exits **1** and writes
`output/demo/report.md`. That run produced **9 findings** —
`V_ADJ` 3, `V_ROUTE` 2, `V_ERR` 1, `V_OPER` 1, `V_DRIFT` 2:

![Offline demo findings written by ncv from fixtures/pre vs fixtures/post](docs/artifacts/demo-findings.svg)

Same snapshots against themselves stay clean:

```bash
python3 -m ncv diff fixtures/pre fixtures/pre --intent intents/demo.yaml --report output/clean
# exit 0, zero findings
```

Below is the report `ncv` wrote for the failing pair, as the file holds it (also
[docs/artifacts/demo-report.md](docs/artifacts/demo-report.md)). Each policy id is a code span,
and so is each value it read from the intent or a snapshot: the intent id in the title, each
device, each name in a path, each value a reason quotes, and each name and status in the notes.
The rest is its own words, as plain text:

```markdown
# Change validation — `demo-campus-core`

Findings: **9**

| policy | device | path | why |
|---|---|---|---|
| `V_ADJ` | `r1` | ospf.neighbors.`10.0.12.2` | required OSPF neighbor `10.0.12.2` must be FULL on `GigabitEthernet0/1` |
| `V_ADJ` | `r2` | ospf.neighbors.`10.0.12.1` | required OSPF neighbor `10.0.12.1` must be FULL on `GigabitEthernet0/1` |
| `V_ADJ` | `r1` | bgp.neighbors.`203.0.113.1` | required BGP neighbor `203.0.113.1` must be Established in vrf `default` with remote AS `65100` |
| `V_ROUTE` | `r1` | routing.vrfs.`default`.routes.`10.20.0.0/24` | required prefix `10.20.0.0/24` missing from `r1` vrf `default` |
| `V_ROUTE` | `r2` | routing.vrfs.`default`.routes.`10.10.0.0/24` | required prefix `10.10.0.0/24` missing from `r2` vrf `default` |
| `V_ERR` | `r1` | interface.`GigabitEthernet0/1`.counters | `GigabitEthernet0/1` errors in_errors=`42` (max `10`), crc=`9` (max `5`) |
| `V_OPER` | `r2` | interface.`GigabitEthernet0/1`.oper_status | `GigabitEthernet0/1` must be `up`, is `down` |
| `V_DRIFT` | `r1` | config.running.must_include | required line missing: `ntp server 192.0.2.1` |
| `V_DRIFT` | `r1` | config.running.must_absent | forbidden line present: `username leftover privilege 15` |

Not checked by this intent (not findings, and not a complete list):

- Devices in the snapshots that the intent does not list: none
- Config lines on the intent's devices that differ between the snapshots and that no rule names: none
- Interfaces on the intent's devices whose status differs between the snapshots and that no status rule names: none

_ncv 0.1.0, report format 1._
```

Each finding also carries both states, so the JSON is readable without the
snapshots beside it. From [docs/artifacts/demo-report.json](docs/artifacts/demo-report.json):

```json
{
  "policy_id": "V_ADJ",
  "device": "r1",
  "path": "bgp.neighbors.203.0.113.1",
  "before": {
    "state": "Established",
    "vrf": "default",
    "remote_as": 65100
  },
  "after": {
    "state": "Idle",
    "vrf": "default",
    "remote_as": 65100
  },
  "why": "required BGP neighbor 203.0.113.1 must be Established in vrf default with remote AS 65100",
  "action": "inspect the peer session, its vrf, and its remote AS in the lab",
  "why_parts": [
    { "words": "required BGP neighbor " },
    { "value": "203.0.113.1" },
    { "words": " must be Established in vrf " },
    { "value": "default" },
    { "words": " with remote AS " },
    { "value": "65100" }
  ]
}
```

`why_parts` is `why` in pieces, in order: `words` is `ncv`'s own wording, and `value` is text it
read, always as a string. Joined, the pieces spell `why`. A `value` can also be what `ncv` used
where the intent names nothing: the VRF `default`, or a counter limit of `0`.

Exit codes: **0** = no findings / successful snapshot; **1** = policy findings;
**2** = invalid arguments, unreadable/malformed input, collection failure, or output error.
A report is meaningful only when its command exits 0 or 1. A run that fails while writing leaves
the previous pair as it was. If the last of its two renames fails, the run puts the previous
`report.md` back before it reports the error, as a plain file with the same bytes, or removes
the new one when there was none. That rename fails when `report.json` cannot be replaced. Trials
gave four such cases: a directory of that name, and on Windows a read-only `report.json`, one
that another open handle holds, or a symbolic link to a directory. Two things can still leave
the new `report.md` beside the previous `report.json`: the put-back failing too, which a trial
on Windows gave when another handle had opened the new `report.md`, and a run killed or
interrupted between the two renames. A previous `report.md` that cannot be read stops the run
before either rename. No report is left empty or cut short. A report that is a symbolic link is
replaced by a plain file, and the file it points to is left as it was. A `report.md` that is a
symbolic link to a file that is not there counts as no previous report: if the last rename fails,
the new `report.md` is removed, and that link is not put back.

Both reports record the JSON format version and the `ncv` version that wrote them.
`python3 -m ncv --version` prints the same version (`0.1.0` today).

### What a report says the intent did not check

Every report has a section after its findings headed "Not checked by this intent". It is not
a finding, and it changes neither the exit code nor what `ncv diff` prints. It holds three
notes:

- The devices in the snapshots that the intent does not list. ncv compares nothing on them,
  so their config lines are in no count and their interfaces are in no list.
- For each device the intent lists, how many running-config lines differ between the
  snapshots with no config rule naming them, as lines added and lines removed. A device
  whose running-config is not in both snapshots is listed as not compared, never as
  unchanged, with the snapshot that lacks it: `not compared (its running-config is not in
  the post snapshot)`, `... not in the pre snapshot`, or `... is in neither snapshot`.
- For each device the intent lists, the interfaces whose status differs between the
  snapshots and that no status rule names, with the status each snapshot reports. A status
  rule is an interface rule that names `oper_status`. A rule that names only counters does
  not count. Case and surrounding spaces are ignored. To check a listed interface, add
  `oper_status` to a rule for it. When an interface rule already checks a listed interface's
  counters, the interface's line ends `(a rule checks its counters, not its status)`, so that
  rule is the one to extend. A device whose interface records are not in both snapshots is
  listed as not compared, never as unchanged, with the snapshot that lacks them, in the same
  three forms as the config note: `not compared (its interface records are not in the post
  snapshot)`, and so on.
- In the interface note, a device is also listed when some of its interfaces report no
  status in either snapshot, as `` `R3`: 0 (2 with no status in either snapshot could not be
  compared) ``. Those interfaces are not listed one by one, since ncv cannot tell whether
  their status changed. The count keeps `none` from hiding a device whose records carry no
  status. So a snapshot compared with itself lists no interface, but its interface note
  reads `none` only when every intent device has interface records there and each record
  that no status rule names reports a status.

When the intent lists two or more devices and none of them is compared, each for the same
reason, a note gives one line in place of the list, for example `- Interfaces on the intent's
devices ...: not compared (the post snapshot holds no interface records for any intent
device)`. Two captures taken with `--features` and without `interface` give the form that
reads `neither snapshot holds interface records for any intent device`. With one intent
device, the device keeps its own line. So does each device when the reasons differ, or when
at least one device was compared.

Every wording of a "not compared" line, by the note and by the snapshot that lacks the data:

| Note | Missing from | A device's own line ends | The one line for every device ends |
|---|---|---|---|
| config | pre | `not compared (its running-config is not in the pre snapshot)` | `not compared (the pre snapshot holds no running-config for any intent device)` |
| config | post | `not compared (its running-config is not in the post snapshot)` | `not compared (the post snapshot holds no running-config for any intent device)` |
| config | both | `not compared (its running-config is in neither snapshot)` | `not compared (neither snapshot holds a running-config for any intent device)` |
| interface | pre | `not compared (its interface records are not in the pre snapshot)` | `not compared (the pre snapshot holds no interface records for any intent device)` |
| interface | post | `not compared (its interface records are not in the post snapshot)` | `not compared (the post snapshot holds no interface records for any intent device)` |
| interface | both | `not compared (its interface records are in neither snapshot)` | `not compared (neither snapshot holds interface records for any intent device)` |

`report.json` holds the same notes under `not_checked`, with these keys in this order:

- `devices`: every unlisted device.
- `config_lines`: for each intent device its two counts, or `null` when it was not compared.
- `interface_status`: for each intent device its listed interfaces, `{}` when it was compared
  with nothing to list, or `null` when it was not compared. Each listed interface has five
  keys. `before` and `after` hold the status text, trimmed, or `null` when there is none.
  `in_pre` and `in_post` say whether that snapshot holds a record of the interface.
  `counters_rule` is `true` when an interface rule for that device and that exact name
  checks its counters.
- `interface_status_unreported`: for each intent device, how many interfaces no status rule
  names report no status in either snapshot, or `null` when it was not compared.
- `not_compared`: under `config_lines` and under `interface_status`, each device whose
  entry there is `null`, with `in_pre` and `in_post` saying whether each snapshot holds its
  data. Both are `{}` when every intent device was compared.

The last two keys, `counters_rule`, and each finding's `why_parts` were added without a change
to the report format version, which stays 1: a reader that does not know a key can skip it.
`report.md` lists the first 20 unlisted devices and the first 20 interfaces of each device, and
says how many more there are. The config note gives counts and never the lines, because a changed
line can hold a secret. The interface note gives interface names and status words, which a
`V_OPER` finding prints too.

The config count compares lines with their leading and trailing spaces trimmed, keeps duplicates,
and ignores order. It skips three kinds of line: blank lines, lines that start with `!`, and
the `Current configuration : <n> bytes` line. These come from the published IOS and IOS XE
captures. In all 94 of their configs, every line the count skips is blank, a bare `!`, the
`! Last configuration change at` stamp, or the size line. A line a config rule names is left
out when it appears or disappears, since that is what the rule checks. One copy more or fewer
of a named line is counted, because the rule compares a set of lines and cannot see it.

In the published runs in the Cisco sandbox, R1's config count is the change the operator made: the
`shutdown` line, or the ACL and the line that applies it. The 2026-09-18 change is the one line a
rule names, so it counts 0. In the link-stop run of 2026-12-22 no router got a command, so it counts
0 too. Against `restored`, every count is 0. In the SR Linux run of 2026-12-23 srl1's count is 1
added, the line that says the port is disabled. The six configs of that run hold no line of the
three kinds the count skips.

Replayed on the published Cisco captures, five post comparisons list one R1 interface each, up then
down: the interface the operator shut. In four of them a rule names the interface for its counters
and none names its status, so the line carries the counters mark. No rule names the fifth,
Ethernet0/1.100 in the vrf NCV run. The other eight post comparisons and all twelve restored
comparisons list none. In three of those eight, one on 2026-12-20 and two on 2026-12-22, an
interface did change status, and a status rule names each one that did, so the change is a `V_OPER`
finding and not a note. Every interface record in those captures reports a status, so no device has
a count of interfaces with no status, and every intent device was compared. The statuses in those
captures were captured live. The lists are `ncv diff` run on the saved captures after the fact. In
the SR Linux run the note lists one interface on each router, the subinterface `ethernet-1/1.0`, up
then down. The rules there name the port and not the subinterface.

What the config count cannot see:

- A line moved to another interface or block counts as nothing. Trimming drops the
  indentation that places a line in its block, and order is ignored.
- A changed value counts as one line added and one removed.
- A banner line that starts with `!` is skipped, even when its text changed.
- In a sanitized capture a secret reads `<removed>` on both sides, so a changed password is
  invisible there.
- The three skipped kinds were chosen from IOS and IOS XE captures only.

What the interface note cannot see:

- The note ran in the Cisco sandbox on 2026-12-20 and on 2026-12-22, and listed no interface on
  either day: a status rule named each interface whose status changed. In the SR Linux run of
  2026-12-23 it listed one subinterface on each router, as predicted. In the two captures of a shared
  Cisco switch that day nothing differed, so it listed none. The counters mark has been seen only by
  replay on the published captures and on snapshots built in the tests. A count of
  interfaces with no status above 0 and a "not compared" line have been seen only on snapshots built
  in the tests. The count of interfaces with no status is 0 on every published capture.
- An interface with no status in either snapshot is not listed, also when it is in one
  snapshot only. ncv cannot tell whether its status changed. It is counted on its device's
  line instead, and only the count is given, not its name.
- The note is about status, not about which interfaces exist. A new or removed interface is
  listed only when one side reports a status. Otherwise it is in the count of interfaces with
  no status.
- Names match exactly, as the status rule's lookup does. An interface spelled two ways in the
  two snapshots is listed twice when both report a status, once as not in each snapshot. A
  rule that spells the name another way does not name the interface: it is still listed, and
  that rule gives `V_OPER` for missing evidence.
- An interface an operator shut reads `down`. So did srl2's port in the SR Linux run, which lost its
  link because the far end was disabled. The note does not say why an interface went down. A status
  rule's finding says whether the post snapshot marks the interface administratively down, when the
  capture holds `enabled` (see the policy details below).
- A device the intent does not list is not compared.
- The published captures are IOS XE, IOS, and SR Linux only, and they hold `up` and `down` only. What
  other platforms report is not known here.
- `report.md` does not show every value exactly; `report.json` holds the exact one. A
  control or invisible format character becomes a space, and spaces at the ends are dropped. So
  two names or two statuses that differ only in spaces at the ends or in which of those
  characters they hold read the same, and a listed line can read ``was `up`, is `up` ``. A
  value with nothing left to show reads `(blank name)` or `(blank)`, as plain text, in the
  title, the table, and the notes. So does a value made only of characters that Unicode lists
  to be shown as nothing (its Default_Ignorable_Code_Point property, with the Hangul fillers and
  the variation selectors among them) or of the blank Braille pattern, U+2800. A name that
  holds one of these beside a character that shows is written as it is, so it can look the same
  as the name without it. A status that holds the note's own words, such as `not reported`,
  still reads apart from them: the status is a code span and the note's words are not.
- Every value that has something to show is code in `report.md`, so on GitHub it shows as the
  text it holds. A name such as `@name`, `#1`, `$x$`, or `[ ] x` does not become a mention, an
  issue link, math, or a checkbox, and a URL does not become a link. A value is one code span,
  with one exception. GitHub reads no code span fence longer than 80 backticks, so ncv writes a
  run of more than 32 backticks in an HTML `<code>` element, each backtick as `&#96;`, between
  the code spans of the text around it. A renderer that does not take HTML would show those
  tags as text.
- What GitHub makes of these values was tried through its Markdown API with made-up values, in
  both of the API's modes: plain Markdown, and GitHub Flavored Markdown with a repository as
  context. On 2026-12-20 it was 58 values, then 122 more, when a longer run of backticks was
  still cut to 32: each stayed inside its code span, and the title, the table, and the lists
  kept their shape. On 2026-12-22 it was six reports holding 41 values, nine with a run of more
  than 32 backticks and three that show nothing: every value that shows was code holding its
  whole text, and no link and no math came out. In the GitHub Flavored mode, a code span that
  holds a colour such as `#0969DA` shows a small colour swatch after it. The swatch is not a
  link or a mention. The API is not a page GitHub serves, so a file view or a job summary was
  not tried this way.

The section is not a list of everything ncv leaves out. The OSPF DR and BDR roles and the BGP
TCP ports in the live-lab notes below are two things no part of a report covers.

### Live lab (Cisco DevNet CML)

Thirteen runs, all in the CML 2.7.2 `default-lab` and reached through the console server.
Every run captured the lab's two IOS XE 17.15 IOL routers, R1 and R2. Five runs also captured R3,
a router the lab scripts add and link to R1: once an IOSv node running classic IOS 15.9, and four
times a Catalyst 8000V running IOS XE 17.15. Each run is sanitized in-repo and replayed by
`tests/test_lab_evidence.py`. What each day's runs did, and what was removed from their captures,
is in
[fixtures/lab-2026-09-12](fixtures/lab-2026-09-12/SOURCE.md),
[fixtures/lab-2026-09-18](fixtures/lab-2026-09-18/SOURCE.md),
[fixtures/lab-2026-11-20](fixtures/lab-2026-11-20/SOURCE.md),
[fixtures/lab-2026-11-21](fixtures/lab-2026-11-21/SOURCE.md),
[fixtures/lab-2026-12-19](fixtures/lab-2026-12-19/SOURCE.md),
[fixtures/lab-2026-12-20](fixtures/lab-2026-12-20/SOURCE.md), and
[fixtures/lab-2026-12-22](fixtures/lab-2026-12-22/SOURCE.md).

A run here is one planned change with a capture before it and one after it. The `r3-ssh` captures
of 2026-12-22 are not counted: they read R3 twice, over the console and over SSH, and nothing was
changed between the two. Nor are the two captures of [a shared Cisco switch](#a-shared-switch) of
2026-12-23: nobody here changed anything on it, and nothing was predicted.

```mermaid
flowchart LR
    R1["R1, IOS XE on IOL<br/>Ethernet0/1 1.1.1.1/24"]
    R2["R2, IOS XE on IOL<br/>Ethernet0/1 1.1.1.2/24"]
    R3["R3, in five runs only, 10.1.3.3/24<br/>IOS on IOSv: GigabitEthernet0/0<br/>IOS XE on Catalyst 8000V: GigabitEthernet1"]
    R1 --- R2
    R1 ---|"Ethernet0/3 10.1.3.1/24"| R3
```

```mermaid
sequenceDiagram
    participant Op as Operator change
    participant NCV as ncv diff
    Note over NCV: pre vs pre → exit 0
    Op->>Op: apply one change
    NCV->>NCV: pre vs post → exit 1, named findings
    Op->>Op: undo the change
    Note over NCV: pre vs restored → exit 0
```

![Findings ncv wrote from the sanitized captures of every run in the Cisco sandbox](docs/artifacts/lab-findings.svg)

| Date | Change | `ncv diff` pre vs post | Report |
|---|---|---|---|
| 2026-09-12 routes | `shutdown` on R1 Ethernet0/1 | exit 1, 2 findings: `V_ROUTE` on R1 for `20.20.20.0/24` (was static) and `1.1.1.0/24` (was connected) | [report](docs/artifacts/lab-2026-09-12-routes-post.md) |
| 2026-09-12 OSPF | same shutdown, OSPF area 0 on the link | exit 1, 4 findings: `V_ADJ` R1 neighbor 2.2.2.2 and R2 neighbor 1.1.1.1 gone, plus those two R1 routes | [report](docs/artifacts/lab-2026-09-12-ospf-post.md) |
| 2026-09-18 BGP | `neighbor 1.1.1.2 shutdown` on R1 | exit 1, 3 findings: both peers Idle (`V_ADJ`) and forbidden line `neighbor 1.1.1.2 shutdown` on R1 (`V_DRIFT`) | [report](docs/artifacts/lab-2026-09-18-bgp-post.md) |
| 2026-11-20 BGP hold timer | inbound ACL on R1 Ethernet0/1 dropping BGP from R2, with a 9 s hold time | exit 1, 2 findings: both peers Idle (`V_ADJ`); no rule names the ACL, so no `V_DRIFT` | [report](docs/artifacts/lab-2026-11-20-bgp-holdtimer-post.md) |
| 2026-11-21 OSPF dead timer | inbound ACL on R1 Ethernet0/1 dropping OSPF from R2, with a 1 s hello and a 4 s dead interval | exit 1, 2 findings: R1 neighbor 2.2.2.2 gone and R2 neighbor 1.1.1.1 in `init` (`V_ADJ`); no route here depends on OSPF | [report](docs/artifacts/lab-2026-11-21-ospf-deadtimer-post.md) |
| 2026-11-21 iBGP over OSPF | the same ACL, with iBGP in AS 65010 between loopbacks that OSPF carries | exit 1, 8 findings: both OSPF neighbors out of FULL and both iBGP peers Idle (`V_ADJ`); on each router the peer's loopback (was `ospf`) and its BGP network (was `bgp`) missing (`V_ROUTE`) | [report](docs/artifacts/lab-2026-11-21-ibgp-post.md) |
| 2026-11-21 BGP in vrf NCV | `shutdown` on R1 Ethernet0/1.100, the dot1Q subinterface of vrf NCV, beside a global session to the same address | exit 1, 5 findings, all in vrf NCV: R1 peer Idle and R2 peer Active (`V_ADJ`); `1.1.1.0/24` and `172.16.102.0/24` missing on R1 and `172.16.101.0/24` on R2 (`V_ROUTE`) | [report](docs/artifacts/lab-2026-11-21-bgp-vrf-post.md) |
| 2026-11-21 second platform | `shutdown` on R1 Ethernet0/3, the link to R3 on IOSv | exit 1, 9 findings: on R1 and on R3 the OSPF neighbor gone and the BGP peer down, Idle on R1 and Active on R3 (`V_ADJ`); three routes missing on R1 and two on R3 (`V_ROUTE`) | [report](docs/artifacts/lab-2026-11-21-second-platform-iosv-post.md) |
| 2026-12-19 second platform | `shutdown` on R1 Ethernet0/3, the link to R3 on Catalyst 8000V | exit 1, 9 findings: on R1 and on R3 the OSPF neighbor gone and the BGP peer down, Idle on both (`V_ADJ`); three routes missing on R1 and two on R3 (`V_ROUTE`) | [report](docs/artifacts/lab-2026-12-19-second-platform-cat8000v-post.md) |
| 2026-12-20 second platform | the 2026-12-19 run again, with a status rule on R1 Ethernet0/3 | exit 1, 10 findings: the nine of 2026-12-19, and R1 Ethernet0/3 `up` before and `down` after (`V_OPER`) | [report](docs/artifacts/lab-2026-12-20-second-platform-cat8000v-post.md) |
| 2026-12-22 admin state | `shutdown` on R1 Ethernet0/1, with a GRE tunnel on R1, Tunnel100, whose route to its destination uses that interface | exit 1, 3 findings: R1 Ethernet0/1 `up` before and `down` after, marked administratively down, and R1 Tunnel100 the same but not marked (`V_OPER`); `1.1.1.0/24` missing on R1 (`V_ROUTE`) | [report](docs/artifacts/lab-2026-12-22-admin-state-post.md) |
| 2026-12-22 second platform | the 2026-12-20 run again, with a management address and SSH on R3 | exit 1, 10 findings: the ten of 2026-12-20 | [report](docs/artifacts/lab-2026-12-22-second-platform-cat8000v-post.md) |
| 2026-12-22 link stop | CML stopped the link between R1 Ethernet0/3 and R3 on Catalyst 8000V; no router got a command | exit 1, 8 findings: on R1 and on R3 the OSPF neighbor gone and the BGP peer down (`V_ADJ`); two routes missing on R1 and two on R3 (`V_ROUTE`); both ends still read `up` | [report](docs/artifacts/lab-2026-12-22-link-stop-post.md) |

On every run, `pre` vs `pre` exited **0** with zero findings. So did `pre` vs `restored` on every
run but the link-stop one, which took no `restored` capture.
R2's end of the link stayed up in the route simulation, so R2's route rules stayed
compliant on that run. The BGP change was an administrative peer shutdown, not a
link shutdown; the static routes outranked learned prefixes, so the routing table
did not move. The hold-timer run shut nothing down: BGP from R2 stopped reaching R1, the
sessions dropped when the 9 s hold time ran out, and only the adjacency rules caught it. A
packet capture of the link from a second run shows the cause ncv cannot see: R1 sent
`NOTIFICATION 4/0 Hold Timer Expired` and R2 sent none
([summary](fixtures/lab-2026-11-20/bgp-holdtimer-pcap/summary.txt)).

`pre` vs `pre` checks the pre capture against itself, so it shows the pre capture met every
rule. From 2026-11-21 on, the normalized JSON of every `restored` capture also equals `pre`, but
the lab was not identical. Config text differs in timestamps, and on 2026-11-21 in stray blank
lines too. The 2026-11-21 link captures show the OSPF DR and BDR
roles swapped after recovery and the BGP sessions back on new TCP ports. ncv compares none of
those.

Each 2026-11-21 run's intent and predicted findings were merged before the run (PR #16), and
each change comparison gave exactly the predicted findings. The first three of those runs
captured the R1-R2 link:

- OSPF dead timer ([summary](fixtures/lab-2026-11-21/ospf-deadtimer-pcap/summary.txt)): R2's
  Hellos stayed on the wire, while R1's Hellos stopped listing R2 10.1 s into the capture.
  Nothing was shut down: every interface kept its status in the snapshots, and the R1-R2 link
  stayed up.
- iBGP ([summary](fixtures/lab-2026-11-21/ibgp-pcap/summary.txt)): the written packet
  prediction did not hold. The keepalives stopped, and no NOTIFICATION was on the link during
  the outage. But R2's `Hold Timer Expired` NOTIFICATION reached the wire after the undo, on
  the old TCP connection, and R1 answered it with a reset.
- BGP in vrf NCV ([summary](fixtures/lab-2026-11-21/bgp-vrf-pcap/summary.txt)): R2 sent
  `NOTIFICATION 4/0 Hold Timer Expired` on VLAN 100 at 13.3 s and retransmitted it at 21.2 s.
  The summary marks the second as a retransmission. The untagged global
  session ran on untouched.

No second-platform run has a packet capture. In all four, R3's end of the link stayed up and
R3 kept its connected 10.1.3.0/24, which is why the first two gave nine findings and not ten,
and the last two ten and not eleven. In all four, R2 lost three routes it had learned through R1,
with no finding, because the intent does not list R2. Each report names R2 under "Not checked
by this intent" as a device the intent does not list. The first two also list R1 Ethernet0/3
there, up then down, as an interface no status rule names. Those two runs ran before reports
had that section, so their notes come from replaying the captures.

The 2026-12-19 run is the same run with a Catalyst 8000V as R3. Its intent and predicted
findings were merged before it ran (PR #16, with the OSPF lines rewritten for the
by-interface shape in PR #25), and the change comparison gave exactly the predicted findings.
Both BGP ends read `Idle` in its post capture, where the IOSv R3 had read `Active`. That is
what two captures read. It does not show a difference between the images
([what was captured](fixtures/lab-2026-12-19/SOURCE.md)).

The 2026-12-20 run is the 2026-12-19 run again, a day later in the same reservation, with one
line more in its intent: R1's Ethernet0/3 rule also wants the interface `up`. The intent and
the ten predicted findings were merged before it ran (PR #32), and the change comparison gave
exactly those ten: the nine of 2026-12-19 and one `V_OPER`, R1 Ethernet0/3 `up` before and
`down` after. It is the first status finding from a device, for an interface an operator shut.
A replay of the 2026-12-19 captures had already shown that finding, so the run shows the rule
fires on a device as it does on replay. Its report lists no interface under "Not checked by
this intent", because the status rule names the one that changed, and the run's log printed
that section, the first lab session to do so. Its captures hold the same data as the 2026-12-19
ones: the OSPF, BGP, routing, and interface files are equal, and the nine configs differ only in
their `Last configuration change` line
([what was captured](fixtures/lab-2026-12-20/SOURCE.md)). [docs/PREDICTED-RUN.md](docs/PREDICTED-RUN.md)
tells this run for a reader who is not a network engineer.

On 2026-12-22 one session made three runs and one pair of captures. Every intent and prediction was
merged before it (PR #52 for the new runs, PRs #32 and #44 for the second-platform one), and every
finding, note, and reason came as predicted
([what was captured](fixtures/lab-2026-12-22/SOURCE.md)):

- Admin state: one `shutdown` on R1 left two interfaces down for two reasons, and the report told
  them apart. The operator shut Ethernet0/1. Tunnel100 is a GRE tunnel that lost its route to its
  destination.
- Second platform: the 2026-12-20 run again, and the same ten findings, so those were not a blind
  prediction. What was new is R3's management address and SSH.
- Link stop: CML stopped the R1-R3 link and no router got a command. OSPF and BGP across it went
  down, and both ends still read `up`. The adjacency and route rules gave eight findings, and the
  status rule on R1's end gave none.
- `r3-ssh`, not a run: `ncv` captured R3 through the console server and then over SSH, its first
  capture over SSH. The two hold the same data, the running config included.

An NX-OS 9000v node took R3's place on 2026-11-21, but it never loaded its system in this
sandbox, so no NX-OS capture exists and ncv has still never talked to an NX-OS device
([what was seen](docs/LIVE.md#when-cml-says-booted)).

That is evidence about IOS XE 17.15 on IOL and on Catalyst 8000V and classic IOS 15.9 on
IOSv in that lab, not about routers in general.

### A shared switch

Two captures, about two minutes apart, on 2026-12-23, of a virtual Catalyst 9000v switch that runs
IOS XE 17.15. Cisco keeps it on for anyone to try, as an always-on sandbox. It is not the CML sandbox
above, which is what "the Cisco sandbox" means on this page. `ncv` read it over SSH at its public address
and configured nothing. The intent was written from the first capture. What was captured, and what was
removed from it, is in [fixtures/always-on-2026-12-23](fixtures/always-on-2026-12-23/SOURCE.md).

This is not a run: nobody here changed anything, and nothing was predicted. `first` vs `first` and
`first` vs `second` exited **0** with zero findings, and the two captures hold the same data. Others use
the switch too and may change it at any time, so another day can show something else.

It is the first Cisco switch `ncv` has read, the first device outside a lab this project set up or
reserved for itself, the second SSH path a capture has gone over, and IOS XE on a third kind of image.
It is no more than that: one virtual switch, on one morning, with its interfaces, its routes, and its
running configuration. It runs neither OSPF nor BGP, so those two were left out.

NX-OS still has no capture. That morning Cisco's catalog showed its always-on NX-OS sandbox under
maintenance.

### Nokia SR Linux lab

One recorded run, on 2026-12-23, of two Nokia SR Linux 26.7.2 routers in containers on one PC, with
OSPF and eBGP on the link between them. `ncv` read them with `--srlinux`. One command starts the
lab, makes the run, and destroys the lab: [scripts/lab/srlinux](scripts/lab/srlinux/README.md). What
was captured, and what was removed from it, is in
[fixtures/srlinux-2026-12-23](fixtures/srlinux-2026-12-23/SOURCE.md).

| Date | Change | `ncv diff` pre vs post | Report |
|---|---|---|---|
| 2026-12-23 | port `ethernet-1/1` disabled on srl1 | exit 1, 13 findings: on each router the OSPF neighbor gone and the BGP peer `active` (`V_ADJ`), three routes missing (`V_ROUTE`), and the port `up` before and `down` after (`V_OPER`); on srl1 the required `admin-state enable` line missing (`V_DRIFT`) | [report](docs/artifacts/srlinux-2026-12-23-post.md) |

`pre` vs `pre` and `pre` vs `restored` exited **0** with zero findings. The intent, the 13 findings,
the three notes of the report, and the two `V_OPER` reasons were merged before the run (PRs #49 and
#55), and the run gave exactly those. It was not a blind prediction: rehearsals on the same image
had given the findings first.

The two reasons end differently. srl1's port was disabled, and its reason says that the post
snapshot marks it administratively down. srl2's port lost its link because the far end was disabled,
and its reason says that it is not marked. That is the first link failure in published evidence.

That is evidence about one version of one image, in one topology, with one change.

## How the pieces fit

```mermaid
flowchart TB
    I["intents/*.yaml<br/>devices, adjacencies, routes, interfaces, config"] --> P[ncv/policy.py]
    S["snapshot dir<br/>ospf.json  bgp.json  routing.json<br/>interface.json  config.json"] --> L[ncv/schema.py]
    L --> P
    P --> R["report.json + report.md"]
    I --> U["ncv/unchecked.py<br/>what the intent did not check"]
    L --> U
    U --> R

    subgraph offline["Default / CI — no SSH, no pyATS"]
        F[fixtures/pre and fixtures/post]
        LabFix["fixtures/lab-2026-*<br/>fixtures/srlinux-2026-*<br/>fixtures/always-on-2026-*"]
    end
    F --> S
    LabFix --> S

    subgraph live["Optional live path"]
        T["pyATS testbed + --i-am-in-a-lab"] --> C[Genie learn + show run]
        C --> S
        N["SR Linux devices file + --i-am-in-a-lab"] --> J["JSON-RPC get + info"]
        J --> S
    end
```

- Missing evidence for a requested post-state check is a **finding**, never an assumed zero.
- An entirely empty snapshot is an **input error**.
- Snapshot output must be a new or empty directory. Publication happens only after
  every write succeeds, so a failed capture does not leave a partial snapshot.

## Intent and evidence

Start with [intents/demo.yaml](intents/demo.yaml). Version 1 validates declared
devices and optional `adjacencies`, `routes`, `interfaces`, and `config` sections.
An interface rule may name `max_in_errors`, `max_crc`, and `oper_status` (`up` or `down`),
each optional; the policy details below say what each one checks.
Unknown intent fields, unsupported adjacency protocols, invalid prefixes,
invalid counter limits, and an `oper_status` other than `up` or `down` are rejected with
field context.

Snapshots use up to five JSON files: `ospf.json`, `bgp.json`, `routing.json`,
`interface.json`, and `config.json`. Each maps device names to normalized evidence.
Malformed data is an input error. New captures store BGP neighbors under
`vrfs.<vrf>.neighbors`, so one peer address can sit in two VRFs, and OSPF neighbors under
`interfaces.<link>.neighbors`, so one router id can sit on two links. Older snapshots with
the flat `neighbors` shape still load. For OSPF that is the demo fixtures and the lab captures
before 2026-12-19 (the later ones store OSPF by interface); for BGP it is the demo fixtures and
the 2026-09-18 and 2026-11-20 captures (the later ones store it by VRF). The 2026-09-12 captures
hold no BGP. The 2026-12-22 admin-state ones and the ones of a shared switch of 2026-12-23 hold neither.

An interface record holds `oper_status`, `enabled`, `in_errors`, and `crc`. `enabled` is the
admin state: `true`, `false`, or `null`. It is what Genie reads from the device's status line, or
SR Linux's `admin-state` ([docs/LIVE.md](docs/LIVE.md) says what each value means). The demo
fixtures and the captures made before the field was added do not have it. They still load, and
their reports read as before.

Copy a validated snapshot without connecting to devices:

```bash
python3 -m ncv snapshot --from-dir fixtures/pre --output captures/example
```

Copying validates the input and preserves `SOURCE.json` when supplied. A live capture's
`SOURCE.json` also gives each device's capture start and end, by the collector's clock
([docs/LIVE.md](docs/LIVE.md)).

Policy details:

- OSPF checks require FULL (including `FULL/DR`-style states), not merely UP.
  Interface names match exactly. For snapshots that store OSPF by interface, an adjacency
  that names an `interface` checks only that link's record. One that names none passes when
  at least one link lists the router id and every link that lists it is FULL. Name
  `interface`: a rule that names none still passes when the neighbor's entry is gone from one
  link while another link lists it FULL. Older flat snapshots keep the old rule, where
  omitting `interface` checks state alone.
- BGP checks require an Established session, matched case-insensitively. `vrf` and
  `remote_as` are optional discriminators, checked only when the intent declares them.
  For snapshots that store BGP by VRF, an adjacency that names no `vrf` is checked in the
  default VRF, as routes are; older flat snapshots keep the old rule.
- An adjacency carries the fields of its own protocol: `interface` belongs to `ospf`,
  `vrf` and `remote_as` to `bgp`. The wrong pairing is rejected by name.
- Route checks cover presence and optional protocol, not reachability or next-hop correctness.
- Counter limits are inclusive maxima for **absolute post counters**, not pre/post
  deltas. Missing counters fail the check.
- An interface rule may name `oper_status`, `up` or `down`. The post record's `oper_status` is
  compared with it, with case and surrounding spaces ignored, and a mismatch is a `V_OPER`
  finding. Missing evidence is a finding too: a null or blank status, or no record for the
  interface, fails a rule that wants either state, so a `down` rule does not pass when the
  interface is gone from the post snapshot.
- When the post record holds `enabled`, a `V_OPER` reason says which case it is. For `false` it
  ends `; the post snapshot marks it administratively down or deleted`. For `true` it ends
  `; the post snapshot does not mark it administratively down`. It does not say who shut the
  interface, or why one that is not marked is down. Without the field, or when it is `null`,
  the reason ends as before. No rule checks `enabled`, so it never adds or removes a finding.
  The words are the same for every collector. The admin-state run of 2026-12-22 showed both endings
  in one report, word for word as predicted: R1 Ethernet0/1, which the operator shut, is marked, and
  R1 Tunnel100, a GRE tunnel that lost its route to its destination, is not
  ([report](docs/artifacts/lab-2026-12-22-admin-state-post.md)). `deleted` is a state that IOS and
  IOS XE show, and no published capture holds a deleted interface. The SR Linux run of 2026-12-23 showed
  both endings too: srl1's port, which was disabled, is marked, and srl2's, which lost its link because the
  far end was disabled, is not ([report](docs/artifacts/srlinux-2026-12-23-post.md)). The endings are also
  checked on snapshots built in the tests.
- An interface rule checks what it names. A rule that names `oper_status` and no limit checks
  the status only. A rule that names a limit, even a limit of 0, checks both counters, the
  one it leaves out against 0. A rule that names none of the three checks both counters
  against 0. A rule that names a limit and a status can give both `V_ERR` and `V_OPER`, at
  two paths.
- The published captures hold only `up` and `down` (IOS XE 17.15 on IOL, Catalyst 8000V, and Catalyst
  9000v, IOS 15.9 on IOSv, and SR Linux 26.7.2). What other platforms report is not known here. Any other
  word is a finding for either wanted state, which is checked on snapshots built in the tests, since
  no capture holds one.
- The status rule ran in the Cisco sandbox on 2026-12-20 and on 2026-12-22. On 2026-12-20 the second-platform
  run's intent named `oper_status: up` on R1 Ethernet0/3, the operator shut that interface, and the
  change comparison gave one `V_OPER`, `up` before and `down` after, as predicted. On 2026-12-22 the
  second-platform run gave the same finding again, the admin-state run gave two, and the link-stop
  run gave none: CML had stopped the link, and both ends still read `up`, so only the adjacency and
  route rules caught it. On a Cisco router no capture holds a failed link yet. In the SR Linux run of
  2026-12-23 the rule gave two: srl1's port, which was disabled, and srl2's, which lost its link
  because the far end was disabled. No other recorded run's intent named `oper_status`. The intent of
  the two captures of a shared switch, which are no run, names it for all 11 interfaces, 10 of them
  wanting `down`, and every rule passed. Beyond that
  the rule is checked by replaying the published Cisco captures, whose `oper_status` values were
  captured live. The replay puts a status-only rule on every interface of
  every device an intent lists, wanting the status its pre capture holds. Those rules give no
  `V_OPER` in any pre or restored capture. In post they give nine. Eight are one for each time an
  operator shut an interface down: three interfaces, all on R1, in eight runs. The ninth is R1's
  Tunnel100, a GRE tunnel that lost its route to its destination. In five of those eight runs no
  rule named a status, and those five are what the report's interface note lists.
  The next second-platform runs' intents (`scripts/lab/intent-second-platform-<platform>.yaml`)
  name the status on R1 Ethernet0/3 too. With an IOSv or an NX-OS R3 that prediction
  has not run: it is checked on synthetic snapshots and, for IOSv, by replaying the 2026-11-21
  captures.
- Config rules compare complete lines after trimming leading/trailing whitespace.
  They do not use substring, regex, or configuration-hierarchy matching.
- Only explicitly implemented policy fields are inspected; unrelated timers and
  octet counters do not affect results.

## Check a change in a pull request

A team can keep each planned change in a folder of its own:

```text
changes/<name>/
  intent.yaml   the rules for this change
  pre/          the snapshot taken before it
  post/         the snapshot taken after it
```

The [change-check workflow](.github/workflows/change-check.yml) runs on every pull request. It
finds the change folders the pull request adds or edits, runs `ncv diff` on each, and writes each
report to the run's summary. It passes when no folder has a finding. It fails when a rule is broken
or when a folder cannot be read, and names the folder and which of the two it was. When the pull
request touches no change folder, it passes and says it had nothing to check.

It checks saved snapshots only. It does not connect to a network, take a snapshot, or change a
device. [changes/example-synthetic](changes/example-synthetic/SOURCE.md) is a made-up example that
passes. How to use it from another repository, its limits, and what has been tried are in
[docs/CHANGE-CHECK.md](docs/CHANGE-CHECK.md).

## Optional live path and limitations

See [docs/LIVE.md](docs/LIVE.md). Live collection uses a deliberately small Genie
adapter for OSPF, BGP, routing, and interface state plus `show running-config`.
Pass `--features` to narrow that set to what a given lab actually runs.
Every live capture requires `--i-am-in-a-lab`, and is for a lab you own or are authorized to use.
Unsupported shapes are rejected, as is the same neighbor seen twice under one key: an OSPF
router id twice on one link name (in two VRFs, instances, or areas), or a BGP peer address
twice in one VRF (two instances).
A second collector, `--srlinux`, reads the same five sections from a Nokia SR Linux lab over
its JSON-RPC interface, with no pyATS and no new dependency.
It is not a general multi-vendor framework.

A step-by-step runbook for a first capture against a Cisco DevNet sandbox, including
the reason it cannot run on native Windows, is in [docs/LIVE.md](docs/LIVE.md).
[intents/lab.yaml.example](intents/lab.yaml.example) is the intent template to copy, and
[testbeds/cml-console.yaml.example](testbeds/cml-console.yaml.example) is the testbed for
reaching CML nodes through the console server. The scripts that drove the lab runs, and
the sanitizer that prepared their evidence, are in [scripts/lab](scripts/lab/README.md).
Those scripts push configuration to the lab by design; `ncv` itself never does.
Nor does it let Unicon's connect change a device at a prompt it can see: a capture fails at
connect, with nothing sent there, when the device shows a first-boot setup dialog, a loader or
ROMMON prompt, or NX-OS's boot-mode prompt, each of which Unicon would otherwise answer or boot. It
fails the same way, naming the mode, when the device was left in configuration mode, a shell, or
another mode that Unicon would leave by itself. A console that shows nothing still gets a bare
return from Unicon, because a healthy router's console can need one to show its prompt. Those
refusals are checked against Unicon's mock devices only. The guard ran on nine real connects to
healthy routers on 2026-12-19, on 29 on 2026-12-22, one of them over SSH, and on three to a healthy
switch on 2026-12-23, all over SSH. It refused none; see "Collection behavior" in [docs/LIVE.md](docs/LIVE.md).

[docs/ALWAYS-ON.md](docs/ALWAYS-ON.md) has plain steps for two read-only captures, over SSH, of one of
the sandboxes Cisco keeps on for anyone to try, an NX-OS one if it can be started. On 2026-12-23 they
were followed with [an IOS XE one](#a-shared-switch). The always-on run has not run on NX-OS.

Tests use synthetic data and mocked connections. They verify the lab flag,
initialization safeguards, normalization, cleanup, and failure reporting **without
pyATS installed**. One module, `tests/test_live_unicon.py`, checks the connect guard
against Unicon's own mock devices; it needs the `lab` extra and is skipped without it.
The tests of the SR Linux collector replay answers that two SR Linux containers gave in
development, and send its requests to a server they start on the same machine. Those answers
are development data, not lab evidence. `tests/test_srlinux_evidence.py` replays the captures of the
recorded run, and `tests/test_always_on_evidence.py` the two of a shared switch.

What the lab evidence covers, and what it does not:

- Five images of three operating systems have been captured. Three are in the CML sandbox: IOS XE 17.15
  on IOL (R1 and R2, in every run in the sandbox) and on a Catalyst 8000V (R3, in four runs), and classic
  IOS 15.9 on IOSv (R3, in one run). The Catalyst 8000V was read by the same Unicon and Genie
  `iosxe` plugin as R1 and R2. Genie's output for both R3 platforms normalized into the same
  snapshot layout as R1's, with no adapter change. The fourth is Nokia SR Linux 26.7.2, in two
  containers (srl1 and srl2, in one run), which `ncv` reads without Genie. The fifth is IOS XE 17.15 on
  a Catalyst 9000v, one shared switch, in two captures that are no run. The same `iosxe` plugin read it,
  with no adapter change. Genie returned its interfaces and routes, and nothing for OSPF and BGP.
- OSPF, eBGP, iBGP between loopbacks, and BGP in one non-default VRF beside the default one,
  all IPv4 unicast.
- The captures before 2026-12-19 store OSPF neighbors in the flat shape. The later ones are in the
  by-interface shape new captures write. The later Cisco ones hold the same OSPF data wherever they
  hold any (the admin-state run captured none). In every later one each neighbor sits on exactly one
  link, all in area 0. One router id on two links, virtual and sham links, and IOS 15.9 or NX-OS in
  that shape are still test data only, prepared from Genie 26.8's Ops model and test data.
- Two simulated labs, a Cisco sandbox and two Nokia containers on one PC, and one shared Cisco switch.
  Every capture in the sandbox but one went through the CML console server. The one other read R3 over
  SSH. The Nokia routers were read over HTTPS from the same PC, and the switch over SSH at its public
  address.
- Nokia SR Linux has one recorded run: one version, one change, and a prediction that was not blind.
  The collector was written from the answers of the same image, and the whole script was rehearsed
  four times the day before. Nothing here is about SR Linux on hardware.
- NX-OS has no capture. Catalyst 8000V has four runs, on 2026-12-19, 2026-12-20, and 2026-12-22, and
  one pair of captures over two paths. All are of one image in one topology, with two changes: a
  `shutdown` at R1's end of the link, and a stopped link. The one NX-OS node tried, on 2026-11-21,
  never loaded its system in this sandbox. On 2026-12-23 Cisco's always-on NX-OS sandbox was under
  maintenance and could not be started. So ncv has still never talked to NX-OS.
- Two devices have been read over SSH. On 2026-12-22 `ncv` captured R3, a Catalyst 8000V, over the
  console and then over SSH, and the two hold the same data, the running config included. That is one
  image at one address, reached from one collector, on a router the lab scripts configured for it. On
  2026-12-23 it captured a shared Catalyst 9000v switch twice over SSH, at the public address Cisco
  gives, and never over a console. The SSH path run, which would read R1 and R2 that way, has not run.
  On 2026-11-21 their management addresses gave no answer on ports 22 and 23 over the VPN. On
  2026-12-19, in a new reservation, they answered ping and port 23 and refused port 22, and the probes
  of 2026-12-20 and 2026-12-22 read the same. Each time the routers reported SSH disabled with no host
  keys.

## Development

Lint and formatting are enforced by [Ruff](https://docs.astral.sh/ruff/), which the
`dev` extra installs and `pyproject.toml` configures (line length 110, target
py310, `E`/`F`/`I`/`UP`/`B`/`SIM`):

```bash
python3 -m ruff check .
python3 -m ruff format --check .
```

Tests mirror the module under test — `tests/test_policy.py` covers `ncv/policy.py`,
and so on — with the shared repository paths, demo intent/snapshots, and fake-lab
fixtures in `tests/conftest.py`. Snapshot section validation lives in `ncv/schema.py`
so the snapshot loader and the Genie normalizer share one definition.

CI runs both Ruff checks, the test suite, and the fixture diff gates on Ubuntu
(Python 3.10 and 3.12) and Windows (Python 3.11), always with pyATS and Genie
absent so the offline path is what gets exercised. The fixture diff fails when a
finding's device, path, or why differs from the checked-in
[demo report](docs/artifacts/demo-report.json). Each job publishes the report from its
own fixture gate to the run summary: the findings table and the note on what the intent did
not check. The change-check workflow is separate: it checks change folders, not ncv.

For an interview walkthrough, see [docs/EXPLAIN.md](docs/EXPLAIN.md).
