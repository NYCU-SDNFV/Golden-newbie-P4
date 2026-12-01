# Lab 4 - Programmable Data Plane: P4_16 and BMv2 Runtime Control

**SDNFV (CSIC30127), 115-1 - NYCU Institute of Network Engineering**

In Labs 1 and 3, forwarding used Open vSwitch's fixed OpenFlow match fields.
In Lab 4, you define the switch pipeline itself in **P4_16 (`v1model.p4`)**,
compile it with **`p4c`**, run two **BMv2 (`simple_switch`)** switches, and
program/inspect match-action tables, ternary ACLs, counters, and stateful
registers using **`simple_switch_CLI`**.

**Grading:** there is **no in-person checkpoint or viva demo** for Lab 4.
This take-home repository submission (100-point autograder + TA review of
`REPORT.md` and `ai-usage.md`) accounts for **100%** of the Lab 4 grade.
You are encouraged to use AI coding assistants to learn P4 concepts and
`simple_switch_CLI` commands — verify every command on the live switches and
disclose your AI usage. Protected-file integrity failure gives **0/100 for
the entire lab**.

## 1. Topology and what you are building

```text
  Subnet 10.0.1.0/24                                      Subnet 10.0.3.0/24
 +--------------------+                                 +--------------------+
 | h1: 10.0.1.1/24    |--(p1)   primary p3===p3   (p1)--| h3: 10.0.3.1/24    |
 | 00:00:0a:00:01:01  |        /                 \      | 00:00:0a:00:03:01  |
 +--------------------+     +----+             +----+   +--------------------+
                            | s1 |             | s2 |
 +--------------------+     +----+             +----+   +--------------------+
 | h2: 10.0.1.2/24    |--(p2)  \                 / (p2)-| h4: 10.0.2.1/24    |
 | 00:00:0a:00:01:02  |         summary p4===p4         | 00:00:0a:00:02:01  |
 +--------------------+     Thrift 9090     Thrift 9091 +--------------------+
                            sw_id = 101     sw_id = 102   Subnet 10.0.2.0/24
```

Switch port MAC addresses (also visible in `topo/lab4_topo.py`):

| Switch | Port | Interface | Switch MAC | Connected peer |
|---|---:|---|---|---|
| `s1` (Thrift `9090`) | `1` | `l4-s1-p1` | `00:00:00:01:01:00` | `h1` (`10.0.1.1/24`, gw `10.0.1.254` -> `00:00:00:01:01:00`) |
| `s1` (Thrift `9090`) | `2` | `l4-s1-p2` | `00:00:00:01:02:00` | `h2` (`10.0.1.2/24`, gw `10.0.1.254` -> `00:00:00:01:01:00`) |
| `s1` (Thrift `9090`) | `3` | `l4-s1-p3` | `00:00:00:01:03:00` | `s2` port `3` (`00:00:00:02:03:00`) — primary `/24` link |
| `s1` (Thrift `9090`) | `4` | `l4-s1-p4` | `00:00:00:01:04:00` | `s2` port `4` (`00:00:00:02:04:00`) — `/16` summary & backup link |
| `s2` (Thrift `9091`) | `1` | `l4-s2-p1` | `00:00:00:02:01:00` | `h3` (`10.0.3.1/24`, gw `10.0.3.254` -> `00:00:00:02:01:00`) |
| `s2` (Thrift `9091`) | `2` | `l4-s2-p2` | `00:00:00:02:02:00` | `h4` (`10.0.2.1/24`, gw `10.0.2.254` -> `00:00:00:02:02:00`) |
| `s2` (Thrift `9091`) | `3` | `l4-s2-p3` | `00:00:00:02:03:00` | `s1` port `3` (`00:00:00:01:03:00`) |
| `s2` (Thrift `9091`) | `4` | `l4-s2-p4` | `00:00:00:02:04:00` | `s1` port `4` (`00:00:00:01:04:00`) |

### Part A: P4_16 V1Model pipeline (`p4/switch.p4` + `format_p4c_command`)

1. **Compiler CLI (`harness/p4cli.py` `format_p4c_command`):** construct the `p4c`
   command that compiles `p4/switch.p4` (`--target bmv2 --arch v1model --std p4-16`),
   writes P4Info to `build/switch.p4info.txtpb` (`--p4runtime-files`), and writes
   `build/switch.json` (`-o build`).
2. **Custom header, parser & deparser (`p4/switch.p4`):**
   - Define the 10-byte `sdnfv_telemetry_t` header carried when `ethernet.ether_type == 0x88b5`:
     `flow_id` (16b), `hop_count` (8b), `reserved` (8b), `last_switch_id` (32b), `next_ether_type` (16b).
   - Transition from `start` to `parse_telemetry` (`0x88b5`) or `parse_ipv4` (`0x0800`),
     and from `parse_telemetry` to `parse_ipv4` when `next_ether_type == 0x0800`.
   - Emit `hdr.ethernet`, `hdr.telemetry`, and `hdr.ipv4` in wire order in `MyDeparser`.
3. **Match-action tables, stateful externs, and checksum (`p4/switch.p4`):**
   - `dmac_exact` (`exact` on `hdr.ethernet.dst_addr`; actions `l2_forward`, `drop`, `NoAction`).
     Same-subnet frames (`h1 <-> h2`) hit `dmac_exact` and forward without decrementing TTL.
   - `ipv4_lpm` (`lpm` on `hdr.ipv4.dst_addr`; actions `ipv4_forward`, `drop`, `NoAction`).
     Frames sent to a switch gateway MAC miss `dmac_exact`; if `hdr.ipv4.isValid()`, drop
     packets with `ttl <= 1`, otherwise apply `ipv4_lpm` (`ipv4_forward` sets `egress_spec`,
     sets `ethernet.src_addr = ethernet.dst_addr`, sets `ethernet.dst_addr = dst_mac`, and
     decrements `ipv4.ttl` by 1) and recompute `hdr.ipv4.hdr_checksum` in `MyComputeChecksum`.
   - `acl_ternary` (`ternary` on `src_addr`, `dst_addr`, `protocol`; actions `acl_drop`, `NoAction`),
     applied after forwarding whenever `hdr.ipv4.isValid()` so `acl_drop` can call `mark_to_drop`.
   - Count every ingress packet in `ingress_port_counter` at index `standard_metadata.ingress_port`.
   - When `hdr.telemetry.isValid()` and the packet is forwarded (`egress_spec != 0` and `!= 511`),
     increment `hop_count`, copy `switch_id_reg[0]` into `last_switch_id`, and increment
     `telemetry_flow_counter[hdr.telemetry.flow_id & 0x00ff]`.

### Part B: Programming BMv2 with `simple_switch_CLI` (`cli/*.txt` + `harness/p4cli.py`)

1. **`cli/s1-base.txt` and `cli/s2-base.txt` (`make b1`, `make b2`, `make b4`):**
   - Clear tables (`table_clear`) so re-applying is idempotent, and set `table_set_default`.
   - Install `exact` entries in `dmac_exact` on `s1` for `h1` and `h2`.
   - Install `lpm` entries in `ipv4_lpm` on `s1` and `s2`: specific `/32` host deliveries,
     specific `/24` inter-switch routes (`10.0.3.0/24` on `s1` port 3; `10.0.1.0/24` on `s2`
     port 3), and broader `10.0.0.0/16` summary routes via port 4 (carrying `10.0.2.0/24` to `h4`).
   - Seed `switch_id_reg` index `0` to `101` on `s1` and `102` on `s2` with `register_write`.
2. **`cli/s1-acl.txt` (`make b3`):**
   - Configure `acl_ternary` using `value&&&mask` syntax and explicit integer priorities:
     allow ICMP (`1&&&0xff`) from `h2` (`10.0.1.2&&&255.255.255.255`) to `h3`
     (`10.0.3.1&&&255.255.255.255`) with `NoAction`, while dropping ICMP from the rest of
     `10.0.1.0/24` (`10.0.1.0&&&255.255.255.0`) to `h3` with `acl_drop`, leaving UDP allowed.
   - **Verify priority ordering on BMv2:** unlike OpenFlow, check whether smaller or larger
     priority integers win in `simple_switch_CLI` using `table_dump acl_ternary` and `ping`!
3. **CLI parsers & live reroute (`harness/p4cli.py` `make b4`, `make b5`):**
   - Implement `parse_register_value` and `parse_counter_packets` for `simple_switch_CLI` output.
   - Implement `build_reroute_commands`: parse the hexadecimal LPM entry handle from
     `table_dump ipv4_lpm` and emit a `table_modify ipv4_lpm ipv4_forward <handle> <mac> <port>`
     command to reroute traffic onto port 4 at runtime without recompiling or restarting `simple_switch`.

## 2. Essential P4 and `simple_switch_CLI` command reference

Start the container and practice interactively:

```sh
make pretest
make up
make compile
make deploy
make apply-cli
make cli-s1      # opens interactive simple_switch_CLI on s1 (Thrift 9090)
make cli-s2      # opens interactive simple_switch_CLI on s2 (Thrift 9091)
```

Inside `simple_switch_CLI` (`RuntimeCmd:` prompt):

| Goal | `simple_switch_CLI` command syntax |
|---|---|
| List tables & match kinds | `show_tables` |
| List actions | `show_actions` |
| Inspect a table & handles | `table_dump ipv4_lpm` / `table_dump acl_ternary` |
| Clear all entries in a table | `table_clear ipv4_lpm` |
| Set default action | `table_set_default ipv4_lpm drop` |
| Add **exact** entry | `table_add dmac_exact l2_forward 00:00:0a:00:01:01 => 1` |
| Add **LPM** entry | `table_add ipv4_lpm ipv4_forward 10.0.3.0/24 => 00:00:00:02:03:00 3` |
| Add **ternary** entry | `table_add acl_ternary acl_drop 10.0.1.0&&&255.255.255.0 10.0.3.1&&&255.255.255.255 1&&&0xff => 10` |
| Modify entry by handle | `table_modify ipv4_lpm ipv4_forward 2 00:00:00:02:04:00 4` |
| Delete entry by handle | `table_delete ipv4_lpm 2` |
| Write / read a register | `register_write switch_id_reg 0 101` / `register_read switch_id_reg 0` |
| Read / reset a counter | `counter_read ingress_port_counter 1` / `counter_reset ingress_port_counter` |

Inside `make shell`, you can also inspect host namespaces and wires directly:

```sh
ip netns exec l4-h1 ping -c 2 10.0.1.2
ip netns exec l4-h1 ping -c 2 10.0.3.1
tcpdump -nn -e -xx -i l4-s1-p3
cat results/s1-bmv2.txt
```

## 3. Report, evidence, and AI usage log

After running the checks, generate the JSON evidence summary for `REPORT.md`:

```sh
python3 tests/grade.py evidence
```

What `make report` (check R, 5 points) checks — these rules are the whole check:

- `REPORT.md` keeps all six `##` section headings, and each section has at least
  80 characters of your own text (`TODO:` lines, headings, and HTML comments do not count).
- `REPORT.md` keeps one `<!-- BEGIN EVIDENCE -->` ... `<!-- END EVIDENCE -->` block
  matching the JSON format printed by `python3 tests/grade.py evidence`. Only the
  JSON shape is checked here, so a failed functional check never costs check R's points.
- `ai-usage.md` keeps `## My verification` with at least 80 characters of your own text.
  AI coding assistants that read `AGENTS.md`, `CLAUDE.md`, or `.github/copilot-instructions.md`
  append rows to the `## Assistant log` table at the end of `ai-usage.md`; that table is
  not counted by check R. Add rows yourself if you used a browser chat that cannot edit files.

## 4. The 100-point rubric (100% of Lab 4)

| Item | Command | Points |
|---|---|---:|
| Repository layout | `make policy` | 5 |
| Protected-file integrity | `make policy` | 5 |
| Container build and startup | `make up` | 5 |
| P4 compiler and BMv2 environment | `sh tests/00_env.sh` | 0 |
| A1: P4 compile, P4Info, and parser/deparser | `make a1` | 15 |
| A2: BMv2 switch deployment and empty-table isolation | `make a2` | 5 |
| B1: exact L2 forwarding via `simple_switch_CLI` | `make b1` | 10 |
| B2: IPv4 LPM routing, TTL, checksum, and prefix precedence | `make b2` | 15 |
| B3: ternary ACL masks and priority override | `make b3` | 10 |
| B4: custom telemetry header, registers, and counters | `make b4` | 15 |
| B5: live runtime reroute via `table_dump` and `table_modify` | `make b5` | 10 |
| Report and AI disclosure | `make report` | 5 |
| Git hygiene (at least three work commits) | `make git` | 0 |

## 5. Submission, updates, and cleanup

Work only in your assigned private Classroom repository; every push to your default
branch runs the official autograder and posts a Release summary. Do not commit
`build/`, `results/`, or `captures/`. Also upload `REPORT.md` exported as a PDF to E3
if requested by the course announcement.

Use `make check-update` / `make update` if a starter update is announced, and run
`make clean` when finished.

## Sources

- [P4_16 Language Specification](https://p4.org/p4-spec/docs/P4-16-v1.2.4.html)
- [BMv2 `simple_switch` & `v1model` documentation](https://github.com/p4lang/behavioral-model/blob/main/docs/simple_switch.md)
- [P4 `p4c` compiler documentation](https://github.com/p4lang/p4c)
- [CI Lab — Introduction to P4 Programmable Data Planes (USC)](https://research.cec.sc.edu/cyberinfra/cybertraining)
