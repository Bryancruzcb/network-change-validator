# Change validation — `devnet-default-lab-admin-state`

Findings: **3**

| policy | device | path | why |
|---|---|---|---|
| `V_ROUTE` | `R1` | routing.vrfs.`default`.routes.`1.1.1.0/24` | required prefix `1.1.1.0/24` missing from `R1` vrf `default` |
| `V_OPER` | `R1` | interface.`Ethernet0/1`.oper_status | `Ethernet0/1` must be `up`, is `down`; the post snapshot marks it administratively down or deleted |
| `V_OPER` | `R1` | interface.`Tunnel100`.oper_status | `Tunnel100` must be `up`, is `down`; the post snapshot does not mark it administratively down |

Not checked by this intent (not findings, and not a complete list):

- Devices in the snapshots that the intent does not list: none
- Config lines on the intent's devices that differ between the snapshots and that no rule names:
  - `R1`: 1 added, 0 removed
- Interfaces on the intent's devices whose status differs between the snapshots and that no status rule names: none

_ncv 0.1.0, report format 1._
