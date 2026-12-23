# Change validation — `devnet-default-lab-second-platform`

Findings: **10**

| policy | device | path | why |
|---|---|---|---|
| `V_ADJ` | `R1` | ospf.interfaces.`Ethernet0/3`.neighbors.`3.3.3.3` | required OSPF neighbor `3.3.3.3` must be FULL on `Ethernet0/3` |
| `V_ADJ` | `R3` | ospf.interfaces.`GigabitEthernet1`.neighbors.`1.1.1.1` | required OSPF neighbor `1.1.1.1` must be FULL on `GigabitEthernet1` |
| `V_ADJ` | `R1` | bgp.vrfs.`default`.neighbors.`10.1.3.3` | required BGP neighbor `10.1.3.3` must be Established in vrf `default` with remote AS `65003` |
| `V_ADJ` | `R3` | bgp.vrfs.`default`.neighbors.`10.1.3.1` | required BGP neighbor `10.1.3.1` must be Established in vrf `default` with remote AS `65001` |
| `V_ROUTE` | `R1` | routing.vrfs.`default`.routes.`10.1.3.0/24` | required prefix `10.1.3.0/24` missing from `R1` vrf `default` |
| `V_ROUTE` | `R1` | routing.vrfs.`default`.routes.`3.3.3.3/32` | required prefix `3.3.3.3/32` missing from `R1` vrf `default` |
| `V_ROUTE` | `R1` | routing.vrfs.`default`.routes.`172.16.3.0/24` | required prefix `172.16.3.0/24` missing from `R1` vrf `default` |
| `V_ROUTE` | `R3` | routing.vrfs.`default`.routes.`1.1.1.0/24` | required prefix `1.1.1.0/24` missing from `R3` vrf `default` |
| `V_ROUTE` | `R3` | routing.vrfs.`default`.routes.`10.10.10.0/24` | required prefix `10.10.10.0/24` missing from `R3` vrf `default` |
| `V_OPER` | `R1` | interface.`Ethernet0/3`.oper_status | `Ethernet0/3` must be `up`, is `down`; the post snapshot marks it administratively down or deleted |

Not checked by this intent (not findings, and not a complete list):

- Devices in the snapshots that the intent does not list: 1
  - `R2`
- Config lines on the intent's devices that differ between the snapshots and that no rule names:
  - `R1`: 1 added, 0 removed
- Interfaces on the intent's devices whose status differs between the snapshots and that no status rule names: none

_ncv 0.1.0, report format 1._
