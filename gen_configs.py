"""Generate configs/R1..R5.json and H1/H2.json for the 5-router chain (addressing plan, section 7).

  python gen_configs.py                # everything on 127.0.0.1 (single machine)
  python gen_configs.py --underlay     # namespace mode: uses the 172.16.k.0/30 veth addresses
"""
import argparse
import json
import os

SUBNETS = ["192.168.1.0/24", "10.0.12.0/30", "10.0.23.0/30", "10.0.34.0/30",
           "10.0.45.0/30", "192.168.2.0/24"]
WEST_IP = {1: "192.168.1.1", 2: "10.0.12.2", 3: "10.0.23.2", 4: "10.0.34.2", 5: "10.0.45.2"}
EAST_IP = {1: "10.0.12.1", 2: "10.0.23.1", 3: "10.0.34.1", 4: "10.0.45.1", 5: "192.168.2.1"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--underlay", action="store_true")
    ap.add_argument("--out", default="configs")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    # underlay link k (k=0..5) joins node k and node k+1 in H1,R1..R5,H2 ; 172.16.(k+1).0/30
    def under(k, side):  # side 0 = left node (.1), side 1 = right node (.2)
        return f"172.16.{k+1}.{1 + side}" if a.underlay else "127.0.0.1"

    for i in range(1, 6):
        west_peer = 5100 if i == 1 else 5000 + 100 * (i - 1) + 2
        east_peer = 5600 if i == 5 else 5000 + 100 * (i + 1) + 1
        cfg = {
            "name": f"R{i}",
            "interfaces": [
                {"name": "west", "ip": WEST_IP[i], "listen": 5000 + 100 * i + 1,
                 "peer": west_peer, "bind_ip": under(i - 1, 1), "peer_ip": under(i - 1, 0)},
                {"name": "east", "ip": EAST_IP[i], "listen": 5000 + 100 * i + 2,
                 "peer": east_peer, "bind_ip": under(i, 0), "peer_ip": under(i, 1)},
            ],
            # R_i sits between subnet i-1 (west) and subnet i (east)
            "routes": [{"prefix": s, "iface": "west" if n <= i - 1 else "east"}
                       for n, s in enumerate(SUBNETS)],
        }
        json.dump(cfg, open(f"{a.out}/R{i}.json", "w"), indent=2)

    hosts = {
        "H1": {"name": "H1", "ip": "192.168.1.10", "listen": 5100, "peer": 5101,
               "bind_ip": under(0, 0), "peer_ip": under(0, 1)},
        "H2": {"name": "H2", "ip": "192.168.2.10", "listen": 5600, "peer": 5502,
               "bind_ip": under(5, 1), "peer_ip": under(5, 0)},
    }
    for n, h in hosts.items():
        json.dump(h, open(f"{a.out}/{n}.json", "w"), indent=2)
    print(f"wrote configs to {a.out}/ ({'underlay' if a.underlay else 'localhost'} mode)")


if __name__ == "__main__":
    main()
