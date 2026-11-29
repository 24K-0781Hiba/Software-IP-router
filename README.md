# Software IP Router: LPM, TTL/ICMP and Traceroute over a UDP Overlay

Computer Networks project. Group: Hiba Faiq (24K-0781), Ruba Jamshed (24K-0950).

A user-space software router written in Python 3 (standard library only). Five router
processes form a chain, H1 - R1 - R2 - R3 - R4 - R5 - H2. Each router performs longest-prefix-match
forwarding, TTL handling, ICMP errors and IPv4 checksum validation, and writes the forwarded packets
to a pcap file. Links are UDP datagrams that each carry one raw IPv4 packet; delay and loss are applied with `tc netem`.

Documentation:

- [ARCHITECTURE.md](ARCHITECTURE.md): topology, subnets, IPs, ports, devices, communication flows
- [AI_DISCLOSURE.md](AI_DISCLOSURE.md): how AI was used in this project
- Technical report and proposal: see the PDFs in the repository root

## Repository layout

| Path | Contents |
|---|---|
| `ipv4.py`, `lpm.py`, `router.py`, `pcap.py` | router core: packets, LPM (trie and linear), router process, pcap writer |
| `host.py`, `pktgen.py` | ping, traceroute, echo server, bad-checksum injector, load generator and sink |
| `gen_configs.py`, `run_chain.py` | config generator, single-machine launcher |
| `ns_setup.sh`, `ns_run.sh`, `run_experiments.sh` | Linux namespaces, netem, experiment runner |
| `benchmark.py`, `analyze.py` | lookup-time benchmark, tables and graphs |
| `configs/` | one JSON config per router and host |
| `results/` | raw output of all experiment runs |
| `plots/`, `results_summary.csv`, `results_lookup.csv` | processed results and graphs |
| `pcaps/` | packet captures (`.pcapng`) |
| `screenshots/` | annotated Wireshark and terminal screenshots |
| `logs/` | router logs from the capture run |

## Requirements

| Need | For | Install |
|---|---|---|
| Python 3.8 or newer | everything | python.org (Windows) or preinstalled on Ubuntu |
| Wireshark | viewing captures | wireshark.org, or `sudo apt install wireshark` |
| Ubuntu (VM is fine) with `iproute2` | Part 2 only: namespaces and `tc netem` | `sudo apt install iproute2` |
| `sch_netem` kernel module | delay and loss | `sudo modprobe sch_netem`, or `sudo apt install linux-modules-extra-$(uname -r)` |
| matplotlib (optional) | graphs | `pip install matplotlib` or `sudo apt install python3-matplotlib` |

No third-party Python packages are needed to run the router, the tools or the experiments.

## Part 1: run on one machine (Windows, macOS or Linux)

Everything runs on `127.0.0.1`. On Windows use `python`; on Linux and macOS use `python3`.

```
python gen_configs.py
python run_chain.py -v                              # terminal 1: R1-R5 and the H2 echo server
python host.py H1 ping 192.168.2.10 -c 4            # terminal 2
python host.py H1 traceroute 192.168.2.10
python host.py H1 ping 8.8.8.8 -c 1                 # Destination Unreachable
python host.py H1 badcsum 192.168.2.10              # router drops it
python benchmark.py --runs 3                        # E3 lookup time, writes results_lookup.csv
```

Stop `run_chain.py` with Ctrl+C. Each router prints its counters (`forwarded`, `bad_checksum`,
`ttl_expired`, `no_route`) and closes `pcaps/R<i>.pcap`. Use `--lpm linear` for the baseline lookup.
Packet captures use Raw IP link type; open them in Wireshark.

## Part 2: Ubuntu with namespaces and tc netem

Each node runs in its own network namespace, joined by veth links (`172.16.k.0/30`). All commands need `sudo`.

```
python3 gen_configs.py --underlay          # configs that use the veth addresses
sudo ./ns_setup.sh up                      # 7 namespaces, 6 veth links
sudo ./ns_run.sh start trie 0              # start R1-R5 and H2 (waits until a ping works)
sudo ./ns_run.sh host H1 ping 192.168.2.10 -c 4
sudo ./ns_run.sh host H1 traceroute 192.168.2.10
sudo ./ns_setup.sh netem 100 0             # 100 ms delay on every link
sudo ./ns_run.sh host H1 ping 192.168.2.10 -c 4 -t 6
sudo ./ns_setup.sh netem 0 5               # 5% loss on every link
sudo ./ns_setup.sh clear
sudo ./ns_run.sh stop
sudo ./ns_setup.sh down                    # delete the namespaces
```

If `chmod` is needed: `chmod +x *.sh`. Namespaces disappear when the machine reboots, so run
`sudo ./ns_setup.sh up` again afterwards.

## Reproducing the experiments

```
python3 gen_configs.py --underlay
sudo ./ns_setup.sh up
sudo ./run_experiments.sh                  # all of E1, E2, E3; or: e1 / e2 / e3
python3 benchmark.py --runs 3
python3 analyze.py
```

| Experiment | Conditions (3 each) | Runs per condition | Metrics |
|---|---|---|---|
| E1: link delay | 20 ms, 100 ms, 200 ms per link | 3 | end-to-end RTT, per-hop latency, traceroute accuracy |
| E2: link loss | 0%, 2%, 5% per link | 3 | ping success rate, traceroute completion, forwarding rate (pps) |
| E3: table size | 10, 1,000, 100,000 prefixes; trie versus linear | 3 | lookup time (µs), forwarding rate (pps) |

The run takes about 30 to 40 minutes. Raw output goes to `results/`. `analyze.py` writes
`results_summary.csv` (mean and standard deviation over the runs) and graphs to `plots/`.
`analyze.py` can also run on any machine, including Windows, when `analyze.py`, `results/` and
`results_lookup.csv` are in the same folder.

Expected shape of the results:

- RTT is about 12 × the per-link delay (6 links, each crossed twice).
- Ping success is about (1 - p)^12 for per-link loss p.
- The trie's lookup time grows slowly with table size; linear search grows roughly linearly.

## Packet capture and validation

Clean capture (small, with ping, traceroute and error traffic):

```
sudo ./ns_setup.sh clear
sudo ./ns_run.sh start trie 0
sudo ./ns_run.sh host H1 ping 192.168.2.10 -c 4
sudo ./ns_run.sh host H1 traceroute 192.168.2.10
sudo ./ns_run.sh host H1 ping 8.8.8.8 -c 1
sudo ./ns_run.sh host H1 badcsum 192.168.2.10
sudo ./ns_run.sh stop
```

Open `pcaps/R1.pcap` in Wireshark and enable *IPv4 > Protocol Preferences > Validate the IPv4
checksum if possible*. Useful display filters: `icmp.type==8 || icmp.type==0` (ping),
`icmp.type==11` (TTL expired), `icmp.type==3` (unreachable), `ip.checksum.status == "Bad"` (should
match nothing). The corrupted packet is dropped before forwarding, so it appears only in
`logs/R1.log` (`bad checksum ... dropped`) and as `bad_checksum` in the final stats line. The `.pcap` files can be
converted with `editcap -F pcapng R1.pcap R1.pcapng`.

## Correctness checks

| Check | How it is shown |
|---|---|
| TTL expiry at the correct hop | traceroute lists the 5 routers and H2 in order; Time Exceeded packets in the pcap |
| Destination Unreachable for an unknown prefix | `ping 8.8.8.8`; `icmp.type==3` in the pcap |
| Rejection of a bad checksum | `badcsum` command; router log and stats |
| Checksum validity | Wireshark IPv4 checksum validation; `ip.checksum.status == "Bad"` matches nothing |

## Troubleshooting

- `chain did not answer a ping in 90 s`: the namespaces may be gone (rebooted VM). Run `sudo ./ns_setup.sh up`, then start again. Also check `logs/R1.log` for `Address already in use` (run `sudo pkill -f router.py`).
- Windows asks about the firewall for Python: allow it; traffic stays on localhost.
- `tc: Specified qdisc not found`: the `sch_netem` module is missing; see Requirements.
- `Waiting for cache lock` during `apt install`: Ubuntu's updater is running; wait a few minutes, or let it finish.
- With 100,000 prefixes, each trie router uses about 90 MB of RAM. The linear baseline at 100,000 prefixes is slow (tens of packets per second), which is expected.

## Limitations

- Each router is a single Python process; absolute packet rates are far below real routers. The relative comparisons (trie versus linear, behaviour under delay and loss) are the point.
- Forwarding-rate tests flood the first router with a Python sender, so the numbers also depend on the host's CPU count.
- IPv4 only, no fragmentation, no ARP, and static routes only.
