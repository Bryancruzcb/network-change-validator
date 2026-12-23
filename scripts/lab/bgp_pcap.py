"""List the BGP messages in a packet capture of the lab link: packet evidence for a lab run.

Reads a classic libpcap file of Ethernet frames (what Wireshark calls "pcap", not "pcapng";
convert one with `editcap -F pcap in.pcapng out.pcap`, which ships with Wireshark) and prints
one line per TCP segment to or from port 179: seconds since the first such segment, the
endpoints, the TCP flags, and the BGP messages the segment carries. A NOTIFICATION shows its
error code and subcode by name, and an OPEN its AS, hold time, and router ID.

A segment's payload is set against the bytes its flow (the same VLAN, addresses, and ports,
one direction) showed before in this capture, position by position. A segment whose every
payload byte sits at a position seen before and equals the byte first seen there is marked
`(retransmission)`, also when TCP resent the bytes in one larger segment. One that repeats
some of its bytes that way and adds new ones is marked `(retransmission of N of M bytes)`,
without saying which of its bytes are the new ones. One with any byte that differs from the
byte first seen at its position is marked `(overlap: N of M bytes at positions seen before, D
of them different, the first at byte K)` and is not called a retransmission: N of its M bytes
sit at positions seen before, D of those N differ, and the first that differs is byte K of the
segment's payload, counted from 1. A SYN is not a payload byte and is not counted. The bytes
first seen stay the reference; a later segment never replaces them.

`(retransmission)` means the same positions and the same bytes, which is what a resend looks
like. It is not proof of one: a BGP KEEPALIVE is the same 19 bytes every time, so a new
KEEPALIVE at old positions would read the same. Each of these marks covers the payload only. A
SYN uses one sequence number itself, so the payload of a SYN counts from the number above the
SYN's (RFC 9293, section 3.1). The capture cannot count bytes it never showed: a resend of
bytes sent before the capture began, or whose original never reached the capture point, gets no
mark, or a partial mark when the segment also carries bytes the capture did show.

Every SYN and FIN is recorded at the sequence number it uses, with or without payload. A SYN
uses its segment's number. A FIN comes after the segment's last payload byte and uses the next
number (RFC 9293, section 3.4). A segment without payload that carries a SYN or a FIN is marked
`(retransmission)` when each one it carries was recorded before, so a FIN first sent with data
and sent again alone is marked.

A FIN that rides on payload gets a mark of its own, after the payload's. `(FIN seen before)`
means the same FIN, at the number it uses, was recorded before. `(new FIN)` means it was not,
and is written only when the payload has a mark, so `(retransmission)  (new FIN)` reads as
bytes seen before, sent again with a FIN added to them. No mark means that the payload and the
FIN are both new to the capture. A SYN gets no mark of its own on a segment with payload. On a
marked segment it was seen before too, because a SYN with a new number starts the flow over. A
SYN sent again with bytes the capture had not shown gets no mark, which is a limit.

Three more limits. A TCP keep-alive probe uses the sequence number one below the next new byte
(RFC 9293, section 3.8.4). With no payload it is a bare ACK and gets no mark. With the one
garbage byte the RFC allows, that byte sits at a position the flow used before. When the
capture showed that position, the probe reads as `continuation of an earlier message` with the
overlap mark, or with `(retransmission)` when the garbage byte happens to equal the byte first
seen there. A port pair reused with no SYN in the capture is read as the old connection,
because only a SYN with a new sequence number starts a flow over, so the new connection's
bytes get the overlap mark wherever they land on positions the old one showed with other
bytes. Positions count as a signed 32-bit distance from a flow's first sequence number, so a
segment 2**31 or more past it is read as lying before it.

A frame the capture cut short is refused: when a record holds fewer bytes than the frame had
on the wire, the tool stops with exit 2 and one line that names the frame, counted from 1, and
both lengths. A frame cut inside its headers could not be told apart, and one cut inside its
payload would shorten what the mark compares, so the check covers every frame, not only BGP.

The decoding walks the layers the way Wireshark's packet pane does: Ethernet II (with an
optional 802.1Q tag), IPv4, TCP, then BGP. It reads only what that walk needs. IPv4 options
are skipped by header length, each frame is cut at the IPv4 total length so Ethernet padding is
never read as data, and a segment whose payload does not start with a BGP marker (the middle of
a message split across segments) is shown as a continuation instead of being reassembled.

IPv4 fragments are not put together. A fragment is a packet with its more-fragments flag set
or a fragment offset above 0 (RFC 791, section 3.1). One after the first does not begin with a
TCP header, and the first holds only part of its segment, so neither is read. When the capture
holds fragments of TCP, the report ends with one line that counts them and gives their frame
numbers, counted from 1 as Wireshark counts them, the first ten at most: `IPv4 fragments of TCP,
whatever their ports, left out because this tool does not put fragments together: 3 (frames 2,
3, 7)`. They are counted whatever their ports, so a fragment that is not BGP is counted too.

No published capture holds a SYN or FIN with payload, a segment with both, an overlap mark, or
an IPv4 fragment, so the record of a flag that rides on payload, the two FIN marks, the two
numbers of a SYN and FIN on one segment, the mark's byte K, and the fragment line with its frame
numbers have met no capture. They are checked on frames built in the tests only.

Like the rest of scripts/lab this stays outside ncv, and it needs only the standard library.
Usage: bgp_pcap.py <file.pcap>
"""

from __future__ import annotations

import socket
import struct
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

BGP_PORT = 179
BGP_MARKER = b"\xff" * 16
BGP_HEADER_LEN = 19
BGP_MAX_LEN = 4096
MESSAGE_TYPES = {1: "OPEN", 2: "UPDATE", 3: "NOTIFICATION", 4: "KEEPALIVE", 5: "ROUTE-REFRESH"}
# RFC 4271 section 4.5
ERROR_CODES = {
    1: "Message Header Error",
    2: "OPEN Message Error",
    3: "UPDATE Message Error",
    4: "Hold Timer Expired",
    5: "Finite State Machine Error",
    6: "Cease",
}
# RFC 4486
CEASE_SUBCODES = {
    1: "Maximum Number of Prefixes Reached",
    2: "Administrative Shutdown",
    3: "Peer De-configured",
    4: "Administrative Reset",
    5: "Connection Rejected",
    6: "Other Configuration Change",
    7: "Connection Collision Resolution",
    8: "Out of Resources",
}
TCP_FLAGS = (("SYN", 0x02), ("FIN", 0x01), ("RST", 0x04), ("PSH", 0x08), ("ACK", 0x10))
SYN, FIN = 0x02, 0x01
# The first four bytes of a classic pcap file: byte order, and seconds per timestamp fraction.
PCAP_MAGIC = {
    b"\xd4\xc3\xb2\xa1": ("<", 1e-6),
    b"\xa1\xb2\xc3\xd4": (">", 1e-6),
    b"\x4d\x3c\xb2\xa1": ("<", 1e-9),
    b"\xa1\xb2\x3c\x4d": (">", 1e-9),
}
PCAPNG_MAGIC = b"\x0a\x0d\x0d\x0a"
LINKTYPE_ETHERNET = 1
ETHERTYPE_IPV4 = 0x0800
ETHERTYPE_VLAN = 0x8100
IPPROTO_TCP = 6


@dataclass(frozen=True)
class Segment:
    """One TCP segment to or from the BGP port, as decoded from one frame."""

    time: float
    src: str
    sport: int
    dst: str
    dport: int
    seq: int
    flags: int
    payload: bytes
    vlan: int | None = None  # the 802.1Q VLAN id when the frame is tagged


def pcap_frames(data: bytes) -> list[tuple[float, bytes]]:
    """The (timestamp, frame bytes) records of a classic pcap file of Ethernet frames.

    Each record header holds the bytes captured and the frame's original length. A frame with
    fewer bytes in the file than it had on the wire is refused, whatever it carries, with the
    frame's number counted from 1 as Wireshark counts it. This goes by the record header only:
    an IPv4 total length larger than the bytes of a whole record is not checked. A record that
    gives an original length below its captured length has no byte missing, so it is read."""
    if data[:4] == PCAPNG_MAGIC:
        raise ValueError("this is pcapng; convert it with `editcap -F pcap in.pcapng out.pcap`")
    if data[:4] not in PCAP_MAGIC or len(data) < 24:
        raise ValueError("not a pcap file")
    order, tick = PCAP_MAGIC[data[:4]]
    (linktype,) = struct.unpack_from(order + "I", data, 20)
    if linktype != LINKTYPE_ETHERNET:
        raise ValueError(f"link type {linktype} is not Ethernet (1)")
    frames, offset = [], 24
    while offset < len(data):
        if offset + 16 > len(data):
            raise ValueError(f"truncated record header at byte {offset}")
        seconds, fraction, captured, original = struct.unpack_from(order + "IIII", data, offset)
        offset += 16
        if offset + captured > len(data):
            raise ValueError(f"truncated frame at byte {offset}")
        if captured < original:
            raise ValueError(
                f"frame {len(frames) + 1} was cut short by the capture:"
                f" {captured} of its {original} bytes are in the file"
            )
        frames.append((seconds + fraction * tick, data[offset : offset + captured]))
        offset += captured
    return frames


def ipv4_packet(frame: bytes) -> tuple[int | None, bytes] | None:
    """Decode Ethernet II and an optional 802.1Q tag: (the VLAN id or None, the IPv4 packet cut
    at its total length, so Ethernet padding is never read as data), or None unless the frame
    carries IPv4 with at least a whole header's worth of bytes."""
    if len(frame) < 14:
        return None
    (ethertype,) = struct.unpack_from("!H", frame, 12)
    ip_start, vlan = 14, None
    if ethertype == ETHERTYPE_VLAN and len(frame) >= 18:
        (tag, ethertype) = struct.unpack_from("!HH", frame, 14)
        ip_start, vlan = 18, tag & 0x0FFF
    ip = frame[ip_start:]
    if ethertype != ETHERTYPE_IPV4 or len(ip) < 20 or ip[0] >> 4 != 4:
        return None
    (total_len,) = struct.unpack_from("!H", ip, 2)
    ip = ip[:total_len]
    return (vlan, ip) if len(ip) >= 20 else None


# Bytes 6 and 7 of the IPv4 header (RFC 791, section 3.1): 3 flag bits, then a 13-bit fragment
# offset in units of 8 bytes. 0x8000 is the reserved bit and 0x4000 don't fragment; neither makes
# a fragment.
MORE_FRAGMENTS = 0x2000
FRAGMENT_OFFSET = 0x1FFF


def is_fragment(ip: bytes) -> bool:
    """Whether an IPv4 packet is a fragment: its more-fragments flag is set, or its fragment
    offset is above 0 (RFC 791, section 3.1). Only a packet with both at 0 is whole."""
    (flags_and_offset,) = struct.unpack_from("!H", ip, 6)
    return bool(flags_and_offset & (MORE_FRAGMENTS | FRAGMENT_OFFSET))


# What a fragment line says it counted. A fragment of TCP after the first shows no ports, so one
# that is not BGP cannot be told apart, and every fragment of TCP is counted.
TCP_FRAGMENTS = {IPPROTO_TCP: "TCP, whatever their ports"}
FRAMES_NAMED = 10  # the most frame numbers a fragment line gives; it says how many more there are


def frame_list(numbers: Sequence[int]) -> str:
    """Frame numbers in words: `frame 2`, or `frames 2, 3, 7`. Past the first FRAMES_NAMED it
    says only how many more there are, so the line stays short on a capture full of fragments."""
    named = ", ".join(str(number) for number in numbers[:FRAMES_NAMED])
    more = f" and {len(numbers) - FRAMES_NAMED} more" if len(numbers) > FRAMES_NAMED else ""
    return f"frame{'' if len(numbers) == 1 else 's'} {named}{more}"


def fragment_lines(frames: Sequence[tuple[float, bytes]], protocols: Mapping[int, str]) -> list[str]:
    """For each protocol in `protocols` (IPv4 protocol number to what the line calls it) with
    fragments among the frames, in the mapping's order, one line that counts them and gives
    their frame numbers. `frames` is every record of the capture, so a frame's place in it,
    counted from 1, is its number in Wireshark. Other protocols are not counted."""
    found: dict[int, list[int]] = {protocol: [] for protocol in protocols}
    for number, (_, frame) in enumerate(frames, start=1):
        packet = ipv4_packet(frame)
        if packet is not None and packet[1][9] in found and is_fragment(packet[1]):
            found[packet[1][9]].append(number)
    return [
        f"IPv4 fragments of {name}, left out because this tool does not put fragments together:"
        f" {len(found[protocol])} ({frame_list(found[protocol])})"
        for protocol, name in protocols.items()
        if found[protocol]
    ]


def tcp_segment(time: float, frame: bytes) -> Segment | None:
    """Decode Ethernet, IPv4, and TCP; None unless the frame is a whole IPv4 packet of TCP to or
    from port 179. A fragment is never read as TCP: one after the first does not begin with a
    TCP header, and the first holds only part of its segment."""
    packet = ipv4_packet(frame)
    if packet is None or packet[1][9] != IPPROTO_TCP or is_fragment(packet[1]):
        return None
    vlan, ip = packet
    header_len = (ip[0] & 0x0F) * 4
    tcp = ip[header_len:]
    if len(tcp) < 20:
        return None
    sport, dport, seq = struct.unpack_from("!HHI", tcp, 0)
    if BGP_PORT not in (sport, dport):
        return None
    data_offset = (tcp[12] >> 4) * 4
    return Segment(
        time=time,
        src=socket.inet_ntoa(ip[12:16]),
        sport=sport,
        dst=socket.inet_ntoa(ip[16:20]),
        dport=dport,
        seq=seq,
        flags=tcp[13],
        payload=tcp[data_offset:],
        vlan=vlan,
    )


def describe_message(msg_type: int, length: int, body: bytes) -> str:
    """One BGP message in words, from its header's type and length and the body bytes present."""
    name = MESSAGE_TYPES.get(msg_type, f"type {msg_type}")
    if msg_type == 1 and len(body) >= 9:
        _version, asn, hold = struct.unpack_from("!BHH", body, 0)
        return f"OPEN AS {asn} hold {hold} id {socket.inet_ntoa(body[5:9])}"
    if msg_type == 3 and len(body) >= 2:
        code, subcode = body[0], body[1]
        reason = ERROR_CODES.get(code, "unknown error")
        if code == 6 and subcode in CEASE_SUBCODES:
            reason += f": {CEASE_SUBCODES[subcode]}"
        return f"NOTIFICATION {code}/{subcode} {reason}"
    if msg_type == 2:
        return f"UPDATE ({length} bytes)"
    return name


def bgp_messages(payload: bytes) -> str:
    """Every BGP message in a TCP payload, described and joined by commas."""
    if not payload.startswith(BGP_MARKER):
        return "continuation of an earlier message"
    described, offset = [], 0
    while offset < len(payload):
        header = payload[offset : offset + BGP_HEADER_LEN]
        if len(header) < BGP_HEADER_LEN or not header.startswith(BGP_MARKER):
            described.append("partial message")
            break
        length, msg_type = struct.unpack_from("!HB", header, 16)
        if not BGP_HEADER_LEN <= length <= BGP_MAX_LEN:
            described.append(f"malformed header (length {length})")
            break
        body = payload[offset + BGP_HEADER_LEN : offset + length]
        text = describe_message(msg_type, length, body)
        if len(body) < length - BGP_HEADER_LEN:
            text += " (continues in the next segment)"
        described.append(text)
        offset += length
    return ", ".join(described)


def flag_names(flags: int) -> str:
    return ",".join(name for name, bit in TCP_FLAGS if flags & bit)


Piece = tuple[int, bytes]  # a sequence position, and the payload bytes first seen from it on


def compare_payload(
    first: Sequence[Piece], start: int, payload: bytes
) -> tuple[int, int, int | None, tuple[Piece, ...]]:
    """Set `payload`, whose first byte sits at position `start`, against `first`, the pieces a
    flow has shown so far (sorted, never overlapping). The result: how many of the payload's
    positions were seen before, how many of those hold a byte other than the one first seen
    there, the index in `payload` (counted from 0) of the lowest byte that differs, or None
    when none does, and the payload's bytes at positions not seen before, as new pieces.
    Nothing in `first` is replaced, so the bytes first seen stay the reference."""
    end = start + len(payload)
    old = different = 0
    where: int | None = None
    fresh: list[Piece] = []
    at = start  # the first position of the payload not yet counted
    for low, data in first:
        high = low + len(data)
        if high <= at:
            continue
        if low >= end:
            break
        if low > at:
            fresh.append((at, payload[at - start : low - start]))
            at = low
        stop = min(high, end)
        was, now = data[at - low : stop - low], payload[at - start : stop - start]
        old += stop - at
        if was != now:
            spots = [n for n, (a, b) in enumerate(zip(was, now, strict=True)) if a != b]
            different += len(spots)
            if where is None:  # the pieces go upward, so the first one to differ holds the lowest
                where = at - start + spots[0]  # `now` begins at payload index at - start
        at = stop
    if at < end:
        fresh.append((at, payload[at - start :]))
    return old, different, where, tuple(fresh)


def with_pieces(first: Sequence[Piece], fresh: Sequence[Piece]) -> tuple[Piece, ...]:
    """`first` and `fresh`, which never overlap, as one sorted tuple. Pieces that touch join, so
    a flow sent in order stays one piece."""
    joined: list[Piece] = []
    for low, data in sorted([*first, *fresh]):
        if joined and joined[-1][0] + len(joined[-1][1]) == low:
            joined[-1] = (joined[-1][0], joined[-1][1] + data)
        else:
            joined.append((low, data))
    return tuple(joined)


def relative_seq(seq: int, base: int) -> int:
    """seq's position from base, modulo 2**32 and read as signed, so a sequence number just
    below base is negative and one past the 2**32 wrap still counts up from base."""
    offset = (seq - base) % 2**32
    return offset - 2**32 if offset >= 2**31 else offset


@dataclass(frozen=True)
class Flow:
    """What one direction of one TCP connection has sent so far in the capture."""

    base: int  # the first sequence number seen; positions count from it
    syn: int | None  # the sequence number of the connection's SYN, if one was seen
    first: tuple[Piece, ...] = ()  # the payload bytes first seen, by position: sorted, not overlapping
    # (sequence number, SYN or FIN) of each SYN and FIN seen, with or without payload
    flag_keys: frozenset[tuple[int, int]] = frozenset()


def payload_mark(old: int, different: int, where: int | None, size: int) -> str:
    """The mark for a payload of `size` bytes, of which `old` sit at positions seen before and
    `different` of those hold a byte other than the one first seen there. `where` is the index,
    counted from 0, of the first that differs, and the mark gives it counted from 1."""
    if different:
        return (
            f"  (overlap: {old} of {size} bytes at positions seen before, {different} of them different,"
            f" the first at byte {where + 1})"
        )
    if old == size:
        return "  (retransmission)"
    return f"  (retransmission of {old} of {size} bytes)" if old else ""


def flag_positions(seg: Segment) -> frozenset[tuple[int, int]]:
    """(sequence number, SYN or FIN) for each SYN and FIN that seg carries, at the number each
    one uses. A SYN comes before the segment's first payload byte and a FIN after its last, and
    each uses one number (RFC 9293, section 3.4). When SYN is set, the segment's number is the
    SYN's (RFC 9293, sections 3.1 and 3.4). So for a segment at S with n payload bytes: without
    a SYN, the bytes use S to S+n-1 and a FIN uses S+n; with a SYN, the SYN uses S, the bytes
    S+1 to S+n, and a FIN S+n+1. Sequence numbers count modulo 2**32, so a FIN after a byte at
    2**32 - 1 uses 0."""
    keys = set()
    if seg.flags & SYN:
        keys.add((seg.seq, SYN))
    if seg.flags & FIN:
        keys.add(((seg.seq + (1 if seg.flags & SYN else 0) + len(seg.payload)) % 2**32, FIN))
    return frozenset(keys)


def fin_mark(fin_seen: bool, payload_marked: bool) -> str:
    """The mark for a FIN that rides on payload, written after the payload's own. A FIN seen
    before always gets one. A new FIN gets one only beside a payload mark, where a reader would
    otherwise take it for part of the resend."""
    if fin_seen:
        return "  (FIN seen before)"
    return "  (new FIN)" if payload_marked else ""


def next_flow(flow: Flow | None, seg: Segment) -> tuple[str, Flow]:
    """The mark for seg, and its flow with seg added.

    A segment with payload is marked by how many of its payload positions the flow showed
    before and whether each of those holds the byte first seen there, and then, when it carries
    a FIN, by whether that FIN was recorded before (fin_mark). Its bytes at new positions join
    the flow's; its bytes at old ones change nothing. The payload of a SYN starts one position
    above the SYN's number, which the SYN itself uses. Every SYN and FIN is recorded at the
    number it uses (flag_positions), with or without payload. A segment without payload is
    marked when each SYN and FIN it carries was recorded before. A bare ACK uses no sequence
    space, so it is never marked. A SYN whose number differs from the flow's SYN starts a new
    connection on the same ports, which starts the flow over."""
    if flow is None or (seg.flags & SYN and seg.seq != flow.syn):
        flow = Flow(base=seg.seq, syn=seg.seq if seg.flags & SYN else None)
    keys = flag_positions(seg)
    flags_seen = keys <= flow.flag_keys  # also true of a segment that carries neither flag
    fresh: tuple[Piece, ...] = ()
    if seg.payload:
        start = relative_seq(seg.seq, flow.base) + (1 if seg.flags & SYN else 0)
        old, different, where, fresh = compare_payload(flow.first, start, seg.payload)
        mark = payload_mark(old, different, where, len(seg.payload))
        if seg.flags & FIN:  # a SYN beside it was seen too, or it would have started the flow over
            mark += fin_mark(flags_seen, bool(mark))
    else:
        mark = "  (retransmission)" if keys and flags_seen else ""
    if fresh or not flags_seen:
        flow = replace(flow, first=with_pieces(flow.first, fresh), flag_keys=flow.flag_keys | keys)
    return mark, flow


def describe_segments(segments: list[Segment]) -> list[str]:
    """Each segment in words, in the order given and without a time: endpoints, TCP flags, the
    BGP messages, and a mark. The whole list is needed at once, because a segment is marked
    only against the ones before it.

    A flow is one direction of one connection: the same VLAN, addresses, and ports. The mark
    compares each payload byte with the byte first seen at its sequence position on this flow
    in this capture, in one segment or several. `(retransmission)` means every payload byte
    sits at a position seen before and equals the byte first seen there: the same positions
    and the same bytes, which is what a resend looks like, not proof of one.
    `(retransmission of N of M bytes)` means N of the M were seen before, all equal.
    `(overlap: N of M bytes at positions seen before, D of them different, the first at byte K)`
    means D of those N differ, and the first of them is byte K of the payload, counted from 1.
    A partial mark does not say which of the segment's bytes are the new ones. These marks cover
    the payload only. A FIN on the same segment gets its own after them: `(FIN seen before)`, or
    `(new FIN)` when the payload has a mark and the FIN was not seen. The capture cannot count
    bytes it never showed: a resend of bytes sent before the capture began, or whose original
    never reached the capture point, gets no mark, or a partial mark when the segment also
    carries bytes the capture did show."""
    flows: dict[tuple[int | None, str, int, str, int], Flow] = {}
    lines = []
    for seg in segments:
        endpoints = f"{seg.src}:{seg.sport} -> {seg.dst}:{seg.dport}"
        line = f"{endpoints}  [{flag_names(seg.flags)}]"
        if seg.payload:
            line += "  " + bgp_messages(seg.payload)
        key = (seg.vlan, seg.src, seg.sport, seg.dst, seg.dport)
        mark, flows[key] = next_flow(flows.get(key), seg)
        lines.append(line + mark)
    return lines


def summarize(data: bytes) -> list[str]:
    """The report: one line per BGP-port segment in the capture, oldest first, then the count of
    IPv4 fragments of TCP left out and their frame numbers, when there are any."""
    frames = pcap_frames(data)
    left_out = fragment_lines(frames, TCP_FRAGMENTS)
    segments = [s for s in (tcp_segment(t, frame) for t, frame in frames) if s]
    if not segments:
        return ["no TCP segments to or from port 179", *left_out]
    start = segments[0].time
    return [
        f"{seg.time - start:8.3f}  {text}"
        for seg, text in zip(segments, describe_segments(segments), strict=True)
    ] + left_out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: bgp_pcap.py <file.pcap>")
        return 2
    try:
        lines = summarize(Path(argv[1]).read_bytes())
    except (OSError, ValueError) as err:
        print(f"bgp_pcap.py: {err}")
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
