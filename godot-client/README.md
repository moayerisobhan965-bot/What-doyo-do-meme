# 🎮 What Meme - Godot Client (Godot 4.7, Version 9.0.0)

Multiplayer-Meme-Spiel für **Android & Web/Desktop** – verbindet sich mit dem
What-Meme-Backend (`https://whatmeme.duckdns.org`).

## 🎮 Login & Gast-Modus

- **E-Mail-Code-Login**: E-Mail eingeben → 6-stelligen Code aus der E-Mail eingeben → fertig.
  Kein Passwort nötig; das Konto wird bei Bedarf automatisch angelegt.
- **Als Gast spielen**: erstellt sofort ein spielbereites Konto
  (`GastXXXXXX@guest.local`, verifiziert, Rolle `guest`). Gäste können Räume
  erstellen/beitreten, spielen und den Match-Chat nutzen – aber keine Freunde,
  Freundschaftschats oder Raumeinladungen.
- **Dauerhaft angemeldet**: Web speichert die Sitzung in `localStorage`
  (`whatmeme_session`), Android in `user://session.json`. Access-Tokens werden
  automatisch per Refresh-Token erneuert; die Sitzung endet erst mit „Abmelden".
  Läuft die Refresh-Token ab, wird die App zur Anmeldung zurückgeleitet.

## 📱 Design

- **Hochformat** (wie YouTube – kein Querformat wie bei Auto-Spielen)
- Große Touch-Buttons, virtuelle Tastatur, Android-Zurück-Button
- Scrollbare Meme-/Voting-/Ergebnis-Raster für kleine Displays
- Einheitliches dunkles UI, Punktestand immer sichtbar, Match-Chat in der Partie

## 🚀 Schnellstart

1. **Godot 4.7** installieren (godotengine.org)
2. Diesen Ordner in Godot öffnen (`project.godot` importieren)
3. Starten (F5) – Server ist fest auf `https://whatmeme.duckdns.org` gesetzt

## 🌐 Server-Adresse

In `scripts/global.gd`:

```gdscript
const DEFAULT_API_BASE := "https://whatmeme.duckdns.org"
```

Für lokale Tests kann die Adresse per Umgebungsvariable überschrieben werden:

```bash
WM_API_BASE=http://localhost:8000 godot --headless ...
```

## 📱 Android-Export

1. In Godot: **Editor → Manage Export Templates** → Android-Templates herunterladen
2. **Project → Export...** → Preset „Android" ist bereits konfiguriert
   (`version/code=9`, `version/name="9.0.0"`, signiert mit `release.keystore`)
3. Android SDK-Pfad setzen (Editor Settings → Export → Android)
4. Exportieren → `build/whatmeme.aab` (bzw. APK)

Das Preset hat bereits:
- ✅ Internet-Berechtigung (`permissions/internet=true`)
- ✅ Hochformat (Portrait)
- ✅ Immersive Mode (volle Bildschirmfläche)
- ✅ arm64-Unterstützung

## 🎮 Spielablauf (v9)

1. **Login**: E-Mail-Code oder Gast (kein Google-Login in der Oberfläche)
2. **Home**: Spiel erstellen (Spieler-Anzahl 2–10, Runden 5/10/20 oder Unbegrenzt),
   mit 4-stelligem Code beitreten, Random Match starten
3. **Lobby**: Freunde einladen (nur registrierte Spieler), Host startet das Spiel
4. **Runde**: Das System zieht eine Caption und 6 Meme-Vorlagen. **Alle Spieler**
   sind Einsender und Wähler – es gibt keinen Richter/Director mehr.
5. **Einsendung**: Jeder Spieler wählt genau ein Meme aus den 6 Vorlagen
6. **Voting**: Sobald alle eingesendet haben, stimmt jeder für eine fremde
   Einsendung ab (eigene Einsendung ist gesperrt)
7. **Ergebnis**:
   - Eindeutig meiste Stimmen → Gewinner bekommt +1 Punkt
   - Gleichstand an der Spitze → alle Erstplatzierten bekommen +1 Punkt
   - Volles Patt → alle Spieler bekommen +1 Punkt
8. **Spielende**:
   - Nach dem Runden-Limit gewinnt die höchste Punktzahl; bei Punktgleichheit
     teilen sich alle Bestplatzierten den Sieg
   - Bei Unbegrenzt endet das Spiel, sobald jemand 5 Punkte erreicht
9. **Game-Over**: Sieger (auch geteilte Siege), Endstand, „Neuer Match" / „Zurück zum Menü"

## 🖼️ Meme-Bilder

Der Client lädt **100 echte Meme-Bilder** (JPEG) vom Backend
(`/meme-images/{id}.png?v=9`). Die Bilder liegen in PostgreSQL/Redis und werden
mit `Cache-Control: public, max-age=86400, immutable` ausgeliefert.
Der Client cached Texturen LRU-begrenzt (max. 80) und bündelt gleichzeitige
Anfragen für dieselbe URL; die API wird mit `no-store` nie gecacht.
Kein externer Bilddienst nötig.

## 😀 Emoji-Schrift (Web)

Der Web-Export enthält keine System-Emoji-Schrift, daher liefert die App eine
kleine, auf die genutzten Emojis zugeschnittene Farb-Emoji-Schrift mit:
`assets/fonts/NotoColorEmoji-subset.bin` (43 KB, Roh-TTF ohne Import, über
`include_filter="assets/fonts/*.bin"` in allen Export-Presets). `scripts/ui.gd`
kombiniert die Standard-Schrift per `FontVariation` als Fallback damit; auf
Android wird die System-Schrift weiterverwendet. Der Web-Export wird mit
Godot **4.3** erstellt (nur dafür sind Web-Templates installiert), Android und
Tests nutzen Godot **4.7.2**.

## 🧪 Eingebaute Tests

```bash
# Szenen-Smoke-Test (alle 9 Szenen inkl. Patt-/Finale-/Game-Over-Ansichten)
godot --headless -s res://tests/test_scenes.gd

# Kompletter E2E-Test (3 Spieler, Runde 1 Patt, Runde 2 Sieg;
# Backend mit DEV_CODE_RETURN=1 nötig)
WM_API_BASE=http://localhost:8000 godot --headless -s res://tests/test_e2e.gd
```

Backend-Tests (im Repo-Root):

```bash
python3 -m unittest backend/tests/test_game_logic.py -v
python3 -m pytest backend/tests/test_api.py -q
cd backend && WM_API_BASE=http://localhost:8000 python3 tests/test_guest_e2e.py
```

## 📁 Struktur

```
scenes/            Szenen (Login, Menü, Home, Freunde, Chat, Profil, Lobby, Spiel, Spielende)
scripts/           GDScript-Logik (UI wird komplett im Code aufgebaut)
scripts/global.gd  Autoload: Server-Verbindung, HTTP-Queue, WebSocket, Bild-Cache/LRU, Session
scripts/ui.gd      Autoload: einheitliches UI-Design
tests/             E2E-Test + Szenen-Test
export_presets.cfg Android-Export-Konfiguration
```
