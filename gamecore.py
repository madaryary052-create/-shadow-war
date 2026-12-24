# -*- coding: utf-8 -*-
# منطق مشترک ربات و مینیاپ

import json
import os
import time
import html as _htmlmod

from world import WORLD, ORDER

DATA_FILE = "countries.json"
GIFTS_FILE = "giftcodes.json"

VERSION = "20"
OWNER_ID = 8797582237
START_MONEY = 5_000_000
TAX_OPTIONS = [0, 5, 10, 15, 20, 25, 30]

TIERS = [(800_000, 40_000), (1_500_000, 85_000), (4_000_000, 250_000),
         (10_000_000, 700_000), (22_000_000, 1_700_000), (80_000_000, 7_000_000)]

VILLAGE_FACTORS = [0.18, 0.24, 0.30]
VILLAGE_PAYBACK = 18

SOURCE_INCOME_PER_LEVEL = 6_000
SOURCE_MAX_LEVEL = 10
SOURCE_COSTS = [20_000, 24_000, 29_000, 35_000, 42_000, 50_000, 60_000, 72_000, 85_000, 100_000]

CITY_AREA = [3_000, 5_000, 8_000, 12_000, 18_000, 30_000]
VILLAGE_AREA = 500
ATTACK_COOLDOWN = 2 * 3600
BARRACKS_COST = 5_000_000
UNIT_COST = 1_000_000
AIRPORT_COST = 10_000_000
PLANE_COST = 4_000_000
UNIT_POWER = 100
PLANE_POWER = 500

RANKS = [(0, "تازه‌کار"), (500, "سرباز"), (1500, "سرجوخه"), (4000, "گروهبان"),
         (10000, "ستوان"), (25000, "سروان")]


DB_URL = os.environ.get("DATABASE_URL")


import threading

_CONN = None
_DB_LOCK = threading.Lock()


def _pg():
    """اتصال دائمی به دیتابیس (برای سرعت)."""
    global _CONN
    import psycopg2
    if _CONN is not None:
        try:
            if getattr(_CONN, "closed", 0) == 0:
                return _CONN
        except Exception:
            pass
    url = DB_URL
    if "sslmode" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    _CONN = psycopg2.connect(url)
    _CONN.autocommit = True
    return _CONN


def db_init():
    conn = _pg()
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS players (uid text primary key, data text)")
    cur.execute("CREATE TABLE IF NOT EXISTS stats (uid text primary key, owner text, "
                "country text, income bigint, power bigint, cities int)")
    cur.execute("CREATE TABLE IF NOT EXISTS kv (k text primary key, v text)")


def db_load_player(uid):
    with _DB_LOCK:
        conn = _pg()
        cur = conn.cursor()
        cur.execute("SELECT data FROM players WHERE uid=%s", (str(uid),))
        row = cur.fetchone()
    if not row:
        return None
    try:
        return json.loads(row[0])
    except Exception:
        return None


def db_save_player(uid, pl):
    with _DB_LOCK:
        _save_player_locked(uid, pl)


def _save_player_locked(uid, pl):
    conn = _pg()
    cur = conn.cursor()
    payload = json.dumps(pl, ensure_ascii=False)
    cur.execute(
        "INSERT INTO players (uid, data) VALUES (%s, %s) "
        "ON CONFLICT (uid) DO UPDATE SET data = EXCLUDED.data",
        (str(uid), payload),
    )
    try:
        inc = city_income(pl) if pl.get("country") else 0
        pw = army_power(pl)
        cities = len(pl.get("built", []))
    except Exception:
        inc, pw, cities = 0, 0, 0
    cur.execute(
        "INSERT INTO stats (uid, owner, country, income, power, cities) "
        "VALUES (%s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (uid) DO UPDATE SET owner=EXCLUDED.owner, country=EXCLUDED.country, "
        "income=EXCLUDED.income, power=EXCLUDED.power, cities=EXCLUDED.cities",
        (str(uid), pl.get("owner") or "", pl.get("country") or "", inc, pw, cities),
    )


def db_load_all_players():
    conn = _pg()
    cur = conn.cursor()
    cur.execute("SELECT data FROM players")
    rows = cur.fetchall()
    out = {}
    for r in rows:
        try:
            pl = json.loads(r[0])
        except Exception:
            continue
        out[str(pl.get("_uid", ""))] = pl
    return out


def db_all_players():
    conn = _pg()
    cur = conn.cursor()
    cur.execute("SELECT uid, data FROM players")
    rows = cur.fetchall()
    out = {}
    for uid, d in rows:
        try:
            out[uid] = json.loads(d)
        except Exception:
            pass
    return out


def db_stats(order_col, limit=10):
    if order_col not in ("income", "power"):
        order_col = "income"
    conn = _pg()
    cur = conn.cursor()
    cur.execute(
        "SELECT uid, owner, country, income, power, cities FROM stats "
        "WHERE country <> '' ORDER BY " + order_col + " DESC LIMIT %s", (limit,))
    rows = cur.fetchall()
    return rows


def _read(path):
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


read_json = _read


def db_migrate_kv():
    """داده‌های نسخهٔ قبلی (توی جدول kv) را به جدول بازیکن‌ها منتقل می‌کند."""
    conn = _pg()
    cur = conn.cursor()
    cur.execute("SELECT v FROM kv WHERE k=%s", ("data",))
    row = cur.fetchone()
    if not row:
        return
    try:
        blob = json.loads(row[0])
    except Exception:
        return
    for uid, pl in blob.items():
        if db_load_player(uid) is None:
            db_save_player(uid, pl)
    conn = _pg()
    cur = conn.cursor()
    cur.execute("DELETE FROM kv WHERE k=%s", ("data",))


if DB_URL:
    db_init()
    db_migrate_kv()
    DATA = {}
    GIFTS = _read(GIFTS_FILE)
else:
    DATA = _read(DATA_FILE)
    GIFTS = _read(GIFTS_FILE)


DIRTY = set()


def reload():
    """در حالت دیتابیس لازم نیست؛ هر بازیکن موقع لود از دیتابیس خوانده می‌شود."""
    if DB_URL:
        return DATA
    fresh = _read(DATA_FILE)
    DATA.clear()
    DATA.update(fresh)
    return DATA


def save_data():
    if DB_URL:
        for uid in list(DIRTY):
            pl = DATA.get(uid)
            if pl is not None:
                db_save_player(uid, pl)
        DIRTY.clear()
        return
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(DATA, f, ensure_ascii=False)


def save_gifts():
    if DB_URL:
        open(GIFTS_FILE, "w", encoding="utf-8").write(json.dumps(GIFTS, ensure_ascii=False))
        return
    with open(GIFTS_FILE, "w", encoding="utf-8") as f:
        json.dump(GIFTS, f, ensure_ascii=False)

def new_player(name="کشور من"):
    return {
        "name": name, "owner": "", "coins": START_MONEY, "country": None,
        "built": [], "villages": {}, "sources": {},
        "barracks": False, "airport": False, "units": {}, "planes": {},
        "holds": [], "lost": [], "last_attack": 0,
        "pop": 0, "satisfaction": 0, "welfare": 0, "health": 0,
        "tax": 0, "spent": 0, "last": time.time(), "v": 20,
        "ally": None, "people": {}, "ally_marriage": None, "royal_cities": [],
        "last_baby": 0,
    }

def peek_player(uid):
    """فقط خواندن؛ اگر بازیکن نبود None (بازیکن جدید نمی‌سازد)."""
    key = str(uid)
    if key in DATA:
        return DATA[key]
    if DB_URL:
        return db_load_player(key)
    return None


def get_player(uid):
    key = str(uid)
    p = DATA.get(key)
    if p is None:
        if DB_URL:
            p = db_load_player(key)
        if p is None:
            p = new_player()
            DATA[key] = p
            DIRTY.add(key)
            save_data()
            return p
        DATA[key] = p
    DIRTY.add(key)
    for k, d in (("built", []), ("villages", {}), ("sources", {}),
                 ("units", {}), ("planes", {}), ("holds", []), ("lost", [])):
        if not isinstance(p.get(k), type(d)):
            p[k] = d
    p.setdefault("country", None)
    p.setdefault("last_attack", 0)
    p.setdefault("barracks", False)
    p.setdefault("airport", False)
    p.setdefault("spent", 0)
    p.setdefault("last", time.time())
    p.setdefault("tax", 0)
    p.setdefault("pop", 0)
    p.setdefault("satisfaction", 0)
    p.setdefault("welfare", 0)
    p.setdefault("health", 0)
    p.setdefault("v", 20)
    p.setdefault("ally", None)
    p.setdefault("people", {})
    p.setdefault("ally_marriage", None)
    p.setdefault("royal_cities", [])
    p.setdefault("last_baby", 0)
    p.setdefault("houses", 0)
    p.setdefault("civs", [])
    if not isinstance(p.get("army"), list):
        p["army"] = []
    # مهاجرت نیروهای قدیمی به فهرست ارتش
    if p.get("units"):
        for k, cnt in list(p["units"].items()):
            for _ in range(int(cnt)):
                p["army"].append([0, 0, 0])
        p["units"] = {}
    if p.get("planes"):
        p["planes"] = {}
    return p

def cdata(p):
    return WORLD[p["country"]]

def cities(p):
    """[(نام، قیمت، درآمد ساعتی), ...] شش شهر کشور"""
    return [(n,) + TIERS[i] for i, n in enumerate(cdata(p)["c"])]


ANCIENT_PLACES = {
    "ایران": ["تخت جمشید", "پاسارگاد", "شوش", "همدان کهن", "اصفهان قدیم", "ری باستان"],
    "ترکیه": ["آناتولی", "قسطنطنیه", "ترابوزان", "ازمیر کهن", "قونیه", "بورسا"],
    "عراق": ["بابل", "نینوا", "اور", "کیش کهن", "سامرا", "اوروک"],
    "عربستان": ["مکه کهن", "مدائن", "درعیه", "حجر", "طائف", "ینبع"],
    "امارات": ["جلفار", "صر", "دبی کهن", "ابوظبی قدیم", "خورفکان", "فجیره کهن"],
    "مصر": ["تبس", "ممفیس", "اسکندریه کهن", "جیزه", "ابیدوس", "فیوم"],
    "روسیه": ["کیف کهن", "نووگورود", "مسکو قدیم", "ولادیمیر", "کازان", "سوزدال"],
    "چین": ["چانگان", "لوئویانگ", "پکن کهن", "نانجینگ", "هانگژو", "شیان"],
    "آمریکا": ["جیمزتاون", "بوستون کهن", "فیلادلفیا", "ویلیامزبورگ", "سالم", "چارلستون"],
    "انگلیس": ["لندن کهن", "یورک", "کمبریج قدیم", "آکسفورد", "باث", "کانتربری"],
    "فرانسه": ["لوتوس", "لیون کهن", "مارسی قدیم", "پاریس کهن", "بردو", "رنس"],
    "آلمان": ["آخن", "کلن کهن", "هایدلبرگ", "نورنبرگ", "ماینتس", "ترییر"],
    "ایتالیا": ["رم کهن", "فلورانس", "ونیز", "پمپئی", "میلان قدیم", "راونا"],
    "اسپانیا": ["تولدو", "کوردوبا", "سویل کهن", "گرانادا", "سالامانکا", "لئون"],
    "ژاپن": ["کیوتو", "نارا", "اوساکا کهن", "کاماکورا", "ادو", "ساکای"],
    "کره جنوبی": ["سئول کهن", "گیونگجو", "پوسان قدیم", "کایجو", "سوون", "آندونگ"],
    "هند": ["پاتالی‌پوترا", "ورینداوان", "آگرا کهن", "دهلی قدیم", "جی‌پور", "وارانسی"],
    "پاکستان": ["موهنجو دارو", "لاهور کهن", "پیشاور", "تاکسیلا", "مولتان", "کراچی کهن"],
    "افغانستان": ["بلخ", "هرات کهن", "قندهار", "غزنی", "بامیان", "جلال‌آباد قدیم"],
    "آذربایجان": ["شماخی", "گنجه", "باکو کهن", "شکی", "قوبا", "نخجوان"],
    "سوریه": ["تدمر", "دمشق کهن", "حلب قدیم", "اپامیا", "لاذقیه کهن", "حمص"],
    "قطر": ["الزباره", "البدع", "الخویر", "فریحه", "الدوحه کهن", "الوکره"],
    "برزیل": ["سالوادور", "اولیندا", "ریو کهن", "سان‌پائولو قدیم", "میناس", "پارا"],
    "آرژانتین": ["بوئنوس آیرس کهن", "کوردوبا", "سالتا", "مندوزا قدیم", "توکومان", "سانتا فه"],
    "استرالیا": ["سیدنی کهن", "پورت آرتور", "ملبورن قدیم", "آدلاید", "باتهرست", "فرمانتل"],
    "کانادا": ["کبک کهن", "مونترال قدیم", "هالیفاکس", "ویکتوریا", "چارلستون کانادا", "سن‌جانز"],
    "اوکراین": ["کیف", "لویو", "خارکیف کهن", "ادسا", "چرنیهیو", "پولتاوا"],
    "اندونزی": ["توبان", "پالمبانگ", "یوگیاکارتا", "سورابایا کهن", "ماکاسار", "آچه"],
    "مالزی": ["ملاکا", "جورج‌تاون", "ایپو کهن", "کوانتان", "تایپینگ", "کوتا بهارو"],
    "مراکش": ["فاس کهن", "مراکش قدیم", "رباط", "طنجه", "اصیله", "ورزازات"],
    "یونان": ["آتن باستان", "اسپارت", "دلفی", "اولمپیا", "کورینت", "میکن"],
}

ANCIENT_SOURCES = {
    "ایران": ["ابریشم", "قالی", "ادویه", "نفت", "مروارید"],
    "ترکیه": ["فرش", "ادویه", "قهوه", "سنگ مرمر", "ابریشم"],
    "عراق": ["خرما", "ادویه", "کتیبه‌های گلی", "نفت", "گندم"],
    "عربستان": ["کندر", "ادویه", "مروارید", "طلا", "خرما"],
    "امارات": ["مروارید", "کندر", "ادویه", "طلا", "نمک"],
    "مصر": ["طلا", "پاپیروس", "گندم", "کتان", "ادویه"],
    "روسیه": ["خز", "چوب", "خاویار", "موم", "آهن"],
    "چین": ["ابریشم", "چای", "کاغذ", "چینی", "ادویه"],
    "آمریکا": ["توتون", "پنبه", "چوب", "ماهی", "نقره"],
    "انگلیس": ["پشم", "قلع", "زغال", "کاغذ", "نساجی"],
    "فرانسه": ["شراب", "نمک", "پنیر", "کاغذ", "ابریشم"],
    "آلمان": ["آهن", "نقره", "نمک", "چوب", "نساجی"],
    "ایتالیا": ["شراب", "سنگ مرمر", "زیتون", "ابریشم", "شیشه"],
    "اسپانیا": ["نقره", "زعفران", "شراب", "پشم", "زیتون"],
    "ژاپن": ["برنج", "چای", "ابریشم", "مس", "چینی"],
    "کره جنوبی": ["جینسینگ", "ابریشم", "چای", "آهن", "چینی"],
    "هند": ["ادویه", "پنبه", "چای", "ابریشم", "جواهر"],
    "پاکستان": ["پنبه", "ادویه", "سنگ نمک", "چرم", "گندم"],
    "افغانستان": ["لاجورد", "زعفران", "قالی", "میوه خشک", "ابریشم"],
    "آذربایجان": ["نفت", "ابریشم", "قالی", "پنبه", "خاویار"],
    "سوریه": ["ابریشم", "ادویه", "صابون", "زیتون", "شیشه"],
    "قطر": ["مروارید", "کندر", "ماهی", "ادویه", "طلا"],
    "برزیل": ["قند", "طلا", "چوب", "قهوه", "الماس"],
    "آرژانتین": ["نقره", "چرم", "گاو", "شراب", "پشم"],
    "استرالیا": ["پشم", "طلا", "چوب", "سنگ آهن", "ماهی"],
    "کانادا": ["خز", "چوب", "ماهی", "نقره", "گندم"],
    "اوکراین": ["گندم", "چودار", "آهن", "نمک", "چوب"],
    "اندونزی": ["ادویه", "چوب صندل", "برنج", "طلا", "قند"],
    "مالزی": ["ادویه", "قلع", "چوب", "کائوچو", "طلا"],
    "مراکش": ["طلا", "نمک", "چرم", "ادویه", "خرما"],
    "یونان": ["زیتون", "شراب", "سنگ مرمر", "نقره", "عسل"],
}


def village_name_for(country, ci, vi):
    pl = ANCIENT_PLACES.get(country) or ANCIENT_PLACES["ایران"]
    return pl[(ci * 3 + vi) % len(pl)]


def source_names_for(country):
    return ANCIENT_SOURCES.get(country) or ANCIENT_SOURCES["ایران"]


def village_names(p, ci):
    c = p["country"]
    return [village_name_for(c, ci, vi) for vi in range(3)]

def source_names(p):
    return source_names_for(p["country"])

def unit_names(p):
    return cdata(p)["u"]

def plane_names(p):
    return cdata(p)["p"]

def flag(p):
    return cdata(p)["f"]

def rank_of(pop):
    r = RANKS[0][1]
    for limit, title in RANKS:
        if pop >= limit:
            r = title
    return r

def parcel_name(country, ci, vi):
    cs = [(n,) + TIERS[i] for i, n in enumerate(WORLD[country]["c"])]
    cname = cs[ci][0]
    if vi is None or vi < 0:
        return cname
    return f"{village_name_for(country, ci, vi)} ({cname})"

def parcel_income(country, ci, vi):
    inc = TIERS[ci][1]
    if vi is None or vi < 0:
        return inc
    return int(inc * VILLAGE_FACTORS[vi])

def parcel_area(ci, vi):
    if vi is None or vi < 0:
        return CITY_AREA[ci]
    return VILLAGE_AREA

def holds_income(p):
    return sum(parcel_income(h["country"], h["ci"], h.get("vi", -1))
               for h in p.get("holds", []))

def country_area(p):
    if not p["country"]:
        return 0
    a = sum(CITY_AREA[i] for i in p["built"])
    for bought in p["villages"].values():
        a += VILLAGE_AREA * len(bought)
    a += sum(parcel_area(h["ci"], h.get("vi", -1)) for h in p.get("holds", []))
    return a

def village_info(p, ci, vi):
    city_name, _, city_inc = cities(p)[ci]
    inc = int(city_inc * VILLAGE_FACTORS[vi])
    return village_names(p, ci)[vi], inc * VILLAGE_PAYBACK, inc

def villages_income(p):
    total = 0
    for ci_key, bought in p["villages"].items():
        ci = int(ci_key)
        if ci >= len(cities(p)):
            continue
        for vi in bought:
            if vi < 3:
                total += village_info(p, ci, vi)[2]
    return total

def source_level(p, ci, si):
    return p["sources"].get(f"{ci}:{si}", 0)

def source_cost(level):
    if level >= SOURCE_MAX_LEVEL:
        return None
    return SOURCE_COSTS[level]

def sources_income(p):
    total = 0
    for ci in p["built"]:
        for si in range(len(source_names(p))):
            total += source_level(p, ci, si) * SOURCE_INCOME_PER_LEVEL
    return total

def army_power(p):
    base = sum(soldier_power(e) for e in (p.get("army") or []))
    return int(base * (1 + royal_pct(p) + marriage_pct(p)))

def city_income(p):
    if not p["country"]:
        return 0
    base = (sum(cities(p)[i][2] for i in p.get("built", [])) + villages_income(p)
            + sources_income(p) + holds_income(p))
    return int(base * (1 + p["tax"] / 200) * (1 + royal_pct(p) + marriage_pct(p)))

def accrue(p):
    now = time.time()
    hours = (now - p["last"]) / 3600
    if hours > 0:
        p["coins"] += int(city_income(p) * hours)
        p["last"] = now

def fmt(n):
    n = int(n)
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:g}B"
    if n >= 1_000_000:
        v = n / 1_000_000
        return f"{v:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        return f"{n / 1_000:.0f}K"
    return str(n)

def panel_text(p):
    if not p["country"]:
        return "🌍 برای شروع، کشورت را انتخاب کن:"
    lines = [
        f"<b>⚔️ امپراتوری {oldc(p['country'])} {flag(p)}</b>",
        f"👤 {_htmlmod.escape(p.get('owner') or 'بدون نام')}  •  🏅 {rank_of(p['pop'])}",
        "<blockquote>"
        f"💰 سکه: <b>{fmt(p['coins'])}</b>\n"
        f"📈 درآمد ساعتی: <b>{fmt(city_income(p))}</b>\n"
        f"🏙 شهرها: <b>{len(p['built'])}</b> از {len(cities(p))}  •  🌍 {country_area(p):,} کیلومتر\n"
        f"⚔️ قدرت ارتش: <b>{army_power(p):,}</b>\n"
        f"👥 مردم: <b>{total_people(p)}</b>  •  🏠 خانه‌ها: <b>{p.get('houses', 0)}</b>\n"
        f"💸 مالیات: <b>{p['tax']}%</b>"
        "</blockquote>",
    ]
    bonus = int(royal_pct(p) * 100)
    if bonus:
        lines.append(f"👑 پاداش پادشاه/اعظم: <b>+{bonus}%</b>")
    if p.get('ally_marriage'):
        lines.append(f"💍 پادشاهی جدید: <b>+{p['ally_marriage'].get('pct', 0)}%</b>")
    return "\n".join(lines)


def cities_text(p):
    lines = ["🏙 شهرهای " + oldc(p.get("country") or ""), "────────────", ""]
    for i, (name, cost, inc) in enumerate(cities(p)):
        if i in p["built"]:
            lines.append(f"✅ {name}  •  📈 {fmt(inc)}")
        elif city_locked(p, i):
            lines.append(f"🔒 {name}  •  🔒 قفل (اول شهر قبلی)")
        else:
            lines.append(f"🏗 {name}  •  💰 {fmt(cost)}")
            lines.append(f"   📈 درآمد: {fmt(inc)} در ساعت")
    lines += ["────────────", f"💵 موجودی: {fmt(p['coins'])} سکه"]
    return "\n".join(lines)


def city_villages_text(p, ci):
    name, _, city_inc = cities(p)[ci]
    bought = p["villages"].get(str(ci), [])
    lines = [f"🏘 روستاهای {name}", "────────────", ""]
    for vi in range(3):
        vn, price, inc = village_info(p, ci, vi)
        mark = "✅" if vi in bought else "🏗"
        lines.append(f"{mark} {vn}")
        lines.append(f"   💰 {fmt(price)}  •  📈 {fmt(inc)} در ساعت")
    lines += ["────────────", f"📈 درآمد شهر: {fmt(city_inc)} در ساعت",
              f"💵 موجودی: {fmt(p['coins'])} سکه"]
    return "\n".join(lines)


def city_sources_text(p, ci):
    name = cities(p)[ci][0]
    lines = [f"🏭 کارگاه‌های {name}", "────────────", ""]
    for si, sname in enumerate(source_names(p)):
        lvl = source_level(p, ci, si)
        inc = lvl * SOURCE_INCOME_PER_LEVEL
        bar = "▰" * lvl + "▱" * (SOURCE_MAX_LEVEL - lvl)
        nxt = "MAX 🔝" if lvl >= SOURCE_MAX_LEVEL else fmt(source_cost(lvl))
        lines.append(f"🔧 {sname}  •  لول {lvl}")
        lines.append(f"   {bar}  📈 {fmt(inc)} در ساعت")
        lines.append(f"   ⬆️ ارتقا: {nxt}")
    lines += ["────────────", f"💵 موجودی: {fmt(p['coins'])} سکه"]
    return "\n".join(lines)


def army_text(p):
    lines = [f"⚔️ ارتش {oldc(p['country'])} {flag(p)}", ""]
    army = p.get("army") or []
    from collections import Counter
    cnt = Counter((int(e[0]), int(e[1])) for e in army)
    if not army:
        lines.append("هنوز ارتشی نداری.")
    else:
        for t in range(4):
            parts = []
            for gr in range(3):
                n = cnt.get((t, gr), 0)
                if n:
                    parts.append(f"{GRADE_LABELS[t][gr]}: {n}")
            if parts:
                lines.append(f"{SOLDIER_ICON[t]} {legend_units(p)[t]} ({sum(cnt.get((t, gr), 0) for gr in range(3))}) — "
                             + "، ".join(parts))
        lines.append("")
        lines.append(f"🪖 مجموع سربازها: {len(army)}")
        up = sum(1 for e in army if int(e[2]) >= MAX_UPGRADE)
        lines.append(f"⏫ فول‌ارتقا: {up} | میانگین لول: {sum(int(e[2]) for e in army) / len(army):.1f}")
    lines += ["",
              f"🏘 مردم غیرنظامی: {count_civs(p)}",
              f"🧑‍🤝‍🧑 کل مردم: {total_people(p)} — 🏠 خانه‌ها: {p.get('houses', 0)}",
              f"⚔️ قدرت کل: {army_power(p):,}",
              f"💰 موجودی: {fmt(p['coins'])} سکه"]
    return "\n".join(lines)


def war_text(p):
    lines = [f"🌍 سرزمین {oldc(p['country'])} {flag(p)}", "────────────", "",
             f"🗺 مساحت: {country_area(p):,} کیلومتر مربع",
             f"⚔️ قدرت ارتش: {army_power(p):,}", ""]
    if p.get("holds"):
        lines.append("🚩 بخش‌های اشغال‌شدهٔ تو:")
        for h in p["holds"]:
            lines.append(f"   • {parcel_name(h['country'], h['ci'], h.get('vi', -1))}"
                         f"  از {DATA.get(str(h['from']), {}).get('owner') or 'بدون نام'}")
        lines.append("")
    else:
        lines.append("🚩 بخش اشغال‌شده‌ای نداری.")
    if p.get("lost"):
        lines.append("💔 بخش‌های از دست رفته:")
        for l in p["lost"]:
            lines.append(f"   • {parcel_name(l['country'], l['ci'], l.get('vi', -1))}"
                         f"  دست {DATA.get(str(l['by']), {}).get('owner') or 'بدون نام'}")
        lines.append("")
    else:
        lines.append("💔 چیزی از دست ندادی.")
    ready = max(0, int(ATTACK_COOLDOWN - (time.time() - p.get("last_attack", 0))))
    if ready > 0:
        lines.append(f"⏳ حملهٔ بعدی: {ready // 60 + 1} دقیقه دیگر")
    lines += ["────────────", "⚔️ حمله: روی پیام حریف ریپلای کن و بنویس «حمله»",
              "🤝 همکاری: با هم‌پیمانت روی پیام هدف ریپلای کن و بنویس «همکاری»"]
    return "\n".join(lines)


def _decimate(p, div):
    """بخشی از سربازهای بازنده را حذف می‌کند."""
    army = p.get("army") or []
    if not army:
        return
    n = max(1, len(army) // (div * 3))
    for _ in range(n):
        if army:
            army.pop(_random.randrange(len(army)))
    p["army"] = army


def seize(loser, loser_uid, winner_uid):
    """یک بخش از بازنده را به برنده می‌دهد."""
    parcels = []
    for ci_key in sorted(loser["villages"], key=lambda x: int(x)):
        vs = loser["villages"][ci_key]
        if vs:
            vi = max(vs)
            vs.remove(vi)
            parcels.append({"country": loser["country"], "ci": int(ci_key), "vi": vi,
                            "from": loser_uid})
            loser["lost"].append({"country": loser["country"], "ci": int(ci_key), "vi": vi,
                                  "by": winner_uid})
            return parcels
    if loser["built"]:
        ci = min(loser["built"])
        loser["built"].remove(ci)
        parcels.append({"country": loser["country"], "ci": ci, "vi": -1, "from": loser_uid})
        loser["lost"].append({"country": loser["country"], "ci": ci, "vi": -1, "by": winner_uid})
        for vi in loser["villages"].pop(str(ci), []):
            parcels.append({"country": loser["country"], "ci": ci, "vi": vi, "from": loser_uid})
            loser["lost"].append({"country": loser["country"], "ci": ci, "vi": vi,
                                  "by": winner_uid})
    return parcels

def restore_lost(owner, other_uid):
    """بخش‌هایی که دیگر دیگران از او گرفته‌اند را پس می‌گیرد."""
    back = []
    keep = []
    for l in owner["lost"]:
        if str(l["by"]) == str(other_uid):
            back.append(l)
            if l.get("vi", -1) < 0:
                if l["ci"] not in owner["built"]:
                    owner["built"].append(l["ci"])
                owner["built"] = sorted(set(owner["built"]))
            else:
                vs = owner["villages"].setdefault(str(l["ci"]), [])
                if l["vi"] not in vs:
                    vs.append(l["vi"])
        else:
            keep.append(l)
    owner["lost"] = keep
    return back

def do_attack(att_uid, def_uid):
    a = get_player(att_uid)
    d = get_player(def_uid)
    if not a["country"] or not d["country"]:
        return "هر دو طرف باید اول کشورشون رو انتخاب کرده باشن."
    accrue(a)
    accrue(d)
    wait = int(ATTACK_COOLDOWN - (time.time() - a.get("last_attack", 0)))
    if wait > 0:
        mins = wait // 60 + 1
        return f"⏳ هنوز زوده برای حمله بعدی — {mins} دقیقه دیگر می‌تونی حمله کنی."
    ap, dp = army_power(a), army_power(d)
    an = a.get("owner") or "بدون نام"
    dn = d.get("owner") or "بدون نام"
    a["last_attack"] = time.time()
    if ap == dp:
        save_data()
        return (f"⚔️ {an} به {dn} حمله کرد ولی قدرتشون برابر بود ({ap:,}) — جنگی رخ نداد.\n"
                "شاید نیاز به سرباز یا هواپیمای بیشتری داری.")
    if ap > dp:
        winner, loser, w_uid, l_uid, w_name, l_name = a, d, att_uid, def_uid, an, dn
    else:
        winner, loser, w_uid, l_uid, w_name, l_name = d, a, def_uid, att_uid, dn, an
    lines = [f"⚔️ نبرد! {an} به {dn} حمله کرد",
             f"قدرت {an}: {ap:,} | قدرت {dn}: {dp:,}",
             f"🏆 برنده: {w_name}", ""]
    # نیروها
    _decimate(loser, 5)
    # پول
    cut = int(loser["coins"] * 0.1)
    if cut > 0:
        loser["coins"] -= cut
        winner["coins"] += cut
        lines.append(f"💰 {fmt(cut)} سکه از بازنده به برنده رفت")
    # پس گرفتن سرزمین‌های اشغال‌شده
    if winner is a:
        back = restore_lost(a, def_uid)
        if back:
            for h in list(d["holds"]):
                if str(h.get("from")) == str(att_uid):
                    d["holds"].remove(h)
            lines.append("🔙 بخش‌های از دست رفته‌ات پس گرفته شد: "
                         + "، ".join(parcel_name(x["country"], x["ci"], x.get("vi", -1))
                                     for x in back))
    # یک بخش از بازنده
    parcels = seize(loser, l_uid, w_uid)
    if parcels:
        for pr in parcels:
            winner["holds"].append(pr)
        lines.append("🚩 اشغال شد: " + "، ".join(
            parcel_name(pr["country"], pr["ci"], pr.get("vi", -1)) for pr in parcels))
    else:
        lines.append("این بازیکن سرزمینی برای گرفتن نداشت.")
    lines.append("")
    lines.append(f"قدرت جدید {w_name}: {army_power(winner):,} | قدرت جدید {l_name}: {army_power(loser):,}")
    save_data()
    return "\n".join(lines)

def _ranked(by="income", limit=10):
    """برمی‌گرداند: [(uid, player), ...] مرتب‌شده."""
    out = []
    if DB_URL:
        rows = db_stats(by, 30)
        for uid, owner, country, inc, pw, cities in rows:
            pl = db_load_player(uid)
            if pl:
                out.append((uid, pl))
    else:
        for uid, pl in DATA.items():
            if pl.get("country"):
                out.append((uid, pl))
        out.sort(key=lambda kv: city_income(kv[1]) if by == "income" else army_power(kv[1]),
                 reverse=True)
    return out[:limit]


def _line_player(i, pl, by="income"):
    medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, f"{i}.")
    who = pl.get("owner") or "بدون نام"
    fl = WORLD.get(pl.get("country"), {}).get("f", "")
    inc = city_income(pl)
    pw = army_power(pl)
    cities_n = len(pl.get("built", []))
    units = len(pl.get("army") or [])
    planes = 0
    parts = [f"{medal} {who} — {fl} {oldc(pl.get('country', ''))}"]
    parts.append(f"💰 {fmt(pl.get('coins', 0))} سکه")
    parts.append(f"📈 {fmt(inc)} در ساعت")
    parts.append(f"🏙 {cities_n} شهر")
    parts.append(f"⚔️ {pw:,} قدرت")
    parts.append(f"👮 {units} سرباز / ✈️ {planes} هواپیما")
    return "\n".join(parts)


def leaderboard_text():
    rows = _ranked("income", 10)
    rows = [(u, pl) for u, pl in rows if city_income(pl) > 0 or pl.get("built")]
    if not rows:
        return "هنوز کسی بازی رو شروع نکرده 🏆"
    lines = ["🏆 برترین کشورها (بر اساس درآمد ساعتی)", ""]
    for i, (uid, pl) in enumerate(rows, 1):
        lines.append(_line_player(i, pl))
        lines.append("")
    return "\n".join(lines).strip()


def army_top_text():
    rows = _ranked("power", 15)
    rows = [(u, pl) for u, pl in rows if army_power(pl) > 0]
    if not rows:
        return "هنوز هیچ ارتشی ساخته نشده ⚔️"
    lines = ["🏆 برترین ارتش‌ها (بر اساس قدرت)", ""]
    for i, (uid, pl) in enumerate(rows[:10], 1):
        lines.append(_line_player(i, pl))
        lines.append("")
    return "\n".join(lines).strip()


def all_players_brief():
    """[(uid, owner, country, banned_flag, ban_until)]"""
    out = []
    if DB_URL:
        conn = _pg()
        cur = conn.cursor()
        cur.execute("SELECT uid, data FROM players")
        rows = cur.fetchall()
        for uid, d in rows:
            try:
                pl = json.loads(d)
            except Exception:
                continue
            out.append((uid, pl.get("owner") or "بدون نام", pl.get("country") or "",
                        bool(pl.get("banned")), pl.get("ban_until", 0) or 0))
    else:
        for uid, pl in DATA.items():
            out.append((uid, pl.get("owner") or "بدون نام", pl.get("country") or "",
                        bool(pl.get("banned")), pl.get("ban_until", 0) or 0))
    out.sort(key=lambda r: r[1])
    return out


def player_profile_text(pl, uid=""):
    fl = WORLD.get(pl.get("country"), {}).get("f", "")
    lines = [
        f"👤 {pl.get('owner') or 'بدون نام'}  (ID: {uid})",
        f"{fl} کشور: {oldc(pl['country']) if pl.get('country') else '—'}",
        f"💰 سکه: {fmt(pl.get('coins', 0))}",
        f"📈 درآمد ساعتی: {fmt(city_income(pl))}",
        f"🏙 شهرها: {len(pl.get('built', []))} — مساحت {country_area(pl):,} کیلومتر",
        f"🏘 روستاها: {sum(len(v) for v in (pl.get('villages') or {}).values())}",
        f"⚔️ قدرت ارتش: {army_power(pl):,}",
        f"👮 سرباز: {sum((pl.get('units') or {}).values())} / ✈️ هواپیما: {sum((pl.get('planes') or {}).values())}",
        f"🚩 اشغال‌شده: {len(pl.get('holds') or [])} / 💔 از دست رفته: {len(pl.get('lost') or [])}",
        f"💰 مجموع خرج: {fmt(pl.get('spent', 0))}",
        f"🚫 وضعیت: {'بن دائم' if pl.get('banned') else ('بن تا ' + time.strftime('%H:%M %d/%m', time.gmtime(pl['ban_until'])) if pl.get('ban_until', 0) > time.time() else 'آزاد')}",
    ]
    return "\n".join(lines)


def is_banned(pl):
    return bool(pl.get("banned")) or (pl.get("ban_until", 0) or 0) > time.time()


def ban_text(pl):
    if pl.get("banned"):
        return "🚫 حساب شما برای همیشه از بازی بن شده."
    if (pl.get("ban_until", 0) or 0) > time.time():
        mins = int((pl["ban_until"] - time.time()) // 60) + 1
        h, m = divmod(mins, 60)
        return f"🚫 حساب شما بن شده — حدود {h} ساعت و {m} دقیقه دیگر باز می‌شود."
    return ""


def transfer_coins(sender, target, amount):
    """انتقال سکه؛ برمی‌گرداند متن نتیجه."""
    amount = int(amount)
    if amount <= 0:
        return "مبلغ نامعتبره."
    if sender is target:
        return "به خودت نمی‌تونی انتقال بدی 🙂"
    accrue(sender)
    accrue(target)
    if sender.get("coins", 0) < amount:
        return f"پول کافی نداری (موجودی: {fmt(sender.get('coins', 0))})"
    sender["coins"] -= amount
    target["coins"] += amount
    save_data()
    return (f"✅ {fmt(amount)} سکه به {target.get('owner') or 'بدون نام'} منتقل شد\n"
            f"موجودی تو: {fmt(sender['coins'])}")


def buy_all(p):
    """ارزان‌ترین خریدهای ممکن را تا جایی که پول هست انجام می‌دهد."""
    got = {"city": [], "village": [], "up": 0, "barracks": False, "airport": False}
    spent = 0
    changed = True
    while changed:
        changed = False
        cs = cities(p)
        # شهر
        for i, (nm, cost, inc) in enumerate(cs):
            if i not in p["built"] and p["coins"] >= cost:
                p["coins"] -= cost
                p["spent"] += cost
                p["built"].append(i)
                p["built"] = sorted(set(p["built"]))
                p["pop"] += 100 * (2 ** i)
                got["city"].append(nm)
                spent += cost
                changed = True
                break
        if changed:
            continue
        # روستا
        for ci in p["built"]:
            bought = p["villages"].get(str(ci), [])
            for vi in range(3):
                if vi in bought:
                    continue
                vn, price, inc = village_info(p, ci, vi)
                if p["coins"] >= price:
                    p["coins"] -= price
                    p["spent"] += price
                    bought.append(vi)
                    p["villages"][str(ci)] = bought
                    p["pop"] += 25 * (vi + 1)
                    got["village"].append(vn)
                    spent += price
                    changed = True
                break
            if changed:
                break
        if changed:
            continue
        # کارگاه‌ها
        for ci in p["built"]:
            for si in range(2):
                lvl = source_level(p, ci, si)
                if lvl >= SOURCE_MAX_LEVEL:
                    continue
                cost = source_cost(lvl)
                if p["coins"] >= cost:
                    p["coins"] -= cost
                    p["spent"] += cost
                    p["sources"][f"{ci}:{si}"] = lvl + 1
                    got["up"] += 1
                    spent += cost
                    changed = True
                    break
            if changed:
                break
        if changed:
            continue
        # پادگان و فرودگاه
        if not p["barracks"] and p["coins"] >= BARRACKS_COST:
            p["coins"] -= BARRACKS_COST
            p["spent"] += BARRACKS_COST
            p["barracks"] = True
            got["barracks"] = True
            spent += BARRACKS_COST
            changed = True
            continue
        if not p["airport"] and p["coins"] >= AIRPORT_COST:
            p["coins"] -= AIRPORT_COST
            p["spent"] += AIRPORT_COST
            p["airport"] = True
            got["airport"] = True
            spent += AIRPORT_COST
            changed = True
            continue
    return got, spent


# ================= مردم سرزمین، پادشاه، ازدواج =================
import random as _random

MALE_NAMES = ["آرش", "بهرام", "کیان", "سام", "رستم", "داریوش", "آرمان", "پویا",
              "سورنا", "کاوه", "فریدون", "بابک", "امیر", "رضا", "محمد", "آریا",
              "هومن", "سهیل", "نوید", "کوروش", "ایلیا", "بردیا", "شایان", "مانی"]
FEMALE_NAMES = ["آتوسا", "روشنک", "نازنین", "مهسا", "سارا", "الناز", "پریسا", "شیوا",
                "نیلوفر", "ترانه", "یاسمین", "آیدا", "تارا", "رها", "مهتاب", "سوگند",
                "آرمیتا", "هستی", "غزل", "نگار", "ستایش", "کیمیا", "آنیتا", "دریا"]
JOBS = ["کشاورز", "سرباز", "آهنگر", "تاجر", "کاهن", "شکارچی", "صنعتگر",
        "فرمانده", "دیده‌بان", "معمار", "مغز متفکر", "پزشک"]
GRADE_BONUS = {"ساده": 0.15, "کمیاب": 0.20, "افسانهای": 0.35}
GRADE_ICON = {"ساده": "⚪", "کمیاب": "🔵", "افسانهای": "🟣"}
GRADE_RANGE = {"ساده": (40, 120), "کمیاب": (150, 320), "افسانهای": (400, 900)}
MARRIAGE_PCT = {("افسانهای", "افسانهای"): 25, ("افسانهای", "کمیاب"): 18,
                ("افسانهای", "ساده"): 12, ("کمیاب", "کمیاب"): 10,
                ("کمیاب", "ساده"): 8, ("ساده", "ساده"): 5}


def grade_for_city(p, ci):
    """بر اساس خوبی کشور و امنیت شهر: شهر ضعیف‌تر → مردم ساده‌تر."""
    q = ci + (1 if p.get("barracks") else 0) + (1 if p.get("airport") else 0) \
        + int(p.get("satisfaction", 0) // 40) + int(len(p.get("built", [])) // 3)
    r = _random.random()
    if q >= 6 and r < 0.40:
        return "افسانهای"
    if q >= 4 and r < 0.55:
        return "کمیاب"
    if q >= 2 and r < 0.30:
        return "کمیاب"
    return "ساده"


def gen_people(p, force=False):
    pe = p.setdefault("people", {})
    pool = pe.get("pool")
    if pool and not force:
        return pool
    pool = []
    m_names, f_names = name_pools(p.get("country") or "ایران")
    used = set()
    for ci in p.get("built", []):
        for _ in range(2):
            g = _random.choice(["m", "f"])
            src = list(m_names if g == "m" else f_names)
            _random.shuffle(src)
            nm = next((x for x in src if x not in used), f"{src[0]} {_random.randint(2, 9)}")
            used.add(nm)
            gr = grade_for_city(p, ci)
            lo, hi = GRADE_RANGE[gr]
            pool.append({"n": nm, "g": g, "job": _random.choice(JOBS), "grade": gr,
                         "pow": _random.randint(lo, hi), "city": ci, "role": None})
    pe["pool"] = pool
    return pool


def royal_pct(p):
    pe = p.get("people") or {}
    best = 0.0
    for role in ("king", "queen", "great"):
        per = pe.get(role)
        if per:
            b = GRADE_BONUS.get(per["grade"], 0)
            if role == "great":
                b -= 0.05
            best = max(best, b)
    return best


def marriage_pct(p):
    m = p.get("ally_marriage") or {}
    return m.get("pct", 0) / 100.0


def people_text(p):
    pool = gen_people(p)
    if not p.get("built"):
        return "👥 مردم سرزمین\n────────────\n\n🏙 اول باید یک شهر بسازی تا مردم سرزمین پیدا شن."
    pe = p.get("people") or {}
    lines = ["👥 مردم سرزمین", "────────────", ""]
    for role, icon, title in (("king", "👑", "پادشاه"), ("queen", "👸", "ملکه"), ("great", "⭐", "اعظم")):
        per = pe.get(role)
        if per:
            lines.append(f"{icon} {title}: {per['n']}  •  {per['grade']}  •  ⚡ {per['pow']}")
    if not any(pe.get(r) for r in ("king", "queen", "great")):
        lines.append("هنوز کسی رو انتخاب نکردی.")
    lines += ["", f"📈 پاداش فعلی: +{int(royal_pct(p) * 100)}%  (درآمد و تجهیزات)", "",
              "👇 روی هر اسم بزن تا مشخصاتش رو ببینی و انتخاب کنی"]
    return "\n".join(lines)


def people_kb(p):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    pool = gen_people(p)
    pe0 = p.get("people") or {}
    taken = {}
    for r, ic in (("king", "👑"), ("queen", "👸"), ("great", "⭐")):
        x = pe0.get(r)
        if x:
            taken[(x.get("n"), x.get("pow"))] = ic
    rows, row = [], []
    for i, per in enumerate(pool):
        mark = taken.get((per["n"], per["pow"]), "")
        row.append(InlineKeyboardButton(
            f"{mark or GRADE_ICON[per['grade']]} {per['n']}", callback_data=f"ppl:v:{i}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    pe = p.get("people") or {}
    if pe.get("king") and pe.get("queen"):
        rows.append([InlineKeyboardButton("👶 بچه‌دار شدن", callback_data="ppl:baby")])
    rows.append([InlineKeyboardButton("🔄 مردم جدید", callback_data="ppl:new"),
                 InlineKeyboardButton("بازگشت", callback_data="back")])
    return InlineKeyboardMarkup(rows)


def person_text(p, per):
    gname = "مرد" if per["g"] == "m" else "زن"
    cname = cities(p)[per["city"]][0] if per["city"] < len(cities(p)) else "—"
    return "\n".join([
        f"👤 {per['n']}",
        f"جنسیت: {gname}",
        f"کار: {per['job']}",
        f"درجه: {GRADE_ICON[per['grade']]} {per['grade']}",
        f"قدرت: {per['pow']}",
        f"شهر: {cname}",
    ])


def person_kb(per, i):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    rows = []
    if per["g"] == "m":
        rows.append([InlineKeyboardButton("👑 انتخاب به عنوان پادشاه", callback_data=f"ppl:set:{i}:king")])
    else:
        rows.append([InlineKeyboardButton("👸 انتخاب به عنوان ملکه", callback_data=f"ppl:set:{i}:queen")])
    rows.append([InlineKeyboardButton("⭐ انتخاب به عنوان اعظم", callback_data=f"ppl:set:{i}:great")])
    rows.append([InlineKeyboardButton("⬅️ برگشت", callback_data="people")])
    return InlineKeyboardMarkup(rows)


def set_role(p, i, role):
    pool = gen_people(p)
    pe = p.setdefault("people", {})
    if i < 0 or i >= len(pool):
        return "این نفر پیدا نشد."
    per = dict(pool[i])
    per["role"] = role
    # حذف نقش قبلی همین فرد
    for r in ("king", "queen", "great"):
        cur = pe.get(r)
        if cur and cur.get("n") == per["n"] and cur.get("pow") == per["pow"]:
            pe[r] = None
    if role == "queen" and per["g"] != "f":
        return "ملکه باید زن باشد."
    pe[role] = per
    title = {"king": "پادشاه 👑", "queen": "ملکه 👸", "great": "اعظم ⭐"}[role]
    b = int((GRADE_BONUS[per["grade"]] - (0.05 if role == "great" else 0)) * 100)
    return f"{per['n']} به عنوان {title} انتخاب شد — پاداش +{b}%"


def new_baby(p):
    pe = p.get("people") or {}
    if not pe.get("king") or not pe.get("queen"):
        return "برای بچه‌دار شدن باید هم پادشاه و هم ملکه داشته باشی."
    now = time.time()
    if now - p.get("last_baby", 0) < 3600:
        return "یک ساعت صبر کن تا بچه بعدی به دنیا بیاد."
    k, q = pe["king"], pe["queen"]
    grades = sorted([k["grade"], q["grade"]], key=lambda g: ["ساده", "کمیاب", "افسانهای"].index(g))
    g = _random.choice(grades)
    gender = _random.choice(["m", "f"])
    nm = _random.choice(MALE_NAMES if gender == "m" else FEMALE_NAMES)
    lo, hi = GRADE_RANGE[g]
    child = {"n": nm, "g": gender, "grade": g, "pow": _random.randint(lo, hi),
             "job": "شاهزاده" if gender == "m" else "شاهزاده خانم", "city": 0, "married": False}
    pe.setdefault("children", []).append(child)
    p["last_baby"] = now
    p["v"] = p.get("v", 20) + 1
    return f"👶 فرزند جدید متولد شد: {nm} — {g} — قدرت {child['pow']}"


def ally_marriage(p, a):
    """ازدواج فرزندان دو کشور هم‌پیمان."""
    pe, ape = p.get("people") or {}, a.get("people") or {}
    c1 = next((c for c in pe.get("children", []) if not c.get("married")), None)
    c2 = next((c for c in ape.get("children", []) if not c.get("married")), None)
    if not c1 or not c2:
        return None, "هر دو کشور باید فرزند مجرد داشته باشن."
    key = tuple(sorted([c1["grade"], c2["grade"]], key=lambda g: ["ساده", "کمیاب", "افسانهای"].index(g)))
    pct = MARRIAGE_PCT.get(key, 5)
    c1["married"] = True
    c2["married"] = True
    city_name = f"پادشاهی {c1['n']} و {c2['n']}"
    for pl, other in ((p, a), (a, p)):
        pl["ally_marriage"] = {"other": other.get("owner") or "—", "pct": pct, "city": city_name}
        pl.setdefault("royal_cities", [])
        if not any(x.get("city") == city_name for x in pl["royal_cities"]):
            pl["royal_cities"].append({"city": city_name, "pct": pct})
    return pct, city_name


# ================= نقشه =================
def map_data(p):
    """داده نقشه ساده: هر چیزی که ساخته/گرفته."""
    out = {"cities": [], "villages": [], "holds": [], "royal": list(p.get("royal_cities", []))}
    if not p.get("country"):
        return out
    for ci in p.get("built", []):
        out["cities"].append({"ci": ci, "name": cities(p)[ci][0], "area": CITY_AREA[ci]})
    for k, vs in (p.get("villages") or {}).items():
        for vi in vs:
            ci = int(k)
            if ci < len(cities(p)):
                out["villages"].append({"ci": ci, "vi": vi, "name": village_names(p, ci)[vi]})
    for h in p.get("holds", []):
        out["holds"].append({"name": parcel_name(h["country"], h["ci"], h.get("vi", -1)),
                             "from": h.get("from")})
    return out


# ================= همکاری =================
def do_coop_attack(a_uid, ally_uid, target_uid):
    """حمله مشترک دو هم‌پیمان: آسیب دوبرابر، غنیمت مساوی."""
    a = get_player(a_uid)
    b = get_player(ally_uid)
    t = get_player(target_uid)
    if not all(x.get("country") for x in (a, b, t)):
        return "هر سه طرف باید کشورشون رو انتخاب کرده باشن."
    if str(t.get("ally") or "") == str(ally_uid) or str(t.get("ally") or "") == str(a_uid):
        return "نمی‌تونی به هم‌پیمانت حمله کنی."
    accrue(a); accrue(b); accrue(t)
    ap = (army_power(a) + army_power(b)) * 2
    dp = army_power(t)
    an = a.get("owner") or "بدون نام"
    bn = b.get("owner") or "بدون نام"
    tn = t.get("owner") or "بدون نام"
    a["last_attack"] = time.time()
    b["last_attack"] = time.time()
    lines = [f"🤝 حمله مشترک {an} و {bn} به {tn}",
             f"قدرت مشترک (۲ برابر): {ap:,} | قدرت مدافع: {dp:,}", ""]
    if ap <= dp:
        for x, nm in ((a, an), (b, bn)):
            cut = int(x["coins"] * 0.05)
            x["coins"] -= cut
            t["coins"] += cut
            lines.append(f"💸 {nm} {fmt(cut)} سکه از دست داد")
        lines += ["", f"🛡 {tn} دفاع کرد و حمله شکست خورد."]
        save_data()
        return "\n".join(lines)
    # غنیمت
    loot = int(t["coins"] * 0.2)
    t["coins"] -= loot
    share = loot // 2
    a["coins"] += share
    b["coins"] += share
    lines.append(f"💰 غنیمت: {fmt(loot)} سکه — سهم هر کدام {fmt(share)}")
    parcels = seize(t, target_uid, a_uid)
    if parcels:
        for i, pr in enumerate(parcels):
            owner_p = a if i % 2 == 0 else b
            owner_p["holds"].append(pr)
        lines.append("🚩 اشغال شد: " + "، ".join(
            parcel_name(pr["country"], pr["ci"], pr.get("vi", -1)) for pr in parcels))
    _decimate(t, 4)
    lines.append("")
    lines.append(f"🏆 {an} و {bn} پیروز شدند!")
    save_data()
    return "\n".join(lines)


# ================= سیستم ارتش جدید =================
SOLDIER_TYPES = ["سرباز", "اسب‌سوار", "کمان‌دار", "نیزه‌دار"]
SOLDIER_ICON = ["🪖", "🐎", "🏹", "🔱"]
SOLDIER_POWER = [100, 250, 150, 200]
SOLDIER_BASE_COST = [20_000, 60_000, 30_000, 20_000]
GRADE_PRICE_MULT = [1.0, 1.25, 1.5]
GRADE_LABELS = [["ساده", "اعظم", "پادشاه"],
                ["ساده", "دلاور", "افسانه‌ای"],
                ["ساده", "زبده", "استاد"],
                ["ساده", "دلاور", "پادشاه"]]
SOLDIER_GMULT = [1.0, 1.6, 2.5]
HOUSE_COST = 25_000
MAX_UPGRADE = 5
UPGRADE_STEP = 0.25

ANCIENT_NAMES = {
    "ایران": (["آرش", "کاوه", "رستم", "داریوش", "کوروش", "فریدون"],
             ["آتوسا", "آرتمیس", "همای", "روشنک", "ناهید", "پری"]),
    "ترکیه": (["ارطغرل", "عثمان", "اورخان", "آلب‌ارسلان", "تورگوت", "چاکا"],
             ["خدیجه", "ماه‌پری", "گوکچه", "اسما", "الیف", "بانو"]),
    "عراق": (["حمورابی", "نبوکدنصر", "آشوربانیپال", "سناخریب", "حارث", "مثنی"],
            ["سمیرامیس", "زنوبیا", "شمی", "رابعه", "بثینه", "لبابه"]),
    "عربستان": (["عبدالعزیز", "سعود", "فیصل", "طلال", "بندر", "ناصر"],
              ["نوره", "هیفا", "لطیفه", "جواهر", "منیره", "عهود"]),
    "امارات": (["زاید", "مکتوم", "راشد", "خلیفه", "سلطان", "حمدان"],
              ["فاطمه", "موزا", "شمسه", "عالیه", "هند", "سلامه"]),
    "مصر": (["رمسيس", "تحتمس", "احمس", "اخناتون", "سلیم", "ناصر"],
            ["کلئوپاترا", "نفرتیتی", "حتشپسوت", "نیفرت", "شجرالدر", "ست‌الملی"]),
    "روسیه": (["ایوان", "ولادیمیر", "پتر", "الکساندر", "بوریس", "یاروسلاو"],
             ["اکاترینا", "اولگا", "آناستازیا", "ناتاشا", "الکساندرا", "ماریا"]),
    "چین": (["تسین‌شی‌هوانگ", "لیو بانگ", "سون‌تزو", "گوان یو", "ژائو یون", "کائو کائو"],
           ["وو زتیان", "سی شی", "میائو", "لان", "یان", "ژن"]),
    "آمریکا": (["جورج", "آبراهام", "تئودور", "بنجامین", "توماس", "اندرو"],
              ["مارتا", "آبیگیل", "هریت", "النور", "بتسی", "دولی"]),
    "انگلیس": (["آرتور", "ادوارد", "هنری", "ریچارد", "ویلیام", "چارلز"],
              ["الیزابت", "ویکتوریا", "آن", "گینور", "مارگارت", "جین"]),
    "فرانسه": (["شارلمانی", "لوئی", "فیلیپ", "هنری", "فرانسوا", "ناپلئون"],
              ["ژان دارک", "ماری", "آدلاید", "ایزابلا", "کاترین", "ژوزفین"]),
    "آلمان": (["فردریک", "اتو", "کنراد", "هاینریش", "لودویگ", "ویلهلم"],
             ["برونهیلد", "ماتیلدا", "آدلهاید", "گرترود", "السا", "لیزه"]),
    "ایتالیا": (["سزار", "آگوستوس", "لئوناردو", "دانته", "گالیله", "مارکو"],
               ["لوکرتسیا", "کاترینا", "بئاتریس", "ایزابلا", "رناتا", "فرانچسکا"]),
    "اسپانیا": (["آلفونسو", "کارلوس", "فیلیپه", "رودریگو", "فرناندو", "ژاور"],
               ["ایزابلا", "کاتالینا", "خیمنا", "الئونور", "ماریا", "دولورس"]),
    "ژاپن": (["اودا نوبوناگا", "توکوگاوا ایهیاسو", "میناموتو", "تامورا", "هیدیوشی", "سوگا"],
            ["توموئه", "هیمهکو", "میتسو", "آکیکو", "یوکی", "ساکورا"]),
    "کره جنوبی": (["تهجو", "وانگ‌گون", "یی سون شین", "سجونگ", "گیون", "هارو"],
                ["میونگسونگ", "سونهوا", "جین", "یونا", "هایئون", "سو"]),
    "هند": (["آشوکا", "چاندراگوپتا", "اکبر", "رانا", "شیواجی", "کریشنا"],
            ["لاکشمی‌بای", "رانی", "میرا", "پادمینی", "سیتا", "دروپادی"]),
    "پاکستان": (["بابر", "اکبر", "جهانگیر", "خان", "شیر", "بیدار"],
               ["راضیه", "فاطمه", "زبیده", "نور", "آمنه", "سلمی"]),
    "افغانستان": (["احمدشاه", "ظاهر", "نادر", "شیر", "زمان", "بارکزی"],
                 ["زرغونه", "ملالی", "نازو", "گل", "بی‌بی", "آمنه"]),
    "آذربایجان": (["بابک", "نظامی", "شاه اسماعیل", "تیمور", "رستم", "جاوید"],
                 ["مهرنوش", "لیلی", "شمس", "آیدان", "نرگس", "گوهر"]),
    "سوریه": (["صلاح‌الدین", "نورالدین", "زنکی", "معاویه", "خالد", "سیف"],
             ["زنوبیا", "شجرالدر", "ماریا", "رنا", "لیلی", "هبه"]),
    "قطر": (["جاسم", "محمد", "خلیفه", "حمد", "تمیم", "عبدالله"],
            ["موزا", "نوره", "شیخه", "عائشه", "لولوه", "مها"]),
    "برزیل": (["پدرو", "خوزه", "تیرادنتیس", "گتولیو", "لوئیز", "دوم"],
             ["ماریا", "لئوپولدینا", "ایزابل", "کارمن", "روزا", "کلارا"]),
    "آرژانتین": (["خوزه", "مانوئل", "برناردینو", "خوان", "دومینگو", "مارتین"],
                ["اوا", "ایزابل", "خوانا", "ماریا", "کارمن", "روزاریو"]),
    "استرالیا": (["آرتور", "ادوارد", "جان", "نیکلاس", "ویلیام", "لاچلان"],
                ["کاترین", "الیزابت", "میلدرد", "آدلاید", "ماتیلدا", "جسی"]),
    "کانادا": (["جان", "جورج", "آلبرت", "پیر", "لوئی", "ویلیام"],
              ["لورا", "مارگارت", "آدلاید", "مری", "ژان", "هلن"]),
    "اوکراین": (["ولودیمیر", "یاروسلاو", "ایوان", "بوگدان", "تاراس", "اولگ"],
               ["اولگا", "آنا", "یاروسلاونا", "لسیا", "کاترینا", "ماریا"]),
    "اندونزی": (["رادن", "سودارما", "گاجا مادا", "باسوکی", "آگونگ", "هارمن"],
               ["کارتینی", "دوی", "سیتا", "راتو", "کوتای", "ایندرا"]),
    "مالزی": (["سلطان", "تونکو", "راجا", "هانگ", "توه", "مگات"],
             ["مهر", "سیته", "نور", "زبیده", "فاطمه", "آیو"]),
    "مراکش": (["یوسف", "ادریس", "احمد", "محمد", "موسی", "علی"],
             ["فاطمه", "زینب", "مریم", "خدیجه", "عایشه", "سعادت"]),
    "یونان": (["لئونیداس", "آلکساندر", "پریکلس", "ادیسه", "هرکول", "آگاممنون"],
             ["هلن", "آتنا", "پنه‌لوپه", "مدیا", "الکترا", "کاساندرا"]),
}


def name_pools(country):
    return ANCIENT_NAMES.get(country) or ANCIENT_NAMES["ایران"]


def person_name(p, idx, gender=None):
    """نام کهن بر اساس کشور؛ idx شمارهٔ فرد در سرزمین."""
    m, f = name_pools(p.get("country") or "ایران")
    pool = m if gender == "m" else (f if gender == "f" else (m if idx % 2 == 0 else f))
    base = pool[(idx // 2) % len(pool)] if gender is None else pool[idx % len(pool)]
    n = (idx // (2 * len(pool))) + 1 if gender is None else (idx // len(pool)) + 1
    return base if n == 1 else f"{base} {n}"


LEGEND_WORD = {
    "ایران": "جاویدان", "ترکیه": "ینیچری", "عراق": "بابل", "عربستان": "حجاز",
    "امارات": "ساحل", "مصر": "فراعنه", "روسیه": "کیف", "چین": "هان",
    "آمریکا": "سیزده‌مستعمره", "انگلیس": "بریتانیا", "فرانسه": "گال",
    "آلمان": "ژرمانیا", "ایتالیا": "روم", "اسپانیا": "هیسپانیا", "ژاپن": "سامورایی",
    "کره جنوبی": "چوسون", "هند": "بهارات", "پاکستان": "سند", "افغانستان": "خراسان",
    "آذربایجان": "آتروپاتن", "سوریه": "شام", "قطر": "مِحال", "برزیل": "تیرا",
    "آرژانتین": "ریوپلاتا", "استرالیا": "قارهٔ جنوبی", "کانادا": "نوفرانسه",
    "اوکراین": "کی‌یف", "اندونزی": "مجاپاهیت", "مالزی": "ملاکا",
    "مراکش": "فاس", "یونان": "هلاس",
}

ANCIENT_COUNTRY = {
    "ایران": "پارس", "ترکیه": "عثمانی", "عراق": "بین‌النهرین", "عربستان": "نجد و حجاز",
    "امارات": "ساحل دزدان", "مصر": "مصر باستان", "روسیه": "روس کیف", "چین": "امپراتوری هان",
    "آمریکا": "سیزده مستعمره", "انگلیس": "بریتانیا", "فرانسه": "گال", "آلمان": "ژرمانیا",
    "ایتالیا": "روم باستان", "اسپانیا": "هیسپانیا", "ژاپن": "امپراتوری نیهون",
    "کره جنوبی": "پادشاهی چوسون", "هند": "بهارات", "پاکستان": "سند", "افغانستان": "خراسان",
    "آذربایجان": "آتروپاتن", "سوریه": "شام", "قطر": "مِحال", "برزیل": "پادشاهی برزیل",
    "آرژانتین": "ریو دلا پلاتا", "استرالیا": "قارهٔ جنوبی", "کانادا": "نوفرانسه",
    "اوکراین": "روس کوچک", "اندونزی": "مجاپاهیت", "مالزی": "ملاکا",
    "مراکش": "فاس", "یونان": "هلاس",
}


def oldc(country):
    return ANCIENT_COUNTRY.get(country, country)


def legend_units(p):
    w = LEGEND_WORD.get(p.get("country") or "", "")
    base = [f"سرباز {w}".strip(), f"سواره {w}".strip(), f"کماندار {w}".strip(), f"نیزه‌دار {w}".strip()]
    return base


def soldier_cost(t, g):
    return int(SOLDIER_BASE_COST[int(t)] * GRADE_PRICE_MULT[int(g)])


def soldier_power(e):
    t, g, l = int(e[0]), int(e[1]), int(e[2])
    return int(SOLDIER_POWER[t % 4] * SOLDIER_GMULT[min(g, 2)] * (1 + UPGRADE_STEP * l))


def soldier_label(e):
    t, g, l = int(e[0]), int(e[1]), int(e[2])
    return f"{SOLDIER_ICON[t % 4]} {SOLDIER_TYPES[t % 4]} {GRADE_LABELS[t % 4][min(g, 2)]} — لول {l}"


def civs(p):
    cv = p.get("civs")
    if not isinstance(cv, list):
        cv = [0] * int(p.get("civ", 0) or 0)
        p["civs"] = cv
    return cv


def total_people(p):
    return len(civs(p)) + len(p.get("army") or [])


def roll_grade(p):
    """درجهٔ سرباز بر اساس خوبی کشور."""
    q = int(p.get("satisfaction", 0) // 40) + len(p.get("built", [])) // 3 + min(3, p.get("houses", 0) // 50)
    r = _random.random()
    if r < 0.05 + q * 0.02:
        return 2
    if r < 0.30 + q * 0.04:
        return 1
    return 0


def build_house(p):
    why = house_block_reason(p)
    if why:
        return why
    if p["coins"] < HOUSE_COST:
        return f"پول کافی نداری! هر خانه {fmt(HOUSE_COST)}"
    p["coins"] -= HOUSE_COST
    p["spent"] += HOUSE_COST
    p["houses"] = p.get("houses", 0) + 1
    p["pop"] = p.get("pop", 0) + 4
    cv = civs(p)
    found = []
    for _ in range(4):
        g = roll_grade(p)
        cv.append(g)
        if g == 1:
            found.append("🔵 کمیاب")
        elif g == 2:
            found.append("🟣 افسانه‌ای")
    msg = (f"🏠 خانه ساخته شد! +۴ نفر به مردم اضافه شد\n"
           f"🏘 کل غیرنظامی‌ها: {len(cv)}\n"
           "حالا از بخش «⚔️ ارتش ← ⭐ افراد درجه‌دار» می‌تونی درجه‌دارها رو نظامی کنی.")
    if found:
        msg = ("🎉 تبریک! تو یه مردم درجه‌دار گرفتی: " + "، ".join(found) + "\n\n" + msg)
    return msg


HOUSES_PER_CITY = 25


def city_locked(p, i):
    """شهرها به ترتیب باز می‌شوند: هر شهر وقتی باز است که قبلی ساخته شده باشد."""
    if i in p.get("built", []):
        return False
    return i > 0 and (i - 1) not in p.get("built", [])


def house_limit(p):
    """سقف خانه: ۲۵ به ازای هر شهر ساخته‌شده؛ بعد از همهٔ شهرها بی‌نهایت (None)."""
    n = len(p.get("built", []))
    if n >= len(cities(p)):
        return None
    return n * HOUSES_PER_CITY


def house_block_reason(p):
    if not p.get("built"):
        return "⚠️ اول باید شهر بخری! بعد روستاهاش رو کامل کنی، اون وقت می‌تونی خانه بخری."
    if len(p["villages"].get("0", [])) < 3:
        return (f"⚠️ اول باید روستاهای شهر اول رو کامل بخری! ({len(p['villages'].get('0', []))} از ۳)")
    lim = house_limit(p)
    if lim is not None and p.get("houses", 0) >= lim:
        return (f"⚠️ ظرفیت خانه‌ها پر شد ({p.get('houses', 0)} از {lim}) — اول شهر بعدی رو بساز!")
    return ""


def build_houses(p, n=1):
    """خرید n خانه پشت سر هم؛ برمی‌گرداند متن خلاصه."""
    n = int(n)
    done, spent = 0, 0
    rare_n, leg_n = 0, 0
    first_err = ""
    for _ in range(n):
        why = house_block_reason(p)
        if why:
            first_err = why
            break
        if p["coins"] < HOUSE_COST:
            first_err = f"💰 پول کافی نداری (هر خانه {fmt(HOUSE_COST)})"
            break
        before = p["coins"]
        msg = build_house(p)
        done += 1
        spent += before - p["coins"]
        for line in msg.split("\n"):
            if line.startswith("🎉"):
                rare_n += line.count("🔵")
                leg_n += line.count("🟣")
    out = []
    if done:
        out.append(f"🏠 {done} خانه ساخته شد  |  💸 {fmt(spent)}")
        out.append(f"🏘 مردم غیرنظامی: {count_civs(p)}  |  🪖 سرباز: {len(p.get('army') or [])}")
    if rare_n or leg_n:
        out.append(f"🎉 درجه‌دارها: 🔵 کمیاب {rare_n}  |  🟣 افسانه‌ای {leg_n}")
    if first_err:
        out.append(first_err)
    return "\n".join(out) if out else first_err


def count_civs(p, grade=None):
    cv = civs(p)
    if grade is None:
        return len(cv)
    return sum(1 for x in cv if int(x) == int(grade))


def recruit_soldier(p, t, grade=0, n=3):
    """خرید n سرباز از یک درجه."""
    t, grade = int(t), int(grade)
    if total_people(p) == 0:
        return "🏠 یادت رفته! اول باید خانه بخری و مردم خودت رو زیاد کنی تا بتونی سرباز بگیری."
    have = count_civs(p, grade)
    if have < n:
        return f"از مردم درجهٔ «{GRADE_LABELS[t % 4][grade]}» فقط {have} نفر داری — به {n} نفر نیازه."
    cost = soldier_cost(t, grade) * n
    if p["coins"] < cost:
        return f"پول کافی نداری ({fmt(cost)})"
    p["coins"] -= cost
    p["spent"] += cost
    cv = civs(p)
    removed = 0
    keep = []
    for x in cv:
        if int(x) == grade and removed < n:
            removed += 1
        else:
            keep.append(x)
    p["civs"] = keep
    for _ in range(n):
        p.setdefault("army", []).append([t, grade, 0])
    return (f"✅ {n} نفر {SOLDIER_TYPES[t % 4]} {GRADE_LABELS[t % 4][grade]} به ارتش پیوست "
            f"({fmt(cost)} — هر نفر {fmt(cost // n)})")


def assign_civilian(p, grade, t):
    """یک فرد درجه‌دار را به سرباز/کماندار/اسب‌سوار تبدیل می‌کند."""
    grade, t = int(grade), int(t)
    cv = civs(p)
    idx = next((i for i, x in enumerate(cv) if int(x) == grade), None)
    if idx is None:
        return "این فرد رو پیدا نکردم."
    cv.pop(idx)
    p.setdefault("army", []).append([t, grade, 0])
    return f"✅ {SOLDIER_TYPES[t % 4]} {GRADE_LABELS[t % 4][grade]} ساخته شد (+{soldier_power([t, grade, 0])} قدرت)"


def upgrade_cost(e):
    t, g, l = int(e[0]), int(e[1]), int(e[2])
    return int(soldier_cost(t, g) * (0.6 + 0.4 * l))


def upgrade_soldier(p, idx):
    army = p.get("army") or []
    if idx < 0 or idx >= len(army):
        return "پیدا نشد."
    e = army[idx]
    if int(e[2]) >= MAX_UPGRADE:
        return "این سرباز به بالاترین سطح (۵) رسیده."
    c = upgrade_cost(e)
    if p["coins"] < c:
        return f"پول کافی نداری ({fmt(c)})"
    p["coins"] -= c
    p["spent"] += c
    e[2] = int(e[2]) + 1
    return f"⬆️ {soldier_label(e)} ارتقا یافت — قدرت {soldier_power(e)}"


def dismiss_soldier(p, idx):
    army = p.get("army") or []
    if idx < 0 or idx >= len(army):
        return "پیدا نشد."
    e = army.pop(idx)
    civs(p).append(int(e[1]))
    return f"❌ {soldier_label(e)} از ارتش بیرون رفت و به مردم عادی پیوست."


def house_text(p):
    lim = house_limit(p)
    return "\n".join([
        "🏠 خانه‌ها", "────────────", "",
        f"🏠 ساخته‌شده: {p.get('houses', 0)}  •  " + ("♾ بی‌نهایت" if lim is None else f"سقف {lim}"),
        f"👥 کل مردم: {total_people(p)}",
        f"🏘 غیرنظامی: {count_civs(p)}",
        f"🔵 کمیاب: {count_civs(p, 1)}",
        f"🟣 افسانه‌ای: {count_civs(p, 2)}",
        f"🪖 سرباز: {len(p.get('army') or [])}",
        "",
        f"💵 قیمت هر خانه: {fmt(HOUSE_COST)}",
        f"💰 موجودی: {fmt(p['coins'])} سکه",
    ])


def elite_text(p):
    return "\n".join([
        "⭐ افراد درجه‌دار", "────────────", "",
        f"🔵 کمیاب: {count_civs(p, 1)} نفر",
        f"🟣 افسانه‌ای: {count_civs(p, 2)} نفر",
        "",
        "👇 یک درجه رو انتخاب کن تا به نظامی تبدیلش کنی",
    ])


def roster_page(p, page, size=20):
    """مردم ارتش: سربازها + غیرنظامی‌های قابل تبدیل (کمیاب/افسانه‌ای)."""
    army = p.get("army") or []
    cv = civs(p)
    items = []
    for ai, e in enumerate(army):
        items.append(("s", ai, person_name(p, ai), soldier_label(e)))
    base = len(army)
    for ci, gr in enumerate(cv):
        if int(gr) > 0:
            tag = "🔵 کمیاب — قابل تبدیل" if int(gr) == 1 else "🟣 افسانه‌ای — قابل تبدیل"
            items.append(("c", ci, person_name(p, base + ci), tag))
    total = len(items)
    pages = max(1, (total + size - 1) // size)
    page = max(0, min(page, pages - 1))
    start = page * size
    return items[start:start + size], page, pages, total


def people_simple_page(p, page, size=20):
    """مردم عادی: غیرنظامی‌های ساده."""
    cv = civs(p)
    base = len(p.get("army") or [])
    idxs = [ci for ci, gr in enumerate(cv) if int(gr) == 0]
    total = len(idxs)
    pages = max(1, (total + size - 1) // size)
    page = max(0, min(page, pages - 1))
    start = page * size
    out = [(ci, person_name(p, base + ci), "🏠 مردم ساده") for ci in idxs[start:start + size]]
    return out, page, pages, total


def people_simple_text(p):
    return "\n".join([
        "👥 مردم سرزمین", "────────────", "",
        f"🏠 مردم ساده: {count_civs(p, 0)} نفر",
        f"👥 کل مردم: {total_people(p)}",
    ])


def roster_text(p):
    return "\n".join([
        "🪖 مردم ارتش", "────────────", "",
        f"🪖 سرباز: {len(p.get('army') or [])}",
        f"🔵 کمیاب: {count_civs(p, 1)}  •  🟣 افسانه‌ای: {count_civs(p, 2)}",
        f"⚔️ قدرت ارتش: {army_power(p):,}",
    ])


def world_players(limit=30):
    """بازیکن‌های فعال برای نقشهٔ کل."""
    out = []
    rows = _ranked("power", limit)
    for uid, pl in rows:
        if not pl.get("country"):
            continue
        out.append({"uid": str(uid), "owner": pl.get("owner") or "بدون نام",
                    "country": pl["country"], "countryLabel": oldc(pl["country"]),
                    "flag": WORLD.get(pl["country"], {}).get("f", ""),
                    "income": city_income(pl), "incomeF": fmt(city_income(pl)),
                    "power": army_power(pl), "area": country_area(pl),
                    "cities": len(pl.get("built", []))})
    return out
