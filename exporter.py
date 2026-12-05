"""
Moodboard PNG & Sorted Folder Exporter for RefBoard.
- Exports full board or single frame as a crisp high-res PNG collage (PureRef-ready)
- Exports frames into clean numbered folders + Markdown reference sheets for Blender/Unity agents
"""
from __future__ import annotations

import io
import math
import re
import shutil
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

    # 1b. Arrows between frames (same edge-to-edge routing as the UI, straight segments)
    fmap = {f["id"]: f for f in (render_frames_for_arrows if region else render_frames)}
    arrow_col = (96, 165, 250, 200)
    for arr in render_arrows:
        a, b = fmap.get(arr.get("from")), fmap.get(arr.get("to"))
        if not a or not b:
            continue
        ax, ay = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
        bx, by = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
        dx, dy = bx - ax, by - ay
        if abs(dx) >= abs(dy):
            x1, y1, x2, y2 = (a["x"] + a["w"], ay, b["x"], by) if dx >= 0 else (a["x"], ay, b["x"] + b["w"], by)
        else:
            x1, y1, x2, y2 = (ax, a["y"] + a["h"], bx, b["y"]) if dy >= 0 else (ax, a["y"], bx, b["y"] + b["h"])
        p1, p2 = (tx(x1), ty(y1)), (tx(x2), ty(y2))
        draw.line([p1, p2], fill=arrow_col, width=max(2, int(3 * eff_scale)))
        ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
        hl = max(8, int(16 * eff_scale))
        draw.polygon([
            p2,
            (p2[0] - hl * math.cos(ang - 0.45), p2[1] - hl * math.sin(ang - 0.45)),
            (p2[0] - hl * math.cos(ang + 0.45), p2[1] - hl * math.sin(ang + 0.45)),
        ], fill=arrow_col)
        if arr.get("label"):
            mx, my = (p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2
            lbl = str(arr["label"])
            tw = draw.textlength(lbl, font=sub_font)
            th = getattr(sub_font, "size", 12)
            pad = max(3, int(5 * eff_scale))
            draw.rounded_rectangle([mx - tw / 2 - pad, my - th / 2 - pad, mx + tw / 2 + pad, my + th / 2 + pad],
                                   radius=pad, fill=(15, 17, 24, 230))
            draw.text((mx - tw / 2, my - th / 2 - 1), lbl, fill=(200, 215, 240, 255), font=sub_font)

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

            caption = (it.get("note") or "").strip()
            if caption:
                cap_h = max(18, int(26 * eff_scale))
                draw_main.rectangle([px, py + h_px, px + w_px, py + h_px + cap_h], fill=(22, 24, 32, 235))
                draw_main.text((px + 6, py + h_px + 4), _fit_line(draw_main, caption, cap_font, max(10, w_px - 12)),
                               fill=(235, 238, 245, 255), font=cap_font)
        except Exception:
            continue

    # 3. Draw Sticky Notes
    note_font = _load_font(max(12, int(15 * eff_scale)), bold=False)
    for n in render_notes:
        x0, y0 = tx(n["x"]), ty(n["y"])
        x1, y1 = tx(n["x"] + n["w"]), ty(n["y"] + n["h"])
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

    # 4. Id labels (agent views): small dark tags, only where there is room for them.
    if labels:
        lab_font = _load_font(13, bold=True)

        def tag(x: int, y: int, text: str, color=(255, 255, 255, 255), anchor_right: bool = False):
            tw = draw_main.textlength(text, font=lab_font)
            x0 = x - tw - 10 if anchor_right else x
            draw_main.rounded_rectangle([x0, y, x0 + tw + 10, y + 19], radius=5, fill=(10, 11, 15, 215))
            draw_main.text((x0 + 5, y + 1), text, fill=color, font=lab_font)

        for it in sorted_items:
            if ts(it["w"]) >= 70 and ts(it["h"]) >= 26:
                tag(max(2, tx(it["x"]) + 4), max(2, ty(it["y"]) + 4), it["id"])
        for n in render_notes:
            if ts(n["w"]) >= 90:
                tag(min(out_w - 2, tx(n["x"] + n["w"]) - 4), max(2, ty(n["y"]) + 4), n["id"], (250, 220, 120, 255), True)
        for f in render_frames:
            tag(max(2, tx(f["x"] + f["w"])), max(2, ty(f["y"]) - 26), f["id"], (140, 200, 255, 255), True)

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


def render_contact_sheet(assets: list[dict], assets_dir: Path, cell: int = 200, max_w: int = 1000) -> bytes:
    """Grid of thumbnails, each stamped with its asset id — lets an agent see many
    candidate images in ONE small image instead of opening them one by one."""
    gap, lab_h = 6, 20
    cols = max(1, min(len(assets) or 1, max_w // (cell + gap)))
    rows = max(1, -(-len(assets) // cols))
    W, H = cols * (cell + gap) + gap, rows * (cell + lab_h + gap) + gap
    sheet = Image.new("RGB", (W, H), (12, 13, 18))
    draw = ImageDraw.Draw(sheet)
    font = _load_font(12, bold=True)
    for i, a in enumerate(assets):
        x = gap + (i % cols) * (cell + gap)
        y = gap + (i // cols) * (cell + lab_h + gap)
        try:
            im = _open_scaled(a, assets_dir, cell, cell)
            if im is not None:
                im = im.convert("RGB")
                im.thumbnail((cell, cell), Image.Resampling.LANCZOS)
                sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
        except Exception:
            pass
        draw.rectangle([x, y + cell, x + cell, y + cell + lab_h], fill=(28, 30, 40))
        draw.text((x + 4, y + cell + 3), _fit_line(draw, a["id"], font, cell - 8), fill=(235, 238, 245), font=font)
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


def export_project_folders(
    project_name: str,
    board: dict,
    assets_by_id: dict[str, dict],
    assets_dir: Path,
    export_root: Path,
) -> dict:
    """
    Exports each Frame of the board into a clean folder containing:
      - Copied full-res images (prefixed ANA_ / DESTEK_)
      - frame_collage.png (PureRef-ready)
      - README.md (for Blender/Unity AI agents listing each image and 'bundan ne alıyorum' note)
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
                shutil.copy2(src, u_dir / f"{j:02d}_{asset['id'][:8]}{src.suffix}")
        summary_lines.append(f"- **00_Genel_Serbest/** — {len(unassigned)} görsel")

    (proj_dir / "README.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return {
        "export_path": str(proj_dir),
        "frames": exported_frames,
        "unassigned_count": len(unassigned),
    }
