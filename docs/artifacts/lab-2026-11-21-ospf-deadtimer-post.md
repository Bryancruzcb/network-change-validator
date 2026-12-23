# Change validation — `devnet-default-lab-ospf-deadtimer`

Findings: **2**

| policy | device | path | why |
|---|---|---|---|
| `V_ADJ` | `R1` | ospf.neighbors.`2.2.2.2` | required OSPF neighbor `2.2.2.2` must be FULL on `Ethernet0/1` |
| `V_ADJ` | `R2` | ospf.neighbors.`1.1.1.1` | required OSPF neighbor `1.1.1.1` must be FULL on `Ethernet0/1` |

Not checked by this intent (not findings, and not a complete list):

- Devices in the snapshots that the intent does not list: none
- Config lines on the intent's devices that differ between the snapshots and that no rule names:
  - `R1`: 4 added, 0 removed
- Interfaces on the intent's devices whose status differs between the snapshots and that no status rule names: none

_ncv 0.1.0, report format 1._
