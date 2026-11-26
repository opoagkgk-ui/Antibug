import re
import json
import os
from datetime import datetime, timedelta
from telegram import ChatPermissions, Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    filters, ContextTypes
)

# ===== НАСТРОЙКИ ИЗ ENV =====
API_TOKEN = os.environ.get("API_TOKEN")
OWNER_ID = int(os.environ.get("OWNER_ID", "0"))

MAX_WORD_LEN = 60
MUTE_SECONDS = 600
LOG_FILE = "violations.json"
# ============================

if not API_TOKEN:
    raise SystemExit("Не задана переменная окружения API_TOKEN")
if OWNER_ID == 0:
    raise SystemExit("Не задана переменная окружения OWNER_ID")

HELP_TEXT = (
    "Анти-буг v1.0\n"
    "Анти бугульма бот, эксклжзивно созданный для чатов которым не нужна бугульма\n"
    "Изначально созданно для чата https://t.me/dou_ubleee\n"
    "От @owuum\n"
    "Замутило просто так? Напиши мне"
)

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

CYR_HOMOGLYPHS = str.maketrans({
    "ё": "е", "0": "о", "1": "л", "3": "з", "4": "ч", "6": "б",
    "8": "в", "9": "д",
})

PATTERN = re.compile(r"бугульм[а-яё]*", re.IGNORECASE)
TARGET_LETTERS = set("бугульма")


def normalize(text: str) -> str:
    t = text.translate(LAT_TO_CYR)
    t = t.translate(CYR_HOMOGLYPHS)
    return t.lower()


def is_obfuscated_bugulma(norm_text: str) -> bool:
    letters_only = re.sub(r"[^а-я]", "", norm_text)
    return "бугульм" in letters_only


def load_log() -> list:
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


def save_log(data: list) -> None:
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(HELP_TEXT)


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update.effective_user.id):
        return

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 Список нарушителей", callback_data="viol_list")],
        [InlineKeyboardButton("🔓 Размутить всех", callback_data="unmute_all")],
        [InlineKeyboardButton("🗑 Очистить лог", callback_data="clear_log")],
    ])
    await update.message.reply_text(
        "🛠 Админ-панель Анти-буг\n"
        "Доступ только для владельца.",
        reply_markup=kb,
    )


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not is_owner(query.from_user.id):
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
            dt = v.get("date", "?")
            uid = v.get("user_id")
            name = v.get("name", "?")
            text = v.get("text", "")[:40]
            lines.append(f"• {dt} | {name} (id {uid}) | {text}")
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


async def check_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    if update.effective_chat.type not in ("group", "supergroup"):
        return

    original = update.message.text
    words = original.split()
    if words:
        longest_word = max(words, key=len)
        if len(longest_word) > MAX_WORD_LEN:
            return

    norm = normalize(original)

    if not (PATTERN.search(norm) or is_obfuscated_bugulma(norm)):
        return

    letters_only = re.sub(r"[^а-я]", "", norm)
    bugulma_chars = sum(1 for c in letters_only if c in TARGET_LETTERS)
    if bugulma_chars < 6:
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

    except Exception as e:
        print(f"Ошибка: {e}")


def main() -> None:
    app = Application.builder().token(API_TOKEN).build()
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern="^(viol_list|unmute_all|clear_log)$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, check_message))
    app.run_polling()


if __name__ == "__main__":
    main()
