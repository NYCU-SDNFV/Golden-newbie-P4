"""Compile P4_16, manage the 2-switch BMv2 topology, and invoke simple_switch_CLI."""

from collections.abc import Iterator
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from topo import HOSTS, LINKS, SWITCHES, SwitchSpec
from . import p4cli

LOCK_FILE = Path("/run/lab4.lock")
RUN_DIR = Path("/run/lab4")
P4_SOURCE = Path("p4/switch.p4")
BUILD_DIR = Path("build")
BMV2_JSON = BUILD_DIR / "switch.json"
P4INFO_PATH = BUILD_DIR / "switch.p4info.txtpb"

CLI_ERROR_MARKERS: tuple[str, ...] = (
    "*** Unknown syntax:",
    "Invalid ",
    "Error:",
    "ERROR:",
    "Bad ",
    "Exception",
    "DUPLICATE_ENTRY",
    "CANNOT_MODIFY",
)


class Lab4RuntimeError(RuntimeError):
    """Actionable failure during P4 compilation, BMv2 deployment, or CLI control."""


def ensure_workspace_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    try:
        ws_stat = os.stat("/workspace")
        os.chown(path, ws_stat.st_uid, ws_stat.st_gid)
    except OSError:
        pass
    return path


def chown_to_workspace(path: Path) -> None:
    if not path.exists():
        return
    try:
        ws_stat = os.stat("/workspace")
        os.chown(path, ws_stat.st_uid, ws_stat.st_gid)
    except OSError:
        pass


@contextmanager
def lifecycle_lock() -> Iterator[None]:
    if sys.platform == "win32":
        yield
        return
    import fcntl

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_FILE.open("w", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def run_cmd(
    cmd: list[str],
    *,
    check: bool = True,
    timeout: float = 30.0,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        check=check,
        capture_output=True,
        text=True,
        timeout=timeout,
        input=input_text,
    )


def disable_offloads_and_ipv6(iface: str, namespace: str | None = None) -> None:
    prefix = ["ip", "netns", "exec", namespace] if namespace is not None else []
    run_cmd([*prefix, "sysctl", "-qw", f"net.ipv6.conf.{iface}.disable_ipv6=1"], check=False)
    run_cmd(
        [
            *prefix,
            "ethtool",
            "-K",
            iface,
            "rx",
            "off",
            "tx",
            "off",
            "sg",
            "off",
            "tso",
            "off",
            "gso",
            "off",
            "gro",
            "off",
        ],
        check=False,
    )


def _is_bmv2_pid(pid: int) -> bool:
    cmdline = Path(f"/proc/{pid}/cmdline")
    if not cmdline.is_file():
        return False
    try:
        raw = cmdline.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return False
    return "simple_switch" in raw


def _stop_switch_processes() -> None:
    if not RUN_DIR.is_dir():
        return
    for pid_file in sorted(RUN_DIR.glob("*.pid")):
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            pid_file.unlink(missing_ok=True)
            continue
        if _is_bmv2_pid(pid):
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and _is_bmv2_pid(pid):
                time.sleep(0.05)
            if _is_bmv2_pid(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        pid_file.unlink(missing_ok=True)


def clean_unlocked() -> None:
    _stop_switch_processes()
    run_cmd(["ip", "link", "del", "l4-wire3"], check=False)
    for extra in ("l4-s1-p3", "l4-s2-p3"):
        run_cmd(["ip", "link", "del", extra], check=False)
    for link in LINKS:
        if link.left_namespace is None:
            run_cmd(["ip", "link", "del", link.left_iface], check=False)
    for host in HOSTS.values():
        run_cmd(["ip", "netns", "del", host.namespace], check=False)
    if RUN_DIR.is_dir():
        for state_file in RUN_DIR.glob("*.json"):
            state_file.unlink(missing_ok=True)


def clean() -> None:
    with lifecycle_lock():
        clean_unlocked()


def compile_p4(root: Path | None = None) -> dict[str, object]:
    base = Path.cwd() if root is None else root
    source = base / P4_SOURCE
    out_dir = ensure_workspace_dir(base / BUILD_DIR)
    p4info = base / P4INFO_PATH
    bmv2_json = base / BMV2_JSON

    for artifact in (p4info, bmv2_json):
        artifact.unlink(missing_ok=True)

    try:
        cmd = p4cli.format_p4c_command(P4_SOURCE, BUILD_DIR, P4INFO_PATH)
    except NotImplementedError as exc:
        raise Lab4RuntimeError(str(exc)) from exc

    if not isinstance(cmd, list) or not cmd or not all(isinstance(part, str) for part in cmd):
        raise Lab4RuntimeError("format_p4c_command must return a non-empty list[str]")
    if Path(cmd[0]).name not in ("p4c", "p4c-bm2-ss"):
        raise Lab4RuntimeError(
            f"format_p4c_command must invoke p4c or p4c-bm2-ss, got {cmd[0]!r}"
        )
    if not source.is_file():
        raise Lab4RuntimeError(f"missing P4 source file: {source}")

    proc = subprocess.run(
        cmd,
        cwd=str(base),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    for built in out_dir.glob("*"):
        chown_to_workspace(built)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise Lab4RuntimeError(f"p4c exited {proc.returncode}:\n{detail}")
    if not bmv2_json.is_file():
        raise Lab4RuntimeError(f"p4c succeeded but did not produce {BMV2_JSON}")
    if not p4info.is_file():
        raise Lab4RuntimeError(f"p4c succeeded but did not produce {P4INFO_PATH}")
    return {
        "command": cmd,
        "bmv2_json": str(BMV2_JSON),
        "bmv2_json_bytes": bmv2_json.stat().st_size,
        "p4info": str(P4INFO_PATH),
        "p4info_bytes": p4info.stat().st_size,
        "compiler_stderr": proc.stderr.strip(),
    }


def run_cli_commands(
    thrift_port: int,
    commands: list[str],
    *,
    strict: bool = True,
    timeout: float = 20.0,
) -> str:
    payload = "\n".join(commands) + "\n"
    proc = run_cmd(
        ["simple_switch_CLI", "--thrift-port", str(thrift_port)],
        check=False,
        timeout=timeout,
        input_text=payload,
    )
    combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    if proc.returncode != 0:
        raise Lab4RuntimeError(
            f"simple_switch_CLI (port {thrift_port}) exited {proc.returncode}:\n{combined.strip()}"
        )
    if strict:
        for line in combined.splitlines():
            if any(marker in line for marker in CLI_ERROR_MARKERS):
                raise Lab4RuntimeError(
                    f"simple_switch_CLI rejected command on port {thrift_port}: {line.strip()}\n"
                    f"Full CLI output:\n{combined.strip()}"
                )
    return combined


def parse_cli_script(path: Path) -> list[str]:
    if not path.is_file():
        raise Lab4RuntimeError(f"CLI command file does not exist: {path}")
    commands: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        commands.append(stripped)
    return commands


def apply_cli_script(thrift_port: int, script_path: Path) -> list[str]:
    commands = parse_cli_script(script_path)
    if not commands:
        raise Lab4RuntimeError(
            f"TODO: {script_path.as_posix()} contains no simple_switch_CLI commands yet"
        )
    run_cli_commands(thrift_port, commands, strict=True)
    return commands


def _wait_switch_ready(sw: SwitchSpec, pid: int, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        if not _is_bmv2_pid(pid):
            raise Lab4RuntimeError(
                f"simple_switch {sw.name} exited during startup; inspect results/{sw.name}-bmv2.txt"
            )
        try:
            out = run_cli_commands(sw.thrift_port, ["show_tables"], strict=False, timeout=3.0)
            if "RuntimeCmd:" in out:
                return
        except Lab4RuntimeError as exc:
            last_error = str(exc)
        time.sleep(0.15)
    raise Lab4RuntimeError(
        f"simple_switch {sw.name} (Thrift {sw.thrift_port}) did not become ready: {last_error}"
    )


def deploy_unlocked(root: Path | None = None) -> dict[str, object]:
    base = Path.cwd() if root is None else root
    compile_info = compile_p4(base)
    clean_unlocked()
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    results_dir = ensure_workspace_dir(base / "results")

    # 1. Create isolated host namespaces
    for host in HOSTS.values():
        run_cmd(["ip", "netns", "add", host.namespace])
        run_cmd(["ip", "-n", host.namespace, "link", "set", "lo", "up"])
        run_cmd(
            ["ip", "netns", "exec", host.namespace, "sysctl", "-qw", "net.ipv6.conf.all.disable_ipv6=1"],
            check=False,
        )

    # 2. Create veth pairs using unique temporary peer names before moving into netns.
    # Primary link 3 passes through passive L2 wire bridge l4-wire3 so link cuts
    # can detach l4-w3-s1 without bringing BMv2's AF_PACKET socket interface DOWN.
    run_cmd(["ip", "link", "add", "l4-wire3", "type", "bridge", "stp_state", "0"])
    disable_offloads_and_ipv6("l4-wire3", None)
    run_cmd(["ip", "link", "set", "dev", "l4-wire3", "up"])

    for idx, link in enumerate(LINKS):
        if link.left_iface == "l4-s1-p3" and link.right_iface == "l4-s2-p3":
            run_cmd(["ip", "link", "add", "l4-s1-p3", "type", "veth", "peer", "name", "l4-w3-s1"])
            run_cmd(["ip", "link", "add", "l4-s2-p3", "type", "veth", "peer", "name", "l4-w3-s2"])
            for wire_port in ("l4-w3-s1", "l4-w3-s2"):
                disable_offloads_and_ipv6(wire_port, None)
                run_cmd(["ip", "link", "set", "dev", wire_port, "master", "l4-wire3"])
                run_cmd(["ip", "link", "set", "dev", wire_port, "up"])
            continue
        tmp_right = f"l4-tmp-{idx}"
        run_cmd(["ip", "link", "add", link.left_iface, "type", "veth", "peer", "name", tmp_right])
        if link.right_namespace is not None:
            run_cmd(["ip", "link", "set", tmp_right, "netns", link.right_namespace])
            run_cmd(["ip", "-n", link.right_namespace, "link", "set", tmp_right, "name", link.right_iface])
        else:
            run_cmd(["ip", "link", "set", tmp_right, "name", link.right_iface])

    # 3. Configure switch-side interfaces
    for sw in SWITCHES.values():
        for port in sw.ports:
            run_cmd(["ip", "link", "set", "dev", port.iface, "address", port.mac])
            run_cmd(["ip", "link", "set", "dev", port.iface, "mtu", "1500"])
            disable_offloads_and_ipv6(port.iface, None)
            run_cmd(["ip", "link", "set", "dev", port.iface, "up"])

    # 4. Configure host namespaces, gateways, and deterministic static ARP entries
    for host in HOSTS.values():
        ns = host.namespace
        run_cmd(["ip", "-n", ns, "link", "set", "dev", host.iface, "address", host.mac])
        run_cmd(["ip", "-n", ns, "addr", "add", host.ipv4_cidr, "dev", host.iface])
        disable_offloads_and_ipv6(host.iface, ns)
        run_cmd(["ip", "-n", ns, "link", "set", "dev", host.iface, "up"])
        run_cmd(["ip", "-n", ns, "route", "add", "default", "via", host.gateway_ip, "dev", host.iface])
        run_cmd(
            [
                "ip",
                "-n",
                ns,
                "neigh",
                "replace",
                host.gateway_ip,
                "lladdr",
                host.gateway_mac,
                "nud",
                "permanent",
                "dev",
                host.iface,
            ]
        )
        for peer_ip, peer_mac in host.static_neighbors:
            run_cmd(
                [
                    "ip",
                    "-n",
                    ns,
                    "neigh",
                    "replace",
                    peer_ip,
                    "lladdr",
                    peer_mac,
                    "nud",
                    "permanent",
                    "dev",
                    host.iface,
                ]
            )

    # 5. Launch BMv2 simple_switch instances
    switch_pids: dict[str, int] = {}
    bmv2_json = base / BMV2_JSON
    for sw in SWITCHES.values():
        log_prefix = results_dir / f"{sw.name}-bmv2"
        for old_log in results_dir.glob(f"{sw.name}-bmv2*"):
            old_log.unlink(missing_ok=True)
        cmd = [
            "simple_switch",
            "--device-id",
            str(sw.device_id),
            "--thrift-port",
            str(sw.thrift_port),
            "--log-file",
            str(log_prefix),
        ]
        for port in sw.ports:
            cmd.extend(["--interface", f"{port.port}@{port.iface}"])
        cmd.append(str(bmv2_json))

        stderr_path = results_dir / f"{sw.name}-stderr.txt"
        with stderr_path.open("w", encoding="utf-8") as err_stream:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=err_stream,
                start_new_session=True,
            )
        chown_to_workspace(stderr_path)
        (RUN_DIR / f"{sw.name}.pid").write_text(f"{proc.pid}\n", encoding="utf-8")
        _wait_switch_ready(sw, proc.pid)
        for log_file in results_dir.glob(f"{sw.name}-bmv2*"):
            chown_to_workspace(log_file)
        switch_pids[sw.name] = proc.pid

    state: dict[str, object] = {
        "deployed": True,
        "compile": compile_info,
        "switches": {
            name: {
                "pid": switch_pids[name],
                "thrift_port": sw.thrift_port,
                "ports": {str(p.port): p.iface for p in sw.ports},
            }
            for name, sw in SWITCHES.items()
        },
        "hosts": {
            name: {
                "namespace": h.namespace,
                "ipv4": h.ipv4_cidr,
                "mac": h.mac,
                "gateway": h.gateway_ip,
            }
            for name, h in HOSTS.items()
        },
    }
    (RUN_DIR / "state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return state


def deploy(root: Path | None = None) -> dict[str, object]:
    with lifecycle_lock():
        return deploy_unlocked(root)


def apply_all_cli(root: Path | None = None, *, with_acl: bool = False) -> dict[str, list[str]]:
    base = Path.cwd() if root is None else root
    applied: dict[str, list[str]] = {}
    for sw in SWITCHES.values():
        script = base / sw.base_cli
        applied[sw.base_cli] = apply_cli_script(sw.thrift_port, script)
        if with_acl and sw.acl_cli is not None:
            acl_script = base / sw.acl_cli
            applied[sw.acl_cli] = apply_cli_script(sw.thrift_port, acl_script)
    return applied


def status(root: Path | None = None) -> dict[str, object]:
    _ = root
    switches_state: dict[str, object] = {}
    for name, sw in SWITCHES.items():
        pid_file = RUN_DIR / f"{name}.pid"
        pid = 0
        running = False
        if pid_file.is_file():
            try:
                pid = int(pid_file.read_text(encoding="utf-8").strip())
                running = _is_bmv2_pid(pid)
            except (OSError, ValueError):
                running = False
        tables_out = ""
        if running:
            try:
                tables_out = run_cli_commands(sw.thrift_port, ["show_tables"], strict=False, timeout=3.0)
            except Lab4RuntimeError:
                tables_out = ""
        switches_state[name] = {
            "pid": pid,
            "running": running,
            "thrift_port": sw.thrift_port,
            "cli_responsive": "RuntimeCmd:" in tables_out,
        }
    existing_ns = run_cmd(["ip", "netns", "list"], check=False).stdout
    hosts_state: dict[str, object] = {
        name: {
            "namespace": h.namespace,
            "present": h.namespace in existing_ns,
            "ipv4": h.ipv4_cidr,
            "mac": h.mac,
            "gateway": h.gateway_ip,
        }
        for name, h in HOSTS.items()
    }
    return {
        "switches": switches_state,
        "hosts": hosts_state,
        "bmv2_json_exists": BMV2_JSON.is_file(),
        "p4info_exists": P4INFO_PATH.is_file(),
    }
