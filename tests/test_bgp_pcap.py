"""scripts/lab/bgp_pcap.py, the packet summary for a lab run, on captures built here byte by byte.

The frames here follow the layouts in RFC 791 (IPv4), RFC 9293 (TCP), and RFC 4271 (BGP), with
checksums left at zero because the summary does not read them. The real captures, from
2026-11-20 and 2026-11-21, are replayed in tests/test_lab_evidence.py and tests/test_link_pcap.py.
"""

from __future__ import annotations

import importlib.util
import random
import re
import socket
import struct
import sys
from collections import Counter

import pytest

R1, R2 = "1.1.1.1", "1.1.1.2"
ACK, PSH_ACK, SYN, FIN_ACK = 0x10, 0x18, 0x02, 0x11
FIN, RST = 0x01, 0x04


@pytest.fixture
def bgp_pcap(root, monkeypatch):
    path = root / "scripts" / "lab" / "bgp_pcap.py"
    spec = importlib.util.spec_from_file_location("bgp_pcap", path)
    module = importlib.util.module_from_spec(spec)
    # dataclasses looks the defining module up in sys.modules while building Segment
    monkeypatch.setitem(sys.modules, "bgp_pcap", module)
    spec.loader.exec_module(module)
    return module


def _bgp(msg_type, body=b""):
    return b"\xff" * 16 + struct.pack("!HB", 19 + len(body), msg_type) + body


KEEPALIVE = _bgp(4)
HOLD_TIMER_EXPIRED = _bgp(3, bytes([4, 0]))
ADMIN_SHUTDOWN = _bgp(3, bytes([6, 2]))
OPEN_R1 = _bgp(1, struct.pack("!BHH4sB", 4, 65001, 9, socket.inet_aton(R1), 0))


def _tcp(sport, dport, seq, flags, payload=b""):
    """A TCP header of 20 bytes, then the payload."""
    return struct.pack("!HHIIBBHHH", sport, dport, seq, 0, 5 << 4, flags, 65535, 0, 0) + payload


def _ipv4_frame(src, dst, protocol, data, vlan=None, flags_and_offset=0x0000):
    """An Ethernet frame of one IPv4 packet that carries `data`. `flags_and_offset` is bytes 6
    and 7 of the IPv4 header, the word after the identification (RFC 791, section 3.1): 0x8000
    the reserved bit, 0x4000 don't fragment, 0x2000 more fragments, and 0x1FFF the fragment
    offset in units of 8 bytes."""
    ip = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        20 + len(data),
        0,
        flags_and_offset,
        64,
        protocol,
        0,
        socket.inet_aton(src),
        socket.inet_aton(dst),
    )
    ethernet = b"\x52\x54\x00\x00\x00\x02" + b"\x52\x54\x00\x00\x00\x01"
    if vlan is not None:
        ethernet += struct.pack("!HH", 0x8100, vlan)
    frame = ethernet + struct.pack("!H", 0x0800) + ip + data
    return frame + b"\x00" * max(0, 60 - len(frame))  # Ethernet pads short frames to 60 bytes


def _frame(src, sport, dst, dport, seq, flags, payload=b"", vlan=None, protocol=6, flags_and_offset=0x0000):
    tcp = _tcp(sport, dport, seq, flags, payload)
    return _ipv4_frame(src, dst, protocol, tcp, vlan, flags_and_offset)


def _pcap(records, order="<", magic=0xA1B2C3D4, tick=1_000_000, linktype=1, original=None):
    """A classic pcap file of (time, frame) records. Each record header gives the frame's own
    length as its original length, except where `original` maps the record's index (from 0) to
    another: a frame the capture cut short."""
    out = struct.pack(order + "IHHiIII", magic, 2, 4, 0, 0, 65535, linktype)
    for n, (when, frame) in enumerate(records):
        seconds = int(when)
        on_wire = (original or {}).get(n, len(frame))
        out += struct.pack(order + "IIII", seconds, round((when - seconds) * tick), len(frame), on_wire)
        out += frame
    return out


def test_hold_timer_expiry_reads_as_layers(bgp_pcap):
    capture = _pcap(
        [
            (100.0, _frame(R1, 11000, R2, 179, 500, PSH_ACK, KEEPALIVE)),
            (100.5, _frame(R2, 179, R1, 11000, 900, PSH_ACK, KEEPALIVE)),
            (100.6, _frame(R1, 11000, R2, 179, 519, ACK)),  # a bare ACK, padded to 60 bytes
            (101.0, _frame(R1, 22, R2, 40000, 1, PSH_ACK, b"ssh")),  # not BGP
            (103.5, _frame(R2, 179, R1, 11000, 919, PSH_ACK, KEEPALIVE)),
            (104.1, _frame(R2, 179, R1, 11000, 919, PSH_ACK, KEEPALIVE)),
            (109.0, _frame(R1, 11000, R2, 179, 519, PSH_ACK, HOLD_TIMER_EXPIRED)),
            (111.0, _frame(R1, 11001, R2, 179, 7000, SYN)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE",
        "   0.500  1.1.1.2:179 -> 1.1.1.1:11000  [PSH,ACK]  KEEPALIVE",
        "   0.600  1.1.1.1:11000 -> 1.1.1.2:179  [ACK]",
        "   3.500  1.1.1.2:179 -> 1.1.1.1:11000  [PSH,ACK]  KEEPALIVE",
        "   4.100  1.1.1.2:179 -> 1.1.1.1:11000  [PSH,ACK]  KEEPALIVE  (retransmission)",
        "   9.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  NOTIFICATION 4/0 Hold Timer Expired",
        "  11.000  1.1.1.1:11001 -> 1.1.1.2:179  [SYN]",
    ]


def test_open_cease_and_several_messages_in_one_segment(bgp_pcap):
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 1, PSH_ACK, OPEN_R1 + KEEPALIVE)),
            (2.0, _frame(R1, 11000, R2, 179, 50, PSH_ACK, ADMIN_SHUTDOWN, vlan=10)),
            (3.0, _frame(R2, 179, R1, 11000, 9, PSH_ACK, _bgp(2, b"\x00" * 30))),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  OPEN AS 65001 hold 9 id 1.1.1.1, KEEPALIVE",
        "   1.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  NOTIFICATION 6/2 Cease: Administrative Shutdown",
        "   2.000  1.1.1.2:179 -> 1.1.1.1:11000  [PSH,ACK]  UPDATE (49 bytes)",
    ]


def test_a_message_split_across_segments(bgp_pcap):
    update = _bgp(2, b"\x00" * 40)
    capture = _pcap(
        [
            (1.0, _frame(R2, 179, R1, 11000, 1, PSH_ACK, KEEPALIVE + update[:30])),
            (1.1, _frame(R2, 179, R1, 11000, 50, PSH_ACK, update[30:])),
            (1.2, _frame(R2, 179, R1, 11000, 79, PSH_ACK, KEEPALIVE + b"\xff" * 5)),
        ]
    )
    assert [line.split("]  ", 1)[1] for line in bgp_pcap.summarize(capture)] == [
        "KEEPALIVE, UPDATE (59 bytes) (continues in the next segment)",
        "continuation of an earlier message",
        "KEEPALIVE, partial message",
    ]


R2_TO_R1 = "1.1.1.2:179 -> 1.1.1.1:11000  [PSH,ACK]"


def _r2_sends(bgp_pcap, sends, vlan=None):
    """The summary of R2 sending each (seq, payload) on one flow, one second apart."""
    capture = _pcap(
        [
            (float(n), _frame(R2, 179, R1, 11000, seq, PSH_ACK, payload, vlan))
            for n, (seq, payload) in enumerate(sends)
        ]
    )
    return bgp_pcap.summarize(capture)


def test_a_repacketized_retransmission_is_marked_by_the_bytes_it_resends(bgp_pcap):
    """Three KEEPALIVEs go out one by one and are not ACKed. TCP then resends all three in one
    segment, then those three plus a new NOTIFICATION, then all four again. No segment after the
    third repeats an earlier one exactly, so the mark has to come from the bytes they cover."""
    three = KEEPALIVE * 3
    assert _r2_sends(
        bgp_pcap,
        [
            (1000, KEEPALIVE),
            (1019, KEEPALIVE),
            (1038, KEEPALIVE),
            (1000, three),
            (1000, three + HOLD_TIMER_EXPIRED),
            (1000, three + HOLD_TIMER_EXPIRED),
        ],
    ) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        f"   1.000  {R2_TO_R1}  KEEPALIVE",
        f"   2.000  {R2_TO_R1}  KEEPALIVE",
        f"   3.000  {R2_TO_R1}  KEEPALIVE, KEEPALIVE, KEEPALIVE  (retransmission)",
        f"   4.000  {R2_TO_R1}  KEEPALIVE, KEEPALIVE, KEEPALIVE, NOTIFICATION 4/0 Hold Timer Expired"
        "  (retransmission of 57 of 78 bytes)",
        f"   5.000  {R2_TO_R1}  KEEPALIVE, KEEPALIVE, KEEPALIVE, NOTIFICATION 4/0 Hold Timer Expired"
        "  (retransmission)",
    ]


def test_pieces_that_touch_join_into_one_and_the_rest_stay_apart_in_order(bgp_pcap):
    assert bgp_pcap.with_pieces((), ((0, KEEPALIVE),)) == ((0, KEEPALIVE),)
    assert bgp_pcap.with_pieces(((0, b"ab"),), ((2, b"cd"),)) == ((0, b"abcd"),)
    assert bgp_pcap.with_pieces(((2, b"cd"),), ((0, b"ab"),)) == ((0, b"abcd"),)
    assert bgp_pcap.with_pieces(((0, b"ab"), (4, b"ef")), ((2, b"cd"),)) == ((0, b"abcdef"),)
    assert bgp_pcap.with_pieces(((20, b"x"),), ((0, b"y"),)) == ((0, b"y"), (20, b"x"))
    assert bgp_pcap.with_pieces(((0, b"a"), (40, b"c")), ((20, b"b"),)) == ((0, b"a"), (20, b"b"), (40, b"c"))
    assert bgp_pcap.with_pieces(((0, b"a"), (5, b"b")), ()) == ((0, b"a"), (5, b"b"))


# Two pieces a flow has shown, positions 0 to 9 and 20 to 29, with a hole between them.
SHOWN = ((0, b"0123456789"), (20, b"abcdefghij"))


def test_a_payload_is_counted_against_the_bytes_first_shown_across_the_holes(bgp_pcap):
    compare = bgp_pcap.compare_payload
    assert compare(SHOWN, 0, b"0123456789") == (10, 0, None, ())
    # spans the hole
    assert compare(SHOWN, 5, b"56789KLMNOPQRSTabcde") == (10, 0, None, ((10, b"KLMNOPQRST"),))
    # 5 bytes at 5..9, 10 new at 10..19, then "abXde" at 20..24: the X is at payload index
    # 5 + 10 + 2 = 17, at position 22.
    assert compare(SHOWN, 5, b"56789KLMNOPQRSTabXde") == (10, 1, 17, ((10, b"KLMNOPQRST"),))
    # 10 equal bytes, 10 new, then 10 that all differ from "abcdefghij": the first is index 20.
    assert compare(SHOWN, 0, b"0123456789" + b"-" * 10 + b"ABCDEFGHIJ") == (20, 10, 20, ((10, b"-" * 10),))
    assert compare(SHOWN, 12, b"inside") == (0, 0, None, ((12, b"inside"),))  # inside the hole
    assert compare(SHOWN, -5, b"vwxyz01") == (2, 0, None, ((-5, b"vwxyz"),))  # below the first position
    assert compare(SHOWN, 28, b"ijKLMNOPQRST") == (2, 0, None, ((30, b"KLMNOPQRST"),))  # past the last
    assert compare(SHOWN, -2, b"..0123456789" + b"!" * 10 + b"abcdefghij!!") == (
        20,
        0,
        None,
        ((-2, b".."), (10, b"!" * 10), (30, b"!!")),
    )
    assert compare((), 7, KEEPALIVE) == (0, 0, None, ((7, KEEPALIVE),))


def test_the_piece_helpers_do_not_change_their_input(bgp_pcap):
    first, fresh = [(0, b"ab"), (4, b"ef")], [(2, b"cd")]
    joined = bgp_pcap.with_pieces(first, fresh)
    bgp_pcap.compare_payload(first, 0, b"abXdef")
    assert first == [(0, b"ab"), (4, b"ef")] and fresh == [(2, b"cd")]
    assert joined == ((0, b"abcdef"),)


def _mark(line):
    """The marks at the end of a summary line, the payload's and then the FIN's, or "" when it
    has none. A mark is the only thing on a line that opens with two spaces and a parenthesis."""
    _, opened, rest = line.partition("  (")
    return "(" + rest if opened else ""


UPDATE_21 = _bgp(2, bytes(range(1, 22)))  # 40 bytes
OTHER_21 = bytes(range(100, 121))


def _changed(payload, *at):
    """payload with the byte at each index in `at` changed."""
    out = bytearray(payload)
    for index in at:
        out[index] ^= 0x40
    return bytes(out)


def _overlap(seen, size, different, byte):
    """The overlap mark, written out once so each expectation reads as its four numbers."""
    return (
        f"(overlap: {seen} of {size} bytes at positions seen before, {different} of them different,"
        f" the first at byte {byte})"
    )


@pytest.mark.parametrize(
    ("sends", "marks"),
    [
        ([(1000, KEEPALIVE)], [""]),
        ([(1000, UPDATE_21), (1000, UPDATE_21)], ["", "(retransmission)"]),
        ([(1000, KEEPALIVE), (1000, KEEPALIVE + OTHER_21)], ["", "(retransmission of 19 of 40 bytes)"]),
        (
            [(1000, KEEPALIVE), (1000, _changed(KEEPALIVE, 18))],  # index 18, byte 19
            ["", _overlap(19, 19, 1, 19)],
        ),
        (
            [(1000, KEEPALIVE), (1000, _changed(KEEPALIVE, *range(19)))],  # from index 0, byte 1
            ["", _overlap(19, 19, 19, 1)],
        ),
        (
            [(1000, KEEPALIVE), (1000, _changed(KEEPALIVE, 3, 17) + OTHER_21)],  # index 3, byte 4
            ["", _overlap(19, 40, 2, 4)],
        ),
        (
            # 1000..1018 and 1038..1056 shown. The 57 bytes from 1000 differ at index 38 + 18 = 56.
            [(1000, KEEPALIVE), (1038, KEEPALIVE), (1000, KEEPALIVE * 2 + _changed(KEEPALIVE, 18))],
            ["", "", _overlap(38, 57, 1, 57)],
        ),
        (
            [
                (1000, KEEPALIVE),
                (1000, _changed(KEEPALIVE, 18)),
                (1000, KEEPALIVE),
                (1000, _changed(KEEPALIVE, 18)),
            ],
            ["", _overlap(19, 19, 1, 19), "(retransmission)", _overlap(19, 19, 1, 19)],
        ),
        (
            # one piece 1000..1037 shown; the 38 bytes from 1000 differ at 19 + 0 and 19 + 5
            [(1000, KEEPALIVE), (1019, KEEPALIVE), (1000, KEEPALIVE + _changed(KEEPALIVE, 0, 5))],
            ["", "", _overlap(38, 38, 2, 20)],
        ),
    ],
    ids=[
        "no-position-seen",
        "all-seen-all-equal",
        "some-seen-those-equal",
        "all-seen-one-differs",
        "all-seen-all-differ",
        "some-seen-two-differ",
        "two-pieces-around-a-hole-one-differs",
        "first-bytes-stay-the-reference",
        "two-bytes-differ-in-one-message",
    ],
)
def test_the_mark_compares_the_bytes_at_positions_seen_before(bgp_pcap, sends, marks):
    """A resend of the same bytes is a retransmission, in whole or in part. A byte that differs
    from the one first seen at its position gives the overlap mark instead, with how many of the
    segment's bytes sit at positions seen before and how many of those differ. The bytes first
    seen stay the reference: a segment that differs never replaces them."""
    assert [_mark(line) for line in _r2_sends(bgp_pcap, sends)] == marks


def test_a_hole_filled_later_is_not_a_retransmission(bgp_pcap):
    """The segment at 1019 was never captured before 1038 was. When it comes, its bytes are new,
    though it starts below the highest byte seen so far."""
    assert _r2_sends(
        bgp_pcap, [(1000, KEEPALIVE), (1038, KEEPALIVE), (1019, KEEPALIVE), (1000, KEEPALIVE * 3)]
    ) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        f"   1.000  {R2_TO_R1}  KEEPALIVE",
        f"   2.000  {R2_TO_R1}  KEEPALIVE",
        f"   3.000  {R2_TO_R1}  KEEPALIVE, KEEPALIVE, KEEPALIVE  (retransmission)",
    ]


def test_a_resend_that_starts_below_the_first_sequence_number_seen(bgp_pcap):
    """The capture starts after the first KEEPALIVE went out. Its resend is half new to the
    capture, so the first one is a partial mark; once both are seen, the next is a full one."""
    assert _r2_sends(bgp_pcap, [(1019, KEEPALIVE), (1000, KEEPALIVE * 2), (1000, KEEPALIVE * 2)]) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        f"   1.000  {R2_TO_R1}  KEEPALIVE, KEEPALIVE  (retransmission of 19 of 38 bytes)",
        f"   2.000  {R2_TO_R1}  KEEPALIVE, KEEPALIVE  (retransmission)",
    ]


def test_a_resend_across_the_sequence_number_wrap_is_marked(bgp_pcap):
    near_top = 2**32 - 19
    assert _r2_sends(bgp_pcap, [(near_top, KEEPALIVE), (0, KEEPALIVE), (near_top, KEEPALIVE * 2)]) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        f"   1.000  {R2_TO_R1}  KEEPALIVE",
        f"   2.000  {R2_TO_R1}  KEEPALIVE, KEEPALIVE  (retransmission)",
    ]


def test_a_resend_across_the_middle_of_the_sequence_space_is_marked(bgp_pcap):
    """Positions count from the flow's first sequence number, not from 0, so a flow that crosses
    2**31 reads like any other."""
    below = 2**31 - 19
    assert _r2_sends(bgp_pcap, [(below, KEEPALIVE), (2**31, KEEPALIVE), (below, KEEPALIVE * 2)]) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        f"   1.000  {R2_TO_R1}  KEEPALIVE",
        f"   2.000  {R2_TO_R1}  KEEPALIVE, KEEPALIVE  (retransmission)",
    ]


def test_a_position_is_a_signed_32_bit_distance_that_changes_sign_at_2_31(bgp_pcap):
    """relative_seq at its edges, with 2**31 = 2147483648 written out. Up to 2**31 - 1 past the
    base reads as after it; 2**31 past reads as 2**31 before it. RFC 9293 section 3.4 has the
    arithmetic on sequence numbers run modulo 2**32. Reading the distance from a flow's first
    number as signed is this tool's own choice, and this test pins where the sign changes."""
    position = bgp_pcap.relative_seq
    assert position(1000, 1000) == 0
    assert position(999, 1000) == -1
    assert position(1000 + 2147483647, 1000) == 2147483647  # 2**31 - 1 past: the last read as after
    assert position(1000 + 2147483648, 1000) == -2147483648  # 2**31 past: read as before
    assert position(1000 + 2147483649, 1000) == -2147483647
    assert position(5, 4294967291) == 10  # up across the wrap: 4294967291 + 10 = 2**32 + 5
    assert position(4294967291, 5) == -10  # and down across it


def test_a_resend_2_31_past_the_first_sequence_number_is_not_marked_which_is_a_stated_limit(bgp_pcap):
    """This pins a limit, as the keep-alive probe test does, and is not a reading to want. The
    flow starts at 1000. A starts 2**31 - 10 past it, at 1000 + 2147483648 - 10 = 2147484638,
    and its 19 bytes sit at distances 2**31 - 10 to 2**31 + 8, all read as after the start
    because A's own number is. B starts exactly 2**31 past, at 1000 + 2147483648 = 2147484648,
    with A's last nine bytes: the same nine numbers and bytes, a true resend. The tool reads
    B's number as 2**31 before the start, finds nothing there, and gives no mark. B again is
    marked, at the positions B was first read at. A's first ten bytes again are marked, and so is
    A's tenth byte alone, at 2**31 - 1 past the start: the last distance read as after it."""
    a = 1000 + 2147483648 - 10
    assert a == 2147484638 and KEEPALIVE[10:] == KEEPALIVE[-9:]
    sends = [
        (1000, KEEPALIVE),
        (a, KEEPALIVE),
        (a + 10, KEEPALIVE[10:]),  # B
        (a + 10, KEEPALIVE[10:]),  # B again
        (a, KEEPALIVE[:10]),
        (a + 9, KEEPALIVE[9:10]),
    ]
    resent = "(retransmission)"
    assert [_mark(line) for line in _r2_sends(bgp_pcap, sends)] == ["", "", "", resent, resent, resent]


def test_the_same_sequence_numbers_the_other_way_are_not_a_retransmission(bgp_pcap):
    capture = _pcap(
        [
            (1.0, _frame(R2, 179, R1, 11000, 1000, PSH_ACK, KEEPALIVE)),
            (2.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        "   1.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE",
    ]


def test_the_same_flow_on_another_vlan_is_not_a_retransmission(bgp_pcap):
    capture = _pcap(
        [
            (1.0, _frame(R2, 179, R1, 11000, 1000, PSH_ACK, KEEPALIVE)),
            (2.0, _frame(R2, 179, R1, 11000, 1000, PSH_ACK, KEEPALIVE, vlan=100)),
            (3.0, _frame(R2, 179, R1, 11000, 1000, PSH_ACK, KEEPALIVE, vlan=100)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        f"   1.000  {R2_TO_R1}  KEEPALIVE",
        f"   2.000  {R2_TO_R1}  KEEPALIVE  (retransmission)",
    ]


def test_a_new_syn_on_the_same_port_pair_starts_the_flow_over(bgp_pcap):
    """A second connection from the same port picks a new initial sequence number, here one just
    below the old one, so its first data overlaps the old connection's sequence numbers. Those
    are new bytes. A SYN sent again with the same number is still a retransmission."""
    flow = "1.1.1.1:11000 -> 1.1.1.2:179"
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 5000, SYN)),
            (2.0, _frame(R1, 11000, R2, 179, 5001, PSH_ACK, KEEPALIVE)),
            (3.0, _frame(R1, 11000, R2, 179, 4990, SYN)),
            (4.0, _frame(R1, 11000, R2, 179, 4990, SYN)),
            (5.0, _frame(R1, 11000, R2, 179, 4991, PSH_ACK, KEEPALIVE * 2)),
            (6.0, _frame(R1, 11000, R2, 179, 4991, PSH_ACK, KEEPALIVE * 2)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {flow}  [SYN]",
        f"   1.000  {flow}  [PSH,ACK]  KEEPALIVE",
        f"   2.000  {flow}  [SYN]",
        f"   3.000  {flow}  [SYN]  (retransmission)",
        f"   4.000  {flow}  [PSH,ACK]  KEEPALIVE, KEEPALIVE",
        f"   5.000  {flow}  [PSH,ACK]  KEEPALIVE, KEEPALIVE  (retransmission)",
    ]


def test_a_fin_sent_again_is_marked_and_a_bare_ack_never_is(bgp_pcap):
    """A FIN uses one sequence number, so the same FIN again is a retransmission. A bare ACK uses
    none, so the same ACK twice is normal and neither is marked."""
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)),
            (2.0, _frame(R1, 11000, R2, 179, 1019, FIN_ACK)),
            (3.0, _frame(R1, 11000, R2, 179, 1019, FIN_ACK)),
            (4.0, _frame(R2, 179, R1, 11000, 500, ACK)),
            (5.0, _frame(R2, 179, R1, 11000, 500, ACK)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE",
        "   1.000  1.1.1.1:11000 -> 1.1.1.2:179  [FIN,ACK]",
        "   2.000  1.1.1.1:11000 -> 1.1.1.2:179  [FIN,ACK]  (retransmission)",
        "   3.000  1.1.1.2:179 -> 1.1.1.1:11000  [ACK]",
        "   4.000  1.1.1.2:179 -> 1.1.1.1:11000  [ACK]",
    ]


def test_flows_that_differ_only_by_address_are_apart(bgp_pcap):
    capture = _pcap(
        [
            (1.0, _frame(R2, 179, R1, 11000, 1000, PSH_ACK, KEEPALIVE)),
            (2.0, _frame("1.1.1.3", 179, R1, 11000, 1000, PSH_ACK, KEEPALIVE)),
            (3.0, _frame(R2, 179, "1.1.1.4", 11000, 1000, PSH_ACK, KEEPALIVE)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        "   1.000  1.1.1.3:179 -> 1.1.1.1:11000  [PSH,ACK]  KEEPALIVE",
        "   2.000  1.1.1.2:179 -> 1.1.1.4:11000  [PSH,ACK]  KEEPALIVE",
    ]


def test_flows_that_differ_only_by_a_port_are_apart(bgp_pcap):
    """Two sessions from R2's port 179 to two ports of R1, then two from two ports of R2 to R1's
    port 179, the first of them with the first session's ports the other way round. Each is a
    flow of its own, so no KEEPALIVE is a resend of another."""
    capture = _pcap(
        [
            (1.0, _frame(R2, 179, R1, 11000, 1000, PSH_ACK, KEEPALIVE)),
            (2.0, _frame(R2, 179, R1, 11001, 1000, PSH_ACK, KEEPALIVE)),
            (3.0, _frame(R2, 11000, R1, 179, 1000, PSH_ACK, KEEPALIVE)),
            (4.0, _frame(R2, 11001, R1, 179, 1000, PSH_ACK, KEEPALIVE)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {R2_TO_R1}  KEEPALIVE",
        "   1.000  1.1.1.2:179 -> 1.1.1.1:11001  [PSH,ACK]  KEEPALIVE",
        "   2.000  1.1.1.2:11000 -> 1.1.1.1:179  [PSH,ACK]  KEEPALIVE",
        "   3.000  1.1.1.2:11001 -> 1.1.1.1:179  [PSH,ACK]  KEEPALIVE",
    ]


def test_the_payload_of_a_syn_counts_from_one_above_the_syns_number(bgp_pcap):
    """A SYN uses its own sequence number, so the first payload byte of a SYN sits one above it
    (RFC 9293, section 3.1). The same bytes sent again without the SYN, from that next number,
    are a resend, and so is the same SYN with its payload again. The byte after them is new."""
    flow = "1.1.1.1:11000 -> 1.1.1.2:179"
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 5000, SYN, KEEPALIVE)),
            (2.0, _frame(R1, 11000, R2, 179, 5001, PSH_ACK, KEEPALIVE)),
            (3.0, _frame(R1, 11000, R2, 179, 5000, SYN, KEEPALIVE)),
            (4.0, _frame(R1, 11000, R2, 179, 5020, PSH_ACK, KEEPALIVE)),
            (5.0, _frame(R1, 11000, R2, 179, 5001, PSH_ACK, KEEPALIVE * 2)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {flow}  [SYN]  KEEPALIVE",
        f"   1.000  {flow}  [PSH,ACK]  KEEPALIVE  (retransmission)",
        f"   2.000  {flow}  [SYN]  KEEPALIVE  (retransmission)",
        f"   3.000  {flow}  [PSH,ACK]  KEEPALIVE",
        f"   4.000  {flow}  [PSH,ACK]  KEEPALIVE, KEEPALIVE  (retransmission)",
    ]


def test_a_syn_or_fin_sent_again_is_marked_whatever_other_flags_it_carries(bgp_pcap):
    """The same SYN or FIN is told by the sequence number it uses and which of the two flags it
    is, and by nothing else. A SYN sent first with the ECN bits (ECE and CWR, RFC 3168) and
    again without them is one SYN sent twice, and a FIN with ACK and then without is one FIN. A
    FIN at a SYN's number is not that SYN again."""
    flow = "1.1.1.1:11000 -> 1.1.1.2:179"
    ece_cwr = 0xC0
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 5000, SYN | ece_cwr)),
            (2.0, _frame(R1, 11000, R2, 179, 5000, SYN)),
            (3.0, _frame(R1, 11000, R2, 179, 5000, FIN)),
            (4.0, _frame(R1, 11000, R2, 179, 5001, FIN_ACK)),
            (5.0, _frame(R1, 11000, R2, 179, 5001, FIN)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {flow}  [SYN]",
        f"   1.000  {flow}  [SYN]  (retransmission)",
        f"   2.000  {flow}  [FIN]",
        f"   3.000  {flow}  [FIN,ACK]",
        f"   4.000  {flow}  [FIN]  (retransmission)",
    ]


RESENT = "(retransmission)"
NEW_FIN, FIN_SEEN = "(new FIN)", "(FIN seen before)"
FIN_PSH_ACK = FIN | PSH_ACK  # 0x01 | 0x18 = 0x19


def _r1_marks(bgp_pcap, sends):
    """The mark of each (seq, flags, payload) R1 sends on one flow, one second apart."""
    capture = _pcap([(float(n), _frame(R1, 11000, R2, 179, *send)) for n, send in enumerate(sends)])
    return [_mark(line) for line in bgp_pcap.summarize(capture)]


def test_a_fin_that_rides_on_payload_uses_the_number_after_the_last_payload_byte(bgp_pcap):
    """RFC 9293, section 3.4: a FIN comes after the last data byte of its segment. The segment
    starts at 1000 and carries 19 bytes, which use 1000 to 1018 (1000 + 19 - 1), so its FIN
    uses 1019 (1000 + 19). A FIN alone at 1019 is that FIN again. A FIN alone at 1018, at 1020,
    or at the segment's own number 1000 is another FIN."""
    assert FIN_PSH_ACK == 0x19 and len(KEEPALIVE) == 19
    sends = [(1000, FIN_PSH_ACK, KEEPALIVE)] + [(seq, FIN_ACK) for seq in (1018, 1019, 1020, 1000)]
    assert _r1_marks(bgp_pcap, sends) == ["", "", RESENT, "", ""]


def test_a_syn_that_rides_on_payload_is_the_same_syn_when_it_comes_again_alone(bgp_pcap):
    """When SYN is set, the segment's number is the SYN's (RFC 9293, section 3.1), here 5000,
    with or without payload after it."""
    assert _r1_marks(bgp_pcap, [(5000, SYN, KEEPALIVE), (5000, SYN), (5000, SYN)]) == ["", RESENT, RESENT]


def test_a_fin_on_a_syn_with_payload_uses_the_number_above_both(bgp_pcap):
    """The SYN uses 5000, its 19 payload bytes 5001 to 5019, and the FIN the next number,
    5000 + 1 + 19 = 5020. A FIN alone at 5019 is another FIN; one at 5020 is this one again,
    and so is a SYN alone at 5000."""
    sends = [(5000, SYN | FIN, KEEPALIVE), (5019, FIN_ACK), (5020, FIN_ACK), (5000, SYN)]
    assert _r1_marks(bgp_pcap, sends) == ["", "", RESENT, RESENT]


def test_a_fin_after_payload_that_ends_at_the_top_of_the_sequence_space_uses_0(bgp_pcap):
    """19 bytes from 2**32 - 19 = 4294967277 use 4294967277 to 4294967295, the highest number
    there is. Sequence numbers count modulo 2**32 (RFC 9293, section 3.4), so the FIN uses
    (4294967277 + 19) % 2**32 = 4294967296 % 2**32 = 0."""
    top = 4294967277
    assert top == 2**32 - 19
    sends = [(top, FIN_PSH_ACK, KEEPALIVE), (top, FIN_ACK), (0, FIN_ACK)]
    assert _r1_marks(bgp_pcap, sends) == ["", "", RESENT]


def test_a_syn_and_fin_on_one_segment_without_payload_use_two_numbers(bgp_pcap):
    """The SYN uses 7000 and the FIN 7001. After a SYN alone at 7000, a segment with SYN and FIN
    at 7000 brings a FIN not seen before, so it is not marked: every flag it carries must have
    been seen. The same pair again is marked, and so is a FIN alone at 7001. A FIN alone at
    7000 is neither. Before flags were recorded one by one, the pair was one key, and the FIN
    alone at 7001 was not marked."""
    sends = [(7000, SYN), (7000, SYN | FIN), (7000, SYN | FIN), (7001, FIN), (7000, FIN)]
    assert _r1_marks(bgp_pcap, sends) == ["", "", RESENT, RESENT, ""]


def test_a_fin_added_to_bytes_seen_before_is_recorded_though_the_segment_adds_no_byte(bgp_pcap):
    """The 19 bytes at 1000 to 1018, then the same 19 bytes again with a FIN, which uses 1019
    (1000 + 19). The second segment is marked for its payload, every byte of it seen before, and
    for its FIN, which was not. It adds no byte to the flow, and its FIN is recorded all the
    same: the FIN alone at 1019 is then marked."""
    sends = [(1000, PSH_ACK, KEEPALIVE), (1000, FIN_PSH_ACK, KEEPALIVE), (1019, FIN_ACK)]
    assert _r1_marks(bgp_pcap, sends) == ["", f"{RESENT}  {NEW_FIN}", RESENT]


@pytest.mark.parametrize(
    ("sends", "marks"),
    [
        ([(1000, FIN_PSH_ACK, KEEPALIVE)] * 2, ["", f"{RESENT}  {FIN_SEEN}"]),
        # the FIN alone first, at 1000 + 19 = 1019, then the bytes below it, which are new, with it
        ([(1019, FIN_ACK), (1000, FIN_PSH_ACK, KEEPALIVE)], ["", FIN_SEEN]),
        (
            [(1000, PSH_ACK, KEEPALIVE)] + [(1000, FIN_PSH_ACK, _changed(KEEPALIVE, 3))] * 2,
            ["", f"{_overlap(19, 19, 1, 4)}  {NEW_FIN}", f"{_overlap(19, 19, 1, 4)}  {FIN_SEEN}"],
        ),
        (
            [(1000, PSH_ACK, KEEPALIVE), (1000, FIN_PSH_ACK, KEEPALIVE + OTHER_21)],
            ["", f"(retransmission of 19 of 40 bytes)  {NEW_FIN}"],
        ),
        (
            # the FIN alone at 1000 + 40 = 1040, then 19 of the 40 bytes below it, then all 40 with it
            [(1040, FIN_ACK), (1000, PSH_ACK, KEEPALIVE), (1000, FIN_PSH_ACK, KEEPALIVE + OTHER_21)],
            ["", "", f"(retransmission of 19 of 40 bytes)  {FIN_SEEN}"],
        ),
        # a FIN after ten of the bytes uses 1010, not 1019, so it is another FIN
        (
            [(1000, FIN_PSH_ACK, KEEPALIVE), (1000, FIN_PSH_ACK, KEEPALIVE[:10])],
            ["", f"{RESENT}  {NEW_FIN}"],
        ),
        # the bytes again without the FIN
        ([(1000, FIN_PSH_ACK, KEEPALIVE), (1000, PSH_ACK, KEEPALIVE)], ["", RESENT]),
        # a SYN at 1019 is not a FIN at 1019
        ([(1019, SYN), (1000, FIN_PSH_ACK, KEEPALIVE)], ["", ""]),
        # the SYN was seen each time, the FIN at 5000 + 1 + 19 = 5020 only from the second on
        (
            [(5000, SYN, KEEPALIVE)] + [(5000, SYN | FIN, KEEPALIVE)] * 2,
            ["", f"{RESENT}  {NEW_FIN}", f"{RESENT}  {FIN_SEEN}"],
        ),
        # a SYN with a new number starts the flow over, and the FIN before it is forgotten
        ([(1000, FIN_PSH_ACK, KEEPALIVE), (999, SYN), (1000, FIN_PSH_ACK, KEEPALIVE)], ["", "", ""]),
        # a SYN seen before, now with bytes that were not: a SYN gets no mark on payload
        ([(5000, SYN), (5000, SYN, KEEPALIVE)], ["", ""]),
    ],
    ids=[
        "the-whole-segment-again",
        "the-fin-came-first-alone",
        "bytes-that-differ",
        "some-bytes-new-and-the-fin",
        "some-bytes-new-the-fin-seen",
        "a-fin-at-another-number",
        "the-bytes-again-without-the-fin",
        "a-syn-at-the-fins-number",
        "a-syn-and-a-fin",
        "a-new-connection",
        "a-syn-seen-before-on-new-bytes",
    ],
)
def test_a_fin_on_payload_gets_a_mark_of_its_own_after_the_payloads(bgp_pcap, sends, marks):
    """The payload's mark covers the payload only, so a FIN on the same segment has its own. A
    FIN recorded before is marked whatever the payload's mark. One not recorded before is marked
    only beside a payload mark: with no mark at all, neither the bytes nor the FIN were seen."""
    assert _r1_marks(bgp_pcap, sends) == marks


def test_a_fin_mark_comes_last_on_the_line(bgp_pcap):
    """A close could look like this: R1 sends a NOTIFICATION, no ACK comes, R1 closes, and TCP
    sends the NOTIFICATION again with the FIN on it, twice. The frames are built here. No
    published capture holds a FIN on payload."""
    flow = "1.1.1.1:11000 -> 1.1.1.2:179"
    sends = [(1000, PSH_ACK, ADMIN_SHUTDOWN)] + [(1000, FIN_PSH_ACK, ADMIN_SHUTDOWN)] * 2
    capture = _pcap([(float(n), _frame(R1, 11000, R2, 179, *send)) for n, send in enumerate(sends)])
    cease = "NOTIFICATION 6/2 Cease: Administrative Shutdown"
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {flow}  [PSH,ACK]  {cease}",
        f"   1.000  {flow}  [FIN,PSH,ACK]  {cease}  (retransmission)  (new FIN)",
        f"   2.000  {flow}  [FIN,PSH,ACK]  {cease}  (retransmission)  (FIN seen before)",
    ]


def test_the_first_different_byte_counts_bytes_at_new_positions_before_it(bgp_pcap):
    """The flow showed 1019 to 1037 only. 38 bytes from 1000: bytes 1 to 19 of the payload
    (indexes 0 to 18) land on 1000 to 1018, which are new, and bytes 20 to 38 on 1019 to 1037.
    Indexes 19 and 24 differ from what 1019 and 1024 first held, so the first different byte is
    index 19, byte 19 + 1 = 20."""
    sent = KEEPALIVE + _changed(KEEPALIVE, 0, 5)
    assert sent[:19] == KEEPALIVE and [n for n in range(19, 38) if sent[n] != KEEPALIVE[n - 19]] == [19, 24]
    marks = _r1_marks(bgp_pcap, [(1019, PSH_ACK, KEEPALIVE), (1000, PSH_ACK, sent)])
    assert marks == ["", _overlap(19, 38, 2, 20)]


def test_the_first_different_byte_counts_from_the_segments_own_first_byte(bgp_pcap):
    """The flow showed 1000 to 1037 as one piece. 19 bytes from 1019 with index 4 changed: the
    mark says byte 4 + 1 = 5 of this payload, not byte 24 of the piece it is set against
    (1019 - 1000 + 4 + 1 = 24)."""
    marks = _r1_marks(bgp_pcap, [(1000, PSH_ACK, KEEPALIVE * 2), (1019, PSH_ACK, _changed(KEEPALIVE, 4))])
    assert marks == ["", _overlap(19, 19, 1, 5)]


def test_the_first_different_byte_of_a_syns_payload_does_not_count_the_syn(bgp_pcap):
    """The SYN uses 5000 and its payload 5001 to 5019. The same SYN again with index 2 of the
    payload changed: byte 2 + 1 = 3. The SYN is not a payload byte, so it is not byte 1."""
    marks = _r1_marks(bgp_pcap, [(5000, SYN, KEEPALIVE), (5000, SYN, _changed(KEEPALIVE, 2))])
    assert marks == ["", _overlap(19, 19, 1, 3)]


TWO_PIECES = [(1000, PSH_ACK, KEEPALIVE), (1038, PSH_ACK, KEEPALIVE)]  # 1000..1018 and 1038..1056


def test_the_first_different_byte_can_lie_in_the_second_piece_seen(bgp_pcap):
    """The flow showed 1000 to 1018 and 1038 to 1056, with a hole between. 57 bytes from 1000
    whose last byte, index 56 at 1056, differs: 19 + 19 = 38 at positions seen, byte 57. The
    19 bytes in the hole are new and are not counted as seen."""
    sent = KEEPALIVE * 2 + _changed(KEEPALIVE, 18)
    assert [n for n in range(57) if sent[n] != (KEEPALIVE * 3)[n]] == [56]
    marks = _r1_marks(bgp_pcap, [*TWO_PIECES, (1000, PSH_ACK, sent)])
    assert marks == ["", "", _overlap(38, 57, 1, 57)]


def test_the_first_different_byte_is_the_lowest_when_two_pieces_differ(bgp_pcap):
    """The same two pieces. 57 bytes from 1000 with index 3 changed, in the first piece, and
    index 38 + 2 = 40, in the second. Two differ, and the first is byte 3 + 1 = 4, not 41."""
    sent = _changed(KEEPALIVE, 3) + KEEPALIVE + _changed(KEEPALIVE, 2)
    assert [n for n in range(57) if sent[n] != (KEEPALIVE * 3)[n]] == [3, 40]
    marks = _r1_marks(bgp_pcap, [*TWO_PIECES, (1000, PSH_ACK, sent)])
    assert marks == ["", "", _overlap(38, 57, 2, 4)]


def test_a_syn_after_data_from_a_flow_seen_mid_way_starts_the_flow_over(bgp_pcap):
    """The capture begins mid-connection, so the flow has no SYN. A SYN on the same ports then
    opens a new connection whose first data sits at the old one's sequence numbers. Those bytes
    are new."""
    flow = "1.1.1.1:11000 -> 1.1.1.2:179"
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 5001, PSH_ACK, KEEPALIVE)),
            (2.0, _frame(R1, 11000, R2, 179, 5000, SYN)),
            (3.0, _frame(R1, 11000, R2, 179, 5001, PSH_ACK, KEEPALIVE)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {flow}  [PSH,ACK]  KEEPALIVE",
        f"   1.000  {flow}  [SYN]",
        f"   2.000  {flow}  [PSH,ACK]  KEEPALIVE",
    ]


@pytest.mark.parametrize(
    ("garbage", "reads"),
    [
        (
            b"\x00",
            "  continuation of an earlier message"
            "  (overlap: 1 of 1 bytes at positions seen before, 1 of them different, the first at byte 1)",
        ),
        (b"\x04", "  continuation of an earlier message  (retransmission)"),
        (b"", ""),
    ],
    ids=["garbage-byte-differs", "garbage-byte-happens-to-match", "no-payload"],
)
def test_a_tcp_keepalive_probe_reads_by_the_byte_it_carries(bgp_pcap, garbage, reads):
    """A TCP keep-alive probe uses the sequence number one below the next new byte (RFC 9293,
    section 3.8.4), here the position of the KEEPALIVE's last byte, which is 4. It may carry one
    garbage byte or none. The decoder, which does not reassemble, shows a byte as the middle of
    a message, marked by whether it equals the byte first seen there. Without one it is a bare
    ACK and is not marked. This pins those readings; a probe is not a BGP message."""
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)),
            (2.0, _frame(R1, 11000, R2, 179, 1018, ACK, garbage)),
        ]
    )
    assert KEEPALIVE[-1] == 4
    assert bgp_pcap.summarize(capture) == [
        "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE",
        f"   1.000  1.1.1.1:11000 -> 1.1.1.2:179  [ACK]{reads}",
    ]


def test_big_endian_nanosecond_pcap_reads_the_same(bgp_pcap):
    records = [(5.25, _frame(R1, 11000, R2, 179, 1, PSH_ACK, KEEPALIVE))]
    [(little_time, little_frame)] = bgp_pcap.pcap_frames(_pcap(records))
    [(big_time, big_frame)] = bgp_pcap.pcap_frames(
        _pcap(records, order=">", magic=0xA1B23C4D, tick=1_000_000_000)
    )
    assert big_frame == little_frame == records[0][1]
    assert big_time == pytest.approx(5.25) and little_time == pytest.approx(5.25)


def test_refuses_what_it_cannot_read(bgp_pcap):
    with pytest.raises(ValueError, match="editcap"):
        bgp_pcap.pcap_frames(b"\x0a\x0d\x0d\x0a" + b"\x00" * 40)
    with pytest.raises(ValueError, match="not a pcap file"):
        bgp_pcap.pcap_frames(b"hello")
    with pytest.raises(ValueError, match="link type 113"):
        bgp_pcap.pcap_frames(_pcap([], linktype=113))
    with pytest.raises(ValueError, match="truncated frame"):
        bgp_pcap.pcap_frames(_pcap([(1.0, _frame(R1, 11000, R2, 179, 1, ACK))])[:-10])


FULL_UPDATE = _bgp(2, b"\x00" * 1441)  # 1460 bytes, which with its three headers fill a 1514-byte frame


@pytest.mark.parametrize(
    ("frame", "kept", "lines_if_read"),
    [
        (_frame(R1, 11000, R2, 179, 1038, PSH_ACK, FULL_UPDATE), 60, 3),
        (_frame(R1, 22, R2, 40000, 1, PSH_ACK, b"s" * 1460), 60, 2),
        (_frame(R1, 11000, R2, 179, 1038, PSH_ACK, FULL_UPDATE), 34, 2),
    ],
    ids=["bgp-cut-in-its-payload", "ssh-which-is-not-decoded", "bgp-cut-before-its-tcp-ports"],
)
def test_a_frame_the_capture_cut_short_is_refused(bgp_pcap, tmp_path, capsys, frame, kept, lines_if_read):
    """A record header holds the bytes captured and the frame's length on the wire. A frame the
    capture cut short stops the read, whatever it carries: cut in its payload it would shorten
    the positions the mark counts, and cut before its TCP ports it cannot even be told apart, so
    without the check it would leave the summary without a word."""
    assert len(frame) == 1514
    records = [
        (1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)),
        (1.5, _frame(R1, 11000, R2, 179, 1019, PSH_ACK, KEEPALIVE)),
        (2.0, frame[:kept]),
    ]
    assert len(bgp_pcap.summarize(_pcap(records))) == lines_if_read  # read whole, it passes
    capture = _pcap(records, original={2: len(frame)})
    message = f"frame 3 was cut short by the capture: {kept} of its 1514 bytes are in the file"
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        bgp_pcap.summarize(capture)
    path = tmp_path / "link.pcap"
    path.write_bytes(capture)
    assert bgp_pcap.main(["bgp_pcap.py", str(path)]) == 2
    assert capsys.readouterr().out == f"bgp_pcap.py: {message}\n"


def test_a_record_with_an_original_length_below_its_captured_length_is_read(bgp_pcap):
    """The refusal is for a frame with bytes missing. A record that gives an original length
    below its captured length, 0 included, is malformed but has every byte it counts, so it
    reads as the same record with the two lengths equal."""
    records = [
        (1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)),
        (2.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)),
    ]
    whole = bgp_pcap.summarize(_pcap(records))
    assert whole[1].endswith("KEEPALIVE  (retransmission)")
    for on_wire in (0, len(records[1][1]) - 1):
        assert bgp_pcap.summarize(_pcap(records, original={1: on_wire})) == whole


def test_cli_prints_the_summary_and_reports_bad_input(bgp_pcap, tmp_path, capsys):
    good, bad = tmp_path / "link.pcap", tmp_path / "link.pcapng"
    good.write_bytes(_pcap([(1.0, _frame(R1, 11000, R2, 179, 1, PSH_ACK, KEEPALIVE))]))
    bad.write_bytes(b"\x0a\x0d\x0d\x0a" + b"\x00" * 40)
    assert bgp_pcap.main(["bgp_pcap.py", str(good)]) == 0
    assert capsys.readouterr().out == "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE\n"
    assert bgp_pcap.main(["bgp_pcap.py", str(bad)]) == 2
    assert "editcap" in capsys.readouterr().out
    assert bgp_pcap.summarize(_pcap([])) == ["no TCP segments to or from port 179"]


# IPv4 fragments. The flags and offset word, bytes 6 and 7 of the IPv4 header, written from
# RFC 791 section 3.1: flag bit 0 (0x8000) is reserved, bit 1 (0x4000) is don't fragment, bit 2
# (0x2000) is more fragments, and the low 13 bits (0x1FFF) are the fragment offset in units of
# 8 bytes. A packet is whole only when more fragments and the offset are both 0.
ANY_TCP = "TCP, whatever their ports"  # what the line calls fragments of TCP


def _left_out(what, *frames):
    """The line for fragments in these frames, ten at most, written out once."""
    listed = f"frame{'s' if len(frames) > 1 else ''} {', '.join(str(n) for n in frames)}"
    return (
        f"IPv4 fragments of {what}, left out because this tool does not put fragments together:"
        f" {len(frames)} ({listed})"
    )


KEEPALIVE_LINE = "1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE"


@pytest.mark.parametrize(
    ("word", "whole"),
    [
        (0x0000, True),  # no flag, offset 0
        (0x4000, True),  # don't fragment, offset 0
        (0x8000, True),  # the reserved bit alone
        (0xC000, True),  # reserved and don't fragment
        (0x2000, False),  # more fragments, offset 0: a first fragment
        (0x00B9, False),  # offset 185 units of 8 bytes, byte 1480: the last fragment
        (0x20B9, False),  # more fragments and offset 185: a middle fragment
        (0x0001, False),  # offset 1 unit, the lowest offset bit
        (0x1000, False),  # offset 4096 units, the highest offset bit alone
        (0x1FFF, False),  # every offset bit
        (0x6000, False),  # don't fragment with more fragments still makes a fragment
    ],
)
def test_a_packet_is_a_fragment_when_more_fragments_is_set_or_its_offset_is_above_0(bgp_pcap, word, whole):
    capture = _pcap([(1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE, flags_and_offset=word))])
    if whole:
        assert bgp_pcap.summarize(capture) == [f"   0.000  {KEEPALIVE_LINE}"]
    else:
        assert bgp_pcap.summarize(capture) == ["no TCP segments to or from port 179", _left_out(ANY_TCP, 1)]


@pytest.mark.parametrize("bit", range(16))
def test_each_bit_of_the_flags_and_offset_word_alone_is_read_as_rfc_791_names_it(bgp_pcap, bit):
    """RFC 791, section 3.1, counts the bits from the most significant. In the 16-bit word, bit 0
    (0x8000) is reserved, bit 1 (0x4000) is don't fragment, bit 2 (0x2000) is more fragments, and
    bits 3 to 15 (0x1000 down to 0x0001) are the 13 bits of the fragment offset. A packet with
    bit 0 alone or bit 1 alone is whole. With any one of the other 14 alone it is a fragment, so
    no single bit of the offset can drop out of the mask unseen."""
    word = 0x8000 >> bit
    capture = _pcap([(1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE, flags_and_offset=word))])
    if bit < 2:
        assert bgp_pcap.summarize(capture) == [f"   0.000  {KEEPALIVE_LINE}"]
    else:
        assert bgp_pcap.summarize(capture) == ["no TCP segments to or from port 179", _left_out(ANY_TCP, 1)]


def test_a_fragment_inside_a_vlan_tag_is_left_out_and_counted_too(bgp_pcap):
    """In a frame with an 802.1Q tag the IPv4 header starts 4 bytes later, and the flags and
    offset word moves with it. A tagged whole segment is read. A tagged first fragment, with
    more fragments set, and a tagged later one, at offset 185 units, are left out and counted."""
    later_data = b"\x00\xb3" + bytes(range(38))  # begins 0x00B3, 179, where a TCP header has its port
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE, vlan=100, flags_and_offset=0x4000)),
            (2.0, _frame(R1, 11000, R2, 179, 1019, PSH_ACK, KEEPALIVE, vlan=100, flags_and_offset=0x2000)),
            (3.0, _ipv4_frame(R1, R2, 6, later_data, vlan=100, flags_and_offset=0x00B9)),
        ]
    )
    assert bgp_pcap.summarize(capture) == [f"   0.000  {KEEPALIVE_LINE}", _left_out(ANY_TCP, 2, 3)]


def _with_one_option_word(frame):
    """An untagged frame from _frame with 4 bytes of IPv4 options put in: the header length
    goes from 5 words of 4 bytes to 6 (0x45 to 0x46), the total length goes up by 4, and the 4
    option bytes follow the 20 fixed bytes. The tool skips options by the header length and
    reads none of them."""
    ip = 14  # the Ethernet header is 14 bytes
    (total,) = struct.unpack_from("!H", frame, ip + 2)
    assert frame[ip] == 0x45 and len(frame) == ip + total  # no tag, no padding
    header = b"\x46" + frame[ip + 1 : ip + 2] + struct.pack("!H", total + 4) + frame[ip + 4 : ip + 20]
    return frame[:ip] + header + b"\x01\x01\x01\x00" + frame[ip + 20 :]


def test_a_header_with_ipv4_options_is_judged_by_the_same_two_bytes(bgp_pcap):
    """IPv4 options come after the 20 fixed bytes of the header, so the flags and offset word
    stays at bytes 6 and 7 and only the TCP header moves, by 4 bytes here. A whole packet with
    options is read, and a first fragment with options is left out and counted."""
    plain = _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE, flags_and_offset=0x4000)
    cut = _frame(R1, 11000, R2, 179, 1019, PSH_ACK, KEEPALIVE, flags_and_offset=0x2000)
    whole, first = _with_one_option_word(plain), _with_one_option_word(cut)
    assert len(whole) == len(plain) + 4 and whole[14 + 6 : 14 + 8] == b"\x40\x00"
    assert bgp_pcap.summarize(_pcap([(1.0, whole), (2.0, first)])) == [
        f"   0.000  {KEEPALIVE_LINE}",
        _left_out(ANY_TCP, 2),
    ]


def test_tcp_fragments_are_left_out_and_counted_on_a_last_line(bgp_pcap):
    """A first fragment carries 40 data bytes, a multiple of 8 as RFC 791 asks of every fragment
    but the last: the 20-byte TCP header and the first 20 of a 38-byte payload at 1019. Read as
    a segment, it would put those 20 bytes in the flow, and the whole segment sent again later
    would read as `(retransmission of 20 of 38 bytes)`. Left out, it puts nothing there. A later
    fragment of some other packet holds data that begins 0x00B3, 179, where a TCP header has its
    source port; read as TCP, it would make a line. A first fragment of SSH is TCP too and is
    counted, though its ports are not BGP's. A UDP fragment is not counted. The frame numbers
    count every record of the file from 1, read or not."""
    two = KEEPALIVE * 2
    later_data = b"\x00\xb3" + bytes(range(38))  # the middle of some packet, not a TCP header
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE, flags_and_offset=0x4000)),
            (2.0, _ipv4_frame(R1, R2, 6, _tcp(11000, 179, 1019, PSH_ACK, two)[:40], flags_and_offset=0x2000)),
            (2.1, _ipv4_frame(R1, R2, 6, later_data, flags_and_offset=0x00B9)),
            (2.2, _frame(R1, 22, R2, 40000, 1, PSH_ACK, b"s" * 20, flags_and_offset=0x2000)),
            (2.3, _ipv4_frame(R1, R2, 17, later_data, flags_and_offset=0x00B9)),
            (3.0, _frame(R1, 11000, R2, 179, 1019, PSH_ACK, two, flags_and_offset=0x4000)),
        ]
    )
    assert len(_tcp(11000, 179, 1019, PSH_ACK, two)[:40]) == 40 == 20 + 20
    assert bgp_pcap.summarize(capture) == [
        f"   0.000  {KEEPALIVE_LINE}",
        "   2.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE, KEEPALIVE",  # no mark
        "IPv4 fragments of TCP, whatever their ports, left out because this tool does not put"
        " fragments together: 3 (frames 2, 3, 4)",
    ]
    assert bgp_pcap.fragment_lines(bgp_pcap.pcap_frames(capture), {17: "UDP", 6: "TCP", 89: "OSPF"}) == [
        _left_out("UDP", 5),
        _left_out("TCP", 2, 3, 4),
    ]


@pytest.mark.parametrize(
    ("count", "listed"),
    [
        (1, "frame 1"),
        (2, "frames 1, 2"),
        (10, "frames 1, 2, 3, 4, 5, 6, 7, 8, 9, 10"),
        (11, "frames 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 1 more"),
        (5000, "frames 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 4990 more"),
    ],
)
def test_a_fragment_line_gives_ten_frame_numbers_at_most(bgp_pcap, count, listed):
    """The count is always the whole count. The numbers stop at ten, so a capture of nothing but
    fragments still ends with one short line."""
    later = _ipv4_frame(R1, R2, 6, bytes(40), flags_and_offset=0x00B9)
    (none, line) = bgp_pcap.summarize(_pcap([(1.0, later)] * count))
    assert none == "no TCP segments to or from port 179"
    assert line.endswith(f"together: {count} ({listed})")


def test_a_later_fragment_can_hold_the_end_of_the_tcp_header(bgp_pcap):
    """A first fragment can hold as few as 8 bytes of data, since the offset counts in units of 8
    (RFC 791, section 3.1). The 20-byte TCP header is then cut: the first fragment holds the
    ports and the sequence number, and the second, at offset 1 unit, begins with the header's
    other 12 bytes. Neither is read, and both are counted."""
    segment = _tcp(11000, 179, 1000, PSH_ACK, KEEPALIVE)
    assert len(segment) == 20 + 19
    capture = _pcap(
        [
            (1.0, _ipv4_frame(R1, R2, 6, segment[:8], flags_and_offset=0x2000)),
            (1.1, _ipv4_frame(R1, R2, 6, segment[8:], flags_and_offset=0x0001)),
        ]
    )
    assert bgp_pcap.summarize(capture) == ["no TCP segments to or from port 179", _left_out(ANY_TCP, 1, 2)]


def test_a_fragments_frame_number_counts_every_record_of_the_file(bgp_pcap):
    """Wireshark numbers every record of a file from 1, so the line does too. An ARP frame, a
    frame too short for an Ethernet header, a whole segment, and a UDP fragment each use a number,
    though the tool reads the first two as nothing. The three TCP fragments are frames 2, 6, and
    8: numbers with gaps, which a count on from the first would get wrong."""
    later = _ipv4_frame(R1, R2, 6, bytes(40), flags_and_offset=0x00B9)
    arp = b"\xff" * 6 + b"\x52\x54\x00\x00\x00\x01" + b"\x08\x06" + bytes(28)
    capture = _pcap(
        [
            (1.0, arp),
            (2.0, later),
            (3.0, bytes(10)),  # shorter than the 14 bytes of an Ethernet header
            (4.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)),
            (5.0, _ipv4_frame(R1, R2, 17, bytes(40), flags_and_offset=0x00B9)),
            (6.0, later),
            (7.0, arp),
            (8.0, later),
        ]
    )
    assert bgp_pcap.summarize(capture) == [f"   0.000  {KEEPALIVE_LINE}", _left_out(ANY_TCP, 2, 6, 8)]


def test_a_fragment_in_a_tunnel_or_under_two_vlan_tags_is_not_counted(bgp_pcap):
    """The tool reads only the outer IPv4 header, under one VLAN tag at most. A TCP fragment
    carried inside another IPv4 packet (IP in IP, protocol 4, or GRE, protocol 47) or under two
    tags is not read, so it is not counted. Wireshark reads through all four, so the display
    filter in scripts/lab/README.md lists them too, as the README says. The plain fragment and
    the one under one tag are frames 1 and 6, and only they are counted."""
    fragment = _ipv4_frame(R1, R2, 6, bytes(40), flags_and_offset=0x2000)
    packet = fragment[14:]  # the IPv4 packet, without its Ethernet header
    assert len(packet) == 20 + 40
    tagged = _ipv4_frame(R1, R2, 6, bytes(40), vlan=100, flags_and_offset=0x2000)
    capture = _pcap(
        [
            (1.0, fragment),
            (2.0, _ipv4_frame("10.0.0.1", "10.0.0.2", 4, packet)),
            (3.0, _ipv4_frame("10.0.0.1", "10.0.0.2", 47, struct.pack("!HH", 0, 0x0800) + packet)),
            (4.0, tagged[:12] + struct.pack("!HH", 0x8100, 200) + tagged[12:]),  # two 802.1Q tags
            (5.0, tagged[:12] + struct.pack("!HH", 0x88A8, 200) + tagged[12:]),  # 802.1ad, then 802.1Q
            (6.0, tagged),
        ]
    )
    assert bgp_pcap.summarize(capture) == ["no TCP segments to or from port 179", _left_out(ANY_TCP, 1, 6)]


# The seeded model test. Every flow of a case draws its sequence numbers from one window this
# wide, so flows collide unless the flow key holds every field, and resends overlap often.
WINDOW = 48
MODEL_SEED = 20261220
MODEL_CASES = 1200
MODEL_KEYS = (
    (None, R1, 11000, R2, 179),
    (100, R1, 11000, R2, 179),  # only the VLAN differs from the first
    (200, R1, 11000, R2, 179),
    (None, R2, 179, R1, 11000),  # the first one's other direction
    (None, "1.1.1.3", 11000, R2, 179),  # only the source address differs
    (None, R1, 11001, R2, 179),  # only the source port differs
    (None, R2, 179, R1, 11001),  # only the destination port differs from the fourth
    (None, R2, 179, "1.1.1.3", 11000),  # only the destination address differs from the fourth
)
# The five fields of a flow key, in MODEL_KEYS order, for counting flows that differ by one.
KEY_FIELDS = ("VLAN", "source address", "source port", "destination address", "destination port")


def _uniform(rng, low, high):
    """An integer from low to high, both included, drawn with rng.random() alone: the one draw
    Python promises to repeat for a seed from version to version."""
    return low + int(rng.random() * (high - low + 1))


def _one_of(rng, options):
    return options[_uniform(rng, 0, len(options) - 1)]


def _model_case(rng, segment):
    """One random list of segments. Two cases in three put the window on the 2**32 wrap, just
    below it or at 0, and the third anywhere. Offsets fall on both sides of the first
    segment's. SYNs reuse two numbers, so the same SYN comes again and a new one comes after
    data. FINs reuse two numbers in the same way: a FIN segment with 7 payload bytes starts 7
    below its FIN's number, so a FIN first sent with data comes again alone. Some segments carry
    both flags: the SYN at one of the SYN numbers, and the FIN where the segment puts it. One of
    the two FIN numbers is the first SYN's plus one, so the FIN of such a segment without payload
    comes again alone. Some SYNs and FINs carry payload, and bare ACKs and RSTs come in between.
    Payloads are cut from two fixed streams over three byte values, with a byte flipped now and
    then, so a resend is often equal, partly different, or wholly different, which random bytes
    over 256 values would almost never give."""
    centre = _one_of(
        rng, [2**32 - _uniform(rng, 1, WINDOW), _uniform(rng, 0, WINDOW), _uniform(rng, 0, 2**32 - 1)]
    )
    keys = sorted(MODEL_KEYS, key=lambda _: rng.random())[: _uniform(rng, 1, 3)]
    streams = [bytes(_one_of(rng, b"\x00\x01\xff") for _ in range(2 * WINDOW + 24)) for _ in range(2)]
    syns = [_uniform(rng, -WINDOW + 7, WINDOW) for _ in range(2)]  # + 7: room for 7 bytes below
    fins = [_uniform(rng, -WINDOW + 7, WINDOW), syns[0] + 1]
    segments = []
    for n in range(_uniform(rng, 5, 40)):
        vlan, src, sport, dst, dport = _one_of(rng, keys)
        roll = rng.random()
        if roll < 0.12:
            offset, flags, size = _one_of(rng, syns), SYN, _one_of(rng, [0, 0, 0, 5])
        elif roll < 0.18:
            offset, flags, size = _one_of(rng, syns), SYN | FIN, _one_of(rng, [0, 0, 5])
        elif roll < 0.28:
            size = _one_of(rng, [0, 7])
            offset, flags = _one_of(rng, fins) - size, FIN_ACK
        elif roll < 0.35:
            offset, flags, size = _uniform(rng, -WINDOW, WINDOW), _one_of(rng, [ACK, RST]), 0
        else:
            offset, flags, size = _uniform(rng, -WINDOW, WINDOW), PSH_ACK, _uniform(rng, 1, 24)
        stream = streams[rng.random() < 0.25]
        payload = stream[offset + WINDOW : offset + WINDOW + size]
        if payload and rng.random() < 0.1:
            flip = _uniform(rng, 0, len(payload) - 1)
            payload = payload[:flip] + bytes([payload[flip] ^ 0x80]) + payload[flip + 1 :]
        seq = (centre + offset) % 2**32
        segments.append(segment(float(n), src, sport, dst, dport, seq, flags, payload, vlan))
    return segments


def _model_marks(segments, seen):
    """The mark each segment should get, worked out without the code under test. Per flow, one
    dict from the absolute sequence number, modulo 2**32, to the byte first seen there, a set of
    the (number, "SYN" or "FIN") of every SYN and FIN seen, and the SYN's number: no base, no
    relative position, no ranges. The restart rule is the docstring's: a SYN whose number is not
    the flow's SYN starts the flow over. One cursor walks each segment the way RFC 9293 section
    3.4 orders it: it starts at the segment's number, stands on the SYN if there is one and
    steps past it, steps over each payload byte, and then stands on the FIN. The payload bytes
    are numbered from 1 as the walk meets them, and the first one that differs gives the
    overlap mark's byte. A FIN on payload is looked up among the flags seen before this segment,
    and its own mark follows the payload's. `seen` counts the kinds of case met."""
    flows, marks = {}, []
    for s in segments:
        key = (s.vlan, s.src, s.sport, s.dst, s.dport)
        flow = flows.get(key)
        if flow is None or (s.flags & SYN and s.seq != flow["syn"]):
            seen["a new SYN on a flow that carried data"] += bool(flow and flow["bytes"])
            syn = s.seq if s.flags & SYN else None
            flow = flows[key] = {
                "syn": syn,
                "first": s.seq,
                "bytes": {},
                "flags": set(),
                "sides": set(),
                "rode": set(),  # the flags first seen on a segment with payload
            }
        mark = ""
        cursor, carried = s.seq, set()
        if s.flags & SYN:
            carried.add((cursor % 2**32, "SYN"))
            cursor += 1
        old = different = 0
        first_different, new_before = None, False  # the byte number counts from 1, never 0
        for number, byte in enumerate(s.payload, start=1):
            position = cursor % 2**32
            if position in flow["bytes"]:
                old += 1
                if flow["bytes"][position] != byte:
                    different += 1
                    first_different = first_different or number
            else:
                flow["bytes"][position] = byte
                new_before = new_before or first_different is None
            cursor += 1
        fin_seen = False
        if s.flags & FIN:
            fin_seen = (cursor % 2**32, "FIN") in flow["flags"]
            carried.add((cursor % 2**32, "FIN"))
        if s.flags & SYN and s.flags & FIN:
            seen["a SYN and a FIN on one segment with payload"] += bool(s.payload)
            seen["a SYN and a FIN on one segment without payload"] += not s.payload
        if s.payload:
            seen["payload below the flow's first sequence number"] += (s.seq - flow["first"]) % 2**32 >= 2**31
            side = "top" if s.seq > 2**32 - 4 * WINDOW else "bottom" if s.seq < 4 * WINDOW else None
            if side:
                seen["payload on both sides of the 2**32 wrap in one flow"] += bool(flow["sides"] - {side})
                flow["sides"].add(side)
            seen["a SYN with payload"] += bool(s.flags & SYN)
            seen["a FIN with payload"] += bool(s.flags & FIN)
            flow["rode"] |= carried - flow["flags"]
            size = len(s.payload)
            if different:
                mark = (
                    f"  (overlap: {old} of {size} bytes at positions seen before,"
                    f" {different} of them different, the first at byte {first_different})"
                )
                seen["overlap, every position seen" if old == size else "overlap, some positions new"] += 1
                seen["overlap, some of those bytes equal"] += different < old
                seen["overlap, the first different byte is not the first byte"] += first_different > 1
                seen["overlap, a byte at a new position comes before the first different byte"] += new_before
            elif old == size:
                mark = "  (retransmission)"
                seen["retransmission"] += 1
            elif old:
                mark = f"  (retransmission of {old} of {size} bytes)"
                seen["partial retransmission"] += 1
            else:
                seen["no position seen"] += 1
            if fin_seen:
                seen[f"a FIN seen before, on {'marked' if mark else 'new'} payload"] += 1
                mark += "  (FIN seen before)"
            elif s.flags & FIN and mark:
                seen["a new FIN, on marked payload"] += 1
                mark += "  (new FIN)"
        elif carried and carried <= flow["flags"]:
            mark = "  (retransmission)"
            seen["the same SYN or FIN again"] += 1
            rode = {name for _, name in carried & flow["rode"]}
            seen["a SYN without payload that first rode on payload"] += "SYN" in rode
            seen["a FIN without payload that first rode on payload"] += "FIN" in rode
            seen["the same SYN and FIN again on one segment"] += len(carried) == 2
        elif carried & flow["flags"]:
            seen["a SYN seen before with a new FIN, without payload"] += 1
        flow["flags"] |= carried
        marks.append(mark)
    return marks


# The fewest of each kind of case the seeded run must meet: half the lowest count that any of the
# seeds 0 to 999 gave, or a little less, so a floor holds with room to spare if Python ever draws
# differently, and still fails when a change to the generator stops covering a kind. Measured on
# 2026-12-22. To measure again after a change to the generator, run _model_run(bgp_pcap, seed) for
# each seed from 0 to 999 and take the lowest count of each kind. The flow key kinds are the
# rarest: the lowest seed met 34 of the rarest one.
MODEL_FLOORS = {
    "no position seen": 5900,
    "retransmission": 570,
    "partial retransmission": 1140,
    "overlap, every position seen": 640,
    "overlap, some positions new": 1230,
    "overlap, some of those bytes equal": 1620,
    "overlap, the first different byte is not the first byte": 1200,
    "overlap, a byte at a new position comes before the first different byte": 680,
    "the same SYN or FIN again": 500,
    "the same SYN and FIN again on one segment": 40,
    "a SYN seen before with a new FIN, without payload": 80,
    "a SYN with payload": 610,
    "a FIN with payload": 870,
    "a SYN and a FIN on one segment with payload": 230,
    "a SYN and a FIN on one segment without payload": 460,
    "a SYN without payload that first rode on payload": 80,
    "a FIN without payload that first rode on payload": 40,
    "a FIN seen before, on marked payload": 85,
    "a FIN seen before, on new payload": 29,
    "a new FIN, on marked payload": 165,
    "a new SYN on a flow that carried data": 1220,
    "payload below the flow's first sequence number": 4250,
    "payload on both sides of the 2**32 wrap in one flow": 2590,
    "flows that differ only by VLAN": 55,
    "flows that differ only by source address": 17,
    "flows that differ only by source port": 17,
    "flows that differ only by destination address": 17,
    "flows that differ only by destination port": 17,
}


def _model_run(bgp_pcap, seed):
    """MODEL_CASES random cases from one seed, each held to the model, and how many of each kind of
    case they met. Any seed will do; the test below runs MODEL_SEED only."""
    rng = random.Random(seed)
    seen = Counter()
    for case in range(MODEL_CASES):
        segments = _model_case(rng, bgp_pcap.Segment)
        keys = {(s.vlan, s.src, s.sport, s.dst, s.dport) for s in segments}
        for field, name in enumerate(KEY_FIELDS):
            seen[f"flows that differ only by {name}"] += any(
                a[field] != b[field] and a[:field] + a[field + 1 :] == b[:field] + b[field + 1 :]
                for a in keys
                for b in keys
            )
        marks = _model_marks(segments, seen)
        expected = []
        for s, mark in zip(segments, marks, strict=True):
            start = f"{s.src}:{s.sport} -> {s.dst}:{s.dport}  [{bgp_pcap.flag_names(s.flags)}]"
            expected.append(start + ("  " + bgp_pcap.bgp_messages(s.payload) if s.payload else "") + mark)
        got = bgp_pcap.describe_segments(segments)
        if got != expected:
            n = next(n for n, (a, b) in enumerate(zip(got, expected, strict=True)) if a != b)
            pytest.fail(
                f"seed {seed}, case {case}, segment {n}: the tool gives {got[n]!r}, the model "
                f"{expected[n]!r}; the segments: {segments!r}"
            )
    return seen


def test_the_marks_agree_with_a_brute_force_model_on_seeded_random_segments(bgp_pcap):
    """describe_segments against _model_marks, which shares only Segment with the code under test,
    on random segment lists from a fixed seed. The start of each line (endpoints, flags, and the
    BGP messages) comes from the tool, since it is not what this test checks. Every flow stays
    inside a window of a few dozen sequence numbers: the tool counts positions as a signed 32-bit
    distance from a flow's first segment, so two segments more than 2**31 apart disagree with the
    model by design, and the model cannot see where that distance changes sign. Two hand tests
    pin it instead: test_a_position_is_a_signed_32_bit_distance_that_changes_sign_at_2_31 and
    test_a_resend_2_31_past_the_first_sequence_number_is_not_marked_which_is_a_stated_limit.
    Each kind of case the model can meet is counted and held to a floor, so a change to the
    generator cannot quietly stop covering one. Among them are flows that differ by one field of
    the flow key only, one kind for each of the five fields."""
    seen = _model_run(bgp_pcap, MODEL_SEED)
    short = {kind: seen[kind] for kind, floor in MODEL_FLOORS.items() if seen[kind] < floor}
    assert not short, (short, dict(seen))
