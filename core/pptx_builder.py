"""Build editable 16:9 PowerPoint (.pptx) decks formatted for vMix chroma-key."""

import base64
import io
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.util import Inches, Pt

from core.overlay_assets import ensure_overlays, render_overlay_bytes
from core.template_pptx import clone_template_slide_decor, delete_slide

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

WHITE = RGBColor(255, 255, 255)
GOLD_LIGHT = RGBColor(246, 218, 138)
SOFT_GRAY = RGBColor(225, 228, 234)


def _hex_to_rgb(hex_color: str) -> RGBColor:
    cleaned = (hex_color or "#00B050").strip().lstrip("#")
    if len(cleaned) != 6:
        return RGBColor(0, 176, 80)
    return RGBColor(int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _set_bg(slide, rgb: RGBColor):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = rgb


def _add_overlay(slide, png_source):
    if isinstance(png_source, (bytes, bytearray)):
        slide.shapes.add_picture(io.BytesIO(png_source), Inches(0), Inches(0), width=SLIDE_W, height=SLIDE_H)
    else:
        slide.shapes.add_picture(str(png_source), Inches(0), Inches(0), width=SLIDE_W, height=SLIDE_H)


def _apply_run_shadow(run):
    """Add a subtle dark drop shadow to a text run for legibility over photo backgrounds."""
    rPr = run._r.get_or_add_rPr()
    shdw = parse_xml(
        '<a:effectLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:outerShdw blurRad="38100" dist="25400" dir="2700000" algn="tl">'
        '<a:srgbClr val="000000"><a:alpha val="70000"/></a:srgbClr>'
        '</a:outerShdw></a:effectLst>'
    )
    rPr.append(shdw)


def _choose_font_size(text: str, layout: str, default_pt: int) -> int:
    length = len(text or "")
    lines = (text or "").count("\n") + 1
    if layout in ("full_ribbon", "full_plain"):
        cap_ratio = (default_pt / 40.0) ** 1.5
        eff_len = length * cap_ratio
        if eff_len > 700 or lines > 11:
            return max(28, int(default_pt * 0.78))
        if eff_len > 520 or lines > 9:
            return max(32, int(default_pt * 0.88))
        return default_pt
    if layout in ("right_ribbon", "right_plain", "left_ribbon", "left_plain"):
        # Approximate character capacity scales inversely with font size
        cap_ratio = (default_pt / 32.0) ** 1.6
        eff_len = length * cap_ratio
        if eff_len > 520 or lines > 11:
            return max(24, int(default_pt * 0.74))
        if eff_len > 380 or lines > 9:
            return max(26, int(default_pt * 0.84))
        if eff_len > 290 or lines > 7:
            return max(28, int(default_pt * 0.92))
        return default_pt
    # Lower third (height ~1.75 in)
    cap_ratio = (default_pt / 32.0) ** 1.5
    eff_len = length * cap_ratio
    if eff_len > 230 or lines > 4:
        return max(24, int(default_pt * 0.72))
    if eff_len > 165 or lines > 3:
        return max(26, int(default_pt * 0.84))
    return default_pt


def _add_textbox(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    font_size: int = 32,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    color: RGBColor = WHITE,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.MIDDLE,
    font_name: str = "Calibri",
    line_spacing: float = 1.18,
    shadow: bool = False,
):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.08)
    tf.margin_right = Inches(0.08)
    tf.margin_top = Inches(0.04)
    tf.margin_bottom = Inches(0.04)

    lines = (text or "").split("\n")
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        run = p.add_run()
        run.text = line
        run.font.name = font_name
        run.font.size = Pt(font_size)
        run.font.bold = bold
        run.font.italic = italic
        run.font.underline = underline
        run.font.color.rgb = color
        if shadow:
            _apply_run_shadow(run)
    return box


ALIGN_MAP = {
    "left": PP_ALIGN.LEFT,
    "center": PP_ALIGN.CENTER,
    "right": PP_ALIGN.RIGHT,
    "justify": PP_ALIGN.JUSTIFY,
}

VALIGN_MAP = {
    "top": MSO_ANCHOR.TOP,
    "middle": MSO_ANCHOR.MIDDLE,
    "bottom": MSO_ANCHOR.BOTTOM,
}


def _resolve_align(align_str: str | None, default_align):
    if not align_str:
        return default_align
    return ALIGN_MAP.get(align_str.lower().strip(), default_align)


def _resolve_valign(valign_str: str | None, default_valign):
    if not valign_str:
        return default_valign
    return VALIGN_MAP.get(valign_str.lower().strip(), default_valign)


def _resolve_box_key(item: Dict[str, Any], key: str, left: float, top: float, width: float, height: float):
    box = item.get(key)
    if isinstance(box, dict) and all(k in box for k in ("x", "y", "w", "h")):
        try:
            x = max(0.0, min(95.0, float(box["x"])))
            y = max(0.0, min(95.0, float(box["y"])))
            w = max(8.0, min(100.0 - x, float(box["w"])))
            h = max(4.0, min(100.0 - y, float(box["h"])))
            return (13.333 * x / 100.0, 7.5 * y / 100.0, 13.333 * w / 100.0, 7.5 * h / 100.0)
        except Exception:
            pass
    return (left, top, width, height)


def _resolve_box(item: Dict[str, Any], left: float, top: float, width: float, height: float):
    return _resolve_box_key(item, "box", left, top, width, height)


def _fit_ribbon_pt(title: str, base_pt: int) -> int:
    """Auto-adjust ribbon title size to fit nicely without getting too small."""
    n = len((title or "").strip())
    if n <= 16:
        return max(24, base_pt)
    if n <= 22:
        return max(24, base_pt - 4)
    if n <= 30:
        return max(22, base_pt - 7)
    return max(20, base_pt - 10)


def _add_kolekte_table(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    body: str,
    font_size: int = 55,
    font_name: str = "Calibri",
    text_color: RGBColor = WHITE,
    accent_color: RGBColor = GOLD_LIGHT,
    is_light_panel: bool = False,
):
    """Render Kolekte dan Sumbangan as a bold, large native PowerPoint 2-column table."""
    raw_lines = [ln.strip() for ln in (body or "").split("\n") if ln.strip()]
    if not raw_lines:
        return
    num_rows = len(raw_lines)
    if font_size != 55:
        table_pt = font_size
    else:
        table_pt = 55 if num_rows <= 4 else (46 if num_rows <= 6 else (38 if num_rows <= 8 else 32))
    tbl_h = min(height, max(2.8, num_rows * 1.05 + 0.25))
    tbl_shape = slide.shapes.add_table(num_rows, 2, Inches(left), Inches(top), Inches(width), Inches(tbl_h))
    tbl = tbl_shape.table
    # Right-align currency values (Rp ...), left-align text names (KTM, Mangunan, Pandansari Utara)
    is_currency_table = any("\t" in ln and ln.split("\t", 1)[1].strip().lower().startswith("rp") for ln in raw_lines)
    tbl.columns[0].width = Inches(width * (0.64 if is_currency_table else 0.44))
    tbl.columns[1].width = Inches(width * (0.36 if is_currency_table else 0.56))
    val_align = PP_ALIGN.RIGHT if is_currency_table else PP_ALIGN.LEFT

    row_bg_a = RGBColor(238, 234, 224) if is_light_panel else RGBColor(32, 36, 42)
    row_bg_b = RGBColor(248, 245, 238) if is_light_panel else RGBColor(22, 25, 30)
    hdr_bg = RGBColor(225, 212, 182) if is_light_panel else RGBColor(52, 44, 28)

    for r_idx, line in enumerate(raw_lines):
        if "\t" in line:
            label, val = line.split("\t", 1)
            c0 = tbl.cell(r_idx, 0)
            c1 = tbl.cell(r_idx, 1)
            bg_col = row_bg_a if r_idx % 2 == 0 else row_bg_b
            for cell, txt, al, is_bold, col in (
                (c0, label.strip(), PP_ALIGN.LEFT, False, text_color),
                (c1, val.strip(), val_align, True, accent_color),
            ):
                cell.fill.solid()
                cell.fill.fore_color.rgb = bg_col
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.margin_left = Inches(0.16)
                cell.margin_right = Inches(0.16)
                cell.margin_top = Inches(0.06)
                cell.margin_bottom = Inches(0.06)
                p = cell.text_frame.paragraphs[0]
                p.alignment = al
                run = p.add_run()
                run.text = txt
                run.font.name = font_name
                run.font.size = Pt(table_pt)
                run.font.bold = is_bold
                run.font.color.rgb = col
        else:
            # Sub-heading row merged across 2 columns (e.g. "Misa Sabtu 5 Desember...")
            c0 = tbl.cell(r_idx, 0)
            c1 = tbl.cell(r_idx, 1)
            c0.merge(c1)
            c0.fill.solid()
            c0.fill.fore_color.rgb = hdr_bg
            c0.vertical_anchor = MSO_ANCHOR.MIDDLE
            c0.margin_left = Inches(0.16)
            c0.margin_top = Inches(0.06)
            c0.margin_bottom = Inches(0.06)
            p = c0.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT
            run = p.add_run()
            run.text = line
            run.font.name = font_name
            run.font.size = Pt(max(18, table_pt - 2))
            run.font.bold = True
            run.font.color.rgb = accent_color


def _add_dialogue_textbox(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    font_size: int = 30,
    font_name: str = "Calibri",
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    text_color: RGBColor = WHITE,
    accent_color: RGBColor = GOLD_LIGHT,
    shadow: bool = False,
):
    """Render lines that may contain L/U/I prefixes with bold accent speaker markers."""
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.08)
    tf.margin_right = Inches(0.08)

    lines = (text or "").split("\n")
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = 1.22

        if "\t" in line:
            prefix, rest = line.split("\t", 1)
            r1 = p.add_run()
            r1.text = prefix.strip() + "   "
            r1.font.name = font_name
            r1.font.size = Pt(font_size)
            r1.font.bold = True
            r1.font.italic = italic
            r1.font.underline = underline
            r1.font.color.rgb = accent_color
            if shadow:
                _apply_run_shadow(r1)

            r2 = p.add_run()
            r2.text = rest.strip()
            r2.font.name = font_name
            r2.font.size = Pt(font_size)
            r2.font.bold = bold or (prefix.strip().upper() == "U")
            r2.font.italic = italic
            r2.font.underline = underline
            r2.font.color.rgb = text_color
            if shadow:
                _apply_run_shadow(r2)
        else:
            r = p.add_run()
            r.text = line
            r.font.name = font_name
            r.font.size = Pt(font_size)
            r.font.bold = bold
            r.font.italic = italic
            r.font.underline = underline
            r.font.color.rgb = text_color
            if shadow:
                _apply_run_shadow(r)
    return box


def _add_base64_image_centered(slide, b64_data: str, box_left: float, box_top: float, box_w: float, box_h: float):
    """Decode base64 PNG/JPG and place it proportionally centered inside the target box."""
    if "," in b64_data:
        b64_data = b64_data.split(",", 1)[1]
    raw = base64.b64decode(b64_data)
    with Image.open(io.BytesIO(raw)) as im:
        iw, ih = im.size
    if iw <= 0 or ih <= 0:
        return
    scale = min(box_w / iw, box_h / ih)
    disp_w = iw * scale
    disp_h = ih * scale
    left = box_left + (box_w - disp_w) / 2.0
    top = box_top + (box_h - disp_h) / 2.0
    slide.shapes.add_picture(io.BytesIO(raw), Inches(left), Inches(top), width=Inches(disp_w), height=Inches(disp_h))


def build_pptx(
    slides_data: List[Dict[str, Any]],
    assets_dir: Path,
    green_hex: str = "#00B050",
    font_name: str = "Calibri",
    font_sizes: Dict[str, int] | None = None,
    template_pptx_path: Path | None = None,
    template_map: Dict[str, int | None] | None = None,
    theme: Dict[str, Any] | None = None,
) -> bytes:
    """Build a complete .pptx file in memory and return its bytes."""
    overlays = ensure_overlays(assets_dir)
    green_rgb = _hex_to_rgb(green_hex)
    fs = font_sizes or {}
    pt_ribbon = int(fs.get("ribbon", 32))
    pt_body_right = int(fs.get("body_right", 40))
    pt_body_lower = int(fs.get("body_lower", 38))
    pt_big_title = int(fs.get("big_title", 68))

    th = theme or {}
    panel_hex = (th.get("panel_hex") or "#171A20").strip()
    ribbon_hex = (th.get("ribbon_hex") or "#C8161B").strip()
    text_hex = (th.get("text_hex") or "#FFFFFF").strip()
    accent_hex = (th.get("accent_hex") or "#F6DA8A").strip()
    text_shadow = bool(th.get("text_shadow", False))
    bg_image_b64 = (th.get("bg_image_b64") or "").strip()

    text_rgb = _hex_to_rgb(text_hex)
    accent_rgb = _hex_to_rgb(accent_hex)
    panel_rgb = _hex_to_rgb(panel_hex)
    is_light_panel = (0.299 * panel_rgb[0] + 0.587 * panel_rgb[1] + 0.114 * panel_rgb[2]) > 150

    custom_bg_im = None
    if bg_image_b64:
        try:
            raw_b64 = bg_image_b64.split(",", 1)[1] if "," in bg_image_b64 else bg_image_b64
            custom_bg_im = Image.open(io.BytesIO(base64.b64decode(raw_b64))).convert("RGBA")
        except Exception:
            custom_bg_im = None

    use_custom_overlay = (
        custom_bg_im is not None
        or panel_hex.upper() != "#171A20"
        or ribbon_hex.upper() != "#C8161B"
        or accent_hex.upper() != "#F6DA8A"
    )
    dynamic_overlay_cache: Dict[str, bytes] = {}

    use_tpl = bool(template_pptx_path and template_pptx_path.exists())
    tmap = template_map or {}
    orig_tpl_count = 0

    if use_tpl:
        prs = Presentation(str(template_pptx_path))
        orig_tpl_count = len(prs.slides)
        blank_layout = prs.slide_layouts[min(6, len(prs.slide_layouts) - 1)]
    else:
        prs = Presentation()
        prs.slide_width = SLIDE_W
        prs.slide_height = SLIDE_H
        blank_layout = prs.slide_layouts[6]

    def _apply_decor(slide, layout_key: str):
        """Apply Canva template slide if mapped, else dynamic themed or built-in overlay PNG."""
        if use_tpl and layout_key in tmap and tmap[layout_key] is not None:
            idx = int(tmap[layout_key])
            if 0 <= idx < orig_tpl_count:
                clone_template_slide_decor(prs.slides[idx], slide)
                return
        if use_custom_overlay:
            if layout_key not in dynamic_overlay_cache:
                dynamic_overlay_cache[layout_key] = render_overlay_bytes(
                    layout_key,
                    panel_hex=panel_hex,
                    ribbon_hex=ribbon_hex,
                    accent_hex=accent_hex,
                    bg_image=custom_bg_im,
                )
            _add_overlay(slide, dynamic_overlay_cache[layout_key])
            return
        if layout_key in overlays:
            _add_overlay(slide, overlays[layout_key])

    for item in slides_data:
        layout = item.get("layout", "right_plain")
        title = (item.get("title") or "").strip()
        subtitle = (item.get("subtitle") or "").strip()
        body = (item.get("body") or "").strip()
        image_b64 = item.get("image_b64") or ""
        qris_images = item.get("qris_images") or []

        slide = prs.slides.add_slide(blank_layout)
        _set_bg(slide, green_rgb)
        custom_pt = int(item["font_size"]) if item.get("font_size") else None
        slide_font = (item.get("font_name") or font_name or "Calibri").strip()
        is_bold = bool(item.get("bold", False))
        is_italic = bool(item.get("italic", False))
        is_underline = bool(item.get("underline", False))
        default_va = MSO_ANCHOR.TOP if layout in ("full_ribbon", "right_ribbon", "left_ribbon") else MSO_ANCHOR.MIDDLE
        va = _resolve_valign(item.get("valign"), default_va)

        if layout == "green":
            if use_tpl and tmap.get("green") is not None:
                idx = int(tmap["green"])
                if 0 <= idx < orig_tpl_count:
                    clone_template_slide_decor(prs.slides[idx], slide)
            continue

        if layout == "kolekte_table":
            _apply_decor(slide, "full_plain")
            if title:
                sx, sy, sw, sh = _resolve_box_key(item, "sub_box", 0.60, 0.25, 12.13, 0.95)
                sub_pt = int(item.get("sub_font_size") or 50)
                _add_textbox(
                    slide,
                    left=sx,
                    top=sy,
                    width=sw,
                    height=sh,
                    text=title.upper(),
                    font_size=sub_pt,
                    bold=True,
                    color=accent_rgb,
                    align=_resolve_align(item.get("align"), PP_ALIGN.CENTER),
                    valign=MSO_ANCHOR.MIDDLE,
                    font_name=slide_font,
                    shadow=text_shadow,
                )
            bx, by, bw, bh = _resolve_box(item, 0.55, 1.40, 12.23, 5.80)
            _add_kolekte_table(
                slide,
                left=bx,
                top=by,
                width=bw,
                height=bh,
                body=body,
                font_size=custom_pt or 55,
                font_name=slide_font,
                text_color=text_rgb,
                accent_color=accent_rgb,
                is_light_panel=is_light_panel,
            )
            continue

        if layout == "right_ribbon":
            _apply_decor(slide, "right_ribbon")
            if title:
                title_pt = int(item.get("ribbon_font_size") or _fit_ribbon_pt(title, pt_ribbon))
                rx, ry, rw, rh = _resolve_box_key(item, "ribbon_box", 5.12, 0.38, 3.85, 0.66)
                _add_textbox(slide, rx, ry, rw, rh, title.upper(), font_size=title_pt, bold=True, color=WHITE, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
            body_top = 1.32
            if subtitle:
                sx, sy, sw, sh = _resolve_box_key(item, "sub_box", 5.65, 1.22, 7.30, 0.65)
                sub_pt = int(item.get("sub_font_size") or max(22, int(pt_body_right * 0.65)))
                _add_textbox(slide, sx, sy, sw, sh, subtitle, font_size=sub_pt, italic=True, color=accent_rgb, align=_resolve_align(item.get("align"), PP_ALIGN.LEFT), valign=MSO_ANCHOR.TOP, font_name=slide_font, shadow=text_shadow)
                body_top = 1.92
            if body:
                pt = custom_pt or _choose_font_size(body, layout, pt_body_right)
                al = _resolve_align(item.get("align"), PP_ALIGN.LEFT)
                bx, by, bw, bh = _resolve_box(item, 5.65, body_top, 7.30, 7.15 - body_top)
                if "\t" in body:
                    _add_dialogue_textbox(slide, bx, by, bw, bh, body, font_size=pt, font_name=slide_font, align=al, valign=va, bold=is_bold, italic=is_italic, underline=is_underline, text_color=text_rgb, accent_color=accent_rgb, shadow=text_shadow)
                else:
                    _add_textbox(slide, bx, by, bw, bh, body, font_size=pt, bold=is_bold, italic=is_italic, underline=is_underline, color=text_rgb, align=al, valign=va, font_name=slide_font, line_spacing=1.20, shadow=text_shadow)

        elif layout == "right_plain":
            _apply_decor(slide, "right_plain")
            body_top = 0.45
            if title and not body:
                big_pt = custom_pt or (pt_big_title if len(title) <= 18 else max(42, int(pt_big_title * 0.78)))
                al = _resolve_align(item.get("align"), PP_ALIGN.CENTER)
                bx, by, bw, bh = _resolve_box(item, 5.65, 0.5, 7.30, 6.5)
                _add_textbox(slide, bx, by, bw, bh, title.upper(), font_size=big_pt, bold=True, color=accent_rgb, align=al, valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
            else:
                if title:
                    _add_textbox(slide, 5.65, 0.42, 7.30, 0.72, title, font_size=max(26, int(pt_body_right * 0.85)), bold=True, color=accent_rgb, align=_resolve_align(item.get("align"), PP_ALIGN.LEFT), valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
                    body_top = 1.25
                if body:
                    pt = custom_pt or _choose_font_size(body, layout, pt_body_right)
                    al = _resolve_align(item.get("align"), PP_ALIGN.LEFT)
                    bx, by, bw, bh = _resolve_box(item, 5.65, body_top, 7.30, 7.05 - body_top)
                    if "\t" in body:
                        _add_dialogue_textbox(slide, bx, by, bw, bh, body, font_size=pt, font_name=slide_font, align=al, valign=va, bold=is_bold, italic=is_italic, underline=is_underline, text_color=text_rgb, accent_color=accent_rgb, shadow=text_shadow)
                    else:
                        _add_textbox(slide, bx, by, bw, bh, body, font_size=pt, bold=is_bold, italic=is_italic, underline=is_underline, color=text_rgb, align=al, valign=va, font_name=slide_font, line_spacing=1.20, shadow=text_shadow)

        elif layout == "left_ribbon":
            _apply_decor(slide, "left_ribbon")
            if title:
                title_pt = int(item.get("ribbon_font_size") or _fit_ribbon_pt(title, pt_ribbon))
                rx, ry, rw, rh = _resolve_box_key(item, "ribbon_box", 0.80, 0.38, 3.85, 0.66)
                _add_textbox(slide, rx, ry, rw, rh, title.upper(), font_size=title_pt, bold=True, color=WHITE, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
            body_top = 1.32
            if subtitle:
                sx, sy, sw, sh = _resolve_box_key(item, "sub_box", 0.55, 1.22, 7.20, 0.65)
                sub_pt = int(item.get("sub_font_size") or max(22, int(pt_body_right * 0.65)))
                _add_textbox(slide, sx, sy, sw, sh, subtitle, font_size=sub_pt, italic=True, color=accent_rgb, align=_resolve_align(item.get("align"), PP_ALIGN.LEFT), valign=MSO_ANCHOR.TOP, font_name=slide_font, shadow=text_shadow)
                body_top = 1.92
            if body:
                pt = custom_pt or _choose_font_size(body, layout, pt_body_right)
                al = _resolve_align(item.get("align"), PP_ALIGN.LEFT)
                bx, by, bw, bh = _resolve_box(item, 0.55, body_top, 7.20, 7.15 - body_top)
                if "\t" in body:
                    _add_dialogue_textbox(slide, bx, by, bw, bh, body, font_size=pt, font_name=slide_font, align=al, valign=va, bold=is_bold, italic=is_italic, underline=is_underline, text_color=text_rgb, accent_color=accent_rgb, shadow=text_shadow)
                else:
                    _add_textbox(slide, bx, by, bw, bh, body, font_size=pt, bold=is_bold, italic=is_italic, underline=is_underline, color=text_rgb, align=al, valign=va, font_name=slide_font, line_spacing=1.20, shadow=text_shadow)

        elif layout == "left_plain":
            _apply_decor(slide, "left_plain")
            body_top = 0.45
            if title and not body:
                big_pt = custom_pt or (pt_big_title if len(title) <= 18 else max(42, int(pt_big_title * 0.78)))
                al = _resolve_align(item.get("align"), PP_ALIGN.CENTER)
                bx, by, bw, bh = _resolve_box(item, 0.55, 0.5, 7.20, 6.5)
                _add_textbox(slide, bx, by, bw, bh, title.upper(), font_size=big_pt, bold=True, color=accent_rgb, align=al, valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
            else:
                if title:
                    sx, sy, sw, sh = _resolve_box_key(item, "sub_box", 0.55, 0.42, 7.20, 0.72)
                    sub_pt = int(item.get("sub_font_size") or max(26, int(pt_body_right * 0.85)))
                    _add_textbox(slide, sx, sy, sw, sh, title, font_size=sub_pt, bold=True, color=accent_rgb, align=_resolve_align(item.get("align"), PP_ALIGN.LEFT), valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
                    body_top = 1.25
                if body:
                    pt = custom_pt or _choose_font_size(body, layout, pt_body_right)
                    al = _resolve_align(item.get("align"), PP_ALIGN.LEFT)
                    bx, by, bw, bh = _resolve_box(item, 0.55, body_top, 7.20, 7.05 - body_top)
                    if "\t" in body:
                        _add_dialogue_textbox(slide, bx, by, bw, bh, body, font_size=pt, font_name=slide_font, align=al, valign=va, bold=is_bold, italic=is_italic, underline=is_underline, text_color=text_rgb, accent_color=accent_rgb, shadow=text_shadow)
                    else:
                        _add_textbox(slide, bx, by, bw, bh, body, font_size=pt, bold=is_bold, italic=is_italic, underline=is_underline, color=text_rgb, align=al, valign=va, font_name=slide_font, line_spacing=1.20, shadow=text_shadow)

        elif layout == "lower_ribbon":
            _apply_decor(slide, "lower_ribbon")
            if title:
                title_pt = int(item.get("ribbon_font_size") or _fit_ribbon_pt(title, pt_ribbon))
                rx, ry, rw, rh = _resolve_box_key(item, "ribbon_box", 0.80, 4.76, 3.90, 0.66)
                _add_textbox(slide, rx, ry, rw, rh, title.upper(), font_size=title_pt, bold=True, color=WHITE, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
            if body:
                pt = custom_pt or _choose_font_size(body, layout, pt_body_lower)
                al = _resolve_align(item.get("align"), PP_ALIGN.LEFT if "\t" in body else PP_ALIGN.CENTER)
                bx, by, bw, bh = _resolve_box(item, 0.80, 5.52, 11.75, 1.80)
                if "\t" in body:
                    _add_dialogue_textbox(slide, bx, by, bw, bh, body, font_size=pt, font_name=slide_font, align=al, valign=va, bold=is_bold, italic=is_italic, underline=is_underline, text_color=text_rgb, accent_color=accent_rgb, shadow=text_shadow)
                else:
                    _add_textbox(slide, bx, by, bw, bh, body, font_size=pt, bold=is_bold, italic=is_italic, underline=is_underline, color=text_rgb, align=al, valign=va, font_name=slide_font, line_spacing=1.15, shadow=text_shadow)

        elif layout == "lower_plain":
            _apply_decor(slide, "lower_plain")
            if title and not body:
                big_pt = custom_pt or (pt_big_title if len(title) <= 20 else max(44, int(pt_big_title * 0.78)))
                al = _resolve_align(item.get("align"), PP_ALIGN.CENTER)
                bx, by, bw, bh = _resolve_box(item, 0.60, 5.20, 12.13, 2.12)
                _add_textbox(slide, bx, by, bw, bh, title.upper(), font_size=big_pt, bold=True, color=text_rgb, align=al, valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
            elif body:
                pt = custom_pt or _choose_font_size(body, layout, pt_body_lower)
                al = _resolve_align(item.get("align"), PP_ALIGN.CENTER)
                bx, by, bw, bh = _resolve_box(item, 0.70, 5.20, 11.93, 2.12)
                _add_textbox(slide, bx, by, bw, bh, body, font_size=pt, bold=is_bold, italic=is_italic, underline=is_underline, color=text_rgb, align=al, valign=va, font_name=slide_font, line_spacing=1.18, shadow=text_shadow)

        elif layout == "full_ribbon":
            _apply_decor(slide, "full_ribbon")
            if title:
                title_pt = int(item.get("ribbon_font_size") or _fit_ribbon_pt(title, pt_ribbon))
                rx, ry, rw, rh = _resolve_box_key(item, "ribbon_box", 0.80, 0.38, 3.95, 0.66)
                _add_textbox(slide, rx, ry, rw, rh, title.upper(), font_size=title_pt, bold=True, color=WHITE, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
            body_top = 1.32
            if subtitle:
                sx, sy, sw, sh = _resolve_box_key(item, "sub_box", 0.70, 1.24, 11.93, 0.62)
                sub_pt = int(item.get("sub_font_size") or max(24, int(pt_body_right * 0.68)))
                _add_textbox(slide, sx, sy, sw, sh, subtitle, font_size=sub_pt, italic=True, color=accent_rgb, align=_resolve_align(item.get("align"), PP_ALIGN.LEFT), valign=MSO_ANCHOR.TOP, font_name=slide_font, shadow=text_shadow)
                body_top = 1.92
            if body:
                pt = custom_pt or _choose_font_size(body, layout, pt_body_right)
                al = _resolve_align(item.get("align"), PP_ALIGN.LEFT)
                bx, by, bw, bh = _resolve_box(item, 0.70, body_top, 11.93, 7.10 - body_top)
                if "\t" in body:
                    _add_dialogue_textbox(slide, bx, by, bw, bh, body, font_size=pt, font_name=slide_font, align=al, valign=va, bold=is_bold, italic=is_italic, underline=is_underline, text_color=text_rgb, accent_color=accent_rgb, shadow=text_shadow)
                else:
                    _add_textbox(slide, bx, by, bw, bh, body, font_size=pt, bold=is_bold, italic=is_italic, underline=is_underline, color=text_rgb, align=al, valign=va, font_name=slide_font, line_spacing=1.22, shadow=text_shadow)

        elif layout == "full_plain":
            _apply_decor(slide, "full_plain")
            body_top = 0.45
            if title and not body:
                big_pt = custom_pt or (pt_big_title if len(title) <= 20 else max(46, int(pt_big_title * 0.80)))
                al = _resolve_align(item.get("align"), PP_ALIGN.CENTER)
                bx, by, bw, bh = _resolve_box(item, 0.70, 0.50, 11.93, 6.50)
                _add_textbox(slide, bx, by, bw, bh, title.upper(), font_size=big_pt, bold=True, color=accent_rgb, align=al, valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
            else:
                if title:
                    sx, sy, sw, sh = _resolve_box_key(item, "sub_box", 0.70, 0.40, 11.93, 0.72)
                    sub_pt = int(item.get("sub_font_size") or max(28, int(pt_body_right * 0.85)))
                    _add_textbox(slide, sx, sy, sw, sh, title, font_size=sub_pt, bold=True, color=accent_rgb, align=_resolve_align(item.get("align"), PP_ALIGN.LEFT), valign=MSO_ANCHOR.MIDDLE, font_name=slide_font, shadow=text_shadow)
                    body_top = 1.24
                if body:
                    pt = custom_pt or _choose_font_size(body, layout, pt_body_right)
                    al = _resolve_align(item.get("align"), PP_ALIGN.LEFT)
                    bx, by, bw, bh = _resolve_box(item, 0.70, body_top, 11.93, 7.05 - body_top)
                    if "\t" in body:
                        _add_dialogue_textbox(slide, bx, by, bw, bh, body, font_size=pt, font_name=slide_font, align=al, valign=va, bold=is_bold, italic=is_italic, underline=is_underline, text_color=text_rgb, accent_color=accent_rgb, shadow=text_shadow)
                    else:
                        _add_textbox(slide, bx, by, bw, bh, body, font_size=pt, bold=is_bold, italic=is_italic, underline=is_underline, color=text_rgb, align=al, valign=va, font_name=slide_font, line_spacing=1.22, shadow=text_shadow)

        elif layout == "notasi":
            from pptx.enum.shapes import MSO_SHAPE
            _set_bg(slide, WHITE)
            top_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), SLIDE_W, Inches(0.11))
            top_bar.fill.solid()
            top_bar.fill.fore_color.rgb = accent_rgb
            top_bar.line.fill.background()
            bot_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(7.39), SLIDE_W, Inches(0.11))
            bot_bar.fill.solid()
            bot_bar.fill.fore_color.rgb = accent_rgb
            bot_bar.line.fill.background()

            bx, by, bw, bh = _resolve_box(item, 0.55, 0.50, 12.23, 6.50)
            if image_b64:
                _add_base64_image_centered(slide, image_b64, bx, by, bw, bh)
            elif body:
                _add_textbox(
                    slide,
                    left=bx,
                    top=by,
                    width=bw,
                    height=bh,
                    text=body,
                    font_size=custom_pt or pt_body_right,
                    bold=True,
                    color=RGBColor(20, 20, 24),
                    align=_resolve_align(item.get("align"), PP_ALIGN.CENTER),
                    valign=MSO_ANCHOR.MIDDLE,
                    font_name=slide_font,
                )

        elif layout == "qris":
            if use_tpl and tmap.get("qris") is not None:
                idx = int(tmap["qris"])
                if 0 <= idx < orig_tpl_count:
                    clone_template_slide_decor(prs.slides[idx], slide)
                    continue
            _apply_decor(slide, "right_plain")
            if title:
                _add_textbox(
                    slide,
                    left=5.65,
                    top=0.35,
                    width=7.30,
                    height=0.65,
                    text=title.upper(),
                    font_size=28,
                    bold=True,
                    color=GOLD_LIGHT,
                    align=PP_ALIGN.CENTER,
                    valign=MSO_ANCHOR.MIDDLE,
                    font_name=font_name,
                )
            valid_qris = [q for q in qris_images if q]
            if len(valid_qris) == 1:
                _add_base64_image_centered(slide, valid_qris[0], 6.0, 1.15, 6.6, 5.9)
            elif len(valid_qris) >= 2:
                _add_base64_image_centered(slide, valid_qris[0], 5.65, 1.15, 3.55, 5.9)
                _add_base64_image_centered(slide, valid_qris[1], 9.40, 1.15, 3.55, 5.9)
            else:
                _add_textbox(
                    slide,
                    left=5.65,
                    top=2.5,
                    width=7.30,
                    height=2.5,
                    text="QRIS Kolekte 1 & 2\n(Upload gambar QRIS di tab Pengaturan)",
                    font_size=26,
                    color=SOFT_GRAY,
                    align=PP_ALIGN.CENTER,
                    valign=MSO_ANCHOR.MIDDLE,
                    font_name=font_name,
                )

    # Remove original template slides if we built on top of a Canva .pptx template
    if use_tpl and orig_tpl_count > 0:
        for _ in range(orig_tpl_count):
            delete_slide(prs, 0)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
