"""
Pinterest & Universal Image Importer for RefBoard.
Supports:
  - Public Pinterest Boards (with full BoardFeedResource pagination + BoardSections)
  - Single Pinterest Pins (www/tr/de/etc. pinterest.com/pin/<id> and pin.it short URLs)
  - Direct image URLs (.jpg, .jpeg, .png, .webp, .gif)
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

from PIL import Image


class _LazyRequests:
    """`requests` takes ~0.3 s to import and is only needed for the first download; the app opens without it."""

    def __getattr__(self, name: str):
        import requests as module
        globals()["requests"] = module
        return getattr(module, name)


requests = _LazyRequests()

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
TOOL_USER_AGENT = "RefBoard/2.1 (local reference board tool)"


def create_session() -> requests.Session:
    sess = requests.Session()
    sess.headers.update({
        "User-Agent": USER_AGENT,
        "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    })
    return sess


def classify_url(url: str) -> tuple[str, str]:
    """
    Returns (kind, normalized_url) where kind is one of:
      'pin', 'board', 'image', 'unknown'
    """
    url = url.strip()
    if not url:
        return ("unknown", url)

    # Resolve pin.it short links first
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()
    if host in ("pin.it", "www.pin.it"):
        try:
            sess = create_session()
            r = sess.head(url, allow_redirects=True, timeout=12)
            url = r.url
            parsed = urlparse(url)
            host = (parsed.netloc or "").lower()
        except Exception:
            try:
                sess = create_session()
                r = sess.get(url, allow_redirects=True, timeout=12, stream=True)
                url = r.url
                r.close()
                parsed = urlparse(url)
                host = (parsed.netloc or "").lower()
            except Exception:
                pass

    path = parsed.path or ""
    if "pinimg.com" in host or re.search(r"\.(jpg|jpeg|png|webp|gif|bmp)(\?|$)", path, re.I):
        return ("image", url)

    if "pinterest." in host:
        # Normalize subdomain to www.pinterest.com for clean API calls
        norm = f"https://www.pinterest.com{path}"
        if not norm.endswith("/"):
            norm += "/"
        if re.search(r"/pin/\d+/?", path):
            return ("pin", norm)
        # Board URL pattern: /<username>/<board-slug>/ (optionally /<section>/)
        parts = [p for p in path.strip("/").split("/") if p]
        if len(parts) >= 2 and parts[0] not in ("pin", "search", "ideas", "today", "business"):
            return ("board", norm)

    return ("unknown", url)


def extract_pin_id(url: str) -> Optional[str]:
    m = re.search(r"/pin/(\d+)", url)
    return m.group(1) if m else None


def _pick_best_image_url(pin_obj: dict) -> tuple[Optional[str], int, int]:
    images = pin_obj.get("images") or {}
    for key in ("orig", "1200x", "736x", "564x", "474x", "236x"):
        spec = images.get(key)
        if isinstance(spec, dict) and spec.get("url"):
            return spec["url"], int(spec.get("width") or 0), int(spec.get("height") or 0)
    # Fallback keys used in some Relay responses
    for key in ("imageSpec_orig", "imageSpec_736x"):
        spec = pin_obj.get(key)
        if isinstance(spec, dict) and spec.get("url"):
            return spec["url"], int(spec.get("width") or 0), int(spec.get("height") or 0)
    return None, 0, 0


def _image_sig_from_url(img_url: str) -> str:
    m = re.search(r"/([0-9a-f]{32})\.(?:jpg|jpeg|png|webp|gif)", img_url or "", re.I)
    return m.group(1).lower() if m else ""


def _resolve_source_url(
    pin_obj: dict,
    pin_id: str,
    board_url: str,
    img_url: str,
    numeric_pin_id: str = "",
    allow_fallback: bool = True,
) -> str:
    """Returns a working canonical URL, never emitting broken encrypted /pin/e1_.../ links."""
    if numeric_pin_id and numeric_pin_id.isdigit():
        return f"https://www.pinterest.com/pin/{numeric_pin_id}/"
    if pin_id and pin_id.isdigit():
        return f"https://www.pinterest.com/pin/{pin_id}/"
    seo_url = (pin_obj.get("seo_url") or "").strip()
    m = re.search(r"/pin/(\d+)", seo_url)
    if m:
        return f"https://www.pinterest.com/pin/{m.group(1)}/"
    if not allow_fallback:
        return ""
    link = (pin_obj.get("link") or "").strip()
    if link.startswith(("http://", "https://")):
        return link
    burl = (board_url or (pin_obj.get("board") or {}).get("url") or "").strip()
    if burl and not burl.startswith("/pin/e1_") and "/_quick_saves" not in burl and "/_quick_creates" not in burl:
        if burl.startswith("/"):
            return f"https://www.pinterest.com{burl}"
        if burl.startswith(("http://", "https://")):
            return burl
    return img_url


def _fetch_pidget_numeric_map(sess: requests.Session, board_url: str) -> dict[str, str]:
    """Best-effort lookup via Pinterest's public pidgets API for real numeric pin IDs."""
    parts = [p for p in (board_url or "").strip("/").split("/") if p]
    if len(parts) < 2:
        return {}
    out: dict[str, str] = {}
    try:
        r = sess.get(
            f"https://api.pinterest.com/v3/pidgets/boards/{parts[0]}/{parts[1]}/pins/",
            timeout=8,
        )
        if r.status_code != 200:
            return {}
        for p in ((r.json().get("data") or {}).get("pins") or []):
            pid = str(p.get("id") or "").strip()
            if not pid.isdigit():
                continue
            for spec in (p.get("images") or {}).values():
                if isinstance(spec, dict) and spec.get("url"):
                    sig = _image_sig_from_url(spec["url"])
                    if sig:
                        out[sig] = pid
                        break
    except Exception:
        pass
    return out


def _pin_to_record(
    pin_obj: dict,
    board_name: str = "",
    section_name: str = "",
    board_url: str = "",
    numeric_id_map: Optional[dict[str, str]] = None,
    force_pin_id: str = "",
    allow_source_fallback: bool = True,
) -> Optional[dict]:
    if not isinstance(pin_obj, dict):
        return None
    if pin_obj.get("type") not in (None, "pin", "story"):
        return None
    pin_id = str(force_pin_id or pin_obj.get("id") or "").strip()
    if not pin_id:
        return None
    img_url, w, h = _pick_best_image_url(pin_obj)
    if not img_url:
        return None
    title = (
        pin_obj.get("grid_title")
        or pin_obj.get("title")
        or pin_obj.get("closeup_unified_title")
        or pin_obj.get("seo_alt_text")
        or pin_obj.get("auto_alt_text")
        or pin_obj.get("alt_text")
        or ""
    ).strip()
    desc = (pin_obj.get("description") or pin_obj.get("unauth_on_page_description") or "").strip()
    if not title and desc:
        title = desc[:80]
    if not title:
        title = f"Pin {pin_id[:16]}"

    sig = str(pin_obj.get("image_signature") or "").strip().lower() or _image_sig_from_url(img_url)
    numeric_id = force_pin_id if force_pin_id.isdigit() else ((numeric_id_map or {}).get(sig) or "")
    source_url = _resolve_source_url(
        pin_obj,
        pin_id,
        board_url,
        img_url,
        numeric_pin_id=numeric_id,
        allow_fallback=allow_source_fallback,
    )

    tags = []
    if board_name:
        tags.append(board_name)
    if section_name:
        tags.append(section_name)

    # Use stable image_signature or pin_id for dedup key
    stable_id = str(pin_obj.get("image_signature") or pin_id).strip()

    return {
        "pin_id": stable_id,
        "image_url": img_url,
        "source_url": source_url,
        "title": title[:140],
        "description": desc[:400],
        "width": w,
        "height": h,
        "board_source": board_name,
        "section_source": section_name,
        "tags": tags,
    }


def fetch_single_pin(url: str) -> dict:
    kind, norm_url = classify_url(url)
    pin_id = extract_pin_id(norm_url)
    if not pin_id:
        raise ValueError(f"Geçerli bir Pinterest pin bağlantısı bulunamadı: {url}")

    sess = create_session()
    # Warm up session cookies
    r_page = sess.get(norm_url, timeout=15)
    r_page.raise_for_status()

    # Query PinResource
    data_param = json.dumps({
        "options": {"id": pin_id, "field_set_key": "detailed"},
        "context": {},
    })
    r_api = sess.get(
        "https://www.pinterest.com/resource/PinResource/get/",
        params={"source_url": f"/pin/{pin_id}/", "data": data_param},
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "X-Pinterest-AppState": "active",
            "X-Pinterest-Source-Url": f"/pin/{pin_id}/",
            "X-Pinterest-PWS-Handler": "www/pin/[id].js",
            "Referer": norm_url,
            "Accept": "application/json, text/javascript, */*, q=0.01",
        },
        timeout=15,
    )
    if r_api.status_code == 200:
        p = r_api.json().get("resource_response", {}).get("data") or {}
        rec = _pin_to_record(p, force_pin_id=pin_id)
        if rec:
            return rec

    # Fallback: extract /originals/ or /736x/ image from page HTML
    origs = re.findall(r"https://i\.pinimg\.com/originals/[a-zA-Z0-9/_-]+\.(?:jpg|jpeg|png|webp)", r_page.text)
    # Filter out tiny UI sprite assets if possible
    for cand in origs:
        if "d53b014d86a6b6761bf649a0ed813c2b" not in cand:
            return {
                "pin_id": pin_id,
                "image_url": cand,
                "source_url": norm_url,
                "title": f"Pin {pin_id}",
                "description": "",
                "width": 0,
                "height": 0,
                "board_source": "",
                "section_source": "",
                "tags": ["pinterest"],
            }

    raise RuntimeError("Pin görseli çözümlenemedi (pin gizli veya kaldırılmış olabilir).")


def split_section_url(norm_url: str) -> tuple[str, Optional[str]]:
    """https://www.pinterest.com/user/board/section/ → (board url, 'section')."""
    parts = [p for p in urlparse(norm_url).path.strip("/").split("/") if p]
    if len(parts) >= 3:
        return f"https://www.pinterest.com/{parts[0]}/{parts[1]}/", parts[2]
    return norm_url, None


def fetch_board_pins(
    url: str,
    max_pins: int = 500,
    progress_cb: Optional[Callable[[str, int, int], None]] = None,
    section: Optional[str] = None,
) -> dict:
    """
    Fetches pins from a public Pinterest board (pagination + sections), stopping at max_pins.
    `section` (title or slug, or a section URL) limits it to one board section.
    Returns: { 'board_id', 'board_name', 'board_url', 'total_expected', 'pins': [...] }
    """
    _, norm_url = classify_url(url)
    norm_url, section_from_url = split_section_url(norm_url)
    sess = create_session()

    if progress_cb:
        progress_cb("Pano sayfası okunuyor...", 0, 0)

    r = sess.get(norm_url, timeout=20)
    r.raise_for_status()
    html = r.text

    scripts = re.findall(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', html, re.S)
    board_id = None
    board_name = ""
    board_url = urlparse(norm_url).path
    expected_count = 0
    section_count = 0
    initial_pins: dict[str, dict] = {}
    first_bookmark: Optional[str] = None

    pidget_map: dict[str, str] = {}
    for s in scripts:
        if "initialReduxState" not in s:
            continue
        try:
            d = json.loads(s)
        except Exception:
            continue
        irs = d.get("initialReduxState") or {}
        boards = irs.get("boards") or {}
        for bid, b in boards.items():
            if isinstance(b, dict) and b.get("url"):
                board_id = str(bid)
                board_name = b.get("name") or board_url.strip("/").split("/")[-1]
                board_url = b.get("url")
                expected_count = int(b.get("pin_count") or 0)
                section_count = int(b.get("section_count") or 0)
                break

        pidget_map = _fetch_pidget_numeric_map(sess, board_url)

        # Collect initial pins from redux state
        for pid, pobj in (irs.get("pins") or {}).items():
            rec = _pin_to_record(pobj, board_name=board_name, board_url=board_url, numeric_id_map=pidget_map)
            if rec:
                initial_pins[rec["pin_id"]] = rec

        # Find nextBookmark in BoardFeedResource
        bfr = (irs.get("resources") or {}).get("BoardFeedResource") or {}
        for _, v in bfr.items():
            if isinstance(v, dict):
                bm = v.get("nextBookmark")
                if bm and bm != "-end-":
                    first_bookmark = bm
                for item in v.get("data") or []:
                    rec = _pin_to_record(item, board_name=board_name, board_url=board_url, numeric_id_map=pidget_map)
                    if rec:
                        initial_pins[rec["pin_id"]] = rec
        break

    if not board_id:
        raise RuntimeError(
            "Pinterest panosu okunamadı. Panonun herkese açık (public) olduğundan ve bağlantının doğru olduğundan emin olun."
        )

    collected: dict[str, dict] = {}
    ordered_ids: list[str] = []

    def add_rec(rec: Optional[dict]):
        if rec and rec["pin_id"] not in collected:
            collected[rec["pin_id"]] = rec
            ordered_ids.append(rec["pin_id"])

    # Fetch paginated BoardFeedResource from page 1 cleanly so order matches Pinterest
    api_headers = _api_headers(board_url, "www/[username]/[slug].js")

    def result() -> dict:
        return {
            "board_id": board_id,
            "board_name": board_name,
            "board_url": "https://www.pinterest.com" + board_url,
            "total_expected": expected_count or len(ordered_ids),
            "pins": [collected[pid] for pid in ordered_ids][:max_pins],
        }

    # Only one section of the board (by title or URL slug)
    section = section or section_from_url
    if section:
        secs = _list_sections(sess, board_id, board_url, api_headers)
        match = _match_section(secs, section)
        if not match:
            names = ", ".join(f"'{s['title']}'" for s in secs) or "(bölüm yok)"
            raise RuntimeError(f"Bölüm bulunamadı: '{section}'. Panodaki bölümler: {names}")
        board_name = f"{board_name} / {match['title']}"
        for rec in _iter_section_pins(sess, match, board_url, board_name, api_headers, max_pins, numeric_id_map=pidget_map):
            add_rec(rec)
        return result()

    bookmark: Optional[str] = None
    page = 0
    while len(collected) < max_pins and page < 40:
        page += 1
        opts = {
            "board_id": board_id,
            "board_url": board_url,
            "currentFilter": -1,
            "field_set_key": "react_grid_pin",
            "filter_section_pins": False,
            "sort": "default",
            "layout": "default",
            "page_size": 50,
            "redux_normalize_feed": True,
        }
        if bookmark:
            opts["bookmarks"] = [bookmark]

        r_feed = sess.get(
            "https://www.pinterest.com/resource/BoardFeedResource/get/",
            params={
                "source_url": board_url,
                "data": json.dumps({"options": opts, "context": {}}),
            },
            headers=api_headers,
            timeout=20,
        )
        if r_feed.status_code != 200:
            break
        j = r_feed.json()
        res = j.get("resource_response") or {}
        items = res.get("data") or []
        before_cnt = len(collected)
        for item in items:
            add_rec(_pin_to_record(item, board_name=board_name, board_url=board_url, numeric_id_map=pidget_map))

        if progress_cb:
            progress_cb(
                f"Pano taranıyor ({len(collected)}/{expected_count or len(collected)} pin)...",
                len(collected),
                expected_count or len(collected),
            )

        next_bm = res.get("bookmark")
        if not next_bm or next_bm == "-end-" or next_bm == bookmark:
            break
        if len(collected) == before_cnt and page > 1:
            break
        bookmark = next_bm
        time.sleep(0.15)

    # Also check sections if the board has sections
    if section_count > 0 and len(collected) < max_pins:
        try:
            for sec in _list_sections(sess, board_id, board_url, api_headers):
                for rec in _iter_section_pins(sess, sec, board_url, board_name, api_headers, max_pins, numeric_id_map=pidget_map):
                    if rec["pin_id"] in collected:
                        tags = collected[rec["pin_id"]]["tags"]
                        if sec["title"] and sec["title"] not in tags:
                            tags.append(sec["title"])
                            collected[rec["pin_id"]]["section_source"] = sec["title"]
                    elif len(collected) < max_pins:
                        add_rec(rec)
        except Exception:
            pass

    # Merge any initial pins that might not have appeared
    for pid, rec in initial_pins.items():
        if len(collected) >= max_pins:
            break
        add_rec(rec)

    return result()


def _api_headers(source_url: str, handler: str) -> dict:
    return {
        "X-Requested-With": "XMLHttpRequest",
        "X-Pinterest-AppState": "active",
        "X-Pinterest-Source-Url": source_url,
        "X-Pinterest-PWS-Handler": handler,
        "Referer": "https://www.pinterest.com" + source_url,
        "Accept": "application/json, text/javascript, */*, q=0.01",
    }


def _list_sections(sess: requests.Session, board_id: str, board_url: str, headers: dict) -> list[dict]:
    r = sess.get(
        "https://www.pinterest.com/resource/BoardSectionsResource/get/",
        params={"source_url": board_url,
                "data": json.dumps({"options": {"board_id": board_id}, "context": {}})},
        headers=headers, timeout=15,
    )
    if r.status_code != 200:
        return []
    out = []
    for sec in (r.json().get("resource_response") or {}).get("data") or []:
        if sec.get("id"):
            out.append({
                "id": str(sec["id"]),
                "title": (sec.get("title") or "").strip(),
                "slug": (sec.get("slug") or "").strip(),
                "pin_count": int(sec.get("pin_count") or 0),
            })
    return out


def _norm(s: str) -> str:
    s = s.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")).lower()
    return re.sub(r"[^a-z0-9]+", "", s)


def _match_section(sections: list[dict], wanted: str) -> Optional[dict]:
    w = _norm(wanted)
    for s in sections:
        if w and w in (_norm(s["title"]), _norm(s["slug"])):
            return s
    for s in sections:  # partial match as a fallback
        if w and w in _norm(s["title"]):
            return s
    return None


def _iter_section_pins(sess, sec: dict, board_url: str, board_name: str, headers: dict, limit: int, numeric_id_map: Optional[dict[str, str]] = None):
    bm, n = None, 0
    for _ in range(40):
        opts = {"section_id": sec["id"], "page_size": 50, "field_set_key": "react_grid_pin"}
        if bm:
            opts["bookmarks"] = [bm]
        r = sess.get(
            "https://www.pinterest.com/resource/BoardSectionPinsResource/get/",
            params={"source_url": board_url, "data": json.dumps({"options": opts, "context": {}})},
            headers=headers, timeout=15,
        )
        if r.status_code != 200:
            return
        res = r.json().get("resource_response") or {}
        for item in res.get("data") or []:
            rec = _pin_to_record(item, board_name=board_name, section_name=sec["title"], board_url=board_url, numeric_id_map=numeric_id_map)
            if rec:
                yield rec
                n += 1
                if n >= limit:
                    return
        nxt = res.get("bookmark")
        if not nxt or nxt == "-end-" or nxt == bm:
            return
        bm = nxt
        time.sleep(0.12)


def fetch_board_sections(url: str) -> dict:
    """Lists a public board's sections: {'board_name', 'pin_count', 'sections': [{title, slug, pin_count}]}."""
    _, norm_url = classify_url(url)
    data = fetch_board_pins(split_section_url(norm_url)[0], max_pins=0)
    sess = create_session()
    board_url = urlparse(data["board_url"]).path
    secs = _list_sections(sess, data["board_id"], board_url, _api_headers(board_url, "www/[username]/[slug].js"))
    return {"board_name": data["board_name"], "pin_count": data["total_expected"], "sections": secs}


def search_pins(query: str, max_pins: int = 50, progress_cb: Optional[Callable[[str, int, int], None]] = None) -> dict:
    """Pinterest pin search (public, no login). Returns {'board_name': 'Arama: …', 'pins': [...]}."""
    query = query.strip()
    if not query:
        raise ValueError("Arama sorgusu boş olamaz.")
    sess = create_session()
    sess.get("https://www.pinterest.com/search/pins/", params={"q": query}, timeout=20)  # cookies
    src = "/search/pins/?q=" + requests.utils.quote(query)
    headers = _api_headers(src, "www/search/[scope].js")
    pins: dict[str, dict] = {}
    bm = None
    for _ in range(20):
        opts = {"query": query, "scope": "pins", "page_size": 25, "rs": "typed", "redux_normalize_feed": True}
        if bm:
            opts["bookmarks"] = [bm]
        r = sess.get(
            "https://www.pinterest.com/resource/BaseSearchResource/get/",
            params={"source_url": src, "data": json.dumps({"options": opts, "context": {}})},
            headers=headers, timeout=20,
        )
        if r.status_code != 200:
            if not pins:
                raise RuntimeError(f"Pinterest araması başarısız (HTTP {r.status_code}).")
            break
        res = r.json().get("resource_response") or {}
        data = res.get("data") or {}
        results = data.get("results") if isinstance(data, dict) else data
        before = len(pins)
        for p in results or []:
            rec = _pin_to_record(p, board_name=f"Arama: {query}", allow_source_fallback=False)
            if rec and rec["pin_id"] not in pins:
                pins[rec["pin_id"]] = rec
        if progress_cb:
            progress_cb(f"Pinterest aranıyor: {len(pins)} pin", len(pins), max_pins)
        bm = res.get("bookmark")
        if len(pins) >= max_pins or not bm or bm == "-end-" or len(pins) == before:
            break
        time.sleep(0.15)
    return {"board_name": f"Arama: {query}", "pins": list(pins.values())[:max_pins]}


def download_and_save_image(
    image_url: str,
    assets_dir: Path,
    thumbs_dir: Path,
    sess: Optional[requests.Session] = None,
) -> dict:
    """
    Downloads an image URL, verifies with Pillow, saves full-res + thumbnail.
    Returns: { 'filename', 'thumb_filename', 'width', 'height', 'sha256', 'size_bytes' }
    """
    s = sess or create_session()
    r = s.get(image_url, timeout=25)
    if r.status_code in (403, 429):
        # Wikimedia & co. reject browser-impersonating clients but accept an honest tool UA.
        r = requests.get(image_url, timeout=25, headers={"User-Agent": TOOL_USER_AGENT})
    r.raise_for_status()
    raw = r.content
    return save_image_bytes(raw, assets_dir, thumbs_dir, ext_hint=Path(urlparse(image_url).path).suffix)


def save_image_bytes(
    raw: bytes,
    assets_dir: Path,
    thumbs_dir: Path,
    ext_hint: str = ".jpg",
) -> dict:
    assets_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    sha = hashlib.sha256(raw).hexdigest()
    img = Image.open(io.BytesIO(raw))
    img.load()
    w, h = img.size
    fmt = (img.format or "JPEG").upper()

    ext_map = {
        "JPEG": ".jpg",
        "JPG": ".jpg",
        "PNG": ".png",
        "WEBP": ".webp",
        "GIF": ".gif",
    }
    ext = ext_map.get(fmt, ext_hint.lower() if ext_hint else ".jpg")
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        ext = ".jpg"

    base_name = f"img_{sha[:12]}"
    filename = f"{base_name}{ext}"
    full_path = assets_dir / filename
    # Write via temp + rename so a crash mid-write never leaves a truncated original
    # (an existing file is trusted on re-import because its name is the content hash).
    if not full_path.exists() or full_path.stat().st_size != len(raw):
        tmp_path = full_path.with_suffix(f"{full_path.suffix}.{os.getpid()}.part")
        tmp_path.write_bytes(raw)
        os.replace(tmp_path, full_path)

    # Generate crisp 480px-wide thumbnail for smooth sidebar & canvas zoom-out
    thumb_filename = f"{base_name}_thumb.webp"
    thumb_path = thumbs_dir / thumb_filename
    if not thumb_path.exists():
        try:
            img.seek(0)
        except Exception:
            pass
        thumb_img = img.copy()
        if thumb_img.mode not in ("RGB", "RGBA"):
            thumb_img = thumb_img.convert("RGB")
        thumb_img.thumbnail((520, 520), Image.Resampling.LANCZOS)
        tmp_thumb = thumb_path.with_suffix(f".{os.getpid()}.part")
        thumb_img.save(tmp_thumb, format="WEBP", quality=84)
        os.replace(tmp_thumb, thumb_path)

    # Animated GIF / WebP / APNG: the canvas must show the original (the thumbnail is one still frame).
    try:
        animated = bool(getattr(img, "is_animated", False)) and int(getattr(img, "n_frames", 1) or 1) > 1
    except Exception:
        animated = False

    return {
        "filename": filename,
        "thumb_filename": thumb_filename,
        "width": w,
        "height": h,
        "sha256": sha,
        "size_bytes": len(raw),
        "animated": animated,
        "kind": "image",
    }


# ---------------------------------------------------------------------------
# Short videos (screen recordings of game effects etc.): .mp4 / .m4v / .mov / .webm
# ---------------------------------------------------------------------------
VIDEO_EXTS = (".mp4", ".m4v", ".mov", ".webm")


def is_video_ext(ext: str) -> bool:
    return (ext or "").lower() in VIDEO_EXTS


def _mp4_probe(raw: bytes) -> tuple[int, int, float]:
    """(width, height, seconds) from the MP4/MOV box tree (moov > mvhd / trak > tkhd). 0s when unknown."""
    import struct

    def boxes(buf: bytes, start: int, end: int):
        pos = start
        while pos + 8 <= end:
            size, typ = struct.unpack(">I4s", buf[pos:pos + 8])
            hdr = 8
            if size == 1 and pos + 16 <= end:
                size = struct.unpack(">Q", buf[pos + 8:pos + 16])[0]
                hdr = 16
            elif size == 0:
                size = end - pos
            if size < hdr or pos + size > end:
                return
            yield typ, pos + hdr, pos + size
            pos += size

    w = h = 0
    dur = 0.0
    for typ, s, e in boxes(raw, 0, len(raw)):
        if typ != b"moov":
            continue
        for t2, s2, e2 in boxes(raw, s, e):
            if t2 == b"mvhd":
                ver = raw[s2]
                if ver == 1:
                    ts, du = struct.unpack(">IQ", raw[s2 + 20:s2 + 32])
                else:
                    ts, du = struct.unpack(">II", raw[s2 + 12:s2 + 20])
                dur = (du / ts) if ts else 0.0
            elif t2 == b"trak":
                for t3, s3, e3 in boxes(raw, s2, e2):
                    if t3 != b"tkhd":
                        continue
                    ver = raw[s3]
                    off = 88 if ver == 1 else 76  # width/height (16.16 fixed) are the last 8 bytes of tkhd
                    tw, th = struct.unpack(">II", raw[s3 + off:s3 + off + 8])
                    tw, th = tw >> 16, th >> 16
                    if tw and th and not (w and h):
                        w, h = tw, th
        break
    return w, h, dur


def _webm_probe(raw: bytes) -> tuple[int, int, float]:
    """Best-effort EBML walk for PixelWidth/PixelHeight/Duration; (0, 0, 0) when not found."""
    import struct

    def vint(buf: bytes, pos: int, keep_marker: bool):
        first = buf[pos]
        length = 1
        mask = 0x80
        while length <= 8 and not (first & mask):
            length += 1
            mask >>= 1
        if length > 8:
            raise ValueError("bad vint")
        val = first if keep_marker else first & (mask - 1)
        for b in buf[pos + 1:pos + length]:
            val = (val << 8) | b
        return val, length

    masters = {0x18538067, 0x1654AE6B, 0xAE, 0xE0, 0x1549A966}
    found: dict[int, float] = {}

    def walk(start: int, end: int, depth: int = 0):
        pos = start
        while pos < end and depth < 6:
            try:
                eid, l1 = vint(raw, pos, True)
                size, l2 = vint(raw, pos + l1, False)
            except Exception:
                return
            body = pos + l1 + l2
            if size >= (1 << (7 * l2)) - 1:  # unknown size: runs to the end of the parent
                size = end - body
            body_end = min(end, body + size)
            if eid in masters:
                walk(body, body_end, depth + 1)
            elif eid in (0xB0, 0xBA):
                found[eid] = int.from_bytes(raw[body:body_end], "big")
            elif eid == 0x4489:
                found[eid] = struct.unpack(">f" if body_end - body == 4 else ">d", raw[body:body_end])[0]
            elif eid == 0x2AD7B1:
                found[eid] = int.from_bytes(raw[body:body_end], "big")
            pos = body_end

    walk(0, min(len(raw), 4_000_000))
    scale = found.get(0x2AD7B1, 1_000_000) or 1_000_000
    dur = (found.get(0x4489, 0.0) * scale) / 1e9
    return int(found.get(0xB0, 0)), int(found.get(0xBA, 0)), float(dur)


def _video_placeholder_poster(w: int, h: int) -> Image.Image:
    """A dark card with a play triangle, used until a real still frame exists."""
    from PIL import ImageDraw
    scale = 520.0 / max(w, h)
    pw, ph = max(120, int(w * scale)), max(120, int(h * scale))
    im = Image.new("RGB", (pw, ph), (24, 27, 38))
    d = ImageDraw.Draw(im)
    r = min(pw, ph) // 6
    cx, cy = pw // 2, ph // 2
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(46, 52, 72), outline=(96, 165, 250), width=3)
    d.polygon([(cx - r // 3, cy - r // 2), (cx - r // 3, cy + r // 2), (cx + r // 2, cy)], fill=(96, 165, 250))
    return im


def _ffmpeg_poster(src: Path, out: Path, seconds: float) -> bool:
    """Optional: a real still frame when ffmpeg happens to be installed. Never required."""
    import shutil
    import subprocess
    exe = shutil.which("ffmpeg")
    if not exe:
        return False
    try:
        subprocess.run([exe, "-y", "-loglevel", "error", "-ss", f"{max(0.0, seconds):.2f}", "-i", str(src),
                        "-frames:v", "1", "-vf", "scale='min(520,iw)':-2", "-c:v", "libwebp", "-quality", "84", str(out)],
                       check=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return out.exists() and out.stat().st_size > 0
    except Exception:
        return False


def save_video_bytes(raw: bytes, assets_dir: Path, thumbs_dir: Path, ext_hint: str = ".mp4") -> dict:
    """Stores a short video as-is and writes a poster thumbnail (real frame when ffmpeg exists,
    otherwise a placeholder the app later replaces with a frame it captures itself)."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    ext = (ext_hint or ".mp4").lower()
    if ext not in VIDEO_EXTS:
        ext = ".mp4"
    sha = hashlib.sha256(raw).hexdigest()
    try:
        w, h, dur = _webm_probe(raw) if ext == ".webm" else _mp4_probe(raw)
    except Exception:
        w, h, dur = 0, 0, 0.0
    if not (w and h):
        w, h = 1280, 720  # unknown: assume 16:9 (the player letterboxes correctly anyway)

    base_name = f"vid_{sha[:12]}"
    filename = f"{base_name}{ext}"
    full_path = assets_dir / filename
    if not full_path.exists() or full_path.stat().st_size != len(raw):
        tmp_path = full_path.with_suffix(f"{full_path.suffix}.{os.getpid()}.part")
        tmp_path.write_bytes(raw)
        os.replace(tmp_path, full_path)

    thumb_filename = f"{base_name}_thumb.webp"
    thumb_path = thumbs_dir / thumb_filename
    poster_real = False
    if not thumb_path.exists():
        tmp_thumb = thumb_path.with_suffix(f".{os.getpid()}.part.webp")
        if _ffmpeg_poster(full_path, tmp_thumb, 0.0):
            poster_real = True
        else:
            _video_placeholder_poster(w, h).save(tmp_thumb, format="WEBP", quality=84)
        os.replace(tmp_thumb, thumb_path)
    return {
        "filename": filename,
        "thumb_filename": thumb_filename,
        "width": w,
        "height": h,
        "sha256": sha,
        "size_bytes": len(raw),
        "animated": True,
        "kind": "video",
        "duration": round(dur, 2),
        "poster": poster_real,
    }
