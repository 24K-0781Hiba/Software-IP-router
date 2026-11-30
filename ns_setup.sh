#!/usr/bin/env bash
# Build / tear down / impair the namespace topology.   Run with sudo, on Linux.
#
#   sudo ./ns_setup.sh up                   create 7 namespaces + 6 veth links (172.16.k.0/30)
#   sudo ./ns_setup.sh netem <ms> <loss%>   delay and loss on EVERY link, each direction
#   sudo ./ns_setup.sh clear                remove all netem impairment
#   sudo ./ns_setup.sh show                 print the qdisc on every link end
#   sudo ./ns_setup.sh down                 delete everything
#
# Nodes (index 0..6):  h1 r1 r2 r3 r4 r5 h2
# Link k (k=0..5) joins node k and node k+1 with 172.16.(k+1).1/30 (left) and .2/30 (right).
# Left end of link k is interface v<k>l inside node k; right end is v<k>r inside node k+1.
set -euo pipefail
NS=(h1 r1 r2 r3 r4 r5 h2)

up() {
  down 2>/dev/null || true
  for n in "${NS[@]}"; do
    ip netns add "$n"
    ip -n "$n" link set lo up
  done
  for k in 0 1 2 3 4 5; do
    l=${NS[$k]}; r=${NS[$((k+1))]}
    ip link add "v${k}l" type veth peer name "v${k}r"
    ip link set "v${k}l" netns "$l"
    ip link set "v${k}r" netns "$r"
    ip -n "$l" addr add "172.16.$((k+1)).1/30" dev "v${k}l"
    ip -n "$r" addr add "172.16.$((k+1)).2/30" dev "v${k}r"
    ip -n "$l" link set "v${k}l" up
    ip -n "$r" link set "v${k}r" up
  done
  echo "topology up. quick check:  sudo ip netns exec h1 ping -c1 172.16.1.2"
}

down() {
  for n in "${NS[@]}"; do ip netns del "$n" 2>/dev/null || true; done
  echo "topology removed"
}

netem() {
  local d=${1:-0} p=${2:-0}
  for k in 0 1 2 3 4 5; do
    l=${NS[$k]}; r=${NS[$((k+1))]}
    if [ "$d" = "0" ] && [ "$p" = "0" ]; then
      ip netns exec "$l" tc qdisc del dev "v${k}l" root 2>/dev/null || true
      ip netns exec "$r" tc qdisc del dev "v${k}r" root 2>/dev/null || true
    else
      # "replace" works whether or not a qdisc already exists.
      # limit 100000 so big delays never overflow netem's queue during pps tests.
      ip netns exec "$l" tc qdisc replace dev "v${k}l" root netem delay "${d}ms" loss "${p}%" limit 100000
      ip netns exec "$r" tc qdisc replace dev "v${k}r" root netem delay "${d}ms" loss "${p}%" limit 100000
    fi
  done
  echo "netem set on all links: delay=${d}ms loss=${p}% (per link, per direction)"
}

show() {
  for k in 0 1 2 3 4 5; do
    echo "link $k  ${NS[$k]}:v${k}l"; ip netns exec "${NS[$k]}" tc qdisc show dev "v${k}l"
    echo "link $k  ${NS[$((k+1))]}:v${k}r"; ip netns exec "${NS[$((k+1))]}" tc qdisc show dev "v${k}r"
  done
}

[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
case "${1:-}" in
  up) up ;;
  down) down ;;
  netem) netem "${2:-0}" "${3:-0}" ;;
  clear) netem 0 0 ;;
  show) show ;;
  *) sed -n '2,12p' "$0"; exit 1 ;;
esac
