import re
import json
import os
import unicodedata
from datetime import datetime, timedelta
from telegram import ChatPermissions, Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    filters, ContextTypes
)

# ===== ENV =====
API_TOKEN = os.environ.get("API_TOKEN")
OWNER_ID = int(os.environ.get("OWNER_ID", "0"))

MAX_WORD_LEN = 80
MUTE_SECONDS = 600
LOG_FILE = "violations.json"
ADMINS_FILE = "admins.json"
# ================

if not API_TOKEN:
    raise SystemExit("Не задана переменная окружения API_TOKEN")
if OWNER_ID == 0:
    raise SystemExit("Не задана переменная окружения OWNER_ID")

HELP_TEXT = (
    "Анти-буг v1.1\n"
    "Анти бугульма бот, эксклжзивно созданный для чатов которым не нужна бугульма\n"
    "Изначально созданно для чата https://t.me/dou_ubleee\n"
    "От @owuum\n"
    "Замутило просто так? Напиши мне"
)

# ---------- ТАБЛИЦЫ ЗАМЕН ----------

LAT_TO_CYR = str.maketrans({
    "a": "а", "b": "б", "c": "с", "e": "е", "h": "н", "k": "к",
    "m": "м", "o": "о", "p": "р", "r": "р", "t": "т", "x": "х",
    "y": "у", "u": "у", "g": "г", "l": "л", "i": "и", "j": "й",
    "s": "с", "d": "д", "v": "в", "w": "в", "z": "з", "f": "ф",
    "A": "А", "B": "Б", "C": "С", "E": "Е", "H": "Н", "K": "К",
    "M": "М", "O": "О", "P": "Р", "R": "Р", "T": "Т", "X": "Х",
    "Y": "У", "U": "У", "G": "Г", "L": "Л", "I": "И", "J": "Й",
    "S": "С", "D": "Д", "V": "В", "W": "В", "Z": "З", "F": "Ф",
})

GREEK_TO_CYR = str.maketrans({
    "α": "а", "β": "б", "γ": "г", "δ": "д", "ε": "е", "ζ": "з",
    "η": "н", "θ": "о", "ι": "и", "κ": "к", "λ": "л", "μ": "м",
    "ν": "в", "ξ": "к", "ο": "о", "π": "п", "ρ": "р", "σ": "с",
    "τ": "т", "υ": "у", "φ": "ф", "χ": "х", "ψ": "п", "ω": "о",
})

CYR_HOMOGLYPHS = str.maketrans({
    "ё": "е", "0": "о", "1": "л", "3": "з", "4": "ч", "6": "б",
    "8": "в", "9": "д", "@": "а", "$": "с",
})

TARGET = "бугульма"
TARGET_SET = set(TARGET)
TARGET_SKELETON = "бглм"
PATTERN = re.compile(r"бугульм[а-яё]*", re.IGNORECASE)

SAFE_WORDS = {
    "булка", "бумага", "бутылка", "буква", "бублик", "бугор",
    "гульба", "гулька", "гульнуть", "буг", "бугага",
}


# ---------- НОРМАЛИЗАЦИЯ ----------

def collapse_repeats(text: str) -> str:
    return re.sub(r"(.)\1+", r"\1", text)


def strip_diacritics(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(c)
    )


def normalize(text: str) -> str:
    t = text.lower()
    t = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f]", "", t)
    t = unicodedata.normalize("NFKC", t)
    t = strip_diacritics(t)
    t = re.sub(r"bugul+ma", "бугульма", t)
    t = t.translate(GREEK_TO_CYR)
    t = t.translate(LAT_TO_CYR)
    t = t.translate(CYR_HOMOGLYPHS)
    t = collapse_repeats(t)
    return t


def levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def is_anagram(word: str) -> bool:
    return len(word) == len(TARGET) and sorted(word) == sorted(TARGET)


def is_bugulma(norm_text: str) -> bool:
    if PATTERN.search(norm_text):
        return True
    letters_only = re.sub(r"[^а-я]", "", norm_text)
    letters_only = collapse_repeats(letters_only)
    if "бугульм" in letters_only:
        return True
    words = re.findall(r"[а-я]+", norm_text)
    for w in words:
        if w in SAFE_WORDS:
            continue
        if len(w) < 5 or len(w) > 15:
            continue
        if levenshtein(w, TARGET) <= 2:
            return True
        if is_anagram(w):
            return True
        skeleton = re.sub(r"[аеёиоуыэюяьъ]", "", w)
        if skeleton == TARGET_SKELETON:
            return True
        if 7 <= len(w) <= 10:
            common = sum(1 for c in w if c in TARGET_SET)
            if common >= 6 and abs(len(w) - len(TARGET)) <= 2:
                return True
    return False


# ---------- ФАЙЛЫ ----------

def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_log() -> list:
    return load_json(LOG_FILE, [])


def save_log(data: list) -> None:
    save_json(LOG_FILE, data)


def load_admins() -> dict:
    """{chat_id_str: [user_id, ...]}"""
    return load_json(ADMINS_FILE, {})


def save_admins(data: dict) -> None:
    save_json(ADMINS_FILE, data)


# ---------- ПРАВА ----------

def is_bot_owner(user_id: int) -> bool:
    return user_id == OWNER_ID


async def is_chat_creator(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    """Проверяем, что юзер — создатель чата."""
    chat_id = update.effective_chat.id
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status == "creator"
    except Exception:
        return False


def is_bot_admin(chat_id: int, user_id: int) -> bool:
    admins = load_admins()
    return user_id in admins.get(str(chat_id), [])


async def can_manage(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    """Владелец бота ИЛИ создатель чата ИЛИ назначенный админ бота."""
    if is_bot_owner(user_id):
        return True
    if await is_chat_creator(update, context, user_id):
        return True
    if is_bot_admin(update.effective_chat.id, user_id):
        return True
    return False


# ---------- HELP ----------

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(HELP_TEXT)


# ---------- АДМИН-ПАНЕЛЬ (только OWNER) ----------

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_bot_owner(update.effective_user.id):
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 Список нарушителей", callback_data="viol_list")],
        [InlineKeyboardButton("🔓 Размутить всех", callback_data="unmute_all")],
        [InlineKeyboardButton("🗑 Очистить лог", callback_data="clear_log")],
    ])
    await update.message.reply_text(
        "🛠 Админ-панель Анти-буг v1.1\nДоступ только для владельца бота.",
        reply_markup=kb,
    )


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not is_bot_owner(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    await query.answer()
    data = query.data

    if data == "viol_list":
        log = load_log()
        if not log:
            await query.edit_message_text("📋 Список нарушителей пуст.")
            return
        lines = ["📋 Нарушители (последние 30):"]
        for v in log[-30:]:
            lines.append(
                f"• {v.get('date', '?')} | {v.get('name', '?')} "
                f"(id {v.get('user_id')}) | {v.get('text', '')[:40]}"
            )
        await query.edit_message_text("\n".join(lines))

    elif data == "unmute_all":
        log = load_log()
        if not log:
            await query.edit_message_text("Некого размучивать — лог пуст.")
            return
        chat_ids = {v.get("chat_id") for v in log if v.get("chat_id")}
        count = 0
        for chat_id in chat_ids:
            for v in log:
                if v.get("chat_id") != chat_id:
                    continue
                try:
                    await context.bot.restrict_chat_member(
                        chat_id=chat_id,
                        user_id=v["user_id"],
                        permissions=ChatPermissions(
                            can_send_messages=True,
                            can_send_media_messages=True,
                            can_send_other_messages=True,
                            can_add_web_page_previews=True,
                        ),
                    )
                    count += 1
                except Exception:
                    pass
        await query.edit_message_text(f"🔓 Размучено: {count}")

    elif data == "clear_log":
        save_log([])
        await query.edit_message_text("🗑 Лог очищен.")


# ---------- НАЗНАЧЕНИЕ АДМИНОВ БОТА ----------

async def promote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """ /promote — назначает админа бота. Только OWNER или создатель чата. """
    user_id = update.effective_user.id
    if not await can_manage(update, context, user_id):
        await update.message.reply_text("❌ Нет прав.")
        return
    if not update.message.reply_to_message:
        await update.message.reply_text("❌ Ответь на сообщение того, кого хочешь назначить.")
        return
    target = update.message.reply_to_message.from_user
    if target.is_bot:
        await update.message.reply_text("❌ Бота назначить нельзя.")
        return
    chat_id = update.effective_chat.id
    admins = load_admins()
    key = str(chat_id)
    admins.setdefault(key, [])
    if target.id in admins[key]:
        await update.message.reply_text("ℹ️ Уже админ бота в этом чате.")
        return
    admins[key].append(target.id)
    save_admins(admins)
    await update.message.reply_text(
        f"✅ {target.full_name} назначен админом бота в этом чате."
    )


async def demote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """ /demote — снимает админа бота. Только OWNER или создатель чата. """
    user_id = update.effective_user.id
    if not await can_manage(update, context, user_id):
        await update.message.reply_text("❌ Нет прав.")
        return
    if not update.message.reply_to_message:
        await update.message.reply_text("❌ Ответь на сообщение того, кого снять.")
        return
    target = update.message.reply_to_message.from_user
    chat_id = update.effective_chat.id
    admins = load_admins()
    key = str(chat_id)
    if target.id not in admins.get(key, []):
        await update.message.reply_text("ℹ️ Он не админ бота в этом чате.")
        return
    admins[key].remove(target.id)
    save_admins(admins)
    await update.message.reply_text(f"✅ {target.full_name} снят с админов бота.")


async def admins_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_chat.type not in ("group", "supergroup"):
        return
    chat_id = update.effective_chat.id
    admins = load_admins().get(str(chat_id), [])
    if not admins:
        await update.message.reply_text("📋 Назначенных админов бота нет.")
        return
    lines = ["📋 Админы бота в этом чате:"]
    for uid in admins:
        lines.append(f"• id {uid}")
    await update.message.reply_text("\n".join(lines))


# ---------- РАЗМУТ ПО КНОПКЕ ----------

async def unmute_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    data = query.data  # unmute:<chat_id>:<user_id>
    try:
        _, chat_id_s, user_id_s = data.split(":")
        chat_id = int(chat_id_s)
        target_id = int(user_id_s)
    except Exception:
        await query.answer("Ошибка данных", show_alert=True)
        return

    # Проверка прав
    clicker = query.from_user.id
    allowed = is_bot_owner(clicker) or is_bot_admin(chat_id, clicker)
    if not allowed:
        # Проверим, создатель ли он
        try:
            member = await context.bot.get_chat_member(chat_id, clicker)
            if member.status == "creator":
                allowed = True
        except Exception:
            pass
    if not allowed:
        await query.answer("Нет прав", show_alert=True)
        return

    try:
        await context.bot.restrict_chat_member(
            chat_id=chat_id,
            user_id=target_id,
            permissions=ChatPermissions(
                can_send_messages=True,
                can_send_media_messages=True,
                can_send_other_messages=True,
                can_add_web_page_previews=True,
            ),
        )
        await query.answer("Размучен")
        try:
            await query.edit_message_text("🔓 Нарушитель размучен.")
        except Exception:
            pass
    except Exception as e:
        await query.answer(f"Ошибка: {e}", show_alert=True)


# ---------- ОСНОВНАЯ ПРОВЕРКА ----------

async def check_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    if update.effective_chat.type not in ("group", "supergroup"):
        return

    original = update.message.text
    words = original.split()
    if words:
        longest = max(words, key=len)
        if len(longest) > MAX_WORD_LEN:
            return

    norm = normalize(original)
    if not is_bugulma(norm):
        return

    chat_id = update.effective_chat.id
    user = update.message.from_user
    message_id = update.message.message_id

    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
        await context.bot.restrict_chat_member(
            chat_id=chat_id,
            user_id=user.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=MUTE_SECONDS,
        )

        log = load_log()
        log.append({
            "user_id": user.id,
            "name": user.full_name,
            "chat_id": chat_id,
            "text": original[:80],
            "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "until": (datetime.now() + timedelta(seconds=MUTE_SECONDS)).isoformat(),
        })
        save_log(log)

        # Сообщение в чат с кнопкой размута
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "🔓 Размутить",
                callback_data=f"unmute:{chat_id}:{user.id}",
            )]
        ])
        await context.bot.send_message(
            chat_id=chat_id,
            text=(
                "🚫 !Найден запрет!\n"
                f"👤 {user.full_name} замучен на 10 минут.\n"
                "Нажмите кнопку, чтобы размутить."
            ),
            reply_markup=kb,
        )
    except Exception as e:
        print(f"Ошибка: {e}")


def main() -> None:
    app = Application.builder().token(API_TOKEN).build()
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("promote", promote))
    app.add_handler(CommandHandler("demote", demote))
    app.add_handler(CommandHandler("admins", admins_list))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern="^(viol_list|unmute_all|clear_log)$"))
    app.add_handler(CallbackQueryHandler(unmute_callback, pattern=r"^unmute:-?\d+:\d+$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, check_message))
    app.run_polling()


if __name__ == "__main__":
    main()
