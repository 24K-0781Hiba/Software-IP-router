#!/usr/bin/env bash
# Start / stop the 5 routers (each inside its own namespace) and the H2 echo server.
#
#   sudo ./ns_run.sh start [trie|linear] [fill_N]      (add VERBOSE=1 in front for per-packet logs:
#                                                        sudo VERBOSE=1 ./ns_run.sh start trie 0)
#   sudo ./ns_run.sh stop                    (prints per-router stats into logs/R*.log)
#   sudo ./ns_run.sh host H1 ping 192.168.2.10 -c 4 -t 3     # run any host.py command inside h1
#   sudo ./ns_run.sh host H1 traceroute 192.168.2.10 -w 3
#
# Needs: configs made with   python3 gen_configs.py --underlay
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
mkdir -p pcaps logs
PIDFILE=.ns_pids

stop() {
  if [ -f $PIDFILE ]; then
    # SIGINT so each process prints its stats and closes its pcap cleanly
    while read -r pid; do kill -INT "$pid" 2>/dev/null || true; done < $PIDFILE
    sleep 1.5
    while read -r pid; do kill -9 "$pid" 2>/dev/null || true; done < $PIDFILE
    rm -f $PIDFILE
  fi
}

start() {
  local lpm=${1:-trie} fill=${2:-0}
  stop
  : > $PIDFILE
  for i in 1 2 3 4 5; do
    ip netns exec "r$i" $PY router.py "configs/R$i.json" --lpm "$lpm" --fill "$fill" \
        --pcap "pcaps/R$i.pcap" ${VERBOSE:+-v} > "logs/R$i.log" 2>&1 &
    echo $! >> $PIDFILE
  done
  ip netns exec h2 $PY host.py H2 serve > logs/H2.log 2>&1 &
  echo $! >> $PIDFILE
  # wait until a ping gets through (big tables take a while to build)
  for t in $(seq 1 90); do
    if ip netns exec h1 $PY host.py H1 ping 192.168.2.10 -c 1 -t 1 2>/dev/null | grep -q "1 received"; then
      echo "chain ready (lpm=$lpm fill=$fill)"; return 0
    fi
    sleep 1
  done
  echo "WARNING: chain did not answer a ping in 90 s (check logs/R*.log)"; return 1
}

host() {   # host H1 ping ...
  local name=$1; shift
  local ns; ns=$(echo "$name" | tr 'A-Z' 'a-z')
  ip netns exec "$ns" $PY host.py "$name" "$@"
}

[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
case "${1:-}" in
  start) start "${2:-trie}" "${3:-0}" ;;
  stop) stop ;;
  host) shift; host "$@" ;;
  *) sed -n '2,9p' "$0"; exit 1 ;;
esac
