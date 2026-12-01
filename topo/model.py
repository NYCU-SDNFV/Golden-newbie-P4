"""Typed topology models for the Lab 4 P4/BMv2 two-switch network."""

from dataclasses import dataclass


@dataclass(frozen=True)
class HostSpec:
    name: str
    namespace: str
    iface: str
    ipv4_cidr: str
    mac: str
    gateway_ip: str
    gateway_mac: str
    peer_switch: str
    peer_port: int
    static_neighbors: tuple[tuple[str, str], ...] = ()

    @property
    def ipv4(self) -> str:
        return self.ipv4_cidr.split("/", 1)[0]


@dataclass(frozen=True)
class SwitchPortSpec:
    port: int
    iface: str
    mac: str
    description: str


@dataclass(frozen=True)
class SwitchSpec:
    name: str
    device_id: int
    thrift_port: int
    ports: tuple[SwitchPortSpec, ...]
    base_cli: str
    acl_cli: str | None = None
    expected_switch_id: int = 0


@dataclass(frozen=True)
class LinkSpec:
    left_iface: str
    right_iface: str
    left_namespace: str | None = None
    right_namespace: str | None = None
