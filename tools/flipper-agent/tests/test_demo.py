import subprocess
from pathlib import Path


def test_native_demo_reader_exchanges(tmp_path):
    tests = Path(__file__).resolve().parent
    responder = tests.parents[2] / "applications/services/cli/commands/agent"
    exe = tmp_path / "demo-card"
    subprocess.run(
        [
            "cc",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            responder,
            responder / "mf_desfire.c",
            tests / "demo_card.c",
            "-o",
            exe,
        ],
        check=True,
    )
    subprocess.run([exe], check=True)
