#!/usr/bin/env python3
"""SHOOT 01 케이스 STL 생성기 (OpenSCAD 없이 재생성 가능).

enclosure.scad와 동일한 치수 체계를 박스/원기둥 프리미티브 분해로 STL을 만든다.
실행: python3 generate_stl.py [출력경로]  (기본값 ../enclosure.stl)
"""
import math
import struct
import sys
from pathlib import Path

# --- 치수 (enclosure.scad와 동일) ---
W, D = 96.0, 64.0
LOWER_H = 21.0
LID_T = 3.0
WALL = 2.4
FLOOR = 2.4
CORNER = 6.0

PICO_CX, PICO_CY = -16.0, -12.0
PICO_HOLE_DX, PICO_HOLE_DY = 19.5, 17.78 / 2
PICO_TOP = FLOOR + 6.0  # 기판 하면 기준 스탠드오프 높이 (기판 두께 1은 별도)

OLED_CX, OLED_CY = -24.0, 2.0
OLED_WIN_W, OLED_WIN_D = 28.6, 21.0
BTN_Y = 22.0
BUTTONS = [(-12, 12.5), (1, 12.5), (14, 12.5), (30, 16.0)]  # (x, 구멍 크기)
LED_POS = (42.0, 12.0)
USB_CUT = (PICO_CX - 5, PICO_CX + 5, 7.5, 12.5)  # x0,x1,z0,z1

tris = []  # (v1,v2,v3)
boxes = []  # 간섭 점검용


def box(x0, x1, y0, y1, z0, z1, record=True):
    if record:
        boxes.append((x0, x1, y0, y1, z0, z1))
    v = {
        "000": (x0, y0, z0), "100": (x1, y0, z0), "110": (x1, y1, z0), "010": (x0, y1, z0),
        "001": (x0, y0, z1), "101": (x1, y0, z1), "111": (x1, y1, z1), "011": (x0, y1, z1),
    }
    faces = [
        ("000", "110", "100"), ("000", "010", "110"),  # 아래
        ("001", "101", "111"), ("001", "111", "011"),  # 위
        ("000", "100", "101"), ("000", "101", "001"),  # 앞(y0)
        ("110", "010", "011"), ("110", "011", "111"),  # 뒤(y1)
        ("100", "110", "111"), ("100", "111", "101"),  # 오른쪽(x1)
        ("010", "000", "001"), ("010", "001", "011"),  # 왼쪽(x0)
    ]
    for f in faces:
        tris.append(tuple(v[k] for k in f))


def cylinder(cx, cy, z0, z1, r, r_inner=0.0, seg=20):
    pts_o = [(cx + r * math.cos(2 * math.pi * i / seg), cy + r * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    for i in range(seg):
        j = (i + 1) % seg
        a, b = pts_o[i], pts_o[j]
        # 옆면
        tris.append(((a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1)))
        tris.append(((a[0], a[1], z0), (b[0], b[1], z1), (a[0], a[1], z1)))
        # 윗면/아랫면 (중심 삼각팬)
        tris.append(((cx, cy, z1), (a[0], a[1], z1), (b[0], b[1], z1)))
        tris.append(((cx, cy, z0), (b[0], b[1], z0), (a[0], a[1], z0)))
        if r_inner > 0:
            ia = (cx + r_inner * math.cos(2 * math.pi * i / seg), cy + r_inner * math.sin(2 * math.pi * i / seg))
            ib = (cx + r_inner * math.cos(2 * math.pi * (j) / seg), cy + r_inner * math.sin(2 * math.pi * j / seg))
            # 내벽 (방향 반대)
            tris.append(((ia[0], ia[1], z0), (ib[0], ib[1], z1), (ib[0], ib[1], z0)))
            tris.append(((ia[0], ia[1], z0), (ia[0], ia[1], z1), (ib[0], ib[1], z1)))
            # 윗면 링
            tris.append(((a[0], a[1], z1), (ia[0], ia[1], z1), (ib[0], ib[1], z1)))
            tris.append(((a[0], a[1], z1), (ib[0], ib[1], z1), (b[0], b[1], z1)))


def lid_with_holes():
    """리드(96x64, z LOWER_H..+LID_T)를 직사각 구멍들로 차감해 박스로 분해."""
    x0, x1, y0, y1 = -W / 2, W / 2, -D / 2, D / 2
    holes = []
    # OLED 창
    holes.append((OLED_CX - OLED_WIN_W / 2, OLED_CX + OLED_WIN_W / 2,
                  OLED_CY - OLED_WIN_D / 2, OLED_CY + OLED_WIN_D / 2))
    for bx, bs in BUTTONS:
        holes.append((bx - bs / 2, bx + bs / 2, BTN_Y - bs / 2, BTN_Y + bs / 2))
    # LED (정사각 근사 3.4)
    holes.append((LED_POS[0] - 1.7, LED_POS[0] + 1.7, LED_POS[1] - 1.7, LED_POS[1] + 1.7))
    # 나사 구멍 (정사각 근사)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * (W / 2 - CORNER), sy * (D / 2 - CORNER)
            holes.append((cx - 1.7, cx + 1.7, cy - 1.7, cy + 1.7))

    xs = sorted({x0, x1} | {h[0] for h in holes} | {h[1] for h in holes})
    z0, z1 = LOWER_H, LOWER_H + LID_T
    for xa, xb in zip(xs[:-1], xs[1:]):
        if xb - xa < 1e-9:
            continue
        xm = (xa + xb) / 2
        cuts = sorted((h[2], h[3]) for h in holes if h[0] <= xm <= h[1])
        # 구간 병합 후 여집합
        merged = []
        for a, b in cuts:
            a, b = max(a, y0), min(b, y1)
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        cur = y0
        for a, b in merged:
            if a > cur:
                box(xa, xb, cur, a, z0, z1)
            cur = max(cur, b)
        if cur < y1:
            box(xa, xb, cur, y1, z0, z1)


def build():
    # 바닥
    box(-W / 2, W / 2, -D / 2, D / 2, 0, FLOOR)
    # 앞벽 / 좌우벽
    box(-W / 2, W / 2, D / 2 - WALL, D / 2, FLOOR, LOWER_H)
    box(-W / 2, -W / 2 + WALL, -D / 2 + WALL, D / 2 - WALL, FLOOR, LOWER_H)
    box(W / 2 - WALL, W / 2, -D / 2 + WALL, D / 2 - WALL, FLOOR, LOWER_H)
    # 뒷벽 (USB 컷아웃 분해)
    ux0, ux1, uz0, uz1 = USB_CUT
    wy0, wy1 = -D / 2, -D / 2 + WALL
    box(-W / 2, ux0, wy0, wy1, FLOOR, LOWER_H)
    box(ux1, W / 2, wy0, wy1, FLOOR, LOWER_H)
    box(ux0, ux1, wy0, wy1, FLOOR, uz0)
    box(ux0, ux1, wy0, wy1, uz1, LOWER_H)
    # Pico 스탠드오프
    for dx in (-PICO_HOLE_DX, PICO_HOLE_DX):
        for dy in (-PICO_HOLE_DY, PICO_HOLE_DY):
            cylinder(PICO_CX + dx, PICO_CY + dy, FLOOR, FLOOR + 6.0, 3.0)
    # OLED 지지 레일
    box(OLED_CX - 15, OLED_CX + 15, OLED_CY - 14.55, OLED_CY - 12.05, FLOOR, 14.0)
    box(OLED_CX - 15, OLED_CX + 15, OLED_CY + 12.05, OLED_CY + 14.55, FLOOR, 14.0)
    # 나사 보스 (M3 구멍 Ø3.2)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cylinder(sx * (W / 2 - CORNER), sy * (D / 2 - CORNER), FLOOR, LOWER_H, 3.5, r_inner=1.6)
    # 리드
    lid_with_holes()


def write_stl(path: Path):
    with open(path, "wb") as f:
        f.write(b"SHOOT01 enclosure (generate_stl.py)".ljust(80, b"\0"))
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            f.write(struct.pack("<12fH", nx / ln, ny / ln, nz / ln,
                                a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2], 0))


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "enclosure.stl"
    build()
    write_stl(out)
    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    print(f"STL: {out} triangles={len(tris)} boxes={len(boxes)}")
    print(f"bbox x[{min(xs):.1f},{max(xs):.1f}] y[{min(ys):.1f},{max(ys):.1f}] z[{min(zs):.1f},{max(zs):.1f}]")


if __name__ == "__main__":
    main()
