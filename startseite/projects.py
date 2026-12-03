"""Projekttracker: Tabelle mit Kunde, Projekt, zugewiesen, Datum, Status (SQLite, gleiche Datenbank wie die Links)."""
from __future__ import annotations

import csv
import io
import re
import sqlite3
import threading
import time
from datetime import date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS project(
  id       INTEGER PRIMARY KEY,
  kunde    TEXT NOT NULL,
  projekt  TEXT NOT NULL,
  zugewiesen TEXT NOT NULL DEFAULT '',
  datum    TEXT NOT NULL DEFAULT '',     -- JJJJ-MM-TT oder leer
  status   TEXT NOT NULL DEFAULT '',
  created  REAL NOT NULL DEFAULT 0,
  updated  REAL NOT NULL DEFAULT 0
);
"""
# Vorschlaege im Status-Feld (frei erweiterbar: jeder neue Wert taucht danach in Vorschlag und Filter auf)
STATUSES = ["offen", "in Arbeit", "wartet", "erledigt", "abgebrochen"]
FIELDS = {"kunde": 100, "projekt": 200, "zugewiesen": 100, "status": 40}
MAX_ROWS = 20000


class ProjectError(ValueError):
    pass


def _text(body: dict, key: str, required: bool) -> str:
    s = re.sub(r"\s+", " ", str(body.get(key) or "")).strip()
    label = {"kunde": "Kunde", "projekt": "Projekt", "zugewiesen": "Zugewiesen", "status": "Status"}[key]
    if required and not s:
        raise ProjectError(f"{label} fehlt")
    if len(s) > FIELDS[key]:
        raise ProjectError(f"{label} zu lang (max. {FIELDS[key]} Zeichen)")
    return s


def _date(v) -> str:
    s = str(v or "").strip()
    if not s:
        return ""
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s)       # 03.12.2026 auch annehmen
    if m:
        s = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        raise ProjectError("Datum ungültig (TT.MM.JJJJ)") from None


def validate(body) -> dict:
    if not isinstance(body, dict):
        raise ProjectError("Ungültige Eingabe")
    return {"kunde": _text(body, "kunde", True), "projekt": _text(body, "projekt", True),
            "zugewiesen": _text(body, "zugewiesen", False), "datum": _date(body.get("datum")),
            "status": _text(body, "status", False)}


class Projects:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def all(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT id, kunde, projekt, zugewiesen, datum, status, updated FROM project "
                                   "ORDER BY datum = '', datum DESC, id DESC").fetchall()
        return [dict(r) for r in rows]

    def add(self, body) -> int:
        d = validate(body)
        now = time.time()
        with self.lock:
            if self.db.execute("SELECT COUNT(*) FROM project").fetchone()[0] >= MAX_ROWS:
                raise ProjectError(f"Zu viele Einträge (max. {MAX_ROWS})")
            return self.db.execute(
                "INSERT INTO project(kunde, projekt, zugewiesen, datum, status, created, updated) VALUES(?,?,?,?,?,?,?)",
                (d["kunde"], d["projekt"], d["zugewiesen"], d["datum"], d["status"], now, now)).lastrowid

    def update(self, pid: int, body):
        d = validate(body)
        with self.lock:
            if self.db.execute("UPDATE project SET kunde=?, projekt=?, zugewiesen=?, datum=?, status=?, updated=? "
                               "WHERE id=?", (d["kunde"], d["projekt"], d["zugewiesen"], d["datum"], d["status"],
                                              time.time(), pid)).rowcount == 0:
                raise KeyError(pid)

    def delete(self, pid: int):
        with self.lock:
            if self.db.execute("DELETE FROM project WHERE id=?", (pid,)).rowcount == 0:
                raise KeyError(pid)

    def csv(self) -> str:
        """Alle Eintraege als CSV (Semikolon, mit BOM – oeffnet sich in Excel direkt richtig)."""
        out = io.StringIO()
        w = csv.writer(out, delimiter=";", lineterminator="\r\n")
        w.writerow(["Kunde", "Projekt", "Zugewiesen", "Datum", "Status"])
        for r in self.all():
            dt = ".".join(reversed(r["datum"].split("-"))) if r["datum"] else ""
            w.writerow([_cell(r["kunde"]), _cell(r["projekt"]), _cell(r["zugewiesen"]), dt, _cell(r["status"])])
        return "﻿" + out.getvalue()


def _cell(s: str) -> str:
    # Formel-Einschleusung in Excel verhindern (=, +, -, @ am Anfang)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s
