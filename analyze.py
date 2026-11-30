"""Summarise results/ into tables (mean ± sd over runs) and, if matplotlib exists, graphs.

  python3 analyze.py            # prints tables, writes results_summary.csv, plots/*.png
"""
import glob
import os
import re
import statistics as st
from collections import defaultdict

EXPECTED = ["192.168.1.1", "10.0.12.2", "10.0.23.2", "10.0.34.2", "10.0.45.2", "192.168.2.10"]


def ms(vals):
    if not vals:
        return (float("nan"), float("nan"))
    return (st.mean(vals), st.stdev(vals) if len(vals) > 1 else 0.0)


def fmt(t, unit=""):
    return f"{t[0]:.2f} ± {t[1]:.2f}{unit}"


def read(path):
    with open(path, errors="replace") as f:
        return f.read()


def parse_ping(txt):
    m = re.search(r"(\d+) sent, (\d+) received", txt)
    sent, rec = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    r = re.search(r"rtt min/avg/max = [\d.]+/([\d.]+)/", txt)
    return (100 * rec / sent if sent else 0.0), (float(r.group(1)) if r else None)


def parse_trace(txt):
    """-> (completed, accuracy%, per-hop latency list in ms)"""
    hops = {}
    for line in txt.splitlines():
        m = re.match(r"\s*(\d+)\s+(.*)", line)
        if not m or line.startswith("traceroute"):
            continue
        n = int(m.group(1))
        ips = re.findall(r"\b\d+\.\d+\.\d+\.\d+\b", m.group(2))
        rtts = [float(x) for x in re.findall(r"([\d.]+) ms", m.group(2))]
        hops[n] = (ips[0] if ips else None, rtts)
    completed = bool(hops) and any(ip == EXPECTED[-1] for ip, _ in hops.values())
    seen = [(n, ip) for n, (ip, _) in hops.items() if ip]
    acc = 100 * sum(1 for n, ip in seen if n <= 6 and EXPECTED[n - 1] == ip) / len(seen) if seen else 0.0
    # per-hop latency = difference between mean RTTs of consecutive hops
    means = {n: st.mean(r) for n, (_, r) in hops.items() if r}
    per_hop, prev = [], 0.0
    for n in sorted(means):
        per_hop.append(means[n] - prev)
        prev = means[n]
    return completed, acc, per_hop


def parse_pps(txt):
    m = re.search(r"received (\d+) packets.*= (\d+) pps", txt) or re.search(r"rate = (\d+) pps", txt)
    if not m:
        return None
    return float(m.group(m.lastindex))


def group(pattern):
    """results/e1_20_run1_ping.txt -> {'20': [path, path, path]}"""
    g = defaultdict(list)
    for p in sorted(glob.glob(pattern)):
        key = re.sub(r"_run\d+_.*", "", os.path.basename(p))
        g[key].append(p)
    return g


def main():
    if not os.path.isdir("results"):
        print("no results/ folder yet - run run_experiments.sh first")
        return
    rows = [("experiment", "condition", "metric", "mean", "sd", "runs")]

    def add(exp, cond, metric, vals):
        m, s = ms(vals)
        rows.append((exp, cond, metric, f"{m:.3f}", f"{s:.3f}", len(vals)))
        return m, s

    series = defaultdict(dict)   # for plots

    print("\nE1: link delay (per link)")
    print(f"{'delay':>8} {'RTT ms':>20} {'expected ~12xd':>15} {'per-hop ms':>18} {'trace acc %':>12}")
    for key, paths in group("results/e1_*_ping.txt").items():
        d = int(key.split("_")[1])
        rtts = [parse_ping(read(p))[1] for p in paths]
        rtts = [x for x in rtts if x is not None]
        traces = [parse_trace(read(p.replace("_ping", "_trace"))) for p in paths
                  if os.path.exists(p.replace("_ping", "_trace"))]
        hop = [x for t in traces for x in t[2][1:]]   # skip hop 1 (host->R1 includes setup noise)
        acc = [t[1] for t in traces]
        r = add("E1", f"{d}ms", "rtt_ms", rtts)
        h = add("E1", f"{d}ms", "per_hop_latency_ms", hop)
        a = add("E1", f"{d}ms", "traceroute_accuracy_pct", acc)
        series["e1_rtt"][d] = r
        print(f"{d:>6}ms {fmt(r):>20} {12*d:>15} {fmt(h):>18} {a[0]:>12.1f}")

    print("\nE2: link loss (per link)")
    print(f"{'loss':>6} {'ping success %':>20} {'traceroute done %':>20} {'fwd rate pps':>18}")
    losses = sorted({int(k.split("_")[1]) for k in group("results/e2_*_ping.txt")})
    for p in losses:
        pings = [parse_ping(read(f))[0] for f in sorted(glob.glob(f"results/e2_{p}_run*_ping.txt"))]
        done = [100.0 * parse_trace(read(f))[0] for f in sorted(glob.glob(f"results/e2_{p}_run*_trace.txt"))]
        pps = [x for x in (parse_pps(read(f)) for f in sorted(glob.glob(f"results/e2_{p}_run*_pps.txt"))) if x is not None]
        a = add("E2", f"{p}%", "ping_success_pct", pings)
        b = add("E2", f"{p}%", "traceroute_completion_pct", done)
        c = add("E2", f"{p}%", "forwarding_rate_pps", pps)
        series["e2_ping"][p] = a
        series["e2_pps"][p] = c
        print(f"{p:>5}% {fmt(a):>20} {fmt(b):>20} {fmt(c):>18}")

    print("\nE3: table size (forwarding rate, pps)")
    print(f"{'prefixes':>9} {'trie pps':>20} {'linear pps':>20}")
    sizes = sorted({int(k.split("_")[2]) for k in group("results/e3_*_pps.txt")})
    for n in sizes:
        out = {}
        for lpm in ("trie", "linear"):
            vals = [x for x in (parse_pps(read(f)) for f in sorted(glob.glob(f"results/e3_{lpm}_{n}_run*_pps.txt"))) if x is not None]
            out[lpm] = add("E3", f"{n}", f"{lpm}_forwarding_rate_pps", vals)
            series[f"e3_{lpm}"][n] = out[lpm]
        print(f"{n:>9} {fmt(out['trie']):>20} {fmt(out['linear']):>20}")

    with open("results_summary.csv", "w") as f:
        f.write("\n".join(",".join(map(str, r)) for r in rows) + "\n")
    print("\nwrote results_summary.csv")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed - skipping graphs (pip install matplotlib)")
        return
    os.makedirs("plots", exist_ok=True)

    def plot(name, data, xlabel, ylabel, title, logx=False, logy=False, extra=None):
        fig, ax = plt.subplots(figsize=(5.5, 3.6))
        if isinstance(data, dict) and data and isinstance(next(iter(data.values())), dict):
            for label, d in data.items():
                xs = sorted(d)
                ax.errorbar(xs, [d[x][0] for x in xs], yerr=[d[x][1] for x in xs], marker="o", capsize=3, label=label)
            ax.legend()
        else:
            xs = sorted(data)
            ax.errorbar(xs, [data[x][0] for x in xs], yerr=[data[x][1] for x in xs], marker="o", capsize=3, label="measured")
            if extra:
                ax.plot(xs, [extra(x) for x in xs], "--", label="expected")
                ax.legend()
        ax.set_xlabel(xlabel); ax.set_ylabel(ylabel); ax.set_title(title); ax.grid(alpha=.3)
        if logx: ax.set_xscale("log")
        if logy: ax.set_yscale("log")
        fig.tight_layout(); fig.savefig(f"plots/{name}.png", dpi=200); plt.close(fig)

    if series["e1_rtt"]:
        plot("e1_rtt", series["e1_rtt"], "delay per link (ms)", "end-to-end RTT (ms)", "E1: RTT vs link delay", extra=lambda d: 12 * d)
    if series["e2_ping"]:
        plot("e2_ping_success", series["e2_ping"], "loss per link (%)", "ping success (%)", "E2: ping success vs loss")
    if series["e2_pps"]:
        plot("e2_pps", series["e2_pps"], "loss per link (%)", "forwarding rate (pps)", "E2: forwarding rate vs loss")
    if series["e3_trie"]:
        plot("e3_pps", {"trie": series["e3_trie"], "linear": series["e3_linear"]},
             "routing-table size (prefixes)", "forwarding rate (pps)", "E3: trie vs linear", logx=True, logy=True)
    if os.path.exists("results_lookup.csv"):
        import csv
        rows_ = list(csv.DictReader(open("results_lookup.csv")))
        d = {"trie": {int(r["prefixes"]): (float(r["trie_us_mean"]), float(r["trie_us_sd"])) for r in rows_},
             "linear": {int(r["prefixes"]): (float(r["linear_us_mean"]), float(r["linear_us_sd"])) for r in rows_}}
        plot("e3_lookup_time", d, "routing-table size (prefixes)", "lookup time (µs)", "E3: lookup time", logx=True, logy=True)
    print("graphs written to plots/")


if __name__ == "__main__":
    main()
