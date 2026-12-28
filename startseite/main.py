"""startseite – Weboberflaeche (FastAPI). Start: python3 -m startseite.main [--port 8080]"""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time
import zlib
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import VERSION, fuel, logs, scanjobs
from .nmapxml import NmapError
from .projects import STATUSES, ProjectError, Projects
from .scans import ScanRoot, diff, same_options
from .settings import BG_MAX, NtpClock, Settings, SettingsError
from .store import Store, StoreError, normalize_url

HERE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("STARTSEITE_DATA_DIR", "data")).resolve()
SCAN_DIR = Path(os.environ.get("STARTSEITE_SCAN_DIR", "scans")).resolve()
SMB_SHARE = os.environ.get("STARTSEITE_SMB_SHARE", "nmap")
SESSION_HOURS = 8

DATA_DIR.mkdir(parents=True, exist_ok=True)
SCAN_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- Geheimnisse
SECRETS = DATA_DIR / "secrets.json"


def load_secrets() -> dict:
    try:
        return json.loads(SECRETS.read_text("utf-8"))
    except FileNotFoundError:
        return {}


def save_secrets(d: dict):
    tmp = SECRETS.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), "utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, SECRETS)


def ensure_secrets() -> dict:
    d = load_secrets()
    if not d.get("session_key"):
        d["session_key"] = secrets.token_hex(32)
        save_secrets(d)
    return d


def hash_pw(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        algo, salt, h = stored.split("$")
        if algo != "scrypt":
            return False
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calc.hex(), h)


# ---------------------------------------------------------------- App
store = Store(DATA_DIR / "startseite.db")
projects = Projects(DATA_DIR / "startseite.db")
scans = ScanRoot(SCAN_DIR)
settings = Settings(DATA_DIR)
clock = NtpClock(settings)
fuel_prices = fuel.FuelPrices()

@asynccontextmanager
async def lifespan(_app):
    clock.start()          # NTP-Abfrage im Hintergrund
    yield


app = FastAPI(title="startseite", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=ensure_secrets()["session_key"], session_cookie="startseite",
                   max_age=SESSION_HOURS * 3600, same_site="strict", https_only=False)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
tpl = Jinja2Templates(directory=HERE / "templates")


def f_dt(ts, fmt="%d.%m.%Y %H:%M"):
    return time.strftime(fmt, time.localtime(ts)) if ts else "–"


def f_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024


def f_dur(s):
    if s is None:
        return "–"
    s = int(round(s))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60} s"
    return f"{s // 3600} h {s % 3600 // 60} min"


def f_qs(d: dict) -> str:
    """Query-String ohne leere Werte."""
    return urlencode({k: v for k, v in d.items() if v not in ("", None, 0)})


tpl.env.filters.update(dt=f_dt, size=f_size, dur=f_dur, qs=f_qs)
tpl.env.globals.update(version=VERSION, smb_share=SMB_SHARE)


def render(request: Request, name: str, ctx: dict, status: int = 200):
    ctx.setdefault("editing", is_editor(request))
    ctx.setdefault("site", settings.get())
    ctx.setdefault("fuel_on", bool(ctx["site"]["fuel_stations"] and load_secrets().get("fuel_key")))
    return tpl.TemplateResponse(request, name, ctx, status_code=status)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    msg = {404: "Nicht gefunden"}.get(exc.status_code, exc.detail)
    return render(request, "error.html", {"status": exc.status_code, "detail": msg}, exc.status_code)


# ---------------------------------------------------------------- Anmeldung
_fails: dict[str, list] = {}
_fails_lock = threading.Lock()


def is_editor(request: Request) -> bool:
    stored = load_secrets().get("password")
    return bool(stored) and request.session.get("edit") is True and request.session.get("pwv") == stored[-16:]


def csrf(request: Request):
    # Aenderungen nur per fetch() der eigenen Seite (Header + SameSite=strict-Cookie)
    if request.headers.get("x-requested-with") != "startseite":
        raise HTTPException(403, "Ungültige Anfrage")


def require_editor(request: Request):
    csrf(request)
    if not is_editor(request):
        raise HTTPException(401, "Nicht angemeldet – bitte neu anmelden")


@app.post("/api/login")
def api_login(request: Request, body: dict = Body(...)):
    csrf(request)
    ip = request.client.host if request.client else "?"
    now = time.time()
    with _fails_lock:
        f = _fails.get(ip)
        if f and f[1] > now:
            raise HTTPException(429, f"Zu viele Fehlversuche – bitte {int(f[1] - now) + 1} s warten")
    stored = load_secrets().get("password")
    if not stored:
        raise HTTPException(409, "Es ist kein Bearbeiten-Passwort gesetzt (siehe README: --set-password)")
    if not check_pw(str(body.get("password", "")), stored):
        with _fails_lock:
            n = (_fails.get(ip, [0, 0])[0]) + 1
            _fails[ip] = [n, now + 60 if n >= 5 else 0]
        raise HTTPException(403, "Falsches Passwort")
    with _fails_lock:
        _fails.pop(ip, None)
    request.session.clear()
    request.session.update(edit=True, pwv=stored[-16:])
    return {"ok": True}


@app.post("/api/logout")
def api_logout(request: Request):
    csrf(request)
    request.session.clear()
    return {"ok": True}


# ---------------------------------------------------------------- Links
def _decorate(groups):
    for g in groups:
        for l in g["links"]:
            u = urlsplit(l["url"])
            l["domain"] = u.netloc or u.path
            l["initial"] = (l["name"][:1] or "?").upper()
            l["hue"] = zlib.crc32(l["name"].lower().encode()) % 360
    return groups


LAYOUT_COOKIE = "startseite_layout"   # persoenliche Gruppen-Reihenfolge: "3.1.2" (Gruppen-IDs)


COLOR_COOKIE = "startseite_colors"   # persoenliche Gruppenfarben: "3-2.7-5" (Gruppen-ID - Paletten-Nr.)
COLORS = ["rot", "orange", "gelb", "grün", "türkis", "blau", "violett", "pink", "grau"]   # Nr. 1..9


def _personal_order(request: Request) -> list[tuple[int, bool]]:
    """Cookie "3.1_4.2": Spalten durch ".", Gruppen in derselben Spalte durch "_" getrennt
    -> [(3, False), (1, False), (4, True), (2, False)]  (True = unter der vorigen Gruppe)."""
    out = []
    for cell in request.cookies.get(LAYOUT_COOKIE, "").split(".")[:500]:
        ids = [int(x) for x in cell.split("_") if x.isdigit()]
        out += [(gid, i > 0) for i, gid in enumerate(ids)]
    return out[:500]


def _stacks(groups: list[dict]) -> list[list[dict]]:
    """Gruppen -> Spalten-Stapel (eine Zelle im Raster je Stapel)."""
    stacks = []
    for g in groups:
        if g.get("stacked") and stacks:
            stacks[-1].append(g)
        else:
            stacks.append([g])
    return stacks


MY_COOKIE = "startseite_my"          # eigene Links: startseite_my0 … my3 = base64url(JSON [[name, url, notiz], …])
MY_CHUNKS = 4                         # je Cookie max. ~3800 Zeichen; zusammen <= ~15 KB Header
MY_MAX = 150


def _my_links(request: Request) -> list[dict]:
    raw = "".join(request.cookies.get(f"{MY_COOKIE}{i}", "") for i in range(MY_CHUNKS))
    if not raw:
        return []
    try:
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return []
    out = []
    for item in data[:MY_MAX] if isinstance(data, list) else []:
        if not isinstance(item, list) or len(item) < 2:
            continue
        try:
            url = normalize_url(str(item[1]))
        except StoreError:
            continue                                   # z. B. javascript: – wird nie ausgegeben
        name = str(item[0] or "").strip()[:100] or (urlsplit(url).hostname or url)
        note = str(item[2] if len(item) > 2 and item[2] else "").strip()[:500]
        out.append({"id": f"m{len(out)}", "name": name, "url": url, "note": note, "host": ""})
    return out


def _personal_colors(request: Request) -> dict[int, int]:
    out = {}
    for part in request.cookies.get(COLOR_COOKIE, "").split(".")[:500]:
        gid, _, c = part.partition("-")
        if gid.isdigit() and c.isdigit() and 1 <= int(c) <= len(COLORS):
            out[int(gid)] = int(c)
    return out


@app.get("/", response_class=HTMLResponse)
def page_index(request: Request):
    groups = store.all()
    my = _my_links(request)
    if my:
        # eigene Links des Besuchers als Gruppe mit der ID 0 (nur im Cookie, nie in der Datenbank)
        groups.insert(0, {"id": 0, "name": "Eigene Links", "own": True, "links": my,
                          "scheme": "", "prefix": "", "suffix": "", "template": ""})
    groups = _decorate(groups)
    colors = _personal_colors(request)
    for g in groups:
        g["color"] = colors.get(g["id"], 0)
    editing = is_editor(request)
    order = _personal_order(request)
    personal = bool(order) and not editing        # im Bearbeiten-Modus gilt die Standard-Reihenfolge
    if personal:
        rank = {gid: i for i, (gid, _) in enumerate(order)}
        stacked = dict(order)
        # bekannte Gruppen in eigener Reihenfolge, neue Gruppen hinten in Standard-Reihenfolge (je eigene Spalte);
        # "Eigene Links" ohne eigenen Platz in der Anordnung bleiben vorne
        groups.sort(key=lambda g: (0, rank[g["id"]]) if g["id"] in rank else ((-1, 0) if g.get("own") else (1, 0)))
        for g in groups:
            g["stacked"] = stacked.get(g["id"], False)
    return render(request, "index.html", {"nav": "links", "groups": groups, "stacks": _stacks(groups),
                                          "editing": editing,
                                          "personal": personal, "colors": COLORS,
                                          "has_pw": bool(load_secrets().get("password"))})


def _int_id(v, what="Gruppe"):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise HTTPException(400, f"{what} fehlt") from None


def _store_call(fn, *args):
    try:
        return fn(*args)
    except StoreError as e:
        raise HTTPException(400, str(e)) from None
    except KeyError:
        raise HTTPException(404, "Eintrag gibt es nicht mehr – Seite neu laden") from None


@app.post("/api/groups")
def api_group_add(request: Request, body: dict = Body(...)):
    require_editor(request)
    return {"id": _store_call(store.add_group, body.get("name"), body.get("scheme"),
                              body.get("prefix"), body.get("suffix"))}


@app.put("/api/groups/{gid}")
def api_group_update(gid: int, request: Request, body: dict = Body(...)):
    require_editor(request)
    if "scheme" in body:
        _store_call(store.update_group, gid, body.get("name"), body.get("scheme"),
                    body.get("prefix"), body.get("suffix"))
    else:
        _store_call(store.rename_group, gid, body.get("name"))
    return {"ok": True}


@app.delete("/api/groups/{gid}")
def api_group_delete(gid: int, request: Request):
    require_editor(request)
    _store_call(store.delete_group, gid)
    return {"ok": True}


@app.post("/api/links")
def api_link_add(request: Request, body: dict = Body(...)):
    require_editor(request)
    lid = _store_call(store.add_link, _int_id(body.get("group")), body.get("name"), body.get("url"), body.get("note"))
    return {"id": lid}


@app.put("/api/links/{lid}")
def api_link_update(lid: int, request: Request, body: dict = Body(...)):
    require_editor(request)
    _store_call(store.update_link, lid, _int_id(body.get("group")), body.get("name"), body.get("url"), body.get("note"))
    return {"ok": True}


@app.delete("/api/links/{lid}")
def api_link_delete(lid: int, request: Request):
    require_editor(request)
    _store_call(store.delete_link, lid)
    return {"ok": True}


@app.put("/api/order")
def api_order(request: Request, body: dict = Body(...)):
    require_editor(request)
    _store_call(store.reorder, body.get("groups"))
    return {"ok": True}


@app.get("/api/export")
def api_export(request: Request):
    if not is_editor(request):
        raise HTTPException(401, "Nicht angemeldet")
    name = f"startseite-links-{time.strftime('%Y-%m-%d')}.json"
    return JSONResponse(store.export(), headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/import")
def api_import(request: Request, body: dict = Body(...)):
    require_editor(request)
    return _store_call(store.import_data, body)


# ---------------------------------------------------------------- nmap
def _resolve_or_404(rel: str) -> Path:
    p = scans.resolve(rel)
    if p is None or not p.exists():
        raise HTTPException(404, "Nicht gefunden")
    return p


@app.get("/nmap/{rel:path}", response_class=HTMLResponse)
def page_nmap(request: Request, rel: str = "", download: int = 0):
    p = _resolve_or_404(rel)
    crumbs = scans.crumbs(p)
    if p.is_dir():
        scans.prune()
        return render(request, "nmap_dir.html", {"nav": "nmap", "crumbs": crumbs, "rel": scans.rel(p),
                                                 "listing": scans.listdir(p),
                                                 "smb_host": request.url.hostname})
    if logs.is_log(p.name):
        return _log_page(request, p, crumbs, download)
    if p.suffix.lower() != ".xml":
        raise HTTPException(404, "Nicht gefunden")
    if download:
        return FileResponse(p, media_type="application/xml", filename=p.name)
    try:
        scan, error = scans.full(p), None
    except NmapError as e:
        scan, error = None, str(e)
    sib = scans.siblings(p)
    me = scans.rel(p)
    older = [s for s in sib if s["rel"] != me and not s["error"]
             and (scan is None or s["start"] <= (scan["start"] or 0))]
    return render(request, "nmap_scan.html", {
        "nav": "nmap", "crumbs": crumbs, "rel": me, "name": p.name, "dir": scans.rel(p.parent),
        "scan": scan, "error": error, "siblings": [s for s in sib if s["rel"] != me and not s["error"]],
        "prev": older[0] if older else None, "size": p.stat().st_size,
    })


def _log_page(request: Request, p: Path, crumbs, download: int):
    if download:
        return FileResponse(p, media_type="application/gzip" if logs.is_gz(p) else "text/plain; charset=utf-8",
                            filename=p.name)
    qp = request.query_params
    f = {"q": qp.get("q", "")[:300], "host": qp.get("host", "")[:255], "prog": qp.get("prog", "")[:100],
         "level": qp.get("level", ""), "order": "asc" if qp.get("order") == "asc" else "desc"}
    try:
        limit = int(qp.get("limit", 1000))
        before = max(0, int(qp.get("before", 0)))
    except ValueError:
        limit, before = 1000, 0
    if limit not in logs.LIMITS:
        limit = 1000
    try:
        res, error = logs.read(p, f["q"], f["host"], f["prog"], f["level"], before, limit), None
    except logs.LogError as e:
        res, error = None, str(e)
    if res and f["order"] == "desc":
        res["rows"].reverse()
    st = p.stat()
    return render(request, "log_view.html", {
        "nav": "nmap", "crumbs": crumbs, "rel": scans.rel(p), "name": p.name, "f": f, "limit": limit,
        "limits": logs.LIMITS, "before": before, "res": res, "error": error, "gz": logs.is_gz(p),
        "size": st.st_size, "mtime": st.st_mtime,
        "siblings": [s for s in scans.log_siblings(p) if s["rel"] != scans.rel(p)],
    })


@app.get("/nmap", include_in_schema=False)
def page_nmap_root(request: Request):
    return page_nmap(request, "")


@app.get("/nmap-suche", response_class=HTMLResponse)
def page_search(request: Request, q: str = "", scope: str = "", latest: int = 0):
    base = scans.resolve(scope)
    if base is None or not base.is_dir():
        base, scope = scans.root, ""
    res = scans.search(q, base, bool(latest)) if q.strip() else None
    return render(request, "nmap_search.html", {"nav": "search", "q": q, "scope": scans.rel(base),
                                                "latest": bool(latest), "res": res})


@app.get("/nmap-vergleich", response_class=HTMLResponse)
def page_diff(request: Request, a: str, b: str):
    pa, pb = _resolve_or_404(a), _resolve_or_404(b)
    if not (pa.is_file() and pb.is_file()):
        raise HTTPException(404, "Nicht gefunden")
    ia, ib = scans.index(pa), scans.index(pb)
    for p, i in ((pa, ia), (pb, ib)):
        if "error" in i:
            raise HTTPException(422, f"{p.name}: {i['error']}")
    if (ia["start"] or 0) > (ib["start"] or 0):          # a soll der aeltere sein
        pa, pb, ia, ib = pb, pa, ib, ia
    return render(request, "nmap_diff.html", {"nav": "nmap", "a": {"rel": scans.rel(pa), "name": pa.name, "idx": ia},
                                              "b": {"rel": scans.rel(pb), "name": pb.name, "idx": ib},
                                              "d": diff(ia, ib), "same_opts": same_options(ia["args"], ib["args"])})


# ---------------------------------------------------------------- Projekttracker
def _status_class(s: str) -> str:
    s = s.lower()
    if s in ("erledigt", "fertig", "abgeschlossen"):
        return "good"
    if s in ("abgebrochen", "storniert"):
        return "off"
    if s in ("wartet", "pausiert", "blockiert") or s.startswith("wartet"):
        return "warn"
    if s == "in arbeit":
        return "work"
    return ""


tpl.env.filters.update(statuscls=_status_class)


@app.get("/projekte", response_class=HTMLResponse)
def page_projects(request: Request):
    rows = projects.all()
    def distinct(k):
        return sorted({r[k] for r in rows if r[k]}, key=str.lower)
    statuses = list(STATUSES) + [s for s in distinct("status") if s not in STATUSES]
    return render(request, "projects.html", {"nav": "projects", "rows": rows, "statuses": statuses,
                                             "kunden": distinct("kunde"), "zugewiesen": distinct("zugewiesen"),
                                             "has_pw": bool(load_secrets().get("password"))})


def _project_call(fn, *args):
    try:
        return fn(*args)
    except ProjectError as e:
        raise HTTPException(400, str(e)) from None
    except KeyError:
        raise HTTPException(404, "Eintrag gibt es nicht mehr – Seite neu laden") from None


@app.post("/api/projects")
def api_project_add(request: Request, body: dict = Body(...)):
    require_editor(request)
    return {"id": _project_call(projects.add, body)}


@app.put("/api/projects/{pid}")
def api_project_update(pid: int, request: Request, body: dict = Body(...)):
    require_editor(request)
    _project_call(projects.update, pid, body)
    return {"ok": True}


@app.delete("/api/projects/{pid}")
def api_project_delete(pid: int, request: Request):
    require_editor(request)
    _project_call(projects.delete, pid)
    return {"ok": True}


@app.get("/projekte.csv")
def projects_csv():
    name = f"projekte-{time.strftime('%Y-%m-%d')}.csv"
    return Response(projects.csv(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------------------------------------------------------------- Uhrzeit (NTP)
@app.get("/api/time")
def api_time():
    st = clock.state
    return JSONResponse({
        "now": round(clock.now() * 1000),           # NTP-korrigierte Zeit in ms
        "ntp_ok": st["ok"], "server": st["server"], "address": st["address"], "stratum": st["stratum"],
        "last": round(st["last"] * 1000) if st["last"] else None, "error": st["error"],
        "system_offset": round(st["offset"], 4) if st["ok"] else None,
    }, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- Einstellungen
SCAN_STATE = DATA_DIR / "scan-state.json"
SCAN_REQ = DATA_DIR / "scan-requests"


def scan_state() -> dict:
    """Zustand der automatischen Scans (schreibt der Scan-Dienst) fuer die Anzeige aufbereiten."""
    try:
        st = json.loads(SCAN_STATE.read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        st = {}
    run = st.get("running")
    if run and not Path(f"/proc/{run.get('pid', 0)}").exists() and os.name != "nt":
        run = None                                      # Dienst abgestuerzt
    try:
        pending = sorted(p.name for p in SCAN_REQ.iterdir())
    except FileNotFoundError:
        pending = []
    jobs = []
    for j in settings.get()["scan_jobs"]:
        js = st.get("jobs", {}).get(j["id"], {})
        jobs.append(j | {"state": js, "running": bool(run and run.get("id") == j["id"]),
                         "pending": j["id"] in pending, "next": scanjobs.next_run(j, js),
                         "profile_label": scanjobs.PROFILES[j["profile"]][0]})
    return {"jobs": jobs, "running": run, "housekeep": st.get("housekeep", {}),
            "housekeep_pending": "housekeep" in pending, "local_networks": scanjobs.local_networks()}


def _request_scan(name: str):
    SCAN_REQ.mkdir(exist_ok=True)
    (SCAN_REQ / name).write_text(str(time.time()))


@app.get("/einstellungen", response_class=HTMLResponse)
def page_settings(request: Request):
    return render(request, "settings.html", {"nav": "settings", "ntp": clock.state, "bg_max_mb": BG_MAX // 1048576,
                                             "has_pw": bool(load_secrets().get("password")),
                                             "scan": scan_state(), "profiles": scanjobs.PROFILES,
                                             "intervals": scanjobs.INTERVALS, "fuel_types": fuel.TYPES,
                                             "fuel_max": fuel.MAX_STATIONS, "fuel_radius_max": fuel.MAX_RADIUS,
                                             "fuel_has_key": bool(load_secrets().get("fuel_key")),
                                             "fuel_demo": str(load_secrets().get("fuel_key") or "").startswith(fuel.DEMO_PREFIX)})


@app.get("/api/scanstate")
def api_scanstate(request: Request):
    if not is_editor(request):
        raise HTTPException(401, "Nicht angemeldet")
    return scan_state()


def _job_call(fn, *args):
    try:
        return fn(*args)
    except scanjobs.JobError as e:
        raise HTTPException(400, str(e)) from None


@app.post("/api/scanjobs")
def api_scanjob_add(request: Request, body: dict = Body(...)):
    require_editor(request)
    job = _job_call(scanjobs.validate_job, body)
    settings.save_job(job)
    return {"id": job["id"]}


@app.put("/api/scanjobs/{job_id}")
def api_scanjob_update(job_id: str, request: Request, body: dict = Body(...)):
    require_editor(request)
    if not any(j["id"] == job_id for j in settings.get()["scan_jobs"]):
        raise HTTPException(404, "Auftrag gibt es nicht mehr")
    settings.save_job(_job_call(scanjobs.validate_job, body, job_id))
    return {"ok": True}


@app.delete("/api/scanjobs/{job_id}")
def api_scanjob_delete(job_id: str, request: Request):
    require_editor(request)
    if not settings.delete_job(job_id):
        raise HTTPException(404, "Auftrag gibt es nicht mehr")
    (SCAN_REQ / job_id).unlink(missing_ok=True)
    return {"ok": True}


@app.post("/api/scanjobs/{job_id}/run")
def api_scanjob_run(job_id: str, request: Request):
    require_editor(request)
    if not any(j["id"] == job_id for j in settings.get()["scan_jobs"]):
        raise HTTPException(404, "Auftrag gibt es nicht mehr")
    _request_scan(job_id)
    return {"ok": True}


@app.put("/api/housekeep")
def api_housekeep(request: Request, body: dict = Body(...)):
    require_editor(request)
    n = _job_call(scanjobs.validate_housekeep, body.get("max"))
    settings.set_housekeep(n)
    if n > 0:
        _request_scan("housekeep")                     # gleich einmal aufraeumen
    return {"ok": True}


@app.put("/api/settings")
def api_settings(request: Request, body: dict = Body(...)):
    require_editor(request)
    kw = {k: body[k] for k in ("ntp_server", "bg_dim") if k in body}
    old = settings.get()["ntp_server"]
    try:
        d = settings.update(**kw)
    except SettingsError as e:
        raise HTTPException(400, str(e)) from None
    if d["ntp_server"] != old:
        clock.sync_once()                             # gleich pruefen, damit die Seite das Ergebnis zeigt
    return {"ok": True, "ntp": clock.state}


# ---------------------------------------------------------------- Kraftstoffpreise (Tankerkoenig)
@app.get("/api/fuel")
def api_fuel():
    d, key = settings.get(), load_secrets().get("fuel_key")
    if not key or not d["fuel_stations"]:
        raise HTTPException(404, "Kraftstoffpreise sind nicht eingerichtet")
    return JSONResponse(fuel_prices.get(key, d["fuel_stations"], d["fuel_types"]), headers={"Cache-Control": "no-store"})


def _fuel_call(fn, *args):
    try:
        return fn(*args)
    except fuel.FuelError as e:
        raise HTTPException(400, str(e)) from None


@app.post("/api/fuel/search")
def api_fuel_search(request: Request, body: dict = Body(...)):
    """Umkreissuche; ein neu eingegebener Key wird gespeichert, wenn die Suche damit klappt."""
    require_editor(request)
    new = str(body.get("key") or "").strip()
    key = _fuel_call(fuel.valid_key, new) if new else load_secrets().get("fuel_key")
    if not key:
        raise HTTPException(400, "Zuerst den API-Key eintragen")
    lat, lng = _fuel_call(fuel.parse_coords, body.get("loc"))
    radius = _fuel_call(fuel.parse_radius, body.get("radius"))
    found = _fuel_call(fuel.search, key, lat, lng, radius)
    if new:
        save_secrets(load_secrets() | {"fuel_key": key})
    settings.set_fuel(fuel_loc=f"{lat}, {lng}", fuel_radius=radius)
    return {"stations": found}


@app.put("/api/fuel/settings")
def api_fuel_settings(request: Request, body: dict = Body(...)):
    require_editor(request)
    types = _fuel_call(fuel.valid_types, body.get("types"))
    stations = _fuel_call(fuel.valid_stations, body.get("stations"))
    settings.set_fuel(fuel_types=types, fuel_stations=stations)
    return {"ok": True}


@app.delete("/api/fuel/settings")
def api_fuel_delete(request: Request):
    """Key und Auswahl entfernen; danach ist die Anzeige weg."""
    require_editor(request)
    d = load_secrets()
    if d.pop("fuel_key", None):
        save_secrets(d)
    settings.set_fuel(fuel_stations=[])
    return {"ok": True}


@app.put("/api/background")
async def api_background_set(request: Request):
    require_editor(request)
    if int(request.headers.get("content-length") or 0) > BG_MAX:
        raise HTTPException(413, f"Bild zu groß (max. {BG_MAX // 1048576} MB)")
    data = await request.body()
    try:
        settings.set_background(data)
    except SettingsError as e:
        raise HTTPException(400, str(e)) from None
    return {"ok": True}


@app.delete("/api/background")
def api_background_delete(request: Request):
    require_editor(request)
    settings.remove_background()
    return {"ok": True}


@app.get("/hintergrund")
def background_image():
    bg = settings.background_path()
    if bg is None:
        raise HTTPException(404, "Kein Hintergrundbild")
    # URL enthaelt ?v=<Version>, daher lange cachebar
    return FileResponse(bg[0], media_type=bg[1], headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/healthz")
def healthz():
    return {"ok": True, "version": VERSION}


# ---------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(prog="startseite")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--set-password", metavar="PW",
                    help="Bearbeiten-Passwort setzen und beenden ('-' = von stdin lesen)")
    a = ap.parse_args()
    if a.set_password is not None:
        pw = sys.stdin.readline().rstrip("\r\n") if a.set_password == "-" else a.set_password
        if len(pw) < 6:
            sys.exit("Passwort zu kurz (mindestens 6 Zeichen)")
        d = ensure_secrets()
        d["password"] = hash_pw(pw)
        save_secrets(d)
        print("Bearbeiten-Passwort gesetzt")
        return
    import uvicorn
    uvicorn.run(app, host=a.host, port=a.port, proxy_headers=True, forwarded_allow_ips="127.0.0.1",
                log_level="warning", access_log=False,
                h11_max_incomplete_event_size=64 * 1024)   # Platz fuer die Cookies der eigenen Links


if __name__ == "__main__":
    main()
