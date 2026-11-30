#!/usr/bin/env bash
# Runs E1, E2, E3 (3 conditions x 3 runs each) and saves raw output in results/.
#
#   sudo ./run_experiments.sh            # all of it
#   sudo ./run_experiments.sh e1         # or just e1 / e2 / e3
#
# Prereq:  python3 gen_configs.py --underlay   and   sudo ./ns_setup.sh up
# Then:    python3 analyze.py              # tables (+ graphs if matplotlib is installed)
set -uo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
DST=192.168.2.10
RUNS=3
PING_COUNT=20
mkdir -p results

E1_DELAYS="20 100 200"          # ms per link
E2_LOSSES="0 2 5"               # % per link
E3_SIZES="10 1000 100000"       # routing-table prefixes
PPS_SECONDS=5                   # length of each forwarding-rate run

ns()  { ./ns_setup.sh "$@"; }
run() { ./ns_run.sh "$@"; }

pps_run() {  # pps_run <outfile> [rate]
  local out=$1 rate=${2:-0}
  ip netns exec h2 $PY pktgen.py sink H2 --idle 3 > "$out" 2>&1 &
  local sp=$!
  sleep 1
  ip netns exec h1 $PY pktgen.py send H1 $DST --duration $PPS_SECONDS --rate "$rate" >> "$out" 2>&1
  wait $sp
}

e1() {
  echo "=== E1: link delay ==="
  # H2's 'serve' process must be the one answering, so start the chain once (trie, 10 routes)
  run start trie 0 || true
  for d in $E1_DELAYS; do
    ns netem "$d" 0
    # RTT is about 12 x d (6 links, both directions): 200 ms -> ~2.4 s, so use generous timeouts
    for r in $(seq 1 $RUNS); do
      echo "-- delay=${d}ms run $r"
      run host H1 ping $DST -c $PING_COUNT -t 6 > "results/e1_${d}_run${r}_ping.txt"
      run host H1 traceroute $DST -w 6      > "results/e1_${d}_run${r}_trace.txt"
    done
  done
  ns clear
}

e2() {
  echo "=== E2: link loss ==="
  run start trie 0 || true
  for p in $E2_LOSSES; do
    ns netem 0 "$p"
    for r in $(seq 1 $RUNS); do
      echo "-- loss=${p}% run $r"
      run host H1 ping $DST -c 30 -t 1      > "results/e2_${p}_run${r}_ping.txt"
      run host H1 traceroute $DST -w 1      > "results/e2_${p}_run${r}_trace.txt"
    done
  done
  # forwarding rate under loss: stop H2 'serve' (it owns H2's port) is NOT needed
  # because the sink uses the same port, so restart the chain without it.
  run stop
  for p in $E2_LOSSES; do
    ns netem 0 "$p"
    for r in $(seq 1 $RUNS); do
      echo "-- pps loss=${p}% run $r"
      start_routers_only trie 0
      pps_run "results/e2_${p}_run${r}_pps.txt" 2000
      run stop
    done
  done
  ns clear
}

start_routers_only() {  # routers without the H2 echo server, so the sink can bind H2's port
  local lpm=$1 fill=$2
  mkdir -p pcaps logs
  : > .ns_pids
  for i in 1 2 3 4 5; do
    ip netns exec "r$i" $PY router.py "configs/R$i.json" --lpm "$lpm" --fill "$fill" \
        --pcap "pcaps/R$i.pcap" > "logs/R$i.log" 2>&1 &
    echo $! >> .ns_pids
  done
  # tables of 100k prefixes take several seconds to build
  if [ "$fill" -ge 100000 ]; then sleep 25; elif [ "$fill" -ge 1000 ]; then sleep 4; else sleep 2; fi
}

e3() {
  echo "=== E3: table size, trie vs linear ==="
  ns clear
  for lpm in trie linear; do
    for n in $E3_SIZES; do
      for r in $(seq 1 $RUNS); do
        echo "-- lpm=$lpm prefixes=$n run $r"
        start_routers_only "$lpm" "$n"
        # unlimited offered load -> measures the router's maximum forwarding rate
        pps_run "results/e3_${lpm}_${n}_run${r}_pps.txt" 0
        run stop
      done
    done
  done
  echo "(lookup time in microseconds comes from: python3 benchmark.py --runs 3)"
}

[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
case "${1:-all}" in
  e1) e1 ;;
  e2) e2 ;;
  e3) e3 ;;
  all) e1; e2; e3 ;;
  *) echo "usage: sudo $0 [e1|e2|e3|all]"; exit 1 ;;
esac
run stop
echo "done. now run: python3 analyze.py"
