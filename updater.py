"""
RefBoard auto-update (installed copies only).

Install layout (the root is the folder the user picked in Setup, e.g. D:\\RefBoard):
    RefBoard.exe, *.dll, RefBoard.ico   launcher (updates itself from app\\<ver>\\shell)
    current.txt                         which app/runtime folders are live (+ the previous ones)
    app\\<version>\\                     code: server.py, static\\, refboard_cli.py, shell\\ …
    runtime\\<id>\\                       embedded Python + packages (shared by versions)
    data\\                              the user's boards and images — never touched by updates
    updates\\                           downloads, pending.txt (staged, applied by the launcher)

The feed is a GitHub release with the fixed tag "feed": latest.json + zips. This module only
checks and downloads; the launcher applies a staged update at its next start (with the
"RefBoard güncelleniyor" screen) and rolls back if the new version doesn't come up.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Optional

FEED_URL = "https://github.com/krstalacam/RefBoard/releases/download/feed/latest.json"
CHECK_EVERY_S = 6 * 3600


def read_kv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except Exception:
        pass
    return out


def write_kv(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(f"{k}={v}\n" for k, v in data.items() if v is not None), encoding="utf-8")
    os.replace(tmp, path)


def find_install_root(code_dir: Path) -> Optional[Path]:
    """app\\<ver>\\server.py -> the install root, or None when running from a source folder."""
    env = os.environ.get("REFBOARD_HOME")
    if env and (Path(env) / "current.txt").exists():
        return Path(env)
    root = code_dir.parent.parent
    if code_dir.parent.name == "app" and (root / "current.txt").exists():
        return root
    return None


class Updater:
    def __init__(self, root: Optional[Path], code_dir: Path):
        self.root = root
        self.code_dir = code_dir
        self.feed = os.environ.get("REFBOARD_FEED") or FEED_URL
        self.lock = threading.Lock()
        self.state = "idle"          # idle | checking | downloading | ready | error | uptodate
        self.progress = 0.0
        self.error = ""
        self.latest: dict[str, Any] = {}
        self.checked_at = 0.0
        self.just_updated: Optional[dict[str, str]] = None
        if root:
            self._read_last_result()

    # ---------- info ----------
    @property
    def installed(self) -> bool:
        return self.root is not None

    def current(self) -> dict[str, str]:
        if not self.root:
            return {"version": _source_version(self.code_dir), "sequence": "0"}
        return read_kv(self.root / "current.txt")

    def running_version(self) -> str:
        if self.installed and self.code_dir.parent.name == "app":
            return self.code_dir.name
        return self.current().get("version") or _source_version(self.code_dir)

    def pending(self) -> dict[str, str]:
        return read_kv(self.root / "updates" / "pending.txt") if self.root else {}

    def status(self) -> dict[str, Any]:
        cur = self.current()
        pend = self.pending()
        if pend:
            state = "ready"
        else:
            if self.state == "ready":
                self.state = "uptodate"
            state = self.state
        out = {
            "installed": self.installed,
            "version": self.running_version(),
            "installed_version": cur.get("version", "?"),
            "state": state,
            "progress": round(self.progress, 3),
            "error": self.error,
            "latest_version": self.latest.get("version"),
            "pending_version": pend.get("version"),
            "notes": self.latest.get("notes", ""),
            "checked_at": self.checked_at,
        }
        if self.just_updated:
            out["just_updated"] = self.just_updated
        return out

    def _read_last_result(self) -> None:
        f = self.root / "updates" / "last-result.txt"
        r = read_kv(f)
        if r:
            self.just_updated = r
            if r.get("result") == "fail" and r.get("sequence"):
                # don't download the same broken version again; the next release is tried normally
                (self.root / "updates" / "skip-sequence.txt").write_text(r["sequence"], encoding="utf-8")
            try:
                f.unlink()
            except Exception:
                pass

    # ---------- check & download ----------
    def start_background(self) -> None:
        if not self.installed:
            return
        self._cleanup_old()

        def loop():
            time.sleep(2)
            while True:
                try:
                    self.check(download=True)
                except Exception:
                    pass
                time.sleep(CHECK_EVERY_S)

        threading.Thread(target=loop, daemon=True, name="refboard-updater").start()

    def check(self, download: bool = True) -> dict[str, Any]:
        if not self.installed:
            return self.status()
        if not self.lock.acquire(blocking=False):
            return self.status()  # already checking/downloading
        try:
            self.state, self.error, self.progress = "checking", "", 0.0
            latest = json.loads(_fetch(self.feed).decode("utf-8"))
            self.latest, self.checked_at = latest, time.time()
            cur_seq = int(self.current().get("sequence") or 0)
            pend_seq = int(self.pending().get("sequence") or 0)
            try:
                skip = int((self.root / "updates" / "skip-sequence.txt").read_text(encoding="utf-8").strip())
            except Exception:
                skip = 0
            if int(latest["sequence"]) <= max(cur_seq, pend_seq, skip):
                self.state = "uptodate"
                return self.status()
            if download:
                self._download(latest)
            return self.status()
        except Exception as e:
            self.state, self.error = "error", str(e)[:300]
            return self.status()
        finally:
            self.lock.release()

    def _download(self, latest: dict[str, Any]) -> None:
        self.state = "downloading"
        root = self.root
        dl = root / "updates" / "dl"
        dl.mkdir(parents=True, exist_ok=True)
        app, rt = latest["app"], latest["runtime"]
        app_dir = root / "app" / latest["version"]
        rt_dir = root / "runtime" / rt["id"]
        parts = [(p, d) for p, d in ((app, app_dir), (rt, rt_dir)) if not (d / ".complete").exists()]
        total = sum(int(p["size"]) for p, _ in parts) or 1
        done = 0
        for part, dest in parts:
            url = _join(self.feed, part["file"])
            zpath = dl / part["file"]

            def prog(n, base=done):
                self.progress = min(0.99, (base + n) / total)

            _download_file(url, zpath, part["sha256"], prog)
            done += int(part["size"])
            _extract(zpath, dest)
            zpath.unlink(missing_ok=True)
        write_kv(root / "updates" / "pending.txt", {
            "version": latest["version"], "sequence": latest["sequence"],
            "app": f"app\\{latest['version']}", "runtime": f"runtime\\{rt['id']}",
        })
        self.progress, self.state = 1.0, "ready"

    def _cleanup_old(self) -> None:
        """Keep only the live, previous and pending app/runtime folders."""
        try:
            cur, pend = self.current(), self.pending()
            keep = {cur.get("app"), cur.get("prev_app"), pend.get("app"),
                    cur.get("runtime"), cur.get("prev_runtime"), pend.get("runtime")}
            keep = {Path(k).as_posix().lower() for k in keep if k}
            for sub in ("app", "runtime"):
                for d in (self.root / sub).glob("*"):
                    rel = f"{sub}/{d.name}".lower()
                    if d.is_dir() and rel not in keep and d.resolve() != self.code_dir.resolve():
                        shutil.rmtree(d, ignore_errors=True)
            shutil.rmtree(self.root / "updates" / "dl", ignore_errors=True)
        except Exception:
            pass


# ---------- helpers ----------
def _source_version(code_dir: Path) -> str:
    try:
        return json.loads((code_dir / "release" / "version.json").read_text(encoding="utf-8"))["version"] + "-dev"
    except Exception:
        return "dev"


def _join(feed: str, name: str) -> str:
    if "://" in feed:
        return feed.rsplit("/", 1)[0] + "/" + name
    return str(Path(feed).parent / name)


def _fetch(url: str, timeout: int = 30) -> bytes:
    if "://" not in url:
        return Path(url).read_bytes()
    req = urllib.request.Request(url, headers={"User-Agent": "RefBoard-Updater", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _download_file(url: str, dest: Path, sha256: str, on_progress) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    h = hashlib.sha256()
    n = 0
    if "://" not in url:
        src = open(url, "rb")
    else:
        src = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "RefBoard-Updater"}), timeout=60)
    with src, open(tmp, "wb") as f:
        while True:
            chunk = src.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            n += len(chunk)
            on_progress(n)
    if h.hexdigest().lower() != sha256.lower():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: indirilen dosya bozuk (sha256 tutmadı)")
    os.replace(tmp, dest)


def _extract(zpath: Path, dest: Path) -> None:
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp)
    (tmp / ".complete").write_text("ok", encoding="utf-8")
    shutil.rmtree(dest, ignore_errors=True)
    os.replace(tmp, dest)
