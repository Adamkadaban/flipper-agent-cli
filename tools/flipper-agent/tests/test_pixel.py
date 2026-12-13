import os
import secrets
import subprocess
import time

import pytest

from flipper_agent.device import agent_bridge


@pytest.mark.skipif(
    os.getenv("FLIPPER_TEST_PIXEL") != "1",
    reason="requires matching Flipper plugin and unlocked Android demo reader in contact",
)
def test_pixel_reads_public_file_over_rf():
    def adb(*args):
        return subprocess.check_output(["adb", *args], text=True, timeout=15)

    run = str(secrets.randbelow(2**31 - 1) + 1)
    with agent_bridge() as bridge:
        assert bridge.call("nfc.emulate.start")["active"]
        try:
            adb(
                "shell",
                "am",
                "start",
                "-S",
                "-W",
                "-n",
                "org.flipperagent.demoreader/.Reader",
                "--ei",
                "run",
                run,
            )
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                logs = adb("logcat", "-d", "-v", "raw", "-s", "FlipperDemoReader:I", "*:S")
                lines = [
                    line.removeprefix(run + " ")
                    for line in logs.splitlines()
                    if line.startswith(run + " ")
                ]
                if "PASS: read Flipper demo from file 1" in lines:
                    break
                if any(line.startswith(("FAIL:", "TIMEOUT:")) for line in lines):
                    break
                time.sleep(0.5)
        finally:
            assert bridge.call("nfc.emulate.stop") == {"active": False}
        trace = bridge.call("nfc.apdu.events")
        assert "PASS: read Flipper demo from file 1" in lines, {"pixel": lines, "flipper": trace}
        successful = [e["command"] for e in trace["events"] if e["sent"] and e["status"] == 0]
        assert ["SelectApplication", "ReadData"] == successful[-2:]
