"""Start R1..R5 (+ H2 echo server) on this machine. Ctrl-C stops everything.

  python run_chain.py [--lpm trie|linear] [-v]
"""
import argparse
import os
import subprocess
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--lpm", default="trie")
ap.add_argument("-v", action="store_true")
a = ap.parse_args()
os.makedirs("pcaps", exist_ok=True)
procs = []
for i in range(1, 6):
    cmd = [sys.executable, "router.py", f"configs/R{i}.json", "--lpm", a.lpm,
           "--pcap", f"pcaps/R{i}.pcap"] + (["-v"] if a.v else [])
    procs.append(subprocess.Popen(cmd))
procs.append(subprocess.Popen([sys.executable, "host.py", "H2", "serve"]))
print("chain running. In other terminals: python host.py H1 ping 192.168.2.10", flush=True)
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    pass
for p in procs:
    p.send_signal(2)
for p in procs:
    p.wait()
