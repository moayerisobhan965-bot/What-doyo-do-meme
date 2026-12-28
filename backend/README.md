# 🎮 What Meme - Backend

Multiplayer-Meme-Spiel Backend - **alles in einer Datei**: `backend.py`
(FastAPI + PostgreSQL + Redis + Keycloak + WebSockets)

## ✨ Features

### 🔐 Nutzer-Konten & Auth (Keycloak)
- ✅ **Keycloak 26** (Docker) übernimmt Authentication + Authorization (OIDC, RS256-Tokens, Rollen `player`, `guest`, `admin`)
- ✅ E-Mail-Code-Login (6-stelliger Code per SMTP) + Gast-Login
- ✅ Dauerhaft angemeldet dank Keycloak-Refresh-Tokens bis zum expliziten Logout (`/api/auth/logout`)
- ✅ Profil + Statistiken (Spiele, Siege, Siegquote)
- ✅ **Eigenes Profilbild hochladen** (`POST /api/users/me/avatar`): Base64-Bild
  (JPEG/PNG/WebP, max. 2 MB), clientseitig auf 512×512 JPEG zugeschnitten, dauerhaft
  in PostgreSQL gespeichert und unter `/avatars/user_{id}.png?v=<sha12>` ausgeliefert
- ✅ **Gast-Modus**: `POST /api/auth/guest` erstellt sofort ein spielbereites Konto
  (`GastXXXXXX@guest.local`, verifiziert, Rolle `guest`, kein Passwort nötig)
- ✅ Gäste dürfen nur Match-Chat – keine Freunde, Freundschaftschats oder Einladungen
- ✅ Alte lokale HS256-Tokens (v6-Sessions) werden für die Migration weiter akzeptiert

### 🗄️ Daten & Caching (Docker)
- ✅ **PostgreSQL**: Nutzer (`users`), Spielstände (`game_history`) und Bilder (`images`, Avatare + Memes) dauerhaft in Docker-Volumes
- ✅ **Redis**: Raum-States, Profile, Freundeslisten, Statistiken, Leaderboard, öffentliche Listen, Bild-Cache, Refresh-Token-Zuordnung und Login-Cooldowns
- ✅ **Keycloak-DB**: eigene PostgreSQL-Instanz für Keycloak

### 🎮 Spiel-Features (kompletter Spielfluss, v10)
- ✅ Räume erstellen/beitreten (4-stelliger Code) + Random Match (2-10 Spieler,
  5/10/20 Runden oder unbegrenzt)
- ✅ **Random Match mit Warteschlange**: `POST /api/rooms/random` gruppiert nur
  wartende Lobby-Spieler mit **exakt gleichen Einstellungen** (`max_players` UND
  `rounds_limit`). Sobald die gewählte Spielerzahl voll ist, startet das Spiel
  automatisch (REST und WS-Beitritt). Der Random-Host kann nicht vorzeitig starten.
- ✅ **Kuratierte Runden**: 6 Kategorien (`alltag`, `arbeit`, `beziehungen`,
  `reaktion`, `gaming`, `tiere`) mit 72 zugespitzten Captions (`CAPTION_BANK`).
  Caption und alle 6 Memes einer Runde stammen aus derselben Kategorie; Memes
  sind mehrfach getaggt (`manifest.json`).
- ✅ **124 echte Meme-Vorlagen** (JPEGs in `backend/meme_images/`, ausgeliefert
  über `/meme-images/{id}.png?v=10`) und Avatare, gespeichert in PostgreSQL
  und in Redis gecacht – 100 Imgflip- + 24 MemeGen-Templates
- ✅ Echtzeit-Kommunikation (WebSockets, Identität an Token gebunden)
- ✅ **Kein Richter/Director mehr**: In jeder Runde zieht das System eine Caption,
  **alle Spieler** reichen ein Meme ein und **alle Spieler** stimmen ab
  (nicht für die eigene Einsendung)
- ✅ **Punktevergabe**: eindeutig meiste Stimmen → +1 für die Person;
  Gleichstand an der Spitze (Teil-Patt) → +1 für alle Erstplatzierten;
  volles Patt → +1 für alle Spieler
- ✅ 5 Punkte = Sieg bei unbegrenzten Spielen (`WIN_SCORE`, konfigurierbar);
  bei Runden-Limit endet das Spiel nach der letzten Runde
- ✅ **Geteilte Siege**: Bei Punktgleichheit an der Spitze teilen sich alle
  Erstplatzierten den Sieg (Anzeige + Spielhistorie)
- ✅ **Chat-Filter (autoritativ im Backend)**: frische/freche Sprüche bleiben
  erlaubt; nur klare Beleidigungen (Deutsch/Englisch) werden durch `#` in
  exakt gleicher Zeichenlänge ersetzt (z. B. `Idiot` → `#####`). Gilt für
  Match-Chat (WebSocket) und Freundschafts-Chat.
- ✅ Automatischer Rundenfortschritt, Match-Chat, Spielhistorie in PostgreSQL

### 🛠️ Tech-Stack
- ✅ FastAPI (Python 3.11+)
- ✅ PostgreSQL (Nutzer, Scores, Bilder; asyncpg)
- ✅ Redis (Raum-States + Cache)
- ✅ Keycloak 26 (Authentication + Authorization)
- ✅ WebSockets (FastAPI nativ, kein Socket.io)
- ✅ Docker Compose (`app`, `db`, `redis`, `keycloak-db`, `keycloak`)
- ✅ Caddy als Reverse Proxy (`/keycloak/*` → Keycloak, Rest → Backend)

## 🚀 Schnellstart

```bash
# 1. .env anlegen (Werte anpassen!)
cp ../.env.example .env

# 2. Kompletten Stack starten (Postgres, Redis, Keycloak + Keycloak-DB, Backend)
docker compose up -d --build
```

Der Keycloak-Realm `whatmeme`, die Rollen `player`/`guest`/`admin` und der
Client `whatmeme-backend` werden beim Backend-Start automatisch erstellt.
Avatare und die 124 echten Meme-Bilder aus `meme_images/` werden beim ersten Start
(und bei Aktualisierungen) in die Tabelle `images` geschrieben.
Meme-Vorlagen: Imgflip (`https://imgflip.com`) und MemeGen (`https://memegen.link`) –
siehe `backend/meme_images/manifest.json` (Version 10, Kategorien pro Meme).
Hochgeladene Profilbilder liegen dauerhaft in `images` unter `avatar_upload:{user_id}`.

## ⚙️ Konfiguration (Umgebungsvariablen)

| Variable | Beschreibung | Standard |
|---|---|---|
| `DATABASE_URL` | PostgreSQL-URL | `postgresql+asyncpg://postgres:postgrespassword@localhost:5432/whatmeme` |
| `DB_PASS` | PostgreSQL-Passwort für docker-compose | `change_this_db_password` |
| `REDIS_URL` | Redis-URL | `redis://redis:6379/0` |
| `JWT_SECRET_KEY` | Geheimnis für interne Verschlüsselung / Legacy-Tokens | `change_this...` (ändern!) |
| `KEYCLOAK_ENABLED` | Keycloak aktiv (`1`) oder lokaler Fallback (`0`) | `1` |
| `KEYCLOAK_URL` | Interne Keycloak-URL | `http://keycloak:8080/keycloak` |
| `KEYCLOAK_PUBLIC_URL` | Öffentliche Keycloak-URL (Issuer-Basis) | `https://whatmeme.duckdns.org/keycloak` |
| `KEYCLOAK_REALM` | Realm | `whatmeme` |
| `KEYCLOAK_CLIENT_ID` | Client-ID | `whatmeme-backend` |
| `KEYCLOAK_CLIENT_SECRET` | Client-Secret | leer (setzen!) |
| `KEYCLOAK_ADMIN_USERNAME` / `KEYCLOAK_ADMIN_PASSWORD` | Keycloak-Admin | `admin` / leer (setzen!) |
| `KEYCLOAK_DB_PASS` | Passwort der Keycloak-Postgres-DB | leer (setzen!) |
| `SMTP_HOST` / `SMTP_PORT` | SMTP-Server (z. B. Brevo) | `smtp.gmail.com` / `587` |
| `SMTP_USER` / `SMTP_PASSWORD` | SMTP-Zugang | leer |
| `SMTP_FROM` / `SMTP_FROM_NAME` | Absender | `SMTP_USER` / `What Meme` |
| `APP_ENV` | `production` aktiviert Produktionsmodus (Docs/OpenAPI aus, strikte Sicherheitsheader) | `development` |
| `CORS_ORIGINS` | Kommagetrennte erlaubte Origins (Produktion: explizit, keine Wildcards) | `https://whatmeme.duckdns.org` (production) |
| `ALLOWED_HOSTS` | Kommagetrennte erlaubte Host-Header (`TrustedHostMiddleware`) | `whatmeme.duckdns.org,localhost,127.0.0.1` (production) |
| `RATE_LIMIT_ENABLED` | Rate-Limits aktiv (`1`) oder aus (`0`, nur für lokale Tests) | `1` |
| `WIN_SCORE` | Punkte zum Sieg | `5` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access-Token-Gültigkeit | `60` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh-Token-Gültigkeit | `3650` |
| `DEV_CODE_RETURN` | `1` = Codes in API-Antwort (nur Tests!) | `0` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Legacy Google OAuth | leer |

> ⚠️ Ohne SMTP-Zugang können keine E-Mail-Codes versendet werden. In Produktion
> muss `SMTP_PASSWORD` gesetzt sein; `DEV_CODE_RETURN` bleibt `0`.

## 🛡️ Sicherheit & Härtung (Produktion)

### Backend
- `APP_ENV=production` deaktiviert Debug-Modus sowie `/docs`, `/redoc` und `/openapi.json`. Der Index verlinkt die Dokumentation nur im Debug-Modus.
- Explizite CORS-Allowlist (`CORS_ORIGINS`), `TrustedHostMiddleware` (`ALLOWED_HOSTS`) und Security-Header (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Resource-Policy`, CSP). Der `Server`-Header wird entfernt; HSTS setzt der Edge-Proxy.
- Request-Body-Limit: Anfragen über 3,2 MB werden mit `413` abgelehnt; Caddy begrenzt zusätzlich auf 5 MB. WebSocket-Nachrichten sind auf 64 KB begrenzt.
- Rate-Limits über Redis (mit In-Memory-Fallback): pro IP für Auth-/API-/Public-Endpunkte und WS-Handshakes, pro E-Mail für Login und Login-Code, zusätzlich max. 50 WS-Nachrichten pro 10 s. Überschreitungen liefern `429` mit `Retry-After`.
- WebSockets: Origin-Allowlist, Bindung an Token und Spieler-ID, Raumcode-Validierung (`4` Ziffern), Nachrichten- und Verbindungslimits.
- Keycloak: Brute-Force-Schutz im Realm (`failureFactor=10`, temporäre Sperren), Admin- und Master-Konsole sind über den Edge-Proxy nicht erreichbar (`403`).
- Container: Backend als Non-Root (`appuser`) mit `no-new-privileges`; Postgres, Redis und Keycloak sind nur intern im Docker-Netz erreichbar. Uvicorn läuft mit `--no-server-header`, `--ws-max-size 65536` sowie Ping-/Keepalive-Limits.
- Uploads: Avatare max. 2 MB, Base64-Dekodierung und strikte Bildvalidierung (JPEG/PNG/WebP).

### Server & Edge
- Extern sind nur die Ports 22 (SSH), 80 und 443 erreichbar. IPv4-Firewall mit Default-Reject und SSH-`recent`-Rate-Limit (max. 8 neue Verbindungen/60 s), IPv6 mit Default-Drop. Interne Dienste lauschen nur auf `127.0.0.1`.
- Caddy: TLS mit HTTP→HTTPS-Redirect, HSTS, Security-Header, CSP für `/app/*`, JSON-Access-Log (`0640`), Keycloak-Admin-/Master-Pfade `403`, Request-Body-Limit 5 MB.
- Fail2ban: `sshd` (5 Fehlversuche/10 min, 1 h Bann) und `caddy-auth` (15 Antworten mit 401/403/429 in 5 min auf Port 80/443, 1 h Bann). Ban-/Unban-Aktionen wurden getestet.
- SSH: nur Public-Key-Auth, `PermitRootLogin no`, `MaxAuthTries 3`, `AllowUsers ubuntu`, kein X11-/Agent-Forwarding, `LoginGraceTime 20`.
- Host: `unattended-upgrades` aktiv, `rpcbind` deaktiviert und masked, Sysctl-Härtung (SYN-Cookies, Redirect-/Source-Route-Schutz, `dmesg_restrict`, `kptr_restrict=2`, `ptrace_scope=1`, Protected Hardlinks/Symlinks/FIFOs).
- Secrets: `.env` mit Rechten `600` und starken Zufallswerten; `DEV_CODE_RETURN=0`.

### Tests
- `backend/tests/test_api.py` enthält `TestSecurityHardening` und `TestSecurityBodyLimit` (Security-Header, Trusted Host, CORS, `429` inkl. `Retry-After`, Docs aus, `413`).
- Produktions-Smoke-Test (Headless Mobile, 2 Spieler): Gast-Login, Profil, Session-Wiederherstellung, Sound-Toggle, Random Match mit Auto-Start, Match-Chat per Enter, Meme-Einreichung, Voting, Patt-Ergebnis und automatische Folgerunde – ohne CSP-, CORS- oder WebSocket-Fehler.
- Regression: `46` Backend-Tests und `21` Godot-Szenen-Tests bestanden.

## 🔌 API

### REST
```
GET  /health                    Status (DB, Redis, Keycloak, Version 10.0.0)
POST /api/auth/guest           {} → sofort spielbereites Gast-Konto (Rolle guest)
POST /api/auth/email-code/request {email} → sendet 6-stelligen Code, legt Konto bei Bedarf an
POST /api/auth/login-code      {email, code} → Keycloak-Tokens (Access + Refresh)
POST /api/auth/refresh         {refresh_token} → neue Keycloak-Tokens
POST /api/auth/logout          {refresh_token} → Keycloak-Sitzung + Redis-Eintrag löschen
POST /api/auth/verify-email    {token}
POST /api/auth/forgot-password {email}
POST /api/auth/reset-password  {token, new_password}
GET  /api/auth/google/url?port=8123      Google-Login starten (Legacy)
POST /api/auth/google/callback  {code, state, port}
GET  /api/users/me             (Bearer-Token)
GET  /api/users/me/stats       (Bearer-Token, aus PostgreSQL, in Redis gecacht)
PUT  /api/users/me/profile     {username, avatar_url} (eigenes oder eingebautes Avatar)
POST /api/users/me/avatar      {image_base64} → eigenes Profilbild (JPEG/PNG/WebP, max. 2 MB)
GET  /api/leaderboard          Bestenliste (PostgreSQL + Redis-Cache)
GET  /api/friends              (nur player/admin, Gäste erhalten 403)
POST /api/rooms                {max_players: 2-10, rounds_limit: 0|5|10|20} → 4-stelliger Code
POST /api/rooms/random         {max_players, rounds_limit} → Warteschlange/Gruppierung, Auto-Start bei voll
GET  /api/rooms/{code}
GET  /api/memes                Meme-Liste (124 Memes, nur öffentliche Felder, Redis-Cache)
GET  /api/captions             Textkarten (72 kuratierte Captions, Redis-Cache)
GET  /api/avatars              Avatar-Liste (Redis-Cache)
GET  /avatars/{id}.png         Avatare aus Redis/PostgreSQL (cachebar, auch user_{id}.png)
GET  /meme-images/{id}.png     Meme-Bilder aus Redis/PostgreSQL (cachebar)
```

Alle `/api/`- und `/health`-Antworten haben `Cache-Control: no-store, no-transform`;
Bilder unter `/meme-images/` und `/avatars/` sind `public, max-age=86400, immutable`.
Teilnehmer-Räume (`GET /api/rooms/{code}`) und laufende Spielaktionen sind nur für
Spieler im Raum zugänglich; Gäste haben keinen Zugriff auf Freunde/Chat/Einladungen.

### Legacy Google-Login (nicht mehr in der App-Oberfläche)

Die alten Backend-Endpunkte `/api/auth/google/*` existieren nur noch aus
Kompatibilitätsgründen (Mock-Modus ohne `GOOGLE_CLIENT_ID/SECRET`). Die App
nutzt ausschließlich **E-Mail-Code-Login** und **Gast-Login**.

### WebSocket: `/ws/{room_code}/{player_id}?token=JWT`

Die `player_id` im Pfad muss zur authentifizierten Token-ID passen (sonst Close 4403,
ohne Token Close 4401). Vor `join_room` wird kein Raumzustand gesendet. Neue Spieler
können nur einer Lobby beitreten; bestehende Spieler können jederzeit reconnecten.
Chat, `next_round` und Raum-Abfragen sind auf Teilnehmer beschränkt.

Client → Server:
```json
{"event": "join_room"}
{"event": "leave_room"}
{"event": "start_game"}                        (nur Host)
{"event": "submit_meme", "meme_id": 42}        (alle Spieler, einmal pro Runde)
{"event": "vote", "target_player_id": "7"}     (alle Spieler, nicht für sich selbst)
{"event": "next_round"}                        (Ergebnis überspringen, nur Teilnehmer)
{"event": "chat", "message": "..."}            (Match-Chat, nur Teilnehmer; Beleidigungen → ####)
```

Server → Client:
```json
{"event": "room_joined", "room": {...}}
{"event": "room_update", "room": {...}}
{"event": "player_left", "player_id": "...", "room": {...}}
{"event": "game_started", "room": {...}}
{"event": "round_started", "round": 1, "caption": "...", "memes": [...], "room": {...}}
{"event": "voting_started", "round": 1, "submissions": [...], "room": {...}}
{"event": "round_result", "round": 1, "winner_id": "...", "winner_ids": [...],
 "winner_name": "...", "winner_names": [...], "winners": [...],
 "meme_url": "...", "votes": {...}, "top_votes": 1,
 "is_tie": false, "is_full_tie": false, "points_awarded": 1,
 "scores": {...}, "is_final": false, "win_score": 5, "room": {...}}
{"event": "game_over", "winner_id": "...", "winner_ids": [...],
 "winner_name": "...", "winner_names": [...], "winners": [...],
 "is_tie": false, "top_score": 3, "scores": {...}, "win_score": 5, "room": {...}}
{"event": "error", "message": "..."}
```

`winner_id` ist bei Gleichstand leer (`""`); `winner_ids`/`winners` enthalten dann
alle Erstplatzierten. Es gibt keine `judge_*`-Felder mehr.

## 🧪 Tests

```bash
# Backend läuft auf Port 8001 (Testmodus):
DATABASE_URL="...localhost:5432..." REDIS_URL="redis://localhost:6379/0" \
WIN_SCORE=2 DEV_CODE_RETURN=1 python3 -m uvicorn backend:app --port 8001

# Unit-Tests (Spielregeln v10, ohne DB/Redis/Netzwerk):
python3 -m unittest backend/tests/test_game_logic.py -v

# API-Tests (FastAPI TestClient, gemockter Store):
python3 -m pytest backend/tests/test_api.py -q

# Godot E2E-Test (im godot-client Ordner, inkl. Gast-Login):
WM_API_BASE=http://localhost:8001 godot --headless -s res://tests/test_e2e.gd

# Gast-Modus E2E-Test (3 Gäste spielen ein komplettes Spiel inkl. Cache/WS-Schutz):
WM_API_BASE=http://localhost:8001 python3 tests/test_guest_e2e.py
```

Der Gast-E2E-Test spielt zwei Runden: Runde 1 endet im vollen Patt (alle +1),
Runde 2 mit eindeutigem Sieger. Geprüft werden außerdem 124 Memes, `v=10`-URLs,
kuratierte Kategorien, der Chat-Filter (`Idiot` → `#####`), Random-Match-Gruppierung
mit Auto-Start, Avatar-Upload, Cache-Header, WS-Identitätsprüfung und Teilnehmer-Schutz.

## 🎮 Spielablauf (Server-Logik v10)

1. **Lobby**: Host erstellt Raum (REST, `max_players` 2-10 und `rounds_limit`).
   Random Match (`POST /api/rooms/random`) wartet mit exakt gleichen Einstellungen
   und startet automatisch, sobald die Spielerzahl erreicht ist.
2. **Runde**: Kuratierte Kategorie → zugespitzte Caption + 6 passende Memes aus
   derselben Kategorie; **alle Spieler** sind Einsender und Wähler (kein Richter)
3. **Einsendung**: Jeder Spieler wählt genau ein Meme aus den 6 Vorlagen
4. **Voting**: Sobald alle eingesendet haben, stimmen alle für eine fremde
   Einsendung ab (eigene Stimme wird abgelehnt)
5. **Ergebnis**:
   - Eindeutig meiste Stimmen → diese Person bekommt +1 Punkt
   - Gleichstand an der Spitze (Teil-Patt) → alle Erstplatzierten bekommen +1
   - Volles Patt (alle gleichauf) → alle Spieler bekommen +1
6. **Spielende**:
   - `rounds_limit > 0`: nach N Runden; bei Punktgleichheit an der Spitze teilen
     sich alle Bestplatzierten den Sieg
   - `rounds_limit = 0` (unbegrenzt): sobald jemand `WIN_SCORE` (5) Punkte erreicht
7. **Game-Over**: Sieger (ggf. mehrere) + Endstand + Spielhistorie wird gespeichert
8. **Chat**: Match- und Freundschafts-Chat laufen durch `filter_insults`:
   nur Beleidigungen werden durch `#` in gleicher Länge ersetzt, freche Sprüche
   bleiben unverändert. Profilbild-Uploads werden clientseitig auf 512×512 JPEG
   zugeschnitten, vom Backend validiert (max. 2 MB) und dauerhaft gespeichert.

> ⚠️ Wichtig: Alle Raum-Änderungen laufen über per-Raum-`asyncio.Lock`s
> (verhindert Lost-Update-Races bei gleichzeitigem Beitreten).
