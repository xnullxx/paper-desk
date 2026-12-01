"""Dibuja el icono (el mismo de qqqbots/static/icon.svg) y lo guarda como .ico, sin librerías.   python icono.py salida.ico"""
from __future__ import annotations

import math
import struct
import sys
import zlib

FONDO, TRAZO, ORO = (0x12, 0x11, 0x0F), (0xEF, 0xEC, 0xE5), (0xE3, 0xA6, 0x3B)
LINEAS = [([(146, 96), (306, 96), (382, 172), (382, 416), (146, 416), (146, 96)], 28, TRAZO), ([(306, 96), (306, 172), (382, 172)], 28, TRAZO),
          ([(196, 338), (240, 338), (240, 282), (288, 282), (288, 238), (332, 238)], 32, ORO)]


def dist(px, py, a, b):
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def png(n: int) -> bytes:
    k, rows = 512 / n, []
    for y in range(n):
        row = bytearray(b"\0")
        for x in range(n):
            px, py, c = (x + 0.5) * k, (y + 0.5) * k, FONDO
            for pts, w, col in LINEAS:
                d = min(dist(px, py, a, b) for a, b in zip(pts, pts[1:]))
                f = max(0.0, min(1.0, (w / 2 - d) / k + 0.5))  # borde suavizado
                c = tuple(round(c[i] + (col[i] - c[i]) * f) for i in range(3))
            row += bytes((*c, 255))
        rows.append(bytes(row))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")


def ico(sizes=(16, 24, 32, 48, 64, 256)) -> bytes:
    imgs = [png(n) for n in sizes]
    out, off = struct.pack("<HHH", 0, 1, len(imgs)), 6 + 16 * len(imgs)
    for n, b in zip(sizes, imgs):
        out += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(b), off)
        off += len(b)
    return out + b"".join(imgs)


if __name__ == "__main__":
    with open(sys.argv[1], "wb") as f:
        f.write(ico())