"""Vela de 1 minuto."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class Bar:
    t: datetime  # inicio de la vela (hora de Nueva York)
    o: float
    h: float
    l: float  # noqa: E741
    c: float
    v: float

    def to_row(self) -> tuple:
        return (self.t.isoformat(), self.o, self.h, self.l, self.c, self.v)
