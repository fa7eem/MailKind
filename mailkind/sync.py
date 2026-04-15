"""IMAP → SQLite sync.

Provider-agnostic: detects the Sent folder via \\Sent flag, handles the
iCloud 'RFC822 returns 13-byte junk' quirk by using BODY.PEEK[].
"""

import email as emaillib
import imaplib
import json
import re
import ssl
from datetime import datetime, timezone
from email.header import decode_header
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from html import unescape

from .config import Config
from .db import (
    connect, init_db, insert_message, upsert_sender,
    get_imap_last_uid, set_imap_last_uid,
)


# ── email parsing helpers ──────────────────────────────────────

def _decode_header(s):
    if s is None:
        return ""
    if isinstance(s, bytes):
        try:
            return s.decode("utf-8", errors="replace")
        except Exception:
            return s.decode("latin-1", errors="replace")
    parts = decode_header(s)
    out = []
    for txt, enc in parts:
        if isinstance(txt, bytes):
            try:
                out.append(txt.decode(enc or "utf-8", errors="replace"))
            except Exception:
                out.append(txt.decode("utf-8", errors="replace"))
        else:
            out.append(txt)
    return "".join(out)


def _clean(s):
    """Strip NUL bytes + other control chars that Postgres/SQLite can't store cleanly."""
    if not s:
        return s
    return "".join(c for c in s if c in ("\n", "\r", "\t") or c >= " ")


def _html_to_text(html: str) -> str:
    if not html:
        return ""
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html,
               flags=re.IGNORECASE | re.DOTALL)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.IGNORECASE)
    t = re.sub(r"</p>|</div>|</li>", "\n", t, flags=re.IGNORECASE)
    t = re.sub(r"<[^>]+>", "", t)
    t = unescape(t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n\n", t)
    return t.strip()


def _extract_body(msg) -> str:
    """Return plain-text best-effort. Prefers text/plain, falls back to stripped HTML."""
    plain, html = [], []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype not in ("text/plain", "text/html"):
                continue
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            try:
                txt = payload.decode(charset, errors="replace")
            except Exception:
                txt = payload.decode("utf-8", errors="replace")
            (plain if ctype == "text/plain" else html).append(txt)
    else:
        payload = msg.get_payload(decode=True) or b""
        charset = msg.get_content_charset() or "utf-8"
        try:
            txt = payload.decode(charset, errors="replace")
        except Exception:
            txt = payload.decode("utf-8", errors="replace")
        (html if msg.get_content_type() == "text/html" else plain).append(txt)

    if plain:
        return _clean("\n".join(plain)).strip()
    if html:
        return _clean(_html_to_text("\n".join(html)))
    return ""


# ── IMAP helpers ───────────────────────────────────────────────

def _connect(c: Config) -> imaplib.IMAP4_SSL:
    ctx = ssl.create_default_context()
    M = imaplib.IMAP4_SSL(c.imap.host, c.imap.port, ssl_context=ctx)
    M.login(c.imap.user, c.imap.password)
    return M


def _detect_sent_folder(M: imaplib.IMAP4_SSL) -> "str | None":
    """Find the Sent folder by inspecting \\Sent flag in LIST output."""
    typ, folders = M.list()
    if typ != "OK":
        return None
    for raw in folders:
        line = raw.decode(errors="replace")
        # line shape:  (\HasNoChildren \Sent) "/" "Sent"
        if "\\Sent" in line:
            # last quoted token is the folder name
            m = re.findall(r'"([^"]+)"', line)
            if m:
                return m[-1]
    return None


def _fetch_body(M: imaplib.IMAP4_SSL, raw_uid: bytes) -> "bytes | None":
    typ, data = M.uid("FETCH", raw_uid, "(BODY.PEEK[])")
    if typ != "OK" or not data:
        return None
    for item in data:
        if isinstance(item, tuple) and len(item) >= 2 \
                and isinstance(item[1], (bytes, bytearray)):
            return bytes(item[1])
    return None


# ── Main sync ──────────────────────────────────────────────────

def sync(c: Config) -> dict:
    """Pull new mail into the DB. Idempotent — runs in incremental mode after first call."""
    init_db(c.storage_path)
    print(f"connecting to {c.imap.host}...")
    M = _connect(c)

    stats = {"inbox_new": 0, "sent_new": 0, "skipped": 0}

    try:
        # INBOX
        stats["inbox_new"] = _sync_folder(M, c, c.imap.folder, direction="in")
        # Sent — auto-detect
        sent = _detect_sent_folder(M)
        if sent:
            stats["sent_new"] = _sync_folder(M, c, sent, direction="out")
        else:
            print("  couldn't auto-detect Sent folder; skipping outbound sync.")
    finally:
        try:
            M.logout()
        except Exception:
            pass

    print(f"\ndone.  inbox: +{stats['inbox_new']}   sent: +{stats['sent_new']}")
    return stats


def _sync_folder(M: imaplib.IMAP4_SSL, c: Config, folder: str, direction: str) -> int:
    print(f"\nsyncing {folder!r} ({direction})...")
    typ, _ = M.select(folder, readonly=True)
    if typ != "OK":
        print(f"  cannot select {folder}")
        return 0

    with connect(c.storage_path) as con:
        cur = con.cursor()
        last_uid = get_imap_last_uid(cur, folder)

        if last_uid == 0:
            # Cold start: don't import the whole mailbox.  Set last_uid to max,
            # so future runs pick up new mail only.
            typ, data = M.uid("SEARCH", None, "ALL")
            all_uids = [int(u) for u in data[0].split()] if typ == "OK" and data and data[0] else []
            if all_uids:
                new_last = max(all_uids)
                set_imap_last_uid(cur, folder, new_last)
                print(f"  cold start: last_uid={new_last} "
                      f"(skipping {len(all_uids)} historical messages — "
                      f"future messages will be pulled)")
            else:
                print("  (folder empty)")
            return 0

        typ, data = M.uid("SEARCH", None, f"UID {last_uid + 1}:*")
        if typ != "OK":
            print(f"  search failed: {typ}")
            return 0
        uids = data[0].split() if data and data[0] else []
        print(f"  {len(uids)} new messages since UID {last_uid}")

        saved = 0
        max_uid = last_uid
        for raw_uid in uids:
            uid = int(raw_uid.decode())
            max_uid = max(max_uid, uid)
            raw = _fetch_body(M, raw_uid)
            if not raw:
                continue
            msg = emaillib.message_from_bytes(raw)
            from_name, from_email = parseaddr(msg.get("From", ""))
            from_email = from_email.lower().strip()
            to_addrs = [e.lower() for _, e in getaddresses([msg.get("To", "")]) if e]
            subject = _clean(_decode_header(msg.get("Subject", "")))
            message_id = (msg.get("Message-ID") or "").strip() or None
            date_hdr = msg.get("Date", "")
            try:
                sent_at = parsedate_to_datetime(date_hdr)
                if sent_at and sent_at.tzinfo is None:
                    sent_at = sent_at.replace(tzinfo=timezone.utc)
            except Exception:
                sent_at = datetime.now(timezone.utc)
            body = _extract_body(msg)

            insert_message(
                cur,
                direction=direction,
                from_addr=from_email,
                from_name=_clean(from_name) or None,
                to_addrs=to_addrs,
                subject=subject,
                body=body[:16000] if body else "",
                sent_at=sent_at.astimezone(timezone.utc).isoformat(),
                message_id=message_id,
                uid=uid,
                folder=folder,
                raw_headers=dict(msg.items()),
            )
            if direction == "in" and from_email:
                upsert_sender(cur, from_email, _clean(from_name) or from_email,
                              sent_at.astimezone(timezone.utc).isoformat(),
                              is_out=False)
            elif direction == "out":
                for addr in to_addrs:
                    upsert_sender(cur, addr, None,
                                  sent_at.astimezone(timezone.utc).isoformat(),
                                  is_out=True)
            saved += 1

        set_imap_last_uid(cur, folder, max_uid)
        return saved
