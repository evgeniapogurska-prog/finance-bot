#!/usr/bin/env python3
"""
Фінансовий бот — особистий помічник для обліку грошей
"""

import os
import sqlite3
import logging
from datetime import datetime, date
from calendar import monthrange
import urllib.request
import json
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)

logging.basicConfig(
    format='%(asctime)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

TOKEN = os.getenv('BOT_TOKEN')
DB_PATH = os.getenv('DB_PATH', 'finance.db')

# Стани розмови
CHOOSING_TYPE, CHOOSING_CATEGORY, ENTERING_AMOUNT, ENTERING_NOTE = range(4)
INVEST_CHOOSING, INVEST_ENTERING = range(4, 6)

EXPENSE_CATEGORIES = [
    ('🍕 Їжа', 'food'),
    ('🏠 Комуналка', 'utilities'),
    ('🚗 Транспорт', 'transport'),
    ('💄 Краса/здоровʼя', 'beauty'),
    ('🎬 Розваги', 'entertainment'),
    ('👗 Одяг', 'clothes'),
    ('📱 Підписки', 'subscriptions'),
    ('💳 Кредит', 'credit'),
    ('🏦 Накопичення', 'savings'),
    ('❓ Інше', 'other'),
]

INCOME_CATEGORIES = [
    ('💰 Зарплата', 'salary'),
    ('💼 Фриланс', 'freelance'),
    ('📈 Інвестиції', 'investments'),
    ('🎁 Подарунок', 'gift'),
    ('❓ Інше', 'other'),
]

CREDIT_TYPES = [
    ('🔴 Monobank', 'mono'),
    ('🟡 ПУМБ', 'pumb'),
    ('🟢 Розтермінування', 'installment'),
]

INVEST_ASSETS = [
    ('₿ BTC', 'btc', 'USD'),
    ('Ξ ETH', 'eth', 'USD'),
    ('💶 Євро', 'eur', 'EUR'),
    ('🏢 Inzhur', 'inzhur', 'UAH'),
]

def fetch_prices():
    """Отримує ціни BTC, ETH та курс EUR/UAH."""
    result = {}
    try:
        url = 'https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum&vs_currencies=usd'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read())
        result['btc'] = data['bitcoin']['usd']
        result['eth'] = data['ethereum']['usd']
    except Exception:
        pass
    try:
        url2 = 'https://api.coingecko.com/api/v3/simple/price?ids=euro&vs_currencies=uah'
        req2 = urllib.request.Request(url2, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req2, timeout=5) as r2:
            data2 = json.loads(r2.read())
        result['eur_uah'] = data2['euro']['uah']
    except Exception:
        pass
    if 'eur_uah' not in result:
        try:
            url3 = 'https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/eur.json'
            req3 = urllib.request.Request(url3, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req3, timeout=5) as r3:
                data3 = json.loads(r3.read())
            result['eur_uah'] = data3['eur']['uah']
        except Exception:
            pass
    return result

CATEGORY_LABELS = {
    'food': '🍕 Їжа',
    'utilities': '🏠 Комуналка',
    'transport': '🚗 Транспорт',
    'beauty': '💄 Краса/здоровʼя',
    'entertainment': '🎬 Розваги',
    'clothes': '👗 Одяг',
    'subscriptions': '📱 Підписки',
    'credit': '💳 Кредит',
    'savings': '🏦 Накопичення',
    'other': '❓ Інше',
    'salary': '💰 Зарплата',
    'freelance': '💼 Фриланс',
    'investments': '📈 Інвестиції',
    'gift': '🎁 Подарунок',
    'mono': '🔴 Monobank',
    'pumb': '🟡 ПУМБ',
    'installment': '🟢 Розтермінування',
}

# ─── База даних ───────────────────────────────────────────────

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            note TEXT,
            date TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS debts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            key TEXT NOT NULL,
            balance REAL NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS investments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            asset_key TEXT NOT NULL,
            asset_name TEXT NOT NULL,
            currency TEXT NOT NULL,
            amount REAL NOT NULL,
            prev_amount REAL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()

def get_conn():
    return sqlite3.connect(DB_PATH)

def add_transaction(user_id, type_, category, amount, note=''):
    conn = get_conn()
    conn.execute(
        'INSERT INTO transactions (user_id, type, category, amount, note, date) VALUES (?,?,?,?,?,?)',
        (user_id, type_, category, amount, note, date.today().isoformat())
    )
    conn.commit()
    conn.close()

def get_month_stats(user_id, year=None, month=None):
    if not year:
        year = date.today().year
    if not month:
        month = date.today().month
    prefix = f'{year}-{month:02d}'
    conn = get_conn()
    rows = conn.execute(
        'SELECT type, category, amount FROM transactions WHERE user_id=? AND date LIKE ?',
        (user_id, f'{prefix}%')
    ).fetchall()
    conn.close()
    return rows

def get_debts(user_id):
    conn = get_conn()
    rows = conn.execute('SELECT name, key, balance FROM debts WHERE user_id=?', (user_id,)).fetchall()
    conn.close()
    return rows

def set_debt(user_id, name, key, balance):
    conn = get_conn()
    existing = conn.execute('SELECT id FROM debts WHERE user_id=? AND key=?', (user_id, key)).fetchone()
    if existing:
        conn.execute(
            'UPDATE debts SET balance=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND key=?',
            (balance, user_id, key)
        )
    else:
        conn.execute(
            'INSERT INTO debts (user_id, name, key, balance) VALUES (?,?,?,?)',
            (user_id, name, key, balance)
        )
    conn.commit()
    conn.close()

def init_default_debts(user_id):
    defaults = [
        ('Monobank', 'mono', 57000),
        ('ПУМБ', 'pumb', 32501),
        ('Розтермінування', 'installment', 7601),
    ]
    conn = get_conn()
    for name, key, balance in defaults:
        exists = conn.execute('SELECT id FROM debts WHERE user_id=? AND key=?', (user_id, key)).fetchone()
        if not exists:
            conn.execute('INSERT INTO debts (user_id, name, key, balance) VALUES (?,?,?,?)',
                         (user_id, name, key, balance))
    conn.commit()
    conn.close()

def get_investments(user_id):
    conn = get_conn()
    rows = conn.execute(
        'SELECT asset_key, asset_name, currency, amount, prev_amount, updated_at FROM investments WHERE user_id=?',
        (user_id,)
    ).fetchall()
    conn.close()
    return rows

def update_investment(user_id, asset_key, asset_name, currency, new_amount):
    conn = get_conn()
    existing = conn.execute(
        'SELECT amount FROM investments WHERE user_id=? AND asset_key=?', (user_id, asset_key)
    ).fetchone()
    if existing:
        conn.execute(
            'UPDATE investments SET prev_amount=amount, amount=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND asset_key=?',
            (new_amount, user_id, asset_key)
        )
    else:
        conn.execute(
            'INSERT INTO investments (user_id, asset_key, asset_name, currency, amount, prev_amount) VALUES (?,?,?,?,?,?)',
            (user_id, asset_key, asset_name, currency, new_amount, None)
        )
    conn.commit()
    conn.close()

# ─── Клавіатури ──────────────────────────────────────────────

def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('➕ Витрата', callback_data='add_expense'),
         InlineKeyboardButton('💰 Дохід', callback_data='add_income')],
        [InlineKeyboardButton('💳 Платіж по кредиту', callback_data='add_credit')],
        [InlineKeyboardButton('📊 Статистика місяця', callback_data='stats'),
         InlineKeyboardButton('💼 Баланс', callback_data='balance')],
        [InlineKeyboardButton('🏦 Мої борги', callback_data='debts'),
         InlineKeyboardButton('✏️ Оновити борг', callback_data='update_debt')],
        [InlineKeyboardButton('💹 Інвестиції', callback_data='investments')],
    ])

def categories_keyboard(categories):
    rows = []
    row = []
    for label, key in categories:
        row.append(InlineKeyboardButton(label, callback_data=f'cat_{key}'))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton('❌ Скасувати', callback_data='cancel')])
    return InlineKeyboardMarkup(rows)

def cancel_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton('❌ Скасувати', callback_data='cancel')]])

def invest_assets_keyboard():
    rows = []
    for label, key, _ in INVEST_ASSETS:
        rows.append([InlineKeyboardButton(f'✏️ {label}', callback_data=f'inv_{key}')])
    rows.append([InlineKeyboardButton('❌ Скасувати', callback_data='cancel')])
    return InlineKeyboardMarkup(rows)

# ─── Команди ─────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    init_default_debts(user_id)
    await update.message.reply_text(
        '👋 Привіт! Я твій фінансовий помічник.\n\n'
        'Допоможу відстежувати витрати, доходи та кредити, '
        'а в кінці місяця — покажу статистику.\n\n'
        'Обери дію 👇',
        reply_markup=main_menu_keyboard()
    )

async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Головне меню 👇', reply_markup=main_menu_keyboard())

# ─── Розмова: додавання транзакції ───────────────────────────

async def add_expense_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data['tx_type'] = 'expense'
    await query.edit_message_text(
        '📂 Обери категорію витрати:',
        reply_markup=categories_keyboard(EXPENSE_CATEGORIES)
    )
    return CHOOSING_CATEGORY

async def add_income_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data['tx_type'] = 'income'
    await query.edit_message_text(
        '📂 Обери тип доходу:',
        reply_markup=categories_keyboard(INCOME_CATEGORIES)
    )
    return CHOOSING_CATEGORY

async def add_credit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data['tx_type'] = 'credit'
    await query.edit_message_text(
        '💳 По якому кредиту платіж?',
        reply_markup=categories_keyboard(CREDIT_TYPES)
    )
    return CHOOSING_CATEGORY

async def choose_category(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    category = query.data.replace('cat_', '')
    context.user_data['tx_category'] = category
    label = CATEGORY_LABELS.get(category, category)
    await query.edit_message_text(
        f'✅ Категорія: {label}\n\n'
        '💵 Введи суму (тільки цифри, наприклад: 350 або 1200.50):',
        reply_markup=cancel_keyboard()
    )
    return ENTERING_AMOUNT

async def enter_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.replace(',', '.').strip()
    try:
        amount = float(text)
        if amount <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            '⚠️ Введи коректну суму, наприклад: 350 або 1200.50',
            reply_markup=cancel_keyboard()
        )
        return ENTERING_AMOUNT

    context.user_data['tx_amount'] = amount
    await update.message.reply_text(
        '📝 Додай нотатку (необовʼязково).\n'
        'Або натисни /skip щоб пропустити:',
        reply_markup=cancel_keyboard()
    )
    return ENTERING_NOTE

async def enter_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    note = update.message.text.strip()
    return await _save_transaction(update, context, note)

async def skip_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _save_transaction(update, context, '')

async def _save_transaction(update: Update, context: ContextTypes.DEFAULT_TYPE, note: str):
    user_id = update.effective_user.id
    tx_type = context.user_data.get('tx_type')
    category = context.user_data.get('tx_category')
    amount = context.user_data.get('tx_amount')

    add_transaction(user_id, tx_type, category, amount, note)

    if tx_type == 'credit':
        conn = get_conn()
        debt = conn.execute('SELECT balance FROM debts WHERE user_id=? AND key=?',
                            (user_id, category)).fetchone()
        if debt:
            new_balance = max(0, debt[0] - amount)
            conn.execute('UPDATE debts SET balance=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND key=?',
                         (new_balance, user_id, category))
            conn.commit()
        conn.close()

    label = CATEGORY_LABELS.get(category, category)
    type_emoji = {'expense': '➖', 'income': '➕', 'credit': '💳'}.get(tx_type, '')
    type_label = {'expense': 'Витрата', 'income': 'Дохід', 'credit': 'Платіж по кредиту'}.get(tx_type, '')

    msg = (
        f'✅ Збережено!\n\n'
        f'{type_emoji} {type_label}: {amount:,.0f} ₴\n'
        f'📂 {label}'
    )
    if note:
        msg += f'\n📝 {note}'

    await update.message.reply_text(msg, reply_markup=main_menu_keyboard())
    context.user_data.clear()
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.clear()
    await query.edit_message_text('❌ Скасовано.', reply_markup=main_menu_keyboard())
    return ConversationHandler.END

# ─── Статистика ──────────────────────────────────────────────

async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id

    rows = get_month_stats(user_id)
    now = datetime.now()

    total_income = sum(r[2] for r in rows if r[0] == 'income')
    total_expense = sum(r[2] for r in rows if r[0] == 'expense')
    total_credit = sum(r[2] for r in rows if r[0] == 'credit')

    expense_by_cat = {}
    for r in rows:
        if r[0] == 'expense':
            expense_by_cat[r[1]] = expense_by_cat.get(r[1], 0) + r[2]

    months_ua = ['', 'Січень', 'Лютий', 'Березень', 'Квітень', 'Травень', 'Червень',
                 'Липень', 'Серпень', 'Вересень', 'Жовтень', 'Листопад', 'Грудень']

    msg = f'📊 *{months_ua[now.month]} {now.year}*\n\n'
    msg += f'💰 Доходи: *{total_income:,.0f} ₴*\n'
    msg += f'➖ Витрати: *{total_expense:,.0f} ₴*\n'
    msg += f'💳 Кредити: *{total_credit:,.0f} ₴*\n'

    balance = total_income - total_expense - total_credit
    emoji = '✅' if balance >= 0 else '⚠️'
    msg += f'\n{emoji} Залишок: *{balance:,.0f} ₴*\n'

    if expense_by_cat:
        msg += '\n📂 *Витрати по категоріях:*\n'
        for cat, amt in sorted(expense_by_cat.items(), key=lambda x: -x[1]):
            label = CATEGORY_LABELS.get(cat, cat)
            msg += f'  {label}: {amt:,.0f} ₴\n'

    if not rows:
        msg = '📊 За цей місяць ще немає записів.\n\nДодай першу транзакцію! 👇'

    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())

async def show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    rows = get_month_stats(user_id)

    total_income = sum(r[2] for r in rows if r[0] == 'income')
    total_expense = sum(r[2] for r in rows if r[0] == 'expense')
    total_credit = sum(r[2] for r in rows if r[0] == 'credit')
    balance = total_income - total_expense - total_credit

    emoji = '✅' if balance >= 0 else '⚠️'
    msg = (
        f'💼 *Баланс цього місяця*\n\n'
        f'💰 Надійшло: {total_income:,.0f} ₴\n'
        f'➖ Витрачено: {total_expense:,.0f} ₴\n'
        f'💳 Кредити: {total_credit:,.0f} ₴\n\n'
        f'{emoji} *Залишок: {balance:,.0f} ₴*'
    )
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())

async def show_debts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    debts = get_debts(user_id)

    if not debts:
        await query.edit_message_text('🏦 Боргів не знайдено.', reply_markup=main_menu_keyboard())
        return

    total = sum(d[2] for d in debts)
    msg = '🏦 *Поточні борги:*\n\n'
    for name, key, balance in debts:
        emoji = CATEGORY_LABELS.get(key, '💳').split()[0]
        msg += f'{emoji} {name}: *{balance:,.0f} ₴*\n'
    msg += f'\n📌 Всього: *{total:,.0f} ₴*'

    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())

# ─── Оновлення боргу ─────────────────────────────────────────

async def update_debt_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        '✏️ Який борг оновити?',
        reply_markup=categories_keyboard(CREDIT_TYPES)
    )
    context.user_data['action'] = 'update_debt'
    return CHOOSING_CATEGORY

# ─── Інвестиції ──────────────────────────────────────────────

async def show_investments(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer('Завантажую ціни...')
    user_id = update.effective_user.id
    invests = get_investments(user_id)
    inv_map = {r[0]: r for r in invests}

    prices = fetch_prices()
    errors = []
    if 'btc' not in prices:
        errors.append('крипто')
    if 'eur_uah' not in prices:
        errors.append('EUR/UAH')
    price_note = f'\n⚠️ _Не вдалось отримати курс: {", ".join(errors)}_' if errors else ''

    msg = '💹 *Мої інвестиції*\n\n'

    for label, key, currency in INVEST_ASSETS:
        if key in inv_map:
            _, name, cur, qty, prev_qty, updated = inv_map[key]
            if key in ('btc', 'eth') and 'btc' in prices:
                price = prices[key]
                value = qty * price
                sym_qty = '₿' if key == 'btc' else 'Ξ'
                msg += f'{label}: *${value:,.2f}*\n'
                msg += f'  {sym_qty} {qty} × ${price:,.0f}\n'
                if prev_qty is not None and prev_qty != qty:
                    prev_val = prev_qty * price
                    diff = value - prev_val
                    sign = '+' if diff >= 0 else ''
                    arrow = '📈' if diff >= 0 else '📉'
                    msg += f'  {arrow} {sign}${diff:,.2f} з моменту зміни\n'
            elif key == 'eur':
                msg += f'{label}: *€{qty:,.2f}*\n'
                if 'eur_uah' in prices:
                    uah = qty * prices['eur_uah']
                    msg += f'  ≈ ₴{uah:,.0f} (курс {prices["eur_uah"]:.1f})\n'
            elif key == 'inzhur':
                msg += f'{label}: *₴{qty:,.2f}*\n'
                updated_short = updated[:10] if updated else ''
                msg += f'  _оновлено {updated_short}_\n'
            msg += '\n'
        else:
            msg += f'{label}: —\n_(введи суму)_\n\n'

    msg += price_note

    await query.edit_message_text(
        msg, parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton('🔄 Оновити ціни', callback_data='investments'),
             InlineKeyboardButton('✏️ Змінити кількість', callback_data='invest_update')],
            [InlineKeyboardButton('🔙 Меню', callback_data='back_menu')],
        ])
    )

async def invest_update_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        '💹 Який актив оновити?',
        reply_markup=invest_assets_keyboard()
    )
    return INVEST_CHOOSING

async def invest_choose_asset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    asset_key = query.data.replace('inv_', '')
    asset_info = next((a for a in INVEST_ASSETS if a[1] == asset_key), None)
    if not asset_info:
        return ConversationHandler.END
    context.user_data['inv_key'] = asset_key
    context.user_data['inv_name'] = asset_info[0]
    context.user_data['inv_currency'] = asset_info[2]
    if asset_key == 'btc':
        hint = 'Введи кількість BTC (наприклад: 0.0005):'
    elif asset_key == 'eth':
        hint = 'Введи кількість ETH (наприклад: 0.01):'
    elif asset_key == 'eur':
        hint = 'Введи суму в євро (наприклад: 350):'
    else:
        hint = 'Введи поточну вартість у ₴ (наприклад: 2500):'
    await query.edit_message_text(
        f'💹 {asset_info[0]}\n\n{hint}',
        reply_markup=cancel_keyboard()
    )
    return INVEST_ENTERING

async def invest_enter_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.replace(',', '.').strip()
    try:
        amount = float(text)
        if amount < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            '⚠️ Введи коректну суму, наприклад: 125.50',
            reply_markup=cancel_keyboard()
        )
        return INVEST_ENTERING

    user_id = update.effective_user.id
    key = context.user_data['inv_key']
    name = context.user_data['inv_name']
    currency = context.user_data['inv_currency']
    sym = '$' if currency == 'USD' else '₴'

    # Перевіримо попереднє значення для показу зміни
    prev_data = get_investments(user_id)
    prev_map = {r[0]: r for r in prev_data}
    prev_amount = prev_map[key][3] if key in prev_map else None

    update_investment(user_id, key, name, currency, amount)

    msg = f'✅ {name} оновлено: *{sym}{amount:,.2f}*'
    if prev_amount is not None:
        diff = amount - prev_amount
        sign = '+' if diff >= 0 else ''
        arrow = '📈' if diff >= 0 else '📉'
        msg += f'\n{arrow} Зміна: {sign}{sym}{diff:,.2f}'

    await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())
    context.user_data.clear()
    return ConversationHandler.END

async def back_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text('Головне меню 👇', reply_markup=main_menu_keyboard())

# ─── Нагадування ─────────────────────────────────────────────

async def send_reminder(context: ContextTypes.DEFAULT_TYPE):
    user_id = context.job.data
    await context.bot.send_message(
        chat_id=user_id,
        text='🔔 Не забудь внести витрати за сьогодні!\n\nЩо витрачала сьогодні? 👇',
        reply_markup=main_menu_keyboard()
    )

async def setup_reminder(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    context.job_queue.run_daily(
        send_reminder,
        time=datetime.strptime('20:00', '%H:%M').time(),
        data=user_id,
        name=str(user_id)
    )
    await update.message.reply_text(
        '✅ Нагадування налаштовано!\nЩодня о 20:00 я нагадуватиму внести витрати 🔔'
    )

# ─── Запуск ──────────────────────────────────────────────────

def main():
    init_db()

    app = Application.builder().token(TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(add_expense_start, pattern='^add_expense$'),
            CallbackQueryHandler(add_income_start, pattern='^add_income$'),
            CallbackQueryHandler(add_credit_start, pattern='^add_credit$'),
            CallbackQueryHandler(update_debt_start, pattern='^update_debt$'),
        ],
        states={
            CHOOSING_CATEGORY: [
                CallbackQueryHandler(choose_category, pattern='^cat_'),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
            ENTERING_AMOUNT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, enter_amount),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
            ENTERING_NOTE: [
                CommandHandler('skip', skip_note),
                MessageHandler(filters.TEXT & ~filters.COMMAND, enter_note),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
        },
        fallbacks=[CallbackQueryHandler(cancel, pattern='^cancel$')],
    )

    invest_handler = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(invest_update_start, pattern='^invest_update$'),
        ],
        states={
            INVEST_CHOOSING: [
                CallbackQueryHandler(invest_choose_asset, pattern='^inv_'),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
            INVEST_ENTERING: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, invest_enter_amount),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
        },
        fallbacks=[CallbackQueryHandler(cancel, pattern='^cancel$')],
    )

    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('menu', menu))
    app.add_handler(CommandHandler('reminder', setup_reminder))
    app.add_handler(conv_handler)
    app.add_handler(invest_handler)
    app.add_handler(CallbackQueryHandler(show_stats, pattern='^stats$'))
    app.add_handler(CallbackQueryHandler(show_balance, pattern='^balance$'))
    app.add_handler(CallbackQueryHandler(show_debts, pattern='^debts$'))
    app.add_handler(CallbackQueryHandler(show_investments, pattern='^investments$'))
    app.add_handler(CallbackQueryHandler(back_menu, pattern='^back_menu$'))

    logger.info('Бот запущено ✅')
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
