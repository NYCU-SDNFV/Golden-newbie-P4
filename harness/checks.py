"""Fresh live probes for Lab 4 (P4_16 V1Model + BMv2 simple_switch_CLI)."""

import base64
import json
from pathlib import Path
import subprocess
import time
from typing import cast

from topo import HOSTS, SWITCHES
from . import p4cli, packets, runtime
from .contracts import CheckOutcome

REQUIRED_TABLES: tuple[str, ...] = ("dmac_exact", "ipv4_lpm", "acl_ternary")
REQUIRED_ACTIONS: tuple[str, ...] = ("l2_forward", "ipv4_forward", "acl_drop", "drop")
REQUIRED_REGISTERS: tuple[str, ...] = ("switch_id_reg", "telemetry_flow_counter")
REQUIRED_COUNTERS: tuple[str, ...] = ("ingress_port_counter",)


def _as_dict(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    out: dict[str, object] = {}
    for k, v in cast(dict[object, object], value).items():
        if isinstance(k, str):
            out[k] = v
    return out


def _as_list(value: object) -> list[object] | None:
    if not isinstance(value, list):
        return None
    return list(cast(list[object], value))


def _send_and_sniff(
    *,
    send_ns: str,
    send_iface: str,
    recv_ns: str | None,
    recv_iface: str,
    frame: bytes,
    timeout: float = 1.2,
) -> list[packets.ParsedFrame]:
    """Capture Ethernet frames on ``recv_iface`` while injecting ``frame`` on ``send_iface``."""
    sniffer_code = (
        "import base64, json, select, socket, time, sys\n"
        "iface = sys.argv[1]\n"
        "deadline = time.monotonic() + float(sys.argv[2])\n"
        "s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))\n"
        "s.bind((iface, 0))\n"
        "s.setblocking(False)\n"
        "sys.stdout.write('READY\\n'); sys.stdout.flush()\n"
        "frames = []\n"
        "while time.monotonic() < deadline:\n"
        "    rem = max(0.02, deadline - time.monotonic())\n"
        "    r, _, _ = select.select([s], [], [], min(0.1, rem))\n"
        "    if r:\n"
        "        pkt, addr = s.recvfrom(65535)\n"
        "        if addr[2] == socket.PACKET_OUTGOING:\n"
        "            continue\n"
        "        frames.append(base64.b64encode(pkt).decode('ascii'))\n"
        "s.close()\n"
        "sys.stdout.write(json.dumps(frames) + '\\n')\n"
    )
    sender_code = (
        "import base64, socket, sys\n"
        "iface = sys.argv[1]\n"
        "raw = base64.b64decode(sys.argv[2])\n"
        "s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)\n"
        "s.bind((iface, 0))\n"
        "s.send(raw)\n"
        "s.close()\n"
    )
    recv_prefix = ["ip", "netns", "exec", recv_ns] if recv_ns is not None else []
    sniffer = subprocess.Popen(
        [*recv_prefix, "python3", "-u", "-c", sniffer_code, recv_iface, str(timeout)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        if sniffer.stdout is None:
            raise runtime.Lab4RuntimeError("failed to open sniffer stdout")
        ready = sniffer.stdout.readline().strip()
        if ready != "READY":
            _, err = sniffer.communicate(timeout=3)
            raise runtime.Lab4RuntimeError(f"packet sniffer failed on {recv_iface}: {err.strip()}")
        time.sleep(0.05)
        b64_frame = base64.b64encode(frame).decode("ascii")
        runtime.run_cmd(
            ["ip", "netns", "exec", send_ns, "python3", "-c", sender_code, send_iface, b64_frame],
            timeout=5.0,
        )
        rest_out, err_out = sniffer.communicate(timeout=timeout + 3.0)
        if sniffer.returncode != 0:
            raise runtime.Lab4RuntimeError(f"sniffer exited {sniffer.returncode}: {err_out.strip()}")
        raw_json: object = json.loads(rest_out.strip() or "[]")
        encoded_list = _as_list(raw_json) or []
        parsed: list[packets.ParsedFrame] = []
        for item in encoded_list:
            if isinstance(item, str):
                parsed.append(packets.parse_frame(base64.b64decode(item)))
        return parsed
    finally:
        if sniffer.poll() is None:
            sniffer.kill()
            sniffer.communicate()


def _ping(src_host: str, dst_ip: str, count: int = 2) -> tuple[bool, str]:
    ns = HOSTS[src_host].namespace
    proc = runtime.run_cmd(
        ["ip", "netns", "exec", ns, "ping", "-c", str(count), "-W", "1", "-i", "0.2", dst_ip],
        check=False,
        timeout=8.0,
    )
    return proc.returncode == 0, (proc.stdout or proc.stderr).strip()


def check_a1(root: Path) -> CheckOutcome:
    errors: list[str] = []
    measurements: dict[str, object] = {}
    try:
        comp = runtime.compile_p4(root)
        measurements.update(comp)
    except runtime.Lab4RuntimeError as exc:
        return CheckOutcome("compile", False, measurements, [str(exc)])

    raw_doc: object = json.loads((root / runtime.BMV2_JSON).read_text(encoding="utf-8"))
    bmv2_doc = _as_dict(raw_doc) or {}
    p4info_text = (root / runtime.P4INFO_PATH).read_text(encoding="utf-8")

    header_types: dict[str, list[str]] = {}
    for ht_raw in _as_list(bmv2_doc.get("header_types")) or []:
        ht = _as_dict(ht_raw)
        if ht is None:
            continue
        ht_name = ht.get("name")
        if not isinstance(ht_name, str):
            continue
        fields_out: list[str] = []
        for f_raw in _as_list(ht.get("fields")) or []:
            f_list = _as_list(f_raw)
            if f_list and isinstance(f_list[0], str):
                fields_out.append(f_list[0])
        header_types[ht_name] = fields_out

    telemetry_fields = header_types.get("sdnfv_telemetry_t", [])
    expected_telemetry = ["flow_id", "hop_count", "reserved", "last_switch_id", "next_ether_type"]
    measurements["telemetry_fields"] = telemetry_fields
    if telemetry_fields != expected_telemetry:
        errors.append(
            f"sdnfv_telemetry_t fields are {telemetry_fields!r}, expected {expected_telemetry!r}"
        )

    parsers = _as_list(bmv2_doc.get("parsers")) or []
    state_names: list[str] = []
    first_parser = _as_dict(parsers[0]) if parsers else None
    if first_parser is not None:
        for st_raw in _as_list(first_parser.get("parse_states")) or []:
            st = _as_dict(st_raw)
            if st is not None:
                st_name = st.get("name")
                if isinstance(st_name, str):
                    state_names.append(st_name)
    measurements["parser_states"] = state_names
    for state in ("parse_telemetry", "parse_ipv4"):
        if state not in state_names:
            errors.append(f"MyParser is missing state {state!r}")

    deparsers = _as_list(bmv2_doc.get("deparsers")) or []
    deparser_order: list[str] = []
    first_deparser = _as_dict(deparsers[0]) if deparsers else None
    if first_deparser is not None:
        order = _as_list(first_deparser.get("order"))
        if order is not None:
            deparser_order = [str(x) for x in order]
    measurements["deparser_order"] = deparser_order
    if deparser_order != ["ethernet", "telemetry", "ipv4"]:
        errors.append(
            f"MyDeparser emit order is {deparser_order!r}, expected ['ethernet', 'telemetry', 'ipv4']"
        )

    for tbl in REQUIRED_TABLES:
        if tbl not in p4info_text:
            errors.append(f"P4Info is missing table {tbl!r}")
    for act in REQUIRED_ACTIONS:
        if act not in p4info_text:
            errors.append(f"P4Info is missing action {act!r}")

    reg_names: list[str] = []
    for r_raw in _as_list(bmv2_doc.get("register_arrays")) or []:
        r_dict = _as_dict(r_raw)
        if r_dict is not None and isinstance(r_dict.get("name"), str):
            reg_names.append(str(r_dict["name"]))

    cnt_names: list[str] = []
    for c_raw in _as_list(bmv2_doc.get("counter_arrays")) or []:
        c_dict = _as_dict(c_raw)
        if c_dict is not None and isinstance(c_dict.get("name"), str):
            cnt_names.append(str(c_dict["name"]))
    measurements["register_arrays"] = reg_names
    measurements["counter_arrays"] = cnt_names
    for reg in REQUIRED_REGISTERS:
        if not any(name == reg or name.endswith("." + reg) for name in reg_names):
            errors.append(f"BMv2 JSON is missing register {reg!r}")
    for cnt in REQUIRED_COUNTERS:
        if not any(name == cnt or name.endswith("." + cnt) for name in cnt_names):
            errors.append(f"BMv2 JSON is missing counter {cnt!r}")

    return CheckOutcome("compile", not errors, measurements, errors)


def check_a2(root: Path) -> CheckOutcome:
    errors: list[str] = []
    measurements: dict[str, object] = {}
    try:
        state = runtime.deploy(root)
        measurements["switches"] = state["switches"]
        s1_tables = runtime.run_cli_commands(9090, ["show_tables", "show_actions"], strict=True)
        s2_tables = runtime.run_cli_commands(9091, ["show_tables"], strict=True)
    except runtime.Lab4RuntimeError as exc:
        return CheckOutcome("deploy", False, measurements, [str(exc)])

    for tbl in REQUIRED_TABLES:
        if tbl not in s1_tables or tbl not in s2_tables:
            errors.append(f"table {tbl!r} not visible in simple_switch_CLI show_tables")

    # With empty tables, h1 -> h2 and h1 -> h3 must NOT leak across a hidden bridge
    ok_l2, _ = _ping("h1", HOSTS["h2"].ipv4, count=1)
    ok_l3, _ = _ping("h1", HOSTS["h3"].ipv4, count=1)
    measurements["empty_pipeline_blocks_l2"] = not ok_l2
    measurements["empty_pipeline_blocks_l3"] = not ok_l3
    if ok_l2 or ok_l3:
        errors.append("unpopulated BMv2 tables unexpectedly forwarded traffic")

    return CheckOutcome("deploy", not errors, measurements, errors)


def check_b1(root: Path) -> CheckOutcome:
    errors: list[str] = []
    measurements: dict[str, object] = {}
    try:
        runtime.deploy(root)
        applied = runtime.apply_all_cli(root, with_acl=False)
        measurements["applied_commands"] = {k: len(v) for k, v in applied.items()}
    except runtime.Lab4RuntimeError as exc:
        return CheckOutcome("l2-exact", False, measurements, [str(exc)])

    ping_ok, ping_out = _ping("h1", HOSTS["h2"].ipv4, count=2)
    measurements["h1_to_h2_ping"] = ping_ok
    if not ping_ok:
        errors.append(f"h1 -> h2 intra-subnet ping failed:\n{ping_out}")

    # Verify exact L2 forwarding preserves MACs and does NOT decrement IPv4 TTL
    probe = packets.build_ipv4_frame(
        dst_mac=HOSTS["h2"].mac,
        src_mac=HOSTS["h1"].mac,
        src_ip=HOSTS["h1"].ipv4,
        dst_ip=HOSTS["h2"].ipv4,
        protocol=packets.IPPROTO_UDP,
        l4_payload=packets.build_udp_datagram(40001, 40002, b"l2-exact-check"),
        ttl=64,
    )
    seen = _send_and_sniff(
        send_ns=HOSTS["h1"].namespace,
        send_iface=HOSTS["h1"].iface,
        recv_ns=HOSTS["h2"].namespace,
        recv_iface=HOSTS["h2"].iface,
        frame=probe,
    )
    matching = [f for f in seen if f.has_ipv4 and f.payload.endswith(b"l2-exact-check")]
    if not matching:
        errors.append("h2 did not receive the L2 UDP probe from h1")
    else:
        pkt = matching[0]
        measurements["observed_ttl"] = pkt.ttl
        measurements["observed_src_mac"] = pkt.src_mac
        measurements["observed_dst_mac"] = pkt.dst_mac
        if pkt.ttl != 64:
            errors.append(f"L2 exact forwarding changed TTL from 64 to {pkt.ttl} (must stay 64)")
        if pkt.src_mac != HOSTS["h1"].mac or pkt.dst_mac != HOSTS["h2"].mac:
            errors.append(
                f"L2 exact forwarding rewrote MACs ({pkt.src_mac} -> {pkt.dst_mac})"
            )

    # Unknown non-IPv4 L2 destination MAC must be dropped by default_action = drop()
    unknown_l2 = (
        packets.mac_to_bytes("00:00:de:ad:be:ef")
        + packets.mac_to_bytes(HOSTS["h1"].mac)
        + b"\x88\xb6unknown-l2"
    )
    leaked = _send_and_sniff(
        send_ns=HOSTS["h1"].namespace,
        send_iface=HOSTS["h1"].iface,
        recv_ns=HOSTS["h2"].namespace,
        recv_iface=HOSTS["h2"].iface,
        frame=unknown_l2,
        timeout=0.5,
    )
    measurements["unknown_mac_dropped"] = len(leaked) == 0
    if leaked:
        errors.append("unknown L2 destination MAC was flooded instead of dropped")

    return CheckOutcome("l2-exact", not errors, measurements, errors)


def check_b2(root: Path) -> CheckOutcome:
    errors: list[str] = []
    measurements: dict[str, object] = {}
    try:
        runtime.deploy(root)
        runtime.apply_all_cli(root, with_acl=False)
    except runtime.Lab4RuntimeError as exc:
        return CheckOutcome("ipv4-lpm", False, measurements, [str(exc)])

    ok_h3, out_h3 = _ping("h1", HOSTS["h3"].ipv4, count=2)
    ok_h4, out_h4 = _ping("h1", HOSTS["h4"].ipv4, count=2)
    measurements["h1_to_h3_ping"] = ok_h3
    measurements["h1_to_h4_ping"] = ok_h4
    if not ok_h3:
        errors.append(f"h1 -> h3 routed ping failed:\n{out_h3}")
    if not ok_h4:
        errors.append(f"h1 -> h4 summary-route ping failed:\n{out_h4}")

    # Verify h1 -> h3 takes primary link l4-s1-p3 (10.0.3.0/24 beats 10.0.0.0/16)
    probe_h3 = packets.build_ipv4_frame(
        dst_mac=HOSTS["h1"].gateway_mac,
        src_mac=HOSTS["h1"].mac,
        src_ip=HOSTS["h1"].ipv4,
        dst_ip=HOSTS["h3"].ipv4,
        protocol=packets.IPPROTO_UDP,
        l4_payload=packets.build_udp_datagram(41001, 41002, b"lpm-specific-h3"),
        ttl=64,
    )
    on_p3 = _send_and_sniff(
        send_ns=HOSTS["h1"].namespace,
        send_iface=HOSTS["h1"].iface,
        recv_ns=None,
        recv_iface="l4-s2-p3",
        frame=probe_h3,
        timeout=0.8,
    )
    at_h3 = _send_and_sniff(
        send_ns=HOSTS["h1"].namespace,
        send_iface=HOSTS["h1"].iface,
        recv_ns=HOSTS["h3"].namespace,
        recv_iface=HOSTS["h3"].iface,
        frame=probe_h3,
        timeout=0.8,
    )
    p3_hits = [f for f in on_p3 if f.has_ipv4 and f.payload.endswith(b"lpm-specific-h3")]
    h3_hits = [f for f in at_h3 if f.has_ipv4 and f.payload.endswith(b"lpm-specific-h3")]
    measurements["specific_24_used_port3"] = bool(p3_hits)
    if not p3_hits:
        errors.append("10.0.3.0/24 traffic did not traverse s1 port 3 (check LPM rules in s1-base.txt)")
    if not h3_hits:
        errors.append("routed UDP probe did not arrive at h3")
    else:
        delivered = h3_hits[0]
        measurements["h3_received_ttl"] = delivered.ttl
        measurements["h3_ipv4_checksum_valid"] = delivered.ipv4_checksum_ok
        measurements["h3_dst_mac"] = delivered.dst_mac
        if delivered.ttl != 62:
            errors.append(f"expected TTL 62 at h3 after two P4 router hops (s1, s2), got {delivered.ttl}")
        if not delivered.ipv4_checksum_ok:
            errors.append("IPv4 header checksum at h3 is invalid (check MyComputeChecksum)")
        if delivered.dst_mac != HOSTS["h3"].mac:
            errors.append(f"expected dst_mac {HOSTS['h3'].mac} at h3, got {delivered.dst_mac}")

    # Verify h1 -> h4 (10.0.2.1) matches 10.0.0.0/16 summary route via s1 port 4
    probe_h4 = packets.build_ipv4_frame(
        dst_mac=HOSTS["h1"].gateway_mac,
        src_mac=HOSTS["h1"].mac,
        src_ip=HOSTS["h1"].ipv4,
        dst_ip=HOSTS["h4"].ipv4,
        protocol=packets.IPPROTO_UDP,
        l4_payload=packets.build_udp_datagram(41003, 41004, b"lpm-summary-h4"),
        ttl=64,
    )
    on_p4 = _send_and_sniff(
        send_ns=HOSTS["h1"].namespace,
        send_iface=HOSTS["h1"].iface,
        recv_ns=None,
        recv_iface="l4-s2-p4",
        frame=probe_h4,
        timeout=0.8,
    )
    p4_hits = [f for f in on_p4 if f.has_ipv4 and f.payload.endswith(b"lpm-summary-h4")]
    measurements["summary_16_used_port4"] = bool(p4_hits)
    if not p4_hits:
        errors.append("10.0.2.1 traffic did not traverse summary link s1 port 4 (10.0.0.0/16)")

    # Verify TTL=1 packet is dropped at s1 rather than underflowing to 255
    ttl1_probe = packets.build_ipv4_frame(
        dst_mac=HOSTS["h1"].gateway_mac,
        src_mac=HOSTS["h1"].mac,
        src_ip=HOSTS["h1"].ipv4,
        dst_ip=HOSTS["h3"].ipv4,
        protocol=packets.IPPROTO_UDP,
        l4_payload=packets.build_udp_datagram(41005, 41006, b"ttl1-must-drop"),
        ttl=1,
    )
    ttl1_leaked = _send_and_sniff(
        send_ns=HOSTS["h1"].namespace,
        send_iface=HOSTS["h1"].iface,
        recv_ns=None,
        recv_iface="l4-s2-p3",
        frame=ttl1_probe,
        timeout=0.5,
    )
    expired = [f for f in ttl1_leaked if f.has_ipv4 and f.payload.endswith(b"ttl1-must-drop")]
    measurements["ttl1_dropped"] = len(expired) == 0
    if expired:
        errors.append(f"TTL=1 packet was forwarded with TTL={expired[0].ttl} instead of being dropped")

    return CheckOutcome("ipv4-lpm", not errors, measurements, errors)


def check_b3(root: Path) -> CheckOutcome:
    errors: list[str] = []
    measurements: dict[str, object] = {}
    try:
        runtime.deploy(root)
        runtime.apply_all_cli(root, with_acl=True)
        acl_dump = runtime.run_cli_commands(9090, ["table_dump acl_ternary"], strict=True)
    except runtime.Lab4RuntimeError as exc:
        return CheckOutcome("acl-ternary", False, measurements, [str(exc)])

    measurements["acl_entries_dumped"] = acl_dump.count("Dumping entry ")

    # 1. h1 (10.0.1.1) -> h3 ICMP must be blocked by subnet ternary rule
    h1_icmp_ok, _ = _ping("h1", HOSTS["h3"].ipv4, count=2)
    measurements["h1_to_h3_icmp_blocked"] = not h1_icmp_ok
    if h1_icmp_ok:
        errors.append("h1 (10.0.1.1) -> h3 ICMP succeeded, expected acl_drop from 10.0.1.0/24 rule")

    # 2. h2 (10.0.1.2) -> h3 ICMP must be allowed by higher-precedence ternary rule
    h2_icmp_ok, h2_out = _ping("h2", HOSTS["h3"].ipv4, count=2)
    measurements["h2_to_h3_icmp_allowed"] = h2_icmp_ok
    if not h2_icmp_ok:
        errors.append(
            "h2 (10.0.1.2) -> h3 ICMP was blocked; remember smaller priority integers have "
            f"higher precedence in BMv2 simple_switch_CLI:\n{h2_out}"
        )

    # 3. h1 (10.0.1.1) -> h3 UDP must still pass (protocol 17 != ICMP 1)
    udp_probe = packets.build_ipv4_frame(
        dst_mac=HOSTS["h1"].gateway_mac,
        src_mac=HOSTS["h1"].mac,
        src_ip=HOSTS["h1"].ipv4,
        dst_ip=HOSTS["h3"].ipv4,
        protocol=packets.IPPROTO_UDP,
        l4_payload=packets.build_udp_datagram(42001, 42002, b"acl-udp-allowed"),
        ttl=64,
    )
    udp_seen = _send_and_sniff(
        send_ns=HOSTS["h1"].namespace,
        send_iface=HOSTS["h1"].iface,
        recv_ns=HOSTS["h3"].namespace,
        recv_iface=HOSTS["h3"].iface,
        frame=udp_probe,
        timeout=0.8,
    )
    udp_ok = any(f.has_ipv4 and f.payload.endswith(b"acl-udp-allowed") for f in udp_seen)
    measurements["h1_to_h3_udp_allowed"] = udp_ok
    if not udp_ok:
        errors.append("h1 -> h3 UDP was blocked; acl_ternary must match protocol 1&&&0xff (ICMP only)")

    return CheckOutcome("acl-ternary", not errors, measurements, errors)


def check_b4(root: Path) -> CheckOutcome:
    errors: list[str] = []
    measurements: dict[str, object] = {}
    try:
        runtime.deploy(root)
        runtime.apply_all_cli(root, with_acl=False)
        s1_sw_out = runtime.run_cli_commands(9090, ["register_read switch_id_reg 0"], strict=True)
        s2_sw_out = runtime.run_cli_commands(9091, ["register_read switch_id_reg 0"], strict=True)
        s1_id = p4cli.parse_register_value(s1_sw_out, "switch_id_reg", 0)
        s2_id = p4cli.parse_register_value(s2_sw_out, "switch_id_reg", 0)
        before_cnt_out = runtime.run_cli_commands(
            9090, ["counter_read ingress_port_counter 1"], strict=True
        )
        before_cnt = p4cli.parse_counter_packets(before_cnt_out, "ingress_port_counter", 1)
    except (runtime.Lab4RuntimeError, NotImplementedError, ValueError) as exc:
        return CheckOutcome("stateful-telemetry", False, measurements, [str(exc)])

    measurements["s1_switch_id"] = s1_id
    measurements["s2_switch_id"] = s2_id
    if s1_id != SWITCHES["s1"].expected_switch_id:
        errors.append(f"s1 switch_id_reg[0] is {s1_id}, expected 101")
    if s2_id != SWITCHES["s2"].expected_switch_id:
        errors.append(f"s2 switch_id_reg[0] is {s2_id}, expected 102")

    flow_id = 7
    sent_count = 3
    delivered_frames: list[packets.ParsedFrame] = []
    for seq in range(sent_count):
        frame = packets.build_telemetry_ipv4_frame(
            dst_mac=HOSTS["h1"].gateway_mac,
            src_mac=HOSTS["h1"].mac,
            flow_id=flow_id,
            hop_count=0,
            last_switch_id=0,
            src_ip=HOSTS["h1"].ipv4,
            dst_ip=HOSTS["h3"].ipv4,
            l4_payload=packets.build_udp_datagram(43000 + seq, 43100, f"int-{seq}".encode("ascii")),
            ttl=64,
        )
        captured = _send_and_sniff(
            send_ns=HOSTS["h1"].namespace,
            send_iface=HOSTS["h1"].iface,
            recv_ns=HOSTS["h3"].namespace,
            recv_iface=HOSTS["h3"].iface,
            frame=frame,
            timeout=0.8,
        )
        delivered_frames.extend(
            f for f in captured if f.has_telemetry and f.flow_id == flow_id
        )

    measurements["telemetry_packets_sent"] = sent_count
    measurements["telemetry_packets_received"] = len(delivered_frames)
    if len(delivered_frames) != sent_count:
        errors.append(
            f"received {len(delivered_frames)}/{sent_count} custom 0x88b5 telemetry packets at h3"
        )
    else:
        sample = delivered_frames[-1]
        measurements["final_hop_count"] = sample.hop_count
        measurements["final_last_switch_id"] = sample.last_switch_id
        measurements["final_ttl"] = sample.ttl
        if sample.hop_count != 2:
            errors.append(f"telemetry hop_count at h3 is {sample.hop_count}, expected 2")
        if sample.last_switch_id != 102:
            errors.append(f"telemetry last_switch_id at h3 is {sample.last_switch_id}, expected 102")
        if sample.ttl != 62 or not sample.ipv4_checksum_ok:
            errors.append(
                f"inner IPv4 after 0x88b5 telemetry had ttl={sample.ttl}, checksum_ok={sample.ipv4_checksum_ok}"
            )

    try:
        s1_flow_out = runtime.run_cli_commands(
            9090, [f"register_read telemetry_flow_counter {flow_id}"], strict=True
        )
        s2_flow_out = runtime.run_cli_commands(
            9091, [f"register_read telemetry_flow_counter {flow_id}"], strict=True
        )
        after_cnt_out = runtime.run_cli_commands(
            9090, ["counter_read ingress_port_counter 1"], strict=True
        )
        s1_flow_pkts = p4cli.parse_register_value(s1_flow_out, "telemetry_flow_counter", flow_id)
        s2_flow_pkts = p4cli.parse_register_value(s2_flow_out, "telemetry_flow_counter", flow_id)
        after_cnt = p4cli.parse_counter_packets(after_cnt_out, "ingress_port_counter", 1)
    except (runtime.Lab4RuntimeError, NotImplementedError, ValueError) as exc:
        errors.append(str(exc))
        return CheckOutcome("stateful-telemetry", False, measurements, errors)

    port1_delta = after_cnt - before_cnt
    measurements["s1_flow_register"] = s1_flow_pkts
    measurements["s2_flow_register"] = s2_flow_pkts
    measurements["s1_port1_counter_delta"] = port1_delta
    if s1_flow_pkts != sent_count or s2_flow_pkts != sent_count:
        errors.append(
            f"telemetry_flow_counter[{flow_id}] read s1={s1_flow_pkts}, s2={s2_flow_pkts}; expected {sent_count}"
        )
    if port1_delta != sent_count:
        errors.append(
            f"ingress_port_counter[1] delta on s1 is {port1_delta}, expected {sent_count}"
        )

    return CheckOutcome("stateful-telemetry", not errors, measurements, errors)


def check_b5(root: Path) -> CheckOutcome:
    errors: list[str] = []
    measurements: dict[str, object] = {}
    try:
        runtime.deploy(root)
        runtime.apply_all_cli(root, with_acl=True)
    except runtime.Lab4RuntimeError as exc:
        return CheckOutcome("live-reroute", False, measurements, [str(exc)])

    s1_pid_before = runtime.status(root)["switches"]
    before_ok, before_out = _ping("h2", HOSTS["h3"].ipv4, count=2)
    measurements["before_link_down_ping"] = before_ok
    if not before_ok:
        return CheckOutcome("live-reroute", False, measurements, [f"baseline h2->h3 ping failed:\n{before_out}"])

    # Disconnect primary s1-p3 <-> s2-p3 wire while keeping BMv2 port sockets UP
    runtime.run_cmd(["ip", "link", "set", "dev", "l4-w3-s1", "nomaster"])
    try:
        down_ok, _ = _ping("h2", HOSTS["h3"].ipv4, count=1)
        measurements["while_primary_down_before_reroute"] = not down_ok
        if down_ok:
            errors.append("h2 -> h3 still passed with primary link down before table_modify reroute")

        try:
            s1_dump = runtime.run_cli_commands(9090, ["table_dump ipv4_lpm"], strict=True)
            s2_dump = runtime.run_cli_commands(9091, ["table_dump ipv4_lpm"], strict=True)
            s1_cmds = p4cli.build_reroute_commands("10.0.3.0/24", "00:00:00:02:04:00", 4, s1_dump)
            s2_cmds = p4cli.build_reroute_commands("10.0.1.0/24", "00:00:00:01:04:00", 4, s2_dump)
        except (runtime.Lab4RuntimeError, NotImplementedError, ValueError) as exc:
            errors.append(str(exc))
            return CheckOutcome("live-reroute", False, measurements, errors)

        for label, cmds in (("s1", s1_cmds), ("s2", s2_cmds)):
            if (
                not isinstance(cmds, list)
                or len(cmds) != 1
                or not cmds[0].strip().startswith("table_modify ipv4_lpm ipv4_forward ")
            ):
                errors.append(
                    f"build_reroute_commands ({label}) must return one "
                    f"'table_modify ipv4_lpm ipv4_forward <handle> <mac> <port>' command, got {cmds!r}"
                )
        if errors:
            return CheckOutcome("live-reroute", False, measurements, errors)

        measurements["s1_reroute_cmd"] = s1_cmds[0]
        measurements["s2_reroute_cmd"] = s2_cmds[0]
        try:
            runtime.run_cli_commands(9090, s1_cmds, strict=True)
            runtime.run_cli_commands(9091, s2_cmds, strict=True)
        except runtime.Lab4RuntimeError as exc:
            errors.append(str(exc))
            return CheckOutcome("live-reroute", False, measurements, errors)

        after_ok, after_out = _ping("h2", HOSTS["h3"].ipv4, count=2)
        measurements["after_reroute_ping"] = after_ok
        if not after_ok:
            errors.append(f"h2 -> h3 ping failed after live table_modify reroute:\n{after_out}")

        s1_pid_after = runtime.status(root)["switches"]
        measurements["switches_not_restarted"] = s1_pid_before == s1_pid_after
        if s1_pid_before != s1_pid_after:
            errors.append("BMv2 switch processes restarted; reroute must happen at runtime only")
    finally:
        runtime.run_cmd(["ip", "link", "set", "dev", "l4-w3-s1", "master", "l4-wire3"], check=False)

    return CheckOutcome("live-reroute", not errors, measurements, errors)


CHECKS = {
    "compile": check_a1,
    "deploy": check_a2,
    "l2-exact": check_b1,
    "ipv4-lpm": check_b2,
    "acl-ternary": check_b3,
    "stateful-telemetry": check_b4,
    "live-reroute": check_b5,
}


def run_check(case: str, root: Path | None = None) -> CheckOutcome:
    base = Path.cwd() if root is None else root
    if case not in CHECKS:
        raise ValueError(f"unknown Lab 4 check case: {case}")
    return CHECKS[case](base)
