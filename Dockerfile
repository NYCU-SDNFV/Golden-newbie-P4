FROM ghcr.io/nycu-sdnfv/lab-base@sha256:c9b6ee4a5271038225a7ca41f541fd005e3766abf4bd70f9f924a61e24984a19
COPY docker/p4lang.asc /tmp/p4lang.asc
RUN apt-get update \
 && apt-get install -y --no-install-recommends gpg python3-scapy \
 && gpg --dearmor -o /etc/apt/keyrings/p4lang.gpg /tmp/p4lang.asc \
 && rm -f /tmp/p4lang.asc \
 && echo "deb [signed-by=/etc/apt/keyrings/p4lang.gpg] https://download.opensuse.org/repositories/home:/p4lang/xUbuntu_24.04/ /" > /etc/apt/sources.list.d/p4lang.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends p4lang-bmv2 p4lang-p4c \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /workspace
