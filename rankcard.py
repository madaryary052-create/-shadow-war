# -*- coding: utf-8 -*-
# 🏆 کارت تصویری رده‌بندی برترین‌های بازی

import io
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FDIR = os.path.join(HERE, "fonts") if os.path.isdir(os.path.join(HERE, "fonts")) else HERE

W, H = 900, 1280
BG1 = (11, 18, 38)
BG2 = (32, 18, 60)
GOLD = (247, 197, 64)
SILVER = (200, 210, 225)
BRONZE = (205, 130, 70)
CARD = (245, 247, 255)
DARK = (12, 16, 30)


def _f(name, size):
    return ImageFont.truetype(os.path.join(FDIR, name), size)


def _is_ar(ch):
    o = ord(ch)
    return (0x0600 <= o <= 0x06FF) or (0xFB50 <= o <= 0xFEFF) or o in (0x200C,)


def _runs(s):
    out = []
    for ch in s:
        k = _is_ar(ch)
        if out and out[-1][0] == k:
            out[-1][1] += ch
        else:
            out.append([k, ch])
    return out


def mixed_text(d, xy, s, far, fill, size=30, bold=False, anchor="r"):
    """متن فارسی/لاتین را با فونت مناسب هر بخش می‌کشد. xy نقطهٔ شروع؛ اگر anchor='r' از راست."""
    fa = _f("DroidKufi-Bold.ttf" if bold else "DroidKufi-Regular.ttf", size)
    la = _f("DroidSans-Bold.ttf" if bold else "DroidSans.ttf", int(size * 0.95))
    parts = _runs(s)
    total = 0
    widths = []
    for is_ar, txt in parts:
        f = fa if is_ar else la
        w = d.textlength(txt, font=f)
        widths.append(w)
        total += w
    x = xy[0] - total if anchor == "r" else xy[0]
    for (is_ar, txt), w in zip(parts, widths):
        f = fa if is_ar else la
        if is_ar:
            d.text((x + w, xy[1]), txt, font=f, fill=fill, direction="rtl", anchor="ra")
        else:
            d.text((x, xy[1]), txt, font=f, fill=fill, anchor="la")
        x += w
    return total


def _circle_avatar(img, av, size, border=None):
    """برمی‌گرداند: تصویر دایره‌ای با اندازهٔ size×size"""
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    if av:
        try:
            im = Image.open(io.BytesIO(av)).convert("RGB")
            w, h = im.size
            s = min(w, h)
            im = im.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2))
            im = im.resize((size, size), Image.LANCZOS)
            out.paste(im, (0, 0), mask)
            if border:
                ImageDraw.Draw(out).ellipse([1, 1, size - 2, size - 2], outline=border, width=4)
            return out
        except Exception:
            pass
    # جایگزین: دایرهٔ رنگی
    col = (70, 90, 150)
    ImageDraw.Draw(out).ellipse([0, 0, size - 1, size - 1], fill=col)
    if border:
        ImageDraw.Draw(out).ellipse([1, 1, size - 2, size - 2], outline=border, width=4)
    return out


def _gradient():
    img = Image.new("RGB", (W, H), BG1)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(BG1[i] * (1 - t) + BG2[i] * t) for i in range(3)))
    return img


def render_card(rows, my_line, title="برترین‌های سرزمین"):
    """rows: [{'i':1,'name':..,'sub':..,'value':..,'avatar':bytes|None}, ...]"""
    img = _gradient()
    d = ImageDraw.Draw(img)

    # عنوان
    mixed_text(d, (W - 40, 40), title, None, (255, 255, 255), size=52, bold=True)
    d.rectangle([40, 118, W - 40, 122], fill=(90, 110, 190))

    y = 150
    top3 = [r for r in rows if r["i"] <= 3]
    rest = [r for r in rows if r["i"] > 3]

    # سه نفر اول (از راست: 1، 2، 3)
    if top3:
        cols = [top3[0], top3[1] if len(top3) > 1 else None, top3[2] if len(top3) > 2 else None]
        box_w, box_h = 258, 300
        gap = 16
        x_start = W - 40 - box_w
        med = {1: GOLD, 2: SILVER, 3: BRONZE}
        for idx, r in enumerate(cols):
            x0 = x_start - idx * (box_w + gap)
            if not r:
                continue
            col = med.get(r["i"], GOLD)
            d.rounded_rectangle([x0, y, x0 + box_w, y + box_h], radius=26, fill=(30, 36, 70), outline=col, width=4)
            av = _circle_avatar(img, r.get("avatar"), 124, border=col)
            img.paste(av, (int(x0 + box_w / 2 - 62), y + 16), av)
            # مدال
            d.ellipse([x0 + box_w / 2 + 22, y + 110, x0 + box_w / 2 + 70, y + 158], fill=col)
            mixed_text(d, (x0 + box_w / 2 + 46, y + 120), str(r["i"]), None, DARK, size=30, bold=True, anchor="c")
            mixed_text(d, (x0 + box_w - 18, y + 156), r["name"][:16], None, (255, 255, 255), size=30, bold=True)
            mixed_text(d, (x0 + box_w - 18, y + 204), r["value"], None, col, size=30, bold=True)
            mixed_text(d, (x0 + box_w - 18, y + 250), r["sub"][:22], None, (190, 200, 230), size=22)
        y += box_h + 26

    # ردیف‌های 4 تا 10
    row_h = 88
    for r in rest:
        d.rounded_rectangle([40, y, W - 40, y + row_h - 10], radius=20, fill=CARD)
        # شماره
        d.ellipse([W - 40 - 26 - 52, y + 12, W - 40 - 26, y + 12 + 52], fill=(60, 80, 160))
        mixed_text(d, (W - 40 - 52, y + 22), str(r["i"]), None, (255, 255, 255), size=28, bold=True)
        # آواتار
        av = _circle_avatar(img, r.get("avatar"), 58)
        img.paste(av, (40 + 16, y + 10), av)
        # نام و زیرنویس
        mixed_text(d, (W - 40 - 100, y + 8), r["name"][:18], None, (20, 25, 50), size=30, bold=True)
        mixed_text(d, (W - 40 - 100, y + 44), r["sub"][:26], None, (90, 95, 120), size=21)
        # مقدار
        mixed_text(d, (40 + 88, y + 24), r["value"], None, (170, 40, 40), size=28, bold=True, anchor="l")
        y += row_h

    # نوار پایین: رتبهٔ خود کاربر
    bar_y = H - 110
    d.rounded_rectangle([40, bar_y, W - 40, bar_y + 70], radius=22, fill=GOLD)
    mixed_text(d, (W - 64, bar_y + 14), my_line[:46], None, DARK, size=30, bold=True)
    mixed_text(d, (64, bar_y + 18), "رتبهٔ تو", None, (60, 40, 0), size=26, anchor="l")

    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    out.seek(0)
    return out
