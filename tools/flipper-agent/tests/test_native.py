import hashlib
import json
import os
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

from flipper_agent import native


@pytest.fixture
def app():
    data = b"example for transport tests"
    return native.NativeApp(data, hashlib.sha256(data).hexdigest(), 7, 78, 1, "Agent Probe")


def test_unapproved_file_never_reaches_loader(tmp_path):
    fap = tmp_path / "test.fap"
    fap.write_bytes(b"not the approved build")
    with pytest.raises(ValueError, match="SHA-256"):
        native.NativeApp.load(fap, "0" * 64)
    with pytest.raises(ValueError, match="Invalid FAP"):
        native.NativeApp.load(fap, hashlib.sha256(fap.read_bytes()).hexdigest())


def test_mismatched_sdk_refused_before_any_sd_or_loader_call(app, monkeypatch):
    cli = Mock()
    cli.command.return_value = (
        "hardware.model: Flipper Zero\r\nhardware.target: 7\r\nfirmware.version: other\r\n"
        "firmware.api.major: 88\r\nfirmware.api.minor: 30"
    )
    monkeypatch.setattr(native, "_connection", lambda port: nullcontext(cli))
    with pytest.raises(native.DeviceError, match="needs target"):
        native.native_call(app, "status")
    cli.command.assert_called_once_with("info device")
    cli.upload.assert_not_called()


def test_busy_loader_is_left_untouched(app, monkeypatch):
    cli = Mock()
    cli.command.side_effect = [
        "hardware.model: Flipper Zero\r\nhardware.target: 7\r\nfirmware.version: example\r\n"
        "firmware.api.major: 78\r\nfirmware.api.minor: 1",
        'Application "Other" is running',
    ]
    monkeypatch.setattr(native, "_connection", lambda port: nullcontext(cli))
    with pytest.raises(native.DeviceError, match="busy"):
        native.native_call(app, "status")
    assert [call.args[0] for call in cli.command.call_args_list] == ["info device", "loader info"]


def test_corrupt_cached_binary_is_not_overwritten_or_executed(app):
    cli = Mock()
    cli.command.side_effect = ["Directory", f"File, size: {len(app.data)}b", "0" * 32]
    with pytest.raises(native.DeviceError, match="differs from approved"):
        native._install(cli, app, "unused")
    cli.upload.assert_not_called()


def test_failed_staging_is_never_promoted(app):
    cli = Mock(ready=True)
    cli.command.side_effect = ["Directory", native.MISSING, native.MISSING, ""]
    cli.upload.side_effect = native.DeviceError("failed integrity check")
    with pytest.raises(native.DeviceError, match="integrity check"):
        native._install(cli, app, "token")
    cmds = [call.args[0] for call in cli.command.call_args_list]
    assert not any(cmd.startswith("storage rename") for cmd in cmds)
    assert cmds[-1] == f"storage remove {native.DIRECTORY}/token.part"


def test_reply_must_match_the_request_id():
    cli = Mock()
    payload = json.dumps({"v": 1, "id": "stale", "result": "not ours"}).encode()
    cli.command.return_value = f"File, size: {len(payload)}b"
    cli.until.return_value = f"Size: {len(payload)}".encode()
    cli.exact.return_value = payload
    cli.finish.return_value = ""
    with pytest.raises(native.DeviceError, match="request ID"):
        native._reply(cli, "example.json", "current")


@pytest.mark.skipif(
    not os.getenv("FLIPPER_TEST_FAP") or not os.getenv("FLIPPER_FAP_SHA256"),
    reason="requires an idle Flipper and approved matching Agent Probe build",
)
def test_native_round_trip_on_hardware():
    app = native.NativeApp.load(
        Path(os.environ["FLIPPER_TEST_FAP"]), os.environ["FLIPPER_FAP_SHA256"]
    )
    assert native.native_call(app, "describe") == {
        "name": "Agent Probe",
        "methods": ["describe", "status"],
    }
    with pytest.raises(native.DeviceError, match="unknown method"):
        native.native_call(app, "unsupported")
    status = native.native_call(app, "status")
    assert status["free_heap_bytes"] > 0
    assert status["tick"] >= 0
