#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted robot's first sourdough.

One procedural picture, drawn entirely in code with a small stdlib
rasterizer (no Pillow in the grader image, no external assets, no
network). Rendered at 2x and box-downsampled for smooth edges, then
encoded as a PNG with zlib. Deterministic: two runs write identical
bytes to /output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png locally).

The joke, readable at a glance: a tiny earnest kitchen robot, face and
apron dusted white after losing a fight with a flour bag, hoists a
hilariously lopsided sourdough overhead. One eye glows wide with hope,
the other squints with pride, and the loaf sags over the edge of its
board like it is about to slide off.
"""
import binascii
import math
import os
import random
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor

# ---------------------------------------------------------------- palette
INK = (74, 44, 32)          # warm brown outline
CREAM = (255, 243, 219)
WALL_TOP = (255, 231, 196)
WALL_BOT = (247, 199, 148)
WOOD = (176, 116, 66)
WOOD_D = (138, 84, 44)
WOOD_L = (205, 150, 92)
MINT = (94, 184, 166)
MINT_D = (58, 140, 126)
MINT_L = (150, 220, 202)
SCREEN = (23, 52, 58)
AMBER = (255, 183, 64)
AMBER_L = (255, 220, 130)
RED = (214, 74, 60)
PINK = (255, 150, 140)
CRUST = (196, 118, 48)
CRUST_D = (150, 82, 32)
CRUST_L = (232, 164, 84)
DOUGH = (250, 226, 178)
FLOUR = (255, 252, 244)
SKY = (186, 226, 232)
LEAF = (96, 160, 92)


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w * SS, h * SS
        self.px = bytearray(self.w * self.h * 3)

    def _set(self, x, y, color, alpha=1.0):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            if alpha >= 1.0:
                self.px[i:i + 3] = bytes(color)
            elif alpha > 0.0:
                keep = 1.0 - alpha
                self.px[i] = int(self.px[i] * keep + color[0] * alpha)
                self.px[i + 1] = int(self.px[i + 1] * keep + color[1] * alpha)
                self.px[i + 2] = int(self.px[i + 2] * keep + color[2] * alpha)

    def gradient(self, top, bot):
        for y in range(self.h):
            t = y / max(1, self.h - 1)
            c = bytes(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            row = c * self.w
            self.px[y * self.w * 3:(y + 1) * self.w * 3] = row

    def _row(self, yy, x0, x1, color, alpha):
        """Fill one scanline span; slice assignment keeps big shapes fast
        enough for the grader's 60-second run budget."""
        if yy < 0 or yy >= self.h:
            return
        x0, x1 = max(0, x0), min(self.w - 1, x1)
        if x1 < x0:
            return
        if alpha >= 1.0:
            i = (yy * self.w + x0) * 3
            self.px[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)
        else:
            for xx in range(x0, x1 + 1):
                self._set(xx, yy, color, alpha)

    def rect(self, x, y, w, h, color, alpha=1.0):
        x0, y0 = int(x * SS), int(y * SS)
        x1, y1 = int((x + w) * SS), int((y + h) * SS)
        for yy in range(max(0, y0), min(self.h, y1)):
            self._row(yy, x0, x1 - 1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            half = rx * math.sqrt(1 - t * t)
            self._row(yy, int(cx - half), int(cx + half), color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def rrect(self, x, y, w, h, r, color, alpha=1.0):
        self.rect(x + r, y, w - 2 * r, h, color, alpha)
        self.rect(x, y + r, w, h - 2 * r, color, alpha)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color, alpha)

    def polygon(self, pts, color, alpha=1.0):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    nodes.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._row(yy, int(nodes[i]), int(nodes[i + 1]), color, alpha)

    def line(self, p1, p2, width, color, alpha=1.0):
        steps = max(2, int(math.hypot(p2[0] - p1[0], p2[1] - p1[1]) * SS))
        for i in range(steps + 1):
            t = i / steps
            self.circle(p1[0] + (p2[0] - p1[0]) * t,
                        p1[1] + (p2[1] - p1[1]) * t, width / 2, color, alpha)

    def curve(self, p0, p1, p2, width, color, alpha=1.0):
        for i in range(81):
            t = i / 80
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            self.circle(x, y, width / 2, color, alpha)

    def outline_ellipse(self, cx, cy, rx, ry, color, width=7):
        self.ellipse(cx, cy, rx + width / 2, ry + width / 2, INK)
        self.ellipse(cx, cy, rx - width / 2, ry - width / 2, color)

    def outline_rrect(self, x, y, w, h, r, color, width=7):
        self.rrect(x - width / 2, y - width / 2, w + width, h + width,
                   r + width / 2, INK)
        self.rrect(x + width / 2, y + width / 2, w - width, h - width,
                   max(2, r - width / 2), color)

    def downsample(self):
        out = bytearray(W * H * 3)
        sw = self.w
        for y in range(H):
            for x in range(W):
                i = ((2 * y) * sw + 2 * x) * 3
                j = (y * W + x) * 3
                for c in range(3):
                    out[j + c] = (self.px[i + c] + self.px[i + 3 + c] +
                                  self.px[i + sw * 3 + c] +
                                  self.px[i + sw * 3 + 3 + c]) // 4
        return out


# ------------------------------------------------------------------- font
GLYPHS = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    " ": ["....."] * 7,
}


def text(cv, s, cx, cy, scale, color):
    w = len(s) * 6 * scale - scale
    x = cx - w / 2
    for ch in s:
        glyph = GLYPHS[ch]
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit == "#":
                    cv.rrect(x + col * scale, cy + row * scale,
                             scale, scale, scale * 0.32, color)
        x += 6 * scale


def star(cv, cx, cy, r, color, alpha=1.0):
    cv.polygon([(cx, cy - r), (cx + r * 0.22, cy - r * 0.22),
                (cx + r, cy), (cx + r * 0.22, cy + r * 0.22),
                (cx, cy + r), (cx - r * 0.22, cy + r * 0.22),
                (cx - r, cy), (cx - r * 0.22, cy - r * 0.22)], color, alpha)


def heart(cv, cx, cy, s, color, alpha=1.0):
    cv.circle(cx - s * 0.45, cy - s * 0.25, s * 0.52, color, alpha)
    cv.circle(cx + s * 0.45, cy - s * 0.25, s * 0.52, color, alpha)
    cv.polygon([(cx - s * 0.92, cy), (cx + s * 0.92, cy),
                (cx, cy + s * 1.05)], color, alpha)


def flour_cloud(cv, cx, cy, s, alpha=0.85):
    for dx, dy, r in ((-0.8, 0.15, 0.55), (-0.3, -0.25, 0.75),
                      (0.3, -0.15, 0.65), (0.8, 0.2, 0.5), (0, 0.25, 0.7)):
        cv.circle(cx + dx * s, cy + dy * s, r * s, FLOUR, alpha)


def draw():
    cv = Canvas(W, H)
    rng = random.Random(20261214)
    cv.gradient(WALL_TOP, WALL_BOT)

    # faint wall tiles
    for x in range(0, 1025, 128):
        cv.line((x, 0), (x, 870), 3, (255, 255, 255), 0.16)
    for y in range(64, 870, 128):
        cv.line((0, y), (1024, y), 3, (255, 255, 255), 0.16)

    # window, morning light (left)
    cv.outline_rrect(52, 74, 238, 352, 110, SKY, 9)
    cv.circle(128, 168, 42, (255, 214, 110))
    cv.circle(128, 168, 60, (255, 214, 110), 0.25)
    cv.ellipse(205, 312, 82, 58, (150, 205, 160))
    cv.ellipse(140, 348, 62, 44, (120, 190, 140))
    cv.line((171, 82), (171, 418), 9, INK)
    cv.line((60, 252), (282, 252), 9, INK)
    cv.polygon([(52, 74), (128, 74), (104, 250), (52, 300)], RED, 0.9)
    cv.polygon([(290, 74), (222, 74), (244, 250), (290, 300)], RED, 0.9)
    cv.polygon([(180, 300), (560, 640), (700, 640), (290, 300)],
               (255, 226, 160), 0.16)

    # shelf with jars and a plant (right)
    cv.rrect(712, 196, 268, 20, 8, WOOD_D)
    for jx, jh, jc in ((736, 74, (240, 180, 90)), (806, 96, (210, 120, 80)),
                       (884, 66, (170, 205, 150))):
        cv.outline_rrect(jx, 196 - jh, 56, jh, 12, jc, 6)
        cv.rrect(jx + 4, 196 - jh - 14, 48, 18, 7, WOOD_D)
        cv.ellipse(jx + 28, 196 - jh * 0.45, 17, jh * 0.3, FLOUR, 0.55)
    cv.polygon([(936, 196), (944, 150), (976, 150), (984, 196)], RED)
    for ang in (-0.9, -0.45, 0, 0.45, 0.9):
        cv.line((960, 152), (960 + 44 * math.sin(ang), 152 - 52 * math.cos(ang)),
                9, LEAF)

    # bunting in the top corners, kept clear of the loaf
    for x0, flip in ((0, 1), (1024, -1)):
        cv.curve((x0, 18), (x0 + flip * 150, 74), (x0 + flip * 300, 30),
                 4, INK, 0.7)
        for i, col in enumerate((RED, AMBER, MINT, PINK)):
            bx = x0 + flip * (52 + i * 68)
            by = 34 + (18 if i % 2 else 26)
            cv.polygon([(bx - 24, by), (bx + 24, by), (bx, by + 46)], col, 0.92)

    # counter: surface the robot stands on, then the front
    cv.polygon([(0, 856), (1024, 856), (1024, 902), (0, 902)], WOOD_L)
    cv.rect(0, 902, 1024, 122, WOOD)
    for x in range(90, 1024, 150):
        cv.line((x, 906), (x, 1024), 5, WOOD_D, 0.55)
    cv.line((0, 858), (1024, 858), 7, INK)
    cv.ellipse(512, 884, 255, 26, (90, 50, 25), 0.28)  # robot shadow

    # tipped flour bag (left), spill and cloud: the lost fight
    cv.ellipse(190, 872, 150, 24, FLOUR, 0.95)
    cv.polygon([(92, 742), (228, 718), (252, 874), (74, 874)], (238, 214, 168))
    cv.polygon([(92, 742), (228, 718), (252, 874), (74, 874)], INK, 0.0)
    for p1, p2 in (((92, 742), (228, 718)), ((228, 718), (252, 874)),
                   ((252, 874), (74, 874)), ((74, 874), (92, 742))):
        cv.line(p1, p2, 7, INK)
    cv.polygon([(92, 742), (228, 718), (218, 772), (104, 792)], (222, 192, 140))
    cv.circle(164, 820, 44, CREAM)
    cv.circle(164, 820, 44, INK, 0.0)
    text(cv, "FLOUR", 164, 806, 3.4, CRUST_D)
    flour_cloud(cv, 258, 742, 52, 0.8)
    flour_cloud(cv, 96, 700, 38, 0.65)

    # mixing bowl and rolling pin (right)
    cv.ellipse(856, 876, 118, 20, (90, 50, 25), 0.25)
    cv.polygon([(764, 806), (948, 806), (916, 878), (796, 878)], MINT_D)
    cv.ellipse(856, 806, 92, 24, MINT_L)
    cv.ellipse(856, 804, 76, 18, DOUGH)
    cv.line((856, 806), (916, 716), 13, WOOD)
    cv.circle(920, 710, 15, WOOD_D)
    cv.line((700, 884), (806, 850), 30, WOOD_L)
    cv.line((700, 884), (806, 850), 30, INK, 0.0)
    cv.line((668, 894), (706, 882), 13, WOOD_D)
    cv.line((800, 852), (840, 840), 13, WOOD_D)

    # ------------------------------------------------------------- robot
    # legs and shoes on the counter
    cv.line((452, 828), (446, 872), 34, MINT_D)
    cv.line((574, 828), (582, 872), 34, MINT_D)
    cv.outline_ellipse(438, 880, 52, 20, RED, 6)
    cv.outline_ellipse(592, 880, 52, 20, RED, 6)

    # body and floury apron
    cv.outline_rrect(390, 618, 246, 232, 78, MINT, 8)
    cv.ellipse(512, 700, 96, 108, MINT_L, 0.65)
    cv.polygon([(448, 640), (578, 640), (600, 838), (426, 838)], CREAM)
    for p1, p2 in (((448, 640), (578, 640)), ((578, 640), (600, 838)),
                   ((600, 838), (426, 838)), ((426, 838), (448, 640))):
        cv.line(p1, p2, 6, INK)
    cv.line((462, 640), (478, 600), 12, RED)
    cv.line((564, 640), (548, 600), 12, RED)
    cv.outline_rrect(468, 756, 90, 58, 14, (255, 236, 200), 5)
    heart(cv, 513, 706, 26, RED)
    # flour handprints and dust on the apron
    for hx, hy in ((462, 700), (566, 782)):
        cv.circle(hx, hy, 17, FLOUR, 0.9)
        for dx in (-16, -6, 5, 15):
            cv.circle(hx + dx, hy - 20, 6.5, FLOUR, 0.9)
    flour_cloud(cv, 512, 836, 40, 0.4)

    # neck scarf
    cv.polygon([(452, 606), (574, 606), (513, 668)], RED)
    cv.circle(513, 614, 17, (178, 52, 42))

    # head: enamel shell, glowing face screen
    cv.circle(330, 492, 34, RED)
    cv.circle(330, 492, 17, AMBER)
    cv.circle(696, 492, 34, RED)
    cv.circle(696, 492, 17, AMBER)
    cv.outline_rrect(336, 348, 354, 290, 98, (255, 240, 214), 9)
    cv.ellipse(430, 392, 120, 42, (255, 255, 255), 0.75)
    cv.outline_rrect(374, 388, 278, 206, 72, SCREEN, 7)
    # flour splodge across the top of the head
    flour_cloud(cv, 618, 366, 46, 0.95)
    flour_cloud(cv, 402, 372, 34, 0.8)

    # face: one eye wide with hope, one squinting with pride
    cv.circle(456, 478, 52, AMBER, 0.28)
    cv.circle(456, 478, 36, AMBER)
    cv.circle(456, 478, 19, (120, 62, 10))
    cv.circle(443, 464, 11, (255, 255, 255))
    cv.curve((540, 492), (574, 452), (610, 490), 17, AMBER)
    cv.curve((540, 492), (574, 452), (610, 490), 7, AMBER_L)
    cv.curve((416, 424), (452, 406), (488, 422), 11, AMBER_L)   # brow up
    cv.curve((540, 430), (574, 420), (608, 434), 11, AMBER_L)
    # open, delighted mouth
    cv.ellipse(513, 548, 40, 30, (90, 30, 28))
    cv.ellipse(513, 562, 26, 15, PINK)
    cv.curve((473, 540), (513, 584), (553, 540), 8, AMBER_L)
    cv.ellipse(414, 540, 27, 16, PINK, 0.75)
    cv.ellipse(614, 540, 27, 16, PINK, 0.75)
    # flour dusted right across the face screen
    flour_cloud(cv, 622, 420, 30, 0.75)
    flour_cloud(cv, 402, 574, 24, 0.55)

    # arms hoisting overhead, segmented with joint balls
    for shoulder, elbow, hand in (((404, 656), (322, 516), (362, 330)),
                                  ((622, 656), (706, 528), (676, 356))):
        cv.line(shoulder, elbow, 56, INK)
        cv.line(elbow, hand, 56, INK)
        cv.line(shoulder, elbow, 42, MINT)
        cv.line(elbow, hand, 42, MINT)
        cv.circle(elbow[0], elbow[1], 27, MINT_D)
        cv.circle(elbow[0], elbow[1], 12, AMBER)
        cv.circle(shoulder[0], shoulder[1], 34, RED)

    # ------------------------------------------- board and lopsided loaf
    # the loaf: a tall proud dome on the left, sagging away to the right,
    # dark crust outline so it reads as bread and not as a hat
    cv.ellipse(466, 220, 204, 118, INK)
    cv.ellipse(658, 262, 140, 94, INK)
    cv.ellipse(466, 214, 196, 110, CRUST_D)
    cv.ellipse(656, 256, 132, 86, CRUST_D)
    cv.ellipse(460, 200, 184, 98, CRUST)
    cv.ellipse(648, 242, 120, 74, CRUST)
    cv.ellipse(446, 176, 152, 72, CRUST_L)
    cv.ellipse(634, 222, 92, 48, CRUST_L)
    cv.ellipse(424, 152, 104, 40, DOUGH, 0.8)        # flour-dusted top
    cv.ellipse(612, 202, 60, 24, DOUGH, 0.65)
    # scoring slashes opening pale along the top, dark-rimmed
    for sx, sy, ex, ey in ((340, 192, 434, 148), (448, 168, 542, 128),
                           (550, 186, 628, 156)):
        cv.curve((sx, sy), ((sx + ex) / 2, sy - 30), (ex, ey), 24, CRUST_D)
        cv.curve((sx, sy), ((sx + ex) / 2, sy - 30), (ex, ey), 15, DOUGH)
        cv.curve((sx + 6, sy - 3), ((sx + ex) / 2, sy - 32), (ex - 6, ey - 2),
                 5, FLOUR)

    # tilted board under it, dipping toward the slide
    cv.polygon([(268, 292), (800, 352), (792, 388), (260, 328)], WOOD)
    cv.polygon([(268, 292), (800, 352), (796, 366), (264, 306)], WOOD_L)
    for p1, p2 in (((268, 292), (800, 352)), ((800, 352), (792, 388)),
                   ((792, 388), (260, 328)), ((260, 328), (268, 292))):
        cv.line(p1, p2, 7, INK)
    cv.curve((320, 322), (520, 340), (740, 368), 5, WOOD_D, 0.6)
    cv.circle(762, 366, 11, WOOD_D)

    # the sagging lobe, drawn over the board: wide, soft, sliding off
    cv.ellipse(752, 336, 76, 70, INK)
    cv.ellipse(750, 330, 68, 62, CRUST_D)
    cv.ellipse(744, 320, 58, 52, CRUST)
    cv.ellipse(728, 296, 38, 32, CRUST_L)
    cv.curve((706, 348), (744, 376), (786, 342), 11, DOUGH, 0.9)

    # mitten hands gripping the board, fingers over the top edge
    for hx, hy in ((362, 326), (676, 352)):
        cv.outline_ellipse(hx, hy, 34, 28, MINT_L, 6)
        for dx in (-20, 0, 20):
            cv.circle(hx + dx, hy - 26, 11, MINT_L)
            cv.circle(hx + dx, hy - 26, 11, INK, 0.0)

    # flour clouds and drifting specks around the triumph
    flour_cloud(cv, 292, 262, 44, 0.75)
    flour_cloud(cv, 742, 196, 40, 0.65)
    flour_cloud(cv, 512, 108, 50, 0.5)
    for _ in range(130):
        x = rng.uniform(40, 984)
        y = rng.uniform(40, 840)
        cv.circle(x, y, rng.uniform(1.6, 4.2), FLOUR, rng.uniform(0.35, 0.85))

    # sparkles and hearts: the proud beat
    for sx, sy, sr in ((238, 168, 26), (806, 128, 30), (862, 300, 22),
                       (188, 470, 20), (838, 520, 24)):
        star(cv, sx, sy, sr, AMBER, 0.95)
        star(cv, sx, sy, sr * 0.45, AMBER_L)
    heart(cv, 262, 586, 20, PINK, 0.95)
    heart(cv, 776, 612, 17, PINK, 0.9)
    heart(cv, 712, 452, 14, PINK, 0.85)

    # hanging sign on the counter front: the punchline, spelled out
    cv.line((392, 902), (420, 926), 5, INK)
    cv.line((634, 902), (606, 926), 5, INK)
    cv.outline_rrect(318, 922, 390, 84, 18, WOOD_D, 6)
    text(cv, "LOAF ACHIEVED!", 513, 942, 4.6, CREAM)

    return cv.downsample()


def png_bytes(rgb):
    raw = b"".join(b"\x00" + bytes(rgb[y * W * 3:(y + 1) * W * 3])
                   for y in range(H))

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", binascii.crc32(body) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as fh:
        fh.write(png_bytes(draw()))


if __name__ == "__main__":
    main()
