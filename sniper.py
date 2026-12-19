#!/usr/bin/env python3
"""Resale-Snipe-Bot fuer Schweizer Second-Hand-Plattformen -> Telegram.

  python sniper.py --dry-run     Nur anzeigen, was gefunden wuerde (kein Telegram noetig)
  python sniper.py --chat-id     Chat-ID herausfinden (schreib deinem Bot vorher /start)
  python sniper.py --once        Ein Durchlauf, dann Ende (fuer Cron / GitHub Actions)
  python sniper.py               Dauerbetrieb (alle check_every_seconds)
"""
import argparse
import hashlib
import html
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import scoring
import sources

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
PLATFORM_NAMES = {"tutti": "tutti.ch", "anibis": "anibis.ch", "ricardo": "ricardo.ch"}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def load_env():
    path = os.path.join(HERE, ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load_state():
    try:
        return json.load(open(STATE_FILE, encoding="utf-8"))
    except Exception:
        return {"seen": [], "deals": {}, "offset": 0, "bootstrapped": False}


def save_state(st):
    st["seen"] = st["seen"][-5000:]
    deals = st["deals"]
    if len(deals) > 300:  # alte Deals vergessen
        for k in list(deals)[: len(deals) - 300]:
            del deals[k]
    json.dump(st, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- Telegram
class Telegram:
    def __init__(self, token, chat_id):
        self.base = f"https://api.telegram.org/bot{token}/"
        self.chat_id = chat_id

    def call(self, method, **params):
        data = urllib.parse.urlencode(
            {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items()}).encode()
        try:
            with urllib.request.urlopen(self.base + method, data=data, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            return {"ok": False, "error": e.read().decode("utf-8", "replace")[:300]}

    def send_deal(self, listing, deal, key):
        w = "\n".join("⚠️ " + html.escape(x) for x in deal["warnings"])
        caption = (
            f"🔥 <b>{html.escape(listing['title'])}</b>\n"
            f"🏷 {html.escape(deal['brand'])} · {html.escape(deal['item'])}"
            f" · Gr. {html.escape(listing['size'] or '?')}\n"
            f"📍 {PLATFORM_NAMES[listing['platform']]} {html.escape(listing['location'])}\n\n"
            f"💰 Kaufpreis: <b>CHF {listing['price']:.0f}</b>\n"
            f"📈 Realistischer Verkauf ca. CHF {deal['resale']} → Gewinn ca. <b>CHF {deal['profit']}</b> ({deal['margin']} %)\n"
            f"🔎 Vergleich: {deal['market_n']} aktuelle Angebote, Median CHF {deal['market_median']}\n"
            f"🛒 Empfohlener Verkaufspreis: <b>CHF {deal['list_price']}</b> "
            f"(Schnellverkauf CHF {deal['quick_price']})\n"
            + (f"\n{w}\n" if w else "")
            + "\n<i>Vergleichswerte sind Angebotspreise, keine bestätigten Verkäufe. Echtheit &amp; Zustand vor dem Kauf selbst prüfen.</i>"
        )
        kb = {"inline_keyboard": [
            [{"text": "🔗 Inserat öffnen", "url": listing["url"]}],
            [{"text": "✅ Kaufen/Merken", "callback_data": f"keep:{key}"},
             {"text": "🗑 Skip", "callback_data": f"skip:{key}"}],
            [{"text": "✍️ Verkaufstext", "callback_data": f"text:{key}"},
             {"text": "🖼 Bessere Bilder", "callback_data": f"img:{key}"}],
        ]}
        if listing.get("image"):
            r = self.call("sendPhoto", chat_id=self.chat_id, photo=listing["image"],
                          caption=caption, parse_mode="HTML", reply_markup=kb)
            if r.get("ok"):
                return r
        return self.call("sendMessage", chat_id=self.chat_id, text=caption, parse_mode="HTML",
                         reply_markup=kb, disable_web_page_preview=True)

    def handle_updates(self, st):
        """Button-Klicks und /start verarbeiten."""
        r = self.call("getUpdates", offset=st["offset"] + 1, timeout=0,
                      allowed_updates=["callback_query", "message"])
        for u in r.get("result", []):
            st["offset"] = max(st["offset"], u["update_id"])
            cb = u.get("callback_query")
            if cb:
                self._on_callback(cb, st)
            msg = u.get("message")
            if msg and msg.get("text", "").startswith("/start"):
                self.call("sendMessage", chat_id=msg["chat"]["id"],
                          text=f"👋 Snipe-Bot aktiv. Deine Chat-ID: {msg['chat']['id']}")

    def _on_callback(self, cb, st):
        chat = cb["message"]["chat"]["id"]
        if str(chat) != str(self.chat_id):  # nur der Besitzer darf klicken
            self.call("answerCallbackQuery", callback_query_id=cb["id"])
            return
        action, _, key = cb["data"].partition(":")
        entry = st["deals"].get(key)
        mid = cb["message"]["message_id"]
        if not entry:
            self.call("answerCallbackQuery", callback_query_id=cb["id"], text="Deal nicht mehr gespeichert")
            return
        listing, deal = entry["listing"], entry["deal"]
        if action == "text":
            title, desc = scoring.sale_text(listing, deal)
            self.call("answerCallbackQuery", callback_query_id=cb["id"], text="Verkaufstext gesendet")
            self.call("sendMessage", chat_id=chat, parse_mode="HTML",
                      text=(f"✍️ <b>Verkaufsvorschlag</b>\n\n<b>Titel:</b> {html.escape(title)}\n"
                            f"<b>Preis:</b> CHF {deal['list_price']} (VB) / Schnellverkauf CHF {deal['quick_price']}\n\n"
                            f"<b>Beschreibung:</b>\n{html.escape(desc)}\n\n"
                            "<i>Eckige Klammern selbst ausfüllen – nichts behaupten, was du nicht geprüft hast.</i>"))
        elif action == "img":
            self.call("answerCallbackQuery", callback_query_id=cb["id"],
                      text="Bildverbesserung kommt im nächsten Schritt", show_alert=True)
        elif action in ("keep", "skip"):
            self.call("answerCallbackQuery", callback_query_id=cb["id"],
                      text="Gemerkt ✅" if action == "keep" else "Übersprungen")
            label = "✅ Gemerkt" if action == "keep" else "🗑 Übersprungen"
            kb = {"inline_keyboard": [[{"text": "🔗 Inserat öffnen", "url": listing["url"]}],
                                      [{"text": label, "callback_data": f"noop:{key}"}]]}
            if action == "keep":
                kb["inline_keyboard"].append([{"text": "✍️ Verkaufstext", "callback_data": f"text:{key}"}])
            self.call("editMessageReplyMarkup", chat_id=chat, message_id=mid, reply_markup=kb)
        else:
            self.call("answerCallbackQuery", callback_query_id=cb["id"])


# ---------------------------------------------------------------- Suche
def run_pass(cfg, st, tg, dry, backfill=0):
    """Ein Suchdurchlauf. backfill=N: beim ersten Lauf bis zu N bestehende Deals senden."""
    seen = set(st["seen"])
    first_run = not st.get("bootstrapped") and not dry and not backfill
    found, stats = 0, {"geprueft": 0, "neu": 0, "skip": 0}
    skips = {}
    for brand in cfg["brands"]:
        # Phase 1: alle Inserate dieser Marke von allen Plattformen holen
        items = []
        for query in brand["queries"]:
            for plat in cfg["platforms"]:
                try:
                    if plat == "ricardo":
                        items += sources.ricardo(query, cfg["include_ricardo_auctions"])
                    else:
                        items += sources.SEARCHERS[plat](query)
                except Exception as e:
                    log(f"❌ {plat} '{query}': {e}")
                time.sleep(1.5)  # hoeflich bleiben
        # Phase 2: echte Marktpreise (Median der aktuellen Angebote) berechnen
        market = scoring.build_market(cfg, brand, items)
        # Phase 3: neue Inserate bewerten
        for it in items:
            stats["geprueft"] += 1
            uid = f"{it['platform']}:{it['id']}"
            if uid in seen:
                continue
            seen.add(uid)
            stats["neu"] += 1
            if first_run:
                continue  # beim allerersten Lauf nur merken
            deal, why = scoring.evaluate(cfg, it, "", market)
            if deal:  # voller Text nur fuer Kandidaten laden, dann nochmal pruefen
                detail = sources.detail_text(it)
                deal, why = scoring.evaluate(cfg, it, detail, market)
            if not deal:
                stats["skip"] += 1
                grp = why.split(":")[0].split(" (")[0]
                grp = "Groesse nicht gewuenscht" if grp.startswith("Groesse ") else grp
                skips[grp] = skips.get(grp, 0) + 1
                continue
            if backfill and found >= backfill:
                continue  # genug alte Deals gesendet
            found += 1
            key = hashlib.sha1(uid.encode()).hexdigest()[:12]
            log(f"🔥 {it['platform']} CHF {it['price']:.0f} → +{deal['profit']} (Markt {deal['market_median']}, n={deal['market_n']}) | {it['title']} | {it['url']}")
            if not dry:
                st["deals"][key] = {"listing": it, "deal": deal}
                r = tg.send_deal(it, deal, key)
                if not r.get("ok"):
                    log("Telegram-Fehler:", r)
    if not dry:
        st["seen"] = list(seen)
        st["bootstrapped"] = True
    log(f"Durchlauf fertig: {stats} Deals={found} Skip-Gruende={skips}")
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--chat-id", action="store_true")
    ap.add_argument("--backfill", type=int, default=0, metavar="N",
                    help="beim Start bis zu N bestehende Deals sofort senden (einmalig)")
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_env()
    cfg = json.load(open(a.config, encoding="utf-8"))
    token = "".join(os.environ.get("TELEGRAM_BOT_TOKEN", "").split())  # versehentliche Leerzeichen entfernen
    chat = "".join(os.environ.get("TELEGRAM_CHAT_ID", "").split())

    if a.dry_run:
        run_pass(cfg, {"seen": [], "deals": {}, "offset": 0, "bootstrapped": True}, None, True)
        return
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN fehlt (siehe README.md, Schritt 1).")
    if a.chat_id:
        r = Telegram(token, "").call("getUpdates")
        ids = {m["message"]["chat"]["id"] for m in r.get("result", []) if "message" in m}
        print("Gefundene Chat-IDs:", ids or "keine – schreib deinem Bot zuerst /start")
        return
    if not chat:
        sys.exit("TELEGRAM_CHAT_ID fehlt (python sniper.py --chat-id).")

    tg, st = Telegram(token, chat), load_state()
    while True:
        tg.handle_updates(st)
        run_pass(cfg, st, tg, False, a.backfill if not st.get("bootstrapped") else 0)
        tg.handle_updates(st)
        save_state(st)
        if a.once:
            return
        end = time.time() + cfg["check_every_seconds"]
        while time.time() < end:  # Buttons waehrend der Wartezeit schnell bedienen
            time.sleep(5)
            tg.handle_updates(st)
            save_state(st)


if __name__ == "__main__":
    main()
