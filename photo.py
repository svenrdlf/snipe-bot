"""Foto-Verbesserung fuer eigene Verkaufsfotos (Pillow, kostenlos, lokal).

Aendert nur Helligkeit, Kontrast, Schaerfe und Rahmen - NIE Farbe oder Form des Artikels.
Die Ausgabe enthaelt keine EXIF-Daten (also auch keinen GPS-Standort).
"""
import io

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat

SIZE = 1600

TIPS = (
    "📸 <b>So werden deine Verkaufsfotos gut</b>\n\n"
    "1. Tageslicht am Fenster, kein Blitz, keine harten Schatten.\n"
    "2. Ruhiger, heller Hintergrund (Wand, Bettlaken, Boden).\n"
    "3. 6–8 Fotos: Vorderseite, Rückseite, Etikett/Logo, Waschzettel, Detail, Seitenansicht, "
    "<b>und jeden Mangel einzeln</b>.\n"
    "4. Kleidung flach hinlegen oder an Bügel hängen, glatt gestrichen.\n"
    "5. Schick mir die Fotos hier im Chat – am besten als <b>Datei</b> (📎 → Datei), "
    "dann bleibt die volle Qualität. Ich schicke zwei Versionen zurück.\n\n"
    "<i>Nur eigene Fotos verwenden – nicht die Bilder aus dem Inserat des Verkäufers.</i>"
)


def _open(data):
    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((2600, 2600))
    return im


def _enhance(im):
    """Sanft: Helligkeit zur Mitte ziehen (multiplikativ -> Farbverhaeltnisse bleiben), leichter Kontrast, schaerfen."""
    lum = ImageStat.Stat(im.convert("L")).mean[0] or 1
    factor = max(0.9, min(1.25, 135.0 / lum))
    im = ImageEnhance.Brightness(im).enhance(factor)
    im = ImageEnhance.Contrast(im).enhance(1.05)
    return im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=60, threshold=3))


def _studio_square(im):
    """Quadrat 1600x1600: Artikel mittig, Hintergrund = weichgezeichnete, aufgehellte Kopie, leichter Schatten."""
    bg = ImageOps.fit(im, (SIZE, SIZE), Image.LANCZOS).filter(ImageFilter.GaussianBlur(45))
    bg = ImageEnhance.Color(bg).enhance(0.2)  # kein Farbschimmer vom Artikel im Hintergrund
    bg = Image.blend(bg, Image.new("RGB", (SIZE, SIZE), (245, 245, 242)), 0.7)
    fg = im.copy()
    fg.thumbnail((int(SIZE * 0.92), int(SIZE * 0.92)), Image.LANCZOS)
    x, y = (SIZE - fg.width) // 2, (SIZE - fg.height) // 2
    shadow = Image.new("L", (SIZE, SIZE), 0)
    shadow.paste(255, (x + 6, y + 18, x + fg.width + 6, y + fg.height + 18))
    shadow = shadow.filter(ImageFilter.GaussianBlur(26)).point(lambda p: int(p * 0.28))
    bg.paste(Image.new("RGB", (SIZE, SIZE), (0, 0, 0)), (0, 0), shadow)
    bg.paste(fg, (x, y))
    return bg


def _jpeg(im):
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92, optimize=True)  # absichtlich ohne exif=
    return buf.getvalue()


def process(data):
    """Gibt [(Name, jpeg_bytes), ...] zurueck: 1) verbessert im Original-Format, 2) Studio-Quadrat."""
    im = _enhance(_open(data))
    return [("verbessert", _jpeg(im)), ("studio-quadrat", _jpeg(_studio_square(im)))]
