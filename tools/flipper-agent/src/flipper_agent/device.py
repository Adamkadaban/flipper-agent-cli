"""Transport for the USB CDC console on Unleashed. Only fixed commands go on the wire."""

import hashlib
import json
import os
import secrets
import sys
import time
from contextlib import contextmanager
from importlib.resources import files

import serial
from serial.tools.list_ports import comports

PROMPT = b"\r\n>: "
EOL = b"\r\n"
MAX_SOURCE = 8192
MAX_INPUT = 2048
MAX_OUTPUT = 32768


class DeviceError(RuntimeError):
    pass


class FramingError(DeviceError):
    pass


def _port(requested: str | None) -> str:
    devices = [
        p.device
        for p in comports()
        if (p.vid, p.pid) == (0x0483, 0x5740)
        and (p.serial_number or "").lower().startswith("flip_")
    ]
    if requested:
        devices = [p for p in devices if os.path.realpath(requested) == os.path.realpath(p)]
    if len(devices) != 1:
        raise DeviceError(f"Expected one Flipper Zero USB port, found {len(devices)}: {devices}")
    return devices[0]


class _Console:
    def __init__(self, port: serial.Serial):
        self.port = port
        self.pending = bytearray()
        self.ready = False

    def until(self, marker: bytes, timeout: float = 4, *, script: bool = False) -> bytes:
        deadline = time.monotonic() + timeout
        start = 0
        while True:
            i = self.pending.find(marker, start)
            if (i if i >= 0 else len(self.pending)) > MAX_OUTPUT:
                raise FramingError("Flipper output exceeded 32 KiB")
            if i >= 0:
                result = bytes(self.pending[:i])
                if (
                    script
                    and result.startswith(b"Running script ")
                    and not result.rstrip(b"\r\n").endswith(b"\r\nScript done!")
                    and b"\r\n---- ERROR ----\r\n" not in result
                ):
                    # A print() line can begin with the same bytes as the shell prompt.
                    start = i + len(marker)
                    continue
                del self.pending[: i + len(marker)]
                return result
            if time.monotonic() >= deadline:
                raise FramingError(f"Timed out waiting for {marker!r} from the Flipper")
            self.pending.extend(self.port.read(min(4096, max(1, self.port.in_waiting))))

    def finish(self, timeout: float = 4, *, script: bool = False) -> str:
        data = self.until(PROMPT, timeout, script=script)
        self.ready = True
        return data.decode("utf-8", errors="replace").strip("\r\n")

    def begin(self, cmd: str) -> None:
        if not self.ready:
            raise FramingError("USB console not synchronized")
        self.ready = False
        command = cmd.encode("ascii")
        self.port.write(command + b"\r")
        if self.until(EOL) != command:
            raise FramingError("Unexpected CLI echo; no further commands sent")

    def command(self, cmd: str) -> str:
        self.begin(cmd)
        return self.finish()

    def exact(self, count: int, timeout: float = 4) -> bytes:
        deadline = time.monotonic() + timeout
        while len(self.pending) < count:
            if time.monotonic() >= deadline:
                raise FramingError("Timed out inside counted USB response")
            self.pending.extend(self.port.read(min(1024, count - len(self.pending))))
        data = bytes(self.pending[:count])
        del self.pending[:count]
        return data

    def upload(self, path: str, data: bytes) -> None:
        for start in range(0, len(data), 1024):
            chunk = data[start : start + 1024]
            self.begin(f"storage write_chunk {path} {len(chunk)}")
            answer = self.until(EOL)
            if answer != b"Ready":
                raise DeviceError(f"Upload refused: {answer!r}")
            self.port.write(chunk)
            if message := self.finish():
                raise DeviceError(f"Upload failed: {message}")
        checksum = self.command(f"storage md5 {path}")
        if checksum.lower() != hashlib.md5(data, usedforsecurity=False).hexdigest():
            raise DeviceError(f"Uploaded file failed integrity check: {checksum}")


@contextmanager
def _connection(port: str | None):
    try:
        with serial.Serial(_port(port), 115200, timeout=0.1, write_timeout=2, exclusive=True) as s:
            cli = _Console(s)
            cli.finish()
            yield cli
    except serial.SerialException as exc:
        error = DeviceError(f"Flipper USB error: {exc}")
        for note in getattr(exc, "__notes__", ()):
            error.add_note(note)
        raise error from exc


def device_info(port: str | None = None) -> dict[str, str]:
    """Return firmware and API versions, not the device's UID or Bluetooth address."""
    with _connection(port) as cli:
        return _parse_info(cli.command("info device"))


def _parse_info(raw: str) -> dict[str, str]:
    allowed = {
        "hardware.model",
        "hardware.target",
        "firmware.version",
        "firmware.commit.hash",
        "firmware.api.major",
        "firmware.api.minor",
    }
    fields = {}
    for line in raw.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() in allowed:
            fields[key.strip()] = value.strip()
    if fields.get("hardware.model") != "Flipper Zero" or not fields.get("firmware.version"):
        raise DeviceError("Firmware did not return recognizable Flipper Zero version information")
    return fields


class AgentBridge:
    def __init__(self, cli: _Console, methods: list[str]):
        self._cli = cli
        self._methods = frozenset(methods)
        self._in_sync = True

    def call(self, method: str) -> dict:
        if method not in ("status", "nfc.emulate.start", "nfc.emulate.stop", "nfc.apdu.events"):
            raise ValueError(f"Unknown agent method: {method}")
        return self._request(method)

    def _request(self, method: str) -> dict:
        if not self._in_sync:
            raise FramingError("Agent session is not synchronized")
        if method not in self._methods:
            raise DeviceError(f"Installed agent plugin does not advertise {method}")
        self._in_sync = False
        self._cli.port.write(json.dumps(method).encode("ascii") + b"\n")
        try:
            reply = json.loads(self._cli.until(EOL))
        except ValueError as exc:
            raise FramingError("Invalid JSON from agent plugin") from exc
        if not isinstance(reply, dict):
            raise FramingError("Expected an object from agent plugin")
        self._in_sync = True
        if "error" in reply:
            raise DeviceError(f"Agent plugin: {reply['error']}")
        return reply

    def close(self) -> None:
        if self._in_sync:
            try:
                if self._request("exit") != {"closed": True} or self._cli.finish():
                    raise DeviceError("Bridge did not close normally")
            finally:
                self._in_sync = False


@contextmanager
def agent_bridge(port: str | None = None):
    """Keep the plugin and its radio session alive across JSON requests."""
    with _connection(port) as cli:
        cli.begin("agent")
        hello = cli.until(EOL)
        try:
            greeting = json.loads(hello)
        except ValueError as exc:
            raise DeviceError("No compatible agent plugin on this firmware") from exc
        if not isinstance(greeting, dict) or greeting.get("bridge") != 1:
            raise DeviceError("Unexpected bridge version")
        methods = greeting.get("methods")
        if (
            not isinstance(methods, list)
            or not all(isinstance(method, str) for method in methods)
            or "exit" not in methods
        ):
            raise DeviceError("Invalid bridge method list")
        bridge = AgentBridge(cli, methods)
        try:
            yield bridge
        finally:
            original = sys.exception()
            try:
                bridge.close()
            except (DeviceError, OSError) as exc:
                if original is None:
                    raise
                original.add_note(f"Bridge cleanup failed: {exc}")


def bridge_status(port: str | None = None) -> dict:
    """Query telemetry from the optional agent CLI plugin."""
    with agent_bridge(port) as bridge:
        status = bridge.call("status")
        if "free_heap_bytes" not in status:
            raise DeviceError(f"Invalid bridge status: {status!r}")
        return status


def _program(source: str, args: dict, nonce: str) -> bytes:
    if not source.strip() or len(source.encode()) > MAX_SOURCE:
        raise ValueError("Script must be nonempty and at most 8 KiB")
    if not isinstance(args, dict):
        raise ValueError("Script input must be a JSON object")
    _validate_input(args)
    encoded = json.dumps(args, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if len(encoded.encode()) > MAX_INPUT:
        raise ValueError("Script input exceeds 2 KiB")
    helper = files("flipper_agent").joinpath("result.js").read_text(encoding="utf-8")
    # mJS doesn't unescape quoted object keys. Assign keys as string values instead.
    return (
        helper + "\n" + source + f'\nprint("FZA:{nonce}:" + faEncode(main({_literal(args)}), 0));\n'
    ).encode()


def _literal(value: object) -> str:
    if isinstance(value, dict):
        pairs = ",".join(f"[{_literal(k)},{_literal(v)}]" for k, v in value.items())
        return f"faObject([{pairs}])"
    if isinstance(value, list):
        return "[" + ",".join(map(_literal, value)) + "]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _validate_input(value: object, depth: int = 0, budget: int = 128) -> int:
    if depth > 8 or budget < 1:
        raise ValueError("Script input exceeds 8 nesting levels or 128 values")
    budget -= 1
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or key in {"__p", "__proto__"}:
                raise ValueError("Unsupported input key")
            budget = _validate_input(child, depth + 1, budget)
    elif isinstance(value, list):
        for child in value:
            budget = _validate_input(child, depth + 1, budget)
    elif value is not None and not isinstance(value, (str, bool)):
        if not isinstance(value, int) or not -(2**31) <= value < 2**31:
            raise ValueError("Script numbers must be signed 32-bit integers")
    return budget


def _result(output: str, nonce: str) -> object:
    lines = output.split("\r\n")
    if "---- ERROR ----" in lines or not lines or lines[-1] != "Script done!":
        raise DeviceError(f"JavaScript did not complete: {output[:2000]}")
    prefix = f"FZA:{nonce}:"
    records = [line[len(prefix) :] for line in lines if line.startswith(prefix)]
    if len(records) != 1:
        raise DeviceError("Script must return exactly one JSON result")
    try:
        return json.loads(records[0])
    except ValueError as exc:
        raise DeviceError("main() did not return a JSON value") from exc


def run_script(source: str, args: dict, *, port: str | None = None, timeout: float = 10) -> object:
    """Upload a trusted mJS main(input), run it, collect its result and remove our file."""
    if not 0 < timeout <= 60:
        raise ValueError("Script timeout must be greater than zero and at most 60 seconds")
    nonce = secrets.token_hex(12)
    path = f"/ext/apps_data/fa-{nonce}.js"
    data = _program(source, args, nonce)
    with _connection(port) as cli:
        probe = cli.command("js")
        if "js <path>" not in probe:
            raise DeviceError(f"JavaScript runner unavailable: {probe}")
        status = cli.command(f"storage stat {path}")
        if status != "Storage error: file/dir not exist":
            raise DeviceError(f"Cannot create fresh script: {status}")
        try:
            cli.upload(path, data)
            cli.begin(f"js {path}")
            try:
                output = cli.finish(timeout, script=True)
            except FramingError as exc:
                # Only this phase is running our own JS. Never send ETX into a binary upload.
                cli.port.write(b"\x03")
                tail = bytes(cli.pending[-2048:])
                del cli.pending[: -len(PROMPT) + 1]
                cli.finish(2)
                if b"---- ERROR ----" in tail:
                    raise DeviceError(tail.decode("utf-8", errors="replace").strip()) from exc
                raise
            return _result(output, nonce)
        finally:
            error = sys.exception()
            if cli.ready:
                try:
                    message = cli.command(f"storage remove {path}")
                    if message not in ("", "Storage error: file/dir not exist"):
                        raise DeviceError(message)
                except (DeviceError, OSError) as cleanup:
                    detail = f"Could not remove temporary script {path}: {cleanup}"
                    if error is None:
                        raise DeviceError(detail) from cleanup
                    error.add_note(detail)
            elif error is not None:
                # On loss of framing another command could become file data.
                error.add_note(f"USB session lost; temporary script may remain at {path}")
