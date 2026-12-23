# Change validation — `devnet-default-lab-bgp`

Findings: **3**

| policy | device | path | why |
|---|---|---|---|
| `V_ADJ` | `R1` | bgp.neighbors.`1.1.1.2` | required BGP neighbor `1.1.1.2` must be Established in vrf `default` with remote AS `65002` |
| `V_ADJ` | `R2` | bgp.neighbors.`1.1.1.1` | required BGP neighbor `1.1.1.1` must be Established in vrf `default` with remote AS `65001` |
| `V_DRIFT` | `R1` | config.running.must_absent | forbidden line present: `neighbor 1.1.1.2 shutdown` |

Not checked by this intent (not findings, and not a complete list):

- Devices in the snapshots that the intent does not list: none
- Config lines on the intent's devices that differ between the snapshots and that no rule names: none
- Interfaces on the intent's devices whose status differs between the snapshots and that no status rule names: none

_ncv 0.1.0, report format 1._
