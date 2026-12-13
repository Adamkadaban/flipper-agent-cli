"""Build a test-only APK using Android SDK 35. No Gradle or network needed."""

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def build(sdk: Path, output: Path) -> None:
    src = Path(__file__).resolve().parent
    tools = sdk / "build-tools/35.0.0"
    platform = sdk / "platforms/android-35/android.jar"
    with tempfile.TemporaryDirectory(prefix="flipper-demo-reader-") as directory:
        work = Path(directory)

        def run(*cmd: str | Path) -> None:
            subprocess.run(cmd, check=True, cwd=work)

        run("javac", "--release", "8", "-classpath", platform, "-d", work, src / "Reader.java")
        # D8 consumes all classes produced by javac, including any synthetic helpers.
        with zipfile.ZipFile(work / "reader.jar", "w") as jar:
            for path in work.rglob("*.class"):
                jar.write(path, path.relative_to(work))
        run(tools / "d8", "--min-api", "26", "--lib", platform, "--output", work, "reader.jar")
        run(
            tools / "aapt2",
            "link",
            "-I",
            platform,
            "--manifest",
            src / "AndroidManifest.xml",
            "-o",
            "unsigned.apk",
        )
        with zipfile.ZipFile(work / "unsigned.apk", "a") as apk:
            apk.write(work / "classes.dex", "classes.dex")
        run(tools / "zipalign", "4", "unsigned.apk", "aligned.apk")
        run(
            "keytool",
            "-genkeypair",
            "-keystore",
            "test.p12",
            "-storepass",
            "android",
            "-keypass",
            "android",
            "-alias",
            "demo",
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-dname",
            "CN=Temporary Demo Reader",
            "-validity",
            "30",
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        run(
            tools / "apksigner",
            "sign",
            "--ks",
            "test.p12",
            "--ks-pass",
            "pass:android",
            "--v4-signing-enabled",
            "false",
            "--out",
            output,
            "aligned.apk",
        )
        run(tools / "apksigner", "verify", output)


if __name__ == "__main__":
    build(Path(os.environ["ANDROID_HOME"]).resolve(), Path(sys.argv[1]).resolve())
