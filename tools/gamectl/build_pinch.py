#!/usr/bin/env python3
"""Rebuild the bundled DEX helper with an existing JDK and Android SDK; no downloads."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("javac", "java", "android-jar", "d8-jar"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent / "android"
    with tempfile.TemporaryDirectory() as temporary:
        build = Path(temporary)
        subprocess.run([args.javac, "--release", "8", "-classpath", args.android_jar,
                        "-d", str(build), str(directory / "Pinch.java")], check=True)
        dex = build / "dex"
        dex.mkdir()
        subprocess.run([args.java, "-cp", args.d8_jar, "com.android.tools.r8.D8", "--min-api", "26",
                        "--lib", args.android_jar, "--output", str(dex),
                        str(build / "org" / "gamectl" / "Pinch.class")], check=True)
        with zipfile.ZipFile(directory / "pinch.jar", "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(dex / "classes.dex", "classes.dex")
    print("已生成 tools/gamectl/android/pinch.jar")


if __name__ == "__main__":
    main()
