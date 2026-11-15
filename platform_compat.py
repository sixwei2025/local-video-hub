"""Cross-platform OS utilities for video-hub and article-hub (Windows / macOS / Linux)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Callable

try:
    import fcntl  # type: ignore
except ImportError:  # Windows
    fcntl = None  # type: ignore

try:
    import msvcrt  # type: ignore
except ImportError:
    msvcrt = None  # type: ignore


_THREAD_LOCKS: dict[str, threading.RLock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def _thread_lock_for(path: str) -> threading.RLock:
    key = os.path.abspath(path)
    with _THREAD_LOCKS_GUARD:
        lk = _THREAD_LOCKS.get(key)
        if lk is None:
            lk = threading.RLock()
            _THREAD_LOCKS[key] = lk
        return lk


def find_bin(name: str, extra_candidates: list[str] | None = None) -> str:
    """Locate an executable on Windows, macOS, or Linux without hardcoding Homebrew."""
    found = shutil.which(name)
    if found:
        return found

    candidates: list[str] = list(extra_candidates or [])
    if sys.platform == "win32":
        exe = name if name.lower().endswith(".exe") else f"{name}.exe"
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        lad = os.environ.get("LOCALAPPDATA", "")
        pd = os.environ.get("ProgramData", r"C:\ProgramData")
        candidates.extend([
            rf"C:\ffmpeg\bin\{exe}",
            os.path.join(pf, "ffmpeg", "bin", exe),
            os.path.join(pf86, "ffmpeg", "bin", exe),
            os.path.join(lad, "Microsoft", "WinGet", "Links", exe) if lad else "",
            os.path.join(pd, "chocolatey", "bin", exe),
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            f"/opt/homebrew/bin/{name}",
            f"/usr/local/bin/{name}",
            f"/usr/bin/{name}",
        ])
    else:
        candidates.extend([f"/usr/local/bin/{name}", f"/usr/bin/{name}"])

    for cand in candidates:
        if cand and os.path.isfile(cand):
            return cand
    return name


def find_venv_python(root: Path | None = None) -> str:
    """Return virtualenv Python across .venv/venv Scripts (Windows) and bin (POSIX)."""
    bases = [root] if root else []
    for base in bases:
        for venv_dir in (".venv", "venv"):
            for rel in (
                os.path.join(venv_dir, "Scripts", "python.exe"),
                os.path.join(venv_dir, "bin", "python"),
            ):
                p = base / rel
                if p.is_file():
                    return str(p)
    return sys.executable or find_bin("python3")


def find_venv_tool(root: Path, name: str) -> str:
    """Resolve a CLI binary inside .venv (yt-dlp, uvicorn, etc.) or system PATH."""
    for rel in (
        os.path.join(".venv", "Scripts", f"{name}.exe"),
        os.path.join(".venv", "Scripts", name),
        os.path.join(".venv", "bin", name),
    ):
        p = root / rel
        if p.is_file():
            return str(p)
    return find_bin(name)


def find_chrome_bin() -> str:
    """Find Google Chrome / Chromium / Edge across Windows, macOS, and Linux."""
    env_chrome = os.environ.get("CHROME_BIN", "").strip()
    if env_chrome and os.path.isfile(env_chrome):
        return env_chrome

    for cmd in ("google-chrome", "chrome", "chromium", "chromium-browser", "msedge"):
        hit = shutil.which(cmd)
        if hit:
            return hit

    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        lad = os.environ.get("LOCALAPPDATA", "")
        cands = [
            os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(lad, "Google", "Chrome", "Application", "chrome.exe") if lad else "",
            os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
    elif sys.platform == "darwin":
        cands = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    else:
        cands = [
            "/usr/bin/google-chrome",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/snap/bin/chromium",
        ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


def is_subpath(child: str, root: str) -> bool:
    """Case- and separator-safe path containment check (handles Windows backslashes & drives)."""
    if not child or not root:
        return False
    rp = os.path.normcase(os.path.realpath(child))
    rr = os.path.normcase(os.path.realpath(root))
    try:
        return os.path.commonpath([rp, rr]) == rr
    except ValueError:
        return False


def norm_match_path(path: str) -> str:
    """Normalize OS separators to forward slashes before matching portable config regexes."""
    return (path or "").replace("\\", "/")


class FileLock:
    """Cross-platform exclusive file lock (fcntl on POSIX, msvcrt on Windows) + thread lock."""

    def __init__(self, lock_path: str | Path, timeout: float = 30.0):
        self.path = Path(lock_path)
        self.timeout = timeout
        self._tlock = _thread_lock_for(str(self.path))
        self._f = None

    def __enter__(self):
        self._tlock.acquire()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._f = open(self.path, "a+b")
            if fcntl is not None:
                fcntl.flock(self._f.fileno(), fcntl.LOCK_EX)
            elif msvcrt is not None:
                self._f.seek(0, os.SEEK_END)
                if self._f.tell() == 0:
                    self._f.write(b"\0")
                    self._f.flush()
                deadline = time.monotonic() + self.timeout
                while True:
                    try:
                        self._f.seek(0)
                        msvcrt.locking(self._f.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError(f"等待文件锁超时：{self.path}")
                        time.sleep(0.05)
        except Exception:
            if self._f is not None:
                try:
                    self._f.close()
                except Exception:
                    pass
                self._f = None
            self._tlock.release()
            raise
        return self

    def __exit__(self, *args):
        try:
            if self._f is not None:
                if fcntl is not None:
                    fcntl.flock(self._f.fileno(), fcntl.LOCK_UN)
                elif msvcrt is not None:
                    try:
                        self._f.seek(0)
                        msvcrt.locking(self._f.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
                self._f.close()
                self._f = None
        finally:
            self._tlock.release()


def _trash_windows(path: str) -> tuple[bool, str]:
    """Move file to Windows Recycle Bin using Shell API, with PowerShell fallback."""
    win_path = os.path.normpath(os.path.abspath(path))
    try:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", ctypes.c_uint),
                ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", ctypes.c_wchar_p),
            ]

        op = SHFILEOPSTRUCTW()
        op.wFunc = 3  # FO_DELETE
        op.pFrom = win_path + "\0\0"
        op.fFlags = 0x0040 | 0x0010 | 0x0004  # FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if rc == 0 and not os.path.exists(win_path):
            return True, ""
    except Exception:
        pass

    ps_path = win_path.replace("'", "''")
    cmd = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "Add-Type -AssemblyName Microsoft.VisualBasic; "
        f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('{ps_path}', 'OnlyErrorDialogs', 'SendToRecycleBin')",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if r.returncode == 0 and not os.path.exists(win_path):
        return True, ""
    return False, (r.stderr or "Windows 回收站未完成").strip()[:120]


def _trash_linux(path: str) -> tuple[bool, str]:
    """Move file to FreeDesktop Trash via gio, kioclient5, or Trash spec directory."""
    gio = shutil.which("gio")
    if gio:
        r = subprocess.run([gio, "trash", path], capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and not os.path.exists(path):
            return True, ""
    kio = shutil.which("kioclient5") or shutil.which("kioclient")
    if kio:
        r = subprocess.run([kio, "move", path, "trash:/"], capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and not os.path.exists(path):
            return True, ""
    # Pure-Python FreeDesktop.org Trash fallback
    try:
        xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        trash_dir = Path(xdg) / "Trash"
        files_dir = trash_dir / "files"
        info_dir = trash_dir / "info"
        files_dir.mkdir(parents=True, exist_ok=True)
        info_dir.mkdir(parents=True, exist_ok=True)
        src = Path(path)
        name = src.name
        dst = files_dir / name
        idx = 1
        while dst.exists() or (info_dir / f"{dst.name}.trashinfo").exists():
            dst = files_dir / f"{src.stem}_{idx}{src.suffix}"
            idx += 1
        del_ts = time.strftime("%Y-%m-%dT%H:%M:%S")
        info_path = info_dir / f"{dst.name}.trashinfo"
        info_path.write_text(
            f"[Trash Info]\nPath={urllib.parse.quote(os.path.abspath(path))}\nDeletionDate={del_ts}\n",
            encoding="utf-8",
        )
        shutil.move(path, str(dst))
        return True, ""
    except Exception as e:
        return False, f"Linux 回收站移动失败：{str(e)[:100]}"


def trash_single(path: str) -> tuple[bool, str]:
    """Send a single file to the OS trash/recycle bin safely."""
    try:
        import send2trash  # type: ignore

        send2trash.send2trash(path)
        if not os.path.exists(path):
            return True, ""
    except ImportError:
        pass
    except Exception:
        pass

    if sys.platform == "darwin":
        esc = path.replace("\\", "\\\\").replace('"', '\\"')
        r = subprocess.run(
            ["osascript", "-e", f'tell application "Finder" to delete (POSIX file "{esc}")'],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if r.returncode == 0 and not os.path.exists(path):
            return True, ""
        return False, (r.stderr or "Finder 未完成").strip()[:120]
    if sys.platform == "win32":
        return _trash_windows(path)
    return _trash_linux(path)


def trash_paths(
    paths: list[str],
    under_root_fn: Callable[[str], bool] | None = None,
) -> tuple[list[str], list[tuple[str, str]]]:
    """Cross-platform safe trash helper returning (trashed_ok, failed_tuples)."""
    ok: list[str] = []
    bad: list[tuple[str, str]] = []
    for p in paths:
        if not os.path.exists(p):
            bad.append((p, "文件不存在"))
            continue
        if under_root_fn and not under_root_fn(p):
            bad.append((p, "不在扫描目录内，拒绝删除"))
            continue
        done, reason = trash_single(p)
        if done:
            ok.append(p)
        else:
            bad.append((p, reason or "移入回收站失败"))
    return ok, bad


def reveal_path(path: str) -> bool:
    """Open OS file manager and highlight/open the file across macOS, Windows, and Linux."""
    if not path:
        return False
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
            return True
        if sys.platform == "win32":
            win_p = os.path.normpath(os.path.abspath(path))
            subprocess.Popen(["explorer", f"/select,{win_p}"])
            return True
        opener = shutil.which("xdg-open")
        if opener:
            target = str(Path(path).resolve().parent) if os.path.isfile(path) else path
            subprocess.Popen([opener, target])
            return True
    except Exception:
        return False
    return False


def process_running(pattern: str) -> str:
    """Check if a matching process command line is running (pgrep on POSIX, WMI on Windows)."""
    if sys.platform == "win32":
        try:
            rx = re.compile(pattern)
            r = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "Get-CimInstance Win32_Process | Select-Object -ExpandProperty CommandLine",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            hits = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip() and rx.search(ln)]
            return "\n".join(hits)
        except Exception:
            return ""
    pgrep = shutil.which("pgrep")
    if pgrep:
        try:
            return subprocess.run([pgrep, "-f", pattern], capture_output=True, text=True, timeout=5).stdout.strip()
        except Exception:
            return ""
    try:
        rx = re.compile(pattern)
        r = subprocess.run(["ps", "-ax", "-o", "command="], capture_output=True, text=True, timeout=5)
        return "\n".join(ln.strip() for ln in (r.stdout or "").splitlines() if rx.search(ln))
    except Exception:
        return ""
