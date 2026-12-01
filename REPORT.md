# Lab 4 report

Keep the six section headings below. Cite the actual `simple_switch_CLI` commands,
`table_dump` / `register_read` / `counter_read` outputs, and packet fields observed
in your own runs.

Autograder (check R): each of the six sections below needs at least 80 characters
of your own text; lines starting with `TODO:` are instructions and do not count, so
you may delete them. Only the JSON between the EVIDENCE markers at the end is parsed.

## Pipeline architecture and header parsing

TODO: Explain your V1Model parser state machine, how 0x88b5 + IPv4 headers are extracted, and why deparser emit order matters.

## Exact versus LPM forwarding and checksum update

TODO: Compare dmac_exact and ipv4_lpm behavior, show how 10.0.3.0/24 overrides 10.0.0.0/16, and explain TTL and checksum updates.

## Ternary ACL masks and priority ordering

TODO: Show your acl_ternary CLI entries and table_dump output, and explain how &&& masks and BMv2 priority numbers behave.

## Stateful registers, counters, and in-band telemetry

TODO: Record your register_read, counter_read, and captured 0x88b5 telemetry field values, and contrast counters with registers.

## Runtime control via simple_switch_CLI and live reroute

TODO: Explain how you inspected handles with table_dump and modified ipv4_lpm at runtime to restore connectivity over port 4.

## Limitations and BMv2 target trade-offs

TODO: Discuss why BMv2 is a functional reference target rather than a performance benchmark, and note limitations of this pipeline.

## Evidence claims

After running the checks, paste the output of `python3 tests/grade.py evidence`
here. The autograder checks only the JSON format.

<!-- BEGIN EVIDENCE -->
```json
{}
```
<!-- END EVIDENCE -->
