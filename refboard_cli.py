#!/usr/bin/env python3
"""
RefBoard CLI — AI agent & power-user interface for RefBoard Studio.

Talks to the live RefBoard server, so every change is recorded in history,
is undoable and live-syncs to the open app window. Starts the server itself
when it is not running.

  python refboard_cli.py projects
  python refboard_cli.py board -p baslangic
  python refboard_cli.py pin-search "zen garden" -n 8 --random
  python refboard_cli.py batch ops.json -p baslangic
  python refboard_cli.py snapshot preview.png -p baslangic
  python refboard_cli.py lint -p baslangic

`-p/--project`, `--json` and `--actor` work before or after the subcommand.
Full guide: AGENT_GUIDE.md
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    import requests  # in RefBoard's own runtime; a copy in a skill folder may run on a bare Python
except ImportError:
    requests = None

BASE_DIR = Path(__file__).resolve().parent


def _read_location() -> dict:
    """refboard.json: written by the server next to the CLI copy it puts in each agent's skill folder
    (some agent shells can't see the install folder, but they always see their skills)."""
    try:
        # utf-8-sig: Windows PowerShell 5 writes a BOM when someone edits the file by hand.
        info = json.loads((BASE_DIR / "refboard.json").read_text(encoding="utf-8-sig"))
        return info if isinstance(info, dict) and info.get("app") == "refboard" else {}
    except Exception:
        return {}


LOCATION = _read_location()


def _find_home() -> Path:
    # Installed: app\<ver>\refboard_cli.py, data lives in the install root next to current.txt.
    if BASE_DIR.parent.name == "app" and (BASE_DIR.parent.parent / "current.txt").exists():
        return BASE_DIR.parent.parent
    home = Path(LOCATION["home"]) if LOCATION.get("home") else None
    try:
        if home and (home / "data").is_dir():
            return home
    except OSError:
        pass
    return BASE_DIR


HOME_DIR = _find_home()
# File paths shown to the agent: the real install even when this shell can't see it (a copy in a
# skill folder) — the agent's own file tools often can.
DATA_HOME = HOME_DIR if HOME_DIR != BASE_DIR or not LOCATION.get("home") else Path(LOCATION["home"])
ASSETS_DIR = DATA_HOME / "data" / "assets"
RUNTIME_FILE = HOME_DIR / "data" / "runtime.json"


class _ConnectionError(Exception):
    pass


class _Response:
    def __init__(self, status: int, headers, body: bytes):
        self.status_code = status
        self.headers = headers
        self.content = body

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 400

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content.decode("utf-8"))


def _multipart(data: dict | None, files: list) -> tuple[bytes, str]:
    import uuid
    boundary = f"----refboard{uuid.uuid4().hex}"
    out = bytearray()
    for k, v in (data or {}).items():
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode("utf-8")
    for field, (name, content) in files:
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{name}\"\r\n"
                "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8")
        out += (content if isinstance(content, bytes) else content.read()) + b"\r\n"
    out += f"--{boundary}--\r\n".encode("utf-8")
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def _http(method: str, url: str, *, timeout: float = 30, headers: dict | None = None,
          params: dict | None = None, json: dict | list | None = None, data: dict | None = None,
          files: list | None = None) -> _Response:
    """One HTTP request with `requests` when present, else the standard library (same behaviour)."""
    import urllib.parse
    # Percent-encode like requests does, so a wrong id such as `-p "Yeşil Gezegen"` gets the server's
    # 404 message on both paths instead of a urllib InvalidURL traceback.
    url = urllib.parse.quote(url, safe="!#$%&'()*+,/:;=?@[]~")
    if requests is not None:
        try:
            r = requests.request(method, url, timeout=timeout, headers=headers, params=params,
                                 json=json, data=data, files=files)
        except requests.ConnectionError as e:
            raise _ConnectionError(str(e)) from e
        return _Response(r.status_code, r.headers, r.content)

    import json as _json
    import urllib.error
    import urllib.request
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(
            {k: v for k, v in params.items() if v is not None}, doseq=True)
    hdrs = dict(headers or {})
    body = None
    if files:
        body, hdrs["Content-Type"] = _multipart(data, files)
    elif json is not None:
        body = _json.dumps(json, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    elif data:
        body = urllib.parse.urlencode(data).encode("utf-8")
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the server is local: no proxy
    try:
        with opener.open(req, timeout=timeout) as r:
            return _Response(r.status, r.headers, r.read())
    except urllib.error.HTTPError as e:
        return _Response(e.code, e.headers, e.read())
    except (urllib.error.URLError, ConnectionError) as e:
        raise _ConnectionError(str(e)) from e

# Make Turkish output safe on cp1254/cp437 Windows consoles.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _resolve_base_url() -> str:
    env_url = os.environ.get("REFBOARD_URL")
    if env_url:
        return env_url.rstrip("/")
    try:
        info = json.loads(RUNTIME_FILE.read_text(encoding="utf-8-sig"))
        url = (info.get("url") or "").strip().rstrip("/")
        if url:
            return url
    except Exception:
        pass
    return (LOCATION.get("url") or "http://127.0.0.1:8765").strip().rstrip("/")


BASE_URL = _resolve_base_url()


def _die(msg: str, code: int = 1):
    sys.stderr.write(f"HATA: {msg}\n")
    sys.exit(code)


def _health_ok(url: str) -> bool:
    try:
        r = _http("GET", f"{url}/api/health", timeout=1.5)
        return r.ok and r.json().get("app") == "refboard"
    except Exception:
        return False


def _current_server_target() -> tuple[Path, Path]:
    """Return (python_exe, app_dir) for the live version when installed, else this folder."""
    py = Path(sys.executable)
    app_dir = BASE_DIR
    try:  # a copy in a skill folder: the server that wrote refboard.json
        loc_app = Path(LOCATION["app_dir"]) if LOCATION.get("app_dir") else None
        if loc_app and (loc_app / "server.py").exists():
            app_dir = loc_app
            loc_py = Path(LOCATION["python"]) if LOCATION.get("python") else None
            if loc_py and loc_py.exists():
                py = loc_py
    except OSError:
        pass
    cur_file = HOME_DIR / "current.txt"
    if HOME_DIR != BASE_DIR and cur_file.exists():
        cur = {}
        try:
            for line in cur_file.read_text(encoding="utf-8").splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    cur[k.strip()] = v.strip()
        except Exception:
            cur = {}
        cand_app = HOME_DIR / cur.get("app", "") if cur.get("app") else None
        cand_rt = HOME_DIR / cur.get("runtime", "") if cur.get("runtime") else None
        if cand_app and (cand_app / "server.py").exists():
            app_dir = cand_app
        if cand_rt and (cand_rt / "python.exe").exists():
            py = cand_rt / "python.exe"
    pyw = py.with_name("pythonw.exe")
    return (pyw if pyw.exists() else py), app_dir


def _start_server() -> None:
    """Starts server.py detached and waits until it answers (max ~15s)."""
    global BASE_URL
    exe_path, app_dir = _current_server_target()
    if not (app_dir / "server.py").exists():
        # A copy in a skill folder whose shell can't see the install folder: it can't start the server.
        _die(f"RefBoard sunucusuna bağlanılamadı ({BASE_URL}) ve bu kopya sunucuyu başlatamıyor "
             "(kurulum klasörü görünmüyor). Kullanıcıdan RefBoard uygulamasını açmasını isteyin.", 2)
    flags = 0
    if os.name == "nt":
        flags = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
    sys.stderr.write("Bilgi: RefBoard sunucusu kapalıydı, başlatılıyor...\n")
    env = os.environ.copy()
    if HOME_DIR != BASE_DIR:
        env["REFBOARD_HOME"] = str(HOME_DIR)
    subprocess.Popen(
        [str(exe_path), str(app_dir / "server.py")],
        cwd=str(app_dir),
        env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )
    deadline = time.time() + 15
    while time.time() < deadline:
        time.sleep(0.3)
        cand = _resolve_base_url()
        if _health_ok(cand):
            BASE_URL = cand
            return
    _die("Sunucu 15 sn içinde başlamadı. 'python server.py' ile elle başlatıp hatayı kontrol edin.", 2)


_AGENT_PROCS = (("claude", "claude"), ("antigravity", "gemini"), ("gemini", "gemini"),
                ("codex", "codex"), ("kiro", "kiro"), ("cursor", "cursor"), ("windsurf", "windsurf"))
# Shells/runtimes between the agent and this script: never the agent itself.
_NOT_AGENT = {"python.exe", "pythonw.exe", "py.exe", "uv.exe", "cmd.exe", "powershell.exe", "pwsh.exe",
              "bash.exe", "sh.exe", "zsh.exe", "env.exe", "conhost.exe", "openconsole.exe",
              "windowsterminal.exe", "wsl.exe", "node.exe", "bun.exe", "deno.exe"}


def _parent_exe_names(limit: int = 12) -> list[str]:
    """Executable names of this process's ancestors (Windows), nearest first."""
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        class PE(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

        k = ctypes.windll.kernel32
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        snap = k.CreateToolhelp32Snapshot(0x2, 0)
        procs = {}
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            procs[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile.lower())
            ok = k.Process32NextW(snap, ctypes.byref(e))
        k.CloseHandle(snap)
        names, pid = [], os.getpid()
        for _ in range(limit):
            parent = procs.get(pid, (0, ""))[0]
            if not parent or parent not in procs or parent == pid:
                break
            names.append(procs[parent][1])
            pid = parent
        return names
    except Exception:
        return []


def _detect_actor() -> str:
    """Who is driving the CLI: REFBOARD_ACTOR, else the agent's env marker, else the agent
    app found among the parent processes (e.g. Antigravity.exe, claude.exe)."""
    if os.environ.get("REFBOARD_ACTOR"):
        return os.environ["REFBOARD_ACTOR"].strip() or "agent"
    if os.environ.get("CLAUDECODE"):
        return "claude"
    keys = [k.upper() for k in os.environ]
    if any(k.startswith("ANTIGRAVITY") for k in keys):
        return "gemini"
    if os.environ.get("GEMINI_CLI") or any(k.startswith("GEMINI_CLI") for k in keys):
        return "gemini"
    if any(k.startswith("CODEX_") for k in keys):
        return "codex"
    parents = _parent_exe_names()
    for exe in parents:
        for needle, actor in _AGENT_PROCS:
            if needle in exe:
                return actor
    # Agents that introduced themselves with `register` (see data/agent_registry.json).
    try:
        reg = json.loads((DATA_HOME / "data" / "agent_registry.json").read_text(encoding="utf-8"))["agents"]
        for exe in parents:
            for actor, rec in reg.items():
                if rec.get("exe") and rec["exe"] == exe:
                    return actor
    except Exception:
        pass
    return "agent"


def _agent_exe() -> str:
    """The nearest parent program that isn't a shell or runtime: the agent app itself."""
    for exe in _parent_exe_names():
        if exe in ("explorer.exe", "services.exe", "svchost.exe"):
            break
        if exe not in _NOT_AGENT:
            # a known agent app is recognised anyway; don't tie it to another name
            return "" if any(n in exe for n, _ in _AGENT_PROCS) else exe
    return ""


ACTOR = _detect_actor()


def _req(method: str, path: str, **kwargs) -> dict:
    timeout = kwargs.pop("timeout", 30)
    for attempt in (0, 1):
        try:
            headers = {**kwargs.pop("headers", {}), "X-RefBoard-Client": f"cli:{ACTOR}"}
            r = _http(method, f"{BASE_URL}{path}", timeout=timeout, headers=headers, **kwargs)
            break
        except _ConnectionError:
            if attempt == 1 or os.environ.get("REFBOARD_URL"):
                _die(f"RefBoard sunucusuna bağlanılamadı ({BASE_URL}).", 2)
            if _health_ok(BASE_URL):
                # The server is up: the connection dropped mid-request. Starting a second server or
                # resending could apply a write twice, so stop and let the agent check.
                _die(f"Bağlantı istek sırasında koptu ({method} {path}); sunucu çalışıyor. "
                     "İşlem uygulanmış olabilir: tekrar etmeden önce durumu kontrol edin.", 2)
            _start_server()
    if not r.ok:
        detail = r.text
        try:
            detail = r.json().get("detail", detail)
        except Exception:
            pass
        if isinstance(detail, list):  # FastAPI validation errors
            detail = "; ".join(
                f"{'.'.join(str(x) for x in d.get('loc', [])[1:])}: {d.get('msg', '')}" for d in detail
            )
        _die(f"({r.status_code}) {detail}")
    if r.headers.get("content-type", "").startswith("application/json"):
        return r.json()
    return {"bytes": r.content, "headers": r.headers}


def _emit(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=1))


def _project(args) -> str:
    pid = getattr(args, "project", None) or os.environ.get("REFBOARD_PROJECT")
    if pid:
        return pid
    # No -p: refuse rather than guess, and show the list so the agent can pick in one go.
    _die("Proje belirtilmedi: -p <proje_id> ekleyin. Projeler (son kullanılan üstte):\n"
         + "\n".join(_project_lines(_req("GET", "/api/projects"))))


def _print_warnings(warnings: list[str]) -> None:
    for w in warnings:
        print(f"UYARI: {w}")


# --- read commands ---

def _ago(iso: str) -> str:
    from datetime import datetime, timezone
    if not iso:
        return "bilinmiyor"
    try:
        s = (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds()
    except Exception:
        return "?"
    if s < 90:
        return "az önce"
    if s < 3600:
        return f"{int(s // 60)} dk önce"
    if s < 86400:
        return f"{int(s // 3600)} sa önce"
    return f"{int(s // 86400)} gün önce"


def _project_lines(res: dict) -> list[str]:
    """One line per project, most recently used first; marks the one open in the app."""
    open_id = res.get("last_project_id")

    def last_used(p):
        return max(p.get("updated_at") or "", p.get("opened_at") or "", p.get("created_at") or "")

    lines = []
    for p in sorted(res["projects"], key=last_used, reverse=True):
        mark = "  ← uygulamada açık" if p["id"] == open_id else ""
        fb = ""
        if p.get("liked_count") or p.get("disliked_count"):
            fb = f", ✓{p.get('liked_count', 0)} ✕{p.get('disliked_count', 0)}"
        lines.append(f"{p['id']:28s} | {p['name']} ({p['item_count']} görsel, {p['frame_count']} çerçeve{fb})"
                     f" · son kullanım {_ago(last_used(p))}{mark}")
    return lines


def cmd_projects(args):
    res = _req("GET", "/api/projects")
    if args.json:
        return _emit(res)
    print("\n".join(_project_lines(res)))


def cmd_assets(args):
    if args.dupes:
        res = _req("GET", "/api/assets/dupes", params={"threshold": args.threshold})
        if args.json:
            return _emit(res)
        groups = res.get("groups") or []
        if not groups:
            print("Benzer/kopya görsel bulunamadı.")
            return
        print(f"{len(groups)} benzer görsel grubu bulundu (threshold={res['threshold']}):")
        dupe_ids: list[str] = []
        for gi, grp in enumerate(groups, start=1):
            print(f"  Grup #{gi}: " + ", ".join(f"{a['id']} ({a['width']}x{a['height']})" for a in grp))
            dupe_ids.extend(a["id"] for a in grp)
        if not args.no_sheet:
            _sheet(dupe_ids[:60], cell=args.cell or 220, meta=True)
        return

    params = {}
    if args.search:
        params["q"] = args.search
    if args.board:
        params["board"] = args.board
    assets = _req("GET", "/api/assets", params=params)["assets"]
    if args.unused or args.used:
        b = _req("GET", f"/api/projects/{_project(args)}/board")["board"]
        used = {it["asset_id"] for it in (b.get("items") or [])}
        assets = [a for a in assets if (a["id"] in used if args.used else a["id"] not in used)]
    if args.liked or args.disliked:
        b = _req("GET", f"/api/projects/{_project(args)}/board")["board"]
        want = "approve" if args.liked else "reject"
        marked = {it["asset_id"] for it in (b.get("items") or []) if (it.get("feedback") or "") == want}
        assets = [a for a in assets if a["id"] in marked]
    if args.limit:
        assets = assets[: args.limit]
    for a in assets:
        a["file_path"] = str(ASSETS_DIR / a["filename"]) if a.get("filename") else ""
        a["thumb_path"] = str(ASSETS_DIR / "thumbs" / a["thumb_filename"]) if a.get("thumb_filename") else a["file_path"]
    if args.json:
        return _emit({"count": len(assets), "assets": assets})
    paginated = bool(args.all or args.used or args.sheet_size or args.page)
    page_sz = max(1, min(60, args.sheet_size or 25))
    total_pages = -(-len(assets) // page_sz) if assets else 0
    if args.page and assets:
        pnum = max(1, min(total_pages, args.page))
        slice_assets = assets[(pnum - 1) * page_sz : pnum * page_sz]
        print(f"Toplam: {len(assets)} görsel · Sayfa {pnum}/{total_pages} ({len(slice_assets)} görsel)  (id | boyut | başlık)")
        for a in slice_assets:
            col_txt = f" [{a['collection']}]" if a.get("collection") else ""
            print(f"  {a['id']} | {a['width']}x{a['height']} | {a['title'][:50]}{col_txt}")
        if not args.no_sheet:
            _sheets_paginated([a["id"] for a in assets], page_size=page_sz, cell=args.cell or 300, meta=True, only_page=pnum)
        return
    compact = paginated and not args.no_sheet and not args.verbose and len(assets) > 60
    if compact:
        print(f"Toplam: {len(assets)} görsel ({total_pages} sayfa × {page_sz}) — tek sayfa için --page N, tam metin için --verbose")
    else:
        print(f"Toplam: {len(assets)} görsel  (id | boyut | başlık)")
        for a in assets:
            col_txt = f" [{a['collection']}]" if a.get("collection") else ""
            print(f"  {a['id']} | {a['width']}x{a['height']} | {a['title'][:50]}{col_txt}")
    if args.no_sheet or not assets:
        return
    if paginated:
        cell = args.cell or 300
        max_p = max(1, int(getattr(args, "max_pages", 5) or 5))
        _sheets_paginated([a["id"] for a in assets], page_size=page_sz, cell=cell, meta=True, max_pages=max_p)
        if total_pages > max_p:
            print(f"Not: {total_pages - max_p} sayfa daha var; devamı için --page N (veya --max-pages {total_pages}) ile iste.")
    else:
        _sheet([a["id"] for a in assets[:60]], cell=args.cell or 200, meta=args.meta)


def _assets_by_id(ids) -> dict:
    """Only the library entries the board uses (the whole library can be 100k entries)."""
    ids = list(dict.fromkeys(i for i in ids if i))
    out: dict = {}
    for k in range(0, len(ids), 150):
        for a in _req("GET", "/api/assets", params={"ids": ",".join(ids[k:k + 150])})["assets"]:
            out[a["id"]] = a
    return out


def _item_flags(it: dict) -> str:
    flags = []
    if it.get("is_primary"):
        flags.append("★")
    if it.get("grayscale"):
        flags.append("gri")
    if it.get("flip_x"):
        flags.append("çevrik")
    op = it.get("opacity", 1.0)
    if op is not None and float(op) < 0.995:
        flags.append(f"op={float(op):.2f}".rstrip("0").rstrip("."))
    fb = (it.get("feedback") or "").strip().lower()
    if fb == "approve":
        flags.append("✓")
    elif fb == "reject":
        flags.append("✕")
    elif fb == "star":
        flags.append("★fb")
    if (it.get("note") or "").strip():
        flags.append("not")
    return "".join(f"[{f}]" for f in flags)


def _match_where(it: dict, expr: str, is_unassigned: bool = False) -> bool:
    for raw_tok in (expr or "").split(","):
        tok = raw_tok.strip().lower()
        if not tok:
            continue
        if tok == "grayscale":
            if not it.get("grayscale"):
                return False
        elif tok in ("primary", "is_primary"):
            if not it.get("is_primary"):
                return False
        elif tok in ("flip_x", "flipped"):
            if not it.get("flip_x"):
                return False
        elif tok in ("has_note", "note"):
            if not (it.get("note") or "").strip():
                return False
        elif tok == "opacity<1":
            if not (it.get("opacity") is not None and float(it.get("opacity")) < 0.995):
                return False
        elif tok == "unassigned":
            if not is_unassigned:
                return False
        elif tok.startswith("feedback="):
            want = tok.split("=", 1)[1].strip()
            want = {"none": "", "unrated": "", "like": "approve", "liked": "approve",
                    "dislike": "reject", "disliked": "reject"}.get(want, want)
            if (it.get("feedback") or "").strip().lower() != want:
                return False
        else:
            _die(f"Bilinmeyen --where filtresi: {tok!r}. Geçerliler: grayscale, primary, flip_x, has_note, opacity<1, unassigned, feedback=approve|reject|star|none")
    return True


def cmd_board(args):
    pid = _project(args)
    b = _req("GET", f"/api/projects/{pid}/board")["board"]
    assets = _assets_by_id(it.get("asset_id") for it in b.get("items") or [])
    frames, items = b.get("frames") or [], b.get("items") or []
    notes, arrows = b.get("notes") or [], b.get("arrows") or []

    def in_frame(o, f):
        cx, cy = o["x"] + o["w"] * 0.5, o["y"] + o["h"] * 0.5
        return f["x"] <= cx <= f["x"] + f["w"] and f["y"] <= cy <= f["y"] + f["h"]

    def item_dict(it: dict) -> dict:
        return {
            "id": it["id"], "asset_id": it["asset_id"],
            "title": (assets.get(it["asset_id"]) or {}).get("title", ""),
            "z": it.get("z", 1), "is_primary": bool(it.get("is_primary")),
            "grayscale": bool(it.get("grayscale")), "flip_x": bool(it.get("flip_x")),
            "opacity": float(it.get("opacity", 1.0) if it.get("opacity") is not None else 1.0),
            "feedback": it.get("feedback") or "",
            "note": it.get("note", ""), "rect": [it["x"], it["y"], it["w"], it["h"]],
        }

    assigned: set[str] = set()
    frame_summary = []
    where = getattr(args, "where", None) or ""
    for f in frames:
        f_items = [it for it in items if it["id"] not in assigned and in_frame(it, f)]
        assigned.update(it["id"] for it in f_items)
        if where:
            f_items = [it for it in f_items if _match_where(it, where, is_unassigned=False)]
        frame_summary.append({
            "id": f["id"], "title": f["title"], "subtitle": f.get("subtitle", ""),
            "rect": [f["x"], f["y"], f["w"], f["h"]], "color": f.get("color"),
            "items": [item_dict(it) for it in sorted(f_items, key=lambda x: x.get("z", 0))],
        })
    unassigned = [it for it in items if it["id"] not in assigned]
    if where:
        unassigned = [it for it in unassigned if _match_where(it, where, is_unassigned=True)]
        frame_summary = [fs for fs in frame_summary if fs["items"]]
    if args.frame:
        frame_summary = [fs for fs in frame_summary if fs["id"] == args.frame]
        if not frame_summary:
            _die(f"Çerçeve yok: {args.frame}. Mevcut: {', '.join(f['id'] for f in frames)}")
        unassigned, notes, arrows = [], [n for n in notes if any(
            in_frame(n, f) for f in frames if f["id"] == args.frame)], []
    def fb_counts(its: list[dict]) -> dict:
        c = {"approve": 0, "reject": 0, "star": 0, "none": 0}
        for it in its:
            k = (it.get("feedback") or "none")
            c[k if k in c else "none"] += 1
        return c

    for fs in frame_summary:
        fs["feedback_counts"] = fb_counts(fs["items"])
    if args.json:
        return _emit({
            "project": pid, "grayscale_all": b.get("grayscale_all", False),
            "feedback_counts": fb_counts(items),
            "frames": frame_summary, "unassigned_items": unassigned, "notes": notes, "arrows": arrows,
        })

    tot = fb_counts(items)
    fb_hdr = f" | beğeni: ✓{tot['approve']} ✕{tot['reject']}" + (f" ★{tot['star']}" if tot["star"] else "") if (tot["approve"] or tot["reject"] or tot["star"]) else ""
    print(f"Proje: {pid} | {len(frames)} çerçeve, {len(items)} görsel ({len(unassigned)} serbest), "
          f"{len(notes)} not, {len(arrows)} ok{' | GRİ TON AÇIK' if b.get('grayscale_all') else ''}{fb_hdr}")
    for fs in frame_summary:
        x, y, w, h = fs["rect"]
        fc = fs["feedback_counts"]
        fb_f = f"  ✓{fc['approve']} ✕{fc['reject']}" if (fc["approve"] or fc["reject"]) else ""
        print(f"\n[{fs['id']}] {fs['title']}  rect=({x},{y},{w},{h})  {len(fs['items'])} görsel{fb_f}")
        if args.brief:
            continue
        for it in fs["items"]:
            fstr = _item_flags(it)
            print(f"  {it['id']} asset={it['asset_id']} z={it['z']} rect={tuple(it['rect'])} {fstr} | {it['note'] or it['title'][:50]}")
    if unassigned:
        print(f"\n[Çerçeve dışı] {len(unassigned)} görsel")
        for it in ([] if args.brief else unassigned):
            fstr = _item_flags(it)
            print(f"    {it['id']} asset={it['asset_id']} rect=({it['x']},{it['y']},{it['w']},{it['h']}) {fstr}")
    if notes and not where:
        print(f"\n[Notlar]")
        for n in notes:
            txt = n.get("text", "").replace("\n", " / ")
            kind_lbl = "[başlık] " if n.get("kind") == "heading" else ""
            print(f"    {n['id']} {kind_lbl}rect=({n['x']},{n['y']},{n['w']},{n['h']}) | {txt[:70]}")
    if arrows and not where:
        print(f"\n[Oklar]")
        for a in arrows:
            st = f" ({a['style']})" if a.get("style") and a.get("style") != "curve" else ""
            print(f"    {a['id']}: {a['from']} → {a['to']}{st} {a.get('label', '')}")


def cmd_items(args):
    pid = _project(args)
    b = _req("GET", f"/api/projects/{pid}/board")["board"]
    assets = _assets_by_id(it.get("asset_id") for it in b.get("items") or [])
    frames = b.get("frames") or []

    def frame_of(it):
        cx, cy = it["x"] + it["w"] * 0.5, it["y"] + it["h"] * 0.5
        for f in frames:
            if f["x"] <= cx <= f["x"] + f["w"] and f["y"] <= cy <= f["y"] + f["h"]:
                return f["id"]
        return None

    out = []
    for it in sorted(b.get("items") or [], key=lambda x: x.get("z", 0)):
        fid = frame_of(it)
        if args.frame and fid != args.frame:
            continue
        if args.grayscale and not it.get("grayscale"):
            continue
        if args.primary and not it.get("is_primary"):
            continue
        if args.flip_x and not it.get("flip_x"):
            continue
        if args.has_note and not (it.get("note") or "").strip():
            continue
        if args.feedback and (it.get("feedback") or "").strip().lower() != ("" if args.feedback == "none" else args.feedback.lower()):
            continue
        asset_rec = assets.get(it.get("asset_id")) or {}
        fpath = str(ASSETS_DIR / asset_rec["filename"]) if asset_rec.get("filename") else ""
        tpath = str(ASSETS_DIR / "thumbs" / asset_rec["thumb_filename"]) if asset_rec.get("thumb_filename") else fpath
        out.append({
            **it,
            "frame_id": fid,
            "title": asset_rec.get("title", ""),
            "file_path": fpath,
            "thumb_path": tpath,
        })
    if args.json:
        return _emit({"count": len(out), "items": out})
    if not out:
        print("Eşleşen görsel yok.")
        return
    print(f"{len(out)} eşleşen görsel:")
    for it in out:
        fstr = _item_flags(it)
        print(f"  {it['id']} [{it['frame_id'] or 'serbest'}] asset={it['asset_id']} z={it.get('z', 1)} "
              f"rect=({it['x']},{it['y']},{it['w']},{it['h']}) {fstr} | {it.get('note') or it['title'][:50]}")


def cmd_lint(args):
    res = _req("GET", f"/api/projects/{_project(args)}/lint")
    if args.json:
        return _emit(res)
    if not res["warnings"]:
        print("Sorun yok: çakışma/taşma bulunmadı.")
    _print_warnings(res["warnings"])


# --- mutations ---

def _run_actions(args, actions: list[dict], summary: str, dry_run: bool = False):
    res = _req(
        "POST", f"/api/projects/{_project(args)}/actions",
        json={"actor": args.actor, "summary": summary, "actions": actions, "dry_run": dry_run},
    )
    if args.json:
        return _emit({k: res[k] for k in ("ok", "results", "warnings", "rev") if k in res})
    tag = "DRY-RUN OK" if dry_run else "OK"
    print(f"{tag} ({len(actions)} işlem): " + "; ".join(
        ", ".join(f"{k}={v}" for k, v in r.items()) for r in res["results"]))
    _print_warnings(res.get("warnings") or [])


def _opt(op: dict, args, *keys):
    for k in keys:
        v = getattr(args, k, None)
        if v is not None:
            op[k] = v
    return op


def cmd_place(args):
    op = {"type": "place_asset", "asset_id": args.asset_id, "note": args.note or "",
          "is_primary": bool(args.primary), "auto_pack": not args.no_pack}
    if args.frame:
        op["frame_id"] = args.frame
    _opt(op, args, "x", "y", "w", "h", "z")
    _run_actions(args, [op], f"Görsel eklendi: {args.asset_id}")


def cmd_move(args):
    op = {"type": "move_items", "item_ids": args.item_ids, "auto_pack": not args.no_pack}
    if args.frame:
        op["frame_id"] = args.frame
    _opt(op, args, "x", "y", "dx", "dy")
    _run_actions(args, [op], f"{len(args.item_ids)} görsel taşındı")


def cmd_update_item(args):
    op = _opt({"type": "update_item", "item_id": args.item_id}, args, "note", "x", "y", "w", "h", "z", "opacity", "feedback")
    for flag, key in (("primary", "is_primary"), ("grayscale", "grayscale"), ("flip_x", "flip_x")):
        if getattr(args, flag):
            op[key] = True
        if getattr(args, "no_" + flag):
            op[key] = False
    _run_actions(args, [op], f"Görsel güncellendi: {args.item_id}")


def cmd_delete_items(args):
    _run_actions(args, [{"type": "delete_items", "item_ids": args.item_ids}],
                 f"{len(args.item_ids)} görsel kaldırıldı")


def cmd_pack(args):
    op = {"type": "pack_frame", "frame_id": args.frame_id}
    if args.fit:
        op["fit"] = True
    _run_actions(args, [op],
                 f"Çerçeve dizildi: {args.frame_id}")


def cmd_frame_add(args):
    op = _opt({"type": "create_frame", "title": args.title, "subtitle": args.subtitle or "",
               "w": args.w, "h": args.h, "color": args.color, "bg_opacity": args.bg_opacity},
              args, "id", "x", "y")
    _run_actions(args, [op], f"Çerçeve eklendi: {args.title}")


def cmd_frame_update(args):
    op = _opt({"type": "update_frame", "frame_id": args.frame_id}, args,
              "title", "subtitle", "color", "x", "y", "w", "h", "bg_opacity")
    if args.with_items:
        op["with_items"] = True
    _run_actions(args, [op], f"Çerçeve güncellendi: {args.frame_id}")


def cmd_frame_move(args):
    op = _opt({"type": "move_frame", "frame_id": args.frame_id}, args, "dx", "dy", "x", "y")
    _run_actions(args, [op], f"Çerçeve taşındı: {args.frame_id}")


def cmd_layout_frames(args):
    op = {"type": "layout_frames", "gap_x": args.gap_x, "gap_y": args.gap_y}
    if args.frames:
        op["frame_ids"] = args.frames
    _run_actions(args, [op], "Çerçeveler hizalandı")


def cmd_clear_board(args):
    op = {"type": "clear_board", "keep_frames": bool(args.keep_frames), "keep_notes": bool(args.keep_notes)}
    _run_actions(args, [op], "Pano temizlendi")


def cmd_heading_add(args):
    op = {"type": "create_heading", "text": args.text, "x": args.x, "y": args.y, "w": args.w, "h": args.h, "color": args.color}
    _run_actions(args, [op], f"Bölüm başlığı eklendi: {args.text[:30]}")


def cmd_frame_delete(args):
    _run_actions(args, [{"type": "delete_frame", "frame_id": args.frame_id}], f"Çerçeve silindi: {args.frame_id}")


def cmd_grayscale_all(args):
    enabled = args.state == "on"
    _run_actions(args, [{"type": "set_grayscale_all", "enabled": enabled}],
                 f"Gri ton modu: {'açık' if enabled else 'kapalı'}")


def _parse_h_arg(val):
    if val is None:
        return None
    if str(val).strip().lower() == "auto":
        return "auto"
    try:
        return int(val)
    except ValueError:
        _die(f"Geçersiz --h değeri: {val!r} (sayı veya 'auto' olmalı)")


def cmd_note_add(args):
    op = {"type": "create_note", "text": args.text, "x": args.x, "y": args.y,
          "w": args.w, "h": _parse_h_arg(args.h), "color": args.color}
    _run_actions(args, [op], "Not eklendi")


def cmd_note_update(args):
    op = _opt({"type": "update_note", "note_id": args.note_id}, args, "text", "x", "y", "w", "color")
    if args.h is not None:
        op["h"] = _parse_h_arg(args.h)
    _run_actions(args, [op], f"Not güncellendi: {args.note_id}")


def cmd_note_delete(args):
    _run_actions(args, [{"type": "delete_note", "note_id": args.note_id}], f"Not silindi: {args.note_id}")


def cmd_arrow_add(args):
    op = {"type": "create_arrow", "from": args.src, "to": args.dst, "label": args.label or "",
          "style": args.style, "from_side": args.from_side, "to_side": args.to_side}
    _run_actions(args, [op], f"Bağlantı eklendi: {args.src} -> {args.dst}")


def cmd_arrow_delete(args):
    _run_actions(args, [{"type": "delete_arrow", "arrow_id": args.arrow_id}], f"Bağlantı silindi: {args.arrow_id}")


def cmd_batch(args):
    src = args.file.strip()
    if src == "-":
        raw = sys.stdin.read()
    elif src.startswith("["):  # inline JSON: batch '[{"type":"pack_frame","frame_id":"f1"}]'
        raw = src
    else:
        raw = Path(src).read_text(encoding="utf-8-sig")
    try:
        payload = json.loads(raw.lstrip("﻿"))
    except json.JSONDecodeError as e:
        _die(f"Batch JSON geçersiz: {e}")
    if not isinstance(payload, list) or not payload:
        _die('Batch dosyası boş olmayan bir JSON dizisi olmalı: [ {"type": "create_frame", ...}, ... ]')
    _run_actions(args, payload, f"Toplu işlem ({len(payload)})", dry_run=bool(args.dry_run))


def cmd_project_create(args):
    res = _req("POST", "/api/projects", json={"name": args.name, "description": args.desc or "",
                                              "template": args.template})
    if args.json:
        return _emit(res)
    p = res["project"]
    nf = len(res["board"].get("frames") or [])
    print(f"Proje oluşturuldu: {p['id']} ({p['name']}) — {nf} çerçeve. Sonraki komutlarda: -p {p['id']}")


def cmd_project_delete(args):
    _req("DELETE", f"/api/projects/{args.project_id}")
    print(f"Proje silindi: {args.project_id}")


# --- Pinterest import (the only image source the CLI fetches itself) ---

def _wait_job(job_id: str, timeout_s: int = 900) -> dict:
    deadline, last = time.time() + timeout_s, ""
    while time.time() < deadline:
        st = _req("GET", f"/api/import/jobs/{job_id}")
        if st["status"] != "running":
            return st
        if st.get("message") != last:
            last = st.get("message", "")
            sys.stderr.write(f"  {last}\n")
        time.sleep(0.8)
    _die(f"İçe aktarma {timeout_s} sn'de bitmedi (iş arka planda sürüyor: {job_id}).")


def _print_job(args, st: dict, *, want_sheet: bool = True, paginated_if_large: bool = False) -> None:
    if args.json:
        return _emit({k: st.get(k) for k in ("status", "message", "board_name", "added", "skipped", "failed", "assets")})
    if st["status"] == "error":
        _die(st.get("message") or "İçe aktarma başarısız.")
    print(st.get("message", ""))
    assets = st.get("assets") or []
    for a in assets:
        print(f"  {a['id']} | {a['width']}x{a['height']} | {a['title'][:60]}")
    if not want_sheet or not assets:
        return
    ids = [a["id"] for a in assets]
    if paginated_if_large and len(ids) > 25:
        _sheets_paginated(ids, page_size=25, cell=300, meta=True)
    else:
        _sheet(ids, meta=True)


def _sheet(ids: list[str], out: str | None = None, cell: int = 200, meta: bool = False) -> None:
    """Writes a labelled thumbnail grid of `ids` and prints its path (open it to see them all at once)."""
    if not ids:
        return
    params = {"ids": ",".join(ids), "cell": cell}
    if meta:
        params["meta"] = "true"
    data = _req("GET", "/api/assets/sheet", params=params, timeout=60)["bytes"]
    if out:
        path = Path(out)
    else:
        # One file per id set, so several imports in one command don't overwrite each other.
        tmp = Path(tempfile.gettempdir()) / "refboard"
        tmp.mkdir(parents=True, exist_ok=True)
        for old in tmp.glob("sheet_*.png"):
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)
        path = tmp / f"sheet_{hashlib.sha1(','.join(ids).encode()).hexdigest()[:8]}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    print(f"Önizleme (hepsi tek görselde, id etiketli): {path.resolve()}")


def _sheets_paginated(ids: list[str], page_size: int = 25, cell: int = 300, meta: bool = True,
                      out_dir: str | None = None, only_page: int | None = None, max_pages: int | None = None) -> None:
    """Writes paginated contact sheets (sheet_1.png .. sheet_N.png) for large libraries."""
    if not ids:
        return
    base_dir = Path(out_dir) if out_dir else (Path(tempfile.gettempdir()) / "refboard" / f"sheets_{hashlib.sha1(','.join(ids).encode()).hexdigest()[:8]}")
    base_dir.mkdir(parents=True, exist_ok=True)
    total_pages = -(-len(ids) // page_size)
    if only_page:
        indices = [only_page - 1]
    else:
        limit = min(total_pages, max_pages) if max_pages else total_pages
        indices = list(range(limit))
    for page_idx in indices:
        chunk = ids[page_idx * page_size:(page_idx + 1) * page_size]
        params = {"ids": ",".join(chunk), "cell": cell, "meta": str(meta).lower(), "cols": 5}
        data = _req("GET", "/api/assets/sheet", params=params, timeout=90)["bytes"]
        p = base_dir / f"sheet_{page_idx + 1}.png"
        p.write_bytes(data)
        print(f"Sayfa {page_idx + 1}/{total_pages} ({len(chunk)} görsel): {p.resolve()}")


def cmd_sheet(args):
    _sheet(args.asset_ids, args.out, args.cell, meta=args.meta)


def _run_pinterest_job(args, body: dict) -> dict:
    body = {k: v for k, v in body.items() if v not in (None, "", False)}
    body["tags"] = args.tags or []
    res = _req("POST", "/api/import/pinterest", json=body, timeout=60)
    return _wait_job(res["job_id"])


def cmd_pin(args):
    """One or more single pins (pinterest.com/pin/…, pin.it/…, or i.pinimg.com image links)."""
    done: list[str] = []
    for url in args.urls:
        host = url.split("//")[-1].split("/")[0].lower()
        if not any(h in host for h in ("pinterest.", "pin.it", "pinimg.com")):
            _die(f"Yalnızca Pinterest bağlantıları: {url}. Başka bir görseli kendin indirip 'import-file' ile ekle.")
        res = _req("POST", "/api/assets/import-url", json={"url": url, "tags": args.tags or []}, timeout=90)
        if res.get("kind") == "board":
            _die(f"Bu bir pano bağlantısı, 'pin-board' kullanın: {url}")
        if args.json:
            _emit(res)
            continue
        a = res["asset"]
        print(f"{'İçe aktarıldı' if res.get('is_new') else 'Zaten vardı'}: {a['id']} ({a['width']}x{a['height']}) - {a['title'][:60]}")
        done.append(a["id"])
    if not args.json:
        _sheet(done)


def cmd_pin_board(args):
    """Whole board, one section, first/random N, or a slice (--offset)."""
    st = _run_pinterest_job(args, {"url": args.url, "section": args.section, "count": args.count,
                                   "random": args.random, "offset": args.offset})
    assets = st.get("assets") or []
    want_sheet = bool(args.sheet) or (not args.no_sheet and len(assets) <= 25)
    _print_job(args, st, want_sheet=want_sheet, paginated_if_large=bool(args.sheet))
    if not args.json and not args.sheet and not args.no_sheet and len(assets) > 25:
        print(f"Not: {len(assets)} görsel indirildi; sayfalı sheet için 'assets --all --sheet-size 25' (veya pin-board --sheet) kullan.")


def cmd_pin_search(args):
    queries = args.queries
    if len(queries) == 1:
        st = _run_pinterest_job(args, {"query": queries[0], "count": args.count, "random": args.random,
                                       "offset": args.offset})
        _print_job(args, st, want_sheet=not args.no_sheet)
        return
    # Multi-query parallel search -> single combined sectioned sheet
    jobs = []
    for q in queries:
        body = {"query": q, "count": args.count, "random": args.random, "offset": args.offset, "tags": args.tags or []}
        body = {k: v for k, v in body.items() if v not in (None, "", False)}
        res = _req("POST", "/api/import/pinterest", json=body, timeout=60)
        jobs.append((q, res["job_id"]))
    results = [(q, _wait_job(jid)) for q, jid in jobs]
    if args.json:
        return _emit([{"query": q, **{k: st.get(k) for k in ("status", "message", "added", "skipped", "failed", "assets")}} for q, st in results])
    sections = []
    for q, st in results:
        if st["status"] == "error":
            print(f"UYARI ({q}): {st.get('message')}")
            continue
        print(f"[{q}] {st.get('message', '')}")
        assets = st.get("assets") or []
        for a in assets:
            print(f"  {a['id']} | {a['width']}x{a['height']} | {a['title'][:60]}")
        if assets:
            sections.append({"title": q, "ids": [a["id"] for a in assets]})
    if sections and not args.no_sheet:
        data = _req("POST", "/api/assets/sheet", json={"sections": sections, "cell": 220, "meta": True, "cols": 5}, timeout=120)["bytes"]
        tmp = Path(tempfile.gettempdir()) / "refboard"
        tmp.mkdir(parents=True, exist_ok=True)
        path = tmp / f"search_{hashlib.sha1(','.join(queries).encode()).hexdigest()[:8]}.png"
        path.write_bytes(data)
        print(f"Birleşik önizleme ({len(sections)} sorgu, id + oran + palet): {path.resolve()}")


def cmd_pin_sections(args):
    res = _req("GET", "/api/pinterest/sections", params={"url": args.url}, timeout=60)
    if args.json:
        return _emit(res)
    print(f"{res['board_name']} — {res['pin_count']} pin, {len(res['sections'])} bölüm")
    for s in res["sections"]:
        print(f"  {s['title']}  ({s['pin_count']} pin)  slug={s['slug']}")


def cmd_import_file(args):
    """Local image files (e.g. renders or images an agent downloaded itself)."""
    # Bytes, not open handles: if the first try starts the server, the retry must send the files again
    # (a handle read once would be at its end and every image would arrive empty).
    files_payload = []
    for fp in args.files:
        p = Path(fp)
        if not p.exists():
            _die(f"Dosya bulunamadı: {fp}")
        files_payload.append(("files", (p.name, p.read_bytes())))
    res = _req("POST", "/api/assets/upload", files=files_payload,
               data={"tags": ",".join(args.tags or [])}, timeout=120)
    if args.json:
        return _emit(res)
    for r in res.get("uploaded") or []:
        a = r["asset"]
        state = "Yüklendi" if r.get("is_new") else "Zaten vardı"
        print(f"{state}: {a['id']} ({a['width']}x{a['height']}) - {a['title'][:60]}")
    for err in res.get("errors") or []:
        print(f"UYARI: {err.get('filename')}: {err.get('error')}")
    _sheet([r["asset"]["id"] for r in res.get("uploaded") or []])


# --- like / dislike (the user marks images in the app; agents read and set the same marks) ---

def cmd_like(args):
    _set_feedback(args, "approve", "Beğenildi")


def cmd_dislike(args):
    _set_feedback(args, "reject", "Beğenilmedi")


def cmd_unlike(args):
    _set_feedback(args, "none", "Beğeni işareti kaldırıldı")


def _set_feedback(args, value: str, label: str):
    _run_actions(args, [{"type": "set_feedback", "item_ids": args.item_ids, "feedback": value}],
                 f"{label}: {len(args.item_ids)} görsel")


def cmd_feedback_reset(args):
    mode = "liked" if args.liked else "disliked" if args.disliked else "starred" if args.starred else "all"
    op = {"type": "reset_feedback", "mode": mode}
    if args.frame:
        op["frame_id"] = args.frame
    scope = f"çerçeve {args.frame}" if args.frame else "tüm pano"
    _run_actions(args, [op], f"Beğeniler sıfırlandı ({mode}, {scope})")


def cmd_likes(args):
    """What the user liked / disliked: counts, item list and contact-sheet pages (25 pictures per page)."""
    pid = _project(args)
    mode = "liked" if args.liked else "disliked" if args.disliked else "unrated" if args.unrated else "starred" if args.starred else None
    params = {"mode": mode or "all", "per": args.per, "page": args.page or 1}
    if args.frame:
        params["frame_id"] = args.frame
    res = _req("GET", f"/api/projects/{pid}/feedback", params=params)
    t = res["totals"]
    if mode is None:
        if args.json:
            return _emit({k: res[k] for k in ("project", "totals", "frames")})
        print(f"Proje: {pid} — beğenilen {t['approve']}, beğenilmeyen {t['reject']}, yıldızlı {t['star']}, "
              f"işaretsiz {t['none']} (toplam {t['all']})")
        for f in res["frames"]:
            print(f"  {(f['id'] or 'serbest'):24s} | {f['title'][:36]:36s} | ✓{f['approve']} ✕{f['reject']} işaretsiz {f['none']}")
        print("Görmek için: likes --liked | --disliked | --unrated [--frame <id>] [--per 25] [--page N]")
        return

    pages = res["pages"]
    wanted = [args.page] if args.page else list(range(1, min(pages, args.max_pages) + 1))
    out_dir = Path(tempfile.gettempdir()) / "refboard" / f"likes_{pid}_{mode}{'_' + args.frame if args.frame else ''}"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("sayfa_*.png"):
        old.unlink(missing_ok=True)
    label = {"liked": "Beğenilenler", "disliked": "Beğenilmeyenler", "unrated": "İşaretsiz", "starred": "Yıldızlılar"}[mode]
    result = {"project": pid, "mode": mode, "total": res["total"], "pages": pages, "per": args.per, "sheets": [], "items": []}
    if not args.json:
        print(f"{label}: {res['total']} görsel" + (f" (çerçeve {args.frame})" if args.frame else "")
              + f" · {pages} sayfa × {args.per}  | toplam: ✓{t['approve']} ✕{t['reject']} işaretsiz {t['none']}")
    for pg in wanted:
        if pg > pages:
            _die(f"Sayfa yok: {pg} (toplam {pages}).")
        page = res if pg == params["page"] else _req("GET", f"/api/projects/{pid}/feedback", params={**params, "page": pg})
        items = page["items"]
        result["items"].extend(items)
        if not args.json:
            for it in items:
                what = it["note"] or it["title"]
                print(f"  {it['item_id']} | {it['asset_id']} | [{it['frame_id'] or 'serbest'}] {it['frame_title'][:28]} | {what[:50]}"
                      + (" [video]" if it.get("kind") == "video" else " [gif]" if it.get("animated") else ""))
        if args.no_sheet or not items:
            continue
        data = _req("GET", f"/api/projects/{pid}/feedback/sheet", timeout=120, params={
            "ids": ",".join(i["item_id"] for i in items), "cell": args.cell, "cols": 5,
            "title": f"{label} — sayfa {pg}/{pages}"})["bytes"]
        path = out_dir / f"sayfa_{pg}.png"
        path.write_bytes(data)
        result["sheets"].append(str(path.resolve()))
        if not args.json:
            print(f"Sayfa {pg}/{pages} ({len(items)} görsel): {path.resolve()}")
    if args.json:
        return _emit(result)
    if not args.page and pages > len(wanted):
        print(f"Not: {pages - len(wanted)} sayfa daha var; --page N ile iste.")


# --- history / backups ---

def cmd_history(args):
    res = _req("GET", f"/api/projects/{_project(args)}/history", params={"limit": args.limit})
    if args.json:
        return _emit(res)
    print(f"Geçmiş (konum {res['index']}/{res['total'] - 1}, geri={res['can_undo']}, ileri={res['can_redo']}):")
    for e in res["entries"]:
        cur = "→" if e["is_current"] else " "
        print(f" {cur} #{e['index']:<3} [{e['actor']:6s}] {e['ts'][:19]} | {e['summary']}")


def cmd_undo(args):
    res = _req("POST", f"/api/projects/{_project(args)}/undo")
    print(f"Geri alındı: {(res.get('from_entry') or res['entry'])['summary']} (şimdi #{res['history_index']})")


def cmd_redo(args):
    res = _req("POST", f"/api/projects/{_project(args)}/redo")
    print(f"İleri alındı: {res['entry']['summary']} (şimdi #{res['history_index']})")


def cmd_register(args):
    actor = (args.actor or "").strip().lower()
    if not actor or actor == "agent":
        _die("Kendi adını ver: register --actor <kısa-ad> (ör. kiro, cursor) [--name \"Görünen Ad\"] "
             "[--skills-dir <ajanının kullanıcı skill klasörü>]")
    res = _req("POST", "/api/agent/register", json={
        "actor": actor, "name": args.name or "", "skills_dir": args.skills_dir or "", "exe": _agent_exe()})
    ag = res["agent"]
    print(f"Kaydedildi: {ag['name']} ({res['actor']})"
          + (f" · program: {ag['exe']} (sonraki komutlarda kendiliğinden tanınırsın)" if ag.get("exe") else ""))
    sk = res.get("skill")
    if sk:
        print(f"Skill: {sk['path']} — {'kuruldu, RefBoard güncel tutacak' if sk['state'] == 'ok' else sk['state']}")


def cmd_release(args):
    pid = _project(args)
    res = _req("POST", f"/api/projects/{pid}/agent-lock/release")
    print(f"{pid} serbest: başka bir ajan artık burada çalışabilir." if res.get("released")
          else f"{pid} zaten kilitli değildi.")


def cmd_backup(args):
    res = _req("POST", f"/api/projects/{_project(args)}/backups", json={"label": args.label or "", "actor": args.actor})
    b = res["backup"]
    if res.get("reused"):
        print(f"Pano son yedekten beri değişmedi, yeni yedek gerekmedi: {b['id']}")
    else:
        print(f"Yedek alındı: {b['id']} ({b['label']})")


def cmd_backups(args):
    res = _req("GET", f"/api/projects/{_project(args)}/backups")
    if args.json:
        return _emit(res)
    if not res["backups"]:
        print("Henüz yedek yok.")
    for b in res["backups"]:
        print(f"  {b['id']:30s} | {b['label']} ({b['item_count']} görsel, {b['actor']})")


def cmd_restore(args):
    _req("POST", f"/api/projects/{_project(args)}/backups/{args.backup_id}/restore")
    print(f"Yedek geri yüklendi: {args.backup_id}")


# --- export / snapshot ---

def cmd_export_folders(args):
    body = {"target_dir": args.target} if args.target else {}
    res = _req("POST", f"/api/projects/{_project(args)}/export/folders", json=body, timeout=300)
    if args.json:
        return _emit(res)
    print(f"Klasörler oluşturuldu: {res['export_path']}")


def _save_png(args, params: dict, timeout: int, label: str):
    res = _req("GET", f"/api/projects/{_project(args)}/export/png", params=params, timeout=timeout)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(res["bytes"])
    print(f"{label}: {out.resolve()} ({len(res['bytes']) // 1024} KB)")


def cmd_export_png(args):
    params = {k: v for k, v in (("frame_id", args.frame), ("max_dim", args.max_dim), ("bg", args.bg)) if v}
    _save_png(args, params, 180, "PNG kaydedildi")


def cmd_export_brief(args):
    body = {"frame_id": args.frame}
    if args.out:
        body["out_dir"] = args.out
    res = _req("POST", f"/api/projects/{_project(args)}/export/brief", json=body, timeout=180)
    if args.json:
        return _emit(res)
    print(f"Brief hazır ({res['image_count']} görsel): {res['brief_path']}")
    print(f"  Çerçeve görseli: {res['frame_png']}")
    if res.get("palette"):
        print("  Palet: " + ", ".join(c["hex"] for c in res["palette"]))


def cmd_palette(args):
    body = {"count": args.count, "place": bool(args.place), "actor": args.actor}
    if args.frame:
        body["frame_id"] = args.frame
    res = _req("POST", f"/api/projects/{_project(args)}/palette", json=body, timeout=60)
    if args.json:
        return _emit(res)
    print("Dominant palet: " + ", ".join(f"{c['hex']} ({round(c['pct']*100)}%)" for c in res["colors"]))
    if res.get("placed_item"):
        print(f"Panoya eklendi: {res['placed_item']['id']} (asset={res['asset_id']})")


def _render_view(args, targets: list[str] | None = None, region: str | None = None) -> None:
    """Render (part of) the board with id labels to a PNG the agent can open."""
    pid = _project(args)
    params = {"max_dim": args.max_dim, "bg": "dark", "labels": str(not args.no_labels).lower()}
    if region:
        params["region"] = region
    elif targets:
        params["focus"] = ",".join(targets)
    if getattr(args, "pad", None) is not None:
        params["pad"] = args.pad
    res = _req("GET", f"/api/projects/{pid}/export/png", params=params, timeout=120)
    data = res["bytes"]
    out = Path(args.out) if getattr(args, "out", None) else Path(tempfile.gettempdir()) / "refboard" / f"view_{pid}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    w, h = struct.unpack(">II", data[16:24]) if data[:8] == b"\x89PNG\r\n\x1a\n" else (0, 0)
    area = res["headers"].get("X-Region")
    print(f"Görüntü: {out.resolve()} ({w}x{h})" + (f" alan=({area})" if area else " tüm pano"))


def cmd_view(args):
    if args.region and args.targets:
        _die("Ya id/sel ya da --region verin, ikisi birden değil.")
    _render_view(args, args.targets, args.region)


def cmd_changes(args):
    pid = _project(args)
    params = {"actor": args.actor}
    if args.steps:
        params["steps"] = args.steps
    res = _req("GET", f"/api/projects/{pid}/changes", params=params)
    if args.json:
        return _emit(res)
    sel = res.get("selection") or {}
    if not res.get("steps"):
        print(f"Değişiklik yok ({res.get('since') or 'geçmiş boş'}).")
    else:
        who = ", ".join(sorted({st["actor"] for st in res["steps"]}))
        print(f"Değişiklikler ({res['since']}, {len(res['steps'])} adım, {who}):")
        for line in res["changes"] or ["(net fark yok)"]:
            print(f"  {line}")
    fbd = res.get("feedback") or {}
    parts = [f"{fbd[k]} {w}" for k, w in (("liked", "beğenildi"), ("disliked", "beğenilmedi"),
                                           ("starred", "yıldızlandı"), ("cleared", "işareti kalktı")) if fbd.get(k)]
    t = res.get("feedback_totals") or {}
    if parts:
        print("Beğeni: " + ", ".join(parts) + f"  (şu an: ✓{t.get('approve', 0)} ✕{t.get('reject', 0)} işaretsiz {t.get('none', 0)})"
              + "  → ayrıntı için: likes --liked / --disliked")
    elif t:
        print(f"Beğeni: ✓{t.get('approve', 0)} ✕{t.get('reject', 0)} işaretsiz {t.get('none', 0)}")
    if sel.get("labels"):
        print("Seçili (uygulamada): " + "; ".join(sel["labels"]))
    if args.view:
        ids = res.get("changed_ids") or sel.get("ids") or []
        if ids:
            _render_view(args, ids[:12])


def cmd_snapshot(args):
    args.out = args.out or args.out_pos
    _render_view(args)
    if not args.no_lint:
        _print_warnings(_req("GET", f"/api/projects/{_project(args)}/lint")["warnings"])


# --- argparse ---

def main():
    global ACTOR
    # Shared flags accepted both before and after the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", "-p", default=argparse.SUPPRESS, help="Proje ID")
    common.add_argument("--actor", default=argparse.SUPPRESS, help="Geçmişteki aktör adı (varsayılan: claude/gemini/codex otomatik, yoksa agent)")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="JSON çıktı")

    p = argparse.ArgumentParser(prog="refboard_cli", description="RefBoard AI Agent & CLI", parents=[common])
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_=""):
        sp = sub.add_parser(name, parents=[common], help=help_)
        sp.set_defaults(fn=fn)
        return sp

    add("projects", cmd_projects, "Projeleri listele")
    s = add("project-create", cmd_project_create, "Proje oluştur")
    s.add_argument("name")
    s.add_argument("--desc", default="")
    s.add_argument("--template", default="empty", choices=["empty", "blank", "demo"],
                   help="empty=0 çerçeve, blank=tek başlangıç çerçevesi, demo=örnek pano")
    s = add("project-delete", cmd_project_delete)
    s.add_argument("project_id")

    s = add("assets", cmd_assets, "Kütüphane görselleri")
    s.add_argument("--liked", action="store_true", help="Bu projede beğenilenler (-p gerekir)")
    s.add_argument("--disliked", action="store_true", help="Bu projede beğenilmeyenler (-p gerekir)")
    s.add_argument("--unused", action="store_true", help="Projede kullanılmayanlar")
    s.add_argument("--used", action="store_true", help="Bu projede kullanılanlar")
    s.add_argument("--all", action="store_true", help="Tümünü sayfalı sheet ile göster (varsayılan 25'li)")
    s.add_argument("--sheet-size", type=int, help="Sayfa başına görsel sayısı (ör. 25)")
    s.add_argument("--cell", type=int, help="Sheet hücre boyutu px")
    s.add_argument("--meta", action="store_true", help="Oran ve dominant renk şeridi ekle")
    s.add_argument("--no-sheet", action="store_true", help="Sheet PNG üretme")
    s.add_argument("--dupes", action="store_true", help="Benzer/kopya görselleri bul (dHash)")
    s.add_argument("--threshold", type=int, default=8, help="Benzerlik eşiği (0-20, varsayılan 8)")
    s.add_argument("--search", "-s")
    s.add_argument("--board", "-b")
    s.add_argument("--limit", type=int)
    s.add_argument("--page", type=int, help="Yalnız bu sayfayı listele ve PNG üret")
    s.add_argument("--max-pages", type=int, default=5, help="Tek seferde en çok kaç sayfa PNG üretilsin (varsayılan 5)")
    s.add_argument("--verbose", action="store_true", help="Büyük kütüphanede tüm satırları yazdır")
    s = add("board", cmd_board, "Pano içeriği (id, rect, başlık)")
    s.add_argument("--frame", help="Yalnızca bu çerçeve")
    s.add_argument("--brief", action="store_true", help="Yalnızca çerçeve özetleri")
    s.add_argument("--where", help="Özellik filtresi: grayscale,primary,flip_x,has_note,opacity<1,feedback=approve|reject|none")
    s = add("items", cmd_items, "Görselleri özelliklerine göre filtrele")
    s.add_argument("--frame", help="Yalnızca bu çerçeve")
    s.add_argument("--grayscale", action="store_true")
    s.add_argument("--primary", action="store_true")
    s.add_argument("--flip-x", action="store_true")
    s.add_argument("--has-note", action="store_true")
    s.add_argument("--feedback", choices=["approve", "reject", "star", "none"], help="none = işaretsiz")
    add("lint", cmd_lint, "Çakışma/taşma denetimi")
    add("release", cmd_release, "İş bitti: projeyi diğer ajanlara bırak")
    s = add("register", cmd_register, "RefBoard'un tanımadığı bir ajan kendini tanıtır (bir kez)")
    s.add_argument("--name", help="Görünen ad, ör. Kiro")
    s.add_argument("--skills-dir", help="Ajanın SKILL.md skill'lerini okuduğu kullanıcı klasörü")

    s = add("place", cmd_place)
    s.add_argument("asset_id")
    s.add_argument("--frame")
    for k in ("x", "y", "w", "h", "z"):
        s.add_argument(f"--{k}", type=int)
    s.add_argument("--note")
    s.add_argument("--primary", action="store_true")
    s.add_argument("--no-pack", action="store_true")

    s = add("move", cmd_move)
    s.add_argument("item_ids", nargs="+")
    s.add_argument("--frame")
    for k in ("x", "y", "dx", "dy"):
        s.add_argument(f"--{k}", type=int)
    s.add_argument("--no-pack", action="store_true")

    s = add("update-item", cmd_update_item)
    s.add_argument("item_id")
    s.add_argument("--note")
    for k in ("x", "y", "w", "h", "z"):
        s.add_argument(f"--{k}", type=int)
    s.add_argument("--opacity", type=float)
    s.add_argument("--feedback", choices=["approve", "reject", "star", "none"])
    for flag in ("primary", "grayscale", "flip-x"):
        s.add_argument(f"--{flag}", action="store_true")
        s.add_argument(f"--no-{flag}", action="store_true")

    s = add("like", cmd_like, "Görsel öğelerini Beğen olarak işaretle (kullanıcının sağ tık > Beğen'i ile aynı)")
    s.add_argument("item_ids", nargs="+")
    s = add("dislike", cmd_dislike, "Görsel öğelerini Beğenme olarak işaretle")
    s.add_argument("item_ids", nargs="+")
    s = add("unlike", cmd_unlike, "Beğen/Beğenme işaretini kaldır")
    s.add_argument("item_ids", nargs="+")
    s = add("feedback-reset", cmd_feedback_reset, "Beğenileri sıfırla (varsayılan: hepsi; geri alınabilir)")
    s.add_argument("--liked", action="store_true", help="Yalnız beğenilenleri sıfırla")
    s.add_argument("--disliked", action="store_true", help="Yalnız beğenilmeyenleri sıfırla")
    s.add_argument("--starred", action="store_true", help="Yalnız yıldızlıları sıfırla")
    s.add_argument("--all", action="store_true", help="Hepsini sıfırla (varsayılan)")
    s.add_argument("--frame", help="Yalnız bu çerçevedekiler")
    s = add("likes", cmd_likes, "Kullanıcının beğendikleri/beğenmedikleri: sayılar, liste ve sayfa sayfa kontak PNG")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--liked", action="store_true")
    g.add_argument("--disliked", action="store_true")
    g.add_argument("--unrated", action="store_true", help="İşaretsiz olanlar")
    g.add_argument("--starred", action="store_true")
    s.add_argument("--frame", help="Yalnız bu çerçeve")
    s.add_argument("--per", type=int, default=25, help="Sayfa başına görsel (20-30 önerilir, varsayılan 25)")
    s.add_argument("--page", type=int, help="Yalnız bu sayfa (yoksa hepsi, en çok --max-pages)")
    s.add_argument("--max-pages", type=int, default=10)
    s.add_argument("--cell", type=int, default=240, help="Hücre px")
    s.add_argument("--no-sheet", action="store_true", help="PNG üretme, yalnız liste")
    s = add("delete-items", cmd_delete_items, "Görselleri panodan kaldır (kütüphanede kalır)")
    s.add_argument("item_ids", nargs="+")
    s = add("pack", cmd_pack, "Çerçeveyi diz (--fit: görselleri çerçeveyi dolduracak boyuta getir)")
    s.add_argument("frame_id")
    s.add_argument("--fit", action="store_true")

    s = add("frame-add", cmd_frame_add, "Çerçeve ekle (x/y verilmezse mevcutların sağına)")
    s.add_argument("title")
    s.add_argument("--id")
    s.add_argument("--subtitle")
    s.add_argument("--x", type=int)
    s.add_argument("--y", type=int)
    s.add_argument("--w", type=int, default=960)
    s.add_argument("--h", type=int, default=680)
    s.add_argument("--color", default="#4ea8de")
    s.add_argument("--bg-opacity", type=float, default=0.0)
    s = add("frame-update", cmd_frame_update)
    s.add_argument("frame_id")
    for k in ("title", "subtitle", "color"):
        s.add_argument(f"--{k}")
    for k in ("x", "y", "w", "h"):
        s.add_argument(f"--{k}", type=int)
    s.add_argument("--bg-opacity", type=float)
    s.add_argument("--with-items", action="store_true", help="x/y değişirse içindeki görselleri de taşı")
    s = add("frame-move", cmd_frame_move, "Çerçeveyi içindeki görsel ve notlarla birlikte taşı")
    s.add_argument("frame_id")
    for k in ("dx", "dy", "x", "y"):
        s.add_argument(f"--{k}", type=int)
    s = add("layout-frames", cmd_layout_frames, "Çerçeveleri satır/sütun düzenini koruyarak çakışmasız hizala")
    s.add_argument("--gap-x", type=int, default=180)
    s.add_argument("--gap-y", type=int, default=220)
    s.add_argument("--frames", nargs="*")
    s = add("clear-board", cmd_clear_board, "Panodaki öğeleri temizle (kütüphane kalır, geri alınabilir)")
    s.add_argument("--keep-frames", action="store_true")
    s.add_argument("--keep-notes", action="store_true")
    s = add("frame-delete", cmd_frame_delete)
    s.add_argument("frame_id")

    s = add("grayscale-all", cmd_grayscale_all)
    s.add_argument("state", choices=["on", "off"])
    s = add("heading-add", cmd_heading_add, "Büyük bölüm başlığı + ayırıcı çizgi")
    s.add_argument("text")
    s.add_argument("--x", type=int, default=0)
    s.add_argument("--y", type=int, default=0)
    s.add_argument("--w", type=int, default=1600)
    s.add_argument("--h", type=int, default=64)
    s.add_argument("--color", default="#e2e8f0")
    s = add("note-add", cmd_note_add)
    s.add_argument("text")
    s.add_argument("--x", type=int, default=0)
    s.add_argument("--y", type=int, default=0)
    s.add_argument("--w", type=int, default=280)
    s.add_argument("--h", default="auto", help="Yükseklik px veya 'auto'")
    s.add_argument("--color", default="#fef08a")
    s = add("note-update", cmd_note_update)
    s.add_argument("note_id")
    s.add_argument("--text")
    for k in ("x", "y", "w"):
        s.add_argument(f"--{k}", type=int)
    s.add_argument("--h", help="Yükseklik px veya 'auto'")
    s.add_argument("--color")
    s = add("note-delete", cmd_note_delete)
    s.add_argument("note_id")
    s = add("arrow-add", cmd_arrow_add, "İki çerçeve arasına ok")
    s.add_argument("src")
    s.add_argument("dst")
    s.add_argument("--label")
    s.add_argument("--style", default="curve", choices=["curve", "straight", "elbow"])
    s.add_argument("--from-side", default="auto", choices=["auto", "top", "bottom", "left", "right"])
    s.add_argument("--to-side", default="auto", choices=["auto", "top", "bottom", "left", "right"])
    s = add("arrow-delete", cmd_arrow_delete)
    s.add_argument("arrow_id")
    s = add("batch", cmd_batch, "JSON işlem listesi (tek geri alma adımı)")
    s.add_argument("file", help="JSON dosyası, satır içi JSON dizisi ya da stdin için '-'")
    s.add_argument("--dry-run", action="store_true", help="Uygulamadan şema + lint kontrolü yap")

    s = add("pin", cmd_pin, "Tek pin(ler): pinterest.com/pin/…, pin.it/…, i.pinimg.com/…")
    s.add_argument("urls", nargs="+")
    s.add_argument("--tags", nargs="*")
    s = add("pin-board", cmd_pin_board, "Pinterest panosu: tamamı, bir bölümü, ilk/rastgele N")
    s.add_argument("url", help="Pano veya bölüm bağlantısı")
    s.add_argument("--section", help="Bölüm adı (bkz. pin-sections)")
    s.add_argument("--count", "-n", type=int, help="Kaç pin (varsayılan: hepsi)")
    s.add_argument("--random", action="store_true", help="Rastgele seç")
    s.add_argument("--offset", type=int, default=0, help="Baştan kaç pin atlanacak")
    s.add_argument("--sheet", action="store_true", help="25'ten büyükse de sayfalı sheet üret")
    s.add_argument("--no-sheet", action="store_true", help="Sheet PNG üretme")
    s.add_argument("--tags", nargs="*")
    s = add("pin-search", cmd_pin_search, "Pinterest'te ara ve indir (çoklu sorgu destekler)")
    s.add_argument("queries", nargs="+")
    s.add_argument("--count", "-n", type=int, default=10)
    s.add_argument("--random", action="store_true", help="İlk sonuçlar arasından rastgele seç")
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--no-sheet", action="store_true")
    s.add_argument("--tags", nargs="*")
    s = add("pin-sections", cmd_pin_sections, "Panodaki bölümleri listele")
    s.add_argument("url")
    s = add("sheet", cmd_sheet, "Görselleri tek bir id etiketli ızgara PNG'de göster")
    s.add_argument("asset_ids", nargs="+")
    s.add_argument("--out")
    s.add_argument("--cell", type=int, default=200, help="Hücre px (küçük = az token)")
    s.add_argument("--meta", action="store_true", help="Oran + dominant palet ekle")
    s = add("import-file", cmd_import_file, "Yerel görsel dosyalarını kütüphaneye ekle")
    s.add_argument("files", nargs="+")
    s.add_argument("--tags", nargs="*")

    s = add("history", cmd_history)
    s.add_argument("--limit", type=int, default=25)
    add("undo", cmd_undo)
    add("redo", cmd_redo)
    s = add("backup", cmd_backup)
    s.add_argument("label", nargs="?", default="")
    add("backups", cmd_backups)
    s = add("restore", cmd_restore)
    s.add_argument("backup_id")

    s = add("export-folders", cmd_export_folders)
    s.add_argument("--target", help="Hedef klasör (varsayılan: exports/)")
    s = add("export-png", cmd_export_png)
    s.add_argument("out")
    s.add_argument("--frame")
    s.add_argument("--max-dim", type=int)
    s.add_argument("--bg", choices=["transparent", "dark"])
    s = add("export-brief", cmd_export_brief, "Tek çerçeve için ajan brifi (frame.png, brief.md, görseller)")
    s.add_argument("--frame", required=True)
    s.add_argument("--out", help="Hedef klasör")
    s = add("palette", cmd_palette, "Dominant renk paleti çıkar (--place ile panoya ekle)")
    s.add_argument("--frame", help="Belirli bir çerçeve (boş = tüm pano)")
    s.add_argument("--count", type=int, default=6)
    s.add_argument("--place", action="store_true", help="Palet şeridini panoya görsel olarak ekle")
    def view_opts(sp, max_dim):
        sp.add_argument("--out", help="PNG yolu (varsayılan: TEMP/refboard/view_<proje>.png)")
        sp.add_argument("--max-dim", type=int, default=max_dim, help="Uzun kenar px (küçük = az token)")
        sp.add_argument("--no-labels", action="store_true", help="Id etiketlerini çizme")

    s = add("view", cmd_view, "Bir görsel/not/çerçeve, seçim ya da alanı id etiketli PNG olarak çiz")
    s.add_argument("targets", nargs="*", help="id'ler veya 'sel' (uygulamadaki seçim); boş = tüm pano")
    s.add_argument("--region", help="x,y,w,h dünya koordinatı")
    s.add_argument("--pad", type=float, help="Hedefin çevresine bırakılacak boşluk (varsayılan otomatik)")
    view_opts(s, 900)
    s = add("changes", cmd_changes, "Son işleminden beri kullanıcının yaptığı değişiklikler + seçim")
    s.add_argument("--steps", type=int, help="Bunun yerine son N adımın net farkı")
    s.add_argument("--view", action="store_true", help="Değişen öğeleri (yoksa seçimi) çizip PNG yolunu ver")
    view_opts(s, 900)
    s = add("snapshot", cmd_snapshot, "Tüm panonun id etiketli önizlemesi + lint")
    s.add_argument("out_pos", nargs="?", metavar="out")
    s.add_argument("--no-lint", action="store_true")
    view_opts(s, 1200)

    args = p.parse_args()
    for k, default in (("project", None), ("actor", ACTOR), ("json", False)):
        if not hasattr(args, k):
            setattr(args, k, default)
    if args.fn is not cmd_register:
        ACTOR = args.actor or ACTOR  # --actor also names who is working (lock, Agents panel)
        if ACTOR == "agent":
            print("Not: RefBoard seni tanımıyor. Bir kez `register --actor <kısa-ad>` çalıştır "
                  "(kılavuzda: First time).", file=sys.stderr)
    args.fn(args)


if __name__ == "__main__":
    main()
