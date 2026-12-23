# Change validation — `devnet-default-lab-bgp-vrf`

Findings: **5**

| policy | device | path | why |
|---|---|---|---|
| `V_ADJ` | `R1` | bgp.vrfs.`NCV`.neighbors.`1.1.1.2` | required BGP neighbor `1.1.1.2` must be Established in vrf `NCV` with remote AS `65002` |
| `V_ADJ` | `R2` | bgp.vrfs.`NCV`.neighbors.`1.1.1.1` | required BGP neighbor `1.1.1.1` must be Established in vrf `NCV` with remote AS `65001` |
| `V_ROUTE` | `R1` | routing.vrfs.`NCV`.routes.`1.1.1.0/24` | required prefix `1.1.1.0/24` missing from `R1` vrf `NCV` |
| `V_ROUTE` | `R1` | routing.vrfs.`NCV`.routes.`172.16.102.0/24` | required prefix `172.16.102.0/24` missing from `R1` vrf `NCV` |
| `V_ROUTE` | `R2` | routing.vrfs.`NCV`.routes.`172.16.101.0/24` | required prefix `172.16.101.0/24` missing from `R2` vrf `NCV` |

Not checked by this intent (not findings, and not a complete list):

- Devices in the snapshots that the intent does not list: none
- Config lines on the intent's devices that differ between the snapshots and that no rule names:
  - `R1`: 1 added, 0 removed
- Interfaces on the intent's devices whose status differs between the snapshots and that no status rule names:
  - `R1`: 1
    - `Ethernet0/1.100`: was `up`, is `down`

_ncv 0.1.0, report format 1._
