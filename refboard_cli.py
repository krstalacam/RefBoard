#!/usr/bin/env python3
"""
RefBoard CLI — AI agent & power-user interface for RefBoard Studio.

Talks to the live RefBoard server, so every change is recorded in history,
is undoable and live-syncs to the open app window. Starts the server itself
when it is not running.

  python refboard_cli.py projects
  python refboard_cli.py board -p baslangic
  python refboard_cli.py pin-search "zen garden" -n 8 --random
  python refboard_cli.py batch ops.json -p baslangic --summary "Avlu yerleşimi"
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

import requests

BASE_DIR = Path(__file__).resolve().parent
# Installed: app\<ver>\refboard_cli.py, data lives in the install root next to current.txt.
HOME_DIR = BASE_DIR.parent.parent if (BASE_DIR.parent.name == "app" and (BASE_DIR.parent.parent / "current.txt").exists()) else BASE_DIR
ASSETS_DIR = HOME_DIR / "data" / "assets"
RUNTIME_FILE = HOME_DIR / "data" / "runtime.json"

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
        info = json.loads(RUNTIME_FILE.read_text(encoding="utf-8"))
        url = (info.get("url") or "").strip().rstrip("/")
        if url:
            return url
    except Exception:
        pass
    return "http://127.0.0.1:8765"


BASE_URL = _resolve_base_url()


def _die(msg: str, code: int = 1):
    sys.stderr.write(f"HATA: {msg}\n")
    sys.exit(code)


def _health_ok(url: str) -> bool:
    try:
        r = requests.get(f"{url}/api/health", timeout=1.5)
        return r.ok and r.json().get("app") == "refboard"
    except Exception:
        return False


def _start_server() -> None:
    """Starts server.py detached and waits until it answers (max ~15s)."""
    global BASE_URL
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else py)
    flags = 0
    if os.name == "nt":
        flags = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
    sys.stderr.write("Bilgi: RefBoard sunucusu kapalıydı, başlatılıyor...\n")
    subprocess.Popen(
        [exe, str(BASE_DIR / "server.py")],
        cwd=str(BASE_DIR),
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


_AGENT_PROCS = (("claude", "claude"), ("antigravity", "antigravity"), ("gemini", "gemini"),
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
        return "antigravity"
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
        reg = json.loads((HOME_DIR / "data" / "agent_registry.json").read_text(encoding="utf-8"))["agents"]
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
            r = requests.request(method, f"{BASE_URL}{path}", timeout=timeout, headers=headers, **kwargs)
            break
        except requests.ConnectionError:
            if attempt == 1 or os.environ.get("REFBOARD_URL"):
                _die(f"RefBoard sunucusuna bağlanılamadı ({BASE_URL}).", 2)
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
        lines.append(f"{p['id']:28s} | {p['name']} ({p['item_count']} görsel, {p['frame_count']} çerçeve)"
                     f" · son kullanım {_ago(last_used(p))}{mark}")
    return lines


def cmd_projects(args):
    res = _req("GET", "/api/projects")
    if args.json:
        return _emit(res)
    print("\n".join(_project_lines(res)))


def cmd_assets(args):
    params = {}
    if args.search:
        params["q"] = args.search
    if args.board:
        params["board"] = args.board
    assets = _req("GET", "/api/assets", params=params)["assets"]
    if args.unused:
        b = _req("GET", f"/api/projects/{_project(args)}/board")["board"]
        used = {it["asset_id"] for it in (b.get("items") or [])}
        assets = [a for a in assets if a["id"] not in used]
    if args.limit:
        assets = assets[: args.limit]
    for a in assets:
        a["thumb_path"] = str(ASSETS_DIR / "thumbs" / a["thumb_filename"]) if a.get("thumb_filename") else str(ASSETS_DIR / a["filename"])
    if args.json:
        return _emit({"count": len(assets), "assets": assets})
    print(f"Toplam: {len(assets)} görsel  (id | boyut | başlık)")
    for a in assets:
        print(f"  {a['id']} | {a['width']}x{a['height']} | {a['title'][:50]}")
    _sheet([a["id"] for a in assets[:60]])


def cmd_board(args):
    pid = _project(args)
    b = _req("GET", f"/api/projects/{pid}/board")["board"]
    assets = {a["id"]: a for a in _req("GET", "/api/assets")["assets"]}
    frames, items = b.get("frames") or [], b.get("items") or []
    notes, arrows = b.get("notes") or [], b.get("arrows") or []

    def in_frame(o, f):
        cx, cy = o["x"] + o["w"] * 0.5, o["y"] + o["h"] * 0.5
        return f["x"] <= cx <= f["x"] + f["w"] and f["y"] <= cy <= f["y"] + f["h"]

    assigned: set[str] = set()
    frame_summary = []
    for f in frames:
        f_items = [it for it in items if it["id"] not in assigned and in_frame(it, f)]
        assigned.update(it["id"] for it in f_items)
        frame_summary.append({
            "id": f["id"], "title": f["title"], "subtitle": f.get("subtitle", ""),
            "rect": [f["x"], f["y"], f["w"], f["h"]], "color": f.get("color"),
            "items": [
                {
                    "id": it["id"], "asset_id": it["asset_id"],
                    "title": (assets.get(it["asset_id"]) or {}).get("title", ""),
                    "z": it.get("z", 1), "is_primary": bool(it.get("is_primary")),
                    "note": it.get("note", ""), "rect": [it["x"], it["y"], it["w"], it["h"]],
                }
                for it in sorted(f_items, key=lambda x: x.get("z", 0))
            ],
        })
    unassigned = [it for it in items if it["id"] not in assigned]
    if args.frame:
        frame_summary = [fs for fs in frame_summary if fs["id"] == args.frame]
        if not frame_summary:
            _die(f"Çerçeve yok: {args.frame}. Mevcut: {', '.join(f['id'] for f in frames)}")
        unassigned, notes, arrows = [], [n for n in notes if any(
            in_frame(n, f) for f in frames if f["id"] == args.frame)], []
    if args.json:
        return _emit({
            "project": pid, "grayscale_all": b.get("grayscale_all", False),
            "frames": frame_summary, "unassigned_items": unassigned, "notes": notes, "arrows": arrows,
        })

    print(f"Proje: {pid} | {len(frames)} çerçeve, {len(items)} görsel ({len(unassigned)} serbest), "
          f"{len(notes)} not, {len(arrows)} ok{' | GRİ TON AÇIK' if b.get('grayscale_all') else ''}")
    for fs in frame_summary:
        x, y, w, h = fs["rect"]
        print(f"\n[{fs['id']}] {fs['title']}  rect=({x},{y},{w},{h})  {len(fs['items'])} görsel")
        if args.brief:
            continue
        for it in fs["items"]:
            star = "★" if it["is_primary"] else " "
            print(f"  {star} {it['id']} asset={it['asset_id']} z={it['z']} rect={tuple(it['rect'])} | {it['note'] or it['title'][:50]}")
    if unassigned:
        print(f"\n[Çerçeve dışı] {len(unassigned)} görsel")
        for it in ([] if args.brief else unassigned):
            print(f"    {it['id']} asset={it['asset_id']} rect=({it['x']},{it['y']},{it['w']},{it['h']})")
    if notes:
        print(f"\n[Notlar]")
        for n in notes:
            txt = n.get("text", "").replace("\n", " / ")
            print(f"    {n['id']} rect=({n['x']},{n['y']},{n['w']},{n['h']}) | {txt[:70]}")
    if arrows:
        print(f"\n[Oklar]")
        for a in arrows:
            print(f"    {a['id']}: {a['from']} → {a['to']} {a.get('label', '')}")


def cmd_lint(args):
    res = _req("GET", f"/api/projects/{_project(args)}/lint")
    if args.json:
        return _emit(res)
    if not res["warnings"]:
        print("Sorun yok: çakışma/taşma bulunmadı.")
    _print_warnings(res["warnings"])


# --- mutations ---

def _run_actions(args, actions: list[dict], summary: str):
    res = _req(
        "POST", f"/api/projects/{_project(args)}/actions",
        json={"actor": args.actor, "summary": summary, "actions": actions},
    )
    if args.json:
        return _emit({k: res[k] for k in ("ok", "results", "warnings", "rev")})
    print(f"OK ({len(actions)} işlem): " + "; ".join(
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
    _run_actions(args, [op], args.summary or f"Görsel eklendi: {args.asset_id}")


def cmd_move(args):
    op = {"type": "move_items", "item_ids": args.item_ids, "auto_pack": not args.no_pack}
    if args.frame:
        op["frame_id"] = args.frame
    _opt(op, args, "x", "y", "dx", "dy")
    _run_actions(args, [op], args.summary or f"{len(args.item_ids)} görsel taşındı")


def cmd_update_item(args):
    op = _opt({"type": "update_item", "item_id": args.item_id}, args, "note", "x", "y", "w", "h", "z", "opacity")
    for flag, key in (("primary", "is_primary"), ("grayscale", "grayscale"), ("flip_x", "flip_x")):
        if getattr(args, flag):
            op[key] = True
        if getattr(args, "no_" + flag):
            op[key] = False
    _run_actions(args, [op], args.summary or f"Görsel güncellendi: {args.item_id}")


def cmd_delete_items(args):
    _run_actions(args, [{"type": "delete_items", "item_ids": args.item_ids}],
                 args.summary or f"{len(args.item_ids)} görsel kaldırıldı")


def cmd_pack(args):
    op = {"type": "pack_frame", "frame_id": args.frame_id}
    if args.fit:
        op["fit"] = True
    _run_actions(args, [op],
                 args.summary or f"Çerçeve dizildi: {args.frame_id}")


def cmd_frame_add(args):
    op = _opt({"type": "create_frame", "title": args.title, "subtitle": args.subtitle or "",
               "w": args.w, "h": args.h, "color": args.color, "bg_opacity": args.bg_opacity},
              args, "id", "x", "y")
    _run_actions(args, [op], f"Çerçeve eklendi: {args.title}")


def cmd_frame_update(args):
    op = _opt({"type": "update_frame", "frame_id": args.frame_id}, args,
              "title", "subtitle", "color", "x", "y", "w", "h", "bg_opacity")
    _run_actions(args, [op], f"Çerçeve güncellendi: {args.frame_id}")


def cmd_frame_delete(args):
    _run_actions(args, [{"type": "delete_frame", "frame_id": args.frame_id}], f"Çerçeve silindi: {args.frame_id}")


def cmd_grayscale_all(args):
    enabled = args.state == "on"
    _run_actions(args, [{"type": "set_grayscale_all", "enabled": enabled}],
                 f"Gri ton modu: {'açık' if enabled else 'kapalı'}")


def cmd_note_add(args):
    op = {"type": "create_note", "text": args.text, "x": args.x, "y": args.y,
          "w": args.w, "h": args.h, "color": args.color}
    _run_actions(args, [op], "Not eklendi")


def cmd_note_update(args):
    op = _opt({"type": "update_note", "note_id": args.note_id}, args, "text", "x", "y", "w", "h", "color")
    _run_actions(args, [op], f"Not güncellendi: {args.note_id}")


def cmd_note_delete(args):
    _run_actions(args, [{"type": "delete_note", "note_id": args.note_id}], f"Not silindi: {args.note_id}")


def cmd_arrow_add(args):
    _run_actions(args, [{"type": "create_arrow", "from": args.src, "to": args.dst, "label": args.label or ""}],
                 f"Bağlantı eklendi: {args.src} -> {args.dst}")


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
    _run_actions(args, payload, args.summary or f"Toplu işlem ({len(payload)})")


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


def _print_job(args, st: dict) -> None:
    if args.json:
        return _emit({k: st.get(k) for k in ("status", "message", "board_name", "added", "skipped", "failed", "assets")})
    if st["status"] == "error":
        _die(st.get("message") or "İçe aktarma başarısız.")
    print(st.get("message", ""))
    for a in st.get("assets") or []:
        print(f"  {a['id']} | {a['width']}x{a['height']} | {a['title'][:60]}")
    _sheet([a["id"] for a in st.get("assets") or []])


def _sheet(ids: list[str], out: str | None = None, cell: int = 200) -> None:
    """Writes a labelled thumbnail grid of `ids` and prints its path (open it to see them all at once)."""
    if not ids:
        return
    data = _req("GET", "/api/assets/sheet", params={"ids": ",".join(ids), "cell": cell}, timeout=60)["bytes"]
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


def cmd_sheet(args):
    _sheet(args.asset_ids, args.out, args.cell)


def _run_pinterest_job(args, body: dict) -> None:
    body = {k: v for k, v in body.items() if v not in (None, "", False)}
    body["tags"] = args.tags or []
    res = _req("POST", "/api/import/pinterest", json=body, timeout=60)
    _print_job(args, _wait_job(res["job_id"]))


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
    _run_pinterest_job(args, {"url": args.url, "section": args.section, "count": args.count,
                              "random": args.random, "offset": args.offset})


def cmd_pin_search(args):
    _run_pinterest_job(args, {"query": args.query, "count": args.count, "random": args.random,
                              "offset": args.offset})


def cmd_pin_sections(args):
    res = _req("GET", "/api/pinterest/sections", params={"url": args.url}, timeout=60)
    if args.json:
        return _emit(res)
    print(f"{res['board_name']} — {res['pin_count']} pin, {len(res['sections'])} bölüm")
    for s in res["sections"]:
        print(f"  {s['title']}  ({s['pin_count']} pin)  slug={s['slug']}")


def cmd_import_file(args):
    """Local image files (e.g. renders or images an agent downloaded itself)."""
    files_payload, handles = [], []
    try:
        for fp in args.files:
            p = Path(fp)
            if not p.exists():
                _die(f"Dosya bulunamadı: {fp}")
            fh = open(p, "rb")
            handles.append(fh)
            files_payload.append(("files", (p.name, fh)))
        res = _req("POST", "/api/assets/upload", files=files_payload,
                   data={"tags": ",".join(args.tags or [])}, timeout=120)
    finally:
        for fh in handles:
            fh.close()
    if args.json:
        return _emit(res)
    for r in res.get("uploaded") or []:
        a = r["asset"]
        state = "Yüklendi" if r.get("is_new") else "Zaten vardı"
        print(f"{state}: {a['id']} ({a['width']}x{a['height']}) - {a['title'][:60]}")
    for err in res.get("errors") or []:
        print(f"UYARI: {err.get('filename')}: {err.get('error')}")
    _sheet([r["asset"]["id"] for r in res.get("uploaded") or []])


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
    print(f"Geri alındı -> #{res['history_index']}: {res['entry']['summary']}")


def cmd_redo(args):
    res = _req("POST", f"/api/projects/{_project(args)}/redo")
    print(f"İleri alındı -> #{res['history_index']}: {res['entry']['summary']}")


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
    s.add_argument("--unused", action="store_true", help="Projede kullanılmayanlar")
    s.add_argument("--search", "-s")
    s.add_argument("--board", "-b")
    s.add_argument("--limit", type=int)
    s = add("board", cmd_board, "Pano içeriği (id, rect, başlık)")
    s.add_argument("--frame", help="Yalnızca bu çerçeve")
    s.add_argument("--brief", action="store_true", help="Yalnızca çerçeve özetleri")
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
    s.add_argument("--summary")

    s = add("move", cmd_move)
    s.add_argument("item_ids", nargs="+")
    s.add_argument("--frame")
    for k in ("x", "y", "dx", "dy"):
        s.add_argument(f"--{k}", type=int)
    s.add_argument("--no-pack", action="store_true")
    s.add_argument("--summary")

    s = add("update-item", cmd_update_item)
    s.add_argument("item_id")
    s.add_argument("--note")
    for k in ("x", "y", "w", "h", "z"):
        s.add_argument(f"--{k}", type=int)
    s.add_argument("--opacity", type=float)
    for flag in ("primary", "grayscale", "flip-x"):
        s.add_argument(f"--{flag}", action="store_true")
        s.add_argument(f"--no-{flag}", action="store_true")
    s.add_argument("--summary")

    s = add("delete-items", cmd_delete_items, "Görselleri panodan kaldır (kütüphanede kalır)")
    s.add_argument("item_ids", nargs="+")
    s.add_argument("--summary")
    s = add("pack", cmd_pack, "Çerçeveyi diz (--fit: görselleri çerçeveyi dolduracak boyuta getir)")
    s.add_argument("frame_id")
    s.add_argument("--fit", action="store_true")
    s.add_argument("--summary")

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
    s = add("frame-delete", cmd_frame_delete)
    s.add_argument("frame_id")

    s = add("grayscale-all", cmd_grayscale_all)
    s.add_argument("state", choices=["on", "off"])
    s = add("note-add", cmd_note_add)
    s.add_argument("text")
    s.add_argument("--x", type=int, default=0)
    s.add_argument("--y", type=int, default=0)
    s.add_argument("--w", type=int, default=280)
    s.add_argument("--h", type=int, default=170)
    s.add_argument("--color", default="#fef08a")
    s = add("note-update", cmd_note_update)
    s.add_argument("note_id")
    s.add_argument("--text")
    for k in ("x", "y", "w", "h"):
        s.add_argument(f"--{k}", type=int)
    s.add_argument("--color")
    s = add("note-delete", cmd_note_delete)
    s.add_argument("note_id")
    s = add("arrow-add", cmd_arrow_add, "İki çerçeve arasına ok")
    s.add_argument("src")
    s.add_argument("dst")
    s.add_argument("--label")
    s = add("arrow-delete", cmd_arrow_delete)
    s.add_argument("arrow_id")
    s = add("batch", cmd_batch, "JSON işlem listesi (tek geri alma adımı)")
    s.add_argument("file", help="JSON dosyası, satır içi JSON dizisi ya da stdin için '-'")
    s.add_argument("--summary")

    s = add("pin", cmd_pin, "Tek pin(ler): pinterest.com/pin/…, pin.it/…, i.pinimg.com/…")
    s.add_argument("urls", nargs="+")
    s.add_argument("--tags", nargs="*")
    s = add("pin-board", cmd_pin_board, "Pinterest panosu: tamamı, bir bölümü, ilk/rastgele N")
    s.add_argument("url", help="Pano veya bölüm bağlantısı")
    s.add_argument("--section", help="Bölüm adı (bkz. pin-sections)")
    s.add_argument("--count", "-n", type=int, help="Kaç pin (varsayılan: hepsi)")
    s.add_argument("--random", action="store_true", help="Rastgele seç")
    s.add_argument("--offset", type=int, default=0, help="Baştan kaç pin atlanacak")
    s.add_argument("--tags", nargs="*")
    s = add("pin-search", cmd_pin_search, "Pinterest'te ara ve indir")
    s.add_argument("query")
    s.add_argument("--count", "-n", type=int, default=10)
    s.add_argument("--random", action="store_true", help="İlk sonuçlar arasından rastgele seç")
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--tags", nargs="*")
    s = add("pin-sections", cmd_pin_sections, "Panodaki bölümleri listele")
    s.add_argument("url")
    s = add("sheet", cmd_sheet, "Görselleri tek bir id etiketli ızgara PNG'de göster")
    s.add_argument("asset_ids", nargs="+")
    s.add_argument("--out")
    s.add_argument("--cell", type=int, default=200, help="Hücre px (küçük = az token)")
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
