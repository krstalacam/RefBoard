"""
Moodboard PNG & Sorted Folder Exporter for RefBoard.
- Exports full board or single frame as a crisp high-res PNG collage (PureRef-ready)
- Exports frames into clean numbered folders + Markdown reference sheets for Blender/Unity agents
"""
from __future__ import annotations

import io
import json
import math
import re
import shutil
import zipfile
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/calibrib.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/calibri.ttf",
        ]
    )
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    c = (hex_color or "#3b82f6").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (59, 130, 246, alpha)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)


def item_in_frame(it: dict, f: dict) -> bool:
    """An object belongs to a frame when its center lies inside the frame rect (same rule as the UI)."""
    cx = float(it.get("x", 0)) + float(it.get("w", 200)) * 0.5
    cy = float(it.get("y", 0)) + float(it.get("h", 200)) * 0.5
    fx, fy = float(f["x"]), float(f["y"])
    return fx <= cx <= fx + float(f["w"]) and fy <= cy <= fy + float(f["h"])


def _open_scaled(asset: dict, assets_dir: Path, w_px: int, h_px: int) -> Optional[Image.Image]:
    """Opens the cheapest source big enough for (w_px, h_px): thumbnail if it suffices,
    otherwise the original with JPEG draft decoding (decodes at 1/2..1/8 scale)."""
    thumb_name = asset.get("thumb_filename")
    if thumb_name and max(w_px, h_px) <= 520:
        tp = assets_dir / "thumbs" / thumb_name
        if tp.exists():
            tim = Image.open(tp)
            if tim.width >= w_px * 0.9 and tim.height >= h_px * 0.9:
                return tim
    src = assets_dir / asset["filename"]
    if not src.exists():
        return None
    im = Image.open(src)
    if im.format == "JPEG":
        im.draft("RGB", (w_px, h_px))
    return im


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split(" "):
            cand = f"{cur} {w}".strip()
            if not cur or draw.textlength(cand, font=font) <= max_w:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def _fit_line(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> str:
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def _slugify(name: str) -> str:
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    s = name.translate(tr_map)
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", s).strip("_")
    return s[:64] or "frame"


def _aspect_label(w: int, h: int) -> str:
    if not w or not h:
        return ""
    r = w / float(h)
    known = (
        (16 / 9, "16:9"), (9 / 16, "9:16"), (4 / 3, "4:3"), (3 / 4, "3:4"),
        (3 / 2, "3:2"), (2 / 3, "2:3"), (4 / 5, "4:5"), (5 / 4, "5:4"),
        (1.0, "1:1"), (21 / 9, "21:9"),
    )
    for kr, lbl in known:
        if abs(r - kr) / kr < 0.06:
            return lbl
    g = math.gcd(int(w), int(h))
    aw, ah = int(w) // g, int(h) // g
    if aw <= 20 and ah <= 20:
        return f"{aw}:{ah}"
    return f"{r:.1f}:1" if r >= 1 else f"1:{1 / r:.1f}"


def extract_dominant_colors(im: Image.Image, count: int = 3) -> list[dict]:
    """Returns up to `count` dominant colors as [{'hex', 'rgb', 'pct'}]."""
    try:
        small = im.convert("RGB")
        small.thumbnail((48, 48), Image.Resampling.BILINEAR)
        q = small.quantize(colors=max(1, count), method=Image.Quantize.MEDIANCUT)
        pal = q.getpalette() or []
        counts = q.getcolors() or []
        total = sum(c for c, _ in counts) or 1
        counts.sort(reverse=True)
        out = []
        for c, idx in counts[:count]:
            r, g, b = pal[idx * 3:idx * 3 + 3] if len(pal) >= (idx + 1) * 3 else (128, 128, 128)
            out.append({
                "hex": f"#{r:02x}{g:02x}{b:02x}",
                "rgb": [int(r), int(g), int(b)],
                "pct": round(c / total, 3),
            })
        return out
    except Exception:
        return []


def extract_palette_from_assets(assets: list[dict], assets_dir: Path, count: int = 6) -> list[dict]:
    """Combines asset thumbnails into a small mosaic and extracts `count` dominant colors."""
    thumbs = []
    for a in assets[:36]:
        im = _open_scaled(a, assets_dir, 64, 64)
        if im is not None:
            try:
                im = im.convert("RGB")
                im.thumbnail((48, 48), Image.Resampling.BILINEAR)
                thumbs.append(im)
            except Exception:
                pass
    if not thumbs:
        return []
    cols = max(1, int(math.ceil(math.sqrt(len(thumbs)))))
    rows = max(1, -(-len(thumbs) // cols))
    mosaic = Image.new("RGB", (cols * 48, rows * 48), (18, 20, 26))
    for i, tim in enumerate(thumbs):
        mosaic.paste(tim, ((i % cols) * 48, (i // cols) * 48))
    return extract_dominant_colors(mosaic, count=count)


def render_palette_strip_png(colors: list[dict], title: str = "Renk Paleti", width: int = 720, height: int = 128) -> bytes:
    """Renders a crisp dark palette swatch strip PNG with hex labels."""
    im = Image.new("RGB", (width, height), (18, 20, 28))
    draw = ImageDraw.Draw(im)
    t_font = _load_font(14, bold=True)
    h_font = _load_font(12, bold=True)
    draw.text((16, 12), title, fill=(226, 232, 240), font=t_font)
    n = max(1, len(colors))
    pad, gap, top = 16, 10, 40
    sw_w = max(24, (width - pad * 2 - gap * (n - 1)) // n)
    sw_h = height - top - 32
    for i, c in enumerate(colors):
        x0 = pad + i * (sw_w + gap)
        rgb = tuple(c.get("rgb") or [120, 120, 120])
        draw.rounded_rectangle([x0, top, x0 + sw_w, top + sw_h], radius=8, fill=rgb, outline=(255, 255, 255))
        draw.text((x0 + 2, top + sw_h + 6), c.get("hex", ""), fill=(203, 213, 225), font=h_font)
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def compute_dhash(img_path: Path) -> Optional[int]:
    """64-bit 9x8 grayscale difference hash for near-duplicate detection."""
    try:
        with Image.open(img_path) as im:
            g = im.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            px = list(g.getdata())
        h = 0
        for row in range(8):
            base = row * 9
            for col in range(8):
                if px[base + col] > px[base + col + 1]:
                    h |= 1 << (row * 8 + col)
        return h
    except Exception:
        return None


def render_board_png(
    board: dict,
    assets_by_id: dict[str, dict],
    assets_dir: Path,
    frame_id: Optional[str] = None,
    max_dim: int = 16000,
    scale: Optional[float] = None,
    bg_color: Optional[tuple[int, int, int, int]] = None,
    region: Optional[tuple[float, float, float, float]] = None,
    labels: bool = False,
) -> bytes:
    """
    Renders the board (or a single frame if frame_id is given, or a world-space
    region (x, y, w, h)) to PNG bytes. labels=True stamps item/note/frame ids on the
    image so an agent can map what it sees back to ids.
    """
    frames = board.get("frames") or []
    items = board.get("items") or []
    notes = board.get("notes") or []

    target_frame = None
    if frame_id:
        for f in frames:
            if f.get("id") == frame_id:
                target_frame = f
                break

    def _hits(o: dict, rx0: float, ry0: float, rx1: float, ry1: float) -> bool:
        ox, oy = float(o.get("x", 0)), float(o.get("y", 0))
        return ox < rx1 and ox + float(o.get("w", 200)) > rx0 and oy < ry1 and oy + float(o.get("h", 200)) > ry0

    if region:
        rx, ry, rw, rh = (float(v) for v in region)
        min_x, min_y, max_x, max_y = rx, ry, rx + max(rw, 50.0), ry + max(rh, 50.0)
        # Frame titles float above the frame, so look a bit lower for frames.
        render_frames = [f for f in frames if _hits(f, min_x, min_y, max_x, max_y + 60)]
        render_items = [it for it in items if _hits(it, min_x, min_y, max_x, max_y)]
        render_notes = [n for n in notes if _hits(n, min_x, min_y, max_x, max_y)]
        render_arrows = board.get("arrows") or []
        render_frames_for_arrows = frames
    elif target_frame:
        min_x = float(target_frame["x"]) - 30
        min_y = float(target_frame["y"]) - 64
        max_x = float(target_frame["x"]) + float(target_frame["w"]) + 30
        max_y = float(target_frame["y"]) + float(target_frame["h"]) + 30
        render_frames = [target_frame]
        render_items = [it for it in items if item_in_frame(it, target_frame)]
        render_notes = [n for n in notes if item_in_frame(n, target_frame)]
        render_arrows = []
    else:
        render_frames = frames
        render_items = items
        render_notes = notes
        render_arrows = board.get("arrows") or []
        xs, ys = [], []
        for obj in list(frames) + list(items) + list(notes):
            xs.extend([float(obj.get("x", 0)), float(obj.get("x", 0)) + float(obj.get("w", 200))])
            ys.extend([float(obj.get("y", 0)), float(obj.get("y", 0)) + float(obj.get("h", 200))])
        if not xs:
            min_x, min_y, max_x, max_y = 0.0, 0.0, 1200.0, 800.0
        else:
            pad = 80.0
            min_x, max_x = min(xs) - pad, max(xs) + pad
            min_y, max_y = min(ys) - pad, max(ys) + pad

    world_w = max(200.0, max_x - min_x)
    world_h = max(200.0, max_y - min_y)

    if scale is None:
        # Native quality: pick the scale at which the sharpest image on the board is drawn at its
        # original resolution (at least 2x so text stays crisp), within the pixel budget below.
        native = [
            float(assets_by_id[it["asset_id"]].get("width") or 0) / max(1.0, float(it.get("w") or 1))
            for it in render_items if it.get("asset_id") in assets_by_id
        ]
        scale = max(2.0, min(6.0, max(native, default=2.0)))
    eff_scale = scale
    if max(world_w * eff_scale, world_h * eff_scale) > max_dim:
        eff_scale = max_dim / max(world_w, world_h)
    # Cap total pixel budget (~75MP) so exports stay super sharp without excessive RAM/time
    max_pixels = 75_000_000.0
    if (world_w * eff_scale) * (world_h * eff_scale) > max_pixels:
        eff_scale = (max_pixels / (world_w * world_h)) ** 0.5

    out_w = max(1, int(round(world_w * eff_scale)))
    out_h = max(1, int(round(world_h * eff_scale)))

    # Transparent RGBA canvas by default, or dark background for agent visual snapshots
    canvas = Image.new("RGBA", (out_w, out_h), bg_color if bg_color is not None else (0, 0, 0, 0))
    # Draw straight onto the single full-size layer (a separate overlay + composite cost ~3x RAM).
    # Over an opaque background shapes are alpha-blended; over transparency they are written as-is,
    # which is what compositing onto empty pixels gives anyway.
    draw = ImageDraw.Draw(canvas, "RGBA") if bg_color is not None else ImageDraw.Draw(canvas)

    def tx(wx: float) -> int:
        return int(round((wx - min_x) * eff_scale))

    def ty(wy: float) -> int:
        return int(round((wy - min_y) * eff_scale))

    def ts(wv: float) -> int:
        return max(1, int(round(wv * eff_scale)))

    title_font = _load_font(max(12, int(22 * eff_scale)), bold=True)
    sub_font = _load_font(max(10, int(13 * eff_scale)), bold=False)
    cap_font = _load_font(max(10, int(12 * eff_scale)), bold=False)

    # 1. Draw Frames (respecting exact bg_opacity — default 0.0 transparent!)
    for f in render_frames:
        x0, y0 = tx(f["x"]), ty(f["y"])
        x1, y1 = tx(f["x"] + f["w"]), ty(f["y"] + f["h"])
        bg_alpha = max(0.0, min(1.0, float(f.get("bg_opacity", 0.0) if f.get("bg_opacity") is not None else 0.0)))
        fill_col = (23, 25, 35, int(round(255 * bg_alpha))) if bg_alpha > 0.005 else None
        border = _hex_to_rgba(f.get("color", "#4ea8de"), 215)
        draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=max(6, int(16 * eff_scale)),
            fill=fill_col,
            outline=border,
            width=max(2, int(2.5 * eff_scale)),
        )
        # Floating title above frame (matches Miro-style live canvas)
        dot_r = max(3, int(5 * eff_scale))
        title_y = max(4, y0 - int(34 * eff_scale))
        dot_cy = title_y + int(12 * eff_scale)
        draw.ellipse([x0 + 4, dot_cy - dot_r, x0 + 4 + dot_r * 2, dot_cy + dot_r], fill=_hex_to_rgba(f.get("color", "#4ea8de"), 255))
        draw.text((x0 + 10 + dot_r * 2, title_y), f.get("title", ""), fill=(242, 244, 248, 255), font=title_font)
        if f.get("subtitle"):
            draw.text((x0 + int(16 * eff_scale), y0 + int(14 * eff_scale)), f.get("subtitle", ""), fill=(165, 174, 190, 210), font=sub_font)

    # 1b. Arrows between frames (straight, curve, or elbow with optional side anchors)
    fmap = {f["id"]: f for f in (render_frames_for_arrows if region else render_frames)}
    arrow_col = (96, 165, 250, 210)

    def _side_pt(box: dict, side: str) -> tuple[float, float]:
        x, y, w, h = float(box["x"]), float(box["y"]), float(box["w"]), float(box["h"])
        if side == "top":
            return (x + w / 2, y)
        if side == "bottom":
            return (x + w / 2, y + h)
        if side == "left":
            return (x, y + h / 2)
        if side == "right":
            return (x + w, y + h / 2)
        return (x + w / 2, y + h / 2)

    for arr in render_arrows:
        a, b = fmap.get(arr.get("from")), fmap.get(arr.get("to"))
        if not a or not b:
            continue
        ax, ay = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
        bx, by = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
        dx, dy = bx - ax, by - ay
        fside = arr.get("from_side") or "auto"
        tside = arr.get("to_side") or "auto"
        if fside == "auto":
            fside = ("right" if dx >= 0 else "left") if abs(dx) >= abs(dy) else ("bottom" if dy >= 0 else "top")
        if tside == "auto":
            tside = ("left" if dx >= 0 else "right") if abs(dx) >= abs(dy) else ("top" if dy >= 0 else "bottom")
        x1, y1 = _side_pt(a, fside)
        x2, y2 = _side_pt(b, tside)
        p1, p2 = (tx(x1), ty(y1)), (tx(x2), ty(y2))
        style = (arr.get("style") or "curve").lower()
        lw = max(2, int(3 * eff_scale))
        if style == "elbow":
            horiz = fside in ("left", "right")
            mx_w, my_w = (x1 + x2) / 2, (y1 + y2) / 2
            pts = [p1, (tx(mx_w), ty(y1)), (tx(mx_w), ty(y2)), p2] if horiz else [p1, (tx(x1), ty(my_w)), (tx(x2), ty(my_w)), p2]
            draw.line(pts, fill=arrow_col, width=lw, joint="curve")
            tail_p, tip_p = pts[-2], pts[-1]
            lbl_px, lbl_py = (pts[1][0] + pts[2][0]) // 2, (pts[1][1] + pts[2][1]) // 2
        elif style == "curve":
            side_dir = {"left": (-1.0, 0.0), "right": (1.0, 0.0), "top": (0.0, -1.0), "bottom": (0.0, 1.0)}
            d1x, d1y = side_dir.get(fside, (1.0, 0.0))
            d2x, d2y = side_dir.get(tside, (-1.0, 0.0))
            dist = max(60.0, min(260.0, math.hypot(x2 - x1, y2 - y1) * 0.4))
            cx1, cy1 = x1 + d1x * dist, y1 + d1y * dist
            cx2, cy2 = x2 + d2x * dist, y2 + d2y * dist
            pts = []
            for st in range(21):
                t = st / 20.0
                mt = 1.0 - t
                px_b = mt**3 * x1 + 3 * mt**2 * t * cx1 + 3 * mt * t**2 * cx2 + t**3 * x2
                py_b = mt**3 * y1 + 3 * mt**2 * t * cy1 + 3 * mt * t**2 * cy2 + t**3 * y2
                pts.append((tx(px_b), ty(py_b)))
            draw.line(pts, fill=arrow_col, width=lw)
            tail_p, tip_p = pts[-2], pts[-1]
            lbl_px, lbl_py = pts[10]
        else:
            draw.line([p1, p2], fill=arrow_col, width=lw)
            tail_p, tip_p = p1, p2
            lbl_px, lbl_py = (p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2
        ang = math.atan2(tip_p[1] - tail_p[1], tip_p[0] - tail_p[0])
        hl = max(8, int(16 * eff_scale))
        draw.polygon([
            tip_p,
            (tip_p[0] - hl * math.cos(ang - 0.45), tip_p[1] - hl * math.sin(ang - 0.45)),
            (tip_p[0] - hl * math.cos(ang + 0.45), tip_p[1] - hl * math.sin(ang + 0.45)),
        ], fill=arrow_col)
        if arr.get("label"):
            lbl = str(arr["label"])
            tw = draw.textlength(lbl, font=sub_font)
            th = getattr(sub_font, "size", 12)
            pad = max(3, int(5 * eff_scale))
            draw.rounded_rectangle([lbl_px - tw / 2 - pad, lbl_py - th / 2 - pad, lbl_px + tw / 2 + pad, lbl_py + th / 2 + pad],
                                   radius=pad, fill=(15, 17, 24, 230))
            draw.text((lbl_px - tw / 2, lbl_py - th / 2 - 1), lbl, fill=(200, 215, 240, 255), font=sub_font)

    draw_main = draw

    # 2. Draw Items sorted by z
    grayscale_all = bool(board.get("grayscale_all", False))
    sorted_items = sorted(render_items, key=lambda x: x.get("z", 0))
    for it in sorted_items:
        asset = assets_by_id.get(it.get("asset_id"))
        if not asset:
            continue
        try:
            w_px, h_px = ts(it["w"]), ts(it["h"])
            src_im = _open_scaled(asset, assets_dir, w_px, h_px)
            if src_im is None:
                continue
            im = src_im
            if im.mode not in ("RGB", "RGBA", "L"):
                im = im.convert("RGBA")
            if im.size != (w_px, h_px):
                im = im.resize((w_px, h_px), Image.Resampling.LANCZOS, reducing_gap=2.0)
            if im is not src_im:
                src_im.close()
            if im.mode != "RGBA":
                im = im.convert("RGBA")
            if grayscale_all or it.get("grayscale"):
                alpha_ch = im.getchannel("A")
                im = im.convert("L").convert("RGBA")
                im.putalpha(alpha_ch)
            if it.get("flip_x"):
                im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            item_op = float(it.get("opacity", 1.0) if it.get("opacity") is not None else 1.0)
            if item_op < 0.995:
                a_ch = im.getchannel("A").point(lambda p: int(p * max(0.05, min(1.0, item_op))))
                im.putalpha(a_ch)
            px, py = tx(it["x"]), ty(it["y"])
            _paste_clipped(canvas, im, px, py)

            if it.get("is_primary"):
                draw_main.rectangle([px, py, px + w_px, py + h_px], outline=(240, 185, 58, 255), width=max(2, int(3.5 * eff_scale)))

            fb = (it.get("feedback") or "").strip().lower()
            if fb in ("approve", "reject", "star"):
                fb_col = {"approve": (22, 163, 74, 235), "reject": (220, 38, 38, 235), "star": (234, 179, 8, 240)}[fb]
                bs = max(18, int(22 * eff_scale))
                bx0, by0 = px + w_px - bs - 4, py + 4
                draw_main.rounded_rectangle([bx0, by0, bx0 + bs, by0 + bs], radius=max(4, bs // 4), fill=fb_col)
                sw = max(2, bs // 8)
                if fb == "approve":
                    draw_main.line([
                        (bx0 + bs * 0.24, by0 + bs * 0.54),
                        (bx0 + bs * 0.44, by0 + bs * 0.72),
                        (bx0 + bs * 0.78, by0 + bs * 0.30),
                    ], fill=(255, 255, 255, 255), width=sw, joint="curve")
                elif fb == "reject":
                    m = bs * 0.28
                    draw_main.line([(bx0 + m, by0 + m), (bx0 + bs - m, by0 + bs - m)], fill=(255, 255, 255, 255), width=sw)
                    draw_main.line([(bx0 + bs - m, by0 + m), (bx0 + m, by0 + bs - m)], fill=(255, 255, 255, 255), width=sw)
                else:
                    cx, cy, r1, r2 = bx0 + bs * 0.5, by0 + bs * 0.52, bs * 0.34, bs * 0.15
                    pts = []
                    for k in range(10):
                        ang = math.radians(-90 + k * 36)
                        r = r1 if k % 2 == 0 else r2
                        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
                    draw_main.polygon(pts, fill=(255, 255, 255, 255))

            caption = (it.get("note") or "").strip()
            if caption:
                cap_h = max(18, int(26 * eff_scale))
                draw_main.rectangle([px, py + h_px, px + w_px, py + h_px + cap_h], fill=(22, 24, 32, 235))
                draw_main.text((px + 6, py + h_px + 4), _fit_line(draw_main, caption, cap_font, max(10, w_px - 12)),
                               fill=(235, 238, 245, 255), font=cap_font)
        except Exception:
            continue

    # 3. Draw Sticky Notes & Section Headings
    note_font = _load_font(max(12, int(15 * eff_scale)), bold=False)
    head_font = _load_font(max(18, int(30 * eff_scale)), bold=True)
    for n in render_notes:
        x0, y0 = tx(n["x"]), ty(n["y"])
        x1, y1 = tx(n["x"] + n["w"]), ty(n["y"] + n["h"])
        if n.get("kind") == "heading":
            col = _hex_to_rgba(n.get("color", "#e2e8f0"), 255)
            draw_main.text((x0, y0 + max(4, int(8 * eff_scale))), (n.get("text") or "").strip()[:160], fill=col, font=head_font)
            line_y = y1 - max(4, int(8 * eff_scale))
            draw_main.line([(x0, line_y), (x1, line_y)], fill=(col[0], col[1], col[2], 140), width=max(2, int(2.5 * eff_scale)))
            continue
        bg = _hex_to_rgba(n.get("color", "#f0b93a"), 245)
        draw_main.rounded_rectangle([x0, y0, x1, y1], radius=max(4, int(12 * eff_scale)), fill=bg, outline=(0, 0, 0, 70), width=max(1, int(2 * eff_scale)))
        text = (n.get("text") or "").strip()[:800]
        pad = int(16 * eff_scale)
        inner_w = max(10, x1 - x0 - pad * 2)
        lines = _wrap_text(draw_main, text, note_font, inner_w)
        line_h = getattr(note_font, "size", 12) + max(4, int(6 * eff_scale))
        max_lines = max(1, (y1 - y0 - pad * 2) // max(1, line_h))
        if len(lines) > max_lines:  # clip to the note box like the UI does
            lines = lines[:max_lines]
            lines[-1] = _fit_line(draw_main, lines[-1] + "…", note_font, inner_w)
        for li, line in enumerate(lines):
            draw_main.text((x0 + pad, y0 + pad + li * line_h), line, fill=(24, 26, 32, 255), font=note_font)

    # 4. Compact ID labels (agent views): small corner tags that never hide titles or images.
    if labels:
        lab_font = _load_font(10, bold=True)

        def tag(x: int, y: int, text: str, color=(255, 255, 255, 255), anchor_right: bool = False):
            tw = draw_main.textlength(text, font=lab_font)
            x0 = x - tw - 8 if anchor_right else x
            draw_main.rounded_rectangle([x0, y, x0 + tw + 8, y + 15], radius=3, fill=(10, 11, 15, 195))
            draw_main.text((x0 + 4, y + 1), text, fill=color, font=lab_font)

        for it in sorted_items:
            iw_px, ih_px = ts(it["w"]), ts(it["h"])
            if iw_px >= 64 and ih_px >= 22:
                if iw_px >= 110 and ih_px >= 48:
                    tag(min(out_w - 2, tx(it["x"] + it["w"]) - 3), max(2, ty(it["y"] + it["h"]) - 18), it["id"], (245, 247, 252, 255), True)
                else:
                    tag(max(2, tx(it["x"]) + 3), max(2, ty(it["y"]) + 3), it["id"])
        for n in render_notes:
            if ts(n["w"]) >= 80:
                tag(min(out_w - 2, tx(n["x"] + n["w"])), max(2, ty(n["y"]) - 16), n["id"], (250, 220, 120, 255), True)
        for f in render_frames:
            tag(max(2, tx(f["x"] + f["w"])), max(2, ty(f["y"]) - 20), f["id"], (140, 200, 255, 255), True)

    out = io.BytesIO()
    canvas.save(out, format="PNG", compress_level=6)
    return out.getvalue()


def _paste_clipped(canvas: Image.Image, im: Image.Image, px: int, py: int) -> None:
    """alpha_composite that tolerates images hanging off the canvas edge (region views)."""
    cw, ch = canvas.size
    sx, sy = max(0, -px), max(0, -py)
    ex, ey = min(im.width, cw - px), min(im.height, ch - py)
    if ex <= sx or ey <= sy:
        return
    canvas.alpha_composite(im, (px + sx, py + sy), (sx, sy, ex, ey))


def _draw_sheet_cell(sheet: Image.Image, draw: ImageDraw.ImageDraw, a: dict, assets_dir: Path,
                     x: int, y: int, cell: int, font, small_font, meta: bool) -> None:
    lab_h = 34 if meta else 20
    dom_colors = []
    drawn = False
    try:
        im = _open_scaled(a, assets_dir, cell, cell)
        if im is not None:
            im = im.convert("RGB")
            if meta:
                dom_colors = extract_dominant_colors(im, count=3)
            im.thumbnail((cell, cell), Image.Resampling.LANCZOS)
            sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
            drawn = True
    except Exception:
        pass
    if not drawn:
        draw.rectangle([x + 2, y + 2, x + cell - 2, y + cell - 2], fill=(28, 20, 26), outline=(120, 52, 62), width=1)
        msg = "dosya eksik"
        mw = draw.textlength(msg, font=small_font)
        draw.text((x + (cell - mw) // 2, y + cell // 2 - 6), msg, fill=(210, 140, 150), font=small_font)
    draw.rectangle([x, y + cell, x + cell, y + cell + lab_h], fill=(24, 26, 36))
    aspect = _aspect_label(a.get("width") or 0, a.get("height") or 0) if meta else ""
    if meta and aspect:
        aw = draw.textlength(aspect, font=small_font)
        draw.text((x + cell - aw - 5, y + cell + 3), aspect, fill=(148, 163, 184), font=small_font)
        id_txt = _fit_line(draw, a["id"], font, max(20, cell - int(aw) - 14))
    else:
        id_txt = _fit_line(draw, a["id"], font, cell - 8)
    draw.text((x + 4, y + cell + 3), id_txt, fill=(235, 238, 245), font=font)
    if meta:
        bar_y0, bar_y1 = y + cell + 21, y + cell + 30
        if dom_colors:
            bw = (cell - 8) / float(len(dom_colors))
            for ci, c in enumerate(dom_colors):
                bx0 = int(round(x + 4 + ci * bw))
                bx1 = int(round(x + 4 + (ci + 1) * bw))
                draw.rectangle([bx0, bar_y0, bx1, bar_y1], fill=tuple(c["rgb"]))


def render_contact_sheet(
    assets: list[dict],
    assets_dir: Path,
    cell: int = 200,
    max_w: int = 1000,
    meta: bool = False,
    cols: Optional[int] = None,
) -> bytes:
    """Grid of thumbnails, each stamped with its asset id (and optional ratio + 3-color bar)."""
    gap = 8 if meta else 6
    lab_h = 34 if meta else 20
    if cols is None:
        cols = min(5, len(assets) or 1) if cell >= 260 else max(1, min(len(assets) or 1, max_w // (cell + gap)))
    else:
        cols = max(1, min(len(assets) or 1, cols))
    rows = max(1, -(-len(assets) // cols))
    W, H = cols * (cell + gap) + gap, rows * (cell + lab_h + gap) + gap
    sheet = Image.new("RGB", (W, H), (12, 13, 18))
    draw = ImageDraw.Draw(sheet)
    font = _load_font(12, bold=True)
    small_font = _load_font(11, bold=False)
    for i, a in enumerate(assets):
        x = gap + (i % cols) * (cell + gap)
        y = gap + (i // cols) * (cell + lab_h + gap)
        _draw_sheet_cell(sheet, draw, a, assets_dir, x, y, cell, font, small_font, meta)
    out = io.BytesIO()
    sheet.save(out, format="PNG", compress_level=6)
    return out.getvalue()


_FB_COLORS = {"approve": (22, 163, 74), "reject": (220, 38, 38), "star": (234, 179, 8)}
_FB_WORDS = {"approve": "beğenildi", "reject": "beğenilmedi", "star": "yıldızlı", "": "işaretsiz"}


def _draw_fb_mark(draw: ImageDraw.ImageDraw, x: int, y: int, size: int, fb: str) -> None:
    """Badge with a tick / cross / star drawn from lines (no dependency on font glyphs)."""
    col = _FB_COLORS.get(fb)
    if not col:
        return
    draw.rounded_rectangle([x, y, x + size, y + size], radius=max(4, size // 4), fill=col + (235,))
    p = size / 100.0
    lw = max(2, int(size * 0.11))
    if fb == "approve":
        draw.line([(x + 24 * p, y + 54 * p), (x + 43 * p, y + 72 * p), (x + 77 * p, y + 30 * p)], fill=(255, 255, 255), width=lw, joint="curve")
    elif fb == "reject":
        draw.line([(x + 28 * p, y + 28 * p), (x + 72 * p, y + 72 * p)], fill=(255, 255, 255), width=lw)
        draw.line([(x + 72 * p, y + 28 * p), (x + 28 * p, y + 72 * p)], fill=(255, 255, 255), width=lw)
    else:
        cx, cy, r1, r2 = x + 50 * p, y + 53 * p, 30 * p, 13 * p
        pts = []
        for k in range(10):
            ang = -math.pi / 2 + k * math.pi / 5
            r = r1 if k % 2 == 0 else r2
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        draw.polygon(pts, fill=(24, 24, 24))


def render_item_sheet(
    entries: list[dict],
    assets_dir: Path,
    cell: int = 240,
    cols: int = 5,
    title: str = "",
) -> bytes:
    """Contact sheet of board ITEMS (not library assets). Each entry:
    {asset, item_id, frame_title, feedback, note}. Under every picture: item id, mark and frame name."""
    gap, lab_h = 8, 56
    head_h = 30 if title else 0
    cols = max(1, min(cols, len(entries) or 1))
    rows = max(1, -(-len(entries) // cols))
    W = cols * (cell + gap) + gap
    H = head_h + rows * (cell + lab_h + gap) + gap
    sheet = Image.new("RGB", (max(240, W), max(120, H)), (12, 13, 18))
    draw = ImageDraw.Draw(sheet)
    font = _load_font(12, bold=True)
    small = _load_font(11, bold=False)
    if title:
        draw.rounded_rectangle([gap, gap // 2, W - gap, head_h - 2], radius=6, fill=(28, 32, 46))
        draw.text((gap + 10, gap // 2 + 4), title, fill=(226, 232, 240), font=_load_font(14, bold=True))
    for i, e in enumerate(entries):
        x = gap + (i % cols) * (cell + gap)
        y = head_h + gap + (i // cols) * (cell + lab_h + gap)
        a, fb = e["asset"], (e.get("feedback") or "")
        try:
            im = _open_scaled(a, assets_dir, cell, cell)
            if im is not None:
                im = im.convert("RGB")
                im.thumbnail((cell, cell), Image.Resampling.LANCZOS)
                if fb == "reject":
                    im = Image.blend(im, Image.new("RGB", im.size, (12, 13, 18)), 0.45)
                sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
        except Exception:
            pass
        if a.get("kind") == "video":
            draw.rounded_rectangle([x + 4, y + 4, x + 52, y + 22], radius=4, fill=(10, 11, 15))
            draw.text((x + 9, y + 6), "VİDEO", fill=(147, 197, 253), font=small)
        elif a.get("animated"):
            draw.rounded_rectangle([x + 4, y + 4, x + 40, y + 22], radius=4, fill=(10, 11, 15))
            draw.text((x + 9, y + 6), "GIF", fill=(147, 197, 253), font=small)
        _draw_fb_mark(draw, x + cell - 30, y + 4, 26, fb)
        draw.rectangle([x, y + cell, x + cell, y + cell + lab_h], fill=(24, 26, 36))
        word = _FB_WORDS.get(fb, "")
        ww = int(draw.textlength(word, font=small))
        draw.text((x + cell - ww - 5, y + cell + 4), word, fill=_FB_COLORS.get(fb, (148, 163, 184)), font=small)
        draw.text((x + 4, y + cell + 3), _fit_line(draw, e["item_id"], font, max(20, cell - ww - 16)), fill=(235, 238, 245), font=font)
        draw.text((x + 4, y + cell + 20), _fit_line(draw, e.get("frame_title") or "çerçeve dışı", small, cell - 8),
                  fill=(140, 200, 255), font=small)
        note = (e.get("note") or a.get("title") or "").strip()
        if note:
            draw.text((x + 4, y + cell + 36), _fit_line(draw, note, small, cell - 8), fill=(148, 163, 184), font=small)
    out = io.BytesIO()
    sheet.save(out, format="PNG", compress_level=6)
    return out.getvalue()


def render_sectioned_contact_sheet(
    sections: list[tuple[str, list[dict]]],
    assets_dir: Path,
    cell: int = 220,
    meta: bool = True,
    cols: int = 5,
) -> bytes:
    """Combined sheet with query/section headers for multi-search or grouped previews."""
    gap, head_h = 8, 32
    lab_h = 34 if meta else 20
    cols = max(1, min(cols, max((len(items) for _, items in sections), default=1)))
    W = cols * (cell + gap) + gap
    H = gap
    for _, items in sections:
        rows = max(1, -(-len(items) // cols)) if items else 0
        H += head_h + rows * (cell + lab_h + gap) + gap
    sheet = Image.new("RGB", (max(240, W), max(120, H)), (12, 13, 18))
    draw = ImageDraw.Draw(sheet)
    hfont = _load_font(15, bold=True)
    font = _load_font(12, bold=True)
    small_font = _load_font(11, bold=False)
    cy = gap
    for title, items in sections:
        draw.rounded_rectangle([gap, cy, W - gap, cy + head_h - 4], radius=6, fill=(28, 32, 46))
        draw.text((gap + 10, cy + 6), f"{title} ({len(items)})", fill=(226, 232, 240), font=hfont)
        cy += head_h
        for i, a in enumerate(items):
            x = gap + (i % cols) * (cell + gap)
            y = cy + (i // cols) * (cell + lab_h + gap)
            _draw_sheet_cell(sheet, draw, a, assets_dir, x, y, cell, font, small_font, meta)
        rows = max(1, -(-len(items) // cols)) if items else 0
        cy += rows * (cell + lab_h + gap) + gap
    out = io.BytesIO()
    sheet.save(out, format="PNG", compress_level=6)
    return out.getvalue()


EXPORT_MARKER = ".refboard_export"


def _is_refboard_export(d: Path) -> bool:
    if (d / EXPORT_MARKER).exists():
        return True
    readme = d / "README.md"  # legacy exports created before the marker existed
    try:
        return readme.exists() and "Referans Paketi" in readme.read_text(encoding="utf-8")[:300]
    except Exception:
        return False


def _build_portable_manifest(
    project_name: str,
    project_description: str,
    board: dict,
    assets_by_id: dict[str, dict],
    asset_rel_paths: dict[str, str],
) -> dict:
    """Builds refboard.json for lossless portable folder & zip project packages."""
    assets_meta = {}
    for aid, rel in asset_rel_paths.items():
        a = assets_by_id.get(aid) or {}
        assets_meta[aid] = {
            "file": rel,
            "title": a.get("title", ""),
            "description": a.get("description", ""),
            "source_url": a.get("source_url", ""),
            "pin_id": a.get("pin_id", ""),
            "board_source": a.get("board_source", ""),
            "collection": a.get("collection", ""),
            "tags": list(a.get("tags") or []),
            "sha256": a.get("sha256", ""),
        }
    return {
        "format": "refboard-project",
        "format_version": 1,
        "project": {
            "name": project_name,
            "description": project_description or "",
        },
        "board": board,
        "assets": assets_meta,
    }


def export_project_folders(
    project_name: str,
    board: dict,
    assets_by_id: dict[str, dict],
    assets_dir: Path,
    export_root: Path,
    project_description: str = "",
) -> dict:
    """
    Exports each Frame of the board into a clean folder containing:
      - Copied full-res images (prefixed ANA_ / DESTEK_)
      - _pano_kolaj.png (PureRef-ready)
      - README.md (for Blender/Unity AI agents listing each image and 'bundan ne alıyorum' note)
      - refboard.json (lossless project manifest so the whole folder or zip can be re-imported)
    """
    base = _slugify(project_name)
    proj_dir = export_root / base
    if proj_dir.exists():
        # Only wipe folders RefBoard itself created. A user folder that merely has the
        # same name (e.g. D:/Projeler/Kirke) must never be deleted.
        if _is_refboard_export(proj_dir):
            shutil.rmtree(proj_dir)
        else:
            i = 1
            proj_dir = export_root / f"{base}_refboard"
            while proj_dir.exists() and not _is_refboard_export(proj_dir):
                i += 1
                proj_dir = export_root / f"{base}_refboard{i}"
            if proj_dir.exists():
                shutil.rmtree(proj_dir)
    proj_dir.mkdir(parents=True, exist_ok=True)
    (proj_dir / EXPORT_MARKER).write_text("RefBoard dışa aktarım klasörü (yeniden aktarımda yenilenir).\n", encoding="utf-8")

    frames = board.get("frames") or []
    items = board.get("items") or []

    assigned_item_ids: set[str] = set()
    summary_lines = [f"# {project_name} — Referans Paketi\n"]
    exported_frames = []
    asset_rel_paths: dict[str, str] = {}

    for idx, f in enumerate(frames, start=1):
        folder_name = f"{idx:02d}_{_slugify(f.get('title', f'bolum_{idx}'))}"
        f_dir = proj_dir / folder_name
        f_dir.mkdir(parents=True, exist_ok=True)

        f_items = [it for it in items if it["id"] not in assigned_item_ids and item_in_frame(it, f)]
        # Primary items first, then left-to-right
        f_items.sort(key=lambda it: (0 if it.get("is_primary") else 1, it.get("x", 0), it.get("y", 0)))

        md = [f"# {f.get('title', folder_name)}\n"]
        if f.get("subtitle"):
            md.append(f"> {f['subtitle']}\n")
        md.append("")

        copied = 0
        for j, it in enumerate(f_items, start=1):
            assigned_item_ids.add(it["id"])
            asset = assets_by_id.get(it.get("asset_id"))
            if not asset:
                continue
            src = assets_dir / asset["filename"]
            if not src.exists():
                continue
            prefix = "ANA" if it.get("is_primary") else "DESTEK"
            ext = src.suffix
            dst_name = f"{j:02d}_{prefix}_{asset['id'][:8]}{ext}"
            shutil.copy2(src, f_dir / dst_name)
            asset_rel_paths.setdefault(asset["id"], f"{folder_name}/{dst_name}")
            copied += 1
            note = (it.get("note") or asset.get("title") or "").strip()
            tags = ", ".join(it.get("tags") or [])
            md.append(f"- **{dst_name}** ({'Ana Referans' if it.get('is_primary') else 'Destek'}): {note or 'Not eklenmedi'}")
            if tags:
                md.append(f"  - Etiketler: {tags}")
            if asset.get("source_url"):
                md.append(f"  - Kaynak: {asset['source_url']}")

        (f_dir / "README.md").write_text("\n".join(md) + "\n", encoding="utf-8")

        if copied > 0:
            try:
                png_bytes = render_board_png(board, assets_by_id, assets_dir, frame_id=f["id"], max_dim=3200)
                (f_dir / "_pano_kolaj.png").write_bytes(png_bytes)
            except Exception:
                pass

        exported_frames.append({"folder": folder_name, "title": f.get("title"), "count": copied})
        summary_lines.append(f"- **{folder_name}/** — {copied} görsel")

    # Unassigned items on canvas
    unassigned = [it for it in items if it["id"] not in assigned_item_ids]
    if unassigned:
        u_dir = proj_dir / "00_Genel_Serbest"
        u_dir.mkdir(parents=True, exist_ok=True)
        for j, it in enumerate(unassigned, start=1):
            asset = assets_by_id.get(it.get("asset_id"))
            if not asset:
                continue
            src = assets_dir / asset["filename"]
            if src.exists():
                dst_name = f"{j:02d}_{asset['id'][:8]}{src.suffix}"
                shutil.copy2(src, u_dir / dst_name)
                asset_rel_paths.setdefault(asset["id"], f"00_Genel_Serbest/{dst_name}")
        summary_lines.append(f"- **00_Genel_Serbest/** — {len(unassigned)} görsel")

    # Ensure every asset used in board (even duplicate placements) is mapped
    for it in items:
        aid = it.get("asset_id")
        if aid and aid not in asset_rel_paths and aid in assets_by_id:
            src = assets_dir / assets_by_id[aid]["filename"]
            if src.exists():
                extra_dir = proj_dir / "_assets"
                extra_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, extra_dir / src.name)
                asset_rel_paths[aid] = f"_assets/{src.name}"

    manifest = _build_portable_manifest(project_name, project_description, board, assets_by_id, asset_rel_paths)
    (proj_dir / "refboard.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (proj_dir / "README.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return {
        "export_path": str(proj_dir),
        "frames": exported_frames,
        "unassigned_count": len(unassigned),
    }


def build_project_zip_bytes(
    project_name: str,
    project_description: str,
    board: dict,
    assets_by_id: dict[str, dict],
    assets_dir: Path,
) -> bytes:
    """Creates a portable .zip project package (images in folders + README.md + refboard.json)."""
    root = _slugify(project_name)
    frames = board.get("frames") or []
    items = board.get("items") or []
    assigned: set[str] = set()
    asset_rel_paths: dict[str, str] = {}
    summary = [f"# {project_name} — Referans Paketi\n"]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, f in enumerate(frames, start=1):
            folder_name = f"{idx:02d}_{_slugify(f.get('title', f'bolum_{idx}'))}"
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
                src = assets_dir / asset["filename"]
                if not src.exists():
                    continue
                prefix = "ANA" if it.get("is_primary") else "DESTEK"
                dst_name = f"{j:02d}_{prefix}_{asset['id'][:8]}{src.suffix}"
                rel = f"{folder_name}/{dst_name}"
                if asset["id"] not in asset_rel_paths:
                    asset_rel_paths[asset["id"]] = rel
                zf.write(src, f"{root}/{rel}")
                note = (it.get("note") or asset.get("title") or "").strip()
                md.append(f"- **{dst_name}** ({'Ana Referans' if it.get('is_primary') else 'Destek'}): {note or 'Not eklenmedi'}")
            zf.writestr(f"{root}/{folder_name}/README.md", "\n".join(md) + "\n")
            summary.append(f"- **{folder_name}/** — {len(f_items)} görsel")

        unassigned = [it for it in items if it["id"] not in assigned]
        if unassigned:
            for j, it in enumerate(unassigned, start=1):
                asset = assets_by_id.get(it.get("asset_id"))
                if not asset:
                    continue
                src = assets_dir / asset["filename"]
                if not src.exists():
                    continue
                rel = f"00_Genel_Serbest/{j:02d}_{asset['id'][:8]}{src.suffix}"
                if asset["id"] not in asset_rel_paths:
                    asset_rel_paths[asset["id"]] = rel
                zf.write(src, f"{root}/{rel}")
            summary.append(f"- **00_Genel_Serbest/** — {len(unassigned)} görsel")

        manifest = _build_portable_manifest(project_name, project_description, board, assets_by_id, asset_rel_paths)
        zf.writestr(f"{root}/refboard.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr(f"{root}/README.md", "\n".join(summary) + "\n")
    return buf.getvalue()


def export_frame_brief(
    project_name: str,
    board: dict,
    frame_id: str,
    assets_by_id: dict[str, dict],
    assets_dir: Path,
    out_dir: Path,
) -> dict:
    """Exports a self-contained single-frame agent brief (frame.png, brief.md, palette, full-res images)."""
    frames = board.get("frames") or []
    f = next((x for x in frames if x.get("id") == frame_id), None)
    if not f:
        raise ValueError(f"Çerçeve bulunamadı: {frame_id}")
    fmap = {fr["id"]: fr for fr in frames}
    out_dir.mkdir(parents=True, exist_ok=True)

    f_items = [it for it in (board.get("items") or []) if item_in_frame(it, f)]
    f_items.sort(key=lambda it: (0 if it.get("is_primary") else 1, it.get("y", 0), it.get("x", 0)))
    f_notes = [n for n in (board.get("notes") or []) if item_in_frame(n, f)]
    arrows = board.get("arrows") or []
    incoming = [a for a in arrows if a.get("to") == frame_id]
    outgoing = [a for a in arrows if a.get("from") == frame_id]

    png_bytes = render_board_png(board, assets_by_id, assets_dir, frame_id=frame_id, max_dim=3200, bg_color=(10, 11, 15, 255), labels=False)
    (out_dir / "frame.png").write_bytes(png_bytes)

    used_assets = [assets_by_id[it["asset_id"]] for it in f_items if it.get("asset_id") in assets_by_id]
    palette = extract_palette_from_assets(used_assets, assets_dir, count=6)

    md = [
        f"# {f.get('title', frame_id)} — Agent Brief",
        f"Proje: **{project_name}** (`{frame_id}`)",
        "",
    ]
    if f.get("subtitle"):
        md.extend([f"> {f['subtitle']}", ""])
    if palette:
        md.append("## Dominant Renk Paleti")
        md.append(", ".join(f"`{c['hex']}` ({round(c['pct']*100)}%)" for c in palette))
        md.append("")
    if incoming or outgoing:
        md.append("## Bağlantılar")
        for a in incoming:
            src_t = (fmap.get(a.get("from")) or {}).get("title", a.get("from"))
            md.append(f"- Gelen: **{src_t}** (`{a.get('from')}`) {('— ' + a['label']) if a.get('label') else ''}")
        for a in outgoing:
            dst_t = (fmap.get(a.get("to")) or {}).get("title", a.get("to"))
            md.append(f"- Giden: **{dst_t}** (`{a.get('to')}`) {('— ' + a['label']) if a.get('label') else ''}")
        md.append("")
    if f_notes:
        md.append("## Notlar")
        for n in f_notes:
            md.append(f"- {(n.get('text') or '').strip()}")
        md.append("")

    n_like = sum(1 for it in f_items if it.get("feedback") == "approve")
    n_dis = sum(1 for it in f_items if it.get("feedback") == "reject")
    if n_like or n_dis:
        md.append(f"**Kullanıcı geri bildirimi:** {n_like} beğenildi, {n_dis} beğenilmedi, "
                  f"{len(f_items) - n_like - n_dis} işaretsiz. Beğenilenleri esas al, beğenilmeyenlerden kaçın.\n")
    md.append("## Referans Görseller")
    files_copied = []
    for j, it in enumerate(f_items, start=1):
        asset = assets_by_id.get(it.get("asset_id"))
        if not asset:
            continue
        src = assets_dir / asset["filename"]
        if not src.exists():
            continue
        prefix = "ANA" if it.get("is_primary") else "REF"
        dst_name = f"{j:02d}_{prefix}_{asset['id'][:8]}{src.suffix}"
        shutil.copy2(src, out_dir / dst_name)
        files_copied.append(dst_name)
        flags = []
        if it.get("is_primary"):
            flags.append("ANA REFERANS")
        if it.get("grayscale"):
            flags.append("gri")
        if it.get("flip_x"):
            flags.append("yatay çevrik")
        if it.get("feedback"):
            flags.append({"approve": "BEĞENİLDİ", "reject": "BEĞENİLMEDİ", "star": "yıldızlı"}.get(it["feedback"], it["feedback"]))
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        note = (it.get("note") or asset.get("title") or "").strip()
        md.append(f"- **{dst_name}**{flag_str} (`{asset['width']}x{asset['height']}`): {note or 'Not yok'}")
        if asset.get("source_url"):
            md.append(f"  - Kaynak: {asset['source_url']}")

    brief_path = out_dir / "brief.md"
    brief_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    return {
        "out_dir": str(out_dir),
        "brief_path": str(brief_path),
        "frame_png": str(out_dir / "frame.png"),
        "image_count": len(files_copied),
        "palette": palette,
    }
