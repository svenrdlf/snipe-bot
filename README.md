# Resale Snipe-Bot (tutti.ch · anibis.ch · ricardo.ch → Telegram)

Sucht neue Inserate von Marken (siehe `config.json`), rechnet den möglichen Gewinn aus und schickt gute
Angebote mit Foto an Telegram – mit Buttons **Öffnen · Kaufen/Merken · Skip · Verkaufstext · Bessere Bilder**.
Keine zusätzlichen Programme nötig (nur Python 3).

## Einrichten (einmalig, ca. 5 Minuten)
1. In Telegram `@BotFather` öffnen → `/newbot` → Namen wählen → du bekommst einen **Token**.
2. `.env.example` nach `.env` kopieren, Token bei `TELEGRAM_BOT_TOKEN=` eintragen.
3. Deinem neuen Bot in Telegram `/start` schreiben, dann:
   `python sniper.py --chat-id` → die angezeigte Zahl bei `TELEGRAM_CHAT_ID=` eintragen.
4. Test ohne Telegram: `python sniper.py --dry-run` (zeigt gefundene Deals in der Konsole).
5. Start: `python sniper.py` (Dauerbetrieb). Beim allerersten Lauf werden nur die bestehenden Inserate
   gemerkt (kein Spam); ab dem zweiten Durchlauf kommen neue Deals.

## Was prüft der Bot?
- Marke steht im Text, Kategorie ist Kleidung/Schuhe, Foto-Anzahl, Preis vorhanden.
- Filtert Mängel-Wörter (defekt, Loch, Fleck …), Fake-Wörter (replica, inspired …), Kinder- und Accessoire-Inserate.
- Größe aus Text erkannt und in `wanted_sizes`; Ricardo nur „Sofort kaufen“-Preise.
- Lädt von Kandidaten den vollen Beschreibungstext und prüft ihn nochmals auf Mängel.
- Gewinn = Marktwert × (1 − Gebühr) − Kaufpreis; Mindestgewinn/-marge in `config.json`.

## Grenzen (ehrlich)
- **Echtheit kann ein Skript nicht beweisen.** Der Bot warnt nur (z. B. „Preis auffallend tief“). Prüfe Etiketten,
  Nähte, Fotos selbst und frage Kaufbeleg/Detailfotos an.
- **Marktwerte sind grobe Schätzungen** in `config.json` (Bereich `resale`). Passe sie an, was du real verkaufst.
- Mängel auf Fotos erkennt er nicht – nur im Text.
- Webseiten ändern sich; wenn eine Plattform nichts mehr liefert, muss `sources.py` angepasst werden.
- Bitte nicht schneller als alle ~3 Minuten suchen lassen (Rücksicht auf die Seiten, sonst Sperre möglich).

## Rund um die Uhr (gratis)
Der Bot läuft vorerst nur, solange der PC an ist. Für 24/7 ist GitHub Actions (alle ~10 Min., `python sniper.py --once`)
oder ein Gratis-Server vorgesehen – noch **nicht eingerichtet**; dafür braucht es ein GitHub-Konto bzw. einen Server-Account von dir.

## Nächster Schritt
„🖼 Bessere Bilder“: Produktfotos aufwerten (neutraler Hintergrund, Licht) – wird nach Freigabe ergänzt
(kann je nach Dienst Credits kosten, das kündige ich vorher an).
