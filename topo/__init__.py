"""Lab 4 topology package."""

from .lab4_topo import HOSTS, LINKS, SWITCHES
from .model import HostSpec, LinkSpec, SwitchPortSpec, SwitchSpec

__all__ = [
    "HOSTS",
    "LINKS",
    "SWITCHES",
    "HostSpec",
    "LinkSpec",
    "SwitchPortSpec",
    "SwitchSpec",
]
