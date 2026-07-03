"""FP&A analyst environment — serving layer.

UI routes  : session-cookie auth (the two product logins).
Ingest API : bearer-token auth (n8n posts here over the tailnet).
All figures come from engine.py (deterministic). Claude only narrates.
"""
import os, threading, duckdb, json, time, ipaddress, logging
from collections import deque, defaultdict
from fastapi import FastAPI, Request, Form, HTTPException, Header, Depends
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware
from fastapi.templating import Jinja2Templates

log = logging.getLogger("fpna")

from app import engine, auth, extractor

HERE = os.path.dirname(__file__)
DB = os.environ.get("FPNA_DB", os.path.join(HERE, "warehouse.duckdb"))
INGEST_TOKEN = os.environ.get("FPNA_INGEST_TOKEN", "dev-ingest-token")
SECRET = os.environ.get("FPNA_SECRET_KEY", "dev-secret-change-me")
_write_lock = threading.Lock()

_LOGIN_WINDOW_S = 60.0
_LOGIN_MAX = 5
_login_attempts: "defaultdict[str, deque]" = defaultdict(deque)
_login_lock = threading.Lock()

_TAILSCALE_CGNAT = ipaddress.ip_network("100.64.0.0/10")

def _client_ip(request: Request) -> str:
    # Behind Tailscale Funnel/Serve the real caller arrives via a forwarded header;
    # request.client.host would otherwise be the loopback proxy hop.
    for h in ("tailscale-forwarded-for", "x-forwarded-for"):
        v = request.headers.get(h, "")
        if v:
            return v.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"

def _check_login_rate(request: Request) -> None:
    ip = _client_ip(request)
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_S
    with _login_lock:
        q = _login_attempts[ip]
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= _LOGIN_MAX:
            raise HTTPException(status_code=429, detail="too many login attempts; try again shortly")
        q.append(now)

def require_tailnet(request: Request) -> bool:
    # Funnel exposes 443 to the public internet; Serve only exposes to the tailnet.
    # Tailnet callers arrive with a 100.64.0.0/10 CGNAT source in the forwarded chain.
    # Reject anything else with 404 so public scanners don't even learn these routes exist.
    try:
        addr = ipaddress.ip_address(_client_ip(request))
    except ValueError:
        addr = None
    if addr is None or addr not in _TAILSCALE_CGNAT:
        raise HTTPException(status_code=404, detail="not found")
    return True

app = FastAPI(title="FP&A Analyst Environment")
app.add_middleware(SessionMiddleware, secret_key=SECRET, https_only=True, same_site="lax")
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))

_CSP = ("default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'")

@app.middleware("http")
async def _security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Content-Security-Policy", _CSP)
    return resp

@app.exception_handler(Exception)
async def _internal_error(request: Request, exc: Exception):
    # Generic 500 body so tracebacks don't leak to the client; full detail in server logs.
    log.exception("unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse({"detail": "internal server error"}, status_code=500)


def current_user(request: Request):
    u = request.session.get("user")
    if not u:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return u


def require_ingest(authorization: str = Header(default="")):
    if authorization != f"Bearer {INGEST_TOKEN}":
        raise HTTPException(status_code=401, detail="bad ingest token")
    return True


# ---------- auth / UI ----------
@app.get("/healthz")
def healthz():
    return {"ok": True}

@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None})

@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    _check_login_rate(request)
    u = auth.authenticate(username, password)
    if not u:
        return templates.TemplateResponse("login.html", {"request": request, "error": "Invalid credentials"}, status_code=401)
    request.session["user"] = u
    return RedirectResponse("/", status_code=303)

@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)

@app.get("/", response_class=HTMLResponse)
def home(request: Request, user=Depends(current_user)):
    return templates.TemplateResponse("index.html", {"request": request, "user": user})

@app.get("/api/{layer}")
def api_layer(layer: str, user=Depends(current_user)):
    fn = engine.LAYERS.get(layer)
    if not fn:
        raise HTTPException(404, "no such layer")
    return JSONResponse(fn())


# ---------- ingest (n8n -> pod, over tailnet) ----------
def _rw():
    return duckdb.connect(DB, read_only=False)

@app.post("/ingest/signal")
def ingest_signal(payload: dict, _tn=Depends(require_tailnet), ok=Depends(require_ingest)):
    # n8n forwards the raw email; the pod extracts (single key, one place to audit).
    e = payload.get("extracted")
    if e is None:
        e = extractor.extract_signal(payload.get("subject", ""), payload.get("body", ""))
    with _write_lock, _rw() as c:
        c.execute("INSERT INTO signals VALUES (?,?,?,?,?,?)",
                  [payload.get("msg_id"), payload.get("ts"), payload.get("from"),
                   payload.get("subject"), payload.get("body"), json.dumps(e)])
    return {"stored": payload.get("msg_id")}

@app.post("/ingest/assumptions")
def ingest_assumptions(payload: dict, _tn=Depends(require_tailnet), ok=Depends(require_ingest)):
    with _write_lock, _rw() as c:
        c.execute("DELETE FROM assumptions WHERE id=?", [payload.get("record_id")])
        c.execute("INSERT INTO assumptions VALUES (?,?,?,?,?,?,?)",
                  [payload.get("record_id"), payload.get("driver"), payload.get("scope"),
                   payload.get("assumption"), payload.get("confidence"),
                   payload.get("source", "airtable"), payload.get("fav_unfav")])
    return {"upserted": payload.get("record_id")}

@app.post("/ingest/financials")
def ingest_financials(payload: dict, _tn=Depends(require_tailnet), ok=Depends(require_ingest)):
    rows = payload.get("rows", [])
    with _write_lock, _rw() as c:
        for r in rows:
            c.execute("INSERT INTO gl VALUES (?,?,?,?,?,?)",
                      [r["period"], r["plant"], r["line"], r["account"], r["amount"], r.get("scenario", "Actual")])
    return {"inserted": len(rows)}

@app.post("/recompute")
def recompute(_tn=Depends(require_tailnet), ok=Depends(require_ingest)):
    # Hook for the nightly narration refresh (analyst.py). Engine views are always live.
    return {"status": "recomputed", "layers": list(engine.LAYERS)}
