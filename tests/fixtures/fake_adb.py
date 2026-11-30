#!/usr/bin/env python3
"""Deterministic subprocess fixture, never a substitute for device acceptance."""
import json
from pathlib import Path
import shlex
import struct
import sys
import time
import zlib

base = Path(__file__).parent
args = sys.argv[1:]
if args[:1] == ["-s"]:
    args = args[2:]
if args[:1] == ["shell"]:
    args = ["shell", *shlex.split(args[1])]
with (base / "adb-calls.jsonl").open("a") as stream:
    stream.write(json.dumps(args) + "\n")
if (base / "disconnect").exists():
    print("error: device offline", file=sys.stderr)
    sys.exit(1)
if args == ["devices", "-l"]:
    print("List of devices attached\nfake:1 device product:fixture")
elif args == ["get-state"]:
    print("device")
elif args[:3] == ["shell", "dumpsys", "activity"]:
    print("mResumedActivity: ActivityRecord{a u0 fake.game/.Main t1}")
elif args[:3] == ["shell", "dumpsys", "input"]:
    print("SurfaceOrientation: 0")
elif args[:3] == ["shell", "pm", "path"]:
    print("package:/data/app/fake/base.apk")
elif args[:3] == ["shell", "dumpsys", "package"]:
    print("versionName=1")
elif args[:2] == ["exec-out", "screencap"]:
    if (base / "screenshot-fails").exists():
        print("capture failed", file=sys.stderr)
        sys.exit(1)
    if (base / "screenshot.png").exists():
        sys.stdout.buffer.write((base / "screenshot.png").read_bytes())
        sys.exit(0)
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress((b"\0" + b"\xff\xff\xff" * 16) * 16)) + chunk(b"IEND", b"")
    sys.stdout.buffer.write(png)
elif args[:2] == ["shell", "input"]:
    if (base / "slow-input").exists():
        time.sleep(5)
elif args[:1] == ["push"] and (base / "push-fails").exists():
    print("push failed", file=sys.stderr)
    sys.exit(1)
elif len(args) > 5 and args[1].startswith("CLASSPATH=") and args[2] == "app_process":
    if args[5] == "pinch":
        if (base / "slow-input").exists():
            time.sleep(5)
        if (base / "pinch-fails").exists():
            print("injection failed", file=sys.stderr)
            sys.exit(1)
        print("PINCH_OK")
    elif args[5] == "cancel":
        print("PINCH_RELEASED")
elif args[:3] == ["shell", "cmd", "package"]:
    print("fake.game/.Main")
