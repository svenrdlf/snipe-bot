"""Scraper fuer tutti.ch, anibis.ch und ricardo.ch (nur Standardbibliothek).

Jedes Inserat wird in dasselbe dict-Format gebracht:
  platform, id, title, body, price (CHF float|None), url, image, size, category,
  location, images (Anzahl Fotos), published (ISO-Text), note
"""
import base64
import html as htmlmod
import json
import re
import shutil
import subprocess
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
SIZE_RE = re.compile(
    r"(?:gr(?:ö|oe|o|\u00f6)(?:ss|ß)e|gr\.|size|grösse|gr:)\s*[:.]?\s*"
    r"(xxxl|xxl|xl|xs|s|m|l|\d{2}(?:[.,]5)?)\b",
    re.IGNORECASE,
)


def _get(url, use_curl=False, timeout=30):
    """HTML holen. Ricardo blockt Pythons TLS-Fingerabdruck -> curl als Ersatz."""
    if use_curl:
        curl = shutil.which("curl.exe") or shutil.which("curl")
        if not curl:
            raise RuntimeError("curl nicht gefunden (fuer Ricardo noetig)")
        out = subprocess.run(
            [curl, "-s", "-L", "--max-time", str(timeout), "-A", UA,
             "-H", "Accept-Language: de-CH,de;q=0.9", url],
            capture_output=True, check=False)
        if not out.stdout:
            raise RuntimeError("leere Antwort von " + url)
        return out.stdout.decode("utf-8", "replace")
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "de-CH,de;q=0.9", "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _next_data(page):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    return json.loads(m.group(1)) if m else None


def find_size(text):
    m = SIZE_RE.search(text or "")
    return m.group(1).upper().replace(",", ".") if m else None


# ---------------------------------------------------------------- tutti / anibis
def search_token(query):
    """tutti/anibis kodieren die Suche als MessagePack in der URL: [query, kategorie, [4x nil]]."""
    q = query.encode("utf-8")
    if len(q) > 31:
        raise ValueError("Suchbegriff zu lang (max 31 Bytes): " + query)
    mp = bytes([0x93, 0xA0 | len(q)]) + q + bytes([0xC0, 0x94, 0xC0, 0xC0, 0xC0, 0xC0])
    return "A" + base64.urlsafe_b64encode(mp).decode().rstrip("=")


def _classifieds(platform, host, query):
    url = f"https://{host}/de/q/suche/{search_token(query)}"
    nd = _next_data(_get(url))
    out = []
    if not nd:
        return out
    for q in nd["props"]["pageProps"]["dehydratedState"]["queries"]:
        if q["queryKey"][0] != "SearchListingsByConstraints":
            continue
        for edge in q["state"]["data"]["listings"]["edges"]:
            n = edge["node"]
            price_txt = (n.get("formattedPrice") or "").replace("'", "")
            pm = re.match(r"(\d+)", price_txt)
            loc = n.get("postcodeInformation") or {}
            title = n["localization"]["title"]
            body = n["localization"].get("body") or ""
            thumb = (n.get("thumbnail") or {}).get("retinaRendition") or {}
            out.append({
                "platform": platform,
                "id": str(n["listingID"]),
                "title": title,
                "body": body,
                "price": float(pm.group(1)) if pm else None,
                "url": f"https://{host}/de/vi/{n['listingID']}",
                "image": thumb.get("src"),
                "size": find_size(title + " " + body),
                "category": (n.get("primaryCategory") or {}).get("categoryID", ""),
                "location": f"{loc.get('locationName', '')} {loc.get('canton', {}).get('shortName', '')}".strip(),
                "images": len(n.get("images") or []),
                "published": n.get("timestamp", ""),
                "note": "",
            })
    return out


def tutti(query):
    return _classifieds("tutti", "www.tutti.ch", query)


def anibis(query):
    return _classifieds("anibis", "www.anibis.ch", query)


# ---------------------------------------------------------------- ricardo
_CARD = re.compile(r'<a class="[^"]*" href="(/de/a/[^"]+)">(.*?)</a>', re.S)


def ricardo(query, include_auctions=False):
    url = "https://www.ricardo.ch/de/s/" + urllib.parse.quote(query) + "/?sort=newest"
    page = _get(url, use_curl=True)
    out = []
    for m in _CARD.finditer(page):
        href, inner = m.group(1), m.group(2)
        img = re.search(r'<img class="[^"]*" src="(https://img\.ricardostatic\.ch/[^"]+)"', inner)
        text = re.sub(r"<svg.*?</svg>", "", inner, flags=re.S)
        parts = [htmlmod.unescape(p).strip() for p in re.split(r"<[^>]+>", text)]
        parts = [p for p in parts if p]
        idm = re.search(r"-(\d+)/?$", href)
        if not idm:
            continue
        title = next((p for p in parts
                      if len(p) > 6 and not re.fullmatch(r"[\d.']+", p)
                      and p not in ("Boost", "Sofort kaufen") and not p.startswith("(")), "")
        size = next((find_size(p) or p.split(" ", 1)[1].upper()
                     for p in parts if p.lower().startswith("gr") and " " in p and len(p) < 14), None)
        price = None
        if "Sofort kaufen" in parts:
            i = parts.index("Sofort kaufen")
            if i and re.fullmatch(r"[\d.']+", parts[i - 1]):
                price = float(parts[i - 1].replace("'", ""))
        elif include_auctions:
            nums = [p for p in parts if re.fullmatch(r"[\d.']+", p)]
            price = float(nums[0].replace("'", "")) if nums else None
        out.append({
            "platform": "ricardo",
            "id": idm.group(1),
            "title": title,
            "body": "",
            "price": price,
            "url": "https://www.ricardo.ch" + href,
            "image": img.group(1) if img else None,
            "size": size or find_size(title),
            "category": "mensClothes",  # Ricardo liefert hier keine Kategorie
            "location": "",
            "images": 2,
            "published": "",
            "note": "Sofort-kaufen-Preis" if price else "Auktion",
        })
    return out


# ---------------------------------------------------------------- Detailseite (voller Text)
def detail_text(listing):
    """Voller Beschreibungstext eines Inserats (fuer Defekt-Pruefung). Leer bei Fehler."""
    try:
        page = _get(listing["url"], use_curl=(listing["platform"] == "ricardo"))
        nd = _next_data(page)
        if nd:
            best = ""

            def walk(x):
                nonlocal best
                if isinstance(x, dict):
                    for k, v in x.items():
                        if k in ("body", "description") and isinstance(v, str) and len(v) > len(best):
                            best = v
                        else:
                            walk(v)
                elif isinstance(x, list):
                    for v in x:
                        walk(v)
            walk(nd["props"]["pageProps"])
            if best:
                return best
        txt = re.sub(r"<(script|style).*?</\1>", " ", page, flags=re.S)
        txt = htmlmod.unescape(re.sub(r"<[^>]+>", " ", txt))
        return re.sub(r"\s+", " ", txt)[:6000]
    except Exception:
        return ""


SEARCHERS = {"tutti": tutti, "anibis": anibis, "ricardo": ricardo}
