"""Pure-stdlib Ethernet, custom 0x88b5 telemetry, IPv4, ICMP, and UDP codecs."""

from dataclasses import dataclass
import ipaddress
import struct

ETH_P_IPV4 = 0x0800
ETH_P_TELEMETRY = 0x88B5
IPPROTO_ICMP = 1
IPPROTO_UDP = 17


def mac_to_bytes(mac: str) -> bytes:
    parts = mac.split(":")
    if len(parts) != 6:
        raise ValueError(f"invalid MAC address: {mac}")
    return bytes(int(part, 16) for part in parts)


def bytes_to_mac(raw: bytes) -> str:
    if len(raw) != 6:
        raise ValueError(f"expected 6 MAC bytes, got {len(raw)}")
    return ":".join(f"{b:02x}" for b in raw)


def ipv4_to_bytes(addr: str) -> bytes:
    return ipaddress.IPv4Address(addr).packed


def bytes_to_ipv4(raw: bytes) -> str:
    return str(ipaddress.IPv4Address(raw))


def ones_complement_checksum(data: bytes) -> int:
    if len(data) % 2 == 1:
        data = data + b"\x00"
    total = 0
    for idx in range(0, len(data), 2):
        word = (data[idx] << 8) | data[idx + 1]
        total += word
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def verify_ipv4_header_checksum(ipv4_header: bytes) -> bool:
    if len(ipv4_header) < 20:
        return False
    ihl_bytes = (ipv4_header[0] & 0x0F) * 4
    if ihl_bytes < 20 or len(ipv4_header) < ihl_bytes:
        return False
    return ones_complement_checksum(ipv4_header[:ihl_bytes]) == 0


def build_ipv4_header(
    src_ip: str,
    dst_ip: str,
    protocol: int,
    payload_len: int,
    ttl: int = 64,
    ident: int = 0x4C34,
) -> bytes:
    ver_ihl = (4 << 4) | 5
    total_len = 20 + payload_len
    without_csum = struct.pack(
        "!BBHHHBBH4s4s",
        ver_ihl,
        0,
        total_len,
        ident,
        0,
        ttl,
        protocol,
        0,
        ipv4_to_bytes(src_ip),
        ipv4_to_bytes(dst_ip),
    )
    csum = ones_complement_checksum(without_csum)
    return struct.pack(
        "!BBHHHBBH4s4s",
        ver_ihl,
        0,
        total_len,
        ident,
        0,
        ttl,
        protocol,
        csum,
        ipv4_to_bytes(src_ip),
        ipv4_to_bytes(dst_ip),
    )


def build_icmp_echo(ident: int, seq: int, payload: bytes) -> bytes:
    header = struct.pack("!BBHHH", 8, 0, 0, ident, seq)
    csum = ones_complement_checksum(header + payload)
    return struct.pack("!BBHHH", 8, 0, csum, ident, seq) + payload


def build_udp_datagram(sport: int, dport: int, payload: bytes) -> bytes:
    length = 8 + len(payload)
    # UDP checksum 0 is valid in IPv4 (RFC 768) and keeps focus on P4 IPv4 header checksum.
    return struct.pack("!HHHH", sport, dport, length, 0) + payload


def build_ipv4_frame(
    dst_mac: str,
    src_mac: str,
    src_ip: str,
    dst_ip: str,
    protocol: int,
    l4_payload: bytes,
    ttl: int = 64,
) -> bytes:
    eth = mac_to_bytes(dst_mac) + mac_to_bytes(src_mac) + struct.pack("!H", ETH_P_IPV4)
    ip = build_ipv4_header(src_ip, dst_ip, protocol, len(l4_payload), ttl=ttl)
    return eth + ip + l4_payload


def build_telemetry_ipv4_frame(
    dst_mac: str,
    src_mac: str,
    flow_id: int,
    hop_count: int,
    last_switch_id: int,
    src_ip: str,
    dst_ip: str,
    l4_payload: bytes,
    protocol: int = IPPROTO_UDP,
    ttl: int = 64,
) -> bytes:
    eth = mac_to_bytes(dst_mac) + mac_to_bytes(src_mac) + struct.pack("!H", ETH_P_TELEMETRY)
    telemetry = struct.pack(
        "!HBBIH",
        flow_id & 0xFFFF,
        hop_count & 0xFF,
        0,
        last_switch_id & 0xFFFFFFFF,
        ETH_P_IPV4,
    )
    ip = build_ipv4_header(src_ip, dst_ip, protocol, len(l4_payload), ttl=ttl)
    return eth + telemetry + ip + l4_payload


@dataclass(frozen=True)
class ParsedFrame:
    dst_mac: str
    src_mac: str
    ether_type: int
    has_telemetry: bool
    flow_id: int
    hop_count: int
    last_switch_id: int
    next_ether_type: int
    has_ipv4: bool
    src_ip: str
    dst_ip: str
    ttl: int
    protocol: int
    ipv4_checksum_ok: bool
    payload: bytes


def parse_frame(raw: bytes) -> ParsedFrame:
    if len(raw) < 14:
        raise ValueError(f"frame shorter than Ethernet header: {len(raw)} bytes")
    dst_mac = bytes_to_mac(raw[0:6])
    src_mac = bytes_to_mac(raw[6:12])
    ether_type = struct.unpack("!H", raw[12:14])[0]
    offset = 14
    has_telemetry = False
    flow_id = 0
    hop_count = 0
    last_switch_id = 0
    next_ether_type = ether_type

    if ether_type == ETH_P_TELEMETRY:
        if len(raw) < offset + 10:
            raise ValueError("truncated 0x88b5 telemetry header")
        flow_id, hop_count, _reserved, last_switch_id, next_ether_type = struct.unpack(
            "!HBBIH", raw[offset : offset + 10]
        )
        has_telemetry = True
        offset += 10

    if next_ether_type == ETH_P_IPV4 and len(raw) >= offset + 20:
        ip_hdr = raw[offset:]
        ihl = (ip_hdr[0] & 0x0F) * 4
        if ihl < 20 or len(ip_hdr) < ihl:
            raise ValueError("invalid IPv4 IHL")
        total_len = struct.unpack("!H", ip_hdr[2:4])[0]
        ttl = ip_hdr[8]
        protocol = ip_hdr[9]
        src_ip = bytes_to_ipv4(ip_hdr[12:16])
        dst_ip = bytes_to_ipv4(ip_hdr[16:20])
        csum_ok = verify_ipv4_header_checksum(ip_hdr[:ihl])
        body_end = min(len(ip_hdr), max(ihl, total_len))
        return ParsedFrame(
            dst_mac=dst_mac,
            src_mac=src_mac,
            ether_type=ether_type,
            has_telemetry=has_telemetry,
            flow_id=flow_id,
            hop_count=hop_count,
            last_switch_id=last_switch_id,
            next_ether_type=next_ether_type,
            has_ipv4=True,
            src_ip=src_ip,
            dst_ip=dst_ip,
            ttl=ttl,
            protocol=protocol,
            ipv4_checksum_ok=csum_ok,
            payload=ip_hdr[ihl:body_end],
        )

    return ParsedFrame(
        dst_mac=dst_mac,
        src_mac=src_mac,
        ether_type=ether_type,
        has_telemetry=has_telemetry,
        flow_id=flow_id,
        hop_count=hop_count,
        last_switch_id=last_switch_id,
        next_ether_type=next_ether_type,
        has_ipv4=False,
        src_ip="",
        dst_ip="",
        ttl=0,
        protocol=0,
        ipv4_checksum_ok=False,
        payload=raw[offset:],
    )
