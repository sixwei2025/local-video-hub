#!/usr/bin/env python3
"""Cross-platform launcher for 本地视频中心 (Windows / macOS / Linux, port 8765)."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PORT = int(os.environ.get("VIDEO_HUB_PORT", "8765"))


def _listening(host: str, port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def _venv_python() -> Path | None:
    for rel in (
        Path(".venv") / "Scripts" / "python.exe",
        Path(".venv") / "bin" / "python",
    ):
        cand = ROOT / rel
        if cand.is_file():
            return cand
    return None


def _ensure_first_run() -> str:
    cfg = ROOT / "config.json"
    example = ROOT / "config.example.json"
    if not cfg.is_file() and example.is_file():
        shutil.copy2(example, cfg)
        print("已从 config.example.json 生成 config.json，可按需修改 scan_roots / output_dirs。")

    vpy = _venv_python()
    if vpy is not None:
        return str(vpy)

    # Check if uvicorn is already available in current interpreter
    has_uvicorn = (
        subprocess.run(
            [sys.executable, "-c", "import uvicorn, fastapi"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )
    if has_uvicorn:
        return sys.executable

    req = ROOT / "requirements.txt"
    if req.is_file():
        print("首次运行：创建 .venv 并安装依赖…")
        subprocess.check_call([sys.executable, "-m", "venv", str(ROOT / ".venv")])
        vpy = _venv_python()
        if vpy is not None:
            subprocess.check_call([str(vpy), "-m", "pip", "install", "-U", "pip"])
            subprocess.check_call([str(vpy), "-m", "pip", "install", "-r", str(req)])
            return str(vpy)
    return sys.executable


def main() -> int:
    os.chdir(ROOT)
    DATA.mkdir(parents=True, exist_ok=True)
    if _listening("127.0.0.1", PORT):
        print(f"已在运行：http://127.0.0.1:{PORT}")
        return 0

    py = _ensure_first_run()
    cmd = [py, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(PORT)]
    if "--foreground" in sys.argv:
        return subprocess.call(cmd)

    log_file = open(DATA / "server.log", "ab")
    kw: dict = {
        "stdout": log_file,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
        "cwd": str(ROOT),
    }
    if sys.platform == "win32":
        kw["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
    else:
        kw["start_new_session"] = True

    proc = subprocess.Popen(cmd, **kw)
    (DATA / "server.pid").write_text(str(proc.pid), encoding="utf-8")
    for _ in range(12):
        if _listening("127.0.0.1", PORT):
            break
        time.sleep(0.25)
    print(f"已启动：http://127.0.0.1:{PORT}（PID {proc.pid}，日志：{DATA / 'server.log'}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
