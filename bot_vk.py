import asyncio
import logging
import os

from groq import AsyncGroq
from dotenv import load_dotenv
from vkbottle import Keyboard, Text, KeyboardButtonColor, Bot
from vkbottle.bot import Message

from config import RESTAURANT, AI_SYSTEM_PROMPT
from menu import MENU, format_category, format_full_menu

load_dotenv()

VK_GROUP_TOKEN = os.getenv("VK_GROUP_TOKEN", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger(__name__)

bot = Bot(token=VK_GROUP_TOKEN)
groq_client = AsyncGroq(api_key=GROQ_API_KEY)

user_states: dict[int, dict] = {}


def get_state(user_id: int) -> dict:
    if user_id not in user_states:
        user_states[user_id] = {"step": "main", "booking": {}, "history": []}
    return user_states[user_id]


# ─── Клавиатуры ──────────────────────────────────────────────────────────────

def main_keyboard() -> Keyboard:
    return (
        Keyboard(one_time=False, inline=True)
        .add(Text("📋 Меню"), color=KeyboardButtonColor.PRIMARY)
        .row()
        .add(Text("📅 Забронировать стол"), color=KeyboardButtonColor.POSITIVE)
        .row()
        .add(Text("💬 Задать вопрос AI"), color=KeyboardButtonColor.PRIMARY)
        .row()
        .add(Text("📍 Контакты"), color=KeyboardButtonColor.SECONDARY)
    )


def menu_keyboard() -> Keyboard:
    kb = Keyboard(one_time=False, inline=True)
    for i, category in enumerate(MENU.keys()):
        kb.add(Text(category), color=KeyboardButtonColor.PRIMARY)
        if i < len(MENU) - 1:
            kb.row()
    kb.row()
    kb.add(Text("🏠 Главное меню"), color=KeyboardButtonColor.SECONDARY)
    return kb


def back_keyboard() -> Keyboard:
    return (
        Keyboard(one_time=False, inline=True)
        .add(Text("🏠 Главное меню"), color=KeyboardButtonColor.SECONDARY)
    )


def back_to_menu_keyboard() -> Keyboard:
    return (
        Keyboard(one_time=False, inline=True)
        .add(Text("◀️ К меню"), color=KeyboardButtonColor.SECONDARY)
        .add(Text("🏠 Главное меню"), color=KeyboardButtonColor.SECONDARY)
    )


def confirm_keyboard() -> Keyboard:
    return (
        Keyboard(one_time=False, inline=True)
        .add(Text("✅ Подтвердить"), color=KeyboardButtonColor.POSITIVE)
        .add(Text("❌ Отменить"), color=KeyboardButtonColor.NEGATIVE)
    )


# ─── AI ──────────────────────────────────────────────────────────────────────

async def ask_ai(user_id: int, question: str) -> str:
    state = get_state(user_id)
    history = state["history"]
    system = AI_SYSTEM_PROMPT + f"\n\nАктуальное меню:\n{format_full_menu()}"
    history.append({"role": "user", "content": question})
    messages = [{"role": "system", "content": system}] + history[-6:]
    try:
        response = await groq_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            max_tokens=400,
            messages=messages,
        )
        answer = response.choices[0].message.content
        history.append({"role": "assistant", "content": answer})
        return answer
    except Exception as e:
        log.error(f"AI error: {e}")
        return f"Извините, не могу ответить. Позвоните: {RESTAURANT['phone']}"


def format_booking_summary(b: dict) -> str:
    return (
        f"👤 Имя: {b.get('name', '—')}\n"
        f"📱 Телефон: {b.get('phone', '—')}\n"
        f"📅 Дата: {b.get('date', '—')}\n"
        f"🕐 Время и гости: {b.get('time_guests', '—')}"
    )


# ─── Единый обработчик ───────────────────────────────────────────────────────

@bot.on.message()
async def handle(message: Message):
    raw = (message.text or "").strip()
    t = raw.lower()
    uid = message.from_id
    state = get_state(uid)
    step = state["step"]

    if not raw:
        return

    # ── Главное меню ─────────────────────────────────────────────────────────
    if t in ("начать", "start", "/start", "привет", "хай", "🏠 главное меню", "главное меню"):
        state["step"] = "main"
        state["history"] = []
        name = "Гость"
        try:
            users = await bot.api.users.get(user_ids=[uid])
            if users:
                name = users[0].first_name
        except Exception:
            pass
        await message.answer(
            f"Добро пожаловать в {RESTAURANT['name']}! {RESTAURANT['emoji']}\n\n"
            f"Привет, {name}! Я помогу:\n"
            f"• Посмотреть меню\n"
            f"• Забронировать столик\n"
            f"• Ответить на любой вопрос\n\n"
            f"Выберите действие:",
            keyboard=main_keyboard()
        )
        return

    # ── Меню ─────────────────────────────────────────────────────────────────
    if t in ("📋 меню", "меню", "◀️ к меню", "к меню"):
        state["step"] = "menu"
        await message.answer("Выберите категорию:", keyboard=menu_keyboard())
        return

    # ── Категории меню ───────────────────────────────────────────────────────
    for category in MENU.keys():
        if raw == category or t == category.lower():
            await message.answer(format_category(category), keyboard=back_to_menu_keyboard())
            return

    # ── Контакты ─────────────────────────────────────────────────────────────
    if t in ("📍 контакты", "контакты", "адрес", "телефон"):
        r = RESTAURANT
        await message.answer(
            f"📍 {r['name']}\n\n"
            f"🗺 {r['address']}\n"
            f"📞 {r['phone']}\n"
            f"🕐 {r['hours']}\n"
            f"📸 {r['instagram']}\n\n"
            f"{r['description']}",
            keyboard=back_keyboard()
        )
        return

    # ── Бронирование: старт ──────────────────────────────────────────────────
    if t in ("📅 забронировать стол", "забронировать", "бронь", "бронирование"):
        state["step"] = "book_name"
        state["booking"] = {}
        await message.answer(
            "📅 Бронирование столика\n\nШаг 1 из 4 — Как вас зовут?",
            keyboard=back_keyboard()
        )
        return

    # ── Бронирование: подтверждение/отмена ───────────────────────────────────
    if t == "✅ подтвердить" and step == "book_confirm":
        b = state.get("booking", {})
        await message.answer(
            f"✅ Столик забронирован!\n\n{format_booking_summary(b)}\n\n"
            f"Позвоним за час до визита.\n"
            f"Изменить бронь: {RESTAURANT['phone']}",
            keyboard=main_keyboard()
        )
        state["step"] = "main"
        state["booking"] = {}
        return

    if t == "❌ отменить":
        state["step"] = "main"
        state["booking"] = {}
        await message.answer("Бронирование отменено.", keyboard=main_keyboard())
        return

    # ── AI-режим: старт ──────────────────────────────────────────────────────
    if t in ("💬 задать вопрос ai", "вопрос", "ai"):
        state["step"] = "ai"
        await message.answer(
            "🤖 AI-помощник\n\nЗадайте любой вопрос о меню, блюдах или ресторане:",
            keyboard=back_keyboard()
        )
        return

    # ── Шаги бронирования ────────────────────────────────────────────────────
    if step == "book_name":
        state["booking"]["name"] = raw
        state["step"] = "book_phone"
        await message.answer(
            f"Отлично, {raw}!\n\nШаг 2 из 4 — Ваш номер телефона:",
            keyboard=back_keyboard()
        )
        return

    if step == "book_phone":
        state["booking"]["phone"] = raw
        state["step"] = "book_date"
        await message.answer(
            "Шаг 3 из 4 — Дата визита:\n(например: 15 марта)",
            keyboard=back_keyboard()
        )
        return

    if step == "book_date":
        state["booking"]["date"] = raw
        state["step"] = "book_guests"
        await message.answer(
            "Шаг 4 из 4 — Время и кол-во гостей:\n(например: 19:00, 4 человека)",
            keyboard=back_keyboard()
        )
        return

    if step == "book_guests":
        state["booking"]["time_guests"] = raw
        state["step"] = "book_confirm"
        b = state["booking"]
        await message.answer(
            f"Проверьте данные:\n\n{format_booking_summary(b)}\n\nВсё верно?",
            keyboard=confirm_keyboard()
        )
        return

    # ── AI-ответ ─────────────────────────────────────────────────────────────
    if step == "ai":
        await message.answer("🤔 Думаю над ответом...")
        answer = await ask_ai(uid, raw)
        await message.answer(answer, keyboard=back_keyboard())
        return

    # ── Неизвестное сообщение → показать главное меню ────────────────────────
    await message.answer(
        "Используйте кнопки меню:",
        keyboard=main_keyboard()
    )


# ─── Запуск ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    log.info(f"VK-бот '{RESTAURANT['name']}' запускается...")
    bot.run_forever()
