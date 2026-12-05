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

import json
import os
import random
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from exporter import export_project_folders, item_in_frame, render_board_png, render_contact_sheet
from pinterest_importer import (
    classify_url,
    create_session,
    download_and_save_image,
    fetch_board_pins,
    fetch_board_sections,
    fetch_single_pin,
    save_image_bytes,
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


def _default_kirke_board() -> dict:
    return {
        "version": 1,
        "viewport": {"x": 120, "y": 80, "zoom": 0.28},
        "grayscale_all": False,
        "frames": [
            {
                "id": "frame_01_oda",
                "title": "01 · Kirke'nin Odası",
                "subtitle": "Üst kat, Z 106 · 5×4m, tavan 4m · Batıya bakan pencere, kline yatak, sandık, kandil, fare deliği",
                "x": 0, "y": 0, "w": 960, "h": 680,
                "color": "#d97757"
            },
            {
                "id": "frame_02_galeri",
                "title": "02 · Aile Galerisi & Merdiven",
                "subtitle": "Üst kat, Z 106→100 · 36×3m · Sütunlu galeri, kardeşlerin kapıları, avluya inen merdiven",
                "x": 1080, "y": 0, "w": 960, "h": 680,
                "color": "#e09f3e"
            },
            {
                "id": "frame_06_safak",
                "title": "06 · Şafak Kapısı & Ahırlar",
                "subtitle": "Terasın üstü, Z 115 · 8m altın kapı · Güneş arabası ve atlar (Gün 8)",
                "x": 3240, "y": 0, "w": 960, "h": 680,
                "color": "#f0b93a"
            },
            {
                "id": "frame_11_isik",
                "title": "11 · Genel Işık, Renk & Atmosfer",
                "subtitle": "Sabah beyaz / akşam turuncu · Bulut denizi · Beyaz mermer, altın, bronz",
                "x": 0, "y": 820, "w": 960, "h": 680,
                "color": "#9b87f5"
            },
            {
                "id": "frame_03_avlu",
                "title": "03 · Avlu",
                "subtitle": "Zemin, Z 100 · 20×16m, üstü açık · Perse'nin çeşmesi, sunak, saksılarda defne",
                "x": 1080, "y": 820, "w": 960, "h": 680,
                "color": "#4ea8de"
            },
            {
                "id": "frame_04_salon",
                "title": "04 · Büyük Salon",
                "subtitle": "Zemin, Z 100 · 36×18m, tavan 14m · Gümüş kapılar, Helios'un tahtı, Prometheus sütunu",
                "x": 2160, "y": 820, "w": 960, "h": 680,
                "color": "#f4a261"
            },
            {
                "id": "frame_05_teras",
                "title": "05 · Doğu Terası",
                "subtitle": "Zemin, Z 100 · 40×12m · Sütunlu revak, nar, incir, asma çardağı, heliotrop saksıları",
                "x": 3240, "y": 820, "w": 960, "h": 680,
                "color": "#e76f51"
            },
            {
                "id": "frame_10_havuz",
                "title": "10 · Perilerin Havuzu",
                "subtitle": "Z 1 · 10×6m · Kayaların arasında yarı kapalı havuz, yosun, eğreltiotu (Gün 7 · Skylla)",
                "x": 0, "y": 1640, "w": 960, "h": 680,
                "color": "#2ec4b6"
            },
            {
                "id": "frame_09_kiyi",
                "title": "09 · Glaukos'un Kıyısı",
                "subtitle": "Z 0–2 · 60m çakıllı kumsal · Tekne, ağlar, ateş, arkada çamlar",
                "x": 1080, "y": 1640, "w": 960, "h": 680,
                "color": "#38bdf8"
            },
            {
                "id": "frame_08_tepe",
                "title": "08 · Çiçek Tepesi",
                "subtitle": "Z 30 · 30×20m · Kuru çimen, sarı çiçekler, tek yaşlı zeytin, kıyıya düşüş yamacı",
                "x": 2160, "y": 1640, "w": 960, "h": 680,
                "color": "#a3be8c"
            },
            {
                "id": "frame_07_patika",
                "title": "07 · Patika & Sis Kuşağı",
                "subtitle": "Z 100→30 · ~180m zikzak · Maki çalıları, ardıç, kekik, Z 60–80 sis & sınır taşları",
                "x": 3240, "y": 1640, "w": 960, "h": 680,
                "color": "#8892b0"
            },
            {
                "id": "frame_99_sonra",
                "title": "99 · Sonra / Elenenler",
                "subtitle": "Şimdilik uymayan ama ileride (Aiaia / Girit / diğer projeler) kullanılabilecek görseller",
                "x": 0, "y": 2460, "w": 2040, "h": 640,
                "color": "#64748b"
            },
        ],
        "items": [],
        "notes": [
            {
                "id": "note_kirke_kural",
                "x": 2160, "y": 120, "w": 420, "h": 220,
                "color": "#fef08a",
                "text": "KİRKE BÖLÜM 1 KURALLARI:\n• Sol eski, sağ yeni (Batı → Doğu)\n• Çim yok: taş, toprak ve çakıl\n• Her mekânda: 1 ANA REF + 2-3 destek\n• Her görselin altına 'bundan ne alıyorum' notu yaz!"
            }
        ],
        "arrows": [
            {"id": "arr_1", "from": "frame_01_oda", "to": "frame_02_galeri", "label": "sağa"},
            {"id": "arr_2", "from": "frame_02_galeri", "to": "frame_03_avlu", "label": "merdiven"},
            {"id": "arr_3", "from": "frame_03_avlu", "to": "frame_04_salon", "label": "gümüş kapı"},
            {"id": "arr_4", "from": "frame_04_salon", "to": "frame_05_teras", "label": "doğu kapısı"},
            {"id": "arr_5", "from": "frame_05_teras", "to": "frame_06_safak", "label": "Gün 8 · ahırlar"},
            {"id": "arr_6", "from": "frame_05_teras", "to": "frame_07_patika", "label": "çalıların arkası"},
            {"id": "arr_7", "from": "frame_07_patika", "to": "frame_08_tepe", "label": "tepe kolu"},
            {"id": "arr_8", "from": "frame_08_tepe", "to": "frame_09_kiyi", "label": "düşüş · Gün 3"},
            {"id": "arr_9", "from": "frame_09_kiyi", "to": "frame_10_havuz", "label": "sola · Gün 7"},
        ],
    }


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
            kirke_proj = {
                "id": "kirke",
                "name": "Kirke — Bölüm 1 (Helios'un Sarayı)",
                "description": "Helios'un sarayı, patika, çiçek tepesi, Glaukos'un kıyısı ve perilerin havuzu referans panosu",
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
            _atomic_write_json(PROJECTS_INDEX_FILE, {"projects": [kirke_proj]})
            kirke_board_path = PROJECTS_DIR / "kirke" / "board.json"
            if not kirke_board_path.exists():
                _atomic_write_json(kirke_board_path, _default_kirke_board())


def load_assets() -> list[dict]:
    with DATA_LOCK:
        return _read_json(ASSETS_INDEX_FILE, {"assets": []}).get("assets", [])


def save_assets(assets: list[dict]) -> None:
    with DATA_LOCK:
        _atomic_write_json(ASSETS_INDEX_FILE, {"assets": assets})


def register_or_get_asset(
    file_info: dict,
    title: str = "",
    description: str = "",
    source_url: str = "",
    pin_id: str = "",
    board_source: str = "",
    tags: Optional[list[str]] = None,
) -> tuple[dict, bool]:
    with DATA_LOCK:
        assets = load_assets()
        for existing in assets:
            if pin_id and existing.get("pin_id") == pin_id:
                merged_tags = list(existing.get("tags") or [])
                for t in tags or []:
                    if t and t not in merged_tags:
                        merged_tags.append(t)
                if merged_tags != existing.get("tags"):
                    existing["tags"] = merged_tags
                    save_assets(assets)
                return existing, False
            if existing.get("sha256") == file_info["sha256"]:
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
            "tags": [t for t in (tags or []) if t],
            "created_at": _now_iso(),
        }
        assets.insert(0, asset)
        save_assets(assets)
        return asset, True


def load_projects() -> list[dict]:
    with DATA_LOCK:
        return _read_json(PROJECTS_INDEX_FILE, {"projects": []}).get("projects", [])


def save_projects(projects: list[dict]) -> None:
    with DATA_LOCK:
        _atomic_write_json(PROJECTS_INDEX_FILE, {"projects": projects})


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
        return {
            "board": board,
            "rev": board["rev"],
            "history_index": new_index,
            "history_total": len(entries),
            "entry": entries[new_index],
        }


# --- AGENT ACTION ENGINE (Shared geometry logic with UI) ---

_item_inside_frame = item_in_frame

# Single strict action format. Every op is {"type": <name>, ...fields}. Unknown types,
# unknown fields or missing required fields are rejected (whole batch, nothing saved),
# and the error lists the allowed fields so the caller can fix it in one try.
_OP_FIELDS: dict[str, set[str]] = {
    "place_asset": {"asset_id", "frame_id", "x", "y", "w", "h", "z", "id", "is_primary",
                    "grayscale", "flip_x", "opacity", "note", "auto_pack"},
    "move_items": {"item_ids", "frame_id", "x", "y", "dx", "dy", "auto_pack"},
    "update_item": {"item_id", "x", "y", "w", "h", "z", "is_primary", "grayscale", "flip_x",
                    "opacity", "note"},
    "delete_items": {"item_ids"},
    "pack_frame": {"frame_id", "gap", "fit"},
    "create_frame": {"id", "title", "subtitle", "x", "y", "w", "h", "color", "bg_opacity"},
    "update_frame": {"frame_id", "title", "subtitle", "x", "y", "w", "h", "color", "bg_opacity"},
    "delete_frame": {"frame_id"},
    "set_grayscale_all": {"enabled"},
    "create_note": {"id", "x", "y", "w", "h", "color", "text"},
    "update_note": {"note_id", "x", "y", "w", "h", "color", "text"},
    "delete_note": {"note_id"},
    "create_arrow": {"id", "from", "to", "label"},
    "delete_arrow": {"arrow_id"},
}
_OP_REQUIRED: dict[str, tuple[str, ...]] = {
    "place_asset": ("asset_id",),
    "move_items": ("item_ids",),
    "update_item": ("item_id",),
    "delete_items": ("item_ids",),
    "pack_frame": ("frame_id",),
    "create_frame": ("title",),
    "update_frame": ("frame_id",),
    "delete_frame": ("frame_id",),
    "set_grayscale_all": ("enabled",),
    "create_note": ("text",),
    "update_note": ("note_id",),
    "delete_note": ("note_id",),
    "create_arrow": ("from", "to"),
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
        for b in frames[i + 1:]:
            if _overlap_area(frame_box(a), frame_box(b)) > 0:
                out.append(f"çerçeve çakışması: {a['id']} ↔ {b['id']}")

    for n in notes:
        nr = _rect(n)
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
        fixed = gap * (len(rows) - 1) + sum(30 for r in rows if any(cap[j] for j in r))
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
        y += rh + gap + (30 if any(cap[j] for j in r) else 0)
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
            y += row_max_h + gap + (30 if row_has_cap else 0)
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

    total_h = (y + row_max_h + (30 if row_has_cap else 0)) - float(f["y"])
    if total_h + 36 > float(f["h"]):
        f["h"] = int(round(total_h + 42))
    if used_max_w + pad_x * 2 > float(f["w"]):
        f["w"] = int(round(used_max_w + pad_x * 2))
    return len(inside)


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
        return {"updated": iid}

    if kind == "delete_items":
        ids = set(op.get("item_ids") or [])
        need_ids(ids, items, "Görsel öğesi")
        before = len(items)
        board["items"] = [x for x in items if x["id"] not in ids]
        return {"deleted": before - len(board["items"])}

    if kind == "pack_frame":
        gap = int(op.get("gap", 20))
        if op.get("fit"):
            return {"packed": _fit_frame_in_board(board, op.get("frame_id", ""), gap)}
        return {"packed": _pack_frame_in_board(board, op.get("frame_id", ""), gap)}

    if kind == "create_frame":
        _ensure_new_id(board, op.get("id"), index)
        fx, fy = op.get("x"), op.get("y")
        if fx is None and fy is None and frames:
            # No position given: put it right of the existing frames (140px gap) instead
            # of stacking it on top of whatever sits at (0,0).
            fx = max(int(fr["x"]) + int(fr["w"]) for fr in frames) + 140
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
        return {"created_frame": f["id"]}

    if kind == "update_frame":
        fid = op.get("frame_id")
        f = next((x for x in frames if x["id"] == fid), None)
        if not f:
            raise HTTPException(status_code=404, detail=f"Çerçeve bulunamadı: {fid}")
        for key in ("title", "subtitle", "color"):
            if op.get(key) is not None:
                f[key] = str(op[key])
        for key in ("x", "y", "w", "h"):
            if op.get(key) is not None:
                f[key] = int(op[key])
        if op.get("bg_opacity") is not None:
            f["bg_opacity"] = max(0.0, min(1.0, float(op["bg_opacity"])))
        return {"updated_frame": fid}

    if kind == "set_grayscale_all":
        board["grayscale_all"] = bool(op.get("enabled", False))
        return {"grayscale_all": board["grayscale_all"]}

    if kind == "delete_frame":
        fid = op.get("frame_id")
        need_ids({fid}, frames, "Çerçeve")
        board["frames"] = [x for x in frames if x["id"] != fid]
        board["arrows"] = [a for a in arrows if a.get("from") != fid and a.get("to") != fid]
        return {"deleted_frame": fid}

    if kind == "create_note":
        _ensure_new_id(board, op.get("id"), index)
        n = {
            "id": op.get("id") or f"note_{uuid.uuid4().hex[:6]}",
            "x": int(op.get("x") or 0),
            "y": int(op.get("y") or 0),
            "w": int(op.get("w") or 280),
            "h": int(op.get("h") or 170),
            "color": str(op.get("color") or "#fef08a"),
            "text": str(op.get("text") or ""),
        }
        notes.append(n)
        return {"created_note": n["id"]}

    if kind == "update_note":
        nid = op.get("note_id")
        n = next((x for x in notes if x["id"] == nid), None)
        if not n:
            raise HTTPException(status_code=404, detail=f"Not bulunamadı: {nid}")
        for key in ("text", "color"):
            if op.get(key) is not None:
                n[key] = str(op[key])
        for key in ("x", "y", "w", "h"):
            if op.get(key) is not None:
                n[key] = int(op[key])
        return {"updated_note": nid}

    if kind == "delete_note":
        nid = op.get("note_id")
        need_ids({nid}, notes, "Not")
        board["notes"] = [x for x in notes if x["id"] != nid]
        return {"deleted_note": nid}

    if kind == "create_arrow":
        _ensure_new_id(board, op.get("id"), index)
        arr = {
            "id": op.get("id") or f"arr_{uuid.uuid4().hex[:6]}",
            "from": str(op.get("from") or ""),
            "to": str(op.get("to") or ""),
            "label": str(op.get("label") or ""),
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

    if kind == "delete_arrow":
        aid = op.get("arrow_id")
        need_ids({aid}, arrows, "Ok")
        board["arrows"] = [x for x in arrows if x["id"] != aid]
        return {"deleted_arrow": aid}

    raise HTTPException(status_code=400, detail=f"Bilinmeyen eylem türü: {kind}")


# --- FastAPI App ---

init_storage()

app = FastAPI(title="RefBoard Studio", version="2.1.0")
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
AGENT_NAMES = {"claude": "Claude Code", "gemini": "Gemini CLI", "antigravity": "Antigravity", "codex": "Codex",
               "kiro": "Kiro", "cursor": "Cursor", "windsurf": "Windsurf", "agent": "Ajan"}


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
    if actor in AGENT_NAMES:
        return AGENT_NAMES[actor]
    return _load_registry().get(actor, {}).get("name") or actor


def _load_agents() -> None:
    data = _read_json(_agents_file(), {})
    if isinstance(data, dict):
        AGENTS.update({k: v for k, v in data.items() if isinstance(v, dict)})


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
    actor = (actor or "agent")[:40]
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
    "look?\"); backups, undo, export. Drives refboard_cli.py. Not for general image editing."
)


_load_agents()

@app.middleware("http")
async def _track_cli(request, call_next):
    client = request.headers.get("x-refboard-client", "")
    if client.startswith("cli"):
        m = re.match(r"/api/projects/([^/]+)(/[^?]*)?", request.url.path)
        actor = client.partition(":")[2] or "agent"
        if m:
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
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        # The WebView2 profile otherwise mixes a cached app.js with a newer index.html
        # after an update, which breaks startup (splash never goes away).
        response.headers["Cache-Control"] = "no-cache"
    return response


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
        actor: {"root": d.parent if actor != "gemini" else d.parent.parent, "label": AGENT_NAMES[actor],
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


def _guide_text() -> str:
    """AGENT_GUIDE.md with the real paths of this copy (they change with every update)."""
    text = (BASE_DIR / "AGENT_GUIDE.md").read_text(encoding="utf-8")
    return text.replace("{{PY}}", _python_exe()).replace("{{CLI}}", str(BASE_DIR / "refboard_cli.py"))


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


def _skill_text() -> str:
    return f"---\nname: {SKILL_NAME}\ndescription: {SKILL_DESCRIPTION}\n---\n\n{_guide_text()}"


SKILL_SYNC_LOCK = threading.Lock()


def _sync_skills() -> dict[str, dict]:
    """Install/refresh the RefBoard skill for every agent found on this computer, so they
    recognise "RefBoard …" requests on their own. Agents that aren't installed are skipped."""
    # The panel asks for status twice at once; two simultaneous writes of the same file fail on Windows.
    with SKILL_SYNC_LOCK:
        return _sync_skills_locked()


def _sync_skills_locked() -> dict[str, dict]:
    want = _skill_text()
    out = {}
    for name, t in _skill_targets().items():
        path = t["path"]
        if not t["root"].exists():
            out[name] = {"state": "absent", "path": str(path), "label": t["label"]}
            continue
        try:
            if not path.exists() or path.read_text(encoding="utf-8") != want:
                path.parent.mkdir(parents=True, exist_ok=True)
                for attempt in range(20):  # another program (the agent) may be reading it
                    try:
                        path.write_text(want, encoding="utf-8")
                        break
                    except PermissionError:
                        if attempt == 19:
                            raise
                        time.sleep(0.05)
            out[name] = {"state": "ok", "path": str(path), "label": t["label"]}
        except Exception as e:
            out[name] = {"state": "error", "path": str(path), "label": t["label"], "error": str(e)}
    return out


_write_guide_file()
try:
    if _owns_skills():
        _sync_skills()
except Exception:
    pass


@app.get("/api/agent/status")
def api_agent_status(request: Request):
    # also picks up guide edits and agents installed since startup
    skills = _sync_skills() if _owns_skills() else {}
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


class CreateBackupRequest(BaseModel):
    label: str = ""
    actor: str = "user"


class ExportFoldersRequest(BaseModel):
    target_dir: str = ""


class PickFolderRequest(BaseModel):
    initial_dir: str = ""


@app.get("/api/update/status")
def api_update_status():
    return UPDATER.status()


@app.post("/api/update/check")
def api_update_check():
    # runs in FastAPI's thread pool; a download can take a while, so don't block the request on it
    threading.Thread(target=UPDATER.check, daemon=True).start()
    time.sleep(0.3)
    return UPDATER.status()


@app.get("/api/health")
def api_health():
    return {
        "ok": True,
        "app": "refboard",
        "version": UPDATER.current().get("version", "?"),
        "pid": os.getpid(),
        "default_export_dir": str(EXPORTS_DIR),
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
):
    assets = load_assets()
    ql = q.strip().lower()
    if ql:
        assets = [
            a for a in assets
            if ql in (a.get("title") or "").lower()
            or ql in (a.get("description") or "").lower()
            or ql in (a.get("board_source") or "").lower()
            or any(ql in t.lower() for t in (a.get("tags") or []))
        ]
    if tag:
        tl = tag.strip().lower()
        assets = [a for a in assets if any(tl == t.lower() for t in (a.get("tags") or []))]
    if board:
        bl = board.strip().lower()
        assets = [a for a in assets if (a.get("board_source") or "").lower() == bl]

    all_assets = load_assets()
    all_boards = sorted({a["board_source"] for a in all_assets if a.get("board_source")})
    all_tags = sorted({t for a in all_assets for t in (a.get("tags") or []) if t})
    return {
        "assets": assets,
        "total": len(all_assets),
        "boards": all_boards,
        "tags": all_tags,
    }


@app.post("/api/assets/upload")
def api_upload_assets(
    files: list[UploadFile] = File(...),
    tags: str = Form(default=""),
):
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    results = []
    errors = []
    for f in files:
        try:
            raw = f.file.read()
            if not raw:
                continue
            ext_hint = Path(f.filename or "image.png").suffix or ".png"
            info = save_image_bytes(raw, ASSETS_DIR, THUMBS_DIR, ext_hint=ext_hint)
            title = Path(f.filename or "Görsel").stem
            asset, is_new = register_or_get_asset(
                info,
                title=title,
                tags=tag_list + ["yerel"],
            )
            results.append({"asset": asset, "is_new": is_new})
        except Exception as e:
            errors.append({"filename": f.filename, "error": str(e)})

    if not results and errors:
        raise HTTPException(status_code=400, detail=f"Görsel yüklenemedi: {errors[0]['error']}")
    return {"uploaded": results, "errors": errors}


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
            return {"kind": "pin", "asset": asset, "is_new": is_new}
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
            return {"kind": "image", "asset": asset, "is_new": is_new}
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
                return {"asset": a}
    raise HTTPException(status_code=404, detail="Görsel bulunamadı.")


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
                for p in (ASSETS_DIR / target["filename"], THUMBS_DIR / target["thumb_filename"]):
                    try:
                        if p.exists():
                            p.unlink()
                    except Exception:
                        pass
    return {"deleted": asset_id}


# --- Project, Board, History, Backup & Agent Action Endpoints ---

@app.get("/api/projects")
def api_list_projects():
    projects = load_projects()
    enriched = []
    for p in projects:
        bp = get_board_path(p["id"])
        b = _read_json(bp, {})
        enriched.append({
            **p,
            "item_count": len(b.get("items") or []),
            "frame_count": len(b.get("frames") or []),
        })
    last = _read_json(UI_STATE_FILE, {}).get("last_project_id")
    return {"projects": enriched, "last_project_id": last}


@app.get("/api/assets/sheet")
def api_asset_sheet(ids: str = Query(...), cell: int = Query(default=200, ge=80, le=400)):
    """Contact sheet PNG of the given asset ids (comma separated), each labelled with its id."""
    want = [s.strip() for s in ids.split(",") if s.strip()][:60]
    by_id = {a["id"]: a for a in load_assets()}
    missing = [i for i in want if i not in by_id]
    if missing:
        raise HTTPException(status_code=404, detail=f"Bulunamadı: {', '.join(missing)}")
    png = render_contact_sheet([by_id[i] for i in want], ASSETS_DIR, cell=cell)
    return Response(content=png, media_type="image/png")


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


@app.get("/api/projects/{project_id}/changes")
def api_changes(
    project_id: str,
    actor: str = Query(default="agent"),
    steps: Optional[int] = Query(default=None, ge=1, le=80),
):
    """What changed since `actor`'s last history step (default), or over the last N steps."""
    hist = _load_history(project_id)
    entries = hist.get("entries") or []
    if not entries:
        return {"since": None, "steps": [], "changes": [], "changed_ids": [], "selection": _selection_info(project_id)}
    idx = int(hist.get("index", len(entries) - 1))
    if steps:
        base, since = max(0, idx - steps), f"son {steps} adım"
    else:
        mine = [i for i in range(idx + 1) if entries[i].get("actor") == actor]
        if mine:
            base, since = mine[-1], f"'{actor}' son işleminden (#{mine[-1]}) beri"
        else:
            base, since = max(0, idx - 1), "son adım"
    assets_by_id = {x["id"]: x for x in load_assets()}
    cur_snap = _load_snapshot(project_id, entries[idx])
    lines, changed = _diff_snapshots(_load_snapshot(project_id, entries[base]), cur_snap, assets_by_id)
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
        if tpl == "kirke":
            board = _default_kirke_board()
        elif tpl == "empty":
            board = _empty_board()
        else:
            board = _blank_board()
        _record_board_commit(slug, board, actor="user", action="create_project", summary=f"Proje oluşturuldu: {name}")
        return {"project": proj, "board": board}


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
                return {"project": p}
    raise HTTPException(status_code=404, detail="Proje bulunamadı.")


@app.delete("/api/projects/{project_id}")
def api_delete_project(project_id: str):
    with DATA_LOCK:
        projects = load_projects()
        if len(projects) <= 1:
            raise HTTPException(status_code=400, detail="En az bir proje kalmalıdır.")
        new_projs = [p for p in projects if p["id"] != project_id]
        if len(new_projs) == len(projects):
            raise HTTPException(status_code=404, detail="Proje bulunamadı.")
        save_projects(new_projs)
        pdir = _safe_project_dir(project_id)
        if pdir.exists():
            shutil.rmtree(pdir, ignore_errors=True)
    return {"deleted": project_id}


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
    return {"rev": _board_rev(_read_json(bp, {})), "agent": _agent_now(project_id)}


def _agent_now(project_id: str) -> Optional[dict]:
    """What an agent is doing right now (last CLI request < 25 s ago), for the in-app banner."""
    a = dict(AGENT_ACTIVITY)
    if not a or time.time() - a.get("t", 0) > 25:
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
    last = LAST_AGENT_ACTION if LAST_AGENT_ACTION.get("project_id") == project_id else {}
    return {"actor": a.get("actor", "agent"), "name": _agent_name(a.get("actor", "agent")), "doing": doing, "age": round(time.time() - a["t"], 1),
            "last_summary": last.get("summary", "")}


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
    warnings: list[str] = []
    with DATA_LOCK:
        board = _read_json(bp, _blank_board())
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
        summary = req.summary.strip() or f"{req.actor}: {len(raw_ops)} işlem"
        rev = _record_board_commit(project_id, board, actor=req.actor, action="agent_actions", summary=summary)
        LAST_AGENT_ACTION.update({"ts": _now_iso(), "project_id": project_id, "actor": req.actor, "summary": summary})
        _touch_agent(req.actor, last_change={"ts": _now_iso(), "project_id": project_id, "summary": summary})
    return {"ok": True, "results": results, "warnings": warnings, "rev": rev, "board": board}


@app.get("/api/projects/{project_id}/lint")
def api_lint(project_id: str):
    bp = get_board_path(project_id)
    if not bp.exists():
        raise HTTPException(status_code=404, detail="Proje panosu bulunamadı.")
    board = _read_json(bp, _blank_board())
    assets_by_id = {a["id"]: a for a in load_assets()}
    return {"warnings": lint_board(board, assets_by_id)}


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
    payload = {
        "id": bid,
        "label": req.label.strip() or f"Yedek ({datetime.now().strftime('%d.%m %H:%M')})",
        "ts": _now_iso(),
        "actor": req.actor,
        "board": board,
    }
    _atomic_write_json(bdir / f"{bid}.json", payload)
    # Agents may back up often; keep only their newest MAX_AGENT_BACKUPS. User backups are never pruned.
    if req.actor != "user":
        agent_files = [fp for fp in sorted(bdir.glob("*.json")) if (_read_json(fp, {}).get("actor") or "user") != "user"]
        for fp in agent_files[:-MAX_AGENT_BACKUPS]:
            fp.unlink(missing_ok=True)
    return {"backup": {"id": bid, "label": payload["label"], "ts": payload["ts"], "actor": req.actor}, "reused": False}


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
                raise HTTPException(status_code=400, detail="Uygulamada seçili bir şey yok.")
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
    result = export_project_folders(proj["name"], board, assets_by_id, ASSETS_DIR, dest_root)
    return result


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
    if not INSTALL_ROOT and port == 8765:
        # Lets Setup offer to bring this copy's boards and images into a new installation.
        try:
            legacy = Path(os.environ.get("LOCALAPPDATA", "")) / "RefBoard" / "legacy.json"
            legacy.parent.mkdir(parents=True, exist_ok=True)
            legacy.write_text(json.dumps({"data_dir": str(DATA_DIR)}), encoding="utf-8")
        except Exception:
            pass
    print(f"\n  RefBoard Studio calisiyor: http://127.0.0.1:{port}\n")
    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    finally:
        _cleanup_runtime()
