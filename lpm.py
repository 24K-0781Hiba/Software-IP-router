"""Longest-prefix match: binary trie and linear-search baseline."""
from ipv4 import ip2int


def parse_prefix(text: str):
    """'10.0.12.0/30' -> (network_int, prefix_len)"""
    addr, plen = text.split("/")
    plen = int(plen)
    mask = (0xFFFFFFFF << (32 - plen)) & 0xFFFFFFFF if plen else 0
    return ip2int(addr) & mask, plen


class BinaryTrie:
    """One node per bit. node = [child0, child1, value]."""

    def __init__(self):
        self.root = [None, None, None]

    def insert(self, net: int, plen: int, value):
        node = self.root
        for i in range(plen):
            bit = (net >> (31 - i)) & 1
            if node[bit] is None:
                node[bit] = [None, None, None]
            node = node[bit]
        node[2] = value

    def lookup(self, addr: int):
        node, best = self.root, self.root[2]
        for i in range(32):
            node = node[(addr >> (31 - i)) & 1]
            if node is None:
                break
            if node[2] is not None:
                best = node[2]
        return best


class LinearLPM:
    """Baseline: scan every entry and keep the longest match."""

    def __init__(self):
        self.entries = []  # (net, mask, plen, value)

    def insert(self, net: int, plen: int, value):
        mask = (0xFFFFFFFF << (32 - plen)) & 0xFFFFFFFF if plen else 0
        self.entries.append((net, mask, plen, value))

    def lookup(self, addr: int):
        best_len, best = -1, None
        for net, mask, plen, value in self.entries:
            if plen > best_len and (addr & mask) == net:
                best_len, best = plen, value
        return best
