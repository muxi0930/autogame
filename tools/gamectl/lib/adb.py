"""ADB transport. All gameplay callers enter through Controller."""
import re
import shlex
import struct

from .common import GamectlError, run_process


class Adb:
    def __init__(self, binary="adb", device=None, *, check=None, timeout=15):
        self.binary, self.device, self.check, self.timeout = binary, device, check, timeout

    def run(self, *args):
        command = [self.binary] + (["-s", self.device] if self.device else []) + list(args)
        return run_process(command, timeout=self.timeout, check=self.check)

    def shell(self, *args):
        return self.run("shell", shlex.join(str(arg) for arg in args)).decode("utf-8", errors="replace").strip()

    def devices(self):
        lines = self.run("devices", "-l").decode().splitlines()
        return [{"device_id": parts[0], "state": parts[1], "details": " ".join(parts[2:])}
                for line in lines[1:] if len(parts := line.split()) >= 2]

    def ensure_connected(self):
        status = self.run("get-state").decode().strip()
        if status != "device":
            raise GamectlError("DEVICE_DISCONNECTED", f"设备状态为 {status}")
        return status

    def current_package(self):
        text = self.shell("dumpsys", "activity", "activities")
        matches = re.findall(r"(?:mResumedActivity|topResumedActivity|ResumedActivity)[^\n]*?\s([\w.]+)/[\w.$]+", text)
        return matches[-1] if matches else None

    def package_version(self, package):
        installed = self.shell("pm", "path", package)
        if not installed.startswith("package:"):
            raise GamectlError("PACKAGE_NOT_FOUND", f"设备未安装 {package}")
        text = self.shell("dumpsys", "package", package)
        match = re.search(r"\bversionName=([^\s]+)", text)
        return match.group(1) if match else None

    def rotation(self):
        text = self.shell("dumpsys", "input")
        match = re.search(r"SurfaceOrientation:\s*(\d)", text)
        return int(match.group(1)) if match else None

    def launch(self, package):
        result = self.shell("cmd", "package", "resolve-activity", "--brief", "-c",
                            "android.intent.category.LAUNCHER", package)
        components = re.findall(r"^[\w.]+/[\w.$]+$", result, re.MULTILINE)
        if not components or not components[-1].startswith(package + "/"):
            raise GamectlError("NO_LAUNCHER", "无法解析指定包的启动 Activity")
        result = self.shell("am", "start", "-W", "-n", components[-1])
        if "Error:" in result or "Exception" in result:
            raise GamectlError("LAUNCH_FAILED", result, dispatched=True)
        return result

    def screenshot(self):
        data = self.run("exec-out", "screencap", "-p")
        if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
            raise GamectlError("INVALID_SCREENSHOT", "ADB 未返回有效 PNG")
        width, height = struct.unpack(">II", data[16:24])
        if not width or not height or data[-8:-4] != b"IEND":
            raise GamectlError("INVALID_SCREENSHOT", "PNG 数据不完整")
        return data, width, height
