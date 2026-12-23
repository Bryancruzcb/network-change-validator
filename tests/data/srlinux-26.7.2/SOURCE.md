# Where these files come from

These are answers of two Nokia SR Linux 26.7.2 containers, saved while the collector was being
written. They are development data for the tests. They are not a recorded run, and nothing in this
repository counts them as lab evidence.

- **When:** 2026-12-23, 04:44 to 04:48 UTC, in a rehearsal of `scripts/lab/srlinux/run-srlinux.sh`.
  The nodes' clocks are in UTC, and so are the times in the files.
- **From:** `ghcr.io/nokia/srlinux:26.7.2`, digest
  `sha256:0096fe3ebcafabb7253492e2060425fe027a168e0e066766d1e85efbb0b48be8`, version
  `v26.7.2-519-g94fbd638fa8`, as srl1 and srl2 of the lab in `scripts/lab/srlinux`.
- **How:** `ncv snapshot --srlinux` wrote them. Each file is one from the capture's `raw/`: the
  results of one question of `REQUESTS` in `src/ncv/srlinux.py`, for one router.
- **Stages:** `pre/` is before the change and `post/` is after srl1's port `ethernet-1/1` was
  disabled. `restored/` holds one file, srl2's interfaces after the port was enabled again. There
  its `ethernet-1/1` counts one received packet with an error, the only nonzero error counter seen
  in that rehearsal.

What was changed after the capture:

- **Interfaces:** each `_interface.json` keeps the records of `ethernet-1/1`, `ethernet-1/2`, `lo0`,
  and `mgmt0`, whole. The other 57 were cut, `lo1` among them. `lo1` is still in the configuration
  and in the routes.
- **Configuration:** the 537 lines that start with `set / acl ` were cut from each `_config.txt`.
  The first line, `set /  !!! ACL rules ...`, is SR Linux's own comment line and introduces lines
  that were cut.
- **Secrets:** `scripts/lab/sanitize_capture.py` replaced three values in each `_config.txt` with
  `<removed>` (the TLS key, the hash of the `linuxadmin` password, and the SNMP community) and
  removed the body of the certificate. All of them were made for a lab that no longer exists.
- **Layout:** the JSON was written again with an indent of 1. No value in a record that stayed was
  changed.

The addresses are the lab's own, the Docker network's `172.20.20.x`, and Docker Desktop's name
server, `192.168.65.7`.
