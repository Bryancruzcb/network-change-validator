"""scripts/lab/bgp_pcap.py, the packet summary for a lab run, on captures built here byte by byte.

The frames here follow the layouts in RFC 791 (IPv4), RFC 9293 (TCP), and RFC 4271 (BGP), with
checksums left at zero because the summary does not read them. The real captures, from
2026-11-20 and 2026-11-21, are replayed in tests/test_lab_evidence.py and tests/test_link_pcap.py.
"""

from __future__ import annotations

import importlib.util
import socket
import struct
import sys

import pytest

R1, R2 = "1.1.1.1", "1.1.1.2"
ACK, PSH_ACK, SYN, FIN_ACK = 0x10, 0x18, 0x02, 0x11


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


def _frame(src, sport, dst, dport, seq, flags, payload=b"", vlan=None, protocol=6):
    tcp = struct.pack("!HHIIBBHHH", sport, dport, seq, 0, 5 << 4, flags, 65535, 0, 0) + payload
    ip = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        20 + len(tcp),
        0,
        0,
        64,
        protocol,
        0,
        socket.inet_aton(src),
        socket.inet_aton(dst),
    )
    ethernet = b"\x52\x54\x00\x00\x00\x02" + b"\x52\x54\x00\x00\x00\x01"
    if vlan is not None:
        ethernet += struct.pack("!HH", 0x8100, vlan)
    frame = ethernet + struct.pack("!H", 0x0800) + ip + tcp
    return frame + b"\x00" * max(0, 60 - len(frame))  # Ethernet pads short frames to 60 bytes


def _pcap(records, order="<", magic=0xA1B2C3D4, tick=1_000_000, linktype=1):
    out = struct.pack(order + "IHHiIII", magic, 2, 4, 0, 0, 65535, linktype)
    for time, frame in records:
        seconds = int(time)
        out += struct.pack(order + "IIII", seconds, round((time - seconds) * tick), len(frame), len(frame))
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


def test_ranges_that_touch_or_overlap_merge_into_one(bgp_pcap):
    assert bgp_pcap.with_range([], (0, 19)) == [(0, 19)]
    assert bgp_pcap.with_range([(0, 19)], (19, 38)) == [(0, 38)]
    assert bgp_pcap.with_range([(0, 10), (20, 30)], (5, 25)) == [(0, 30)]
    assert bgp_pcap.with_range([(0, 10), (20, 30)], (10, 20)) == [(0, 30)]
    assert bgp_pcap.with_range([(20, 30)], (0, 10)) == [(0, 10), (20, 30)]
    assert bgp_pcap.with_range([(0, 10), (40, 50)], (20, 30)) == [(0, 10), (20, 30), (40, 50)]
    assert bgp_pcap.with_range([(0, 10)], (3, 3)) == [(0, 10)]


def test_coverage_is_summed_across_ranges_and_skips_the_gaps(bgp_pcap):
    ranges = [(0, 10), (20, 30)]
    assert bgp_pcap.count_covered(ranges, (0, 10)) == 10
    assert bgp_pcap.count_covered(ranges, (0, 30)) == 20  # spans the gap
    assert bgp_pcap.count_covered(ranges, (5, 25)) == 10
    assert bgp_pcap.count_covered(ranges, (12, 18)) == 0  # inside the gap
    assert bgp_pcap.count_covered(ranges, (-5, 2)) == 2
    assert bgp_pcap.count_covered(ranges, (28, 40)) == 2
    assert bgp_pcap.count_covered([], (0, 19)) == 0


def test_the_range_helpers_do_not_change_their_input(bgp_pcap):
    ranges = [(0, 10), (20, 30)]
    merged = bgp_pcap.with_range(ranges, (5, 25))
    bgp_pcap.count_covered(ranges, (0, 30))
    assert ranges == [(0, 10), (20, 30)]
    assert merged is not ranges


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


def test_a_one_byte_tcp_keepalive_reads_as_a_continuation_and_a_retransmission(bgp_pcap):
    """A TCP keep-alive probe resends the last byte already sent (sequence number one below the
    next), so the decoder, which does not reassemble, shows it as the middle of a message, and
    its byte was seen before. This pins that reading; it is not a BGP message."""
    capture = _pcap(
        [
            (1.0, _frame(R1, 11000, R2, 179, 1000, PSH_ACK, KEEPALIVE)),
            (2.0, _frame(R1, 11000, R2, 179, 1018, ACK, b"\x00")),
        ]
    )
    assert bgp_pcap.summarize(capture) == [
        "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE",
        "   1.000  1.1.1.1:11000 -> 1.1.1.2:179  [ACK]  continuation of an earlier message  (retransmission)",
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


def test_cli_prints_the_summary_and_reports_bad_input(bgp_pcap, tmp_path, capsys):
    good, bad = tmp_path / "link.pcap", tmp_path / "link.pcapng"
    good.write_bytes(_pcap([(1.0, _frame(R1, 11000, R2, 179, 1, PSH_ACK, KEEPALIVE))]))
    bad.write_bytes(b"\x0a\x0d\x0d\x0a" + b"\x00" * 40)
    assert bgp_pcap.main(["bgp_pcap.py", str(good)]) == 0
    assert capsys.readouterr().out == "   0.000  1.1.1.1:11000 -> 1.1.1.2:179  [PSH,ACK]  KEEPALIVE\n"
    assert bgp_pcap.main(["bgp_pcap.py", str(bad)]) == 2
    assert "editcap" in capsys.readouterr().out
    assert bgp_pcap.summarize(_pcap([])) == ["no TCP segments to or from port 179"]
