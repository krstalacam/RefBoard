"""
RefBoard — Local Reference Studio Backend (FastAPI).
Includes:
  - Global Asset Library & Pinterest Importer
  - Multi-project Boards with live external-change detection
  - Server-side History (User + Agent), Undo/Redo, and Named Backups
  - Structured High-Level Agent Action API (for refboard_cli.py & AI agents)
  - PNG Moodboard & Sorted Folder Exporters
"""
from __future__ import annotations

import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parent))  # embedded Python doesn't add the script dir

import asyncio
import copy
import io
import json
import math
import os
import random
import re
import shutil
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from exporter import (
    build_project_zip_bytes,
    compute_dhash,
    export_frame_brief,
    export_project_folders,
    extract_palette_from_assets,
    item_in_frame,
    render_board_png,
    render_contact_sheet,
    render_item_sheet,
    render_palette_strip_png,
    render_sectioned_contact_sheet,
)
from pinterest_importer import (
    classify_url,
    create_session,
    download_and_save_image,
    fetch_board_pins,
    fetch_board_sections,
    fetch_single_pin,
    VIDEO_EXTS,
    is_video_ext,
    save_image_bytes,
    save_video_bytes,
    search_pins,
)

from updater import Updater, find_install_root

BASE_DIR = Path(__file__).resolve().parent            # code (app\<ver>\ when installed)
INSTALL_ROOT = find_install_root(BASE_DIR)           # None when run from a source folder
HOME_DIR = INSTALL_ROOT or BASE_DIR                  # where the user's data lives
DATA_DIR = HOME_DIR / "data"
ASSETS_DIR = DATA_DIR / "assets"
THUMBS_DIR = ASSETS_DIR / "thumbs"
PROJECTS_DIR = DATA_DIR / "projects"
EXPORTS_DIR = HOME_DIR / "exports"
UPDATER = Updater(INSTALL_ROOT, BASE_DIR)
STATIC_DIR = BASE_DIR / "static"

ASSETS_INDEX_FILE = DATA_DIR / "assets.json"
PROJECTS_INDEX_FILE = DATA_DIR / "projects.json"
UI_STATE_FILE = DATA_DIR / "ui_state.json"

DATA_LOCK = threading.RLock()
IMPORT_JOBS: dict[str, dict[str, Any]] = {}
MAX_HISTORY = 80
MAX_AGENT_BACKUPS = 10  # per project; user-made backups are never pruned
PROJECTS_REV = 1
ASSETS_REV = 1
DHASH_CACHE: dict[str, int] = {}
_SSE_LOCK = threading.Lock()
_SSE_LISTENERS: set[tuple[Any, Any]] = set()


def _sse_enqueue(q: asyncio.Queue, msg: Any) -> None:
    if q.full():
        try:
            q.get_nowait()
        except Exception:
            pass
    try:
        q.put_nowait(msg)
    except Exception:
        pass


def _close_all_sse_clients() -> None:
    """Wake and gracefully terminate all open SSE streams on server shutdown."""
    with _SSE_LOCK:
        listeners = list(_SSE_LISTENERS)
        _SSE_LISTENERS.clear()
    for loop, q in listeners:
        try:
            loop.call_soon_threadsafe(_sse_enqueue, q, None)
        except Exception:
            pass


def _notify_clients(kind: str, **payload: Any) -> None:
    """Push lightweight change notifications to connected SSE desktop/browser clients."""
    with _SSE_LOCK:
        if not _SSE_LISTENERS:
            return
        listeners = list(_SSE_LISTENERS)
    msg = {"type": kind, "projects_rev": PROJECTS_REV, "assets_rev": ASSETS_REV, **payload}
    for loop, q in listeners:
        try:
            loop.call_soon_threadsafe(_sse_enqueue, q, msg)
        except Exception:
            pass


MED_LOD_MAX = 1440


def _med_lod_path(asset_id: str) -> Path:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(asset_id or ""))
    return THUMBS_DIR / f"{safe_id}_m{MED_LOD_MAX}.webp"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, data: Any, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.{threading.get_ident()}.tmp")
    text = (
        json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if compact
        else json.dumps(data, ensure_ascii=False, indent=2)
    )
    tmp.write_text(text, encoding="utf-8")
    # On Windows os.replace fails while another request has the target open for reading.
    for attempt in range(40):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 39:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.025)


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    for attempt in range(40):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:
            # File is being swapped in by a writer — wait instead of returning `default`
            # (a "blank board" here could later be saved over the real one).
            if attempt == 39:
                raise
            time.sleep(0.025)
        except FileNotFoundError:
            return default
        except Exception:
            return default


def _slugify(text: str) -> str:
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    s = text.translate(tr_map).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:48] or f"proje-{uuid.uuid4().hex[:6]}"


def _board_snapshot(board: dict) -> dict:
    """Extracts the undoable content portion of a board (excluding viewport pan/zoom)."""
    return {
        "frames": board.get("frames") or [],
        "items": board.get("items") or [],
        "notes": board.get("notes") or [],
        "arrows": board.get("arrows") or [],
        "grayscale_all": bool(board.get("grayscale_all", False)),
    }


# --- Like / dislike marks on board items (item["feedback"]: approve=Beğen, reject=Beğenme, star=yıldız) ---

FEEDBACK_ALIASES = {
    "": "", "none": "", "clear": "", "unlike": "", "unrated": "",
    "approve": "approve", "like": "approve", "liked": "approve",
    "reject": "reject", "dislike": "reject", "disliked": "reject",
    "star": "star", "starred": "star",
}
FEEDBACK_LABEL_TR = {"": "işaretsiz", "approve": "beğenildi", "reject": "beğenilmedi", "star": "yıldızlı"}
FEEDBACK_MODES = {  # reset / list scopes -> which marks they cover
    "all": ("approve", "reject", "star"), "liked": ("approve",), "approve": ("approve",),
    "disliked": ("reject",), "reject": ("reject",), "starred": ("star",), "star": ("star",),
}


def _norm_feedback(value: Any) -> str:
    key = str(value if value is not None else "").strip().lower()
    if key not in FEEDBACK_ALIASES:
        raise HTTPException(status_code=400, detail=f"Geçersiz feedback: {value!r} (approve/reject/star/none)")
    return FEEDBACK_ALIASES[key]


def _feedback_counts(items: list[dict]) -> dict[str, int]:
    out = {"approve": 0, "reject": 0, "star": 0, "none": 0}
    for it in items:
        out[(it.get("feedback") or "none") if (it.get("feedback") or "none") in out else "none"] += 1
    return out


DEMO_NOTE = (
    "RefBoard'a hoş geldin 👋\n"
    "• Görsel ekle: dosya ya da klasör sürükle, Ctrl+V ile yapıştır ya da Pinterest linki ver.\n"
    "• Gezin: tekerlekle yakınlaş, orta tuş ya da Space + sürükle ile kaydır, F ile sığdır.\n"
    "• Çerçeve: bir konuyu/mekânı toplar; içine bıraktığın görsel ona ait olur.\n"
    "• G gri ton, P seçilenleri ızgaraya diz, Tab panelleri gizle.\n"
    "• Ajanlar menüsündeki metni Claude ya da Gemini'ye yapıştır, panoyu onlar da düzenlesin."
)


def _demo_board(asset_ids: list[str]) -> dict:
    """First-run board: one frame with two images and notes that explain the basics."""
    items = []
    spots = [(40, 90, 380, 459, "Ana referans: renk ve ışık buradan", True),
             (450, 90, 316, 459, "Destek: kompozisyon fikri", False)]
    for i, (aid, (x, y, w, h, note, primary)) in enumerate(zip(asset_ids, spots)):
        items.append({"id": f"itm_demo{i + 1}", "asset_id": aid, "x": x, "y": y, "w": w, "h": h, "z": i + 1,
                      "is_primary": primary, "grayscale": False, "flip_x": False, "opacity": 1, "note": note})
    return {
        "version": 1,
        "viewport": {"x": 140, "y": 110, "zoom": 0.62},
        "grayscale_all": False,
        "frames": [{
            "id": "frame_demo", "title": "Örnek çerçeve",
            "subtitle": "Görselleri buraya sürükle · başlığa çift tıklayıp değiştir",
            "x": 0, "y": 0, "w": 810, "h": 610, "color": "#4ea8de",
        }],
        "items": items,
        "notes": [
            {"id": "note_demo_help", "x": 870, "y": 0, "w": 420, "h": 300, "color": "#fef08a", "text": DEMO_NOTE},
            {"id": "note_demo_tip", "x": 870, "y": 340, "w": 420, "h": 140, "color": "#a7f3d0",
             "text": "İpucu: bu projeyi silip kendi projeni oluşturabilirsin (üstteki proje menüsü → +)."},
        ],
        "arrows": [],
    }


def _seed_demo_project() -> dict:
    asset_ids = []
    demo_specs = (
        ("demo-pin1.jpg", "Örnek: karakter / ışık", "https://www.pinterest.com/pin/935552522619452010/", "935552522619452010"),
        ("demo-pin2.gif", "Örnek: hareket / kompozisyon", "https://www.pinterest.com/pin/935552522619452911/", "935552522619452911"),
    )
    for name, title, src_url, pid in demo_specs:
        f = STATIC_DIR / "demo" / name
        if f.exists():
            info = save_image_bytes(f.read_bytes(), ASSETS_DIR, THUMBS_DIR, f.suffix)
            asset, _ = register_or_get_asset(info, title=title, source_url=src_url, pin_id=pid, tags=["örnek", "pinterest"])
            asset_ids.append(asset["id"])
    return _demo_board(asset_ids)


def _empty_board() -> dict:
    """Truly empty board (0 frames) — used by agents/CLI (`--template empty`)."""
    return {
        "version": 1,
        "viewport": {"x": 160, "y": 120, "zoom": 0.65},
        "grayscale_all": False,
        "frames": [],
        "items": [],
        "notes": [],
        "arrows": [],
    }


def _blank_board() -> dict:
    """UI 'Boş Pano' template: one starter frame at (0,0)."""
    return {
        "version": 1,
        "viewport": {"x": 160, "y": 120, "zoom": 0.65},
        "grayscale_all": False,
        "frames": [
            {
                "id": f"frame_{uuid.uuid4().hex[:6]}",
                "title": "01 · Ana Referanslar",
                "subtitle": "",
                "x": 0, "y": 0, "w": 1100, "h": 760,
                "color": "#4ea8de",
            }
        ],
        "items": [],
        "notes": [],
        "arrows": [],
    }


def init_storage() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

    with DATA_LOCK:
        if not ASSETS_INDEX_FILE.exists():
            _atomic_write_json(ASSETS_INDEX_FILE, {"assets": []})

        if not PROJECTS_INDEX_FILE.exists():
            demo_proj = {
                "id": "baslangic",
                "name": "Başlangıç",
                "description": "RefBoard'u tanıtan örnek pano",
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
            _atomic_write_json(PROJECTS_INDEX_FILE, {"projects": [demo_proj]})
            demo_board_path = PROJECTS_DIR / "baslangic" / "board.json"
            if not demo_board_path.exists():
                _atomic_write_json(demo_board_path, _seed_demo_project())


def _probe_animated(path: Path) -> bool:
    """One-time check for libraries made before the `animated` flag existed (GIF / animated WebP / APNG)."""
    if path.suffix.lower() not in (".gif", ".webp", ".png"):
        return False
    try:
        from PIL import Image
        with Image.open(path) as im:
            return bool(getattr(im, "is_animated", False)) and int(getattr(im, "n_frames", 1) or 1) > 1
    except Exception:
        return False


_LAST_PRUNE = 0.0
PRUNE_EVERY_S = 300
_PRUNE_RUNNING = False


def _prune_missing_assets(force: bool = False) -> list[dict]:
    """Removes library entries whose original image file no longer exists on disk, regenerates missing
    thumbnails and fills in the `animated` flag of older entries. It stats every file, so the slow part runs
    WITHOUT the data lock and only when due (a library can hold 100k images)."""
    global _LAST_PRUNE
    if not force and time.time() - _LAST_PRUNE < PRUNE_EVERY_S:
        return load_assets()
    _LAST_PRUNE = time.time()
    snapshot = list(load_assets())
    gone: set[str] = set()
    flags: dict[str, dict] = {}
    for a in snapshot:
        fname = a.get("filename") or ""
        orig = ASSETS_DIR / fname if fname else None
        if not orig or not orig.is_file():
            gone.add(a["id"])
            continue
        tname = a.get("thumb_filename") or ""
        if tname and not (THUMBS_DIR / tname).is_file():
            try:
                from PIL import Image
                with Image.open(orig) as im:
                    im = im.convert("RGB")
                    im.thumbnail((520, 520), Image.Resampling.LANCZOS)
                    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
                    if tname.lower().endswith(".webp"):
                        im.save(THUMBS_DIR / tname, "WEBP", quality=86, method=4)
                    else:
                        im.save(THUMBS_DIR / tname, "JPEG", quality=86, optimize=True)
            except Exception:
                pass
        if "animated" not in a:
            flags[a["id"]] = {"animated": _probe_animated(orig), "kind": a.get("kind") or "image"}
    if not gone and not flags:
        return load_assets()
    with DATA_LOCK:
        current = load_assets()
        kept = []
        for a in current:
            filename = a.get("filename")
            if a["id"] in gone and (not filename or not (ASSETS_DIR / filename).is_file()):
                tname = a.get("thumb_filename") or ""
                for fp in (THUMBS_DIR / tname if tname else None, _med_lod_path(a["id"])):
                    if fp:
                        try:
                            fp.unlink(missing_ok=True)
                        except Exception:
                            pass
                continue
            f = flags.get(a["id"])
            if f and "animated" not in a:
                a.update(f)
            kept.append(a)
        save_assets(kept)
        return kept


def _prune_in_background() -> None:
    """Started by the library listing: never makes a request wait for the file checks."""
    global _PRUNE_RUNNING
    if _PRUNE_RUNNING or time.time() - _LAST_PRUNE < PRUNE_EVERY_S:
        return
    _PRUNE_RUNNING = True

    def run():
        global _PRUNE_RUNNING
        try:
            _prune_missing_assets()
        except Exception:
            pass
        finally:
            _PRUNE_RUNNING = False

    threading.Thread(target=run, daemon=True, name="refboard-prune").start()


_ASSETS_CACHE: dict[str, Any] = {"sig": None, "list": []}
_ASSET_VIEW: dict[str, Any] = {"rev": -1, "sorted": [], "by_id": {}, "facets": {}}


def _assets_sig():
    try:
        st = ASSETS_INDEX_FILE.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def load_assets() -> list[dict]:
    """The library list, parsed once and reused until the file changes (a 100k-image index is ~50 MB of JSON).
    Callers that change entries must save_assets(...) afterwards, as before."""
    with DATA_LOCK:
        sig = _assets_sig()
        if sig is not None and sig == _ASSETS_CACHE["sig"]:
            return _ASSETS_CACHE["list"]
        lst = _read_json(ASSETS_INDEX_FILE, {"assets": []}).get("assets", [])
        _ASSETS_CACHE["sig"], _ASSETS_CACHE["list"] = sig, lst
        return lst


def save_assets(assets: list[dict]) -> None:
    global ASSETS_REV
    with DATA_LOCK:
        _atomic_write_json(ASSETS_INDEX_FILE, {"assets": assets})
        _ASSETS_CACHE["sig"], _ASSETS_CACHE["list"] = _assets_sig(), assets
        ASSETS_REV += 1
    _notify_clients("assets")


def _asset_category(a: dict) -> str:
    src = str(a.get("source_url") or "").lower()
    if a.get("board_source") or "pinterest." in src or "pin.it/" in src:
        return "pinterest"
    if src.startswith("http://") or src.startswith("https://"):
        return "web"
    return "local"


def _asset_view() -> dict:
    """Newest-first order, id index and filter chips of the library, rebuilt only when it changed."""
    global _ASSET_VIEW
    with DATA_LOCK:
        v = _ASSET_VIEW
        assets = load_assets()
        if v["rev"] != ASSETS_REV or v.get("n") != len(assets) or v.get("sig") != _ASSETS_CACHE["sig"]:
            v = {
                "sorted": sorted(assets, key=lambda a: str(a.get("created_at") or ""), reverse=True),
                "by_id": {a["id"]: a for a in assets},
                "facets": {
                    "categories": sorted({_asset_category(a) for a in assets}),
                    "collections": sorted({a["collection"] for a in assets if a.get("collection")}, key=lambda c: c.lower()),
                },
                "rev": ASSETS_REV, "n": len(assets), "sig": _ASSETS_CACHE["sig"],
            }
            _ASSET_VIEW = v
        return v


def register_or_get_asset(
    file_info: dict,
    title: str = "",
    description: str = "",
    source_url: str = "",
    pin_id: str = "",
    board_source: str = "",
    collection: str = "",
    tags: Optional[list[str]] = None,
) -> tuple[dict, bool]:
    col = (collection or "").strip()[:80]
    with DATA_LOCK:
        assets = load_assets()
        for existing in assets:
            if pin_id and existing.get("pin_id") == pin_id:
                changed = False
                merged_tags = list(existing.get("tags") or [])
                for t in tags or []:
                    if t and t not in merged_tags:
                        merged_tags.append(t)
                if merged_tags != existing.get("tags"):
                    existing["tags"] = merged_tags
                    changed = True
                if col and not existing.get("collection"):
                    existing["collection"] = col
                    changed = True
                if changed:
                    save_assets(assets)
                return existing, False
            if existing.get("sha256") == file_info["sha256"]:
                if col and not existing.get("collection"):
                    existing["collection"] = col
                    save_assets(assets)
                return existing, False

        asset = {
            "id": f"ast_{uuid.uuid4().hex[:10]}",
            "filename": file_info["filename"],
            "thumb_filename": file_info["thumb_filename"],
            "url": f"/assets/{file_info['filename']}",
            "thumb_url": f"/thumbs/{file_info['thumb_filename']}",
            "width": file_info["width"],
            "height": file_info["height"],
            "sha256": file_info["sha256"],
            "size_bytes": file_info["size_bytes"],
            "title": (title or file_info["filename"]).strip()[:140],
            "description": (description or "").strip()[:400],
            "source_url": source_url,
            "pin_id": pin_id,
            "board_source": board_source,
            "collection": col,
            "tags": [t for t in (tags or []) if t],
            "created_at": _now_iso(),
            "kind": file_info.get("kind") or "image",
            "animated": bool(file_info.get("animated")),
        }
        if asset["kind"] == "video":
            asset["duration"] = file_info.get("duration") or 0
            asset["poster"] = bool(file_info.get("poster"))
        assets.insert(0, asset)
        save_assets(assets)
        return asset, True


def load_projects() -> list[dict]:
    with DATA_LOCK:
        return _read_json(PROJECTS_INDEX_FILE, {"projects": []}).get("projects", [])


def save_projects(projects: list[dict]) -> None:
    global PROJECTS_REV
    with DATA_LOCK:
        _atomic_write_json(PROJECTS_INDEX_FILE, {"projects": projects})
        PROJECTS_REV += 1
    _notify_clients("projects")


def _safe_project_dir(project_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "", project_id)
    if not safe:
        raise HTTPException(status_code=400, detail="Geçersiz proje ID")
    return PROJECTS_DIR / safe


def get_board_path(project_id: str) -> Path:
    return _safe_project_dir(project_id) / "board.json"


def get_history_path(project_id: str) -> Path:
    # Legacy single-file history (every snapshot in one JSON); migrated on first load.
    return _safe_project_dir(project_id) / "history.json"


def get_history_dir(project_id: str) -> Path:
    return _safe_project_dir(project_id) / "history"


def get_backups_dir(project_id: str) -> Path:
    return _safe_project_dir(project_id) / "backups"


# --- PERSISTENT HISTORY (UNDO/REDO FOR USER + AI AGENTS) ---

# Layout: history/index.json holds the step list (metadata only, a few KB) and each
# step's board snapshot lives in history/<id>.json. A save writes one snapshot file
# plus the small index instead of rewriting every snapshot (was 2-5 MB per save).

def _snap_path(project_id: str, entry_id: str) -> Path:
    return get_history_dir(project_id) / f"{re.sub(r'[^a-zA-Z0-9_-]', '', entry_id)}.json"


def _migrate_legacy_history(project_id: str) -> None:
    legacy = get_history_path(project_id)
    if not legacy.exists():
        return
    old = _read_json(legacy, None)
    if isinstance(old, dict):
        entries = old.get("entries") or []
        metas = []
        for e in entries:
            if not isinstance(e, dict) or "snapshot" not in e or not e.get("id"):
                continue
            _atomic_write_json(_snap_path(project_id, e["id"]), e["snapshot"], compact=True)
            metas.append({k: v for k, v in e.items() if k != "snapshot"})
        idx = int(old.get("index", len(entries) - 1))
        _atomic_write_json(
            get_history_dir(project_id) / "index.json",
            {"index": max(-1, min(idx, len(metas) - 1)), "entries": metas},
        )
    legacy.unlink(missing_ok=True)


def _load_history(project_id: str) -> dict:
    """Step list without snapshots: {"index": i, "entries": [{id, ts, actor, action, summary}]}."""
    with DATA_LOCK:
        _migrate_legacy_history(project_id)
        return _read_json(get_history_dir(project_id) / "index.json", {"index": -1, "entries": []})


def _load_snapshot(project_id: str, entry: dict) -> dict:
    snap = _read_json(_snap_path(project_id, entry["id"]), None)
    if not isinstance(snap, dict):
        raise HTTPException(status_code=500, detail=f"Geçmiş adımı okunamadı: {entry['id']}")
    return snap


def _save_history(project_id: str, hist: dict) -> None:
    _atomic_write_json(get_history_dir(project_id) / "index.json", hist)
    # Drop snapshot files no longer referenced (pruned or discarded redo branch).
    keep = {f"{e['id']}.json" for e in hist.get("entries") or []} | {"index.json"}
    for f in get_history_dir(project_id).glob("*.json"):
        if f.name not in keep:
            f.unlink(missing_ok=True)


def _board_rev(board: Optional[dict]) -> int:
    try:
        return int((board or {}).get("rev") or 0)
    except (TypeError, ValueError):
        return 0


def _record_board_commit(
    project_id: str,
    new_board: dict,
    actor: str = "user",
    action: str = "update",
    summary: str = "",
) -> int:
    """
    Atomically writes board.json AND records a history step if the undoable
    content actually changed (ignoring pure pan/zoom saves). Returns the new
    board revision (a counter bumped on every write, used for conflict checks).
    """
    bp = get_board_path(project_id)
    with DATA_LOCK:
        old_board = _read_json(bp, None)
        new_snap = _board_snapshot(new_board)
        old_snap = _board_snapshot(old_board) if old_board else None

        content_changed = (old_snap is None) or (
            json.dumps(old_snap, sort_keys=True) != json.dumps(new_snap, sort_keys=True)
        )

        if content_changed:
            hist = _load_history(project_id)
            entries = hist.get("entries") or []
            idx = int(hist.get("index", len(entries) - 1))

            def add_step(snap: dict, **meta) -> None:
                eid = f"rev_{uuid.uuid4().hex[:8]}"
                _atomic_write_json(_snap_path(project_id, eid), snap, compact=True)
                entries.append({"id": eid, "ts": _now_iso(), **meta})

            # Seed initial baseline state if history was empty
            if not entries and old_snap is not None:
                add_step(old_snap, actor="system", action="baseline", summary="Başlangıç durumu")
                idx = 0

            # Truncate redo branch
            entries = entries[: idx + 1]
            add_step(new_snap, actor=actor, action=action, summary=summary or _auto_summary(old_snap, new_snap))
            if len(entries) > MAX_HISTORY:
                entries = entries[-MAX_HISTORY:]
            hist = {"index": len(entries) - 1, "entries": entries}
            _save_history(project_id, hist)

        rev = _board_rev(old_board) + 1
        new_board["rev"] = rev
        _atomic_write_json(bp, new_board)

        projects = load_projects()
        for p in projects:
            if p["id"] == project_id:
                p["updated_at"] = _now_iso()
                break
        save_projects(projects)
        _notify_clients("board", project_id=project_id, rev=rev, actor=actor)
        return rev


def _auto_summary(old_snap: Optional[dict], new_snap: dict) -> str:
    if not old_snap:
        return "Pano oluşturuldu"
    di = len(new_snap["items"]) - len(old_snap["items"])
    df = len(new_snap["frames"]) - len(old_snap["frames"])
    dn = len(new_snap["notes"]) - len(old_snap["notes"])
    da = len(new_snap["arrows"]) - len(old_snap["arrows"])
    parts = []
    if di > 0: parts.append(f"+{di} görsel eklendi")
    elif di < 0: parts.append(f"{abs(di)} görsel kaldırıldı")
    if df > 0: parts.append(f"+{df} çerçeve eklendi")
    elif df < 0: parts.append(f"{abs(df)} çerçeve silindi")
    if dn > 0: parts.append(f"+{dn} not eklendi")
    elif dn < 0: parts.append(f"{abs(dn)} not silindi")
    if da > 0: parts.append(f"+{da} bağlantı eklendi")
    elif da < 0: parts.append(f"{abs(da)} bağlantı silindi")
    return ", ".join(parts) if parts else "Pano düzenlendi"


def _apply_history_index(project_id: str, new_index: Optional[int] = None, step: int = 0) -> dict:
    """Move to history step `new_index`, or `step` steps from the current one (undo=-1, redo=+1)."""
    bp = get_board_path(project_id)
    with DATA_LOCK:
        hist = _load_history(project_id)
        entries = hist.get("entries") or []
        if new_index is None:
            new_index = int(hist.get("index", len(entries) - 1)) + step
            if step < 0 and new_index < 0:
                raise HTTPException(status_code=400, detail="Geri alınacak işlem yok.")
            if step > 0 and new_index >= len(entries):
                raise HTTPException(status_code=400, detail="İleri alınacak işlem yok.")
        if not entries or new_index < 0 or new_index >= len(entries):
            raise HTTPException(status_code=400, detail="Geri/ileri alınacak geçmiş adımı yok.")
        old_index = int(hist.get("index", len(entries) - 1))
        board = _read_json(bp, _blank_board())
        snap = _load_snapshot(project_id, entries[new_index])
        board["frames"] = snap.get("frames", [])
        board["items"] = snap.get("items", [])
        board["notes"] = snap.get("notes", [])
        board["arrows"] = snap.get("arrows", [])
        board["grayscale_all"] = snap.get("grayscale_all", False)
        board["rev"] = _board_rev(board) + 1
        _atomic_write_json(bp, board)
        hist["index"] = new_index
        _save_history(project_id, hist)
        _notify_clients("board", project_id=project_id, rev=board["rev"])
        return {
            "board": board,
            "rev": board["rev"],
            "history_index": new_index,
            "history_total": len(entries),
            "entry": entries[new_index],
            # What an undo took back (the step that was current before) / what a redo re-applied (= entry).
            "from_entry": entries[old_index] if 0 <= old_index < len(entries) else entries[new_index],
        }


# --- AGENT ACTION ENGINE (Shared geometry logic with UI) ---

_item_inside_frame = item_in_frame

# Single strict action format. Every op is {"type": <name>, ...fields}. Unknown types,
# unknown fields or missing required fields are rejected (whole batch, nothing saved),
# and the error lists the allowed fields so the caller can fix it in one try.
_OP_FIELDS: dict[str, set[str]] = {
    "place_asset": {"asset_id", "frame_id", "x", "y", "w", "h", "z", "id", "is_primary",
                    "grayscale", "flip_x", "opacity", "note", "feedback", "auto_pack"},
    "move_items": {"item_ids", "frame_id", "x", "y", "dx", "dy", "auto_pack"},
    "update_item": {"item_id", "x", "y", "w", "h", "z", "is_primary", "grayscale", "flip_x",
                    "opacity", "note", "feedback"},
    "delete_items": {"item_ids"},
    "set_feedback": {"item_ids", "feedback"},
    "reset_feedback": {"mode", "frame_id", "item_ids"},
    "pack_frame": {"frame_id", "gap", "fit", "reflow"},
    "create_frame": {"id", "title", "subtitle", "x", "y", "w", "h", "color", "bg_opacity"},
    "update_frame": {"frame_id", "title", "subtitle", "x", "y", "w", "h", "color", "bg_opacity", "with_items"},
    "move_frame": {"frame_id", "dx", "dy", "x", "y"},
    "delete_frame": {"frame_id"},
    "layout_frames": {"gap_x", "gap_y", "frame_ids"},
    "clear_board": {"keep_frames", "keep_notes"},
    "set_grayscale_all": {"enabled"},
    "create_note": {"id", "x", "y", "w", "h", "color", "text", "kind"},
    "create_heading": {"id", "x", "y", "w", "h", "color", "text"},
    "update_note": {"note_id", "x", "y", "w", "h", "color", "text", "kind"},
    "delete_note": {"note_id"},
    "create_arrow": {"id", "from", "to", "label", "style", "from_side", "to_side"},
    "update_arrow": {"arrow_id", "label", "style", "from_side", "to_side"},
    "delete_arrow": {"arrow_id"},
}
_OP_REQUIRED: dict[str, tuple[str, ...]] = {
    "place_asset": ("asset_id",),
    "move_items": ("item_ids",),
    "update_item": ("item_id",),
    "delete_items": ("item_ids",),
    "set_feedback": ("item_ids", "feedback"),
    "reset_feedback": (),
    "pack_frame": ("frame_id",),
    "create_frame": ("title",),
    "update_frame": ("frame_id",),
    "move_frame": ("frame_id",),
    "delete_frame": ("frame_id",),
    "layout_frames": (),
    "clear_board": (),
    "set_grayscale_all": ("enabled",),
    "create_note": ("text",),
    "create_heading": ("text",),
    "update_note": ("note_id",),
    "delete_note": ("note_id",),
    "create_arrow": ("from", "to"),
    "update_arrow": ("arrow_id",),
    "delete_arrow": ("arrow_id",),
}


def _validate_op(op: Any, index: int) -> dict:
    def bad(msg: str):
        raise HTTPException(status_code=400, detail=f"İşlem #{index}: {msg} Hiçbir değişiklik kaydedilmedi.")

    if not isinstance(op, dict):
        bad(f"nesne bekleniyordu, {type(op).__name__} geldi.")
    kind = op.get("type")
    if kind not in _OP_FIELDS:
        bad(f"geçersiz 'type': {kind!r}. Geçerli türler: {', '.join(sorted(_OP_FIELDS))}.")
    allowed = _OP_FIELDS[kind]
    unknown = sorted(k for k in op if k != "type" and k not in allowed)
    if unknown:
        bad(f"{kind} için bilinmeyen alan: {', '.join(unknown)}. İzinli alanlar: {', '.join(sorted(allowed))}.")
    missing = [k for k in _OP_REQUIRED[kind] if op.get(k) in (None, "", [])]
    if missing:
        bad(f"{kind} için zorunlu alan eksik: {', '.join(missing)}.")
    if "item_ids" in op and not (isinstance(op["item_ids"], list) and all(isinstance(i, str) for i in op["item_ids"])):
        bad("'item_ids' bir metin listesi olmalı, ör. [\"itm_ab12\"].")
    return op


def _rect(o: dict) -> tuple[float, float, float, float]:
    x, y = float(o.get("x") or 0), float(o.get("y") or 0)
    return x, y, x + float(o.get("w") or 0), y + float(o.get("h") or 0)


def _overlap_area(a: tuple, b: tuple) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


FRAME_TITLE_BAND = 48  # floating frame title is drawn ~45px above frame.y


def _estimate_note_height(text: str, w: float) -> int:
    chars_per_line = max(10, int(max(40.0, float(w or 280) - 32.0) / 7.8))
    lines = 0
    for para in (text or "").split("\n"):
        if not para:
            lines += 1
            continue
        cur = 0
        for word in para.split(" "):
            add = len(word) + (1 if cur else 0)
            if cur and cur + add > chars_per_line:
                lines += 1
                cur = len(word)
            else:
                cur += add
            while cur > chars_per_line:
                lines += 1
                cur -= chars_per_line
        lines += 1
    return max(72, min(1600, lines * 21 + 38))


def lint_board(board: dict, assets_by_id: Optional[dict] = None) -> list[str]:
    """Geometry/consistency checker. Returns short, deterministic warning strings."""
    frames = board.get("frames") or []
    items = board.get("items") or []
    notes = board.get("notes") or []
    arrows = board.get("arrows") or []
    out: list[str] = []

    seen: set[str] = set()
    for coll in (frames, items, notes, arrows):
        for o in coll:
            oid = o.get("id")
            if oid in seen:
                out.append(f"tekrarlanan id: {oid}")
            seen.add(oid)

    def frame_box(f: dict) -> tuple:  # frame rect including its floating title band
        x0, y0, x1, y1 = _rect(f)
        return x0, y0 - FRAME_TITLE_BAND, x1, y1

    for i, a in enumerate(frames):
        ab = frame_box(a)
        for b in frames[i + 1:]:
            bb = frame_box(b)
            if _overlap_area(ab, bb) > 0:
                need_y = int(math.ceil(min(ab[3] - bb[1], bb[3] - ab[1]) + 1))
                need_x = int(math.ceil(min(ab[2] - bb[0], bb[2] - ab[0]) + 1))
                hint = f"dy:+{need_y}px gerekir" if need_y <= need_x else f"dx:+{need_x}px gerekir"
                out.append(f"çerçeve çakışması: {a['id']} ↔ {b['id']} ({hint})")

    for n in notes:
        nr = _rect(n)
        is_head = n.get("kind") == "heading"
        for f in frames:
            x0, y0, x1, _ = _rect(f)
            if _overlap_area(nr, (x0, y0 - FRAME_TITLE_BAND, x1, y0 + (44 if f.get("subtitle") else 0))) > 0:
                out.append(f"not çerçeve başlığını kapatıyor: {n['id']} → {f['id']}")
        for it in items:
            if _overlap_area(nr, _rect(it)) > 0:
                out.append(f"not görseli kapatıyor: {n['id']} → {it['id']}")
        for m in notes:
            if m is not n and m["id"] > n["id"] and _overlap_area(nr, _rect(m)) > 0:
                out.append(f"not çakışması: {n['id']} ↔ {m['id']}")
        if not is_head:
            est_h = _estimate_note_height(n.get("text") or "", n.get("w") or 280)
            if est_h > float(n.get("h") or 0) + 18:
                out.append(f"not metni taşıyor: {n['id']} (önerilen h≥{est_h})")

    for i, a in enumerate(items):
        ra = _rect(a)
        area_a = max(1.0, (ra[2] - ra[0]) * (ra[3] - ra[1]))
        for b in items[i + 1:]:
            rb = _rect(b)
            ov = _overlap_area(ra, rb)
            if ov <= 0:
                continue
            area_b = max(1.0, (rb[2] - rb[0]) * (rb[3] - rb[1]))
            if ov / min(area_a, area_b) > 0.25:
                out.append(f"görsel çakışması: {a['id']} ↔ {b['id']}")
        for f in frames:
            if item_in_frame(a, f):
                fx0, fy0, fx1, fy1 = _rect(f)
                if ra[0] < fx0 - 8 or ra[1] < fy0 - 8 or ra[2] > fx1 + 8 or ra[3] > fy1 + 8:
                    out.append(f"görsel çerçeveden taşıyor: {a['id']} ({f['id']})")
                break
        if assets_by_id is not None and a.get("asset_id") not in assets_by_id:
            out.append(f"görselin asset'i kütüphanede yok: {a['id']} ({a.get('asset_id')})")

    frame_ids = {f["id"] for f in frames}
    for ar in arrows:
        if ar.get("from") not in frame_ids or ar.get("to") not in frame_ids:
            out.append(f"ok uçları çerçeve değil/silinmiş: {ar['id']} ({ar.get('from')} → {ar.get('to')})")
    return out


def _ensure_new_id(board: dict, oid: Optional[str], index: int) -> None:
    if not oid:
        return
    for coll in ("frames", "items", "notes", "arrows"):
        if any(o.get("id") == oid for o in board.get(coll) or []):
            raise HTTPException(status_code=400, detail=f"İşlem #{index}: '{oid}' id'si zaten kullanılıyor.")


def _fit_frame_in_board(board: dict, frame_id: str, gap: int = 20) -> int:
    """Fill the frame: try 1..n justified rows, keep the layout that covers the most area
    (aspect ratios kept), then snap the frame height to the content."""
    frames = board.get("frames") or []
    f = next((x for x in frames if x.get("id") == frame_id), None)
    if not f:
        raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {frame_id}")
    inside = [it for it in board.get("items") or [] if _item_inside_frame(it, f)]
    if not inside:
        return 0
    inside.sort(key=lambda a: (0 if a.get("is_primary") else 1, a.get("y", 0), a.get("x", 0)))
    pad = 24
    top = 56 if f.get("subtitle") else 24
    W = max(200.0, float(f["w"]) - pad * 2)
    H = max(150.0, float(f["h"]) - top - pad)
    ratios = [max(0.15, float(it.get("w", 1)) / max(1.0, float(it.get("h", 1)))) for it in inside]
    cap = [bool((it.get("note") or "").strip()) for it in inside]
    n = len(inside)

    def split(k: int) -> list[list[int]]:
        target = sum(ratios) / k
        rows, cur, acc = [], [], 0.0
        for i in range(n):
            cur.append(i)
            acc += ratios[i]
            left_rows = k - len(rows) - 1
            if left_rows > 0 and (acc >= target or n - i - 1 == left_rows) and n - i - 1 >= left_rows:
                rows.append(cur)
                cur, acc = [], 0.0
        if cur:
            rows.append(cur)
        return rows

    best = None
    for k in range(1, n + 1):
        rows = split(k)
        hs = [(W - gap * (len(r) - 1)) / sum(ratios[j] for j in r) for r in rows]
        fixed = gap * (len(rows) - 1) + sum(36 for r in rows if any(cap[j] for j in r))
        sc = min(1.0, (H - fixed) / sum(hs)) if sum(hs) > 0 else 1.0
        if sc <= 0:
            continue
        area = sum((h * sc) ** 2 * ratios[j] for r, h in zip(rows, hs) for j in r)
        if best is None or area > best[0]:
            best = (area, rows, [h * sc for h in hs])
    _, rows, hs = best
    y = float(f["y"]) + top
    right = 0.0
    for r, rh in zip(rows, hs):
        x = float(f["x"]) + pad
        for j in r:
            it = inside[j]
            it["x"], it["y"] = int(round(x)), int(round(y))
            it["w"], it["h"] = max(40, int(round(rh * ratios[j]))), max(40, int(round(rh)))
            x += rh * ratios[j] + gap
        right = max(right, x - gap)
        y += rh + gap + (36 if any(cap[j] for j in r) else 0)
    f["h"] = int(round(y - gap - float(f["y"]) + pad))
    f["w"] = max(320, int(round(right - float(f["x"]) + pad)))
    return n


def _pack_frame_in_board(board: dict, frame_id: str, gap: int = 20) -> int:
    frames = board.get("frames") or []
    items = board.get("items") or []
    f = next((x for x in frames if x.get("id") == frame_id), None)
    if not f:
        raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {frame_id}")

    inside = [it for it in items if _item_inside_frame(it, f)]
    if not inside:
        return 0
    inside.sort(key=lambda a: (0 if a.get("is_primary") else 1, a.get("y", 0), a.get("x", 0)))

    pad_x = 24
    top_off = 56 if f.get("subtitle") else 24
    max_row_w = max(260, float(f["w"]) - pad_x * 2)

    x = float(f["x"]) + pad_x
    y = float(f["y"]) + top_off
    row_max_h = 0.0
    row_has_cap = False
    used_max_w = 0.0
    in_row = 0

    for it in inside:
        w = max(40.0, float(it.get("w", 260)))
        h = max(40.0, float(it.get("h", 200)))
        if in_row > 0 and x + w > float(f["x"]) + pad_x + max_row_w + 4:
            x = float(f["x"]) + pad_x
            y += row_max_h + gap + (36 if row_has_cap else 0)
            row_max_h = 0.0
            row_has_cap = False
            in_row = 0
        it["x"] = int(round(x))
        it["y"] = int(round(y))
        x += w + gap
        used_max_w = max(used_max_w, x - (float(f["x"]) + pad_x) - gap)
        row_max_h = max(row_max_h, h)
        if (it.get("note") or "").strip():
            row_has_cap = True
        in_row += 1

    total_h = (y + row_max_h + (36 if row_has_cap else 0)) - float(f["y"])
    if total_h + 36 > float(f["h"]):
        f["h"] = int(round(total_h + 42))
    if used_max_w + pad_x * 2 > float(f["w"]):
        f["w"] = int(round(used_max_w + pad_x * 2))
    return len(inside)


def _move_frame_contents(board: dict, f: dict, dx: float, dy: float) -> int:
    """Shifts a frame and every item/note whose center lies inside it by (dx, dy)."""
    if not dx and not dy:
        return 0
    idx, idy = int(round(dx)), int(round(dy))
    moved = 0
    for coll in (board.get("items") or [], board.get("notes") or []):
        for obj in coll:
            if _item_inside_frame(obj, f):
                obj["x"] = int(obj.get("x", 0)) + idx
                obj["y"] = int(obj.get("y", 0)) + idy
                moved += 1
    f["x"] = int(f.get("x", 0)) + idx
    f["y"] = int(f.get("y", 0)) + idy
    return moved


def _reflow_overlaps_below(board: dict, anchor_id: str, gap_y: int = 160) -> list[str]:
    """After a frame grows, pushes any overlapping frames below it (with contents) down."""
    frames = board.get("frames") or []
    fmap = {fr["id"]: fr for fr in frames}
    if anchor_id not in fmap:
        return []
    queue = [anchor_id]
    shifted: list[str] = []
    limit = max(8, len(frames) * 3)
    steps = 0
    while queue and steps < limit:
        steps += 1
        cur_id = queue.pop(0)
        a = fmap[cur_id]
        ax0, ay0, ax1, ay1 = float(a["x"]), float(a["y"]) - FRAME_TITLE_BAND, float(a["x"]) + float(a["w"]), float(a["y"]) + float(a["h"])
        others = sorted((fr for fr in frames if fr["id"] != cur_id), key=lambda x: float(x["y"]))
        for b in others:
            bx0, by0, bx1, by1 = float(b["x"]), float(b["y"]) - FRAME_TITLE_BAND, float(b["x"]) + float(b["w"]), float(b["y"]) + float(b["h"])
            if min(ax1, bx1) <= max(ax0, bx0):
                continue
            if float(b["y"]) + float(b["h"]) * 0.5 < float(a["y"]) + float(a["h"]) * 0.5 and float(b["y"]) < float(a["y"]):
                continue
            if by0 < ay1 + 48 and ay0 < by1:
                need_dy = int(round((ay1 + gap_y) - float(b["y"])))
                if need_dy > 0:
                    _move_frame_contents(board, b, 0, need_dy)
                    if b["id"] not in shifted:
                        shifted.append(b["id"])
                    queue.append(b["id"])
    return shifted


def _layout_frames_in_board(board: dict, gap_x: int = 180, gap_y: int = 220, frame_ids: Optional[list[str]] = None) -> list[str]:
    """Preserves visual rows and aligns frames horizontally/vertically with zero overlap."""
    all_frames = board.get("frames") or []
    target_set = set(frame_ids) if frame_ids else {f["id"] for f in all_frames}
    targets = [f for f in all_frames if f["id"] in target_set]
    if not targets:
        return []
    targets.sort(key=lambda f: (float(f["y"]), float(f["x"])))
    rows: list[list[dict]] = []
    for f in targets:
        f_cy = float(f["y"]) + float(f["h"]) * 0.5
        placed = False
        for row in rows:
            r_top = min(float(x["y"]) for x in row)
            r_bot = max(float(x["y"]) + float(x["h"]) for x in row)
            if r_top <= f_cy <= r_bot or abs(float(f["y"]) - r_top) < min(float(f["h"]), r_bot - r_top) * 0.55:
                row.append(f)
                placed = True
                break
        if not placed:
            rows.append([f])

    min_x = min(float(f["x"]) for f in targets)
    cur_y = min(float(f["y"]) for f in targets)
    moved_ids: list[str] = []
    for row in rows:
        row.sort(key=lambda f: float(f["x"]))
        cur_x = min_x
        row_h = max(float(f["h"]) for f in row)
        for f in row:
            dx = cur_x - float(f["x"])
            dy = cur_y - float(f["y"])
            if abs(dx) >= 1 or abs(dy) >= 1:
                _move_frame_contents(board, f, dx, dy)
                moved_ids.append(f["id"])
            cur_x = float(f["x"]) + float(f["w"]) + gap_x
        cur_y += row_h + gap_y + FRAME_TITLE_BAND
    return moved_ids


def _apply_single_action(board: dict, op: dict, assets_by_id: dict[str, dict], index: int = 0) -> dict:
    kind = (op.get("type") or "").strip()
    frames = board.setdefault("frames", [])
    items = board.setdefault("items", [])
    notes = board.setdefault("notes", [])
    arrows = board.setdefault("arrows", [])

    def max_z() -> int:
        return max((int(x.get("z") or 0) for x in items), default=0)

    def need_ids(ids: set[str], coll: list[dict], label: str) -> None:
        missing = sorted(ids - {o["id"] for o in coll})
        if missing:
            raise HTTPException(status_code=404, detail=f"{label} bulunamadı: {', '.join(missing)}")

    if kind == "place_asset":
        aid = op.get("asset_id")
        asset = assets_by_id.get(aid)
        if not asset:
            raise HTTPException(status_code=404, detail=f"Asset bulunamadı: {aid} (bkz. 'assets' komutu)")
        _ensure_new_id(board, op.get("id"), index)
        w = int(op.get("w") or 280)
        ratio = (asset["height"] / asset["width"]) if asset.get("width") and asset.get("height") else 1.0
        h = int(op.get("h") or max(80, min(520, round(w * ratio))))
        frame_id = op.get("frame_id")
        if frame_id:
            f = next((fr for fr in frames if fr["id"] == frame_id), None)
            if not f:
                raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {frame_id}")
            x = int(f["x"] + 30)
            y = int(f["y"] + 60)
        else:
            x = int(op.get("x") or 0)
            y = int(op.get("y") or 0)
        fb = _norm_feedback(op.get("feedback"))
        item = {
            "id": op.get("id") or f"itm_{uuid.uuid4().hex[:8]}",
            "asset_id": aid,
            "x": x, "y": y, "w": w, "h": h,
            "z": int(op["z"]) if op.get("z") is not None else max_z() + 1,
            "is_primary": bool(op.get("is_primary", False)),
            "grayscale": bool(op.get("grayscale", False)),
            "flip_x": bool(op.get("flip_x", False)),
            "opacity": float(op.get("opacity", 1.0)),
            "note": str(op.get("note") or ""),
        }
        if fb:
            item["feedback"] = fb
        items.append(item)
        if frame_id and op.get("auto_pack", True):
            _pack_frame_in_board(board, frame_id)
        return {"placed": item["id"]}

    if kind == "move_items":
        ids = set(op.get("item_ids") or [])
        need_ids(ids, items, "Görsel öğesi")
        frame_id = op.get("frame_id")
        moved = 0
        if frame_id:
            f = next((fr for fr in frames if fr["id"] == frame_id), None)
            if not f:
                raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {frame_id}")
            for it in items:
                if it["id"] in ids:
                    it["x"] = int(f["x"] + 32)
                    it["y"] = int(f["y"] + 64)
                    moved += 1
            if op.get("auto_pack", True):
                _pack_frame_in_board(board, frame_id)
        else:
            dx = int(op.get("dx") or 0)
            dy = int(op.get("dy") or 0)
            for it in items:
                if it["id"] in ids:
                    if op.get("x") is not None: it["x"] = int(op["x"])
                    else: it["x"] = int(it["x"]) + dx
                    if op.get("y") is not None: it["y"] = int(op["y"])
                    else: it["y"] = int(it["y"]) + dy
                    moved += 1
        return {"moved": moved}

    if kind == "update_item":
        iid = op.get("item_id")
        it = next((x for x in items if x["id"] == iid), None)
        if not it:
            raise HTTPException(status_code=404, detail=f"Görsel öğesi bulunamadı: {iid}")
        for key in ("x", "y", "w", "h", "z"):
            if op.get(key) is not None:
                it[key] = int(op[key])
        for key in ("is_primary", "grayscale", "flip_x"):
            if op.get(key) is not None:
                it[key] = bool(op[key])
        if op.get("opacity") is not None:
            it["opacity"] = max(0.1, min(1.0, float(op["opacity"])))
        if op.get("note") is not None:
            it["note"] = str(op["note"])
        if "feedback" in op:
            fb = _norm_feedback(op.get("feedback"))
            if fb:
                it["feedback"] = fb
            else:
                it.pop("feedback", None)
        return {"updated": iid}

    if kind == "set_feedback":
        ids = set(op.get("item_ids") or [])
        need_ids(ids, items, "Görsel öğesi")
        fb = _norm_feedback(op.get("feedback"))
        changed = 0
        for it in items:
            if it["id"] not in ids:
                continue
            if (it.get("feedback") or "") != fb:
                changed += 1
            if fb:
                it["feedback"] = fb
            else:
                it.pop("feedback", None)
        return {"feedback": fb or "none", "items": len(ids), "changed": changed}

    if kind == "reset_feedback":
        mode = str(op.get("mode") or "all").strip().lower()
        if mode not in FEEDBACK_MODES:
            raise HTTPException(status_code=400, detail=f"Geçersiz mode: {mode!r} (all/liked/disliked/starred)")
        marks = FEEDBACK_MODES[mode]
        pool = items
        if op.get("item_ids"):
            ids = set(op["item_ids"])
            need_ids(ids, items, "Görsel öğesi")
            pool = [x for x in items if x["id"] in ids]
        if op.get("frame_id"):
            fid = op["frame_id"]
            if not any(fr["id"] == fid for fr in frames):
                raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {fid}")
            pool = [x for x in pool if _frame_of(x, frames) == fid]
        cleared = 0
        for it in pool:
            if (it.get("feedback") or "") in marks:
                it.pop("feedback", None)
                cleared += 1
        return {"cleared": cleared, "mode": mode}

    if kind == "delete_items":
        ids = set(op.get("item_ids") or [])
        need_ids(ids, items, "Görsel öğesi")
        before = len(items)
        board["items"] = [x for x in items if x["id"] not in ids]
        return {"deleted": before - len(board["items"])}

    if kind == "pack_frame":
        fid = op.get("frame_id", "")
        gap = int(op.get("gap", 20))
        packed = _fit_frame_in_board(board, fid, gap) if op.get("fit") else _pack_frame_in_board(board, fid, gap)
        reflowed = _reflow_overlaps_below(board, fid) if op.get("reflow", True) else []
        f = next((x for x in frames if x.get("id") == fid), None)
        out = {"packed": packed}
        if f:
            out["rect"] = [f["x"], f["y"], f["w"], f["h"]]
        if reflowed:
            out["reflowed"] = reflowed
        return out

    if kind == "create_frame":
        _ensure_new_id(board, op.get("id"), index)
        fx, fy = op.get("x"), op.get("y")
        if fx is None and fy is None and frames:
            fx = max(int(fr["x"]) + int(fr["w"]) for fr in frames) + 160
            fy = min(int(fr["y"]) for fr in frames)
        f = {
            "id": op.get("id") or f"frame_{uuid.uuid4().hex[:6]}",
            "title": str(op.get("title") or "Yeni Çerçeve"),
            "subtitle": str(op.get("subtitle") or ""),
            "x": int(fx or 0),
            "y": int(fy or 0),
            "w": int(op.get("w") or 960),
            "h": int(op.get("h") or 680),
            "color": str(op.get("color") or "#4ea8de"),
            "bg_opacity": max(0.0, min(1.0, float(op.get("bg_opacity", 0.0)))),
        }
        frames.append(f)
        return {"created_frame": f["id"], "rect": [f["x"], f["y"], f["w"], f["h"]]}

    if kind == "move_frame":
        fid = op.get("frame_id")
        f = next((x for x in frames if x["id"] == fid), None)
        if not f:
            raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {fid}")
        dx = (int(op["x"]) - int(f["x"])) if op.get("x") is not None else int(op.get("dx") or 0)
        dy = (int(op["y"]) - int(f["y"])) if op.get("y") is not None else int(op.get("dy") or 0)
        moved_items = _move_frame_contents(board, f, dx, dy)
        return {"moved_frame": fid, "moved_items": moved_items, "rect": [f["x"], f["y"], f["w"], f["h"]]}

    if kind == "update_frame":
        fid = op.get("frame_id")
        f = next((x for x in frames if x["id"] == fid), None)
        if not f:
            raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {fid}")
        for key in ("title", "subtitle", "color"):
            if op.get(key) is not None:
                f[key] = str(op[key])
        if op.get("with_items") and (op.get("x") is not None or op.get("y") is not None):
            dx = (int(op["x"]) - int(f["x"])) if op.get("x") is not None else 0
            dy = (int(op["y"]) - int(f["y"])) if op.get("y") is not None else 0
            _move_frame_contents(board, f, dx, dy)
        else:
            for key in ("x", "y"):
                if op.get(key) is not None:
                    f[key] = int(op[key])
        for key in ("w", "h"):
            if op.get(key) is not None:
                f[key] = int(op[key])
        if op.get("bg_opacity") is not None:
            f["bg_opacity"] = max(0.0, min(1.0, float(op["bg_opacity"])))
        return {"updated_frame": fid, "rect": [f["x"], f["y"], f["w"], f["h"]]}

    if kind == "layout_frames":
        gap_x = int(op.get("gap_x") if op.get("gap_x") is not None else 180)
        gap_y = int(op.get("gap_y") if op.get("gap_y") is not None else 220)
        moved = _layout_frames_in_board(board, gap_x=gap_x, gap_y=gap_y, frame_ids=op.get("frame_ids"))
        return {"layout_frames": len(moved), "moved": moved}

    if kind == "clear_board":
        counts = {
            "frames": len(frames) if not op.get("keep_frames") else 0,
            "items": len(items),
            "notes": len(notes) if not op.get("keep_notes") else 0,
            "arrows": len(arrows),
        }
        if not op.get("keep_frames"):
            board["frames"] = []
        board["items"] = []
        if not op.get("keep_notes"):
            board["notes"] = []
        board["arrows"] = []
        return {"cleared": counts}

    if kind == "set_grayscale_all":
        board["grayscale_all"] = bool(op.get("enabled", False))
        return {"grayscale_all": board["grayscale_all"]}

    if kind == "delete_frame":
        fid = op.get("frame_id")
        need_ids({fid}, frames, "Çerçeve")
        board["frames"] = [x for x in frames if x["id"] != fid]
        board["arrows"] = [a for a in arrows if a.get("from") != fid and a.get("to") != fid]
        return {"deleted_frame": fid}

    if kind == "create_heading":
        _ensure_new_id(board, op.get("id"), index)
        n = {
            "id": op.get("id") or f"head_{uuid.uuid4().hex[:6]}",
            "kind": "heading",
            "x": int(op.get("x") or 0),
            "y": int(op.get("y") or 0),
            "w": int(op.get("w") or 1600),
            "h": int(op.get("h") or 64),
            "color": str(op.get("color") or "#e2e8f0"),
            "text": str(op.get("text") or ""),
        }
        notes.append(n)
        return {"created_heading": n["id"]}

    if kind == "create_note":
        _ensure_new_id(board, op.get("id"), index)
        nw = int(op.get("w") or 280)
        txt = str(op.get("text") or "")
        raw_h = op.get("h")
        nh = _estimate_note_height(txt, nw) if str(raw_h).lower() == "auto" else int(raw_h or 170)
        n = {
            "id": op.get("id") or f"note_{uuid.uuid4().hex[:6]}",
            "x": int(op.get("x") or 0),
            "y": int(op.get("y") or 0),
            "w": nw,
            "h": nh,
            "color": str(op.get("color") or "#fef08a"),
            "text": txt,
        }
        if op.get("kind") == "heading":
            n["kind"] = "heading"
        notes.append(n)
        return {"created_note": n["id"], "h": nh}

    if kind == "update_note":
        nid = op.get("note_id")
        n = next((x for x in notes if x["id"] == nid), None)
        if not n:
            raise HTTPException(status_code=404, detail=f"Not bulunamadı: {nid}")
        for key in ("text", "color"):
            if op.get(key) is not None:
                n[key] = str(op[key])
        for key in ("x", "y", "w"):
            if op.get(key) is not None:
                n[key] = int(op[key])
        if op.get("h") is not None:
            n["h"] = _estimate_note_height(n.get("text") or "", n.get("w") or 280) if str(op["h"]).lower() == "auto" else int(op["h"])
        if op.get("kind") is not None:
            if op["kind"] == "heading":
                n["kind"] = "heading"
            else:
                n.pop("kind", None)
        return {"updated_note": nid}

    if kind == "delete_note":
        nid = op.get("note_id")
        need_ids({nid}, notes, "Not")
        board["notes"] = [x for x in notes if x["id"] != nid]
        return {"deleted_note": nid}

    if kind == "create_arrow":
        _ensure_new_id(board, op.get("id"), index)
        style = str(op.get("style") or "curve").lower()
        fside = str(op.get("from_side") or "auto").lower()
        tside = str(op.get("to_side") or "auto").lower()
        if style not in ("curve", "straight", "elbow"):
            raise HTTPException(status_code=400, detail=f"Geçersiz ok stili: {style!r} (curve/straight/elbow)")
        for s in (fside, tside):
            if s not in ("auto", "top", "bottom", "left", "right"):
                raise HTTPException(status_code=400, detail=f"Geçersiz ok kenarı: {s!r}")
        arr = {
            "id": op.get("id") or f"arr_{uuid.uuid4().hex[:6]}",
            "from": str(op.get("from") or ""),
            "to": str(op.get("to") or ""),
            "label": str(op.get("label") or ""),
            "style": style,
            "from_side": fside,
            "to_side": tside,
        }
        frame_ids = {f["id"] for f in frames}
        bad = [e for e in (arr["from"], arr["to"]) if e not in frame_ids]
        if bad:
            raise HTTPException(
                status_code=404,
                detail=f"Ok uçları çerçeve id'si olmalı; bulunamadı: {', '.join(bad) or '(boş)'}",
            )
        if arr["from"] == arr["to"]:
            raise HTTPException(status_code=400, detail="Ok bir çerçeveyi kendisine bağlayamaz.")
        arrows.append(arr)
        return {"created_arrow": arr["id"]}

    if kind == "update_arrow":
        aid = op.get("arrow_id")
        arr = next((x for x in arrows if x["id"] == aid), None)
        if not arr:
            raise HTTPException(status_code=404, detail=f"Ok bulunamadı: {aid}")
        if op.get("label") is not None:
            arr["label"] = str(op["label"])
        if op.get("style") is not None:
            st = str(op["style"]).lower()
            if st not in ("curve", "straight", "elbow"):
                raise HTTPException(status_code=400, detail=f"Geçersiz ok stili: {st!r}")
            arr["style"] = st
        for k in ("from_side", "to_side"):
            if op.get(k) is not None:
                sv = str(op[k]).lower()
                if sv not in ("auto", "top", "bottom", "left", "right"):
                    raise HTTPException(status_code=400, detail=f"Geçersiz ok kenarı: {sv!r}")
                arr[k] = sv
        return {"updated_arrow": aid}

    if kind == "delete_arrow":
        aid = op.get("arrow_id")
        need_ids({aid}, arrows, "Ok")
        board["arrows"] = [x for x in arrows if x["id"] != aid]
        return {"deleted_arrow": aid}

    raise HTTPException(status_code=400, detail=f"Bilinmeyen eylem türü: {kind}")


# --- FastAPI App ---

init_storage()

@asynccontextmanager
async def _app_lifespan(_app: FastAPI):
    try:
        yield
    finally:
        _close_all_sse_clients()


app = FastAPI(title="RefBoard Studio", version="2.1.0", lifespan=_app_lifespan)
# The UI is served from the same origin, so CORS is only needed for other local
# tools. Never allow "*": any website open in the user's browser could otherwise
# delete projects or write export folders to arbitrary paths.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Agent connection status (shown in the app's ⋮ menu) ---
AGENT_ACTIVITY: dict[str, Any] = {}      # last request made by refboard_cli.py (any agent)
LAST_AGENT_ACTION: dict[str, Any] = {}   # last board change made through /actions (any agent)
# Per agent ("claude", "gemini", …): last request and last board change. Agents don't hold a
# connection — every CLI command is a separate request — so "activity" is all there is to show.
AGENTS: dict[str, dict[str, Any]] = {}
# The one list of display names: the activity list and the "Otomatik kurulu" chips both use it.
AGENT_NAMES = {"claude": "Claude", "gemini": "Gemini", "antigravity": "Gemini", "codex": "Codex",
               "kiro": "Kiro", "cursor": "Cursor", "windsurf": "Windsurf", "agent": "Ajan"}


def _norm_actor(actor: str) -> str:
    a = (actor or "agent").strip().lower()[:40]
    if a == "antigravity":
        return "gemini"
    return a or "agent"


def _agents_file() -> Path:
    return DATA_DIR / "agents.json"


def _registry_file() -> Path:
    return DATA_DIR / "agent_registry.json"


def _load_registry() -> dict[str, dict]:
    """Agents RefBoard doesn't know out of the box, added by themselves with `refboard_cli register`."""
    data = _read_json(_registry_file(), {})
    agents = data.get("agents") if isinstance(data, dict) else None
    return {k: v for k, v in (agents or {}).items() if isinstance(v, dict)}


def _agent_name(actor: str) -> str:
    norm = _norm_actor(actor)
    if norm in AGENT_NAMES:
        return AGENT_NAMES[norm]
    return _load_registry().get(norm, {}).get("name") or norm


def _load_agents() -> None:
    data = _read_json(_agents_file(), {})
    if isinstance(data, dict):
        for k, v in data.items():
            if not isinstance(v, dict):
                continue
            nk = _norm_actor(k)
            if nk in AGENTS and float(AGENTS[nk].get("t") or 0) > float(v.get("t") or 0):
                continue
            AGENTS[nk] = v


def _save_agents() -> None:
    try:
        _atomic_write_json(_agents_file(), AGENTS)
    except Exception:
        pass


# One agent per project: the first agent that changes a project holds it until it has been
# quiet for AGENT_LOCK_SECONDS (or the user releases it in the app). Other agents can still
# read it and can work on other projects; one agent may hold several projects. The user's own
# edits in the app are never blocked.
AGENT_LOCK_SECONDS = 60
AGENT_LOCKS: dict[str, dict[str, Any]] = {}   # project_id -> {"actor", "t", "since"}


def _active_lock(project_id: str) -> Optional[dict]:
    lk = AGENT_LOCKS.get(project_id)
    if lk and time.time() - lk["t"] > AGENT_LOCK_SECONDS:
        AGENT_LOCKS.pop(project_id, None)
        return None
    return lk


def _touch_agent(actor: str, **fields) -> None:
    actor = _norm_actor(actor)
    first = actor not in AGENTS
    rec = AGENTS.setdefault(actor, {})
    rec.update(fields)
    rec["ts"] = _now_iso()
    rec["t"] = time.time()
    if first or "last_change" in fields:
        _save_agents()  # last-seen times of ordinary requests are kept in memory only
SKILL_NAME = "refboard-studio"
SKILL_DESCRIPTION = (
    "Use for the user's local RefBoard reference-board app (PureRef/Miro-style moodboards): create or "
    "reorganize boards, frames, notes and arrows; find images on Pinterest and place them; look at the board "
    "or part of it; react to what the user just changed or selected in the app (\"this image\", \"how does it "
    "look?\"); see which pictures the user liked or disliked on the board (Beğen / Beğenme) as contact sheets; "
    "backups, undo, export. Drives refboard_cli.py. Not for general image editing."
)


_load_agents()

@app.middleware("http")
async def _track_cli(request, call_next):
    client = request.headers.get("x-refboard-client", "")
    if client.startswith("cli"):
        m = re.match(r"/api/projects/([^/]+)(/[^?]*)?", request.url.path)
        actor = _norm_actor(client.partition(":")[2] or "agent")
        # Locks are only between agents: the person (the app, or the CLI run as "user") is never locked out
        # and never locks an agent out.
        if m and actor != "user":
            pid, rest = m.group(1), m.group(2) or ""
            lk = _active_lock(pid)
            writes = request.method in ("POST", "PUT", "PATCH", "DELETE") and not rest.startswith("/export")
            if lk and lk["actor"] != actor and writes:
                holder = _agent_name(lk["actor"])
                wait = int(AGENT_LOCK_SECONDS - (time.time() - lk["t"]))
                return JSONResponse(status_code=423, content={"detail": (
                    f"Bu projede şu an {holder} çalışıyor; aynı projede iki ajan aynı anda çalışamaz. "
                    f"Başka bir projede çalışabilirsin, ya da {holder} durduktan ~{max(wait, 1)} sn sonra "
                    f"(veya kullanıcı Ajanlar panelinde “Kilidi aç”a basınca) tekrar dene."
                )})
            if lk and lk["actor"] == actor:
                lk["t"] = time.time()          # any request by the holder keeps the project
            elif writes:
                AGENT_LOCKS[pid] = {"actor": actor, "t": time.time(), "since": _now_iso()}
        AGENT_ACTIVITY.update({
            "ts": _now_iso(), "t": time.time(), "method": request.method, "path": request.url.path,
            "actor": actor, "project_id": m.group(1) if m else None,
        })
        _touch_agent(actor, method=request.method, path=request.url.path,
                     project_id=m.group(1) if m else None)
        AGENT_ACTIVITY["inflight"] = AGENT_ACTIVITY.get("inflight", 0) + 1
        _notify_clients("agent", project_id=m.group(1) if m else None, agent=_agent_now(m.group(1) if m else ""))
        try:
            response = await call_next(request)
        finally:
            AGENT_ACTIVITY["inflight"] = max(0, AGENT_ACTIVITY.get("inflight", 1) - 1)
            AGENT_ACTIVITY["end"] = time.time()
            _notify_clients("agent", project_id=m.group(1) if m else None, agent=_agent_now(m.group(1) if m else ""))
    else:
        response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        # The WebView2 profile otherwise mixes a cached app.js with a newer index.html
        # after an update, which breaks startup (splash never goes away).
        response.headers["Cache-Control"] = "no-cache"
    elif (path.startswith("/assets/") or path.startswith("/thumbs/")) and response.status_code == 200:
        # Filenames are SHA-256 content-hashed (and regenerated video posters bust cache with ?v=<mtime>).
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


SKILL_LABELS = {"claude": "Claude", "gemini": "Gemini"}


def _skill_targets() -> dict[str, dict]:
    """name -> {root: folder that must exist (the agent is installed), path: SKILL.md, label}."""
    home = Path(os.environ.get("REFBOARD_SKILL_HOME") or Path.home())
    skill_dirs = {
        "claude": home / ".claude" / "skills",
        "gemini": home / ".gemini" / "config" / "skills",
        "codex": home / ".codex" / "skills",
        "kiro": home / ".kiro" / "skills",
    }
    out = {
        actor: {"root": d.parent if actor != "gemini" else d.parent.parent, "label": SKILL_LABELS.get(actor, AGENT_NAMES[actor]),
                "path": d / SKILL_NAME / "SKILL.md"}
        for actor, d in skill_dirs.items()
    }
    for actor, rec in _load_registry().items():
        if rec.get("skills_dir") and actor not in out:
            d = Path(rec["skills_dir"])
            out[actor] = {"root": d, "label": rec.get("name") or actor, "path": d / SKILL_NAME / "SKILL.md"}
    return out


def _python_exe() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        exe = exe.parent / "python.exe"
    return str(exe)


def _server_url() -> str:
    return f"http://127.0.0.1:{int(os.environ.get('REFBOARD_PORT', '8765'))}"


def _guide_text(skill_dir: Path | None = None) -> str:
    """AGENT_GUIDE.md with the real paths of this copy (they change with every update).
    In a skill folder it also names the CLI copy that sits next to SKILL.md: some agents' shells
    (sandboxes, packaged apps) can't see the install folder, but they always see their skills."""
    text = (BASE_DIR / "AGENT_GUIDE.md").read_text(encoding="utf-8")
    url = _server_url()
    if skill_dir is not None:
        fallback = (
            "\n**If that fails with \"not found\" / \"not recognized\"** (some agent shells can't see the install "
            "folder): don't search. Run the copy next to this SKILL.md with any Python 3 instead (standard library "
            f"only; `py` instead of `python` if only that exists): `python \"{skill_dir / 'refboard_cli.py'}\" projects`, "
            f"and write `python \"{skill_dir / 'refboard_cli.py'}\"` wherever this guide says `$PY $CLI`. "
            f"No Python at all: the same API is served at {url} (`/api/health`, `/openapi.json`)."
        )
    else:
        fallback = (
            "\n**If that fails with \"not found\" / \"not recognized\"**: don't search; the same API is served at "
            f"{url} (`/api/health`, `/openapi.json`)."
        )
    return (text.replace("{{FALLBACK}}", fallback)
            .replace("{{PY}}", _python_exe()).replace("{{CLI}}", str(BASE_DIR / "refboard_cli.py")))


def _skill_location() -> str:
    """refboard.json next to the CLI copy in a skill folder: where the install lives (to start the
    server and to read data files when the shell can see them) and the server address."""
    return json.dumps({
        "app": "refboard", "home": str(HOME_DIR), "app_dir": str(BASE_DIR),
        "python": _python_exe(), "url": _server_url(),
    }, ensure_ascii=False, indent=1) + "\n"


def _guide_file() -> Path:
    """A stable path for the "read this guide" text: it survives updates."""
    return HOME_DIR / "AGENT_GUIDE.md" if INSTALL_ROOT else DATA_DIR / "AGENT_GUIDE.md"


def _write_guide_file() -> None:
    try:
        f = _guide_file()
        want = _guide_text()
        if not f.exists() or f.read_text(encoding="utf-8") != want:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(want, encoding="utf-8")
    except Exception:
        pass


def _owns_skills() -> bool:
    """A source/dev copy leaves the agents' skills alone once RefBoard is installed."""
    if INSTALL_ROOT or os.environ.get("REFBOARD_SKILL_HOME"):
        return True
    try:
        info = json.loads((Path(os.environ.get("LOCALAPPDATA", "")) / "RefBoard" / "install.json").read_text(encoding="utf-8"))
        return not (Path(info["root"]) / "current.txt").exists()
    except Exception:
        return True


def _skill_text(skill_dir: Path) -> str:
    return f"---\nname: {SKILL_NAME}\ndescription: {SKILL_DESCRIPTION}\n---\n\n{_guide_text(skill_dir)}"


def _write_if_changed(path: Path, data: bytes) -> None:
    """Atomic: an agent running the CLI copy mid-update sees the old file or the new one, never half."""
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    try:
        for attempt in range(20):  # another program (the agent) may be reading it
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.05)
    finally:
        tmp.unlink(missing_ok=True)


SKILL_SYNC_LOCK = threading.Lock()


def _sync_skills() -> dict[str, dict]:
    """Install/refresh the RefBoard skill for every agent found on this computer, so they
    recognise "RefBoard …" requests on their own. Agents that aren't installed are skipped."""
    # The panel asks for status twice at once; two simultaneous writes of the same file fail on Windows.
    with SKILL_SYNC_LOCK:
        return _sync_skills_locked()


def _skill_states() -> dict[str, dict]:
    """Read-only: what is installed for each agent (a source copy when RefBoard is also installed)."""
    out = {}
    for name, t in _skill_targets().items():
        state = "absent" if not t["root"].exists() else ("ok" if t["path"].exists() else "missing")
        out[name] = {"state": state, "path": str(t["path"]), "label": t["label"]}
    return out


def _sync_skills_locked() -> dict[str, dict]:
    cli = (BASE_DIR / "refboard_cli.py").read_bytes()
    location = _skill_location().encode("utf-8")
    out = {}
    for name, t in _skill_targets().items():
        path = t["path"]
        if not t["root"].exists():
            out[name] = {"state": "absent", "path": str(path), "label": t["label"]}
            continue
        try:
            # SKILL.md is written last: an agent that sees the new text also finds the new CLI copy.
            _write_if_changed(path.parent / "refboard_cli.py", cli)
            _write_if_changed(path.parent / "refboard.json", location)
            _write_if_changed(path, _skill_text(path.parent).encode("utf-8"))
            out[name] = {"state": "ok", "path": str(path), "label": t["label"]}
        except Exception as e:
            out[name] = {"state": "error", "path": str(path), "label": t["label"], "error": str(e)}
    return out


def _bg_sync_guide_and_skills() -> None:
    try:
        _write_guide_file()
        if _owns_skills():
            _sync_skills()
    except Exception:
        pass


if not os.environ.get("REFBOARD_HEALTHCHECK"):
    threading.Thread(target=_bg_sync_guide_and_skills, daemon=True, name="refboard-skill-sync").start()


@app.get("/api/agent/status")
def api_agent_status(request: Request):
    # also picks up guide edits and agents installed since startup
    skills = _sync_skills() if _owns_skills() else _skill_states()
    _write_guide_file()
    return {
        "server_url": str(request.base_url).rstrip("/"),
        "cli_path": str(BASE_DIR / "refboard_cli.py"),
        "guide_path": str(_guide_file()),
        "last_cli": AGENT_ACTIVITY or None,
        "last_action": LAST_AGENT_ACTION or None,
        "locks": [
            {"project_id": pid, "actor": lk["actor"], "name": _agent_name(lk["actor"]),
             "since": lk["since"]}
            for pid in list(AGENT_LOCKS) if (lk := _active_lock(pid))
        ],
        "agents": sorted(
            [
                {
                    "id": k, "name": _agent_name(k), "ts": v.get("ts"),
                    "live": time.time() - float(v.get("t") or 0) < 20,
                    "project_id": v.get("project_id"), "last_change": v.get("last_change"),
                }
                for k, v in AGENTS.items()
            ],
            key=lambda a: a["ts"] or "", reverse=True,
        ),
        "skills": skills,
        "now": _now_iso(),
    }


@app.post("/api/projects/{project_id}/agent-lock/release")
def api_release_agent_lock(project_id: str):
    """Frees a project an agent is holding: the user from the app, or the holding agent itself when
    it is done (another agent's request is refused with 423 by the middleware)."""
    return {"ok": True, "released": AGENT_LOCKS.pop(project_id, None) is not None}


class RegisterAgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor: str
    name: str = ""
    skills_dir: str = ""
    exe: str = ""


@app.post("/api/agent/register")
def api_register_agent(req: RegisterAgentRequest):
    """An agent RefBoard doesn't know introduces itself: its name, the program it runs in (so the
    CLI recognises it next time) and, if it supports SKILL.md skills, its skills folder — RefBoard
    then installs the skill there and keeps it up to date like for Claude Code and Gemini."""
    actor = req.actor.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,29}", actor) or actor in ("agent", "user", "system"):
        raise HTTPException(status_code=400, detail="--actor kısa bir ad olmalı (ör. kiro, cursor, codex).")
    rec = {"name": (req.name.strip() or AGENT_NAMES.get(actor) or actor.capitalize())[:40]}
    if req.exe.strip():
        rec["exe"] = req.exe.strip().lower()[:80]
    if req.skills_dir.strip():
        d = Path(req.skills_dir.strip()).expanduser()
        if not d.is_dir():
            raise HTTPException(status_code=400, detail=f"Skill klasörü bulunamadı: {d}")
        rec["skills_dir"] = str(d.resolve())
    with SKILL_SYNC_LOCK:
        data = _read_json(_registry_file(), {})
        if not isinstance(data, dict):
            data = {}
        agents = data.setdefault("agents", {})
        agents[actor] = {**agents.get(actor, {}), **rec, "registered_at": _now_iso()}
        _atomic_write_json(_registry_file(), data)
    skills = _sync_skills()
    return {"ok": True, "actor": actor, "agent": agents[actor], "skill": skills.get(actor)}


# --- Models ---

class ImportUrlRequest(BaseModel):
    url: str
    tags: list[str] = []
    title: str = ""


class ImportBoardRequest(BaseModel):
    url: str
    max_pins: int = 300
    extra_tags: list[str] = []


class UpdateAssetRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[list[str]] = None


class CreateProjectRequest(BaseModel):
    name: str
    description: str = ""
    template: str = "blank"


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class AgentActionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # e.g. "ops"/"operations" → clear 422, not silently ignored
    actor: str = "agent"
    summary: str = ""
    actions: list[Any]
    dry_run: bool = False


class SectionSheetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sections: list[dict[str, Any]]
    cell: int = 220
    meta: bool = True
    cols: int = 5


class ExportBriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    frame_id: str
    out_dir: str = ""


class PaletteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    frame_id: Optional[str] = None
    count: int = 6
    place: bool = False
    actor: str = "agent"


class CreateBackupRequest(BaseModel):
    label: str = ""
    actor: str = "user"


class ExportFoldersRequest(BaseModel):
    target_dir: str = ""


class PickFolderRequest(BaseModel):
    initial_dir: str = ""


@app.get("/api/update/status")
def api_update_status():
    return {**UPDATER.status(), "home": str(HOME_DIR), "data_dir": str(DATA_DIR)}


@app.post("/api/update/check")
def api_update_check():
    # runs in FastAPI's thread pool; a download can take a while, so don't block the request on it
    threading.Thread(target=UPDATER.check, daemon=True).start()
    time.sleep(0.3)
    return {**UPDATER.status(), "home": str(HOME_DIR), "data_dir": str(DATA_DIR)}


def _take_moved_from() -> str:
    """Set by "Hakkında → Taşı": the folder RefBoard was moved from (read once, then removed)."""
    f = DATA_DIR / "moved-from.txt"
    try:
        text = f.read_text(encoding="utf-8").strip()
        f.unlink()
        return text
    except Exception:
        return ""


MOVED_FROM = _take_moved_from()


@app.get("/api/health")
def api_health():
    return {
        "ok": True,
        "app": "refboard",
        "version": UPDATER.running_version(),
        "app_dir": str(BASE_DIR),
        "pid": os.getpid(),
        "home": str(HOME_DIR),
        "default_export_dir": str(EXPORTS_DIR),
        "moved_from": MOVED_FROM,
    }


_PICKER_LOCK = threading.Lock()


@app.post("/api/pick-folder")
def api_pick_folder(req: PickFolderRequest = PickFolderRequest()):
    """Opens a native Windows folder selection dialog forced to foreground on top of the browser."""
    import subprocess
    import sys

    if not _PICKER_LOCK.acquire(blocking=False):
        return {"path": ""}

    try:
        init_dir = req.initial_dir.strip() or str(EXPORTS_DIR)
        if not Path(init_dir).exists():
            init_dir = str(EXPORTS_DIR)

        helper_code = (
            "import sys, ctypes, tkinter as tk\n"
            "from tkinter import filedialog\n"
            "try:\n"
            "    ctypes.windll.user32.AllowSetForegroundWindow(-1)\n"
            "except Exception:\n"
            "    pass\n"
            "root = tk.Tk()\n"
            "root.overrideredirect(True)\n"
            "root.geometry('1x1+-10000+-10000')\n"
            "root.attributes('-topmost', True)\n"
            "root.lift()\n"
            "root.focus_force()\n"
            "root.update()\n"
            "path = filedialog.askdirectory(\n"
            "    parent=root,\n"
            "    title='Dışa Aktarma Klasörünü Seç',\n"
            "    initialdir=sys.argv[1],\n"
            "    mustexist=False,\n"
            ")\n"
            "root.destroy()\n"
            "print(path or '', end='')\n"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [sys.executable, "-c", helper_code, init_dir],
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=creationflags,
        )
        return {"path": proc.stdout.strip()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Klasör seçici açılamadı: {exc}")
    finally:
        _PICKER_LOCK.release()


@app.get("/favicon.ico")
def serve_favicon():
    ico = BASE_DIR / "RefBoard.ico"
    if ico.exists():
        return FileResponse(str(ico), media_type="image/x-icon")
    raise HTTPException(status_code=404, detail="Icon not found")


# --- Asset Endpoints ---

@app.get("/api/assets")
def api_list_assets(
    q: str = Query(default=""),
    tag: str = Query(default=""),
    board: str = Query(default=""),
    collection: str = Query(default=""),
    category: str = Query(default="", description="pinterest | web | local"),
    project: str = Query(default="", description="only assets used in this project"),
    unused_in: str = Query(default="", description="only assets NOT used in this project"),
    ids: str = Query(default="", description="comma separated asset ids (exact lookup)"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=0, ge=0, le=2000, description="0 = everything (old behaviour)"),
):
    """Library listing, newest first. With `limit` it is paged (the app loads 200 at a time);
    filtering, search and counting all happen here so the app never needs the whole library."""
    _prune_in_background()
    view = _asset_view()
    total = len(view["sorted"])
    if ids.strip():
        by_id = view["by_id"]
        picked = [by_id[i] for i in dict.fromkeys(x.strip() for x in ids.split(",")) if i in by_id]
        return {"assets": picked, "total": total, "matched": len(picked), "offset": 0, "limit": len(picked),
                "assets_rev": view["rev"], "facets": view["facets"]}
    assets = view["sorted"]
    ql = q.strip().lower()
    if ql:
        assets = [
            a for a in assets
            if ql in (a.get("title") or "").lower()
            or ql in (a.get("description") or "").lower()
            or ql in (a.get("board_source") or "").lower()
            or ql in (a.get("collection") or "").lower()
            or any(ql in t.lower() for t in (a.get("tags") or []))
        ]
    if tag:
        tl = tag.strip().lower()
        assets = [a for a in assets if any(tl == t.lower() for t in (a.get("tags") or []))]
    if board:
        bl = board.strip().lower()
        assets = [a for a in assets if (a.get("board_source") or "").lower() == bl]
    if collection:
        cl = collection.strip().lower()
        assets = [a for a in assets if (a.get("collection") or "").lower() == cl]
    if category:
        assets = [a for a in assets if _asset_category(a) == category]
    for pid, keep in ((project, True), (unused_in, False)):
        if pid:
            b = _read_json(get_board_path(pid), {}) if _safe_project_dir_ok(pid) else {}
            used = {it.get("asset_id") for it in b.get("items") or []}
            assets = [a for a in assets if (a["id"] in used) == keep]
    matched = len(assets)
    if limit:
        assets = assets[offset:offset + limit]
    out = {
        "assets": assets, "total": total, "matched": matched, "offset": offset, "limit": limit,
        "assets_rev": view["rev"], "facets": view["facets"],
    }
    if not limit:  # old callers (CLI) also got these lists
        all_assets = view["sorted"]
        out["boards"] = sorted({a["board_source"] for a in all_assets if a.get("board_source")})
        out["collections"] = view["facets"]["collections"]
        out["tags"] = sorted({t for a in all_assets for t in (a.get("tags") or []) if t})
    return out


def _safe_project_dir_ok(project_id: str) -> bool:
    try:
        _safe_project_dir(project_id)
        return True
    except Exception:
        return False


@app.post("/api/assets/upload")
def api_upload_assets(
    files: list[UploadFile] = File(...),
    tags: str = Form(default=""),
    collection: str = Form(default=""),
    collections_json: str = Form(default=""),
):
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    per_file_cols: list[str] = []
    if collections_json.strip():
        try:
            parsed = json.loads(collections_json)
            if isinstance(parsed, list):
                per_file_cols = [str(x or "").strip() for x in parsed]
        except Exception:
            pass
    results = []
    errors = []
    for idx, f in enumerate(files):
        try:
            raw = f.file.read()
            if not raw:
                continue
            ext_hint = Path(f.filename or "image.png").suffix or ".png"
            info = _save_media_bytes(raw, ext_hint)
            title = Path(f.filename or "Görsel").stem
            col = per_file_cols[idx] if idx < len(per_file_cols) and per_file_cols[idx] else collection.strip()
            asset, is_new = register_or_get_asset(
                info,
                title=title,
                collection=col,
                tags=tag_list + ["yerel"],
            )
            results.append({"asset": asset, "is_new": is_new})
        except Exception as e:
            errors.append({"filename": f.filename, "error": str(e)})

    if not results and errors:
        raise HTTPException(status_code=400, detail=f"Görsel yüklenemedi: {errors[0]['error']}")
    return {"uploaded": results, "errors": errors, "assets_rev": ASSETS_REV}


class ImportLocalAssetsRequest(BaseModel):
    path: str = ""
    paths: list[str] = []


_LOCAL_IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"} | set(VIDEO_EXTS)
MAX_VIDEO_BYTES = 200 * 1024 * 1024  # clips of effects, not films


def _save_media_bytes(raw: bytes, ext_hint: str) -> dict:
    """Image (incl. animated GIF/WebP) or short video -> stored file + thumbnail info."""
    if is_video_ext(ext_hint):
        if len(raw) > MAX_VIDEO_BYTES:
            raise ValueError(f"Video çok büyük ({len(raw) // (1024 * 1024)} MB, sınır {MAX_VIDEO_BYTES // (1024 * 1024)} MB).")
        return save_video_bytes(raw, ASSETS_DIR, THUMBS_DIR, ext_hint=ext_hint)
    return save_image_bytes(raw, ASSETS_DIR, THUMBS_DIR, ext_hint=ext_hint)


@app.post("/api/assets/import-local")
def api_import_local_assets(req: ImportLocalAssetsRequest):
    raw_list = [s.strip() for s in (req.paths or []) if s and s.strip()]
    if not raw_list and (req.path or "").strip():
        raw_list = [req.path.strip()]
    if not raw_list:
        raise HTTPException(status_code=400, detail="Dosya veya klasör yolu boş.")

    files_to_import: list[tuple[Path, str]] = []
    for raw_path in raw_list:
        p = Path(raw_path)
        if not p.exists():
            continue
        if p.is_file():
            if p.suffix.lower() in _LOCAL_IMG_EXTS:
                files_to_import.append((p, ""))
        elif p.is_dir():
            col_name = p.name.strip()
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in _LOCAL_IMG_EXTS:
                    files_to_import.append((child, col_name))

    if not files_to_import:
        first = Path(raw_list[0])
        if not first.exists():
            raise HTTPException(status_code=400, detail="Seçilen dosya veya klasör bulunamadı.")
        if first.is_dir():
            raise HTTPException(status_code=400, detail="Seçilen klasörde desteklenen görsel bulunamadı.")
        raise HTTPException(
            status_code=400,
            detail="Yalnızca desteklenen dosyalar (.png, .jpg, .webp, .gif, .mp4, .webm) veya bunları içeren klasörler yüklenebilir.",
        )

    results = []
    errors = []
    for fpath, col in files_to_import:
        try:
            raw = fpath.read_bytes()
            if not raw:
                continue
            info = _save_media_bytes(raw, fpath.suffix or ".png")
            asset, is_new = register_or_get_asset(
                info,
                title=fpath.stem or "Görsel",
                collection=col,
                tags=["yerel"],
            )
            results.append({"asset": asset, "is_new": is_new})
        except Exception as e:
            errors.append({"filename": fpath.name, "error": str(e)})

    if not results and errors:
        raise HTTPException(status_code=400, detail=f"Görsel yüklenemedi: {errors[0]['error']}")
    return {"uploaded": results, "errors": errors, "assets_rev": ASSETS_REV}


@app.post("/api/assets/import-url")
def api_import_url(req: ImportUrlRequest):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL boş olamaz.")

    kind, norm_url = classify_url(url)

    if kind == "board":
        job_id = _start_board_import_job(norm_url, max_pins=300, extra_tags=req.tags)
        return {"kind": "board", "job_id": job_id, "normalized_url": norm_url}

    if kind == "pin":
        try:
            pin = fetch_single_pin(norm_url)
            info = download_and_save_image(pin["image_url"], ASSETS_DIR, THUMBS_DIR)
            tags = list(pin.get("tags") or []) + list(req.tags)
            if "pinterest" not in tags:
                tags.append("pinterest")
            asset, is_new = register_or_get_asset(
                info,
                title=pin["title"],
                description=pin["description"],
                source_url=pin["source_url"],
                pin_id=pin["pin_id"],
                tags=tags,
            )
            return {"kind": "pin", "asset": asset, "is_new": is_new, "assets_rev": ASSETS_REV}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Pin indirilemedi: {e}")

    if kind == "image":
        try:
            info = download_and_save_image(norm_url, ASSETS_DIR, THUMBS_DIR)
            fname = req.title.strip() or Path(norm_url.split("?")[0]).stem or "Web Görseli"
            asset, is_new = register_or_get_asset(
                info,
                title=fname,
                source_url=norm_url,
                tags=list(req.tags) + ["web"],
            )
            return {"kind": "image", "asset": asset, "is_new": is_new, "assets_rev": ASSETS_REV}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Görsel indirilemedi: {e}")

    try:
        info = download_and_save_image(url, ASSETS_DIR, THUMBS_DIR)
        asset, is_new = register_or_get_asset(
            info,
            title=req.title.strip() or "Web Görseli",
            source_url=url,
            tags=list(req.tags) + ["web"],
        )
        return {"kind": "image", "asset": asset, "is_new": is_new}
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Bağlantı tanınamadı. Pinterest pano/pin linki veya doğrudan görsel URL'si girin.",
        )


def _start_board_import_job(
    url: str = "",
    max_pins: int = 300,
    extra_tags: Optional[list[str]] = None,
    *,
    query: str = "",
    section: Optional[str] = None,
    count: Optional[int] = None,
    shuffle: bool = False,
    offset: int = 0,
) -> str:
    """Background Pinterest import: a whole board, one section of it, or a pin search.
    count/offset/shuffle pick a subset (e.g. 10 random pins, or pins 20–40)."""
    offset = max(0, int(offset or 0))
    if count and not shuffle:
        max_pins = min(max_pins, offset + count)  # only fetch what is needed
    elif count and query:
        max_pins = min(max_pins, max(50, offset + count * 4))  # random pick from the top results
    # (random from a board: fetch the whole board, up to max_pins)

    def fetch(progress_cb):
        if query:
            return search_pins(query, max_pins=max_pins, progress_cb=progress_cb)
        return fetch_board_pins(url, max_pins=max_pins, progress_cb=progress_cb, section=section)

    def select(pins: list[dict]) -> list[dict]:
        pins = pins[offset:]
        if shuffle:
            pins = random.sample(pins, len(pins))
        return pins[:count] if count else pins

    # Forget finished jobs older than an hour (each keeps its full asset list in memory).
    now = time.time()
    for jid in [j for j, v in IMPORT_JOBS.items() if v.get("status") != "running" and now - v.get("started", now) > 3600]:
        IMPORT_JOBS.pop(jid, None)
    job_id = uuid.uuid4().hex[:12]
    IMPORT_JOBS[job_id] = {
        "job_id": job_id,
        "started": now,
        "status": "running",
        "message": "Pinterest panosu hazırlanıyor...",
        "board_name": "",
        "total": 0,
        "done": 0,
        "added": 0,
        "skipped": 0,
        "failed": 0,
        "assets": [],
        "error": None,
    }

    def worker():
        job = IMPORT_JOBS[job_id]
        try:
            def on_scan(msg: str, cur: int, tot: int):
                job["message"] = msg
                job["total"] = tot

            board_data = fetch(on_scan)
            pins = select(board_data["pins"])
            board_name = board_data["board_name"]
            job["board_name"] = board_name
            job["total"] = len(pins)

            if not pins:
                job["status"] = "completed"
                job["message"] = "Panoda indirilebilir pin bulunamadı."
                return

            existing_by_pin: dict[str, dict] = {
                a["pin_id"]: a for a in load_assets() if a.get("pin_id")
            }

            to_download: list[dict] = []
            ordered_results: dict[str, dict] = {}
            for p in pins:
                if p["pin_id"] in existing_by_pin:
                    job["done"] += 1
                    job["skipped"] += 1
                    ordered_results[p["pin_id"]] = existing_by_pin[p["pin_id"]]
                else:
                    to_download.append(p)

            job["message"] = (
                f"'{board_name}' indiriliyor ({job['done']}/{len(pins)})..."
                if to_download
                else f"'{board_name}' zaten güncel ({len(pins)} görsel)."
            )

            if to_download:
                sess = create_session()

                def dl_one(pin_rec: dict):
                    info = download_and_save_image(pin_rec["image_url"], ASSETS_DIR, THUMBS_DIR, sess=sess)
                    tags = list(pin_rec.get("tags") or []) + list(extra_tags or [])
                    if "pinterest" not in tags:
                        tags.append("pinterest")
                    asset, is_new = register_or_get_asset(
                        info,
                        title=pin_rec["title"],
                        description=pin_rec["description"],
                        source_url=pin_rec["source_url"],
                        pin_id=pin_rec["pin_id"],
                        board_source=board_name,
                        collection="" if query else board_name,
                        tags=tags,
                    )
                    return pin_rec["pin_id"], asset, is_new

                with ThreadPoolExecutor(max_workers=8) as pool:
                    futures = [pool.submit(dl_one, p) for p in to_download]
                    for fut in as_completed(futures):
                        try:
                            pid, asset, is_new = fut.result()
                            ordered_results[pid] = asset
                            if is_new:
                                job["added"] += 1
                            else:
                                job["skipped"] += 1
                        except Exception:
                            job["failed"] += 1
                        finally:
                            job["done"] += 1
                            job["message"] = (
                                f"'{board_name}' indiriliyor: {job['done']}/{len(pins)} "
                                f"(+{job['added']} yeni)"
                            )

            job["assets"] = [ordered_results[p["pin_id"]] for p in pins if p["pin_id"] in ordered_results]
            job["status"] = "completed"
            job["message"] = (
                f"Tamamlandı! '{board_name}': {job['added']} yeni eklendi, "
                f"{job['skipped']} zaten vardı"
                + (f", {job['failed']} hata." if job["failed"] else ".")
            )
        except Exception as e:
            job["status"] = "error"
            job["error"] = str(e)
            job["message"] = f"Hata: {e}"

    threading.Thread(target=worker, daemon=True).start()
    return job_id


@app.post("/api/import/pinterest-board")
def api_import_pinterest_board(req: ImportBoardRequest):
    kind, norm_url = classify_url(req.url)
    if kind != "board":
        raise HTTPException(
            status_code=400,
            detail="Bu bağlantı bir Pinterest panosu gibi görünmüyor.",
        )
    job_id = _start_board_import_job(norm_url, max_pins=req.max_pins, extra_tags=req.extra_tags)
    return {"job_id": job_id, "normalized_url": norm_url}


class PinterestImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = ""          # board or section URL
    query: str = ""        # or a Pinterest search
    section: str = ""      # section title/slug (for a board URL)
    count: Optional[int] = None
    random: bool = False
    offset: int = 0
    tags: list[str] = []


@app.post("/api/import/pinterest")
def api_import_pinterest(req: PinterestImportRequest):
    """Board / section / search import with subset selection (used by the CLI)."""
    if bool(req.url.strip()) == bool(req.query.strip()):
        raise HTTPException(status_code=400, detail="Ya 'url' (pano/bölüm) ya da 'query' (arama) verin.")
    if req.count is not None and not (1 <= req.count <= 500):
        raise HTTPException(status_code=400, detail="'count' 1–500 arası olmalı.")
    url = ""
    if req.url.strip():
        kind, url = classify_url(req.url)
        if kind != "board":
            raise HTTPException(status_code=400, detail="Bu bağlantı bir Pinterest panosu/bölümü değil (tek pin için 'pin' komutu).")
    job_id = _start_board_import_job(
        url, max_pins=1000, extra_tags=req.tags,
        query=req.query.strip(), section=req.section.strip() or None,
        count=req.count, shuffle=req.random, offset=req.offset,
    )
    return {"job_id": job_id}


@app.get("/api/pinterest/sections")
def api_pinterest_sections(url: str = Query(...)):
    kind, norm = classify_url(url)
    if kind != "board":
        raise HTTPException(status_code=400, detail="Pinterest pano bağlantısı bekleniyor.")
    try:
        return fetch_board_sections(norm)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/import/jobs/{job_id}")
def api_get_import_job(job_id: str):
    job = IMPORT_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="İçe aktarma görevi bulunamadı.")
    return job


@app.patch("/api/assets/{asset_id}")
def api_update_asset(asset_id: str, req: UpdateAssetRequest):
    with DATA_LOCK:
        assets = load_assets()
        for a in assets:
            if a["id"] == asset_id:
                if req.title is not None:
                    a["title"] = req.title.strip()[:140]
                if req.description is not None:
                    a["description"] = req.description.strip()[:400]
                if req.tags is not None:
                    a["tags"] = [t.strip() for t in req.tags if t.strip()]
                save_assets(assets)
                return {"asset": a, "assets_rev": ASSETS_REV}
    raise HTTPException(status_code=404, detail="Görsel bulunamadı.")


@app.post("/api/assets/{asset_id}/poster")
def api_set_asset_poster(asset_id: str, file: UploadFile = File(...)):
    """The app captures a real still frame of a video (no ffmpeg needed) and stores it as the thumbnail,
    so contact sheets and exports show the clip instead of a placeholder."""
    raw = file.file.read()
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        im.load()
        im = im.convert("RGB")
        im.thumbnail((520, 520), Image.Resampling.LANCZOS)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Poster görseli okunamadı: {e}")
    with DATA_LOCK:
        assets = load_assets()
        a = next((x for x in assets if x["id"] == asset_id), None)
        if not a:
            raise HTTPException(status_code=404, detail="Görsel bulunamadı.")
        if a.get("kind") != "video":
            raise HTTPException(status_code=400, detail="Poster yalnızca videolar için.")
        tp = THUMBS_DIR / a["thumb_filename"]
        tmp = tp.with_suffix(f".{os.getpid()}.part.webp")
        im.save(tmp, format="WEBP", quality=84)
        os.replace(tmp, tp)
        a["poster"] = True
        a["thumb_url"] = f"/thumbs/{tp.name}?v={time.time_ns()}"
        save_assets(assets)
        return {"ok": True, "asset": a, "assets_rev": ASSETS_REV}


@app.delete("/api/assets/{asset_id}")
def api_delete_asset(
    asset_id: str,
    delete_file: bool = Query(default=True),
    except_project: Optional[str] = Query(default=None),
):
    with DATA_LOCK:
        used_in = []
        for p in load_projects():
            if p["id"] == except_project:
                continue
            b = _read_json(get_board_path(p["id"]), {})
            if any(it.get("asset_id") == asset_id for it in b.get("items") or []):
                used_in.append(p.get("name") or p["id"])
        if used_in:
            raise HTTPException(
                status_code=409,
                detail=f"Bu görsel başka projelerde kullanılıyor: {', '.join(used_in)}. Önce oradan kaldırın.",
            )
        assets = load_assets()
        target = None
        remaining = []
        for a in assets:
            if a["id"] == asset_id:
                target = a
            else:
                remaining.append(a)
        if not target:
            raise HTTPException(status_code=404, detail="Görsel bulunamadı.")
        save_assets(remaining)

        if delete_file:
            still_used = any(a.get("filename") == target.get("filename") for a in remaining)
            if not still_used:
                for p in (ASSETS_DIR / target["filename"], THUMBS_DIR / target["thumb_filename"], _med_lod_path(asset_id)):
                    try:
                        if p.exists():
                            p.unlink()
                    except Exception:
                        pass
    return {"deleted": asset_id, "assets_rev": ASSETS_REV}


@app.api_route("/api/assets/{asset_id}/lod", methods=["GET", "HEAD"])
def api_asset_medium_lod(asset_id: str):
    """On-demand cached 1440px Lanczos LOD preview for high-resolution images (>1800px).
    Gives Miro/Figma-grade mid-zoom clarity with ~10x lower decoded RAM and immutable caching."""
    view = _asset_view()
    asset = view["by_id"].get(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Görsel bulunamadı.")
    orig = ASSETS_DIR / (asset.get("filename") or "")
    if not orig.is_file():
        raise HTTPException(status_code=404, detail="Görsel dosyası bulunamadı.")
    if asset.get("kind") == "video" or asset.get("animated"):
        return FileResponse(orig, headers={"Cache-Control": "public, max-age=31536000, immutable"})
    med = _med_lod_path(asset_id)
    if not med.is_file():
        try:
            from PIL import Image, ImageOps
            with Image.open(orig) as im:
                im = ImageOps.exif_transpose(im)
                if max(im.size) <= MED_LOD_MAX:
                    return FileResponse(orig, headers={"Cache-Control": "public, max-age=31536000, immutable"})
                has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
                im = im.convert("RGBA" if has_alpha else "RGB")
                im.thumbnail((MED_LOD_MAX, MED_LOD_MAX), Image.Resampling.LANCZOS)
                THUMBS_DIR.mkdir(parents=True, exist_ok=True)
                tmp = med.with_suffix(f".{os.getpid()}_{threading.get_ident()}.tmp.webp")
                try:
                    im.save(tmp, "WEBP", quality=92, method=4)
                    os.replace(tmp, med)
                finally:
                    tmp.unlink(missing_ok=True)
        except Exception:
            return FileResponse(orig, headers={"Cache-Control": "public, max-age=31536000, immutable"})
    return FileResponse(
        med,
        media_type="image/webp",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


# --- Project, Board, History, Backup & Agent Action Endpoints ---

@app.get("/api/projects")
def api_list_projects():
    projects = load_projects()
    enriched = []
    for p in projects:
        bp = get_board_path(p["id"])
        b = _read_json(bp, {})
        items = b.get("items") or []
        enriched.append({
            **p,
            "item_count": len(items),
            "liked_count": sum(1 for it in items if it.get("feedback") == "approve"),
            "disliked_count": sum(1 for it in items if it.get("feedback") == "reject"),
            "frame_count": len(b.get("frames") or []),
            "asset_ids": sorted({it["asset_id"] for it in items if it.get("asset_id")}),
        })
    last = _read_json(UI_STATE_FILE, {}).get("last_project_id")
    return {"projects": enriched, "last_project_id": last, "projects_rev": PROJECTS_REV}


@app.get("/api/assets/sheet")
def api_asset_sheet(
    ids: str = Query(...),
    cell: int = Query(default=200, ge=80, le=400),
    meta: bool = Query(default=False),
    cols: Optional[int] = Query(default=None, ge=1, le=12),
):
    """Contact sheet PNG of the given asset ids (comma separated), each labelled with its id."""
    want = [s.strip() for s in ids.split(",") if s.strip()][:60]
    by_id = {a["id"]: a for a in load_assets()}
    missing = [i for i in want if i not in by_id]
    if missing:
        raise HTTPException(status_code=404, detail=f"Bulunamadı: {', '.join(missing)}")
    png = render_contact_sheet([by_id[i] for i in want], ASSETS_DIR, cell=cell, meta=meta, cols=cols)
    return Response(content=png, media_type="image/png")


@app.post("/api/assets/sheet")
def api_asset_sheet_sections(req: SectionSheetRequest):
    """Combined contact sheet with titled sections (used by multi-query pin-search)."""
    by_id = {a["id"]: a for a in load_assets()}
    sections = []
    for sec in req.sections:
        title = str(sec.get("title") or "Görseller")
        items = [by_id[i] for i in (sec.get("ids") or []) if i in by_id]
        if items:
            sections.append((title, items))
    if not sections:
        raise HTTPException(status_code=400, detail="Sheet için geçerli görsel bulunamadı.")
    png = render_sectioned_contact_sheet(sections, ASSETS_DIR, cell=max(80, min(400, req.cell)), meta=req.meta, cols=max(1, min(10, req.cols)))
    return Response(content=png, media_type="image/png")


@app.get("/api/assets/dupes")
def api_asset_dupes(threshold: int = Query(default=8, ge=0, le=20)):
    """Finds near-duplicate assets in the library using 64-bit dHash Hamming distance."""
    assets = load_assets()
    hashes: list[tuple[dict, int]] = []
    for a in assets:
        fn = a.get("thumb_filename") or a.get("filename") or ""
        p = (THUMBS_DIR / a["thumb_filename"]) if a.get("thumb_filename") and (THUMBS_DIR / a["thumb_filename"]).exists() else (ASSETS_DIR / a["filename"])
        key = f"{a['id']}:{fn}"
        hv = DHASH_CACHE.get(key)
        if hv is None and p.exists():
            hv = compute_dhash(p)
            if hv is not None:
                DHASH_CACHE[key] = hv
        if hv is not None:
            hashes.append((a, hv))

    n = len(hashes)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(n):
        hi = hashes[i][1]
        for j in range(i + 1, n):
            if (hi ^ hashes[j][1]).bit_count() <= threshold:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri

    buckets: dict[int, list[dict]] = {}
    for i, (a, _) in enumerate(hashes):
        buckets.setdefault(find(i), []).append(a)
    groups = [
        [
            {"id": a["id"], "title": a.get("title", ""), "width": a.get("width"), "height": a.get("height"), "collection": a.get("collection", "")}
            for a in grp
        ]
        for grp in buckets.values() if len(grp) > 1
    ]
    return {"threshold": threshold, "groups": groups, "group_count": len(groups)}


# --- Live selection (what the user has selected in the app right now) ---
# In memory only: lets an agent resolve "this image" / "the frame I selected".
SELECTIONS: dict[str, dict] = {}


class SelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str]


@app.put("/api/projects/{project_id}/selection")
def api_put_selection(project_id: str, req: SelectionRequest):
    SELECTIONS[project_id] = {"ids": req.ids[:200], "ts": _now_iso()}
    return {"ok": True}


def _entity_index(snap: dict) -> dict[str, tuple[str, dict]]:
    out: dict[str, tuple[str, dict]] = {}
    for kind in ("frames", "items", "notes", "arrows"):
        for o in snap.get(kind) or []:
            if o.get("id"):
                out[o["id"]] = (kind, o)
    return out


def _frame_of(o: dict, frames: list[dict]) -> Optional[str]:
    for f in frames:
        if item_in_frame(o, f):
            return f["id"]
    return None


def _label(kind: str, o: dict, assets_by_id: dict) -> str:
    if kind == "items":
        t = (o.get("note") or (assets_by_id.get(o.get("asset_id")) or {}).get("title") or "").strip()
        return f'"{t[:40]}"' if t else ""
    if kind == "frames":
        return f'"{(o.get("title") or "")[:40]}"'
    if kind == "notes":
        return '"' + (o.get("text") or "").replace("\n", " ")[:40] + '"'
    return f'{o.get("from")}→{o.get("to")}'


def _fmt_num(v: Any) -> str:
    return str(int(round(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) else json.dumps(v, ensure_ascii=False)


def _diff_snapshots(old: dict, new: dict, assets_by_id: dict) -> tuple[list[str], list[str]]:
    """Human/agent-readable net diff between two board snapshots + ids that changed."""
    lines: list[str] = []
    changed: list[str] = []
    a, b = _entity_index(old), _entity_index(new)
    of, nf = old.get("frames") or [], new.get("frames") or []
    names = {"frames": "çerçeve", "items": "görsel", "notes": "not", "arrows": "ok"}
    for oid, (kind, o) in b.items():
        if oid not in a:
            where = ""
            if kind in ("items", "notes"):
                fr = _frame_of(o, nf)
                where = f" [{fr}]" if fr else " [çerçeve dışı]"
            rect = f" rect=({_fmt_num(o.get('x'))},{_fmt_num(o.get('y'))},{_fmt_num(o.get('w'))},{_fmt_num(o.get('h'))})" if kind != "arrows" else ""
            lines.append(f"+ {names[kind]} {oid} {_label(kind, o, assets_by_id)}{where}{rect}")
            changed.append(oid)
    for oid, (kind, o) in a.items():
        if oid not in b:
            lines.append(f"- {names[kind]} {oid} {_label(kind, o, assets_by_id)} silindi")
    for oid, (kind, n) in b.items():
        if oid not in a:
            continue
        o = a[oid][1]
        if o == n:
            continue
        parts: list[str] = []
        if (o.get("w"), o.get("h")) != (n.get("w"), n.get("h")) and o.get("w"):
            k = float(n.get("w", 0)) / float(o.get("w") or 1)
            parts.append(f"boyut {_fmt_num(o.get('w'))}x{_fmt_num(o.get('h'))}→{_fmt_num(n.get('w'))}x{_fmt_num(n.get('h'))} (×{k:.2f})")
        if (o.get("x"), o.get("y")) != (n.get("x"), n.get("y")):
            parts.append(f"konum ({_fmt_num(o.get('x'))},{_fmt_num(o.get('y'))})→({_fmt_num(n.get('x'))},{_fmt_num(n.get('y'))})")
        if kind in ("items", "notes"):
            f0, f1 = _frame_of(o, of), _frame_of(n, nf)
            if f0 != f1:
                parts.append(f"çerçeve {f0 or 'dışarı'}→{f1 or 'dışarı'}")
        for k in sorted(set(o) | set(n)):
            if k in ("x", "y", "w", "h", "id") or o.get(k) == n.get(k):
                continue
            ov, nv = o.get(k), n.get(k)
            if k == "feedback":
                parts.append(f"beğeni {FEEDBACK_LABEL_TR.get(ov or '', ov)}→{FEEDBACK_LABEL_TR.get(nv or '', nv)}")
                continue
            if isinstance(nv, str) and len(nv) > 40:
                nv = nv[:40] + "…"
            if isinstance(ov, str) and len(ov) > 40:
                ov = ov[:40] + "…"
            parts.append(f"{k} {_fmt_num(ov)}→{_fmt_num(nv)}")
        if parts:
            lines.append(f"~ {names[kind]} {oid} {_label(kind, n, assets_by_id)}: " + ", ".join(parts))
            changed.append(oid)
    if bool(old.get("grayscale_all")) != bool(new.get("grayscale_all")):
        lines.append(f"~ pano gri ton: {bool(new.get('grayscale_all'))}")
    return lines, changed


def _feedback_delta(old: dict, new: dict) -> dict:
    """Like/dislike marks that differ between two snapshots (new items count from 'işaretsiz')."""
    before = {o["id"]: (o.get("feedback") or "") for o in old.get("items") or [] if o.get("id")}
    moved = []
    for o in new.get("items") or []:
        oid = o.get("id")
        if not oid:
            continue
        a, b = before.get(oid, ""), o.get("feedback") or ""
        if a != b:
            moved.append({"id": oid, "from": a or "none", "to": b or "none"})
    out = {
        "liked": sum(1 for m in moved if m["to"] == "approve"),
        "disliked": sum(1 for m in moved if m["to"] == "reject"),
        "starred": sum(1 for m in moved if m["to"] == "star"),
        "cleared": sum(1 for m in moved if m["to"] == "none"),
        "items": moved[:200],
    }
    return out


@app.get("/api/projects/{project_id}/changes")
def api_changes(
    project_id: str,
    actor: str = Query(default="agent"),
    steps: Optional[int] = Query(default=None, ge=1, le=80),
):
    """What changed since `actor`'s last history step (default), or over the last N steps."""
    actor = _norm_actor(actor)
    hist = _load_history(project_id)
    entries = hist.get("entries") or []
    if not entries:
        b = _read_json(get_board_path(project_id), {})
        return {"since": None, "steps": [], "changes": [], "changed_ids": [], "selection": _selection_info(project_id),
                "feedback": _feedback_delta({}, {}), "feedback_totals": _feedback_counts(b.get("items") or [])}
    idx = int(hist.get("index", len(entries) - 1))
    if steps:
        base, since = max(0, idx - steps), f"son {steps} adım"
    else:
        mine = [i for i in range(idx + 1) if _norm_actor(entries[i].get("actor") or "") == actor]
        if mine:
            base, since = mine[-1], f"'{actor}' son işleminden (#{mine[-1]}) beri"
        else:
            base, since = max(0, idx - 1), "son adım"
    assets_by_id = {x["id"]: x for x in load_assets()}
    cur_snap = _load_snapshot(project_id, entries[idx])
    base_snap = _load_snapshot(project_id, entries[base])
    lines, changed = _diff_snapshots(base_snap, cur_snap, assets_by_id)
    cur = _entity_index(cur_snap)
    return {
        "since": since,
        "steps": [
            {"index": i, "actor": entries[i].get("actor", "user"), "summary": entries[i].get("summary", ""), "ts": entries[i].get("ts", "")}
            for i in range(base + 1, idx + 1)
        ],
        "changes": lines,
        "changed_ids": [c for c in changed if c in cur and cur[c][0] != "arrows"],
        "selection": _selection_info(project_id),
        "feedback": _feedback_delta(base_snap, cur_snap),
        "feedback_totals": _feedback_counts(cur_snap.get("items") or []),
    }


def _selection_info(project_id: str) -> dict:
    sel = SELECTIONS.get(project_id) or {}
    ids = sel.get("ids") or []
    if not ids:
        return {"ids": [], "labels": []}
    bp = get_board_path(project_id)
    board = _read_json(bp, _blank_board())
    idx = _entity_index(_board_snapshot(board))
    assets_by_id = {x["id"]: x for x in load_assets()}
    live = [i for i in ids if i in idx]
    return {"ids": live, "labels": [f"{i} {_label(idx[i][0], idx[i][1], assets_by_id)}" for i in live], "ts": sel.get("ts")}


@app.get("/api/projects/{project_id}/selection")
def api_get_selection(project_id: str):
    return _selection_info(project_id)


class UiStateRequest(BaseModel):
    last_project_id: str
    show: bool = False  # another program (Studio) asks the open window to switch to this board


@app.put("/api/ui-state")
def api_set_ui_state(req: UiStateRequest):
    """Remembers which project the UI had open, so the app reopens it next time."""
    with DATA_LOCK:
        if req.last_project_id:
            projects = load_projects()
            for p in projects:
                if p["id"] == req.last_project_id:
                    p["opened_at"] = _now_iso()
                    save_projects(projects)
                    break
        st = _read_json(UI_STATE_FILE, {})
        st["last_project_id"] = req.last_project_id
        _atomic_write_json(UI_STATE_FILE, st)
    if req.show and any(p["id"] == req.last_project_id for p in load_projects()):
        _notify_clients("show", project_id=req.last_project_id)
    return {"ok": True}


@app.post("/api/projects")
def api_create_project(req: CreateProjectRequest):
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Proje adı boş olamaz.")

    with DATA_LOCK:
        projects = load_projects()
        base_slug = _slugify(name)
        slug = base_slug
        existing_ids = {p["id"] for p in projects}
        i = 2
        while slug in existing_ids:
            slug = f"{base_slug}-{i}"
            i += 1

        proj = {
            "id": slug,
            "name": name,
            "description": req.description.strip(),
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        projects.append(proj)
        save_projects(projects)

        tpl = (req.template or "blank").strip().lower()
        if tpl == "demo":
            board = _seed_demo_project()
        elif tpl == "empty":
            board = _empty_board()
        else:
            board = _blank_board()
        _record_board_commit(slug, board, actor="user", action="create_project", summary=f"Proje oluşturuldu: {name}")
        return {"project": proj, "board": board, "projects_rev": PROJECTS_REV}


@app.patch("/api/projects/{project_id}")
def api_update_project(project_id: str, req: UpdateProjectRequest):
    with DATA_LOCK:
        projects = load_projects()
        for p in projects:
            if p["id"] == project_id:
                if req.name is not None and req.name.strip():
                    p["name"] = req.name.strip()
                if req.description is not None:
                    p["description"] = req.description.strip()
                p["updated_at"] = _now_iso()
                save_projects(projects)
                return {"project": p, "projects_rev": PROJECTS_REV}
    raise HTTPException(status_code=404, detail="Proje bulunamadı.")


@app.delete("/api/projects/{project_id}")
def api_delete_project(project_id: str, delete_assets: bool = Query(default=False)):
    deleted_assets_count = 0
    with DATA_LOCK:
        projects = load_projects()
        if len(projects) <= 1:
            raise HTTPException(status_code=400, detail="En az bir proje kalmalıdır.")
        new_projs = [p for p in projects if p["id"] != project_id]
        if len(new_projs) == len(projects):
            raise HTTPException(status_code=404, detail="Proje bulunamadı.")

        proj_asset_ids: set[str] = set()
        if delete_assets:
            b = _read_json(get_board_path(project_id), {})
            proj_asset_ids = {it["asset_id"] for it in (b.get("items") or []) if it.get("asset_id")}

        save_projects(new_projs)
        pdir = _safe_project_dir(project_id)
        if pdir.exists():
            shutil.rmtree(pdir, ignore_errors=True)

        if delete_assets and proj_asset_ids:
            still_used_ids: set[str] = set()
            for p in new_projs:
                ob = _read_json(get_board_path(p["id"]), {})
                for it in (ob.get("items") or []):
                    if it.get("asset_id"):
                        still_used_ids.add(it["asset_id"])
            to_delete_ids = proj_asset_ids - still_used_ids
            if to_delete_ids:
                assets = load_assets()
                removed = []
                remaining = []
                for a in assets:
                    if a["id"] in to_delete_ids:
                        removed.append(a)
                    else:
                        remaining.append(a)
                if removed:
                    save_assets(remaining)
                    remaining_files = {a.get("filename") for a in remaining if a.get("filename")}
                    for a in removed:
                        if a.get("filename") and a["filename"] not in remaining_files:
                            for fp in (ASSETS_DIR / a["filename"], THUMBS_DIR / (a.get("thumb_filename") or ""), _med_lod_path(a["id"])):
                                try:
                                    if fp.is_file():
                                        fp.unlink()
                                except Exception:
                                    pass
                    deleted_assets_count = len(removed)
    return {
        "deleted": project_id,
        "deleted_assets": deleted_assets_count,
        "projects_rev": PROJECTS_REV,
        "assets_rev": ASSETS_REV,
    }


class ImportLocalProjectRequest(BaseModel):
    path: str
    preview: bool = False


def _import_project_file_map(file_map: dict[str, bytes], preview: bool = False) -> dict:
    manifest_key = next((k for k in file_map if k == "refboard.json"), None)
    if not manifest_key:
        manifest_key = next((k for k in sorted(file_map) if k.endswith("/refboard.json") and k.count("/") == 1), None)
    if not manifest_key:
        raise HTTPException(status_code=400, detail="Seçilen dosya/klasör geçerli bir RefBoard projesi değil (refboard.json bulunamadı).")

    prefix = manifest_key[:-len("refboard.json")]
    try:
        manifest = json.loads(file_map[manifest_key].decode("utf-8-sig"))
    except Exception:
        raise HTTPException(status_code=400, detail="refboard.json okunamadı.")
    if manifest.get("format") != "refboard-project" or not isinstance(manifest.get("board"), dict):
        raise HTTPException(status_code=400, detail="Bu dosya/klasör geçerli bir RefBoard proje paketi değil.")

    proj_meta = manifest.get("project") or {}
    orig_name = str(proj_meta.get("name") or "İçe Aktarılan Proje").strip() or "İçe Aktarılan Proje"
    orig_desc = str(proj_meta.get("description") or "").strip()
    board_in = copy.deepcopy(manifest["board"])
    assets_meta = manifest.get("assets") or {}

    existing_names = {(p.get("name") or "").strip().lower() for p in load_projects()}
    if orig_name.lower() in existing_names:
        raise HTTPException(
            status_code=409,
            detail=f'"{orig_name}" adında bir proje zaten var.',
        )

    if preview:
        return {
            "ok": True,
            "project_name": orig_name,
            "description": orig_desc,
            "frame_count": len(board_in.get("frames") or []),
            "item_count": len(board_in.get("items") or []),
            "note_count": len(board_in.get("notes") or []),
            "asset_count": len(assets_meta),
        }

    def find_file_bytes(rel: str) -> Optional[bytes]:
        r = str(rel or "").replace("\\", "/").lstrip("./")
        for cand in (prefix + r, r):
            if cand in file_map:
                return file_map[cand]
        tail = "/" + r
        for k, v in file_map.items():
            if k.endswith(tail):
                return v
        return None

    id_map: dict[str, str] = {}
    added_assets = 0
    reused_assets = 0
    with DATA_LOCK:
        for old_aid, meta in assets_meta.items():
            if not isinstance(meta, dict):
                continue
            raw_img = find_file_bytes(meta.get("file") or "")
            if not raw_img:
                continue
            try:
                ext = Path(str(meta.get("file") or "img.jpg")).suffix or ".jpg"
                info = _save_media_bytes(raw_img, ext)
                asset, is_new = register_or_get_asset(
                    info,
                    title=meta.get("title") or "",
                    description=meta.get("description") or "",
                    source_url=meta.get("source_url") or "",
                    pin_id=meta.get("pin_id") or "",
                    board_source=meta.get("board_source") or "",
                    collection=meta.get("collection") or "",
                    tags=meta.get("tags") or [],
                )
                id_map[old_aid] = asset["id"]
                if is_new:
                    added_assets += 1
                else:
                    reused_assets += 1
            except Exception:
                continue

        new_items = []
        for it in board_in.get("items") or []:
            nid = id_map.get(it.get("asset_id"))
            if nid:
                it["asset_id"] = nid
                new_items.append(it)
        board_in["items"] = new_items

        projects = load_projects()
        existing_names = {p["name"].strip().lower() for p in projects}
        final_name = orig_name
        ni = 2
        while final_name.lower() in existing_names:
            final_name = f"{orig_name} ({ni})"
            ni += 1

        base_slug = _slugify(final_name)
        slug = base_slug
        existing_ids = {p["id"] for p in projects}
        si = 2
        while slug in existing_ids:
            slug = f"{base_slug}-{si}"
            si += 1

        proj = {
            "id": slug,
            "name": final_name,
            "description": orig_desc,
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        projects.append(proj)
        save_projects(projects)
        _record_board_commit(slug, board_in, actor="user", action="import_project", summary=f"Proje paketi içe aktarıldı: {final_name}")
        return {
            "project": proj,
            "board": board_in,
            "added_assets": added_assets,
            "reused_assets": reused_assets,
            "projects_rev": PROJECTS_REV,
            "assets_rev": ASSETS_REV,
        }


@app.post("/api/projects/import-local")
def api_import_local_project(req: ImportLocalProjectRequest):
    """Imports a project from a local .zip/.refboard file or folder containing refboard.json."""
    p = Path(req.path.strip())
    if not p.exists():
        raise HTTPException(status_code=400, detail="Seçilen dosya veya klasör bulunamadı.")
    file_map: dict[str, bytes] = {}
    if p.is_file():
        if p.name.lower() == "refboard.json":
            p = p.parent
        else:
            try:
                with zipfile.ZipFile(p, "r") as zf:
                    for zi in zf.infolist():
                        if not zi.is_dir():
                            file_map[zi.filename.replace("\\", "/").lstrip("./")] = zf.read(zi.filename)
            except zipfile.BadZipFile:
                raise HTTPException(status_code=400, detail="Seçilen dosya geçerli bir RefBoard proje paketi (.zip) değil.")
            return _import_project_file_map(file_map, preview=req.preview)
    if p.is_dir():
        if not (p / "refboard.json").exists():
            raise HTTPException(status_code=400, detail="Seçilen klasör geçerli bir RefBoard projesi değil (refboard.json bulunamadı).")
        for fp in p.rglob("*"):
            if fp.is_file():
                file_map[fp.relative_to(p).as_posix()] = fp.read_bytes()
        return _import_project_file_map(file_map, preview=req.preview)
    raise HTTPException(status_code=400, detail="Geçersiz dosya veya klasör.")


@app.post("/api/projects/import")
async def api_import_project_package(
    file: Optional[UploadFile] = File(default=None),
    files: Optional[list[UploadFile]] = File(default=None),
    paths: str = Form(default="[]"),
    preview: bool = Query(default=False),
):
    """Imports a portable .zip/.refboard project package or folder containing refboard.json."""
    file_map: dict[str, bytes] = {}
    if file is not None:
        raw_zip = await file.read()
        try:
            with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
                for zi in zf.infolist():
                    if not zi.is_dir():
                        norm_p = zi.filename.replace("\\", "/").lstrip("./")
                        file_map[norm_p] = zf.read(zi.filename)
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Geçersiz proje paketi (.zip / .refboard).")
    elif files:
        try:
            rel_paths = json.loads(paths or "[]")
        except Exception:
            rel_paths = []
        for idx, uf in enumerate(files):
            rp = str(rel_paths[idx] if idx < len(rel_paths) else (uf.filename or "")).replace("\\", "/").lstrip("./")
            if rp:
                file_map[rp] = await uf.read()
    else:
        raise HTTPException(status_code=400, detail="Bir proje paketi (.zip) veya refboard.json içeren klasör seçin.")

    return _import_project_file_map(file_map, preview=preview)


@app.get("/api/projects/{project_id}/board")
def api_get_board(project_id: str):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    board = _read_json(bp, _blank_board())
    return {"project_id": project_id, "board": board, "rev": _board_rev(board)}


@app.get("/api/projects/{project_id}/board/rev")
def api_get_board_rev(project_id: str):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    return {
        "rev": _board_rev(_read_json(bp, {})),
        "projects_rev": PROJECTS_REV,
        "assets_rev": ASSETS_REV,
        "agent": _agent_now(project_id),
    }


@app.get("/api/events")
async def api_events(request: Request):
    """Server-Sent Events stream pushing board/asset/project/agent changes instantly (zero idle polling)."""
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue(maxsize=64)
    sub = (loop, q)
    with _SSE_LOCK:
        _SSE_LISTENERS.add(sub)

    async def stream():
        try:
            hello = {"type": "hello", "projects_rev": PROJECTS_REV, "assets_rev": ASSETS_REV}
            yield f"data: {json.dumps(hello, ensure_ascii=False)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=20.0)
                    if msg is None:
                        break
                    yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            pass
        finally:
            with _SSE_LOCK:
                _SSE_LISTENERS.discard(sub)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


AGENT_BANNER_GRACE_S = 4


def _agent_now(project_id: str) -> Optional[dict]:
    """What an agent is doing right now, for the in-app banner: shown while a CLI command runs and
    for a few seconds after (the app polls every ~2.6 s, so short commands would be missed)."""
    a = dict(AGENT_ACTIVITY)
    if not a:
        return None
    if not a.get("inflight") and time.time() - a.get("end", a.get("t", 0)) > AGENT_BANNER_GRACE_S:
        return None
    if a.get("project_id") not in (None, project_id):
        return None
    path, method = a.get("path", ""), a.get("method", "GET")
    if path.endswith("/actions") or (method == "PUT" and path.endswith("/board")):
        doing = "panoyu düzenliyor"
    elif "/export/png" in path or "/assets/sheet" in path:
        doing = "görsellere bakıyor"
    elif "/import" in path or "pinterest" in path or "/upload" in path:
        doing = "görsel indiriyor"
    elif path.endswith("/undo") or path.endswith("/redo") or "/restore" in path:
        doing = "geçmişte geziniyor"
    elif "/backups" in path and method == "POST":
        doing = "yedek alıyor"
    elif a.get("project_id"):
        doing = "panoyu inceliyor"
    else:
        doing = "çalışıyor"
    return {"actor": a.get("actor", "agent"), "name": _agent_name(a.get("actor", "agent")), "doing": doing,
            "inflight": bool(a.get("inflight")), "age": round(time.time() - a["t"], 1)}


@app.put("/api/projects/{project_id}/board")
def api_save_board(
    project_id: str,
    board: dict[str, Any],
    actor: str = Query(default="user"),
    summary: str = Query(default=""),
    base_rev: Optional[int] = Query(default=None),
):
    bp = get_board_path(project_id)
    with DATA_LOCK:
        # Optimistic concurrency: if the board changed since the client loaded it
        # (e.g. an agent edit), refuse so the client can merge instead of silently
        # overwriting the other change.
        if base_rev is not None and bp.exists() and _board_rev(_read_json(bp, {})) != base_rev:
            raise HTTPException(status_code=409, detail="Pano başka bir yerden değişti (çakışma).")
        rev = _record_board_commit(project_id, board, actor=actor, action="save", summary=summary)
    return {"ok": True, "rev": rev}


@app.post("/api/projects/{project_id}/actions")
def api_agent_actions(project_id: str, req: AgentActionsRequest):
    """Execute one or more structured board mutations atomically with full history recording."""
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    raw_ops = req.actions
    if not raw_ops:
        raise HTTPException(status_code=400, detail="İşlem listesi boş ('actions': [...] bekleniyor).")
    # Validate the whole batch up front so a typo in op #9 fails before anything runs.
    ops = [_validate_op(raw, i) for i, raw in enumerate(raw_ops)]
    actor = _norm_actor(req.actor)
    warnings: list[str] = []
    with DATA_LOCK:
        board = _read_json(bp, _blank_board())
        if req.dry_run:
            board = copy.deepcopy(board)
        assets_by_id = {a["id"]: a for a in load_assets()}
        lint_before = set(lint_board(board, assets_by_id))
        results = []
        for i, op in enumerate(ops):
            try:
                results.append(_apply_single_action(board, op, assets_by_id, index=i))
            except HTTPException as e:
                # Whole batch is atomic: nothing was written.
                raise HTTPException(
                    status_code=e.status_code,
                    detail=f"İşlem #{i} ({op['type']}) başarısız, hiçbir değişiklik kaydedilmedi: {e.detail}",
                )
        # Only report problems this batch introduced, not pre-existing ones.
        warnings += [w for w in lint_board(board, assets_by_id) if w not in lint_before]
        if req.dry_run:
            return {"ok": True, "dry_run": True, "results": results, "warnings": warnings, "rev": _board_rev(board)}
        summary = req.summary.strip() or f"{actor}: {len(raw_ops)} işlem"
        rev = _record_board_commit(project_id, board, actor=actor, action="agent_actions", summary=summary)
        LAST_AGENT_ACTION.update({"ts": _now_iso(), "project_id": project_id, "actor": actor, "summary": summary})
        _touch_agent(actor, last_change={"ts": _now_iso(), "project_id": project_id, "summary": summary})
    return {"ok": True, "results": results, "warnings": warnings, "rev": rev, "board": board}


@app.get("/api/projects/{project_id}/lint")
def api_lint(project_id: str):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}
    return {"warnings": lint_board(board, assets_by_id)}


# --- Like / dislike overview for agents (item level) ---

def _items_with_frames(board: dict) -> list[tuple[dict, Optional[dict]]]:
    """Board items in reading order (frame order, then top-to-bottom, left-to-right) with their frame."""
    frames = board.get("frames") or []
    order = {f["id"]: i for i, f in enumerate(frames)}
    out = []
    for it in board.get("items") or []:
        out.append((it, next((f for f in frames if item_in_frame(it, f)), None)))
    out.sort(key=lambda p: (order.get(p[1]["id"], 10**6) if p[1] else 10**6, round(float(p[0].get("y", 0)) / 40), float(p[0].get("x", 0))))
    return out


@app.get("/api/projects/{project_id}/feedback")
def api_feedback(
    project_id: str,
    mode: str = Query(default="all", description="all | liked | disliked | starred | unrated"),
    frame_id: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    per: int = Query(default=25, ge=1, le=60),
):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    mode = mode.strip().lower()
    if mode != "unrated" and mode not in FEEDBACK_MODES:
        raise HTTPException(status_code=400, detail=f"Geçersiz mode: {mode!r} (all/liked/disliked/starred/unrated)")
    board = _read_json(bp, _blank_board())
    frames = board.get("frames") or []
    if frame_id and not any(f["id"] == frame_id for f in frames):
        raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {frame_id}. Mevcut: {', '.join(f['id'] for f in frames)}")
    assets_by_id = {a["id"]: a for a in load_assets()}
    rows = _items_with_frames(board)

    per_frame: dict[str, dict] = {}
    for it, f in rows:
        key = f["id"] if f else "_none"
        d = per_frame.setdefault(key, {"id": key if f else None, "title": f["title"] if f else "çerçeve dışı",
                                       "approve": 0, "reject": 0, "star": 0, "none": 0})
        k = it.get("feedback") or "none"
        d[k if k in ("approve", "reject", "star") else "none"] += 1

    marks = () if mode == "unrated" else FEEDBACK_MODES[mode]
    picked = []
    for it, f in rows:
        if frame_id and (not f or f["id"] != frame_id):
            continue
        fb = it.get("feedback") or ""
        if mode == "unrated" and fb:
            continue
        if mode != "unrated" and mode != "all" and fb not in marks:
            continue
        a = assets_by_id.get(it.get("asset_id")) or {}
        picked.append({
            "item_id": it["id"], "asset_id": it.get("asset_id"), "title": a.get("title", ""),
            "frame_id": f["id"] if f else None, "frame_title": f["title"] if f else "çerçeve dışı",
            "note": it.get("note", ""), "feedback": fb or "none", "is_primary": bool(it.get("is_primary")),
            "kind": a.get("kind", "image"), "animated": bool(a.get("animated")),
        })
    pages = max(1, -(-len(picked) // per))
    start = (page - 1) * per
    return {
        "project": project_id, "mode": mode, "frame_id": frame_id or None,
        "totals": {**_feedback_counts(board.get("items") or []), "all": len(board.get("items") or [])},
        "frames": list(per_frame.values()),
        "total": len(picked), "page": page, "pages": pages, "per": per,
        "items": picked[start:start + per],
    }


@app.get("/api/projects/{project_id}/feedback/sheet")
def api_feedback_sheet(
    project_id: str,
    ids: str = Query(..., description="comma separated item ids"),
    cell: int = Query(default=240, ge=80, le=520),
    cols: int = Query(default=5, ge=1, le=10),
    title: str = Query(default=""),
):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}
    by_id = {it["id"]: (it, f) for it, f in _items_with_frames(board)}
    entries = []
    for iid in [x.strip() for x in ids.split(",") if x.strip()][:80]:
        pair = by_id.get(iid)
        if not pair or pair[0].get("asset_id") not in assets_by_id:
            continue
        it, f = pair
        entries.append({"asset": assets_by_id[it["asset_id"]], "item_id": iid, "feedback": it.get("feedback") or "",
                        "frame_title": f["title"] if f else "çerçeve dışı", "note": it.get("note", "")})
    if not entries:
        raise HTTPException(status_code=404, detail="Bu id'lerle eşleşen görsel öğesi yok.")
    png = render_item_sheet(entries, ASSETS_DIR, cell=cell, cols=cols, title=title)
    return Response(content=png, media_type="image/png")


# --- History & Undo/Redo ---

@app.get("/api/projects/{project_id}/history")
def api_get_history(project_id: str, limit: int = Query(default=40)):
    hist = _load_history(project_id)
    entries = hist.get("entries") or []
    idx = int(hist.get("index", len(entries) - 1))
    trimmed = [
        {
            "index": i,
            "id": e["id"],
            "ts": e["ts"],
            "actor": e.get("actor", "user"),
            "action": e.get("action", "update"),
            "summary": e.get("summary", ""),
            "is_current": i == idx,
        }
        for i, e in enumerate(entries)
    ]
    return {
        "index": idx,
        "total": len(entries),
        "can_undo": idx > 0,
        "can_redo": idx < len(entries) - 1,
        "entries": trimmed[-limit:],
    }


@app.post("/api/projects/{project_id}/undo")
def api_undo(project_id: str):
    return _apply_history_index(project_id, step=-1)


@app.post("/api/projects/{project_id}/redo")
def api_redo(project_id: str):
    return _apply_history_index(project_id, step=1)


@app.post("/api/projects/{project_id}/history/{target_index}/restore")
def api_restore_history_index(project_id: str, target_index: int):
    return _apply_history_index(project_id, target_index)


# --- Backups ---

@app.get("/api/projects/{project_id}/backups")
def api_list_backups(project_id: str):
    bdir = get_backups_dir(project_id)
    if not bdir.exists():
        return {"backups": []}
    out = []
    for fp in sorted(bdir.glob("*.json"), reverse=True):
        meta = _read_json(fp, {})
        out.append({
            "id": fp.stem,
            "label": meta.get("label") or fp.stem,
            "ts": meta.get("ts") or "",
            "actor": meta.get("actor") or "user",
            "item_count": len((meta.get("board") or {}).get("items") or []),
            "frame_count": len((meta.get("board") or {}).get("frames") or []),
        })
    return {"backups": out}


@app.post("/api/projects/{project_id}/backups")
def api_create_backup(project_id: str, req: CreateBackupRequest):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    bdir = get_backups_dir(project_id)
    bdir.mkdir(parents=True, exist_ok=True)
    board = _read_json(bp, _blank_board())
    # No duplicate files: if the board is unchanged since the newest backup, reuse it.
    existing = sorted(bdir.glob("*.json"))
    if existing:
        last = _read_json(existing[-1], {})
        if isinstance(last.get("board"), dict) and _board_snapshot(last["board"]) == _board_snapshot(board):
            return {"backup": {"id": existing[-1].stem, "label": last.get("label", ""), "ts": last.get("ts", ""),
                               "actor": last.get("actor", "user")}, "reused": True}
    ts_slug = datetime.now().strftime("%Y%m%d_%H%M%S")
    label_slug = _slugify(req.label) if req.label.strip() else "yedek"
    bid = f"{ts_slug}_{label_slug}"
    actor = _norm_actor(req.actor) if req.actor != "user" else "user"
    payload = {
        "id": bid,
        "label": req.label.strip() or f"Yedek ({datetime.now().strftime('%d.%m %H:%M')})",
        "ts": _now_iso(),
        "actor": actor,
        "board": board,
    }
    _atomic_write_json(bdir / f"{bid}.json", payload)
    # Agents may back up often; keep only their newest MAX_AGENT_BACKUPS. User backups are never pruned.
    if actor != "user":
        agent_files = [fp for fp in sorted(bdir.glob("*.json")) if (_read_json(fp, {}).get("actor") or "user") != "user"]
        for fp in agent_files[:-MAX_AGENT_BACKUPS]:
            fp.unlink(missing_ok=True)
    return {"backup": {"id": bid, "label": payload["label"], "ts": payload["ts"], "actor": actor}, "reused": False}


@app.post("/api/projects/{project_id}/backups/{backup_id}/restore")
def api_restore_backup(project_id: str, backup_id: str):
    safe_bid = re.sub(r"[^a-zA-Z0-9_-]", "", backup_id)
    fp = get_backups_dir(project_id) / f"{safe_bid}.json"
    if not fp.exists():
        raise HTTPException(status_code=404, detail="Yedek bulunamadı.")
    payload = _read_json(fp, {})
    board = payload.get("board")
    if not isinstance(board, dict):
        raise HTTPException(status_code=400, detail="Yedek dosyası geçersiz.")
    with DATA_LOCK:
        # Continue the live revision count (the backup carries an old one).
        board["rev"] = _board_rev(_read_json(get_board_path(project_id), {}))
        rev = _record_board_commit(
            project_id, board, actor="user", action="restore_backup",
            summary=f"Yedek geri yüklendi: {payload.get('label', safe_bid)}",
        )
    return {"ok": True, "rev": rev, "board": board}


# --- Export Endpoints ---

@app.get("/api/projects/{project_id}/export/png")
def api_export_png(
    project_id: str,
    frame_id: Optional[str] = Query(default=None),
    max_dim: int = Query(default=16000, ge=200, le=16000),
    bg: str = Query(default="transparent"),
    focus: Optional[str] = Query(default=None, description="Virgüllü id listesi veya 'sel' (seçim)"),
    region: Optional[str] = Query(default=None, description="x,y,w,h (dünya koordinatı)"),
    pad: Optional[float] = Query(default=None, ge=0, le=5000),
    labels: bool = Query(default=False),
):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}
    bg_color = (10, 11, 15, 255) if bg == "dark" else None
    rect = None
    if region:
        try:
            rx, ry, rw, rh = (float(v) for v in region.split(","))
        except ValueError:
            raise HTTPException(status_code=400, detail="region biçimi: x,y,w,h")
        rect = (rx, ry, rw, rh)
    elif focus:
        ids = [s.strip() for s in focus.split(",") if s.strip()]
        if ids == ["sel"]:
            ids = (SELECTIONS.get(project_id) or {}).get("ids") or []
            if not ids:
                raise HTTPException(
                    status_code=400,
                    detail="Uygulamada seçili bir şey yok. Kullanıcının son değişikliklerini görmek için 'changes -p <id> --view' komutunu kullan.",
                )
        idx = _entity_index(_board_snapshot(board))
        missing = [i for i in ids if i not in idx or idx[i][0] == "arrows"]
        if missing:
            raise HTTPException(status_code=404, detail=f"Bulunamadı: {', '.join(missing)}")
        objs = [idx[i][1] for i in ids]
        x0 = min(float(o["x"]) for o in objs)
        y0 = min(float(o["y"]) for o in objs)
        x1 = max(float(o["x"]) + float(o["w"]) for o in objs)
        y1 = max(float(o["y"]) + float(o["h"]) for o in objs)
        p = pad if pad is not None else max(60.0, 0.18 * max(x1 - x0, y1 - y0))
        top = 60.0 if any(idx[i][0] == "frames" for i in ids) else 0.0  # frame titles sit above y
        rect = (x0 - p, y0 - p - top, (x1 - x0) + 2 * p, (y1 - y0) + 2 * p + top)
    png_bytes = render_board_png(
        board, assets_by_id, ASSETS_DIR,
        frame_id=None if rect else frame_id, max_dim=max_dim, bg_color=bg_color,
        region=rect, labels=labels,
    )
    headers = {"Content-Disposition": f'attachment; filename="{project_id}_{frame_id or "tam_pano"}.png"'}
    if rect:
        headers["X-Region"] = ",".join(str(int(round(v))) for v in rect)
    return Response(content=png_bytes, media_type="image/png", headers=headers)


@app.post("/api/projects/{project_id}/export/folders")
def api_export_folders(project_id: str, req: ExportFoldersRequest = ExportFoldersRequest()):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    projects = load_projects()
    proj = next((p for p in projects if p["id"] == project_id), {"name": project_id})
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}
    dest_root = Path(req.target_dir.strip()) if req.target_dir.strip() else EXPORTS_DIR
    result = export_project_folders(proj["name"], board, assets_by_id, ASSETS_DIR, dest_root, project_description=proj.get("description", ""))
    return result


@app.get("/api/projects/{project_id}/export/zip")
def api_export_zip(project_id: str):
    """Exports the project as a portable .refboard.zip archive (images + README + refboard.json)."""
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    projects = load_projects()
    proj = next((p for p in projects if p["id"] == project_id), {"name": project_id, "description": ""})
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}
    zbytes = build_project_zip_bytes(proj["name"], proj.get("description", ""), board, assets_by_id, ASSETS_DIR)
    slug = _slugify(proj["name"])
    return Response(
        content=zbytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{slug}.refboard.zip"'},
    )


@app.post("/api/projects/{project_id}/export/brief")
def api_export_brief(project_id: str, req: ExportBriefRequest):
    """Exports a self-contained single-frame agent brief (frame.png, brief.md, palette, full-res images)."""
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    projects = load_projects()
    proj = next((p for p in projects if p["id"] == project_id), {"name": project_id})
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}
    out_dir = Path(req.out_dir.strip()) if req.out_dir.strip() else (EXPORTS_DIR / _slugify(proj["name"]) / f"brief_{_slugify(req.frame_id)}")
    try:
        return export_frame_brief(proj["name"], board, req.frame_id, assets_by_id, ASSETS_DIR, out_dir)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/projects/{project_id}/palette")
def api_project_palette(project_id: str, req: PaletteRequest = PaletteRequest()):
    """Extracts dominant hex palette for a frame (or whole board) and optionally places a swatch card."""
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}
    frames = board.get("frames") or []
    items = board.get("items") or []
    target_frame = None
    if req.frame_id:
        target_frame = next((f for f in frames if f["id"] == req.frame_id), None)
        if not target_frame:
            raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {req.frame_id}")
        items = [it for it in items if item_in_frame(it, target_frame)]
    used_assets = [assets_by_id[it["asset_id"]] for it in items if it.get("asset_id") in assets_by_id]
    if not used_assets:
        raise HTTPException(status_code=400, detail="Palet çıkarmak için görsel bulunamadı.")
    colors = extract_palette_from_assets(used_assets, ASSETS_DIR, count=max(2, min(10, req.count)))
    res: dict[str, Any] = {"colors": colors, "frame_id": req.frame_id}
    if req.place and colors:
        title = f"{target_frame['title']} — Palet" if target_frame else "Pano Renk Paleti"
        png = render_palette_strip_png(colors, title=title)
        info = save_image_bytes(png, ASSETS_DIR, THUMBS_DIR, ext_hint=".png")
        asset, _ = register_or_get_asset(info, title=title, collection="Palet", tags=["palet"])
        with DATA_LOCK:
            board = _read_json(bp, _blank_board())
            px = int(target_frame["x"]) if target_frame else 0
            py = int(target_frame["y"] + target_frame["h"] + 24) if target_frame else 0
            pw = min(720, max(420, int(target_frame["w"]))) if target_frame else 640
            ph = int(round(pw * (info["height"] / max(1, info["width"]))))
            item = {
                "id": f"itm_{uuid.uuid4().hex[:8]}",
                "asset_id": asset["id"],
                "x": px, "y": py, "w": pw, "h": ph,
                "z": max((int(x.get("z") or 0) for x in board.get("items") or []), default=0) + 1,
                "is_primary": False, "grayscale": False, "flip_x": False, "opacity": 1.0,
                "note": " ".join(c["hex"] for c in colors),
            }
            board.setdefault("items", []).append(item)
            actor = _norm_actor(req.actor)
            rev = _record_board_commit(project_id, board, actor=actor, action="palette", summary=f"Renk paleti eklendi ({len(colors)} renk)")
            res["placed_item"] = item
            res["asset_id"] = asset["id"]
            res["rev"] = rev
            res["assets_rev"] = ASSETS_REV
    return res


@app.get("/api/projects/{project_id}/export/bundle")
def api_export_bundle(project_id: str):
    """Returns a structured file manifest so browser's native showDirectoryPicker() can write the folder export directly."""
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")
    projects = load_projects()
    proj = next((p for p in projects if p["id"] == project_id), {"name": project_id})
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}

    root_folder = _slugify(proj["name"])
    frames = board.get("frames") or []
    items = board.get("items") or []
    files = []
    assigned: set[str] = set()
    summary = [f"# {proj['name']} — Referans Paketi\n"]

    for idx, f in enumerate(frames, start=1):
        folder_name = f"{idx:02d}_{_slugify(f.get('title', f'cerceve_{idx}'))}"
        f_items = [it for it in items if it["id"] not in assigned and item_in_frame(it, f)]
        f_items.sort(key=lambda it: (0 if it.get("is_primary") else 1, it.get("x", 0), it.get("y", 0)))
        md = [f"# {f.get('title', folder_name)}\n"]
        if f.get("subtitle"):
            md.append(f"> {f['subtitle']}\n")
        md.append("")
        for j, it in enumerate(f_items, start=1):
            assigned.add(it["id"])
            asset = assets_by_id.get(it.get("asset_id"))
            if not asset:
                continue
            ext = Path(asset["filename"]).suffix or ".jpg"
            prefix = "ANA" if it.get("is_primary") else "DESTEK"
            dst_name = f"{j:02d}_{prefix}_{asset['id'][:8]}{ext}"
            files.append({"path": f"{folder_name}/{dst_name}", "url": asset["url"]})
            note = (it.get("note") or "").strip()
            line = f"- **{dst_name}** ({'ANA REFERANS' if it.get('is_primary') else 'destek'})"
            if note:
                line += f" — {note}"
            md.append(line)
        files.append({"path": f"{folder_name}/README.md", "text": "\n".join(md) + "\n"})
        if f_items:
            files.append({
                "path": f"{folder_name}/frame_collage.png",
                "url": f"/api/projects/{project_id}/export/png?frame_id={f['id']}",
            })
        summary.append(f"- `{folder_name}/` — {len(f_items)} görsel")

    unassigned = [it for it in items if it["id"] not in assigned]
    if unassigned:
        for j, it in enumerate(unassigned, start=1):
            asset = assets_by_id.get(it.get("asset_id"))
            if not asset:
                continue
            ext = Path(asset["filename"]).suffix or ".jpg"
            dst_name = f"{j:02d}_{asset['id'][:8]}{ext}"
            files.append({"path": f"00_Genel_Serbest/{dst_name}", "url": asset["url"]})
        summary.append(f"- `00_Genel_Serbest/` — {len(unassigned)} görsel")

    files.append({"path": "README.md", "text": "\n".join(summary) + "\n"})
    files.append({"path": "tam_pano.png", "url": f"/api/projects/{project_id}/export/png"})
    # Include portable refboard.json manifest
    asset_rel_paths = {}
    for fobj in files:
        p = fobj["path"]
        if "/" in p and not p.endswith(("README.md", "frame_collage.png")) and fobj.get("url", "").startswith("/assets/"):
            for aid, a in assets_by_id.items():
                if a.get("url") == fobj["url"] and aid not in asset_rel_paths:
                    asset_rel_paths[aid] = p
                    break
    from exporter import _build_portable_manifest
    manifest = _build_portable_manifest(proj["name"], proj.get("description", ""), board, assets_by_id, asset_rel_paths)
    files.append({"path": "refboard.json", "text": json.dumps(manifest, ensure_ascii=False, indent=2)})
    return {"root_folder": root_folder, "files": files}


# --- Static Files ---

app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")
app.mount("/thumbs", StaticFiles(directory=str(THUMBS_DIR)), name="thumbs")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index():
    # Version the script/style URLs by file mtime so an updated app never runs a stale cached copy.
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "styles.css"):
        v = int((STATIC_DIR / name).stat().st_mtime)
        html = html.replace(f'"/static/{name}"', f'"/static/{name}?v={v}"')
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


if __name__ == "__main__":
    import atexit
    import sys
    import uvicorn

    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    port = int(os.environ.get("REFBOARD_PORT", "8765"))
    runtime_file = DATA_DIR / "runtime.json"

    def _cleanup_runtime():
        try:
            if runtime_file.exists():
                cur = json.loads(runtime_file.read_text(encoding="utf-8"))
                if cur.get("pid") == os.getpid():
                    runtime_file.unlink(missing_ok=True)
        except Exception:
            pass

    healthcheck = bool(os.environ.get("REFBOARD_HEALTHCHECK"))  # launcher trying a new version
    if healthcheck:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
        raise SystemExit(0)
    _atomic_write_json(runtime_file, {
        "app": "refboard",
        "port": port,
        "url": f"http://127.0.0.1:{port}",
        "pid": os.getpid(),
    })
    atexit.register(_cleanup_runtime)
    UPDATER.start_background()
    print(f"\n  RefBoard Studio calisiyor: http://127.0.0.1:{port}\n")
    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    finally:
        _cleanup_runtime()
