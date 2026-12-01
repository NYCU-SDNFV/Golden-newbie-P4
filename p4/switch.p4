/* -*- P4_16 -*- */
#include <core.p4>
#include <v1model.p4>

const bit<16> TYPE_IPV4 = 0x0800;
const bit<16> TYPE_TELEMETRY = 0x88b5;
const bit<9>  DROP_PORT = 511;

typedef bit<9>  egressSpec_t;
typedef bit<48> macAddr_t;
typedef bit<32> ip4Addr_t;

header ethernet_t {
    macAddr_t dst_addr;
    macAddr_t src_addr;
    bit<16>   ether_type;
}

/*
 * Custom in-band telemetry header carried when ethernet.ether_type == 0x88b5.
 * Total header width = 80 bits (10 bytes):
 *   flow_id (16b) | hop_count (8b) | reserved (8b) | last_switch_id (32b) | next_ether_type (16b)
 * When next_ether_type == 0x0800, an IPv4 header immediately follows on the wire.
 */
header sdnfv_telemetry_t {
    // TODO (A1): define flow_id (16b), hop_count (8b), reserved (8b),
    // last_switch_id (32b), and next_ether_type (16b) in wire order.
    bit<8> placeholder;
}

header ipv4_t {
    bit<4>    version;
    bit<4>    ihl;
    bit<8>    diffserv;
    bit<16>   total_len;
    bit<16>   identification;
    bit<3>    flags;
    bit<13>   frag_offset;
    bit<8>    ttl;
    bit<8>    protocol;
    bit<16>   hdr_checksum;
    ip4Addr_t src_addr;
    ip4Addr_t dst_addr;
}

struct metadata {
}

struct headers {
    ethernet_t        ethernet;
    sdnfv_telemetry_t telemetry;
    ipv4_t            ipv4;
}

parser MyParser(packet_in packet,
                out headers hdr,
                inout metadata meta,
                inout standard_metadata_t standard_metadata) {
    state start {
        packet.extract(hdr.ethernet);
        // TODO (A1): branch on hdr.ethernet.ether_type:
        //   TYPE_TELEMETRY (0x88b5) -> parse_telemetry
        //   TYPE_IPV4      (0x0800) -> parse_ipv4
        //   default                 -> accept
        transition accept;
    }

    // TODO (A1): add parse_telemetry (extract hdr.telemetry, then transition
    // to parse_ipv4 when next_ether_type == TYPE_IPV4, else accept) and
    // parse_ipv4 (extract hdr.ipv4, then accept).
}

control MyVerifyChecksum(inout headers hdr, inout metadata meta) {
    apply { }
}

control MyIngress(inout headers hdr,
                  inout metadata meta,
                  inout standard_metadata_t standard_metadata) {
    // TODO (A1/A2/B3/B4): declare externs, actions, tables, and apply logic:
    //   Externs:
    //     - counter(64, CounterType.packets) ingress_port_counter;
    //     - register<bit<32>>(1) switch_id_reg;
    //     - register<bit<32>>(256) telemetry_flow_counter;
    //   Actions:
    //     - drop()                                      -> mark_to_drop(standard_metadata)
    //     - l2_forward(egressSpec_t port)               -> set egress_spec
    //     - ipv4_forward(macAddr_t dst_mac, egressSpec_t port)
    //         -> set egress_spec, set ethernet.src_addr = ethernet.dst_addr,
    //            set ethernet.dst_addr = dst_mac, decrement ipv4.ttl by 1
    //     - acl_drop()                                  -> mark_to_drop(standard_metadata)
    //   Tables:
    //     - dmac_exact  (key: hdr.ethernet.dst_addr : exact; actions: l2_forward, drop, NoAction)
    //     - ipv4_lpm    (key: hdr.ipv4.dst_addr : lpm;       actions: ipv4_forward, drop, NoAction)
    //     - acl_ternary (key: src_addr, dst_addr, protocol : ternary; actions: acl_drop, NoAction)
    //   apply {}:
    //     1. Count every packet on ingress_port_counter at index standard_metadata.ingress_port.
    //     2. Apply dmac_exact; on a miss when hdr.ipv4.isValid(), drop if ttl <= 1 else apply ipv4_lpm.
    //     3. If hdr.ipv4.isValid(), apply acl_ternary (so ACL can override forwarding).
    //     4. If hdr.telemetry.isValid() and the packet is being forwarded (egress_spec != 0 and != DROP_PORT),
    //        increment hop_count, copy switch_id_reg[0] into last_switch_id, and increment
    //        telemetry_flow_counter[hdr.telemetry.flow_id & 0x00ff].
    apply {
        mark_to_drop(standard_metadata);
    }
}

control MyEgress(inout headers hdr,
                 inout metadata meta,
                 inout standard_metadata_t standard_metadata) {
    apply { }
}

control MyComputeChecksum(inout headers hdr, inout metadata meta) {
    apply {
        // TODO (B2): recompute hdr.ipv4.hdr_checksum with update_checksum(..., HashAlgorithm.csum16)
        // whenever hdr.ipv4.isValid(), because ipv4_forward decrements hdr.ipv4.ttl.
    }
}

control MyDeparser(packet_out packet, in headers hdr) {
    apply {
        packet.emit(hdr.ethernet);
        // TODO (A1): emit hdr.telemetry and hdr.ipv4 in wire order after hdr.ethernet.
    }
}

V1Switch(
    MyParser(),
    MyVerifyChecksum(),
    MyIngress(),
    MyEgress(),
    MyComputeChecksum(),
    MyDeparser()
) main;
