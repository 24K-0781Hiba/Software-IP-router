"""End-host tools: ping, traceroute, serve (answers pings), plus a bad-checksum injector.

  python host.py H1 ping 192.168.2.10 -c 4
  python host.py H1 traceroute 192.168.2.10
  python host.py H2 serve
  python host.py H1 badcsum 192.168.2.10      # sends a packet with a corrupted checksum
"""
import argparse
import json
import os
import socket
import struct
import time

from ipv4 import (PROTO_ICMP, ICMP_DEST_UNREACH, ICMP_ECHO_REPLY, ICMP_ECHO_REQUEST,
                  ICMP_TIME_EXCEEDED, build_echo, build_icmp, build_ipv4, parse_icmp,
                  parse_ipv4)

UNREACH = {0: "Network unreachable", 1: "Host unreachable"}


class Host:
    def __init__(self, cfg):
        self.ip = cfg["ip"]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((cfg.get("bind_ip", "127.0.0.1"), cfg["listen"]))
        self.peer = (cfg.get("peer_ip", "127.0.0.1"), cfg["peer"])
        self.ident = os.getpid() & 0xFFFF

    def send(self, pkt):
        self.sock.sendto(pkt, self.peer)

    def recv(self, timeout):
        """Return (ip, icmp) for the next valid ICMP packet, or None on timeout."""
        end = time.perf_counter() + timeout
        while True:
            left = end - time.perf_counter()
            if left <= 0:
                return None
            self.sock.settimeout(left)
            try:
                data, _ = self.sock.recvfrom(65535)
            except socket.timeout:
                return None
            try:
                ip = parse_ipv4(data)
            except ValueError:
                continue
            if not ip["csum_ok"] or ip["proto"] != PROTO_ICMP:
                continue
            icmp = parse_icmp(ip["payload"])
            if icmp and icmp[2]:
                return ip, icmp

    def probe(self, dst, seq, ttl, timeout):
        """Send one echo request, wait for a matching answer. Returns (ip, icmp, rtt_ms) or None."""
        pkt = build_ipv4(self.ip, dst, PROTO_ICMP, build_echo(self.ident, seq), ttl=ttl)
        t0 = time.perf_counter()
        self.send(pkt)
        end = t0 + timeout
        while True:
            r = self.recv(end - time.perf_counter())
            if r is None:
                return None
            ip, icmp = r
            rtt = (time.perf_counter() - t0) * 1000
            t, c, _, body = icmp
            if t == ICMP_ECHO_REPLY:
                ident, rseq = struct.unpack("!HH", body[:4])
                if ident == self.ident and rseq == seq:
                    return ip, icmp, rtt
            elif t in (ICMP_TIME_EXCEEDED, ICMP_DEST_UNREACH):
                # body = 4 unused bytes + original IP header + 8 bytes of original payload
                inner = body[4:]
                if len(inner) >= 28:
                    oseq = struct.unpack("!H", inner[20 + 6:20 + 8])[0]
                    if oseq == seq:
                        return ip, icmp, rtt

    def ping(self, dst, count=4, ttl=64, timeout=1.0, interval=1.0):
        print(f"PING {dst} from {self.ip}")
        rtts, sent = [], 0
        for seq in range(count):
            sent += 1
            r = self.probe(dst, seq, ttl, timeout)
            if r is None:
                print(f"seq={seq}: Request timed out")
            else:
                ip, icmp, rtt = r
                if icmp[0] == ICMP_ECHO_REPLY:
                    rtts.append(rtt)
                    print(f"Reply from {ip['src']}: seq={seq} ttl={ip['ttl']} time={rtt:.2f} ms")
                elif icmp[0] == ICMP_TIME_EXCEEDED:
                    print(f"From {ip['src']}: seq={seq} Time to live exceeded")
                else:
                    print(f"From {ip['src']}: seq={seq} Destination unreachable "
                          f"({UNREACH.get(icmp[1], 'code %d' % icmp[1])})")
            if seq < count - 1:
                time.sleep(interval)
        loss = 100 * (sent - len(rtts)) / sent
        print(f"--- {dst}: {sent} sent, {len(rtts)} received, {loss:.0f}% loss")
        if rtts:
            print(f"rtt min/avg/max = {min(rtts):.2f}/{sum(rtts)/len(rtts):.2f}/{max(rtts):.2f} ms")
        return rtts, sent

    def traceroute(self, dst, max_hops=15, probes=3, timeout=1.0):
        print(f"traceroute to {dst}, {max_hops} hops max")
        for ttl in range(1, max_hops + 1):
            line, hop_ip, done = f"{ttl:2d}  ", None, False
            for p in range(probes):
                r = self.probe(dst, ttl * 100 + p, ttl, timeout)
                if r is None:
                    line += " *"
                    continue
                ip, icmp, rtt = r
                if hop_ip != ip["src"]:
                    hop_ip = ip["src"]
                    line += f" {hop_ip}"
                line += f"  {rtt:.2f} ms"
                if icmp[0] == ICMP_ECHO_REPLY:
                    done = True
                elif icmp[0] == ICMP_DEST_UNREACH:
                    line += " !N"
                    done = True
            print(line, flush=True)
            if done:
                return

    def serve(self):
        print(f"{self.ip} answering echo requests (Ctrl-C to stop)", flush=True)
        try:
            while True:
                r = self.recv(1.0)
                if r is None:
                    continue
                ip, icmp = r
                if icmp[0] == ICMP_ECHO_REQUEST and ip["dst"] == self.ip:
                    reply = build_icmp(ICMP_ECHO_REPLY, 0, icmp[3][:4], icmp[3][4:])
                    self.send(build_ipv4(self.ip, ip["src"], PROTO_ICMP, reply))
        except KeyboardInterrupt:
            pass

    def badcsum(self, dst):
        pkt = bytearray(build_ipv4(self.ip, dst, PROTO_ICMP, build_echo(self.ident, 1)))
        pkt[10] ^= 0xFF  # corrupt the header checksum
        self.send(bytes(pkt))
        print("sent packet with corrupted checksum; router should drop it silently")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name", help="H1 or H2 (loads configs/<name>.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ping"); p.add_argument("dst"); p.add_argument("-c", type=int, default=4)
    p.add_argument("-t", "--timeout", type=float, default=1.0)
    t = sub.add_parser("traceroute"); t.add_argument("dst"); t.add_argument("-m", type=int, default=15)
    t.add_argument("-w", "--timeout", type=float, default=1.0)
    sub.add_parser("serve")
    b = sub.add_parser("badcsum"); b.add_argument("dst")
    a = ap.parse_args()
    with open(f"configs/{a.name}.json") as f:
        h = Host(json.load(f))
    if a.cmd == "ping":
        h.ping(a.dst, a.c, timeout=a.timeout)
    elif a.cmd == "traceroute":
        h.traceroute(a.dst, a.m, timeout=a.timeout)
    elif a.cmd == "serve":
        h.serve()
    else:
        h.badcsum(a.dst)


if __name__ == "__main__":
    main()
