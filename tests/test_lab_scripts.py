"""The lab-side scripts: the sanitizer that produced the published evidence, and the BGP run.

scripts/lab/sanitize_capture.py is what removed the passwords and certificate bodies from
the captures under fixtures/lab-* before they were committed. The first tests pin its rules on
a synthetic config and check that every published config.json is its own fixed point, so the
evidence in the repository is exactly what those rules leave behind. Then come the forms written
from Cisco's command references (of which only `license udi` has met a capture, the Catalyst
8000V R3 of 2026-12-19), each with made-up values and a harmless line beside it, a check that
every rule catches something no other rule does, which stage directories of a run it copies, and
that it refuses a run, a certificate with no `quit` included, before creating anything.

scripts/lab/labctl.py reads router show output to know when a change has taken. The rest pin
its parsers on sample output, and the findings the BGP run's planned change was predicted to
produce, on synthetic snapshots shaped like the 2026-09-12 captures. That prediction was
written before the run; the 2026-09-18 run matched it, and tests/test_lab_evidence.py replays
the real captures. The OSPF dead-timer run, the iBGP run, and the BGP VRF run were prepared the
same way before they ran on 2026-11-21, and in each run the change comparison matched its
prediction. Each recorded prediction stays as made, beside the run's evidence in
fixtures/lab-2026-11-21, and tests/test_lab_evidence.py holds it to the recorded captures.
New captures key OSPF neighbors by interface, so the next run of each script has its own
prediction in scripts/lab/expect-<run>.txt, which the run script checks its report against: the
recorded findings with each OSPF path rewritten to the interface the intent names, as a test
here checks line by line. The predictions are pinned here on synthetic snapshots built through
ncv's own adapter from Genie-shaped data, and the predicted change findings are read from the
file the run script checks. The next tests pin what `labctl.py reset` would send, on the
published configs and on ones built here; tests/test_labctl_commands.py runs the commands on a
fake lab. Then come the SSH testbed example, the read-only probe, and the order of the prepared
SSH path run. After those come the second-platform run, recorded with R3 on IOSv and on Catalyst
8000V: R1's side of the R3 link, the three per-platform intents, the prediction on synthetic
snapshots whose R3 records are shaped as each platform's Genie data writes them, the R3 testbed
example, and the run script's order.
After them, the session script: every name it knows names a script that exists, and every run
script that sources _lib.sh is one of its names, so a new run cannot be forgotten; and every
script here has a row in the README. The last ones hold the README to the code: the runs it
says can capture over SSH, each 2026-11-21 run's prediction table against its expected file,
and each configuration block against the builder that sends it.
"""

from __future__ import annotations

import importlib.util
import json
import math
import re

import pytest
import yaml
from built_captures import STAGES, admin_state

from ncv.cli import main
from ncv.intent import load_intent
from ncv.normalize import normalize_learn
from ncv.report import _not_checked_markdown
from ncv.snapshot import load_snapshot
from ncv.unchecked import not_checked


def _load_script(root, name):
    path = root / "scripts" / "lab" / name
    spec = importlib.util.spec_from_file_location(name.removesuffix(".py"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SYNTHETIC = """hostname R1
enable password 0 lab-enable
enable secret 9 $9$abcdef
username admin privilege 15 password 0 lab-admin
username cisco secret 5 $1$xyz
ip ssh server algorithm authentication password
crypto pki certificate chain TP-self-signed-1
 certificate self-signed 01
  3082 0330 3082 0218
  A003 0201 0202 0101
  \tquit
line con 0
 password lab-console
line vty 0 4
 password 7 0822455D0A16
 login
end
"""

EXPECTED = """hostname R1
enable password 0 <removed>
enable secret 9 <removed>
username admin privilege 15 password 0 <removed>
username cisco secret 5 <removed>
ip ssh server algorithm authentication password
crypto pki certificate chain TP-self-signed-1
 certificate self-signed 01
  <certificate body removed>
  \tquit
line con 0
 password <removed>
line vty 0 4
 password 7 <removed>
 login
end
"""


def test_sanitizer_replaces_passwords_and_certificate_bodies_only(root):
    sanitized, secrets, cert_lines = _load_script(root, "sanitize_capture.py").sanitize(SYNTHETIC)
    assert sanitized == EXPECTED
    assert (secrets, cert_lines) == (6, 2)


def test_published_lab_configs_are_the_sanitizers_fixed_point(root):
    sanitize = _load_script(root, "sanitize_capture.py").sanitize
    configs = sorted((root / "fixtures").glob("lab-*/**/config.json"))
    # 3 stages of 12 runs (4 before 2026-11-21, 4 that day, 1 each on 2026-12-19 and 2026-12-20, 2 on
    # 2026-12-22), then 2026-12-22's link-stop pre and post and r3-ssh console and ssh
    assert len(configs) == 40
    for path in configs:
        for device, record in json.loads(path.read_text(encoding="utf-8")).items():
            sanitized, secrets, _ = sanitize(record["running"])
            assert sanitized == record["running"], f"{path}:{device} would change"
            assert secrets == 0, f"{path}:{device} still has a password line the rules replace"


# NX-OS's documented forms of the two lines an R3 capture will carry that hold the admin
# password or keys derived from it. Invented values; no NX-OS capture exists yet.
NXOS_SYNTHETIC = """hostname R3
username admin password 5 $5$KFLMEN$Lw3x7b3/2EHQ1qs8yaBLnT  role network-admin
snmp-server user admin network-admin auth md5 0x3f0a5e7c1b2d4f60 priv 0x3f0a5e7c1b2d4f60 localizedkey
snmp-server user ops auth sha 0x11aa22bb priv aes-128 0x33cc44dd localizedkey
feature bgp
"""
NXOS_EXPECTED = """hostname R3
username admin password 5 <removed>
snmp-server user admin network-admin auth <removed>
snmp-server user ops auth <removed>
feature bgp
"""


def test_sanitizer_replaces_the_nxos_admin_hash_and_the_snmp_keys_derived_from_it(root):
    sanitized, secrets, cert_lines = _load_script(root, "sanitize_capture.py").sanitize(NXOS_SYNTHETIC)
    assert sanitized == NXOS_EXPECTED
    assert (secrets, cert_lines) == (3, 0)


# One case per form, written from Cisco's command references, with made-up values. Before
# 2026-12-19 no capture had held any of them; the Catalyst 8000V R3 captured that day carried
# `license udi`, and its case below still pins the rule on a made-up serial. A rule's value is
# plaintext, so that the hash and type 7 catch-all cannot stand in for a missing rule. Each config
# is the secret line with the section line it needs, if any.
SECRET_CASES = [
    pytest.param(
        "enable algorithm-type scrypt secret made-up-1\n",
        "enable algorithm-type scrypt secret <removed>\n",
        id="enable algorithm-type",
    ),
    pytest.param(
        "username ops privilege 15 algorithm-type scrypt secret made-up-2\n",
        "username ops privilege 15 algorithm-type scrypt secret <removed>\n",
        id="username algorithm-type",
    ),
    pytest.param(
        "username ops view audit password 0 made-up-3\n",
        "username ops view audit password 0 <removed>\n",
        id="username view",
    ),
    pytest.param(
        "router bgp 65001\n neighbor 192.0.2.2 password made-up-4\n",
        "router bgp 65001\n neighbor 192.0.2.2 password <removed>\n",
        id="bgp neighbor password",
    ),
    pytest.param(
        "key chain OSPF\n key 1\n  key-string made-up-5\n",
        "key chain OSPF\n key 1\n  key-string <removed>\n",
        id="key-string",
    ),
    pytest.param(
        "tacacs-server host 192.0.2.9 key made-up-6\n",
        "tacacs-server host 192.0.2.9 key <removed>\n",
        id="tacacs-server host key",
    ),
    pytest.param(
        'radius-server host 192.0.2.9 key 0 "made-up-7" authentication accounting\n',
        "radius-server host 192.0.2.9 key 0 <removed>\n",
        id="nxos radius-server host key",
    ),
    pytest.param(
        "tacacs server T1\n address ipv4 192.0.2.9\n key made-up-8\n",
        "tacacs server T1\n address ipv4 192.0.2.9\n key <removed>\n",
        id="tacacs server key",
    ),
    pytest.param(
        "radius server R1\n pac key 0 made-up-9\n",
        "radius server R1\n pac key 0 <removed>\n",
        id="radius server pac key",
    ),
    pytest.param(
        "aaa group server tacacs+ G1\n server-private 192.0.2.9 key 0 made-up-10\n",
        "aaa group server tacacs+ G1\n server-private 192.0.2.9 key 0 <removed>\n",
        id="server-private key",
    ),
    pytest.param(
        "aaa server radius dynamic-author\n client 192.0.2.9 server-key made-up-11\n",
        "aaa server radius dynamic-author\n client 192.0.2.9 server-key <removed>\n",
        id="server-key",
    ),
    pytest.param(
        "snmp-server community made-up-12 RO\n",
        "snmp-server community <removed>\n",
        id="snmp community",
    ),
    pytest.param(
        "snmp-server host 192.0.2.9 version 2c made-up-13\n",
        "snmp-server host 192.0.2.9 <removed>\n",
        id="snmp host",
    ),
    pytest.param(
        "snmp mib community-map made-up-14 context C1\n",
        "snmp mib community-map <removed>\n",
        id="snmp community-map",
    ),
    pytest.param(
        "snmp-server user ops ops-group v3 auth sha made-up-15 priv aes 128 made-up-16\n",
        "snmp-server user ops ops-group v3 auth <removed>\n",
        id="ios snmp v3 user",
    ),
    pytest.param(
        "interface Ethernet0/1\n ip ospf authentication-key made-up-17\n",
        "interface Ethernet0/1\n ip ospf authentication-key <removed>\n",
        id="ospf authentication-key",
    ),
    pytest.param(
        "interface Ethernet0/1\n ip ospf message-digest-key 1 md5 made-up-18\n",
        "interface Ethernet0/1\n ip ospf message-digest-key 1 md5 <removed>\n",
        id="ospf message-digest-key",
    ),
    pytest.param(
        "router ospf 1\n area 1 virtual-link 192.0.2.3 message-digest-key 2 md5 made-up-19\n",
        "router ospf 1\n area 1 virtual-link 192.0.2.3 message-digest-key 2 md5 <removed>\n",
        id="ospf virtual-link key",
    ),
    pytest.param(
        "router ospf 1\n  area 0.0.0.1 virtual-link 192.0.2.3\n    authentication-key 0 made-up-20\n",
        "router ospf 1\n  area 0.0.0.1 virtual-link 192.0.2.3\n    authentication-key 0 <removed>\n",
        id="nxos ospf virtual-link key",
    ),
    pytest.param(
        "interface Ethernet0/1\n ipv6 ospf authentication ipsec spi 500 md5 made-up-21\n",
        "interface Ethernet0/1\n ipv6 ospf authentication ipsec spi 500 <removed>\n",
        id="ospfv3 ipsec",
    ),
    pytest.param(
        "ntp authentication-key 1 md5 made-up-22\n",
        "ntp authentication-key 1 md5 <removed>\n",
        id="ntp authentication-key",
    ),
    pytest.param(
        "crypto isakmp key made-up-23 address 192.0.2.9\n",
        "crypto isakmp key <removed>\n",
        id="isakmp key",
    ),
    pytest.param(
        "crypto keyring K1\n pre-shared-key address 192.0.2.9 key made-up-24\n",
        "crypto keyring K1\n pre-shared-key <removed>\n",
        id="keyring pre-shared-key",
    ),
    pytest.param(
        "crypto isakmp client configuration group G1\n key made-up-25\n",
        "crypto isakmp client configuration group G1\n key <removed>\n",
        id="isakmp client group key",
    ),
    pytest.param(
        "interface Serial0/0\n ppp chap password 0 made-up-26\n",
        "interface Serial0/0\n ppp chap password 0 <removed>\n",
        id="ppp chap password",
    ),
    pytest.param(
        "interface Serial0/0\n ppp pap sent-username ops password made-up-27\n",
        "interface Serial0/0\n ppp pap sent-username ops password <removed>\n",
        id="ppp pap password",
    ),
    pytest.param(
        "license udi pid C8000V sn MADEUP0001\n",
        "license udi pid C8000V sn <removed>\n",
        id="license udi",
    ),
    pytest.param(
        "! Last configuration change at 10:00:00 UTC Mon Nov 30 2026 by made-up-user\n",
        "! Last configuration change at 10:00:00 UTC Mon Nov 30 2026 by <removed>\n",
        id="last change by",
    ),
    pytest.param(
        "! NVRAM config last updated at 10:00:00 UTC Mon Nov 30 2026 by made-up-user\n",
        "! NVRAM config last updated at 10:00:00 UTC Mon Nov 30 2026 by <removed>\n",
        id="nvram updated by",
    ),
    # A secret made of digits is no encryption type: a type is one digit.
    pytest.param(
        "crypto isakmp key 24681357 address 192.0.2.9\n",
        "crypto isakmp key <removed>\n",
        id="isakmp key of digits",
    ),
    pytest.param(
        "radius-server key 2468 made-up-28\n",
        "radius-server key <removed>\n",
        id="radius key with a space after digits",
    ),
    pytest.param(
        "radius-server key 24681357 \n",
        "radius-server key <removed>\n",
        id="radius key of digits and a trailing space",
    ),
    # The type a rule keeps, where the references put one before the secret.
    pytest.param(
        "enable secret level 5 0 made-up-29\n",
        "enable secret level 5 0 <removed>\n",
        id="enable level and type",
    ),
    pytest.param(
        "router bgp 65001\n neighbor 192.0.2.2 password 7 made-up-30\n",
        "router bgp 65001\n neighbor 192.0.2.2 password 7 <removed>\n",
        id="bgp neighbor password type",
    ),
    pytest.param(
        "key chain OSPF\n key 1\n  key-string 7 made-up-31\n",
        "key chain OSPF\n key 1\n  key-string 7 <removed>\n",
        id="key-string type",
    ),
    pytest.param(
        "interface Ethernet0/1\n ip ospf authentication-key 7 made-up-32\n",
        "interface Ethernet0/1\n ip ospf authentication-key 7 <removed>\n",
        id="ospf authentication-key type",
    ),
    pytest.param(
        "interface Ethernet0/1\n ip ospf message-digest-key 1 md5 7 made-up-33\n",
        "interface Ethernet0/1\n ip ospf message-digest-key 1 md5 7 <removed>\n",
        id="ospf message-digest-key type after md5",
    ),
    pytest.param(
        "interface Ethernet0/1\n ip ospf message-digest-key 1 0 md5 made-up-34\n",
        "interface Ethernet0/1\n ip ospf message-digest-key 1 0 md5 <removed>\n",
        id="ospf message-digest-key type before md5",
    ),
    pytest.param(
        "router ospf 1\n area 1 virtual-link 192.0.2.3 message-digest-key 2 0 md5 made-up-35\n",
        "router ospf 1\n area 1 virtual-link 192.0.2.3 message-digest-key 2 0 md5 <removed>\n",
        id="ospf virtual-link key type before md5",
    ),
    pytest.param(
        "router ospf 1\n area 1 virtual-link 192.0.2.3 hello-interval 5 authentication-key made-up-36\n",
        "router ospf 1\n area 1 virtual-link 192.0.2.3 hello-interval 5 authentication-key <removed>\n",
        id="ospf virtual-link key after an option",
    ),
    pytest.param(
        "interface Ethernet0/1\n"
        " ipv6 ospf encryption ipsec spi 256 esp aes-cbc 128 made-up-37 sha1 made-up-38\n",
        "interface Ethernet0/1\n ipv6 ospf encryption ipsec spi 256 <removed>\n",
        id="ospfv3 encryption ipsec",
    ),
    pytest.param(
        "crypto isakmp key 6 made-up-39 address 192.0.2.9\n",
        "crypto isakmp key 6 <removed>\n",
        id="isakmp key type",
    ),
    pytest.param(
        "interface Serial0/0\n ppp pap sent-username ops password 7 made-up-40\n",
        "interface Serial0/0\n ppp pap sent-username ops password 7 <removed>\n",
        id="ppp pap password type",
    ),
    pytest.param(
        "aaa server radius dynamic-author\n client 192.0.2.9 server-key 7 made-up-41\n",
        "aaa server radius dynamic-author\n client 192.0.2.9 server-key 7 <removed>\n",
        id="server-key type",
    ),
    # RADIUS key-wrap keys: both on one line, in the old command and in a `radius server` block.
    pytest.param(
        "radius-server host 192.0.2.9 key-wrap encryption-key made-up-42 message-auth-code-key made-up-43\n",
        "radius-server host 192.0.2.9 key-wrap encryption-key <removed>\n",
        id="radius-server key-wrap",
    ),
    pytest.param(
        "radius server R1\n"
        " key-wrap encryption-key 0 made-up-44 message-auth-code-key 0 made-up-45 format ascii\n",
        "radius server R1\n key-wrap encryption-key 0 <removed>\n",
        id="radius server key-wrap",
    ),
    # A key whose last letters are `key`, with NX-OS's options after it: the first `key` word
    # on the line is the keyword.
    pytest.param(
        "radius-server host 192.0.2.9 key made-up-monkey authentication accounting\n",
        "radius-server host 192.0.2.9 key <removed>\n",
        id="radius key ending in key",
    ),
    pytest.param(
        "snmp-server mib community-map made-up-46 context C1\n",
        "snmp-server mib community-map <removed>\n",
        id="nxos snmp community-map",
    ),
    # NX-OS's `snmp-server host` line with a community after the source interface, and its
    # line with the community alone.
    pytest.param(
        "snmp-server host 192.0.2.1 source-interface mgmt0 traps version 2c made-up-47\n",
        "snmp-server host 192.0.2.1 <removed>\n",
        id="nxos snmp host community after source-interface",
    ),
    pytest.param(
        "snmp-server host 192.0.2.1 made-up-48 udp-port 162\n",
        "snmp-server host 192.0.2.1 <removed>\n",
        id="nxos snmp host bare community",
    ),
    # Not forms NX-OS's references give: a word after a one-word interface, here one made of
    # digits, and a word that is no number after an interface name. Each line is replaced.
    pytest.param(
        "snmp-server host 192.0.2.1 source-interface mgmt0 24681357\n",
        "snmp-server host 192.0.2.1 <removed>\n",
        id="nxos snmp host word after source-interface",
    ),
    pytest.param(
        "snmp-server host 192.0.2.1 source-interface ethernet made-up-74\n",
        "snmp-server host 192.0.2.1 <removed>\n",
        id="nxos snmp host word after an interface name",
    ),
    # First-hop redundancy: the key after `key-string` in the middle of a line, and the text
    # password with and without the word `text`.
    pytest.param(
        "interface Ethernet0/1\n standby 1 authentication md5 key-string made-up-49 timeout 30\n",
        "interface Ethernet0/1\n standby 1 authentication md5 key-string <removed>\n",
        id="hsrp md5 key-string",
    ),
    pytest.param(
        "interface Ethernet0/1\n standby 1 authentication text made-up-50\n",
        "interface Ethernet0/1\n standby 1 authentication text <removed>\n",
        id="hsrp text",
    ),
    pytest.param(
        "interface Ethernet0/1\n standby authentication made-up-51\n",
        "interface Ethernet0/1\n standby authentication <removed>\n",
        id="hsrp group 0 without text",
    ),
    pytest.param(
        "interface Ethernet0/1\n vrrp 1 authentication made-up-52\n",
        "interface Ethernet0/1\n vrrp 1 authentication <removed>\n",
        id="vrrp without text",
    ),
    pytest.param(
        "interface Ethernet0/1\n glbp 10 authentication text made-up-53\n",
        "interface Ethernet0/1\n glbp 10 authentication text <removed>\n",
        id="glbp text",
    ),
    pytest.param(
        "interface Ethernet0/1\n vrrp 1 authentication md5-made-up-72\n",
        "interface Ethernet0/1\n vrrp 1 authentication <removed>\n",
        id="vrrp password that starts with md5",
    ),
    pytest.param(
        "interface Ethernet0/1\n standby 2 authentication text\n",
        "interface Ethernet0/1\n standby 2 authentication <removed>\n",
        id="hsrp password that is the word text",
    ),
    pytest.param(
        "interface Vlan10\n  hsrp 10\n    authentication text made-up-54\n",
        "interface Vlan10\n  hsrp 10\n    authentication text <removed>\n",
        id="nxos hsrp text",
    ),
    pytest.param(
        "interface Vlan10\n  hsrp 10\n"
        "    authentication md5 key-string 0 made-up-55 compatibility timeout 1\n",
        "interface Vlan10\n  hsrp 10\n    authentication md5 key-string 0 <removed>\n",
        id="nxos hsrp md5 key-string",
    ),
    # An IKEv2 profile's own key and passwords, and an Easy VPN client's.
    pytest.param(
        "crypto ikev2 profile P1\n authentication local pre-share key made-up-56\n",
        "crypto ikev2 profile P1\n authentication local pre-share key <removed>\n",
        id="ikev2 profile pre-share key",
    ),
    pytest.param(
        "crypto ikev2 profile P1\n authentication remote pre-share key 0 made-up-57\n",
        "crypto ikev2 profile P1\n authentication remote pre-share key 0 <removed>\n",
        id="ikev2 profile pre-share key type",
    ),
    pytest.param(
        "crypto ikev2 profile P1\n authentication local eap mschapv2 username ops password 0 made-up-58\n",
        "crypto ikev2 profile P1\n authentication local eap mschapv2 username ops password 0 <removed>\n",
        id="ikev2 profile eap password",
    ),
    pytest.param(
        "crypto ikev2 profile P1\n keyring aaa L1 name-mangler M1 password made-up-59\n",
        "crypto ikev2 profile P1\n keyring aaa L1 name-mangler M1 password <removed>\n",
        id="ikev2 profile keyring aaa password",
    ),
    pytest.param(
        "crypto ipsec client ezvpn E1\n connect auto\n group G1 key made-up-60\n mode client\n",
        "crypto ipsec client ezvpn E1\n connect auto\n group G1 key <removed>\n mode client\n",
        id="easy vpn group key",
    ),
    pytest.param(
        "crypto ipsec client ezvpn E1\n username ops password  0 made-up-61\n",
        "crypto ipsec client ezvpn E1\n username ops password <removed>\n",
        id="easy vpn username password",
    ),
    pytest.param(
        "aaa server radius dynamic-author\n client 192.0.2.9 key made-up-62\n",
        "aaa server radius dynamic-author\n client 192.0.2.9 key <removed>\n",
        id="dynamic-author client key",
    ),
    pytest.param(
        "aaa server radius dynamic-author\n client 192.0.2.9 vrf V1 key 7 made-up-63\n",
        "aaa server radius dynamic-author\n client 192.0.2.9 vrf V1 key 7 <removed>\n",
        id="dynamic-author client key after a vrf",
    ),
    pytest.param(
        "crypto ipsec client ezvpn E1\n group G1 key 6 made-up-64\n",
        "crypto ipsec client ezvpn E1\n group G1 key <removed>\n",
        id="easy vpn group key keeps no type",
    ),
    # A RADIUS proxy's keys: its own, and each client's one level down.
    pytest.param(
        "aaa server radius proxy\n key made-up-65\n",
        "aaa server radius proxy\n key <removed>\n",
        id="radius proxy key",
    ),
    pytest.param(
        "aaa server radius proxy\n client 192.0.2.9\n  key 7 made-up-66\n",
        "aaa server radius proxy\n client 192.0.2.9\n  key 7 <removed>\n",
        id="radius proxy client key",
    ),
    # A section that is not the config's first line.
    pytest.param(
        "hostname R1\ntacacs server T1\n key made-up-67\n",
        "hostname R1\ntacacs server T1\n key <removed>\n",
        id="section after another line",
    ),
    # Key numbers of two digits.
    pytest.param(
        "interface Ethernet0/1\n ip ospf message-digest-key 10 md5 made-up-68\n",
        "interface Ethernet0/1\n ip ospf message-digest-key 10 md5 <removed>\n",
        id="ospf message-digest-key 10",
    ),
    pytest.param(
        "router ospf 1\n area 1 virtual-link 192.0.2.3 message-digest-key 12 md5 made-up-69\n",
        "router ospf 1\n area 1 virtual-link 192.0.2.3 message-digest-key 12 md5 <removed>\n",
        id="ospf virtual-link key 12",
    ),
    pytest.param(
        "router ospf 1\n  area 0.0.0.1 virtual-link 192.0.2.3\n    message-digest-key 12 md5 0 made-up-70\n",
        "router ospf 1\n  area 0.0.0.1 virtual-link 192.0.2.3\n    message-digest-key 12 md5 0 <removed>\n",
        id="nxos ospf virtual-link key 12",
    ),
    pytest.param(
        "ntp authentication-key 10 md5 made-up-71\n",
        "ntp authentication-key 10 md5 <removed>\n",
        id="ntp authentication-key 10",
    ),
    # A password with spaces that holds the word `secret`: the first keyword on the line counts.
    pytest.param(
        "username ops password 0 made up secret words\n",
        "username ops password 0 <removed>\n",
        id="username password holding the word secret",
    ),
    pytest.param(
        "enable password 0 made up secret words\n",
        "enable password 0 <removed>\n",
        id="enable password holding the word secret",
    ),
    # NX-OS forms the first capture of a shared sandbox may hold, and their IOS twins. A public key is no
    # secret, but its comment and a certificate's distinguished name can name a person, and so can the
    # SNMP contact.
    pytest.param(
        "username ops sshkey ssh-rsa AAAAmade-up-80 made.up@example.com\n",
        "username ops sshkey <removed>\n",
        id="nxos username sshkey",
    ),
    pytest.param(
        "username ops sshkey2 ssh-ed25519 AAAAmade-up-81 made.up@example.com\n",
        "username ops sshkey2 <removed>\n",
        id="nxos username sshkey2",
    ),
    pytest.param(
        'username ops ssh-cert-dn "/O=Example/CN=Made Up" rsa\n',
        "username ops ssh-cert-dn <removed>\n",
        id="nxos username ssh-cert-dn",
    ),
    pytest.param(
        "ip ssh pubkey-chain\n  username ops\n   key-hash ssh-rsa 0123456789ABCDEF made.up@example.com\n",
        "ip ssh pubkey-chain\n  username ops\n   key-hash ssh-rsa <removed>\n",
        id="ssh pubkey-chain key-hash",
    ),
    pytest.param(
        "key chain K1 macsec\n  key 01\n"
        "    key-octet-string made-up-82 cryptographic-algorithm AES_256_CMAC\n",
        "key chain K1 macsec\n  key 01\n    key-octet-string <removed>\n",
        id="nxos macsec key-octet-string",
    ),
    pytest.param(
        "key chain K1 macsec\n  key 01\n    key-octet-string 7 made-up-83\n",
        "key chain K1 macsec\n  key 01\n    key-octet-string 7 <removed>\n",
        id="nxos macsec key-octet-string type",
    ),
    pytest.param(
        'ldap-server host 192.0.2.9 rootDN "cn=made up,dc=example" password made-up-84 port 389\n',
        'ldap-server host 192.0.2.9 rootDN "cn=made up,dc=example" password <removed>\n',
        id="nxos ldap-server password",
    ),
    pytest.param(
        "ldap-server host 192.0.2.9 rootDN cn=ops password 7 made-up-85\n",
        "ldap-server host 192.0.2.9 rootDN cn=ops password 7 <removed>\n",
        id="nxos ldap-server password type",
    ),
    pytest.param("vtp password made-up-86\n", "vtp password <removed>\n", id="vtp password"),
    pytest.param(
        "snmp-server contact Made Up, made.up@example.com\n",
        "snmp-server contact <removed>\n",
        id="snmp contact",
    ),
    pytest.param(
        "interface Ethernet1/1\n  ip pim hello-authentication ah-md5 made-up-87\n",
        "interface Ethernet1/1\n  ip pim hello-authentication ah-md5 <removed>\n",
        id="nxos pim hello authentication",
    ),
    pytest.param(
        "interface Ethernet1/1\n  ip pim hello-authentication ah-md5 3 a667d47acc18ea6b\n",
        "interface Ethernet1/1\n  ip pim hello-authentication ah-md5 3 <removed>\n",
        id="nxos pim hello authentication type",
    ),
    pytest.param(
        "ip msdp password 192.0.2.9 3 a667d47acc18ea6b\n",
        "ip msdp password 192.0.2.9 3 <removed>\n",
        id="nxos msdp password",
    ),
    pytest.param(
        "vrf context V1\n  ip msdp password 192.0.2.9 made-up-88\n",
        "vrf context V1\n  ip msdp password 192.0.2.9 <removed>\n",
        id="nxos msdp password in a vrf",
    ),
    pytest.param(
        "ip msdp vrf V1 password peer 192.0.2.9 0 made-up-89\n",
        "ip msdp vrf V1 password peer 192.0.2.9 0 <removed>\n",
        id="msdp password peer",
    ),
    # The catch-all, under a keyword no rule names.
    pytest.param(
        "made-up-feature secret 9 $9$madeup$madeupmadeup\n",
        "made-up-feature secret 9 <removed>\n",
        id="catch-all hash",
    ),
    pytest.param(
        "made-up-feature key 7 0822455D0A16 retries 3\n",
        "made-up-feature key 7 <removed> retries 3\n",
        id="catch-all type 7",
    ),
    pytest.param(
        "made-up-feature key 7 070c285f4d06\n",
        "made-up-feature key 7 <removed>\n",
        id="catch-all lowercase type 7",
    ),
    pytest.param(
        'made-up-feature key 7 "madeup"\n',
        "made-up-feature key 7 <removed>\n",
        id="catch-all quoted type 7",
    ),
    pytest.param(
        "made-up-feature key 6 MadeUp_Value[XYZ`AAB\n",
        "made-up-feature key 6 <removed>\n",
        id="catch-all type 6",
    ),
    pytest.param(
        "made-up-feature key 6 Made\\Up]Value^AAB retries 3\n",
        "made-up-feature key 6 <removed> retries 3\n",
        id="catch-all type 6 with the other punctuation",
    ),
    pytest.param(
        'made-up-feature key 6 "MadeUp/Base64+Value=="\n',
        "made-up-feature key 6 <removed>\n",
        id="catch-all quoted type 6",
    ),
    pytest.param(
        'made-up-feature secret "$5$madeup$madeupmadeup" role ops\n',
        'made-up-feature secret "<removed>" role ops\n',
        id="catch-all quoted hash",
    ),
    pytest.param(
        "made-up-feature secret 9 $14$madeup$madeupmadeup\n",
        "made-up-feature secret 9 <removed>\n",
        id="catch-all hash with a two-digit id",
    ),
    # Type 7 strings that start with 10 and with 15: the word `madeup` under those two salts.
    pytest.param(
        "made-up-feature key 7 1043081D000202\n",
        "made-up-feature key 7 <removed>\n",
        id="catch-all type 7 starting with 10",
    ),
    pytest.param(
        "made-up-feature key 7 151F0A08013F3B\n",
        "made-up-feature key 7 <removed>\n",
        id="catch-all type 7 starting with 15",
    ),
]

# A line beside each form that holds no secret, in the same section, left exactly as it is.
HARMLESS_CASES = [
    pytest.param("enable algorithm-type scrypt\n", id="enable algorithm-type"),
    pytest.param("username ops privilege 15 view audit nopassword\n", id="username nopassword"),
    pytest.param("router bgp 65001\n neighbor 192.0.2.2 remote-as 65002\n", id="bgp neighbor"),
    pytest.param(
        "key chain OSPF\n key 1\n  cryptographic-algorithm hmac-sha-256\n  accept-lifetime infinite\n",
        id="key chain key id",
    ),
    pytest.param("tacacs-server directed-request\ntacacs-server timeout 5\n", id="tacacs-server"),
    pytest.param("radius-server dead-criteria time 5 tries 3\n", id="radius-server"),
    pytest.param("tacacs server T1\n address ipv4 192.0.2.9\n timeout 5\n", id="tacacs server"),
    pytest.param("aaa group server tacacs+ G1\n server name T1\n", id="aaa group server"),
    pytest.param("aaa server radius dynamic-author\n port 3799\n", id="dynamic-author"),
    pytest.param("snmp-server location lab\nsnmp-server enable traps\n", id="snmp"),
    pytest.param("snmp-server user ops ops-group v3\n", id="snmp v3 user without auth"),
    pytest.param(
        "interface Ethernet0/1\n ip ospf authentication message-digest\n"
        " ip ospf authentication key-chain OSPF\n",
        id="ospf authentication",
    ),
    pytest.param("router ospf 1\n area 1 virtual-link 192.0.2.3 hello-interval 5\n", id="ospf virtual-link"),
    pytest.param("ntp authenticate\nntp trusted-key 1\nntp server 192.0.2.1 key 1\n", id="ntp"),
    pytest.param("crypto isakmp policy 10\n authentication pre-share\n", id="isakmp policy"),
    pytest.param("crypto ikev2 keyring K2\n peer P1\n  address 192.0.2.9\n", id="ikev2 keyring"),
    pytest.param("interface Serial0/0\n ppp authentication chap\n ppp chap hostname ops\n", id="ppp"),
    pytest.param(
        "crypto pki trustpoint TP-1\n enrollment terminal\n revocation-check none\n", id="trustpoint"
    ),
    pytest.param("license boot level network-advantage\n", id="license boot"),
    pytest.param("! Last configuration change at 10:00:00 UTC Mon Nov 30 2026\n", id="last change"),
    pytest.param(
        "random-detect precedence 7 1000 2000\nspanning-tree vlan 7 priority 4096\n"
        "ip route 0.0.0.0 0.0.0.0 Ethernet0/7 1000\n description uplink 7 0A\n",
        id="catch-all near misses",
    ),
    # What each part of a catch-all pattern is there to leave alone: a hex word or a quoted word
    # with no ` 7 ` or ` 6 ` before it, a word after ` 7 ` that starts above 15, has an odd
    # length, or runs on into other characters, and a word after ` 6 ` that does not end in AAB.
    pytest.param(
        "interface Ethernet0/1\n description port 12AB\n description to-LABAAB\n"
        ' description "uplink to R2"\n description "MadeUpLabelOfTwentyPlusLetters"\n',
        id="catch-all shapes with no type before them",
    ),
    pytest.param(
        "made-up-feature 7 16ABCD\nmade-up-feature 7 08ABC\nmade-up-feature 7 12ABCDx\n"
        "ip prefix-list P1 seq 6 permit 192.0.2.0/24\nmade-up-feature 6 LABAABx\n"
        "made-up-feature 17 0822455D0A16\nmade-up-feature 16 MadeUpAAB\n",
        id="catch-all words after a type that are no secret",
    ),
    pytest.param(
        'event manager applet A1\n action 6 cli command "show version"\n action 7 syslog msg "made up"\n',
        id="quoted text after a step number",
    ),
    pytest.param("password encryption aes\nservice password-encryption\n", id="global password lines"),
    pytest.param(
        "snmp-server community\nsnmp-server host 192.0.2.9\ncrypto isakmp key\n", id="a rule's words alone"
    ),
    # NX-OS's `snmp-server host` lines that hold no community.
    pytest.param(
        "snmp-server host 192.0.2.1 use-vrf management\n"
        "snmp-server host 192.0.2.1 use_vrf default udp-port 162\n"
        "snmp-server host 192.0.2.1 filter-vrf blue\nsnmp-server host 192.0.2.1 source-interface mgmt0\n"
        "snmp-server host 192.0.2.1 source-interface ethernet 1/2 udp-port 162\n"
        "snmp-server host 192.0.2.1 source-interface Ethernet1/2 use-vrf blue\n"
        "snmp-server host 192.0.2.1 source-interface mgmt0 use_vrf blue\n",
        id="nxos snmp host vrf and source interface",
    ),
    # After a 6, a short quoted word and a long quoted text with spaces are no NX-OS type 6 string.
    pytest.param(
        'snmp-server location Building 6 "North wing"\ninterface Ethernet0/1\n description rack 6 "east"\n'
        ' description rack 6 "a long quoted label for this port"\n',
        id="quoted text after a 6",
    ),
    # A key chain after a server block: its `key 1` is read under its own section line.
    pytest.param("tacacs server T1\n timeout 5\nkey chain K1\n key 1\n", id="key chain after a server block"),
    pytest.param(
        "snmp-server user ops network-operator\nsnmp-server user ops enforcePriv\n"
        "snmp-server user ops use-ipv4acl A1\nsnmp-server context C1 vrf blue\n",
        id="nxos snmp user without auth",
    ),
    # First-hop redundancy lines that name a key chain or hold no password, and other commands
    # that start with `authentication`.
    pytest.param(
        "interface Ethernet0/1\n standby 1 ip 192.0.2.1\n standby 1 authentication md5 key-chain K1\n"
        " vrrp 1 authentication md5 key-chain K1\n glbp 2 authentication md5 key-chain K1\n"
        " standby version 2\n",
        id="first-hop key chains",
    ),
    pytest.param(
        "interface Vlan10\n  hsrp 10\n    authentication md5 key-chain K1\n    ip 192.0.2.1\n",
        id="nxos hsrp key chain",
    ),
    pytest.param(
        "interface Ethernet0/1\n authentication port-control auto\n authentication order dot1x mab\n",
        id="port authentication",
    ),
    pytest.param(
        "crypto ikev2 profile P1\n match identity remote address 192.0.2.9 255.255.255.255\n"
        " authentication local pre-share\n authentication remote rsa-sig\n keyring local K1\n",
        id="ikev2 profile",
    ),
    pytest.param(
        "crypto ipsec client ezvpn E1\n connect auto\n mode client\n peer 192.0.2.9\n", id="easy vpn client"
    ),
    pytest.param(
        "aaa server radius dynamic-author\n client 192.0.2.9\n ignore server-key\n auth-type any\n",
        id="dynamic-author client",
    ),
    pytest.param("aaa group server radius G1\n key-wrap enable\n", id="key-wrap enable"),
    # Beside the forms for the first capture of a shared sandbox.
    pytest.param(
        "username ops passphrase  lifetime 99999 warntime 14 gracetime 3\nusername ops shelltype bash\n"
        "username ops role network-operator\n",
        id="nxos username lines without a key",
    ),
    pytest.param("key chain K1 macsec\n  key 01\nkey-chain macsec-psk no-show\n", id="nxos macsec key chain"),
    pytest.param(
        "ldap-server deadtime 5\nldap-server host 192.0.2.9 enable-ssl\n"
        "ldap-server host 192.0.2.9 port 389 timeout 5\n",
        id="nxos ldap-server",
    ),
    pytest.param("vtp domain example\nvtp version 2\nvtp mode transparent\n", id="vtp"),
    pytest.param(
        "interface Ethernet1/1\n  ip pim sparse-mode\n  ip pim hello-authentication keychain K1\n"
        "ip msdp keychain 192.0.2.9 K1\nip msdp peer 192.0.2.9 connect-source loopback0\n",
        id="nxos pim and msdp key chains",
    ),
    # An indented line that starts with `certificate` outside a certificate chain (made up).
    pytest.param(
        "crypto pki trustpoint TP-1\n certificate made-up-option\n", id="certificate word outside a chain"
    ),
]

ENROLLED = """crypto pki certificate chain TP-1
 certificate 3A0000001E
  30820330 30820218 A0030201
  02020101
  \tquit
 certificate ca 01
  3082 0330
  \tquit
"""
ENROLLED_EXPECTED = """crypto pki certificate chain TP-1
 certificate 3A0000001E
  <certificate body removed>
  \tquit
 certificate ca 01
  <certificate body removed>
  \tquit
"""


@pytest.mark.parametrize(("config", "expected"), SECRET_CASES)
def test_sanitizer_replaces_each_secret_form(root, config, expected):
    sanitize = _load_script(root, "sanitize_capture.py").sanitize
    assert sanitize(config) == (expected, 1, 0)
    assert sanitize(expected) == (expected, 0, 0)  # its own output is a fixed point


@pytest.mark.parametrize("config", HARMLESS_CASES)
def test_sanitizer_leaves_the_harmless_line_beside_each_form(root, config):
    assert _load_script(root, "sanitize_capture.py").sanitize(config) == (config, 0, 0)


def test_sanitizer_removes_an_enrolled_certificate_body(root):
    sanitize = _load_script(root, "sanitize_capture.py").sanitize
    assert sanitize(ENROLLED) == (ENROLLED_EXPECTED, 0, 3)
    assert sanitize(ENROLLED_EXPECTED) == (ENROLLED_EXPECTED, 0, 0)


# The other section lines that hold certificates: the older `crypto ca` spelling, a trustpool,
# and a section line the script does not know (made up), under which `certificate self-signed`
# and `certificate ca` still start a body.
CERTIFICATE_STARTS = [
    pytest.param("crypto ca certificate chain TP-1\n certificate 3A0000001E\n", id="crypto ca chain"),
    pytest.param("crypto pki certificate pool\n certificate ca 01\n", id="trustpool"),
    pytest.param("crypto made-up section\n certificate self-signed 01\n", id="self-signed elsewhere"),
    pytest.param("crypto made-up section\n certificate ca 01\n", id="ca elsewhere"),
]


@pytest.mark.parametrize("start", CERTIFICATE_STARTS)
def test_sanitizer_removes_a_certificate_body_under_each_section_line(root, start):
    sanitize = _load_script(root, "sanitize_capture.py").sanitize
    expected = start + "  <certificate body removed>\n  \tquit\n"
    assert sanitize(start + "  30820330 30820218\n  A0030201\n  \tquit\n") == (expected, 0, 2)
    assert sanitize(expected) == (expected, 0, 0)


# SR Linux's forms, as `info flat from running` of a 26.7.2 container writes them, with made-up
# values. The marks `$y$`, `$aes1$`, and `$ar2$` are the ones it used.
SRLINUX_SYNTHETIC = """set / system tls profile clab-profile key $aes1$madeup1$madeup2==
set / system tls profile clab-profile certificate "-----BEGIN CERTIFICATE-----
MIIBmadeup1
MIIBmadeup2=
-----END CERTIFICATE-----
"
set / system tls profile clab-profile authenticate-client false
set / system aaa authentication linuxadmin-user password $y$j9T$madeup3
set / system aaa authentication admin-user password $ar2$madeup4==
set / system snmp access-group g community-entry c community "$aes1$madeup5$madeup6=="
set / system name host-name srl1
"""
SRLINUX_EXPECTED = """set / system tls profile clab-profile key <removed>
set / system tls profile clab-profile certificate "-----BEGIN CERTIFICATE-----
  <certificate body removed>
-----END CERTIFICATE-----
"
set / system tls profile clab-profile authenticate-client false
set / system aaa authentication linuxadmin-user password <removed>
set / system aaa authentication admin-user password <removed>
set / system snmp access-group g community-entry c community "<removed>"
set / system name host-name srl1
"""


def test_sanitizer_removes_sr_linuxs_marked_hashes_and_its_pem_blocks(root):
    sanitize = _load_script(root, "sanitize_capture.py").sanitize
    assert sanitize(SRLINUX_SYNTHETIC) == (SRLINUX_EXPECTED, 4, 2)
    assert sanitize(SRLINUX_EXPECTED) == (SRLINUX_EXPECTED, 0, 0)


BEGIN, END = "-----BEGIN PRIVATE KEY-----", "-----END PRIVATE KEY-----"
GONE = "  <certificate body removed>"


@pytest.mark.parametrize(
    ("config", "expected", "secrets", "cert_lines"),
    [
        pytest.param(
            f'set / a key "{BEGIN}made-up{END}"\n',
            f'set / a key "{BEGIN}<removed>{END}"\n',
            1,
            0,
            id="one line",
        ),
        pytest.param(
            f'key "{BEGIN}made-up-1\nmade-up-2{END}"\n',
            f'key "{BEGIN}\n{GONE}\n{END}"\n',
            0,
            2,
            id="on both markers",
        ),
        pytest.param(
            f"{BEGIN}\nmade-up-1\n{END} {BEGIN}\nmade-up-2\n{END}\n",
            f"{BEGIN}\n{GONE}\n{END} {BEGIN}\n{GONE}\n{END}\n",
            0,
            2,
            id="a block that starts where another ends",
        ),
        pytest.param(
            f"{BEGIN}\nmade-up\n  {END} the rest\n",
            f"{BEGIN}\n{GONE}\n  {END} the rest\n",
            0,
            1,
            id="indented end marker",
        ),
        pytest.param(
            f'a "{BEGIN}made-up-1{END}" b "{BEGIN}made-up-2\nmade-up-3\n{END}"\n',
            f'a "{BEGIN}<removed>{END}" b "{BEGIN}\n{GONE}\n{END}"\n',
            1,
            2,
            id="a whole block and the start of another on one line",
        ),
    ],
)
def test_sanitizer_keeps_the_pem_markers_and_nothing_between_them(
    root, config, expected, secrets, cert_lines
):
    """Made-up blocks."""
    sanitize = _load_script(root, "sanitize_capture.py").sanitize
    assert sanitize(config) == (expected, secrets, cert_lines)
    assert sanitize(expected) == (expected, 0, 0)


def test_sanitizer_still_redacts_what_follows_a_pem_end_marker(root):
    """The rest of that line is config again, so the rules read it. Made up."""
    config = f"{BEGIN}\nmade-up-1\n{END} key $aes1$made-up-2\nenable password 0 made-up-3\n"
    expected = f"{BEGIN}\n{GONE}\n{END} key <removed>\nenable password 0 <removed>\n"
    assert _load_script(root, "sanitize_capture.py").sanitize(config) == (expected, 2, 1)


@pytest.mark.parametrize(
    ("table", "count"), [("RULES", 34), ("SECTION_RULES", 4), ("CATCH_ALL", 4)], ids=lambda value: str(value)
)
def test_every_rule_is_the_only_one_to_catch_some_case(root, table, count):
    """Each rule, left out alone, lets at least one case through, so none rides on another."""
    rows = getattr(_load_script(root, "sanitize_capture.py"), table)
    assert len(rows) == count
    cases = [(case.values[0], case.values[1]) for case in SECRET_CASES]
    cases += [(SYNTHETIC, EXPECTED), (NXOS_SYNTHETIC, NXOS_EXPECTED)]
    cases += [(SRLINUX_SYNTHETIC, SRLINUX_EXPECTED)]
    for index in range(count):
        mutant = _load_script(root, "sanitize_capture.py")
        setattr(mutant, table, rows[:index] + rows[index + 1 :])
        leaked = [config for config, expected in cases if mutant.sanitize(config)[0] != expected]
        assert leaked, f"{table}[{index}] catches nothing the other rules miss"


@pytest.mark.parametrize(
    ("config", "message"),
    [
        (
            "crypto pki certificate chain TP-1\n certificate 3A0000001E\n  30820330 A0030201\n",
            "the certificate on line 2 has no quit before the config ends",
        ),
        (
            "crypto pki certificate chain TP-1\n certificate ca 01\n  3082 0330\n"
            "line con 0\n password made-up\n",
            "the certificate on line 2 has no quit before line 4",
        ),
        (
            'set / a b\nset / a key "-----BEGIN PRIVATE KEY-----\n3082made-up\nset / c password made-up\n',
            "the PEM block on line 2 has no end before the config ends",
        ),
    ],
    ids=["cut at the end", "cut before the next section", "PEM block with no end"],
)
def test_sanitizer_refuses_a_certificate_with_no_quit(root, tmp_path, capsys, config, message):
    sanitizer = _load_script(root, "sanitize_capture.py")
    with pytest.raises(sanitizer.CertificateCut) as raised:
        sanitizer.sanitize(config)
    assert str(raised.value) == message
    run = _capture(tmp_path / "run", ("pre", "post", "restored"))
    (run / "post" / "config.json").write_text(json.dumps({"R2": {"running": config}}), encoding="utf-8")
    dst = tmp_path / "published"
    assert sanitizer.main(["sanitize_capture.py", str(run), str(dst)]) == 2
    out = capsys.readouterr().out
    assert out == f"sanitize_capture.py: post/R2: {message}\n"
    assert "3082" not in out and "made-up" not in out
    assert not dst.exists()


def _capture(run, stages):
    """A run directory as a capture leaves it: each stage with its six files, its running configs
    holding SYNTHETIC, and a raw/ the sanitizer leaves behind. SOURCE.json holds made-up capture
    times, and interface.json a record with an admin state."""
    port = {"oper_status": "down", "enabled": False, "in_errors": 0, "crc": 0}
    times = {"start": "2026-12-24T04:05:42+00:00", "end": "2026-12-24T04:06:12+00:00"}
    sections = {
        "SOURCE.json": {"captured": {"R1": times}},
        "bgp.json": {},
        "interface.json": {"R1": {"interfaces": {"Ethernet0/3": port}}},
        "ospf.json": {},
        "routing.json": {},
    }
    for stage in stages:
        (run / stage / "raw").mkdir(parents=True)
        (run / stage / "raw" / "R1_config.txt").write_text(SYNTHETIC, encoding="utf-8")
        for name, data in sections.items():
            (run / stage / name).write_text(json.dumps({"stage": stage, **data}), encoding="utf-8")
        config = {name: {"running": SYNTHETIC} for name in ("R1", "R2")}
        (run / stage / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return run


@pytest.mark.parametrize(
    "stages",
    [("pre", "post", "restored"), ("console", "ssh")],
    ids=["change run", "ssh-path run"],
)
def test_sanitizer_copies_each_stage_directory_the_run_holds(root, tmp_path, capsys, stages):
    sanitizer = _load_script(root, "sanitize_capture.py")
    run = _capture(tmp_path / "run", stages)
    (run / "notes").mkdir()  # no config.json: not a stage
    dst = tmp_path / "published"
    assert sanitizer.main(["sanitize_capture.py", str(run), str(dst)]) == 0
    assert sorted(child.name for child in dst.iterdir()) == sorted(stages)
    for stage in stages:
        assert sorted(child.name for child in (dst / stage).iterdir()) == sorted(sanitizer.SECTIONS)
        config = json.loads((dst / stage / "config.json").read_text(encoding="utf-8"))
        assert config == {name: {"running": EXPECTED} for name in ("R1", "R2")}
        for name in sorted(set(sanitizer.SECTIONS) - {"config.json"}):
            assert (dst / stage / name).read_bytes() == (run / stage / name).read_bytes(), name
    # A change run reports in run order, as it always did.
    assert capsys.readouterr().out.splitlines() == [
        f"{stage}/{name}: 6 secret lines replaced, 2 certificate lines removed"
        for stage in stages
        for name in ("R1", "R2")
    ]


def test_sanitizer_exits_2_with_the_usage_when_the_run_holds_no_stage(root, tmp_path, capsys):
    sanitizer = _load_script(root, "sanitize_capture.py")
    empty = tmp_path / "run"
    (empty / "raw").mkdir(parents=True)
    for source in (empty, tmp_path / "absent"):
        assert sanitizer.main(["sanitize_capture.py", str(source), str(tmp_path / "published")]) == 2
        assert capsys.readouterr().out == sanitizer.USAGE + "\n"
    assert not (tmp_path / "published").exists()
    assert "console/ ssh/" in sanitizer.USAGE


def test_sanitizer_refuses_before_creating_anything(root, tmp_path, capsys):
    sanitizer = _load_script(root, "sanitize_capture.py")
    run = _capture(tmp_path / "run", ("pre", "post", "restored"))
    (run / "restored" / "bgp.json").unlink()  # a later stage short of a file
    dst = tmp_path / "published"
    assert sanitizer.main(["sanitize_capture.py", str(run), str(dst)]) == 2
    assert capsys.readouterr().out == f"sanitize_capture.py: {run / 'restored' / 'bgp.json'} is missing\n"
    assert not dst.exists()
    (run / "restored" / "bgp.json").write_text("{}", encoding="utf-8")
    (dst / "post").mkdir(parents=True)  # a stage published before
    assert sanitizer.main(["sanitize_capture.py", str(run), str(dst)]) == 2
    assert capsys.readouterr().out == f"sanitize_capture.py: {dst / 'post'} already exists\n"
    assert [child.name for child in dst.iterdir()] == ["post"]


OSPF_NEIGHBORS = """\
Neighbor ID     Pri   State           Dead Time   Address         Interface
2.2.2.2           1   FULL/DR         00:00:35    1.1.1.2         Ethernet0/1
3.3.3.3           1   EXSTART/BDR     00:00:31    1.1.1.3         Ethernet0/1
"""

BGP_SUMMARY = """\
BGP router identifier 1.1.1.1, local AS number 65001
Neighbor        V           AS MsgRcvd MsgSent   TblVer  InQ OutQ Up/Down  State/PfxRcd
1.1.1.2         4        65002      15      15        3    0    0 00:10:12        1
1.1.1.3         4        65003       0       0        1    0    0 never    Idle (Admin)
1.1.1.4         4        65004       0       0        1    0    0 never    Active
"""


def test_labctl_parsers_read_the_show_output(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.ospf_neighbor_state(OSPF_NEIGHBORS, "2.2.2.2") is True
    assert labctl.ospf_neighbor_state(OSPF_NEIGHBORS, "3.3.3.3") is False
    assert labctl.ospf_neighbor_state(OSPF_NEIGHBORS, "4.4.4.4") is None
    assert labctl.bgp_session_state(BGP_SUMMARY, "1.1.1.2") is True
    assert labctl.bgp_session_state(BGP_SUMMARY, "1.1.1.3") is False
    assert labctl.bgp_session_state(BGP_SUMMARY, "1.1.1.4") is False
    assert labctl.bgp_session_state(BGP_SUMMARY, "1.1.1.5") is None


def test_bgp_intent_names_both_peers(root):
    intent = load_intent(root / "fixtures" / "lab-2026-09-18" / "intent-bgp.yaml")
    peers = [(a.device, a.protocol, a.neighbor, a.vrf, a.remote_as) for a in intent.adjacencies]
    assert peers == [("R1", "bgp", "1.1.1.2", "default", 65002), ("R2", "bgp", "1.1.1.1", "default", 65001)]


R1_CONFIG = [
    "hostname R1",
    "router bgp 65001",
    " bgp router-id 1.1.1.1",
    " neighbor 1.1.1.2 remote-as 65002",
    "ip route 20.20.20.0 255.255.255.0 1.1.1.2",
]
R2_CONFIG = [
    "hostname R2",
    "router bgp 65002",
    " bgp router-id 2.2.2.2",
    " neighbor 1.1.1.1 remote-as 65001",
    "ip route 10.10.10.0 255.255.255.0 1.1.1.1",
]


LAB_ROUTES = {
    "R1": {"20.20.20.0/24": {"protocol": "static"}, "1.1.1.0/24": {"protocol": "connected"}},
    "R2": {"10.10.10.0/24": {"protocol": "static"}, "1.1.1.0/24": {"protocol": "connected"}},
}


def _write_lab_snapshot(path, ospf, bgp, configs, routes=None, other_vrfs=None):
    """A snapshot shaped like the recorded captures: the OSPF and BGP sections and the config
    lines given, around the link counters every lab run keeps unchanged and the routes given,
    by default the static and connected ones every earlier run kept unchanged. `routes` is the
    default VRF's table per router; `other_vrfs` adds {vrf: table} per router beside it."""
    path.mkdir()
    routes = LAB_ROUTES if routes is None else routes
    other_vrfs = other_vrfs or {}
    sections = {
        "ospf.json": ospf,
        "bgp.json": bgp,
        "routing.json": {
            dev: {
                "vrfs": {
                    "default": {"routes": table},
                    **{vrf: {"routes": rest} for vrf, rest in other_vrfs.get(dev, {}).items()},
                }
            }
            for dev, table in routes.items()
        },
        "interface.json": {
            dev: {"interfaces": {"Ethernet0/1": {"oper_status": "up", "in_errors": 0, "crc": 0}}}
            for dev in routes
        },
        "config.json": {dev: {"running": "\n".join(lines) + "\n"} for dev, lines in configs.items()},
    }
    for name, data in sections.items():
        (path / name).write_text(json.dumps(data, indent=2), encoding="utf-8")


def _write_snapshot(path, states, r1_extra=(), r2_extra=()):
    """A snapshot shaped like the recorded captures, with the BGP states and extra config given."""
    peers = {"R1": ("1.1.1.2", 65002), "R2": ("1.1.1.1", 65001)}
    bgp = {
        dev: {"neighbors": {peer: {"state": states[dev], "vrf": "default", "remote_as": asn}}}
        for dev, (peer, asn) in peers.items()
    }
    configs = {"R1": R1_CONFIG + list(r1_extra), "R2": R2_CONFIG + list(r2_extra)}
    _write_lab_snapshot(path, {}, bgp, configs)


R1_OSPF_CONFIG = [
    "hostname R1",
    "router ospf 1",
    " router-id 1.1.1.1",
    " network 1.1.1.0 0.0.0.255 area 0",
    "ip route 20.20.20.0 255.255.255.0 1.1.1.2",
]
R2_OSPF_CONFIG = [
    "hostname R2",
    "router ospf 1",
    " router-id 2.2.2.2",
    " network 1.1.1.0 0.0.0.255 area 0",
    "ip route 10.10.10.0 255.255.255.0 1.1.1.1",
]


def _genie_ospf(neighbors):
    """`learn ospf` as Genie shapes it: neighbors {router id: state} on Ethernet0/1 of area 0."""
    interface = {"neighbors": {nbr: {"state": state} for nbr, state in neighbors.items()}}
    area = {"interfaces": {"Ethernet0/1": interface}}
    return {
        "vrf": {"default": {"address_family": {"ipv4": {"instance": {"1": {"areas": {"0.0.0.0": area}}}}}}}
    }


def _write_ospf_snapshot(path, neighbors, r1_extra=(), r2_extra=()):
    """The OSPF twin of _write_snapshot. `neighbors` maps each router to {neighbor: state} as
    Genie's learn reports them (lowercase states, on Ethernet0/1), and the section goes through
    ncv's own adapter, so a neighbor the adapter filed under the wrong key fails the
    prediction. A router left out of `neighbors`, or given {}, lists no neighbor at all."""
    ospf = {}
    for dev in ("R1", "R2"):
        ospf.update(normalize_learn(dev, "ospf", _genie_ospf(neighbors.get(dev, {}))))
    configs = {"R1": R1_OSPF_CONFIG + list(r1_extra), "R2": R2_OSPF_CONFIG + list(r2_extra)}
    _write_lab_snapshot(path, ospf, {}, configs)


def _bgp_diff(root, tmp_path, before, after, label, intent=None):
    report = tmp_path / f"report-{label}"
    intent = intent or root / "fixtures" / "lab-2026-09-18" / "intent-bgp.yaml"
    code = main(["diff", str(before), str(after), "--intent", str(intent), "--report", str(report)])
    findings = json.loads((report / "report.json").read_text(encoding="utf-8"))["findings"]
    return code, sorted((f["policy_id"], f["device"], f["path"]) for f in findings)


# Where a run's intent and predictions live. A recorded run keeps its intent and the prediction
# it was checked against beside its evidence, as made. The prediction for a run's next attempt
# is in scripts/lab, so that it can change without touching the recorded one; the 2026-11-21
# recorded files also name the flat OSPF paths that new captures no longer write. The
# second-platform run reads every platform's intent from scripts/lab too: the next run's intent
# names R1 Ethernet0/3's status, as the recorded ones do from 2026-12-20 on.
# RECORDED is 2026-11-21, the day of most recorded runs.
RECORDED = ("fixtures", "lab-2026-11-21")
RECORDED_1219 = ("fixtures", "lab-2026-12-19")
NEXT = ("scripts", "lab")
# The one finding the next second-platform runs predict beyond the 2026-11-21 and 2026-12-19 runs':
# R1 Ethernet0/3, shut by the change, is no longer up. The Catalyst 8000V runs of 2026-12-20 and
# 2026-12-22 gave it on a device. With an IOSv or NX-OS R3 it is checked by replay and on synthetic
# snapshots only.
NEXT_V_OPER = ("V_OPER", "R1", "interface.Ethernet0/3.oper_status")


def _expected(root, *parts):
    """A run's predicted change findings, read from the file at `parts` under the repository
    root with the parser the run script's check uses, so the test and the run compare against
    one file."""
    check = _load_script(root, "check_findings.py")
    path = root.joinpath(*parts)
    return sorted(check.parse_expected(path.read_text(encoding="utf-8"), str(path)))


def test_bgp_run_prediction_on_synthetic_snapshots(root, tmp_path):
    pre, post = tmp_path / "pre", tmp_path / "post"
    _write_snapshot(pre, {"R1": "Established", "R2": "Established"})
    _write_snapshot(post, {"R1": "Idle", "R2": "Active"}, r1_extra=[" neighbor 1.1.1.2 shutdown"])
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline") == (0, [])
    assert _bgp_diff(root, tmp_path, pre, post, "change") == (
        1,
        [
            ("V_ADJ", "R1", "bgp.neighbors.1.1.1.2"),
            ("V_ADJ", "R2", "bgp.neighbors.1.1.1.1"),
            ("V_DRIFT", "R1", "config.running.must_absent"),
        ],
    )


# The hold-timer run, prepared before it ran on 2026-11-20: the same eBGP session with a
# 9 s hold time, and an inbound ACL on R1 that drops BGP from R2 as the planned change.

NEIGHBOR_STALE_TIMERS = """\
BGP neighbor is 1.1.1.2,  remote AS 65002, external link
  BGP version 4, remote router ID 2.2.2.2
  BGP state = Established, up for 00:01:12
  Last read 00:00:21, last write 00:00:40, hold time is 180, keepalive interval is 60 seconds
  Configured hold time is 9, keepalive interval is 3 seconds
  Minimum holdtime from neighbor is 0 seconds
"""

NEIGHBOR_FAST_TIMERS = """\
BGP neighbor is 1.1.1.1,  remote AS 65001, external link
  BGP version 4, remote router ID 1.1.1.1
  BGP state = Established, up for 00:00:41
  Last read 00:00:01, last write 00:00:02, hold time is 9, keepalive interval is 3 seconds
  Configured hold time is 9, keepalive interval is 3 seconds
"""


def test_labctl_reads_the_negotiated_timers_not_the_configured_ones(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.bgp_negotiated_timers(NEIGHBOR_FAST_TIMERS) == (9, 3)
    # Timers configured on a session that was already up take effect only at its next start.
    assert labctl.bgp_negotiated_timers(NEIGHBOR_STALE_TIMERS) == (180, 60)
    assert labctl.bgp_negotiated_timers("% No such neighbor or address family") is None


def test_labctl_setup_bgp_lines_are_unchanged_and_fast_adds_only_the_timers(root):
    labctl = _load_script(root, "labctl.py")
    recorded = [  # what setup-bgp sent to R1 for the 2026-09-18 run
        "router bgp 65001",
        "bgp router-id 1.1.1.1",
        "bgp log-neighbor-changes",
        "neighbor 1.1.1.2 remote-as 65002",
        "address-family ipv4",
        "network 10.10.10.0 mask 255.255.255.0",
        "neighbor 1.1.1.2 activate",
        "neighbor 1.1.1.2 soft-reconfiguration inbound",
        "exit-address-family",
    ]
    assert labctl.bgp_setup_lines("R1") == recorded
    fast = labctl.bgp_setup_lines("R2", labctl.FAST_TIMERS)
    assert "neighbor 1.1.1.1 timers 3 9" in fast
    assert fast.index("neighbor 1.1.1.1 timers 3 9") < fast.index("address-family ipv4")
    assert [line for line in fast if "timers" not in line] == labctl.bgp_setup_lines("R2")


def test_labctl_setup_ospf_lines_are_unchanged(root):
    labctl = _load_script(root, "labctl.py")
    area0 = "network 1.1.1.0 0.0.0.255 area 0"
    # what setup-ospf sent for the 2026-09-12 run
    assert labctl.ospf_setup_lines("R1") == ["router ospf 1", "router-id 1.1.1.1", area0]
    assert labctl.ospf_setup_lines("R2") == ["router ospf 1", "router-id 2.2.2.2", area0]


def test_labctl_block_drops_bgp_from_r2_in_both_directions_and_nothing_else(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.bgp_block_lines() == [
        "ip access-list extended NCV-BLOCK-BGP",
        "deny tcp host 1.1.1.2 host 1.1.1.1 eq bgp",
        "deny tcp host 1.1.1.2 eq bgp host 1.1.1.1",
        "permit ip any any",
        "exit",
        "interface Ethernet0/1",
        "ip access-group NCV-BLOCK-BGP in",
    ]
    assert labctl.bgp_unblock_lines() == [
        "interface Ethernet0/1",
        "no ip access-group NCV-BLOCK-BGP in",
        "exit",
        "no ip access-list extended NCV-BLOCK-BGP",
    ]


def test_holdtimer_intent_requires_the_fast_timers_on_both_routers(root):
    intent = load_intent(root / "fixtures" / "lab-2026-11-20" / "intent-bgp-holdtimer.yaml")
    peers = [(a.device, a.protocol, a.neighbor, a.vrf, a.remote_as) for a in intent.adjacencies]
    assert peers == [("R1", "bgp", "1.1.1.2", "default", 65002), ("R2", "bgp", "1.1.1.1", "default", 65001)]
    required = {rule.device: rule.lines for rule in intent.must_include}
    assert "neighbor 1.1.1.2 timers 3 9" in required["R1"]
    assert "neighbor 1.1.1.1 timers 3 9" in required["R2"]


ACL_ON_R1 = [
    "ip access-list extended NCV-BLOCK-BGP",
    " deny   tcp host 1.1.1.2 host 1.1.1.1 eq bgp",
    " deny   tcp host 1.1.1.2 eq bgp host 1.1.1.1",
    " permit ip any any",
    "interface Ethernet0/1",
    " ip access-group NCV-BLOCK-BGP in",
]


def test_holdtimer_run_prediction_on_synthetic_snapshots(root, tmp_path):
    """Both adjacencies fail and nothing else does: no rule names the ACL, and the routes,
    interface counters, and required lines do not move."""
    intent = root / "fixtures" / "lab-2026-11-20" / "intent-bgp-holdtimer.yaml"
    r1_timers, r2_timers = [" neighbor 1.1.1.2 timers 3 9"], [" neighbor 1.1.1.1 timers 3 9"]
    pre, post = tmp_path / "pre", tmp_path / "post"
    _write_snapshot(pre, {"R1": "Established", "R2": "Established"}, r1_timers, r2_timers)
    _write_snapshot(post, {"R1": "Active", "R2": "Active"}, r1_timers + ACL_ON_R1, r2_timers)
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline", intent) == (0, [])
    assert _bgp_diff(root, tmp_path, pre, post, "change", intent) == (
        1,
        [("V_ADJ", "R1", "bgp.neighbors.1.1.1.2"), ("V_ADJ", "R2", "bgp.neighbors.1.1.1.1")],
    )


def test_holdtimer_intent_refuses_a_session_without_the_fast_timers(root, tmp_path):
    """The no-change check is what proves the timers are configured before the change."""
    intent = root / "fixtures" / "lab-2026-11-20" / "intent-bgp-holdtimer.yaml"
    pre = tmp_path / "pre"
    _write_snapshot(pre, {"R1": "Established", "R2": "Established"})
    code, findings = _bgp_diff(root, tmp_path, pre, pre, "baseline", intent)
    assert code == 1
    assert findings == [
        ("V_DRIFT", "R1", "config.running.must_include"),
        ("V_DRIFT", "R2", "config.running.must_include"),
    ]


# The OSPF dead-timer run, prepared before it ran on 2026-11-21: OSPF on the link with a 1 s
# hello (so a 4 s dead interval), and an inbound ACL on R1 that drops OSPF from R2 as the planned
# change.

# Synthetic `show ip ospf interface Ethernet0/1` output; the timers line follows the format
# Genie's IOS XE parser documents. No published capture holds this command's output; the
# 2026-11-21 run log, which is not published, does.
OSPF_INTERFACE_FAST = """\
Ethernet0/1 is up, line protocol is up
  Internet Address 1.1.1.1/24, Interface ID 3, Area 0
  Attached via Network Statement
  Process ID 1, Router ID 1.1.1.1, Network Type BROADCAST, Cost: 10
  Transmit Delay is 1 sec, State BDR, Priority 1
  Designated Router (ID) 2.2.2.2, Interface address 1.1.1.2
  Backup Designated router (ID) 1.1.1.1, Interface address 1.1.1.1
  Timer intervals configured, Hello 1, Dead 4, Wait 4, Retransmit 5
    Hello due in 00:00:00
  Neighbor Count is 1, Adjacent neighbor count is 1
"""
OSPF_INTERFACE_DEFAULT = OSPF_INTERFACE_FAST.replace("Hello 1, Dead 4, Wait 4", "Hello 10, Dead 40, Wait 40")
OSPF_NOT_ENABLED = "%OSPF: OSPF not enabled on Ethernet0/1\n"


def test_labctl_reads_the_ospf_interface_timers(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.ospf_interface_timers(OSPF_INTERFACE_FAST) == (1, 4)
    assert labctl.ospf_interface_timers(OSPF_INTERFACE_DEFAULT) == (10, 40)
    assert labctl.ospf_interface_timers(OSPF_NOT_ENABLED) is None
    assert labctl.ospf_interface_timers("") is None


def test_labctl_reads_the_ospf_timers_on_their_line_whatever_follows_them(root):
    """Some IOS XE trains append more timers to the line; only the two numbers on it count, and
    a Hello/Dead pair on any other line is not the configured timers."""
    labctl = _load_script(root, "labctl.py")
    longer = OSPF_INTERFACE_FAST.replace("Retransmit 5", "Retransmit 5, oob-resync timeout 40")
    assert "Retransmit 5, oob-resync timeout 40\n" in longer
    assert labctl.ospf_interface_timers(longer) == (1, 4)
    elsewhere = "  Last seen Hello 10, Dead 40 from a neighbor\n"
    assert labctl.ospf_interface_timers(elsewhere + OSPF_INTERFACE_FAST) == (1, 4)
    assert labctl.ospf_interface_timers(elsewhere) is None


def test_labctl_setup_ospf_fast_sets_the_hello_before_router_ospf(root):
    labctl = _load_script(root, "labctl.py")
    fast = labctl.ospf_setup_lines("R1", labctl.OSPF_FAST_HELLO)
    assert fast[:2] == ["interface Ethernet0/1", "ip ospf hello-interval 1"]
    assert fast.index("ip ospf hello-interval 1") < fast.index("router ospf 1")
    assert fast[2:] == labctl.ospf_setup_lines("R1")
    assert not any("dead-interval" in line for line in fast)
    assert labctl.ospf_setup_lines("R2", 1)[2:] == labctl.ospf_setup_lines("R2")


def test_labctl_ospf_block_drops_ospf_from_r2_and_nothing_else(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.ospf_block_lines() == [
        "ip access-list extended NCV-BLOCK-OSPF",
        "deny ospf host 1.1.1.2 any",
        "permit ip any any",
        "exit",
        "interface Ethernet0/1",
        "ip access-group NCV-BLOCK-OSPF in",
    ]
    assert labctl.ospf_unblock_lines() == [
        "interface Ethernet0/1",
        "no ip access-group NCV-BLOCK-OSPF in",
        "exit",
        "no ip access-list extended NCV-BLOCK-OSPF",
    ]


DEADTIMER_INTENT = (*RECORDED, "intent-ospf-deadtimer.yaml")


def test_deadtimer_intent_names_both_adjacencies_and_requires_the_fast_hello(root):
    intent = load_intent(root.joinpath(*DEADTIMER_INTENT))
    assert intent.intent_id == "devnet-default-lab-ospf-deadtimer"
    peers = [(a.device, a.protocol, a.neighbor, a.interface) for a in intent.adjacencies]
    assert peers == [("R1", "ospf", "2.2.2.2", "Ethernet0/1"), ("R2", "ospf", "1.1.1.1", "Ethernet0/1")]
    required = {rule.device: rule.lines for rule in intent.must_include}
    assert "ip ospf hello-interval 1" in required["R1"]
    assert "ip ospf hello-interval 1" in required["R2"]
    assert not any("NCV-BLOCK" in line for lines in required.values() for line in lines)


FAST_HELLO = ["interface Ethernet0/1", " ip ospf hello-interval 1"]
OSPF_ACL_ON_R1 = [
    "ip access-list extended NCV-BLOCK-OSPF",
    " 10 deny ospf host 1.1.1.2 any",
    " 20 permit ip any any",
    "interface Ethernet0/1",
    " ip access-group NCV-BLOCK-OSPF in",
]


def test_deadtimer_run_prediction_on_synthetic_snapshots(root, tmp_path):
    """R1 deletes its neighbor when the dead timer runs out; R2 still hears R1 and holds its
    neighbor in INIT. The two sides differ, both are caught, and nothing else moves. The
    findings are the ones in scripts/lab/expect-ospf-deadtimer.txt, which the run script checks
    too, each at the interface the intent names."""
    intent = root.joinpath(*DEADTIMER_INTENT)
    pre, post = tmp_path / "pre", tmp_path / "post"
    full = {"R1": {"2.2.2.2": "full"}, "R2": {"1.1.1.1": "full"}}
    _write_ospf_snapshot(pre, full, FAST_HELLO, FAST_HELLO)
    _write_ospf_snapshot(post, {"R1": {}, "R2": {"1.1.1.1": "init"}}, FAST_HELLO + OSPF_ACL_ON_R1, FAST_HELLO)
    expected = _expected(root, *NEXT, "expect-ospf-deadtimer.txt")
    assert len(expected) == 2
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline", intent) == (0, [])
    assert _bgp_diff(root, tmp_path, pre, post, "change", intent) == (1, expected)
    # The two sides differ in the evidence, not only in the paths: one router has no record,
    # the other has one in the wrong state.
    report = json.loads((tmp_path / "report-change" / "report.json").read_text(encoding="utf-8"))
    after = {(f["device"], f["path"]): f["after"] for f in report["findings"]}
    assert after == {
        ("R1", "ospf.interfaces.Ethernet0/1.neighbors.2.2.2.2"): None,
        ("R2", "ospf.interfaces.Ethernet0/1.neighbors.1.1.1.1"): {"state": "init"},
    }


def test_deadtimer_intent_refuses_a_capture_without_the_fast_hello(root, tmp_path):
    """The no-change check is what proves the 1 s hello is configured before the change."""
    intent = root.joinpath(*DEADTIMER_INTENT)
    pre = tmp_path / "pre"
    _write_ospf_snapshot(pre, {"R1": {"2.2.2.2": "full"}, "R2": {"1.1.1.1": "full"}})
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline", intent) == (
        1,
        [("V_DRIFT", "R1", "config.running.must_include"), ("V_DRIFT", "R2", "config.running.must_include")],
    )


# The iBGP run, prepared before it ran on 2026-11-21: iBGP in AS 65010 between the routers'
# loopbacks, which reach each other only over OSPF, and the dead-timer run's ACL on R1 as the
# planned change.

IBGP_SUMMARY = """\
BGP router identifier 1.1.1.1, local AS number 65010
Neighbor        V           AS MsgRcvd MsgSent   TblVer  InQ OutQ Up/Down  State/PfxRcd
10.255.255.2    4        65010      49      50        3    0    0 00:02:19        1
10.255.255.3    4        65010      12      12        1    0    0 00:00:30        0
10.255.255.4    4        65010       0       0        1    0    0 00:00:05 Idle
10.255.255.5    4        65010       0       0        1    0    0 00:00:02 Active
"""


def test_labctl_reads_the_prefix_count_only_from_an_established_session(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.bgp_prefixes_received(IBGP_SUMMARY, "10.255.255.2") == 1
    assert labctl.bgp_prefixes_received(IBGP_SUMMARY, "10.255.255.3") == 0
    assert labctl.bgp_prefixes_received(IBGP_SUMMARY, "10.255.255.4") is None
    assert labctl.bgp_prefixes_received(IBGP_SUMMARY, "10.255.255.5") is None
    assert labctl.bgp_prefixes_received(IBGP_SUMMARY, "10.255.255.6") is None
    assert labctl.bgp_prefixes_received(BGP_SUMMARY, "1.1.1.3") is None  # Idle (Admin)
    assert labctl.bgp_prefixes_received("", "10.255.255.2") is None
    # Why the count is needed: a session that has learned nothing yet already reads as up.
    assert labctl.bgp_session_state(IBGP_SUMMARY, "10.255.255.3") is True


def test_labctl_setup_ibgp_lines_for_r1(root):
    labctl = _load_script(root, "labctl.py")
    r1 = labctl.ibgp_setup_lines("R1")
    assert r1 == [
        "interface Loopback0",
        "ip address 10.255.255.1 255.255.255.255",
        "interface Loopback1",
        "ip address 172.16.1.1 255.255.255.0",
        "interface Ethernet0/1",
        "ip ospf hello-interval 1",
        "router ospf 1",
        "router-id 1.1.1.1",
        "network 1.1.1.0 0.0.0.255 area 0",
        "network 10.255.255.1 0.0.0.0 area 0",
        "router bgp 65010",
        "bgp router-id 1.1.1.1",
        "bgp log-neighbor-changes",
        "neighbor 10.255.255.2 remote-as 65010",
        "neighbor 10.255.255.2 update-source Loopback0",
        "neighbor 10.255.255.2 timers 3 9",
        "address-family ipv4",
        "network 172.16.1.0 mask 255.255.255.0",
        "neighbor 10.255.255.2 activate",
        "neighbor 10.255.255.2 soft-reconfiguration inbound",
        "exit-address-family",
    ]
    # setup-ospf-fast's lines, reused, with Loopback0 added to area 0; Loopback1 is not in OSPF.
    assert r1[4:9] == labctl.ospf_setup_lines("R1", labctl.OSPF_FAST_HELLO)
    assert [line for line in r1 if line.endswith(" area 0")] == r1[8:10]


# R1's values and R2's, both ways round: Loopback0, Loopback1, and the router id.
_MIRROR = {
    "10.255.255.1": "10.255.255.2",
    "10.255.255.2": "10.255.255.1",
    "172.16.1.": "172.16.2.",
    "1.1.1.1": "2.2.2.2",
}


def _mirrored(line):
    return re.sub("|".join(map(re.escape, _MIRROR)), lambda m: _MIRROR[m.group(0)], line)


def test_labctl_setup_ibgp_lines_for_r2_differ_only_in_the_mirrored_values(root):
    labctl = _load_script(root, "labctl.py")
    r1, r2 = labctl.ibgp_setup_lines("R1"), labctl.ibgp_setup_lines("R2")
    assert [_mirrored(line) for line in r1] == r2
    assert sum(a != b for a, b in zip(r1, r2, strict=True)) == 11


IBGP_INTENT = (*RECORDED, "intent-ibgp.yaml")


def test_ibgp_intent_names_four_adjacencies_the_learned_routes_and_the_required_lines(root):
    intent = load_intent(root.joinpath(*IBGP_INTENT))
    assert intent.intent_id == "devnet-default-lab-ibgp"
    adjacencies = [
        (a.device, a.protocol, a.neighbor, a.interface, a.vrf, a.remote_as) for a in intent.adjacencies
    ]
    assert adjacencies == [
        ("R1", "ospf", "2.2.2.2", "Ethernet0/1", "", None),
        ("R2", "ospf", "1.1.1.1", "Ethernet0/1", "", None),
        ("R1", "bgp", "10.255.255.2", "", "default", 65010),
        ("R2", "bgp", "10.255.255.1", "", "default", 65010),
    ]
    learned = {(r.device, r.prefix, r.protocol) for r in intent.routes if r.protocol in ("ospf", "bgp")}
    assert learned == {
        ("R1", "10.255.255.2/32", "ospf"),
        ("R1", "172.16.2.0/24", "bgp"),
        ("R2", "10.255.255.1/32", "ospf"),
        ("R2", "172.16.1.0/24", "bgp"),
    }
    assert {r.vrf for r in intent.routes} == {"default"}
    required = {rule.device: rule.lines for rule in intent.must_include}
    for device, peer, static in (
        ("R1", "10.255.255.2", "ip route 20.20.20.0 255.255.255.0 1.1.1.2"),
        ("R2", "10.255.255.1", "ip route 10.10.10.0 255.255.255.0 1.1.1.1"),
    ):
        assert set(required[device]) == {
            "router ospf 1",
            "ip ospf hello-interval 1",
            "router bgp 65010",
            f"neighbor {peer} remote-as 65010",
            f"neighbor {peer} update-source Loopback0",
            f"neighbor {peer} timers 3 9",
            static,
        }
    assert not any("NCV-BLOCK" in line for lines in required.values() for line in lines)
    assert intent.must_absent == ()


# Each router's iBGP peer (the other's Loopback0) and the prefix it learns from it, its own
# router id, and its static route.
IBGP_PEER = {"R1": ("10.255.255.2", "172.16.2.0/24"), "R2": ("10.255.255.1", "172.16.1.0/24")}
OWN_ID = {"R1": "1.1.1.1", "R2": "2.2.2.2"}
STATIC = {"R1": R1_CONFIG[-1], "R2": R2_CONFIG[-1]}


def _genie_bgp_by_vrf(peer, remote_as, states):
    """`learn bgp` as Genie shapes it: one peer address in each VRF of `states` ({vrf: session
    state}), all in the default instance, as Genie's IOS XE test data files 2.2.2.2 in both
    `default` and `VRF1`."""
    record = {"remote_as": remote_as}
    vrfs = {vrf: {"neighbor": {peer: {**record, "session_state": state}}} for vrf, state in states.items()}
    return {"instance": {"default": {"vrf": vrfs}}}


def _genie_bgp(peer, state):
    """`learn bgp` as Genie shapes it: one peer in the default VRF of the default instance."""
    return _genie_bgp_by_vrf(peer, 65010, {"default": state})


def _ibgp_config(device, extra=()):
    peer, _ = IBGP_PEER[device]
    return [
        f"hostname {device}",
        "interface Ethernet0/1",
        " ip ospf hello-interval 1",
        "router ospf 1",
        f" router-id {OWN_ID[device]}",
        "router bgp 65010",
        f" neighbor {peer} remote-as 65010",
        f" neighbor {peer} update-source Loopback0",
        f" neighbor {peer} timers 3 9",
        STATIC[device],
        *extra,
    ]


def _write_ibgp_snapshot(path, ospf, bgp, missing=(), r1_extra=()):
    """The iBGP run's capture. `ospf` maps each router to {router id: state} and `bgp` to its
    session state; both go through ncv's adapter from Genie's shapes, so a neighbor filed under
    the wrong key fails the prediction. The routes are the lab's plus each router's two learned
    ones, less the (router, prefix) pairs in `missing`."""
    ospf_section, bgp_section, routes = {}, {}, {}
    for device, (peer, prefix) in IBGP_PEER.items():
        ospf_section.update(normalize_learn(device, "ospf", _genie_ospf(ospf[device])))
        bgp_section.update(normalize_learn(device, "bgp", _genie_bgp(peer, bgp[device])))
        learned = {f"{peer}/32": {"protocol": "ospf"}, prefix: {"protocol": "bgp"}}
        table = {**learned, **LAB_ROUTES[device]}
        routes[device] = {p: rec for p, rec in table.items() if (device, p) not in missing}
    configs = {"R1": _ibgp_config("R1", r1_extra), "R2": _ibgp_config("R2")}
    _write_lab_snapshot(path, ospf_section, bgp_section, configs, routes)


IBGP_UP = {"R1": {"2.2.2.2": "full"}, "R2": {"1.1.1.1": "full"}}
ESTABLISHED = {"R1": "Established", "R2": "Established"}


def test_ibgp_run_prediction_on_synthetic_snapshots(root, tmp_path):
    """One cause, three layers: the ACL ends OSPF, so each router loses the route to its peer's
    loopback, the iBGP session over it, and the prefix learned through that session. Both
    routers, the eight findings in scripts/lab/expect-ibgp.txt, and still no V_DRIFT: no rule names the
    ACL."""
    intent = root.joinpath(*IBGP_INTENT)
    pre, post = tmp_path / "pre", tmp_path / "post"
    _write_ibgp_snapshot(pre, IBGP_UP, ESTABLISHED)
    lost = [
        (device, route) for device, (peer, prefix) in IBGP_PEER.items() for route in (f"{peer}/32", prefix)
    ]
    ospf_after = {"R1": {}, "R2": {"1.1.1.1": "init"}}
    _write_ibgp_snapshot(post, ospf_after, {"R1": "Idle", "R2": "Idle"}, lost, OSPF_ACL_ON_R1)
    expected = _expected(root, *NEXT, "expect-ibgp.txt")
    assert len(expected) == 8
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline", intent) == (0, [])
    assert _bgp_diff(root, tmp_path, pre, post, "change", intent) == (1, expected)
    report = json.loads((tmp_path / "report-change" / "report.json").read_text(encoding="utf-8"))
    after = {(f["device"], f["path"]): f["after"] for f in report["findings"]}
    assert after[("R1", "ospf.interfaces.Ethernet0/1.neighbors.2.2.2.2")] is None
    assert after[("R2", "ospf.interfaces.Ethernet0/1.neighbors.1.1.1.1")] == {"state": "init"}
    assert after[("R1", "bgp.vrfs.default.neighbors.10.255.255.2")] == {"state": "Idle", "remote_as": 65010}
    assert after[("R2", "routing.vrfs.default.routes.172.16.1.0/24")] is None


def test_ibgp_intent_refuses_a_setup_that_never_learned_the_bgp_prefix(root, tmp_path):
    """The no-change check is what proves the design: with a `network` statement forgotten, the
    sessions are Established with nothing learned, and the missing prefix stops the run."""
    intent = root.joinpath(*IBGP_INTENT)
    pre = tmp_path / "pre"
    missing = [(device, prefix) for device, (_, prefix) in IBGP_PEER.items()]
    _write_ibgp_snapshot(pre, IBGP_UP, ESTABLISHED, missing)
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline", intent) == (
        1,
        [
            ("V_ROUTE", "R1", "routing.vrfs.default.routes.172.16.2.0/24"),
            ("V_ROUTE", "R2", "routing.vrfs.default.routes.172.16.1.0/24"),
        ],
    )


# The BGP VRF run, prepared before it ran on 2026-11-21: the hold-timer run's eBGP session in the
# global table plus a second one to the same peer address in vrf NCV on Ethernet0/1.100, and
# `shutdown` on R1's subinterface as the planned change.


def test_labctl_setup_vrf_lines_for_r1_in_the_order_ios_needs(root):
    labctl = _load_script(root, "labctl.py")
    r1 = labctl.vrf_setup_lines("R1")
    assert r1 == [
        "vrf definition NCV",
        "rd 65001:100",
        "address-family ipv4",
        "exit-address-family",
        "interface Ethernet0/1.100",
        "encapsulation dot1Q 100",
        "vrf forwarding NCV",
        "ip address 1.1.1.1 255.255.255.0",
        "no shutdown",
        "interface Loopback100",
        "vrf forwarding NCV",
        "ip address 172.16.101.1 255.255.255.0",
        "router bgp 65001",
        "address-family ipv4 vrf NCV",
        "neighbor 1.1.1.2 remote-as 65002",
        "neighbor 1.1.1.2 timers 3 9",
        "neighbor 1.1.1.2 activate",
        "neighbor 1.1.1.2 soft-reconfiguration inbound",
        "network 172.16.101.0 mask 255.255.255.0",
        "exit-address-family",
    ]
    # The order is the point: the tag before any address on the subinterface, `vrf forwarding`
    # before the address it would strip, and the route distinguisher before BGP's VRF family.
    # `no shutdown` last: a subinterface IOS brings back after a reset deleted it shut stays down.
    subinterface = r1[r1.index("interface Ethernet0/1.100") : r1.index("interface Loopback100")]
    assert (
        subinterface.index("encapsulation dot1Q 100")
        < subinterface.index("vrf forwarding NCV")
        < subinterface.index("ip address 1.1.1.1 255.255.255.0")
    )
    assert subinterface[-1] == "no shutdown"
    assert r1.index("rd 65001:100") < r1.index("router bgp 65001")
    # Each router's VRF address is its own global one, which the other router names as its peer.
    for name, other in (("R1", "R2"), ("R2", "R1")):
        assert labctl.VRF_ADDRESSES[name] == labctl.BGP[other]["peer"]


def test_labctl_setup_vrf_lines_for_r2_differ_only_in_the_mirrored_values(root):
    labctl = _load_script(root, "labctl.py")
    mirror = {
        "65001": "65002",
        "65002": "65001",
        "1.1.1.1": "1.1.1.2",
        "1.1.1.2": "1.1.1.1",
        "172.16.101.": "172.16.102.",
    }

    def mirrored(line):
        return re.sub("|".join(map(re.escape, mirror)), lambda m: mirror[m.group(0)], line)

    r1, r2 = labctl.vrf_setup_lines("R1"), labctl.vrf_setup_lines("R2")
    assert [mirrored(line) for line in r1] == r2
    assert "rd 65002:100" in r2 and "network 172.16.102.0 mask 255.255.255.0" in r2


def test_labctl_vrf_change_shuts_only_the_subinterface(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.vrf_shut_lines() == ["interface Ethernet0/1.100", "shutdown"]
    assert labctl.vrf_noshut_lines() == ["interface Ethernet0/1.100", "no shutdown"]


# Synthetic VRF output, in the format the global commands printed on 2026-11-20; Genie's IOS XE
# parser test data prints VRF neighbors the same way. No VRF output has been captured.
VRF_SUMMARY = """\
BGP router identifier 1.1.1.1, local AS number 65001
BGP table version is 3, main routing table version 3
Neighbor        V           AS MsgRcvd MsgSent   TblVer  InQ OutQ Up/Down  State/PfxRcd
1.1.1.2         4        65002      12      12        3    0    0 00:00:31        1
"""
VRF_NEIGHBOR = """\
BGP neighbor is 1.1.1.2,  vrf NCV,  remote AS 65002, external link
  BGP version 4, remote router ID 2.2.2.2
  BGP state = Established, up for 00:00:31
  Last read 00:00:01, last write 00:00:02, hold time is 9, keepalive interval is 3 seconds
  Configured hold time is 9, keepalive interval is 3 seconds
"""


def test_labctl_reads_the_vrf_table_with_the_global_parsers(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.bgp_session_state(VRF_SUMMARY, "1.1.1.2") is True
    assert labctl.bgp_prefixes_received(VRF_SUMMARY, "1.1.1.2") == 1
    assert labctl.bgp_prefixes_received(VRF_SUMMARY.replace("        1\n", " Idle\n"), "1.1.1.2") is None
    assert labctl.bgp_negotiated_timers(VRF_NEIGHBOR) == (9, 3)
    assert labctl.VRF_BGP_SUMMARY == "show bgp vpnv4 unicast vrf NCV summary"
    assert labctl.VRF_BGP_NEIGHBORS == "show bgp vpnv4 unicast vrf NCV neighbors"


# Synthetic `show vrf` output, in the column format Genie's IOS XE ShowVrf parser documents: a
# VRF with several interfaces continues on lines holding only interface names.
SHOW_VRF = """\
  Name                             Default RD            Protocols   Interfaces
  Mgmt-intf                        <not set>             ipv4        Et0/2
  NCV                              65001:100             ipv4        Et0/1.100
                                                                     Lo100
  NCV-OTHER                        65001:200             ipv4
"""


def test_labctl_reads_whether_show_vrf_still_lists_a_vrf(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.vrf_listed(SHOW_VRF, "NCV") is True
    assert labctl.vrf_listed(SHOW_VRF, "Mgmt-intf") is True
    without = "\n".join(line for line in SHOW_VRF.splitlines() if not line.strip().startswith("NCV "))
    assert labctl.vrf_listed(without, "NCV") is False  # NCV-OTHER is another VRF
    assert labctl.vrf_listed(SHOW_VRF, "Lo100") is False  # a continuation line is not a VRF row
    assert labctl.vrf_listed("", "NCV") is False
    # The two rows Genie's IOS XE parser documents for a VRF that IOS is still deleting.
    assert labctl.vrf_listed("  * NCV                            65001:100             ipv4", "NCV") is True
    assert labctl.vrf_listed("  NCV        <being deleted>       ipv4        Et0/1.100", "NCV") is True
    assert labctl.vrf_listed("  * NCV-OTHER                      65001:200             ipv4", "NCV") is False
    assert labctl.vrf_listed("  *", "NCV") is False


BGP_VRF_INTENT = (*RECORDED, "intent-bgp-vrf.yaml")


def test_bgp_vrf_intent_names_four_bgp_adjacencies_two_per_router_one_per_vrf(root):
    intent = load_intent(root.joinpath(*BGP_VRF_INTENT))
    assert intent.intent_id == "devnet-default-lab-bgp-vrf"
    adjacencies = [(a.device, a.protocol, a.neighbor, a.vrf, a.remote_as) for a in intent.adjacencies]
    assert sorted(adjacencies) == [
        ("R1", "bgp", "1.1.1.2", "NCV", 65002),
        ("R1", "bgp", "1.1.1.2", "default", 65002),
        ("R2", "bgp", "1.1.1.1", "NCV", 65001),
        ("R2", "bgp", "1.1.1.1", "default", 65001),
    ]
    in_vrf = {(r.device, r.prefix, r.protocol) for r in intent.routes if r.vrf == "NCV"}
    assert in_vrf == {
        ("R1", "1.1.1.0/24", "connected"),
        ("R1", "172.16.102.0/24", "bgp"),
        ("R2", "1.1.1.0/24", "connected"),
        ("R2", "172.16.101.0/24", "bgp"),
    }
    assert [(i.device, i.name) for i in intent.interfaces] == [("R1", "Ethernet0/1"), ("R2", "Ethernet0/1")]
    required = {rule.device: rule.lines for rule in intent.must_include}
    holdtimer = load_intent(root / "fixtures" / "lab-2026-11-20" / "intent-bgp-holdtimer.yaml")
    added = ("vrf definition NCV", "encapsulation dot1Q 100", "address-family ipv4 vrf NCV")
    for rule in holdtimer.must_include:
        assert required[rule.device] == (*rule.lines, *added)
    assert intent.must_absent == ()


# Each router's peer address (the same in both tables), its remote AS, and the prefix it learns
# in vrf NCV: the other router's Loopback100 network.
VRF_PEER = {"R1": ("1.1.1.2", 65002, "172.16.102.0/24"), "R2": ("1.1.1.1", 65001, "172.16.101.0/24")}


def _vrf_run_config(device, subinterface_extra=()):
    """One router's running config with the run's setup in place, as IOS would list it: the
    global session's lines appear twice, once under router bgp and once in the VRF family."""
    hostname, router_bgp, router_id, remote_as, static = R1_CONFIG if device == "R1" else R2_CONFIG
    peer, _, _ = VRF_PEER[device]
    own = VRF_PEER["R2" if device == "R1" else "R1"][0]
    timers = f" neighbor {peer} timers 3 9"
    return [
        hostname,
        "vrf definition NCV",
        f" rd {router_bgp.split()[-1]}:100",
        " address-family ipv4",
        " exit-address-family",
        "interface Ethernet0/1.100",
        " encapsulation dot1Q 100",
        " vrf forwarding NCV",
        f" ip address {own} 255.255.255.0",
        *subinterface_extra,
        router_bgp,
        router_id,
        remote_as,
        timers,
        " address-family ipv4 vrf NCV",
        f" {remote_as}",
        f" {timers}",
        f"  neighbor {peer} activate",
        " exit-address-family",
        static,
    ]


def _write_vrf_snapshot(path, states, lost=(), r1_subinterface=()):
    """The BGP VRF run's capture. `states` maps each router to {vrf: session state}; the BGP
    section goes through ncv's adapter from Genie's shape, with the same peer address under
    `default` and `NCV`, so an adapter that merged or dropped the VRF neighbor fails the
    prediction. Each router's vrf NCV table holds the link's connected route and the prefix it
    learns, less the (router, prefix) pairs in `lost`; the default table is the lab's."""
    bgp_section, in_vrf = {}, {}
    for device, (peer, remote_as, learned) in VRF_PEER.items():
        bgp_section.update(normalize_learn(device, "bgp", _genie_bgp_by_vrf(peer, remote_as, states[device])))
        table = {"1.1.1.0/24": {"protocol": "connected"}, learned: {"protocol": "bgp"}}
        in_vrf[device] = {"NCV": {p: rec for p, rec in table.items() if (device, p) not in lost}}
    configs = {"R1": _vrf_run_config("R1", r1_subinterface), "R2": _vrf_run_config("R2")}
    _write_lab_snapshot(path, {}, bgp_section, configs, other_vrfs=in_vrf)


BOTH_UP = {"default": "Established", "NCV": "Established"}


def test_bgp_vrf_run_prediction_on_synthetic_snapshots(root, tmp_path):
    """The same neighbor address in two VRFs on each router, and only the VRF session broken:
    R1 resets it at once and loses the VRF's connected route with its subinterface, R2 loses it
    on its hold timer and with it the prefix it learned. The five findings in
    expect-bgp-vrf.txt, all in vrf NCV; the default VRF's session to the same address and its
    1.1.1.0/24 stay compliant."""
    intent = root.joinpath(*BGP_VRF_INTENT)
    pre, post = tmp_path / "pre", tmp_path / "post"
    _write_vrf_snapshot(pre, {"R1": BOTH_UP, "R2": BOTH_UP})
    after = {"R1": {**BOTH_UP, "NCV": "Idle"}, "R2": {**BOTH_UP, "NCV": "Active"}}
    lost = [("R1", "1.1.1.0/24"), ("R1", "172.16.102.0/24"), ("R2", "172.16.101.0/24")]
    _write_vrf_snapshot(post, after, lost, [" shutdown"])
    # The adapter kept both records: one address, two VRFs, two neighbors.
    captured = json.loads((post / "bgp.json").read_text(encoding="utf-8"))
    assert {dev: sorted(node["vrfs"]) for dev, node in captured.items()} == {
        "R1": ["NCV", "default"],
        "R2": ["NCV", "default"],
    }
    expected = _expected(root, *RECORDED, "expect-bgp-vrf.txt")
    assert len(expected) == 5
    assert all(path.split(".")[1:3] == ["vrfs", "NCV"] for _, _, path in expected)
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline", intent) == (0, [])
    assert _bgp_diff(root, tmp_path, pre, post, "change", intent) == (1, expected)
    report = json.loads((tmp_path / "report-change" / "report.json").read_text(encoding="utf-8"))
    evidence = {(f["device"], f["path"]): (f["before"], f["after"]) for f in report["findings"]}
    assert evidence[("R1", "bgp.vrfs.NCV.neighbors.1.1.1.2")] == (
        {"state": "Established", "remote_as": 65002},
        {"state": "Idle", "remote_as": 65002},
    )
    assert evidence[("R2", "routing.vrfs.NCV.routes.172.16.101.0/24")][1] is None
    restored = tmp_path / "restored"
    _write_vrf_snapshot(restored, {"R1": BOTH_UP, "R2": BOTH_UP})
    assert _bgp_diff(root, tmp_path, pre, restored, "restored", intent) == (0, [])


def test_bgp_vrf_mirror_case_the_global_session_down_is_reported_for_the_default_vrf_only(root, tmp_path):
    """The other way round, to show the VRF key is what separates the two: the global sessions
    down and the VRF ones up give findings at bgp.vrfs.default only. The default VRF's routes
    are static and connected, which the global session never carried."""
    intent = root.joinpath(*BGP_VRF_INTENT)
    pre, post = tmp_path / "pre", tmp_path / "post"
    _write_vrf_snapshot(pre, {"R1": BOTH_UP, "R2": BOTH_UP})
    _write_vrf_snapshot(post, {"R1": {**BOTH_UP, "default": "Idle"}, "R2": {**BOTH_UP, "default": "Active"}})
    assert _bgp_diff(root, tmp_path, pre, post, "change", intent) == (
        1,
        [
            ("V_ADJ", "R1", "bgp.vrfs.default.neighbors.1.1.1.2"),
            ("V_ADJ", "R2", "bgp.vrfs.default.neighbors.1.1.1.1"),
        ],
    )


def test_bgp_vrf_intent_refuses_a_vrf_session_that_never_learned_its_prefix(root, tmp_path):
    """Both sessions Established in both tables, but a VRF `network` statement forgotten: the
    missing prefixes stop the run at the no-change check."""
    intent = root.joinpath(*BGP_VRF_INTENT)
    pre = tmp_path / "pre"
    lost = [("R1", "172.16.102.0/24"), ("R2", "172.16.101.0/24")]
    _write_vrf_snapshot(pre, {"R1": BOTH_UP, "R2": BOTH_UP}, lost)
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline", intent) == (
        1,
        [
            ("V_ROUTE", "R1", "routing.vrfs.NCV.routes.172.16.102.0/24"),
            ("V_ROUTE", "R2", "routing.vrfs.NCV.routes.172.16.101.0/24"),
        ],
    )


# labctl.py reset: what it would send to undo the lab scripts' work, read from a running config.


def _running(root, path, device):
    configs = json.loads((root / "fixtures" / path / "config.json").read_text(encoding="utf-8"))
    return configs[device]["running"]


def test_reset_needs_nothing_on_the_shipped_configuration(root):
    labctl = _load_script(root, "labctl.py")
    for device in ("R1", "R2"):
        assert labctl.reset_lines(_running(root, "lab-2026-09-12/routes/pre", device)) == []


# Everything the planned runs may add, in the order IOS lists it, around what the sandbox ships.
EVERYTHING_ON_R1 = """hostname R1
!
vrf definition Mgmt-intf
 !
 address-family ipv4
 exit-address-family
!
vrf definition NCV
 rd 65001:1
 !
 address-family ipv4
 exit-address-family
!
interface Loopback0
 ip address 1.1.1.11 255.255.255.255
!
interface Loopback100
 ip address 100.100.100.1 255.255.255.255
!
interface Ethernet0/0
 ip address 10.10.10.100 255.255.255.0
!
interface Ethernet0/1
 ip address 1.1.1.1 255.255.255.0
 ip access-group NCV-TEST in
 ip ospf hello-interval 1
!
interface Ethernet0/1.100
 encapsulation dot1Q 100
 vrf forwarding NCV
 ip address 100.1.1.1 255.255.255.0
!
interface Ethernet0/2
 description to port1.sandbox-backend
 vrf forwarding Mgmt-intf
 ip address 10.10.20.171 255.255.255.0
!
interface Ethernet0/3
 ip address 3.3.3.1 255.255.255.0
!
router ospf 1
 router-id 1.1.1.1
 network 1.1.1.0 0.0.0.255 area 0
!
router bgp 65001
 bgp router-id 1.1.1.1
 neighbor 1.1.1.2 remote-as 65002
!
ip route 20.20.20.0 255.255.255.0 1.1.1.2
ip route vrf Mgmt-intf 0.0.0.0 0.0.0.0 10.10.20.254
!
ip access-list extended NCV-TEST
 10 permit ip any any
!
line vty 0 4
 login local
end
"""


def test_reset_undoes_everything_the_scripts_add_unbinding_before_deleting(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.reset_lines(EVERYTHING_ON_R1) == [
        "interface Ethernet0/1",
        "no ip access-group NCV-TEST in",
        "no ip access-list extended NCV-TEST",
        "no router bgp 65001",
        "no router ospf 1",
        "interface Ethernet0/1",
        "no ip ospf hello-interval",
        "no interface Loopback0",
        "no interface Loopback100",
        "no interface Ethernet0/1.100",
        "default interface Ethernet0/3",
        "interface Ethernet0/3",
        "shutdown",
        "no vrf definition NCV",
    ]


def test_reset_after_the_holdtimer_run_removes_the_acl_and_bgp_only(root):
    labctl = _load_script(root, "labctl.py")
    post = "lab-2026-11-20/bgp-holdtimer/post"
    assert labctl.reset_lines(_running(root, post, "R1")) == [
        "interface Ethernet0/1",
        "no ip access-group NCV-BLOCK-BGP in",
        "no ip access-list extended NCV-BLOCK-BGP",
        "no router bgp 65001",
    ]
    assert labctl.reset_lines(_running(root, post, "R2")) == ["no router bgp 65002"]


def test_reset_brings_a_shut_link_back(root):
    labctl = _load_script(root, "labctl.py")
    r1 = _running(root, "lab-2026-09-12/routes/post", "R1")
    assert labctl.reset_lines(r1) == ["interface Ethernet0/1", "no shutdown"]


def test_reset_never_touches_the_management_path_or_the_static_routes(root):
    labctl = _load_script(root, "labctl.py")
    configs = [EVERYTHING_ON_R1]
    for path in sorted((root / "fixtures").glob("lab-*/**/config.json")):
        configs += [record["running"] for record in json.loads(path.read_text(encoding="utf-8")).values()]
    # 1 + 38 files x 2 routers (all but r3-ssh's two) + R3 in 16 files: 3 each of second-platform-iosv
    # and three second-platform-cat8000v, 2 of link-stop, and r3-ssh's 2
    assert len(configs) == 93
    for config in configs:
        for line in labctl.reset_lines(config):
            assert "Mgmt-intf" not in line
            assert "Ethernet0/0" not in line
            assert "Ethernet0/2" not in line
            assert "ip route" not in line


def test_reset_leaves_what_the_scripts_did_not_add(root):
    """Only NCV- ACLs, OSPF process 1, the BGP processes and interfaces the scripts name, and
    vrf NCV are the scripts' own, and the spare port in either order is still what ships."""
    labctl = _load_script(root, "labctl.py")
    config = "\n".join(
        [
            "interface Loopback7",
            " ip address 7.7.7.7 255.255.255.255",
            "interface Ethernet0/1",
            " ip address 1.1.1.1 255.255.255.0",
            " ip access-group OPERATOR in",
            "interface Ethernet0/1.200",
            " encapsulation dot1Q 200",
            "interface Ethernet0/3",
            " shutdown",
            " no ip address",
            "router ospf 2",
            "router bgp 64512",
            " bgp log-neighbor-changes",
            "ip access-list extended OPERATOR",
            " permit ip any any",
            "vrf definition NCV-OTHER",
        ]
    )
    assert labctl.reset_lines(config) == []


def test_reset_after_the_deadtimer_run_removes_the_acl_ospf_and_the_hello(root):
    """Both routers as IOS would list them with this run's setup in place, R1 also with its
    change: one Ethernet0/1 block carrying the hello line and, on R1, the ACL binding."""
    labctl = _load_script(root, "labctl.py")
    link = ["interface Ethernet0/1", " ip address 1.1.1.{} 255.255.255.0"]
    r1 = "\n".join(
        [R1_OSPF_CONFIG[0], *link, " ip access-group NCV-BLOCK-OSPF in", " ip ospf hello-interval 1"]
        + R1_OSPF_CONFIG[1:]
        + OSPF_ACL_ON_R1[:3]
    ).format(1)
    r2 = "\n".join([R2_OSPF_CONFIG[0], *link, " ip ospf hello-interval 1", *R2_OSPF_CONFIG[1:]]).format(2)
    assert labctl.reset_lines(r1) == [
        "interface Ethernet0/1",
        "no ip access-group NCV-BLOCK-OSPF in",
        "no ip access-list extended NCV-BLOCK-OSPF",
        "no router ospf 1",
        "interface Ethernet0/1",
        "no ip ospf hello-interval",
    ]
    assert labctl.reset_lines(r2) == [
        "no router ospf 1",
        "interface Ethernet0/1",
        "no ip ospf hello-interval",
    ]


def test_reset_after_the_ibgp_run_removes_bgp_ospf_the_hello_and_both_loopbacks(root):
    """Both routers as IOS would list them with this run's whole setup in place, R1 also with its
    change: two loopbacks, the hello line, OSPF with Loopback0 in area 0, and router bgp 65010."""
    labctl = _load_script(root, "labctl.py")

    def running(device, binding=(), acl=()):
        peer, _ = IBGP_PEER[device]
        n = 1 if device == "R1" else 2
        return "\n".join(
            [
                f"hostname {device}",
                "interface Loopback0",
                f" ip address 10.255.255.{n} 255.255.255.255",
                "interface Loopback1",
                f" ip address 172.16.{n}.1 255.255.255.0",
                "interface Ethernet0/1",
                f" ip address 1.1.1.{n} 255.255.255.0",
                *binding,
                " ip ospf hello-interval 1",
                "router ospf 1",
                f" router-id {OWN_ID[device]}",
                " network 1.1.1.0 0.0.0.255 area 0",
                f" network 10.255.255.{n} 0.0.0.0 area 0",
                "router bgp 65010",
                f" bgp router-id {OWN_ID[device]}",
                f" neighbor {peer} remote-as 65010",
                f" neighbor {peer} update-source Loopback0",
                f" neighbor {peer} timers 3 9",
                " address-family ipv4",
                f"  network 172.16.{n}.0 mask 255.255.255.0",
                " exit-address-family",
                STATIC[device],
                *acl,
            ]
        )

    setup_undo = [
        "no router bgp 65010",
        "no router ospf 1",
        "interface Ethernet0/1",
        "no ip ospf hello-interval",
        "no interface Loopback0",
        "no interface Loopback1",
    ]
    r1 = running("R1", [" ip access-group NCV-BLOCK-OSPF in"], OSPF_ACL_ON_R1[:3])
    assert labctl.reset_lines(r1) == [
        "interface Ethernet0/1",
        "no ip access-group NCV-BLOCK-OSPF in",
        "no ip access-list extended NCV-BLOCK-OSPF",
        *setup_undo,
    ]
    assert labctl.reset_lines(running("R2")) == setup_undo


def test_reset_after_the_bgp_vrf_run_removes_bgp_then_the_subinterface_and_loopback_then_the_vrf(root):
    """Both routers as IOS would list them with this run's whole setup in place, R1 also with its
    change (the subinterface shut down). BGP goes first, with its VRF address family inside it,
    then the two interfaces in vrf NCV, and the VRF definition last, once nothing uses it."""
    labctl = _load_script(root, "labctl.py")

    def running(device, subinterface_extra=()):
        n = 1 if device == "R1" else 2
        config = _vrf_run_config(device, subinterface_extra)
        loopback = [
            "interface Loopback100",
            " vrf forwarding NCV",
            f" ip address 172.16.10{n}.1 255.255.255.0",
        ]
        # IOS lists the VRF definitions first, then the interfaces (loopbacks before Ethernet).
        return "\n".join(config[:5] + loopback + config[5:])

    for device, asn, extra in (("R1", 65001, [" shutdown"]), ("R2", 65002, [])):
        assert labctl.reset_lines(running(device, extra)) == [
            f"no router bgp {asn}",
            "no interface Loopback100",
            "no interface Ethernet0/1.100",
            "no vrf definition NCV",
        ]


def _r3_run_config(ethernet0_3_extra=()):
    """R1's running config with the second-platform run's setup in place (setup-ospf, setup-bgp,
    setup-r3-link), as IOS would list it: the R3 peer inside the one BGP process."""
    return [
        "hostname R1",
        "interface Ethernet0/1",
        " ip address 1.1.1.1 255.255.255.0",
        "interface Ethernet0/3",
        " ip address 10.1.3.1 255.255.255.0",
        " ip ospf hello-interval 1",
        *ethernet0_3_extra,
        "router ospf 1",
        " router-id 1.1.1.1",
        " network 1.1.1.0 0.0.0.255 area 0",
        " network 10.1.3.0 0.0.0.255 area 0",
        "router bgp 65001",
        " bgp router-id 1.1.1.1",
        " bgp log-neighbor-changes",
        " neighbor 1.1.1.2 remote-as 65002",
        " neighbor 10.1.3.3 remote-as 65003",
        " neighbor 10.1.3.3 timers 3 9",
        " address-family ipv4",
        "  network 10.10.10.0 mask 255.255.255.0",
        "  neighbor 1.1.1.2 activate",
        "  neighbor 1.1.1.2 soft-reconfiguration inbound",
        "  neighbor 10.1.3.3 activate",
        "  neighbor 10.1.3.3 soft-reconfiguration inbound",
        " exit-address-family",
        R1_CONFIG[-1],
    ]


def test_reset_after_the_second_platform_run_removes_bgp_ospf_and_returns_ethernet0_3_to_what_ships(root):
    """With R3's link up, and with it shut by the run's change: one BGP process carries both peers
    and goes whole, and Ethernet0/3, with its address and hello, is defaulted and shut again.
    Nothing on R3 is reset: labctl.py never configures it, and cml_lab.py remove-r3 removes it."""
    labctl = _load_script(root, "labctl.py")
    undo = [
        "no router bgp 65001",
        "no router ospf 1",
        "default interface Ethernet0/3",
        "interface Ethernet0/3",
        "shutdown",
    ]
    assert labctl.reset_lines("\n".join(_r3_run_config())) == undo
    assert labctl.reset_lines("\n".join(_r3_run_config([" shutdown"]))) == undo


def test_labctl_setup_tunnel_lines_for_r1(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.tunnel_setup_lines() == [
        "interface Tunnel100",
        "ip address 172.16.100.1 255.255.255.252",
        "tunnel source Ethernet0/0",
        "tunnel destination 1.1.1.2",
        "no shutdown",
    ]


def test_reset_after_the_admin_state_run_undoes_the_shutdown_and_removes_the_tunnel(root, tmp_path):
    """From R1's configs of the 2026-12-22 run: before the change, after it, and after the undo. Another
    tunnel stays, and R2 needs nothing."""
    labctl = _load_script(root, "labctl.py")
    run = admin_state(root, tmp_path)
    configs = {
        stage: json.loads((run / stage / "config.json").read_text(encoding="utf-8")) for stage in STAGES
    }
    lines = {stage: labctl.reset_lines(config["R1"]["running"]) for stage, config in configs.items()}
    assert lines == {
        "pre": ["no interface Tunnel100"],
        "post": ["interface Ethernet0/1", "no shutdown", "no interface Tunnel100"],
        "restored": ["no interface Tunnel100"],
    }
    assert [labctl.reset_lines(config["R2"]["running"]) for config in configs.values()] == [[], [], []]
    assert labctl.reset_lines("interface Tunnel1\n tunnel source Ethernet0/0\n") == []


@pytest.mark.parametrize(
    ("script", "expected", "expect_dir"),
    [
        ("run-ospf-deadtimer.sh", "expect-ospf-deadtimer.txt", NEXT),
        ("run-ibgp.sh", "expect-ibgp.txt", NEXT),
        ("run-bgp-vrf.sh", "expect-bgp-vrf.txt", RECORDED),
    ],
)
def test_each_recorded_run_checks_its_change_findings_against_its_next_prediction(
    root, script, expected, expect_dir
):
    """The run script and the prediction test read one file, and the shared helpers do the reset
    and the packet capture, so an early exit stops the capture and a failed reset stops the run.
    The intent stays beside the run's evidence. A run with an OSPF finding reads its next run's
    prediction from scripts/lab; the BGP VRF run has none, so it still reads its recorded file."""
    text = (root / "scripts" / "lab" / script).read_text(encoding="utf-8")
    run = expected.removeprefix("expect-").removesuffix(".txt")
    header = " ".join(line.removeprefix("#").strip() for line in text.splitlines()[1:3])
    assert f"This is the run recorded in fixtures/lab-2026-11-21/{run}." in header
    assert (root / "fixtures" / "lab-2026-11-21" / run).is_dir()
    assert f"\nintent=fixtures/lab-2026-11-21/intent-{run}.yaml\n" in text
    assert (root.joinpath(*RECORDED, f"intent-{run}.yaml")).is_file()
    assert f'expect_findings change "$out-change" {"/".join(expect_dir)}/{expected}\n' in text
    assert root.joinpath(*expect_dir, expected).is_file()
    assert root.joinpath(*RECORDED, expected).is_file()  # the recorded prediction stays as made
    has_ospf = any(path.startswith("ospf.") for _, _, path in _expected(root, *RECORDED, expected))
    assert has_ospf == (expect_dir == NEXT)
    assert text.index('compare pre post change; expect_exit change 1 "$?"') < text.index("expect_findings")
    assert "\nlab_reset\n" in text
    assert "ctl reset" not in text
    assert "cap_start " in text and "\ncap_stop\nlab_finish\n" in text
    assert "cap start" not in text and "cap stop" not in text


def _credential_values(node):
    """Every username and password value anywhere in a parsed testbed."""
    if isinstance(node, dict):
        found = [v for k, v in node.items() if k in ("username", "password")]
        return found + [v for item in node.values() for v in _credential_values(item)]
    if isinstance(node, list):
        return [v for item in node for v in _credential_values(item)]
    return []


def test_the_ssh_testbed_example_names_both_routers_by_management_address_and_holds_no_password(root):
    text = (root / "testbeds" / "cml-ssh.yaml.example").read_text(encoding="utf-8")
    testbed = yaml.safe_load(text)
    devices = testbed["devices"]
    assert {name: device["connections"]["cli"]["ip"] for name, device in devices.items()} == {
        "R1": "10.10.20.171",
        "R2": "10.10.20.172",
    }
    for device in devices.values():
        cli = device["connections"]["cli"]
        assert (device["os"], cli["protocol"], cli["port"]) == ("iosxe", "ssh", 22)
        assert cli["ssh_options"].split() == [
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            "UserKnownHostsFile=output/lab/known_hosts",
            "-o",
            "ConnectTimeout=10",
        ]
        assert cli["arguments"] == {"learn_hostname": True, "connection_timeout": 60}
    assert testbed["testbed"]["credentials"] == {
        "default": {"username": "%ENV{NCV_SSH_USER}", "password": "%ENV{NCV_SSH_PASS}"},
        "enable": {"password": "%ENV{NCV_LAB_PASS}"},
    }
    values = _credential_values(testbed)
    assert len(values) == 3
    assert all(re.fullmatch(r"%ENV\{NCV_\w+\}", value) for value in values)
    assert "NCV_SSH_PASS" in text  # what makes _lib.sh ask for the SSH login


def test_the_probe_only_reads(root):
    text = (root / "scripts" / "lab" / "probe.sh").read_text(encoding="utf-8")
    assert "Read-only." in text.splitlines()[1]
    assert "\nlab_init probe\n" in text
    assert re.findall(r"\bctl (\S+)", text) == ["probe"]
    assert '"$here/cml_lab.py" inspect "$out-cml"' in text
    for action in ("snap ", "compare ", "cap ", "cap_start", "lab_reset", "configure", "change.sh"):
        assert action not in text
    assert 'exit "$failed"' in text


def test_the_ssh_path_run_checks_the_port_before_it_resets_and_captures_both_paths_in_order(root):
    text = (root / "scripts" / "lab" / "run-ssh-path.sh").read_text(encoding="utf-8")
    assert "Prepared, not run yet." in text.splitlines()[1]
    steps = [
        '. "$here/_lib.sh"\nlab_takes_no_arguments "$@"\n',
        "ssh_testbed=testbeds/lab-ssh.yaml",
        "export NCV_TESTBED=testbeds/lab.yaml",
        "lab_init ssh-path",
        "lab_ssh_login",
        'lab_tcp "$address" 22',
        "lab_not_reachable ",
        "\nlab_reset\n",
        "snap console",
        "rm -f output/lab/known_hosts",
        "testbed=$ssh_testbed",
        "snap ssh",
        '"$here/compare_captures.py" "$run/console" "$run/ssh"',
        "expect_exit same-data 0",
        'compare console ssh access-path; expect_exit access-path 0 "$?"',
        "\nlab_finish\n",
    ]
    positions = [text.index(step) for step in steps]
    assert positions == sorted(positions)
    assert "intent=fixtures/lab-2026-09-12/intent-routes.yaml\n" in text
    assert "features=routing,interface\n" in text
    assert re.findall(r"\bctl ", text) == []  # nothing but lab_reset touches the routers' configuration
    # step N in the log is step N in the header and in scripts/lab/README.md: the reset is 3
    labels = re.findall(r'^step "([^ ]+) (\S+)', text, re.M)
    assert labels == [
        ("1/7", "the"),
        ("2/7", "port"),
        ("3/7", "reset"),
        ("4/7", "capture"),
        ("5/7", "capture"),
        ("6/7", "compare_captures.py"),
        ("7/7", "ncv"),
    ]
    assert '\nstep "finish"\nlab_finish\n' in text
    header = [line[4:6] for line in text.splitlines() if re.match(r"^#   \d\. ", line)]
    assert header == ["1.", "2.", "3.", "4.", "5.", "6.", "7."]
    assert "#   3. labctl.py reset" in text


# The second-platform run, prepared before it ran on 2026-11-21 with R3 on IOSv, and on 2026-12-19,
# 2026-12-20, and 2026-12-22 with R3 on Catalyst 8000V (nxosv9000 has no recorded run): R3, a router
# of another platform that cml_lab.py adds and links to R1 Ethernet0/3, peering with R1 over OSPF and
# eBGP, and `shutdown` on R1 Ethernet0/3 as the planned change.

PLATFORMS = ("nxosv9000", "cat8000v", "iosv")
# For each platform, the intent of its recorded run that names no status, kept beside its evidence
# as made. The cat8000v runs of 2026-12-20 and 2026-12-22 used the next run's intent, and
# tests/test_lab_evidence.py replays that intent on each.
RECORDED_SECOND_PLATFORM = {"cat8000v": RECORDED_1219, "iosv": RECORDED}


def _second_platform_intent(root, platform):
    """The intent the next run on `platform` reads; a recorded run's stays beside its evidence."""
    return root.joinpath(*NEXT, f"intent-second-platform-{platform}.yaml")


def _second_platform_expect(platform):
    """The prediction the next run on `platform` checks; a recorded run's stays beside its
    evidence as made."""
    return (*NEXT, f"expect-second-platform-{platform}.txt")


def _without_r3_ospf(findings):
    return [finding for finding in findings if not (finding[1] == "R3" and finding[2].startswith("ospf."))]


def test_labctl_r3_link_lines_for_r1(root):
    labctl = _load_script(root, "labctl.py")
    assert labctl.R3_LINK == {"interface": "Ethernet0/3", "R1": "10.1.3.1/24", "R3": "10.1.3.3"}
    assert (labctl.R3_RID, labctl.R3_ASN) == ("3.3.3.3", 65003)
    assert labctl.r3_link_lines() == [
        "interface Ethernet0/3",
        "ip address 10.1.3.1 255.255.255.0",
        "ip ospf hello-interval 1",
        "no shutdown",
        "router ospf 1",
        "network 10.1.3.0 0.0.0.255 area 0",
        "router bgp 65001",
        "neighbor 10.1.3.3 remote-as 65003",
        "neighbor 10.1.3.3 timers 3 9",
        "address-family ipv4",
        "neighbor 10.1.3.3 activate",
        "neighbor 10.1.3.3 soft-reconfiguration inbound",
        "exit-address-family",
    ]


def test_second_platform_nxos_intent_names_both_ends_of_the_link_in_nxos_strings(root):
    intent = load_intent(_second_platform_intent(root, "nxosv9000"))
    assert intent.intent_id == "devnet-default-lab-second-platform"
    assert intent.devices == ("R1", "R3")
    adjacencies = [
        (a.device, a.protocol, a.neighbor, a.interface, a.vrf, a.remote_as) for a in intent.adjacencies
    ]
    assert adjacencies == [
        ("R1", "ospf", "3.3.3.3", "Ethernet0/3", "", None),
        ("R3", "ospf", "1.1.1.1", "Ethernet1/1", "", None),
        ("R1", "bgp", "10.1.3.3", "", "default", 65003),
        ("R3", "bgp", "10.1.3.1", "", "default", 65001),
    ]
    assert [(r.device, r.vrf, r.prefix, r.protocol) for r in intent.routes] == [
        ("R1", "default", "10.1.3.0/24", "connected"),
        ("R1", "default", "3.3.3.3/32", "ospf"),
        ("R1", "default", "172.16.3.0/24", "bgp"),
        ("R3", "default", "10.1.3.0/24", "direct"),
        ("R3", "default", "1.1.1.0/24", "ospf"),
        ("R3", "default", "10.10.10.0/24", "bgp"),
    ]
    # R1's end of the link wants up; R3's records on NX-OS may carry no status, so R3 names none.
    assert [(i.device, i.name, i.oper_status, i.counter_limits) for i in intent.interfaces] == [
        ("R1", "Ethernet0/3", "up", (0, 0)),
        ("R3", "Ethernet1/1", None, (0, 0)),
    ]
    required = {rule.device: rule.lines for rule in intent.must_include}
    # IOS writes no `no shutdown` line, so the rules never require one.
    assert required == {
        "R1": (
            "ip address 10.1.3.1 255.255.255.0",
            "network 10.1.3.0 0.0.0.255 area 0",
            "neighbor 10.1.3.3 remote-as 65003",
            "neighbor 10.1.3.3 timers 3 9",
        ),
        "R3": ("router bgp 65003",),
    }
    assert intent.must_absent == ()
    # R1's required lines are what setup-r3-link sends, as IOS lists them.
    labctl = _load_script(root, "labctl.py")
    assert set(required["R1"]) <= set(labctl.r3_link_lines())


def test_the_three_platform_intents_differ_only_in_r3s_interface_and_its_connected_route_string(root):
    """One intent per platform, R3's first data interface taken from cml_lab.py's platform table:
    NX-OS writes a connected route as `direct`, IOS as `connected`. These are the three intents
    the next runs read, in scripts/lab."""
    table = _load_script(root, "cml_lab.py").PLATFORM_TABLE
    assert tuple(table) == PLATFORMS
    nxos = yaml.safe_load(_second_platform_intent(root, "nxosv9000").read_text(encoding="utf-8"))
    assert table["nxosv9000"].first_interface == "Ethernet1/1"
    for platform in ("cat8000v", "iosv"):
        other = yaml.safe_load(_second_platform_intent(root, platform).read_text(encoding="utf-8"))
        interface = table[platform].first_interface
        assert other != nxos
        as_ios = (
            json.dumps(nxos).replace('"Ethernet1/1"', f'"{interface}"').replace('"direct"', '"connected"')
        )
        assert json.loads(as_ios) == other
        load_intent(_second_platform_intent(root, platform))  # and it is a valid intent


@pytest.mark.parametrize("platform", sorted(RECORDED_SECOND_PLATFORM))
def test_each_next_second_platform_intent_is_its_recorded_twin_plus_r1s_status(root, platform):
    """The next run's intent is the recorded run's, rule for rule, with one field added:
    `oper_status: up` on R1 Ethernet0/3. Compared as parsed YAML, so a header may differ."""
    name = f"intent-second-platform-{platform}.yaml"
    upcoming = yaml.safe_load(root.joinpath(*NEXT, name).read_text(encoding="utf-8"))
    recorded = yaml.safe_load(
        root.joinpath(*RECORDED_SECOND_PLATFORM[platform], name).read_text(encoding="utf-8")
    )
    (r1,) = [rule for rule in upcoming["interfaces"] if rule["device"] == "R1"]
    assert r1["name"] == "Ethernet0/3"
    assert r1.pop("oper_status") == "up"
    assert upcoming == recorded
    assert all("oper_status" not in rule for rule in recorded["interfaces"])


# How each platform's capture writes R3's records, as the prediction below builds them through
# ncv's adapter: NX-OS as Genie's NX-OS test data does (lowercase BGP states, `direct`, and
# interface records that carry no status), IOS as the IOS XE captures do. The `down` state stands
# for any state but Established, which is all the prediction needs: the recorded IOSv R3 read
# `Active` in its post capture and the recorded Catalyst 8000V R3 read `Idle`.
R3_FORMS = {
    "nxosv9000": {
        "established": "established",
        "down": "active",
        "connected": "direct",
        "more_interfaces": {
            "Ethernet1/2": {"vrf": "default"},
            "Ethernet1/3": {"switchport_enable": True, "switchport_mode": "access", "access_vlan": 1},
            "Mgmt0": {"oper_status": "up", "enabled": True, "vrf": "management", "counters": {"in_pkts": 9}},
            "Null0": {"vrf": "default"},
        },
    },
    "cat8000v": {
        "established": "Established",
        "down": "Active",
        "connected": "connected",
        "more_interfaces": {},
    },
    "iosv": {"established": "Established", "down": "Active", "connected": "connected", "more_interfaces": {}},
}


def _genie_ospf_on(interfaces):
    """`learn ospf` as Genie shapes it on IOS XE and NX-OS alike: {interface: {router id: state}}
    in area 0 of instance 1."""
    area = {
        "interfaces": {
            name: {"neighbors": {nbr: {"state": state} for nbr, state in neighbors.items()}}
            for name, neighbors in interfaces.items()
        }
    }
    return {
        "vrf": {"default": {"address_family": {"ipv4": {"instance": {"1": {"areas": {"0.0.0.0": area}}}}}}}
    }


def _genie_bgp_peers(peers):
    """`learn bgp` as Genie shapes it: {peer: (remote AS, session state)} in the default VRF."""
    neighbors = {peer: {"remote_as": asn, "session_state": state} for peer, (asn, state) in peers.items()}
    return {"instance": {"default": {"vrf": {"default": {"neighbor": neighbors}}}}}


def _genie_routes(table):
    """`learn routing` as Genie shapes it: {prefix: source protocol} in the default VRF."""
    routes = {prefix: {"source_protocol": protocol} for prefix, protocol in table.items()}
    return {"vrf": {"default": {"address_family": {"ipv4": {"routes": routes}}}}}


def _port(status):
    """One port's record as Genie shapes it, `up` or shut by an operator. A shut port reads `down`,
    and its `enabled` is false, as R1 Ethernet0/3's are in the published 2026-12-22 second-platform
    post capture."""
    return {
        "oper_status": status,
        "enabled": status == "up",
        "counters": {"in_errors": 0, "in_crc_errors": 0},
    }


def _write_r3_snapshot(path, platform, interface, linked=True, r3_connected=None):
    """The second-platform run's capture of R1 and R3 (R3's first data interface `interface`),
    every section built through ncv's adapter from Genie's shapes. `linked` False is the post
    state: R1 Ethernet0/3 shut, so R1 has dropped R3 and R3 has given up on R1, each losing what
    it learned; R3's own interface stays up and keeps its connected route. `r3_connected`
    overrides the protocol string R3 reports for that route."""
    form = R3_FORMS[platform]
    r1_ospf = {"Ethernet0/1": {"2.2.2.2": "full"}, "Ethernet0/3": {"3.3.3.3": "full"} if linked else {}}
    r3_ospf = {interface: {"1.1.1.1": "full"} if linked else {}}
    r1_bgp = {"1.1.1.2": (65002, "Established"), "10.1.3.3": (65003, "Established" if linked else "Idle")}
    r3_bgp = {"10.1.3.1": (65001, form["established"] if linked else form["down"])}
    r1_routes = {"1.1.1.0/24": "connected", "20.20.20.0/24": "static"}
    r3_routes = {
        "10.1.3.0/24": r3_connected or form["connected"],
        "3.3.3.3/32": form["connected"],
        "172.16.3.0/24": form["connected"],
    }
    if linked:
        r1_routes.update({"10.1.3.0/24": "connected", "3.3.3.3/32": "ospf", "172.16.3.0/24": "bgp"})
        r3_routes.update({"1.1.1.0/24": "ospf", "10.10.10.0/24": "bgp"})
    r1_ports = {"Ethernet0/1": _port("up"), "Ethernet0/3": _port("up" if linked else "down")}
    r3_ports = {interface: _port("up"), **form["more_interfaces"]}
    learned = {
        "R1": {"ospf": r1_ospf, "bgp": r1_bgp, "routing": r1_routes, "interface": r1_ports},
        "R3": {"ospf": r3_ospf, "bgp": r3_bgp, "routing": r3_routes, "interface": r3_ports},
    }
    shapes = {"ospf": _genie_ospf_on, "bgp": _genie_bgp_peers, "routing": _genie_routes, "interface": dict}
    sections = {feature: {} for feature in shapes}
    for device, features in learned.items():
        for feature, data in features.items():
            sections[feature].update(normalize_learn(device, feature, shapes[feature](data)))
    r1_config = _r3_run_config([] if linked else [" shutdown"])
    sections["config"] = {
        "R1": {"running": "\n".join(r1_config) + "\n"},
        "R3": {"running": "hostname R3\nfeature bgp\nrouter bgp 65003\n  router-id 3.3.3.3\n"},
    }
    path.mkdir()
    for name, data in sections.items():
        (path / f"{name}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


@pytest.mark.parametrize("platform", PLATFORMS)
def test_second_platform_run_prediction_on_synthetic_snapshots(root, tmp_path, platform):
    """One link shut from R1's end, seen from both: R1 drops OSPF and BGP with its interface and
    loses the link's connected route with what it learned from R3; R3, whose interface stays up,
    gives up on R1 on its own timers and loses what it learned from R1, but keeps its connected
    route. R1's status rule sees Ethernet0/3 no longer up. The ten findings in
    scripts/lab/expect-second-platform-<platform>.txt, the same for every platform except R3's
    OSPF line, which names that platform's interface; the restored capture is compliant again."""
    intent = _second_platform_intent(root, platform)
    interface = _load_script(root, "cml_lab.py").PLATFORM_TABLE[platform].first_interface
    pre, post, restored = tmp_path / "pre", tmp_path / "post", tmp_path / "restored"
    _write_r3_snapshot(pre, platform, interface)
    _write_r3_snapshot(post, platform, interface, linked=False)
    _write_r3_snapshot(restored, platform, interface)
    expected = _expected(root, *_second_platform_expect(platform))
    assert len(expected) == 10
    assert NEXT_V_OPER in expected
    for other in PLATFORMS:
        others = _expected(root, *_second_platform_expect(other))
        assert _without_r3_ospf(others) == _without_r3_ospf(expected)
    assert ("V_ADJ", "R3", f"ospf.interfaces.{interface}.neighbors.1.1.1.1") in expected
    assert _bgp_diff(root, tmp_path, pre, pre, "baseline", intent) == (0, [])
    assert _bgp_diff(root, tmp_path, pre, post, "change", intent) == (1, expected)
    report = json.loads((tmp_path / "report-change" / "report.json").read_text(encoding="utf-8"))
    after = {(f["device"], f["path"]): f["after"] for f in report["findings"]}
    assert after[("R1", NEXT_V_OPER[2])] == "down"
    (why,) = (f["why"] for f in report["findings"] if f["policy_id"] == "V_OPER")
    assert why == (
        "Ethernet0/3 must be up, is down; the post snapshot marks it administratively down or deleted"
    )
    assert after[("R1", "ospf.interfaces.Ethernet0/3.neighbors.3.3.3.3")] is None
    assert after[("R3", f"ospf.interfaces.{interface}.neighbors.1.1.1.1")] is None
    assert after[("R3", "bgp.vrfs.default.neighbors.10.1.3.1")] == {
        "state": R3_FORMS[platform]["down"],
        "remote_as": 65001,
    }
    assert _bgp_diff(root, tmp_path, pre, restored, "restored", intent) == (0, [])
    if platform == "nxosv9000":  # the records with no status are kept, as unknown
        captured = json.loads((pre / "interface.json").read_text(encoding="utf-8"))["R3"]["interfaces"]
        assert captured["Ethernet1/2"] == {
            "oper_status": None,
            "enabled": None,
            "in_errors": None,
            "crc": None,
        }
        assert captured["Ethernet1/1"] == {"oper_status": "up", "enabled": True, "in_errors": 0, "crc": 0}


# Each next-run prediction in scripts/lab with an OSPF line, with the recorded prediction it
# comes from, the intent the next run reads, and the findings it predicts beyond its twin's.
NEXT_PREDICTIONS = {
    "expect-ospf-deadtimer.txt": ("expect-ospf-deadtimer.txt", (*RECORDED, "intent-ospf-deadtimer.yaml"), []),
    "expect-ibgp.txt": ("expect-ibgp.txt", (*RECORDED, "intent-ibgp.yaml"), []),
    **{
        f"expect-second-platform-{platform}.txt": (
            "expect-second-platform-iosv.txt",
            (*NEXT, f"intent-second-platform-{platform}.yaml"),
            [NEXT_V_OPER],
        )
        for platform in PLATFORMS
    },
}


@pytest.mark.parametrize("name", sorted(NEXT_PREDICTIONS))
def test_each_next_prediction_is_its_recorded_twin_with_the_ospf_paths_keyed_by_interface(root, name):
    """Every finding but the OSPF ones and the added ones is the recorded prediction's, and each
    OSPF line is the recorded `ospf.neighbors.<router id>` rewritten to
    `ospf.interfaces.<interface>.neighbors.<router id>`, with the interface this file's intent
    names for that device and neighbor. So an R3 interface corrected in a draft intent fails here
    until R3's OSPF line follows it. The only finding added is a V_OPER for each status rule the
    intent holds, and the second-platform intents hold exactly one, on R1 Ethernet0/3."""
    twin_name, intent_parts, added = NEXT_PREDICTIONS[name]
    upcoming = _expected(root, *NEXT, name)
    twin = _expected(root, *RECORDED, twin_name)
    intent = load_intent(root.joinpath(*intent_parts))
    interfaces = {(a.device, a.neighbor): a.interface for a in intent.adjacencies if a.protocol == "ospf"}
    status_rules = [
        ("V_OPER", rule.device, f"interface.{rule.name}.oper_status")
        for rule in intent.interfaces
        if rule.oper_status is not None
    ]
    assert status_rules == added
    assert [f for f in upcoming if f[0] == "V_OPER"] == added
    upcoming = [f for f in upcoming if f not in added]
    flat = [finding for finding in twin if finding[2].startswith("ospf.neighbors.")]
    assert flat, twin_name
    assert [f for f in upcoming if not f[2].startswith("ospf.")] == [f for f in twin if f not in flat]
    rewritten = []
    for policy, device, path in flat:
        neighbor = path.removeprefix("ospf.neighbors.")
        interface = interfaces[(device, neighbor)]
        assert interface and not re.search(r"\s", interface), (device, neighbor)
        rewritten.append((policy, device, f"ospf.interfaces.{interface}.neighbors.{neighbor}"))
    assert [f for f in upcoming if f[2].startswith("ospf.")] == sorted(rewritten)


def test_the_next_cat8000v_prediction_holds_the_recorded_runs_findings_and_r1s_status(root):
    """The 2026-12-19 run's prediction was copied beside its evidence unchanged. The next run's
    file in scripts/lab keeps its nine findings and adds one, the V_OPER of R1's status rule. The
    runs of 2026-12-20 and 2026-12-22 read that file and gave its ten, and tests/test_lab_evidence.py
    replays both against it. This test changes when the next prediction is deliberately changed; the
    recorded copies stay as made."""
    name = "expect-second-platform-cat8000v.txt"
    assert _expected(root, *NEXT, name) == sorted([*_expected(root, *RECORDED_1219, name), NEXT_V_OPER])


def _header(root, place, name):
    """The comment lines at the top of a file, joined into one line."""
    text = root.joinpath(*place, name).read_text(encoding="utf-8")
    return " ".join(line[1:].strip() for line in re.match(r"(?:#.*\n)*", text).group().splitlines())


def test_the_recorded_second_platform_headers_leave_the_next_runs_files_to_their_own_headers(root):
    """Each recorded file's header once said what the next run's file held "today", and PR #32
    made that false. Each now says what was so when its run was recorded and what PR #32 added,
    and points at the next run's file for the rest. That file's own header names the recorded
    one, so the pointer leads somewhere. The tests above hold the difference itself."""
    draft = _header(root, NEXT, "intent-second-platform-nxosv9000.yaml")
    for platform, place in RECORDED_SECOND_PLATFORM.items():
        name = f"intent-second-platform-{platform}.yaml"
        header = _header(root, place, name)
        assert "this file differs from it only" not in header
        assert "When this run was recorded, this file differed from it only in those two strings." in header
        assert "That file's header says how the recorded intents differ from it." in header
        assert "/".join((*place, name)) in draft
    name = "expect-second-platform-cat8000v.txt"
    header = _header(root, RECORDED_1219, name)
    assert "today" not in header
    assert "It held the same findings when this copy was made." in header
    assert "Its own header says what it holds now." in header
    assert "/".join((*RECORDED_1219, name)) in _header(root, NEXT, name)


def test_the_second_platform_stop_message_names_the_prediction_to_correct_with_the_intent(root):
    """A wrong R3 interface string in a draft intent is also in R3's OSPF line of that platform's
    prediction, so correcting the intent alone gets the rerun refused before any login."""
    text = (root / "scripts" / "lab" / "run-second-platform.sh").read_text(encoding="utf-8")
    stop = next(line for line in text.splitlines() if "no-change check exited $rc" in line)
    assert "correct a draft intent" in stop
    assert "scripts/lab/expect-second-platform-$platform.txt" in stop
    assert "R3's OSPF line" in stop


def test_a_capture_whose_r3_says_connected_fails_the_nxos_intents_no_change_check(root, tmp_path):
    """The platform's own strings are part of the intent: an R3 reporting its connected route as
    IOS does gives one V_ROUTE against the NX-OS draft, which is how a wrong draft shows up."""
    intent = _second_platform_intent(root, "nxosv9000")
    pre = tmp_path / "pre"
    _write_r3_snapshot(pre, "nxosv9000", "Ethernet1/1", r3_connected="connected")
    code, findings = _bgp_diff(root, tmp_path, pre, pre, "baseline", intent)
    assert (code, findings) == (1, [("V_ROUTE", "R3", "routing.vrfs.default.routes.10.1.3.0/24.protocol")])
    report = json.loads((tmp_path / "report-baseline" / "report.json").read_text(encoding="utf-8"))
    assert "protocol is connected, intent direct" in report["findings"][0]["why"]


def _password_values(node):
    """Every password value anywhere in a parsed testbed."""
    if isinstance(node, dict):
        found = [v for k, v in node.items() if k == "password"]
        return found + [v for item in node.values() for v in _password_values(item)]
    if isinstance(node, list):
        return [v for item in node for v in _password_values(item)]
    return []


def test_the_r3_testbed_example_adds_r3_through_the_console_server_and_holds_no_password(root):
    text = (root / "testbeds" / "cml-console-r3.yaml.example").read_text(encoding="utf-8")
    testbed = yaml.safe_load(text)
    console = yaml.safe_load((root / "testbeds" / "cml-console.yaml.example").read_text(encoding="utf-8"))
    devices = testbed["devices"]
    assert list(devices) == ["R1", "R2", "R3"]
    assert {name: devices[name] for name in ("R1", "R2")} == console["devices"]
    assert testbed["testbed"]["credentials"] == console["testbed"]["credentials"]
    r3 = devices["R3"]
    cli = r3["connections"]["cli"]
    assert (r3["os"], r3["platform"]) == ("nxos", "n9k")
    assert r3["os"] == _load_script(root, "cml_lab.py").PLATFORM_TABLE["nxosv9000"].os
    assert cli["command"].endswith('10.10.20.161 "open /default-lab/R3/0"')
    # Next to `command`, where Unicon reads it; under `arguments` it is silently ignored.
    assert cli["login_creds"] == ["default", "nxos"]
    # No Unicon setting: SENDLINE_AFTER_CRED would press Enter before ncv's connect guard has
    # seen what the device shows. The header says so.
    assert "settings" not in cli
    header = text.split("\ntestbed:")[0]
    assert "sets no `SENDLINE_AFTER_CRED`" in header
    assert cli["arguments"] == {"learn_hostname": True, "prompt_recovery": True, "connection_timeout": 120}
    assert r3["credentials"] == {"nxos": {"username": "admin", "password": "%ENV{NCV_LAB_PASS}"}}
    passwords = _password_values(testbed)
    assert len(passwords) == 3
    assert all(re.fullmatch(r"%ENV\{NCV_\w+\}", value) for value in passwords)
    assert "NCV_SSH_PASS" not in text


CONSOLE_SERVER = "10.10.20.161"


def _sandbox_addresses(text):
    return set(re.findall(r"\b10\.10\.20\.\d+\b", text))


def test_the_two_committed_r3_testbeds_hold_no_login_and_only_r3s_own_address(root):
    """run-r3-ssh.sh uses them as they are, so they are committed and not copied. The address is in
    cml_lab.py, which gives it to R3, and the script and the SSH testbed must name the same one.
    lab_init asks for the routers' SSH login when a testbed names that variable, comments
    included, and this run has no use for it."""
    cml = _load_script(root, "cml_lab.py")
    address = cml.R3_MANAGEMENT["address"].split("/")[0]
    assert address == "10.10.20.190"
    texts = {
        name: (root / "testbeds" / name).read_text(encoding="utf-8")
        for name in ("r3-console.yaml", "r3-ssh.yaml")
    }
    script = (root / "scripts" / "lab" / "run-r3-ssh.sh").read_text(encoding="utf-8")
    assert _sandbox_addresses(texts["r3-ssh.yaml"]) == _sandbox_addresses(script) == {address}
    assert f"\naddress={address}\n" in script
    assert _sandbox_addresses(texts["r3-console.yaml"]) == {CONSOLE_SERVER}
    ignored = (root / ".gitignore").read_text(encoding="utf-8").split()
    for name, text in texts.items():
        assert "NCV_SSH_PASS" not in text and "SENDLINE_AFTER_CRED" not in text, name
        assert f"testbeds/{name}" not in ignored and not name.startswith("lab"), name
        testbed = yaml.safe_load(text)
        assert list(testbed["devices"]) == ["R3"]
        assert testbed["devices"]["R3"]["os"] == cml.PLATFORM_TABLE["cat8000v"].os
        passwords = _password_values(testbed)
        assert len(passwords) == 2
        assert all(re.fullmatch(r"%ENV\{NCV_\w+\}", value) for value in passwords), name
    ssh = yaml.safe_load(texts["r3-ssh.yaml"])
    example = yaml.safe_load((root / "testbeds" / "cml-ssh.yaml.example").read_text(encoding="utf-8"))
    r1 = example["devices"]["R1"]["connections"]["cli"]
    assert ssh["devices"]["R3"]["connections"]["cli"] == {**r1, "ip": address}
    # the user of R3's day-0 configuration, whose password is the enable password
    assert "username admin privilege 15 secret x" in cml.day0_config("cat8000v", "x").splitlines()
    assert ssh["testbed"]["credentials"] == {
        "default": {"username": "admin", "password": "%ENV{NCV_LAB_PASS}"},
        "enable": {"password": "%ENV{NCV_LAB_PASS}"},
    }
    console = yaml.safe_load(texts["r3-console.yaml"])
    as_r1 = yaml.safe_load((root / "testbeds" / "cml-console.yaml.example").read_text(encoding="utf-8"))
    assert console["testbed"]["credentials"] == as_r1["testbed"]["credentials"]
    r3, r1 = (bed["devices"][name]["connections"]["cli"] for bed, name in ((console, "R3"), (as_r1, "R1")))
    assert r3["command"] == r1["command"].replace("/R1/", "/R3/")


def test_the_r3_ssh_intent_is_r3s_part_of_the_cat8000v_one(root):
    whole = load_intent(_second_platform_intent(root, "cat8000v"))
    intent = load_intent(root / "fixtures" / "lab-2026-12-22" / "intent-r3-ssh.yaml")
    assert (intent.intent_id, intent.devices) == ("devnet-default-lab-r3-ssh", ("R3",))
    for rules in ("adjacencies", "routes", "interfaces"):
        r3 = [rule for rule in getattr(whole, rules) if rule.device == "R3"]
        assert r3 and list(getattr(intent, rules)) == r3, rules
    assert list(intent.must_include) == [rule for rule in whole.must_include if rule.device == "R3"]


def _run_header(text):
    """The first two comment lines of a run script, joined: what it is, and what it gave."""
    return " ".join(line.removeprefix("#").strip() for line in text.splitlines()[1:3])


def test_the_r3_ssh_run_looks_for_r3s_link_before_the_port_and_captures_both_paths_in_order(root):
    text = (root / "scripts" / "lab" / "run-r3-ssh.sh").read_text(encoding="utf-8")
    said = "This is what gave the two captures recorded in fixtures/lab-2026-12-22/r3-ssh,"
    assert said in _run_header(text)
    steps = [
        "export NCV_TESTBED=testbeds/r3-console.yaml\nlab_init r3-ssh\nfeatures=",
        "\nintent=fixtures/lab-2026-12-22/intent-r3-ssh.yaml\n",
        "\ncml r3-management ",
        'lab_tcp "$address" 22',
        "snap console",
        "\nrm -f output/lab/known_hosts\ntestbed=$ssh_testbed\nsnap ssh",
        '"$here/compare_captures.py" "$run/console" "$run/ssh"',
        "expect_exit same-data 0",
        'compare console ssh access-path; expect_exit access-path 0 "$?"',
        "\nlab_finish\n",
    ]
    positions = [text.index(step) for step in steps]
    assert positions == sorted(positions)
    assert "features=ospf,bgp,routing,interface\n" in text
    assert text.count("lab_not_reachable ") == 2
    # it changes nothing, so it can sit between the run that adds R3 and the ones that use it
    code = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    for action in ("lab_reset", "ctl ", "add-r3", "remove-r3", "change.sh", "configure"):
        assert action not in code, action
    # step N in the log is step N in the header
    assert re.findall(r'^step "(\d/6)', text, re.M) == [f"{n}/6" for n in range(1, 7)]
    header = [line[4:6] for line in text.splitlines() if re.match(r"^#   \d\. ", line)]
    assert header == [f"{n}." for n in range(1, 7)]


def test_the_link_stop_run_checks_its_files_before_any_login_and_starts_the_link_on_every_way_out(root):
    text = (root / "scripts" / "lab" / "run-link-stop.sh").read_text(encoding="utf-8")
    assert "This is the run recorded in fixtures/lab-2026-12-22/link-stop." in _run_header(text)
    steps = [
        'export NCV_TESTBED="${NCV_TESTBED:-testbeds/lab-r3.yaml}"\nlab_link_stop_fits || exit 2\n',
        "\nlab_init link-stop\n",
        "\ntrap start_link_then_cleanup EXIT\n",
        "ctl wait-r3-up 60 ",
        "snap pre ",
        'compare pre pre baseline; rc=$?\nexpect_exit baseline 0 "$rc"',
        "\nstopped=1 ",
        "cml stop-r3-link ",
        "ctl wait-r3-down 60 ",
        "\nsleep 15\n",
        "snap post ",
        'compare pre post change; expect_exit change 1 "$?"',
        'expect_findings change "$out-change" scripts/lab/expect-link-stop.txt',
        'cml start-r3-link || { step "the link did not start"; exit 1; }\nstopped=0\n',
        "ctl wait-r3-up 120 ",
        "\nlab_finish\n",
    ]
    positions = [text.index(step) for step in steps]
    assert positions == sorted(positions)
    assert "\nintent=scripts/lab/intent-second-platform-cat8000v.yaml\n" in text
    # the one trap ends with _lib.sh's own cleanup, which it replaces
    code = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    assert re.findall(r"\btrap .*", code) == ["trap start_link_then_cleanup EXIT"]
    body = code[code.index("start_link_then_cleanup() {") : code.index("\n}\n")]
    assert body.endswith("\n  lab_cleanup") and "cml start-r3-link" in body and "exit" not in body
    # no router gets a command, and it needs what the run before it left
    for action in ("lab_reset", "ctl reset", "ctl setup", "shut", "add-r3", "cml remove-r3"):
        assert action not in code, action


def test_the_second_platform_run_checks_its_platform_first_and_adds_r3_after_the_reset(root):
    text = (root / "scripts" / "lab" / "run-second-platform.sh").read_text(encoding="utf-8")
    header = " ".join(line.removeprefix("#").strip() for line in text.splitlines()[1:7])
    assert "With iosv, this is the run recorded in fixtures/lab-2026-11-21/second-platform-iosv," in header
    assert (
        "with cat8000v the one in fixtures/lab-2026-12-19/second-platform-cat8000v and, with R1's"
        " status rule, the ones in fixtures/lab-2026-12-20/second-platform-cat8000v and"
        " fixtures/lab-2026-12-22/second-platform-cat8000v." in header
    )
    assert "An nxosv9000 attempt on 2026-11-21 stopped before any capture" in header
    steps = [
        '. "$here/_lib.sh"',
        "case ${1:-} in -h | --help) lab_print_header; exit 0 ;; esac",
        'platform-os "$platform"',
        'export NCV_TESTBED="${NCV_TESTBED:-testbeds/lab-r3.yaml}"',
        'lab_r3_testbed_fits "$platform" "$r3_os" || exit 2',
        # the intent and the prediction, checked before lab_init asks for a login
        'lab_second_platform_files "$platform" || exit 2',
        "lab_init second-platform",
        "\nlab_reset\n",
        'cml add-r3 "$platform"',
        "ctl setup-ospf ",
        "ctl setup-bgp ",
        "ctl setup-r3-link ",
        "ctl wait-r3-up 600 ",
        "snap pre ",
        'compare pre pre baseline; rc=$?\nexpect_exit baseline 0 "$rc"',
        "ctl r3-shut ",
        "ctl wait-r3-down 60 ",
        "sleep 15\n",
        "snap post ",
        'compare pre post change; expect_exit change 1 "$?"',
        'expect_findings change "$out-change" "scripts/lab/expect-second-platform-$platform.txt"',
        "ctl r3-noshut ",
        "ctl wait-r3-up 300 ",
        "snap restored ",
        'compare pre restored restored; expect_exit restored 0 "$?"',
        "\nlab_finish\n",
    ]
    positions = [text.index(step) for step in steps]
    assert positions == sorted(positions)
    assert "features=ospf,bgp,routing,interface\n" in text
    # Every platform's intent and prediction for its next run are in scripts/lab. A recorded run's
    # stay beside its evidence, and the run script reads neither.
    assert "\nintent=scripts/lab/intent-second-platform-$platform.yaml\n" in text
    assert "intent_dir" not in text and "files_dir" not in text
    code = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert [line for line in code if "fixtures/" in line] == []
    assert "compare $intent with $run/pre" in text
    assert "cml_lab.py remove-r3" in text
    assert 'remove-r3"' not in text and "cml remove-r3" not in text  # it leaves R3 in the lab
    assert "cap_start" not in text  # cml_capture.py captures the R1-R2 link only
    for platform in PLATFORMS:
        assert _second_platform_intent(root, platform).is_file()
        assert root.joinpath(*_second_platform_expect(platform)).is_file()


def test_the_admin_state_run_adds_the_tunnel_shuts_ethernet0_1_and_removes_the_tunnel_last(root):
    text = (root / "scripts" / "lab" / "run-admin-state.sh").read_text(encoding="utf-8")
    assert "This is the run recorded in fixtures/lab-2026-12-22/admin-state." in _run_header(text)
    steps = [
        "lab_init admin-state",
        "\nlab_reset\n",
        "ctl setup-tunnel ",
        "ctl wait-tunnel-up 60 ",
        "snap pre ",
        'compare pre pre baseline; rc=$?\nexpect_exit baseline 0 "$rc"',
        "ctl shut ",
        "ctl wait-tunnel-down 60 ",
        "snap post ",
        'compare pre post change; expect_exit change 1 "$?"',
        'expect_findings change "$out-change" scripts/lab/expect-admin-state.txt',
        "ctl noshut ",
        "snap restored ",
        'compare pre restored restored; expect_exit restored 0 "$?"',
        "\nctl reset ",
        "\nlab_finish\n",
    ]
    positions = [text.index(step) for step in steps]
    assert positions == sorted(positions)
    assert "features=routing,interface\n" in text
    assert "\nintent=fixtures/lab-2026-12-22/intent-admin-state.yaml\n" in text
    # one operator command is the whole change: the tunnel is set up and never touched again
    assert re.findall(r"^ctl (\S+)", text, re.M) == [
        "setup-tunnel",
        "wait-tunnel-up",
        "shut",
        "wait-tunnel-down",
        "noshut",
        "wait-tunnel-up",
        "reset",
    ]
    # the undo it names is the one change.sh has
    change = (root / "scripts" / "lab" / "change.sh").read_text(encoding="utf-8")
    assert "run scripts/lab/change.sh undo," in text and "\n  undo) cmd=noshut ;;\n" in change


TUNNEL_PLACES = (
    "README.md",
    "docs/LIVE.md",
    "docs/EXPLAIN.md",
    *(
        f"scripts/lab/{name}"
        for name in (
            "README.md",
            "labctl.py",
            "run-admin-state.sh",
            "expect-admin-state.txt",
        )
    ),
    *(
        f"fixtures/lab-2026-12-22/{name}"
        for name in ("SOURCE.md", "intent-admin-state.yaml", "expect-admin-state.txt")
    ),
)


def test_the_tunnel_is_never_called_a_failed_link(root):
    """R2 has no end for Tunnel100 and no packet crosses it. What the run showed is a GRE tunnel that
    lost its route to its destination, and every place says that or says less."""
    for name in TUNNEL_PLACES:
        text = " ".join((root / name).read_text(encoding="utf-8").replace("#", " ").split())
        for sentence in re.split(r"(?<=[.:;])\s", text):
            if "tunnel" in sentence.lower() and "failed link" in sentence:
                assert "not a failed link" in sentence, (name, sentence)


# run-session.sh runs the scripts that source _lib.sh after asking for the logins once. Its
# `case` is the one place a session name meets its script, so a run added here and forgotten there
# would never run.

BRANCH_RUNS = (
    "probe.sh",
    "run-ospf-deadtimer.sh",
    "run-ibgp.sh",
    "run-bgp-vrf.sh",
    "run-admin-state.sh",
    "run-ssh-path.sh",
    "run-second-platform.sh",
    "run-r3-ssh.sh",
    "run-link-stop.sh",
)


def _session_map(root):
    """{session name pattern: script} from session_script's case in run-session.sh."""
    text = (root / "scripts" / "lab" / "run-session.sh").read_text(encoding="utf-8")
    body = text[text.index("session_script() {") :]
    body = body[: body.index("\n}\n")]
    return dict(re.findall(r'^\s+([\w:*-]+)\) echo "([\w.-]+)', body, re.M))


def test_every_session_name_names_a_script_that_exists_and_every_lib_sh_run_has_a_name(root):
    lab = root / "scripts" / "lab"
    names = _session_map(root)
    assert set(names) == {
        "probe",
        "ospf-deadtimer",
        "ibgp",
        "bgp-vrf",
        "admin-state",
        "ssh-path",
        "second-platform:*",
        "r3-ssh",
        "link-stop",
        "reset",
        "remove-r3",
        "enable-retry",
    }
    assert (names["reset"], names["remove-r3"]) == ("labctl.py", "cml_lab.py")
    assert names["enable-retry"] == "labctl.py"
    for script in names.values():
        assert (lab / script).is_file(), script
    sourcing = {
        path.name for path in lab.glob("*.sh") if '\n. "$here/_lib.sh"\n' in path.read_text(encoding="utf-8")
    }
    # run-always-on.sh is the one run with no session name: a session is for the CML lab, and Cisco's
    # always-on sandboxes are reached without it (tests/test_always_on.py)
    assert "run-always-on.sh" in sourcing
    assert sourcing - {"run-session.sh", "run-always-on.sh"} == set(BRANCH_RUNS)  # a new one goes here too
    assert set(BRANCH_RUNS) <= set(names.values())
    for name, script in names.items():
        if script.endswith(".sh"):  # the session finds each run's log by the name it gives lab_init
            run_name = name.removesuffix(":*")
            assert f"\nlab_init {run_name}\n" in (lab / script).read_text(encoding="utf-8"), script


def test_each_run_script_that_takes_no_arguments_says_so_before_anything_else(root):
    """So `-h` prints the header instead of asking for the logins and resetting the routers."""
    lab = root / "scripts" / "lab"
    start = '\nset -uo pipefail\nhere=$(cd "$(dirname "$0")" && pwd)\n. "$here/_lib.sh"\n'
    start += 'lab_takes_no_arguments "$@"\n'
    for script in (name for name in BRANCH_RUNS if name != "run-second-platform.sh"):
        text = (lab / script).read_text(encoding="utf-8")
        assert text[text.index("\nset -uo pipefail\n") :].startswith(start), script


def test_only_a_session_that_names_enable_retry_refuses_a_router_on_purpose(root):
    """It gives R2 wrong enable passwords, so no other script may call it and no default holds it."""
    lab = root / "scripts" / "lab"
    scripts = {path.name: path.read_text(encoding="utf-8") for path in lab.glob("*.sh")}
    assert [name for name, text in scripts.items() if "enable-retry" in text] == ["run-session.sh"]
    (default,) = re.findall(r"names=\((.*?)\)\n", scripts["run-session.sh"].replace('names=("$@")\n', ""))
    assert default.split() == ["probe", "ospf-deadtimer", "ibgp", "bgp-vrf", "reset"]


def test_the_session_defaults_to_the_runs_that_need_only_the_three_logins_and_never_traces(root):
    text = (root / "scripts" / "lab" / "run-session.sh").read_text(encoding="utf-8")
    assert "names=(probe ospf-deadtimer ibgp bgp-vrf reset)\n" in text
    assert "set -x" not in text
    order = [
        'session_script "$name" >/dev/null',
        '"$here/cml_lab.py" platform-os',
        "\nlab_vpn_up\n",
        "\nlab_logins\n",
        "lab_ssh_login",
        "trap session_cleanup EXIT",
        '"$here/cml_lab.py" check-login',
        '"$here/labctl.py" enable-check',
        "trap on_interrupt INT",
        'NCV_STAMP="$stamp-$n" bash "$here/$script"',
    ]
    positions = [text.index(step) for step in order]
    assert positions == sorted(positions)
    assert re.findall(r"\$\{?NCV_\w+_PASS", text) == []  # no line ever expands a password


def _flat(path):
    """A script's or the README's text with its line breaks and comment marks taken out, so a
    sentence that wraps still reads as one."""
    return " ".join(path.read_text(encoding="utf-8").replace("\n#", "\n").split())


def test_exit_4_is_worded_the_same_wherever_it_is_explained(root):
    """On 2026-12-19 the management addresses answered ping and port 23 and refused port 22, so
    "do not answer" stopped being exact. The line run-ssh-path.sh logs, its header, the session
    table, and the README all say what the script tests: a TCP connect to port 22 on both."""
    lab = root / "scripts" / "lab"
    words = "the management addresses do not both accept TCP port 22"
    texts = {name: _flat(lab / name) for name in ("run-ssh-path.sh", "run-session.sh", "README.md")}
    assert {name: text.count(words) for name, text in texts.items()} == {
        "run-ssh-path.sh": 3,  # its header twice, and the line it logs
        "run-session.sh": 1,  # the session table's meaning
        "README.md": 4,  # the script table, the SSH path, running a session, the exit table
    }
    for name, text in texts.items():
        assert "addresses do not answer in this sandbox" not in text, name


def test_a_failed_probe_names_the_enable_password_wherever_its_exit_1_is_explained(root):
    """A probe's exit 1 used to read as the CML login or a console connection. On 2026-12-19 it
    was the enable password, three times."""
    lab = root / "scripts" / "lab"
    probe, session, readme = (_flat(lab / name) for name in ("probe.sh", "run-session.sh", "README.md"))
    asked = "or a router refuses the enable password when its connect asks for it"
    three = "(the CML login, a console connection, or the enable password)"
    assert asked in probe  # its header
    assert 'step "the probe could not connect to a router, or a router refused the enable password' in probe
    assert f"a probe that failed {three}" in session  # its header
    assert asked in readme
    assert f"a failed probe {three}" in readme
    assert "(for `probe`: the CML login, a console connection, or the enable password failed;" in readme
    for text in (probe, session, readme):
        assert "CML login or a console connection failed" not in text


def test_every_lab_script_has_a_readme_row_and_every_row_names_a_file(root):
    lab = root / "scripts" / "lab"
    readme = (lab / "README.md").read_text(encoding="utf-8")
    table = readme[readme.index("| Script | What it does |") :].split("\n\n")[0]
    rows = [line for line in table.splitlines() if line.startswith("| `")]
    named = [name for row in rows for name in re.findall(r"`([^`]+)`", row.split(" | ")[0])]
    for name in named:
        assert list(lab.glob(name.replace("<platform>", "*"))), name
    scripts = {path.name for path in lab.iterdir() if path.suffix in (".sh", ".py")}
    assert scripts <= set(named), sorted(scripts - set(named))


def _capturing_scripts(lab):
    """Every shell script here that takes a capture, by name: through _lib.sh's `snap`, through a
    `snap` of its own, or with `ncv snapshot` directly."""
    texts = {path.name: path.read_text(encoding="utf-8") for path in lab.glob("*.sh")}
    texts.pop("_lib.sh")
    texts.pop("run-always-on.sh")  # it captures no router of the CML lab, which the SSH section is about
    return {name: text for name, text in texts.items() if re.search(r"^snap |ncv snapshot", text, re.M)}


def test_the_readme_names_the_runs_that_can_be_pointed_at_the_ssh_testbed(root):
    """Only _lib.sh's `snap` captures through NCV_TESTBED, so only a run that sources _lib.sh and
    never sets NCV_TESTBED itself can capture over SSH. The SSH section names exactly those, and
    names every other capturing script as one that keeps its own testbed."""
    lab = root / "scripts" / "lab"
    scripts = _capturing_scripts(lab)
    through_lib = {
        name for name, text in scripts.items() if '. "$here/_lib.sh"' in text and "NCV_TESTBED=" not in text
    }
    assert through_lib == {
        "run-ospf-deadtimer.sh",
        "run-ibgp.sh",
        "run-bgp-vrf.sh",
        "run-admin-state.sh",
    }
    readme = (lab / "README.md").read_text(encoding="utf-8")
    section = " ".join(readme[readme.index("## The SSH path") :].split("\nThe steps:")[0].split())
    pointable = section[section.index("With that file in place") : section.index("No run has gone over SSH")]
    others = section[section.index("The others use their own testbed") :]
    assert set(re.findall(r"`(run-[\w-]+\.sh)`", pointable)) == through_lib
    assert set(re.findall(r"`([\w-]+\.sh)`", others)) == set(scripts) - through_lib
    for name in set(scripts) - through_lib:
        text = scripts[name]
        assert "NCV_TESTBED=" in text or "--testbed testbeds/lab.yaml" in text, name


PREDICTED_TABLES = [
    ("## The OSPF dead-timer run", "expect-ospf-deadtimer.txt"),
    ("## The iBGP run", "expect-ibgp.txt"),
    ("## The BGP VRF run", "expect-bgp-vrf.txt"),
    ("## The second-platform run", "expect-second-platform-iosv.txt"),
]
COUNT_WORDS = {
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
}


def test_the_count_words_name_each_number_from_two_to_twenty_once_in_order():
    """The sweep example test reads the run count from this table, so a word off by one would
    pass a wrong example once the runs reach it."""
    assert list(COUNT_WORDS.values()) == list(range(2, 21))


ADDRESS = r"\d+\.\d+\.\d+\.\d+(?:/\d+)?"


@pytest.mark.parametrize(("title", "name"), PREDICTED_TABLES)
def test_each_readme_prediction_table_names_the_findings_in_its_expect_file(root, title, name):
    """The README's table of a 2026-11-21 run is the same prediction as the expected file the run
    checks its report against: the change row names every policy, device, and address in the
    file and no other address, its count is the file's, and the other two rows are clean."""
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index(title) :]
    section = section[: section.index("\n## ", 1)]
    table = section[section.index("Predicted findings, pinned on synthetic snapshots") :]
    rows = {
        line.split(" | ")[0]: line.split(" | ")[1:]
        for line in table.splitlines()
        if line.startswith("| pre vs")
    }
    assert rows["| pre vs pre"] == ["0", "none |"]
    assert rows["| pre vs restored"] == ["0", "none |"]
    ((exit_code, cell),) = [value for key, value in rows.items() if key.startswith("| pre vs post")]
    assert exit_code == "1"
    expected = _expected(root, *RECORDED, name)
    assert set(re.findall(ADDRESS, cell)) == {
        re.search(ADDRESS + "$", path).group() for _, _, path in expected
    }
    for policy, device, _ in expected:
        assert f"`{policy}`" in cell and device in cell, (policy, device)
    count = re.match(r"(\w+)[:,]", cell)  # "nine: ...", "five, all in vrf NCV: ..."
    if count:
        assert COUNT_WORDS.get(count.group(1)) == len(expected), count.group(1)


def test_the_next_sessions_table_lists_its_command_in_order_and_adds_up(root):
    """tests/test_lab_lib.py runs the command itself with the lab replaced."""
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("## The next session") :]
    section = section[: section.index("\n## ", 1)]
    commands = [line.split()[2:] for line in section.splitlines() if line.startswith("    bash ")]
    whole, shorter = commands
    rows = [line.strip("| ").split(" | ") for line in section.splitlines() if line.startswith("| ")][1:]
    minutes = {row[0].strip("`"): float(re.match(r"[\d.]+", row[1]).group()) for row in rows}
    checks, *names = minutes
    assert checks == "the login and enable checks" and names == whole
    link_stop = minutes["link-stop"]
    assert f"About {sum(minutes.values()):.0f} minutes when everything goes as predicted" in section
    assert shorter == [name for name in whole if name != "link-stop"]
    assert f"That is about {sum(minutes.values()) - link_stop:.0f} minutes:" in section
    for name in whole:
        assert name.split(":")[0] in {known.split(":")[0] for known in _session_map(root)}
    # the two commands given inside a sentence: the whole one's names in its order, and their minutes
    # with the checks, rounded up
    inline = re.findall(
        r"`bash scripts/lab/run-session\.sh ([^`]+)`[^.]*? about (\d+) minutes", " ".join(section.split())
    )
    assert [names for names, _ in inline] == [
        "probe admin-state enable-retry",
        "remove-r3 reset enable-retry",
    ]
    for names, stated in inline:
        assert [name for name in whole if name in names.split()] == names.split()
        assert math.ceil(minutes[checks] + sum(minutes[name] for name in names.split())) == int(stated)


def test_the_readmes_link_stop_table_is_the_expect_file(root):
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("## The link-stop run") :]
    section = section[: section.index("\n## ", 1)]
    rows = [line.split(" | ")[1:] for line in section.splitlines() if line.startswith("| pre vs")]
    assert rows[0] == ["0", "none |"] and rows[1][0] == "1" and len(rows) == 2
    expected = _expected(root, *NEXT, "expect-link-stop.txt")
    cell = rows[1][1]
    assert COUNT_WORDS[cell.split(":")[0]] == len(expected)
    assert set(re.findall(ADDRESS, cell)) == {
        re.search(ADDRESS + "$", path).group() for _, _, path in expected
    }
    assert set(re.findall(r"`(V_\w+)`", cell)) == {policy for policy, _, _ in expected}
    assert "`NOTE R2 unlisted`" in section


def test_the_readmes_admin_state_table_is_the_expect_file(root):
    """The three findings, in the change row, and the reasons under the table, word for word."""
    check = _load_script(root, "check_findings.py")
    path = root.joinpath(*NEXT, "expect-admin-state.txt")
    text = path.read_text(encoding="utf-8")
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("## The admin-state run") :]
    section = section[: section.index("\n## ", 1)]
    rows = [line.split(" | ")[1:] for line in section.splitlines() if line.startswith("| pre vs")]
    assert [row[0] for row in rows] == ["0", "1", "0"]
    assert rows[0][1] == rows[2][1] == "none |"
    change = re.sub(r"[`|]", "", rows[1][1])
    assert change.startswith("three: ")
    assert sorted(change.strip().removeprefix("three: ").split("; ")) == [
        " ".join(finding) for finding in _expected(root, *NEXT, path.name)
    ]
    reasons = [" ".join(line[4:]) for line in check.parse_expected_reasons(text, path.name)]
    assert len(reasons) == 2
    for reason in reasons:
        assert f"    {reason}\n" in section
    assert "`NOTE R1 config +1 -0`" in section
    assert check.parse_expected_notes(text, path.name) == {("NOTE", "R1", "config", "+1", "-0")}


def _indented_blocks(text):
    """The README's indented code blocks, each as its lines with the four-space indent removed."""
    blocks, current = [], []
    for line in [*text.splitlines(), ""]:
        if line.startswith("    ") and line.strip():
            current.append(line[4:])
        elif current:
            blocks.append(current)
            current = []
    return blocks


def test_each_configuration_block_in_the_readme_is_what_its_builder_sends(root):
    """Each block that shows what a command sends is the builder's output, indented the way IOS
    shows it (less the `exit` that only leaves the ACL's mode); R3's NX-OS day-0 configuration is
    exactly what add-r3 echoes."""
    labctl = _load_script(root, "labctl.py")
    cml = _load_script(root, "cml_lab.py")
    blocks = _indented_blocks((root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8"))
    stripped = [[line.strip() for line in block] for block in blocks]
    for lines in (
        labctl.bgp_block_lines(),
        labctl.ospf_block_lines(),
        labctl.ibgp_setup_lines("R1"),
        labctl.vrf_setup_lines("R1"),
        labctl.r3_link_lines(),
        labctl.tunnel_setup_lines(),
    ):
        assert [line for line in lines if line != "exit"] in stripped, lines[0]
    day0 = cml.redact(cml.day0_config("nxosv9000", "not-a-real-password"), "not-a-real-password")
    assert day0.splitlines() in blocks
    cat8000v = cml.day0_config("cat8000v", "x").splitlines()
    assert cat8000v[len(cml.ios_day0("x", "GigabitEthernet1")) :] in blocks


def _lib_function(root, name):
    """One function of _lib.sh, from its first line to its closing brace."""
    text = (root / "scripts" / "lab" / "_lib.sh").read_text(encoding="utf-8")
    start = text.index(f"\n{name}() {{\n")
    return text[start : text.index("\n}\n", start) + 3]


NOTES_START = re.compile(r"^Not checked by this intent")
NOTES_END = re.compile(r"^_ncv .*report format")


def _awk_notes(lines):
    """What lab_report_notes's awk prints: from the heading line, up to the footer line, no blank
    lines. The two patterns are the ones in _lib.sh, which the test below holds to the text."""
    on, printed = False, []
    for line in lines:
        on = on or bool(NOTES_START.search(line))
        on = on and not NOTES_END.search(line)
        if on and line.split():
            printed.append(line)
    return printed


def test_the_notes_a_run_prints_are_the_reports_own_section_from_its_heading_to_its_footer(root, tmp_path):
    """lab_report_notes prints the "Not checked by this intent" section of report.md, as ncv wrote
    it. Its two patterns are read here against a report ncv writes, so a heading or footer that
    report.py rewords fails here and not in a live run. The report is a replay of the 2026-12-19
    captures with the next cat8000v intent: R2 is listed, R1 has one config line added (the
    `shutdown`), and no interface is listed, since R1's status rule names Ethernet0/3. It never
    sets unexpected: check_findings.py judges the notes a file predicts, from report.json."""
    body = _lib_function(root, "lab_report_notes")
    start, end = NOTES_START.pattern, NOTES_END.pattern
    # to the terminal and the log: the person running the session reads the notes as they come
    assert f'awk \'/{start}/ {{ on = 1 }} /{end}/ {{ on = 0 }} on && NF\' "$md" | tee -a "$log"\n' in body
    assert body.count('| tee -a "$log"') == 3  # the two one-line messages go to both as well
    assert f"grep -q '{start}'" in body
    assert "unexpected" not in body and "step " not in body
    assert _lib_function(root, "expect_findings").endswith('  lab_report_notes "$report"\n}\n')
    lab = root / "fixtures" / "lab-2026-12-19" / "second-platform-cat8000v"
    intent = _second_platform_intent(root, "cat8000v")
    report = tmp_path / "change"
    code = main(
        ["diff", str(lab / "pre"), str(lab / "post"), "--intent", str(intent), "--report", str(report)]
    )
    assert code == 1
    lines = (report / "report.md").read_text(encoding="utf-8").splitlines()
    assert NOTES_END.search(lines[-1])
    first = _not_checked_markdown(
        not_checked(load_intent(intent), load_snapshot(lab / "pre"), load_snapshot(lab / "post"))
    )[0]
    assert NOTES_START.search(first)
    notes = _awk_notes(lines)
    assert notes == [
        first,
        "- Devices in the snapshots that the intent does not list: 1",
        "  - `R2`",
        "- Config lines on the intent's devices that differ between the snapshots and that no rule names:",
        "  - `R1`: 1 added, 0 removed",
        "- Interfaces on the intent's devices whose status differs between the snapshots and that no status"
        " rule names: none",
    ]
    assert not any(line.startswith("== ") for line in notes)  # none can pass for a step line


def test_one_function_warns_of_a_password_in_the_log_and_the_exit_trap_calls_it_last(root):
    """So a run that stops early scans its log too. lab_finish no longer scans, and neither does
    the probe, whose exit trap does it, so neither warns twice. run-session.sh has an exit trap
    of its own, which keeps the transcripts and then calls the same function. stopped_at drops the
    warning, so a session table never names it as the step a run stopped at."""
    lab = root / "scripts" / "lab"
    warn = _lib_function(root, "lab_warn_if_log_holds_a_password")
    (message,) = re.findall(r'step "(a password value appears in [^"]+)"', warn)
    cleanup = _lib_function(root, "lab_cleanup")
    # the trap is lab_cleanup alone: anything after it, an `exit` above all, could change a run's exit
    assert _lib_function(root, "lab_init").endswith("\n  trap lab_cleanup EXIT\n}\n")
    assert "exit" not in cleanup and "return" not in cleanup
    assert cleanup.endswith("\n  lab_warn_if_log_holds_a_password\n}\n")
    assert cleanup.index("cap_stop") < cleanup.index("lab_warn_if_log_holds_a_password")
    assert "password" not in _lib_function(root, "lab_finish")
    texts = {path.name: path.read_text(encoding="utf-8") for path in lab.glob("*.sh")}
    words = "a password value appears in"
    assert sorted(name for name, text in texts.items() if words in text) == ["_lib.sh", "run-session.sh"]
    assert texts["_lib.sh"].count(words) == 1 and texts["run-session.sh"].count(words) == 1  # stopped_at
    assert [name for name, text in texts.items() if "lab_log_holds_a_password" in text] == ["_lib.sh"]
    # no run script and no probe calls the warning itself: its exit trap already does, once
    callers = sorted(name for name, text in texts.items() if "lab_warn_if_log_holds_a_password" in text)
    assert callers == ["_lib.sh", "run-session.sh"]
    session = texts["run-session.sh"]
    assert session.count("lab_warn_if_log_holds_a_password") == 1
    assert "trap lab_cleanup" not in session
    own = session[session.index("\nsession_cleanup() {\n") : session.index("\ntrap session_cleanup EXIT\n")]
    assert own.endswith("\n  lab_warn_if_log_holds_a_password\n}")
    assert own.index("keep_transcripts.py") < own.index("lab_warn_if_log_holds_a_password")
    assert "exit" not in own and "return" not in own
    assert session.count(" EXIT\n") == 1  # nothing replaces the trap later
    stopped_at = session[
        session.index("stopped_at() {") : session.index("\n}\n", session.index("stopped_at() {"))
    ]
    (pattern,) = re.findall(r"-e '/(\^== \[0-9:\]\* a password value[^/]*)/d'", stopped_at)
    assert re.search(pattern, "== 12:00:05 " + message.replace("$log", "output/lab/ibgp-t-3.log"))
    assert "the run stopped with a packet capture running" in stopped_at
    link_stop = texts["run-link-stop.sh"]
    (message,) = re.findall(r'step "(the run stopped with [^"]+)"', link_stop)
    assert re.search(r"the run stopped with the R1-R3 link stopped", message)
    assert "-e '/^== [0-9:]* the run stopped with the R1-R3 link stopped/,$d'" in stopped_at


def test_both_second_platform_entry_points_check_its_two_files_with_one_helper_before_any_login(root):
    """run-session.sh asks for the logins before the run script starts, so it makes the run's own
    check first, through the same helper, and a missing file costs no typed login."""
    lab = root / "scripts" / "lab"
    helper = _lib_function(root, "lab_second_platform_files")
    assert (
        'lab_inputs_fit "$1" "scripts/lab/intent-second-platform-$1.yaml"'
        ' "scripts/lab/expect-second-platform-$1.txt"\n' in helper
    )
    assert "is missing, and the $name run needs it; nothing was changed." in _lib_function(
        root, "lab_inputs_fit"
    )
    run = (lab / "run-second-platform.sh").read_text(encoding="utf-8")
    session = (lab / "run-session.sh").read_text(encoding="utf-8")
    call = 'lab_second_platform_files "$platform" || exit 2'
    for text, before in ((run, "\nlab_init second-platform\n"), (session, "\nlab_vpn_up\n")):
        assert text.count("lab_second_platform_files") == 1
        assert text.index('lab_r3_testbed_fits "$platform" "$r3_os"') < text.index(call) < text.index(before)
    # the helper's two paths are the ones the run reads
    assert "\nintent=scripts/lab/intent-second-platform-$platform.yaml\n" in run
    assert 'expect_findings change "$out-change" "scripts/lab/expect-second-platform-$platform.txt"' in run


def test_the_link_stop_run_and_the_session_check_its_testbed_and_files_with_one_helper(root):
    """run-link-stop.sh would exit 2 for a missing testbed in the middle of a session, and a run that
    exits 2 stops it. So the session asks the same question before the first prompt."""
    lab = root / "scripts" / "lab"
    helper = _lib_function(root, "lab_link_stop_fits")
    platform = _load_script(root, "cml_lab.py").PLATFORM_TABLE["cat8000v"]
    assert f"lab_r3_testbed_fits cat8000v {platform.os} &&" in helper
    files = "scripts/lab/intent-second-platform-cat8000v.yaml scripts/lab/expect-link-stop.txt"
    assert f"lab_inputs_fit link-stop {files}\n" in helper
    session = (lab / "run-session.sh").read_text(encoding="utf-8")
    run = (lab / "run-link-stop.sh").read_text(encoding="utf-8")
    for text, before in ((session, "\nlab_vpn_up\n"), (run, "\nlab_init link-stop\n")):
        assert text.count("lab_link_stop_fits || exit 2") == 1
        assert text.index("lab_link_stop_fits || exit 2") < text.index(before)


def test_the_second_platform_file_check_reads_both_files_with_check_inputs_once_both_exist(root):
    """The helper names a missing file and stops there, so a missing one is all stderr says, and
    reads both with check_inputs.py only when both exist. Exit 2 is check_inputs.py's refusal,
    whose lines are already on stderr; any other exit means it could not run."""
    helper = _lib_function(root, "lab_inputs_fit")
    found, read = helper.index('[ "$missing" -eq 0 ] || return 1\n'), helper.index('"$here/check_inputs.py"')
    assert found < read
    call = '"${py:-${NCV_PYTHON:-.venv/bin/python}}" "$here/check_inputs.py" "$intent_file" "$expect_file"\n'
    assert call in helper
    assert helper.endswith(
        "  case $? in\n"
        "    0) return 0 ;;\n"
        "    2) return 1 ;;\n"
        '    *) echo "could not run scripts/lab/check_inputs.py; is the .venv set up?" >&2; return 1 ;;\n'
        "  esac\n}\n"
    )


def test_cap_stop_logs_a_step_when_link_pcap_py_exits_with_anything_but_0(root):
    """cap_stop in _lib.sh takes the tool's exit on the line right after the pipe, so nothing in
    between can change PIPESTATUS. run-bgp-holdtimer.sh keeps its own copy of the pipe, and
    tests/test_lab_lib.py runs that script whole. Step 3 of publishing a run names the step of
    each."""
    cap_stop = _lib_function(root, "cap_stop")
    assert cap_stop.startswith("\ncap_stop() {\n  local rc\n")
    assert (
        '    "$py" "$here/link_pcap.py" "$run/link.pcap" 2>&1 | tee "$out-pcap.txt" | tee -a "$log"\n'
        "    rc=${PIPESTATUS[0]}\n"
        '    [ "$rc" -eq 0 ] || step "no packet timeline: link_pcap.py exited $rc, and $out-pcap.txt holds'
        ' what it printed instead"\n'
    ) in cap_stop
    readme = " ".join((root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8").split())
    publishing = readme[readme.index("## Publishing a run") :]
    step = publishing[publishing.index(" 3. The sanitizer") : publishing.index(" 4. Keep the run's intent")]
    assert 'holds a "no packet timeline" or "no packet summary" step, that file is not a summary' in step


def test_the_sweep_example_is_the_count_word_of_the_runs_published_now(root):
    """sweep.sh's usage line, its header, and step 11 of the README give one example: the old count
    word and its ordinal, as the next publication sweeps them. So the example's count word is the
    number of runs published now, and the three cannot drift apart."""
    lab = root / "scripts" / "lab"
    script = (lab / "sweep.sh").read_text(encoding="utf-8")
    readme = (lab / "README.md").read_text(encoding="utf-8")
    step = readme[readme.index("\n11. Sweep for sentences") : readme.index("\n12. ")]
    found = [
        re.search(r'^usage=".*, for example sweep\.sh ([a-z]+) ([a-z]+)"$', script, re.M),
        re.search(
            r"^# Give the old count word and its ordinal, for example `sweep\.sh ([a-z]+) ([a-z]+)`",
            script,
            re.M,
        ),
        re.search(r"for example `bash scripts/lab/sweep\.sh ([a-z]+) ([a-z]+)`", step),
    ]
    assert all(found), found
    examples = {match.groups() for match in found}
    assert len(examples) == 1, examples
    ((word, _),) = examples
    assert COUNT_WORDS[word] == len(list((root / "fixtures").glob("lab-*/*/pre")))


def _sweep_phrases(root):
    """The phrases sweep.sh searches for besides the count words, one per line of its array."""
    text = (root / "scripts" / "lab" / "sweep.sh").read_text(encoding="utf-8")
    body = text[text.index("\nphrases=(\n") + len("\nphrases=(\n") : text.index("\n)\n")]
    return [re.fullmatch(r"  '([^']+)'", line).group(1) for line in body.splitlines()]


def test_the_readme_sweep_step_lists_the_phrases_sweep_sh_searches_for(root):
    """Publishing a run, step 11: the README shows the list the script holds, so a reader can see
    what the sweep covers, and the two cannot drift apart."""
    readme = (root / "scripts" / "lab" / "README.md").read_text(encoding="utf-8")
    step = readme[readme.index("\n11. Sweep for sentences") : readme.index("\n12. ")]
    phrases = _sweep_phrases(root)
    assert len(phrases) == len(set(phrases)) > 10
    assert "|".join(phrases) in [line.strip() for line in step.splitlines()]
    assert "bash scripts/lab/sweep.sh" in step
    script = (root / "scripts" / "lab" / "sweep.sh").read_text(encoding="utf-8")
    assert "git grep -n -i -I --untracked -E " in script
    assert "-- . ':!HANDOFF.md' ':!docs/artifacts/*.svg'" in script
    assert "_lib.sh" not in script


# Where the repository says the next run's V_OPER prediction has been checked by replay and not
# in the lab with an IOSv or NX-OS R3. The 2026-12-20 Catalyst 8000V run made the caveats about
# the status rule, the report's interface note, and the cat8000v prediction false, and they were
# rewritten. The ones left wait for an IOSv or NX-OS run, which makes each of these false.
REPLAY_ONLY_CAVEATS = {
    "README.md": ["has not run: it is checked on synthetic snapshots and, for IOSv, by replaying"],
    "scripts/lab/README.md": [
        "With an IOSv or NX-OS R3 that finding is checked on synthetic snapshots and by replay only"
    ],
    "scripts/lab/run-second-platform.sh": [
        "prediction is checked on synthetic snapshots and, for iosv, by replaying the recorded"
    ],
    "scripts/lab/intent-second-platform-iosv.yaml": ["That prediction has not run on a device with an"],
    "scripts/lab/intent-second-platform-nxosv9000.yaml": [
        "That finding has been checked on synthetic snapshots, by replaying the recorded IOSv"
    ],
    "scripts/lab/expect-second-platform-iosv.txt": ["With an IOSv R3 it is checked by replay only."],
    "scripts/lab/expect-second-platform-nxosv9000.txt": [
        "by replay of the IOSv and Catalyst 8000V captures and, on a device"
    ],
}


# Where the repository says no run has been checked against a predicted note. The first published run
# whose expect file holds NOTE lines makes the sentence in that file false, and the README's with it.
NOTE_CAVEATS = {
    **{
        f"scripts/lab/expect-{name}.txt": ["This file has not run with its NOTE line"]
        for name in ("ospf-deadtimer", "ibgp", "second-platform-cat8000v", "second-platform-iosv")
    },
    "scripts/lab/README.md": ["note prediction has not run in a lab"],
}


@pytest.mark.parametrize("name", sorted(NOTE_CAVEATS))
def test_the_sweep_finds_each_caveat_the_first_run_with_a_predicted_note_makes_false(root, name):
    """As for the status prediction below: each line that holds such a sentence must match the
    pattern sweep.sh searches for, line by line. A rewrapped or reworded one fails here."""
    pattern = re.compile("|".join(_sweep_phrases(root)), re.IGNORECASE)
    lines = (root / name).read_text(encoding="utf-8").splitlines()
    for caveat in NOTE_CAVEATS[name]:
        holding = [line for line in lines if caveat in line]
        assert holding, caveat
        assert all(pattern.search(line) for line in holding), caveat


@pytest.mark.parametrize("name", sorted(REPLAY_ONLY_CAVEATS))
def test_the_sweep_finds_each_caveat_the_next_second_platform_run_makes_false(root, name):
    """Publishing a run, step 11, is how these sentences get found once a run has checked the
    status prediction in the lab with an IOSv or NX-OS R3. So each line that holds one must
    match the pattern sweep.sh searches for, as `git grep -i -E` reads it: line by line, in any
    case. A caveat reworded
    past the phrase list fails here. When a run is published and a caveat is rewritten, its
    entry here goes with it."""
    _assert_the_sweep_finds(root, name, REPLAY_ONLY_CAVEATS[name])


def _assert_the_sweep_finds(root, name, caveats):
    pattern = re.compile("|".join(_sweep_phrases(root)), re.IGNORECASE)
    lines = (root / name).read_text(encoding="utf-8").splitlines()
    for caveat in caveats:
        holding = [line for line in lines if caveat in line]
        assert holding, caveat
        assert all(pattern.search(line) for line in holding), caveat


# Where the repository says that no recorded run has shown the two endings of a V_OPER reason that
# read `enabled`, and that none holds the capture times in SOURCE.json. The next recorded run, of
# either collector, makes both sentences in docs/LIVE.md false. The others wait for a V_OPER from a
# recorded capture that holds the field.
NOT_YET_CAPTURED = {
    "docs/LIVE.md": [
        "No recorded run holds the field yet",
        "No recorded run holds these times yet",
    ],
    "scripts/lab/srlinux/README.md": ["No recorded run has shown either ending yet."],
}


# Where the repository says that no capture holds a failed link: each interface that went down in one was
# shut, or is a tunnel that lost its route to its destination. The first published capture of one makes
# each of these false.
FAILED_LINK_CAVEATS = {
    name: ["No capture holds a failed link yet"] for name in ("README.md", "docs/EXPLAIN.md")
}


@pytest.mark.parametrize("name", sorted(FAILED_LINK_CAVEATS))
def test_the_sweep_finds_each_sentence_the_first_capture_of_a_failed_link_makes_false(root, name):
    _assert_the_sweep_finds(root, name, FAILED_LINK_CAVEATS[name])


# Where the repository says that no script here has stopped a link of a real CML, and that the
# link-stop run has not run. Its first published run makes each of these false.
LINK_STOP_CAVEATS = {
    "scripts/lab/expect-link-stop.txt": ["This prediction has not run in a lab, and no script here has"],
    "scripts/lab/run-session.sh": ["remove-r3. Optional. It has not run in a lab"],
    "scripts/lab/cml_lab.py": ["UNVERIFIED on a real CML: the stop"],
    "scripts/lab/README.md": ["The link-stop run has not run", "This is one start with one login. It has"],
    "docs/LIVE.md": ["The link-stop run has not run"],
}


@pytest.mark.parametrize("name", sorted(LINK_STOP_CAVEATS))
def test_the_sweep_finds_each_sentence_the_first_link_stop_run_makes_false(root, name):
    _assert_the_sweep_finds(root, name, LINK_STOP_CAVEATS[name])


# Where the repository says that no capture has gone over SSH to R3. The first r3-ssh run that ends
# makes each of these false.
R3_SSH_CAVEATS = {
    "scripts/lab/run-session.sh": ["captures over SSH. It has not run in a lab"],
    "scripts/lab/cml_lab.py": ["None of this has run on a device or a real CML", "UNVERIFIED on a device"],
    "scripts/lab/README.md": ["The r3-ssh run has not run"],
    "docs/LIVE.md": ["The r3-ssh run has not run"],
    "testbeds/r3-ssh.yaml": ["This file has not run against a device, only against a made-up ssh."],
}


@pytest.mark.parametrize("name", sorted(R3_SSH_CAVEATS))
def test_the_sweep_finds_each_sentence_the_first_r3_ssh_run_makes_false(root, name):
    _assert_the_sweep_finds(root, name, R3_SSH_CAVEATS[name])


# Where the repository says that the admin-state run is prepared and has not run. Its first published
# run makes each of these false.
ADMIN_STATE_CAVEATS = {
    "scripts/lab/expect-admin-state.txt": ["This prediction has not run in a lab, and no capture holds a"],
    "scripts/lab/labctl.py": ["This has not run on a device."],
    "scripts/lab/run-session.sh": ["run-admin-state.sh: it has not run in a lab"],
    "scripts/lab/README.md": ["The admin-state run has not run"],
    "docs/LIVE.md": ["The admin-state run has not run"],
}


@pytest.mark.parametrize("name", sorted(ADMIN_STATE_CAVEATS))
def test_the_sweep_finds_each_sentence_the_first_admin_state_run_makes_false(root, name):
    _assert_the_sweep_finds(root, name, ADMIN_STATE_CAVEATS[name])


@pytest.mark.parametrize("name", sorted(NOT_YET_CAPTURED))
def test_the_sweep_finds_each_sentence_that_waits_for_the_admin_state_or_the_capture_times(root, name):
    """The same check for the two facts a capture began to hold after the 2026-12-20 run."""
    _assert_the_sweep_finds(root, name, NOT_YET_CAPTURED[name])
