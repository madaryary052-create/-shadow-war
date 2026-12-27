# -*- coding: utf-8 -*-
# 📥 دانلودر ویدیو — لینک بفرست، ربات با yt-dlp دانلودش می‌کند و هزینه را از سکه کم می‌کند

import asyncio
import math
import os
import re
import time
import uuid

from telegram import Update
from telegram.ext import ContextTypes

from gamecore import get_player, peek_player, save_data, fmt, is_banned, ban_text

try:
    import yt_dlp
except Exception:  # pragma: no cover
    yt_dlp = None

DL_PRICE_PER_MB = 3_000
DL_FREE_PER_DAY = 5
DL_EXTRA_COST = 500_000
DL_MAX_MB = 45
DL_MAX_MINUTES = 20
DL_TMP = "/tmp/sewdl"

URL_RE = re.compile(r"https?://[^\s]+")


def _today():
    # تاریخ به وقت تهران
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3.5 * 3600))


def _download(url):
    os.makedirs(DL_TMP, exist_ok=True)
    name = uuid.uuid4().hex
    out = os.path.join(DL_TMP, name + ".%(ext)s")
    opts = {
        "outtmpl": out,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": DL_MAX_MB * 1024 * 1024,
        "format": (
            "best[filesize<" + str(DL_MAX_MB) + "M]/best"
        ),
        "merge_output_format": "mp4",
        "socket_timeout": 20,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if not info:
            raise RuntimeError("اطلاعات ویدیو پیدا نشد")
        dur = info.get("duration") or 0
        if dur and dur > DL_MAX_MINUTES * 60:
            raise RuntimeError("ویدیو بیشتر از ۲۰ دقیقه است")
        title = (info.get("title") or "video")[:120]
        ydl.download([url])
    files = [f for f in os.listdir(DL_TMP) if f.startswith(name + ".")]
    if not files:
        raise RuntimeError("حجم فایل بیشتر از سقف ۴۵ مگ بود یا دانلود نشد")
    path = os.path.join(DL_TMP, files[0])
    return path, title, dur


async def dl_info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📥 دانلودر ویدیو\n\n"
        "لینک پست رو برام بفرست تا دانلودش کنم.\n"
        "تیبک‌تاک، اینستاگرام، یوتیوب/شورتز، ایکس، پینترست و لینک مستقیم\n\n"
        f"قیمت: هر مگابایت {fmt(DL_PRICE_PER_MB)} سکه\n"
        f"سقف فایل: {DL_MAX_MB} مگابایت\n"
        f"سقف زمان ویدیو: {DL_MAX_MINUTES} دقیقه\n"
        f"روزی {DL_FREE_PER_DAY} دانلود، هر دانلود بیشتر {fmt(DL_EXTRA_COST)} سکه"
    )


async def dl_link_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.text:
        return
    m = URL_RE.search(msg.text)
    if not m:
        return
    url = m.group(0).rstrip(").,]+")
    uid = update.effective_user.id

    if yt_dlp is None:
        await msg.reply_text("❌ دانلودر روی سرور نصب نیست. (yt-dlp به requirements اضافه نشده)")
        return

    p = peek_player(uid)
    if p is None:
        await msg.reply_text("اول بازی رو با /start شروع کن، بعد لینک بفرست.")
        return
    try:
        if is_banned(p):
            await msg.reply_text(ban_text(p))
            return
    except Exception:
        pass

    p = get_player(uid)
    today = _today()
    if p.get("dl_day") != today:
        p["dl_day"] = today
        p["dl_count"] = 0
    count = int(p.get("dl_count", 0))
    extra = count >= DL_FREE_PER_DAY
    if extra and p.get("coins", 0) < DL_EXTRA_COST:
        await msg.reply_text(
            f"❌ سقف {DL_FREE_PER_DAY} دانلود امروزت تموم شده و سکهٔ کافی برای دانلود اضافه "
            f"({fmt(DL_EXTRA_COST)}) نداری."
        )
        return

    wait = await msg.reply_text("⏳ در حال دانلود...")

    try:
        path, title, dur = await asyncio.to_thread(_download, url)
    except Exception as e:
        err = str(e)[:160]
        try:
            await wait.edit_text("❌ دانلود نشد\n" + err)
        except Exception:
            await msg.reply_text("❌ دانلود نشد\n" + err)
        return

    try:
        size = os.path.getsize(path)
        mb = max(1, math.ceil(size / (1024 * 1024)))
        cost = mb * DL_PRICE_PER_MB + (DL_EXTRA_COST if extra else 0)
        if p.get("coins", 0) < cost:
            os.remove(path)
            await wait.edit_text(
                f"❌ سکه کافی نیست\n"
                f"حجم: {mb} مگابایت — هزینه: {fmt(cost)} سکه\n"
                f"سکهٔ تو: {fmt(p.get('coins', 0))}"
            )
            return
        p["coins"] -= cost
        p["dl_count"] = count + 1
        save_data()

        await wait.edit_text(
            f"✅ دانلود شد\nحجم: {mb} مگابایت — هزینه: {fmt(cost)} سکه"
            + (" (دانلود اضافه)" if extra else "")
        )

        ext = os.path.splitext(path)[1].lower()
        with open(path, "rb") as f:
            if ext in (".mp4", ".mov", ".mkv", ".webm"):
                await msg.reply_video(f, caption=title, supports_streaming=True)
            elif ext in (".jpg", ".jpeg", ".png", ".webp"):
                await msg.reply_photo(f, caption=title)
            else:
                await msg.reply_document(f, caption=title)
    except Exception as e:
        try:
            await msg.reply_text("❌ ارسال فایل نشد: " + str(e)[:120])
        except Exception:
            pass
    finally:
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass
