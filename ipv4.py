"""IPv4 / ICMP packet helpers (struct-based, no external libraries)."""
import socket
import struct

PROTO_ICMP = 1
ICMP_ECHO_REPLY = 0
ICMP_DEST_UNREACH = 3
ICMP_ECHO_REQUEST = 8
ICMP_TIME_EXCEEDED = 11


def checksum(data: bytes) -> int:
    """16-bit one's complement Internet checksum."""
    if len(data) % 2:
        data += b"\x00"
    s = sum(struct.unpack("!%dH" % (len(data) // 2), data))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return ~s & 0xFFFF


def ip2int(s: str) -> int:
    return struct.unpack("!I", socket.inet_aton(s))[0]


def int2ip(i: int) -> str:
    return socket.inet_ntoa(struct.pack("!I", i))


def build_ipv4(src: str, dst: str, proto: int, payload: bytes,
               ttl: int = 64, ident: int = 0) -> bytes:
    total = 20 + len(payload)
    hdr = struct.pack("!BBHHHBBH4s4s", 0x45, 0, total, ident, 0, ttl, proto, 0,
                      socket.inet_aton(src), socket.inet_aton(dst))
    hdr = hdr[:10] + struct.pack("!H", checksum(hdr)) + hdr[12:]
    return hdr + payload


def parse_ipv4(pkt: bytes) -> dict:
    """Parse an IPv4 packet. Raises ValueError if malformed."""
    if len(pkt) < 20:
        raise ValueError("too short")
    vihl, tos, total, ident, ff, ttl, proto, csum, src, dst = struct.unpack(
        "!BBHHHBBH4s4s", pkt[:20])
    ihl = (vihl & 0x0F) * 4
    if (vihl >> 4) != 4 or ihl < 20 or len(pkt) < ihl or total < ihl or total > len(pkt):
        raise ValueError("bad header")
    return {
        "ttl": ttl, "proto": proto, "ihl": ihl, "total": total,
        "src": socket.inet_ntoa(src), "dst": socket.inet_ntoa(dst),
        "src_int": struct.unpack("!I", src)[0], "dst_int": struct.unpack("!I", dst)[0],
        "csum_ok": checksum(pkt[:ihl]) == 0,
        "payload": pkt[ihl:total],
    }


def decrement_ttl(pkt: bytes, ihl: int = 20) -> bytes:
    """Return a copy with TTL-1 and a freshly recomputed header checksum."""
    b = bytearray(pkt)
    b[8] -= 1
    b[10:12] = b"\x00\x00"
    b[10:12] = struct.pack("!H", checksum(bytes(b[:ihl])))
    return bytes(b)


def build_icmp(icmp_type: int, code: int, rest: bytes, data: bytes = b"") -> bytes:
    msg = struct.pack("!BBH", icmp_type, code, 0) + rest + data
    return msg[:2] + struct.pack("!H", checksum(msg)) + msg[4:]


def build_echo(ident: int, seq: int, payload: bytes = b"cn-router-ping" * 2,
               reply: bool = False) -> bytes:
    return build_icmp(ICMP_ECHO_REPLY if reply else ICMP_ECHO_REQUEST, 0,
                      struct.pack("!HH", ident, seq), payload)


def parse_icmp(payload: bytes):
    """Return (type, code, ok_checksum, body) or None."""
    if len(payload) < 8:
        return None
    t, c, _ = struct.unpack("!BBH", payload[:4])
    return t, c, checksum(payload) == 0, payload[4:]
