"""Generate 1920x1080 transparent PNG overlays matching the Mertoyudan vMix template."""

import math
from pathlib import Path
from PIL import Image, ImageDraw

WIDTH = 1920
HEIGHT = 1080


def _lerp_color(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(len(c1)))


def _draw_gold_bar(img: Image.Image, x0: int, y0: int, x1: int, y1: int):
    """Draw a horizontal metallic gold gradient bar."""
    draw = ImageDraw.Draw(img)
    stops = [
        (0.00, (166, 134, 62, 255)),
        (0.22, (230, 198, 118, 255)),
        (0.50, (252, 232, 162, 255)),
        (0.78, (218, 182, 98, 255)),
        (1.00, (152, 120, 52, 255)),
    ]
    span = max(1, x1 - x0)
    for x in range(x0, x1):
        t = (x - x0) / span
        # Find stop segment
        color = stops[-1][1]
        for i in range(len(stops) - 1):
            t0, c0 = stops[i]
            t1, c1 = stops[i + 1]
            if t0 <= t <= t1:
                local_t = (t - t0) / max(1e-6, (t1 - t0))
                color = _lerp_color(c0, c1, local_t)
                break
        draw.line([(x, y0), (x, y1)], fill=color)


def _draw_dark_panel(img: Image.Image, x0: int, y0: int, x1: int, y1: int):
    """Draw a subtle radial charcoal gradient dark panel (matches vMix broadcast style)."""
    pw = x1 - x0
    ph = y1 - y0
    cx = pw * 0.50
    cy = ph * 0.50
    max_d = math.hypot(cx, cy)

    panel = Image.new("RGBA", (pw, ph), (16, 18, 22, 255))
    # Build at 1/4 scale then upscale smoothly for fast, silky radial gradient
    sw, sh = max(1, pw // 4), max(1, ph // 4)
    small = Image.new("RGBA", (sw, sh))
    px = small.load()
    scx, scy = sw * 0.5, sh * 0.5
    smax = math.hypot(scx, scy)
    center_col = (34, 38, 44, 255)
    edge_col = (13, 15, 19, 255)
    for y in range(sh):
        dy = y - scy
        for x in range(sw):
            dx = x - scx
            d = min(1.0, math.hypot(dx, dy) / smax)
            t = d * d * 0.85 + d * 0.15
            px[x, y] = _lerp_color(center_col, edge_col, t)
    panel = small.resize((pw, ph), Image.Resampling.BILINEAR)
    img.alpha_composite(panel, (x0, y0))


def _draw_red_ribbon(img: Image.Image, x0: int, y0: int, width: int, height: int, with_fold: bool = True):
    """Draw glossy crimson ribbon banner with pointed right edge and thin gold inner border."""
    draw = ImageDraw.Draw(img)
    point_w = int(height * 0.36)
    fold_w = int(height * 0.52)

    if with_fold:
        # Back ribbon tail peeking out to the left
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
        draw.polygon(tail_poly, fill=(195, 22, 22, 255), outline=(145, 12, 12, 255))
        # Dark fold shadow triangle underneath main ribbon left corner
        fold_tri = [
            (x0, y0 + height),
            (x0 + 46, y0 + height),
            (x0 + 46, tail_y1),
        ]
        draw.polygon(fold_tri, fill=(95, 8, 8, 255))

    # Main ribbon body polygon (pointed right)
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

    # Create masked glossy red horizontal gradient for the ribbon
    rib_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    rib_draw = ImageDraw.Draw(rib_layer)
    stops = [
        (0.00, (190, 12, 16, 255)),
        (0.28, (226, 28, 32, 255)),
        (0.52, (246, 110, 108, 255)),
        (0.72, (222, 24, 28, 255)),
        (1.00, (172, 10, 14, 255)),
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

    # Outer dark red outline
    draw.polygon(main_poly, outline=(140, 10, 14, 255))

    # Inner gold trim line (inset by 6px)
    inset = 6
    inner_poly = [
        (x0 + inset, y0 + inset),
        (x1 - point_w - 2, y0 + inset),
        (x1 - inset - 2, mid_y),
        (x1 - point_w - 2, y1 - inset),
        (x0 + inset, y1 - inset),
    ]
    draw.polygon(inner_poly, outline=(235, 198, 96, 230))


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
