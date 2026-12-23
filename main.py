"""Cat Crime Scene: Wordless Comedy.

Pure stdlib rasterizer and PNG encoder. Draws one 1024x1024 image with no
text or lettering. Deterministic output built for thumbnail readability.
"""

import math
import random
import struct
import zlib
from pathlib import Path

OUT_PATH = Path("/output/entry.png")
SIZE = 1024
SS = 2
SEED = 7314


class Canvas:
    """RGB canvas addressed in logical units with supersampled storage."""

    def __init__(self, size, scale):
        self.scale = scale
        self.lw = size
        self.lh = size
        self.w = size * scale
        self.h = size * scale
        self.buf = bytearray(self.w * self.h * 3)
        self.clip = None

    def set_clip(self, cx, cy, rx, ry):
        s = self.scale
        self.clip = (cx * s, cy * s, rx * s, ry * s)

    def clear_clip(self):
        self.clip = None

    def blend(self, x, y, col, a=1.0):
        if a <= 0.0 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        cl = self.clip
        if cl is not None:
            dx = (x + 0.5 - cl[0]) / cl[2]
            dy = (y + 0.5 - cl[1]) / cl[3]
            if dx * dx + dy * dy > 1.0:
                return
        i = (y * self.w + x) * 3
        b = self.buf
        if a >= 1.0:
            b[i] = col[0]
            b[i + 1] = col[1]
            b[i + 2] = col[2]
        else:
            b[i] = int(b[i] + (col[0] - b[i]) * a)
            b[i + 1] = int(b[i + 1] + (col[1] - b[i + 1]) * a)
            b[i + 2] = int(b[i + 2] + (col[2] - b[i + 2]) * a)

    def row(self, x0, x1, y, col, a=1.0):
        for x in range(max(0, x0), min(self.w, x1 + 1)):
            self.blend(x, y, col, a)

    def vgrad(self, x0, x1, y0, y1, top, bottom):
        x0 = max(0, x0)
        x1 = min(self.lw, x1)
        y0 = max(0, y0)
        y1 = min(self.lh, y1)
        span = max(1, y1 - y0)
        for ly in range(y0, y1):
            t = (ly - y0) / span
            col = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
            py = ly * self.scale
            for pyy in range(py, py + self.scale):
                self.row(x0 * self.scale, x1 * self.scale - 1, pyy, col)

    def ellipse(self, cx, cy, rx, ry, col, a=1.0):
        s = self.scale
        cx *= s
        cy *= s
        rx *= s
        ry *= s
        x0 = max(0, int(cx - rx))
        x1 = min(self.w - 1, int(cx + rx) + 1)
        y0 = max(0, int(cy - ry))
        y1 = min(self.h - 1, int(cy + ry) + 1)
        inv_rx = 1.0 / rx
        inv_ry = 1.0 / ry
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - cy) * inv_ry
            if dy * dy > 1.0:
                continue
            half = rx * math.sqrt(1.0 - dy * dy)
            for x in range(max(x0, int(cx - half)), min(x1, int(cx + half)) + 1):
                self.blend(x, y, col, a)

    def rotated_ellipse(self, cx, cy, rx, ry, angle, col, a=1.0):
        s = self.scale
        cx *= s
        cy *= s
        rx *= s
        ry *= s
        ca = math.cos(-angle)
        sa = math.sin(-angle)
        reach = max(rx, ry)
        x0 = max(0, int(cx - reach))
        x1 = min(self.w - 1, int(cx + reach) + 1)
        y0 = max(0, int(cy - reach))
        y1 = min(self.h - 1, int(cy + reach) + 1)
        for y in range(y0, y1 + 1):
            oy = y + 0.5 - cy
            for x in range(x0, x1 + 1):
                ox = x + 0.5 - cx
                ux = ox * ca - oy * sa
                uy = ox * sa + oy * ca
                if (ux * ux) / (rx * rx) + (uy * uy) / (ry * ry) <= 1.0:
                    self.blend(x, y, col, a)

    def polygon(self, pts, col, a=1.0):
        if len(pts) < 3:
            return
        s = self.scale
        p = [(x * s, y * s) for x, y in pts]
        ys = [q[1] for q in p]
        y0 = max(0, int(min(ys)))
        y1 = min(self.h - 1, int(max(ys)) + 1)
        n = len(p)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                ax, ay = p[i]
                bx, by = p[(i + 1) % n]
                if (ay <= yc < by) or (by <= yc < ay):
                    t = (yc - ay) / (by - ay)
                    xs.append(ax + t * (bx - ax))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                for x in range(max(0, int(xs[j])), min(self.w - 1, int(xs[j + 1])) + 1):
                    self.blend(x, y, col, a)

    def line(self, x1, y1, x2, y2, width, col, a=1.0):
        s = self.scale
        x1 *= s
        y1 *= s
        x2 *= s
        y2 *= s
        width *= s
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(dist / max(1.0, width * 0.30)))
        half = width * 0.5
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(
                (x1 + (x2 - x1) * t) / s,
                (y1 + (y2 - y1) * t) / s,
                half / s,
                half / s,
                col,
                a,
            )

    def polyline(self, pts, width, col, a=1.0):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], width, col, a)

    def soft_shadow(self, cx, cy, rx, ry, strength=0.35, col=(70, 45, 35)):
        s = self.scale
        cx *= s
        cy *= s
        rx *= s
        ry *= s
        for y in range(max(0, int(cy - ry)), min(self.h - 1, int(cy + ry)) + 1):
            dy = (y + 0.5 - cy) / ry
            for x in range(max(0, int(cx - rx)), min(self.w - 1, int(cx + rx)) + 1):
                dx = (x + 0.5 - cx) / rx
                r = math.sqrt(dx * dx + dy * dy)
                if r < 1.0:
                    self.blend(x, y, col, strength * (1.0 - r) ** 2)


def bezier(pts, samples=48):
    out = []
    for i in range(samples + 1):
        t = i / samples
        mt = 1.0 - t
        out.append((
            (mt ** 3) * pts[0][0] + 3 * (mt ** 2) * t * pts[1][0] + 3 * mt * (t ** 2) * pts[2][0] + (t ** 3) * pts[3][0],
            (mt ** 3) * pts[0][1] + 3 * (mt ** 2) * t * pts[1][1] + 3 * mt * (t ** 2) * pts[2][1] + (t ** 3) * pts[3][1],
        ))
    return out


def outlined_ellipse(c, cx, cy, rx, ry, fill, outline, ow):
    c.ellipse(cx, cy, rx + ow, ry + ow, outline)
    c.ellipse(cx, cy, rx, ry, fill)


def paw_print(c, x, y, r, angle, pad, rim=None):
    if rim is not None:
        c.rotated_ellipse(x, y + r * 0.18, r * 1.10, r * 0.86, angle, rim)
        for k in range(4):
            ang = -2.45 + k * 0.5
            tx = x + math.cos(ang) * r * 1.30
            ty = y - abs(math.sin(ang)) * r * 1.20
            c.ellipse(tx, ty, r * 0.48, r * 0.46, rim)
    c.rotated_ellipse(x, y + r * 0.22, r * 0.78, r * 0.58, angle, pad)
    for k in range(4):
        ang = -2.45 + k * 0.5
        tx = x + math.cos(ang) * r * 1.22
        ty = y - abs(math.sin(ang)) * r * 1.12
        c.ellipse(tx, ty, r * 0.30, r * 0.28, pad)


def leaf(c, x, y, length, width, angle, fill, vein=True):
    ca = math.cos(angle)
    sa = math.sin(angle)
    steps = 14
    top = []
    bot = []
    for i in range(steps + 1):
        t = i / steps
        along = t * length
        half = width * (math.sin(math.pi * t) ** 0.65)
        px = x + ca * along
        py = y + sa * along
        top.append((px - sa * half, py + ca * half))
        bot.append((px + sa * half, py - ca * half))
    pts = top + bot[::-1]
    c.polygon([(px + (px - x) * 0.04, py + (py - y) * 0.04) for px, py in pts], INK)
    c.polygon(pts, fill)
    if vein:
        c.line(x + ca * 4, y + sa * 4, x + ca * (length - 5), y + sa * (length - 5), 4, GREEN_LIGHT, 0.75)



def downscale(canvas, scale):
    w, h = canvas.w, canvas.h
    ow, oh = w // scale, h // scale
    src = canvas.buf
    out = bytearray(ow * oh * 3)
    inv = 1.0 / (scale * scale)
    for y in range(oh):
        for x in range(ow):
            r = g = b = 0
            for yy in range(scale):
                base = ((y * scale + yy) * w + x * scale) * 3
                for xx in range(scale):
                    i = base + xx * 3
                    r += src[i]
                    g += src[i + 1]
                    b += src[i + 2]
            j = (y * ow + x) * 3
            out[j] = int(r * inv)
            out[j + 1] = int(g * inv)
            out[j + 2] = int(b * inv)
    return ow, oh, out


def write_png(path, w, h, rgb):
    def chunk(tag, data):
        payload = tag + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)

    stride = w * 3
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


INK = (33, 25, 21)
WALL_TOP = (255, 240, 217)
WALL_BOT = (248, 213, 174)
FLOOR_TOP = (219, 164, 115)
FLOOR_BOT = (168, 111, 72)
RUG = (192, 60, 52)
RUG_INNER = (226, 108, 76)
RUG_GOLD = (245, 198, 110)
TERRA = (208, 114, 66)
TERRA_DARK = (161, 76, 44)
TERRA_LIGHT = (235, 158, 109)
SOIL = (96, 62, 40)
SOIL_DARK = (66, 41, 26)
SOIL_LIGHT = (139, 98, 66)
GREEN = (74, 162, 84)
GREEN_DARK = (38, 110, 54)
GREEN_LIGHT = (152, 206, 120)
ORANGE = (251, 152, 61)
ORANGE_DARK = (208, 101, 33)
ORANGE_LIGHT = (255, 188, 108)
WHITE = (255, 250, 240)
CREAM = (255, 253, 245)
PINK = (246, 158, 158)
EYE = (252, 253, 251)
PUPIL = (36, 31, 28)
SKY_TOP = (208, 238, 251)
SKY_BOT = (148, 200, 231)


def draw_background(c):
    c.vgrad(0, 1024, 0, 640, WALL_TOP, WALL_BOT)
    c.vgrad(0, 1024, 640, 1024, FLOOR_TOP, FLOOR_BOT)

    c.polygon([(0, 618), (1024, 618), (1024, 646), (0, 646)], (251, 232, 204))
    c.line(0, 618, 1024, 618, 7, (203, 172, 138))
    c.line(0, 646, 1024, 646, 7, (146, 104, 74))
    for bx in range(-60, 1080, 132):
        c.line(bx, 646, bx + 96, 1024, 3, (150, 97, 62), 0.4)

    fx0, fy0, fx1, fy1 = 62, 76, 352, 454
    c.polygon([(fx0 - 20, fy0 - 20), (fx1 + 20, fy0 - 20), (fx1 + 20, fy1 + 20), (fx0 - 20, fy1 + 20)], (252, 242, 224))
    c.vgrad(fx0, fx1, fy0, fy1, SKY_TOP, SKY_BOT)
    c.ellipse(126, 168, 46, 24, (246, 253, 255), 0.9)
    c.ellipse(176, 158, 34, 19, (246, 253, 255), 0.9)
    c.ellipse(272, 252, 42, 22, (246, 253, 255), 0.6)
    mx = (fx0 + fx1) // 2
    my = (fy0 + fy1) // 2
    c.polygon([(mx - 9, fy0), (mx + 9, fy0), (mx + 9, fy1), (mx - 9, fy1)], (253, 245, 227))
    c.polygon([(fx0, my - 8), (fx1, my - 8), (fx1, my + 8), (fx0, my + 8)], (253, 245, 227))
    c.line(fx0 - 20, fy0 - 20, fx1 + 20, fy0 - 20, 6, (255, 251, 236))
    c.line(fx0 - 20, fy0 - 20, fx0 - 20, fy1 + 20, 6, (255, 251, 236))
    c.line(fx1 + 20, fy0 - 20, fx1 + 20, fy1 + 20, 6, (219, 200, 172))
    c.line(fx0 - 20, fy1 + 20, fx1 + 20, fy1 + 20, 6, (219, 200, 172))
    c.polygon([(fx0 - 38, fy1 + 18), (fx1 + 38, fy1 + 18), (fx1 + 28, fy1 + 44), (fx0 - 28, fy1 + 44)], (252, 240, 219))
    c.line(fx0 - 38, fy1 + 18, fx1 + 38, fy1 + 18, 5, (205, 178, 145))

    # Simple wall clock, tick marks only, no numerals
    c.ellipse(848, 194, 84, 84, (226, 198, 162), 0.5)
    c.ellipse(848, 190, 80, 80, INK)
    c.ellipse(848, 190, 72, 72, TERRA_DARK)
    c.ellipse(848, 190, 62, 62, (255, 252, 242))
    for k in range(12):
        ang = k * math.pi / 6
        r0 = 48 if k % 3 else 42
        c.line(848 + math.cos(ang) * r0, 190 + math.sin(ang) * r0,
               848 + math.cos(ang) * 56, 190 + math.sin(ang) * 56, 5, INK, 0.85)
    c.line(848, 190, 848 + 30, 190 - 24, 8, INK)
    c.line(848, 190, 848, 190 - 44, 6, INK)
    c.ellipse(848, 190, 8, 8, TERRA_DARK)

    c.polygon([(fx0, fy0), (fx1, fy0), (744, 972), (392, 1006)], (255, 246, 214), 0.20)
    c.polygon([(fx0 + 46, fy0), (fx1 - 34, fy0), (604, 942), (424, 972)], (255, 252, 230), 0.16)

    c.soft_shadow(500, 936, 482, 170, 0.28)
    c.ellipse(500, 916, 476, 180, RUG)
    c.ellipse(500, 916, 444, 156, RUG_GOLD)
    c.ellipse(500, 916, 426, 144, RUG_INNER)
    c.ellipse(500, 916, 396, 120, RUG)
    for ang in range(0, 360, 45):
        dx = 500 + 410 * math.cos(math.radians(ang))
        dy = 916 + 132 * math.sin(math.radians(ang))
        c.polygon([(dx, dy - 14), (dx + 10, dy), (dx, dy + 14), (dx - 10, dy)], RUG_GOLD)


def draw_mess(c):
    c.soft_shadow(856, 892, 158, 48, 0.36)

    # Tipped flowerpot lying on its side, wide mouth to the left
    body = [(730, 650), (956, 708), (958, 808), (730, 872)]
    c.polygon(body, TERRA_DARK)
    c.polygon([(742, 664), (944, 720), (946, 796), (742, 858)], TERRA)
    c.ellipse(955, 758, 22, 52, TERRA_DARK)
    c.ellipse(955, 758, 14, 44, TERRA_LIGHT)
    c.line(818, 672, 818, 850, 8, TERRA_DARK, 0.38)
    c.line(886, 692, 886, 828, 8, TERRA_DARK, 0.38)
    c.line(772, 664, 772, 858, 8, TERRA_LIGHT, 0.55)
    # Base band
    c.line(912, 712, 912, 806, 14, TERRA_DARK, 0.55)
    c.polyline([(730, 650), (956, 708), (958, 808), (730, 872), (730, 650)], 13, INK)

    # Flared mouth lip and dark interior
    c.ellipse(722, 761, 70, 130, INK)
    c.ellipse(722, 761, 62, 122, TERRA_LIGHT)
    c.ellipse(722, 761, 52, 112, TERRA)
    c.ellipse(730, 761, 40, 100, (78, 46, 29))
    c.ellipse(726, 757, 32, 90, (50, 30, 19))
    c.line(664, 668, 664, 854, 9, TERRA_LIGHT, 0.65)
    c.line(682, 660, 682, 862, 5, (255, 210, 170), 0.5)

    # Soil heap and a trail of spilled soil toward the cat
    heaps = [
        (746, 848, 86, 55),
        (686, 872, 92, 58),
        (622, 890, 82, 50),
        (566, 902, 62, 38),
        (802, 884, 72, 46),
        (660, 838, 60, 36),
    ]
    for hx, hy, hrx, hry in heaps:
        c.ellipse(hx, hy, hrx + 6, hry + 6, INK)
    for hx, hy, hrx, hry in heaps:
        c.ellipse(hx, hy, hrx, hry, SOIL)
    c.polygon([(700, 824), (740, 846), (716, 878), (654, 888), (612, 862), (646, 830)], SOIL)
    c.ellipse(700, 860, 60, 26, SOIL_LIGHT, 0.5)

    rnd = random.Random(SEED)
    for _ in range(240):
        a = rnd.random() * math.tau
        rr = rnd.random() ** 0.55
        sx = 690 + math.cos(a) * 176 * rr
        sy = 868 + math.sin(a) * 58 * rr
        sz = 1.6 + rnd.random() * 3.0
        c.ellipse(sx, sy, sz, sz * 0.75, SOIL_DARK if rnd.random() < 0.62 else SOIL_LIGHT, 0.6)

    # Loose clumps on the rug
    for cx, cy, cr in ((548, 930, 13), (512, 918, 9), (586, 952, 10), (764, 936, 12), (836, 914, 9)):
        c.ellipse(cx, cy, cr + 3, cr * 0.8 + 3, INK)
        c.ellipse(cx, cy, cr, cr * 0.8, SOIL)

    # Big clear paw prints tracking from pot to cat
    prints = [(796, 812, 30, -0.40), (728, 840, 33, -0.35), (658, 862, 36, -0.30), (588, 882, 38, -0.25)]
    for px, py, pr, ang in prints:
        paw_print(c, px, py, pr, ang, (44, 27, 17), (178, 134, 96))

    # Plant sprawled out of the pot onto the floor
    stems = [
        [(742, 792), (800, 900), (872, 962), (952, 986)],
        [(744, 782), (820, 850), (900, 900), (972, 896)],
        [(746, 800), (792, 940), (846, 1000), (912, 1014)],
    ]
    for stem in stems:
        c.polyline(stem, 14, INK)
        c.polyline(stem, 8, GREEN_DARK)
    leaf(c, 930, 974, 88, 31, 0.55, GREEN)
    leaf(c, 950, 888, 70, 27, -0.02, GREEN)
    leaf(c, 850, 998, 82, 29, 0.72, GREEN_DARK)
    leaf(c, 892, 906, 76, 27, 0.22, GREEN)
    leaf(c, 812, 1000, 58, 22, 0.15, GREEN_DARK)
    leaf(c, 752, 810, 58, 21, 1.05, GREEN)

    # Broken saucer shard under the tail curl
    shard = [(700, 946), (772, 930), (808, 984), (738, 1002)]
    c.polygon([(x, y + 3) for x, y in shard], INK)
    c.polygon(shard, CREAM)
    c.polyline([(700, 946), (772, 930), (808, 984)], 8, (74, 104, 152))
    c.line(722, 960, 786, 946, 6, (255, 255, 250))
    c.line(772, 930, 748, 996, 4, (206, 200, 186))
    c.polygon([(668, 992), (706, 978), (720, 1010), (682, 1020)], (240, 235, 222))
    c.polyline([(668, 992), (706, 978), (720, 1010)], 6, (74, 104, 152))


def draw_cat(c):
    c.soft_shadow(468, 902, 216, 56, 0.40)

    # Tail sweeping forward to curl around the shard
    tail = bezier([(318, 792), (286, 972), (520, 1004), (704, 966)], 52)
    c.polyline(tail, 64, INK)
    c.polyline(tail, 50, ORANGE)
    for i in range(9, len(tail) - 4, 7):
        x, y = tail[i]
        ang = math.atan2(tail[i + 1][1] - tail[i - 1][1], tail[i + 1][0] - tail[i - 1][0]) + math.pi / 2
        c.set_clip(x, y, 27, 27)
        c.rotated_ellipse(x, y, 30, 11, ang, ORANGE_DARK, 0.95)
        c.clear_clip()
    c.ellipse(706, 962, 30, 26, ORANGE_LIGHT)

    # Sitting body
    outlined_ellipse(c, 468, 698, 170, 196, ORANGE, INK, 9)
    outlined_ellipse(c, 386, 770, 90, 116, ORANGE, INK, 8)
    c.ellipse(468, 744, 104, 142, WHITE)
    c.ellipse(468, 744, 95, 133, CREAM)

    # Body stripes stay inside the silhouette
    c.set_clip(468, 698, 170, 196)
    for yy in (624, 682, 740, 796):
        c.rotated_ellipse(310, yy, 40, 13, 0.35, ORANGE_DARK, 0.95)
        c.rotated_ellipse(626, yy, 40, 13, -0.35, ORANGE_DARK, 0.95)
    c.clear_clip()

    # Front paws
    for px in (398, 538):
        outlined_ellipse(c, px, 862, 52, 44, WHITE, INK, 8)
        for k in (-18, 0, 18):
            c.ellipse(px + k, 852, 8, 7, PINK, 0.8)

    # Raised arm with paw up near the cheek
    c.line(576, 706, 606, 604, 54, INK)
    c.line(576, 706, 606, 604, 40, ORANGE)
    outlined_ellipse(c, 612, 582, 44, 50, ORANGE, INK, 8)
    c.ellipse(614, 606, 25, 18, WHITE)
    for k in (-13, 0, 13):
        c.ellipse(614 + k, 610, 6, 5, PINK, 0.9)

    # Ears
    for ear, inner in (
        ([(344, 398), (368, 276), (458, 342)], [(370, 380), (386, 306), (438, 350)]),
        ([(592, 398), (568, 276), (478, 342)], [(566, 380), (550, 306), (498, 350)]),
    ):
        c.polygon([(x, y + 5) for x, y in ear], INK)
        c.polygon(ear, ORANGE)
        c.polygon(inner, PINK)
    c.line(368, 296, 352, 272, 6, ORANGE_LIGHT)
    c.line(566, 296, 582, 272, 6, ORANGE_LIGHT)

    outlined_ellipse(c, 468, 456, 148, 132, ORANGE, INK, 9)
    for sx in (428, 468, 508):
        c.rotated_ellipse(sx, 352, 11, 27, 0.08 * (sx - 468), ORANGE_DARK, 0.95)
    c.ellipse(468, 404, 70, 15, ORANGE_LIGHT, 0.45)

    # Muzzle
    c.ellipse(468, 524, 84, 52, WHITE)
    c.ellipse(434, 506, 40, 31, WHITE)
    c.ellipse(502, 506, 40, 31, WHITE)

    # Wide innocent eyes, pupils pushed away from the mess
    for ex in (410, 526):
        outlined_ellipse(c, ex, 452, 46, 52, EYE, INK, 5)
        c.ellipse(ex - 12, 454, 24, 29, PUPIL)
        c.ellipse(ex - 21, 442, 10, 11, (255, 255, 255))
        c.ellipse(ex - 3, 468, 5, 5, (255, 255, 255), 0.8)
    c.line(388, 392, 432, 380, 6, ORANGE_DARK)
    c.line(510, 380, 554, 392, 6, ORANGE_DARK)

    # Nose and whistling mouth
    c.polygon([(455, 498), (481, 498), (468, 514)], PINK)
    c.line(468, 514, 468, 528, 4, INK)
    c.ellipse(468, 542, 13, 15, (80, 40, 34))
    c.ellipse(468, 547, 7, 8, (152, 84, 71))

    # Whiskers
    for sy in (494, 514, 534):
        c.line(394, sy, 314, sy - 14, 4, INK, 0.9)
        c.line(542, sy, 622, sy - 14, 4, INK, 0.9)

    c.ellipse(468, 570, 26, 12, CREAM, 0.6)
    # Small bead of stress, no lettering
    c.polygon([(630, 352), (642, 374), (630, 384), (618, 374)], (150, 208, 236))


def main():
    c = Canvas(SIZE, SS)
    draw_background(c)
    draw_mess(c)
    draw_cat(c)
    w, h, rgb = downscale(c, SS)
    write_png(OUT_PATH, w, h, rgb)
    print(f"wrote {OUT_PATH} {w}x{h} {OUT_PATH.stat().st_size} bytes")


if __name__ == "__main__":
    main()
