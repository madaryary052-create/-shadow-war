# -*- coding: utf-8 -*-
# Shadow Empire War Bot — نسخهٔ ۱۴ (۳۱ کشور، شهر، روستا، کارگاه، ارتش)
# اجرا: pip install "python-telegram-bot>=21"  سپس  python main.py

import asyncio
import fcntl
import json
import os
import sys
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, WebAppInfo
from telegram.error import BadRequest
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes,
    MessageHandler, filters,
)

from world import WORLD, ORDER
from gamecore import *  # noqa
from downloader import dl_info_cmd, dl_link_cmd
import gamecore
import rankcard

DATA_FILE = "countries.json"
PANELS_FILE = "panels.json"
GIFTS_FILE = "giftcodes.json"
TOKEN_FILE = os.path.expanduser("~/.bot_token")
MINIAPP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "miniapp_url.txt")

VERSION = "20"
OWNER_ID = 8797582237
START_MONEY = 5_000_000
TAX_OPTIONS = [0, 5, 10, 15, 20, 25, 30]

# شش ردهٔ شهر: (قیمت، درآمد ساعتی)
TIERS = [
    (800_000,      40_000),
    (1_500_000,    85_000),
    (4_000_000,   250_000),
    (10_000_000,  700_000),
    (22_000_000, 1_700_000),
    (80_000_000, 7_000_000),
]

VILLAGE_FACTORS = [0.18, 0.24, 0.30]
VILLAGE_PAYBACK = 18
VILLAGE_COLORS = ["⬜", "🟥", "🟧", "🟩"]

SOURCE_INCOME_PER_LEVEL = 6_000
SOURCE_MAX_LEVEL = 10
SOURCE_COSTS = [20_000, 24_000, 29_000, 35_000, 42_000,
                50_000, 60_000, 72_000, 85_000, 100_000]

CITY_AREA = [3_000, 5_000, 8_000, 12_000, 18_000, 30_000]   # کیلومتر مربع
VILLAGE_AREA = 500
ATTACK_COOLDOWN = 2 * 3600   # هر ۲ ساعت یک حمله
BARRACKS_COST = 5_000_000
UNIT_COST = 1_000_000
AIRPORT_COST = 10_000_000
PLANE_COST = 4_000_000
UNIT_POWER = 100
PLANE_POWER = 500

RANKS = [(0, "تازه‌کار"), (500, "سرباز"), (1500, "سرجوخه"),
         (4000, "گروهبان"), (10000, "ستوان"), (25000, "سروان")]


# ---------------- توکن و قفل ----------------
def _get_token():
    env = os.environ.get("BOT_TOKEN")
    if env:
        return env.strip()
    if os.path.exists(TOKEN_FILE):
        cached = open(TOKEN_FILE, encoding="utf-8").read().strip()
        if cached:
            return cached
    t = input("توکن ربات را پیست کن و Enter بزن: ").strip()
    try:
        open(TOKEN_FILE, "w", encoding="utf-8").write(t)
    except OSError:
        pass
    return t


BOT_TOKEN = _get_token()
if not BOT_TOKEN:
    print("توکن ربات پیدا نشد (متغیر BOT_TOKEN را تنظیم کن)")
    sys.exit(1)

LOCK_FILE = os.path.expanduser("~/.wargame.lock")
_lock_handle = open(LOCK_FILE, "w")
try:
    fcntl.flock(_lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    print("یک نسخهٔ دیگر از ربات همین حالا در حال اجراست. اول آن را ببند (Ctrl+C) بعد دوباره اجرا کن.")
    sys.exit(1)


# ---------------- ذخیره‌سازی پنل‌ها ----------------
PANELS_FILE = "panels.json"
PANELS = read_json(PANELS_FILE)


def save_panels():
    with open(PANELS_FILE, "w", encoding="utf-8") as f:
        json.dump(PANELS, f, ensure_ascii=False)


# ---------------- نمایش ----------------
def country_kb():
    rows, row = [], []
    for name in ORDER:
        row.append(InlineKeyboardButton(f"{WORLD[name]['f']} {oldc(name)}",
                                        callback_data=f"pick:{name}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(rows)


def miniapp_url():
    env = os.environ.get("MINIAPP_URL")
    if env and env.startswith("https://"):
        return env
    if os.path.exists(MINIAPP_FILE):
        u = open(MINIAPP_FILE, encoding="utf-8").read().strip()
        if u.startswith("https://"):
            return u
    return None


def main_kb(private=False, is_owner=False):
    rows = [
        [InlineKeyboardButton("🏙 شهرها", callback_data="cities"),
         InlineKeyboardButton("🏭 کارگاه‌ها", callback_data="sources")],
        [InlineKeyboardButton("⚔️ ارتش", callback_data="army"),
         InlineKeyboardButton("💰 مالیات", callback_data="tax")],
        [InlineKeyboardButton("🌍 سرزمین و جنگ", callback_data="war"),
         InlineKeyboardButton("🏆 برترین‌ها", callback_data="top")],
        [InlineKeyboardButton("👥 مردم سرزمین", callback_data="people"),
         InlineKeyboardButton("🤝 اتحاد", callback_data="ally")],
        [InlineKeyboardButton("🏠 خانه‌ها", callback_data="houses")],
        [InlineKeyboardButton("⚙️ تنظیمات", callback_data="settings")],
    ]
    url = miniapp_url()
    top = []
    if url and private:
        top.append(InlineKeyboardButton("📱 بازی کامل (مینی‌اپ)", web_app=WebAppInfo(url=url)))
    elif url:
        top.append(InlineKeyboardButton("📱 بازی کامل (مینی‌اپ)", url=url))
    top.append(InlineKeyboardButton("📖 راهنما", url="https://t.me/Game1ion"))
    rows.insert(0, top)
    if is_owner:
        rows.append([InlineKeyboardButton("🛡 پنل مدیریت", callback_data="adminpanel")])
    return InlineKeyboardMarkup(rows)


def settings_kb(p):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️ تغییر نام", callback_data="rename"),
         InlineKeyboardButton("🎁 کد هدیه", callback_data="gift")],
        [InlineKeyboardButton("🔄 تغییر کشور", callback_data="chgcountry")],
        [InlineKeyboardButton("🛒 خرید همه", callback_data="buyall")],
        [InlineKeyboardButton("بازگشت", callback_data="back")],
    ])


def cities_kb(p):
    rows = []
    for i, (name, cost, inc) in enumerate(cities(p)):
        if i in p["built"]:
            rows.append([InlineKeyboardButton(f"✅ {name} — روستاها", callback_data=f"vil:{i}")])
        elif city_locked(p, i):
            rows.append([InlineKeyboardButton(
                f"🔒 {name} — {fmt(cost)} (قفل)", callback_data=f"build:{i}")])
        else:
            rows.append([InlineKeyboardButton(
                f"🏙 {name} — {fmt(cost)} (ساعتی {fmt(inc)})", callback_data=f"build:{i}")])
    rows.append([InlineKeyboardButton("بازگشت", callback_data="back")])
    return InlineKeyboardMarkup(rows)


def villages_kb(p):
    rows = []
    if not p["built"]:
        rows.append([InlineKeyboardButton("اول یک شهر بساز", callback_data="noop")])
    for ci in p["built"]:
        name = cities(p)[ci][0]
        bought = len(p["villages"].get(str(ci), []))
        color = VILLAGE_COLORS[min(bought, 3)]
        rows.append([InlineKeyboardButton(f"{color} {name}", callback_data=f"vil:{ci}")])
    rows.append([InlineKeyboardButton("بازگشت", callback_data="back")])
    return InlineKeyboardMarkup(rows)


def city_villages_kb(p, ci):
    rows, row = [], []
    bought = p["villages"].get(str(ci), [])
    for vi in range(3):
        vn = village_info(p, ci, vi)[0]
        if vi in bought:
            row.append(InlineKeyboardButton(f"🟩 {vn}", callback_data="noop"))
        else:
            row.append(InlineKeyboardButton(vn, callback_data=f"buyvil:{ci}:{vi}"))
    rows.append(row)
    rows.append([InlineKeyboardButton("بازگشت", callback_data="villages")])
    return InlineKeyboardMarkup(rows)


def sources_kb(p):
    rows = []
    if not p["built"]:
        rows.append([InlineKeyboardButton("اول یک شهر بساز", callback_data="noop")])
    for ci in p["built"]:
        name = cities(p)[ci][0]
        total = sum(source_level(p, ci, si) for si in range(len(source_names(p))))
        rows.append([InlineKeyboardButton(f"🏭 {name} (جمع لول {total})",
                                          callback_data=f"src:{ci}")])
    rows.append([InlineKeyboardButton("بازگشت", callback_data="back")])
    return InlineKeyboardMarkup(rows)


def city_sources_kb(p, ci):
    rows = []
    for si, sname in enumerate(source_names(p)):
        lvl = source_level(p, ci, si)
        if lvl >= SOURCE_MAX_LEVEL:
            rows.append([InlineKeyboardButton(f"✅ {sname} — لول {SOURCE_MAX_LEVEL}",
                                              callback_data="noop")])
        else:
            rows.append([InlineKeyboardButton(
                f"⬆️ {sname} (لول {lvl} → {lvl + 1}) — {fmt(source_cost(lvl))}",
                callback_data=f"up:{ci}:{si}")])
    rows.append([InlineKeyboardButton("⏫ ارتقای کامل", callback_data=f"upall:{ci}")])
    rows.append([InlineKeyboardButton("بازگشت", callback_data="sources")])
    return InlineKeyboardMarkup(rows)


def houses_kb(p):
    rows = []
    for n in (5, 25, 50):
        rows.append([InlineKeyboardButton(
            f"🏠 خرید {n} خانه — {fmt(HOUSE_COST * n)}", callback_data=f"house:{n}")])
    rows.append([InlineKeyboardButton("بازگشت", callback_data="back")])
    return InlineKeyboardMarkup(rows)


def army_kb(p):
    rows = [[InlineKeyboardButton("🧑‍🤝‍🧑 مردم ارتش", callback_data="roster")],
            [InlineKeyboardButton("🏆 برترین‌های ارتش", callback_data="toparmy")],
            [InlineKeyboardButton("بازگشت", callback_data="back")]]
    return InlineKeyboardMarkup(rows)


def army_type_text(p, t):
    lu = legend_units(p)
    lines = [f"{SOLDIER_ICON[t]} {lu[t]}", "",
             f"قدرت پایه: {SOLDIER_POWER[t]}", ""]
    for g in range(3):
        lines.append(f"• {lu[t]} {GRADE_LABELS[t][g]} — هر نفر {fmt(soldier_cost(t, g))} — قدرت {int(SOLDIER_POWER[t] * SOLDIER_GMULT[g])}")
    lines += ["", f"هر بار زدن دکمه، ۳ نفر خریده می‌شود.",
              f"🧑‍🤝‍🧑 غیرنظامی موجود: {count_civs(p)}"]
    return "\n".join(lines)


def army_type_kb(p, t):
    rows = []
    for g in range(3):
        total = soldier_cost(t, g) * 3
        rows.append([InlineKeyboardButton(
            f"{GRADE_LABELS[t][g]} ×۳ — {fmt(total)} ({count_civs(p, g)} نفر داری)",
            callback_data=f"buy3:{t}:{g}")])
    rows.append([InlineKeyboardButton("⬅️ برگشت", callback_data="army")])
    return InlineKeyboardMarkup(rows)


def elite_kb(p):
    rows = []
    for g, lbl in ((2, "🟣 افسانه‌ای"), (1, "🔵 کمیاب")):
        if count_civs(p, g) > 0:
            rows.append([InlineKeyboardButton(f"{lbl} — {count_civs(p, g)} نفر → تبدیل",
                                              callback_data=f"eli:g:{g}")])
    rows.append([InlineKeyboardButton("⬅️ برگشت", callback_data="army")])
    return InlineKeyboardMarkup(rows)


def elite_type_kb(p, g):
    lu = legend_units(p)
    rows = [[InlineKeyboardButton(f"{SOLDIER_ICON[t]} {lu[t]}", callback_data=f"eli:set:{g}:{t}")] for t in range(4)]
    rows.append([InlineKeyboardButton("⬅️ برگشت", callback_data="elite")])
    return InlineKeyboardMarkup(rows)


def tax_kb(current):
    rows, row = [], []
    for t in TAX_OPTIONS:
        mark = "✅ " if t == current else ""
        row.append(InlineKeyboardButton(f"{mark}{t}%", callback_data=f"settax:{t}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("بازگشت", callback_data="back")])
    return InlineKeyboardMarkup(rows)


def esc(s):
    return _html.escape(str(s or ""))



async def _avatar_bytes(context, uid):
    try:
        photos = await context.bot.get_user_profile_photos(int(uid), limit=1)
        if photos and photos.total_count:
            f = await context.bot.get_file(photos.photos[0][0].file_id)
            return bytes(await f.download_as_bytearray())
    except Exception:
        pass
    return None


async def send_top_card(q, context, uid):
    rows_raw = gamecore._ranked("income", 10)
    rows_raw = [(u, pl) for u, pl in rows_raw if city_income(pl) > 0 or pl.get("built")]
    if not rows_raw:
        await show(q, "هنوز کسی بازی رو شروع نکرده 🏆",
                   InlineKeyboardMarkup([[InlineKeyboardButton("بازگشت", callback_data="back")]]))
        return
    avs = await asyncio.gather(*[_avatar_bytes(context, u) for u, _ in rows_raw])
    rows = []
    for i, ((u, pl), av) in enumerate(zip(rows_raw, avs), 1):
        name = pl.get("owner") or "بدون نام"
        country = oldc(pl.get("country") or "")
        sub = f"{country} · {len(pl.get('built') or [])} شهر"
        rows.append({"i": i, "name": name, "sub": sub,
                     "value": fmt(city_income(pl)), "avatar": av})
    me = get_player(uid)
    my_line = f"{me.get('owner') or 'تو'} — {fmt(city_income(me))} در ساعت"
    buf = await asyncio.to_thread(rankcard.render_card, rows, my_line)
    try:
        await q.answer()
    except Exception:
        pass
    await q.message.reply_photo(
        photo=buf,
        caption="🏆 برترین کشورها — بر اساس درآمد ساعتی",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("بازگشت", callback_data="back")]]))


async def show(q, text, kb):
    try:
        await q.answer()
    except Exception:
        pass
    try:
        await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
    except BadRequest as e:
        if "not modified" in str(e).lower():
            return
        try:
            await q.edit_message_text(text, reply_markup=kb)
        except BadRequest as e2:
            if "not modified" not in str(e2).lower():
                raise


# ---------------- هندلرها ----------------
LAST_PANEL = {}


def new_panel_message(msg, uid):
    PANELS[str(msg.message_id)] = str(uid)
    save_panels()


async def cleanup_old_panel(context, uid, chat_id):
    """همهٔ پیام‌های پنل قبلی این کاربر را پاک می‌کند."""
    ids = [mid for mid, owner in list(PANELS.items()) if owner == str(uid)]
    old = LAST_PANEL.get(str(uid))
    if old and str(old[1]) not in ids:
        ids.append(str(old[1]))
    for mid in ids:
        try:
            await context.bot.delete_message(chat_id, int(mid))
        except Exception:
            pass
        PANELS.pop(mid, None)
    save_panels()


WELCOME_TEXT = (
    "⚔️ <b>ربات سرگرمی SHADOW EMPIRE WAR</b>\n"
    "\n"
    "🗺 یه امپراتوری برای خودت بساز — از صفر تا فتح سرزمین!\n"
    "\n"
    "🏙 <b>شهر و روستا و کارگاه بساز</b> و درآمد ساعتی بگیر\n"
    "🏠 <b>خانه بساز</b> تا مردم زیاد شن؛ مردم کمیاب و افسانه‌ای استخدام کن\n"
    "🪖 <b>ارتش افسانه‌ای:</b> سرباز، سواره، کمان‌دار، نیزه‌دار — ارتقا تا ۵\n"
    "👑 <b>پادشاه و ملکه و اعظم</b> انتخاب کن: تا ۳۵٪ درآمد بیشتر\n"
    "🤝 <b>اتحاد ببند</b>، فرزندان را ازدواج بده و پادشاهی جدید بساز\n"
    "⚔️ با ریپلای <b>«حمله»</b> و <b>«همکاری»</b> به بقیه حمله کن و غنیمت بگیر\n"
    "\n"
    "✨ <b>چرا ما؟</b>\n"
    "⚡ پاسخگویی سریع\n"
    "🆕 آپدیت‌های جدید هر هفته\n"
    "🏆 جدول برترین‌ها و رقابت با بقیه\n"
    "🆓 کاملاً رایگان\n"
    "\n"
    "🎁 هدیهٔ شروع: ۵ میلیون سکه!\n"
    "کافیه روی «شروع بازی» بزنی تا کشورت رو انتخاب کنی 👇"
)


def welcome_kb(private=True, is_owner=False):
    rows = []
    url = miniapp_url()
    if private and url:
        rows.append([InlineKeyboardButton("📱 شروع بازی (مینی‌اپ)",
                                          web_app=WebAppInfo(url=url))])
    elif url:
        rows.append([InlineKeyboardButton("📱 شروع بازی (مینی‌اپ)", url=url)])
    rows.append([InlineKeyboardButton("➕ افزودن من به گروه",
                                      url="https://t.me/ShadowEmpireWarBot?startgroup=true")])
    rows.append([InlineKeyboardButton("🏰 کانال بازی", url="https://t.me/Game1ion")])
    rows.append([InlineKeyboardButton("📖 راهنمای کامل", url="https://t.me/Game1ion")])
    if is_owner:
        rows.append([InlineKeyboardButton("🛡 پنل مدیریت", callback_data="adminpanel")])
    return InlineKeyboardMarkup(rows)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reload()
    uid = update.effective_user.id
    p = get_player(uid)
    p["owner"] = update.effective_user.first_name or ""
    accrue(p)
    save_data()
    if is_banned(p):
        await update.message.reply_text(ban_text(p))
        return
    private = update.effective_chat.type == "private"
    fresh_start = context.args and context.args[0].startswith("fresh")
    if not p["country"] or fresh_start:
        await update.message.reply_text(WELCOME_TEXT, parse_mode="HTML",
                                        reply_markup=welcome_kb(private, uid == OWNER_ID))
        if not p["country"]:
            await update.message.reply_text("اول کشورت رو انتخاب کن:", reply_markup=country_kb())
        return
    fresh = (not p["built"] and p["coins"] <= START_MONEY and p["pop"] == 0)
    if fresh:
        await update.message.reply_text(WELCOME_TEXT, parse_mode="HTML",
                                        reply_markup=welcome_kb(private, uid == OWNER_ID))
    try:
        msg = await update.message.reply_text(
            panel_text(p), parse_mode="HTML", reply_markup=main_kb(private, uid == OWNER_ID))
    except BadRequest:
        msg = await update.message.reply_text(
            panel_text(p), reply_markup=main_kb(private, uid == OWNER_ID))
    new_panel_message(msg, uid)


async def panel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await _panel_cmd(update, context)
    except Exception as e:
        print("panel_cmd error:", repr(e), flush=True)
        try:
            await update.message.reply_text("یه خطا پیش اومد: " + str(e)[:150])
        except Exception:
            pass


async def _panel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reload()
    uid = update.effective_user.id
    p = get_player(uid)
    p["owner"] = update.effective_user.first_name or ""
    accrue(p)
    save_data()
    if is_banned(p):
        await update.message.reply_text(ban_text(p))
        return
    if not p["country"]:
        await update.message.reply_text("اول کشورت رو انتخاب کن:", reply_markup=country_kb())
        return
    try:
        msg = await update.message.reply_text(
            panel_text(p), parse_mode="HTML",
            reply_markup=main_kb(update.effective_chat.type == "private", uid == OWNER_ID))
    except BadRequest:
        msg = await update.message.reply_text(
            panel_text(p), reply_markup=main_kb(update.effective_chat.type == "private", uid == OWNER_ID))
    new_panel_message(msg, uid)


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    owner = PANELS.get(str(q.message.message_id))

    if owner and owner != str(uid):
        await q.answer("این پنل مال تو نیست — خودت /panel بزن", show_alert=True)
        return
    if not owner:
        PANELS[str(q.message.message_id)] = str(uid)
        save_panels()

    reload()
    p = get_player(uid)
    if is_banned(p):
        return
    d = q.data

    # انتخاب کشور
    if d.startswith("pick:"):
        name = d.split(":", 1)[1]
        if name not in WORLD:
            return
        p["country"] = name
        p["name"] = name
        save_data()
        await show(q, panel_text(p), main_kb(q.message.chat.type == "private", uid == OWNER_ID))
        return

    accrue(p)

    if not p["country"]:
        await show(q, "اول کشورت رو انتخاب کن:", country_kb())
        save_data()
        return

    if d == "noop":
        save_data()
        return

    if d == "cities":
        await show(q, cities_text(p), cities_kb(p))
        save_data()
        return

    if d.startswith("build:"):
        i = int(d.split(":")[1])
        name, cost, inc = cities(p)[i]
        if i in p["built"]:
            await q.answer("این شهر رو قبلاً ساختی.", show_alert=True)
            return
        if city_locked(p, i):
            await q.answer("🔒 این شهر قفله — اول شهر قبلی رو بساز", show_alert=True)
            return
        if p["coins"] < cost:
            await q.answer(f"پول کافی نداری!\n{name}: {fmt(cost)}\nموجودی: {fmt(p['coins'])}", show_alert=True)
            save_data()
            return
        p["coins"] -= cost
        p["spent"] += cost
        p["built"].append(i)
        p["built"] = sorted(set(p["built"]))
        p["pop"] += 100 * (2 ** i)
        p["satisfaction"] = min(100, p["satisfaction"] + 10)
        p["welfare"] = min(100, p["welfare"] + 10)
        p["health"] = min(100, p["health"] + 10)
        save_data()
        await show(q, f"✅ {name} ساخته شد! (+{fmt(inc)} در ساعت)\n\n" + panel_text(p), main_kb(q.message.chat.type == "private", uid == OWNER_ID))
        return

    if d == "villages":
        text = ("🏘 روستاها\n────────────\n\n👇 شهرت رو انتخاب کن تا روستاهاش رو ببینی\n"
                f"📈 درآمد ساعتی: {fmt(city_income(p))}\n💵 موجودی: {fmt(p['coins'])} سکه")
        await show(q, text, villages_kb(p))
        save_data()
        return

    if d.startswith("vil:"):
        ci = int(d.split(":")[1])
        await show(q, city_villages_text(p, ci), city_villages_kb(p, ci))
        save_data()
        return

    if d.startswith("buyvil:"):
        _, ci_s, vi_s = d.split(":")
        ci, vi = int(ci_s), int(vi_s)
        vn, price, inc = village_info(p, ci, vi)
        bought = p["villages"].get(str(ci), [])
        if vi in bought:
            await q.answer("این روستا رو قبلاً خریدی.", show_alert=True)
            return
        if p["coins"] < price:
            await q.answer(f"پول کافی نداری!\n{vn}: {fmt(price)}\nموجودی: {fmt(p['coins'])}", show_alert=True)
            save_data()
            return
        p["coins"] -= price
        p["spent"] += price
        bought.append(vi)
        p["villages"][str(ci)] = bought
        p["pop"] += 25 * (vi + 1)
        p["satisfaction"] = min(100, p["satisfaction"] + 3)
        save_data()
        await show(q, f"✅ {vn} خریداری شد! (+{fmt(inc)} در ساعت)\n\n"
                       + city_villages_text(p, ci), city_villages_kb(p, ci))
        return

    if d == "sources":
        text = (f"🏭 کارگاه‌های {p['country']}\n"
                "برای هر شهر دو منبع درآمد.\n"
                f"هر لول {fmt(SOURCE_INCOME_PER_LEVEL)} در ساعت؛ تا لول {SOURCE_MAX_LEVEL}.\n"
                f"قیمت ارتقاها از {fmt(SOURCE_COSTS[0])} تا {fmt(SOURCE_COSTS[-1])}.\n\n"
                + panel_text(p))
        await show(q, text, sources_kb(p))
        save_data()
        return

    if d.startswith("src:"):
        ci = int(d.split(":")[1])
        await show(q, city_sources_text(p, ci), city_sources_kb(p, ci))
        save_data()
        return

    if d.startswith("upall:"):
        ci = int(d.split(":")[1])
        gained, spent = 0, 0
        for si in range(len(source_names(p))):
            while True:
                lvl = source_level(p, ci, si)
                if lvl >= SOURCE_MAX_LEVEL:
                    break
                cost = source_cost(lvl)
                if p["coins"] < cost:
                    break
                p["coins"] -= cost
                p["spent"] += cost
                p["sources"][f"{ci}:{si}"] = lvl + 1
                gained += 1
                spent += cost
        if gained == 0:
            if all(source_level(p, ci, si) >= SOURCE_MAX_LEVEL for si in range(len(source_names(p)))):
                txt = "هر دو منبع این شهر فول شد ✅"
            else:
                nxt = min(source_cost(source_level(p, ci, si))
                          for si in range(len(source_names(p)))
                          if source_level(p, ci, si) < SOURCE_MAX_LEVEL)
                txt = f"پول کافی نداری!\nارتقای بعدی: {fmt(nxt)}\nموجودی: {fmt(p['coins'])}"
            await show(q, txt + "\n\n" + city_sources_text(p, ci), city_sources_kb(p, ci))
            save_data()
            return
        save_data()
        await show(q, f"✅ {gained} ارتقا انجام شد ({fmt(spent)} سکه خرج شد)\n\n"
                       + city_sources_text(p, ci), city_sources_kb(p, ci))
        return

    if d.startswith("up:"):
        _, ci_s, si_s = d.split(":")
        ci, si = int(ci_s), int(si_s)
        lvl = source_level(p, ci, si)
        if lvl >= SOURCE_MAX_LEVEL:
            await q.answer("این کارگاه به بالاترین لول رسیده.", show_alert=True)
            return
        cost = source_cost(lvl)
        if p["coins"] < cost:
            await q.answer(f"پول کافی نداری!\nارتقا: {fmt(cost)}\nموجودی: {fmt(p['coins'])}", show_alert=True)
            save_data()
            return
        p["coins"] -= cost
        p["spent"] += cost
        p["sources"][f"{ci}:{si}"] = lvl + 1
        p["pop"] += 10
        p["satisfaction"] = min(100, p["satisfaction"] + 1)
        save_data()
        await show(q, f"✅ {source_names(p)[si]} به لول {lvl + 1} ارتقا یافت! "
                       f"(+{fmt(SOURCE_INCOME_PER_LEVEL)} در ساعت)\n\n"
                       + city_sources_text(p, ci), city_sources_kb(p, ci))
        return

    if d == "army":
        await show(q, army_text(p), army_kb(p))
        save_data()
        return

    if d == "buildbarracks":
        if p["barracks"]:
            await show(q, army_text(p), army_kb(p))
            return
        if p["coins"] < BARRACKS_COST:
            await show(q, f"پول کافی نداری!\nپادگان: {fmt(BARRACKS_COST)}\n"
                           f"موجودی: {fmt(p['coins'])}", army_kb(p))
            save_data()
            return
        p["coins"] -= BARRACKS_COST
        p["spent"] += BARRACKS_COST
        p["barracks"] = True
        save_data()
        await show(q, "✅ پادگان ساخته شد!\n\n" + army_text(p), army_kb(p))
        return

    if d == "buildairport":
        if p["airport"]:
            await show(q, army_text(p), army_kb(p))
            return
        if p["coins"] < AIRPORT_COST:
            await show(q, f"پول کافی نداری!\nفرودگاه: {fmt(AIRPORT_COST)}\n"
                           f"موجودی: {fmt(p['coins'])}", army_kb(p))
            save_data()
            return
        p["coins"] -= AIRPORT_COST
        p["spent"] += AIRPORT_COST
        p["airport"] = True
        save_data()
        await show(q, "✅ فرودگاه ساخته شد!\n\n" + army_text(p), army_kb(p))
        return

    if d.startswith("army:t:"):
        t = int(d.split(":")[2])
        await show(q, army_type_text(p, t), army_type_kb(p, t))
        return

    if d.startswith("buy3:"):
        _, t, gr = d.split(":")
        msg = recruit_soldier(p, int(t), int(gr), 3)
        save_data()
        await q.answer(msg[:190], show_alert=True)
        await show(q, army_type_text(p, int(t)), army_type_kb(p, int(t)))
        return

    if d == "elite":
        await show(q, elite_text(p), elite_kb(p))
        return

    if d.startswith("eli:g:"):
        gr = int(d.split(":")[2])
        await show(q, elite_text(p), elite_type_kb(p, gr))
        return

    if d.startswith("eli:set:"):
        _, _, gr, t = d.split(":")
        msg = assign_civilian(p, int(gr), int(t))
        save_data()
        await q.answer(msg[:190], show_alert=True)
        await show(q, elite_text(p), elite_kb(p))
        return

    if d == "houses":
        await show(q, house_text(p), houses_kb(p))
        save_data()
        return

    if d.startswith("house:"):
        n = int(d.split(":")[1])
        msg = build_houses(p, n)
        save_data()
        await q.answer(msg[:190], show_alert=True)
        await show(q, house_text(p), houses_kb(p))
        return

    if d == "roster" or d.startswith("roster:p:"):
        page = int(d.split(":")[2]) if d.startswith("roster:p:") else 0
        items, page, pages, total = roster_page(p, page)
        kb, row = [], []
        for kind, ref, nm, lab in items:
            icon = "🪖 " if kind == "s" else ("🔵 " if "کمیاب" in lab else "🟣 ")
            row.append(InlineKeyboardButton(icon + nm, callback_data=f"ros:v:{kind}:{ref}"))
            if len(row) == 2:
                kb.append(row); row = []
        if row:
            kb.append(row)
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅️ قبلی", callback_data=f"roster:p:{page - 1}"))
        if page < pages - 1:
            nav.append(InlineKeyboardButton("بعدی ➡️", callback_data=f"roster:p:{page + 1}"))
        if nav:
            kb.append(nav)
        kb.append([InlineKeyboardButton("⚡ تبدیل همهٔ درجه‌دارها", callback_data="ros:all")])
        kb.append([InlineKeyboardButton("بازگشت", callback_data="army")])
        await show(q, roster_text(p) + f"\nصفحهٔ {page + 1} از {pages}", InlineKeyboardMarkup(kb))
        return

    if d == "civl" or d.startswith("civl:p:"):
        page = int(d.split(":")[2]) if d.startswith("civl:p:") else 0
        items, page, pages, total = people_simple_page(p, page)
        kb = []
        for ci, nm, lab in items:
            kb.append([InlineKeyboardButton("🏠 " + nm, callback_data=f"ros:v:c:{ci}")])
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅️ قبلی", callback_data=f"civl:p:{page - 1}"))
        if page < pages - 1:
            nav.append(InlineKeyboardButton("بعدی ➡️", callback_data=f"civl:p:{page + 1}"))
        if nav:
            kb.append(nav)
        kb.append([InlineKeyboardButton("🪖 مردم ارتش", callback_data="roster"),
                   InlineKeyboardButton("بازگشت", callback_data="army")])
        await show(q, people_simple_text(p) + f"\nصفحهٔ {page + 1} از {pages}", InlineKeyboardMarkup(kb))
        return

    if d == "ros:all":
        cv = civs(p)
        converted = 0
        keep = []
        for g in cv:
            gi = int(g)
            if gi in (1, 2):
                c = 200_000 if gi == 1 else 800_000
                if p["coins"] < c:
                    keep.append(g)
                    continue
                p["coins"] -= c
                p["spent"] += c
                t = 3 if gi == 1 else 2
                p.setdefault("army", []).append([t, gi, 0])
                converted += 1
            else:
                keep.append(g)
        p["civs"] = keep
        save_data()
        await q.answer(f"⚡ {converted} نفر تبدیل شدن" if converted else "کسی برای تبدیل نبود", show_alert=True)
        await show(q, army_text(p), army_kb(p))
        return

    if d.startswith("ros:"):
        parts = d.split(":")
        act_, kind, ref = parts[1], (parts[2] if len(parts) > 2 else ""), (parts[3] if len(parts) > 3 else "")
        if kind in ("s", "c"):
            ref = int(ref)
        army = p.get("army") or []
        if act_ == "v":
            if kind == "s" and ref < len(army):
                e = army[ref]
                nm = person_name(p, ref)
                txt = (f"🪖 {nm}\n{soldier_label(e)}\n"
                       f"قدرت: {soldier_power(e)}\n"
                       f"هزینهٔ ارتقا: {'MAX (۵)' if int(e[2]) >= MAX_UPGRADE else fmt(upgrade_cost(e))}")
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton("⬆️ ارتقا (تا ۵)", callback_data=f"ros:up:s:{ref}")],
                    [InlineKeyboardButton("❌ اخراج از ارتش", callback_data=f"ros:kick:s:{ref}")],
                    [InlineKeyboardButton("⬅️ برگشت", callback_data="roster")]])
                await show(q, txt, kb)
            elif kind == "c":
                cv = civs(p)
                nm = person_name(p, len(army) + ref)
                gr = int(cv[ref]) if ref < len(cv) else 0
                if gr in (1, 2):
                    tag = "🔵 کمیاب" if gr == 1 else "🟣 افسانه‌ای"
                    await show(q, f"🏠 {nm}\n{tag} — آمادهٔ تبدیل به نظامی",
                               InlineKeyboardMarkup([[InlineKeyboardButton(
                                   "🔄 تبدیل به نظامی", callback_data=f"ros:mk:c:{ref}")],
                                   [InlineKeyboardButton("⬅️ برگشت", callback_data="roster")]]))
                else:
                    await show(q, f"🏠 {nm}\nمردم ساده — قابل تبدیل به سرباز نیست",
                               InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ برگشت", callback_data="roster")]]))
        elif act_ == "up":
            msg = upgrade_soldier(p, ref)
            save_data()
            await q.answer(msg[:190], show_alert=True)
            await show(q, army_text(p), army_kb(p))
        elif act_ == "kick":
            msg = dismiss_soldier(p, ref)
            save_data()
            await q.answer(msg[:190], show_alert=True)
            await show(q, army_text(p), army_kb(p))
        elif act_ == "mk":
            cv = civs(p)
            if ref >= len(cv):
                await q.answer("این نفر پیدا نشد", show_alert=True)
                return
            gr = int(cv[ref])
            conv_cost = 200_000 if gr == 1 else 800_000
            if p["coins"] < conv_cost:
                await q.answer(f"💰 پول کافی نداری — تبدیل {fmt(conv_cost)} سکه", show_alert=True)
                return
            p["coins"] -= conv_cost
            p["spent"] += conv_cost
            t = 3 if gr == 1 else (2 if gr == 2 else 3)
            if len(parts) > 4:
                t = int(parts[4])
            cv.pop(ref)
            army.append([t, gr, 0])
            save_data()
            await q.answer(f"✅ {SOLDIER_TYPES[t]} {GRADE_LABELS[t][min(gr, 2)]} ساخته شد", show_alert=True)
            await show(q, army_text(p), army_kb(p))
        return

    if d == "war":
        await show(q, war_text(p), InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔄 به‌روزرسانی", callback_data="war")],
             [InlineKeyboardButton("بازگشت", callback_data="back")]]))
        save_data()
        return

    if d == "settings":
        await show(q, "⚙️ تنظیمات\n────────────\n\n"
                      "✏️ تغییر نام کشور\n"
                      "🎁 کد هدیه\n"
                      "🔄 تغییر کشور (همه چیز از اول می‌ره)\n",
                   settings_kb(p))
        return

    if d == "chgcountry":
        await show(q, "🔄 تغییر کشور\n\n"
                      "با این کار کشورت عوض می‌شه ولی ⚠️ همه چیز از اول می‌ره:\n"
                      "شهرها، روستاها، کارگاه‌ها، مردم، ارتش، اتحاد و پادشاهی — همه پاک می‌شن\n\n"
                      "مطمئنی؟",
                   InlineKeyboardMarkup([
                       [InlineKeyboardButton("✅ بله، کشورم رو عوض کن", callback_data="cc:yes")],
                       [InlineKeyboardButton("❌ نه، برگرد", callback_data="back")]]))
        return

    if d == "cc:yes":
        nm = p.get("owner") or (q.from_user.first_name or "")
        p.clear()
        p.update(new_player())
        p["owner"] = nm
        DATA[str(uid)] = p
        DIRTY.add(str(uid))
        save_data()
        await q.answer("همه چیز از اول شد — کشور جدیدت رو انتخاب کن", show_alert=True)
        await show(q, "🌍 کشور جدیدت رو انتخاب کن:", country_kb())
        return

    if d == "people":
        if not p["country"]:
            return
        await show(q, people_text(p), people_kb(p))
        save_data()
        return

    if d.startswith("ppl:"):
        parts = d.split(":")
        if parts[1] == "v":
            i = int(parts[2])
            per = _person_by_index(p, i)
            if per:
                await show(q, person_text(p, per), person_kb(per, i))
        elif parts[1] == "set":
            i, role = int(parts[2]), parts[3]
            m = set_role(p, i, role)
            await q.answer(m, show_alert=True)
            await show(q, people_text(p), people_kb(p))
        elif parts[1] == "baby":
            m = new_baby(p)
            await q.answer(m, show_alert=True)
            await show(q, people_text(p), people_kb(p))
        elif parts[1] == "new":
            gen_people(p, force=True)
            await show(q, people_text(p), people_kb(p))
        save_data()
        return

    if d == "ally":
        await show(q, ally_text(p), ally_kb(p))
        save_data()
        return

    if d.startswith("ally:"):
        parts = d.split(":")
        if parts[1] == "break":
            aid = p.get("ally")
            p["ally"] = None
            p["ally_marriage"] = None
            if aid:
                al = peek_player(aid)
                if al:
                    al["ally"] = None
                    al["ally_marriage"] = None
            save_data()
            await q.answer("اتحاد لغو شد")
            await show(q, ally_text(p), ally_kb(p))
        elif parts[1] == "ok":
            from_uid = parts[2]
            if p.get("ally"):
                await q.answer("تو از قبل هم‌پیمان داری", show_alert=True)
                return
            src = peek_player(from_uid)
            if not src or src.get("ally"):
                await q.answer("این درخواست دیگه معتبر نیست", show_alert=True)
                return
            info = _pair_info(src, src.get("owner") or "درخواست‌دهنده", p, p.get("owner") or "تو")
            await q.edit_message_text(
                f"✅ قبول کردی — منتظر تأیید نهایی طرف مقابل\n\n{info}")
            kb2 = InlineKeyboardMarkup([[InlineKeyboardButton("✅ تأیید نهایی اتحاد", callback_data=f"ally:fin:{uid}")]])
            try:
                await context.bot.send_message(
                    chat_id=int(from_uid),
                    text=f"✅ {p.get('owner') or 'طرف مقابل'} درخواست اتحاد را قبول کرد\n\n{info}",
                    reply_markup=kb2)
            except Exception:
                pass
        elif parts[1] == "fin":
            to_uid = parts[2]
            other = peek_player(to_uid)
            if not other:
                await q.answer("این درخواست معتبر نیست", show_alert=True)
                return
            if p.get("ally") or other.get("ally"):
                await q.answer("یکی از طرفین هم‌پیمان داره", show_alert=True)
                return
            p["ally"] = str(to_uid)
            other["ally"] = str(uid)
            save_data()
            await q.answer("✅ اتحاد برقرار شد", show_alert=True)
            await show(q, ally_text(p), ally_kb(p))
            try:
                await context.bot.send_message(
                    chat_id=int(to_uid),
                    text=f"🤝 اتحاد با {p.get('owner') or 'طرف مقابل'} برقرار شد!")
            except Exception:
                pass
        elif parts[1] == "no":
            await q.edit_message_text("❌ درخواست اتحاد رد شد")
        elif parts[1] == "marry":
            aid = p.get("ally")
            al = peek_player(aid) if aid else None
            if not al:
                await q.answer("هم‌پیمان نداری", show_alert=True)
                return
            pct, name = ally_marriage(p, al)
            save_data()
            if pct is None:
                await q.answer(name, show_alert=True)
                return
            txt = (f"🎉 مبارک باشه!\n\n💍 فرزندان دو کشور ازدواج کردن\n"
                   f"🏙 {name} ساخته شد\n📈 +{pct}% کمک از کشور هم‌پیمان")
            await show(q, txt, InlineKeyboardMarkup(
                [[InlineKeyboardButton("🏙 دیدن پادشاهی جدید", callback_data="ally")],
                 [InlineKeyboardButton("بازگشت", callback_data="back")]]))
            try:
                await context.bot.send_message(
                    chat_id=int(aid),
                    text=f"🎉 مبارک باشه!\n\n💍 فرزند تو با فرزند {p.get('owner') or 'هم‌پیمانت'} ازدواج کرد\n"
                         f"🏙 {name} ساخته شد\n📈 +{pct}% کمک از کشور هم‌پیمان")
            except Exception:
                pass
        elif parts[1] == "coop":
            await q.answer("روی پیام هدف ریپلای کن و بنویس «همکاری»", show_alert=True)
        return

    if d.startswith("coop:"):
        parts = d.split(":")
        if parts[1] == "ok":
            a_uid, target = parts[2], parts[3]
            if str(uid) != str(p.get("ally")):
                pass
            txt = do_coop_attack(a_uid, uid, target)
            save_data()
            await q.edit_message_text(txt)
            try:
                await context.bot.send_message(chat_id=int(a_uid), text=txt)
            except Exception:
                pass
        elif parts[1] == "no":
            await q.edit_message_text("❌ همکاری رد شد")
        return

    if d == "adminpanel":
        if uid == OWNER_ID:
            await admin_list(q, 0)
        return

    if d.startswith("adm:"):
        if uid != OWNER_ID:
            return
        parts = d.split(":")
        if parts[1] == "p":
            await admin_list(q, int(parts[2]))
        elif parts[1] == "v":
            await admin_view(q, parts[2])
        elif parts[1] == "b":
            await admin_ban(q, parts[2], parts[3])
        elif parts[1] == "u":
            await admin_unban(q, parts[2])
        return

    if d == "toparmy":
        await show(q, army_top_text(), InlineKeyboardMarkup(
            [[InlineKeyboardButton("بازگشت", callback_data="army")]]))
        save_data()
        return

    if d == "top":
        save_data()
        await send_top_card(q, context, uid)
        return

    if d == "buyall":
        got, spent = buy_all(p)
        if spent == 0:
            await show(q, "چیزی برای خریدن با این پول پیدا نشد 🤷\n\n" + panel_text(p), main_kb(q.message.chat.type == "private", uid == OWNER_ID))
            save_data()
            return
        lines = [f"🛒 خرید همه انجام شد — {fmt(spent)} سکه خرج شد", ""]
        if got["city"]:
            lines.append("🏙 شهر: " + "، ".join(got["city"]))
        if got["village"]:
            lines.append("🏘 روستا: " + "، ".join(got["village"]))
        if got["up"]:
            lines.append(f"🏭 {got['up']} ارتقای کارگاه")
        if got["barracks"]:
            lines.append("🏗 پادگان ساخته شد")
        if got["airport"]:
            lines.append("🛫 فرودگاه ساخته شد")
        await show(q, "\n".join(lines) + "\n\n" + panel_text(p), main_kb(q.message.chat.type == "private", uid == OWNER_ID))
        save_data()
        return

    if d == "tax":
        await show(q, f"💰 مالیات فعلی: {p['tax']}%\nمالیات بیشتر = درآمد بیشتر، رضایت کمتر",
                   tax_kb(p["tax"]))
        save_data()
        return

    if d.startswith("settax:"):
        t = int(d.split(":")[1])
        p["tax"] = t
        p["satisfaction"] = max(0, 100 - max(0, t - 10) * 2)
        save_data()
        await show(q, panel_text(p), main_kb(q.message.chat.type == "private", uid == OWNER_ID))
        return

    if d == "capital":
        text = (f"🏛 پایتخت: {p['name']} {flag(p)}\n"
                f"جمعیت: {p['pop']:,}\n"
                f"شهرها: {len(p['built'])} از {len(cities(p))}\n"
                f"درآمد ساعتی: {fmt(city_income(p))} سکه")
        await show(q, text, InlineKeyboardMarkup(
            [[InlineKeyboardButton("بازگشت", callback_data="back")]]))
        save_data()
        return

    if d == "stats":
        text = (f"📊 آمار کشور {p['name']} {flag(p)}\n"
                f"موجودی: {fmt(p['coins'])} سکه\n"
                f"سرمایه‌گذاری: {fmt(p['spent'])} سکه\n"
                f"شهرها: {len(p['built'])} از {len(cities(p))}\n"
                f"درآمد ساعتی: {fmt(city_income(p))} سکه\n"
                f"درآمد روزانه: {fmt(city_income(p) * 24)} سکه\n"
                f"قدرت ارتش: {army_power(p):,}")
        await show(q, text, InlineKeyboardMarkup(
            [[InlineKeyboardButton("بازگشت", callback_data="back")]]))
        save_data()
        return

    if d == "rename":
        await show(q, "✏️ برای عوض کردن اسمت این رو بفرست:\n/name اسمی که می‌خوای\n\n"
                       f"اسم فعلی: {p.get('owner') or 'بدون نام'}",
                   InlineKeyboardMarkup([[InlineKeyboardButton("بازگشت", callback_data="back")]]))
        save_data()
        return

    if d == "gift":
        await show(q, "🎁 کد هدیه\nاگر کد هدیه داری بفرست:\n/code کدخودت\n\n"
                       "هر کد فقط یک بار برای هر نفر قابل استفاده‌ست.",
                   InlineKeyboardMarkup([[InlineKeyboardButton("بازگشت", callback_data="back")]]))
        save_data()
        return

    save_data()
    await show(q, panel_text(p), main_kb(q.message.chat.type == "private", uid == OWNER_ID))


async def appurl_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """با /appurl https://... آدرس مینی‌اپ را ثبت کن."""
    if not context.args or not context.args[0].startswith("https://"):
        await update.message.reply_text("شکل درست:\n/appurl https://example.trycloudflare.com")
        return
    url = context.args[0].strip()
    open(MINIAPP_FILE, "w", encoding="utf-8").write(url)
    await update.message.reply_text("✅ آدرس مینی‌اپ ذخیره شد؛ دکمهٔ «📱 بازی کامل» اضافه شد")


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """پنل مدیریت: /admin"""
    if update.effective_user.id != OWNER_ID:
        return
    await admin_list(update.message, 0)


ADMIN_PAGE = 10


async def admin_list(msg, page):
    rows = all_players_brief()
    total = len(rows)
    pages = max(1, (total + ADMIN_PAGE - 1) // ADMIN_PAGE)
    page = max(0, min(page, pages - 1))
    chunk = rows[page * ADMIN_PAGE:(page + 1) * ADMIN_PAGE]
    kb = []
    for uid, owner, country, banned, bu in chunk:
        mark = "🚫 " if banned else ""
        kb.append([InlineKeyboardButton(f"{mark}{owner} — {country}",
                                        callback_data=f"adm:v:{uid}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ قبلی", callback_data=f"adm:p:{page - 1}"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton("بعدی ➡️", callback_data=f"adm:p:{page + 1}"))
    if nav:
        kb.append(nav)
    text = f"👥 بازیکن‌ها: {total}\nصفحهٔ {page + 1} از {pages}\nروی اسم بزن تا پروفایل باز شه:"
    if hasattr(msg, "edit_message_text"):
        await show(msg, text, InlineKeyboardMarkup(kb))
    else:
        await msg.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))


async def admin_view(q, uid):
    reload()
    pl = get_player(uid)
    import html as _html
    prof = player_profile_text(pl, uid)
    who = _html.escape(pl.get("owner") or "بدون نام")
    prof = prof.replace(f"👤 {pl.get('owner') or 'بدون نام'}",
                        f'👤 <a href="tg://user?id={uid}">{who}</a>', 1)
    text = "🛡 پروفایل بازیکن\n\n" + prof
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("👤 پروفایل تلگرام", url=f"tg://user?id={uid}")],
        [InlineKeyboardButton("🚫 بن دائم", callback_data=f"adm:b:{uid}:0"),
         InlineKeyboardButton("🚫 بن ۱ روز", callback_data=f"adm:b:{uid}:1")],
        [InlineKeyboardButton("🚫 بن ۷ روز", callback_data=f"adm:b:{uid}:7"),
         InlineKeyboardButton("🚫 بن ۳۰ روز", callback_data=f"adm:b:{uid}:30")],
        [InlineKeyboardButton("✅ رفع بن", callback_data=f"adm:u:{uid}")],
        [InlineKeyboardButton("⬅️ برگشت", callback_data="adm:p:0")],
    ])
    try:
        await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            await q.edit_message_text(text, reply_markup=kb)


async def admin_ban(q, uid, days):
    reload()
    pl = get_player(uid)
    if int(days) == 0:
        pl["banned"] = True
        pl["ban_until"] = 0
        msg = f"🚫 {pl.get('owner') or uid} برای همیشه بن شد"
    else:
        pl["ban_until"] = time.time() + int(days) * 86400
        pl["banned"] = False
        msg = f"🚫 {pl.get('owner') or uid} برای {days} روز بن شد"
    save_data()
    await q.answer(msg, show_alert=True)
    await admin_view(q, uid)


async def admin_unban(q, uid):
    reload()
    pl = get_player(uid)
    pl["banned"] = False
    pl["ban_until"] = 0
    save_data()
    await q.answer("✅ بن برداشته شد", show_alert=True)
    await admin_view(q, uid)



def _person_by_index(p, i):
    pool = gen_people(p)
    if 0 <= i < len(pool):
        return pool[i]
    return None


def ally_text(p):
    aid = p.get("ally")
    lines = ["🤝 اتحاد", ""]
    if not aid:
        lines += ["تو هم‌پیمان نداری.",
                  "برای اتحاد: روی پیام کسی که می‌خوای باهاش اتحاد کنی ریپلای کن و بنویس «اتحاد»"]
        return "\n".join(lines)
    al = peek_player(aid)
    if not al or not al.get("country"):
        p["ally"] = None
        return "هم‌پیمانت دیگه بازی نمی‌کنه. اتحاد لغو شد."
    fl = WORLD.get(al.get("country"), {}).get("f", "")
    lines += [f"هم‌پیمان تو: {al.get('owner') or 'بدون نام'} — {fl} {al.get('country')}",
              f"💰 سکه: {fmt(al.get('coins', 0))}",
              f"📈 درآمد: {fmt(city_income(al))} در ساعت",
              f"⚔️ قدرت ارتش: {army_power(al):,}",
              f"🏙 شهرها: {len(al.get('built', []))}",
              f"🌍 مساحت: {country_area(al):,} کیلومتر", ""]
    m = p.get("ally_marriage")
    if m:
        lines.append(f"💍 پادشاهی جدید: {m.get('city')} (+{m.get('pct')}%)")
        lines.append("")
    lines.append("🤝 «همکاری»: با ریپلای روی پیام هدف و نوشتن «همکاری»، حملهٔ مشترک با آسیب ۲ برابر و غنیمت مساوی")
    return "\n".join(lines)


def ally_kb(p):
    rows = []
    if p.get("ally"):
        rows.append([InlineKeyboardButton("🤝 همکاری برای حمله", callback_data="ally:coop")])
        rows.append([InlineKeyboardButton("💍 ازدواج فرزندان", callback_data="ally:marry")])
        rows.append([InlineKeyboardButton("❌ لغو اتحاد", callback_data="ally:break")])
    rows.append([InlineKeyboardButton("🔄 به‌روزرسانی", callback_data="ally"),
                 InlineKeyboardButton("بازگشت", callback_data="back")])
    return InlineKeyboardMarkup(rows)


def _pair_info(pa, na, pb, nb):
    return (f"📜 اطلاعات دو طرف:\n"
            f"• {na} — {pa.get('country')} {WORLD.get(pa.get('country') or '', {}).get('f', '')}\n"
            f"  💰 {fmt(pa.get('coins', 0))} | 📈 {fmt(city_income(pa))} | ⚔️ {army_power(pa):,} | 🏙 {len(pa.get('built', []))} شهر\n"
            f"• {nb} — {pb.get('country')} {WORLD.get(pb.get('country') or '', {}).get('f', '')}\n"
            f"  💰 {fmt(pb.get('coins', 0))} | 📈 {fmt(city_income(pb))} | ⚔️ {army_power(pb):,} | 🏙 {len(pb.get('built', []))} شهر")


async def ally_reply_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """ریپلای با «اتحاد» → نمایش اطلاعات هر دو به هر دو، سپس تأیید هر دو"""
    uid = update.effective_user.id
    msg = update.message
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text("روی پیام کسی که می‌خوای باهاش اتحاد کنی ریپلای کن و بنویس «اتحاد»")
        return
    target = msg.reply_to_message.from_user
    if target.id == uid:
        await msg.reply_text("به خودت نمی‌تونی درخواست اتحاد بدی 🙂")
        return
    reload()
    p = get_player(uid)
    if not p["country"]:
        await msg.reply_text("اول کشورت رو انتخاب کن.")
        return
    t = peek_player(target.id)
    if not t or not t.get("country"):
        await msg.reply_text("این نفر هنوز بازی رو شروع نکرده.")
        return
    if p.get("ally"):
        await msg.reply_text("تو از قبل هم‌پیمان داری. اول اتحاد فعلی رو لغو کن.")
        return
    nm = update.effective_user.first_name or "یک کشور"
    tn = target.first_name or "کاربر"
    info = _pair_info(p, nm, t, tn)
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ قبول اتحاد", callback_data=f"ally:ok:{uid}"),
        InlineKeyboardButton("❌ رد", callback_data=f"ally:no:{uid}")]])
    try:
        await context.bot.send_message(
            chat_id=target.id,
            text=f"🤝 {nm} به تو درخواست اتحاد داد\n\n{info}",
            reply_markup=kb)
        await msg.reply_text(f"درخواست اتحاد فرستاده شد ✅\n\n{info}")
    except Exception:
        await msg.reply_text("نتونستم بهش پیام بدم — اول باید ربات رو استارت کرده باشه.")


async def coop_reply_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """ریپلای با «همکاری» → درخواست حمله مشترک به هدف برای هم‌پیمان"""
    uid = update.effective_user.id
    msg = update.message
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text("روی پیام کسی که می‌خوای بهش حمله کنی ریپلای کن و بنویس «همکاری»")
        return
    target = msg.reply_to_message.from_user
    if target.id == uid:
        await msg.reply_text("به خودت که حمله نمی‌کنی 🙂")
        return
    reload()
    p = get_player(uid)
    aid = p.get("ally")
    if not aid:
        await msg.reply_text("اول باید هم‌پیمان داشته باشی (بخش اتحاد).")
        return
    t = peek_player(target.id)
    if not t or not t.get("country"):
        await msg.reply_text("این نفر هنوز بازی رو شروع نکرده.")
        return
    if str(target.id) == str(aid):
        await msg.reply_text("به هم‌پیمانت حمله نمی‌کنی.")
        return
    nm = update.effective_user.first_name or "هم‌پیمان تو"
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ قبول همکاری", callback_data=f"coop:ok:{uid}:{target.id}"),
        InlineKeyboardButton("❌ رد", callback_data=f"coop:no")]])
    try:
        await context.bot.send_message(
            chat_id=int(aid),
            text=f"🤝 {nm} پیشنهاد حملهٔ مشترک به {t.get('owner') or 'بدون نام'} ({t['country']}) داد\n"
                 "با قبول، آسیب ۲ برابر می‌شه و غنیمت مساوی تقسیم می‌شه.",
            reply_markup=kb)
        await msg.reply_text("درخواست همکاری برای هم‌پیمانت فرستاده شد ✅")
    except Exception:
        await msg.reply_text("نتونستم به هم‌پیمانت پیام بدم.")


async def pay_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """انتقال سکه با ریپلای: /pay 500000  یا  «انتقال 500000»"""
    uid = update.effective_user.id
    msg = update.message
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text("روی پیام کسی که می‌خوای پول بهش بدی ریپلای کن و بنویس «انتقال 500000»")
        return
    target = msg.reply_to_message.from_user
    if target.id == uid:
        await msg.reply_text("به خودت نمی‌تونی انتقال بدی 🙂")
        return
    if context.args:
        raw = context.args[0]
    else:
        raw = (msg.text or "").replace("انتقال", "").strip().split()[0] if (msg.text or "").strip() else ""
    raw = raw.replace("،", "").replace(",", "").strip()
    mult = 1
    if raw[-1:].lower() in ("k", "ک"):
        mult = 1_000
        raw = raw[:-1]
    elif raw[-1:].lower() in ("m", "م"):
        mult = 1_000_000
        raw = raw[:-1]
    trans = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    raw = raw.translate(trans)
    try:
        amount = int(float(raw)) * mult
    except Exception:
        await msg.reply_text("مبلغ درست نیست؛ مثل «انتقال 500000» یا «انتقال 2m»")
        return
    reload()
    snd = get_player(uid)
    rcv = peek_player(target.id)
    if is_banned(snd):
        await msg.reply_text(ban_text(snd))
        return
    if not rcv or not rcv.get("country"):
        await msg.reply_text("این نفر هنوز بازی رو شروع نکرده.")
        return
    if is_banned(rcv):
        await msg.reply_text("این بازیکن بن شده.")
        return
    if is_banned(snd):
        await msg.reply_text(ban_text(snd))
        return
    await msg.reply_text(transfer_coins(snd, rcv, amount))


async def name_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """با /name <اسم> اسم خودت را عوض کن."""
    uid = update.effective_user.id
    p = get_player(uid)
    if not context.args:
        await update.message.reply_text(
            "اسمت رو بعد از دستور بنویس، مثل:\n/name نیترو")
        return
    new_name = " ".join(context.args).strip()[:20]
    p["owner"] = new_name
    save_data()
    await update.message.reply_text(f"✅ اسمت شد: {new_name}")


async def resetall_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/resetall — پاک کردن همهٔ بازیکن‌ها (فقط مدیر)."""
    if update.effective_user.id != OWNER_ID:
        return
    DATA.clear()
    if DB_URL:
        import gamecore as _gc
        with _gc._DB_LOCK:
            conn = _gc._pg()
            cur = conn.cursor()
            cur.execute("DELETE FROM players")
            cur.execute("DELETE FROM stats")
    else:
        save_data()
    await update.message.reply_text("✅ همهٔ بازیکن‌ها پاک شدن؛ بازی از صفر شروع می‌شه.")


async def backup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/backup — فایل داده‌های بازی را برای خودت می‌فرستد (فقط مدیر)."""
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("این دستور فقط برای مدیر رباته.")
        return
    save_data()
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(DATA, f, ensure_ascii=False)
    with open(DATA_FILE, "rb") as f:
        await update.message.reply_document(f, filename="countries.json")
    await update.message.reply_text("این رو نگه دار؛ برای برگرداندنش، فایل رو همین‌جا بفرست.")


async def restore_doc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """فایل countries.json فرستاده‌شده توسط مدیر را برمی‌گرداند."""
    if update.effective_user.id != OWNER_ID:
        return
    doc = update.message.document
    if not doc or not (doc.file_name or "").endswith(".json"):
        return
    f = await doc.get_file()
    await f.download_to_drive(DATA_FILE)
    try:
        fresh = json.load(open(DATA_FILE, encoding="utf-8"))
    except Exception:
        await update.message.reply_text("فایل خراب بود.")
        return
    DATA.clear()
    DATA.update(fresh)
    save_data()
    await update.message.reply_text("✅ داده‌ها برگشت.")


async def attack_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reload()
    msg = update.message
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text("روی پیام کسی که می‌خوای بهش حمله کنی ریپلای کن و بنویس «حمله»")
        return
    target = msg.reply_to_message.from_user
    if target.id == msg.from_user.id:
        await msg.reply_text("به خودت نمی‌تونی حمله کنی 🙂")
        return
    result = do_attack(msg.from_user.id, target.id)
    await msg.reply_text(result)


async def code_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reload()
    uid = update.effective_user.id
    p = get_player(uid)
    accrue(p)
    if not context.args:
        await update.message.reply_text("کد رو بعد از /code بنویس، مثل /code WELCOME")
        return
    code = context.args[0].strip()
    key = None
    for k in GIFTS:
        if k.lower() == code.lower():
            key = k
            break
    if key is None:
        await update.message.reply_text("این کد معتبر نیست ❌")
        return
    g = GIFTS[key]
    claimed = g.get("claimed", [])
    if str(uid) in claimed:
        await update.message.reply_text("این کد رو قبلاً استفاده کردی 🙂")
        return
    uses = g.get("uses")
    if uses is not None and len(claimed) >= uses:
        await update.message.reply_text("ظرفیت این کد پر شده ❌")
        return
    g.setdefault("claimed", []).append(str(uid))
    GIFTS[key] = g
    save_gifts()
    p["coins"] += int(g.get("amount", 0))
    save_data()
    await update.message.reply_text(
        f"🎁 کد هدیه فعال شد!\n+{fmt(g['amount'])} سکه به حسابت اضافه شد.\n\n" + panel_text(p),
        reply_markup=main_kb(update.effective_chat.type == "private", uid == OWNER_ID))


async def newcode_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid != OWNER_ID:
        await update.message.reply_text("این دستور فقط برای مدیر رباته.")
        return
    if len(context.args) < 2:
        await update.message.reply_text("شکل درست: /newcode CODE AMOUNT [USES]")
        return
    code = context.args[0].strip()
    try:
        amount = int(context.args[1])
        uses = int(context.args[2]) if len(context.args) > 2 else None
    except ValueError:
        await update.message.reply_text("مبلغ و تعداد باید عدد باشن.")
        return
    GIFTS[code] = {"amount": amount, "uses": uses, "claimed": []}
    save_gifts()
    await update.message.reply_text(
        f"✅ کد ساخته شد: {code}\nمبلغ: {fmt(amount)} سکه\n"
        + (f"ظرفیت: {uses} نفر" if uses else "ظرفیت: نامحدود"))


def main():
    print(f"Shadow Empire War Bot — نسخهٔ {VERSION} در حال اجراست")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler(["panel", "game", "bazi"], panel_cmd))
    app.add_handler(CommandHandler("code", code_cmd))
    app.add_handler(CommandHandler("newcode", newcode_cmd))
    app.add_handler(CommandHandler("name", name_cmd))
    app.add_handler(CommandHandler("appurl", appurl_cmd))
    app.add_handler(CommandHandler("backup", backup_cmd))
    app.add_handler(CommandHandler("resetall", resetall_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("pay", pay_cmd))
    app.add_handler(CommandHandler(["dl", "download"], dl_info_cmd))
    app.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r"^\s*انتقال\s+.+$") & filters.REPLY, pay_cmd))
    app.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r"^\s*اتحاد\s*$") & filters.REPLY, ally_reply_cmd))
    app.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r"^\s*همکاری\s*$") & filters.REPLY, coop_reply_cmd))
    app.add_handler(MessageHandler(filters.Document.ALL, restore_doc))
    app.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r"^\s*[/]?(پلن)[\s.!؟]*$"), panel_cmd))
    app.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r"^\s*حمله\s*$") & filters.REPLY, attack_cmd))
    app.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r"https?://\S+"), dl_link_cmd))
    app.add_handler(CallbackQueryHandler(on_button))
    app.run_polling()


if __name__ == "__main__":
    main()
