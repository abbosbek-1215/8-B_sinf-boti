import asyncio
import json
import os
import time
from datetime import date, datetime, timedelta
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

BOT_TOKEN = "9103961374:AAGiyab0KMpd6vYD3o7jx3wN0A9q2oQu2bU"
ADMIN_IDS = {8789872571}
CLASS_PASSWORD = "2027"
DATA_FILE = "class_data.json"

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
    "students": [
        "Ali", "Vali", "Madina", "Jasur",
        "Dilnoza", "Sardor", "Aziza", "Bekzod",
    ],
    "birthdays": {},
}

NUM_EMOJIS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣"]


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_data() -> dict:
    if not os.path.exists(DATA_FILE):
        save_data(DEFAULT_DATA)
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("users", {})
    data.setdefault("lesson_times", DEFAULT_DATA["lesson_times"])
    data["schedule"] = {day: list(lessons) for day, lessons in DEFAULT_DATA["schedule"].items()}
    data["duties"] = []
    data.setdefault("students", [])
    data.setdefault("birthdays", {})
    save_data(data)
    return data


def save_data(data: dict) -> None:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def is_user_unlocked(uid: int, db: dict) -> bool:
    if uid in ADMIN_IDS:
        return True
    record = db.get("users", {}).get(str(uid), {})
    return isinstance(record, dict) and bool(record.get("unlocked"))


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
        record["name"] = record.get("name") or fallback_name
        record["last_seen"] = now_str()
        record["messages_count"] = int(record.get("messages_count", 0)) + 1
        if user.id in ADMIN_IDS:
            record["unlocked"] = True
        db["users"][uid] = record
        save_data(db)

        state: FSMContext | None = data_ctx.get("state")
        current_state = await state.get_state() if state else None

        is_start_cmd = isinstance(event, Message) and (event.text or "").strip().startswith("/start")
        if not is_user_unlocked(user.id, db) and not is_start_cmd and current_state != BotStates.waiting_password.state:
            if state:
                await state.set_state(BotStates.waiting_password)
            if isinstance(event, Message):
                await event.answer(
                    "🔒 Bot faqat 8-\"B\" sinf o‘quvchilari uchun.\n"
                    "Kirish uchun <b>parolni</b> yuboring:",
                    reply_markup=ReplyKeyboardRemove(),
                    parse_mode="HTML",
                )
            elif isinstance(event, CallbackQuery):
                await event.answer("Avval parolni kiriting!", show_alert=True)
            return

        return await handler(event, data_ctx)


class BotStates(StatesGroup):
    waiting_password = State()
    waiting_name = State()
    waiting_anon_message = State()
    waiting_schedule_edit = State()
    waiting_broadcast = State()
    waiting_duties_edit = State()
    waiting_reply_text = State()
    waiting_birthday_edit = State()
    waiting_birthday_manage = State()
    waiting_direct_id = State()
    waiting_direct_text = State()


def main_menu() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="📅 Dars jadvali"), KeyboardButton(text="🧹 Navbatchilik")],
        [KeyboardButton(text="🎂 Tug‘ilgan kunlar"), KeyboardButton(text="✉️ Adminga murojaat")],
        [KeyboardButton(text="❓ Yordam")],
    ]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def schedule_days_menu() -> InlineKeyboardMarkup:
    days = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba"]
    return InlineKeyboardMarkup(
        inline_keyboard=[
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


def hidden_admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Statistika va faollik", callback_data="adm_stats"),
                InlineKeyboardButton(text="🛠 Jadvalni kiritish", callback_data="adm_schedule"),
            ],
            [
                InlineKeyboardButton(text="🧹 Navbatchilarni tahrirlash", callback_data="adm_duties"),
                InlineKeyboardButton(text="🎂 Tug‘ilgan kunlarni qo‘shish", callback_data="adm_birthday"),
            ],
            [
                InlineKeyboardButton(text="✏️ Tug‘ilgan kunlarni tahrirlash", callback_data="adm_birthday_edit"),
                InlineKeyboardButton(text="📢 Xabar yuborish", callback_data="adm_broadcast"),
            ],
            [
                InlineKeyboardButton(text="👤 ID orqali xabar", callback_data="adm_direct_msg"),
                InlineKeyboardButton(text="❌ Yopish", callback_data="adm_close"),
            ],
        ]
    )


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


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    data = load_data()
    uid = str(message.from_user.id)
    user_info = data["users"].get(uid, {})

    if not is_user_unlocked(message.from_user.id, data):
        await state.set_state(BotStates.waiting_password)
        await message.answer(
            "🔒 <b>8-\"B\" sinf botiga xush kelibsiz!</b>\n\n"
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
    await message.answer(
        f"Xush kelibsiz, <b>{name}</b>! 8-\"B\" sinf menyusi:",
        reply_markup=main_menu(),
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
    record["last_seen"] = now_str()
    data["users"][uid] = record
    save_data(data)

    if not record.get("name_registered"):
        await state.set_state(BotStates.waiting_name)
        await message.answer(
            "✅ Parol tasdiqlandi! Davom etish uchun <b>ismingizni</b> yozib yuboring:",
            reply_markup=ReplyKeyboardRemove(),
            parse_mode="HTML",
        )
        return

    await state.clear()
    await message.answer(
        f"✅ Xush kelibsiz, <b>{record['name']}</b>! 8-\"B\" sinf menyusi:",
        reply_markup=main_menu(),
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
    record["name"] = name
    record["name_registered"] = True
    record["unlocked"] = True
    record["last_seen"] = now_str()
    data["users"][uid] = record

    if name not in data["students"]:
        data["students"].append(name)
    save_data(data)

    await state.clear()
    await message.answer(
        f"✅ Rahmat, <b>{name}</b>! Ismingiz saqlandi.",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.message(Command("admin"))
async def open_hidden_admin(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await state.clear()
    await message.answer(
        "🕵️‍♂️ <b>Yashirin admin panel</b>\nKerakli bo‘limni tanlang:",
        reply_markup=hidden_admin_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_back")
async def back_to_hidden_admin(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.clear()
    await callback.message.edit_text(
        "🕵️‍♂️ <b>Yashirin admin panel</b>\nKerakli bo‘limni tanlang:",
        reply_markup=hidden_admin_menu(),
        parse_mode="HTML",
    )
    await callback.answer("Orqaga qaytdi")


@router.callback_query(F.data == "adm_cancel_close")
async def cancel_and_close_admin(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.clear()
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.message.answer("Bekor qilindi.", reply_markup=main_menu())
    await callback.answer("Yopildi")


@router.callback_query(F.data == "adm_close")
async def close_hidden_admin(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.clear()
    await callback.message.delete()
    await callback.answer("Yopildi")


@router.callback_query(F.data == "adm_stats")
async def show_admin_stats(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return

    data = load_data()
    users = data.get("users", {})
    total_users = len(users)
    now = datetime.now()
    active_24h = 0
    lines = [f"<b>📊 Bot statistikasi</b>\nJami foydalanuvchilar: <b>{total_users}</b>\n"]

    for uid, info in users.items():
        if isinstance(info, str):
            info = {"name": info, "last_seen": "Noma’lum", "messages_count": 0}
        name = info.get("name") or f"ID:{uid}"
        last_seen_str = info.get("last_seen") or "Noma’lum"
        msg_count = info.get("messages_count", 0)
        lock_badge = "🔓" if info.get("unlocked") else "🔒"

        status = "⚪️ Noaniq"
        try:
            last_dt = datetime.strptime(last_seen_str, "%Y-%m-%d %H:%M:%S")
            diff = now - last_dt
            if diff <= timedelta(hours=24):
                status = "🟢 Faol (24s)"
                active_24h += 1
            elif diff <= timedelta(days=7):
                status = "🟡 Shu hafta"
            else:
                status = "🔴 Uzoq vaqt"
        except ValueError:
            pass

        lines.append(
            f"{status} {lock_badge} — <b>{name}</b> (<code>{uid}</code>)\n"
            f"   Oxirgi yozgan: <code>{last_seen_str}</code> | Xabarlar: <b>{msg_count}</b>"
        )

    lines.insert(1, f"So‘nggi 24 soatda faol: <b>{active_24h}</b>\n")
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "adm_schedule")
async def cb_ask_schedule(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_schedule_edit)
    await callback.message.answer(
        "Qaysi kun va qanday darslarni kiritmoqchisiz? Shu ko‘rinishda yuboring:\n"
        "<code>Kun: 1-dars, 2-dars, 3-dars, 4-dars</code>\n\n"
        "Masalan:\n<code>Dushanba: Matematika, Ona tili, Ingliz tili, Tarix</code>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_schedule_edit)
async def save_schedule_edit(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if ":" not in text:
        await message.answer(
            "Format noto‘g‘ri. <code>Kun: Dars1, Dars2, Dars3</code> ko‘rinishida yuboring.",
            reply_markup=admin_action_nav_menu(),
            parse_mode="HTML",
        )
        return

    day_raw, lessons_raw = text.split(":", 1)
    day = day_raw.strip().capitalize()
    lessons = [item.strip() for item in lessons_raw.split(",") if item.strip()]

    if not day or not lessons:
        await message.answer(
            "Kun yoki darslar bo‘sh bo‘lmasligi kerak. Qaytadan kiriting.",
            reply_markup=admin_action_nav_menu(),
        )
        return

    data = load_data()
    data["schedule"][day] = lessons
    DEFAULT_DATA["schedule"][day] = lessons
    save_data(data)

    await state.clear()
    await message.answer(
        f"✅ <b>{day}</b> dars jadvali yangilandi:\n" + ", ".join(lessons),
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_duties")
async def cb_ask_duties(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_duties_edit)
    await callback.message.answer(
        "Hozir navbatchilar ro‘yxati bo‘sh.\n"
        "Yangi ro‘yxat kiritmoqchi bo‘lsangiz, ismlarni vergul bilan yuboring:",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_duties_edit)
async def save_duties_edit(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    names = [item.strip() for item in (message.text or "").split(",") if item.strip()]
    if not names:
        await message.answer("Kamida bitta ism kiriting:", reply_markup=admin_action_nav_menu())
        return

    data = load_data()
    data["duties"] = names
    save_data(data)

    await state.clear()
    await message.answer(
        "✅ Navbatchilar ro‘yxati yangilandi:\n" + "\n".join(f"{i+1}. {n}" for i, n in enumerate(names)),
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_birthday")
async def cb_ask_birthday(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_birthday_edit)
    await callback.message.answer(
        "Sinfdoshning ismi va tug‘ilgan kunini shu ko‘rinishda yuboring:\n"
        "<code>Ism: KK.OO</code>\n\n"
        "Masalan:\n<code>Madina: 25.12</code>",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_birthday_edit)
async def save_admin_birthday(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return

    text = (message.text or "").strip()
    if ":" not in text:
        await message.answer(
            "Format noto‘g‘ri. <code>Ism: KK.OO</code> ko‘rinishida yuboring (masalan: <code>Madina: 25.12</code>):",
            reply_markup=admin_action_nav_menu(),
            parse_mode="HTML",
        )
        return

    name_raw, date_raw = text.split(":", 1)
    name = name_raw.strip()
    raw_date = date_raw.strip()

    if len(name) < 2:
        await message.answer(
            "Ism kamida 2 harfdan iborat bo‘lishi kerak. Qaytadan kiriting:",
            reply_markup=admin_action_nav_menu(),
        )
        return

    try:
        parsed = datetime.strptime(raw_date, "%d.%m")
        formatted = parsed.strftime("%d.%m")
    except ValueError:
        await message.answer(
            "Sana noto‘g‘ri. <code>KK.OO</code> ko‘rinishida yuboring (masalan: <code>25.12</code>):",
            reply_markup=admin_action_nav_menu(),
            parse_mode="HTML",
        )
        return

    data = load_data()
    birthdays = data.setdefault("birthdays", {})
    key = name.lower()
    birthdays[key] = {"name": name, "date": formatted}
    save_data(data)

    await state.clear()
    await message.answer(
        f"✅ <b>{name}</b> tug‘ilgan kuni (<code>{formatted}</code>) taqvimga qo‘shildi.",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_birthday_edit")
async def cb_ask_birthday_manage(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return

    data = load_data()
    birthdays = data.get("birthdays", {})

    if not birthdays:
        await callback.message.answer(
            "✏️ <b>Tug‘ilgan kunlarni tahrirlash</b>\n\n"
            "Hozircha saqlangan tug‘ilgan kunlar yo‘q.",
            reply_markup=admin_action_nav_menu(),
            parse_mode="HTML",
        )
        await callback.answer()
        return

    lines = ["✏️ <b>Tug‘ilgan kunlarni tahrirlash</b>\n\nHozirgi ro‘yxat:"]
    for idx, (key, entry) in enumerate(birthdays.items(), start=1):
        if isinstance(entry, dict):
            b_name = entry.get("name") or str(key)
            b_date = entry.get("date") or ""
        else:
            b_name = str(key)
            b_date = str(entry)
        lines.append(f"{idx}. <b>{b_name}</b> — <code>{b_date}</code>")

    lines.append(
        "\n<b>To‘g‘rilash uchun yuboring:</b>\n"
        "• Ism/sanani o‘zgartirish: <code>Eski ism: Yangi ism, KK.OO</code>\n"
        "  (masalan: <code>Madina: Madinabonu, 25.12</code>)\n"
        "• O‘chirish uchun: <code>ochirish Ism</code>\n"
        "  (masalan: <code>ochirish Madina</code>)"
    )

    await state.set_state(BotStates.waiting_birthday_manage)
    await callback.message.answer("\n".join(lines), reply_markup=admin_action_nav_menu(), parse_mode="HTML")
    await callback.answer()


@router.message(BotStates.waiting_birthday_manage)
async def process_birthday_manage(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return

    raw_text = (message.text or "").strip()
    data = load_data()
    birthdays = data.setdefault("birthdays", {})

    lower_text = raw_text.lower()
    if lower_text.startswith("ochirish ") or lower_text.startswith("o‘chirish ") or lower_text.startswith("o'chirish "):
        parts = raw_text.split(" ", 1)
        target_name = parts[1].strip() if len(parts) > 1 else ""
        target_key = target_name.lower()
        if not target_key or target_key not in birthdays:
            await message.answer(
                "❌ Bunday ism ro‘yxatdan topilmadi. Qaytadan <code>ochirish Ism</code> deb yuboring:",
                reply_markup=admin_action_nav_menu(),
                parse_mode="HTML",
            )
            return

        removed = birthdays.pop(target_key)
        removed_name = removed.get("name") if isinstance(removed, dict) else target_name
        save_data(data)
        await state.clear()
        await message.answer(
            f"🗑 <b>{removed_name}</b> tug‘ilgan kuni ro‘yxatdan o‘chirildi.",
            reply_markup=main_menu(),
            parse_mode="HTML",
        )
        return

    if ":" not in raw_text:
        await message.answer(
            "❌ Format noto‘g‘ri.\n"
            "O‘zgartirish uchun: <code>Eski ism: Yangi ism, KK.OO</code>\n"
            "O‘chirish uchun: <code>ochirish Ism</code>",
            reply_markup=admin_action_nav_menu(),
            parse_mode="HTML",
        )
        return

    old_name_raw, new_part_raw = raw_text.split(":", 1)
    old_key = old_name_raw.strip().lower()
    if not old_key or old_key not in birthdays:
        await message.answer(
            "❌ Eski ism topilmadi. Ro‘yxatdagi ismni aniq kiriting:",
            reply_markup=admin_action_nav_menu(),
        )
        return

    existing_entry = birthdays[old_key]
    existing_date = existing_entry.get("date") if isinstance(existing_entry, dict) else str(existing_entry)
    existing_name = existing_entry.get("name") if isinstance(existing_entry, dict) else old_name_raw.strip()

    new_part = new_part_raw.strip()
    if "," in new_part:
        new_name_raw, new_date_raw = new_part.split(",", 1)
        new_name = new_name_raw.strip()
        new_date_str = new_date_raw.strip()
    else:
        # Agar faqat yangi sana yozilsa, ism o‘zgarishsiz qoladi; aks holda yangi ism deb olinadi
        try:
            datetime.strptime(new_part, "%d.%m")
            new_name = existing_name
            new_date_str = new_part
        except ValueError:
            new_name = new_part
            new_date_str = existing_date

    if len(new_name) < 2:
        await message.answer(
            "❌ Yangi ism kamida 2 harfdan iborat bo‘lishi kerak. Qaytadan kiriting:",
            reply_markup=admin_action_nav_menu(),
        )
        return

    try:
        parsed = datetime.strptime(new_date_str, "%d.%m")
        formatted_date = parsed.strftime("%d.%m")
    except ValueError:
        await message.answer(
            "❌ Sana noto‘g‘ri. <code>KK.OO</code> ko‘rinishida yuboring (masalan: <code>25.12</code>):",
            reply_markup=admin_action_nav_menu(),
            parse_mode="HTML",
        )
        return

    birthdays.pop(old_key, None)
    birthdays[new_name.lower()] = {"name": new_name, "date": formatted_date}
    save_data(data)

    await state.clear()
    await message.answer(
        f"✅ Tug‘ilgan kun yangilandi: <b>{new_name}</b> — <code>{formatted_date}</code>",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_broadcast")
async def cb_ask_broadcast(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_broadcast)
    await callback.message.answer(
        "📢 Barcha foydalanuvchilarga yuboriladigan xabar matnini yozing:",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_broadcast)
async def send_broadcast_message(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return

    text = (message.text or "").strip()
    if not text:
        await message.answer("Bo‘sh xabar yuborib bo‘lmaydi. Matn kiriting:", reply_markup=admin_action_nav_menu())
        return

    await state.clear()
    data = load_data()
    users = data.get("users", {})

    sent_count = 0
    failed_count = 0

    for uid_str in users:
        try:
            await bot.send_message(
                int(uid_str),
                f"<b>📢 8-\"B\" sinf e’loni:</b>\n\n{text}",
                parse_mode="HTML",
            )
            sent_count += 1
            await asyncio.sleep(0.05)
        except Exception:
            failed_count += 1

    await message.answer(
        f"✅ Xabar yuborish yakunlandi.\n"
        f"• Yetkazildi: <b>{sent_count}</b> ta foydalanuvchiga\n"
        f"• Yuborilmadi: <b>{failed_count}</b> ta",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm_direct_msg")
async def cb_ask_direct_id(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.set_state(BotStates.waiting_direct_id)
    await callback.message.answer(
        "👤 Xabar yubormoqchi bo‘lgan odamning <b>Telegram ID</b> sini yuboring:",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_direct_id)
async def save_direct_id(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    raw_id = (message.text or "").strip()
    if not raw_id.isdigit():
        await message.answer(
            "❌ ID faqat raqamlardan iborat bo‘lishi kerak. Qaytadan kiriting:",
            reply_markup=admin_action_nav_menu(),
        )
        return

    await state.update_data(direct_target_uid=int(raw_id))
    await state.set_state(BotStates.waiting_direct_text)
    await message.answer(
        f"✉️ <code>{raw_id}</code> ID ga yuboriladigan xabar matnini yozing:",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )


@router.message(BotStates.waiting_direct_text)
async def send_direct_message(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer("Bo‘sh xabar yuborib bo‘lmaydi. Matn kiriting:", reply_markup=admin_action_nav_menu())
        return

    state_data = await state.get_data()
    target_uid = state_data.get("direct_target_uid")
    await state.clear()

    if not target_uid:
        await message.answer("❌ ID topilmadi. Qaytadan urinib ko‘ring.", reply_markup=main_menu())
        return

    try:
        await bot.send_message(
            int(target_uid),
            f"<b>📩 Admindan xabar:</b>\n\n{text}",
            parse_mode="HTML",
        )
        await message.answer(
            f"✅ Xabar <code>{target_uid}</code> foydalanuvchiga yuborildi.",
            reply_markup=main_menu(),
            parse_mode="HTML",
        )
    except Exception:
        await message.answer(
            f"❌ <code>{target_uid}</code> ga xabar yuborib bo‘lmadi (ID noto‘g‘ri yoki foydalanuvchi botni bloklagan).",
            reply_markup=main_menu(),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("reply_to:"))
async def cb_start_reply(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    target_uid = callback.data.split(":", 1)[1]
    await state.set_state(BotStates.waiting_reply_text)
    await state.update_data(reply_target_uid=target_uid)
    await callback.message.answer(
        f"💬 <code>{target_uid}</code> foydalanuvchiga yuboriladigan javob matnini yozing:",
        reply_markup=admin_action_nav_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(BotStates.waiting_reply_text)
async def send_admin_reply(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer("Bo‘sh javob yuborib bo‘lmaydi. Matn kiriting:", reply_markup=admin_action_nav_menu())
        return

    state_data = await state.get_data()
    target_uid = state_data.get("reply_target_uid")
    await state.clear()

    if not target_uid:
        await message.answer("Javob yuboriladigan foydalanuvchi topilmadi.")
        return

    try:
        await bot.send_message(
            int(target_uid),
            f"<b>📩 Admindan javob:</b>\n\n{text}",
            parse_mode="HTML",
        )
        await message.answer("✅ Javob foydalanuvchiga yuborildi.", reply_markup=main_menu())
    except Exception:
        await message.answer("❌ Xabarni yuborib bo‘lmadi (foydalanuvchi botni bloklagan bo‘lishi mumkin).")


def _days_until_birthday(mm_dd: str, today: date) -> int | None:
    try:
        day_s, month_s = mm_dd.split(".", 1)
        b_day = int(day_s)
        b_month = int(month_s)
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
    today = date.today()

    if not birthdays:
        await message.answer(
            "<b>🎂 8-\"B\" tug‘ilgan kunlar taqvimi</b>\n\n"
            "Hozircha tug‘ilgan kunlar kiritilmagan.",
            parse_mode="HTML",
        )
        return

    upcoming = []
    for key, entry in birthdays.items():
        if isinstance(entry, dict):
            name = entry.get("name") or str(key)
            bdate = entry.get("date") or ""
        else:
            name = str(key)
            bdate = str(entry)

        days_left = _days_until_birthday(bdate, today)
        if days_left is not None:
            upcoming.append((days_left, name, bdate))

    upcoming.sort(key=lambda item: item[0])
    lines = ["<b>🎂 8-\"B\" tug‘ilgan kunlar taqvimi:</b>\n"]
    for days_left, name, bdate in upcoming:
        if days_left == 0:
            note = "🎉 <b>Bugun!</b>"
        elif days_left == 1:
            note = "ertaga"
        else:
            note = f"{days_left} kun qoldi"
        lines.append(f"• <b>{name}</b> — <code>{bdate}</code> ({note})")

    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(F.text == "❓ Yordam")
async def show_help(message: Message):
    help_text = (
        "<b>❓ 8-\"B\" sinf botidan foydalanish qo‘llanmasi</b>\n\n"
        "Bu bot sinf kundalik ishlarini osonlashtirish uchun yaratilgan. "
        "Quyida har bir tugma qanday ishlashi va nima qilib berishi yozilgan:\n\n"
        "• <b>📅 Dars jadvali</b> — Kerakli kunni tanlab, o‘sha kundagi darslarni tartib raqami va "
        "<b>vaqti</b> (masalan, <code>08:15 - 09:00</code>) bilan ko‘rsatadi.\n"
        "• <b>🧹 Navbatchilik</b> — Guruhni navbatchilikka qo‘shish bo‘yicha ma’lumot beradi.\n"
        "• <b>🎂 Tug‘ilgan kunlar</b> — Sinfdoshlar tug‘ilgan kunlarini yaqinlashish tartibida ko‘rsatadi.\n"
        "• <b>✉️ Adminga murojaat</b> — Adminga murojaat, taklif yoki savol yuborish imkonini beradi.\n\n"
        "<b>Qanday ishlaydi?</b>\n"
        "1. <code>/start</code> bosib parol va ismingizni kiriting — bot sizni eslab qoladi.\n"
        "2. Pastdagi tugmalardan keraklisini bosing va ko‘rsatilgan so‘rovga javob yozing.\n"
        "3. Agar biror tugmani bosib, fikringizdan qaytsangiz, <code>/start</code> yozib menyuni yangilashingiz mumkin."
    )
    await message.answer(help_text, parse_mode="HTML")


@router.message(F.text == "📅 Dars jadvali")
async def ask_schedule_day(message: Message):
    await message.answer(
        "📅 <b>8-\"B\" sinf dars jadvali</b>\n"
        "Qaysi kunni ko‘rmoqchisiz? Pastdan kunni tanlang:",
        reply_markup=schedule_days_menu(),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("sched_day:"))
async def show_day_schedule(callback: CallbackQuery):
    day = callback.data.split(":", 1)[1]
    data = load_data()
    times = data.get("lesson_times", DEFAULT_DATA["lesson_times"])
    schedule = data.get("schedule", {})
    lessons = schedule.get(day, [])

    if not lessons:
        text = f"📅 <b>8-\"B\" • {day}</b>\n\n▫️ Darslar kiritilmagan."
    elif len(lessons) == 1 and lessons[0].lower() == "bayram kuni":
        text = f"📅 <b>8-\"B\" • {day}</b>\n\n🎉 <b>Bayram kuni</b>"
    else:
        header = f"📅 <b>8-\"B\" • {day}</b>  <i>({len(lessons)} soat)</i>\n━━━━━━━━━━━━━━━━━━━━"
        blocks = [header]
        for idx, lesson in enumerate(lessons):
            num_badge = NUM_EMOJIS[idx] if idx < len(NUM_EMOJIS) else f"<b>{idx + 1}.</b>"
            time_range = times[idx] if idx < len(times) else "Vaqt yo‘q"
            blocks.append(f"{num_badge} <b>{lesson}</b>\n     🕒 <code>{time_range}</code>")
        text = "\n\n".join(blocks)

    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.message(F.text == "🧹 Navbatchilik")
async def show_duties(message: Message):
    await message.answer(
        "<b>🧹 Navbatchilik</b>\n\n"
        "Guruhingizni qo‘shmoqchimisiz? Buning uchun adminga yozing.",
        parse_mode="HTML",
    )


@router.message(F.text == "✉️ Adminga murojaat")
async def ask_anon_message(message: Message, state: FSMContext):
    await state.set_state(BotStates.waiting_anon_message)
    await message.answer(
        "✉️ Adminga murojaat, taklif yoki savolingizni yozib yuboring:"
    )


@router.message(BotStates.waiting_anon_message)
async def forward_anon_message(message: Message, state: FSMContext, bot: Bot):
    await state.clear()
    sender_id = message.from_user.id
    reply_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💬 Javob yozish", callback_data=f"reply_to:{sender_id}")]
        ]
    )
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(
                admin_id,
                f"<b>📩 Yangi murojaat:</b>\n\n{message.text}",
                reply_markup=reply_kb,
                parse_mode="HTML",
            )
        except Exception:
            pass
    await message.answer("✅ Murojaatingiz adminga yuborildi.")


async def main():
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    while True:
        try:
            asyncio.run(main())
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"Xatolik yuz berdi: {e}. 3 soniyadan keyin qayta ishga tushadi...")
            time.sleep(3)