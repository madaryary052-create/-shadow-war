# -*- coding: utf-8 -*-
# وب‌سرور مینی‌اپ بازی — روی همان گوشی اجرا می‌شود
# اجرا:  python server.py

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import gamecore as G
from world import WORLD, ORDER

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "8080"))
HERE = os.path.dirname(os.path.abspath(__file__))


def state(uid):
    G.reload()
    p = G.get_player(uid)
    G.accrue(p)
    if not p["country"]:
        return {"needCountry": True,
                "countries": [{"name": n, "flag": WORLD[n]["f"]} for n in ORDER]}
    out = {
        "needCountry": False,
        "country": p["country"], "flag": G.flag(p),
        "owner": p.get("owner") or "بدون نام",
        "name": p["name"],
        "coins": p["coins"], "coinsF": G.fmt(p["coins"]),
        "incomeF": G.fmt(G.city_income(p)),
        "area": G.country_area(p),
        "pop": p["pop"], "rank": G.rank_of(p["pop"]),
        "sat": p["satisfaction"], "wel": p["welfare"], "hea": p["health"],
        "tax": p["tax"],
        "power": G.army_power(p),
        "cities": [{"i": i, "name": n, "costF": G.fmt(c), "incF": G.fmt(inc),
                    "built": i in p["built"]}
                   for i, (n, c, inc) in enumerate(G.cities(p))],
        "villages": [{"ci": ci, "name": G.cities(p)[ci][0],
                      "bought": len(p["villages"].get(str(ci), [])),
                      "items": [{"vi": vi,
                                 "name": G.village_info(p, ci, vi)[0],
                                 "priceF": G.fmt(G.village_info(p, ci, vi)[1]),
                                 "incF": G.fmt(G.village_info(p, ci, vi)[2]),
                                 "bought": vi in p["villages"].get(str(ci), [])}
                                for vi in range(3)]}
                     for ci in p["built"]],
        "sources": [{"ci": ci, "name": G.cities(p)[ci][0],
                     "items": [{"si": si, "name": G.source_names(p)[si],
                                "lvl": G.source_level(p, ci, si),
                                "costF": "MAX" if G.source_level(p, ci, si) >= G.SOURCE_MAX_LEVEL
                                         else G.fmt(G.source_cost(G.source_level(p, ci, si)))}
                               for si in range(2)]}
                    for ci in p["built"]],
        "army": {"barracks": p["barracks"], "airport": p["airport"],
                 "units": [{"i": i, "name": n, "n": p["units"].get(str(i), 0)}
                           for i, n in enumerate(G.unit_names(p))],
                 "planes": [{"i": i, "name": n, "n": p["planes"].get(str(i), 0)}
                            for i, n in enumerate(G.plane_names(p))],
                 "unitCostF": G.fmt(G.UNIT_COST), "planeCostF": G.fmt(G.PLANE_COST),
                 "barracksCostF": G.fmt(G.BARRACKS_COST),
                 "airportCostF": G.fmt(G.AIRPORT_COST)},
        "map": G.map_data(p),
        "ally": (lambda al: {
            "owner": al.get("owner") or "بدون نام",
            "country": al.get("country") or "",
            "flag": WORLD.get(al.get("country") or "", {}).get("f", ""),
            "incomeF": G.fmt(G.city_income(al)),
            "power": G.army_power(al),
            "area": G.country_area(al),
            "coinsF": G.fmt(al.get("coins", 0)),
            "map": G.map_data(al),
        } if al and al.get("country") else None)(G.peek_player(p.get("ally")) if p.get("ally") else None),
        "people": {
            "king": (p.get("people") or {}).get("king"),
            "queen": (p.get("people") or {}).get("queen"),
            "great": (p.get("people") or {}).get("great"),
            "pct": int(G.royal_pct(p) * 100),
            "children": (p.get("people") or {}).get("children", []),
        },
        "royalCities": p.get("royal_cities", []),
        "marriage": p.get("ally_marriage"),
        "top": G.leaderboard_text().split("\n"),
        "armyTop": G.army_top_text().split("\n"),
        "war": G.war_text(p).split("\n"),
    }
    G.save_data()
    return out


def act(uid, data):
    G.reload()
    p = G.get_player(uid)
    G.accrue(p)
    a = data.get("action")

    def need_country():
        return {"msg": "اول کشورت رو انتخاب کن", "state": state(uid)}

    if a == "pick":
        nm = data.get("name")
        if nm in WORLD:
            p["country"] = nm
            p["name"] = nm
            G.save_data()
            return {"msg": f"کشور {nm} انتخاب شد", "state": state(uid)}
        return {"msg": "کشور نامعتبر", "state": state(uid)}

    if not p["country"]:
        return need_country()

    msg = ""

    if a == "build":
        i = int(data["i"])
        name, cost, inc = G.cities(p)[i]
        if i in p["built"]:
            msg = "این شهر رو قبلاً ساختی"
        elif p["coins"] < cost:
            msg = f"پول کافی نداری ({G.fmt(cost)})"
        else:
            p["coins"] -= cost
            p["spent"] += cost
            p["built"].append(i)
            p["built"] = sorted(set(p["built"]))
            p["pop"] += 100 * (2 ** i)
            p["satisfaction"] = min(100, p["satisfaction"] + 10)
            p["welfare"] = min(100, p["welfare"] + 10)
            p["health"] = min(100, p["health"] + 10)
            msg = f"✅ {name} ساخته شد"

    elif a == "buyvil":
        ci, vi = int(data["ci"]), int(data["vi"])
        vn, price, inc = G.village_info(p, ci, vi)
        bought = p["villages"].get(str(ci), [])
        if vi in bought:
            msg = "قبلاً خریدی"
        elif p["coins"] < price:
            msg = f"پول کافی نداری ({G.fmt(price)})"
        else:
            p["coins"] -= price
            p["spent"] += price
            bought.append(vi)
            p["villages"][str(ci)] = bought
            p["pop"] += 25 * (vi + 1)
            msg = f"✅ {vn} خریداری شد (+{G.fmt(inc)} در ساعت)"

    elif a == "up":
        ci, si = int(data["ci"]), int(data["si"])
        lvl = G.source_level(p, ci, si)
        cost = G.source_cost(lvl)
        if cost is None:
            msg = "فول است"
        elif p["coins"] < cost:
            msg = "پول کافی نداری"
        else:
            p["coins"] -= cost
            p["spent"] += cost
            p["sources"][f"{ci}:{si}"] = lvl + 1
            msg = f"✅ ارتقا به لول {lvl + 1}"

    elif a == "upall":
        ci = int(data["ci"])
        spent = 0
        for si in range(2):
            while True:
                lvl = G.source_level(p, ci, si)
                if lvl >= G.SOURCE_MAX_LEVEL:
                    break
                c = G.source_cost(lvl)
                if p["coins"] < c:
                    break
                p["coins"] -= c
                p["spent"] += c
                p["sources"][f"{ci}:{si}"] = lvl + 1
                spent += c
        msg = f"✅ {G.fmt(spent)} خرج شد" if spent else "پول کافی نداری"

    elif a == "buyall":
        got, spent = G.buy_all(p)
        msg = f"🛒 {G.fmt(spent)} خرج شد" if spent else "چیزی نشد خرید"

    elif a == "barracks":
        if p["barracks"]:
            msg = "پادگان ساخته شد"
        elif p["coins"] < G.BARRACKS_COST:
            msg = "پول کافی نداری"
        else:
            p["coins"] -= G.BARRACKS_COST
            p["spent"] += G.BARRACKS_COST
            p["barracks"] = True
            msg = "✅ پادگان ساخته شد"

    elif a == "airport":
        if p["airport"]:
            msg = "فرودگاه ساخته شد"
        elif p["coins"] < G.AIRPORT_COST:
            msg = "پول کافی نداری"
        else:
            p["coins"] -= G.AIRPORT_COST
            p["spent"] += G.AIRPORT_COST
            p["airport"] = True
            msg = "✅ فرودگاه ساخته شد"

    elif a == "buyunit":
        i = str(data["i"])
        if not p["barracks"]:
            msg = "اول پادگان بساز"
        elif p["coins"] < G.UNIT_COST:
            msg = "پول کافی نداری"
        else:
            p["coins"] -= G.UNIT_COST
            p["spent"] += G.UNIT_COST
            p["units"][i] = p["units"].get(i, 0) + 1
            msg = f"✅ {G.unit_names(p)[int(i)]} خریدی"

    elif a == "buyplane":
        i = str(data["i"])
        if not p["airport"]:
            msg = "اول فرودگاه بساز"
        elif p["coins"] < G.PLANE_COST:
            msg = "پول کافی نداری"
        else:
            p["coins"] -= G.PLANE_COST
            p["spent"] += G.PLANE_COST
            p["planes"][i] = p["planes"].get(i, 0) + 1
            msg = f"✅ {G.plane_names(p)[int(i)]} خریدی"

    elif a == "settax":
        t = int(data["t"])
        p["tax"] = t
        p["satisfaction"] = max(0, 100 - max(0, t - 10) * 2)
        msg = f"مالیات شد {t}%"

    elif a == "name":
        nm = (data.get("value") or "").strip()[:20]
        if nm:
            p["owner"] = nm
            msg = f"اسمت شد {nm}"

    elif a == "ally_break":
        aid = p.get("ally")
        p["ally"] = None
        p["ally_marriage"] = None
        if aid:
            al = G.peek_player(aid)
            if al:
                al["ally"] = None
                al["ally_marriage"] = None
        msg = "اتحاد لغو شد"

    elif a == "ally_marry":
        aid = p.get("ally")
        al = G.peek_player(aid) if aid else None
        if not al:
            msg = "هم‌پیمان نداری"
        else:
            pct, name = G.ally_marriage(p, al)
            msg = name if pct is None else f"🎉 مبارک باشه! {name} ساخته شد (+{pct}%)"

    elif a == "attack":
        target = data.get("target")
        msg = G.do_attack(uid, int(target)) if target else "هدف نامعتبر"
        return {"msg": msg, "state": state(uid)}

    G.save_data()
    return {"msg": msg, "state": state(uid)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            path = os.path.join(HERE, "index.html")
            if os.path.exists(path):
                self._send(200, open(path, "rb").read(), "text/html; charset=utf-8")
            else:
                self._send(404, "no page")
            return
        if u.path == "/api/state":
            q = parse_qs(u.query)
            uid = (q.get("uid") or ["0"])[0]
            try:
                self._send(200, json.dumps(state(uid), ensure_ascii=False))
            except Exception as e:
                self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return
        self._send(404, "not found")

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/api/action":
            self._send(404, "not found")
            return
        ln = int(self.headers.get("Content-Length", "0"))
        try:
            body = json.loads(self.rfile.read(ln) or b"{}")
            uid = body.get("uid", "0")
            res = act(uid, body)
            self._send(200, json.dumps(res, ensure_ascii=False))
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))


if __name__ == "__main__":
    print(f"سرور مینی‌اپ روی پورت {PORT} اجرا شد")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
