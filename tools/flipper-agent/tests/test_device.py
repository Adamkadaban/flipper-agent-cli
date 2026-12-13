import os
from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from flipper_agent import device


def test_fragmented_script_output_can_contain_prompt_and_unicode_line_separator():
    port = Mock()
    port.in_waiting = 1
    port.read.side_effect = [
        b"Running script test\r\n>",
        b': debug\r\nFZA:test:"a',
        '\u2028b" \r\nScript done!\r\n'.encode(),
        b"\r\n>: ",
    ]
    output = device._Console(port).finish(script=True)
    assert device._result(output, "test") == "a\u2028b"


def test_upload_requires_exact_ready_handshake():
    port = Mock()
    console = device._Console(port)
    console.ready = True
    console.pending.extend(b"storage write_chunk /test 4\r\nStorage error: access denied\r\n")
    with pytest.raises(device.DeviceError, match="access denied"):
        console.upload("/test", b"code")
    port.write.assert_called_once_with(b"storage write_chunk /test 4\r")
    assert not console.ready


def test_failed_checksum_removes_artifact_without_running(monkeypatch):
    cli = Mock(ready=True)
    cli.command.side_effect = ["js <path>", "Storage error: file/dir not exist", ""]
    cli.upload.side_effect = device.DeviceError("failed integrity check")
    monkeypatch.setattr(device, "_connection", lambda port: nullcontext(cli))
    with pytest.raises(device.DeviceError, match="integrity check"):
        device.run_script("function main() { return 1; }", {})
    cli.begin.assert_not_called()
    path = cli.upload.call_args.args[0]
    assert cli.command.call_args.args == (f"storage remove {path}",)


def test_bridge_never_sends_method_to_unknown_cli(monkeypatch):
    cli = Mock()
    cli.until.return_value = b"Command not found"
    monkeypatch.setattr(device, "_connection", lambda port: nullcontext(cli))
    with pytest.raises(device.DeviceError, match="No compatible agent plugin"):
        device.bridge_status()
    cli.port.write.assert_not_called()


def test_excessive_input_rejected_before_usb(monkeypatch):
    connect = Mock()
    monkeypatch.setattr(device, "_connection", connect)
    with pytest.raises(ValueError, match="128 values"):
        device.run_script("function main(input) { return 1; }", {"items": [None] * 127})
    connect.assert_not_called()


@pytest.mark.skipif(os.getenv("FLIPPER_TEST_USB") != "1", reason="requires an idle USB Flipper")
def test_real_device_round_trip():
    args = {'escaped"key': ["a\x00b", "caf\u00e9", "\\\n\t", False, None, -5]}
    source = 'function main(input) { print(">: diagnostic"); return input; }'
    assert device.run_script(source, args) == args
