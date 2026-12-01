"""Authoritative two-switch, four-host topology for Lab 4 (P4 + BMv2)."""

from .model import HostSpec, LinkSpec, SwitchPortSpec, SwitchSpec

HOSTS: dict[str, HostSpec] = {
    "h1": HostSpec(
        name="h1",
        namespace="l4-h1",
        iface="h1-eth0",
        ipv4_cidr="10.0.1.1/24",
        mac="00:00:0a:00:01:01",
        gateway_ip="10.0.1.254",
        gateway_mac="00:00:00:01:01:00",
        peer_switch="s1",
        peer_port=1,
        static_neighbors=(("10.0.1.2", "00:00:0a:00:01:02"),),
    ),
    "h2": HostSpec(
        name="h2",
        namespace="l4-h2",
        iface="h2-eth0",
        ipv4_cidr="10.0.1.2/24",
        mac="00:00:0a:00:01:02",
        gateway_ip="10.0.1.254",
        gateway_mac="00:00:00:01:01:00",
        peer_switch="s1",
        peer_port=2,
        static_neighbors=(("10.0.1.1", "00:00:0a:00:01:01"),),
    ),
    "h3": HostSpec(
        name="h3",
        namespace="l4-h3",
        iface="h3-eth0",
        ipv4_cidr="10.0.3.1/24",
        mac="00:00:0a:00:03:01",
        gateway_ip="10.0.3.254",
        gateway_mac="00:00:00:02:01:00",
        peer_switch="s2",
        peer_port=1,
    ),
    "h4": HostSpec(
        name="h4",
        namespace="l4-h4",
        iface="h4-eth0",
        ipv4_cidr="10.0.2.1/24",
        mac="00:00:0a:00:02:01",
        gateway_ip="10.0.2.254",
        gateway_mac="00:00:00:02:02:00",
        peer_switch="s2",
        peer_port=2,
    ),
}

SWITCHES: dict[str, SwitchSpec] = {
    "s1": SwitchSpec(
        name="s1",
        device_id=0,
        thrift_port=9090,
        ports=(
            SwitchPortSpec(1, "l4-s1-p1", "00:00:00:01:01:00", "to h1 (10.0.1.1/24)"),
            SwitchPortSpec(2, "l4-s1-p2", "00:00:00:01:02:00", "to h2 (10.0.1.2/24)"),
            SwitchPortSpec(3, "l4-s1-p3", "00:00:00:01:03:00", "primary link to s2 port 3"),
            SwitchPortSpec(4, "l4-s1-p4", "00:00:00:01:04:00", "backup/summary link to s2 port 4"),
        ),
        base_cli="cli/s1-base.txt",
        acl_cli="cli/s1-acl.txt",
        expected_switch_id=101,
    ),
    "s2": SwitchSpec(
        name="s2",
        device_id=1,
        thrift_port=9091,
        ports=(
            SwitchPortSpec(1, "l4-s2-p1", "00:00:00:02:01:00", "to h3 (10.0.3.1/24)"),
            SwitchPortSpec(2, "l4-s2-p2", "00:00:00:02:02:00", "to h4 (10.0.2.1/24)"),
            SwitchPortSpec(3, "l4-s2-p3", "00:00:00:02:03:00", "primary link to s1 port 3"),
            SwitchPortSpec(4, "l4-s2-p4", "00:00:00:02:04:00", "backup/summary link to s1 port 4"),
        ),
        base_cli="cli/s2-base.txt",
        acl_cli=None,
        expected_switch_id=102,
    ),
}

LINKS: tuple[LinkSpec, ...] = (
    LinkSpec("l4-s1-p1", "h1-eth0", None, "l4-h1"),
    LinkSpec("l4-s1-p2", "h2-eth0", None, "l4-h2"),
    LinkSpec("l4-s2-p1", "h3-eth0", None, "l4-h3"),
    LinkSpec("l4-s2-p2", "h4-eth0", None, "l4-h4"),
    LinkSpec("l4-s1-p3", "l4-s2-p3", None, None),
    LinkSpec("l4-s1-p4", "l4-s2-p4", None, None),
)
