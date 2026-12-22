"""Generate 1920x1080 transparent PNG overlays matching the Mertoyudan vMix template."""

import io
import math
from pathlib import Path
from typing import Optional, Tuple
from PIL import Image, ImageDraw, ImageOps

WIDTH = 1920
HEIGHT = 1080


def _parse_hex_rgba(hex_color: str, fallback: Tuple[int, int, int]) -> Tuple[int, int, int, int]:
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return (*fallback, 255)
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16), 255)
    except ValueError:
        return (*fallback, 255)


def _shade(rgba: Tuple[int, int, int, int], factor: float) -> Tuple[int, int, int, int]:
    r, g, b, a = rgba
    if factor >= 1.0:
        t = min(1.0, factor - 1.0)
        return (int(r + (255 - r) * t), int(g + (255 - g) * t), int(b + (255 - b) * t), a)
    return (int(max(0, r * factor)), int(max(0, g * factor)), int(max(0, b * factor)), a)


def _lerp_color(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(len(c1)))


def _draw_gold_bar(
    img: Image.Image,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    accent_rgba: Tuple[int, int, int, int] = (230, 198, 118, 255),
):
    """Draw a horizontal metallic gradient bar tinted by accent_rgba."""
    draw = ImageDraw.Draw(img)
    stops = [
        (0.00, _shade(accent_rgba, 0.72)),
        (0.22, accent_rgba),
        (0.50, _shade(accent_rgba, 1.32)),
        (0.78, _shade(accent_rgba, 0.94)),
        (1.00, _shade(accent_rgba, 0.66)),
    ]
    span = max(1, x1 - x0)
    for x in range(x0, x1):
        t = (x - x0) / span
        color = stops[-1][1]
        for i in range(len(stops) - 1):
            t0, c0 = stops[i]
            t1, c1 = stops[i + 1]
            if t0 <= t <= t1:
                local_t = (t - t0) / max(1e-6, (t1 - t0))
                color = _lerp_color(c0, c1, local_t)
                break
        draw.line([(x, y0), (x, y1)], fill=color)


def _draw_dark_panel(
    img: Image.Image,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    panel_rgba: Tuple[int, int, int, int] = (22, 25, 31, 255),
    bg_image: Optional[Image.Image] = None,
):
    """Draw a radial-shaded panel (or cropped custom background image) inside the region."""
    pw = x1 - x0
    ph = y1 - y0
    if bg_image is not None:
        cropped = ImageOps.fit(bg_image.convert("RGBA"), (pw, ph), Image.Resampling.LANCZOS)
        # Subtle dark scrim so white text stays readable unless panel is light
        lum = 0.299 * panel_rgba[0] + 0.587 * panel_rgba[1] + 0.114 * panel_rgba[2]
        scrim_col = (255, 255, 255, 55) if lum > 150 else (0, 0, 0, 95)
        scrim = Image.new("RGBA", (pw, ph), scrim_col)
        cropped.alpha_composite(scrim)
        img.alpha_composite(cropped, (x0, y0))
        return

    sw, sh = max(1, pw // 4), max(1, ph // 4)
    small = Image.new("RGBA", (sw, sh))
    px = small.load()
    scx, scy = sw * 0.5, sh * 0.5
    smax = math.hypot(scx, scy)
    lum = 0.299 * panel_rgba[0] + 0.587 * panel_rgba[1] + 0.114 * panel_rgba[2]
    if lum > 150:
        center_col = _shade(panel_rgba, 1.08)
        edge_col = _shade(panel_rgba, 0.90)
    else:
        center_col = _shade(panel_rgba, 1.12)
        edge_col = _shade(panel_rgba, 0.65)
    for y in range(sh):
        dy = y - scy
        for x in range(sw):
            dx = x - scx
            d = min(1.0, math.hypot(dx, dy) / smax)
            t = d * d * 0.85 + d * 0.15
            px[x, y] = _lerp_color(center_col, edge_col, t)
    panel = small.resize((pw, ph), Image.Resampling.BILINEAR)
    img.alpha_composite(panel, (x0, y0))


def _draw_red_ribbon(
    img: Image.Image,
    x0: int,
    y0: int,
    width: int,
    height: int,
    with_fold: bool = True,
    ribbon_rgba: Tuple[int, int, int, int] = (205, 20, 24, 255),
    accent_rgba: Tuple[int, int, int, int] = (235, 198, 96, 255),
):
    """Draw glossy ribbon banner with pointed right edge and thin accent inner border."""
    draw = ImageDraw.Draw(img)
    point_w = int(height * 0.36)
    fold_w = int(height * 0.52)

    if with_fold:
        tail_x0 = x0 - fold_w
        tail_y0 = y0 + int(height * 0.22)
        tail_y1 = y0 + height + int(height * 0.22)
        tail_mid_y = (tail_y0 + tail_y1) // 2
        tail_poly = [
            (x0 + 8, tail_y0),
            (tail_x0 + 18, tail_y0),
            (tail_x0, tail_mid_y),
            (tail_x0 + 18, tail_y1),
            (x0 + 8, tail_y1),
        ]
        draw.polygon(tail_poly, fill=_shade(ribbon_rgba, 0.90), outline=_shade(ribbon_rgba, 0.65))
        fold_tri = [
            (x0, y0 + height),
            (x0 + 46, y0 + height),
            (x0 + 46, tail_y1),
        ]
        draw.polygon(fold_tri, fill=_shade(ribbon_rgba, 0.45))

    x1 = x0 + width
    y1 = y0 + height
    mid_y = (y0 + y1) // 2
    main_poly = [
        (x0, y0),
        (x1 - point_w, y0),
        (x1, mid_y),
        (x1 - point_w, y1),
        (x0, y1),
    ]

    rib_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    rib_draw = ImageDraw.Draw(rib_layer)
    stops = [
        (0.00, _shade(ribbon_rgba, 0.88)),
        (0.28, _shade(ribbon_rgba, 1.06)),
        (0.52, _shade(ribbon_rgba, 1.32)),
        (0.72, _shade(ribbon_rgba, 1.02)),
        (1.00, _shade(ribbon_rgba, 0.78)),
    ]
    for x in range(x0, x1 + 1):
        t = (x - x0) / max(1, width)
        col = stops[-1][1]
        for i in range(len(stops) - 1):
            t0, c0 = stops[i]
            t1, c1 = stops[i + 1]
            if t0 <= t <= t1:
                lt = (t - t0) / max(1e-6, (t1 - t0))
                col = _lerp_color(c0, c1, lt)
                break
        rib_draw.line([(x, y0), (x, y1)], fill=col)

    mask = Image.new("L", (WIDTH, HEIGHT), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.polygon(main_poly, fill=255)
    img.paste(rib_layer, (0, 0), mask)

    draw.polygon(main_poly, outline=_shade(ribbon_rgba, 0.65))

    inset = 6
    inner_poly = [
        (x0 + inset, y0 + inset),
        (x1 - point_w - 2, y0 + inset),
        (x1 - inset - 2, mid_y),
        (x1 - point_w - 2, y1 - inset),
        (x0 + inset, y1 - inset),
    ]
    draw.polygon(inner_poly, outline=(accent_rgba[0], accent_rgba[1], accent_rgba[2], 230))


def render_overlay_bytes(
    layout_key: str,
    panel_hex: str = "#171A20",
    ribbon_hex: str = "#C8161B",
    accent_hex: str = "#E6C676",
    bg_image: Optional[Image.Image] = None,
) -> bytes:
    """Render a themed 1920x1080 transparent overlay PNG in memory."""
    panel_rgba = _parse_hex_rgba(panel_hex, (23, 26, 32))
    ribbon_rgba = _parse_hex_rgba(ribbon_hex, (200, 22, 27))
    accent_rgba = _parse_hex_rgba(accent_hex, (230, 198, 118))

    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))

    if layout_key in ("right_plain", "right_ribbon"):
        _draw_dark_panel(img, 764, 0, WIDTH, HEIGHT, panel_rgba, bg_image)
        _draw_gold_bar(img, 764, 0, WIDTH, 14, accent_rgba)
        _draw_gold_bar(img, 764, HEIGHT - 14, WIDTH, HEIGHT, accent_rgba)
        if layout_key == "right_ribbon":
            _draw_red_ribbon(img, x0=718, y0=54, width=600, height=96, with_fold=True, ribbon_rgba=ribbon_rgba, accent_rgba=accent_rgba)
    elif layout_key in ("left_plain", "left_ribbon"):
        _draw_dark_panel(img, 0, 0, 1156, HEIGHT, panel_rgba, bg_image)
        _draw_gold_bar(img, 0, 0, 1156, 14, accent_rgba)
        _draw_gold_bar(img, 0, HEIGHT - 14, 1156, HEIGHT, accent_rgba)
        if layout_key == "left_ribbon":
            _draw_red_ribbon(img, x0=96, y0=54, width=600, height=96, with_fold=False, ribbon_rgba=ribbon_rgba, accent_rgba=accent_rgba)
    elif layout_key in ("lower_plain", "lower_ribbon"):
        _draw_dark_panel(img, 0, 736, WIDTH, HEIGHT, panel_rgba, bg_image)
        _draw_gold_bar(img, 0, 736, WIDTH, 745, accent_rgba)
        _draw_gold_bar(img, 0, HEIGHT - 9, WIDTH, HEIGHT, accent_rgba)
        if layout_key == "lower_ribbon":
            _draw_red_ribbon(img, x0=96, y0=686, width=610, height=96, with_fold=False, ribbon_rgba=ribbon_rgba, accent_rgba=accent_rgba)
    else:  # full_plain / full_ribbon
        _draw_dark_panel(img, 0, 0, WIDTH, HEIGHT, panel_rgba, bg_image)
        _draw_gold_bar(img, 0, 0, WIDTH, 14, accent_rgba)
        _draw_gold_bar(img, 0, HEIGHT - 14, WIDTH, HEIGHT, accent_rgba)
        if layout_key == "full_ribbon":
            _draw_red_ribbon(img, x0=96, y0=54, width=620, height=96, with_fold=False, ribbon_rgba=ribbon_rgba, accent_rgba=accent_rgba)

    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def ensure_overlays(assets_dir: Path) -> dict[str, Path]:
    """Ensure all 4 overlay PNGs exist in assets_dir and return their paths."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "right_ribbon": assets_dir / "overlay_right_ribbon.png",
        "right_plain": assets_dir / "overlay_right_plain.png",
        "left_ribbon": assets_dir / "overlay_left_ribbon.png",
        "left_plain": assets_dir / "overlay_left_plain.png",
        "lower_ribbon": assets_dir / "overlay_lower_ribbon.png",
        "lower_plain": assets_dir / "overlay_lower_plain.png",
        "full_ribbon": assets_dir / "overlay_full_ribbon.png",
        "full_plain": assets_dir / "overlay_full_plain.png",
    }

    # Right sidebar plain
    if not paths["right_plain"].exists():
        img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        _draw_dark_panel(img, 764, 0, WIDTH, HEIGHT)
        _draw_gold_bar(img, 764, 0, WIDTH, 14)
        _draw_gold_bar(img, 764, HEIGHT - 14, WIDTH, HEIGHT)
        img.save(paths["right_plain"], "PNG")

    # Right sidebar + ribbon
    if not paths["right_ribbon"].exists():
        img = Image.open(paths["right_plain"]).convert("RGBA")
        _draw_red_ribbon(img, x0=718, y0=54, width=600, height=96, with_fold=True)
        img.save(paths["right_ribbon"], "PNG")

    # Lower third plain
    if not paths["lower_plain"].exists():
        img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        _draw_dark_panel(img, 0, 736, WIDTH, HEIGHT)
        _draw_gold_bar(img, 0, 736, WIDTH, 745)
        _draw_gold_bar(img, 0, HEIGHT - 9, WIDTH, HEIGHT)
        img.save(paths["lower_plain"], "PNG")

    # Lower third + ribbon
    if not paths["lower_ribbon"].exists():
        img = Image.open(paths["lower_plain"]).convert("RGBA")
        _draw_red_ribbon(img, x0=96, y0=686, width=610, height=96, with_fold=False)
        img.save(paths["lower_ribbon"], "PNG")

    # Full slide plain
    if not paths["full_plain"].exists():
        img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        _draw_dark_panel(img, 0, 0, WIDTH, HEIGHT)
        _draw_gold_bar(img, 0, 0, WIDTH, 14)
        _draw_gold_bar(img, 0, HEIGHT - 14, WIDTH, HEIGHT)
        img.save(paths["full_plain"], "PNG")

    # Full slide + ribbon
    if not paths["full_ribbon"].exists():
        img = Image.open(paths["full_plain"]).convert("RGBA")
        _draw_red_ribbon(img, x0=96, y0=54, width=620, height=96, with_fold=False)
        img.save(paths["full_ribbon"], "PNG")

    # Left sidebar plain
    if not paths["left_plain"].exists():
        img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        _draw_dark_panel(img, 0, 0, 1156, HEIGHT)
        _draw_gold_bar(img, 0, 0, 1156, 14)
        _draw_gold_bar(img, 0, HEIGHT - 14, 1156, HEIGHT)
        img.save(paths["left_plain"], "PNG")

    # Left sidebar + ribbon
    if not paths["left_ribbon"].exists():
        img = Image.open(paths["left_plain"]).convert("RGBA")
        _draw_red_ribbon(img, x0=96, y0=54, width=600, height=96, with_fold=False)
        img.save(paths["left_ribbon"], "PNG")

    return paths
