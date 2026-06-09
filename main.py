import json
import os
import sqlite3
from aiogram import Bot, Dispatcher, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.storage.memory import MemoryStorage
from aiohttp import web
from datetime import datetime

# ========== ЗАГРУЗКА КОНФИГА ==========
with open("config.json", "r", encoding="utf-8") as f:
    config = json.load(f)
with open("products.json", "r", encoding="utf-8") as f:
    products_list = json.load(f)

TOKEN = config.get("bot_token")
ADMIN_ID = config.get("admin_id")
WALLET_TONKEEPER = config.get("wallet_tonkeeper")

bot = Bot(token=TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

# ========== БАЗА ДАННЫХ ==========
def init_db():
    conn = sqlite3.connect("shop.db")
    cursor = conn.cursor()
    cursor.execute("DROP TABLE IF EXISTS products")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            category TEXT,
            name TEXT,
            description TEXT,
            price REAL
        )
    """)
    for p in products_list:
        cursor.execute(
            "INSERT INTO products (id, category, name, description, price) VALUES (?, ?, ?, ?, ?)",
            (p["id"], p["category"], p["name"], p["description"], p["price"])
        )
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            product_name TEXT,
            price REAL,
            country TEXT,
            region TEXT,
            address TEXT,
            status TEXT,
            created_at TEXT
        )
    """)
    conn.commit()
    conn.close()

init_db()

# ========== СОСТОЯНИЯ ==========
class OrderStates(StatesGroup):
    waiting_for_country = State()
    waiting_for_region = State()
    waiting_for_address = State()

# ========== КЛАВИАТУРЫ ==========
def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🧸 Ассортимент", callback_data="cat_Ассортимент")],
        [InlineKeyboardButton(text="👕 TGK Packs", callback_data="cat_TGK Packs")],
        [InlineKeyboardButton(text="🛟 Поддержка", callback_data="support")]
    ])

def products_by_cat(category):
    conn = sqlite3.connect("shop.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, price FROM products WHERE category = ?", (category,))
    rows = cursor.fetchall()
    conn.close()
    buttons = [[InlineKeyboardButton(text=f"{r[1]} — {r[2]}$", callback_data=f"prod_{r[0]}")] for r in rows]
    buttons.append([InlineKeyboardButton(text="⬅️ Главное меню", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def countries_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇷🇺 Россия", callback_data="country_Россия")],
        [InlineKeyboardButton(text="🇧🇾 Беларусь", callback_data="country_Беларусь")],
        [InlineKeyboardButton(text="🇺🇦 Украина", callback_data="country_Украина")],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="main_menu")]
    ])

def regions_kb(country):
    regions = {
        "Россия": ["Москва + регион", "Санкт-Петербург + регион", "Краснодар + регион"],
        "Беларусь": ["Минск + регион"],
        "Украина": ["Киев + область", "Харьков + область", "Одесса + область", "Львов + область", "Днепр + область", "Ровно + область"]
    }
    buttons = [[InlineKeyboardButton(text=r, callback_data=f"region_{r}")] for r in regions.get(country, [])]
    buttons.append([InlineKeyboardButton(text="⬅️ Назад к странам", callback_data="back_countries")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# ========== ХЕНДЛЕРЫ ==========
@dp.message(Command("start"))
async def start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("👋 Добро пожаловать.\nВыберите категорию:", reply_markup=main_menu())

@dp.callback_query(F.data == "main_menu")
async def main_menu_handler(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("Выберите категорию:", reply_markup=main_menu())

@dp.callback_query(F.data.startswith("cat_"))
async def show_products(callback: types.CallbackQuery):
    cat = callback.data.split("_")[1]
    await callback.message.edit_text(f"Товары в категории {cat}:", reply_markup=products_by_cat(cat))

@dp.callback_query(F.data.startswith("prod_"))
async def show_product(callback: types.CallbackQuery, state: FSMContext):
    prod_id = int(callback.data.split("_")[1])
    conn = sqlite3.connect("shop.db")
    cursor = conn.cursor()
    cursor.execute("SELECT name, description, price, category FROM products WHERE id = ?", (prod_id,))
    prod = cursor.fetchone()
    conn.close()
    if prod:
        name, desc, price, cat = prod
        await state.update_data(prod_id=prod_id, name=name, price=price, category=cat)
        text = f"{name}\n\n{desc}\n\nЦена: {price}$"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Купить", callback_data="buy")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"cat_{cat}")]
        ])
        await callback.message.edit_text(text, reply_markup=kb)

@dp.callback_query(F.data == "buy")
async def buy_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.edit_text("Выберите страну:", reply_markup=countries_kb())
    await state.set_state(OrderStates.waiting_for_country)

@dp.callback_query(F.data == "back_countries")
async def back_countries(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.edit_text("Выберите страну:", reply_markup=countries_kb())
    await state.set_state(OrderStates.waiting_for_country)

@dp.callback_query(OrderStates.waiting_for_country, F.data.startswith("country_"))
async def set_country(callback: types.CallbackQuery, state: FSMContext):
    country = callback.data.split("_")[1]
    await state.update_data(country=country)
    await callback.message.edit_text(f"Выберите регион в {country}:", reply_markup=regions_kb(country))
    await state.set_state(OrderStates.waiting_for_region)

@dp.callback_query(OrderStates.waiting_for_region, F.data.startswith("region_"))
async def set_region(callback: types.CallbackQuery, state: FSMContext):
    region = callback.data.split("_")[1]
    await state.update_data(region=region)
    
    data = await state.get_data()
    text = (f"✅ Ваш заказ:\n\n"
            f"Товар: {data['name']}\n"
            f"Цена: {data['price']}$\n"
            f"Страна: {data['country']}\n"
            f"Регион: {region}\n\n"
            f"💎 Оплата на кошелек Tonkeeper:\n{WALLET_TONKEEPER}\n\n"
            f"После оплаты напишите адрес доставки.")
    
    await callback.message.edit_text(text)
    await callback.message.answer("📦 Введите ваш адрес доставки (город, улица, дом):")
    await state.set_state(OrderStates.waiting_for_address)

@dp.message(OrderStates.waiting_for_address)
async def save_order(message: types.Message, state: FSMContext):
    data = await state.get_data()
    address = message.text
    
    conn = sqlite3.connect("shop.db")
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO orders (user_id, username, product_name, price, country, region, address, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (message.from_user.id, message.from_user.username, data['name'], data['price'], 
          data['country'], data['region'], address, "waiting", datetime.now().isoformat()))
    conn.commit()
    conn.close()
    
    admin_text = (f"📦 НОВЫЙ ЗАКАЗ\n\n"
                  f"Пользователь: @{message.from_user.username or message.from_user.id}\n"
                  f"Товар: {data['name']}\n"
                  f"Сумма: {data['price']}$\n"
                  f"Страна: {data['country']}\n"
                  f"Регион: {data['region']}\n"
                  f"Адрес: {address}")
    await bot.send_message(ADMIN_ID, admin_text)
    
    await message.answer("✅ Заказ отправлен администратору. Ожидайте подтверждения.")
    await state.clear()

@dp.callback_query(F.data == "support")
async def support(callback: types.CallbackQuery):
    await callback.message.answer("📩 Связь с администратором: @Tifon_Support\nИли напишите вопрос сюда, я передам.")
    await callback.answer()

# ========== ВЕБХУК ==========
async def handle_webhook(request):
    update = types.Update(**(await request.json()))
    await dp.feed_update(bot, update)
    return web.Response()

async def on_startup():
    webhook_url = f"https://{os.environ['RENDER_EXTERNAL_URL']}/webhook"
    await bot.set_webhook(webhook_url)

async def main():
    app = web.Application()
    app.router.add_post("/webhook", handle_webhook)
    await on_startup()
    return app

if __name__ == "__main__":
    web.run_app(main(), host="0.0.0.0", port=10000)