"""Copy an ncv lab run for publishing: lab secrets and certificate bodies out, raw/ left behind.

Usage: sanitize_capture.py <run dir> <new destination dir>

The stages are the run directory's subdirectories that hold a config.json: pre/ post/
restored/ for a change run, console/ ssh/ for the SSH-path run. The source is checked before
anything is created, so a run it refuses leaves no half-made destination behind.

Only config.json is edited. A rule keeps a line's keywords, and its encryption type where one
comes before the secret, and replaces the secret and the rest of the line with `<removed>`. (An
Easy VPN client's lines are the exception: its `group` line keeps no type, since none is
documented there, nor does its `username` line when two spaces follow `password`.)
The DevNet sandbox routers carried four forms: `enable password|secret`, `username ...
password|secret`, the indented `password` of a console or vty line, and the body of a
`certificate self-signed` block up to its `quit`. The one secret line of the IOSv R3 captured
on 2026-11-21, `username admin privilege 15 secret 9 <hash>`, is the username rule's form. The
Catalyst 8000V R3 captured on 2026-12-19 carried that line too, and two forms no earlier capture
had held: `license udi pid C8000V sn <serial>`, and a certificate body that is not self-signed,
the `certificate ca 01` under `crypto pki certificate chain SLA-TrustPoint`.

Every other form here was written from Cisco's IOS, IOS XE, and NX-OS command references and
configuration guides (two from weaker sources: the key-wrap keys of a `radius server` block from
one Cisco technote, and HSRP's text password without the word `text` from examples outside
Cisco's pages) and was tried on made-up lines only, since no capture had held one. Two have met
a real line since, on the shared Catalyst 9000v captured on 2026-12-23: the `key` of a `tacacs
server` block, and the user of the last configuration change. No capture has held any other
of these:
`enable` and `username` with `algorithm-type`, `view`, or another keyword before the secret;
NX-OS's `username <name> password <type> <hash> role ...`; BGP `neighbor <address> password`;
`key-string`, on its own line in a key chain and after `authentication md5` on an HSRP, VRRP,
or GLBP line; those protocols' text password (`standby|vrrp|glbp [<group>] authentication [text]
<string>` on IOS, `authentication text <string>` in an NX-OS group); OSPF `authentication-key`
and `message-digest-key` on an interface or a virtual link, and OSPFv3's
`authentication|encryption ipsec spi`; TACACS+ and RADIUS keys in the `tacacs-server` and
`radius-server` lines, in a `tacacs server` or `radius server` block (`key`, `pac key`, and the
two keys of `key-wrap encryption-key`), as the `key` lines of `aaa server radius proxy`, after
`server-private`, as `server-key`, and as `client <address> key` under `aaa server radius
dynamic-author`; SNMP communities, `snmp-server host`
(whose next words hold the community, except on NX-OS's lines that give only the host's VRF or
source interface), the community map in IOS's and NX-OS's spellings, and `snmp-server user ...
auth ...` in its IOS and NX-OS forms; NTP's `authentication-key`, whose type comes after the
key; IKE's `crypto isakmp key`, every `pre-shared-key`, the `key` of an ISAKMP client group, an
IKEv2 profile's `pre-share key` and `password`, and an Easy VPN client's `group <name> key` and
`username ... password`; `ppp chap password` and `ppp pap sent-username ... password`; and the
user that `! Last configuration change ... by <user>` names. Before the first capture of a shared
sandbox (run-always-on.sh) these joined them: NX-OS's `username <name> sshkey`, `sshkey2`, and
`ssh-cert-dn`, and IOS's `key-hash`, which hold no secret but can name a person; `snmp-server
contact`, for the same reason; `key-octet-string` in a MACsec key chain; `ldap-server ... password`;
`vtp password`; `ip pim hello-authentication ah-md5`; and `ip msdp password` in its NX-OS and IOS
forms.
The body of any certificate in a `crypto pki certificate chain` goes too, an enrolled one
included.

Nokia SR Linux writes its secrets in two ways these rules did not know. Both were written from the
configuration of two SR Linux 26.7.2 containers in development. The first published captures of that
image, of 2026-12-23, held both: in each configuration three values and one certificate body went. One
is a hash or an encrypted string whose mark is a word, as in `$y$...`, `$aes1$...`, and
`$ar2$...`: the check on crypt hashes below takes it. The other is a certificate or key in PEM
form, between a `-----BEGIN` and an `-----END` marker, inside a quoted value: both markers stay
and what lies between them goes, on one line or over several.

An encryption type is one digit, so a secret of several digits is never taken for a type and
kept. A secret whose first word is a single digit, with more words after it, keeps that digit.
A rule replaces to the end of its line, so text that holds a rule's words, such as a
description, a banner line, or an `alias` command with `key-string` in it, loses what follows
them.

Two more checks stand behind the rules. Three shapes are replaced wherever they appear, whatever
keyword comes before them, and only the string goes, so the line still shows which keyword held
it: a crypt hash (`$<n>$...`, or a word of lowercase letters and digits between the dollar
signs); after a ` 7 `, a type 7 string that holds at least one letter; and after a ` 6 `, a type
6 string that ends in `AAB`, as IOS's samples do. NX-OS writes both types in double quotes: any
quoted string after a ` 7 ` goes, and after a ` 6 ` a quoted string of 20 or more base64
characters, so any quoted text after a 7, and a long quoted word after a 6, goes with them. A
type 7 string of digits only is caught only where a rule names its keyword, and a short password
often gives one: of random letter-and-digit passwords, about one in seven of four characters and
one in 55 of eight. A type 6 string that ends otherwise is caught only by a rule too. The second
check is on certificates: a body that meets a line which is neither hex nor `quit`, or the end
of the config, stops the copy, and so does a `-----BEGIN` marker with no `-----END` after it, a
banner line that happens to hold one included. The run is refused, by line number only, before
anything is created, where the old copy silently dropped the rest of the config.

Not caught: a plaintext secret under a keyword no rule names, or where no rule expects it. `ip
ftp password`, `mpls ldp neighbor <address> password`, `ip nhrp authentication`, and IS-IS's
passwords are four such forms. A public SSH key is no secret, but the comment at its end can name a
person and a PC (`user@host`), and on SR Linux it is kept: containerlab writes the SSH keys it finds
in the home folder into that router's configuration. Nothing here takes out a name where Cisco's
configuration has free text or a user: a user name itself, a description, a banner, `snmp-server
location`, a host name. On a device other people use, those can be theirs. An address stays too: two
of the Catalyst 9000v's were taken out by hand, as its SOURCE.md says. Read a copy before
publishing it, line by line for a platform no capture has come from yet or a device others share,
and record what was removed in the run's SOURCE.md.
tests/test_lab_scripts.py pins these rules and checks that the published fixtures are this
script's own output.
"""

import json
import re
import shutil
import sys
from pathlib import Path

USAGE = (
    "usage: sanitize_capture.py <run dir holding stage directories (pre/ post/ restored/, or console/ ssh/)>"
    " <new destination dir>"
)
RUN_ORDER = ("pre", "post", "restored")
SECTIONS = ("SOURCE.json", "bgp.json", "config.json", "interface.json", "ospf.json", "routing.json")
REMOVED = "<removed>"
# The encryption type some commands put before their secret (`0`, `3`, `5`, `6`, `7`, `8`, `9`):
# one digit, so that a secret made of several digits is never taken for a type and kept.
TYPE = r"(?: \d)?"
# An OSPF key, whose type comes before `md5` in IOS's reference and after it in NX-OS's.
OSPF_KEY = rf"(?:authentication-key|message-digest-key \d+{TYPE} md5){TYPE}"
# What follows the address on an NX-OS `snmp-server host` line that holds no community: the VRF
# to send in or to filter by, or the source interface, each with an optional port. NX-OS's
# references spell the VRF keywords with a hyphen and with an underscore, and write an interface
# as one word (`mgmt0`) or as a name with no digit and then a number (`ethernet 1/2`).
SNMP_HOST_NO_SECRET = (
    r"(?:(?:use|filter)[-_]vrf \S+|source-interface (?:[A-Za-z-]+ \d+(?:/\d+)*|\S+)(?: use[-_]vrf \S+)?)"
    r"(?: udp-port \d+)?"
)


def _rule(prefix: str) -> tuple[re.Pattern[str], str]:
    """A rule for a line that starts with `prefix` and holds a secret after it: the prefix stays
    and the rest becomes <removed>. A line with nothing after the prefix is left alone."""
    return re.compile(rf"^({prefix}) .*$"), rf"\1 {REMOVED}"


RULES = [
    # Logins. `(?:\S+ )*?` lets keywords such as `privilege 15`, `view <v>`, or `algorithm-type
    # scrypt` stand before the secret, and stops at the first `password` or `secret`.
    _rule(rf"enable (?:\S+ )*?(?:password|secret)(?: level \d+)?{TYPE}"),
    _rule(rf"\s*username \S+ (?:\S+ )*?(?:password|secret){TYPE}"),  # indented in an Easy VPN client
    # NX-OS's public key or certificate name of a user, and IOS's hash of one with its comment: no
    # secret, but the comment or the name can be a person's.
    _rule(r"username \S+ ssh(?:key2?|-cert-dn)"),
    _rule(r"\s+key-hash \S+"),
    # A console or vty line's password, and NX-OS's under a BGP neighbor.
    _rule(rf"\s+password{TYPE}"),
    # Routing protocols. `key-string` is a line of its own in a key chain and comes after
    # `authentication md5` on an HSRP, VRRP, or GLBP line. NX-OS's MACsec key chain has
    # `key-octet-string`.
    _rule(rf"\s*neighbor \S+ password{TYPE}"),
    _rule(rf"\s*(?:\S+ )*?key-(?:octet-)?string{TYPE}"),
    # First-hop redundancy text passwords. IOS: `standby|vrrp|glbp [<group>] authentication
    # [text] <string>`; `md5 key-chain <name>` holds no secret and stays. NX-OS: `authentication
    # text <string>` inside an `hsrp`, `vrrp`, or `glbp` group.
    _rule(r"\s+(?:standby|vrrp|glbp)(?: \d+)? authentication(?! md5 )(?: text)?"),
    _rule(r"\s+authentication text"),
    _rule(rf"\s*ip ospf authentication-key{TYPE}"),
    _rule(rf"\s*ip ospf message-digest-key \d+{TYPE} md5{TYPE}"),
    _rule(rf"\s*area \S+ virtual-link \S+ (?:\S+ )*?{OSPF_KEY}"),
    _rule(rf"\s+{OSPF_KEY}"),  # NX-OS's virtual-link mode
    _rule(r"\s*(?:\S+ )*?(?:authentication|encryption) ipsec spi \d+"),  # OSPFv3
    # Multicast. NX-OS: `ip msdp password <peer>`; IOS: `ip msdp [vrf <vrf>] password peer <peer>`.
    _rule(rf"\s+ip pim hello-authentication ah-md5{TYPE}"),
    _rule(rf"\s*ip msdp (?:vrf \S+ )?password (?:peer )?\S+{TYPE}"),
    # TACACS+ and RADIUS servers. `\S*key` takes `key`, `encryption-key`, and the like. A `radius
    # server` block holds its key-wrap keys on one indented line, the second after the first.
    _rule(rf"(?:tacacs|radius)-server (?:\S+ )*?\S*key{TYPE}"),
    _rule(rf"\s+server-private (?:\S+ )*?key{TYPE}"),
    _rule(rf"\s*(?:\S+ )*?server-key{TYPE}"),
    _rule(rf"\s+key-wrap encryption-key{TYPE}"),
    # NX-OS's LDAP server, and the VTP domain's password, whose line has no type.
    _rule(rf"ldap-server (?:\S+ )*?password{TYPE}"),
    _rule(r"vtp password"),
    # SNMP. The words after `snmp-server host <address>` hold the community, or a v3 user, except
    # on NX-OS's lines that give only the host's VRF or source interface, which stay.
    _rule(r"snmp-server community"),
    _rule(rf"snmp-server host \S+(?! {SNMP_HOST_NO_SECRET}$)"),
    _rule(r"snmp(?:-server)? mib community-map"),  # `snmp mib` on IOS, `snmp-server mib` on NX-OS
    _rule(r"snmp-server user \S+ (?:\S+ )*?auth"),
    _rule(r"snmp-server contact"),  # no secret, but it names a person
    # NTP: `ntp authentication-key <n> <algorithm> <key> [<type>]`.
    _rule(r"ntp authentication-key \d+ \S+(?: password)?"),
    # IKE and PPP.
    _rule(rf"crypto isakmp key{TYPE}"),
    _rule(r"\s*pre-shared-key"),
    _rule(rf"\s*ppp chap password{TYPE}"),
    _rule(rf"\s*ppp pap sent-username \S+ password{TYPE}"),
    # The device and the people who changed it.
    _rule(r"license udi pid \S+ sn"),
    _rule(r"! (?:Last configuration change|NVRAM config last updated) at .*? by"),
]
# Rules for an indented line, by the first line of its section. A `tacacs server` or `radius
# server` block, `aaa server radius proxy` (at its own level and under each `client`), and an
# ISAKMP client group hold their key as an indented `key`, where a `key chain` holds an indented
# `key <id>` that is no secret. `aaa server radius dynamic-author` holds `client <address> key
# <key>` (`server-key` has a rule above). An IKEv2 profile holds a key after `pre-share key` and a
# password after `password`. An Easy VPN client holds `group <name> key <key>`, with no type.
SECTION_RULES = [
    (
        re.compile(
            r"^(?:tacacs server|radius server|aaa server radius|crypto isakmp client configuration group) "
        ),
        *_rule(rf"\s+(?:pac )?key{TYPE}"),
    ),
    (re.compile(r"^aaa server radius dynamic-author"), *_rule(rf"\s+client \S+ (?:\S+ )*?key{TYPE}")),
    (re.compile(r"^crypto ikev2 profile "), *_rule(rf"\s+(?:\S+ )*?(?:pre-share key|password){TYPE}")),
    (re.compile(r"^crypto ipsec client ezvpn "), *_rule(r"\s+group \S+ key")),
]
# Secrets under keywords no rule names. A crypt hash (`$1$`, `$5$`, `$6$`, `$8$`, `$9$` on Cisco
# platforms, `$y$`, `$aes1$`, `$ar2$` on SR Linux), up to the next space or double quote. A type 7
# string after ` 7 `: two decimal digits from 00 to 15 and then pairs of hex digits, uppercase on
# IOS and lowercase in NX-OS's samples; it must hold a letter, so that a run of decimal digits
# such as `7 1000` stays, and a type 7 string of digits only is not caught here. NX-OS's quoted
# forms: any quoted string after ` 7 `, and after ` 6 ` a quoted string of 20 or more base64
# characters, as its one sample is, so that a short quoted word after a 6 stays. And IOS's type 6
# string after ` 6 `, which Cisco's samples write in letters and ``[\]^_` `` with no digit, ending
# in `AAB`; one that ends otherwise is not caught here.
CATCH_ALL = [
    re.compile(r'\$[0-9a-z]+\$[^\s"]*'),
    re.compile(r"(?<= 7 )(?=[0-9A-Fa-f]*[A-Fa-f])(?:0\d|1[0-5])(?:[0-9A-Fa-f]{2})+(?=\s|$)"),
    re.compile(r'(?<= 7 )"[^"]*"|(?<= 6 )"[A-Za-z0-9+/=]{20,}"'),
    re.compile(r"(?<= 6 )[A-Za-z\[\\\]^_`]*AAB(?=\s|$)"),
]
CERT_START = re.compile(r"^\s+certificate (?:self-signed|ca) \S+")
CERT_CHAIN = re.compile(r"^crypto (?:pki|ca) certificate (?:chain|pool)\b")
CHAIN_CERT_START = re.compile(r"^\s+certificate\b")  # an enrolled certificate is `certificate <serial>`
CERT_BODY = re.compile(r"^\s*(?:[0-9A-Fa-f]+(?:\s+[0-9A-Fa-f]+)*)?\s*$")
CERT_REMOVED = "  <certificate body removed>"
# A certificate or key in PEM form. A marker that is cut short still starts a block.
PEM_END = "-----END "
PEM_BEGIN = re.compile(r"-----BEGIN [^-]*(?:-----)?")
PEM_ON_ONE_LINE = re.compile(rf"(-----BEGIN [^-]*-----).*?({PEM_END})")


class CertificateCut(ValueError):
    """A certificate body that does not end in `quit`, or a PEM block that does not end. The
    message gives line numbers only."""


def redact(line: str, parent: str) -> str:
    """The line with every secret the rules know replaced; `parent` is its section's first line."""
    for pattern, replacement in RULES:
        line = pattern.sub(replacement, line)
    for section, pattern, replacement in SECTION_RULES:
        if section.match(parent):
            line = pattern.sub(replacement, line)
    for pattern in CATCH_ALL:
        line = pattern.sub(REMOVED, line)
    return line


def after_pem_body(line: str) -> str | None:
    """What stays of a line inside a PEM block: None when all of it is body, and the end marker
    with what follows it when the block ends there."""
    body, marker, rest = line.partition(PEM_END)
    if not marker:
        return None
    return (body if not body.strip() else "") + marker + rest


def before_pem_body(line: str) -> str | None:
    """The line up to and with a `-----BEGIN` marker that no end marker follows, or None when no
    block is left open on it."""
    opened = PEM_BEGIN.search(line, line.rfind(PEM_END) + 1)
    return line[: opened.end()] if opened else None


def sanitize(text: str) -> tuple[str, int, int]:
    """Return the sanitized config, the secret lines replaced, and the certificate lines dropped.
    Raise CertificateCut when a certificate body has no `quit`, or a PEM block no end marker."""
    out: list[str] = []
    parent, cert_from, pem_from, secrets, cert_lines = "", 0, 0, 0, 0
    for number, line in enumerate(text.splitlines(), start=1):
        if cert_from:
            if line.strip() == "quit":
                cert_from = 0
                out.append(line)
            elif line == CERT_REMOVED:
                pass  # a copy sanitized before
            elif CERT_BODY.match(line):
                cert_lines += 1
            else:
                raise CertificateCut(f"the certificate on line {cert_from} has no quit before line {number}")
            continue
        if pem_from:
            kept = after_pem_body(line)
            cert_lines += int(kept != line and line != CERT_REMOVED)
            if kept is None:
                continue
            pem_from, line = 0, kept
        if line[:1] not in ("", " ", "\t"):
            parent = line
        if CERT_START.match(line) or (CERT_CHAIN.match(parent) and CHAIN_CERT_START.match(line)):
            out.extend([line, CERT_REMOVED])
            cert_from = number
            continue
        closed = PEM_ON_ONE_LINE.sub(rf"\1{REMOVED}\2", line)
        opened = before_pem_body(closed)
        shown = closed if opened is None else opened
        if opened is not None:
            cert_lines += int(opened != closed)
            pem_from = number
        new = redact(shown, parent)
        secrets += int(closed != line or new != shown)
        out.append(new)
        if pem_from:
            out.append(CERT_REMOVED)
    if cert_from:
        raise CertificateCut(f"the certificate on line {cert_from} has no quit before the config ends")
    if pem_from:
        raise CertificateCut(f"the PEM block on line {pem_from} has no end before the config ends")
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), secrets, cert_lines


def stages(src: Path) -> list[str]:
    """The run's stage directories: each direct subdirectory of `src` holding a config.json,
    sorted by name, except that a change run's pre/ post/ restored/ keep their run order, as
    the report lines always had them."""
    if not src.is_dir():
        return []
    names = [child.name for child in src.iterdir() if (child / "config.json").is_file()]
    return sorted(
        names, key=lambda name: (RUN_ORDER.index(name) if name in RUN_ORDER else len(RUN_ORDER), name)
    )


def problems(src: Path, dst: Path, names: list[str]) -> list[str]:
    """What stops the copy before anything is created: a section file a stage lacks, or a
    destination stage that already exists."""
    sources = [src / stage / name for stage in names for name in SECTIONS]
    missing = [f"{path} is missing" for path in sources if not path.is_file()]
    return missing + [f"{dst / stage} already exists" for stage in names if (dst / stage).exists()]


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(USAGE)
        return 2
    src, dst = Path(argv[1]), Path(argv[2])
    names = stages(src)
    if not names:
        print(USAGE)
        return 2
    refused = problems(src, dst, names)
    # Every config is read and sanitized before the first directory is made, so a certificate
    # cut short refuses the run as a missing file does.
    configs, reports = {}, {}
    if not refused:
        for stage in names:
            configs[stage] = json.loads((src / stage / "config.json").read_text(encoding="utf-8"))
            reports[stage] = []
            for device, record in configs[stage].items():
                try:
                    record["running"], secrets, cert_lines = sanitize(record["running"])
                except CertificateCut as error:
                    refused.append(f"{stage}/{device}: {error}")
                    continue
                reports[stage].append(
                    f"{stage}/{device}: {secrets} secret lines replaced, "
                    f"{cert_lines} certificate lines removed"
                )
    for line in refused:
        print(f"sanitize_capture.py: {line}")
    if refused:
        return 2
    for stage in names:
        (dst / stage).mkdir(parents=True, exist_ok=False)
        for name in SECTIONS:
            shutil.copy2(src / stage / name, dst / stage / name)
        for line in reports[stage]:
            print(line)
        (dst / stage / "config.json").write_text(
            json.dumps(configs[stage], indent=2) + "\n", encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
