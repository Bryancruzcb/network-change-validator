# A shared Cisco switch, 2026-12-23

Two captures of one shared Cisco switch, about two minutes apart, sanitized for publishing. The switch is a
virtual Catalyst 9000v that runs IOS XE. Cisco keeps it on for anyone to try, as an always-on DevNet sandbox.
`scripts/lab/run-always-on.sh iosxe` made both from 10:26:50 to 10:30:15 PT on 2026-12-23. The capture times
below are UTC, eight hours ahead.

This is not a run. A run here is one planned change with a capture before it and one after it. Nobody on this
project changed anything on the switch, and nothing was predicted. So the pair is not counted with the runs
in `fixtures/lab-<day>` and `fixtures/srlinux-<day>`.

| Name | What it is | Result |
|---|---|---|
| `first/` | the first capture | against itself, no findings |
| `second/` | the second one | the same data as `first/`, and no findings |
| `intent-always-on-iosxe.yaml` | the checklist, written from `first/` by `scripts/lab/intent_from_snapshot.py` between the two | 4 route rules and 11 interface rules, no neighbor rule |

What these captures add:

- The first Cisco switch `ncv` has read.
- The first device outside a lab this project set up or reserved for itself.
- The second SSH path a capture has gone over. The first led to R3, on 2026-12-22.
- IOS XE on a third kind of image, after IOL and the Catalyst 8000V.

## The switch and the way to it

- The sandbox is the card **Catalyst 9000v Always On** in Cisco's catalog. Its page gives the public host name
  `devnetsandboxiosxec9k.cisco.com` and SSH port 22, and no VPN is needed.
- The switch is shared. Its page says that each user has full admin rights on it. So anyone may have changed
  it before, between, or after these captures, and a capture on another day can hold something else.
- It is virtual: its configuration says `switch 1 provision c9kv-uadp-8p`. The configuration gives IOS XE as
  `version 17.15`, and the card's page and the switch at each login as 17.15.01. It calls itself `CAT9k_AO`.
  `XE`, the name in these files, is the testbed's.
- Collector: `ncv` 0.1.0 at `b5f969d` on `main`, in the lab clone in WSL. Its environment, read after the run,
  holds Genie, Unicon, and pyATS 26.8.
- An NX-OS switch was the first choice. Cisco's catalog, read at about 10:20 PT that morning, showed the card
  **NX-OS Always On** under maintenance, so it could not be started.

## What was done, 10:26 to 10:30 PT

The times are the script's step lines, by the collector's clock.

1. 10:26:50, the port check: open. Then the switch was read once to see what `ncv` can capture. It gave
   interfaces, routes, and the running configuration, 283 lines. Genie returned nothing for OSPF and BGP: all
   but one of the 13 OSPF commands came back empty, and the switch refused 8 of the 9 BGP commands as invalid
   input. `ncv` does not capture a feature that returns nothing, so both were left out.
2. 10:27:26, `first`, with `interface,routing`.
3. 10:27:50, the intent, then `ncv diff first first`: exit 0, no findings. Then a wait of 120 s.
4. 10:29:50, `second`.
5. 10:30:15, `ncv diff first second`: exit 0, no findings. `compare_captures.py`: `hold the same data`, exit 0.

Three SSH sessions in all. Each login landed at `CAT9k_AO#`, and `enable` asked for nothing. The masked extracts
of the three show `enable` and show commands, and no other. The script's own exit number was not written down.
Its log has the step line that the script prints just before it exits 0.

From `captured` in each `SOURCE.json`: UTC, by the collector's clock.

| Capture | XE |
|---|---|
| `first` | 18:27:26 to 18:27:39 |
| `second` | 18:29:51 to 18:30:04 |

The switch's stamp of its last configuration change is 16:59:00 UTC in both, by its own clock. That is before
the script began.

## What the captures hold

- Eleven interfaces. GigabitEthernet0/0, the management port, is `up` with `enabled` true.
  GigabitEthernet1/0/1 to 1/0/8 and Vlan10 are `down` with `enabled` false, and the configuration of each holds
  `shutdown`. Every error counter reads 0.
- Vlan1 is `down` with `enabled` true, and its configuration holds no `shutdown`. So it is down without
  being shut. The captures do not say why. Every port that could carry VLAN 1 is shut, which is the likely
  reason.
- Four routes. The VRF Mgmt-vrf has the default route (`static`), 10.10.20.0/24 (`connected`), and
  10.10.20.66/32 (`local`). The default VRF has ff00::/8 (`local`), IPv6's multicast range, and nothing else.
- No OSPF and no BGP: both files are `{}`, and the configuration has no `router` line.

## What was removed

`scripts/lab/sanitize_capture.py` made these copies on 2026-12-23. Only `config.json` was edited, the same way
in both:

- Four lines: the enable password, the password of the local user `admin`, the key of the TACACS+ server, and
  the name of the user who made the last configuration change. What came before each stays, and the value reads
  `<removed>`.
- The bodies of two certificates, 52 lines in all.

Two more values were taken out by hand, beyond the sanitizer's rules: the address of the TACACS+ server, on the
line ` address ipv4`, and the address of the NTP server, on the line `ntp server`. Both are addresses inside
Cisco's own network, and nothing here needs them. The sanitizer keeps addresses. This is the command, run in
this folder on the sanitizer's output:

    sed -E -i 's/(\\n address ipv4 |\\nntp server )[0-9.]+/\1<removed>/g' first/config.json second/config.json

The host name, the management address and its gateway, the domain name, and Cisco's names for its TACACS+ group
and server stay.

Then every line of every file here was read. No person is named. The two configurations are one text of 233
lines. The `raw/` directory that the collector writes, the script's log, its masked raw answers, and its masked
login extracts are not included.

The two reports the script wrote from the captures before sanitizing are byte for byte the ones built from these
copies. They hold no finding, so `docs/artifacts` has none of this pair. `tests/test_always_on_evidence.py`
replays both comparisons and holds this page to the files.

## What this does not establish

- It is one virtual switch, on one morning, with no OSPF and no BGP. Nothing here is about Catalyst 9000
  hardware or another switch.
- Nothing changed between the captures, so no rule was seen to fail on this image.
- The same data twice does not show that nobody touched the switch. It shows no difference in what `ncv` stores.
- `ncv` reads no switching state: no VLAN table, no spanning tree, no port channel.
- Vlan1 is not a failed link. It is the switch's own interface in VLAN 1.
- Nothing here is about NX-OS, which still has no capture.
