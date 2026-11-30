"""E3: lookup time, binary trie vs linear search, for 10 / 1,000 / 100,000 prefixes.

  python benchmark.py [--runs 3]   -> prints a table and writes results_lookup.csv
"""
import argparse
import random
import statistics
import time

from lpm import BinaryTrie, LinearLPM

SIZES = [10, 1000, 100000]


def make_prefixes(n, rng):
    seen, out = set(), []
    while len(out) < n:
        plen = rng.randint(8, 30)
        net = (rng.getrandbits(32) >> (32 - plen)) << (32 - plen)
        if (net, plen) not in seen:
            seen.add((net, plen))
            out.append((net, plen, f"if{len(out) % 4}"))
    return out


def time_lookups(table, addrs):
    t0 = time.perf_counter()
    for x in addrs:
        table.lookup(x)
    return (time.perf_counter() - t0) / len(addrs) * 1e6  # microseconds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    rows = []
    print(f"{'prefixes':>9} {'trie us (mean±sd)':>22} {'linear us (mean±sd)':>24} {'speedup':>9}")
    for n in SIZES:
        res = {"trie": [], "linear": []}
        for run in range(a.runs):
            rng = random.Random(run)
            prefixes = make_prefixes(n, rng)
            trie, lin = BinaryTrie(), LinearLPM()
            for net, plen, v in prefixes:
                trie.insert(net, plen, v)
                lin.insert(net, plen, v)
            addrs = [rng.getrandbits(32) for _ in range(2000)]
            # correctness: both structures must agree
            assert all(trie.lookup(x) == lin.lookup(x) for x in addrs[:100])
            res["trie"].append(time_lookups(trie, addrs))
            res["linear"].append(time_lookups(lin, addrs[:max(20, min(2000, 2_000_000 // n))]))
        m = {k: (statistics.mean(v), statistics.pstdev(v)) for k, v in res.items()}
        print(f"{n:>9} {m['trie'][0]:>14.2f} ±{m['trie'][1]:<6.2f} "
              f"{m['linear'][0]:>16.2f} ±{m['linear'][1]:<6.2f} {m['linear'][0]/m['trie'][0]:>8.1f}x")
        rows.append((n, *m["trie"], *m["linear"]))
    with open("results_lookup.csv", "w") as f:
        f.write("prefixes,trie_us_mean,trie_us_sd,linear_us_mean,linear_us_sd\n")
        for r in rows:
            f.write(",".join(str(x) for x in r) + "\n")
    print("wrote results_lookup.csv")


if __name__ == "__main__":
    main()
