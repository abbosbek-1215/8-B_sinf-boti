import asyncio
import hmac
import html
import json
import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    BotCommandScopeDefault,
    BufferedInputFile,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from flask import Flask, jsonify, request

BOT_TOKEN = os.getenv("BOT_TOKEN", "9103961374:AAGiyab0KMpd6vYD3o7jx3wN0A9q2oQu2bU")
WEBHOOK_HOST = os.getenv("WEBHOOK_HOST", "https://abbosbek1215.pythonanywhere.com").rstrip("/")
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", f"/webhook/{BOT_TOKEN}")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
CRON_SECRET = os.getenv("CRON_SECRET", "")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
STORAGE_ID = "8b_class"

TASHKENT_TZ = ZoneInfo("Asia/Tashkent")
FORWARD_TO_ADMINS = os.getenv("FORWARD_TO_ADMINS", "1").strip().lower() in {"1", "true", "yes", "on"}

REQUIRED_CHANNEL_USERNAME = os.getenv("REQUIRED_CHANNEL_USERNAME", "neyrodunyo_news").lstrip("@").strip()
REQUIRED_CHANNEL_ID_RAW = os.getenv("REQUIRED_CHANNEL_ID", "").strip()
REQUIRED_CHANNEL_ID = int(REQUIRED_CHANNEL_ID_RAW) if REQUIRED_CHANNEL_ID_RAW.lstrip("-").isdigit() else None
REQUIRED_CHANNEL_URL = os.getenv("REQUIRED_CHANNEL_URL", f"https://t.me/{REQUIRED_CHANNEL_USERNAME}").strip()
CHANNEL_MEMBER_STATUSES = {"creator", "administrator", "member"}

OWNER_IDS = {8789872571}
ADMIN_IDS = set(OWNER_IDS)
CLASS_PASSWORD = "2027"
BASE_DIR = "/home/abbosbek1215/mysite"
DATA_FILE = os.path.join(BASE_DIR, "class_data.json")
INSTA_LOGO_PATH = os.path.join(BASE_DIR, "insta_logo.png")

REMINDER_HOUR = 19
REMINDER_MINUTE = 0
BIRTHDAY_HOUR = 7
BIRTHDAY_MINUTE = 0
POLL_TTL_SECONDS = 24 * 60 * 60
GROUP_SIZE = 4
MAX_NAME_CHANGES = 3
MAX_INSTA_CHANGES = 5

BOT_COMMANDS = [
    BotCommand(command="start", description="Botni ishga tushirish va menyu"),
    BotCommand(command="ism", description="Ism-familiyani o‘zgartirish"),
    BotCommand(command="admin", description="Admin / Ega boshqaruv paneli"),
]

WEEKDAYS_UZ = [
    "Dushanba",
    "Seshanba",
    "Chorshanba",
    "Payshanba",
    "Juma",
    "Shanba",
    "Yakshanba",
]

MONTHS_UZ = {
    "01": "yanvar",
    "02": "fevral",
    "03": "mart",
    "04": "aprel",
    "05": "may",
    "06": "iyun",
    "07": "iyul",
    "08": "avgust",
    "09": "sentabr",
    "10": "oktabr",
    "11": "noyabr",
    "12": "dekabr",
}

MONTH_NAMES_TO_MM = {
    "yanvar": "01",
    "fevral": "02",
    "mart": "03",
    "aprel": "04",
    "may": "05",
    "iyun": "06",
    "iyul": "07",
    "avgust": "08",
    "sentabr": "09",
    "sentyabr": "09",
    "oktabr": "10",
    "noyabr": "11",
    "noyobr": "11",
    "dekabr": "12",
}


def now_tashkent() -> datetime:
    return datetime.now(TASHKENT_TZ)


def today_tashkent() -> date:
    return now_tashkent().date()


def _parse_last_seen(raw_val) -> datetime | None:
    if not raw_val:
        return None
    if isinstance(raw_val, datetime):
        dt = raw_val
    else:
        s = str(raw_val).strip()
        if not s or s.lower() in {"none", "null", "noma’lum", "noma'lum"}:
            return None
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            dt = None
            for fmt in (
                "%Y-%m-%d %H:%M:%S.%f",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%d.%m.%Y %H:%M:%S",
                "%d.%m.%Y %H:%M",
            ):
                try:
                    dt = datetime.strptime(s, fmt)
                    break
                except ValueError:
                    continue
            if dt is None:
                return None

    if dt.tzinfo is None:
        return dt.replace(tzinfo=TASHKENT_TZ)
    return dt.astimezone(TASHKENT_TZ)


async def setup_bot_commands(bot: Bot) -> None:
    await bot.set_my_commands(BOT_COMMANDS, scope=BotCommandScopeDefault())


def parse_birthday_date(raw_date: str) -> str | None:
    s = (raw_date or "").strip().lower()
    if not s:
        return None

    m_num = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})", s)
    if m_num:
        day, month = int(m_num.group(1)), int(m_num.group(2))
        try:
            return date(2024, month, day).strftime("%d.%m")
        except ValueError:
            return None

    m_uz = re.fullmatch(r"(\d{1,2})[\s-]+([a-zA-Z’'`oʻgʻ]+)", s)
    if m_uz:
        day = int(m_uz.group(1))
        month_key = m_uz.group(2).replace("’", "'").replace("ʻ", "'").replace("`", "'")
        month_s = MONTH_NAMES_TO_MM.get(month_key)
        if month_s:
            try:
                return date(2024, int(month_s), day).strftime("%d.%m")
            except ValueError:
                return None
    return None


def format_birthday_uz(date_str: str) -> str:
    normalized = parse_birthday_date(date_str or "")
    if not normalized:
        return (date_str or "").strip()
    day_s, month_s = normalized.split(".", 1)
    month_name = MONTHS_UZ.get(month_s)
    if not month_name:
        return normalized
    return f"{int(day_s)}-{month_name}"


DEFAULT_DATA = {
    "users": {},
    "lesson_times": [
        "08:15 - 09:00",
        "09:05 - 09:50",
        "09:55 - 10:40",
        "10:55 - 11:40",
        "11:45 - 12:30",
        "12:35 - 13:20",
    ],
    "schedule": {
        "Dushanba": [
            "Kelajak soati",
            "Fizika",
            "Ingliz tili",
            "Ona tili",
            "Rus til (n)",
            "Algebra",
        ],
        "Seshanba": [
            "Tarbiya fani",
            "Ona tili",
            "Ingliz tili",
            "Jahon tarix",
            "Geometriya",
            "Informatika",
        ],
        "Chorshanba": [
            "Jismoniy madaniyat",
            "Davlat va huquq",
            "Ingliz tili",
            "Texnologiya",
            "Algebra",
        ],
        "Payshanba": [
            "Fizika",
            "Adabiyot",
            "Kimyo",
            "Biologiya",
            "Jismoniy madaniyat",
        ],
        "Juma": [
            "Biologiya",
            "Rus til (n)",
            "Ona tili",
            "Geografiya",
            "O'zbekiston tarixi",
            "Geometriya",
        ],
        "Shanba": [
            "Algebra",
            "Adabiyot",
            "Chizmachilik",
            "Kimyo",
            "Iqtisodiyot",
            "O'zbekiston tarixi",
        ],
    },
    "duties": [],
    "duty_reminders_sent": {},
    "duty_confirmations": {},
    "students": [
        "Ali", "Vali", "Madina", "Jasur",
        "Dilnoza", "Sardor", "Aziza", "Bekzod",
    ],
    "birthdays": {},
    "birthday_greetings_sent": {},
    "instagrams": {},
    "polls": [],
    "admins": [],
}

NUM_EMOJIS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣"]
FILE_LOCK = threading.Lock()


def now_str() -> str:
    return now_tashkent().strftime("%Y-%m-%d %H:%M:%S")


def is_owner(uid: int) -> bool:
    return uid in OWNER_IDS


def get_admin_ids(db: dict | None = None) -> set[int]:
    data = db if isinstance(db, dict) else load_data()
    ids = set(OWNER_IDS)
    raw_admins = data.get("admins", [])
    if isinstance(raw_admins, list):
        for item in raw_admins:
            try:
                ids.add(int(item))
            except (TypeError, ValueError):
                pass
    return ids


def is_admin_only(uid: int, db: dict | None = None) -> bool:
    if is_owner(uid):
        return False
    return uid in get_admin_ids(db)


def is_staff(uid: int, db: dict | None = None) -> bool:
    return is_owner(uid) or (uid in get_admin_ids(db))


def _channel_subscribe_markup() -> InlineKeyboardMarkup:
    rows = []
    if REQUIRED_CHANNEL_URL:
        rows.append([InlineKeyboardButton(text="📢 Kanalga o‘tish", url=REQUIRED_CHANNEL_URL)])
    rows.append([InlineKeyboardButton(text="✅ Obuna bo‘ldim (Tekshirish)", callback_data="check_sub")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def is_user_subscribed(bot: Bot, user_id: int) -> bool:
    targets = []
    if REQUIRED_CHANNEL_USERNAME:
        targets.append(f"@{REQUIRED_CHANNEL_USERNAME}")
    if REQUIRED_CHANNEL_ID is not None:
        targets.append(REQUIRED_CHANNEL_ID)
    if not targets:
        return True

    for chat_ref in targets:
        try:
            member = await bot.get_chat_member(chat_id=chat_ref, user_id=user_id)
            if member.status in CHANNEL_MEMBER_STATUSES:
                return True
        except Exception:
            continue
    return False


def _normalize_data(data: dict) -> dict:
    if not isinstance(data, dict):
        data = json.loads(json.dumps(DEFAULT_DATA))
    data.setdefault("users", {})
    data.setdefault("lesson_times", DEFAULT_DATA["lesson_times"])
    data.setdefault("schedule", {day: list(lessons) for day, lessons in DEFAULT_DATA["schedule"].items()})
    for day, lessons in DEFAULT_DATA["schedule"].items():
        data["schedule"].setdefault(day, list(lessons))
    data.setdefault("duties", [])
    data.setdefault("duty_reminders_sent", {})
    data.setdefault("duty_confirmations", {})
    data.setdefault("students", [])
    data.setdefault("birthdays", {})
    data.setdefault("birthday_greetings_sent", {})
    data.setdefault("instagrams", {})
    data.setdefault("polls", [])
    data.setdefault("admins", [])
    return data


def _read_payload_from_db() -> dict | None:
    if not DATABASE_URL:
        return None
    with psycopg.connect(DATABASE_URL, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT payload FROM bot_storage WHERE id = %s",
                (STORAGE_ID,),
            )
            row = cur.fetchone()
            if not row:
                return None
            payload = row[0]
            if isinstance(payload, str):
                return json.loads(payload)
            return payload


def _write_payload_to_db(data: dict) -> None:
    if not DATABASE_URL:
        return
    with psycopg.connect(DATABASE_URL, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO bot_storage (id, payload, updated_at)
                VALUES (%s, %s, NOW())
                ON CONFLICT (id) DO UPDATE
                SET payload = EXCLUDED.payload,
                    updated_at = NOW()
                """,
                (STORAGE_ID, Jsonb(data)),
            )
        conn.commit()


def load_data() -> dict:
    with FILE_LOCK:
        if DATABASE_URL:
            data = _read_payload_from_db()
            if data is None:
                if os.path.exists(DATA_FILE):
                    with open(DATA_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                else:
                    data = json.loads(json.dumps(DEFAULT_DATA))
                data = _normalize_data(data)
                _write_payload_to_db(data)
            else:
                data = _normalize_data(data)

            if _cleanup_expired_polls(data):
                _write_payload_to_db(data)
            return data

        os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
        if not os.path.exists(DATA_FILE):
            _write_json_unlocked(json.loads(json.dumps(DEFAULT_DATA)))
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        data = _normalize_data(data)
        if _cleanup_expired_polls(data):
            _write_json_unlocked(data)
        return data


def _write_json_unlocked(data: dict) -> None:
    tmp_path = f"{DATA_FILE}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, DATA_FILE)


def save_data(data: dict) -> None:
    with FILE_LOCK:
        normalized = _normalize_data(data)
        if DATABASE_URL:
            _write_payload_to_db(normalized)
            return
        os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
        _write_json_unlocked(normalized)


def _cleanup_expired_polls(data: dict) -> bool:
    polls = data.get("polls", [])
    if not isinstance(polls, list) or not polls:
        return False
    now_ts = time.time()
    kept = []
    changed = False
    for poll in polls:
        if not isinstance(poll, dict):
            changed = True
            continue
        created_ts = poll.get("created_ts")
        if created_ts is None and poll.get("created_at"):
            parsed_created = _parse_last_seen(poll.get("created_at"))
            created_ts = parsed_created.timestamp() if parsed_created else now_ts
        if now_ts - float(created_ts or now_ts) >= POLL_TTL_SECONDS:
            changed = True
            continue
        kept.append(poll)
    if changed:
        data["polls"] = kept
    return changed


def is_user_blocked(uid: int, db: dict) -> bool:
    if is_staff(uid, db):
        return False
    record = db.get("users", {}).get(str(uid), {})
    return isinstance(record, dict) and bool(record.get("blocked"))


def is_user_unlocked(uid: int, db: dict) -> bool:
    if is_staff(uid, db):
        return True
    record = db.get("users", {}).get(str(uid), {})
    if not isinstance(record, dict) or bool(record.get("blocked")):
        return False
    return bool(record.get("unlocked"))


def _user_name_limit_info(record: dict) -> tuple[int, int, int]:
    used = int(record.get("name_changes_used", 0)) if isinstance(record, dict) else 0
    extra = int(record.get("name_extra_limit", 0)) if isinstance(record, dict) else 0
    max_allowed = max(0, MAX_NAME_CHANGES + extra)
    remaining = max(0, max_allowed - used)
    return used, max_allowed, remaining


def _user_insta_limit_info(entry: dict) -> tuple[int, int, int]:
    used = int(entry.get("changes_used", 0)) if isinstance(entry, dict) else 0
    extra = int(entry.get("extra_limit", 0)) if isinstance(entry, dict) else 0
    max_allowed = max(0, MAX_INSTA_CHANGES + extra)
    remaining = max(0, max_allowed - used)
    return used, max_allowed, remaining


def _normalize_gender(raw: str | None) -> str:
    val = (raw or "").strip().lower()
    if val in {"qiz", "qiz bola", "girl", "female", "q"}:
        return "qiz"
    return "o'g'il"


def _parse_optional_uid(raw: str | None) -> int | None:
    s = (raw or "").strip()
    if s.isdigit():
        return int(s)
    return None


def duty_confirm_markup(date_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Ko‘rdim / Tayyorman", callback_data=f"duty_ok:{date_key}")]
        ]
    )


def apply_duty_update(
    existing_groups: list[list[str]],
    raw_text: str,
    group_size: int = GROUP_SIZE,
) -> tuple[list[list[str]], str]:
    text = (raw_text or "").strip()
    groups: list[list[str]] = [list(g) for g in (existing_groups or [])]
    if not text:
        return groups, "Hech qanday o‘zgarish kiritilmadi."

    lower_full = text.lower().strip()
    if lower_full in {"tozalash", "hammasini ochirish", "hammasini o‘chirish", "hammasini o'chirish", "clear"}:
        return [], "🗑 Barcha navbatchilar ro‘yxati tozalandi."

    if lower_full.startswith(("ochirish ", "o‘chirish ", "o'chirish ")):
        target = lower_full.split(" ", 1)[1].replace("-guruh", "").replace("guruh", "").strip()
        if target.isdigit():
            g_num = int(target)
            if 1 <= g_num <= len(groups):
                groups.pop(g_num - 1)
                return groups, f"🗑 <b>{g_num}-Guruh</b> ro‘yxatdan o‘chirildi."
            return groups, f"❌ {g_num}-Guruh topilmadi."

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    has_group_headers = any(":" in ln and ("guruh" in ln.lower() or "group" in ln.lower()) for ln in lines)

    if has_group_headers:
        parsed_numbered: list[tuple[int | None, list[str]]] = []
        current_num: int | None = None
        current_members: list[str] = []

        for ln in lines:
            if ":" in ln and ("guruh" in ln.lower() or "group" in ln.lower()):
                if current_num is not None or current_members:
                    parsed_numbered.append((current_num, current_members))
                    current_members = []
                prefix, after_colon = ln.split(":", 1)
                digits = "".join(ch for ch in prefix if ch.isdigit())
                current_num = int(digits) if digits else None
                for item in after_colon.split(","):
                    name = item.strip()
                    if name:
                        current_members.append(name)
            else:
                for item in ln.split(","):
                    name = item.strip()
                    if name:
                        current_members.append(name)
        if current_num is not None or current_members:
            parsed_numbered.append((current_num, current_members))

        updated_nums = []
        for g_num, members in parsed_numbered:
            if g_num is not None and g_num >= 1:
                while len(groups) < g_num:
                    groups.append([])
                groups[g_num - 1] = members
                updated_nums.append(f"{g_num}-Guruh")
            elif members:
                for i in range(0, len(members), group_size):
                    groups.append(members[i : i + group_size])
                updated_nums.append("Yangi guruh")

        summary = ", ".join(updated_nums) if updated_nums else "Guruhlar"
        return groups, f"✅ <b>{summary}</b> yangilandi (avvalgi guruhlar saqlab qolindi):"

    flat_names = [item.strip() for item in text.replace("\n", ",").split(",") if item.strip()]
    if not flat_names:
        return groups, "Hech qanday ism topilmadi."

    existing_lower = {m.strip().lower() for g in groups for m in g if m.strip()}
    new_names = []
    for n in flat_names:
        if n.lower() not in existing_lower:
            existing_lower.add(n.lower())
            new_names.append(n)

    if not new_names:
        return groups, "ℹ️ Kiritilgan ismlar allaqachon ro‘yxatda bor."

    idx = 0
    if groups and len(groups[-1]) < group_size:
        needed = group_size - len(groups[-1])
        groups[-1].extend(new_names[:needed])
        idx = needed

    while idx < len(new_names):
        groups.append(new_names[idx : idx + group_size])
        idx += group_size

    return groups, f"✅ <b>{len(new_names)}</b> ta yangi navbatchi ro‘yxat davomiga qo‘shildi:"


def normalize_duties_data(raw_duties) -> list[list[str]]:
    if not raw_duties:
        return []
    if isinstance(raw_duties, list) and raw_duties and isinstance(raw_duties[0], list):
        return [list(g) for g in raw_duties if g]
    if isinstance(raw_duties, list) and all(isinstance(x, str) for x in raw_duties):
        groups = []
        for i in range(0, len(raw_duties), GROUP_SIZE):
            chunk = [x.strip() for x in raw_duties[i : i + GROUP_SIZE] if x.strip()]
            if chunk:
                groups.append(chunk)
        return groups
    return []


def format_duties_message(groups: list[list[str]]) -> str:
    if not groups:
        return "<b>🧹 Navbatchilik</b>\n\nHozircha navbatchilar ro‘yxati kiritilmagan."

    group_emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣"]
    blocks = ["🧹 <b>Navbatchilar ro‘yxati:</b>"]

    for g_idx, members in enumerate(groups, start=1):
        g_badge = group_emojis[g_idx - 1] if g_idx - 1 < len(group_emojis) else "🔹"
        if not members:
            blocks.append(f"{g_badge} <b>{g_idx}-Guruh:</b>\n   <i>(Hozircha bo‘sh)</i>")
            continue
        member_lines = [f"   {m_idx}. {html.escape(name.strip())}" for m_idx, name in enumerate(members, start=1)]
        blocks.append(f"{g_badge} <b>{g_idx}-Guruh:</b>\n" + "\n".join(member_lines))

    return "\n\n".join(blocks)


def get_tomorrow_duty_group(groups: list[list[str]], target_date: date | None = None) -> tuple[int, list[str], str] | None:
    if not groups:
        return None
    today = target_date or today_tashkent()
    tomorrow = today + timedelta(days=1)
    tomorrow_weekday = tomorrow.weekday()

    effective_day_idx = 0 if tomorrow_weekday == 6 else tomorrow_weekday
    group_idx = effective_day_idx % len(groups)
    effective_date = tomorrow + timedelta(days=1) if tomorrow_weekday == 6 else tomorrow
    effective_day_name = WEEKDAYS_UZ[effective_date.weekday()]
    return group_idx + 1, groups[group_idx], effective_day_name


def format_tomorrow_duty_message(groups: list[list[str]], db: dict | None = None) -> str:
    reminder_info = get_tomorrow_duty_group(groups)
    if not reminder_info:
        return "<b>🧹 Ertangi navbatchilik</b>\n\nHozircha navbatchilar ro‘yxati kiritilmagan."

    group_num, members, effective_day_name = reminder_info
    if not members:
        return f"<b>🧹 Ertangi navbatchilik ({html.escape(effective_day_name)})</b>\n\n<b>{group_num}-Guruh</b> hozircha bo‘sh."

    lines = [
        f"🧹 <b>Ertangi navbatchilar ({html.escape(effective_day_name)})</b>",
        f"<b>{group_num}-Guruh:</b>",
    ]
    for idx, name in enumerate(members, start=1):
        lines.append(f"   {idx}. {html.escape(name.strip())}")

    if isinstance(db, dict):
        tomorrow_key = (today_tashkent() + timedelta(days=1)).strftime("%Y-%m-%d")
        conf = db.get("duty_confirmations", {}).get(tomorrow_key, {})
        if isinstance(conf, dict) and conf:
            names = [html.escape(v.get("name") or k) for k, v in conf.items() if isinstance(v, dict)]
            lines.append("\n✅ Tasdiqlaganlar: " + ", ".join(names))
    return "\n".join(lines)


def format_day_schedule_text(day: str, data: dict, prefix_label: str | None = None) -> str:
    times = data.get("lesson_times", DEFAULT_DATA["lesson_times"])
    schedule = data.get("schedule", {})
    lessons = schedule.get(day, [])
    title_day = f"{prefix_label} ({day})" if prefix_label else day

    if not lessons:
        return f'📅 <b>8-"B" • {title_day}</b>\n\n▫️ Darslar kiritilmagan.'
    if len(lessons) == 1 and lessons[0].lower() == "bayram kuni":
        return f'📅 <b>8-"B" • {title_day}</b>\n\n🎉 <b>Bayram kuni</b>'

    header = f'📅 <b>8-"B" • {title_day}</b>  <i>({len(lessons)} soat)</i>\n━━━━━━━━━━━━━━━━━━━━'
    blocks = [header]
    for idx, lesson in enumerate(lessons):
        num_badge = NUM_EMOJIS[idx] if idx < len(NUM_EMOJIS) else f"<b>{idx + 1}.</b>"
        time_range = times[idx] if idx < len(times) else "Vaqt yo‘q"
        blocks.append(f"{num_badge} <b>{html.escape(lesson)}</b>\n     🕒 <code>{time_range}</code>")
    return "\n\n".join(blocks)


def _normalize_insta_handle(raw: str) -> str | None:
    val = (raw or "").strip()
    if not val:
        return None
    val = re.sub(r"^https?://(www\.)?instagram\.com/", "", val, flags=re.IGNORECASE)
    val = val.split("?", 1)[0].split("#", 1)[0].strip("/")
    if val.startswith("@"):
        val = val[1:]
    val = val.strip()
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", val):
        return None
    return val.lower()


def _insta_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ Qo‘shish / Yangilash", callback_data="insta_add"),
                InlineKeyboardButton(text="🗑 O‘chirish", callback_data="insta_remove"),
            ]
        ]
    )


def _format_instagrams_text(data: dict) -> str:
    instas = data.get("instagrams", {})
    if not instas:
        return (
            '📸 <b>8-"B" sinfdoshlar Instagramlari</b>\n\n'
            "Hozircha hech kim sahifasini qo‘shmagan.\n"
            "<i>Faqat ochiq @username kiritiladi (parol so‘ralmaydi).</i>"
        )
    lines = ['📸 <b>8-"B" sinfdoshlar Instagramlari:</b>\n']
    items = []
    for uid_str, entry in instas.items():
        if isinstance(entry, dict):
            name = entry.get("name") or f"ID:{uid_str}"
            handle = entry.get("username") or ""
        else:
            name = f"ID:{uid_str}"
            handle = str(entry)
        if handle:
            items.append((name.lower(), name, handle))
    items.sort(key=lambda x: x[0])
    for idx, (_, name, handle) in enumerate(items, start=1):
        url = f"https://www.instagram.com/{handle}/"
        lines.append(f'{idx}. <b>{html.escape(name)}</b> — <a href="{url}">@{html.escape(handle)}</a>')
    return "\n".join(lines)


def _poll_markup(poll: dict, closed: bool = False) -> InlineKeyboardMarkup:
    rows = []
    votes = poll.get("votes", {})
    options = poll.get("options", [])
    counts = {i: 0 for i in range(len(options))}
    for opt_idx in votes.values():
        if isinstance(opt_idx, int) and opt_idx in counts:
            counts[opt_idx] += 1
    total = sum(counts.values())
    is_closed = closed or bool(poll.get("closed"))
    for idx, opt in enumerate(options):
        pct = round((counts[idx] / total) * 100) if total else 0
        cb_data = "poll_closed" if is_closed else f"poll_vote:{poll['id']}:{idx}"
        rows.append([
            InlineKeyboardButton(
                text=f"{opt} — {counts[idx]} ({pct}%)",
                callback_data=cb_data,
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _format_poll_results(poll: dict) -> str:
    options = poll.get("options", [])
    votes = poll.get("votes", {})
    counts = {i: 0 for i in range(len(options))}
    for opt_idx in votes.values():
        if isinstance(opt_idx, int) and opt_idx in counts:
            counts[opt_idx] += 1
    total = sum(counts.values())
    max_votes = max(counts.values()) if counts else 0

    lines = [
        "🏁 <b>So‘rovnoma yakunlandi!</b>",
        f"📊 <b>{html.escape(poll.get('question', ''))}</b>",
        f"Jami ovozlar: <b>{total}</b>\n",
    ]
    for idx, opt in enumerate(options):
        cnt = counts[idx]
        pct = round((cnt / total) * 100) if total else 0
        crown = " 🏆" if total > 0 and cnt == max_votes else ""
        lines.append(f"• {html.escape(opt)} — <b>{cnt}</b> ({pct}%){crown}")
    return "\n".join(lines)


class BotStates(StatesGroup):
    waiting_password = State()
    waiting_name = State()
    waiting_name_edit = State()
    waiting_anon_message = State()
    waiting_schedule_edit = State()
    waiting_schedule_quick = State()
    waiting_lesson_times = State()
    waiting_broadcast = State()
    waiting_duties_edit = State()
    waiting_reply_text = State()
    waiting_birthday_edit = State()
    waiting_birthday_manage = State()
    waiting_direct_id = State()
    waiting_direct_text = State()
    waiting_insta_add = State()
    waiting_poll_create = State()
    waiting_poll_manage = State()
    waiting_poll_close = State()
    waiting_limit_user = State()
    waiting_limit_delta = State()
    waiting_access_user = State()
    waiting_admin_add = State()
    waiting_admin_remove = State()


class AccessAndActivityMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data_ctx):
        user = getattr(event, "from_user", None)
        if not user or user.is_bot:
            return await handler(event, data_ctx)

        db = load_data()
        uid = str(user.id)
        record = db["users"].get(uid, {})
        if isinstance(record, str):
            record = {"name": record, "messages_count": 0}
        fallback_name = user.full_name or user.username or f"ID:{uid}"
        if not record.get("name_registered"):
            record["name"] = record.get("name") or fallback_name
        record["last_seen"] = now_str()
        record["messages_count"] = int(record.get("messages_count", 0)) + 1
        if is_staff(user.id, db):
            record["unlocked"] = True
            record["blocked"] = False
        db["users"][uid] = record
        save_data(db)

        if is_user_blocked(user.id, db):
            if isinstance(event, Message):
                await event.answer(
                    "🚫 Sizning botdan foydalanish huquqingiz vaqtincha cheklangan.",
                    reply_markup=ReplyKeyboardRemove(),
                )
            elif isinstance(event, CallbackQuery):
                await event.answer("Siz bloklangansiz.", show_alert=True)
            return

        is_cb_check = isinstance(event, CallbackQuery) and event.data == "check_sub"
        if not is_staff(user.id, db) and not is_cb_check:
            bot_instance: Bot | None = data_ctx.get("bot") or getattr(event, "bot", None)
            own_session = False
            if bot_instance is None:
                bot_instance = Bot(token=BOT_TOKEN)
                own_session = True
            try:
                subscribed = await is_user_subscribed(bot_instance, user.id)
            finally:
                if own_session:
                    await bot_instance.session.close()

            if not subscribed:
                text = (
                    "📢 Botdan foydalanish uchun avval "
                    f'<a href="{html.escape(REQUIRED_CHANNEL_URL)}">@{html.escape(REQUIRED_CHANNEL_USERNAME)}</a> '
                    "kanaliga obuna bo‘ling,\nkeyin <b>«Obuna bo‘ldim (Tekshirish)»</b> tugmasini bosing."
                )
                if isinstance(event, Message):
                    await event.answer(
                        text,
                        reply_markup=_channel_subscribe_markup(),
                        parse_mode="HTML",
                        disable_web_page_preview=True,
                    )
                elif isinstance(event, CallbackQuery):
                    await event.answer("Avval kanalga obuna bo‘ling!", show_alert=True)
                return

        state: FSMContext | None = data_ctx.get("state")
        current_state = await state.get_state() if state else None

        is_start_cmd = isinstance(event, Message) and (event.text or "").strip().startswith("/start")
        if not is_user_unlocked(user.id, db) and not is_start_cmd and current_state != BotStates.waiting_password.state:
            if state:
                await state.set_state(BotStates.waiting_password)
            if isinstance(event, Message):
                await event.answer(
                    '🔒 Bot faqat 8-"B" sinf o‘quvchilari uchun.\n'
                    "Kirish uchun <b>parolni</b> yuboring:",
                    reply_markup=ReplyKeyboardRemove(),
                    parse_mode="HTML",
                )
            elif isinstance(event, CallbackQuery):
                await event.answer("Avval parolni kiriting!", show_alert=True)
            return

        return await handler(event, data_ctx)


def get_user_role(uid: int, db: dict | None = None) -> str:
    if is_owner(uid):
        return "owner"
    if is_admin_only(uid, db):
        return "admin"
    return "user"


def main_menu(role: str = "user") -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="📅 Dars jadvali"), KeyboardButton(text="🧹 Navbatchilik")],
        [KeyboardButton(text="🎂 Tug‘ilgan kunlar"), KeyboardButton(text="📸 Instalar")],
        [KeyboardButton(text="📊 So‘rovnomalar"), KeyboardButton(text="✉️ Adminga murojaat")],
        [KeyboardButton(text="❓ Yordam va qoidalar")],
    ]
    if role == "owner":
        rows.append([KeyboardButton(text="👑 Boshqaruv")])
    elif role == "admin":
        rows.append([KeyboardButton(text="🛡 Admin panel")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def schedule_days_menu() -> InlineKeyboardMarkup:
    days = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba"]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📌 Bugungi dars", callback_data="sched_quick:today"),
                InlineKeyboardButton(text="⏭ Ertangi dars", callback_data="sched_quick:tomorrow"),
            ],
            [
                InlineKeyboardButton(text=f"📘 {days[0]}", callback_data=f"sched_day:{days[0]}"),
                InlineKeyboardButton(text=f"📗 {days[1]}", callback_data=f"sched_day:{days[1]}"),
                InlineKeyboardButton(text=f"📙 {days[2]}", callback_data=f"sched_day:{days[2]}"),
            ],
            [
                InlineKeyboardButton(text=f"📕 {days[3]}", callback_data=f"sched_day:{days[3]}"),
                InlineKeyboardButton(text=f"📓 {days[4]}", callback_data=f"sched_day:{days[4]}"),
                InlineKeyboardButton(text=f"📒 {days[5]}", callback_data=f"sched_day:{days[5]}"),
            ],
        ]
    )


def owner_panel_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Statistika va faollik", callback_data="adm_stats"),
                InlineKeyboardButton(text="🛠 Jadvalni kiritish", callback_data="adm_schedule"),
            ],
            [
                InlineKeyboardButton(text="⚡ Tezkor jadval", callback_data="adm_schedule_quick"),
                InlineKeyboardButton(text="⏱ Dars vaqtlari", callback_data="adm_lesson_times"),
            ],
            [
                InlineKeyboardButton(text="🧹 Navbatchilarni tahrirlash", callback_data="adm_duties"),
                InlineKeyboardButton(text="🎂 Tug‘ilgan kunlarni qo‘shish", callback_data="adm_birthday"),
            ],
            [
                InlineKeyboardButton(text="✏️ Tug‘ilgan kunlarni tahrirlash", callback_data="adm_birthday_edit"),
                InlineKeyboardButton(text="📢 E'lon (matn/rasm/PDF)", callback_data="adm_broadcast"),
            ],
            [
                InlineKeyboardButton(text="📊 So‘rovnoma yaratish", callback_data="adm_poll_create"),
                InlineKeyboardButton(text="✏️ So‘rovnomani tahrirlash / o‘chirish", callback_data="adm_poll_manage"),
            ],
            [
                InlineKeyboardButton(text="🔒 So‘rovnomani yopish", callback_data="adm_poll_close"),
                InlineKeyboardButton(text="🎛 Limitlarni boshqarish", callback_data="adm_limits"),
            ],
            [
                InlineKeyboardButton(text="🚫 Bloklash / Kirish", callback_data="adm_access"),
                InlineKeyboardButton(text="👤 ID orqali xabar", callback_data="adm_direct_msg"),
            ],
            [
                InlineKeyboardButton(text="👑 Admin sozlamalari", callback_data="own_admins"),
                InlineKeyboardButton(text="💾 JSON zaxira", callback_data="adm_backup"),
            ],
            [
                InlineKeyboardButton(text="❌ Yopish", callback_data="adm_close"),
            ],
        ]
    )


def admin_panel_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Statistika va faollik", callback_data="adm_stats"),
                InlineKeyboardButton(text="👤 ID orqali xabar", callback_data="adm_direct_msg"),
            ],
            [
                InlineKeyboardButton(text="📢 E'lon (matn/rasm/PDF)", callback_data="adm_broadcast"),
                InlineKeyboardButton(text="📊 So‘rovnoma yaratish", callback_data="adm_poll_create"),
            ],
            [
                InlineKeyboardButton(text="🔒 So‘rovnomani yopish", callback_data="adm_poll_close"),
                InlineKeyboardButton(text="❌ Yopish", callback_data="adm_close"),
            ],
        ]
    )


def hidden_admin_menu(role: str = "owner") -> InlineKeyboardMarkup:
    return owner_panel_menu() if role == "owner" else admin_panel_menu()


def admin_action_nav_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_back"),
                InlineKeyboardButton(text="❌ Yopish", callback_data="adm_cancel_close"),
            ]
        ]
    )


router = Router()
router.message.middleware(AccessAndActivityMiddleware())
router.callback_query.middleware(AccessAndActivityMiddleware())


@router.callback_query(F.data == "check_sub")
async def cb_check_subscription(callback: CallbackQuery, state: FSMContext, bot: Bot):
    if not await is_user_subscribed(bot, callback.from_user.id):
        await callback.answer("Hali obuna ko‘rinmayapti. Kanalga kirib tekshiring.", show_alert=True)
        return

    db = load_data()
    uid = str(callback.from_user.id)
    record = db.get("users", {}).get(uid, {})

    if not is_user_unlocked(callback.from_user.id, db):
        await state.set_state(BotStates.waiting_password)
        await callback.message.answer(
            "✅ Obuna tasdiqlandi! Endi <b>parolni</b> kiriting:",
            reply_markup=ReplyKeyboardRemove(),
            parse_mode="HTML",
        )
    elif not (isinstance(record, dict) and record.get("name_registered")):
        await state.set_state(BotStates.waiting_name)
        await callback.message.answer(
            "✅ Obuna tasdiqlandi! Endi <b>Ism Familyangizni</b> yozing:",
            reply_markup=ReplyKeyboardRemove(),
            parse_mode="HTML",
        )
    else:
        role = get_user_role(callback.from_user.id, db)
        await callback.message.answer(
            "✅ Obuna tasdiqlandi!",
            reply_markup=main_menu(role),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    data = load_data()
    uid = str(message.from_user.id)
    user_info = data["users"].get(uid, {})

    if not is_user_unlocked(message.from_user.id, data):
        await state.set_state(BotStates.waiting_password)
        await message.answer(
            '🔒 <b>8-"B" sinf botiga xush kelibsiz!</b>\n\n'
            "Botdan foydalanish uchun maxfiy <b>parolni</b> kiriting:",
            reply_markup=ReplyKeyboardRemove(),
            parse_mode="HTML",
        )
        return

    if not user_info.get("name_registered"):
        await state.set_state(BotStates.waiting_name)
        await message.answer(
            "✅ Parol to‘g‘ri!\n\n"
            "Endi <b>ismingizni</b> (yoki <i>Ism Familiya</i>) yozib yuboring:",
            reply_markup=ReplyKeyboardRemove(),
            parse_mode="HTML",
        )
        return

    name = user_info["name"]
    role = get_user_role(message.from_user.id, data)
    await message.answer(
        f'Xush kelibsiz, <b>{html.escape(name)}</b>! 8-"B" sinf menyusi:',
        reply_markup=main_menu(role),
        parse_mode="HTML",
    )


@router.message(BotStates.waiting_password)
async def check_password(message: Message, state: FSMContext):
    entered = (message.text or "").strip()
    if entered != CLASS_PASSWORD:
        await message.answer(
            "❌ Parol noto‘g‘ri! Hech qanday bo‘lim ochilmaydi.\n"
            "Qaytadan to‘g‘ri parolni kiriting:",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    data = load_data()
    uid = str(message.from_user.id)
    record = data["users"].get(uid, {})
    if isinstance(record, str):
        record = {"name": record, "messages_count": 0}
    record["unlocked"] = True
    record["blocked"] = False
    record["last_seen"] = now_str()
    data["users"][uid] = record
    save_data(data)

    if not record.get("name_registered"):
        await state.set_state(BotStates.waiting_name)
        await message.answer(
            "✅ Parol tasdiqlandi! Davom etish uchun <b>Ism Familyangizni</b> yozib yuboring:",
            reply_markup=ReplyKeyboardRemove(),
            parse_mode="HTML",
        )
        return

    await state.clear()
    role = get_user_role(message.from_user.id, data)
    await message.answer(
        f'✅ Xush kelibsiz, <b>{html.escape(record["name"])}</b>! 8-"B" sinf menyusi:',
        reply_markup=main_menu(role),
        parse_mode="HTML",
    )


@router.message(BotStates.waiting_name)
async def save_user_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if len(name) < 2 or name.startswith("/"):
        await message.answer("Iltimos, kamida 2 harfdan iborat to‘g‘ri ismingizni yozing:")
        return

    data = load_data()
    uid = str(message.from_user.id)
    record = data["users"].get(uid, {})
    if not isinstance(record, dict):
        record = {}
    record["name"] = name
    record["name_registered"] = True
    record["unlocked"] = True
    record["last_seen"] = now_str()
    data["users"][uid] = record

    if name not in data["students"]:
        data["students"].append(name)
    save_data(data)

    await state.clear()
    role = get_user_role(message.from_user.id, data)
    await message.answer(
        f"✅ Rahmat, <b>{html.escape(name)}</b>! Ismingiz saqlandi.",
        reply_markup=main_menu(role),
        parse_mode="HTML",
    )


@router.message(Command("ism"))
async def ask_name_change(message: Message, state: FSMContext):
    data = load_data()
    uid = str(message.from_user.id)
    record = data.get("users", {}).get(uid, {})
    if isinstance(record, str):
        record = {"name": record, "messages_count": 0}

    current_name = record.get("name") or "Kiritilmagan"
    _, max_allowed, remaining = _user_name_limit_info(record)
    role = get_user_role(message.from_user.id, data)

    if message.from_user.id not in ADMIN_IDS and remaining <= 0:
        await message.answer(
            f"🚫 Ismni o‘zgartirish limitiga yetdingiz (maksimum <b>{max_allowed}</b> marta).\n"
            f"Hozirgi ismingiz: <b>{html.escape(current_name)}</b>.",
            reply_markup=main_menu(role),
            parse_mode="HTML",
        )
        return

    await state.set_state(BotStates.waiting_name_edit)
    await message.answer(
        f"✏️ Hozirgi ismingiz: <b>{html.escape(current_name)}</b>\n"
        f"Qolgan imkoniyat: <b>{remaining}</b> / <b>{max_allowed}</b> ta\n\n"
        "Yangi ismingizni (yoki <i>Ism Familiya</i>) yozib yuboring:",
        reply_markup=main_menu(role),
        parse_mode="HTML",
    )


@router.message(BotStates.waiting_name_edit)
async def apply_name_change(message: Message, state: FSMContext):
    new_name = (message.text or "").strip()
    if len(new_name) < 2 or new_name.startswith("/"):
        await message.answer("Iltimos, kamida 2 harfdan iborat to‘g‘ri yangi ismni yozing:")
        return

    data = load_data()
    uid = str(message.from_user.id)
    record = data.get("users", {}).get(uid, {})
    if isinstance(record, str):
        record = {"messages_count": 0}

    used_changes, max_allowed, remaining_before = _user_name_limit_info(record)
    if message.from_user.id not in ADMIN_IDS and remaining_before <= 0:
        await state.clear()
        await message.answer(
            f"🚫 Ismni o‘zgartirish limitiga yetdingiz (maksimum <b>{max_allowed}</b> marta).",
            reply_markup=main_menu(get_user_role(message.from_user.id, data)),
            parse_mode="HTML",
        )
        return

    old_name = record.get("name") or ""
    record["name"] = new_name
    record["name_registered"] = True
    record["unlocked"] = True
    record["last_seen"] = now_str()
    if not is_staff(message.from_user.id, data):
        used_changes += 1
        record["name_changes_used"] = used_changes
    data["users"][uid] = record

    students = data.setdefault("students", [])
    if old_name and old_name in students:
        idx = students.index(old_name)
        if new_name not in students:
            students[idx] = new_name
        else:
            students.pop(idx)
    elif new_name not in students:
        students.append(new_name)

    save_data(data)

    await state.clear()
    role = get_user_role(message.from_user.id, data)
    if message.from_user.id in ADMIN_IDS:
        note = "Admin uchun limit cheklanmagan."
    else:
        _, max_allowed, remaining = _user_name_limit_info(record)
        if remaining == 1:
            note = "⚠️ Eslatma: sizda <b>1 ta</b> imkoniyatingiz qoldi."
        elif remaining == 0:
            note = f"ℹ️ Barcha <b>{max_allowed} ta</b> o‘zgartirish imkoniyatingizdan foydalandingiz."
        else:
            note = f"ℹ️ Sizda <b>{remaining} ta</b> o‘zgartirish imkoniyati qoldi."

    await message.answer(
        f"✅ Ismingiz <b>{html.escape(new_name)}</b> ga o‘zgartirildi.\n{note}",
        reply_markup=main_menu(role),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("duty_ok:"))
async def cb_duty_confirm(callback: CallbackQuery):
    date_key = callback.data.split(":", 1)[1]
    uid = str(callback.from_user.id)
    db = load_data()
    u_info = db.get("users", {}).get(uid, {})
    name = (u_info.get("name") if isinstance(u_info, dict) else None) or callback.from_user.full_name or f"ID:{uid}"
    conf_all = db.setdefault("duty_confirmations", {})
    day_conf = conf_all.setdefault(date_key, {})
    day_conf[uid] = {"name": name, "at": now_str()}
    save_data(db)
    await callback.answer("✅ Navbatchilik tasdiqlandi!", show_alert=False)


@router.message(Command("admin"))
async def open_hidden_admin(message: Message, state: FSMContext):
    data = load_data()
    uid = message.from_user.id
    role = get_user_role(uid, data)
    if role == "user":
        await message.answer("😔 Kechirasiz, siz admin emassiz. Bu bo‘lim faqat Ega va Adminlar uchun.", reply_markup=main_menu("user"))
        return
    await state.clear()
    title = "👑 <b>Ega boshqaruv paneli</b>" if role == "owner" else "🛡 <b>Admin paneli</b>"
    await message.answer(f"{title}\nKerakli bo‘limni tanlang:", reply_markup=hidden_admin_menu(role), parse_mode="HTML")


@router.message(F.text == "👑 Boshqaruv")
async def menu_owner_panel(message: Message, state: FSMContext):
    data = load_data()
    if not is_owner(message.from_user.id):
        await message.answer("😔 Kechirasiz, siz Ega emassiz.", reply_markup=main_menu(get_user_role(message.from_user.id, data)))
        return
    await state.clear()
    await message.answer("👑 <b>Ega boshqaruv paneli</b>\nKerakli bo‘limni tanlang:", reply_markup=owner_panel_menu(), parse_mode="HTML")


@router.message(F.text == "🛡 Admin panel")
async def menu_admin_panel(message: Message, state: FSMContext):
    data = load_data()
    role = get_user_role(message.from_user.id, data)
    if role == "owner":
        await menu_owner_panel(message, state)
        return
    if role != "admin":
        await message.answer("😔 Kechirasiz, siz admin emassiz.", reply_markup=main_menu("user"))
        return
    await state.clear()
    await message.answer("🛡 <b>Admin paneli</b>\nKerakli bo‘limni tanlang:", reply_markup=admin_panel_menu(), parse_mode="HTML")


def _owner_admins_markup(db: dict) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ Admin qo‘shish", callback_data="own_adm_add"),
                InlineKeyboardButton(text="🗑 Adminlikni o‘chirish", callback_data="own_adm_remove"),
            ],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_back")],
        ]
    )


def _format_owner_admins_text(db: dict) -> str:
    users = db.get("users", {})
    lines = ["👑 <b>Admin sozlamalari</b>\n"]
    owner_names = []
    for oid in sorted(OWNER_IDS):
        rec = users.get(str(oid), {})
        oname = rec.get("name") if isinstance(rec, dict) else None
        owner_names.append(f"• {html.escape(oname or 'Ega')} (<code>{oid}</code>)")
    lines.append("<b>Ega:</b>\n" + "\n".join(owner_names))

    admin_ids = sorted(get_admin_ids(db) - OWNER_IDS)
    if not admin_ids:
        lines.append("\n<b>Adminlar:</b>\n<i>Hozircha tayinlangan adminlar yo‘q.</i>")
    else:
        alines = []
        for aid in admin_ids:
            rec = users.get(str(aid), {})
            aname = rec.get("name") if isinstance(rec, dict) else None
            alines.append(f"• <b>{html.escape(aname or f'ID:{aid}')}</b> (<code>{aid}</code>)")
        lines.append("\n<b>Adminlar:</b>\n" + "\n".join(alines))
    return "\n".join(lines)


@router.callback_query(F.data == "own_admins")
async def cb_owner_admins(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Faqat Ega uchun!", show_alert=True)
        return
    await state.clear()
    db = load_data()
    await callback.message.edit_text(_format_owner_admins_text(db), reply_markup=_owner_admins_markup(db), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "own_adm_add")
async def cb_owner_adm_add(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Faqat Ega uchun!", show_alert=True)
        return
    db = load_data()
    users = db.get("users", {})
    lines = ["➕ <b>Yangi admin qo‘shish</b>\n\nFoydalanuvchilar ro‘yxati:"]
    shown = 0
    for uid_str, rec in users.items():
        if not isinstance(rec, dict):
            continue
        try:
            uid_int = int(uid_str)
        except ValueError:
            continue
        if is_staff(uid_int, db):
            continue
        name = html.escape(rec.get("name") or f"ID:{uid_str}")
        lines.append(f"• <b>{name}</b> — <code>{uid_str}</code>")
        shown += 1
        if shown >= 25:
            break
    lines.append("\nAdmin qilmoqchi bo‘lgan foydalanuvchining <b>Telegram ID</b> sini yuboring:")
    await state.set_state(BotStates.waiting_admin_add)
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_admin_add)
async def save_owner_adm_add(message: Message, state: FSMContext, bot: Bot):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("❌ ID faqat raqamlardan iborat bo‘lishi kerak:", reply_markup=admin_action_nav_menu())
        return
    target_id = int(raw)
    if is_owner(target_id):
        await message.answer("ℹ️ Bu ID allaqachon Ega hisoblanadi.", reply_markup=admin_action_nav_menu())
        return

    db = load_data()
    admin_set = set()
    for x in db.get("admins", []):
        try:
            admin_set.add(int(x))
        except (TypeError, ValueError):
            pass
    admin_set.add(target_id)
    db["admins"] = sorted(admin_set)
    rec = db.setdefault("users", {}).setdefault(str(target_id), {})
    if isinstance(rec, dict):
        rec["unlocked"] = True
        rec["blocked"] = False
    save_data(db)
    await state.clear()

    try:
        await bot.send_message(
            target_id,
            "🛡 Tabriklaymiz! Siz 8-\"B\" sinf botiga <b>Admin</b> etib tayinlandingiz.\n"
            "Menyuda <b>🛡 Admin panel</b> tugmasi paydo bo‘ldi.",
            reply_markup=main_menu("admin"),
            parse_mode="HTML",
        )
    except Exception:
        pass
    await message.answer(f"✅ <code>{target_id}</code> Admin etib tayinlandi.", reply_markup=main_menu("owner"), parse_mode="HTML")


@router.callback_query(F.data == "own_adm_remove")
async def cb_owner_adm_remove(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Faqat Ega uchun!", show_alert=True)
        return
    db = load_data()
    admin_ids = sorted(get_admin_ids(db) - OWNER_IDS)
    if not admin_ids:
        await callback.message.answer("🗑 O‘chirish uchun tayinlangan adminlar yo‘q.", reply_markup=admin_action_nav_menu())
        await callback.answer()
        return

    users = db.get("users", {})
    lines = ["🗑 <b>Adminlikni o‘chirish</b>\n"]
    for aid in admin_ids:
        rec = users.get(str(aid), {})
        aname = rec.get("name") if isinstance(rec, dict) else None
        lines.append(f"• <b>{html.escape(aname or f'ID:{aid}')}</b> — <code>{aid}</code>")
    lines.append("\nAdminligini olib tashlamoqchi bo‘lgan <b>Telegram ID</b> ni yuboring:")
    await state.set_state(BotStates.waiting_admin_remove)
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_admin_remove)
async def save_owner_adm_remove(message: Message, state: FSMContext, bot: Bot):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("❌ ID faqat raqamlardan iborat bo‘lishi kerak:", reply_markup=admin_action_nav_menu())
        return
    target_id = int(raw)
    if is_owner(target_id):
        await message.answer("❌ Eganing huquqini olib tashlab bo‘lmaydi.", reply_markup=admin_action_nav_menu())
        return

    db = load_data()
    new_admins = []
    removed = False
    for x in db.get("admins", []):
        try:
            xi = int(x)
        except (TypeError, ValueError):
            continue
        if xi == target_id:
            removed = True
        else:
            new_admins.append(xi)
    db["admins"] = sorted(set(new_admins))
    save_data(db)
    await state.clear()

    if removed:
        try:
            await bot.send_message(target_id, "ℹ️ Sizning botdagi <b>Admin</b> huquqingiz bekor qilindi.", reply_markup=main_menu("user"), parse_mode="HTML")
        except Exception:
            pass
        await message.answer(f"✅ <code>{target_id}</code> dan adminlik huquqi olindi.", reply_markup=main_menu("owner"), parse_mode="HTML")
    else:
        await message.answer(f"ℹ️ <code>{target_id}</code> adminlar ro‘yxatida topilmadi.", reply_markup=main_menu("owner"), parse_mode="HTML")


@router.callback_query(F.data == "adm_back")
async def back_to_hidden_admin(callback: CallbackQuery, state: FSMContext):
    db = load_data()
    role = get_user_role(callback.from_user.id, db)
    if role == "user":
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.clear()
    title = "👑 <b>Ega boshqaruv paneli</b>" if role == "owner" else "🛡 <b>Admin paneli</b>"
    await callback.message.edit_text(f"{title}\nKerakli bo‘limni tanlang:", reply_markup=hidden_admin_menu(role), parse_mode="HTML")
    await callback.answer("Orqaga qaytdi")


@router.callback_query(F.data == "adm_cancel_close")
async def cancel_and_close_admin(callback: CallbackQuery, state: FSMContext):
    db = load_data()
    role = get_user_role(callback.from_user.id, db)
    if role == "user":
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.clear()
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.message.answer("Bekor qilindi.", reply_markup=main_menu(role))
    await callback.answer("Yopildi")


@router.callback_query(F.data == "adm_close")
async def close_hidden_admin(callback: CallbackQuery, state: FSMContext):
    if not is_staff(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.clear()
    await callback.message.delete()
    await callback.answer("Yopildi")


@router.callback_query(F.data == "adm_access")
async def cb_adm_access(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    data = load_data()
    users = data.get("users", {})
    lines = ["🚫 <b>Bloklash / Kirishni bekor qilish</b>\n"]
    for uid, info in users.items():
        if not isinstance(info, dict):
            continue
        name = html.escape(info.get("name") or f"ID:{uid}")
        status = "⛔ Bloklangan" if info.get("blocked") else ("🔓 Kirgan" if info.get("unlocked") else "🔒 Parolsiz")
        lines.append(f"• <b>{name}</b> (<code>{uid}</code>) — {status}")
    lines.append("\nFoydalanuvchi <b>Telegram ID</b> sini yuboring:")
    await state.set_state(BotStates.waiting_access_user)
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_access_user)
async def save_access_target(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    uid = (message.text or "").strip()
    if not uid.isdigit():
        await message.answer("❌ ID faqat raqamlardan iborat bo‘lishi kerak:", reply_markup=admin_action_nav_menu())
        return
    if int(uid) in ADMIN_IDS:
        await message.answer("❌ Admin ID ni bloklash yoki parolini bekor qilish mumkin emas.", reply_markup=admin_action_nav_menu())
        return

    data = load_data()
    if uid not in data.get("users", {}):
        await message.answer("❌ Bunday ID topilmadi. Qaytadan kiriting:", reply_markup=admin_action_nav_menu())
        return

    await state.update_data(access_uid=uid)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⛔ Bloklash", callback_data="acc_act:block"),
                InlineKeyboardButton(text="✅ Blokdan chiqarish", callback_data="acc_act:unblock"),
            ],
            [InlineKeyboardButton(text="🔒 Parolni bekor qilish", callback_data="acc_act:revoke")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_back")],
        ]
    )
    await message.answer(f"<code>{uid}</code> foydalanuvchi uchun amalni tanlang:", reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data.startswith("acc_act:"))
async def cb_access_action(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    st = await state.get_data()
    uid = st.get("access_uid")
    await state.clear()

    data = load_data()
    rec = data.get("users", {}).get(str(uid))
    if not isinstance(rec, dict):
        await callback.answer("Foydalanuvchi topilmadi", show_alert=True)
        return
    if action == "block":
        rec["blocked"] = True
        msg = f"⛔ <code>{uid}</code> bloklandi."
    elif action == "unblock":
        rec["blocked"] = False
        msg = f"✅ <code>{uid}</code> blokdan chiqarildi."
    else:
        rec["unlocked"] = False
        msg = f"🔒 <code>{uid}</code> uchun parol bekor qilindi (qayta /start da parol so‘raladi)."
    save_data(data)

    await callback.message.answer(msg, reply_markup=main_menu(get_user_role(callback.from_user.id, data)), parse_mode="HTML")
    await callback.answer("Bajarildi")


@router.callback_query(F.data == "adm_limits")
async def cb_adm_limits(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    data = load_data()
    users = data.get("users", {})
    lines = ["🎛 <b>Limitlarni boshqarish</b>\n\nO‘quvchilar ro‘yxati:"]
    for uid, info in users.items():
        if not isinstance(info, dict):
            continue
        name = info.get("name") or f"ID:{uid}"
        _, n_max, n_rem = _user_name_limit_info(info)
        inst_entry = data.get("instagrams", {}).get(uid, {})
        _, i_max, i_rem = _user_insta_limit_info(inst_entry)
        lines.append(
            f"• <b>{html.escape(name)}</b> (<code>{uid}</code>) — "
            f"Ism: {n_rem}/{n_max} | Insta: {i_rem}/{i_max}"
        )

    lines.append("\nO‘zgartirmoqchi bo‘lgan o‘quvchining <b>Telegram ID</b> sini yuboring:")
    await state.set_state(BotStates.waiting_limit_user)
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_limit_user)
async def save_limit_target(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    uid = (message.text or "").strip()
    data = load_data()
    if uid not in data.get("users", {}):
        await message.answer("❌ Bunday ID topilmadi. Qaytadan kiriting:", reply_markup=admin_action_nav_menu())
        return
    await state.update_data(limit_uid=uid)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✏️ Ism limiti (+/-)", callback_data="lim_type:name"),
                InlineKeyboardButton(text="📸 Insta limiti (+/-)", callback_data="lim_type:insta"),
            ],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm_back")],
        ]
    )
    await message.answer(f"<code>{uid}</code> uchun qaysi limitni o‘zgartirasiz?", reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data.startswith("lim_type:"))
async def cb_limit_type(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    ltype = callback.data.split(":", 1)[1]
    await state.update_data(limit_type=ltype)
    await state.set_state(BotStates.waiting_limit_delta)
    await callback.message.answer(
        "Limitni qanchaga o‘zgartiramiz?\n"
        "• Ko‘paytirish uchun: <code>+2</code> yoki <code>2</code>\n"
        "• Kamaytirish uchun: <code>-1</code>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_limit_delta)
async def apply_limit_delta(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    raw = (message.text or "").strip()
    if not re.fullmatch(r"[+-]?\d+", raw):
        await message.answer("❌ Masalan: <code>+2</code> yoki <code>-1</code> kiriting:", parse_mode="HTML")
        return
    delta = int(raw)
    st = await state.get_data()
    uid = st.get("limit_uid")
    ltype = st.get("limit_type")
    await state.clear()

    data = load_data()
    if ltype == "name":
        rec = data["users"].setdefault(uid, {})
        rec["name_extra_limit"] = int(rec.get("name_extra_limit", 0)) + delta
        _, new_max, new_rem = _user_name_limit_info(rec)
        label = "Ism limiti"
    else:
        instas = data.setdefault("instagrams", {})
        entry = instas.get(uid)
        if not isinstance(entry, dict):
            entry = {
                "name": data["users"].get(uid, {}).get("name", f"ID:{uid}"),
                "username": "",
                "changes_used": 0,
                "extra_limit": 0,
            }
            instas[uid] = entry
        entry["extra_limit"] = int(entry.get("extra_limit", 0)) + delta
        _, new_max, new_rem = _user_insta_limit_info(entry)
        label = "Instagram limiti"
    save_data(data)

    await message.answer(
        f"✅ {label} (<code>{uid}</code>) yangilandi: jami <b>{new_max}</b> ta, qolgani <b>{new_rem}</b> ta.",
        reply_markup=main_menu(get_user_role(message.from_user.id, data)),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_poll_create")
async def cb_poll_create(callback: CallbackQuery, state: FSMContext):
    if not is_staff(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_poll_create)
    await callback.message.answer(
        "📊 So‘rovnomani shu ko‘rinishda yuboring:\n"
        "<code>Savol | Variant 1, Variant 2, Variant 3</code>\n"
        "<i>So‘rovnoma 24 soatdan keyin avtomatik o‘chiriladi.</i>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_poll_create)
async def save_poll(message: Message, state: FSMContext):
    if not is_staff(message.from_user.id):
        await state.clear()
        return
    raw = (message.text or "").strip()
    if "|" not in raw:
        await message.answer("❌ <code>Savol | Variant 1, Variant 2</code> ko‘rinishida yuboring.", parse_mode="HTML")
        return
    question, opts_raw = raw.split("|", 1)
    options = [o.strip() for o in opts_raw.split(",") if o.strip()]
    if len(question.strip()) < 3 or len(options) < 2:
        await message.answer("❌ Kamida 2 ta variant kiriting.")
        return

    now_ts = time.time()
    poll = {
        "id": str(int(now_ts)),
        "question": question.strip(),
        "options": options[:6],
        "votes": {},
        "closed": False,
        "created_at": now_str(),
        "created_ts": now_ts,
    }
    data = load_data()
    data.setdefault("polls", []).append(poll)
    save_data(data)
    await state.clear()

    await message.answer(
        f"✅ So‘rovnoma yaratildi (24 soat faol): <b>{html.escape(poll['question'])}</b>",
        reply_markup=_poll_markup(poll),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_poll_manage")
async def cb_poll_manage(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    data = load_data()
    polls = data.get("polls", [])
    if not polls:
        await callback.message.answer("✏️ <b>So‘rovnomani tahrirlash / o‘chirish</b>\n\nHozircha faol so‘rovnoma yo‘q.", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        await callback.answer()
        return

    lines = ["✏️ <b>So‘rovnomani tahrirlash / o‘chirish</b>\n\nFaol so‘rovnomalar:"]
    for idx, poll in enumerate(polls, start=1):
        opts = ", ".join(html.escape(o) for o in poll.get("options", []))
        votes_cnt = len(poll.get("votes", {}))
        status_txt = "🔒 Yopilgan" if poll.get("closed") else "🟢 Ochiq"
        lines.append(f"{idx}. <b>{html.escape(poll.get('question', ''))}</b> ({status_txt}, <i>{votes_cnt} ovoz</i>)\n    Variantlar: {opts}")
    lines.append("\n<b>Buyruqlar:</b>\n• Tahrirlash: <code>1: Yangi savol | Var 1, Var 2, Var 3</code>\n• O‘chirish: <code>ochirish 1</code>")
    await state.set_state(BotStates.waiting_poll_manage)
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_poll_manage)
async def process_poll_manage(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return

    raw = (message.text or "").strip()
    data = load_data()
    polls = data.setdefault("polls", [])
    if not polls:
        await state.clear()
        await message.answer("Faol so‘rovnoma topilmadi.", reply_markup=main_menu("owner"))
        return

    lower = raw.lower()
    if lower.startswith(("ochirish ", "o‘chirish ", "o'chirish ")):
        num_s = raw.split(" ", 1)[1].strip()
        if not num_s.isdigit() or not (1 <= int(num_s) <= len(polls)):
            await message.answer("❌ To‘g‘ri raqam kiriting. Masalan: <code>ochirish 1</code>", parse_mode="HTML")
            return
        removed = polls.pop(int(num_s) - 1)
        save_data(data)
        await state.clear()
        await message.answer(f"🗑 So‘rovnoma o‘chirildi: <b>{html.escape(removed.get('question', ''))}</b>", reply_markup=main_menu("owner"), parse_mode="HTML")
        return

    if ":" not in raw or "|" not in raw:
        await message.answer("❌ Format noto‘g‘ri.\n• Tahrirlash: <code>1: Yangi savol | Var 1, Var 2</code>\n• O‘chirish: <code>ochirish 1</code>", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        return

    idx_raw, rest = raw.split(":", 1)
    idx_s = idx_raw.strip()
    if not idx_s.isdigit() or not (1 <= int(idx_s) <= len(polls)):
        await message.answer("❌ So‘rovnoma raqami noto‘g‘ri.", reply_markup=admin_action_nav_menu())
        return

    question, opts_raw = rest.split("|", 1)
    options = [o.strip() for o in opts_raw.split(",") if o.strip()]
    if len(question.strip()) < 3 or len(options) < 2:
        await message.answer("❌ Savol va kamida 2 ta variant kiriting.", reply_markup=admin_action_nav_menu())
        return

    poll = polls[int(idx_s) - 1]
    old_options = poll.get("options", [])
    poll["question"] = question.strip()
    poll["options"] = options[:6]
    if poll["options"] != old_options:
        poll["votes"] = {}
    poll["updated_at"] = now_str()
    save_data(data)

    await state.clear()
    await message.answer(f"✅ So‘rovnoma yangilandi: <b>{html.escape(poll['question'])}</b>", reply_markup=_poll_markup(poll), parse_mode="HTML")


@router.callback_query(F.data == "adm_poll_close")
async def cb_poll_close(callback: CallbackQuery, state: FSMContext):
    if not is_staff(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    data = load_data()
    open_polls = [(i + 1, p) for i, p in enumerate(data.get("polls", [])) if not p.get("closed")]
    if not open_polls:
        await callback.message.answer("🔒 <b>So‘rovnomani yopish</b>\n\nHozircha ochiq so‘rovnoma yo‘q.", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        await callback.answer()
        return

    lines = ["🔒 <b>Yopmoqchi bo‘lgan so‘rovnoma raqamini yuboring:</b>\n"]
    for idx, poll in open_polls:
        lines.append(f"{idx}. <b>{html.escape(poll.get('question', ''))}</b> ({len(poll.get('votes', {}))} ovoz)")
    await state.set_state(BotStates.waiting_poll_close)
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_poll_close)
async def process_poll_close(message: Message, state: FSMContext, bot: Bot):
    if not is_staff(message.from_user.id):
        await state.clear()
        return

    raw = (message.text or "").strip().lower().replace("yopish", "").strip()
    if not raw.isdigit():
        await message.answer("❌ Raqam kiriting (masalan: <code>1</code>):", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        return

    idx = int(raw) - 1
    data = load_data()
    polls = data.get("polls", [])
    if not (0 <= idx < len(polls)):
        await message.answer("❌ Bunday raqamli so‘rovnoma topilmadi.", reply_markup=admin_action_nav_menu())
        return
    poll = polls[idx]
    poll["closed"] = True
    poll["closed_at"] = now_str()
    save_data(data)

    await state.clear()
    result_text = _format_poll_results(poll)
    await message.answer(result_text, reply_markup=_poll_markup(poll, closed=True), parse_mode="HTML")

    sent = 0
    for uid_str, u_info in data.get("users", {}).items():
        if isinstance(u_info, dict) and u_info.get("unlocked") and not u_info.get("blocked"):
            try:
                await bot.send_message(int(uid_str), result_text, parse_mode="HTML")
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                pass
    await message.answer(f"✅ Yakuniy natija <b>{sent}</b> ta foydalanuvchiga yuborildi.", reply_markup=main_menu(get_user_role(message.from_user.id, data)), parse_mode="HTML")


@router.callback_query(F.data == "poll_closed")
async def cb_poll_closed(callback: CallbackQuery):
    await callback.answer("Bu so‘rovnoma yakunlangan.", show_alert=True)


@router.message(F.text == "📊 So‘rovnomalar")
async def show_polls(message: Message):
    data = load_data()
    open_polls = [p for p in data.get("polls", []) if not p.get("closed")]
    if not open_polls:
        await message.answer("📊 Hozircha faol so‘rovnoma yo‘q.")
        return
    for poll in open_polls[-5:]:
        total = len(poll.get("votes", {}))
        await message.answer(
            f"📊 <b>{html.escape(poll['question'])}</b>\n<i>Jami ovozlar: {total} • 24 soatda o‘chadi</i>",
            reply_markup=_poll_markup(poll),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("poll_vote:"))
async def cb_poll_vote(callback: CallbackQuery):
    _, poll_id, opt_s = callback.data.split(":", 2)
    opt_idx = int(opt_s)
    uid = str(callback.from_user.id)

    data = load_data()
    target = next((p for p in data.get("polls", []) if p.get("id") == poll_id), None)
    if not target:
        await callback.answer("So‘rovnoma muddati tugagan (24 soat).", show_alert=True)
        return
    if target.get("closed"):
        await callback.answer("Bu so‘rovnoma yakunlangan.", show_alert=True)
        return
    target.setdefault("votes", {})[uid] = opt_idx
    save_data(data)

    total = len(target["votes"])
    await callback.message.edit_text(
        f"📊 <b>{html.escape(target['question'])}</b>\n<i>Jami ovozlar: {total} • 24 soatda o‘chadi</i>",
        reply_markup=_poll_markup(target),
        parse_mode="HTML",
    )
    await callback.answer("Ovozingiz qabul qilindi!")


@router.callback_query(F.data == "adm_backup")
async def send_json_backup(callback: CallbackQuery):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    data = load_data()
    raw_bytes = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    stamp = now_tashkent().strftime("%Y%m%d_%H%M")
    doc = BufferedInputFile(raw_bytes, filename=f"class_data_backup_{stamp}.json")
    await callback.message.answer_document(doc, caption=f"💾 <b>JSON zaxira nusxasi</b>\nSana: <code>{now_str()}</code>", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer("Zaxira yuborildi")


@router.callback_query(F.data == "adm_stats")
async def show_admin_stats(callback: CallbackQuery):
    if not is_staff(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return

    data = load_data()
    users = data.get("users", {})
    total_users = len(users)
    now = now_tashkent()
    active_24h = 0
    lines = [f"<b>📊 Bot statistikasi</b>\nJami foydalanuvchilar: <b>{total_users}</b>\n"]

    for uid, info in users.items():
        if isinstance(info, str):
            info = {"name": info, "last_seen": "Noma’lum", "messages_count": 0}
        name = html.escape(info.get("name") or f"ID:{uid}")
        last_seen_raw = info.get("last_seen")
        msg_count = info.get("messages_count", 0)
        lock_badge = "⛔" if info.get("blocked") else ("🔓" if info.get("unlocked") else "🔒")

        status = "⚪️ Noaniq"
        last_dt = _parse_last_seen(last_seen_raw)
        if last_dt is not None:
            last_seen_display = last_dt.strftime("%Y-%m-%d %H:%M:%S")
            diff = now - last_dt
            if diff <= timedelta(hours=24):
                status = "🟢 Faol (24s)"
                active_24h += 1
            elif diff <= timedelta(days=7):
                status = "🟡 Shu hafta"
            else:
                status = "🔴 Uzoq vaqt"
        else:
            last_seen_display = html.escape(str(last_seen_raw or "Noma’lum"))

        lines.append(
            f"{status} {lock_badge} — <b>{name}</b> (<code>{uid}</code>)\n"
            f"   Oxirgi yozgan: <code>{last_seen_display}</code> | Xabarlar: <b>{msg_count}</b>"
        )

    lines.insert(1, f"So‘nggi 24 soatda faol: <b>{active_24h}</b>\n")
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "adm_schedule")
async def cb_ask_schedule(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_schedule_edit)
    await callback.message.answer(
        "Qaysi kun va qanday darslarni kiritmoqchisiz? Shu ko‘rinishda yuboring:\n"
        "<code>Kun: 1-dars, 2-dars, 3-dars, 4-dars</code>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_schedule_edit)
async def save_schedule_edit(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if ":" not in text:
        await message.answer("Format noto‘g‘ri. <code>Kun: Dars1, Dars2, Dars3</code> ko‘rinishida yuboring.", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        return

    day_raw, lessons_raw = text.split(":", 1)
    day = day_raw.strip().capitalize()
    lessons = [item.strip() for item in lessons_raw.split(",") if item.strip()]
    if not day or not lessons:
        await message.answer("Kun yoki darslar bo‘sh bo‘lmasligi kerak.", reply_markup=admin_action_nav_menu())
        return

    data = load_data()
    data.setdefault("schedule", {})[day] = lessons
    save_data(data)

    await state.clear()
    await message.answer(f"✅ <b>{html.escape(day)}</b> dars jadvali yangilandi:\n" + html.escape(", ".join(lessons)), reply_markup=main_menu("owner"), parse_mode="HTML")


@router.callback_query(F.data == "adm_schedule_quick")
async def cb_ask_schedule_quick(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_schedule_quick)
    await callback.message.answer(
        "⚡ <b>Tezkor jadval o‘zgartirish</b>\n\n"
        "• Bayram kuni: <code>Dushanba: bayram kuni</code>\n"
        "• Darsni bekor qilish: <code>Dushanba: 3-soat bekor</code>\n"
        "• Darsni almashtirish: <code>Seshanba: 2-soat = Matematika</code>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_schedule_quick)
async def save_schedule_quick(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    raw = (message.text or "").strip()
    if ":" not in raw:
        await message.answer("❌ Format noto‘g‘ri. Masalan: <code>Dushanba: 3-soat bekor</code>", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        return

    day_raw, cmd_raw = raw.split(":", 1)
    day = day_raw.strip().capitalize()
    cmd = cmd_raw.strip()
    cmd_lower = cmd.lower()

    data = load_data()
    schedule = data.setdefault("schedule", {})
    lessons = list(schedule.get(day, []))

    if cmd_lower in {"bayram", "bayram kuni"}:
        schedule[day] = ["Bayram kuni"]
        save_data(data)
        await state.clear()
        await message.answer(f"🎉 <b>{html.escape(day)}</b> bayram kuni deb belgilandi.", reply_markup=main_menu("owner"), parse_mode="HTML")
        return

    m_cancel = re.fullmatch(r"(\d+)\s*-?\s*soat\s+bekor", cmd_lower)
    if m_cancel:
        idx = int(m_cancel.group(1)) - 1
        if 0 <= idx < len(lessons):
            removed = lessons.pop(idx)
            schedule[day] = lessons
            save_data(data)
            await state.clear()
            await message.answer(f"✅ <b>{html.escape(day)}</b> jadvalidan {idx + 1}-soat (<b>{html.escape(removed)}</b>) olib tashlandi.", reply_markup=main_menu("owner"), parse_mode="HTML")
            return
        await message.answer("❌ Bunday dars soati topilmadi.", reply_markup=admin_action_nav_menu())
        return

    if "=" in cmd:
        left, right = cmd.split("=", 1)
        m_sub = re.search(r"(\d+)", left)
        new_subj = right.strip()
        if m_sub and new_subj:
            idx = int(m_sub.group(1)) - 1
            if 0 <= idx < len(lessons):
                lessons[idx] = new_subj
                schedule[day] = lessons
                save_data(data)
                await state.clear()
                await message.answer(f"✅ <b>{html.escape(day)}</b> {idx + 1}-soati <b>{html.escape(new_subj)}</b> ga o‘zgartirildi.", reply_markup=main_menu("owner"), parse_mode="HTML")
                return

    await message.answer("❌ Buyruq tanilmadi. <code>bayram kuni</code>, <code>3-soat bekor</code> yoki <code>2-soat = Fan</code> yozing.", reply_markup=admin_action_nav_menu(), parse_mode="HTML")


@router.callback_query(F.data == "adm_lesson_times")
async def cb_ask_lesson_times(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    data = load_data()
    times = data.get("lesson_times", DEFAULT_DATA["lesson_times"])
    current = ", ".join(times)
    await state.set_state(BotStates.waiting_lesson_times)
    await callback.message.answer(
        f"⏱ <b>Dars soatlari vaqti</b>\n\nHozirgi: <code>{html.escape(current)}</code>\n\n"
        "Yangi vaqtlarni vergul bilan yuboring:\n"
        "<code>08:15 - 09:00, 09:05 - 09:50, 09:55 - 10:40</code>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_lesson_times)
async def save_lesson_times(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    raw = (message.text or "").strip()
    times = [t.strip() for t in raw.replace("\n", ",").split(",") if t.strip()]
    if not times:
        await message.answer("❌ Kamida 1 ta vaqt oralig‘i kiriting.", reply_markup=admin_action_nav_menu())
        return
    data = load_data()
    data["lesson_times"] = times
    save_data(data)
    await state.clear()
    await message.answer(f"✅ Dars vaqtlari yangilandi (<b>{len(times)}</b> ta).", reply_markup=main_menu("owner"), parse_mode="HTML")


@router.callback_query(F.data == "adm_duties")
async def cb_ask_duties(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    data = load_data()
    current_groups = normalize_duties_data(data.get("duties", []))
    current_preview = format_duties_message(current_groups) if current_groups else "Hozircha navbatchilar kiritilmagan."

    await state.set_state(BotStates.waiting_duties_edit)
    await callback.message.answer(
        f"{current_preview}\n\n"
        "<b>Tahrirlash yoki davomidan qo‘shish:</b>\n"
        "• Muayyan guruhni tahrirlash: <code>2-Guruh: Ism1, Ism2, Ism3, Ism4</code>\n"
        "• Davomidan yangi ismlar qo‘shish: <code>Ism5, Ism6, Ism7, Ism8</code>\n"
        "• Guruhni o‘chirish: <code>ochirish 2-guruh</code>\n"
        "• Hammasini tozalash: <code>tozalash</code>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_duties_edit)
async def save_duties_edit(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    if not (message.text or "").strip():
        await message.answer("Kamida bitta ism yoki buyruq kiriting:", reply_markup=admin_action_nav_menu())
        return

    data = load_data()
    existing_groups = normalize_duties_data(data.get("duties", []))
    updated_groups, status_msg = apply_duty_update(existing_groups, message.text or "")
    data["duties"] = updated_groups
    data["duty_reminders_sent"] = {}
    save_data(data)

    await state.clear()
    await message.answer(f"{status_msg}\n\n" + format_duties_message(updated_groups), reply_markup=main_menu("owner"), parse_mode="HTML")


@router.callback_query(F.data == "adm_birthday")
async def cb_ask_birthday(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_birthday_edit)
    await callback.message.answer(
        "Sinfdoshning ismi, tug‘ilgan kuni, jinsi va (ixtiyoriy) Telegram ID sini yuboring:\n"
        "<code>Ism: 15-mart, qiz, 123456789</code>\n"
        "<i>(<code>KK.OO</code> ham qabul qilinadi)</i>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_birthday_edit)
async def save_admin_birthday(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    text = (message.text or "").strip()
    if ":" not in text:
        await message.answer("Format noto‘g‘ri. <code>Ism: 15-mart, qiz, 123456789</code> ko‘rinishida yuboring:", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        return

    name_raw, rest_raw = text.split(":", 1)
    name = name_raw.strip()
    parts = [p.strip() for p in rest_raw.split(",") if p.strip()]
    raw_date = parts[0] if len(parts) >= 1 else ""
    gender = _normalize_gender(parts[1]) if len(parts) >= 2 else "o'g'il"
    user_id = _parse_optional_uid(parts[2]) if len(parts) >= 3 else None

    if len(name) < 2:
        await message.answer("Ism kamida 2 harfdan iborat bo‘lishi kerak.", reply_markup=admin_action_nav_menu())
        return

    formatted = parse_birthday_date(raw_date)
    if not formatted:
        await message.answer("Sana noto‘g‘ri. <code>15-mart</code> yoki <code>KK.OO</code> ko‘rinishida yuboring:", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        return

    data = load_data()
    entry = {"name": name, "date": formatted, "gender": gender}
    if user_id is not None:
        entry["user_id"] = user_id
    data.setdefault("birthdays", {})[name.lower()] = entry
    save_data(data)

    await state.clear()
    display_date = format_birthday_uz(formatted)
    uid_note = f", ID: <code>{user_id}</code>" if user_id is not None else ""
    await message.answer(f"✅ <b>{html.escape(name)}</b> tug‘ilgan kuni (<b>{html.escape(display_date)}</b>, {gender}{uid_note}) taqvimga qo‘shildi.", reply_markup=main_menu("owner"), parse_mode="HTML")


@router.callback_query(F.data == "adm_birthday_edit")
async def cb_ask_birthday_manage(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    data = load_data()
    birthdays = data.get("birthdays", {})
    if not birthdays:
        await callback.message.answer("✏️ <b>Tug‘ilgan kunlarni tahrirlash</b>\n\nHozircha saqlangan tug‘ilgan kunlar yo‘q.", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        await callback.answer()
        return

    lines = ["✏️ <b>Tug‘ilgan kunlarni tahrirlash</b>\n\nHozirgi ro‘yxat:"]
    for idx, (key, entry) in enumerate(birthdays.items(), start=1):
        if isinstance(entry, dict):
            b_name, b_date, b_gender = entry.get("name") or str(key), entry.get("date") or "", entry.get("gender") or "o'g'il"
            b_uid = entry.get("user_id")
        else:
            b_name, b_date, b_gender, b_uid = str(key), str(entry), "o'g'il", None
        uid_txt = f" | ID: <code>{b_uid}</code>" if b_uid else ""
        lines.append(f"{idx}. <b>{html.escape(b_name)}</b> — <b>{html.escape(format_birthday_uz(b_date))}</b> ({b_gender}{uid_txt})")
    lines.append("\n• O‘zgartirish: <code>Eski ism: Yangi ism, 15-mart, qiz, 123456789</code>\n• O‘chirish: <code>ochirish Ism</code>")
    await state.set_state(BotStates.waiting_birthday_manage)
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_birthday_manage)
async def process_birthday_manage(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        await state.clear()
        return

    raw_text = (message.text or "").strip()
    data = load_data()
    birthdays = data.setdefault("birthdays", {})
    lower_text = raw_text.lower()

    if lower_text.startswith(("ochirish ", "o‘chirish ", "o'chirish ")):
        target_name = raw_text.split(" ", 1)[1].strip()
        target_key = target_name.lower()
        if not target_key or target_key not in birthdays:
            await message.answer("❌ Bunday ism ro‘yxatdan topilmadi.", reply_markup=admin_action_nav_menu())
            return
        removed = birthdays.pop(target_key)
        removed_name = removed.get("name") if isinstance(removed, dict) else target_name
        save_data(data)
        await state.clear()
        await message.answer(f"🗑 <b>{html.escape(removed_name)}</b> tug‘ilgan kuni ro‘yxatdan o‘chirildi.", reply_markup=main_menu("owner"), parse_mode="HTML")
        return

    if ":" not in raw_text:
        await message.answer("❌ Format noto‘g‘ri.", reply_markup=admin_action_nav_menu())
        return

    old_name_raw, new_part_raw = raw_text.split(":", 1)
    old_key = old_name_raw.strip().lower()
    if not old_key or old_key not in birthdays:
        await message.answer("❌ Eski ism topilmadi.", reply_markup=admin_action_nav_menu())
        return

    existing_entry = birthdays[old_key]
    existing_date = existing_entry.get("date") if isinstance(existing_entry, dict) else str(existing_entry)
    existing_name = existing_entry.get("name") if isinstance(existing_entry, dict) else old_name_raw.strip()
    existing_gender = existing_entry.get("gender") if isinstance(existing_entry, dict) else "o'g'il"
    existing_uid = existing_entry.get("user_id") if isinstance(existing_entry, dict) else None

    parts = [p.strip() for p in new_part_raw.split(",") if p.strip()]
    new_name = parts[0] if len(parts) >= 1 else existing_name
    new_date_str = parts[1] if len(parts) >= 2 else existing_date
    new_gender = _normalize_gender(parts[2]) if len(parts) >= 3 else existing_gender
    new_uid = _parse_optional_uid(parts[3]) if len(parts) >= 4 else existing_uid

    formatted_date = parse_birthday_date(new_date_str)
    if not formatted_date:
        await message.answer("❌ Sana noto‘g‘ri. <code>15-mart</code> yoki <code>KK.OO</code> ko‘rinishida yuboring:", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
        return

    birthdays.pop(old_key, None)
    updated_entry = {"name": new_name, "date": formatted_date, "gender": new_gender}
    if new_uid is not None:
        updated_entry["user_id"] = new_uid
    birthdays[new_name.lower()] = updated_entry
    save_data(data)

    await state.clear()
    display_date = format_birthday_uz(formatted_date)
    uid_note = f", ID: <code>{new_uid}</code>" if new_uid is not None else ""
    await message.answer(f"✅ Tug‘ilgan kun yangilandi: <b>{html.escape(new_name)}</b> — <b>{html.escape(display_date)}</b> ({new_gender}{uid_note})", reply_markup=main_menu("owner"), parse_mode="HTML")


@router.callback_query(F.data == "adm_broadcast")
async def cb_ask_broadcast(callback: CallbackQuery, state: FSMContext):
    if not is_staff(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_broadcast)
    await callback.message.answer(
        "📢 Barcha foydalanuvchilarga yuboriladigan <b>matn</b>, <b>rasm</b> yoki <b>PDF/hujjat</b> yuboring:",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_broadcast)
async def send_broadcast_message(message: Message, state: FSMContext, bot: Bot):
    if not is_staff(message.from_user.id):
        await state.clear()
        return

    caption = (message.caption or message.text or "").strip()
    photo_id = message.photo[-1].file_id if message.photo else None
    doc_id = message.document.file_id if message.document else None
    if not caption and not photo_id and not doc_id:
        await message.answer("Bo‘sh e’lon yuborib bo‘lmaydi.", reply_markup=admin_action_nav_menu())
        return

    await state.clear()
    data = load_data()
    users = dict(data.get("users", {}))

    header = '<b>📢 8-"B" sinf e’loni:</b>'
    full_text = f"{header}\n\n{html.escape(caption)}" if caption else header
    sent_count = 0
    failed_count = 0

    for uid_str, u_info in users.items():
        if isinstance(u_info, dict) and u_info.get("blocked"):
            continue
        try:
            uid_int = int(uid_str)
            if photo_id:
                await bot.send_photo(uid_int, photo_id, caption=full_text, parse_mode="HTML")
            elif doc_id:
                await bot.send_document(uid_int, doc_id, caption=full_text, parse_mode="HTML")
            else:
                await bot.send_message(uid_int, full_text, parse_mode="HTML")
            sent_count += 1
            await asyncio.sleep(0.05)
        except Exception:
            failed_count += 1

    await message.answer(
        f"✅ E’lon yuborildi.\n• Yetkazildi: <b>{sent_count}</b>\n• Yuborilmadi: <b>{failed_count}</b>",
        reply_markup=main_menu(get_user_role(message.from_user.id, data)),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_direct_msg")
async def cb_ask_direct_id(callback: CallbackQuery, state: FSMContext):
    if not is_staff(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_direct_id)
    await callback.message.answer("👤 Xabar yubormoqchi bo‘lgan odamning <b>Telegram ID</b> sini yuboring:", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_direct_id)
async def save_direct_id(message: Message, state: FSMContext):
    if not is_staff(message.from_user.id):
        await state.clear()
        return
    raw_id = (message.text or "").strip()
    if not raw_id.isdigit():
        await message.answer("❌ ID faqat raqamlardan iborat bo‘lishi kerak:", reply_markup=admin_action_nav_menu())
        return
    await state.update_data(direct_target_uid=int(raw_id))
    await state.set_state(BotStates.waiting_direct_text)
    await message.answer(f"✉️ <code>{raw_id}</code> ID ga yuboriladigan xabar matnini yozing:", reply_markup=admin_action_nav_menu(), parse_mode="HTML")


@router.message(BotStates.waiting_direct_text)
async def send_direct_message(message: Message, state: FSMContext, bot: Bot):
    if not is_staff(message.from_user.id):
        await state.clear()
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer("Bo‘sh xabar yuborib bo‘lmaydi.", reply_markup=admin_action_nav_menu())
        return
    state_data = await state.get_data()
    target_uid = state_data.get("direct_target_uid")
    await state.clear()
    role = get_user_role(message.from_user.id)
    try:
        await bot.send_message(int(target_uid), f"<b>📩 Admindan xabar:</b>\n\n{html.escape(text)}", parse_mode="HTML")
        await message.answer(f"✅ Xabar <code>{target_uid}</code> foydalanuvchiga yuborildi.", reply_markup=main_menu(role), parse_mode="HTML")
    except Exception:
        await message.answer(f"❌ <code>{target_uid}</code> ga xabar yuborib bo‘lmadi.", reply_markup=main_menu(role), parse_mode="HTML")


@router.callback_query(F.data.startswith("reply_to:"))
async def cb_start_reply(callback: CallbackQuery, state: FSMContext):
    if not is_staff(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    target_uid = callback.data.split(":", 1)[1]
    await state.set_state(BotStates.waiting_reply_text)
    await state.update_data(reply_target_uid=target_uid)
    await callback.message.answer(f"💬 <code>{target_uid}</code> foydalanuvchiga yuboriladigan javob matnini yozing:", reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_reply_text)
async def send_admin_reply(message: Message, state: FSMContext, bot: Bot):
    if not is_staff(message.from_user.id):
        await state.clear()
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer("Bo‘sh javob yuborib bo‘lmaydi.", reply_markup=admin_action_nav_menu())
        return
    state_data = await state.get_data()
    target_uid = state_data.get("reply_target_uid")
    await state.clear()
    role = get_user_role(message.from_user.id)
    try:
        await bot.send_message(int(target_uid), f"<b>📩 Admindan javob:</b>\n\n{html.escape(text)}", parse_mode="HTML")
        await message.answer("✅ Javob foydalanuvchiga yuborildi.", reply_markup=main_menu(role))
    except Exception:
        await message.answer("❌ Xabarni yuborib bo‘lmadi.")


def _days_until_birthday(mm_dd: str, today: date) -> int | None:
    normalized = parse_birthday_date(mm_dd or "")
    if not normalized:
        return None
    try:
        day_s, month_s = normalized.split(".", 1)
        b_day, b_month = int(day_s), int(month_s)
        target = date(today.year, b_month, b_day)
    except ValueError:
        return None
    if target < today:
        try:
            target = date(today.year + 1, b_month, b_day)
        except ValueError:
            target = date(today.year + 1, 2, 28)
    return (target - today).days


@router.message(F.text == "🎂 Tug‘ilgan kunlar")
async def show_birthdays(message: Message):
    data = load_data()
    birthdays = data.get("birthdays", {})
    today = today_tashkent()
    if not birthdays:
        await message.answer('<b>🎂 8-"B" tug‘ilgan kunlar taqvimi</b>\n\nHozircha tug‘ilgan kunlar kiritilmagan.', parse_mode="HTML")
        return

    upcoming = []
    for key, entry in birthdays.items():
        if isinstance(entry, dict):
            name, bdate = entry.get("name") or str(key), entry.get("date") or ""
        else:
            name, bdate = str(key), str(entry)
        days_left = _days_until_birthday(bdate, today)
        if days_left is not None:
            upcoming.append((days_left, name, bdate))

    upcoming.sort(key=lambda item: item[0])
    lines = ['<b>🎂 8-"B" tug‘ilgan kunlar taqvimi:</b>\n']
    for days_left, name, bdate in upcoming:
        note = "🎉 <b>Bugun!</b>" if days_left == 0 else ("ertaga" if days_left == 1 else f"{days_left} kun qoldi")
        lines.append(f"• <b>{html.escape(name)}</b> — <b>{html.escape(format_birthday_uz(bdate))}</b> ({note})")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(F.text == "📸 Instalar")
async def show_instagrams(message: Message):
    data = load_data()
    text = _format_instagrams_text(data)
    if os.path.exists(INSTA_LOGO_PATH):
        await message.answer_photo(FSInputFile(INSTA_LOGO_PATH), caption=text, reply_markup=_insta_menu(), parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=_insta_menu(), parse_mode="HTML", disable_web_page_preview=True)


@router.callback_query(F.data == "insta_add")
async def cb_insta_add(callback: CallbackQuery, state: FSMContext):
    data = load_data()
    uid = str(callback.from_user.id)
    entry = data.get("instagrams", {}).get(uid, {})
    _, max_allowed, remaining = _user_insta_limit_info(entry)
    if callback.from_user.id not in ADMIN_IDS and uid in data.get("instagrams", {}) and remaining <= 0:
        await callback.answer(f"Instagramni o‘zgartirish limiti tugadi (maksimum {max_allowed} marta).", show_alert=True)
        return
    limit_note = "Admin uchun limit cheklanmagan." if callback.from_user.id in ADMIN_IDS else f"Qolgan imkoniyat: <b>{remaining}</b> / <b>{max_allowed}</b> ta"
    await state.set_state(BotStates.waiting_insta_add)
    await callback.message.answer(f"📸 Instagram <b>@username</b> ni yuboring.\n{limit_note}", parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_insta_add)
async def save_insta_handle(message: Message, state: FSMContext):
    handle = _normalize_insta_handle(message.text or "")
    if not handle:
        await message.answer("❌ Noto‘g‘ri username. Masalan: <code>@ali_8b</code>", parse_mode="HTML")
        return

    data = load_data()
    uid = str(message.from_user.id)
    user_record = data.get("users", {}).get(uid, {})
    user_name = (user_record.get("name") if isinstance(user_record, dict) else None) or message.from_user.full_name or f"ID:{uid}"
    instas = data.setdefault("instagrams", {})
    existing = instas.get(uid, {})
    used_changes, max_allowed, remaining_before = _user_insta_limit_info(existing)
    extra_limit = int(existing.get("extra_limit", 0)) if isinstance(existing, dict) else 0
    is_update = uid in instas
    if message.from_user.id not in ADMIN_IDS and is_update and remaining_before <= 0:
        await state.clear()
        await message.answer(f"🚫 Instagramni o‘zgartirish limitiga yetdingiz (maksimum <b>{max_allowed}</b> marta).", reply_markup=main_menu(get_user_role(message.from_user.id, data)), parse_mode="HTML")
        return
    if message.from_user.id not in ADMIN_IDS and is_update:
        used_changes += 1
    instas[uid] = {"name": user_name, "username": handle, "changes_used": used_changes, "extra_limit": extra_limit, "updated_at": now_str()}
    save_data(data)

    await state.clear()
    role = get_user_role(message.from_user.id, data)
    note = "Admin uchun limit cheklanmagan." if message.from_user.id in ADMIN_IDS else f"ℹ️ Qolgan o‘zgartirish imkoniyati: <b>{_user_insta_limit_info(instas[uid])[2]}</b> / <b>{_user_insta_limit_info(instas[uid])[1]}</b> ta."
    await message.answer(f'✅ Sahifangiz saqlandi: <a href="https://www.instagram.com/{handle}/">@{html.escape(handle)}</a>\n{note}', reply_markup=main_menu(role), parse_mode="HTML", disable_web_page_preview=True)


@router.callback_query(F.data == "insta_remove")
async def cb_insta_remove(callback: CallbackQuery):
    data = load_data()
    uid = str(callback.from_user.id)
    instas = data.get("instagrams", {})
    if uid in instas:
        instas.pop(uid)
        save_data(data)
        await callback.message.answer("🗑 Instagram sahifangiz ro‘yxatdan o‘chirildi.", reply_markup=main_menu(get_user_role(callback.from_user.id, data)))
        await callback.answer("O‘chirildi")
    else:
        await callback.answer("Sizning sahifangiz ro‘yxatda yo‘q", show_alert=True)


@router.message(F.text == "❓ Yordam va qoidalar")
async def show_help(message: Message):
    help_text = (
        '<b>❓ 8-"B" sinf boti — qo‘llanma va qoidalar</b>\n\n'
        "<b>📌 Asosiy bo‘limlar:</b>\n"
        "• <b>📅 Dars jadvali</b> — bugungi, ertangi yoki hafta kunlari bo‘yicha dars va vaqtlar.\n"
        "• <b>🧹 Navbatchilik</b> — ertangi navbatchi guruh; eslatma har kuni <b>19:00</b> da boradi va tugma orqali tasdiqlanadi.\n"
        "• <b>🎂 Tug‘ilgan kunlar</b> — yaqinlashayotgan tug‘ilgan kunlar taqvimi.\n"
        "• <b>📸 Instalar</b> — sinfdoshlarning ochiq Instagram <code>@username</code> ro‘yxati.\n"
        "• <b>📊 So‘rovnomalar</b> — sinf ovoz berishlari (<b>24 soat</b> faol).\n"
        "• <b>✉️ Adminga murojaat</b> — shaxsiy savol yoki muammoni adminga yuborish.\n\n"
        "<b>⚙️ Foydali buyruqlar:</b>\n"
        "• <code>/start</code> — menyuni yangilash yoki kirishni tekshirish.\n"
        "• <code>/ism</code> — botdagi ismingizni o‘zgartirish (limit asosida).\n\n"
        "<b>📜 Qoidalar:</b>\n"
        "• Haqorat, spam yoki shaxsiy ma’lumot (jumladan parol) yozish taqiqlanadi.\n"
        "• Instagramga faqat o‘zingizning ochiq sahifangizni kiriting.\n"
        "• Navbatchilik eslatmasini ko‘rsangiz, vaqtida tasdiqlab qo‘ying."
    )
    await message.answer(help_text, parse_mode="HTML")


@router.callback_query(F.data.startswith("sched_quick:"))
async def show_quick_schedule(callback: CallbackQuery):
    mode = callback.data.split(":", 1)[1]
    target_date = today_tashkent() if mode == "today" else today_tashkent() + timedelta(days=1)
    weekday_idx = target_date.weekday()
    data = load_data()
    if weekday_idx == 6:
        label = "Bugun" if mode == "today" else "Ertaga"
        text = f'📅 <b>8-"B" • {label} (Yakshanba)</b>\n\n🎉 Dam olish kuni (dars yo‘q).'
    else:
        day = WEEKDAYS_UZ[weekday_idx]
        label = "Bugungi dars" if mode == "today" else "Ertangi dars"
        text = format_day_schedule_text(day, data, prefix_label=label)
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("sched_day:"))
async def show_day_schedule(callback: CallbackQuery):
    day = callback.data.split(":", 1)[1]
    data = load_data()
    await callback.message.answer(format_day_schedule_text(day, data), parse_mode="HTML")
    await callback.answer()


@router.message(F.text == "📅 Dars jadvali")
async def show_schedule_menu(message: Message):
    await message.answer('📅 <b>8-"B" sinf dars jadvali</b>\nKerakli kunni tanlang:', reply_markup=schedule_days_menu(), parse_mode="HTML")


@router.message(F.text == "🧹 Navbatchilik")
async def show_duties(message: Message):
    data = load_data()
    groups = normalize_duties_data(data.get("duties", []))
    await message.answer(format_tomorrow_duty_message(groups, data), parse_mode="HTML")


@router.message(F.text == "✉️ Adminga murojaat")
async def ask_anon_message(message: Message, state: FSMContext):
    await state.set_state(BotStates.waiting_anon_message)
    await message.answer("✉️ Adminga murojaat, taklif yoki savolingizni yozib yuboring:")


@router.message(BotStates.waiting_anon_message)
async def forward_anon_message(message: Message, state: FSMContext, bot: Bot):
    await state.clear()
    sender = message.from_user
    sender_id = sender.id
    data = load_data()
    user_info = data.get("users", {}).get(str(sender_id), {})
    saved_name = user_info.get("name") if isinstance(user_info, dict) else None
    display_name = saved_name or sender.full_name or f"ID:{sender_id}"
    reply_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💬 Javob yozish", callback_data=f"reply_to:{sender_id}")]])
    safe_text = html.escape(message.text or "")
    recipients = set(OWNER_IDS)
    if FORWARD_TO_ADMINS:
        recipients.update(get_admin_ids(data))
    for admin_id in recipients:
        u_rec = data.get("users", {}).get(str(admin_id), {})
        if isinstance(u_rec, dict) and u_rec.get("blocked"):
            continue
        try:
            await bot.send_message(admin_id, f"<b>📩 Yangi murojaat:</b>\n👤 Kimdan: <b>{html.escape(display_name)}</b> (<code>{sender_id}</code>)\n\n{safe_text}", reply_markup=reply_kb, parse_mode="HTML")
        except Exception:
            pass
    await message.answer("✅ Murojaatingiz adminga yuborildi.")


async def run_duty_reminder_once(bot: Bot, force: bool = False) -> dict:
    now = now_tashkent()
    if not force and not (now.hour == REMINDER_HOUR and now.minute == REMINDER_MINUTE):
        return {"status": "skipped", "reason": "not_scheduled_time"}

    today_key = now.strftime("%Y-%m-%d")
    tomorrow_key = (now.date() + timedelta(days=1)).strftime("%Y-%m-%d")
    data = load_data()
    sent_map = data.setdefault("duty_reminders_sent", {})
    if not force and sent_map.get(today_key):
        return {"status": "already_sent", "date": today_key}

    groups = normalize_duties_data(data.get("duties", []))
    reminder_info = get_tomorrow_duty_group(groups, now.date())
    sent_count = 0
    if reminder_info:
        group_num, members, effective_day_name = reminder_info
        member_keys = {m.strip().lower() for m in members if m.strip()}
        for uid_str, u_info in data.get("users", {}).items():
            if not isinstance(u_info, dict) or u_info.get("blocked"):
                continue
            u_name = (u_info.get("name") or "").strip().lower()
            if u_name and u_name in member_keys:
                try:
                    await bot.send_message(
                        int(uid_str),
                        f"🧹 <b>Eslatma!</b>\n\nSiz (<b>{group_num}-Guruh</b>) <b>{effective_day_name}</b> kuni navbatchisiz.\nErtaga navbatchilikka tayyor bo‘ling!",
                        reply_markup=duty_confirm_markup(tomorrow_key),
                        parse_mode="HTML",
                    )
                    sent_count += 1
                    await asyncio.sleep(0.05)
                except Exception:
                    pass
    sent_map[today_key] = True
    for k in list(sent_map.keys()):
        if k != today_key:
            sent_map.pop(k, None)
    save_data(data)
    return {"status": "sent", "date": today_key, "recipients": sent_count}


async def run_birthday_greeting_once(bot: Bot, force: bool = False) -> dict:
    now = now_tashkent()
    if not force and not (now.hour == BIRTHDAY_HOUR and now.minute == BIRTHDAY_MINUTE):
        return {"status": "skipped", "reason": "not_scheduled_time"}

    today_key = now.strftime("%Y-%m-%d")
    today_dm = now.strftime("%d.%m")
    data = load_data()
    sent_map = data.setdefault("birthday_greetings_sent", {})
    if not force and sent_map.get(today_key):
        return {"status": "already_sent", "date": today_key}

    celebrants = [
        (
            entry.get("name") or str(key),
            _normalize_gender(entry.get("gender")),
            format_birthday_uz(entry.get("date") or today_dm),
            _parse_optional_uid(str(entry.get("user_id") or "")),
        )
        for key, entry in data.get("birthdays", {}).items()
        if isinstance(entry, dict) and parse_birthday_date(entry.get("date") or "") == today_dm
    ]
    sent_count = 0
    if celebrants:
        blocks = ['🎂 <b>8-"B" sinf nomidan tabrik!</b>\n']
        for name, gender, bday_uz, _ in celebrants:
            safe_name = html.escape(name)
            safe_date = html.escape(bday_uz)
            if gender == "qiz":
                blocks.append(
                    f"🌸 Bugun (<b>{safe_date}</b>) 8-\"B\" sinfimizning go‘zal va iqtidorli qizi "
                    f"<b>{safe_name}</b>ning tug‘ilgan kuni! ✨"
                )
            else:
                blocks.append(
                    f"🎉 Bugun (<b>{safe_date}</b>) 8-\"B\" sinfimizning ishonchli va g‘ayratli o‘g‘loni "
                    f"<b>{safe_name}</b>ning tug‘ilgan kuni! 🚀"
                )
        greeting_text = "\n\n".join(blocks)
        for uid_str, u_info in data.get("users", {}).items():
            if isinstance(u_info, dict) and u_info.get("unlocked") and not u_info.get("blocked"):
                try:
                    await bot.send_message(int(uid_str), greeting_text, parse_mode="HTML")
                    sent_count += 1
                    await asyncio.sleep(0.05)
                except Exception:
                    pass
        for name, _, bday_uz, b_uid in celebrants:
            if b_uid is None:
                continue
            b_rec = data.get("users", {}).get(str(b_uid), {})
            if isinstance(b_rec, dict) and b_rec.get("blocked"):
                continue
            try:
                await bot.send_message(
                    b_uid,
                    f"🎁 Tug‘ilgan kuningiz muborak, <b>{html.escape(name)}</b>! Bugun (<b>{html.escape(bday_uz)}</b>) 8-\"B\" sinf sizni tabriklaydi! 🎉",
                    parse_mode="HTML",
                )
            except Exception:
                pass
    sent_map[today_key] = True
    for k in list(sent_map.keys()):
        if k != today_key:
            sent_map.pop(k, None)
    save_data(data)
    return {"status": "sent", "date": today_key, "recipients": sent_count}


async def run_poll_cleanup_once() -> dict:
    data = load_data()
    cleaned = _cleanup_expired_polls(data)
    if cleaned:
        save_data(data)
    return {"status": "ok", "cleaned": cleaned}


def _run_coro(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _authorized_cron() -> bool:
    if not CRON_SECRET:
        return True
    token = request.args.get("key") or request.headers.get("X-Cron-Secret") or ""
    return token == CRON_SECRET


def _authorized_webhook() -> bool:
    if not WEBHOOK_SECRET:
        return True
    header = request.headers.get("X-Telegram-Bot-Api-Secret-Token") or ""
    return hmac.compare_digest(header, WEBHOOK_SECRET)


app = Flask(__name__)
dp = Dispatcher()
dp.include_router(router)


@app.get("/")
def health():
    return jsonify({"status": "ok", "bot": "8-B class bot", "host": WEBHOOK_HOST, "tz": "Asia/Tashkent"})


@app.post(WEBHOOK_PATH)
def telegram_webhook():
    if not _authorized_webhook():
        return jsonify({"ok": False, "error": "invalid secret token"}), 403
    payload = request.get_json(force=True, silent=True)
    if not payload:
        return jsonify({"ok": False, "error": "empty payload"}), 400

    async def _process():
        bot = Bot(token=BOT_TOKEN)
        try:
            update = Update.model_validate(payload, context={"bot": bot})
            await dp.feed_update(bot, update)
        finally:
            await bot.session.close()

    _run_coro(_process())
    return jsonify({"ok": True})


@app.get("/set_webhook")
def set_webhook_route():
    if not _authorized_cron():
        return jsonify({"ok": False, "error": "unauthorized"}), 401
    url = f"{WEBHOOK_HOST}{WEBHOOK_PATH}"

    async def _set():
        bot = Bot(token=BOT_TOKEN)
        try:
            kwargs = {"secret_token": WEBHOOK_SECRET} if WEBHOOK_SECRET else {}
            await bot.set_webhook(url, **kwargs)
            await setup_bot_commands(bot)
            return await bot.get_webhook_info()
        finally:
            await bot.session.close()

    info = _run_coro(_set())
    return jsonify({"ok": True, "url": info.url, "pending_update_count": info.pending_update_count})


@app.get("/set_commands")
def set_commands_route():
    if not _authorized_cron():
        return jsonify({"ok": False, "error": "unauthorized"}), 401

    async def _cmds():
        bot = Bot(token=BOT_TOKEN)
        try:
            await setup_bot_commands(bot)
            return [c.model_dump() for c in await bot.get_my_commands(scope=BotCommandScopeDefault())]
        finally:
            await bot.session.close()

    return jsonify({"ok": True, "commands": _run_coro(_cmds())})


@app.get("/cron/tick")
def cron_tick():
    if not _authorized_cron():
        return jsonify({"ok": False, "error": "unauthorized"}), 401
    force = request.args.get("force") == "1"

    async def _tick():
        bot = Bot(token=BOT_TOKEN)
        try:
            duty_res = await run_duty_reminder_once(bot, force=force)
            bday_res = await run_birthday_greeting_once(bot, force=force)
            poll_res = await run_poll_cleanup_once()
            return {"duty": duty_res, "birthday": bday_res, "polls": poll_res}
        finally:
            await bot.session.close()

    return jsonify({"ok": True, "result": _run_coro(_tick())})
