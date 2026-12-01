#!/bin/sh
. "$(dirname "$0")/lib.sh"
banner "Lab 4 environment"
require_container
for tool in python3 ip p4c p4c-bm2-ss simple_switch simple_switch_CLI tcpdump ethtool ping; do
    dexec sh -c "command -v $tool >/dev/null" || die "'$tool' is missing" "run make build to build the Lab 4 P4/BMv2 image"
done
dexec test -f /usr/share/p4c/p4include/v1model.p4 || die "v1model.p4 is missing from /usr/share/p4c/p4include"
dexec test -f /workspace/harness/lab4.py || die "the repository is not mounted at /workspace"
dexec python3 -c 'import lab_resources, scapy' || die "course runtime or scapy is missing" "run docker pull ghcr.io/nycu-sdnfv/lab-base:115-1, then make build"
dexec p4c --version
dexec simple_switch --version
pass "p4c, BMv2 simple_switch, simple_switch_CLI, Scapy, and namespace tools are available"
