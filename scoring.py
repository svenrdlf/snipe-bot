"""Deal-Bewertung: Marke erkennen, Typ erkennen, Gewinn schaetzen, Warnungen sammeln.

WICHTIG: Die Wiederverkaufspreise in config.json sind Schaetzwerte. Ob ein Stueck echt ist,
kann ein Skript nicht sicher feststellen - es gibt nur Warnhinweise. Pruefe jedes Angebot selbst.
"""
import re


def _has(text, words):
    t = text.lower()
    return [w for w in words if re.search(r"(?<!\w)" + re.escape(w.lower()), t)]


def detect_brand(cfg, listing, extra_text=""):
    text = f"{listing['title']} {listing['body']} {extra_text}"
    for b in cfg["brands"]:
        if _has(text, b["match"]):
            return b
    return None


def detect_type(cfg, text):
    t = text.lower()
    for name, words in cfg["item_types"].items():
        if any(re.search(r"(?<!\w)" + re.escape(w), t) for w in words):
            return name
    return "default"


def round5(x):
    return int(round(x / 5.0) * 5)


def evaluate(cfg, listing, detail=""):
    """Gibt (deal_dict | None, grund_fuer_skip) zurueck."""
    price = listing["price"]
    if price is None or price <= 0:
        return None, "kein Preis"
    if price > cfg["max_buy_price_chf"]:
        return None, "ueber Maximalpreis"

    cat = listing["category"]
    if cat and not re.search(r"clothes|shoes|fashion|accessor", cat, re.I):
        return None, f"Kategorie {cat}"

    brand = detect_brand(cfg, listing, detail)
    if not brand:
        return None, "Marke nicht im Text"

    full = f"{listing['title']} {listing['body']} {detail}"
    bad = _has(full, cfg["block_words"])
    if bad:
        return None, "Block-Wort: " + ", ".join(bad[:3])

    size = listing["size"]
    wanted = [s.upper() for s in cfg["wanted_sizes"]]
    if size and wanted and size.upper() not in wanted:
        return None, f"Groesse {size} nicht gewuenscht"
    if not size and not cfg["allow_unknown_size"]:
        return None, "Groesse unbekannt"

    if listing["images"] < cfg["require_min_photos"]:
        return None, "zu wenig Fotos"

    if cfg.get("kids_size_regex") and re.search(cfg["kids_size_regex"], full, re.I):
        return None, "Kindergroesse"

    item = detect_type(cfg, listing["title"] + " " + listing["body"])
    if item == "default" and cfg.get("require_known_item_type"):
        return None, "Kleidungstyp unklar"
    resale = brand["resale"].get(item, brand["resale"]["default"])
    net = resale * (1 - cfg["resale_fee_pct"] / 100.0)
    profit = net - price
    margin = profit / price * 100.0

    ratio = price / resale * 100.0
    if ratio < cfg["ignore_below_pct_of_resale"]:
        return None, "unrealistisch billig (Scam/Fake?)"
    if profit < cfg["min_profit_chf"] or margin < cfg["min_margin_pct"]:
        return None, f"zu wenig Gewinn ({profit:.0f} CHF)"

    warns = []
    if ratio < cfg["suspicious_below_pct_of_resale"]:
        warns.append("Preis auffallend tief: Echtheit besonders genau pruefen")
    if not size:
        warns.append("Groesse im Text nicht gefunden")
    if not (listing["body"] or detail):
        warns.append("Keine Beschreibung gelesen: auf Maengel achten")
    if listing["platform"] == "ricardo":
        warns.append("Ricardo: Sofort-kaufen-Preis, Versand/Gebuehren pruefen")

    return {
        "brand": brand["name"], "item": item if item != "default" else "Kleidungsstück",
        "resale": resale, "list_price": round5(resale),
        "quick_price": round5(resale * 0.88),
        "profit": round(profit), "margin": round(margin), "warnings": warns,
    }, ""


def sale_text(listing, deal):
    """Verkaufsvorschlag (Titel + Beschreibung). Vorlage - Angaben in [ ] musst du selbst ergaenzen."""
    size = listing["size"] or "[Grösse]"
    title = f"{deal['brand']} {deal['item'].capitalize()} Gr. {size}"
    desc = (
        f"{deal['brand']} {deal['item']} in Grösse {size}.\n"
        "Zustand: [sehr gut / gut – ehrlich beschreiben]\n"
        "Farbe: [Farbe]\n"
        "Material: [laut Etikett]\n"
        "Masse (flach gemessen): Brust [__] cm, Länge [__] cm\n"
        "Keine Mängel [oder: kleine Mängel genau nennen].\n"
        "Aus rauchfreiem Haushalt. Versand per Post (A-Post) oder Abholung möglich.\n"
        "Keine Rücknahme, da Privatverkauf."
    )
    return title, desc
