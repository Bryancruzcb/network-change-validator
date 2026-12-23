"""scripts/lab/link_pcap.py, the OSPF and BGP timeline of a lab link, on captures built here.

The OSPF packets here follow RFC 2328 appendix A.3 and the frames reuse tests/test_bgp_pcap.py's
builders, with checksums left at zero because nothing reads them. One Hello is also written out
byte by byte from the RFC, so the decoder and the builders here are checked against the RFC and
not only against each other. The one real capture read here, the 2026-11-20 hold-timer run's
BGP-only pcap, must read exactly as bgp_pcap.py reads it. The real OSPF captures of 2026-11-21,
whose IOS XE Hellos and Database Descriptions carry the LLS block the decoder cuts off, are
replayed against their summaries in tests/test_lab_evidence.py.
"""

from __future__ import annotations

import importlib.util
import socket
import struct
import sys

import pytest
from test_bgp_pcap import ANY_TCP, KEEPALIVE, PSH_ACK, _frame, _ipv4_frame, _left_out, _pcap

R1, R2 = "1.1.1.1", "1.1.1.2"
ALL_SPF_ROUTERS = "224.0.0.5"
AREA0 = "0.0.0.0"


@pytest.fixture
def link_pcap(root, monkeypatch):
    path = root / "scripts" / "lab" / "link_pcap.py"
    # the script puts its own directory on sys.path to import bgp_pcap; keep that to this test
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("link_pcap", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "link_pcap", module)
    spec.loader.exec_module(module)
    return module


def _ospf(kind, router_id, body, version=2):
    header = struct.pack(
        "!BBH4s4sHH8s",
        version,
        kind,
        24 + len(body),
        socket.inet_aton(router_id),
        socket.inet_aton(AREA0),
        0,
        0,
        b"",
    )
    return header + body


def _hello(router_id, dr, bdr, neighbors, hello=1, dead=4):
    body = struct.pack(
        "!4sHBBI4s4s",
        socket.inet_aton("255.255.255.0"),
        hello,
        0x12,
        1,
        dead,
        socket.inet_aton(dr),
        socket.inet_aton(bdr),
    )
    return _ospf(1, router_id, body + b"".join(socket.inet_aton(n) for n in neighbors))


def _ospf_frame(src, dst, payload, vlan=None, flags_and_offset=0x0000):
    """`flags_and_offset` is bytes 6 and 7 of the IPv4 header, as in test_bgp_pcap._ipv4_frame."""
    ip = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0xC0,
        20 + len(payload),
        0,
        flags_and_offset,
        1,
        89,
        0,
        socket.inet_aton(src),
        socket.inet_aton(dst),
    )
    ethernet = b"\x01\x00\x5e\x00\x00\x05" + b"\x52\x54\x00\x00\x00\x01"
    if vlan is not None:
        ethernet += struct.pack("!HH", 0x8100, vlan)
    frame = ethernet + struct.pack("!H", 0x0800) + ip + payload
    return frame + b"\x00" * max(0, 60 - len(frame))  # Ethernet pads short frames to 60 bytes


def test_hellos_show_their_timers_dr_bdr_and_neighbors(link_pcap):
    capture = _pcap(
        [
            (10.0, _ospf_frame(R1, ALL_SPF_ROUTERS, _hello("1.1.1.1", R2, R1, ["2.2.2.2"]))),
            (14.5, _ospf_frame(R1, ALL_SPF_ROUTERS, _hello("1.1.1.1", R1, "0.0.0.0", []))),
        ]
    )
    assert link_pcap.summarize(capture) == [
        "   0.000  1.1.1.1 -> 224.0.0.5  OSPF Hello rid 1.1.1.1 area 0.0.0.0 hello 1 dead 4"
        " dr 1.1.1.2 bdr 1.1.1.1 neighbors 2.2.2.2",
        "   4.500  1.1.1.1 -> 224.0.0.5  OSPF Hello rid 1.1.1.1 area 0.0.0.0 hello 1 dead 4"
        " dr 1.1.1.1 bdr 0.0.0.0 neighbors none",
    ]


def test_a_hello_with_two_neighbors_lists_both(link_pcap):
    hello = _hello("2.2.2.2", R2, R1, ["1.1.1.1", "3.3.3.3"], hello=10, dead=40)
    assert link_pcap.describe_ospf(hello) == (
        "OSPF Hello rid 2.2.2.2 area 0.0.0.0 hello 10 dead 40 dr 1.1.1.2 bdr 1.1.1.1"
        " neighbors 1.1.1.1,3.3.3.3"
    )


def test_database_description_flags_and_update_lsa_counts(link_pcap):
    dd = _ospf(2, "2.2.2.2", struct.pack("!HBBI", 1500, 0x42, 0x07, 4660))
    dd_more = _ospf(2, "1.1.1.1", struct.pack("!HBBI", 1500, 0x42, 0x02, 4661))
    update = _ospf(4, "2.2.2.2", struct.pack("!I", 2) + b"\x00" * 40)
    single = _ospf(4, "1.1.1.1", struct.pack("!I", 1) + b"\x00" * 20)
    capture = _pcap(
        [
            (1.0, _ospf_frame(R2, R1, dd)),
            (1.1, _ospf_frame(R1, R2, dd_more)),
            (1.2, _ospf_frame(R2, R1, _ospf(3, "2.2.2.2", b"\x00" * 12))),
            (1.3, _ospf_frame(R2, R1, update)),
            (1.4, _ospf_frame(R1, "224.0.0.6", single)),
            (1.5, _ospf_frame(R1, "224.0.0.6", _ospf(5, "1.1.1.1", b"\x00" * 20))),
        ]
    )
    assert link_pcap.summarize(capture) == [
        "   0.000  1.1.1.2 -> 1.1.1.1  OSPF DB Description rid 2.2.2.2 area 0.0.0.0 [I,M,MS] seq 4660",
        "   0.100  1.1.1.1 -> 1.1.1.2  OSPF DB Description rid 1.1.1.1 area 0.0.0.0 [M] seq 4661",
        "   0.200  1.1.1.2 -> 1.1.1.1  OSPF LS Request rid 2.2.2.2 area 0.0.0.0",
        "   0.300  1.1.1.2 -> 1.1.1.1  OSPF LS Update rid 2.2.2.2 area 0.0.0.0 (2 LSAs)",
        "   0.400  1.1.1.1 -> 224.0.0.6  OSPF LS Update rid 1.1.1.1 area 0.0.0.0 (1 LSA)",
        "   0.500  1.1.1.1 -> 224.0.0.6  OSPF LS Acknowledgment rid 1.1.1.1 area 0.0.0.0",
    ]


def test_a_tagged_bgp_keepalive_names_its_vlan(link_pcap):
    capture = _pcap(
        [
            (5.0, _frame(R1, 11000, R2, 179, 1, PSH_ACK, KEEPALIVE)),
            (5.5, _frame(R1, 12000, R2, 179, 1, PSH_ACK, KEEPALIVE, vlan=100)),
        ]
    )
    assert link_pcap.summarize(capture) == [
        "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE",
        "   0.500  vlan 100  1.1.1.1:12000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE",
    ]


def test_a_repacketized_bgp_retransmission_on_a_vlan_is_marked(link_pcap):
    """Two KEEPALIVEs on VLAN 100, then one segment resending both. An untagged segment with the
    same ports and sequence number in between is another flow, and is not marked."""
    tagged = "vlan 100  1.1.1.2:179 -> 1.1.1.1:41395  [PSH,ACK]"
    capture = _pcap(
        [
            (1.0, _frame(R2, 179, R1, 41395, 1000, PSH_ACK, KEEPALIVE, vlan=100)),
            (2.0, _frame(R2, 179, R1, 41395, 1019, PSH_ACK, KEEPALIVE, vlan=100)),
            (2.5, _frame(R2, 179, R1, 41395, 1000, PSH_ACK, KEEPALIVE)),
            (3.0, _frame(R2, 179, R1, 41395, 1000, PSH_ACK, KEEPALIVE * 2, vlan=100)),
        ]
    )
    assert link_pcap.summarize(capture) == [
        f"   0.000  {tagged}  KEEPALIVE",
        f"   1.000  {tagged}  KEEPALIVE",
        "   1.500  1.1.1.2:179 -> 1.1.1.1:41395  [PSH,ACK]  KEEPALIVE",
        f"   2.000  {tagged}  KEEPALIVE, KEEPALIVE  (retransmission)",
    ]


def test_ospf_and_bgp_interleave_in_capture_order_on_one_clock(link_pcap):
    capture = _pcap(
        [
            (20.0, _ospf_frame(R2, ALL_SPF_ROUTERS, _hello("2.2.2.2", R2, R1, ["1.1.1.1"]))),
            (20.4, _frame(R2, 179, R1, 11000, 900, PSH_ACK, KEEPALIVE)),
            (20.9, _ospf_frame(R1, ALL_SPF_ROUTERS, _hello("1.1.1.1", R2, R1, ["2.2.2.2"]), vlan=100)),
            (21.0, _frame(R1, 22, R2, 40000, 1, PSH_ACK, b"ssh")),  # neither protocol
            (21.4, _frame(R2, 179, R1, 11000, 900, PSH_ACK, KEEPALIVE)),
        ]
    )
    assert link_pcap.summarize(capture) == [
        "   0.000  1.1.1.2 -> 224.0.0.5  OSPF Hello rid 2.2.2.2 area 0.0.0.0 hello 1 dead 4"
        " dr 1.1.1.2 bdr 1.1.1.1 neighbors 1.1.1.1",
        "   0.400  1.1.1.2:179 -> 1.1.1.1:11000  [PSH,ACK]  KEEPALIVE",
        "   0.900  vlan 100  1.1.1.1 -> 224.0.0.5  OSPF Hello rid 1.1.1.1 area 0.0.0.0 hello 1 dead 4"
        " dr 1.1.1.2 bdr 1.1.1.1 neighbors 2.2.2.2",
        "   1.400  1.1.1.2:179 -> 1.1.1.1:11000  [PSH,ACK]  KEEPALIVE  (retransmission)",
    ]


@pytest.mark.parametrize(
    "payload",
    [
        _hello("1.1.1.1", R2, R1, ["2.2.2.2"])[:30],  # cut inside the hello body
        _hello("1.1.1.1", R2, R1, [])[:20],  # cut inside the common header
        _ospf(2, "2.2.2.2", b"\x00" * 4),  # a database description without its sequence number
        _ospf(4, "2.2.2.2", b""),  # an update without its LSA count
        _ospf(1, "1.1.1.1", b"\x00" * 20, version=3),  # OSPFv3 is not decoded
        _ospf(9, "1.1.1.1", b""),  # no such OSPFv2 packet type
        _ospf(1, "1.1.1.1", b"\x00" * 10),  # a hello whose own length leaves no room for its body
    ],
    ids=["hello-cut", "header-cut", "dd-short", "update-short", "ospfv3", "unknown-type", "hello-short"],
)
def test_a_truncated_or_unknown_ospf_packet_is_shown_as_malformed(link_pcap, payload):
    capture = _pcap([(1.0, _ospf_frame(R1, ALL_SPF_ROUTERS, payload))])
    assert link_pcap.summarize(capture) == ["   0.000  1.1.1.1 -> 224.0.0.5  OSPF (malformed)"]


def test_a_hello_whose_length_field_claims_more_than_the_packet_holds_is_malformed(link_pcap):
    hello = bytearray(_hello("1.1.1.1", R2, R1, ["2.2.2.2"]))
    struct.pack_into("!H", hello, 2, len(hello) + 4)
    assert link_pcap.describe_ospf(bytes(hello)) == "OSPF (malformed)"


def test_an_ospf_length_field_shorter_than_the_common_header_is_malformed(link_pcap):
    hello = bytearray(_hello("1.1.1.1", R2, R1, ["2.2.2.2"]))
    struct.pack_into("!H", hello, 2, 20)
    assert link_pcap.describe_ospf(bytes(hello)) == "OSPF (malformed)"


# One Hello written out from RFC 2328 appendix A.3.1 (the common header) and A.3.2 (the Hello
# body), as a router with router ID 1.1.1.1 and the fast timers could send it on the link.
# Offset in bytes, size, field = value.
RFC2328_HELLO = bytes.fromhex(
    "02"  # 0, 1 byte: Version # = 2
    "01"  # 1, 1 byte: Type = 1, Hello
    "0030"  # 2, 2 bytes: Packet length = 48: the 24-byte header, the 20-byte body, one neighbor
    "01010101"  # 4, 4 bytes: Router ID = 1.1.1.1
    "00000000"  # 8, 4 bytes: Area ID = 0.0.0.0, the backbone
    "0000"  # 12, 2 bytes: Checksum, left at zero (link_pcap.py does not check it)
    "0000"  # 14, 2 bytes: AuType = 0, null authentication
    "0000000000000000"  # 16, 8 bytes: Authentication, unused with AuType 0
    "ffffff00"  # 24, 4 bytes: Network Mask = 255.255.255.0
    "0001"  # 28, 2 bytes: HelloInterval = 1 second
    "12"  # 30, 1 byte: Options = 0x12: the E bit (0x02) and the L bit (0x10, RFC 5613: LLS follows)
    "01"  # 31, 1 byte: Rtr Pri = 1
    "00000004"  # 32, 4 bytes: RouterDeadInterval = 4 seconds
    "01010102"  # 36, 4 bytes: Designated Router = 1.1.1.2 (an interface address)
    "01010101"  # 40, 4 bytes: Backup Designated Router = 1.1.1.1
    "02020202"  # 44, 4 bytes: Neighbor = 2.2.2.2, the only one: (48 - 44) / 4 = 1
)
RFC2328_HELLO_READS = (
    "OSPF Hello rid 1.1.1.1 area 0.0.0.0 hello 1 dead 4 dr 1.1.1.2 bdr 1.1.1.1 neighbors 2.2.2.2"
)
# An RFC 5613 LLS data block as IOS XE appends it after a Hello or Database Description whose
# L bit is set: 12 bytes the IPv4 length counts and the OSPF packet length does not.
LLS_BLOCK = bytes.fromhex(
    "0000"  # Checksum
    "0003"  # LLS Data Length = 3 32-bit words, this header included
    "0001"  # TLV type 1, Extended Options and Flags
    "0004"  # TLV length = 4 bytes
    "00000001"  # the flags: LR, out-of-band resynchronization capable
)


def test_a_hello_written_out_from_rfc_2328_reads_field_by_field(link_pcap):
    assert len(RFC2328_HELLO) == 48
    assert link_pcap.describe_ospf(RFC2328_HELLO) == RFC2328_HELLO_READS
    # the builder the other tests use produces exactly these bytes
    assert _hello("1.1.1.1", R2, R1, ["2.2.2.2"]) == RFC2328_HELLO


def test_a_hello_with_an_lls_block_lists_only_its_real_neighbor(link_pcap):
    """Read to the end of the IPv4 payload, the 12 LLS bytes would be three more neighbors
    (0.0.0.3, 0.1.0.4, 0.0.0.1); the OSPF packet length ends the list after 2.2.2.2."""
    assert RFC2328_HELLO[30] & 0x10  # the L bit
    capture = _pcap([(3.0, _ospf_frame(R1, ALL_SPF_ROUTERS, RFC2328_HELLO + LLS_BLOCK))])
    assert link_pcap.summarize(capture) == [f"   0.000  1.1.1.1 -> 224.0.0.5  {RFC2328_HELLO_READS}"]


def test_a_database_description_with_an_lls_block_reads_as_without_it(link_pcap):
    dd = _ospf(2, "2.2.2.2", struct.pack("!HBBI", 1500, 0x52, 0x07, 4660))  # options: O, L, E bits
    assert struct.unpack_from("!H", dd, 2) == (len(dd),)  # the packet length leaves LLS out
    capture = _pcap([(1.0, _ospf_frame(R2, R1, dd + LLS_BLOCK)), (1.1, _ospf_frame(R2, R1, dd))])
    line = "OSPF DB Description rid 2.2.2.2 area 0.0.0.0 [I,M,MS] seq 4660"
    assert link_pcap.summarize(capture) == [
        f"   0.000  1.1.1.2 -> 1.1.1.1  {line}",
        f"   0.100  1.1.1.2 -> 1.1.1.1  {line}",
    ]


def test_a_capture_with_neither_protocol_says_so(link_pcap):
    capture = _pcap([(1.0, _frame(R1, 22, R2, 40000, 1, PSH_ACK, b"ssh"))])
    assert link_pcap.summarize(capture) == ["no OSPF packets or BGP segments"]
    assert link_pcap.summarize(_pcap([])) == ["no OSPF packets or BGP segments"]


# A later fragment of a TCP packet: offset 0x00B9, 185 units of 8 bytes, byte 1480. Its data is
# the middle of a payload, and begins 0x00B3, 179, where a TCP header has its source port.
LATER_TCP = _ipv4_frame(R1, R2, 6, b"\x00\xb3" + bytes(range(38)), flags_and_offset=0x00B9)


def test_fragments_of_tcp_and_of_ospf_are_left_out_and_counted_one_line_each(link_pcap):
    """The RFC 2328 Hello whole, then the same 48 bytes sent as two fragments: the first holds
    40 bytes with more fragments set (0x2000), the second the last 8 at offset 5 units, byte 40
    (0x0005). Read as OSPF, the first would be `OSPF (malformed)`, since its packet length says
    48, and the second too short for a header. A later TCP fragment is counted on its own line,
    TCP before OSPF."""
    first, rest = RFC2328_HELLO[:40], RFC2328_HELLO[40:]
    assert len(first) == 5 * 8 and len(rest) == 8
    capture = _pcap(
        [
            (1.0, _ospf_frame(R1, ALL_SPF_ROUTERS, RFC2328_HELLO)),
            (2.0, _ospf_frame(R1, ALL_SPF_ROUTERS, first, flags_and_offset=0x2000)),
            (2.1, _ospf_frame(R1, ALL_SPF_ROUTERS, rest, flags_and_offset=0x0005)),
            (3.0, LATER_TCP),
        ]
    )
    assert link_pcap.summarize(capture) == [
        f"   0.000  1.1.1.1 -> 224.0.0.5  {RFC2328_HELLO_READS}",
        "IPv4 fragments of TCP, whatever their ports, left out because this tool does not put"
        " fragments together: 1 (frame 4)",
        "IPv4 fragments of OSPF, left out because this tool does not put fragments together: 2 (frames 2, 3)",
    ]


def test_tagged_fragments_are_left_out_and_counted_and_bgp_pcap_counts_those_of_tcp_only(link_pcap):
    """The same Hello and its two fragments inside an 802.1Q tag, VLAN 100, where the IPv4
    header starts 4 bytes later, and a tagged later fragment of TCP. link_pcap.py reads the
    whole Hello and counts the fragments of both protocols. bgp_pcap.py, on the same capture,
    counts the one of TCP and says nothing of OSPF."""
    first, rest = RFC2328_HELLO[:40], RFC2328_HELLO[40:]
    later_tcp = _ipv4_frame(R1, R2, 6, b"\x00\xb3" + bytes(range(38)), vlan=100, flags_and_offset=0x00B9)
    capture = _pcap(
        [
            (1.0, _ospf_frame(R1, ALL_SPF_ROUTERS, RFC2328_HELLO, vlan=100)),
            (2.0, _ospf_frame(R1, ALL_SPF_ROUTERS, first, vlan=100, flags_and_offset=0x2000)),
            (2.1, _ospf_frame(R1, ALL_SPF_ROUTERS, rest, vlan=100, flags_and_offset=0x0005)),
            (3.0, later_tcp),
        ]
    )
    assert link_pcap.summarize(capture) == [
        f"   0.000  vlan 100  1.1.1.1 -> 224.0.0.5  {RFC2328_HELLO_READS}",
        _left_out(ANY_TCP, 4),
        _left_out("OSPF", 2, 3),
    ]
    assert link_pcap.bgp_pcap.summarize(capture) == [
        "no TCP segments to or from port 179",
        _left_out(ANY_TCP, 4),
    ]


def test_with_tcp_fragments_alone_both_tools_give_the_same_report(link_pcap):
    whole = _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)
    with_bgp = _pcap([(1.0, whole), (2.0, LATER_TCP)])
    assert link_pcap.summarize(with_bgp) == link_pcap.bgp_pcap.summarize(with_bgp)
    assert link_pcap.summarize(with_bgp) == [
        "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE",
        _left_out(ANY_TCP, 2),
    ]
    fragments_only = _pcap([(2.0, LATER_TCP)])
    left_out = _left_out(ANY_TCP, 1)
    assert link_pcap.summarize(fragments_only) == ["no OSPF packets or BGP segments", left_out]
    assert link_pcap.bgp_pcap.summarize(fragments_only) == ["no TCP segments to or from port 179", left_out]


def test_the_published_bgp_capture_reads_exactly_as_bgp_pcap_reads_it(root, link_pcap):
    pcap_dir = root / "fixtures" / "lab-2026-11-20" / "bgp-holdtimer-pcap"
    lines = link_pcap.summarize((pcap_dir / "link.pcap").read_bytes())
    assert lines == (pcap_dir / "summary.txt").read_text(encoding="utf-8").splitlines()
    assert lines == link_pcap.bgp_pcap.summarize((pcap_dir / "link.pcap").read_bytes())


def test_cli_prints_the_timeline_and_refuses_pcapng_and_non_pcap_input(link_pcap, tmp_path, capsys):
    good, pcapng, text = tmp_path / "link.pcap", tmp_path / "link.pcapng", tmp_path / "notes.txt"
    good.write_bytes(_pcap([(1.0, _ospf_frame(R1, ALL_SPF_ROUTERS, _hello("1.1.1.1", R1, "0.0.0.0", [])))]))
    pcapng.write_bytes(b"\x0a\x0d\x0d\x0a" + b"\x00" * 40)
    text.write_bytes(b"hello")
    assert link_pcap.main(["link_pcap.py", str(good)]) == 0
    assert capsys.readouterr().out == (
        "   0.000  1.1.1.1 -> 224.0.0.5  OSPF Hello rid 1.1.1.1 area 0.0.0.0 hello 1 dead 4"
        " dr 1.1.1.1 bdr 0.0.0.0 neighbors none\n"
    )
    assert link_pcap.main(["link_pcap.py", str(pcapng)]) == 2
    assert "editcap" in capsys.readouterr().out
    assert link_pcap.main(["link_pcap.py", str(text)]) == 2
    assert "not a pcap file" in capsys.readouterr().out
    assert link_pcap.main(["link_pcap.py"]) == 2
    assert capsys.readouterr().out == "usage: link_pcap.py <file.pcap>\n"


def test_cli_refuses_a_frame_the_capture_cut_short(link_pcap, tmp_path, capsys):
    """link_pcap.py reads frames through bgp_pcap.py's reader, so the same refusal stops it, here
    for an OSPF Hello cut inside its body."""
    hello = _ospf_frame(R1, ALL_SPF_ROUTERS, _hello("1.1.1.1", R2, R1, ["2.2.2.2"]))
    path = tmp_path / "link.pcap"
    path.write_bytes(_pcap([(1.0, hello), (2.0, hello[:40])], original={1: len(hello)}))
    assert link_pcap.main(["link_pcap.py", str(path)]) == 2
    assert capsys.readouterr().out == (
        f"link_pcap.py: frame 2 was cut short by the capture: 40 of its {len(hello)} bytes are in the file\n"
    )
