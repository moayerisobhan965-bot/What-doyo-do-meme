"""
API Tests (v10)
Testet die REST API Endpunkte ohne echte Datenbank/Redis (Store wird gemockt).
"""
import importlib.util
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

_spec = importlib.util.spec_from_file_location("whatmeme_backend", BACKEND_DIR / "backend.py")
backend = importlib.util.module_from_spec(_spec)
sys.modules["whatmeme_backend"] = backend
_spec.loader.exec_module(backend)

client = TestClient(backend.app)


class _FakeStore:
    def __init__(self):
        self.data = {}

    async def get_json(self, key):
        return self.data.get(key)

    async def set_json(self, key, value, ttl=3600):
        self.data[key] = value


class TestHealthCheck:
    """Testet Health Check Endpoint"""

    def test_health_check(self):
        """Gesundheitscheck sollte 200 zurückgeben"""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] in ("healthy", "degraded")
        assert data["app"] == "What Meme"
        assert data["version"] == "10.0.0"
        assert "database" in data
        assert "redis" in data
        cc = response.headers.get("cache-control", "").lower()
        assert "no-store" in cc and "no-transform" in cc


class TestAuthEndpoints:
    """Testet Auth-Endpunkte (Validierung vor DB-Zugriff)"""

    def test_register_missing_fields(self):
        """Registrierung ohne E-Mail sollte 422 zurückgeben"""
        response = client.post("/api/auth/register", json={
            "username": "testuser",
            "password": "password123"
        })
        assert response.status_code == 422

    def test_register_invalid_email(self):
        """Registrierung mit ungültiger E-Mail sollte 400 zurückgeben"""
        response = client.post("/api/auth/register", json={
            "email": "invalid-email",
            "username": "testuser",
            "password": "password123"
        })
        assert response.status_code == 400
        assert "E-Mail" in response.json()["detail"]

    def test_register_invalid_password(self):
        """Registrierung mit zu kurzem Passwort sollte 422 zurückgeben"""
        response = client.post("/api/auth/register", json={
            "email": "test@example.com",
            "username": "testuser",
            "password": "short"
        })
        assert response.status_code == 422

    def test_register_invalid_username(self):
        """Registrierung mit ungültigem Username sollte 422 zurückgeben"""
        response = client.post("/api/auth/register", json={
            "email": "test@example.com",
            "username": "ab",
            "password": "password123"
        })
        assert response.status_code == 422

    def test_email_code_invalid_email(self):
        response = client.post("/api/auth/email-code/request", json={"email": "kaputt"})
        assert response.status_code == 400

    def test_login_code_invalid_email(self):
        response = client.post("/api/auth/login-code",
                               json={"email": "kaputt", "code": "123456"})
        assert response.status_code == 400


class TestGameEndpoints:
    """Testet Game-Endpunkte"""

    def test_memes_data_124_real_templates(self):
        """124 echte Memes mit öffentlichen Feldern und v=10-URLs"""
        data = backend._public_memes()
        assert isinstance(data, list)
        assert len(data) == 124
        assert len(backend.MEME_BY_ID) == 124
        for m in data:
            assert set(m.keys()) == {"id", "url", "width", "height", "name"}
            assert m["url"] == f"/meme-images/{m['id']}.png?v=10"
            assert "file" not in m and "source" not in m

    def test_public_memes_route(self, monkeypatch):
        """GET /api/memes liefert die 124 Memes aus dem Cache/Store"""
        fake = _FakeStore()
        monkeypatch.setattr(backend, "store", fake)
        response = client.get("/api/memes")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 124
        assert data[0]["url"].endswith(".png?v=10")
        assert set(data[0].keys()) == {"id", "url", "width", "height", "name"}
        cc = response.headers.get("cache-control", "").lower()
        assert "no-store" in cc and "no-transform" in cc
        # Zweiter Aufruf kommt aus dem Fake-Cache
        assert "public:memes" in fake.data

    def test_captions_route(self, monkeypatch):
        fake = _FakeStore()
        monkeypatch.setattr(backend, "store", fake)
        response = client.get("/api/captions")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list) and len(data) > 0
        assert "id" in data[0] and "text" in data[0]

    def test_meme_image_bytes_are_real_jpeg(self):
        for mid in (1, 45, 100, 124):
            data = backend.get_meme_bytes(mid)
            assert data[:2] == b"\xff\xd8"
            assert len(data) > 1000
            assert backend.get_meme_content_type(mid) == "image/jpeg"
        assert backend.MEMES[44]["id"] == 45 and backend.MEMES[123]["id"] == 124

    def test_curated_caption_bank_and_meme_categories(self):
        """v10: 6 Kategorien mit Captions und genug passenden Memes"""
        assert len(backend.CAPTION_BANK) == 6
        total_captions = 0
        for cat, texts in backend.CAPTION_BANK.items():
            assert len(texts) >= 10, cat
            total_captions += len(texts)
            tagged = [m for m in backend.MEMES if cat in m.get("categories", [])]
            assert len(tagged) >= 6, (cat, len(tagged))
        assert total_captions == len(backend.CAPTIONS) == 72

    def test_filter_insults_only_replace_insults_with_hash_length(self):
        """Beleidigungen werden zu '#' in exakt gleicher Länge; freche Sprüche bleiben."""
        cases = [
            ("Du bist ein Idiot, aber echt witzig!", "Du bist ein #####, aber echt witzig!"),
            ("Hurensohn!!!", "#########!!!"),
            ("Alter, du bist so dumm und blöd!", "Alter, du bist so #### und ####!"),
            ("Bruh, dein Meme ist echt fresh 😂🔥", "Bruh, dein Meme ist echt fresh 😂🔥"),
        ]
        for raw, expected in cases:
            got = backend.filter_insults(raw)
            assert got == expected, (raw, got)
            assert len(got) == len(raw), (raw, got)

    def test_decode_avatar_upload_validation(self):
        import base64
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
        raw, ctype = backend._decode_avatar_upload("data:image/png;base64," + base64.b64encode(png).decode())
        assert raw == png and ctype == "image/png"
        jpg = b"\xff\xd8\xff\xe0" + b"1" * 32
        raw, ctype = backend._decode_avatar_upload(base64.b64encode(jpg).decode())
        assert raw == jpg and ctype == "image/jpeg"
        for bad in ("", "not base64!!!", base64.b64encode(b"GIF89a" + b"x" * 20).decode()):
            try:
                backend._decode_avatar_upload(bad)
                raise AssertionError("ungültiges Bild muss fehlschlagen")
            except ValueError:
                pass

    def test_avatar_upload_requires_auth(self):
        response = client.post("/api/users/me/avatar", json={"image_base64": "abc"})
        assert response.status_code == 401

    def test_random_match_requires_auth(self):
        response = client.post("/api/rooms/random", json={"max_players": 4, "rounds_limit": 0})
        assert response.status_code == 401

    def test_create_room(self):
        """Raum erstellen sollte 401 zurückgeben (nicht authentifiziert)"""
        response = client.post("/api/rooms", json={"max_players": 10})
        assert response.status_code == 401
        cc = response.headers.get("cache-control", "").lower()
        assert "no-store" in cc and "no-transform" in cc

    def test_get_rooms(self):
        """Räume abfragen sollte 401 zurückgeben (nicht authentifiziert)"""
        response = client.get("/api/rooms/1234")
        assert response.status_code == 401

    def test_health_version(self):
        response = client.get("/health")
        assert response.json()["version"] == backend.settings.VERSION == "10.0.0"


class TestUtcHelpers:
    """Login-Codes/Verifizierung müssen unabhängig von der Server-Zeitzone funktionieren."""

    def test_utc_now_is_aware(self):
        now = backend._utcnow()
        assert now.tzinfo is not None
        assert now.utcoffset().total_seconds() == 0

    def test_expiry_checks(self):
        from datetime import timedelta

        assert backend._is_expired(None) is True
        assert backend._is_expired(backend._utcnow() - timedelta(seconds=1)) is True
        assert backend._is_expired(backend._utcnow() + timedelta(minutes=5)) is False
        naive_future = (backend._utcnow() + timedelta(minutes=5)).replace(tzinfo=None)
        naive_past = (backend._utcnow() - timedelta(minutes=5)).replace(tzinfo=None)
        assert backend._is_expired(naive_future) is False
        assert backend._is_expired(naive_past) is True


class TestUserEndpoints:
    """Testet User-Endpunkte"""

    def test_get_user_me(self):
        """Eigene Daten abfragen sollte 401 zurückgeben (nicht authentifiziert)"""
        response = client.get("/api/users/me")
        assert response.status_code == 401

    def test_update_user(self):
        """Profil aktualisieren sollte 401 zurückgeben (nicht authentifiziert)"""
        response = client.put("/api/users/me/profile", json={"username": "newname"})
        assert response.status_code == 401

    def test_get_user_stats(self):
        """Statistiken abfragen sollte 401 zurückgeben (nicht authentifiziert)"""
        response = client.get("/api/users/me/stats")
        assert response.status_code == 401

    def test_friends_forbidden_without_token(self):
        response = client.get("/api/friends")
        assert response.status_code == 401


class TestSecurityHardening:
    """Tests für Security-Header, Trusted Hosts, CORS und Rate-Limits."""

    def test_security_headers_present(self):
        response = client.get("/health", headers={"X-Forwarded-For": "198.51.100.7"})
        assert response.status_code == 200
        assert response.headers.get("x-content-type-options") == "nosniff"
        assert response.headers.get("x-frame-options") == "DENY"
        assert response.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert "geolocation=()" in response.headers.get("permissions-policy", "")
        assert response.headers.get("cross-origin-resource-policy") == "same-origin"

    def test_untrusted_host_rejected(self):
        response = client.get("/health", headers={"Host": "evil.example"})
        assert response.status_code == 400

    def test_cors_only_allows_configured_origin(self):
        evil = client.options("/api/rooms", headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization",
        })
        assert "access-control-allow-origin" not in evil.headers
        good = client.options("/api/rooms", headers={
            "Origin": "https://whatmeme.duckdns.org",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization",
        })
        assert good.status_code == 200
        assert good.headers.get("access-control-allow-origin") == "https://whatmeme.duckdns.org"
        assert good.headers.get("access-control-allow-credentials") == "true"

    def test_login_rate_limit_returns_429(self, monkeypatch):
        fake = _FakeStore()
        monkeypatch.setattr(backend, "store", fake)
        backend.rate_limiter.reset_local()
        headers = {"X-Forwarded-For": "203.0.113.55"}
        codes = []
        for _ in range(31):
            response = client.post("/api/auth/login",
                                   json={"email": "invalid", "password": "x"},
                                   headers=headers)
            codes.append(response.status_code)
        assert codes[0] == 400
        assert codes[-1] == 429
        assert 429 not in codes[:30]
        blocked = client.post("/api/auth/login", json={"email": "invalid", "password": "x"},
                              headers=headers)
        assert blocked.status_code == 429
        assert int(blocked.headers.get("retry-after", "0")) >= 1
        assert blocked.headers.get("x-content-type-options") == "nosniff"
        assert blocked.headers.get("cache-control") == "no-store"
        backend.rate_limiter.reset_local()

    def test_production_hides_docs_and_openapi(self):
        import os
        import subprocess
        code = (
            "import sys; sys.path.insert(0, '.'); import backend; "
            "print('CFG', backend.app.docs_url, backend.app.redoc_url, "
            "backend.app.openapi_url, '|', ','.join(backend.settings.CORS_ORIGINS))"
        )
        env = os.environ.copy()
        env["APP_ENV"] = "production"
        env["KEYCLOAK_ENABLED"] = "0"
        env.pop("CORS_ORIGINS", None)
        out = subprocess.check_output(
            [sys.executable, "-c", code], cwd=str(BACKEND_DIR), env=env, text=True, timeout=60
        )
        line = [l for l in out.splitlines() if l.startswith("CFG")][-1]
        assert line == "CFG None None None | https://whatmeme.duckdns.org", line


class TestSecurityBodyLimit:
    def test_oversized_request_body_rejected_with_413(self):
        big = b'{"x":"' + b"a" * 3_200_010 + b'"}'
        response = client.post("/api/auth/login", content=big,
                               headers={"Content-Type": "application/json",
                                        "X-Forwarded-For": "198.51.100.88"})
        assert response.status_code == 413
        assert response.headers.get("x-content-type-options") == "nosniff"
        assert response.headers.get("cache-control") == "no-store"
