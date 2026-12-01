"""Almacenamiento en SQLite, una base por bot (qqqbots_data/<modo>.db): operaciones, velas, decisiones, estado en
vivo, eventos, órdenes del panel/Telegram y ajustes. "system.db" guarda el estado del programa (salud, avisos)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime

from . import config
from .indicators import Bar

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bot TEXT, side TEXT, strategy TEXT, signal TEXT, signal_key TEXT, kind TEXT, marker TEXT,
  contract TEXT, strike REAL, expiry TEXT, qty REAL,
  buy_time TEXT, buy_price REAL, sell_time TEXT, sell_price REAL, held_s REAL,
  exit_reason TEXT, pnl REAL, pnl_pct REAL,
  und_buy REAL, und_sell REAL, ema9 REAL, ema21 REAL, ema50 REAL, ema_state TEXT,
  vwap REAL, rsi REAL, status TEXT, buy_order TEXT, sell_order TEXT, day TEXT,
  spread_buy REAL, slip_buy REAL, spread_sell REAL, slip_sell REAL
);
CREATE INDEX IF NOT EXISTS ix_trades_day ON trades(day);
CREATE TABLE IF NOT EXISTS bars (t TEXT PRIMARY KEY, o REAL, h REAL, l REAL, c REAL, v REAL, day TEXT);
CREATE INDEX IF NOT EXISTS ix_bars_day ON bars(day);
CREATE TABLE IF NOT EXISTS status (bot TEXT PRIMARY KEY, json TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, bot TEXT, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS commands (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, cmd TEXT, arg TEXT, src TEXT,
  done INTEGER DEFAULT 0, result TEXT);
CREATE TABLE IF NOT EXISTS signal_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, day TEXT, bot TEXT, signal TEXT,
  side TEXT, contract TEXT, bid REAL, ask REAL, spread_pct REAL, action TEXT);
CREATE INDEX IF NOT EXISTS ix_siglog_day ON signal_log(day);
"""

# Cambios de la base de datos, en orden. PRAGMA user_version guarda cuántos se han aplicado: una base vieja se pone
# al día sola al abrirla (nunca se borra nada). Añade siempre al final.
MIGRATIONS = [
    ["ALTER TABLE trades ADD COLUMN note TEXT", "ALTER TABLE trades ADD COLUMN tags TEXT"],  # 1: diario de operaciones
]
TAG_MAX, NOTE_MAX = 8, 2000


def migrate(c: sqlite3.Connection) -> int:
    """Aplica los cambios pendientes y devuelve la versión final."""
    v = c.execute("PRAGMA user_version").fetchone()[0]
    for i, steps in enumerate(MIGRATIONS[v:], start=v + 1):
        cols = {r[1] for r in c.execute("PRAGMA table_info(trades)")}
        for sql in steps:
            col = sql.split("ADD COLUMN ")[1].split()[0] if "ADD COLUMN" in sql else None
            if col and col in cols:
                continue  # ya estaba (base creada a mano o migración a medias)
            c.execute(sql)
        c.execute(f"PRAGMA user_version={i}")
        c.commit()
    return c.execute("PRAGMA user_version").fetchone()[0]


def clean_tags(tags) -> str:
    """'Fed, gap,  Fed' -> 'fed,gap' (minúsculas, sin repetir, como mucho 8 de 24 letras)."""
    if isinstance(tags, str):
        tags = tags.replace(";", ",").split(",")
    out = []
    for t in tags or []:
        t = " ".join(str(t).strip().lower().split())[:24]
        if t and t not in out:
            out.append(t)
    return ",".join(out[:TAG_MAX])


class Store:
    def __init__(self, mode: str):
        self.mode = mode
        self.path = config.DATA_DIR / f"{mode}.db"
        self._local = threading.local()
        with self.conn() as c:
            c.executescript(SCHEMA)
            c.execute("PRAGMA journal_mode=WAL")
        migrate(self.conn())

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is not None and time.monotonic() - self._local.checked > 5:
            # si el disco ha fallado un momento (unidad de red o en la nube), la conexión vieja ya no sirve: se abre otra
            self._local.checked = time.monotonic()
            try:
                c.execute("PRAGMA schema_version").fetchone()
            except sqlite3.Error:
                try:
                    c.close()
                except sqlite3.Error:
                    pass
                c = None
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
            c.row_factory = sqlite3.Row
            self._local.c, self._local.checked = c, time.monotonic()
        return c

    # ---------------------------------------------------------------- ajustes del bot (pausa, capital, reinvertir)
    def get_desk(self) -> config.DeskSettings:
        raw = self.get_meta("desk")
        return config.DeskSettings.from_dict(json.loads(raw)) if raw else config.DeskSettings()

    def update_desk(self, patch: dict) -> config.DeskSettings:
        d = self.get_desk().to_dict()
        if "paused" in patch:
            d["paused"] = bool(patch["paused"])
        if "signals_only" in patch:
            d["signals_only"] = bool(patch["signals_only"])
        if "compound" in patch:
            d["compound"] = bool(patch["compound"])
        for k in ("max_loss_day", "max_loss_week", "max_loss_month"):
            if k in patch:
                from .limits import clean_limit
                d[k] = clean_limit(patch[k])
        if "capital" in patch:
            try:
                d["capital"] = round(max(10.0, min(float(patch["capital"]), 1000000.0)), 2)
            except (TypeError, ValueError):
                pass
        self.set_meta("desk", json.dumps(d))
        return config.DeskSettings.from_dict(d)

    # ---------------------------------------------------------------- órdenes manuales (panel / Telegram)
    def push_command(self, cmd: str, arg: str = "", src: str = "panel") -> int:
        with self.conn() as c:
            cur = c.execute("INSERT INTO commands (ts,cmd,arg,src) VALUES (?,?,?,?)",
                            (datetime.now(config.ET).isoformat(), cmd, arg, src))
            return int(cur.lastrowid)

    def pending_commands(self) -> list[dict]:
        return [dict(r) for r in self.conn().execute("SELECT * FROM commands WHERE done=0 ORDER BY id")]

    def command(self, cid: int) -> dict | None:
        r = self.conn().execute("SELECT * FROM commands WHERE id=?", (cid,)).fetchone()
        return dict(r) if r else None

    def finish_command(self, cid: int, result: str) -> None:
        with self.conn() as c:
            c.execute("UPDATE commands SET done=1, result=? WHERE id=?", (result, cid))

    # ---------------------------------------------------------------- decisiones de cada comprobación
    def log_signal(self, row: dict) -> None:
        keys = ",".join(row)
        with self.conn() as c:
            c.execute(f"INSERT INTO signal_log ({keys}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))

    def signal_log(self, day_from: str | None = None, day_to: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM signal_log WHERE 1=1", []
        if day_from:
            q += " AND day>=?"
            args.append(day_from)
        if day_to:
            q += " AND day<=?"
            args.append(day_to)
        return [dict(r) for r in self.conn().execute(q + " ORDER BY id", args)]

    # ---------------------------------------------------------------- operaciones
    def open_trade(self, row: dict) -> int:
        row = {**row, "status": "open"}
        keys = ",".join(row)
        with self.conn() as c:
            cur = c.execute(f"INSERT INTO trades ({keys}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
            return int(cur.lastrowid)

    def close_trade(self, trade_id: int, row: dict) -> None:
        row = {**row, "status": "closed"}
        sets = ",".join(f"{k}=?" for k in row)
        with self.conn() as c:
            c.execute(f"UPDATE trades SET {sets} WHERE id=?", (*row.values(), trade_id))

    def open_trades(self) -> list[dict]:
        return [dict(r) for r in self.conn().execute("SELECT * FROM trades WHERE status='open'")]

    def trades(self, day_from: str | None = None, day_to: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM trades WHERE 1=1", []
        if day_from:
            q += " AND day>=?"
            args.append(day_from)
        if day_to:
            q += " AND day<=?"
            args.append(day_to)
        return [dict(r) for r in self.conn().execute(q + " ORDER BY buy_time", args)]

    def trade(self, trade_id: int) -> dict | None:
        r = self.conn().execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
        return dict(r) if r else None

    def set_journal(self, trade_id: int, note: str | None = None, tags=None) -> dict | None:
        """Nota y etiquetas de una operación (diario). None = no cambiar ese campo."""
        if not self.trade(trade_id):
            return None
        with self.conn() as c:
            if note is not None:
                c.execute("UPDATE trades SET note=? WHERE id=?", (str(note).strip()[:NOTE_MAX] or None, trade_id))
            if tags is not None:
                c.execute("UPDATE trades SET tags=? WHERE id=?", (clean_tags(tags) or None, trade_id))
        return self.trade(trade_id)

    def rename_bot(self, old: str, new: str) -> None:
        """Cada base es de un solo bot: al cambiarle el nombre, su historial va con él."""
        with self.conn() as c:
            for t in ("trades", "signal_log"):
                c.execute(f"UPDATE {t} SET bot=? WHERE bot=?", (new, old))
            c.execute("DELETE FROM status WHERE bot=?", (new,))
            c.execute("UPDATE status SET bot=? WHERE bot=?", (new, old))

    def days(self) -> list[str]:
        rows = self.conn().execute("SELECT DISTINCT day FROM bars UNION SELECT DISTINCT day FROM trades ORDER BY 1")
        return [r[0] for r in rows if r[0]]

    def clear_trades(self) -> None:
        with self.conn() as c:
            for t in ("trades", "events", "status", "signal_log"):
                c.execute(f"DELETE FROM {t}")

    # ---------------------------------------------------------------- velas
    def save_bars(self, bars: list[Bar]) -> None:
        with self.conn() as c:
            c.executemany("INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?)",
                          [(*b.to_row(), b.t.date().isoformat()) for b in bars])

    def bars(self, day_from: str, day_to: str) -> list[Bar]:
        rows = self.conn().execute("SELECT * FROM bars WHERE day>=? AND day<=? ORDER BY t", (day_from, day_to))
        return [Bar(datetime.fromisoformat(r["t"]), r["o"], r["h"], r["l"], r["c"], r["v"]) for r in rows]

    # ---------------------------------------------------------------- estado / eventos
    def set_status(self, bot: str, data: dict) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO status VALUES (?,?,?)",
                      (bot, json.dumps(data, default=str), datetime.now(config.ET).isoformat()))

    def statuses(self) -> dict:
        return {r["bot"]: {**json.loads(r["json"]), "updated": r["updated"]}
                for r in self.conn().execute("SELECT * FROM status")}

    def event(self, bot: str, kind: str, text: str, ts: datetime | None = None) -> None:
        ts = ts or datetime.now(config.ET)
        with self.conn() as c:
            c.execute("INSERT INTO events (ts,bot,kind,text) VALUES (?,?,?,?)", (ts.isoformat(), bot, kind, text))

    def events(self, limit: int = 200, kind: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM events", []
        if kind:
            q += " WHERE kind=?"
            args.append(kind)
        return [dict(r) for r in self.conn().execute(q + " ORDER BY id DESC LIMIT ?", (*args, limit))]

    def get_meta(self, k: str, default: str | None = None) -> str | None:
        r = self.conn().execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else default

    def set_meta(self, k: str, v: str) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, v))
