"""Syslog-Dateien aus rsyslog (in der Scan-Ablage): erkennen, zeilenweise lesen, filtern, blaettern.

Erkannt werden Dateien vom Typ *.log und rotierte Fassungen wie *.log-20261201.gz, *.log20261201.gz,
*.log.1, *.log.1.gz. Gelesen wird als Strom (gz wird beim Lesen entpackt), angezeigt werden die
letzten N passenden Zeilen; „aeltere“ blaettert anhand der Zeilennummer zurueck.

Zeilenformate (rsyslog):
  RSYSLOG_FileFormat           2026-12-03T10:15:02.123456+01:00 host prog[123]: Meldung
  RSYSLOG_TraditionalFileFormat Dec  3 10:15:02 host prog[123]: Meldung
  optional mit <PRI> davor (dann ist die Stufe bekannt), sonst wird sie an Stichworten erkannt.
"""
from __future__ import annotations

import gzip
import os
import re
import threading
import zlib
from collections import Counter, deque
from pathlib import Path

LOG_RE = re.compile(r"\.log(?:[-._]?\d[\w.-]*?)?(?:\.gz)?$", re.I)
MAX_READ = 256 * 1024 * 1024        # hoechstens so viel (entpackt) je Aufruf lesen
LINE_MAX = 4000                     # laengere Zeilen werden gekuerzt angezeigt
LIMITS = (200, 1000, 5000)
FACET_MAX = 300                     # max. verschiedene Hosts/Programme in den Auswahllisten
_facets: dict[str, tuple] = {}      # Pfad -> (mtime_ns, Groesse, Hosts, Programme); spart das Zerlegen jeder Zeile
_facets_lock = threading.Lock()

_ERR = re.compile(r"\b(?:err(?:or)?s?|fail(?:ed|ure|s)?|crit(?:ical)?|emerg(?:ency)?|alert|panic|fatal|"
                  r"denied|segfault|oom|out of memory|unreachable)\b", re.I)
_WARN = re.compile(r"\b(?:warn(?:ing)?s?|timed? ?out|retry(?:ing)?|refused|degraded|deprecated)\b", re.I)
# schnelle Vorpruefung, bevor die Stichwort-Regex laeuft (die meisten Zeilen enthalten nichts davon;
# einfache "in"-Pruefungen sind in Python deutlich schneller als eine Sammel-Regex mit re.I)
_ERR_HINT = ("err", "fail", "crit", "emerg", "alert", "panic", "fatal", "denied", "segfault", "oom", "out of memory",
             "unreachable")
_WARN_HINT = ("warn", "time", "retry", "refused", "degraded", "deprecated")
_MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


class LogError(Exception):
    pass


def is_log(name: str) -> bool:
    return not name.startswith(".") and bool(LOG_RE.search(name))


def is_gz(p: Path) -> bool:
    return p.name.lower().endswith(".gz")


def fields(line: str):
    """Zeile zerlegen -> (Zeit, Host, Programm, Meldung, PRI oder None); unbekanntes Format: ("", "", "", Zeile, None).
    Bewusst mit split statt Regex: wird fuer jede Zeile der Datei aufgerufen."""
    pri = None
    s = line
    if s[:1] == "<":
        end = s.find(">", 1, 5)
        if end > 1 and s[1:end].isdigit():
            pri = int(s[1:end])
            s = s[end + 1:]
            if s[:2] == "1 ":                           # RFC 5424: <PRI>1 Zeit Host App PID MSGID SD Meldung
                p5 = s[2:].split(None, 6)
                if len(p5) >= 6 and len(p5[0]) > 18 and p5[0][4] == "-":
                    ts = p5[0]
                    msg = p5[6] if len(p5) > 6 else ""
                    if p5[5] != "-":                    # Structured Data nicht zerlegen, bleibt in der Meldung
                        msg = p5[5] + (" " + msg if msg else "")
                    return (f"{ts[8:10]}.{ts[5:7]}.{ts[0:4]} {ts[11:19]}", p5[1],
                            "" if p5[2] == "-" else p5[2], msg, pri)
                s = s[2:]
    if len(s) > 19 and s[4] == "-" and s[:4].isdigit() and s[10] in "T " and s[13] == ":":
        parts = s.split(None, 2)
        if s[10] == " ":                                # "2026-12-03 10:15:02 host …"
            parts = s.split(None, 3)
            parts = [parts[0] + "T" + parts[1]] + parts[2:] if len(parts) > 1 else parts
        if len(parts) < 3:
            return "", "", "", line, pri
        ts, host, rest = parts
        t = ts[11:19]
        ts = f"{ts[8:10]}.{ts[5:7]}.{ts[0:4]} {t}"
    elif s[:3] in _MON and s[3:4] == " ":
        parts = s.split(None, 4)
        if len(parts) < 5 or not parts[1].isdigit() or parts[2][2:3] != ":":
            return "", "", "", line, pri
        mon, day, t, host, rest = parts
        ts = f"{int(day):02d}.{_MON[mon]:02d}. {t}"
    else:
        return "", "", "", line, pri
    tag, sep, msg = rest.partition(" ")
    if tag.endswith(":") and 1 < len(tag) <= 90:
        prog = tag[:-1].split("[", 1)[0]
        return ts, host, prog, msg, pri
    return ts, host, "", rest, pri


def level_of(msg: str, pri: int | None) -> str:
    if pri is not None:
        sev = pri % 8
        return "err" if sev <= 3 else "warn" if sev == 4 else ""
    low = msg.lower()
    if any(k in low for k in _ERR_HINT) and _ERR.search(msg):
        return "err"
    if any(k in low for k in _WARN_HINT) and _WARN.search(msg):
        return "warn"
    return ""


def parse(line: str) -> dict:
    """Zeile -> {time, host, prog, msg, level} fuer die Anzeige."""
    ts, host, prog, msg, pri = fields(line)
    return {"time": ts, "host": host, "prog": prog, "msg": msg, "level": level_of(msg, pri)}


def _open(p: Path):
    """-> (Binaerstrom, Hinweis). Grosse ungepackte Dateien: nur das Ende lesen (dort steht das Neueste)."""
    if is_gz(p):
        return gzip.open(p, "rb"), None
    f = open(p, "rb")
    size = os.fstat(f.fileno()).st_size
    if size > MAX_READ:
        f.seek(size - MAX_READ)
        f.readline()                                 # angeschnittene Zeile verwerfen
        return f, f"Datei ist {size // 1048576} MB groß – gelesen werden nur die letzten {MAX_READ // 1048576} MB."
    return f, None


def read(p: Path, q: str = "", host: str = "", prog: str = "", level: str = "",
         before: int = 0, limit: int = 1000) -> dict:
    """Letzte `limit` passende Zeilen (vor Zeile `before`, 0 = bis zum Ende).
    q: Woerter, alle muessen vorkommen (ohne Gross/Klein); -wort schliesst aus; "mehrere woerter" als Ganzes."""
    terms, excl = [], []
    for t in re.findall(r'-?"[^"]+"|\S+', q or ""):
        neg = t.startswith("-") and len(t) > 1
        t = t[1:] if neg else t
        t = t.strip('"').lower()
        if t:
            (excl if neg else terms).append(t)
    level = level if level in ("err", "warn", "errwarn") else ""
    hits: deque = deque(maxlen=max(1, limit))
    hosts, progs = Counter(), Counter()
    try:
        st = p.stat()
    except FileNotFoundError:
        raise LogError("Datei gibt es nicht mehr") from None
    key = str(p)
    with _facets_lock:
        cached = _facets.get(key)
    if cached and cached[:2] != (st.st_mtime_ns, st.st_size):
        cached = None
    need_fields = not cached or bool(host or prog or level)
    total = matched = 0
    read_bytes = 0
    note = None
    truncated = False
    try:
        f, note = _open(p)
        with f:
            for lineno, raw in enumerate(f, 1):
                read_bytes += len(raw)
                if read_bytes > MAX_READ:
                    truncated = True
                    break
                try:
                    line = raw.decode("utf-8").rstrip("\r\n")
                except UnicodeDecodeError:              # aeltere Geraete schicken Latin-1
                    line = raw.decode("cp1252", "replace").rstrip("\r\n")
                total = lineno
                if need_fields:
                    _, h, pr, msg, pri = fields(line)
                    if not cached:                       # Hosts/Programme fuer die Auswahllisten zaehlen
                        if h and (h in hosts or len(hosts) < FACET_MAX):
                            hosts[h] += 1
                        if pr and (pr in progs or len(progs) < FACET_MAX):
                            progs[pr] += 1
                if before and lineno >= before:
                    continue
                if host and h != host:
                    continue
                if prog and pr != prog:
                    continue
                if terms or excl:
                    low = line.lower()
                    if any(t not in low for t in terms) or any(t in low for t in excl):
                        continue
                if level:
                    lv = level_of(msg, pri)
                    if lv == "" or (level != "errwarn" and lv != level):
                        continue
                matched += 1
                hits.append((lineno, line))
    except FileNotFoundError:
        raise LogError("Datei gibt es nicht mehr") from None
    except PermissionError:
        raise LogError("Keine Leserechte für diese Datei") from None
    except (OSError, EOFError, zlib.error) as e:
        if not is_gz(p):
            raise LogError(f"Nicht lesbar: {e}") from None
        note = f"gz-Datei beschädigt oder unvollständig – angezeigt wird, was sich entpacken ließ ({e})."
    if truncated:
        note = (f"Nur die ersten {MAX_READ // 1048576} MB (entpackt) gelesen – neuere Zeilen dieser Datei fehlen."
                if is_gz(p) else note)
    if cached:
        host_list, prog_list = cached[2], cached[3]
    else:
        host_list = [h for h, _ in sorted(hosts.items(), key=lambda x: (-x[1], x[0]))]
        prog_list = [p for p, _ in sorted(progs.items(), key=lambda x: (-x[1], x[0]))]
        if note is None:                                 # nur vollstaendig gelesene Dateien merken
            with _facets_lock:
                if len(_facets) > 100:
                    _facets.clear()
                _facets[key] = (st.st_mtime_ns, st.st_size, host_list, prog_list)
    rows = []
    for lineno, line in hits:
        r = parse(line[:LINE_MAX])
        r["n"] = lineno
        r["cut"] = len(line) > LINE_MAX
        rows.append(r)
    older = matched - len(rows)
    return {"rows": rows, "total": total, "matched": matched, "older": older,
            "first": rows[0]["n"] if rows else 0,
            "hosts": host_list, "progs": prog_list, "note": note}
