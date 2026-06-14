import os
import sqlite3
from datetime import datetime
from groq import Groq
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

GROQ_API_KEY = os.environ["GROQ_API_KEY"]
TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]

groq_client = Groq(api_key=GROQ_API_KEY)

DB_PATH = "/app/data/finance.db"


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            type TEXT,
            amount REAL,
            description TEXT,
            person TEXT,
            date TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS debts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            person TEXT,
            amount REAL,
            description TEXT,
            date TEXT,
            paid INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


def get_conn():
    return sqlite3.connect(DB_PATH)


def main_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("💰 Доход"), KeyboardButton("💸 Расход")],
        [KeyboardButton("👥 Долги"), KeyboardButton("📊 Отчёт")],
        [KeyboardButton("🤖 Совет от AI")],
    ], resize_keyboard=True)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Привет! Я ваш личный финансовый помощник.\n\n"
        "Записываю доходы, расходы и долги — всё сохраняется.\n\n"
        "Используйте кнопки меню 👇",
        reply_markup=main_keyboard()
    )


async def cmd_dokhod(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting"] = "income"
    await update.message.reply_text(
        "💰 Введите сумму, от кого и описание.\n\n"
        "Примеры:\n"
        "• <code>15000 Айгуль мёд липовый 2кг</code>\n"
        "• <code>8500 рынок продажа в выходные</code>\n"
        "• <code>5000 заказ онлайн</code>\n\n"
        "Формат: <b>сумма [имя] [описание]</b>",
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )


async def cmd_raskhod(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting"] = "expense"
    await update.message.reply_text(
        "💸 Введите сумму, кому/где и описание.\n\n"
        "Примеры:\n"
        "• <code>3000 магазин банки и крышки</code>\n"
        "• <code>1500 АЗС бензин до пасеки</code>\n"
        "• <code>500 Сауле этикетки</code>\n\n"
        "Формат: <b>сумма [имя/место] [описание]</b>",
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )


async def cmd_dolgi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT person, amount, description, date FROM debts WHERE user_id=? AND paid=0 ORDER BY date DESC", (user_id,))
    rows = c.fetchall()
    conn.close()

    if not rows:
        await update.message.reply_text(
            "✅ Долгов нет!\n\n"
            "Чтобы добавить долг напишите:\n"
            "<code>долг Имя сумма описание</code>\n\n"
            "Например: <code>долг Айгуль 5000 за мёд</code>",
            parse_mode="HTML", reply_markup=main_keyboard()
        )
        return

    total = sum(r[1] for r in rows)
    text = "👥 <b>Кто должен вам:</b>\n\n"
    for person, amount, desc, date in rows:
        text += f"• <b>{person}</b> — {amount:,.0f} ₸"
        if desc:
            text += f" ({desc})"
        text += f"  📅 {date[8:10]}.{date[5:7]}.{date[:4]}\n"
    text += f"\n💰 <b>Итого: {total:,.0f} ₸</b>\n\n"
    text += "Отметить оплату: <code>оплатила Имя</code>"

    await update.message.reply_text(text, parse_mode="HTML", reply_markup=main_keyboard())


async def cmd_otchet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    now = datetime.now()
    month = now.strftime("%Y-%m")

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT SUM(amount) FROM transactions WHERE user_id=? AND type='income' AND date LIKE ?", (user_id, f"{month}%"))
    income = c.fetchone()[0] or 0
    c.execute("SELECT SUM(amount) FROM transactions WHERE user_id=? AND type='expense' AND date LIKE ?", (user_id, f"{month}%"))
    expense = c.fetchone()[0] or 0
    c.execute("SELECT person, description, amount, date FROM transactions WHERE user_id=? AND type='income' AND date LIKE ? ORDER BY date DESC LIMIT 5", (user_id, f"{month}%"))
    incomes = c.fetchall()
    c.execute("SELECT person, description, amount, date FROM transactions WHERE user_id=? AND type='expense' AND date LIKE ? ORDER BY date DESC LIMIT 5", (user_id, f"{month}%"))
    expenses = c.fetchall()
    conn.close()

    profit = income - expense
    emoji = "📈" if profit >= 0 else "📉"

    text = f"📊 <b>Отчёт за {now.strftime('%B %Y')}</b>\n\n"
    text += f"💰 Доходы: <b>{income:,.0f} ₸</b>\n"
    text += f"💸 Расходы: <b>{expense:,.0f} ₸</b>\n"
    text += f"{emoji} Прибыль: <b>{profit:,.0f} ₸</b>\n"

    if incomes:
        text += "\n<b>Последние доходы:</b>\n"
        for person, desc, amount, date in incomes:
            line = f"  + {amount:,.0f} ₸"
            if person:
                line += f" от {person}"
            if desc:
                line += f" — {desc}"
            line += f" ({date[8:10]}.{date[5:7]})\n"
            text += line

    if expenses:
        text += "\n<b>Последние расходы:</b>\n"
        for person, desc, amount, date in expenses:
            line = f"  - {amount:,.0f} ₸"
            if person:
                line += f" ({person})"
            if desc:
                line += f" — {desc}"
            line += f" ({date[8:10]}.{date[5:7]})\n"
            text += line

    await update.message.reply_text(text, parse_mode="HTML", reply_markup=main_keyboard())


async def cmd_sovet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    now = datetime.now()
    month = now.strftime("%Y-%m")

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT SUM(amount) FROM transactions WHERE user_id=? AND type='income' AND date LIKE ?", (user_id, f"{month}%"))
    income = c.fetchone()[0] or 0
    c.execute("SELECT SUM(amount) FROM transactions WHERE user_id=? AND type='expense' AND date LIKE ?", (user_id, f"{month}%"))
    expense = c.fetchone()[0] or 0
    c.execute("SELECT person, description, amount FROM transactions WHERE user_id=? AND date LIKE ? ORDER BY date DESC LIMIT 10", (user_id, f"{month}%"))
    transactions = c.fetchall()
    c.execute("SELECT SUM(amount) FROM debts WHERE user_id=? AND paid=0", (user_id,))
    debts = c.fetchone()[0] or 0
    conn.close()

    trans_text = "\n".join([f"{p or ''} {d}: {a:,.0f} ₸" for p, d, a in transactions]) or "Нет данных"

    prompt = f"""Ты финансовый советник для малого бизнеса по продаже мёда в Казахстане.

Финансы за этот месяц:
- Доходы: {income:,.0f} ₸
- Расходы: {expense:,.0f} ₸
- Прибыль: {income - expense:,.0f} ₸
- Долги покупателей: {debts:,.0f} ₸

Последние операции:
{trans_text}

Дай 3-4 конкретных практических совета. Учитывай специфику продажи мёда. Отвечай на русском, кратко."""

    await update.message.reply_text("🤖 Анализирую ваши финансы...", reply_markup=main_keyboard())
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}]
    )
    advice = response.choices[0].message.content
    await update.message.reply_text(f"🤖 <b>Совет от AI:</b>\n\n{advice}", parse_mode="HTML", reply_markup=main_keyboard())


def parse_transaction(text):
    """Парсим: сумма [имя] [описание]
    Примеры:
      15000 Айгуль мёд липовый
      8500 рынок выходные
      5000
    """
    parts = text.strip().split(maxsplit=2)
    try:
        amount = float(parts[0].replace(",", "").replace(" ", ""))
    except (ValueError, IndexError):
        return None, None, None

    person = None
    description = ""

    if len(parts) == 1:
        pass
    elif len(parts) == 2:
        # второй токен — имя или описание
        person = parts[1]
    else:
        person = parts[1]
        description = parts[2]

    return amount, person, description


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    user_id = update.effective_user.id

    # Кнопки меню
    if text == "💰 Доход":
        await cmd_dokhod(update, context)
        return
    if text == "💸 Расход":
        await cmd_raskhod(update, context)
        return
    if text == "👥 Долги":
        await cmd_dolgi(update, context)
        return
    if text == "📊 Отчёт":
        await cmd_otchet(update, context)
        return
    if text == "🤖 Совет от AI":
        await cmd_sovet(update, context)
        return

    # Долг: "долг Айгуль 5000 за мёд"
    if text.lower().startswith("долг "):
        parts = text.split(maxsplit=3)
        if len(parts) >= 3:
            person = parts[1]
            try:
                amount = float(parts[2].replace(",", ""))
                description = parts[3] if len(parts) > 3 else ""
                date = datetime.now().strftime("%Y-%m-%d")
                conn = get_conn()
                conn.execute("INSERT INTO debts (user_id, person, amount, description, date) VALUES (?,?,?,?,?)",
                             (user_id, person, amount, description, date))
                conn.commit()
                conn.close()
                await update.message.reply_text(
                    f"👥 Долг записан!\n<b>{person}</b> должна <b>{amount:,.0f} ₸</b>{' — ' + description if description else ''}",
                    parse_mode="HTML", reply_markup=main_keyboard()
                )
            except ValueError:
                await update.message.reply_text(
                    "Не поняла 😕 Напишите: <code>долг Имя сумма описание</code>",
                    parse_mode="HTML", reply_markup=main_keyboard()
                )
        return

    # Оплата долга: "оплатила Айгуль"
    if text.lower().startswith("оплатил"):
        parts = text.split()
        if len(parts) >= 2:
            person = parts[1]
            conn = get_conn()
            c = conn.cursor()
            c.execute("SELECT id, amount FROM debts WHERE user_id=? AND person=? AND paid=0", (user_id, person))
            row = c.fetchone()
            if row:
                conn.execute("UPDATE debts SET paid=1 WHERE id=?", (row[0],))
                conn.commit()
                conn.close()
                await update.message.reply_text(
                    f"✅ Отлично! {person} оплатила долг — <b>{row[1]:,.0f} ₸</b>",
                    parse_mode="HTML", reply_markup=main_keyboard()
                )
            else:
                conn.close()
                await update.message.reply_text(f"Не нашла долга от {person}", reply_markup=main_keyboard())
        return

    # Ввод дохода или расхода
    waiting = context.user_data.get("waiting")
    if waiting in ("income", "expense"):
        amount, person, description = parse_transaction(text)
        if amount is None:
            await update.message.reply_text(
                "Не поняла 😕 Введите сумму и описание, например:\n<code>15000 Айгуль мёд липовый</code>",
                parse_mode="HTML", reply_markup=main_keyboard()
            )
            return

        date = datetime.now().strftime("%Y-%m-%d")
        ttype = "income" if waiting == "income" else "expense"
        conn = get_conn()
        conn.execute("INSERT INTO transactions (user_id, type, amount, description, person, date) VALUES (?,?,?,?,?,?)",
                     (user_id, ttype, amount, description or "", person or "", date))
        conn.commit()
        conn.close()
        context.user_data["waiting"] = None

        emoji = "💰" if ttype == "income" else "💸"
        word = "Доход" if ttype == "income" else "Расход"
        reply = f"{emoji} <b>{word} записан!</b>\n"
        reply += f"Сумма: <b>{amount:,.0f} ₸</b>\n"
        if person:
            reply += f"{'От кого' if ttype == 'income' else 'Кому/где'}: {person}\n"
        if description:
            reply += f"Описание: {description}\n"
        reply += f"Дата: {date[8:10]}.{date[5:7]}.{date[:4]}"

        await update.message.reply_text(reply, parse_mode="HTML", reply_markup=main_keyboard())
        return

    # Свободный вопрос — AI отвечает
    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        max_tokens=500,
        messages=[
            {"role": "system", "content": "Ты финансовый помощник для малого бизнеса по продаже мёда в Казахстане. Отвечай кратко и по делу на русском языке."},
            {"role": "user", "content": text}
        ]
    )
    reply = response.choices[0].message.content
    await update.message.reply_text(reply, reply_markup=main_keyboard())


def main():
    init_db()
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("доход", cmd_dokhod))
    app.add_handler(CommandHandler("расход", cmd_raskhod))
    app.add_handler(CommandHandler("долги", cmd_dolgi))
    app.add_handler(CommandHandler("отчет", cmd_otchet))
    app.add_handler(CommandHandler("совет", cmd_sovet))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    print("Финансовый бот запущен...")
    app.run_polling()


if __name__ == "__main__":
    main()
