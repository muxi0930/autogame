"""Explicit opt-in real-device observation stability check; never sends touch input."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.gamectl.lib.common import GamectlError, write_json
from tools.gamectl.lib.controller import Controller
from tools.gamectl.lib.evaluation import distribution


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", required=True)
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    args = parser.parse_args()
    if args.count <= 0:
        parser.error("count must be positive")
    controller = Controller(args.root)
    state = controller.sessions.load(args.session)
    durations = []
    error = None
    last = None
    try:
        for index in range(args.count):
            start = time.monotonic()
            last = controller.observe(args.session)
            durations.append((time.monotonic() - start) * 1000)
            if (index + 1) % 10 == 0:
                print(json.dumps({"event": "progress", "completed": index + 1}), flush=True)
    except GamectlError as exc:
        error = exc.as_dict()
    summary = {"device_id": state["device_id"], "session_id": args.session,
               "requested": args.count, "completed": len(durations), "touch_inputs": 0,
               "latency": distribution(durations), "error": error, "last_observation": last,
               "scope": "真实设备连续截图与元数据采集；不代表连续输入或游戏任务成功"}
    path = controller.sessions.trace_dir(state) / "device-observations.json"
    write_json(path, summary)
    print(json.dumps({"event": "result", "path": controller.sessions.reference(path), **summary}, ensure_ascii=False), flush=True)
    return 1 if error else 0


if __name__ == "__main__":
    sys.exit(main())
