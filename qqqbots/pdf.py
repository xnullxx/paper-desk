"""PDF sencillo sin librerías: texto, líneas y gráficos de línea en A4, con la letra Helvetica que todo lector trae."""
from __future__ import annotations

import zlib

W, H = 595.28, 841.89
M = 48.0
# anchos de Helvetica (milésimas de la altura) de los caracteres que más se usan; el resto, 556
WIDTHS = {**{c: 556 for c in "0123456789abdeghnopqu?$_#"}, **{c: 222 for c in "ijl"}, **{c: 278 for c in " ,.:;/!ftI|\\"}, **{c: 333 for c in "()-r`"}, **{c: 500 for c in "cksvxyzJ"},
          "m": 833, "w": 722, "W": 944, "M": 833, "%": 889, "+": 584, "=": 584, "<": 584, ">": 584, "'": 191, '"': 355, "·": 278, "–": 556, "—": 1000, "−": 584,
          **{c: 667 for c in "ABEKPSVXYÁÉ"}, **{c: 722 for c in "CDHNRUÑÚ"}, **{c: 778 for c in "GOQÓ"}, **{c: 611 for c in "FTZL"}, "Í": 278, "í": 278, "á": 556, "é": 556, "ó": 556, "ú": 556, "ñ": 556}


def enc(s: str) -> bytes:
    s = str(s).replace("−", "-").replace("→", "a").replace("▲", "sube").replace("▼", "baja")
    return s.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def width(s: str, size: float, bold: bool = False) -> float:
    return sum(WIDTHS.get(c, 556) for c in str(s)) / 1000 * size * (1.06 if bold else 1.0)


class Pdf:
    def __init__(self, title: str, footer: str = ""):
        self.title, self.footer = title, footer
        self.pages: list[list[bytes]] = []
        self.new_page()

    def new_page(self) -> None:
        self.pages.append([])
        self.y = H - M

    def _op(self, b: bytes) -> None:
        self.pages[-1].append(b)

    def need(self, h: float) -> None:
        if self.y - h < M + 24:
            self.new_page()

    def put(self, x: float, y: float, s, size: float = 9.5, bold: bool = False, color=(0.11, 0.10, 0.09), right: bool = False) -> None:
        if right:
            x -= width(s, size, bold)
        self._op(b"BT /F%d %.2f Tf %.3f %.3f %.3f rg %.2f %.2f Td (%s) Tj ET" % (2 if bold else 1, size, *color, x, y, enc(s)))

    def line(self, x1, y1, x2, y2, w: float = 0.5, color=(0.8, 0.77, 0.7)) -> None:
        self._op(b"%.3f %.3f %.3f RG %.2f w %.2f %.2f m %.2f %.2f l S" % (*color, w, x1, y1, x2, y2))

    def text(self, s, size: float = 9.5, bold: bool = False, color=(0.11, 0.10, 0.09), gap: float = 4) -> None:
        """Párrafo que se parte solo en líneas."""
        words, cur = str(s).split(), ""
        lines = []
        for w in words:
            if cur and width(cur + " " + w, size, bold) > W - 2 * M:
                lines.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        lines.append(cur)
        for ln in lines:
            self.need(size * 1.4)
            self.y -= size * 1.3
            self.put(M, self.y, ln, size, bold, color)
        self.y -= gap

    def table(self, head: list[str], rows: list[list], widths: list[float], right: set[int], size: float = 8.5, colors=None) -> None:
        """Columnas en fracciones del ancho; la cabecera se repite en cada página. colors(fila, columna) -> color o None."""
        total = W - 2 * M
        xs, x = [], M
        for w in widths:
            xs.append((x, x + w * total))
            x += w * total

        def header():
            self.need(40)
            self.y -= size * 1.6
            for i, h in enumerate(head):
                self.put(xs[i][1] - 4 if i in right else xs[i][0], self.y, h, size - 0.5, False, (0.4, 0.37, 0.32), i in right)
            self.y -= 4
            self.line(M, self.y, W - M, self.y, 0.8, (0.6, 0.57, 0.5))
        header()
        for r in rows:
            if self.y - size * 1.9 < M + 24:
                self.new_page()
                header()
            self.y -= size * 1.7
            for i, v in enumerate(r):
                s = str(v)
                room = xs[i][1] - xs[i][0] - 6
                while width(s, size) > room and len(s) > 2:
                    s = s[:-2] + "."
                c = colors(r, i) if colors else None
                self.put(xs[i][1] - 4 if i in right else xs[i][0], self.y, s, size, False, c or (0.11, 0.10, 0.09), i in right)
            self.y -= size * 0.45
            self.line(M, self.y, W - M, self.y, 0.3)
        self.y -= 8

    def chart(self, values: list[float], h: float = 110, color=(0.57, 0.36, 0.0)) -> None:
        if len(values) < 2:
            return
        self.need(h + 20)
        top, bot = self.y - 6, self.y - 6 - h
        lo, hi = min(values), max(values)
        k = (hi - lo) or 1
        if lo <= 0 <= hi:
            z = bot + (0 - lo) / k * h
            self.line(M, z, W - M, z, 0.3)
        step = (W - 2 * M) / (len(values) - 1)
        pts = [(M + i * step, bot + (v - lo) / k * h) for i, v in enumerate(values)]
        self._op(b"%.3f %.3f %.3f RG 1.2 w 1 j %.2f %.2f m " % (*color, *pts[0]) + b" ".join(b"%.2f %.2f l" % p for p in pts[1:]) + b" S")
        self.y = bot - 10

    def build(self) -> bytes:
        objs: list[bytes] = []

        def obj(b: bytes) -> int:
            objs.append(b)
            return len(objs)
        f1 = obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        pages_id = len(objs) + 1 + 2 * len(self.pages)
        kids = []
        n = len(self.pages)
        for i, ops in enumerate(self.pages):
            self_ops = list(ops)
            foot = f"{self.footer}   ·   {i + 1} / {n}"
            self_ops.append(b"BT /F1 7.5 Tf 0.4 0.37 0.32 rg %.2f %.2f Td (%s) Tj ET" % (M, M - 16, enc(foot)))
            data = zlib.compress(b"\n".join(self_ops))
            c = obj(b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(data), data))
            kids.append(obj(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>" % (pages_id, W, H, f1, f2, c)))
        pid = obj(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), n))
        assert pid == pages_id
        cat = obj(b"<< /Type /Catalog /Pages %d 0 R /Lang (es) >>" % pid)
        info = obj(b"<< /Title (%s) /Producer (Paper Desk) >>" % enc(self.title))
        out, offs = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n", []
        for i, b in enumerate(objs, 1):
            offs.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (i, b)
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, cat, info, xref)
        return out
