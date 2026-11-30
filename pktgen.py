"""Load generator + sink for forwarding-rate (pps) measurements.

  python3 pktgen.py sink H2 [--idle 3]                       # run at H2, prints received pps
  python3 pktgen.py send H1 192.168.2.10 --duration 5        # unlimited rate (max load)
  python3 pktgen.py send H1 192.168.2.10 --duration 5 --rate 2000   # paced

Packets are ICMP echo requests with valid checksums, so routers treat them like
normal traffic. The sink counts packets that arrive intact at H2's socket.
"""
import argparse
import json
import socket
import time

from ipv4 import PROTO_ICMP, build_echo, build_ipv4, parse_ipv4


def load(name):
    with open(f"configs/{name}.json") as f:
        return json.load(f)


def send(a):
    cfg = load(a.name)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((cfg.get("bind_ip", "127.0.0.1"), cfg["listen"]))
    peer = (cfg.get("peer_ip", "127.0.0.1"), cfg["peer"])
    payload = b"x" * 32
    t0 = time.perf_counter()
    end = t0 + a.duration
    sent = 0
    while True:
        now = time.perf_counter()
        if now >= end:
            break
        if a.rate:
            # paced: only send if we are behind schedule
            if sent >= (now - t0) * a.rate:
                time.sleep(0.0002)
                continue
        pkt = build_ipv4(cfg["ip"], a.dst, PROTO_ICMP,
                         build_echo(1, sent & 0xFFFF, payload), ident=sent & 0xFFFF)
        try:
            s.sendto(pkt, peer)
        except OSError:
            pass
        sent += 1
    el = time.perf_counter() - t0
    print(f"sent {sent} packets in {el:.2f} s = {sent / el:.0f} pps offered")


def sink(a):
    cfg = load(a.name)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
    s.bind((cfg.get("bind_ip", "127.0.0.1"), cfg["listen"]))
    print("sink ready", flush=True)
    s.settimeout(a.wait)          # wait for the first packet
    n, first, last = 0, None, None
    try:
        while True:
            data, _ = s.recvfrom(65535)
            t = time.perf_counter()
            try:
                if not parse_ipv4(data)["csum_ok"]:
                    continue
            except ValueError:
                continue
            if first is None:
                first = t
                s.settimeout(a.idle)  # stop after this long with no packets
            last = t
            n += 1
    except socket.timeout:
        pass
    if n < 2:
        print(f"received {n} packets, rate = 0 pps")
    else:
        d = last - first
        print(f"received {n} packets in {d:.2f} s = {n / d:.0f} pps")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("send"); p.add_argument("name"); p.add_argument("dst")
    p.add_argument("--duration", type=float, default=5)
    p.add_argument("--rate", type=int, default=0, help="packets/s, 0 = as fast as possible")
    q = sub.add_parser("sink"); q.add_argument("name")
    q.add_argument("--idle", type=float, default=3)
    q.add_argument("--wait", type=float, default=60)
    a = ap.parse_args()
    send(a) if a.cmd == "send" else sink(a)
