"""Kraftstoffpreise ueber die Tankerkoenig-API (Daten der MTS-K, CC BY 4.0).

Regeln des Anbieters: eigener Key je Installation (nicht veroeffentlichen), automatische Abfragen
hoechstens alle 5 Minuten und nicht zu runden Uhrzeiten. Der Server fragt deshalb nur ab, wenn eine
offene Seite die Preise anfordert und der letzte Stand aelter als REFRESH ist; alle Besucher teilen
sich diesen Stand.
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

API = "https://creativecommons.tankerkoenig.de/json/"
DEMO_PREFIX = "00000000-0000-"   # daran sind die Test-Keys des Anbieters erkennbar
SOURCE_URL = "https://www.tankerkoenig.de"
TYPES = {"e10": "E10", "e5": "E5", "diesel": "Diesel"}
REFRESH = 10 * 60        # so alt duerfen die Preise werden
RETRY = 5 * 60           # nach einem Fehler (Untergrenze des Anbieters)
MAX_STATIONS = 10        # prices.php nimmt hoechstens 10 IDs
MAX_RADIUS = 25          # km, Grenze der Umkreissuche
_UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.I)


class FuelError(ValueError):
    pass


def valid_key(key) -> str:
    key = str(key or "").strip().lower()
    if not _UUID.match(key):
        raise FuelError("API-Key: Format xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx erwartet")
    return key


def parse_coords(text) -> tuple[float, float]:
    """'50.123, 9.456' (so liefern es Kartendienste), auch mit Dezimalkomma: '50,123 9,456'."""
    s = str(text or "").strip()
    m = (re.match(r"^(-?\d+\.\d+)[\s,;]+(-?\d+\.\d+)$", s)
         or re.match(r"^(-?\d+,\d+)[\s;]+(-?\d+,\d+)$", s))
    if not m:
        raise FuelError("Koordinaten: Breite, Länge angeben, z. B. 52.5210, 13.4380")
    lat, lng = (float(x.replace(",", ".")) for x in m.groups())
    if not (47 <= lat <= 55.5 and 5.5 <= lng <= 15.5):
        raise FuelError("Koordinaten liegen nicht in Deutschland (erst Breite, dann Länge)")
    return round(lat, 5), round(lng, 5)


def parse_radius(v) -> int:
    try:
        r = int(v)
    except (TypeError, ValueError):
        raise FuelError(f"Radius: 1–{MAX_RADIUS} km") from None
    if not 1 <= r <= MAX_RADIUS:
        raise FuelError(f"Radius: 1–{MAX_RADIUS} km")
    return r


def valid_types(v) -> list[str]:
    types = [t for t in TYPES if isinstance(v, list) and t in v]
    if not types:
        raise FuelError("Mindestens eine Sorte wählen")
    return types


def valid_stations(v) -> list[dict]:
    if not isinstance(v, list) or len(v) > MAX_STATIONS:
        raise FuelError(f"Höchstens {MAX_STATIONS} Tankstellen")
    out = {}
    for s in v:
        if not isinstance(s, dict) or not _UUID.match(str(s.get("id", ""))):
            raise FuelError("Ungültige Tankstelle")
        sid = s["id"].lower()
        out[sid] = {"id": sid, "name": str(s.get("name") or "Tankstelle")[:80],
                    "addr": str(s.get("addr") or "")[:160]}
    return list(out.values())


def _price(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def _call(path: str, params: dict, key: str) -> dict:
    """Eine Abfrage. Fehlertexte enthalten nie die URL (darin steht der Key)."""
    req = urllib.request.Request(API + path + "?" + urlencode(params | {"apikey": key}),
                                 headers={"User-Agent": "startseite", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read(2_000_000))
    except urllib.error.HTTPError as e:
        raise FuelError(f"Tankerkönig antwortet mit HTTP {e.code}") from None
    except OSError:                       # URLError, Timeout, TLS
        raise FuelError("Tankerkönig nicht erreichbar") from None
    except ValueError:
        raise FuelError("Tankerkönig: Antwort nicht lesbar") from None
    if not isinstance(d, dict) or not d.get("ok"):
        msg = str(d.get("message") or "unbekannter Fehler") if isinstance(d, dict) else "unbekannter Fehler"
        raise FuelError("Tankerkönig: " + msg.replace(key, "…")[:200])
    return d


def search(key: str, lat: float, lng: float, radius: int) -> list[dict]:
    """Umkreissuche fuer die Einstellungen, nach Entfernung sortiert."""
    d = _call("list.php", {"lat": lat, "lng": lng, "rad": radius, "type": "all", "sort": "dist"}, key)
    out = []
    for s in d.get("stations") or []:
        street = f"{s.get('street') or ''} {s.get('houseNumber') or ''}".strip()
        plz = s.get("postCode")
        place = f"{f'{plz:05d}' if isinstance(plz, int) else plz or ''} {s.get('place') or ''}".strip()
        out.append({"id": s["id"], "name": str(s.get("brand") or s.get("name") or "Tankstelle").strip(),
                    "addr": ", ".join(x for x in (street, place) if x), "dist": s.get("dist"),
                    "open": bool(s.get("isOpen")), **{t: _price(s.get(t)) for t in TYPES}})
    return out


class FuelPrices:
    """Preise der ausgewaehlten Tankstellen mit gemeinsamem Zwischenspeicher."""

    def __init__(self):
        self._lock = threading.Lock()        # haelt, wer gerade abfragt
        self._cfg = None                     # Key + IDs, zu denen der Stand gehoert
        self._prices: dict = {}
        self._ts = 0.0                       # letzter Erfolg
        self._next = 0.0                     # fruehestens dann wieder abfragen
        self._error = ""

    def get(self, key: str, stations: list[dict], types: list[str]) -> dict:
        cfg = (key, tuple(s["id"] for s in stations))
        # Fragt gerade ein anderer Besucher ab, nicht warten, sondern den bisherigen Stand zeigen
        busy = not self._lock.acquire(blocking=False)
        if not busy:
            try:
                if cfg != self._cfg:
                    self._cfg, self._prices, self._ts, self._next, self._error = cfg, {}, 0.0, 0.0, ""
                if time.time() >= self._next:
                    self._fetch(key, cfg[1])
            finally:
                self._lock.release()
        now = time.time()
        rows = []
        for s in stations:
            p = self._prices.get(s["id"]) or {}
            rows.append({"name": s["name"], "addr": s["addr"], "status": p.get("status", ""),
                         **{t: _price(p.get(t)) for t in types}})
        best = {}
        for t in types:
            offen = [(r[t], i) for i, r in enumerate(rows) if r["status"] == "open" and r[t]]
            best[t] = min(offen)[1] if offen else None
        # etwas Zufall, damit die Abfragen nicht auf runde Zeiten fallen
        wait = 3 if busy else max(1, self._next - now) + random.uniform(1, 20)
        return {"types": [{"id": t, "label": TYPES[t], "best": best[t]} for t in types], "stations": rows,
                "ts": round(self._ts * 1000) or None, "error": self._error, "demo": key.startswith(DEMO_PREFIX),
                "next_in": round(wait)}

    def _fetch(self, key: str, ids: tuple):
        try:
            d = _call("prices.php", {"ids": ",".join(ids)}, key)
            prices = d.get("prices")
            if not isinstance(prices, dict):
                raise FuelError("Tankerkönig: Antwort ohne Preise")
            self._prices = {k.lower(): v for k, v in prices.items() if isinstance(v, dict)}
            self._ts, self._error, self._next = time.time(), "", time.time() + REFRESH
        except FuelError as e:
            self._error, self._next = str(e), time.time() + RETRY
