"""User-space software IPv4 router over a UDP overlay.

Each interface = one UDP socket. A datagram carries exactly one raw IPv4 packet.
Usage: python router.py configs/R1.json [--lpm trie|linear] [--pcap pcaps/R1.pcap] [-v]
"""
import argparse
import json
import select
import socket
import sys
import time

from ipv4 import (PROTO_ICMP, ICMP_DEST_UNREACH, ICMP_ECHO_REPLY, ICMP_ECHO_REQUEST,
                  ICMP_TIME_EXCEEDED, build_icmp, build_ipv4, decrement_ttl, parse_icmp,
                  parse_ipv4)
from lpm import BinaryTrie, LinearLPM, parse_prefix
from pcap import PcapWriter


class Iface:
    def __init__(self, d):
        self.name, self.ip = d["name"], d["ip"]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((d.get("bind_ip", "127.0.0.1"), d["listen"]))
        self.peer = (d.get("peer_ip", "127.0.0.1"), d["peer"])


class Router:
    def __init__(self, cfg, lpm="trie", pcap_path=None, verbose=False, fill=0):
        self.name = cfg["name"]
        self.verbose = verbose
        self.ifaces = {d["name"]: Iface(d) for d in cfg["interfaces"]}
        self.by_sock = {i.sock: i for i in self.ifaces.values()}
        self.local_ips = {i.ip for i in self.ifaces.values()}
        self.table = BinaryTrie() if lpm == "trie" else LinearLPM()
        for r in cfg["routes"]:
            net, plen = parse_prefix(r["prefix"])
            self.table.insert(net, plen, r["iface"])
        if fill:
            self.fill_table(fill)
        self.pcap = PcapWriter(pcap_path) if pcap_path else None
        self.stats = {"rx": 0, "forwarded": 0, "bad_checksum": 0, "malformed": 0,
                      "ttl_expired": 0, "no_route": 0, "local": 0}

    def fill_table(self, n):
        """E3: add n random filler prefixes (fixed seed). Prefixes inside 10/8,
        172/8 and 192/8 are skipped so they can never shadow the real routes."""
        import random
        rng = random.Random(12345)
        iface_names = list(self.ifaces)
        seen = set()
        while len(seen) < n:
            plen = rng.randint(8, 30)
            net = (rng.getrandbits(32) >> (32 - plen)) << (32 - plen)
            if (net >> 24) in (10, 172, 192) or (net, plen) in seen:
                continue
            seen.add((net, plen))
            self.table.insert(net, plen, iface_names[len(seen) % len(iface_names)])

    def log(self, msg):
        if self.verbose:
            print(f"[{self.name}] {msg}", flush=True)

    # ---- sending ----
    def send(self, pkt, iface):
        iface.sock.sendto(pkt, iface.peer)
        if self.pcap:
            self.pcap.write(pkt)

    def send_routed(self, pkt, dst_int):
        out = self.table.lookup(dst_int)
        if out is None:
            self.log("no route for generated packet, dropped")
            return
        self.send(pkt, self.ifaces[out])

    def icmp_error(self, orig, ip, in_iface, icmp_type, code):
        # never answer an ICMP error with an ICMP error
        if ip["proto"] == PROTO_ICMP and ip["payload"][:1] and ip["payload"][0] in (
                ICMP_DEST_UNREACH, ICMP_TIME_EXCEEDED):
            return
        body = orig[:ip["ihl"]] + ip["payload"][:8]
        icmp = build_icmp(icmp_type, code, b"\x00\x00\x00\x00", body)
        pkt = build_ipv4(in_iface.ip, ip["src"], PROTO_ICMP, icmp, ttl=64)
        self.send_routed(pkt, ip["src_int"])

    # ---- receiving ----
    def handle(self, data, in_iface):
        self.stats["rx"] += 1
        try:
            ip = parse_ipv4(data)
        except ValueError:
            self.stats["malformed"] += 1
            self.log("malformed packet dropped")
            return
        if not ip["csum_ok"]:
            self.stats["bad_checksum"] += 1
            self.log(f"bad checksum from {ip['src']} -> dropped")
            return
        if ip["dst"] in self.local_ips:
            return self.local(ip, in_iface)
        if ip["ttl"] <= 1:
            self.stats["ttl_expired"] += 1
            self.log(f"TTL expired for {ip['src']}->{ip['dst']}, sending Time Exceeded")
            return self.icmp_error(data, ip, in_iface, ICMP_TIME_EXCEEDED, 0)
        out = self.table.lookup(ip["dst_int"])
        if out is None:
            self.stats["no_route"] += 1
            self.log(f"no route to {ip['dst']}, sending Destination Unreachable")
            return self.icmp_error(data, ip, in_iface, ICMP_DEST_UNREACH, 0)
        self.send(decrement_ttl(data, ip["ihl"]), self.ifaces[out])
        self.stats["forwarded"] += 1
        self.log(f"{ip['src']}->{ip['dst']} ttl {ip['ttl']}->{ip['ttl']-1} via {out}")

    def local(self, ip, in_iface):
        """Packet addressed to one of this router's own IPs: answer ping."""
        self.stats["local"] += 1
        if ip["proto"] != PROTO_ICMP:
            return
        icmp = parse_icmp(ip["payload"])
        if icmp and icmp[0] == ICMP_ECHO_REQUEST and icmp[2]:
            reply = build_icmp(ICMP_ECHO_REPLY, 0, icmp[3][:4], icmp[3][4:])
            pkt = build_ipv4(ip["dst"], ip["src"], PROTO_ICMP, reply, ttl=64)
            self.send_routed(pkt, ip["src_int"])

    def run(self):
        self.log("running: " + ", ".join(f"{i.name}={i.ip}" for i in self.ifaces.values()))
        try:
            while True:
                ready, _, _ = select.select(list(self.by_sock), [], [], 1.0)
                for s in ready:
                    data, _ = s.recvfrom(65535)
                    self.handle(data, self.by_sock[s])
        except KeyboardInterrupt:
            pass
        finally:
            print(f"[{self.name}] stats: {self.stats}", flush=True)
            if self.pcap:
                self.pcap.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--lpm", choices=["trie", "linear"], default="trie")
    ap.add_argument("--pcap")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--fill", type=int, default=0,
                    help="add N random filler prefixes (E3 table-size test)")
    a = ap.parse_args()
    # Background jobs started from a shell script inherit "ignore SIGINT"; restore
    # it (and handle SIGTERM) so stop prints the stats and closes the pcap cleanly.
    import signal
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with open(a.config) as f:
        cfg = json.load(f)
    Router(cfg, a.lpm, a.pcap, a.verbose, a.fill).run()


if __name__ == "__main__":
    main()
