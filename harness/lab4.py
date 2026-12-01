#!/usr/bin/env python3
"""Container-side CLI entrypoint for Lab 4 (P4 + BMv2)."""

import argparse
import json
from pathlib import Path
import sys

# Ensure repository root is importable when invoked as python3 harness/lab4.py
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness import checks, runtime  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="subcommand", required=True)

    sub.add_parser("compile", help="Compile p4/switch.p4 to build/switch.json and P4Info")
    sub.add_parser("deploy", help="Compile P4 and start s1/s2 BMv2 topology")

    apply_parser = sub.add_parser("apply-cli", help="Apply simple_switch_CLI command scripts")
    apply_parser.add_argument("--with-acl", action="store_true", help="Also apply cli/s1-acl.txt")

    status_parser = sub.add_parser("status", help="Inspect BMv2 switches and host namespaces")
    status_parser.add_argument("--json", action="store_true")

    check_parser = sub.add_parser("check", help="Run one live probe and emit JSON")
    check_parser.add_argument("case", choices=sorted(checks.CHECKS))
    check_parser.add_argument("--json", action="store_true")

    sub.add_parser("clean", help="Stop BMv2 switches and remove Lab 4 namespaces/links")

    args = parser.parse_args(argv)
    try:
        if args.subcommand == "compile":
            info = runtime.compile_p4(ROOT)
            print(json.dumps(info, indent=2))
            return 0
        if args.subcommand == "deploy":
            state = runtime.deploy(ROOT)
            print(json.dumps(state, indent=2))
            return 0
        if args.subcommand == "apply-cli":
            applied = runtime.apply_all_cli(ROOT, with_acl=bool(args.with_acl))
            print(json.dumps(applied, indent=2))
            return 0
        if args.subcommand == "status":
            st = runtime.status(ROOT)
            print(json.dumps(st, indent=2))
            return 0
        if args.subcommand == "check":
            outcome = checks.run_check(str(args.case), ROOT)
            print(json.dumps(outcome.to_dict(), sort_keys=True))
            return 0 if outcome.passed else 1
        if args.subcommand == "clean":
            runtime.clean()
            return 0
    except runtime.Lab4RuntimeError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
