# 🎮 What Meme - Godot Client (Godot 4.7, Version 10.0.0)

Multiplayer-Meme-Spiel für **Android & Web/Desktop** – verbindet sich mit dem
What-Meme-Backend (`https://whatmeme.duckdns.org`).

## 🆕 Neu in v10

- 🖼️ **Eigenes Profilbild**: Im Profil „Profilbild hochladen" → Bild wählen
  (Web: Dateidialog, Android: nativer Picker). Client schneidet mittig auf
  512×512 JPEG zu und lädt es hoch; URL mit Hash-Cache-Buster.
- 🎲 **Random Match mit Warteschlange**: Spielerzahl und Rundenlimit wählen;
  wartende Spieler mit **gleichen Einstellungen** werden automatisch
  zusammengebracht und das Spiel startet, sobald die Lobby voll ist.
- 💬 **Schneller Match-Chat + Filter**: Chat-Button schaltet das Panel sofort
  um (inkrementeller Log statt Neuaufbau), Hinweis „Frische Sprüche ok ·
  Beleidigungen werden automatisch zu ####", Senden per Button oder Enter
  (auch auf Web-Handys via Enter-Brücke); Backend ersetzt nur Beleidigungen
  durch `#` in gleicher Länge.
- 🎭 **Kuratierte, dickere Runden**: 124 echte Memes, 6 Kategorien mit
  72 zugespitzten Captions; Caption und 6 Memes einer Runde passen zusammen.
- 🔊 **Echte virale Sounds**: 6 echte MP3-Soundeffekte (Among Us, Bruh, Emotional
  Damage, Taco Bell, Vine Boom, What Da Dog Doin) selten bei Ergebnis/Spielende,
  im Menü abschaltbar und dauerhaft gespeichert (`whatmeme_prefs` / `user://prefs.json`).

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
- Match-Chat mit Filter-Hinweis, Unread-Zähler und inkrementellem Log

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
   (`version/code=10`, `version/name="10.0.0"`, signiert mit `release.keystore`)
3. Android SDK-Pfad setzen (Editor Settings → Export → Android)
4. Exportieren → `build/whatmeme.aab` (bzw. APK)

Das Preset hat bereits:
- ✅ Internet-Berechtigung (`permissions/internet=true`)
- ✅ Hochformat (Portrait)
- ✅ Immersive Mode (volle Bildschirmfläche)
- ✅ arm64-Unterstützung

## 🎮 Spielablauf (v10)

1. **Login**: E-Mail-Code oder Gast (kein Google-Login in der Oberfläche)
2. **Home**: Spiel erstellen (Spieler-Anzahl 2–10, Runden 5/10/20 oder Unbegrenzt),
   mit 4-stelligem Code beitreten, Random Match starten. Random Match merkt sich
   Spielerzahl + Rundenlimit und bringt nur Gleichgesinnte zusammen; bei voller
   Lobby startet die Partie automatisch.
3. **Lobby**: Freunde einladen (nur registrierte Spieler), Host startet das Spiel
   (bei Random Match nicht vorzeitig möglich)
4. **Runde**: Das System wählt eine Kategorie und zieht eine zugespitzte Caption
   sowie 6 passende Meme-Vorlagen aus derselben Kategorie. **Alle Spieler** sind
   Einsender und Wähler – es gibt keinen Richter/Director mehr.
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

Der Client lädt **124 echte Meme-Bilder** (JPEG) vom Backend
(`/meme-images/{id}.png?v=10`): 100 Imgflip- und 24 MemeGen-Templates, alle
mehrfach kategorisiert (`alltag`, `arbeit`, `beziehungen`, `reaktion`, `gaming`,
`tiere`). Die Bilder liegen in PostgreSQL/Redis und werden mit
`Cache-Control: public, max-age=86400, immutable` ausgeliefert.
Der Client cached Texturen LRU-begrenzt (max. 80) und bündelt gleichzeitige
Anfragen für dieselbe URL; die API wird mit `no-store` nie gecacht.
Kein externer Bilddienst nötig.

## 🖼️ Eigenes Profilbild

Im Profil gibt es neben den eingebauten Avataren „Profilbild hochladen".
Der Client liest das Bild (Web per verstecktem `<input type=file>` mit Canvas-
Zuschnitt, Android über `FileDialog`/`Image`), schneidet mittig auf 512×512 zu,
konvertiert zu JPEG (ca. 86 % Qualität) und sendet es als Base64 an
`POST /api/users/me/avatar`. Das Backend speichert es dauerhaft in `images`
und liefert es unter `/avatars/user_{id}.png?v=<sha12>`; die App aktualisiert
Session, Profilvorschau und Avatar-URLs sofort.

## 🔊 Soundeffekte

In `assets/sounds/` liegen 6 echte virale MP3s (`vine_boom`, `bruh`, `among_us`,
`emotional_damage`, `taco_bell`, `what_da_dog_doin`). `global.gd` lädt sie über
`ResourceLoader` aus den importierten MP3-Ressourcen (Fallback: rohe Bytes per
`FileAccess.get_file_as_bytes` + `AudioStreamMP3`); per
`include_filter="assets/fonts/*.bin, assets/sounds/*.mp3"` in allen Presets
enthalten. Sie werden selten bei Ergebnis/Spielende abgespielt. Der Schalter im
Menü („Soundeffekte: An/Aus") wird dauerhaft gespeichert; die MP3s sind nicht
generiert, sondern echte Internet-Soundclips.

## 😀 Emoji-Schrift (Web)

Der Web-Export enthält keine System-Emoji-Schrift, daher liefert die App eine
kleine, auf die genutzten Emojis zugeschnittene Farb-Emoji-Schrift mit:
`assets/fonts/NotoColorEmoji-subset.bin` (43 KB, Roh-TTF ohne Import, über
`include_filter="assets/fonts/*.bin, assets/sounds/*.mp3"` in allen
Export-Presets). `scripts/ui.gd` kombiniert die Standard-Schrift per
`FontVariation` als Fallback damit; auf Android wird die System-Schrift
weiterverwendet. Der Web-Export wird mit Godot **4.3** erstellt (nur dafür sind
Web-Templates installiert), Android und Tests nutzen Godot **4.7.2**.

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
scenes/              Szenen (Login, Menü, Home, Freunde, Chat, Profil, Lobby, Spiel, Spielende)
scripts/             GDScript-Logik (UI wird komplett im Code aufgebaut)
scripts/global.gd    Autoload: Server-Verbindung, HTTP-Queue, WebSocket, Bild-Cache/LRU, Session,
                     Sounds, Profilbild-Upload, Web-Enter-Brücke
scripts/ui.gd        Autoload: einheitliches UI-Design
assets/sounds/       6 echte MP3-Soundeffekte (+ Godot-.import-Dateien)
assets/fonts/        NotoColorEmoji-subset.bin für Web-Emojis
tests/               E2E-Test + Szenen-Test
export_presets.cfg   Android/Web/Linux-Export-Konfiguration (v10, versionCode 10)
```
