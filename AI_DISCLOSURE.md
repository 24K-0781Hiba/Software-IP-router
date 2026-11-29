# AI-Use Disclosure

Project: Software IP Router (Computer Networks)
Group: Hiba Faiq (24K-0781), Ruba Jamshed (24K-0950)

## Tool used

Claude (Anthropic), an AI assistant, used through a chat interface with a code-execution
environment. Model configured for the session: `claude-sonnet-5-5`.

## What the AI did

- **Code.** Wrote the first versions of the project source: IPv4/ICMP packet handling and checksum (`ipv4.py`), the binary-trie and linear LPM (`lpm.py`), the router process (`router.py`), the pcap writer (`pcap.py`), ping, traceroute and the checksum injector (`host.py`), the load generator (`pktgen.py`), the config generator, the lookup benchmark and the analysis script.
- **Experiment tooling.** Wrote the namespace and `tc netem` scripts (`ns_setup.sh`, `ns_run.sh`) and the experiment runner (`run_experiments.sh`).
- **Testing in its own environment.** Ran the chain on localhost and checked ping, traceroute, Destination Unreachable, bad-checksum drop, the lookup benchmark, the packet generator and the table filler. It could **not** test the namespace and `tc netem` scripts, which the team ran themselves on Ubuntu.
- **Guidance.** Explained setup steps (Python, Wireshark, VirtualBox Ubuntu, namespaces), what to screenshot, how to read results (for example the expected RTT of about 12 × the per-link delay and the expected ping success of (1 - p)^12) and how to troubleshoot problems the team hit.
- **Documentation.** Drafted `ARCHITECTURE.md`, `README.md` and this disclosure.

## What the team did

- Defined the project scope and topology in the proposal (written by the team before using the AI).
- Set up the environments: Python and Wireshark on Windows, Ubuntu in VirtualBox.
- Ran every experiment (E1 to E3, 3 conditions × 3 runs each) and the packet captures on their own machines, and kept the raw results in `results/`.
- Reviewed the pcap files in Wireshark, took and annotated the screenshots, and checked that the outputs matched expectations.
- Made the graphs and tables from the measured data.
- Wrote the technical report and recorded the demo. *(Update this line if AI helped with the report or the video script.)*

## Verification

The AI-generated code was run by the team and the outputs were checked against the expected
behaviour: TTL 59 on arrival at H2, six hops in traceroute, RTT close to 12 × the per-link delay,
Destination Unreachable for an unknown prefix, a dropped corrupted-checksum packet, and
checksum-valid packets in Wireshark. Experimental numbers in the report come from the team's own runs, not from the AI.

## Responsibility

The team has read the code, can explain how it works, and takes responsibility for the
submitted work. Where the AI's suggestions were wrong or untested, the team's own testing is the source of truth.
