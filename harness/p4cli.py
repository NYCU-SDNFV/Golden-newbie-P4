"""Student CLI command builders and output parsers for p4c and simple_switch_CLI.

Complete the four functions below. Every function has explicit Python type
annotations checked by Pyright; keep the parameter and return types unchanged.
"""

import ipaddress
from pathlib import Path
import re


def format_p4c_command(
    source: Path,
    out_dir: Path,
    p4info_path: Path,
) -> list[str]:
    """Return the p4c argv list to compile a P4_16 V1Model program for BMv2.

    The command must compile ``source`` for target ``bmv2``, architecture
    ``v1model``, language standard ``p4-16``, write P4Runtime P4Info text
    protobuf output to ``p4info_path``, and place BMv2 JSON artifacts in
    ``out_dir``.
    """
    raise NotImplementedError("TODO (A1): implement format_p4c_command in harness/p4cli.py")


def parse_register_value(
    cli_output: str,
    register_name: str,
    index: int,
) -> int:
    """Parse an integer cell value from ``simple_switch_CLI`` ``register_read``.

    Example CLI line::
        RuntimeCmd: MyIngress.switch_id_reg[0]= 101
    or::
        RuntimeCmd: switch_id_reg[0]= 101

    Raise ``ValueError`` if no matching register cell appears in ``cli_output``.
    """
    raise NotImplementedError("TODO (B4): implement parse_register_value in harness/p4cli.py")


def parse_counter_packets(
    cli_output: str,
    counter_name: str,
    index: int,
) -> int:
    """Parse the packet count from ``simple_switch_CLI`` ``counter_read``.

    Example CLI line::
        RuntimeCmd: ingress_port_counter[1]= (84 bytes, 2 packets)

    Raise ``ValueError`` if no matching counter cell appears in ``cli_output``.
    """
    raise NotImplementedError("TODO (B4): implement parse_counter_packets in harness/p4cli.py")


def build_reroute_commands(
    prefix: str,
    next_hop_mac: str,
    egress_port: int,
    table_dump_output: str,
) -> list[str]:
    """Build ``simple_switch_CLI`` commands to modify an existing ``ipv4_lpm`` entry.

    Inspect ``table_dump_output`` (from ``table_dump ipv4_lpm``), find the entry
    handle whose LPM key matches ``prefix`` (for example ``10.0.3.0/24``, which
    BMv2 dumps in hexadecimal as ``0a000300/24``), and return a single-element
    command list using ``table_modify`` to update its action ``ipv4_forward``
    to ``next_hop_mac`` and ``egress_port`` without deleting other entries or
    restarting the switch.

    Raise ``ValueError`` if ``prefix`` is not present in ``table_dump_output``
    or ``egress_port`` is out of range (1..510).
    """
    raise NotImplementedError("TODO (B5): implement build_reroute_commands in harness/p4cli.py")
