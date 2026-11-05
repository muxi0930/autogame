"""Small persistence and process primitives for the local controller."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
import uuid


class GamectlError(Exception):
    def __init__(self, code, message, *, dispatched=False, details=None):
        super().__init__(message)
        self.code = code
        self.dispatched = dispatched
        self.details = details

    def as_dict(self):
        return {"code": self.code, "message": str(self), "details": self.details}


def now():
    return datetime.now(timezone.utc).isoformat()


def stamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", value):
        raise GamectlError("INVALID_ID", "标识只能包含字母、数字、点、横线和下划线")
    return value


def new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GamectlError("INVALID_FILE", f"无法读取 JSON: {path}: {exc}") from exc


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def append_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def read_events(path):
    if not Path(path).exists():
        return []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    events = []
    for index, line in enumerate(lines):
        try:
            events.append(json.loads(line))
        except ValueError:
            # A killed writer can leave only its last append incomplete.
            if index != len(lines) - 1:
                raise GamectlError("CORRUPT_TRACE", f"轨迹第 {index + 1} 行损坏")
    return events


@contextmanager
def file_lock(path, *, blocking=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError as exc:
            raise GamectlError("BUSY", "已有进程正在控制该设备；不要重复发起操作") from exc
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def terminate_group(process):
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=0.3)
    except subprocess.TimeoutExpired:
        pass
    # The parent may have exited while a child is still in the group.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def run_process(argv, *, timeout=15, check=None):
    if check:
        check()
    try:
        process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True)
    except OSError as exc:
        raise GamectlError("EXEC_UNAVAILABLE", str(exc)) from exc
    deadline = time.monotonic() + timeout
    try:
        while True:
            if check:
                check()
            if time.monotonic() >= deadline:
                raise GamectlError("COMMAND_TIMEOUT", "设备命令超时", dispatched=True)
            try:
                output, error = process.communicate(timeout=min(0.05, max(0.001, deadline - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                continue
    except BaseException as exc:
        terminate_group(process)
        if isinstance(exc, GamectlError):
            exc.dispatched = True
        raise
    if process.returncode:
        detail = (error or output).decode("utf-8", errors="replace").strip()
        raise GamectlError("ADB_FAILED", detail or f"exit {process.returncode}", dispatched=True)
    return output
