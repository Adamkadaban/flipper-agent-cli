import argparse
import json
import sys
from pathlib import Path

from .device import MAX_SOURCE, DeviceError, agent_bridge, bridge_status, device_info, run_script
from .native import NativeApp, native_call


def read_script(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"Expected a regular script file: {path}")
    with path.open("rb") as f:
        source = f.read(MAX_SOURCE + 1)
    if not source.strip() or len(source) > MAX_SOURCE:
        raise ValueError("Script must be nonempty and at most 8 KiB")
    return source.decode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Headless scripting for a USB Flipper Zero")
    parser.add_argument("--port", help="Select a particular Flipper Zero USB serial port")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("info", help="Read device and firmware versions as JSON")
    commands.add_parser("status", help="Query telemetry from the optional agent-097 CLI plugin")
    commands.add_parser("bridge", help="Send JSON method strings on stdin, one per line")
    native = commands.add_parser(
        "native", help="Install an approved FAP and call a one-shot method"
    )
    native.add_argument("fap", type=Path)
    native.add_argument("--sha256", required=True, help="SHA-256 of the reviewed FAP")
    native.add_argument("--method", default="describe")
    run = commands.add_parser("run", help="Run a local mJS file defining main(input)")
    run.add_argument("script", type=Path)
    run.add_argument("--input", default="{}", help="JSON object passed to main")
    run.add_argument(
        "--timeout", type=float, default=10, help="Script time limit (0 < seconds <= 60)"
    )
    mcp = commands.add_parser("mcp", help="Serve tools over MCP stdio")
    mcp.add_argument("--script", type=Path, help="Snapshot one trusted script to expose as a tool")
    mcp.add_argument("--native", type=Path, help="Snapshot one reviewed native diagnostics FAP")
    mcp.add_argument("--sha256", help="Approved FAP digest (required with --native)")
    mcp.add_argument(
        "--native-method",
        action="append",
        default=[],
        help="Expose an additional approved FAP method",
    )
    args = parser.parse_args()
    try:
        if args.command == "mcp":
            from .server import make_server

            source = read_script(args.script) if args.script is not None else None
            if bool(args.native) != bool(args.sha256):
                raise ValueError("--native and --sha256 must be supplied together")
            app = NativeApp.load(args.native, args.sha256) if args.native else None
            make_server(args.port, source, app, tuple(args.native_method)).run(transport="stdio")
            return 0
        if args.command == "info":
            result = device_info(args.port)
        elif args.command == "bridge":
            with agent_bridge(args.port) as bridge:
                for line in sys.stdin:
                    method = json.loads(line)
                    if not isinstance(method, str):
                        raise ValueError("Expected a JSON method string")
                    print(json.dumps(bridge.call(method)), flush=True)
            return 0
        elif args.command == "status":
            result = bridge_status(args.port)
        elif args.command == "native":
            result = native_call(NativeApp.load(args.fap, args.sha256), args.method, port=args.port)
        else:
            result = run_script(
                read_script(args.script),
                json.loads(args.input),
                port=args.port,
                timeout=args.timeout,
            )
        print(json.dumps({"result": result}, ensure_ascii=True, allow_nan=False))
    except (DeviceError, OSError, ValueError, RecursionError) as exc:
        error = {"error": str(exc)}
        if notes := getattr(exc, "__notes__", None):
            error["detail"] = "; ".join(notes)
        print(json.dumps(error), file=sys.stderr)
        return 1
    return 0
