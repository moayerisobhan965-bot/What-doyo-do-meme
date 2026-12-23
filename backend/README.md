# 🎮 What Meme - Backend

Multiplayer-Meme-Spiel Backend - **alles in einer Datei**: `backend.py`
(FastAPI + PostgreSQL + Redis + Keycloak + WebSockets)

## ✨ Features

### 🔐 Nutzer-Konten & Auth (Keycloak)
- ✅ **Keycloak 26** (Docker) übernimmt Authentication + Authorization (OIDC, RS256-Tokens, Rollen `player`, `guest`, `admin`)
- ✅ E-Mail-Code-Login (6-stelliger Code per SMTP) + Gast-Login
- ✅ Dauerhaft angemeldet dank Keycloak-Refresh-Tokens bis zum expliziten Logout (`/api/auth/logout`)
- ✅ Profil + Statistiken (Spiele, Siege, Siegquote)
- ✅ **Gast-Modus**: `POST /api/auth/guest` erstellt sofort ein spielbereites Konto
  (`GastXXXXXX@guest.local`, verifiziert, Rolle `guest`, kein Passwort nötig)
- ✅ Gäste dürfen nur Match-Chat – keine Freunde, Freundschaftschats oder Einladungen
- ✅ Alte lokale HS256-Tokens (v6-Sessions) werden für die Migration weiter akzeptiert

### 🗄️ Daten & Caching (Docker)
- ✅ **PostgreSQL**: Nutzer (`users`), Spielstände (`game_history`) und Bilder (`images`, Avatare + Memes) dauerhaft in Docker-Volumes
- ✅ **Redis**: Raum-States, Profile, Freundeslisten, Statistiken, Leaderboard, öffentliche Listen, Bild-Cache, Refresh-Token-Zuordnung und Login-Cooldowns
- ✅ **Keycloak-DB**: eigene PostgreSQL-Instanz für Keycloak

### 🎮 Spiel-Features (kompletter Spielfluss)
- ✅ Räume erstellen/beitreten (4-stelliger Code)
- ✅ 2-10 Spieler pro Raum
- ✅ Echtzeit-Kommunikation (WebSockets)
- ✅ Runden: Richter zieht Caption → Spieler wählen Meme → Voting → Punkte
- ✅ 5 Punkte = Sieg (konfigurierbar über `WIN_SCORE`)
- ✅ Automatischer Rundenfortschritt
- ✅ Spielhistorie wird gespeichert
- ✅ Meme-Bilder nutzen **echte Meme-Vorlagen** (44 JPEGs in `backend/meme_images/`, ausgeliefert über `/meme-images/{id}.png`) und werden in PostgreSQL gespeichert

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
Avatare und die 44 echten Meme-Bilder aus `meme_images/` werden beim ersten Start
(und bei Aktualisierungen) in die Tabelle `images` geschrieben.
Meme-Vorlagen: Imgflip (`https://imgflip.com`) – siehe `backend/meme_images/manifest.json`.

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
| `WIN_SCORE` | Punkte zum Sieg | `5` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access-Token-Gültigkeit | `60` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh-Token-Gültigkeit | `3650` |
| `DEV_CODE_RETURN` | `1` = Codes in API-Antwort (nur Tests!) | `0` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Legacy Google OAuth | leer |

> ⚠️ Ohne SMTP-Zugang können keine E-Mail-Codes versendet werden. In Produktion
> muss `SMTP_PASSWORD` gesetzt sein; `DEV_CODE_RETURN` bleibt `0`.

## 🔌 API

### REST
```
GET  /health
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
GET  /api/leaderboard          Bestenliste (PostgreSQL + Redis-Cache)
GET  /api/friends              (nur player/admin, Gäste erhalten 403)
POST /api/rooms                {max_players: 2-10, rounds_limit: 0|5|10|20} → 4-stelliger Code
GET  /api/rooms/{code}
GET  /api/memes                Meme-Liste (mit Namen, Redis-Cache)
GET  /api/captions             Textkarten (Redis-Cache)
GET  /api/avatars              Avatar-Liste (Redis-Cache)
GET  /avatars/{id}.png         Avatare aus Redis/PostgreSQL
GET  /meme-images/{id}.png     Meme-Bilder aus Redis/PostgreSQL
```

### 🔵 Google-Login (Ablauf)

1. Client ruft `GET /api/auth/google/url?port=8123` → bekommt URL + State
2. Client startet lokalen Mini-Server auf `127.0.0.1:8123` und öffnet die URL im Browser
3. Google leitet den Browser auf `http://127.0.0.1:8123/?code=...&state=...` um
4. Client fängt den Redirect ab und schickt `POST /api/auth/google/callback`
5. Backend tauscht den Code gegen Google-Tokens (Server-seitig, sicher),
   verifiziert das ID-Token mit Googles Zertifikaten → Login oder Konto-Erstellung

Ohne `GOOGLE_CLIENT_ID/SECRET` läuft der **Mock-Modus** (der "Code" = E-Mail, nur für Tests).

### WebSocket: `/ws/{room_code}/{player_id}?token=JWT`

Client → Server:
```json
{"event": "join_room"}
{"event": "leave_room"}
{"event": "start_game"}                        (nur Host)
{"event": "submit_meme", "meme_id": 42}
{"event": "vote", "target_player_id": "7"}
{"event": "next_round"}                        (Ergebnis überspringen)
```

Server → Client:
```json
{"event": "room_state", "room": {...}}
{"event": "room_joined", "room": {...}}
{"event": "player_left", "player_id": "...", "room": {...}}
{"event": "game_started", "room": {...}}
{"event": "round_started", "round": 1, "caption": "...", "memes": [...], "judge_id": "...", "room": {...}}
{"event": "voting_started", "submissions": [...], "room": {...}}
{"event": "round_result", "winner_id": "...", "winner_name": "...", "scores": {...}, "room": {...}}
{"event": "game_over", "winner_id": "...", "winner_name": "...", "scores": {...}, "room": {...}}
{"event": "error", "message": "..."}
```

## 🧪 Tests

```bash
# Backend läuft auf Port 8001 (Testmodus):
DATABASE_URL="...localhost:5432..." REDIS_URL="redis://localhost:6379/0" \
WIN_SCORE=2 DEV_CODE_RETURN=1 python3 -m uvicorn backend:app --port 8001

# Godot E2E-Test (im godot-client Ordner, inkl. Gast-Login):
WM_API_BASE=http://localhost:8001 godot --headless -s res://tests/test_e2e.gd

# Gast-Modus E2E-Test (3 Gäste spielen ein komplettes Spiel):
WM_API_BASE=http://localhost:8001 python3 tests/test_guest_e2e.py
```

Der E2E-Test spielt ein komplettes Spiel mit 3 Spielern durch
(Registrierung → Verifizierung → Login → Gast-Login → Raum → Runden → Spielende).

## 🎮 Spielablauf (Server-Logik)

1. **Lobby**: Host erstellt Raum (REST, mit `max_players` 2-10 und `rounds_limit`)
2. **Runde**: Richter rotiert, zieht zufällige Caption, 6 zufällige Memes
3. **Einsendung**: Alle außer Richter wählen ein Meme
4. **Voting**: Alle stimmen ab (nicht für sich selbst)
5. **Ergebnis**: Sieger bekommt 1 Punkt → nächste Runde nach 6s
6. **Spielende**:
   - `rounds_limit > 0`: nach N Runden gewinnt die höchste Punktzahl
   - `rounds_limit = 0` (unbegrenzt): der erste mit `WIN_SCORE` (5) Punkten gewinnt
7. **Game-Over**: Sieger + Endstand + Spielhistorie wird gespeichert

> ⚠️ Wichtig: Alle Raum-Änderungen laufen über per-Raum-`asyncio.Lock`s
> (verhindert Lost-Update-Races bei gleichzeitigem Beitreten).
