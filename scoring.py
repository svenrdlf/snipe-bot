"""Deal-Bewertung fuer Kleidung UND Produkte (Grafikkarten, Konsolen, LEGO ...).

Jeder Eintrag in config.json -> "brands" ist entweder Kleidung (Standard) oder ein Produkt
("kind": "product"). Produkte koennen eigene Block-Woerter, Typ-Erkennung und Schwellen haben.

WICHTIG: Die Vergleichspreise sind Angebotspreise (Median der aktuellen Inserate), keine bestaetigten
Verkaeufe. Echtheit/Zustand kann ein Skript nicht beweisen - es gibt nur Warnhinweise.
"""
import re

CLOTHES_CAT = r"clothes|shoes|fashion|accessor"


def _has(text, words):
    t = text.lower()
    return [w for w in words if re.search(r"(?<!\w)" + re.escape(w.lower()), t)]


def ctx(cfg, brand):
    kind = brand.get("kind", "clothes")
    return {
        "kind": kind,
        "cat_re": brand.get("category_regex", CLOTHES_CAT if kind == "clothes" else ""),
        "block": brand.get("block_words", cfg["block_words"]),
        "types": brand.get("item_types", cfg["item_types"]),
        "type_regex": brand.get("type_regex"),
        "min_samples": brand.get("min_market_samples", cfg["min_market_samples"]),
        "min_profit": brand.get("min_profit_chf", cfg["min_profit_chf"]),
        "min_margin": brand.get("min_margin_pct", cfg["min_margin_pct"]),
        "max_price": brand.get("max_buy_price_chf", cfg["max_buy_price_chf"]),
        "min_price": brand.get("min_price_chf", 10),
    }


def matches_brand(brand, listing):
    return bool(_has(f"{listing['title']} {listing['body']}", brand["match"]))


def detect_type(c, text):
    if c["type_regex"]:
        m = re.search(c["type_regex"], text, re.I)
        return m.group(1).lower() if m else "default"
    t = text.lower()
    for name, words in c["types"].items():
        if any(re.search(r"(?<!\w)" + re.escape(w), t) for w in words):
            return name
    return "default"


def round5(x):
    return int(round(x / 5.0) * 5)


def evaluate(cfg, listing, detail="", market=None, brand=None):
    """Gibt (deal_dict | None, grund_fuer_skip) zurueck. brand = Eintrag aus config (Suchschleife)."""
    c = ctx(cfg, brand)
    price = listing["price"]
    if price is None or price <= 0:
        return None, "kein Preis"
    if price > c["max_price"]:
        return None, "ueber Maximalpreis"
    if price < c["min_price"]:
        return None, "unter Mindestpreis (Zubehoer/Spiel?)"

    cat = listing["category"]
    if c["cat_re"] and cat and not re.search(c["cat_re"], cat, re.I):
        return None, f"Kategorie {cat}"

    full = f"{listing['title']} {listing['body']} {detail}"
    if not _has(full, brand["match"]):
        return None, "Marke nicht im Text"
    bad = _has(full, c["block"])
    if bad:
        return None, "Block-Wort: " + ", ".join(bad[:3])

    clothes = c["kind"] == "clothes"
    size = listing["size"]
    if clothes:
        wanted = [s.upper() for s in cfg["wanted_sizes"]]
        if size and wanted and size.upper() not in wanted:
            return None, f"Groesse {size} nicht gewuenscht"
        if not size and not cfg["allow_unknown_size"]:
            return None, "Groesse unbekannt"
        if cfg.get("kids_size_regex") and re.search(cfg["kids_size_regex"], full, re.I):
            return None, "Kindergroesse"

    if listing["images"] < cfg["require_min_photos"]:
        return None, "zu wenig Fotos"

    item = detect_type(c, listing["title"] + " " + listing["body"])
    if item == "default" and cfg.get("require_known_item_type"):
        return None, "Typ unklar"

    static = brand.get("resale")
    resale = static.get(item, static.get("default")) if static else None
    m = (market or {}).get(item)
    m_n, m_med = (m["n"], m["median"]) if m else (0, 0)
    tr = m.get("trend") if m else None
    if tr is not None and tr <= cfg.get("falling_market_pct", -15):
        return None, "Markt faellt"
    if cfg.get("require_market_data", True):
        if not m or m_n < c["min_samples"]:
            return None, "zu wenig Vergleichsdaten"
        cap = m_med * (1 - cfg["market_discount_pct"] / 100.0)
        resale = cap if resale is None else min(resale, cap)
    if resale is None:
        return None, "kein Vergleichswert"

    net = resale * (1 - cfg["resale_fee_pct"] / 100.0)
    profit = net - price
    margin = profit / price * 100.0
    ratio = price / resale * 100.0
    if ratio < cfg["ignore_below_pct_of_resale"]:
        return None, "unrealistisch billig (Scam/Fake?)"
    if profit < c["min_profit"] or margin < c["min_margin"]:
        return None, f"zu wenig Gewinn ({profit:.0f} CHF)"

    warns = []
    if ratio < cfg["suspicious_below_pct_of_resale"]:
        warns.append("Preis auffallend tief: Betrug/Fake besonders genau pruefen")
    if clothes and not size:
        warns.append("Groesse im Text nicht gefunden")
    if not (listing["body"] or detail):
        warns.append("Keine Beschreibung gelesen: auf Maengel achten")
    if listing["platform"] == "ricardo":
        warns.append("Ricardo: Sofort-kaufen-Preis, Versand/Gebuehren pruefen")
    if not clothes:
        warns.append("Vor Kauf: Seriennummer/Kaufbeleg verlangen und Funktion testen (persoenlich abholen)")

    return {
        "kind": c["kind"],
        "brand": brand["name"], "item": item if item != "default" else "Artikel",
        "resale": round(resale), "list_price": round5(resale),
        "quick_price": round5(resale * 0.88),
        "profit": round(profit), "margin": round(margin), "warnings": warns,
        "market_n": m_n, "market_median": round(m_med),
        "trend": None if tr is None else round(tr),
    }, ""


def sale_text(listing, deal):
    """Verkaufsvorschlag (Titel + Beschreibung). Angaben in [ ] musst du selbst ergaenzen."""
    if deal.get("kind") == "product":
        title = f"{deal['brand']} {deal['item'].upper()}"
        desc = (
            f"{deal['brand']} {deal['item'].upper()}.\n"
            "Zustand: [wie neu / gut / Gebrauchsspuren genau nennen]\n"
            "Funktion: getestet, voll funktionsfähig [nur schreiben, wenn wahr]\n"
            "Lieferumfang: [OVP / Zubehör / Kaufbeleg]\n"
            "Garantie: [falls noch vorhanden, Datum]\n"
            "Abholung bevorzugt, Versand auf Wunsch (versichert). Privatverkauf, keine Rücknahme."
        )
        return title, desc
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


def build_market(cfg, brand, items):
    """Median der aktuellen Angebotspreise pro Typ (Kleidungsart / Modell / Set-Nummer)."""
    c = ctx(cfg, brand)
    by_type = {}
    for it in items:
        p = it["price"]
        if not p or p < c["min_price"]:
            continue
        cat = it["category"]
        if c["cat_re"] and cat and not re.search(c["cat_re"], cat, re.I):
            continue
        text = f"{it['title']} {it['body']}"
        if not _has(text, brand["match"]) or _has(text, c["block"]):
            continue
        if c["kind"] == "clothes" and cfg.get("kids_size_regex") and re.search(cfg["kids_size_regex"], text, re.I):
            continue
        t = detect_type(c, text)
        if t == "default":
            continue
        by_type.setdefault(t, []).append(p)
    out = {}
    for t, ps in by_type.items():
        ps.sort()
        n = len(ps)
        med = ps[n // 2] if n % 2 else (ps[n // 2 - 1] + ps[n // 2]) / 2
        out[t] = {"n": n, "median": med}
    return out
