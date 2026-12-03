#!/usr/bin/env python3
"""
Фінансовий бот — особистий помічник для обліку грошей
"""

import os
import sqlite3
import logging
from datetime import datetime, date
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

# ─── Стани ───────────────────────────────────────────────────
CHOOSING_CATEGORY, CHOOSING_ACCOUNT, ENTERING_AMOUNT, ENTERING_NOTE = range(4)
INVEST_CHOOSING, INVEST_ENTERING = range(4, 6)
TRANSFER_FROM, TRANSFER_TO, TRANSFER_AMOUNT = range(6, 9)
BALANCE_NEXT = 9

# ─── Категорії ───────────────────────────────────────────────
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
    ('🔵 PrivatBank', 'privat'),
    ('🟠 Райффайзен', 'raiff'),
    ('🟣 Банк Восток', 'vostok'),
    ('🟢 Розтермінування', 'installment'),
]

INVEST_ASSETS = [
    ('₿ BTC', 'btc', 'USD'),
    ('Ξ ETH', 'eth', 'USD'),
    ('💶 Євро', 'eur', 'EUR'),
    ('🏢 Inzhur', 'inzhur', 'UAH'),
]

DEFAULT_ACCOUNTS = [
    ('cash',   '💵 Готівка'),
    ('mono',   '💳 Monobank'),
    ('pumb',   '💳 ПУМБ'),
    ('privat', '💳 PrivatBank'),
    ('raiff',  '💳 Райффайзен'),
    ('vostok', '💳 Банк Восток'),
]

CATEGORY_LABELS = {
    'food': '🍕 Їжа', 'utilities': '🏠 Комуналка', 'transport': '🚗 Транспорт',
    'beauty': '💄 Краса/здоровʼя', 'entertainment': '🎬 Розваги', 'clothes': '👗 Одяг',
    'subscriptions': '📱 Підписки', 'credit': '💳 Кредит', 'savings': '🏦 Накопичення',
    'other': '❓ Інше', 'salary': '💰 Зарплата', 'freelance': '💼 Фриланс',
    'investments': '📈 Інвестиції', 'gift': '🎁 Подарунок',
    'mono': '🔴 Monobank', 'pumb': '🟡 ПУМБ', 'privat': '🔵 PrivatBank',
    'raiff': '🟠 Райффайзен', 'vostok': '🟣 Банк Восток', 'installment': '🟢 Розтермінування',
}

# ─── Ціни (крипто / EUR) ──────────────────────────────────────

def fetch_prices():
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

# ─── База даних ───────────────────────────────────────────────

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, type TEXT NOT NULL, category TEXT NOT NULL,
        amount REAL NOT NULL, note TEXT, account_key TEXT DEFAULT 'cash',
        date TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS debts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, name TEXT NOT NULL, key TEXT NOT NULL,
        balance REAL NOT NULL, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS investments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, asset_key TEXT NOT NULL, asset_name TEXT NOT NULL,
        currency TEXT NOT NULL, amount REAL NOT NULL, prev_amount REAL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS accounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, key TEXT NOT NULL, name TEXT NOT NULL,
        balance REAL DEFAULT 0, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, key)
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS transfers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, from_key TEXT NOT NULL, to_key TEXT NOT NULL,
        amount REAL NOT NULL, note TEXT, date TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    conn.commit()
    conn.close()

def get_conn():
    return sqlite3.connect(DB_PATH)

def add_transaction(user_id, type_, category, amount, note='', account_key='cash'):
    conn = get_conn()
    conn.execute(
        'INSERT INTO transactions (user_id, type, category, amount, note, account_key, date) VALUES (?,?,?,?,?,?,?)',
        (user_id, type_, category, amount, note, account_key, date.today().isoformat())
    )
    conn.commit(); conn.close()

def get_month_stats(user_id, year=None, month=None):
    if not year: year = date.today().year
    if not month: month = date.today().month
    prefix = f'{year}-{month:02d}'
    conn = get_conn()
    rows = conn.execute(
        'SELECT type, category, amount, account_key FROM transactions WHERE user_id=? AND date LIKE ?',
        (user_id, f'{prefix}%')
    ).fetchall()
    conn.close(); return rows

def get_debts(user_id):
    conn = get_conn()
    rows = conn.execute('SELECT name, key, balance FROM debts WHERE user_id=?', (user_id,)).fetchall()
    conn.close(); return rows

def set_debt(user_id, name, key, balance):
    conn = get_conn()
    existing = conn.execute('SELECT id FROM debts WHERE user_id=? AND key=?', (user_id, key)).fetchone()
    if existing:
        conn.execute('UPDATE debts SET balance=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND key=?',
                     (balance, user_id, key))
    else:
        conn.execute('INSERT INTO debts (user_id, name, key, balance) VALUES (?,?,?,?)', (user_id, name, key, balance))
    conn.commit(); conn.close()

def init_default_debts(user_id):
    defaults = [
        ('Monobank', 'mono', 57000), ('ПУМБ', 'pumb', 32501),
        ('PrivatBank', 'privat', 0), ('Райффайзен', 'raiff', 0),
        ('Банк Восток', 'vostok', 0), ('Розтермінування', 'installment', 7601),
    ]
    conn = get_conn()
    for name, key, balance in defaults:
        if not conn.execute('SELECT id FROM debts WHERE user_id=? AND key=?', (user_id, key)).fetchone():
            conn.execute('INSERT INTO debts (user_id, name, key, balance) VALUES (?,?,?,?)', (user_id, name, key, balance))
    conn.commit(); conn.close()

def init_default_accounts(user_id):
    conn = get_conn()
    for key, name in DEFAULT_ACCOUNTS:
        conn.execute('INSERT OR IGNORE INTO accounts (user_id, key, name) VALUES (?,?,?)', (user_id, key, name))
    conn.commit(); conn.close()

def get_accounts(user_id):
    conn = get_conn()
    rows = conn.execute('SELECT key, name, balance FROM accounts WHERE user_id=? ORDER BY id', (user_id,)).fetchall()
    conn.close(); return rows

def acc_name(accounts, key):
    return next((a[1] for a in accounts if a[0] == key), key)

def update_account_balance(user_id, key, delta):
    conn = get_conn()
    conn.execute('UPDATE accounts SET balance=balance+?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND key=?',
                 (delta, user_id, key))
    conn.commit(); conn.close()

def set_account_balance(user_id, key, amount):
    conn = get_conn()
    conn.execute('UPDATE accounts SET balance=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND key=?',
                 (amount, user_id, key))
    conn.commit(); conn.close()

def do_transfer(user_id, from_key, to_key, amount):
    conn = get_conn()
    conn.execute('UPDATE accounts SET balance=balance-?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND key=?',
                 (amount, user_id, from_key))
    conn.execute('UPDATE accounts SET balance=balance+?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND key=?',
                 (amount, user_id, to_key))
    conn.execute('INSERT INTO transfers (user_id, from_key, to_key, amount, date) VALUES (?,?,?,?,?)',
                 (user_id, from_key, to_key, amount, date.today().isoformat()))
    conn.commit(); conn.close()

def get_investments(user_id):
    conn = get_conn()
    rows = conn.execute(
        'SELECT asset_key, asset_name, currency, amount, prev_amount, updated_at FROM investments WHERE user_id=?',
        (user_id,)
    ).fetchall()
    conn.close(); return rows

def update_investment(user_id, asset_key, asset_name, currency, new_amount):
    conn = get_conn()
    existing = conn.execute('SELECT amount FROM investments WHERE user_id=? AND asset_key=?', (user_id, asset_key)).fetchone()
    if existing:
        conn.execute('UPDATE investments SET prev_amount=amount, amount=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND asset_key=?',
                     (new_amount, user_id, asset_key))
    else:
        conn.execute('INSERT INTO investments (user_id, asset_key, asset_name, currency, amount, prev_amount) VALUES (?,?,?,?,?,?)',
                     (user_id, asset_key, asset_name, currency, new_amount, None))
    conn.commit(); conn.close()

# ─── Клавіатури ──────────────────────────────────────────────

def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('➕ Витрата', callback_data='add_expense'),
         InlineKeyboardButton('💰 Дохід', callback_data='add_income')],
        [InlineKeyboardButton('💳 Платіж по кредиту', callback_data='add_credit'),
         InlineKeyboardButton('💸 Переказ', callback_data='transfer')],
        [InlineKeyboardButton('📊 Статистика', callback_data='stats'),
         InlineKeyboardButton('💼 Рахунки', callback_data='accounts')],
        [InlineKeyboardButton('🏦 Борги', callback_data='debts'),
         InlineKeyboardButton('✏️ Оновити борг', callback_data='update_debt')],
        [InlineKeyboardButton('💹 Інвестиції', callback_data='investments')],
    ])

def categories_keyboard(categories):
    rows = []
    row = []
    for label, key in categories:
        row.append(InlineKeyboardButton(label, callback_data=f'cat_{key}'))
        if len(row) == 2:
            rows.append(row); row = []
    if row: rows.append(row)
    rows.append([InlineKeyboardButton('❌ Скасувати', callback_data='cancel')])
    return InlineKeyboardMarkup(rows)

def accounts_keyboard(accounts, prefix='acc'):
    rows = []
    for key, name, balance in accounts:
        rows.append([InlineKeyboardButton(f'{name}  ({balance:,.0f} ₴)', callback_data=f'{prefix}_{key}')])
    rows.append([InlineKeyboardButton('❌ Скасувати', callback_data='cancel')])
    return InlineKeyboardMarkup(rows)

def cancel_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton('❌ Скасувати', callback_data='cancel')]])

def invest_assets_keyboard():
    rows = [[InlineKeyboardButton(f'✏️ {label}', callback_data=f'inv_{key}')] for label, key, _ in INVEST_ASSETS]
    rows.append([InlineKeyboardButton('❌ Скасувати', callback_data='cancel')])
    return InlineKeyboardMarkup(rows)

# ─── Команди ─────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    init_default_debts(user_id)
    init_default_accounts(user_id)
    await update.message.reply_text(
        '👋 Привіт! Я твій фінансовий помічник.\n\n'
        'Слідкую за витратами, доходами, кредитами та рахунками.\n\n'
        'Обери дію 👇',
        reply_markup=main_menu_keyboard()
    )

async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text('Головне меню 👇', reply_markup=main_menu_keyboard())

async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text('🔄 Скинуто. Головне меню 👇', reply_markup=main_menu_keyboard())

# ─── ConversationHandler: транзакції ─────────────────────────

async def add_expense_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    context.user_data['tx_type'] = 'expense'
    await query.edit_message_text('📂 Обери категорію витрати:', reply_markup=categories_keyboard(EXPENSE_CATEGORIES))
    return CHOOSING_CATEGORY

async def add_income_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    context.user_data['tx_type'] = 'income'
    await query.edit_message_text('📂 Обери тип доходу:', reply_markup=categories_keyboard(INCOME_CATEGORIES))
    return CHOOSING_CATEGORY

async def add_credit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    context.user_data['tx_type'] = 'credit'
    await query.edit_message_text('💳 По якому кредиту платіж?', reply_markup=categories_keyboard(CREDIT_TYPES))
    return CHOOSING_CATEGORY

async def update_debt_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    context.user_data['action'] = 'update_debt'
    await query.edit_message_text('✏️ Який борг оновити?', reply_markup=categories_keyboard(CREDIT_TYPES))
    return CHOOSING_CATEGORY

async def set_account_balance_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user_id = update.effective_user.id
    accounts = get_accounts(user_id)
    context.user_data['bal_accounts'] = [(k, n) for k, n, b in accounts]
    context.user_data['bal_index'] = 0
    context.user_data['bal_results'] = {}
    key, name = accounts[0][0], accounts[0][1]
    total = len(accounts)
    await query.edit_message_text(
        f'💳 Встановлення балансів\n\n*1/{total}: {name}*\n\nВведи суму (₴) або /skip щоб пропустити:',
        parse_mode='Markdown', reply_markup=cancel_keyboard()
    )
    return BALANCE_NEXT

async def _balance_save_and_next(update: Update, context: ContextTypes.DEFAULT_TYPE, amount=None):
    user_id = update.effective_user.id
    accounts = context.user_data['bal_accounts']
    idx = context.user_data['bal_index']
    key, name = accounts[idx]

    if amount is not None:
        set_account_balance(user_id, key, amount)
        context.user_data['bal_results'][name] = amount

    idx += 1
    context.user_data['bal_index'] = idx

    if idx >= len(accounts):
        results = context.user_data.get('bal_results', {})
        if results:
            msg = '✅ Баланси встановлено!\n\n'
            for acc_n, amt in results.items():
                msg += f'  {acc_n}: *{amt:,.0f} ₴*\n'
        else:
            msg = '✅ Баланси не змінено.'
        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())
        context.user_data.clear(); return ConversationHandler.END

    total = len(accounts)
    nkey, nname = accounts[idx]
    await update.message.reply_text(
        f'*{idx+1}/{total}: {nname}*\n\nВведи суму (₴) або /skip:',
        parse_mode='Markdown', reply_markup=cancel_keyboard()
    )
    return BALANCE_NEXT

async def balance_next_enter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.replace(',', '.').strip()
    try:
        amount = float(text)
        if amount < 0: raise ValueError
    except ValueError:
        accounts = context.user_data['bal_accounts']
        idx = context.user_data['bal_index']
        total = len(accounts)
        name = accounts[idx][1]
        await update.message.reply_text(
            f'⚠️ Введи число, наприклад: 1500\n\n*{idx+1}/{total}: {name}*',
            parse_mode='Markdown', reply_markup=cancel_keyboard()
        )
        return BALANCE_NEXT
    return await _balance_save_and_next(update, context, amount)

async def balance_next_skip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _balance_save_and_next(update, context, None)

async def choose_category(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    category = query.data.replace('cat_', '')
    context.user_data['tx_category'] = category
    label = CATEGORY_LABELS.get(category, category)

    # Оновлення боргу — одразу до суми
    if context.user_data.get('action') == 'update_debt':
        await query.edit_message_text(
            f'✅ {label}\n\n💵 Введи нову суму боргу (₴):',
            reply_markup=cancel_keyboard()
        )
        return ENTERING_AMOUNT

    # Решта — вибір рахунку
    user_id = update.effective_user.id
    accounts = get_accounts(user_id)
    tx_type = context.user_data.get('tx_type', 'expense')
    prompt = '💳 З якого рахунку?' if tx_type in ('expense', 'credit') else '💳 На який рахунок?'
    await query.edit_message_text(f'✅ {label}\n\n{prompt}', reply_markup=accounts_keyboard(accounts))
    return CHOOSING_ACCOUNT

async def choose_account(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    account_key = query.data.replace('acc_', '')
    context.user_data['tx_account'] = account_key
    user_id = update.effective_user.id
    accounts = get_accounts(user_id)
    name = acc_name(accounts, account_key)

    category = context.user_data.get('tx_category', '')
    label = CATEGORY_LABELS.get(category, category)
    await query.edit_message_text(
        f'✅ {label} · {name}\n\n💵 Введи суму (наприклад: 350 або 1200.50):',
        reply_markup=cancel_keyboard()
    )
    return ENTERING_AMOUNT

async def enter_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.replace(',', '.').strip()
    try:
        amount = float(text)
        if amount < 0: raise ValueError
    except ValueError:
        await update.message.reply_text('⚠️ Введи коректну суму, наприклад: 350 або 1200.50',
                                        reply_markup=cancel_keyboard())
        return ENTERING_AMOUNT

    user_id = update.effective_user.id
    action = context.user_data.get('action')

    # Оновлення боргу
    if action == 'update_debt':
        key = context.user_data.get('tx_category')
        names = {'mono': 'Monobank', 'pumb': 'ПУМБ', 'privat': 'PrivatBank',
                 'raiff': 'Райффайзен', 'vostok': 'Банк Восток', 'installment': 'Розтермінування'}
        set_debt(user_id, names.get(key, key), key, amount)
        label = CATEGORY_LABELS.get(key, key)
        await update.message.reply_text(
            f'✅ Борг оновлено!\n\n{label}: *{amount:,.0f} ₴*',
            parse_mode='Markdown', reply_markup=main_menu_keyboard()
        )
        context.user_data.clear(); return ConversationHandler.END

    context.user_data['tx_amount'] = amount
    await update.message.reply_text(
        '📝 Додай нотатку (необовʼязково).\nАбо натисни /skip щоб пропустити:',
        reply_markup=cancel_keyboard()
    )
    return ENTERING_NOTE

async def enter_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _save_transaction(update, context, update.message.text.strip())

async def skip_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _save_transaction(update, context, '')

async def _save_transaction(update: Update, context: ContextTypes.DEFAULT_TYPE, note: str):
    user_id = update.effective_user.id
    tx_type = context.user_data.get('tx_type')
    category = context.user_data.get('tx_category')
    amount = context.user_data.get('tx_amount')
    account_key = context.user_data.get('tx_account', 'cash')

    add_transaction(user_id, tx_type, category, amount, note, account_key)

    # Оновлення балансу рахунку
    if tx_type == 'income':
        update_account_balance(user_id, account_key, +amount)
    elif tx_type in ('expense', 'credit'):
        update_account_balance(user_id, account_key, -amount)

    # Зменшення боргу при кредитному платежі
    if tx_type == 'credit':
        conn = get_conn()
        debt = conn.execute('SELECT balance FROM debts WHERE user_id=? AND key=?', (user_id, category)).fetchone()
        if debt:
            conn.execute('UPDATE debts SET balance=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND key=?',
                         (max(0, debt[0] - amount), user_id, category))
            conn.commit()
        conn.close()

    accounts = get_accounts(user_id)
    name = acc_name(accounts, account_key)
    label = CATEGORY_LABELS.get(category, category)
    type_emoji = {'expense': '➖', 'income': '➕', 'credit': '💳'}.get(tx_type, '')
    type_label = {'expense': 'Витрата', 'income': 'Дохід', 'credit': 'Платіж по кредиту'}.get(tx_type, '')

    msg = f'✅ Збережено!\n\n{type_emoji} {type_label}: *{amount:,.0f} ₴*\n📂 {label}\n💳 {name}'
    if note: msg += f'\n📝 {note}'

    await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())
    context.user_data.clear(); return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    context.user_data.clear()
    await query.edit_message_text('❌ Скасовано.', reply_markup=main_menu_keyboard())
    return ConversationHandler.END

# ─── ConversationHandler: переказ ────────────────────────────

async def transfer_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user_id = update.effective_user.id
    accounts = get_accounts(user_id)
    await query.edit_message_text(
        '💸 *Переказ між рахунками*\n\nЗ якого рахунку?',
        parse_mode='Markdown', reply_markup=accounts_keyboard(accounts, prefix='tfrom')
    )
    return TRANSFER_FROM

async def transfer_choose_from(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    from_key = query.data.replace('tfrom_', '')
    context.user_data['transfer_from'] = from_key
    user_id = update.effective_user.id
    accounts = get_accounts(user_id)
    from_name = acc_name(accounts, from_key)
    to_accounts = [(k, n, b) for k, n, b in accounts if k != from_key]
    await query.edit_message_text(
        f'💸 З: *{from_name}*\n\nНа який рахунок?',
        parse_mode='Markdown', reply_markup=accounts_keyboard(to_accounts, prefix='tto')
    )
    return TRANSFER_TO

async def transfer_choose_to(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    to_key = query.data.replace('tto_', '')
    context.user_data['transfer_to'] = to_key
    user_id = update.effective_user.id
    accounts = get_accounts(user_id)
    from_name = acc_name(accounts, context.user_data['transfer_from'])
    to_name = acc_name(accounts, to_key)
    await query.edit_message_text(
        f'💸 {from_name} → {to_name}\n\nВведи суму переказу (₴):',
        reply_markup=cancel_keyboard()
    )
    return TRANSFER_AMOUNT

async def transfer_enter_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.replace(',', '.').strip()
    try:
        amount = float(text)
        if amount <= 0: raise ValueError
    except ValueError:
        await update.message.reply_text('⚠️ Введи суму, наприклад: 500', reply_markup=cancel_keyboard())
        return TRANSFER_AMOUNT

    user_id = update.effective_user.id
    from_key = context.user_data['transfer_from']
    to_key = context.user_data['transfer_to']
    accounts = get_accounts(user_id)
    from_name = acc_name(accounts, from_key)
    to_name = acc_name(accounts, to_key)

    do_transfer(user_id, from_key, to_key, amount)

    await update.message.reply_text(
        f'✅ Переказ виконано!\n\n💸 *{amount:,.0f} ₴*\n{from_name} → {to_name}',
        parse_mode='Markdown', reply_markup=main_menu_keyboard()
    )
    context.user_data.clear(); return ConversationHandler.END

# ─── Рахунки / Баланс ────────────────────────────────────────

async def show_accounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user_id = update.effective_user.id
    accounts = get_accounts(user_id)
    total = sum(a[2] for a in accounts)
    msg = '💼 *Мої рахунки*\n\n'
    for key, name, balance in accounts:
        emoji = '✅' if balance >= 0 else '⚠️'
        msg += f'{emoji} {name}: *{balance:,.0f} ₴*\n'
    msg += f'\n📌 Всього: *{total:,.0f} ₴*'
    await query.edit_message_text(
        msg, parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton('✏️ Встановити баланс', callback_data='set_account_balance')],
            [InlineKeyboardButton('🔙 Меню', callback_data='back_menu')],
        ])
    )

# ─── Статистика ──────────────────────────────────────────────

async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user_id = update.effective_user.id
    rows = get_month_stats(user_id)
    now = datetime.now()

    total_income  = sum(r[2] for r in rows if r[0] == 'income')
    total_expense = sum(r[2] for r in rows if r[0] == 'expense')
    total_credit  = sum(r[2] for r in rows if r[0] == 'credit')

    income_by_cat  = {}
    expense_by_cat = {}
    for r in rows:
        if r[0] == 'income':  income_by_cat[r[1]]  = income_by_cat.get(r[1], 0)  + r[2]
        if r[0] == 'expense': expense_by_cat[r[1]] = expense_by_cat.get(r[1], 0) + r[2]

    months_ua = ['','Січень','Лютий','Березень','Квітень','Травень','Червень',
                 'Липень','Серпень','Вересень','Жовтень','Листопад','Грудень']
    msg = f'📊 *{months_ua[now.month]} {now.year}*\n\n'
    msg += f'💰 Доходи: *{total_income:,.0f} ₴*\n'
    msg += f'➖ Витрати: *{total_expense:,.0f} ₴*\n'
    msg += f'💳 Кредити: *{total_credit:,.0f} ₴*\n'
    balance = total_income - total_expense - total_credit
    msg += f'\n{"✅" if balance >= 0 else "⚠️"} Залишок: *{balance:,.0f} ₴*\n'

    if income_by_cat:
        msg += '\n💚 *Доходи по джерелах:*\n'
        for cat, amt in sorted(income_by_cat.items(), key=lambda x: -x[1]):
            msg += f'  {CATEGORY_LABELS.get(cat, cat)}: {amt:,.0f} ₴\n'

    if expense_by_cat:
        msg += '\n📂 *Витрати по категоріях:*\n'
        for cat, amt in sorted(expense_by_cat.items(), key=lambda x: -x[1]):
            msg += f'  {CATEGORY_LABELS.get(cat, cat)}: {amt:,.0f} ₴\n'

    if not rows:
        msg = '📊 За цей місяць ще немає записів.\n\nДодай першу транзакцію! 👇'

    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())

async def show_debts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user_id = update.effective_user.id
    debts = get_debts(user_id)
    if not debts:
        await query.edit_message_text('🏦 Боргів не знайдено.', reply_markup=main_menu_keyboard()); return
    total = sum(d[2] for d in debts)
    msg = '🏦 *Поточні борги:*\n\n'
    for name, key, balance in debts:
        emoji = CATEGORY_LABELS.get(key, '💳').split()[0]
        msg += f'{emoji} {name}: *{balance:,.0f} ₴*\n'
    msg += f'\n📌 Всього: *{total:,.0f} ₴*'
    await query.edit_message_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())

# ─── Інвестиції ──────────────────────────────────────────────

async def show_investments(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer('Завантажую ціни...')
    user_id = update.effective_user.id
    invests = get_investments(user_id)
    inv_map = {r[0]: r for r in invests}
    prices = fetch_prices()
    errors = []
    if 'btc' not in prices: errors.append('крипто')
    if 'eur_uah' not in prices: errors.append('EUR/UAH')
    price_note = f'\n⚠️ _Не вдалось отримати курс: {", ".join(errors)}_' if errors else ''
    msg = '💹 *Мої інвестиції*\n\n'
    for label, key, currency in INVEST_ASSETS:
        if key in inv_map:
            _, name, cur, qty, prev_qty, updated = inv_map[key]
            if key in ('btc', 'eth') and 'btc' in prices:
                price = prices[key]
                value = qty * price
                sym = '₿' if key == 'btc' else 'Ξ'
                msg += f'{label}: *${value:,.2f}*\n  {sym} {qty} × ${price:,.0f}\n'
                if prev_qty is not None and prev_qty != qty:
                    diff = value - prev_qty * price
                    msg += f'  {"📈" if diff >= 0 else "📉"} {"+" if diff >= 0 else ""}${diff:,.2f}\n'
            elif key == 'eur':
                msg += f'{label}: *€{qty:,.2f}*\n'
                if 'eur_uah' in prices:
                    msg += f'  ≈ ₴{qty * prices["eur_uah"]:,.0f} (курс {prices["eur_uah"]:.1f})\n'
            elif key == 'inzhur':
                msg += f'{label}: *₴{qty:,.2f}*\n  _{updated[:10] if updated else ""}_\n'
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
    query = update.callback_query; await query.answer()
    await query.edit_message_text('💹 Який актив оновити?', reply_markup=invest_assets_keyboard())
    return INVEST_CHOOSING

async def invest_choose_asset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    asset_key = query.data.replace('inv_', '')
    asset_info = next((a for a in INVEST_ASSETS if a[1] == asset_key), None)
    if not asset_info: return ConversationHandler.END
    context.user_data['inv_key'] = asset_key
    context.user_data['inv_name'] = asset_info[0]
    context.user_data['inv_currency'] = asset_info[2]
    hints = {'btc': 'Введи кількість BTC (наприклад: 0.0005):',
             'eth': 'Введи кількість ETH (наприклад: 0.01):',
             'eur': 'Введи суму в євро (наприклад: 350):'}
    hint = hints.get(asset_key, 'Введи поточну вартість у ₴ (наприклад: 2500):')
    await query.edit_message_text(f'💹 {asset_info[0]}\n\n{hint}', reply_markup=cancel_keyboard())
    return INVEST_ENTERING

async def invest_enter_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.replace(',', '.').strip()
    try:
        amount = float(text)
        if amount < 0: raise ValueError
    except ValueError:
        await update.message.reply_text('⚠️ Введи коректну суму, наприклад: 125.50', reply_markup=cancel_keyboard())
        return INVEST_ENTERING
    user_id = update.effective_user.id
    key = context.user_data['inv_key']
    name = context.user_data['inv_name']
    currency = context.user_data['inv_currency']
    sym = '$' if currency == 'USD' else ('€' if currency == 'EUR' else '₴')
    prev_map = {r[0]: r for r in get_investments(user_id)}
    prev_amount = prev_map[key][3] if key in prev_map else None
    update_investment(user_id, key, name, currency, amount)
    msg = f'✅ {name} оновлено: *{sym}{amount:,.2f}*'
    if prev_amount is not None:
        diff = amount - prev_amount
        msg += f'\n{"📈" if diff >= 0 else "📉"} Зміна: {"+" if diff >= 0 else ""}{sym}{diff:,.2f}'
    await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=main_menu_keyboard())
    context.user_data.clear(); return ConversationHandler.END

async def back_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    await query.edit_message_text('Головне меню 👇', reply_markup=main_menu_keyboard())

# ─── Нагадування ─────────────────────────────────────────────

async def send_reminder(context: ContextTypes.DEFAULT_TYPE):
    await context.bot.send_message(
        chat_id=context.job.data,
        text='🔔 Не забудь внести витрати за сьогодні! 👇',
        reply_markup=main_menu_keyboard()
    )

async def setup_reminder(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    context.job_queue.run_daily(
        send_reminder, time=datetime.strptime('20:00', '%H:%M').time(),
        data=user_id, name=str(user_id)
    )
    await update.message.reply_text('✅ Нагадування налаштовано! Щодня о 20:00 🔔')

# ─── Запуск ──────────────────────────────────────────────────

def main():
    init_db()
    app = Application.builder().token(TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(add_expense_start,          pattern='^add_expense$'),
            CallbackQueryHandler(add_income_start,           pattern='^add_income$'),
            CallbackQueryHandler(add_credit_start,           pattern='^add_credit$'),
            CallbackQueryHandler(update_debt_start,          pattern='^update_debt$'),
            CallbackQueryHandler(set_account_balance_start,  pattern='^set_account_balance$'),
        ],
        states={
            CHOOSING_CATEGORY: [
                CallbackQueryHandler(choose_category, pattern='^cat_'),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
            CHOOSING_ACCOUNT: [
                CallbackQueryHandler(choose_account, pattern='^acc_'),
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
            BALANCE_NEXT: [
                CommandHandler('skip', balance_next_skip),
                MessageHandler(filters.TEXT & ~filters.COMMAND, balance_next_enter),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
        },
        fallbacks=[CallbackQueryHandler(cancel, pattern='^cancel$')],
    )

    invest_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(invest_update_start, pattern='^invest_update$')],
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

    transfer_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(transfer_start, pattern='^transfer$')],
        states={
            TRANSFER_FROM: [
                CallbackQueryHandler(transfer_choose_from, pattern='^tfrom_'),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
            TRANSFER_TO: [
                CallbackQueryHandler(transfer_choose_to, pattern='^tto_'),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
            TRANSFER_AMOUNT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, transfer_enter_amount),
                CallbackQueryHandler(cancel, pattern='^cancel$'),
            ],
        },
        fallbacks=[CallbackQueryHandler(cancel, pattern='^cancel$')],
    )

    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('menu', menu))
    app.add_handler(CommandHandler('reset', reset))
    app.add_handler(CommandHandler('reminder', setup_reminder))
    app.add_handler(conv_handler)
    app.add_handler(invest_handler)
    app.add_handler(transfer_handler)
    app.add_handler(CallbackQueryHandler(show_stats,       pattern='^stats$'))
    app.add_handler(CallbackQueryHandler(show_accounts,    pattern='^accounts$'))
    app.add_handler(CallbackQueryHandler(show_debts,       pattern='^debts$'))
    app.add_handler(CallbackQueryHandler(show_investments, pattern='^investments$'))
    app.add_handler(CallbackQueryHandler(back_menu,        pattern='^back_menu$'))

    logger.info('Бот запущено ✅')
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
