# One lab run, predicted before it happened

On 2026-12-20, `ncv` checked a small network in a lab before and after one deliberate change.
The ten findings it should give had been merged into this repository before the run. It gave
those ten and no others.

Times on this page are Pacific. The full record of the run is in
[fixtures/lab-2026-12-20](../fixtures/lab-2026-12-20/SOURCE.md).

## What was asked

The run used three simulated Cisco routers in a Cisco DevNet sandbox: R1, R2, and R3. R1 had one
link to R2 and one to R3. The routers told each other which networks they could reach, with two
common protocols, OSPF and BGP.

The question was this. If someone shuts R1's end of the link to R3, does `ncv` name every rule
that breaks, and only those?

`ncv` works from a written checklist, called an intent.
[This one](../fixtures/lab-2026-12-20/intent-second-platform-cat8000v.yaml) had 17 entries for R1
and R3: four neighbors that must be connected, six routes that must exist, two interfaces to
check, and five configuration lines that must be present.

## How the prediction was made

[The prediction](../fixtures/lab-2026-12-20/expect-second-platform-cat8000v.txt) is a text file
with one line for each expected finding: the rule, the router, and the place in the data. It was
committed in three steps. Each date is the one `git log` prints for the commit.

| Dated | Commit | What it did |
|---|---|---|
| 2026-11-21 04:31 | [`300f486`][c1], [PR #16][p16] | Predicted nine findings, before any run with this router model as R3 |
| 2026-12-19 16:41 | [`7d5ba5a`][c2], [PR #25][p25] | Rewrote the place in two of the nine, because `ncv` had begun to file OSPF neighbors under their link. A run that evening gave those nine |
| 2026-12-20 12:12 | [`ed2f49f`][c3], [PR #32][p32] | Added the tenth, together with the checklist line that wants R1's interface to be up |

The lab session started at 19:57 on 2026-12-20, with `ncv` at commit
[`8827097`][c4], which already held all three.

One part of the prediction is about what would not break. The file says that this simulator
should leave R3's end of the link up when R1 shuts its own. R3 would then keep its route to the
link, and the answer would be ten findings and not eleven.

## What was changed

1. At 20:03:01 `ncv` began to capture the three routers. Checked against that capture, the
   checklist gave no findings.
2. At 20:04:54 a script sent R1 the one change, `shutdown` on its interface to R3.
3. At 20:05:42 `ncv` began the second capture. The comparison gave ten findings and exit code 1.
4. At 20:07:32 the script undid the change. A third capture began at 20:08:05, and the
   comparison gave no findings.

The lab scripts made the change. `ncv` only read the routers.

## What came back

| What broke | Rule | Findings |
|---|---|---|
| R1 and R3 no longer had each other as OSPF neighbors | `V_ADJ` | 2 |
| The BGP session between R1 and R3 was down, seen from each end | `V_ADJ` | 2 |
| R1 lost its route to the link and two routes it had learned from R3 | `V_ROUTE` | 3 |
| R3 lost two routes it had learned from R1 | `V_ROUTE` | 2 |
| R1's interface was down, and the checklist wants it up | `V_OPER` | 1 |

These are the ten lines of the prediction. The other seven entries of the checklist held, R3's
route to the link among them. [The report](artifacts/lab-2026-12-20-second-platform-cat8000v-post.md)
lists all ten with their reasons.

## What this shows, and what it does not

For this change, in this lab, the rules that would break could be written down in advance, and
`ncv` named exactly those.

- **It was not a blind test.** Nine of the ten had come back from the same change the evening
  before. The tenth had shown up when that evening's captures were replayed with the new
  checklist. What this run added was the first finding of the interface rule in a live run.
- **The match is on the findings only.** That is the rule, the router, and the place of each.
  The prediction's ten lines say nothing about timing, or about the notes a report adds below its
  findings.
- **`ncv` checks only what the checklist names.** R2 lost three routes, and R3 lost one more than
  the two above. No finding says so, because the checklist has no entry for them. The report names
  R2 as a router it did not check.
- **The interface was shut on purpose.** This run does not show what a link that fails by itself
  looks like.
- **No findings after the undo does not mean the lab was the same as before.** It means that
  every entry of the checklist held again.
- **`ncv` saw results, not causes.** No packet capture was taken in this run.
- **It was one change in one simulated lab.** It says nothing about real hardware or a company's
  network.

## Check it yourself

This needs a clone of the repository with `ncv` installed
([how](../README.md#offline-demo-synthetic-fixtures)), and no router. The first command reads
the repository's history, which a shallow clone or a downloaded archive does not hold.

```bash
git show ed2f49f:scripts/lab/expect-second-platform-cat8000v.txt

python3 -m ncv diff fixtures/lab-2026-12-20/second-platform-cat8000v/pre \
  fixtures/lab-2026-12-20/second-platform-cat8000v/post \
  --intent fixtures/lab-2026-12-20/intent-second-platform-cat8000v.yaml \
  --report output/predicted-run

python3 scripts/lab/check_findings.py output/predicted-run/report.json \
  fixtures/lab-2026-12-20/expect-second-platform-cat8000v.txt
```

The first command prints the prediction as it was committed. The second exits 1 with ten
findings. The third compares the two and exits 0. It reads the copy beside the evidence, which
holds the same ten lines under a comment reworded after the run. Whoever makes a commit can set
its time, so GitHub's own record of when [PR #32][p32] was merged is the better proof of the
order.

[c1]: https://github.com/Bryancruzcb/network-change-validator/commit/300f486
[c2]: https://github.com/Bryancruzcb/network-change-validator/commit/7d5ba5a
[c3]: https://github.com/Bryancruzcb/network-change-validator/commit/ed2f49f
[c4]: https://github.com/Bryancruzcb/network-change-validator/commit/8827097
[p16]: https://github.com/Bryancruzcb/network-change-validator/pull/16
[p25]: https://github.com/Bryancruzcb/network-change-validator/pull/25
[p32]: https://github.com/Bryancruzcb/network-change-validator/pull/32
