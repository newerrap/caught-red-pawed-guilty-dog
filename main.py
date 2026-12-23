"""
make.fun entry: "IT WASN'T ME" — a dog caught red-handed beside a ruined
Christmas dinner.

Pure Python 3 standard library only. No PIL, no third-party deps, no network,
no randomness (deterministic output). Implements:
  - an RGB framebuffer (bytearray)
  - scanline-filled polygon/rect/circle/ellipse helpers
  - thick line stroking
  - a tiny bitmap font for the caption text
  - a minimal PNG encoder (zlib + struct, filter type 0 per row)

Run: python3 main.py
Writes: /output/entry.png (1024x1024, RGB, <1 MiB), chmod 0644.
"""

import os
import struct
import zlib

# ----------------------------------------------------------------------
# Canvas configuration. We render at 2x supersampling then box-downscale
# for cheap anti-aliasing, while keeping the pure-Python cost manageable
# via span-based (scanline) fills instead of per-pixel loops.
# ----------------------------------------------------------------------
FINAL_SIZE = 1024
SS = 2                      # supersample factor
W = H = FINAL_SIZE * SS     # working canvas size (2048x2048)


class Canvas:
    def __init__(self, w, h, bg=(0, 0, 0)):
        self.w = w
        self.h = h
        self.buf = bytearray(w * h * 3)
        self.fill_all(bg)

    def fill_all(self, color):
        r, g, b = color
        row = bytes((r, g, b)) * self.w
        for y in range(self.h):
            off = y * self.w * 3
            self.buf[off:off + self.w * 3] = row

    def set_px(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            off = (y * self.w + x) * 3
            self.buf[off] = color[0]
            self.buf[off + 1] = color[1]
            self.buf[off + 2] = color[2]

    def hspan(self, y, x0, x1, color):
        """Fill a horizontal span [x0, x1] inclusive at row y. Clips to canvas."""
        if y < 0 or y >= self.h:
            return
        if x1 < x0:
            x0, x1 = x1, x0
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        r, g, b = color
        off = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        self.buf[off:off + n * 3] = bytes((r, g, b)) * n

    def rect(self, x0, y0, x1, y1, color):
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        for y in range(max(0, y0), min(self.h, y1 + 1)):
            self.hspan(y, x0, x1, color)

    def ellipse(self, cx, cy, rx, ry, color):
        """Filled ellipse via scanline spans (span-based, not per-pixel test)."""
        if rx <= 0 or ry <= 0:
            return
        y0 = max(0, int(cy - ry))
        y1 = min(self.h - 1, int(cy + ry))
        for y in range(y0, y1 + 1):
            dy = (y - cy) / ry
            t = 1.0 - dy * dy
            if t < 0:
                continue
            dx = rx * (t ** 0.5)
            self.hspan(y, int(cx - dx), int(cx + dx), color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def polygon(self, pts, color):
        """Filled polygon via standard scanline fill algorithm (edge intersections)."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, int(min(ys)))
        y1 = min(self.h - 1, int(max(ys)))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1p, y1p = pts[i]
                x2p, y2p = pts[(i + 1) % n]
                if y1p == y2p:
                    continue
                if (yc >= y1p and yc < y2p) or (yc >= y2p and yc < y1p):
                    t = (yc - y1p) / (y2p - y1p)
                    xs.append(x1p + t * (x2p - x1p))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.hspan(y, int(round(xs[i])), int(round(xs[i + 1]) - 1), color)

    def line(self, x0, y0, x1, y1, color, width=1):
        """Thick line stroked as a rotated rectangle (polygon fill)."""
        dx = x1 - x0
        dy = y1 - y0
        length = (dx * dx + dy * dy) ** 0.5
        if length == 0:
            self.circle(x0, y0, width / 2, color)
            return
        nx = -dy / length * (width / 2)
        ny = dx / length * (width / 2)
        pts = [
            (x0 + nx, y0 + ny),
            (x1 + nx, y1 + ny),
            (x1 - nx, y1 - ny),
            (x0 - nx, y0 - ny),
        ]
        self.polygon(pts, color)
        # round caps
        self.circle(x0, y0, width / 2, color)
        self.circle(x1, y1, width / 2, color)

    def polyline(self, pts, color, width=1):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], color, width)

    def downscale_box(self, factor):
        """Box downscale by integer factor -> new Canvas (averages factor x factor blocks)."""
        nw = self.w // factor
        nh = self.h // factor
        out = Canvas(nw, nh, (0, 0, 0))
        src = self.buf
        sw = self.w
        for y in range(nh):
            base_y = y * factor
            for x in range(nw):
                base_x = x * factor
                rs = gs = bs = 0
                for dy in range(factor):
                    row_off = ((base_y + dy) * sw + base_x) * 3
                    for dx in range(factor):
                        o = row_off + dx * 3
                        rs += src[o]
                        gs += src[o + 1]
                        bs += src[o + 2]
                cnt = factor * factor
                off = (y * nw + x) * 3
                out.buf[off] = rs // cnt
                out.buf[off + 1] = gs // cnt
                out.buf[off + 2] = bs // cnt
        return out


# ----------------------------------------------------------------------
# Minimal PNG encoder: zlib-compressed IDAT, filter type 0 (None) per row.
# ----------------------------------------------------------------------
def write_png(path, canvas):
    w, h = canvas.w, canvas.h

    def chunk(tag, data):
        out = struct.pack(">I", len(data))
        out += tag + data
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        out += struct.pack(">I", crc)
        return out

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)  # bit depth 8, color type 2 = RGB

    raw = bytearray()
    row_bytes = w * 3
    buf = canvas.buf
    for y in range(h):
        raw.append(0)  # filter type 0 for this row
        off = y * row_bytes
        raw += buf[off:off + row_bytes]

    compressed = zlib.compress(bytes(raw), 9)

    data = sig
    data += chunk(b"IHDR", ihdr)
    data += chunk(b"IDAT", compressed)
    data += chunk(b"IEND", b"")

    with open(path, "wb") as f:
        f.write(data)


# ----------------------------------------------------------------------
# Tiny 5x7 bitmap font (subset: letters used in "IT WASN'T ME" plus a few
# extras), defined as rows of bits (1 = ink). Drawn scaled up as filled
# rects per "on" pixel for crisp, bold, readable thumbnail text.
# ----------------------------------------------------------------------
FONT_5x7 = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11100", "10010", "10001", "10001", "10001", "10010", "11100"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10101", "10011", "10001", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "'": ["00100", "00100", "00000", "00000", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
}


def draw_text(canvas, text, x, y, scale, color, spacing=1):
    """Draw bold bitmap text; each font pixel becomes a scale x scale filled block."""
    cx = x
    for ch in text:
        glyph = FONT_5x7.get(ch, FONT_5x7[" "])
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    px0 = cx + gx * scale
                    py0 = y + gy * scale
                    canvas.rect(px0, py0, px0 + scale - 1, py0 + scale - 1, color)
        cx += (5 * scale) + spacing * scale
    return cx  # end x position


def text_width(text, scale, spacing=1):
    return len(text) * (5 * scale + spacing * scale)


# ----------------------------------------------------------------------
# Palette
# ----------------------------------------------------------------------
WALL = (26, 74, 68)          # deep teal-green
WALL_SHADE = (20, 58, 54)
FLOOR = (168, 108, 62)       # warm wood floor
FLOOR_SHADE = (146, 90, 50)
OUTLINE = (24, 16, 14)        # thick dark outline color
WHITE = (250, 248, 240)
CREAM = (250, 235, 205)
GOLD_FUR = (198, 140, 74)
GOLD_FUR_DK = (168, 112, 56)
GRAVY = (110, 68, 34)
GRAVY_DK = (82, 48, 22)
TURKEY = (196, 128, 56)
TURKEY_DK = (150, 92, 36)
RED = (176, 32, 36)
RED_DK = (128, 20, 24)
GREEN_TREE = (26, 92, 58)
GREEN_TREE_DK = (16, 68, 42)
GOLD_ORNAMENT = (224, 180, 60)
TABLECLOTH = (230, 230, 226)
TABLECLOTH_SHADE = (200, 200, 194)
CANDLE = (224, 196, 150)
PLATE = (240, 240, 236)
CARROT = (224, 128, 40)
PEA = (96, 150, 64)
CRANBERRY = (150, 24, 40)


def build_scene():
    c = Canvas(W, H, WALL)

    # ---- Background wall with a subtle shaded band (no gradients: flat bands) ----
    c.rect(0, 0, W, int(H * 0.62), WALL)
    c.rect(0, int(H * 0.60), W, int(H * 0.62), WALL_SHADE)  # thin seam band

    # window (upper right) - simple flat shapes, thick outline
    wx0, wy0, wx1, wy1 = int(W * 0.70), int(H * 0.06), int(W * 0.92), int(H * 0.34)
    c.rect(wx0 - 10, wy0 - 10, wx1 + 10, wy1 + 10, OUTLINE)
    c.rect(wx0, wy0, wx1, wy1, (70, 110, 150))
    c.rect(wx0, wy0, wx1, wy1 - (wy1 - wy0) // 2, (96, 140, 180))
    # window cross-bars
    midx = (wx0 + wx1) // 2
    midy = (wy0 + wy1) // 2
    c.rect(midx - 6, wy0, midx + 6, wy1, OUTLINE)
    c.rect(wx0, midy - 6, wx1, midy + 6, OUTLINE)
    # wreath on window
    wreath_cx, wreath_cy = midx, midy
    c.circle(wreath_cx, wreath_cy, 70, GREEN_TREE_DK)
    c.circle(wreath_cx, wreath_cy, 46, (70, 110, 150))
    c.circle(wreath_cx - 50, wreath_cy + 40, 12, RED)

    # string lights / garland across the top
    garland_y = int(H * 0.06)
    c.line(0, garland_y, W, garland_y + 20, GREEN_TREE_DK, 10)
    for i in range(0, 22):
        gx = int(i * (W / 21))
        gy = garland_y + int(20 * (gx / W)) + 14
        bulb_colors = [RED, GOLD_ORNAMENT, (70, 150, 200), (230, 230, 230)]
        col = bulb_colors[i % len(bulb_colors)]
        c.circle(gx, gy, 10, OUTLINE)
        c.circle(gx, gy, 7, col)

    # ---- Floor ----
    floor_y0 = int(H * 0.60)
    c.rect(0, floor_y0, W, H, FLOOR)
    for i in range(6):
        plank_y = floor_y0 + i * (H - floor_y0) // 6
        c.rect(0, plank_y, W, plank_y + 6, FLOOR_SHADE)

    # Rug: drawn here (on top of the floor, before the tree/table/dog) so it
    # lies flat on the floor and the dog/table appear to sit on top of it.
    draw_rug(c)

    # ---- Christmas tree on the left edge ----
    tree_cx = int(W * 0.08)
    tree_base_y = int(H * 0.60)
    tiers = [
        (tree_base_y - 40, 300, 170),
        (tree_base_y - 220, 250, 150),
        (tree_base_y - 380, 195, 120),
        (tree_base_y - 520, 140, 95),
    ]
    # trunk
    c.rect(tree_cx - 26, tree_base_y - 10, tree_cx + 26, tree_base_y + 50, (90, 56, 30))
    c.rect(tree_cx - 30, tree_base_y - 14, tree_cx + 30, tree_base_y + 54, OUTLINE)
    c.rect(tree_cx - 24, tree_base_y - 8, tree_cx + 24, tree_base_y + 48, (90, 56, 30))

    for (tip_y, half_w, height) in tiers:
        base_y = tip_y + height
        pts_outline = [
            (tree_cx - half_w - 14, base_y + 10),
            (tree_cx, tip_y - 14),
            (tree_cx + half_w + 14, base_y + 10),
        ]
        c.polygon(pts_outline, OUTLINE)
        pts = [
            (tree_cx - half_w, base_y),
            (tree_cx, tip_y),
            (tree_cx + half_w, base_y),
        ]
        c.polygon(pts, GREEN_TREE)
        pts_shade = [
            (tree_cx, base_y),
            (tree_cx, tip_y),
            (tree_cx + half_w, base_y),
        ]
        c.polygon(pts_shade, GREEN_TREE_DK)

    # ornaments on the tree
    ornament_positions = [
        (tree_cx - 70, tree_base_y - 90, RED),
        (tree_cx + 60, tree_base_y - 130, GOLD_ORNAMENT),
        (tree_cx - 20, tree_base_y - 220, (70, 150, 200)),
        (tree_cx + 80, tree_base_y - 260, RED),
        (tree_cx - 90, tree_base_y - 300, GOLD_ORNAMENT),
        (tree_cx + 10, tree_base_y - 380, RED),
        (tree_cx - 40, tree_base_y - 440, (70, 150, 200)),
        (tree_cx + 50, tree_base_y - 470, GOLD_ORNAMENT),
    ]
    for (ox, oy, ocol) in ornament_positions:
        c.circle(ox, oy, 20, OUTLINE)
        c.circle(ox, oy, 14, ocol)
        c.circle(ox - 4, oy - 4, 5, WHITE)

    # garland swags on tree (simple dotted line arcs)
    for i in range(3):
        gy = tree_base_y - 60 - i * 150
        half_w = tiers[min(i, 3)][1]
        for t in range(-half_w, half_w, 26):
            dot_y = gy + int(0.0009 * t * t)
            c.circle(tree_cx + t, dot_y - 140 - i * 0, 7, GOLD_ORNAMENT)

    # star on top, slightly tilted
    star_cx = tree_cx + 14
    star_cy = tiers[-1][0] - 50
    star_pts = []
    import math
    for i in range(10):
        ang = math.pi / 2 + i * math.pi / 5 + 0.18  # tilt
        rad = 60 if i % 2 == 0 else 26
        star_pts.append((star_cx + rad * math.cos(ang), star_cy - rad * math.sin(ang)))
    c.polygon(star_pts, OUTLINE)
    star_pts_inner = []
    for i in range(10):
        ang = math.pi / 2 + i * math.pi / 5 + 0.18
        rad = 52 if i % 2 == 0 else 20
        star_pts_inner.append((star_cx + rad * math.cos(ang), star_cy - rad * math.sin(ang)))
    c.polygon(star_pts_inner, GOLD_ORNAMENT)

    draw_wall_garland(c)
    draw_stockings(c)

    return c



def draw_wall_garland(c):
    """Simple second garland strand low on the wall, behind the table area."""
    gy0 = int(H * 0.40)
    gx0 = int(W * 0.34)
    gx1 = int(W * 0.98)
    c.line(gx0, gy0, gx1, gy0 + 30, GREEN_TREE_DK, 8)
    for i in range(0, 14):
        t = i / 13
        gx = int(gx0 + t * (gx1 - gx0))
        gy = gy0 + int(30 * t) + 10 + int(14 * (1 - (2 * t - 1) ** 2))
        bulb_colors = [RED, GOLD_ORNAMENT, (70, 150, 200)]
        col = bulb_colors[i % len(bulb_colors)]
        c.circle(gx, gy, 9, OUTLINE)
        c.circle(gx, gy, 6, col)


def draw_stockings(c):
    """A couple of simple stockings hung on the wall near the tree."""
    stocking_specs = [
        (int(W * 0.17), int(H * 0.40), RED, CREAM),
        (int(W * 0.23), int(H * 0.41), GREEN_TREE, CREAM),
    ]
    for (sx, sy, body_col, cuff_col) in stocking_specs:
        leg_w, leg_h = 46, 110
        c.rect(sx - leg_w // 2 - 6, sy - 6, sx + leg_w // 2 + 6, sy + leg_h + 6, OUTLINE)
        c.rect(sx - leg_w // 2, sy, sx + leg_w // 2, sy + leg_h, body_col)

        # Foot: proper L-shape (heel drops down, toe kicks forward to the right)
        # instead of a plain trapezoid, so it reads as a stocking foot, not a rectangle.
        toe_kick = leg_w + 30  # how far the toe extends past the leg's right edge
        heel_drop = 46         # how far the heel extends below the leg bottom
        ankle_y = sy + leg_h - 10
        foot_pts_outline = [
            (sx - leg_w // 2 - 8, ankle_y),
            (sx + leg_w // 2 + 8, ankle_y),
            (sx + leg_w // 2 + 8, ankle_y + 24),
            (sx + leg_w // 2 + toe_kick + 8, ankle_y + 24),
            (sx + leg_w // 2 + toe_kick + 8, ankle_y + 24 + 38),
            (sx - leg_w // 2 - 8, ankle_y + heel_drop + 38),
        ]
        c.polygon(foot_pts_outline, OUTLINE)
        foot_pts = [
            (sx - leg_w // 2, ankle_y),
            (sx + leg_w // 2, ankle_y),
            (sx + leg_w // 2, ankle_y + 24),
            (sx + leg_w // 2 + toe_kick, ankle_y + 24),
            (sx + leg_w // 2 + toe_kick, ankle_y + 24 + 30),
            (sx - leg_w // 2, ankle_y + heel_drop + 30),
        ]
        c.polygon(foot_pts, body_col)

        c.rect(sx - leg_w // 2 - 6, sy - 10, sx + leg_w // 2 + 6, sy + 16, OUTLINE)
        c.rect(sx - leg_w // 2, sy - 4, sx + leg_w // 2, sy + 16, cuff_col)


def draw_rug(c):
    """Flat wide rug lying on the floor, centered under the dog's feet, near the
    bottom of the canvas. Must be drawn BEFORE the dog/table so the dog appears
    to sit on top of it (see build_scene draw order)."""
    rug_cx = int(W * 0.40)   # aligned with dog_cx in draw_dog (W * 0.40)
    rug_cy = int(H * 0.93)   # near bottom of canvas, under the dog's paw line
    c.ellipse(rug_cx, rug_cy, 420, 90, OUTLINE)
    c.ellipse(rug_cx, rug_cy, 396, 76, CRANBERRY)
    c.ellipse(rug_cx, rug_cy, 320, 52, CRANBERRY_DK if "CRANBERRY_DK" in globals() else RED_DK)


def draw_table_and_mess(c):
    import math
    # ---- Dining table, right / center-right ----
    table_top_y = int(H * 0.56)
    table_x0 = int(W * 0.46)
    table_x1 = int(W * 0.98)
    table_h = 70

    # table legs (simple, partly behind cloth)
    leg_y1 = int(H * 0.82)
    c.rect(table_x0 + 40, table_top_y + table_h - 10, table_x0 + 80, leg_y1, OUTLINE)
    c.rect(table_x1 - 80, table_top_y + table_h - 10, table_x1 - 40, leg_y1, OUTLINE)
    c.rect(table_x0 + 46, table_top_y + table_h - 6, table_x0 + 74, leg_y1 - 6, (120, 78, 42))
    c.rect(table_x1 - 74, table_top_y + table_h - 6, table_x1 - 46, leg_y1 - 6, (120, 78, 42))

    # table top (wood) with outline
    c.rect(table_x0 - 8, table_top_y - 8, table_x1 + 8, table_top_y + table_h + 8, OUTLINE)
    c.rect(table_x0, table_top_y, table_x1, table_top_y + table_h, (150, 96, 50))
    c.rect(table_x0, table_top_y + table_h - 14, table_x1, table_top_y + table_h, (120, 76, 38))

    # tablecloth, askew: a tilted quadrilateral draped over the table, hanging lower on one side
    cloth_pts_outline = [
        (table_x0 - 40, table_top_y - 60),
        (table_x1 + 10, table_top_y - 90),
        (table_x1 + 40, table_top_y + 40),
        (table_x0 + 40, table_top_y + 160),
    ]
    c.polygon(cloth_pts_outline, OUTLINE)
    cloth_pts = [
        (table_x0 - 28, table_top_y - 48),
        (table_x1 - 2, table_top_y - 78),
        (table_x1 + 28, table_top_y + 34),
        (table_x0 + 52, table_top_y + 148),
    ]
    c.polygon(cloth_pts, TABLECLOTH)
    cloth_shade_pts = [
        (table_x0 + 52, table_top_y + 148),
        (table_x1 + 28, table_top_y + 34),
        (table_x1 - 40, table_top_y + 60),
        (table_x0 + 10, table_top_y + 170),
    ]
    c.polygon(cloth_shade_pts, TABLECLOTH_SHADE)

    # ---- Overturned gravy boat + spilled gravy puddle (table + dripping to floor) ----
    puddle_cx = table_x0 + 150
    puddle_cy = table_top_y + 10
    c.ellipse(puddle_cx, puddle_cy, 150, 48, OUTLINE)
    c.ellipse(puddle_cx, puddle_cy, 136, 38, GRAVY)
    c.ellipse(puddle_cx - 30, puddle_cy + 6, 70, 18, GRAVY_DK)
    # drip off table edge to floor
    drip_pts = [(puddle_cx - 20, puddle_cy + 30), (puddle_cx + 10, puddle_cy + 30),
                (puddle_cx + 2, table_top_y + table_h + 40), (puddle_cx - 16, table_top_y + table_h + 40)]
    c.polygon(drip_pts, GRAVY_DK)

    # gravy boat on its side
    boat_x, boat_y = puddle_cx + 110, puddle_cy - 10
    c.ellipse(boat_x, boat_y, 46, 24, OUTLINE)
    c.ellipse(boat_x, boat_y, 38, 18, WHITE)
    c.ellipse(boat_x - 10, boat_y + 2, 20, 8, GRAVY)

    # broken plate shards near the puddle
    c.circle(table_x0 + 40, table_top_y + 30, 34, OUTLINE)
    c.circle(table_x0 + 40, table_top_y + 30, 28, PLATE)
    for (sx, sy, sr) in [(table_x0 - 10, table_top_y + 60, 16), (table_x0 + 90, table_top_y + 70, 14)]:
        c.circle(sx, sy, sr + 4, OUTLINE)
        c.circle(sx, sy, sr, PLATE)

    # scattered peas and carrots
    pea_positions = [(table_x0 + 220, table_top_y + 20), (table_x0 + 250, table_top_y + 40),
                      (table_x0 + 200, table_top_y + 55), (table_x0 + 280, table_top_y + 10),
                      (table_x0 - 30, table_top_y + 90), (table_x0 + 10, table_top_y + 110)]
    for (px, py) in pea_positions:
        c.circle(px, py, 10, OUTLINE)
        c.circle(px, py, 7, PEA)
    carrot_positions = [(table_x0 + 240, table_top_y + 70), (table_x0 + 60, table_top_y + 100)]
    for (cx2, cy2) in carrot_positions:
        c.ellipse(cx2, cy2, 20, 9, OUTLINE)
        c.ellipse(cx2, cy2, 15, 6, CARROT)

    # cranberry sauce splat
    cran_cx, cran_cy = table_x1 - 120, table_top_y + 20
    c.circle(cran_cx, cran_cy, 34, OUTLINE)
    c.circle(cran_cx, cran_cy, 28, CRANBERRY)
    for (dx, dy) in [(-40, 10), (36, -8), (10, 34)]:
        c.circle(cran_cx + dx, cran_cy + dy, 10, OUTLINE)
        c.circle(cran_cx + dx, cran_cy + dy, 7, CRANBERRY)

    # fallen candle + toppled glass near the right edge
    candle_x, candle_y = table_x1 - 60, table_top_y - 10
    c.rect(candle_x - 60, candle_y - 14, candle_x + 10, candle_y + 14, OUTLINE)
    c.rect(candle_x - 56, candle_y - 10, candle_x + 6, candle_y + 10, CANDLE)
    c.circle(candle_x + 18, candle_y, 8, (230, 150, 40))  # flame-ish ember, toppled so dim
    glass_x, glass_y = table_x1 - 190, table_top_y - 20
    c.ellipse(glass_x, glass_y, 34, 14, OUTLINE)
    c.ellipse(glass_x, glass_y, 28, 10, (210, 225, 230))

    # ---- TOPPLED roasted turkey on its side, on table/floor ----
    turkey_cx = table_x0 + 420 if table_x0 + 420 < table_x1 - 60 else (table_x0 + table_x1) // 2
    turkey_cx = min(turkey_cx, table_x1 - 150)
    turkey_cy = table_top_y - 20

    # body (large ellipse lying on its side) - thicker outline for stronger "ruined dinner" silhouette
    c.ellipse(turkey_cx, turkey_cy, 236, 136, OUTLINE)
    c.ellipse(turkey_cx, turkey_cy, 210, 112, TURKEY)
    c.ellipse(turkey_cx + 20, turkey_cy + 30, 160, 70, TURKEY_DK)
    # crispy skin texture marks (flat small arcs as short thick lines) - a few more for craft
    for i in range(8):
        lx = turkey_cx - 140 + i * 36
        c.line(lx, turkey_cy - 44, lx + 22, turkey_cy - 12, TURKEY_DK, 8)

    # two drumsticks sticking up/out messily
    for (ang, length) in [(-0.5, 150), (0.3, 130)]:
        dx = math.cos(ang) * length
        dy = -math.sin(ang) * length
        bx0, by0 = turkey_cx + 150, turkey_cy - 20
        bx1, by1 = bx0 + dx, by0 + dy
        c.line(bx0, by0, bx1, by1, OUTLINE, 46)
        c.line(bx0, by0, bx1, by1, TURKEY, 36)
        c.circle(bx1, by1, 30, OUTLINE)
        c.circle(bx1, by1, 24, (230, 220, 210))

    # neck cavity / dark roasted end
    c.ellipse(turkey_cx - 190, turkey_cy + 10, 50, 60, OUTLINE)
    c.ellipse(turkey_cx - 190, turkey_cy + 10, 40, 50, TURKEY_DK)


def draw_dog(c):
    import math
    # Dog positioned huge, foreground, center-left, sitting, facing slightly right
    # but head turned with eyes looking up-left (away from the turkey on the right).
    dog_cx = int(W * 0.40)
    base_y = int(H * 0.95)  # where the dog "sits" on the floor

    # ---- paw prints trail from turkey area to dog (drawn first, under dog) ----
    trail_start = (int(W * 0.58), int(H * 0.60))
    trail_end = (dog_cx + 140, base_y - 60)
    steps = 7
    for i in range(steps):
        t = i / (steps - 1)
        px = trail_start[0] + (trail_end[0] - trail_start[0]) * t
        py = trail_start[1] + (trail_end[1] - trail_start[1]) * t
        wobble = 20 * math.sin(t * math.pi * 3)
        pr = 24 - 2 * i if 24 - 2 * i > 10 else 10
        # simple paw print: dark outline ring, oval pad + 4 toe dots - higher contrast so the
        # trail from turkey to dog reads clearly even at thumbnail size
        c.ellipse(int(px + wobble), int(py), pr + 3, int(pr * 0.8) + 3, OUTLINE)
        c.ellipse(int(px + wobble), int(py), pr, int(pr * 0.8), GRAVY_DK)
        for (ox, oy) in [(-pr, -pr), (0, -pr - 4), (pr, -pr), (pr // 2, -pr - 8)]:
            c.circle(int(px + wobble + ox * 0.6), int(py + oy * 0.5), max(5, pr // 3) + 1, OUTLINE)
            c.circle(int(px + wobble + ox * 0.6), int(py + oy * 0.5), max(4, pr // 3), GRAVY_DK)

    # ground contact shadow for craft/polish - separates the dog from the floor clearly
    c.ellipse(dog_cx + 10, base_y + 10, 260, 46, (12, 34, 30))

    # ---- Body (sitting): large rounded torso ----
    body_w, body_h = 420, 360
    body_cy = base_y - body_h // 2 - 40
    c.ellipse(dog_cx, body_cy, body_w // 2 + 16, body_h // 2 + 16, OUTLINE)
    c.ellipse(dog_cx, body_cy, body_w // 2, body_h // 2, GOLD_FUR)
    # cream belly/chest patch
    c.ellipse(dog_cx - 10, body_cy + 70, 150, 170, OUTLINE)
    c.ellipse(dog_cx - 10, body_cy + 70, 132, 152, CREAM)

    # ---- Front legs / paws sitting ----
    leg_y = base_y - 40
    # paw in gravy (dog's right, image-left) - flat on floor
    c.ellipse(dog_cx - 150, leg_y, 70, 46, OUTLINE)
    c.ellipse(dog_cx - 150, leg_y, 58, 36, CREAM)
    c.ellipse(dog_cx - 150, leg_y + 6, 50, 20, GRAVY)  # paw sitting in gravy puddle

    # raised paw ("who, me?" gesture) - lifted up near chest/face, clearly separated from
    # the body silhouette so the gesture reads instantly at thumbnail size
    raised_paw_x, raised_paw_y = dog_cx + 150, body_cy - 90
    c.line(dog_cx + 80, leg_y - 20, raised_paw_x, raised_paw_y, OUTLINE, 92)
    c.line(dog_cx + 80, leg_y - 20, raised_paw_x, raised_paw_y, CREAM, 76)
    c.ellipse(raised_paw_x, raised_paw_y, 64, 52, OUTLINE)
    c.ellipse(raised_paw_x, raised_paw_y, 54, 44, CREAM)
    # toe lines on raised paw (clearer separation, bigger)
    for dx in (-26, -8, 10, 28):
        c.line(raised_paw_x + dx, raised_paw_y - 34, raised_paw_x + dx, raised_paw_y - 6, OUTLINE, 11)
    c.ellipse(raised_paw_x - 8, raised_paw_y + 12, 34, 18, GRAVY)  # gravy on raised paw

    # small red bauble under the flat paw
    c.circle(dog_cx - 150, leg_y + 50, 22, OUTLINE)
    c.circle(dog_cx - 150, leg_y + 50, 16, RED)
    c.circle(dog_cx - 158, leg_y + 44, 5, WHITE)

    # tail tucked, with a small motion-blur hint (two faded arcs behind body)
    tail_x, tail_y = dog_cx - 190, body_cy + 150
    c.ellipse(tail_x, tail_y, 50, 24, OUTLINE)
    c.ellipse(tail_x, tail_y, 40, 16, GOLD_FUR_DK)
    c.ellipse(tail_x - 20, tail_y + 10, 34, 14, GOLD_FUR_DK)  # blur echo

    # ---- Head: big, expressive, tilted, turned toward up-left ----
    head_cx = dog_cx + 40
    head_cy = body_cy - 280
    head_r = 230

    # ears DOWN (floppy), drawn before head so head overlaps their tops
    ear_outline = OUTLINE
    # left ear (image-left)
    ear_l = [
        (head_cx - 200, head_cy - 60),
        (head_cx - 270, head_cy + 160),
        (head_cx - 120, head_cy + 190),
        (head_cx - 90, head_cy - 20),
    ]
    c.polygon(ear_l, ear_outline)
    ear_l_in = [
        (head_cx - 188, head_cy - 50),
        (head_cx - 250, head_cy + 148),
        (head_cx - 128, head_cy + 176),
        (head_cx - 96, head_cy - 14),
    ]
    c.polygon(ear_l_in, GOLD_FUR_DK)
    # right ear
    ear_r = [
        (head_cx + 190, head_cy - 70),
        (head_cx + 266, head_cy + 150),
        (head_cx + 110, head_cy + 186),
        (head_cx + 86, head_cy - 24),
    ]
    c.polygon(ear_r, ear_outline)
    ear_r_in = [
        (head_cx + 180, head_cy - 58),
        (head_cx + 248, head_cy + 138),
        (head_cx + 118, head_cy + 172),
        (head_cx + 92, head_cy - 18),
    ]
    c.polygon(ear_r_in, GOLD_FUR_DK)

    # head base
    c.ellipse(head_cx, head_cy, head_r + 16, head_r + 10, OUTLINE)
    c.ellipse(head_cx, head_cy, head_r, head_r - 6, GOLD_FUR)

    # cream muzzle area (lower half of face), slightly off-center toward the raised paw side
    muzzle_cx, muzzle_cy = head_cx + 20, head_cy + 110
    c.ellipse(muzzle_cx, muzzle_cy, 150, 110, OUTLINE)
    c.ellipse(muzzle_cx, muzzle_cy, 134, 96, CREAM)

    # gravy smear on muzzle and one cheek
    c.ellipse(muzzle_cx + 60, muzzle_cy - 10, 46, 30, GRAVY)
    c.ellipse(muzzle_cx + 90, muzzle_cy - 40, 24, 18, GRAVY)
    c.ellipse(head_cx + 150, head_cy + 10, 30, 22, GRAVY)  # cheek smear

    # tinsel on dog ear (small silver/gold squiggle on right ear)
    tinsel_pts = [(head_cx + 150, head_cy + 20), (head_cx + 180, head_cy + 60),
                  (head_cx + 160, head_cy + 100), (head_cx + 190, head_cy + 140)]
    c.polyline(tinsel_pts, (235, 235, 245), 10)
    c.polyline(tinsel_pts, GOLD_ORNAMENT, 5)

    # nose (big, dark, rounded triangle-ish via ellipse)
    nose_x, nose_y = muzzle_cx + 10, muzzle_cy - 55
    c.ellipse(nose_x, nose_y, 46, 34, OUTLINE)
    c.ellipse(nose_x, nose_y, 38, 26, (30, 22, 20))
    c.ellipse(nose_x - 10, nose_y - 8, 10, 6, (90, 80, 78))  # nose highlight

    # drumstick sticking out of the side of its mouth
    stick_x0, stick_y0 = muzzle_cx + 70, muzzle_cy - 10
    stick_x1, stick_y1 = muzzle_cx + 230, muzzle_cy - 60
    c.line(stick_x0, stick_y0, stick_x1, stick_y1, OUTLINE, 56)
    c.line(stick_x0, stick_y0, stick_x1, stick_y1, TURKEY, 44)
    c.circle(stick_x1, stick_y1, 34, OUTLINE)
    c.circle(stick_x1, stick_y1, 27, (235, 224, 212))  # bone end
    # a bite mark on the drumstick meat
    c.circle((stick_x0 + stick_x1) // 2, (stick_y0 + stick_y1) // 2, 20, TURKEY_DK)

    # mouth line (slightly open, worried, under the drumstick) - simple curved stroke
    mouth_pts = [(muzzle_cx - 50, muzzle_cy + 20), (muzzle_cx + 10, muzzle_cy + 45), (muzzle_cx + 60, muzzle_cy + 15)]
    c.polyline(mouth_pts, OUTLINE, 10)

    # ---- Eyes: enormous guilty side-eye, both pupils pushed to upper-left, raised worried eyebrows ----
    eye_y = head_cy - 40
    eye_positions = [(head_cx - 90, eye_y, 82, 74), (head_cx + 70, eye_y - 10, 90, 80)]
    for (ex, ey, erx, ery) in eye_positions:
        # big white sclera (right eye slightly larger/closer to viewer for emphasis)
        c.ellipse(ex, ey, erx, ery, OUTLINE)
        c.ellipse(ex, ey, erx - 12, ery - 12, WHITE)
        # pupil pushed hard into the upper-left corner of the eye (exaggerated side-eye,
        # deliberately avoiding looking at the turkey on the right) - lots of white showing
        # on the right/bottom of the eye sells the "caught" guilt instantly.
        pupil_x = ex - erx * 0.42
        pupil_y = ey - ery * 0.40
        pr = 32 if erx > 85 else 28
        c.circle(pupil_x, pupil_y, pr, (40, 26, 20))
        c.circle(pupil_x, pupil_y, pr - 6, (20, 14, 12))
        c.circle(pupil_x - 9, pupil_y - 9, 8, WHITE)  # eye glint
        # lower eyelid droop (worried) - thick arc under the eye
        c.line(ex - erx + 6, ey + ery - 18, ex + erx - 6, ey + ery - 26, GOLD_FUR_DK, 12)

    # raised worried eyebrows: thick dark strokes angled up and outward, steeper for more panic
    c.line(head_cx - 160, eye_y - 70, head_cx - 40, eye_y - 118, OUTLINE, 20)
    c.line(head_cx + 0, eye_y - 122, head_cx + 130, eye_y - 62, OUTLINE, 20)

    # ears "down" worry wrinkles above eyes (small flat arcs)
    c.line(head_cx - 140, eye_y - 40, head_cx - 90, eye_y - 60, GOLD_FUR_DK, 8)
    c.line(head_cx + 40, eye_y - 60, head_cx + 100, eye_y - 36, GOLD_FUR_DK, 8)

    # ---- Santa hat, askew, sliding over one ear ----
    hat_base_cx, hat_base_cy = head_cx - 40, head_cy - 190
    hat_tip_x, hat_tip_y = hat_base_cx - 160, hat_base_cy - 120
    hat_pts = [
        (hat_base_cx - 150, hat_base_cy + 40),
        (hat_tip_x, hat_tip_y),
        (hat_base_cx + 170, hat_base_cy - 30),
    ]
    c.polygon(hat_pts, OUTLINE)
    hat_pts_in = [
        (hat_base_cx - 138, hat_base_cy + 30),
        (hat_tip_x + 10, hat_tip_y + 8),
        (hat_base_cx + 156, hat_base_cy - 26),
    ]
    c.polygon(hat_pts_in, RED)
    hat_shade = [
        (hat_base_cx - 138, hat_base_cy + 30),
        (hat_base_cx + 20, hat_base_cy - 60),
        (hat_base_cx + 156, hat_base_cy - 26),
    ]
    c.polygon(hat_shade, RED_DK)
    # white brim band, askew
    c.ellipse(hat_base_cx + 10, hat_base_cy, 190, 50, OUTLINE)
    c.ellipse(hat_base_cx + 10, hat_base_cy, 176, 40, WHITE)
    # pompom at the tip
    c.circle(hat_tip_x, hat_tip_y, 34, OUTLINE)
    c.circle(hat_tip_x, hat_tip_y, 26, WHITE)


def draw_caption(c):
    text = "IT WASN'T ME."
    scale = 19
    spacing = 1
    tw = text_width(text, scale, spacing)
    th = 7 * scale

    pad_x, pad_y = 76, 54
    box_w = tw + pad_x * 2
    box_h = th + pad_y * 2
    box_cx = W // 2
    box_cy = int(H * 0.13)
    bx0 = box_cx - box_w // 2
    by0 = box_cy - box_h // 2
    bx1 = bx0 + box_w
    by1 = by0 + box_h

    # speech-bubble body: rounded rect via ellipse corners + rects, extra-thick outline for
    # maximum thumbnail readability
    c.rect(bx0 - 20, by0 - 20, bx1 + 20, by1 + 20, OUTLINE)
    c.rect(bx0, by0, bx1, by1, WHITE)
    # corner rounding patches
    for (cxp, cyp) in [(bx0, by0), (bx1, by0), (bx0, by1), (bx1, by1)]:
        c.circle(cxp, cyp, 20, OUTLINE)
        c.circle(cxp, cyp, 14, WHITE)

    # little tail pointing down-left toward the dog's head
    tail_pts_outline = [(bx0 + 70, by1 - 10), (bx0 - 46, by1 + 96), (bx0 + 154, by1 - 10)]
    c.polygon(tail_pts_outline, OUTLINE)
    tail_pts = [(bx0 + 78, by1 - 22), (bx0 - 22, by1 + 72), (bx0 + 142, by1 - 22)]
    c.polygon(tail_pts, WHITE)

    # subtle drop-shadow behind the text for extra pop/contrast, then the text itself
    draw_text(c, text, bx0 + pad_x + 4, by0 + pad_y + 4, scale, (190, 60, 50), spacing)
    draw_text(c, text, bx0 + pad_x, by0 + pad_y, scale, (18, 14, 12), spacing)


def main():
    scene = build_scene()
    draw_table_and_mess(scene)
    draw_dog(scene)
    draw_caption(scene)

    final = scene.downscale_box(SS)

    out_dir = "/output"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")
    write_png(out_path, final)
    os.chmod(out_path, 0o644)

    size = os.path.getsize(out_path)
    print(f"Wrote {out_path}: {final.w}x{final.h}, {size} bytes")


if __name__ == "__main__":
    main()
