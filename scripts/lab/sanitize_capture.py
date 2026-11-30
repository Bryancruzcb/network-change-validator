"""Copy an ncv lab run for publishing: lab secrets and certificate bodies out, raw/ left behind.

Usage: sanitize_capture.py <run dir> <new destination dir>

The stages are the run directory's subdirectories that hold a config.json: pre/ post/
restored/ for a change run, console/ ssh/ for the SSH-path run. The source is checked before
anything is created, so a run it refuses leaves no half-made destination behind.

Only config.json is edited. A rule keeps a line's keywords, and its encryption type where one
comes before the secret, and replaces the secret and the rest of the line with `<removed>`.
The DevNet sandbox routers carried four forms: `enable password|secret`, `username ...
password|secret`, the indented `password` of a console or vty line, and the body of a
`certificate self-signed` block up to its `quit`. The one secret line of the IOSv R3 captured
on 2026-11-21, `username admin privilege 15 secret 9 <hash>`, is the username rule's form.

Every other form here was written from Cisco's IOS, IOS XE, and NX-OS command references and
has been tried on made-up lines only, since no capture has held one: `enable` and `username`
with `algorithm-type`, `view`, or another keyword before the secret; NX-OS's `username <name>
password <type> <hash> role ...`; BGP `neighbor <address> password`; a key chain's
`key-string`; OSPF `authentication-key` and `message-digest-key` on an interface or a virtual
link, and OSPFv3's `authentication|encryption ipsec spi`; TACACS+ and RADIUS keys in the
`tacacs-server`/`radius-server` lines, in a `tacacs server`/`radius server` block, after
`server-private`, and as `server-key`; SNMP communities, `snmp-server host` (whose next words
hold the community), and `snmp-server user ... auth ...` in its IOS and NX-OS forms; NTP's
`authentication-key`, whose type comes after the key; IKE's `crypto isakmp key`, every
`pre-shared-key`, and the `key` of an ISAKMP client group; `ppp chap password` and `ppp pap
sent-username ... password`; the serial of `license udi`; and the user that `! Last
configuration change ... by <user>` names. The body of any certificate in a `crypto pki
certificate chain` goes too, an enrolled one included.

Two more checks stand behind the rules. A crypt hash (`$<n>$...`), a type 7 string after a
` 7 `, or a type 6 string after a ` 6 ` is replaced wherever it appears, whatever keyword comes
before it; only the string goes, so the line still shows which keyword held it. And a certificate body
that meets a line which is neither hex nor `quit`, or the end of the config, stops the copy:
the run is refused, by line number only, before anything is created, where the old copy
silently dropped the rest of the config.

Read a copy before publishing it, line by line for a platform no capture has come from yet,
and record what was removed in the run's SOURCE.md. tests/test_lab_scripts.py pins these rules
and checks that the published fixtures are this script's own output.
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
# The encryption type some commands put before their secret (`0`, `3`, `5`, `6`, `7`, `8`, `9`).
TYPE = r"(?: \d+)?"
# An OSPF key, whose type comes before `md5` in IOS's reference and after it in NX-OS's.
OSPF_KEY = rf"(?:authentication-key|message-digest-key \d+{TYPE} md5){TYPE}"


def _rule(prefix: str) -> tuple[re.Pattern[str], str]:
    """A rule for a line that starts with `prefix` and holds a secret after it: the prefix stays
    and the rest becomes <removed>. A line with nothing after the prefix is left alone."""
    return re.compile(rf"^({prefix}) .*$"), rf"\1 {REMOVED}"


RULES = [
    # Logins. `(?:\S+ )*?` lets keywords such as `privilege 15`, `view <v>`, or `algorithm-type
    # scrypt` stand before the secret, and stops at the first `password` or `secret`.
    _rule(rf"enable (?:\S+ )*?(?:password|secret)(?: level \d+)?{TYPE}"),
    _rule(rf"username \S+ (?:\S+ )*?(?:password|secret){TYPE}"),
    # A console or vty line's password, and NX-OS's under a BGP neighbor.
    _rule(rf"\s+password{TYPE}"),
    # Routing protocols.
    _rule(rf"\s*neighbor \S+ password{TYPE}"),
    _rule(rf"\s*key-string{TYPE}"),
    _rule(rf"\s*ip ospf authentication-key{TYPE}"),
    _rule(rf"\s*ip ospf message-digest-key \d+{TYPE} md5{TYPE}"),
    _rule(rf"\s*area \S+ virtual-link \S+ (?:\S+ )*?{OSPF_KEY}"),
    _rule(rf"\s+{OSPF_KEY}"),  # NX-OS's virtual-link mode
    _rule(r"\s*(?:\S+ )*?(?:authentication|encryption) ipsec spi \d+"),  # OSPFv3
    # TACACS+ and RADIUS servers. `\S*key` takes `key`, `encryption-key`, and the like.
    _rule(rf"(?:tacacs|radius)-server (?:\S+ )*?\S*key{TYPE}"),
    _rule(rf"\s+server-private (?:\S+ )*?key{TYPE}"),
    _rule(rf"\s*(?:\S+ )*?server-key{TYPE}"),
    # SNMP. The words after `snmp-server host <address>` hold the community, or a v3 user.
    _rule(r"snmp-server community"),
    _rule(r"snmp-server host \S+"),
    _rule(r"snmp mib community-map"),
    _rule(r"snmp-server user \S+ (?:\S+ )*?auth"),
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
# server` block, `aaa server radius dynamic-author`, and an ISAKMP client group hold their key as
# an indented `key`; a `key chain` holds an indented `key <id>` that is no secret.
SECTION_RULES = [
    (
        re.compile(
            r"^(?:tacacs server|radius server|aaa server radius|crypto isakmp client configuration group) "
        ),
        *_rule(rf"\s+(?:pac )?key{TYPE}"),
    ),
]
# Secrets under keywords no rule names. A crypt hash (`$1$`, `$5$`, `$6$`, `$8$`, `$9$`). A type 7
# string after ` 7 `: two decimal digits from 00 to 15 and then pairs of hex digits, uppercase on
# IOS and lowercase in NX-OS's samples; it must hold a letter, so that a run of decimal digits
# such as `7 1000` stays. NX-OS's quoted form, `7 "..."`. And a type 6 string after ` 6 `, which
# Cisco's samples write in letters and ``[\]^_` `` with no digit, ending in `AAB`.
CATCH_ALL = [
    re.compile(r"\$\d+\$\S*"),
    re.compile(r"(?<= 7 )(?=[0-9A-Fa-f]*[A-Fa-f])(?:0\d|1[0-5])(?:[0-9A-Fa-f]{2})+(?=\s|$)"),
    re.compile(r'(?<= 7 )"[^"]*"'),
    re.compile(r"(?<= 6 )[A-Za-z\[\\\]^_`]*AAB(?=\s|$)"),
]
CERT_START = re.compile(r"^\s+certificate (?:self-signed|ca) \S+")
CERT_CHAIN = re.compile(r"^crypto (?:pki|ca) certificate (?:chain|pool)\b")
CHAIN_CERT_START = re.compile(r"^\s+certificate\b")  # an enrolled certificate is `certificate <serial>`
CERT_BODY = re.compile(r"^\s*(?:[0-9A-Fa-f]+(?:\s+[0-9A-Fa-f]+)*)?\s*$")
CERT_REMOVED = "  <certificate body removed>"


class CertificateCut(ValueError):
    """A certificate body that does not end in `quit`. The message gives line numbers only."""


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


def sanitize(text: str) -> tuple[str, int, int]:
    """Return the sanitized config, the secret lines replaced, and the certificate lines dropped.
    Raise CertificateCut when a certificate body has no `quit`."""
    out: list[str] = []
    parent, cert_from, secrets, cert_lines = "", 0, 0, 0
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
        if line[:1] not in ("", " ", "\t"):
            parent = line
        if CERT_START.match(line) or (CERT_CHAIN.match(parent) and CHAIN_CERT_START.match(line)):
            out.extend([line, CERT_REMOVED])
            cert_from = number
            continue
        new = redact(line, parent)
        secrets += int(new != line)
        out.append(new)
    if cert_from:
        raise CertificateCut(f"the certificate on line {cert_from} has no quit before the config ends")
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
