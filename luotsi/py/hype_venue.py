# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""Build public/maps/hype: a stand-in scan of Hype Areena (Junction 2026), the 3rd floor hall.
LEVELS picks the floors; floors 4 and 5 are kept in the code but not built.

The layout follows the official Junction 2026 venue maps (hackjunction.app guide). The scale
comes from the floor area: the arena half of the 3rd floor is about 700 m2. Everything is in
the floor frame of contract version 2: metres, z up, the 3rd floor at z = 0.

    uv run py/hype_venue.py public/maps/hype
"""

from __future__ import annotations

import json
import math
import sys
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

FLOOR_Z = {3: 0.0, 4: 4.5, 5: 9.0}
ROOF_Z = 13.5
SLAB = 0.3
EYE = 1.6
GRID = 0.75
MAX_POINTS = 1_400_000
HALL = (0.0, 40.0, 0.0, 36.0)
CORE = (-12.8, 0.0, 0.0, 36.0)
PARTITION_X = 20.2
OUR_SEAT = (34.45, 1)
OUR_CHAIR = (34.475, 32.625)
WALK_LANE = (26.0, 28.9, 1.0, 33.0)
DOORS = {3: [(1.0, 3.0), (32.0, 34.0)], 5: [(0.6, 2.4), (19.8, 21.6), (23.8, 25.6), (29.6, 31.4)]}

rng = np.random.default_rng(2026)
points: list[np.ndarray] = []
colours: list[np.ndarray] = []
regular: list[bool] = []
muted = [False]


@dataclass
class Floor:
    level: int
    z: float
    rects: list[tuple[float, float, float, float]] = field(default_factory=list)
    walkable: list[tuple[float, float, float, float]] = field(default_factory=list)
    circles: list[tuple[float, float, float]] = field(default_factory=list)


LEVELS = (3,)
floors = {level: Floor(level, FLOOR_Z[level]) for level in LEVELS}


def emit(xyz: np.ndarray, colour, spread: float = 0.06, lattice: bool = False) -> None:
    if len(xyz) == 0:
        return
    base = np.asarray(colour, dtype=np.float64)
    shade = 1 + rng.normal(0, spread, (len(xyz), 1))
    if muted[0]:
        return
    regular.append(lattice)
    points.append(xyz.astype(np.float32))
    colours.append(np.clip(base * shade, 0, 255).astype(np.uint8))


def count(area: float, density: float) -> int:
    return max(1, int(rng.poisson(max(area * density, 0.1))))


def lattice(u0, u1, v0, v1, density):
    step = 1 / math.sqrt(density)
    u, v = np.meshgrid(np.arange(u0 + step / 2, u1, step), np.arange(v0 + step / 2, v1, step))
    u = u.ravel() + rng.normal(0, step * 0.12, u.size)
    v = v.ravel() + rng.normal(0, step * 0.12, v.size)
    return u, v


def plane(x0, x1, y0, y1, z, density, colour, spread=0.06):
    if (x1 - x0) * (y1 - y0) > 4:
        x, y = lattice(x0, x1, y0, y1, density)
        emit(np.column_stack([x, y, np.full(x.size, z)]), colour, spread, lattice=True)
        return
    n = count((x1 - x0) * (y1 - y0), density)
    emit(np.column_stack([rng.uniform(x0, x1, n), rng.uniform(y0, y1, n), np.full(n, z)]), colour, spread)


def wall(x0, y0, x1, y1, z0, z1, density, colour, holes=(), spread=0.06):
    length = math.hypot(x1 - x0, y1 - y0)
    big = length * (z1 - z0) > 10
    if big:
        along, z = lattice(0, length, z0, z1, density)
        s = along / length
        n = s.size
    else:
        n = count(length * (z1 - z0), density)
        s = rng.uniform(0, 1, n)
        z = rng.uniform(z0, z1, n)
    keep = np.ones(n, bool)
    for a, b, h0, h1 in holes:
        keep &= ~((s * length > a) & (s * length < b) & (z > h0) & (z < h1))
    s, z = s[keep], z[keep]
    emit(np.column_stack([x0 + (x1 - x0) * s, y0 + (y1 - y0) * s, z]), colour, spread, lattice=big)


def box(cx, cy, sx, sy, z0, z1, density, colour, top_colour=None, spread=0.06):
    x0, x1, y0, y1 = cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2
    plane(x0, x1, y0, y1, z1, density, top_colour or colour, spread)
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        wall(a[0], a[1], b[0], b[1], z0, z1, density * 0.7, colour, spread=spread)


def disc(cx, cy, r, z, density, colour):
    n = count(math.pi * r * r, density)
    a = rng.uniform(0, 2 * math.pi, n)
    d = r * np.sqrt(rng.uniform(0, 1, n))
    emit(np.column_stack([cx + d * np.cos(a), cy + d * np.sin(a), np.full(n, z)]), colour)


def ellipsoid(cx, cy, cz, rx, ry, rz, n, colour, spread=0.08):
    v = rng.normal(0, 1, (n, 3))
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    emit(np.column_stack([cx + v[:, 0] * rx, cy + v[:, 1] * ry, cz + v[:, 2] * rz]), colour, spread)


SHIRTS = [
    (40, 44, 52), (222, 222, 226), (24, 60, 120), (150, 30, 40), (60, 90, 60),
    (200, 140, 40), (90, 60, 130), (30, 30, 30), (120, 120, 128), (20, 110, 140),
]
SKIN = [(236, 196, 170), (200, 150, 110), (150, 100, 70), (95, 62, 45)]
JEANS = [(40, 50, 80), (30, 30, 34), (90, 80, 70)]


def person(x, y, z, seated=False, facing=0.0, obstacle=True):
    shirt = SHIRTS[rng.integers(len(SHIRTS))]
    skin = SKIN[rng.integers(len(SKIN))]
    legs = JEANS[rng.integers(len(JEANS))]
    height = rng.uniform(1.6, 1.92)
    fx, fy = math.cos(facing), math.sin(facing)
    if seated:
        hip = z + 0.48
        ellipsoid(x, y, hip + 0.32, 0.2, 0.2, 0.3, 260, shirt)
        ellipsoid(x, y, hip + 0.78, 0.1, 0.1, 0.12, 90, skin)
        ellipsoid(x + fx * 0.22, y + fy * 0.22, hip + 0.02, 0.16, 0.16, 0.08, 70, legs)
        ellipsoid(x + fx * 0.42, y + fy * 0.42, z + 0.25, 0.1, 0.1, 0.24, 60, legs)
    else:
        scale = height / 1.75
        ellipsoid(x, y, z + 0.45 * scale, 0.14, 0.14, 0.44 * scale, 170, legs)
        ellipsoid(x, y, z + 1.17 * scale, 0.21, 0.18, 0.32 * scale, 280, shirt)
        ellipsoid(x, y, z + 1.62 * scale, 0.1, 0.1, 0.12, 90, skin)
    if obstacle:
        level = min(floors, key=lambda k: abs(floors[k].z - z))
        floors[level].circles.append((x, y, 0.28))


def chair(x, y, z, facing):
    box(x, y, 0.45, 0.45, z + 0.42, z + 0.46, 260, (70, 72, 80))
    bx, by = x - math.cos(facing) * 0.22, y - math.sin(facing) * 0.22
    sx, sy = (0.06, 0.45) if abs(math.cos(facing)) > 0.5 else (0.45, 0.06)
    box(bx, by, sx, sy, z + 0.46, z + 0.9, 220, (70, 72, 80))


def laptop(x, y, z, facing):
    plane(x - 0.17, x + 0.17, y - 0.12, y + 0.12, z + 0.02, 900, (150, 152, 160))
    sx, sy = math.cos(facing) * 0.12, math.sin(facing) * 0.12
    n = 90
    s = rng.uniform(-0.16, 0.16, n)
    h = rng.uniform(0.03, 0.24, n)
    emit(np.column_stack([x - sx + -math.sin(facing) * s, y - sy + math.cos(facing) * s, z + h]), (170, 205, 255), 0.04)


def table_row(x0, x1, yc, z, level, occupancy=0.8, actor_seat=None):
    """Two rows of tables end to end, 1.6 m deep, chairs and laptops on both long sides."""
    box((x0 + x1) / 2, yc, x1 - x0, 1.6, z + 0.72, z + 0.75, 430, (225, 225, 220), (238, 236, 230))
    for lx in (x0 + 0.1, x1 - 0.1):
        for ly in (yc - 0.7, yc + 0.7):
            box(lx, ly, 0.05, 0.05, z, z + 0.72, 900, (120, 120, 125))
    floors[level].rects.append((x0, x1, yc - 0.8, yc + 0.8))
    seats = np.arange(x0 + 0.45, x1 - 0.3, 0.9)
    for side in (-1, 1):
        facing = -side * math.pi / 2
        for sx in seats:
            sy = yc + side * 1.15
            if actor_seat is not None and abs(sx - actor_seat[0]) < 0.3 and side == actor_seat[1]:
                chair(OUR_CHAIR[0], OUR_CHAIR[1], z, facing)
                laptop(sx, yc + side * 0.45, z + 0.75, facing)
                continue
            chair(sx, sy, z, facing)
            if rng.uniform() < occupancy:
                person(sx, sy, z, seated=True, facing=facing, obstacle=True)
                laptop(sx, yc + side * 0.45, z + 0.75, facing)
            elif rng.uniform() < 0.4:
                laptop(sx, yc + side * 0.45, z + 0.75, facing)


def round_table(x, y, z, level, people=5):
    disc(x, y, 0.8, z + 0.74, 1600, (230, 228, 222))
    box(x, y, 0.1, 0.1, z, z + 0.74, 1200, (120, 120, 125))
    floors[level].rects.append((x - 0.8, x + 0.8, y - 0.8, y + 0.8))
    for k in range(people):
        a = 2 * math.pi * k / people + rng.uniform(-0.2, 0.2)
        person(x + math.cos(a) * 1.25, y + math.sin(a) * 1.25, z, seated=False, facing=a + math.pi)


def booth(x0, x1, y0, y1, z, level, face, colour, crowd=4, gap=(0.7, 2.0)):
    """A partner booth: back wall in the brand colour, a counter in front, a screen, a small crowd."""
    if face in ("west", "east"):
        back = x1 if face == "west" else x0
        front = x0 if face == "west" else x1
        wall(back, y0, back, y1, z, z + 2.5, 520, colour, spread=0.04)
        cx = (front * 0.7 + back * 0.3)
        box(cx, (y0 + y1) / 2, 0.6, (y1 - y0) * 0.55, z, z + 1.0, 700, (240, 240, 240))
        n = 160
        s = rng.uniform(y0 + 0.4, y1 - 0.4, n)
        h = rng.uniform(1.3, 2.2, n)
        emit(np.column_stack([np.full(n, back + (-0.03 if face == "west" else 0.03)), s, z + h]), (190, 225, 255), 0.04)
        floors[level].rects.append((min(back, front), max(back, front), y0, y1))
        out = -1 if face == "west" else 1
        for _ in range(crowd):
            person(front + out * rng.uniform(*gap), rng.uniform(y0 + 0.3, y1 - 0.3), z,
                   facing=math.pi if face == "east" else 0.0)
    else:
        back = y1 if face == "south" else y0
        front = y0 if face == "south" else y1
        wall(x0, back, x1, back, z, z + 2.5, 520, colour, spread=0.04)
        box((x0 + x1) / 2, front * 0.7 + back * 0.3, (x1 - x0) * 0.6, 0.6, z, z + 1.0, 700, (240, 240, 240))
        floors[level].rects.append((x0, x1, min(back, front), max(back, front)))
        out = -1 if face == "south" else 1
        for _ in range(crowd):
            person(rng.uniform(x0 + 0.3, x1 - 0.3), front + out * rng.uniform(0.7, 2.0), z,
                   facing=math.pi / 2 if face == "north" else -math.pi / 2)


def stair_flight(x, y0, y1, z0, z1, width, colour=(205, 205, 210)):
    steps = int(round(abs(z1 - z0) / 0.173))
    for k in range(steps):
        ya = y0 + (y1 - y0) * k / steps
        yb = y0 + (y1 - y0) * (k + 1) / steps
        zz = z0 + (z1 - z0) * (k + 1) / steps
        plane(x - width / 2, x + width / 2, min(ya, yb), max(ya, yb), zz, 600, colour)
        wall(x - width / 2, ya, x + width / 2, ya, zz - abs(z1 - z0) / steps, zz, 700, (170, 170, 176))
    for side in (-1, 1):
        n = 260
        s = rng.uniform(0, 1, n)
        emit(np.column_stack([np.full(n, x + side * width / 2), y0 + (y1 - y0) * s, z0 + (z1 - z0) * s + 1.0]), (140, 140, 150), 0.03)


HELL = ((205, 28, 34), (24, 24, 28), (205, 205, 210))
HELL_ZERO = ((225, 225, 228), (200, 30, 40), (205, 205, 210))
KILI = ((225, 165, 215), (150, 60, 150), (205, 205, 210))
SHELVES = (0.32, 0.58, 0.84, 1.10, 1.36, 1.62)


def can(x, y, z, colours, n=150):
    body, band, top = colours
    angle = rng.uniform(0, 2 * math.pi, n)
    h = rng.uniform(0, 0.12, n)
    xyz = np.column_stack([x + 0.033 * np.cos(angle), y + 0.033 * np.sin(angle), z + h])
    middle = (h > 0.045) & (h < 0.075)
    emit(xyz[~middle], body, 0.004)
    emit(xyz[middle], band, 0.004)
    r = 0.033 * np.sqrt(rng.uniform(0, 1, 30))
    a = rng.uniform(0, 2 * math.pi, 30)
    emit(np.column_stack([x + r * np.cos(a), y + r * np.sin(a), np.full(30, z + 0.12)]), top, 0.003)


def dim(colours, lit):
    return colours if lit else tuple(tuple(int(c * 0.35) for c in colour) for colour in colours)


def cooler(fx, z, shelves, lit=True):
    x0, x1, y0, y1 = fx - 0.3, fx + 0.3, 0.2, 0.9
    frame = (36, 38, 44)
    wall(x0, y0, x0, y1, z, z + 2.0, 900, frame, spread=0.004)
    wall(x1, y0, x1, y1, z, z + 2.0, 900, frame, spread=0.004)
    wall(x0, y0, x1, y0, z, z + 2.0, 700, frame, spread=0.004)
    plane(x0, x1, y0, y1, z + 2.0, 900, frame, spread=0.004)
    box(fx, (y0 + y1) / 2, 0.6, 0.7, z, z + 0.25, 900, frame, spread=0.004)
    for bx, sx in ((x0 + 0.02, 0.04), (x1 - 0.02, 0.04)):
        box(bx, y1, sx, 0.02, z + 0.25, z + 2.0, 1400, frame, spread=0.003)
    box(fx, y1, 0.6, 0.02, z + 1.86, z + 2.0, 1400, frame, spread=0.003)
    wall(x0, y1, x1, y1, z + 0.25, z + 1.86, 40, (120, 135, 150) if lit else (50, 55, 62), spread=0.003)
    if lit:
        plane(x0 + 0.04, x1 - 0.04, y1 - 0.05, y1 - 0.02, z + 1.84, 2000, (235, 240, 245), spread=0.003)
    for height, stock in zip(SHELVES, shelves):
        plane(x0 + 0.03, x1 - 0.03, y0 + 0.05, y1 - 0.05, z + height - 0.01, 600, (95, 100, 110) if lit else (45, 48, 54), spread=0.003)
        if stock is None:
            continue
        kind, colours, columns = stock
        if kind == "box":
            box(fx, (y0 + y1) / 2 + 0.05, 0.5, 0.45, z + height, z + height + 0.16, 2500, dim(colours, lit)[0], dim(colours, lit)[1], spread=0.003)
            continue
        for row_y in (y1 - 0.12, y1 - 0.26):
            for c in columns:
                can(x0 + 0.06 + c * 0.096, row_y, z + height, dim(colours, lit))


def drawn_apart(seed, draw):
    global rng
    kept, rng = rng, np.random.default_rng(seed)
    try:
        draw()
    finally:
        rng = kept


def coolers(z):
    cooler(26.705, z, (carton((150, 115, 75), (170, 135, 95)), carton((60, 110, 190), (225, 230, 240)), cans(HELL), cans(HELL), cans(HELL_ZERO), None))
    cooler(27.325, z, (cans(KILI), cans(KILI), cans(KILI), cans(KILI, range(3, 6)), None, cans(HELL)))
    cooler(27.945, z, (cans(KILI), cans(KILI), None, None, None, None), lit=False)
    for fx in (27.325, 27.945):
        box(fx, 0.55, 0.5, 0.3, z + 2.0, z + 2.18, 3000, (230, 120, 40), (240, 140, 60), spread=0.003)


def cans(colours, columns=range(6)):
    return ("cans", colours, columns)


def carton(colour, top):
    return ("box", (colour, top), None)


def slab(x0, x1, y0, y1, z, density, colour, holes=()):
    x, y = lattice(x0, x1, y0, y1, density)
    keep = np.ones(x.size, bool)
    for a, b, c, d in holes:
        keep &= ~((x > a) & (x < b) & (y > c) & (y < d))
    emit(np.column_stack([x[keep], y[keep], np.full(keep.sum(), z)]), colour, lattice=True)


def light_rows(x0, x1, y0, y1, z, pitch):
    for y in np.arange(y0, y1, pitch):
        n = count((x1 - x0) * 0.1, 900)
        emit(np.column_stack([rng.uniform(x0, x1, n), rng.normal(y, 0.04, n), rng.normal(z, 0.04, n)]), (120, 124, 135), 0.03)
        for x in np.arange(x0 + 1, x1, 2.4):
            ellipsoid(x, y, z - 0.15, 0.14, 0.14, 0.1, 50, (255, 238, 205), 0.02)


# ---------------------------------------------------------------- shell

STAIR_CORE = (-7.2, -3.3, 20.4, 25.0)
LIFTS = (-5.4, -2.8, 30.0, 34.0)
LOUNGE_STAIR = (18.9, 20.0, 4.2, 9.4)


def shell():
    z3, z5 = FLOOR_Z[3], FLOOR_Z[5]
    x0, x1, y0, y1 = HALL
    plane(x0, x1, y0, y1, z3, 90, (92, 94, 100), 0.1)
    slab(x0, x1, y0, y1, z5 - SLAB, 6, (70, 72, 78))
    windows_south = [(2.0, 38.0, 1.0, 8.0)]
    for level, (z0, z1) in ((3, (z3, z5)),):
        wall(x0, y0, x1, y0, z0, z1, 30, (200, 200, 205), holes=[(a, b, z0 + c, z0 + min(d, z1 - z0 - 0.4)) for a, b, c, d in windows_south])
        wall(x1, y0, x1, y1, z0, z1, 30, (200, 200, 205), holes=[(2.0, 34.0, z0 + 1.0, z1 - 0.6)])
        wall(x1, y1, x0, y1, z0, z1, 32, (200, 200, 205))
        wall(x0, y1, x0, y0, z0, z1, 34, (205, 205, 210), holes=[(36.0 - b, 36.0 - a, z0, z0 + 2.4) for a, b in DOORS[level]])
    n = 2500
    emit(np.column_stack([rng.uniform(x0, x1, n), np.zeros(n) + rng.normal(0, 0.01, n), rng.uniform(z3 + 1, z3 + 8, n)]), (150, 190, 230), 0.05)

    cx0, cx1, cy0, cy1 = CORE
    for level in LEVELS:
        z = FLOOR_Z[level]
        holes = [STAIR_CORE, LIFTS]
        slab(cx0, cx1, cy0, cy1, z, 34, (110, 108, 104), holes)
        floors[level].walkable.append((-3.3, -0.2, 0.3, 35.7))
        floors[level].walkable.append((-7.2, -3.3, 25.0, 29.8))
        floors[level].walkable.append((-7.2, -3.3, 19.0, 20.4))
        floors[level].walkable.append((-3.3, -0.2, 19.0, 25.0))
        top = (FLOOR_Z.get(level + 1) or ROOF_Z) if level != 3 else FLOOR_Z[4]
        top = top if level != 4 else z5
        wall(cx0, cy0, cx0, cy1, z, top, 26, (190, 190, 195))
        wall(cx0, cy1, cx1, cy1, z, top, 26, (190, 190, 195))
        wall(cx0, cy0, cx1, cy0, z, top, 26, (190, 190, 195))
        wall(-3.3, 0.3, -3.3, 20.4, z, z + 3.2, 120, (185, 185, 190), holes=[(5.0, 6.5, 0, 2.2), (14.0, 15.5, 0, 2.2)])
        box(*(((LIFTS[0] + LIFTS[1]) / 2, (LIFTS[2] + LIFTS[3]) / 2, LIFTS[1] - LIFTS[0], LIFTS[3] - LIFTS[2])), z, z + 3.2, 120, (150, 150, 160))
        floors[level].rects.append(LIFTS)
    for z in (FLOOR_Z[3],):
        mid = z + 2.25
        stair_flight(-6.2, 21.0, 24.6, z, mid, 1.6)
        plane(-7.2, -3.3, 24.6, 25.0, mid, 900, (205, 205, 210))
        stair_flight(-4.3, 24.6, 21.0, mid, z + 4.5, 1.6)
    wall(-5.25, 21.0, -5.25, 24.6, FLOOR_Z[3], FLOOR_Z[4], 60, (160, 160, 168))


# ---------------------------------------------------------------- floor 3

def floor3():
    z, level = FLOOR_Z[3], 3
    floors[level].walkable.append((0.2, 39.8, 0.2, 35.8))
    holes = [(0, 4.2, -1, 9), (33.6, 36.0, -1, 9)]
    wall(PARTITION_X, 4.2, PARTITION_X, 33.6, z, z + 3.2, 160, (215, 215, 220))
    wall(PARTITION_X, 4.2, PARTITION_X, 33.6, z + 3.2, FLOOR_Z[5] - SLAB, 14, (150, 180, 220))
    floors[level].rects.append((PARTITION_X - 0.1, PARTITION_X + 0.1, 4.2, 33.6))
    _ = holes

    box(18.5, 19.8, 3.0, 5.6, z, z + 0.6, 700, (40, 40, 46), (54, 54, 62))
    floors[level].rects.append((17.0, 20.0, 17.0, 22.6))
    n = 5000
    emit(np.column_stack([np.full(n, PARTITION_X - 0.12), rng.uniform(17.2, 22.4, n), rng.uniform(1.4, 4.4, n)]), (120, 170, 255), 0.05)
    for k in range(6):
        person(16.0 - (k % 3) * 0.9, 18.0 + (k // 3) * 3.0 + rng.uniform(-0.4, 0.4), z)

    x0, x1, y0, y1 = LOUNGE_STAIR
    stair_flight((x0 + x1) / 2, y1, y0, z, FLOOR_Z[4], x1 - x0)
    floors[level].rects.append((x0 - 0.1, x1, y0 + 1.2, y1))

    row_ys = [6.6, 10.6, 14.6, 18.6, 22.6, 26.6, 30.6]
    columns = [(0.8, 4.4), (6.2, 9.8), (11.6, 15.2)]
    for yc in row_ys:
        for cx0, cx1 in columns:
            if cx0 > 11 and 13.0 < yc < 26.0:
                continue
            table_row(cx0, cx1, yc, z, level, occupancy=0.85)
    for y in (32.9, 30.9, 28.9):
        round_table(18.0, y - 0.3, z, level, people=4)
    for _ in range(26):
        person(rng.uniform(12.0, 16.4), rng.uniform(14.0, 25.0), z, facing=0.0)
    plane(0.0, 20.0, 0.0, 4.1, FLOOR_Z[4] - SLAB, 40, (80, 82, 88))

    brand = [(220, 40, 60), (110, 60, 210), (30, 130, 230), (230, 120, 30), (20, 160, 120), (60, 200, 230), (240, 200, 40), (220, 60, 160)]
    for k in range(8):
        ya = 4.8 + k * 3.6
        booth(29.1, 31.3, ya + 0.15, ya + 3.45, z, level, "east", brand[k], crowd=5)
    for yc in (7.0, 11.0, 15.0, 19.0, 23.0, 27.0, 31.0):
        table_row(21.0, 25.8, yc, z, level, occupancy=0.75)
        table_row(34.0, 39.2, yc, z, level, occupancy=0.75, actor_seat=OUR_SEAT if yc == 31.0 else None)
    round_table(38.0, 34.6, z, level, people=4)

    box(34.5, 0.75, 8.0, 0.9, z, z + 0.9, 900, (60, 150, 80), (230, 230, 225))
    floors[level].rects.append((30.5, 38.5, 0.2, 1.3))
    for k in range(40):
        ellipsoid(30.9 + k * 0.19, 0.75 + rng.uniform(-0.2, 0.2), z + 0.95, 0.08, 0.08, 0.04, 30, ((230, 180, 60), (200, 80, 50), (240, 240, 230))[k % 3], 0.1)
    drawn_apart(530, lambda: coolers(z))
    floors[level].rects.append((26.4, 28.6, 0.15, 0.95))
    for k in range(12):
        person(31.0 + k * 0.6 + rng.uniform(-0.15, 0.15), 2.4 + rng.uniform(-0.5, 1.4), z, facing=-math.pi / 2)

    wall(36.0, 0.02, 37.0, 0.02, z, z + 2.3, 900, (40, 200, 90))


# ---------------------------------------------------------------- floor 4

def floor4():
    z, level = FLOOR_Z[4], 4
    plane(0.0, 20.0, 0.0, 4.1, z, 120, (110, 108, 104))
    floors[level].walkable.append((0.2, 18.8, 0.3, 3.8))
    floors[level].walkable.append((18.9, 20.0, 0.3, 4.2))
    n = 1200
    emit(np.column_stack([rng.uniform(0, 18.9, n), np.full(n, 4.1), rng.uniform(z, z + 1.1, n)]), (170, 200, 230), 0.04)
    for k in range(5):
        table_row(1.0 + k * 3.6, 3.6 + k * 3.6, 2.0, z, level, occupancy=0.0)
    box(-8.0, 9.0, 8.0, 10.0, z, z + 0.45, 120, (200, 170, 60))


# ---------------------------------------------------------------- floor 5

def floor5():
    z, level = FLOOR_Z[5], 5
    floors[level].walkable.append((0.2, 39.8, 0.2, 35.8))
    wall(PARTITION_X, 0.3, PARTITION_X, 21.0, z, ROOF_Z, 70, (215, 215, 220), holes=[(18.0, 20.7, 0, 3)])
    floors[level].rects.append((PARTITION_X - 0.1, PARTITION_X + 0.1, 0.3, 18.0))
    lab = (20.6, 40.0, 21.8, 34.1)
    for (ax, ay), (bx, by) in (((lab[0], lab[2]), (lab[1], lab[2])), ((lab[0], lab[2]), (lab[0], lab[3])), ((lab[0], lab[3]), (lab[1], lab[3]))):
        holes = [(5.0, 6.8, 0, 2.3)] if ay == by == lab[2] else []
        wall(ax, ay, bx, by, z, z + 3.0, 150, (150, 120, 220), holes=holes)
    floors[level].rects.append((lab[0], 25.6, lab[2], lab[2] + 0.2))
    floors[level].rects.append((27.4, lab[1], lab[2], lab[2] + 0.2))
    floors[level].rects.append((lab[0], lab[0] + 0.2, lab[2], lab[3]))
    floors[level].rects.append((lab[0], lab[1], lab[3] - 0.2, 36.0))
    for k, yc in enumerate((24.5, 28.0, 31.5)):
        box(30.0, yc, 12.0, 1.2, z + 0.85, z + 0.9, 650, (210, 200, 230))
        floors[level].rects.append((24.0, 36.0, yc - 0.6, yc + 0.6))
        for j in range(6):
            person(25.0 + j * 2.0, yc + 1.0, z, facing=-math.pi / 2)
            ellipsoid(25.0 + j * 2.0, yc, z + 0.95, 0.12, 0.08, 0.05, 50, (0, 150, 140), 0.1)
        _ = k

    box(5.35, 35.4, 10.7, 1.0, z, z + 1.0, 700, (40, 150, 150))
    box(17.85, 35.4, 4.3, 1.0, z, z + 1.0, 700, (60, 150, 80))
    floors[level].rects.append((0.0, 20.0, 34.8, 36.0))
    brand = [(220, 40, 60), (40, 90, 230), (230, 90, 30), (120, 200, 60), (230, 60, 140), (30, 170, 200), (240, 200, 40), (110, 60, 210), (200, 60, 60)]
    for k in range(4):
        booth(17.8, 20.0, 21.1 + k * 2.15, 21.1 + (k + 1) * 2.15 - 0.1, z, level, "west", brand[k], crowd=3)
    for k in range(5):
        booth(17.8, 20.0, 3.0 + k * 3.08, 3.0 + (k + 1) * 3.08 - 0.1, z, level, "west", brand[(k + 4) % 9], crowd=3)
    for k in range(4):
        booth(20.4, 22.8, 8.9 + k * 2.37, 8.9 + (k + 1) * 2.37 - 0.1, z, level, "east", brand[(k + 2) % 9], crowd=3)
    for y in (7.0, 4.8):
        round_table(25.5, y, z, level, people=4)

    for yc in (5.0, 9.0, 13.0, 17.0, 21.0, 25.0, 29.0):
        for cx0, cx1 in ((0.8, 4.4), (6.2, 9.8), (11.6, 15.2)):
            table_row(cx0, cx1, yc, z, level, occupancy=0.8, actor_seat=(7.55, -1) if (cx0, yc) == (6.2, 25.0) else None)
    for yc in (12.0, 16.0, 20.0 - 0.6):
        table_row(26.0, 31.4, yc, z, level, occupancy=0.7)
        table_row(33.0, 39.0, yc, z, level, occupancy=0.7)
    light_rows(0.5, 39.5, 2.0, 35.0, ROOF_Z - 0.4, 4.0)


def scatter_people(level: int, n: int, region, keep_clear, lanes=()) -> None:
    floor = floors[level]
    x0, x1, y0, y1 = region
    placed = 0
    for _ in range(n * 40):
        if placed >= n:
            break
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        if any(a - 0.45 < x < b + 0.45 and c - 0.45 < y < d + 0.45 for a, b, c, d in floor.rects):
            continue
        if any((x - cx) ** 2 + (y - cy) ** 2 < (r + 0.4) ** 2 for cx, cy, r in floor.circles):
            continue
        if any((x - kx) ** 2 + (y - ky) ** 2 < 2.2**2 for kx, ky in keep_clear):
            continue
        if any(a < x < b and c < y < d for a, b, c, d in lanes):
            continue
        person(x, y, floor.z, facing=rng.uniform(0, 2 * math.pi))
        placed += 1


def ceiling3():
    light_rows(0.5, 39.5, 2.0, 35.0, FLOOR_Z[5] - SLAB - 0.6, 4.0)
    for x in np.arange(5.0, 40.0, 10.0):
        n = 1600
        emit(np.column_stack([np.full(n, x) + rng.normal(0, 0.05, n), rng.uniform(0, 36, n), np.full(n, FLOOR_Z[5] - SLAB - 0.35) + rng.normal(0, 0.05, n)]), (110, 112, 120), 0.03)


# ---------------------------------------------------------------- walk graph

def walk_grid(level: int):
    floor = floors[level]
    x0, x1, y0, y1 = -12.8, 40.0, 0.0, 36.0
    xs = np.arange(x0 + GRID / 2, x1, GRID)
    ys = np.arange(y0 + GRID / 2, y1, GRID)
    gx, gy = np.meshgrid(xs, ys)
    ok = np.zeros(gx.shape, bool)
    for a, b, c, d in floor.walkable:
        ok |= (gx > a) & (gx < b) & (gy > c) & (gy < d)
    pad = 0.2
    for a, b, c, d in floor.rects:
        if b - a < 0.8:
            a, b = (a + b) / 2 - 0.4, (a + b) / 2 + 0.4
        if d - c < 0.8:
            c, d = (c + d) / 2 - 0.4, (c + d) / 2 + 0.4
        ok &= ~((gx > a - pad) & (gx < b + pad) & (gy > c - pad) & (gy < d + pad))
    for cx, cy, r in floor.circles:
        ok &= (gx - cx) ** 2 + (gy - cy) ** 2 > (r + 0.12) ** 2
    if level != 4:
        wall_x = (gx > -0.4) & (gx < 0.4)
        doors = np.zeros(gx.shape, bool)
        for a, b in DOORS[level]:
            doors |= (gy > a) & (gy < b)
        ok &= ~wall_x | doors
    return xs, ys, ok


def largest_component(ok: np.ndarray, seeds: list[tuple[int, int]]) -> np.ndarray:
    seen = np.zeros(ok.shape, bool)
    queue = deque(s for s in seeds if ok[s])
    for s in queue:
        seen[s] = True
    while queue:
        r, c = queue.popleft()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < ok.shape[0] and 0 <= nc < ok.shape[1] and ok[nr, nc] and not seen[nr, nc]:
                seen[nr, nc] = True
                queue.append((nr, nc))
    return seen


def yaw_quaternion(heading: float) -> list[float]:
    forward = np.array([math.cos(heading), math.sin(heading), 0.0])
    right = np.array([math.sin(heading), -math.cos(heading), 0.0])
    down = np.array([0.0, 0.0, -1.0])
    m = np.column_stack([right, down, forward])
    trace = m[0, 0] + m[1, 1] + m[2, 2]
    if trace > 0:
        s = math.sqrt(trace + 1) * 2
        q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = math.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4, (m[1, 0] - m[0, 1]) / s]
    return [round(float(v), 5) for v in q]


def build_graph():
    keyframes: list[dict] = []
    edges: list[dict] = []
    cell_ids: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

    def add(x, y, z, heading):
        keyframes.append({"heading": round(heading, 4), "id": len(keyframes), "image": None,
                          "position": [round(x, 3), round(y, 3), round(z + EYE, 3)],
                          "rotation": yaw_quaternion(heading), "t": round(len(keyframes) * 0.4, 2)})
        return len(keyframes) - 1

    def link(a, b, kind=None):
        pa, pb = keyframes[a]["position"], keyframes[b]["position"]
        metres = math.dist(pa, pb)
        edges.append({"from": a, "kind": kind or ("walk" if abs(a - b) == 1 else "crossing"), "metres": round(metres, 3), "to": b})

    for level in LEVELS:
        xs, ys, ok = walk_grid(level)
        seed_points = {3: [(8.45, 20.4), (34.6, 2.0)], 4: [(10.0, 3.4)], 5: [(7.55, 23.2)]}[level]
        seeds = [(int((y - 0.0) / GRID), int((x + 12.8) / GRID)) for x, y in seed_points]
        ok = largest_component(ok, seeds)
        ids = np.full(ok.shape, -1, np.int64)
        for r in range(ok.shape[0]):
            cols = range(ok.shape[1]) if r % 2 == 0 else range(ok.shape[1] - 1, -1, -1)
            heading = 0.0 if r % 2 == 0 else math.pi
            for c in cols:
                if ok[r, c]:
                    ids[r, c] = add(float(xs[c]), float(ys[r]), FLOOR_Z[level], heading)
        for r in range(ok.shape[0]):
            for c in range(ok.shape[1]):
                a = ids[r, c]
                if a < 0:
                    continue
                for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                    nr, nc = r + dr, c + dc
                    if not (0 <= nr < ok.shape[0] and 0 <= nc < ok.shape[1]) or ids[nr, nc] < 0:
                        continue
                    if dr and dc and (ids[r + dr, c] < 0 or ids[r, c + dc] < 0):
                        continue
                    link(int(a), int(ids[nr, nc]))
        cell_ids[level] = (xs, ys, ids)

    def nearest(level, x, y):
        xs, ys, ids = cell_ids[level]
        rr, cc = np.nonzero(ids >= 0)
        d = (xs[cc] - x) ** 2 + (ys[rr] - y) ** 2
        k = int(np.argmin(d))
        return int(ids[rr[k], cc[k]])

    def chain(path: list[tuple[float, float, float]], start_level, end_level):
        prev = nearest(start_level, path[0][0], path[0][1])
        stair_ids = []
        for (ax, ay, az), (bx, by, bz) in zip(path, path[1:]):
            steps = max(1, int(math.dist((ax, ay, az), (bx, by, bz)) / 0.6))
            for k in range(1, steps + 1):
                t = k / steps
                x, y, zz = ax + (bx - ax) * t, ay + (by - ay) * t, az + (bz - az) * t
                kf = add(x, y, zz, math.atan2(by - ay, bx - ax))
                link(prev, kf, "walk")
                stair_ids.append(kf)
                prev = kf
        link(prev, nearest(end_level, path[-1][0], path[-1][1]), "walk")
        return stair_ids

    stairs: list[int] = []
    for lower, upper in ((a, b) for a, b in ((3, 4), (4, 5)) if a in LEVELS and b in LEVELS):
        z0, z1 = FLOOR_Z[lower], FLOOR_Z[upper]
        mid = z0 + (z1 - z0) / 2
        stairs += chain([(-5.0, 20.0, z0), (-6.2, 20.8, z0), (-6.2, 24.6, mid), (-5.25, 24.8, mid), (-4.3, 24.6, mid), (-4.3, 21.0, z1), (-5.0, 19.6, z1)], lower, upper)
    x0, x1, y0, y1 = LOUNGE_STAIR
    if 4 in LEVELS:
        stairs += chain([((x0 + x1) / 2, y1 + 0.6, FLOOR_Z[3]), ((x0 + x1) / 2, y1, FLOOR_Z[3]), ((x0 + x1) / 2, y0, FLOOR_Z[4]), ((x0 + x1) / 2, y0 - 0.6, FLOOR_Z[4])], 3, 4)
    return keyframes, edges, cell_ids, nearest, stairs


def seen_order(xyz: np.ndarray, cell_ids, keyframes) -> np.ndarray:
    level_of = np.full(len(xyz), 3) if LEVELS == (3,) else np.where(xyz[:, 2] < FLOOR_Z[4] - 0.2, 3, np.where(xyz[:, 2] < FLOOR_Z[5] - 0.2, 4, 5))
    out = np.zeros(len(xyz), np.float32)
    for level, (xs, ys, ids) in cell_ids.items():
        valid = ids >= 0
        nearest_id = np.full(ids.shape, -1, np.int64)
        queue = deque()
        for r, c in zip(*np.nonzero(valid)):
            nearest_id[r, c] = ids[r, c]
            queue.append((r, c))
        while queue:
            r, c = queue.popleft()
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nr, nc = r + dr, c + dc
                if 0 <= nr < ids.shape[0] and 0 <= nc < ids.shape[1] and nearest_id[nr, nc] < 0:
                    nearest_id[nr, nc] = nearest_id[r, c]
                    queue.append((nr, nc))
        mask = level_of == level
        cc = np.clip(((xyz[mask, 0] + 12.8) / GRID).astype(int), 0, len(xs) - 1)
        rr = np.clip((xyz[mask, 1] / GRID).astype(int), 0, len(ys) - 1)
        out[mask] = nearest_id[rr, cc]
    return out


def write_ply(path: Path, xyz: np.ndarray, rgb: np.ndarray, keyframe: np.ndarray) -> None:
    header = (
        "ply\nformat binary_little_endian 1.0\n"
        f"element vertex {len(xyz)}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "property uchar red\nproperty uchar green\nproperty uchar blue\n"
        "property float keyframe\nend_header\n"
    )
    record = np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("r", "u1"), ("g", "u1"), ("b", "u1"), ("k", "<f4")])
    data = np.empty(len(xyz), record)
    data["x"], data["y"], data["z"] = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    data["r"], data["g"], data["b"] = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    data["k"] = keyframe
    path.write_bytes(header.encode() + data.tobytes())


def main(target: Path) -> None:
    shell()
    floor3()
    if 4 in LEVELS:
        floor4()
    if 5 in LEVELS:
        floor5()
    scatter_people(3, 110, (0.6, 39.4, 0.6, 35.4), [(27.3, 31.9), (27.3, 1.9), (19.45, 10.0), (0.6, 2.0), (0.6, 33.0), (20.2, 2.0), (20.2, 34.8)], lanes=[WALK_LANE])
    if 5 in LEVELS:
        scatter_people(5, 70, (0.6, 39.4, 0.6, 21.4), [(7.55, 23.2), (0.6, 20.7), (0.6, 24.7), (0.6, 30.5), (20.2, 19.6)])
    ceiling3()
    xyz = np.concatenate(points)
    rgb = np.concatenate(colours)
    fixed = np.concatenate([np.full(len(c), flag) for c, flag in zip(points, regular)])
    if len(xyz) > MAX_POINTS:
        loose = np.flatnonzero(~fixed)
        drop = rng.choice(loose, len(xyz) - MAX_POINTS, replace=False)
        keep = np.ones(len(xyz), bool)
        keep[drop] = False
        xyz, rgb = xyz[keep], rgb[keep]
    print(f"{int(fixed.sum())} lattice points of {len(fixed)}")
    keyframes, edges, cell_ids, nearest, stairs = build_graph()
    seen = seen_order(xyz, cell_ids, keyframes)

    places = [
        ("our-table", "Our table", nearest(3, *OUR_CHAIR), [], ["Hacking area"], -math.pi / 2),
        ("hell", "Hell energy", nearest(3, 27.325, 1.9), [], ["Hell energy drink cooler"]),
        ("food", "Food & snacks", nearest(3, 34.5, 2.6), [], ["Food & snacks"]),
        ("stage", "Stage", nearest(3, 16.2, 19.8), ["step"], ["Stage"]),
        ("wc", "Toilets", nearest(3, -1.5, 12.0), ["door"], ["WC"]),
    ]
    hazards = [{"hazard": "stairs", "keyframe": k} for k in stairs[:: max(1, len(stairs) // 12)]]
    target.mkdir(parents=True, exist_ok=True)
    write_ply(target / "geometry.ply", xyz, rgb, seen)
    document = {
        "bounds": {"max": [40.0, 36.0, FLOOR_Z[5] if LEVELS == (3,) else ROOF_Z], "min": [-12.8, 0.0, 0.0]},
        "createdAt": datetime.now(UTC).isoformat(),
        "edges": edges,
        "geometry": {"file": "geometry.ply"},
        "hazards": hazards + [{"hazard": h, "keyframe": k} for _, _, k, hs, *_ in places for h in hs],
        "id": "hype",
        "keyframes": keyframes,
        "name": "Hype Areena, floor 3",
        "places": [{"hazards": p[3], "id": p[0], "keyframe": p[2], "label": p[1], "signs": p[4]} | ({"facing": round(p[5], 4)} if len(p) > 5 else {}) for p in places],
        "source": {
            "device": "none (stand-in for the glasses scan)",
            "reconstruction": "py/hype_venue.py from the Junction 2026 venue maps",
            "walk": "walkable grid at 0.75 m on floor 3",
        },
        "version": 2,
    }
    (target / "map.json").write_text(json.dumps(document, separators=(",", ":")) + "\n")
    print(f"{len(xyz)} points, {len(keyframes)} keyframes, {len(edges)} edges -> {target}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
