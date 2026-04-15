"""FastAPI app for the mailkind dashboard.

Kept intentionally lean: 3 pages (inbox, sender, stats) + a POST /sync action.
"""

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ..config import load as load_config
from ..db import connect

WEB_DIR = Path(__file__).resolve().parent

app = FastAPI(title="mailkind", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")


# ── Filters / helpers ──────────────────────────────────────────

def _parse_ts(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def relative_time(when):
    dt = when if isinstance(when, datetime) else _parse_ts(when)
    if not dt:
        return ""
    now = datetime.now(timezone.utc)
    delta = now - dt
    s = delta.total_seconds()
    if s < 60: return "just now"
    if s < 3600: return f"{int(s // 60)}m ago"
    if s < 86_400: return f"{int(s // 3600)}h ago"
    if delta.days < 7: return f"{delta.days}d ago"
    return dt.strftime("%-d %b")


def date_bucket(when) -> str:
    dt = when if isinstance(when, datetime) else _parse_ts(when)
    if not dt:
        return "Earlier"
    today = datetime.now(timezone.utc).date()
    d = dt.date()
    if d == today: return "today"
    if d == today - timedelta(days=1): return "yesterday"
    if d > today - timedelta(days=7): return "this week"
    if d > today - timedelta(days=30): return "earlier this month"
    return dt.strftime("%B %Y").lower()


templates.env.filters["relative_time"] = relative_time
templates.env.filters["date_bucket"] = date_bucket


def _category_map(config):
    return {c.key: c for c in config.categories}


# ── Routes ─────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def inbox(request: Request,
          view: str = Query("needs_reply"),
          synced: str = Query(None)):
    c = load_config()
    cat_map = _category_map(c)
    cats = c.categories
    first_key = cats[0].key if cats else "needs_reply"

    with connect(c.storage_path) as con:
        cur = con.cursor()
        # counts per category (inbound only, non-archived)
        rows = cur.execute(
            """SELECT category, COUNT(*) AS n FROM messages
               WHERE direction='in' AND archived=0
               GROUP BY category"""
        ).fetchall()
        counts = {r["category"]: r["n"] for r in rows}
        total_all = sum(counts.values())

        if view == "all":
            where = "archived=0"
            params = []
        elif view == "archived":
            where = "archived=1"
            params = []
        else:
            where = "archived=0 AND category = ?"
            params = [view]

        msgs = cur.execute(f"""
            SELECT id, message_id, from_addr, from_name, subject, body,
                   sent_at, category
            FROM messages
            WHERE direction='in' AND {where}
            ORDER BY sent_at DESC
            LIMIT 200
        """, params).fetchall()

    # group by date bucket
    grouped, last = [], None
    for m in msgs:
        mm = dict(m)
        mm["sent_at_dt"] = _parse_ts(mm["sent_at"])
        preview = (mm.get("body") or "").strip().replace("\r\n", " ").replace("\n", " ")
        mm["preview"] = preview[:160] + ("…" if len(preview) > 160 else "")
        bucket = date_bucket(mm["sent_at_dt"])
        if bucket != last:
            grouped.append({"bucket": bucket, "rows": []})
            last = bucket
        grouped[-1]["rows"].append(mm)

    return templates.TemplateResponse("inbox.html", {
        "request": request,
        "categories": cats,
        "cat_map": cat_map,
        "view": view,
        "first_key": first_key,
        "grouped": grouped,
        "total_in_view": sum(len(g["rows"]) for g in grouped),
        "counts": counts,
        "total_all": total_all,
        "synced": synced,
    })


@app.get("/sender/{email}", response_class=HTMLResponse)
def sender_view(request: Request, email: str):
    c = load_config()
    cat_map = _category_map(c)
    email = email.lower().strip()
    with connect(c.storage_path) as con:
        cur = con.cursor()
        sender = cur.execute(
            "SELECT * FROM senders WHERE email = ?", (email,)
        ).fetchone()
        msgs = cur.execute("""
            SELECT id, direction, from_addr, from_name, to_addrs,
                   subject, body, sent_at, category
            FROM messages
            WHERE from_addr = ? OR to_addrs LIKE ?
            ORDER BY sent_at ASC
        """, (email, f'%"{email}"%')).fetchall()

    return templates.TemplateResponse("sender.html", {
        "request": request,
        "email": email,
        "sender": dict(sender) if sender else None,
        "categories": c.categories,
        "cat_map": cat_map,
        "messages": [dict(m) | {"sent_at_dt": _parse_ts(m["sent_at"])} for m in msgs],
    })


@app.get("/stats", response_class=HTMLResponse)
def stats_view(request: Request):
    c = load_config()
    with connect(c.storage_path) as con:
        cur = con.cursor()
        n_in  = cur.execute("SELECT COUNT(*) n FROM messages WHERE direction='in'").fetchone()["n"]
        n_out = cur.execute("SELECT COUNT(*) n FROM messages WHERE direction='out'").fetchone()["n"]
        n_senders = cur.execute("SELECT COUNT(*) n FROM senders").fetchone()["n"]
        by_cat = cur.execute(
            """SELECT category, COUNT(*) AS n FROM messages
               WHERE direction='in'
               GROUP BY category ORDER BY n DESC"""
        ).fetchall()
    return templates.TemplateResponse("stats.html", {
        "request": request,
        "categories": c.categories,
        "n_in": n_in, "n_out": n_out, "n_senders": n_senders,
        "by_cat": [dict(r) for r in by_cat],
    })


@app.post("/sync")
def sync_now():
    try:
        subprocess.run([sys.executable, "-m", "mailkind.cli", "sync"],
                       timeout=180, check=False)
        subprocess.run([sys.executable, "-m", "mailkind.cli", "classify"],
                       timeout=180, check=False)
        return RedirectResponse(url="/?synced=1", status_code=303)
    except subprocess.TimeoutExpired:
        return RedirectResponse(url="/?synced=timeout", status_code=303)
    except Exception:
        return RedirectResponse(url="/?synced=error", status_code=303)
