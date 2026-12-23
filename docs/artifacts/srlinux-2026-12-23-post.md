# Change validation — `srlinux-two-node-lab`

Findings: **13**

| policy | device | path | why |
|---|---|---|---|
| `V_ADJ` | `srl1` | ospf.interfaces.`ethernet-1/1.0`.neighbors.`2.2.2.2` | required OSPF neighbor `2.2.2.2` must be FULL on `ethernet-1/1.0` |
| `V_ADJ` | `srl2` | ospf.interfaces.`ethernet-1/1.0`.neighbors.`1.1.1.1` | required OSPF neighbor `1.1.1.1` must be FULL on `ethernet-1/1.0` |
| `V_ADJ` | `srl1` | bgp.vrfs.`default`.neighbors.`10.1.12.2` | required BGP neighbor `10.1.12.2` must be Established in vrf `default` with remote AS `65002` |
| `V_ADJ` | `srl2` | bgp.vrfs.`default`.neighbors.`10.1.12.1` | required BGP neighbor `10.1.12.1` must be Established in vrf `default` with remote AS `65001` |
| `V_ROUTE` | `srl1` | routing.vrfs.`default`.routes.`10.1.12.0/24` | required prefix `10.1.12.0/24` missing from `srl1` vrf `default` |
| `V_ROUTE` | `srl1` | routing.vrfs.`default`.routes.`2.2.2.2/32` | required prefix `2.2.2.2/32` missing from `srl1` vrf `default` |
| `V_ROUTE` | `srl1` | routing.vrfs.`default`.routes.`172.16.2.0/24` | required prefix `172.16.2.0/24` missing from `srl1` vrf `default` |
| `V_ROUTE` | `srl2` | routing.vrfs.`default`.routes.`10.1.12.0/24` | required prefix `10.1.12.0/24` missing from `srl2` vrf `default` |
| `V_ROUTE` | `srl2` | routing.vrfs.`default`.routes.`1.1.1.1/32` | required prefix `1.1.1.1/32` missing from `srl2` vrf `default` |
| `V_ROUTE` | `srl2` | routing.vrfs.`default`.routes.`172.16.1.0/24` | required prefix `172.16.1.0/24` missing from `srl2` vrf `default` |
| `V_OPER` | `srl1` | interface.`ethernet-1/1`.oper_status | `ethernet-1/1` must be `up`, is `down`; the post snapshot marks it administratively down or deleted |
| `V_OPER` | `srl2` | interface.`ethernet-1/1`.oper_status | `ethernet-1/1` must be `up`, is `down`; the post snapshot does not mark it administratively down |
| `V_DRIFT` | `srl1` | config.running.must_include | required line missing: `set / interface ethernet-1/1 admin-state enable` |

Not checked by this intent (not findings, and not a complete list):

- Devices in the snapshots that the intent does not list: none
- Config lines on the intent's devices that differ between the snapshots and that no rule names:
  - `srl1`: 1 added, 0 removed
- Interfaces on the intent's devices whose status differs between the snapshots and that no status rule names:
  - `srl1`: 1
    - `ethernet-1/1.0`: was `up`, is `down`
  - `srl2`: 1
    - `ethernet-1/1.0`: was `up`, is `down`

_ncv 0.1.0, report format 1._
