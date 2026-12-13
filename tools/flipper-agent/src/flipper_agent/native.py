"""Content-addressed deployment and one-shot calls to approved native Flipper apps."""

import hashlib
import io
import json
import re
import secrets
import struct
import time
from dataclasses import dataclass
from pathlib import Path

from elftools.common.exceptions import ELFError
from elftools.elf.elffile import ELFFile

from .device import EOL, DeviceError, _connection, _Console, _parse_info

DIRECTORY = "/ext/apps_data/flipper_agent"
MISSING = "Storage error: file/dir not exist"
IDLE = "No application is running"
MAX_FAP = 512 * 1024
MAX_REPLY = 4096


@dataclass(frozen=True)
class NativeApp:
    data: bytes
    digest: str
    target: int
    api_major: int
    api_minor: int
    name: str

    @classmethod
    def load(cls, path: Path, expected_digest: str) -> "NativeApp":
        if not re.fullmatch(r"[a-fA-F0-9]{64}", expected_digest):
            raise ValueError("Supply the SHA-256 of the reviewed native app")
        if not path.is_file():
            raise ValueError("Expected a regular FAP file")
        with path.open("rb") as file:
            data = file.read(MAX_FAP + 1)
        if len(data) > MAX_FAP:
            raise ValueError("FAP exceeds 512 KiB")
        digest = hashlib.sha256(data).hexdigest()
        if digest != expected_digest.lower():
            raise ValueError("FAP SHA-256 does not match approval")
        try:
            elf = ELFFile(io.BytesIO(data))
            if elf.elfclass != 32 or not elf.little_endian or elf["e_machine"] != "EM_ARM":
                raise ValueError("Not a 32-bit little-endian ARM FAP")
            meta = elf.get_section_by_name(".fapmeta")
            if meta is None or meta["sh_size"] != 85 or meta["sh_flags"] & 0x800:
                raise ValueError("Missing or unsupported FAP manifest")
            magic, version, api, target, stack, _, name = struct.unpack_from(
                "<IIIHHI32s", meta.data()
            )
        except (ELFError, struct.error) as exc:
            raise ValueError(f"Invalid FAP: {exc}") from exc
        if (magic, version, target) != (0x52474448, 1, 7) or stack == 0:
            raise ValueError("Expected a runnable F7 application, not a plugin or other target")
        return cls(data, digest, target, api >> 16, api & 0xFFFF, name.partition(b"\0")[0].decode())

    def check_device(self, info: dict[str, str]) -> None:
        if (
            info.get("hardware.target") != str(self.target)
            or info.get("firmware.api.major") != str(self.api_major)
            or int(info.get("firmware.api.minor", -1)) < self.api_minor
        ):
            raise DeviceError(
                f"{self.name} needs target {self.target}, API {self.api_major}.{self.api_minor}; "
                f"device is {info.get('firmware.version')} API "
                f"{info.get('firmware.api.major')}.{info.get('firmware.api.minor')}"
            )


def _empty(cli: _Console, command: str) -> None:
    if msg := cli.command(command):
        raise DeviceError(f"{command} failed: {msg}")


def _cleanup_on_failure(cli: _Console, path: str, original: BaseException) -> None:
    if not cli.ready:
        original.add_note(f"USB not synchronized; check temporary file {path}")
        return
    try:
        msg = cli.command(f"storage remove {path}")
        if msg not in ("", MISSING):
            original.add_note(f"Could not remove {path}: {msg}")
    except (OSError, DeviceError) as cleanup:
        original.add_note(f"Could not remove {path}: {cleanup}")


def _install(cli: _Console, app: NativeApp, token: str) -> str:
    status = cli.command(f"storage stat {DIRECTORY}")
    if status == MISSING:
        _empty(cli, f"storage mkdir {DIRECTORY}")
    elif status != "Directory":
        raise DeviceError(f"Cannot use app directory: {status}")
    dest = f"{DIRECTORY}/{app.digest}.fap"
    status = cli.command(f"storage stat {dest}")
    if status != MISSING:
        checksum = hashlib.md5(app.data, usedforsecurity=False).hexdigest()
        if (
            status != f"File, size: {len(app.data)}b"
            or cli.command(f"storage md5 {dest}").lower() != checksum
        ):
            raise DeviceError(f"Cached FAP differs from approved bytes; refusing to run {dest}")
        return dest
    stage = f"{DIRECTORY}/{token}.part"
    if cli.command(f"storage stat {stage}") != MISSING:
        raise DeviceError("Staging path is not available")
    try:
        cli.upload(stage, app.data)
        _empty(cli, f"storage rename {stage} {dest}")
    except (OSError, DeviceError) as exc:
        _cleanup_on_failure(cli, stage, exc)
        raise
    return dest


def _reply(cli: _Console, path: str, token: str) -> object:
    stat = cli.command(f"storage stat {path}")
    match = re.fullmatch(r"File, size: ([0-9]+)b", stat)
    if not match:
        raise DeviceError(f"Native app exited without a result: {stat}")
    size = int(match[1])
    if not 0 < size <= MAX_REPLY:
        raise DeviceError(f"Native result must contain 1..{MAX_REPLY} bytes, got {size}")
    cli.begin(f"storage read {path}")
    if cli.until(EOL) != f"Size: {size}".encode():
        raise DeviceError("Native result size changed during read")
    payload = cli.exact(size)
    if cli.finish():
        raise DeviceError("Unexpected trailing data after native result")
    try:
        value = json.loads(payload)
    except (ValueError, RecursionError) as exc:
        raise DeviceError("Native app returned invalid JSON") from exc
    if not isinstance(value, dict) or value.get("v") != 1 or value.get("id") != token:
        raise DeviceError("Native response version or request ID mismatch")
    if "error" in value:
        raise DeviceError(f"Native app: {value['error']}")
    if "result" not in value:
        raise DeviceError("Native response has neither result nor error")
    return value["result"]


def validate_method(method: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", method):
        raise ValueError("Invalid native method name")
    return method


def native_call(
    app: NativeApp, method: str, *, port: str | None = None, timeout: float = 5
) -> object:
    validate_method(method)
    if not 0 < timeout <= 30:
        raise ValueError("Native timeout must be greater than zero and at most 30 seconds")
    token = secrets.token_hex(12)
    reply_path = f"{DIRECTORY}/{token}.json"
    with _connection(port) as cli:
        app.check_device(_parse_info(cli.command("info device")))
        if (state := cli.command("loader info")) != IDLE:
            raise DeviceError(f"Flipper is busy: {state}")
        binary = _install(cli, app, token)
        if cli.command(f"storage stat {reply_path}") != MISSING:
            raise DeviceError("Native result path is not available")
        _empty(cli, f"loader open {binary} {token} {method}")
        deadline = time.monotonic() + timeout
        while (state := cli.command("loader info")) != IDLE:
            if state != f'Application "{app.name}" is running' or time.monotonic() >= deadline:
                raise DeviceError(f"Loader: {state}; no app was stopped. Check {reply_path}")
            time.sleep(0.05)
        try:
            result = _reply(cli, reply_path, token)
        except (DeviceError, OSError) as exc:
            _cleanup_on_failure(cli, reply_path, exc)
            raise
        _empty(cli, f"storage remove {reply_path}")
        return result
