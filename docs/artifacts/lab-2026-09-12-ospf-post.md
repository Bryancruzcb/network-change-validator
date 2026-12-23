# Change validation — `devnet-default-lab-ospf`

Findings: **4**

| policy | device | path | why |
|---|---|---|---|
| `V_ADJ` | `R1` | ospf.neighbors.`2.2.2.2` | required OSPF neighbor `2.2.2.2` must be FULL on `Ethernet0/1` |
| `V_ADJ` | `R2` | ospf.neighbors.`1.1.1.1` | required OSPF neighbor `1.1.1.1` must be FULL on `Ethernet0/1` |
| `V_ROUTE` | `R1` | routing.vrfs.`default`.routes.`20.20.20.0/24` | required prefix `20.20.20.0/24` missing from `R1` vrf `default` |
| `V_ROUTE` | `R1` | routing.vrfs.`default`.routes.`1.1.1.0/24` | required prefix `1.1.1.0/24` missing from `R1` vrf `default` |

Not checked by this intent (not findings, and not a complete list):

- Devices in the snapshots that the intent does not list: none
- Config lines on the intent's devices that differ between the snapshots and that no rule names:
  - `R1`: 1 added, 0 removed
- Interfaces on the intent's devices whose status differs between the snapshots and that no status rule names:
  - `R1`: 1
    - `Ethernet0/1`: was `up`, is `down` (a rule checks its counters, not its status)

_ncv 0.1.0, report format 1._
