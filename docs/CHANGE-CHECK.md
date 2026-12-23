# Checking a change in a pull request

The workflow [change-check.yml](../.github/workflows/change-check.yml) runs `ncv diff` on the change
folders a pull request adds or edits, and passes or fails the pull request. It reads saved snapshots
only. It does not connect to a network, take a snapshot, or change a device.

`ci.yml` is a different thing: it tests ncv.

## A change folder

```text
changes/<name>/
  intent.yaml   the rules for this change
  pre/          the snapshot taken before it
  post/         the snapshot taken after it
```

The names `changes`, `intent.yaml`, `pre`, and `post` are fixed. `<name>` is yours, and spaces are
fine. Every folder directly in `changes/` is taken as a change folder, and only those are:
`changes/2027/a/intent.yaml` is read as part of the folder `changes/2027`. Other files in the
folder, such as notes, are ignored, but any change to one of them makes the folder be checked
again. A symbolic link anywhere in the folder is refused.

In this repository, do not name a change folder `build`, `dist`, `output`, or `captures`.
`.gitignore` skips those names, so git would not add the folder and the check would not see it.

[changes/example-synthetic](../changes/example-synthetic/SOURCE.md) is a made-up example that passes.

Snapshots hold device configuration. Remove passwords and keys before you commit one, and do not put
a real network's snapshot in a public repository.

## What the result means

| Folder | The run | Exit code of the script |
|---|---|---|
| no finding | passes: `passed` | 0 |
| a broken rule | fails: `failed`, with the number of findings | 1 |
| no `intent.yaml`, `pre/`, or `post/`, a malformed file, or a link | fails: `could not be checked`, with the reason | 2 |
| no change folder touched | passes: `Nothing to check` | 0 |

When a pull request touches several folders, each has its own line and its own report. If one could
not be checked and another broke a rule, the exit code is 2.

A folder with no `post/` yet fails as `could not be checked`. So a pull request opened before the
change is made stays red until the post snapshot is added.

A snapshot that lacks one of its five files is still compared. A rule that needs the missing data
gives a finding, as it does for `ncv diff` by hand.

A folder that the pull request removes is not checked. Neither is a file placed directly in
`changes/`.

GitHub keeps at most 1 MiB of summary. A report that would not fit is left out, and the summary says
so. A made-up intent with about 9,000 findings gave a report of more than 1 MiB. With thousands of
folders the list of results can pass the limit by itself. The summary is then one line, and the job
log still has a line for each folder.

## Use it in another repository

This has not been tried yet. Add this file to the other repository as
`.github/workflows/change-check.yml`:

```yaml
name: change-check
on:
  pull_request:
permissions:
  contents: read
jobs:
  changes:
    uses: Bryancruzcb/network-change-validator/.github/workflows/change-check.yml@main
```

`main` takes whatever is newest here. Put a full commit hash in its place to keep one version. Your
change folders stay in your repository. ncv comes from this one, at the commit you named.

It runs for the `pull_request` event only. It reads the merge commit GitHub makes for a pull
request. Started by any other event, such as a push, `pull_request_target`, or a merge queue, it
fails and names the event. It does not work on GitHub Enterprise Server, which lacks the
`job.workflow_*` values it uses.

To stop a merge when the check fails, make it a required check in your branch rules. Without that a
red check is only a mark.

## What it cannot tell you

- Whether a snapshot is real, when it was taken, or which network it came from. It compares the
  files it is given.
- Whether the intent asks for enough. An intent with few rules passes easily. Read the "Not checked
  by this intent" part of the report.
- Whether the change caused a finding. ncv judges the post snapshot against the intent.
- Anything while the pull request has a merge conflict. GitHub does not run it then.

## Safety

The repository is public, so a pull request can come from a stranger.

- It uses the `pull_request` event, a token that can only read, and no secrets.
- Folder names and file contents are treated as untrusted. None is part of a shell command. In the
  summary each is a code span. In the log each is a quoted line that the runner does not read as a
  command.
- On a pull request GitHub runs the workflow file as the pull request has it. Someone who edits
  the workflow can make it pass. So this check helps people who mean well, and is no guard against
  someone who does not. Review any change under `.github/`.

## What has been tried

- The script, on made-up pull requests in a layout like the workflow's, on Windows and Linux:
  passing, failing, and unreadable folders, no folder, another event's name, and folder names with
  spaces, quotes, and dashes, and on Linux also newlines and symbolic links.
  `tests/test_check_changes.py` keeps these.
- The workflow's last step by hand on Linux, with its exact command line and an installed copy of
  ncv, on the change that added this check as a pull request of its own. It passed the example, and
  it refused the same checkout when the event was a push.
- The workflow on GitHub, first on 2026-12-22, on this repository's own pull requests. On the one
  that added this check (#42), both checkouts took the pull request's merge commit, the install step
  worked as written, and the last step passed the example. On a later one that touches no change
  folder (#47), it passed and said it had nothing to check. That was read in the runs' logs; how
  GitHub shows the summary was not looked at.
- A run on GitHub that fails, on 2026-12-23, on a pull request made for that and closed unmerged
  (#54). Of its two made-up folders one broke nine rules and one held a snapshot that is not valid
  JSON. The check failed with exit 2, named the first with its count of findings, and named the
  second with the file and the reason.
- Not tried: a call from another repository, and a pull request from a fork.
