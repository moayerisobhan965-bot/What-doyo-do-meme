"""
What Meme Backend - Vollständiges Backend in einer Datei
FastAPI + WebSockets + E-Mail System wie bei GitHub/Google
GEFIXT - funktioniert mit Godot 4.7 Client, Web und Mobile
"""
import base64
import hashlib
import ipaddress
import json
import os
import random
import time
import asyncio
import secrets
import re
import struct
import zlib
import unicodedata
import urllib.parse
from email.message import EmailMessage
from email.utils import formataddr
import bcrypt
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, LargeBinary, func, select, delete, text, or_, and_
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from jose import JWTError, jwt
from cryptography.fernet import Fernet, InvalidToken
import aiohttp
import aiosmtplib
from redis import asyncio as aioredis

# ===== CONFIGURATION =====
class Settings:
    APP_NAME = "What Meme"
    APP_ENV = os.getenv("APP_ENV", "development")
    DEBUG = APP_ENV != "production"
    VERSION = "10.0.0"
    HOST = "0.0.0.0"
    PORT = int(os.getenv("PORT", "8000"))
    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgrespassword@localhost:5432/whatmeme"
    )
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change_this_to_a_very_long_random_string")
    JWT_ALGORITHM = "HS256"
    # Access-Token nur noch kurzlebig; die dauerhafte Anmeldung läuft über
    # Keycloak-Refresh-Tokens, bis der Nutzer auf "Abmelden" drückt.
    ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "3650"))
    # ===== KEYCLOAK (Authentication + Authorization) =====
    KEYCLOAK_ENABLED = os.getenv("KEYCLOAK_ENABLED", "1") == "1"
    KEYCLOAK_URL = os.getenv("KEYCLOAK_URL", "http://keycloak:8080/keycloak").rstrip("/")
    KEYCLOAK_PUBLIC_URL = os.getenv("KEYCLOAK_PUBLIC_URL", "https://whatmeme.duckdns.org/keycloak").rstrip("/")
    KEYCLOAK_REALM = os.getenv("KEYCLOAK_REALM", "whatmeme")
    KEYCLOAK_CLIENT_ID = os.getenv("KEYCLOAK_CLIENT_ID", "whatmeme-backend")
    KEYCLOAK_CLIENT_SECRET = os.getenv("KEYCLOAK_CLIENT_SECRET", "")
    KEYCLOAK_ADMIN_USERNAME = os.getenv("KEYCLOAK_ADMIN_USERNAME", "admin")
    KEYCLOAK_ADMIN_PASSWORD = os.getenv("KEYCLOAK_ADMIN_PASSWORD", "")
    KEYCLOAK_ISSUER = os.getenv(
        "KEYCLOAK_ISSUER",
        f"{KEYCLOAK_PUBLIC_URL}/realms/{KEYCLOAK_REALM}",
    )
    # E-Mail: Gmail/anderer SMTP-Server ODER Resend HTTP-API
    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")  # SMTP-Passwort / Gmail-App-Passwort
    SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
    SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "What Meme")
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
    LOGIN_CODE_EXPIRE_MINUTES = int(os.getenv("LOGIN_CODE_EXPIRE_MINUTES", "15"))
    MAX_PLAYERS_PER_ROOM = 10
    MIN_PLAYERS_TO_START = 2
    WIN_SCORE = int(os.getenv("WIN_SCORE", "5"))
    # Nur für Tests: Verifizierungs-Codes in der API-Antwort zurückgeben (NIE in Produktion setzen!)
    DEV_CODE_RETURN = os.getenv("DEV_CODE_RETURN", "0") == "1"
    # Google OAuth (Google Cloud Console → OAuth-Client "Web"/"Desktop" erstellen)
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
    # Ziel-URL nach dem Web-Google-Login (Fragment mit Tokens wird angehängt)
    PUBLIC_APP_URL = os.getenv("PUBLIC_APP_URL", "https://python-sig-cove-departmental.trycloudflare.com/app/")
    # Sicherheit: CORS/Trusted-Hosts sind in Produktion explizit (keine Wildcards).
    CORS_ORIGINS_RAW = os.getenv(
        "CORS_ORIGINS",
        "https://whatmeme.duckdns.org" if APP_ENV == "production" else
        "https://whatmeme.duckdns.org,http://localhost:8000,http://127.0.0.1:8000",
    )
    ALLOWED_HOSTS_RAW = os.getenv(
        "ALLOWED_HOSTS",
        "whatmeme.duckdns.org,localhost,127.0.0.1" if APP_ENV == "production" else
        "whatmeme.duckdns.org,localhost,127.0.0.1,testserver",
    )
    RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "1") == "1"

settings = Settings()
settings.CORS_ORIGINS = [o.strip().rstrip("/") for o in settings.CORS_ORIGINS_RAW.split(",") if o.strip()]
settings.ALLOWED_HOSTS = [h.strip() for h in settings.ALLOWED_HOSTS_RAW.split(",") if h.strip()]

# ===== DATABASE =====
Base = declarative_base()
engine = create_async_engine(settings.DATABASE_URL, echo=False, pool_size=20, max_overflow=40)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

# ===== MODELS =====
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    username = Column(String(50), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    keycloak_id = Column(String(64), unique=True, index=True, nullable=True)
    keycloak_password_enc = Column(Text, nullable=True)
    is_verified = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    avatar_url = Column(String(500), nullable=True)
    profile_completed = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

class EmailVerification(Base):
    __tablename__ = "email_verifications"
    id = Column(Integer, primary_key=True, index=True)
    token = Column(String(10), unique=True, index=True, nullable=False)  # 6-stelliger Code
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class PasswordReset(Base):
    __tablename__ = "password_resets"
    id = Column(Integer, primary_key=True, index=True)
    token = Column(String(10), unique=True, index=True, nullable=False)  # 6-stelliger Code
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class GameHistory(Base):
    __tablename__ = "game_history"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    room_code = Column(String(10), nullable=False, index=True)
    score = Column(Integer, nullable=False)
    won = Column(Boolean, nullable=False)
    total_players = Column(Integer, nullable=False)
    played_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class FriendRequest(Base):
    __tablename__ = "friend_requests"
    id = Column(Integer, primary_key=True, index=True)
    from_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    to_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    status = Column(String(20), default="pending", nullable=False)  # pending / accepted / declined
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id = Column(Integer, primary_key=True, index=True)
    conversation_key = Column(String(120), nullable=False, index=True)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    text = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class RoomInvite(Base):
    __tablename__ = "room_invites"
    id = Column(Integer, primary_key=True, index=True)
    from_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    to_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    room_code = Column(String(10), nullable=False)
    status = Column(String(20), default="pending", nullable=False)  # pending / accepted / declined
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class ImageAsset(Base):
    """Bilder (Avatare + Meme-Karten) dauerhaft in PostgreSQL."""
    __tablename__ = "images"
    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(120), unique=True, index=True, nullable=False)  # avatar:<id> / meme:<id>
    kind = Column(String(30), nullable=False, index=True)              # avatar / meme
    name = Column(String(255), nullable=True)
    content_type = Column(String(64), nullable=False, default="image/png")
    data = Column(LargeBinary, nullable=False)
    sha256 = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

# ===== PASSWORD HASHING (bcrypt direkt - stabil mit Python 3.14) =====
def hash_password(password: str) -> str:
    pw = password.encode("utf-8")[:72]  # bcrypt Limit: 72 Bytes
    return bcrypt.hashpw(pw, bcrypt.gensalt()).decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        pw = plain_password.encode("utf-8")[:72]
        return bcrypt.checkpw(pw, hashed_password.encode("utf-8"))
    except Exception:
        return False

# ===== ZEIT (immer UTC, zeitzonen-sicher für PostgreSQL timestamptz) =====
def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

def _is_expired(value: Optional[datetime]) -> bool:
    if value is None:
        return True
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value <= _utcnow()

# ===== JWT =====
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = _utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

def create_refresh_token(data: dict) -> str:
    to_encode = data.copy()
    expire = _utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None

# ===== VERSCHLÜSSELUNG FÜR INTERNE KEYCLOAK-PASSWÖRTER =====
# Pro Nutzer wird in Keycloak ein zufälliges internes Passwort gesetzt, mit dem
# das Backend über den Direct-Grant-Flow echte Keycloak-Tokens ausstellt. Das
# Klartext-Passwort wird nicht gespeichert, sondern AES-verschlüsselt (Fernet).
def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(
        hashlib.sha256(("whatmeme-keycloak:" + settings.JWT_SECRET_KEY).encode("utf-8")).digest()
    )
    return Fernet(key)

def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")

def decrypt_secret(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, Exception):
        return None

# ===== EMAIL SERVICE (Gmail/ SMTP oder Resend API) =====
class EmailService:
    def __init__(self):
        self.host = settings.SMTP_HOST.strip()
        self.port = settings.SMTP_PORT
        self.username = settings.SMTP_USER.strip()
        self.password = settings.SMTP_PASSWORD.strip()
        self.from_email = settings.SMTP_FROM.strip() or self.username
        self.from_name = settings.SMTP_FROM_NAME
        self.resend_api_key = settings.RESEND_API_KEY.strip()
        self.base_url = "https://api.resend.com/emails"

    def _placeholder(self, value: str) -> bool:
        return (not value) or value.startswith("your_") or value in ("change_me", "changeme")

    def _resend_configured(self) -> bool:
        return not self._placeholder(self.resend_api_key) and not self._placeholder(self.from_email)

    def _smtp_configured(self) -> bool:
        return (
            bool(self.host)
            and not self._placeholder(self.username)
            and not self._placeholder(self.password)
            and not self._placeholder(self.from_email)
        )

    def email_configured(self) -> bool:
        return self._resend_configured() or self._smtp_configured()

    async def _send_via_resend(self, to_email: str, subject: str, html_content: str) -> bool:
        payload = {
            "from": f"{self.from_name} <{self.from_email}>",
            "to": [to_email],
            "subject": subject,
            "html": html_content,
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.base_url,
                    json=payload,
                    headers={"Authorization": f"Bearer {self.resend_api_key}", "Content-Type": "application/json"},
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as response:
                    if response.status in (200, 202):
                        print(f"✅ E-Mail gesendet (Resend): {to_email} - {subject}")
                        return True
                    print(f"❌ E-Mail Fehler (Resend) {response.status}: {await response.text()}")
                    return False
        except Exception as e:
            print(f"❌ E-Mail Versand fehlgeschlagen (Resend): {e}")
            return False

    async def _send_via_smtp(
        self,
        to_email: str,
        subject: str,
        html_content: str,
        username_override: Optional[str] = None,
        password_override: Optional[str] = None,
        from_email_override: Optional[str] = None,
    ) -> bool:
        plain_content = re.sub(r"<[^>]+>", " ", html_content)
        plain_content = re.sub(r"\s+", " ", plain_content).strip()
        username = username_override or self.username
        password = password_override or self.password
        from_email = from_email_override or self.from_email
        message = EmailMessage()
        message["From"] = formataddr((self.from_name, from_email))
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(plain_content)
        message.add_alternative(html_content, subtype="html")

        use_tls = self.port == 465
        start_tls = self.port in (587, 2525)
        try:
            await aiosmtplib.send(
                message,
                hostname=self.host,
                port=self.port,
                username=username,
                password=password,
                use_tls=use_tls,
                start_tls=start_tls,
                timeout=20,
            )
            print(f"✅ E-Mail gesendet (SMTP): {to_email} - {subject}")
            return True
        except Exception as e:
            print(f"❌ E-Mail Versand fehlgeschlagen (SMTP {self.host}:{self.port}): {e}")
            return False

    async def send_email(
        self,
        to_email: str,
        subject: str,
        html_content: str,
        email_password_override: Optional[str] = None,
    ) -> bool:
        if self._resend_configured():
            return await self._send_via_resend(to_email, subject, html_content)
        if self._smtp_configured():
            return await self._send_via_smtp(to_email, subject, html_content)
        if email_password_override:
            # Einmalige Nutzung des vom Nutzer eingegebenen E-Mail-Passworts
            # (wird nicht gespeichert) für den Versand an genau diese Adresse.
            return await self._send_via_smtp(
                to_email,
                subject,
                html_content,
                username_override=to_email,
                password_override=email_password_override,
                from_email_override=to_email,
            )

        print(f"⚠️  Kein E-Mail-Zugang konfiguriert. E-Mail an {to_email} übersprungen (Entwicklungsmodus).")
        # Im Entwicklungsmodus mit DEV_CODE_RETURN bleibt der Code in der API nutzbar.
        return bool(settings.DEV_CODE_RETURN)

    async def verify_email_password(self, email: str, password: str) -> bool:
        """Prüft ein E-Mail-Passwort per SMTP-Login (ohne es zu speichern)."""
        if not email or not password:
            return False
        host = self.host or "smtp.gmail.com"
        port = self.port or 587
        use_tls = port == 465
        start_tls = port in (587, 2525)
        client = aiosmtplib.SMTP(
            hostname=host,
            port=port,
            use_tls=use_tls,
            start_tls=start_tls,
            timeout=8,
        )
        try:
            await client.connect()
            await client.login(email, password)
            await client.quit()
            return True
        except Exception:
            try:
                await client.quit()
            except Exception:
                pass
            return False

    async def send_verification_email(self, to_email: str, username: str, code: str) -> bool:
        html = f"""
        <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px">
            <h1 style="color:#4CAF50">✅ E-Mail verifizieren</h1>
            <p>Hallo {username},</p>
            <p>Vielen Dank für die Registrierung bei <strong>What Meme</strong>!</p>
            <p><strong>Dein Verifizierungs-Code:</strong></p>
            <p style="font-size:32px;font-weight:bold;color:#4CAF50;letter-spacing:5px">{code}</p>
            <p style="font-size:14px;color:#666">Der Code ist 24 Stunden gültig.</p>
        </div>"""
        return await self.send_email(to_email, "Verifizierungs-Code für What Meme", html)

    async def send_login_code_email(
        self, to_email: str, username: str, code: str, email_password_override: Optional[str] = None
    ) -> bool:
        minutes = settings.LOGIN_CODE_EXPIRE_MINUTES
        html = f"""
        <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px">
            <h1 style="color:#FF5722">🔑 Dein Anmelde-Code</h1>
            <p>Hallo {username},</p>
            <p>wir haben einen Anmelde-Code für dein <strong>What Meme</strong> Konto angefordert.</p>
            <p><strong>Dein 6-stelliger Code:</strong></p>
            <p style="font-size:32px;font-weight:bold;color:#FF5722;letter-spacing:5px">{code}</p>
            <p style="font-size:14px;color:#666">Der Code ist {minutes} Minuten gültig. Dein Passwort wird nicht geändert.</p>
            <p style="font-size:14px;color:#666">Falls du diesen Code nicht angefordert hast, ignoriere diese E-Mail.</p>
        </div>"""
        return await self.send_email(
            to_email, "Dein Anmelde-Code für What Meme", html,
            email_password_override=email_password_override,
        )

    async def send_password_reset_email(self, to_email: str, username: str, code: str) -> bool:
        # Kompatibilitäts-Alias für ältere Aufrufer
        return await self.send_login_code_email(to_email, username, code)

email_service = EmailService()

# ===== REDIS WRAPPER (Raum-State, Sessions, Cache) =====
class RedisStore:
    def __init__(self, url: str):
        self.client = aioredis.from_url(url, decode_responses=True)

    @staticmethod
    def _token_key(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    async def set_room_state(self, room_code: str, room: dict, ttl: int = 86400):
        await self.client.set(f"room:{room_code}", json.dumps(room), ex=ttl)

    async def get_room_state(self, room_code: str) -> Optional[dict]:
        raw = await self.client.get(f"room:{room_code}")
        return json.loads(raw) if raw else None

    async def delete_room_state(self, room_code: str):
        await self.client.delete(f"room:{room_code}")

    async def set_refresh_token(self, token: str, user_id: int):
        await self.client.set(
            f"refresh:{self._token_key(token)}",
            str(user_id),
            ex=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        )

    async def delete_refresh_token(self, token: str):
        if token:
            await self.client.delete(f"refresh:{self._token_key(token)}")

    # ----- JSON-Cache (Profile, Statistiken, Freunde, Leaderboard ...) -----
    async def get_json(self, key: str) -> Optional[Any]:
        try:
            raw = await self.client.get(f"cache:{key}")
            return json.loads(raw) if raw else None
        except Exception:
            return None

    async def set_json(self, key: str, value: Any, ttl: int = 300):
        try:
            await self.client.set(f"cache:{key}", json.dumps(value, ensure_ascii=False), ex=ttl)
        except Exception:
            pass

    async def delete_cache(self, *keys: str):
        try:
            keys = [f"cache:{k}" for k in keys if k]
            if keys:
                await self.client.delete(*keys)
        except Exception:
            pass

    # ----- Binär-Cache für Bilder (Base64 in Redis) -----
    async def get_bytes(self, key: str) -> Optional[bytes]:
        try:
            raw = await self.client.get(f"cache:{key}")
            if raw:
                return base64.b64decode(raw)
        except Exception:
            pass
        return None

    async def set_bytes(self, key: str, data: bytes, ttl: int = 3600):
        try:
            await self.client.set(f"cache:{key}", base64.b64encode(data).decode("ascii"), ex=ttl)
        except Exception:
            pass

    # ----- Keycloak-Sub -> lokale User-ID -----
    async def set_kc_user_id(self, kc_id: str, user_id: int):
        try:
            await self.client.set(f"kc:uid:{kc_id}", str(user_id), ex=3600)
        except Exception:
            pass

    async def get_kc_user_id(self, kc_id: str) -> Optional[int]:
        try:
            raw = await self.client.get(f"kc:uid:{kc_id}")
            return int(raw) if raw else None
        except Exception:
            return None

    async def set_google_state(self, state: str):
        await self.client.set(f"gstate:{state}", "1", ex=600)

    async def check_google_state(self, state: str) -> bool:
        return bool(await self.client.get(f"gstate:{state}"))

    async def set_google_web_state(self, state: str, redirect_url: str):
        await self.client.set(f"gweb:{state}", redirect_url, ex=600)

    async def consume_google_web_state(self, state: str) -> Optional[str]:
        key = f"gweb:{state}"
        redirect_url = await self.client.get(key)
        if redirect_url:
            await self.client.delete(key)
        return redirect_url

store = RedisStore(settings.REDIS_URL)

# ===== KEYCLOAK SERVICE (OIDC / Admin REST) =====
class KeycloakError(Exception):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code

class KeycloakService:
    """Kapselt Keycloak Admin-REST, Direct-Grant-Tokens, Refresh, Logout und JWKS."""

    ROLES = ("player", "guest", "admin")

    def __init__(self):
        self._admin_token: Optional[str] = None
        self._admin_token_exp = 0.0
        self._jwks_data: Optional[dict] = None
        self._jwks_time = 0.0
        self._jwks_lock = asyncio.Lock()
        self._roles_cache: Dict[str, dict] = {}
        self._last_ping_ok = False
        self._last_ping_time = 0.0

    def enabled(self) -> bool:
        return bool(settings.KEYCLOAK_ENABLED)

    def _url(self, path: str) -> str:
        return f"{settings.KEYCLOAK_URL}{path}"

    async def _http(self, method: str, url: str, **kwargs) -> tuple[int, str, dict, bytes]:
        timeout = aiohttp.ClientTimeout(total=kwargs.pop("timeout", 12))
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.request(method, url, **kwargs) as resp:
                body = await resp.read()
                return resp.status, body.decode("utf-8", errors="replace"), dict(resp.headers), body

    async def ping(self) -> bool:
        if not self.enabled():
            return False
        now = time.monotonic()
        if now - self._last_ping_time < 10:
            return self._last_ping_ok
        ok = False
        try:
            url = self._url(f"/realms/{settings.KEYCLOAK_REALM}/.well-known/openid-configuration")
            # Über den öffentlichen Host prüfen, damit auch der Keycloak-Proxy-Pfad stimmt.
            pub_url = f"{settings.KEYCLOAK_PUBLIC_URL}/realms/{settings.KEYCLOAK_REALM}/.well-known/openid-configuration"
            status, _, _, _ = await self._http("GET", pub_url, timeout=4)
            if status != 200:
                status, _, _, _ = await self._http("GET", url, timeout=4)
            ok = status == 200
        except Exception:
            ok = False
        self._last_ping_ok = ok
        self._last_ping_time = now
        return ok

    async def _get_admin_token(self, force: bool = False) -> str:
        if not force and self._admin_token and time.monotonic() < self._admin_token_exp:
            return self._admin_token
        if not settings.KEYCLOAK_ADMIN_PASSWORD:
            raise KeycloakError("Keycloak-Admin-Passwort ist nicht konfiguriert")
        url = self._url("/realms/master/protocol/openid-connect/token")
        status, text, _, _ = await self._http(
            "POST",
            url,
            data={
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": settings.KEYCLOAK_ADMIN_USERNAME,
                "password": settings.KEYCLOAK_ADMIN_PASSWORD,
            },
            timeout=10,
        )
        if status != 200:
            raise KeycloakError(f"Keycloak-Admin-Login fehlgeschlagen ({status})")
        data = json.loads(text)
        self._admin_token = data["access_token"]
        self._admin_token_exp = time.monotonic() + max(int(data.get("expires_in", 60)) - 15, 5)
        return self._admin_token

    async def _admin(self, method: str, path: str, payload: Any = None, ok=(200, 201, 204)):
        """Admin-REST-Aufruf unter /admin; gibt (status, json|text, headers) zurück."""
        url = self._url("/admin" + path)
        for attempt in range(2):
            token = await self._get_admin_token(force=attempt > 0)
            kwargs: Dict[str, Any] = {"headers": {"Authorization": f"Bearer {token}"}}
            if payload is not None:
                kwargs["json"] = payload
            status, text, headers, _ = await self._http(method, url, **kwargs)
            if status == 401 and attempt == 0:
                self._admin_token = None
                continue
            data = None
            if text:
                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    data = text
            if ok is not None and status not in ok:
                raise KeycloakError(f"Keycloak Admin {method} {path} -> {status}: {str(data)[:300]}")
            return status, data, headers
        raise KeycloakError("Keycloak Admin-Authentifizierung fehlgeschlagen")

    async def ensure_setup(self):
        """Wartet auf Keycloak und richtet Realm, Rollen und Client ein (idempotent)."""
        if not self.enabled():
            print("ℹ️  Keycloak ist deaktiviert (KEYCLOAK_ENABLED=0) – lokaler Auth-Fallback aktiv")
            return
        last_err: Optional[Exception] = None
        for _ in range(30):
            try:
                await self._get_admin_token(force=True)
                last_err = None
                break
            except Exception as e:
                last_err = e
                await asyncio.sleep(2)
        if last_err is not None:
            print(f"⚠️  Keycloak nicht erreichbar beim Start: {last_err}")
            return

        realm = settings.KEYCLOAK_REALM
        realm_rep = {
            "realm": realm,
            "enabled": True,
            "displayName": "What Meme",
            "sslRequired": "none",
            "registrationAllowed": False,
            "loginWithEmailAllowed": True,
            "duplicateEmailsAllowed": False,
            "editUsernameAllowed": False,
            "resetPasswordAllowed": False,
            "rememberMe": True,
            "verifyEmail": False,
            "accessTokenLifespan": 3600,
            "ssoSessionIdleTimeout": 315360000,
            "ssoSessionMaxLifespan": 315360000,
            "offlineSessionIdleTimeout": 315360000,
            "revokeRefreshToken": False,
            "bruteForceProtected": True,
            "permanentLockout": False,
            "maxFailureWaitSeconds": 900,
            "minimumQuickLoginWaitSeconds": 60,
            "waitIncrementSeconds": 60,
            "quickLoginCheckMilliSeconds": 1000,
            "maxDeltaTimeSeconds": 43200,
            "failureFactor": 10,
        }
        status, existing, _ = await self._admin("GET", f"/realms/{realm}", ok=None)
        if status == 404:
            await self._admin("POST", "/realms", realm_rep)
            print(f"✅ Keycloak-Realm '{realm}' erstellt")
        elif status == 200 and isinstance(existing, dict):
            existing.update(realm_rep)
            await self._admin("PUT", f"/realms/{realm}", existing)
        else:
            raise KeycloakError(f"Keycloak-Realm konnte nicht geprüft werden ({status})")

        for role in self.ROLES:
            status, _, _ = await self._admin("GET", f"/realms/{realm}/roles/{role}", ok=None)
            if status == 404:
                await self._admin("POST", f"/realms/{realm}/roles", {
                    "name": role,
                    "description": {
                        "player": "Registrierter Spieler (Freunde, Chats, Einladungen)",
                        "guest": "Gast (nur Match-Chat, keine Freunde)",
                        "admin": "Administrator",
                    }[role],
                })

        client_payload = {
            "clientId": settings.KEYCLOAK_CLIENT_ID,
            "name": "What Meme Backend",
            "enabled": True,
            "protocol": "openid-connect",
            "publicClient": False,
            "secret": settings.KEYCLOAK_CLIENT_SECRET,
            "standardFlowEnabled": False,
            "implicitFlowEnabled": False,
            "directAccessGrantsEnabled": True,
            "serviceAccountsEnabled": False,
            "fullScopeAllowed": True,
            "attributes": {"access.token.lifespan": "3600"},
        }
        client_id_q = urllib.parse.quote(settings.KEYCLOAK_CLIENT_ID)
        status, clients, _ = await self._admin(
            "GET", f"/realms/{realm}/clients?clientId={client_id_q}", ok=None
        )
        if status == 200 and isinstance(clients, list) and clients:
            cid = clients[0]["id"]
            merged = dict(clients[0])
            merged.update(client_payload)
            await self._admin("PUT", f"/realms/{realm}/clients/{cid}", merged)
        else:
            await self._admin("POST", f"/realms/{realm}/clients", client_payload)
        print(f"✅ Keycloak eingerichtet: Realm '{realm}', Client '{settings.KEYCLOAK_CLIENT_ID}', Rollen {', '.join(self.ROLES)}")

    async def _get_role_reps(self) -> Dict[str, dict]:
        realm = settings.KEYCLOAK_REALM
        _, roles, _ = await self._admin("GET", f"/realms/{realm}/roles")
        result = {}
        for role in roles or []:
            if role.get("name") in self.ROLES:
                result[role["name"]] = role
        self._roles_cache = result
        return result

    async def ensure_user(self, user: User) -> str:
        """Legt den lokalen User in Keycloak an (oder aktualisiert ihn) und vergibt Rolle + Passwort."""
        if not self.enabled():
            raise KeycloakError("Keycloak ist nicht aktiviert")
        realm = settings.KEYCLOAK_REALM
        username = (user.email or "").strip().lower()
        if not username:
            raise KeycloakError("Benutzer hat keine E-Mail-Adresse")
        stored_password = decrypt_secret(user.keycloak_password_enc)
        password = stored_password or secrets.token_urlsafe(32)
        password_missing = stored_password is None

        kc_id = user.keycloak_id
        kc_user = None
        if kc_id:
            status, data, _ = await self._admin("GET", f"/realms/{realm}/users/{kc_id}", ok=None)
            if status == 200 and isinstance(data, dict):
                kc_user = data
            else:
                kc_id = None
        if kc_user is None:
            q = urllib.parse.quote(username)
            _, found, _ = await self._admin(
                "GET", f"/realms/{realm}/users?username={q}&exact=true&max=5"
            )
            for item in found or []:
                if str(item.get("username", "")).lower() == username or str(item.get("email", "")).lower() == username:
                    kc_user = item
                    kc_id = item["id"]
                    break

        if kc_user is None:
            status, data, headers = await self._admin(
                "POST",
                f"/realms/{realm}/users",
                {
                    "username": username,
                    "email": username,
                    "firstName": (user.username or "Spieler")[:60],
                    "lastName": "Spieler",
                    "enabled": True,
                    "emailVerified": True,
                    "requiredActions": [],
                },
                ok=(201, 409),
            )
            if status == 409:
                q = urllib.parse.quote(username)
                _, found, _ = await self._admin(
                    "GET", f"/realms/{realm}/users?username={q}&exact=true&max=5"
                )
                if found:
                    kc_user = found[0]
                    kc_id = kc_user["id"]
            else:
                location = headers.get("Location") or headers.get("location") or ""
                kc_id = location.rstrip("/").split("/")[-1] if location else None
                if not kc_id:
                    q = urllib.parse.quote(username)
                    _, found, _ = await self._admin(
                        "GET", f"/realms/{realm}/users?username={q}&exact=true&max=5"
                    )
                    if found:
                        kc_user = found[0]
                        kc_id = kc_user["id"]
            password_missing = True
        else:
            # Benutzer könnte in Keycloak deaktiviert oder unverifiziert sein
            update = dict(kc_user)
            update["enabled"] = True
            update["emailVerified"] = True
            update["firstName"] = (user.username or update.get("firstName") or "Spieler")[:60]
            await self._admin("PUT", f"/realms/{realm}/users/{kc_id}", update)

        if not kc_id:
            raise KeycloakError("Keycloak-Benutzer konnte nicht ermittelt werden")

        # Rolle (Authorization): guest für @guest.local, sonst player
        expected_role = "guest" if username.endswith("@guest.local") else "player"
        role_reps = await self._get_role_reps()
        desired = role_reps.get(expected_role)
        if desired:
            _, current_roles, _ = await self._admin(
                "GET", f"/realms/{realm}/users/{kc_id}/role-mappings/realm"
            )
            current_names = {r.get("name") for r in (current_roles or [])}
            if expected_role not in current_names:
                await self._admin(
                    "POST", f"/realms/{realm}/users/{kc_id}/role-mappings/realm", [desired]
                )
            other_role = "player" if expected_role == "guest" else "guest"
            if other_role in current_names and role_reps.get(other_role):
                await self._admin(
                    "DELETE",
                    f"/realms/{realm}/users/{kc_id}/role-mappings/realm",
                    [role_reps[other_role]],
                )

        # Zufälliges internes Passwort nur setzen, wenn noch keins hinterlegt ist
        if password_missing or not user.keycloak_password_enc:
            await self._admin(
                "PUT",
                f"/realms/{realm}/users/{kc_id}/reset-password",
                {"type": "password", "value": password, "temporary": False},
            )
            user.keycloak_password_enc = encrypt_secret(password)

        user.keycloak_id = kc_id
        return kc_id

    async def issue_tokens(self, user: User, db: AsyncSession) -> dict:
        if not self.enabled():
            raise KeycloakError("Keycloak ist nicht aktiviert")
        await self.ensure_user(user)
        await db.commit()
        password = decrypt_secret(user.keycloak_password_enc)
        if not password:
            raise KeycloakError("Keycloak-Passwort konnte nicht entschlüsselt werden")
        url = self._url(f"/realms/{settings.KEYCLOAK_REALM}/protocol/openid-connect/token")
        status, text, _, _ = await self._http(
            "POST",
            url,
            data={
                "grant_type": "password",
                "client_id": settings.KEYCLOAK_CLIENT_ID,
                "client_secret": settings.KEYCLOAK_CLIENT_SECRET,
                "username": (user.email or "").strip().lower(),
                "password": password,
                "scope": "openid profile email",
            },
        )
        if status != 200:
            print(f"❌ Keycloak Direct-Grant fehlgeschlagen für {user.email}: {status} {text[:300]}")
            raise KeycloakError("Anmeldedienst (Keycloak) konnte keine Sitzung ausstellen", 503)
        return json.loads(text)

    async def refresh_tokens(self, refresh_token: str) -> dict:
        if not self.enabled():
            raise KeycloakError("Keycloak ist nicht aktiviert")
        url = self._url(f"/realms/{settings.KEYCLOAK_REALM}/protocol/openid-connect/token")
        status, text, _, _ = await self._http(
            "POST",
            url,
            data={
                "grant_type": "refresh_token",
                "client_id": settings.KEYCLOAK_CLIENT_ID,
                "client_secret": settings.KEYCLOAK_CLIENT_SECRET,
                "refresh_token": refresh_token,
            },
        )
        if status in (400, 401):
            raise KeycloakError("Sitzung ist abgelaufen. Bitte melde dich erneut an.", 401)
        if status != 200:
            raise KeycloakError("Keycloak-Refresh fehlgeschlagen", 503)
        return json.loads(text)

    async def logout(self, refresh_token: str) -> None:
        if not self.enabled() or not refresh_token:
            return
        url = self._url(f"/realms/{settings.KEYCLOAK_REALM}/protocol/openid-connect/logout")
        try:
            await self._http(
                "POST",
                url,
                data={
                    "client_id": settings.KEYCLOAK_CLIENT_ID,
                    "client_secret": settings.KEYCLOAK_CLIENT_SECRET,
                    "refresh_token": refresh_token,
                },
                timeout=8,
            )
        except Exception as e:
            print(f"⚠️  Keycloak-Logout fehlgeschlagen: {e}")

    async def _get_jwks(self, force: bool = False) -> dict:
        now = time.monotonic()
        async with self._jwks_lock:
            if not force and self._jwks_data and now - self._jwks_time < 300:
                return self._jwks_data
            url = self._url(f"/realms/{settings.KEYCLOAK_REALM}/protocol/openid-connect/certs")
            try:
                status, text, _, _ = await self._http("GET", url, timeout=8)
            except Exception as e:
                if self._jwks_data:
                    return self._jwks_data
                raise KeycloakError(f"Keycloak-JWKS nicht erreichbar: {e}")
            if status != 200:
                if self._jwks_data:
                    return self._jwks_data
                raise KeycloakError(f"Keycloak-JWKS Fehler ({status})")
            self._jwks_data = json.loads(text)
            self._jwks_time = now
            return self._jwks_data

    async def validate_token(self, token: str) -> dict:
        try:
            header = jwt.get_unverified_header(token)
        except JWTError as e:
            raise KeycloakError(f"Ungültiges Token-Format: {e}", 401)
        if header.get("alg") != "RS256":
            raise KeycloakError("Ungültiger Token-Algorithmus", 401)
        kid = header.get("kid")
        jwks = await self._get_jwks()
        key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
        if key is None:
            jwks = await self._get_jwks(force=True)
            key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
        if key is None:
            raise KeycloakError("Signaturschlüssel des Tokens nicht gefunden", 401)
        try:
            payload = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=settings.KEYCLOAK_ISSUER,
                options={"verify_aud": False},
            )
        except Exception as e:
            raise KeycloakError(f"Token ungültig: {e}", 401)
        aud = payload.get("aud")
        aud_list = aud if isinstance(aud, list) else ([aud] if aud else [])
        if settings.KEYCLOAK_CLIENT_ID not in aud_list and payload.get("azp") != settings.KEYCLOAK_CLIENT_ID:
            raise KeycloakError("Token gehört nicht zu dieser Anwendung", 401)
        typ = payload.get("typ")
        if typ and str(typ).lower() != "bearer":
            raise KeycloakError("Kein Access-Token", 401)
        roles = (payload.get("realm_access") or {}).get("roles") or []
        if not any(r in roles for r in self.ROLES):
            raise KeycloakError("Keine gültige Rolle im Token", 403)
        payload["_roles"] = roles
        return payload

keycloak = KeycloakService()

async def _resolve_keycloak_user(payload: dict, db: AsyncSession) -> Optional[User]:
    kc_id = str(payload.get("sub") or "")
    if not kc_id:
        return None
    cached_uid = await store.get_kc_user_id(kc_id)
    user: Optional[User] = None
    if cached_uid:
        result = await db.execute(select(User).where(User.id == cached_uid))
        candidate = result.scalar_one_or_none()
        if candidate and candidate.keycloak_id == kc_id:
            user = candidate
    if user is None:
        result = await db.execute(select(User).where(User.keycloak_id == kc_id))
        user = result.scalar_one_or_none()
    if user is None:
        email = str(payload.get("email") or "").strip().lower()
        if email:
            result = await db.execute(select(User).where(func.lower(User.email) == email))
            user = result.scalar_one_or_none()
            if user and not user.keycloak_id:
                user.keycloak_id = kc_id
    if user:
        await store.set_kc_user_id(kc_id, user.id)
    return user

# ===== GAME DATEN =====
# Beliebte Memes - Karten werden vom Backend selbst als PNG generiert (kein externer Dienst!)
_POPULAR_MEME_NAMES = [
    "BIG BABA BUM", "DRAKE HOTLINE", "DOGE", "GRUMPY CAT", "SURPRISED PIKACHU",
    "DISTRACTED BF", "THIS IS FINE", "YELLING AT CAT", "BERNIE SANDERS",
    "EXPANDING BRAIN", "SAD KEANU", "SUCCESS KID", "SPONGEBOB MOCK",
    "ROLL SAFE", "HIDE THE PAIN", "IS THIS A PIGEON", "CHANGE MY MIND",
    "MITTWOCHSFROSCH", "SIDE EYE CHLOE", "STONKS", "UNO REVERSE",
    "CHUCK NORRIS", "RICKROLL", "OVER 9000", "DEAL WITH IT", "EVIL KERMIT",
    "BUTTERFLY GUY", "MONKEY PUPPET", "GIGA CHAD", "AMONG US SUS",
    "PEPE THE FROG", "LEEROY JENKINS", "TRADE OFFER", "ME AND THE BOYS",
    "THANOS SNAP", "ELMO FIRE", "CAT JAM", "GALAXY BRAIN", "SHREK",
    "SWEATING MAN", "CASH MONEY", "GOOD MORNING", "ALLES GUT", "PRESS F",
]

# Echte Meme-Vorlagen (JPEG) aus backend/meme_images + manifest.json.
# Fallback: falls die Assets fehlen, werden weiterhin Karten generiert.
MEME_ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "meme_images")
_MEME_CACHE_VERSION = "10"

def _load_real_memes():
    manifest_path = os.path.join(MEME_ASSET_DIR, "manifest.json")
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except Exception as e:
        print(f"⚠️  Meme-Assets konnten nicht geladen werden ({manifest_path}): {e}")
        return []
    memes = []
    for item in manifest.get("memes", []):
        file_name = item.get("file")
        if not file_name or not os.path.isfile(os.path.join(MEME_ASSET_DIR, file_name)):
            continue
        memes.append({
            "id": int(item["id"]),
            "url": f"/meme-images/{int(item['id'])}.png?v={_MEME_CACHE_VERSION}",
            "width": int(item.get("width", 640)),
            "height": int(item.get("height", 640)),
            "name": str(item.get("name") or f"Meme {item['id']}"),
            "file": file_name,
            "content_type": str(item.get("content_type") or "image/jpeg"),
            "categories": [str(c) for c in item.get("categories", []) if c],
        })
    memes.sort(key=lambda m: m["id"])
    return memes

_FALLBACK_MEMES = [
    {
        "id": i + 1,
        "url": f"/meme-images/{i + 1}.png",
        "width": 400,
        "height": 400,
        "name": _POPULAR_MEME_NAMES[i],
        "content_type": "image/png",
    }
    for i in range(len(_POPULAR_MEME_NAMES))
]
MEMES = _load_real_memes() or _FALLBACK_MEMES
MEME_BY_ID: Dict[int, dict] = {int(m["id"]): m for m in MEMES}


def _public_meme(m: dict) -> dict:
    return {
        "id": int(m["id"]),
        "url": str(m["url"]),
        "width": int(m.get("width", 640)),
        "height": int(m.get("height", 640)),
        "name": str(m.get("name", "")),
    }

def _public_memes() -> List[dict]:
    """Nur öffentliche Felder (keine internen Dateipfade) für API/Cache."""
    return [_public_meme(m) for m in MEMES]

# 5x7 Bitmap-Font für Text auf den Meme-Karten
_FONT_5X7 = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11100", "10010", "10001", "10001", "10001", "10010", "11100"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "10101", "01010"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["01110", "10000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    "?": ["01110", "10001", "00001", "00010", "00100", "00000", "00100"],
    "'": ["00100", "00100", "00000", "00000", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    "/": ["00001", "00010", "00010", "00100", "01000", "01000", "10000"],
    ":": ["00000", "01100", "01100", "00000", "01100", "01100", "00000"],
    ">": ["10000", "01000", "00100", "00010", "00100", "01000", "10000"],
}

def _text_width(text: str) -> int:
    return max(1, sum(6 for _ in text) - 1)

def _draw_text(buf: bytearray, w: int, h: int, x0: int, y0: int, text: str, scale: int, color):
    cx = x0
    for ch in text.upper():
        glyph = _FONT_5X7.get(ch)
        if glyph is None:
            cx += 6 * scale
            continue
        for gy in range(7):
            row = glyph[gy]
            for gx in range(5):
                if row[gx] == "1":
                    for dy in range(scale):
                        for dx in range(scale):
                            px_x = cx + gx * scale + dx
                            px_y = y0 + gy * scale + dy
                            if 0 <= px_x < w and 0 <= px_y < h:
                                idx = (px_y * w + px_x) * 4
                                buf[idx] = color[0]
                                buf[idx + 1] = color[1]
                                buf[idx + 2] = color[2]
                                buf[idx + 3] = 255
        cx += 6 * scale

_MEME_COLOR_PAIRS = [
    ((255, 107, 107), (255, 0, 0)), ((255, 159, 67), (255, 87, 34)),
    ((255, 221, 87), (255, 152, 0)), ((120, 224, 143), (0, 200, 83)),
    ((80, 205, 255), (0, 150, 255)), ((130, 140, 255), (70, 80, 255)),
    ((200, 130, 255), (150, 60, 255)), ((255, 130, 200), (255, 60, 160)),
    ((0, 190, 160), (0, 130, 120)), ((160, 230, 80), (100, 180, 40)),
    ((255, 190, 90), (230, 120, 30)), ((90, 200, 220), (30, 140, 180)),
]

_meme_png_cache: Dict[int, bytes] = {}

def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

def _make_meme_png(meme_id: int) -> bytes:
    """Generiert eine 400x400 Meme-Karte mit dem Meme-Namen als Text."""
    w = h = 400
    idx = (meme_id - 1) % len(MEMES)
    name = MEMES[idx]["name"]
    c1, c2 = _MEME_COLOR_PAIRS[idx % len(_MEME_COLOR_PAIRS)]

    buf = bytearray(w * h * 4)
    for y in range(h):
        ty = y / float(h)
        br = int(c1[0] + (c2[0] - c1[0]) * ty)
        bg = int(c1[1] + (c2[1] - c1[1]) * ty)
        bb = int(c1[2] + (c2[2] - c1[2]) * ty)
        for x in range(w):
            r, g, b = br, bg, bb
            if (x + y) % 64 < 22:
                r, g, b = min(br + 45, 255), min(bg + 45, 255), min(bb + 45, 255)
            idx4 = (y * w + x) * 4
            buf[idx4] = r
            buf[idx4 + 1] = g
            buf[idx4 + 2] = b
            buf[idx4 + 3] = 255

    # Weiße Karte in der Mitte
    card_x0, card_y0, card_x1, card_y1 = 55, 75, 345, 325
    for y in range(card_y0, card_y1):
        for x in range(card_x0, card_x1):
            idx4 = (y * w + x) * 4
            buf[idx4] = 250
            buf[idx4 + 1] = 250
            buf[idx4 + 2] = 250
            buf[idx4 + 3] = 255
    # Kartenrand
    for y in range(card_y0 - 4, card_y1 + 4):
        for x in range(card_x0 - 4, card_x1 + 4):
            border = (x < card_x0 or x >= card_x1 or y < card_y0 or y >= card_y1)
            if border:
                idx4 = (y * w + x) * 4
                buf[idx4] = c2[0]
                buf[idx4 + 1] = c2[1]
                buf[idx4 + 2] = c2[2]
                buf[idx4 + 3] = 255

    # "MEME"-Badge oben links
    _draw_text(buf, w, h, card_x0 + 14, card_y0 + 10, "MEME", 2, (c2[0], c2[1], c2[2]))

    # Meme-Name auf der Karte (max. 2 Zeilen)
    words = name.split()
    lines = []
    line = ""
    for word in words:
        test = (line + " " + word).strip()
        if line == "" or _text_width(test) * 4 <= (card_x1 - card_x0 - 24):
            line = test
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    if len(lines) > 2:
        # Zu lang: letzte Zeile kürzen
        lines = lines[:2]
        lines[1] = lines[1][:10] + ".." if len(lines[1]) > 10 else lines[1]

    scale = 4
    max_width = max(_text_width(l) for l in lines)
    while max_width * scale > (card_x1 - card_x0 - 24) and scale > 2:
        scale -= 1

    total_h = len(lines) * 7 * scale + (len(lines) - 1) * 6 * scale
    y_start = card_y0 + (card_y1 - card_y0 - total_h) // 2 + 20
    text_color = (30, 30, 45)
    for i, l in enumerate(lines):
        tw = _text_width(l) * scale
        x_start = card_x0 + ((card_x1 - card_x0) - tw) // 2
        _draw_text(buf, w, h, x_start, y_start + i * 13 * scale, l, scale, text_color)

    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += bytes(buf[y * w * 4:(y + 1) * w * 4])
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + _png_chunk(b"IEND", b""))

def get_meme_png(meme_id: int) -> bytes:
    if meme_id not in _meme_png_cache:
        _meme_png_cache[meme_id] = _make_meme_png(meme_id)
    return _meme_png_cache[meme_id]

def get_meme_bytes(meme_id: int) -> bytes:
    """Liefert das echte Meme-Bild (Fallback: generierte Karte)."""
    meme = MEME_BY_ID.get(int(meme_id))
    if meme and meme.get("file"):
        path = os.path.join(MEME_ASSET_DIR, meme["file"])
        try:
            with open(path, "rb") as f:
                return f.read()
        except OSError:
            pass
    return get_meme_png(meme_id)

def get_meme_content_type(meme_id: int) -> str:
    meme = MEME_BY_ID.get(int(meme_id))
    if meme and meme.get("file"):
        return str(meme.get("content_type") or "image/jpeg")
    return "image/png"

# ===== PROFIL-AVATARE (serverseitig als PNG generiert) =====
AVATAR_DEFAULT = "brown_man"
AVATARS = [
    {"id": "brown_man", "name": "Klassischer Mann", "bg": (255, 221, 102), "skin": (121, 72, 42), "hair": (35, 24, 18), "shirt": (33, 150, 243), "kind": "man"},
    {"id": "light_man", "name": "Mann hell", "bg": (144, 224, 239), "skin": (245, 200, 160), "hair": (80, 50, 30), "shirt": (76, 175, 80), "kind": "man"},
    {"id": "dark_man", "name": "Mann dunkel", "bg": (179, 157, 219), "skin": (78, 52, 46), "hair": (18, 15, 15), "shirt": (255, 87, 34), "kind": "man"},
    {"id": "brown_woman", "name": "Frau braun", "bg": (255, 183, 197), "skin": (125, 78, 52), "hair": (40, 22, 18), "shirt": (233, 30, 99), "kind": "woman"},
    {"id": "light_woman", "name": "Frau hell", "bg": (255, 235, 160), "skin": (250, 210, 180), "hair": (196, 120, 50), "shirt": (156, 39, 176), "kind": "woman"},
    {"id": "robot", "name": "Roboter", "bg": (120, 200, 255), "skin": (190, 200, 210), "hair": (80, 95, 110), "shirt": (100, 110, 130), "kind": "robot"},
    {"id": "cat", "name": "Katze", "bg": (255, 204, 153), "skin": (210, 140, 80), "hair": (120, 75, 40), "shirt": (120, 75, 40), "kind": "cat"},
    {"id": "ninja", "name": "Ninja", "bg": (80, 90, 120), "skin": (220, 180, 150), "hair": (20, 20, 30), "shirt": (30, 30, 45), "kind": "ninja"},
]
_AVATAR_IDS = {a["id"] for a in AVATARS}
_avatar_png_cache: Dict[str, bytes] = {}

def _make_avatar_png(avatar_id: str) -> bytes:
    info = next((a for a in AVATARS if a["id"] == avatar_id), AVATARS[0])
    size = 160
    bg = info["bg"]; skin = info["skin"]; hair = info["hair"]; shirt = info["shirt"]; kind = info["kind"]
    buf = bytearray(size * size * 4)

    def put(x: int, y: int, c) -> None:
        if 0 <= x < size and 0 <= y < size:
            i = (y * size + x) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = c[0], c[1], c[2], 255

    def rect(x0: int, y0: int, x1: int, y1: int, c) -> None:
        for yy in range(max(0, y0), min(size, y1)):
            for xx in range(max(0, x0), min(size, x1)):
                put(xx, yy, c)

    def ellipse(cx: float, cy: float, rx: float, ry: float, c) -> None:
        for yy in range(max(0, int(cy - ry - 1)), min(size, int(cy + ry + 2))):
            for xx in range(max(0, int(cx - rx - 1)), min(size, int(cx + rx + 2))):
                dx = (xx - cx) / rx; dy = (yy - cy) / ry
                if dx * dx + dy * dy <= 1.0:
                    put(xx, yy, c)

    # Hintergrund mit leichtem Verlauf
    for y in range(size):
        t = y / float(size - 1)
        c = (int(bg[0] * (1 - 0.12 * t)), int(bg[1] * (1 - 0.12 * t)), int(bg[2] * (1 - 0.12 * t)))
        rect(0, y, size, y + 1, c)

    white = (255, 255, 255); black = (25, 25, 30)

    if kind == "cat":
        # Ohren
        for side in (-1, 1):
            cx = 80 + side * 30
            for yy in range(25, 62):
                half = max(1, int((yy - 25) * 0.55))
                rect(int(cx - half), yy, int(cx + half), yy + 1, hair)
        ellipse(80, 102, 58, 48, shirt)  # Körper
        ellipse(80, 75, 42, 38, skin)    # Kopf
        # Augen
        for ex in (64, 96):
            ellipse(ex, 70, 8, 10, white)
            ellipse(ex, 71, 4, 7, black)
            put(ex - 2, 67, white); put(ex + 1, 67, white)
        # Nase & Mund
        ellipse(80, 85, 5, 4, (80, 45, 40))
        rect(79, 88, 81, 94, (80, 45, 40))
        rect(72, 94, 79, 96, (80, 45, 40)); rect(81, 94, 88, 96, (80, 45, 40))
        # Schnurrhaare
        for yy in (86, 92):
            rect(35, yy, 56, yy + 1, white); rect(104, yy, 125, yy + 1, white)
    elif kind == "robot":
        # Körper
        ellipse(80, 155, 58, 50, shirt)
        # Kopf rechteckig
        rect(44, 38, 116, 110, skin)
        rect(48, 42, 112, 106, (225, 232, 240))
        # Augen
        ellipse(64, 70, 10, 10, (33, 150, 243)); ellipse(96, 70, 10, 10, (33, 150, 243))
        ellipse(64, 70, 4, 4, black); ellipse(96, 70, 4, 4, black)
        # Mund
        rect(62, 90, 98, 95, (60, 70, 90))
        for x in range(62, 98, 8):
            rect(x, 90, x + 2, 95, (225, 232, 240))
        # Antenne
        rect(78, 20, 82, 38, hair); ellipse(80, 18, 7, 7, (255, 87, 34))
    elif kind == "ninja":
        # Körper
        ellipse(80, 158, 60, 50, shirt)
        # Kopf
        ellipse(80, 76, 34, 38, skin)
        # Maske / Kapuze
        ellipse(80, 60, 37, 30, hair)
        rect(43, 60, 117, 82, hair)
        # Augenschlitz
        rect(55, 68, 105, 82, skin)
        for ex in (67, 93):
            ellipse(ex, 75, 6, 6, white); ellipse(ex, 75, 3, 4, black)
        # Stirnband
        rect(43, 58, 117, 66, (220, 40, 40))
        rect(110, 58, 130, 63, (220, 40, 40)); rect(122, 63, 130, 80, (220, 40, 40))
    else:
        # Frau: längere Haare hinter dem Kopf
        if kind == "woman":
            ellipse(80, 92, 45, 55, hair)
            ellipse(80, 160, 62, 48, shirt)
            # Schulterbereich
            ellipse(80, 178, 70, 48, shirt)
        else:
            ellipse(80, 160, 62, 50, shirt)
        # Hals
        rect(68, 104, 92, 132, skin)
        # Kopf
        ellipse(80, 78, 33, 37, skin)
        # Ohren
        ellipse(48, 80, 6, 9, skin); ellipse(112, 80, 6, 9, skin)
        # Haare
        ellipse(80, 52, 34, 22, hair)
        if kind == "woman":
            ellipse(49, 80, 8, 26, hair); ellipse(111, 80, 8, 26, hair)
        # Augenbrauen
        rect(60, 66, 73, 69, hair); rect(87, 66, 100, 69, hair)
        # Augen
        for ex in (66, 94):
            ellipse(ex, 77, 7, 8, white)
            ellipse(ex, 78, 3, 5, black)
            put(ex - 2, 75, white)
        # Nase
        put(79, 86, (int(skin[0]*0.72), int(skin[1]*0.72), int(skin[2]*0.72)))
        put(80, 86, (int(skin[0]*0.72), int(skin[1]*0.72), int(skin[2]*0.72)))
        # Lächeln
        for xx in range(69, 92):
            dy = int(((xx - 80) ** 2) / 90.0)
            put(xx, 94 + dy, (95, 35, 35)); put(xx, 95 + dy, (95, 35, 35))
        if kind == "man":
            # klassischer Kragen
            for k in range(10):
                rect(74 - k, 126 + k, 76 - k, 132 + k, (240, 240, 245))
                rect(86 + k, 126 + k, 88 + k, 132 + k, (240, 240, 245))

    raw = bytearray()
    for y in range(size):
        raw.append(0)
        raw += bytes(buf[y * size * 4:(y + 1) * size * 4])
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + _png_chunk(b"IEND", b""))

def get_avatar_png(avatar_id: str) -> bytes:
    if avatar_id not in _AVATAR_IDS:
        avatar_id = AVATAR_DEFAULT
    if avatar_id not in _avatar_png_cache:
        _avatar_png_cache[avatar_id] = _make_avatar_png(avatar_id)
    return _avatar_png_cache[avatar_id]

async def _seed_images():
    """Legt Avatare + Meme-Bilder in PostgreSQL ab und aktualisiert geänderte Memes."""
    async with AsyncSessionLocal() as session:
        res = await session.execute(select(ImageAsset))
        existing = {asset.key: asset for asset in res.scalars().all()}
        added = 0
        updated = 0
        for avatar in AVATARS:
            key = f"avatar:{avatar['id']}"
            if key in existing:
                continue
            data = await asyncio.to_thread(get_avatar_png, avatar["id"])
            session.add(ImageAsset(
                key=key, kind="avatar", name=avatar.get("name", avatar["id"]),
                content_type="image/png", data=data,
                sha256=hashlib.sha256(data).hexdigest(),
            ))
            added += 1
        for meme in MEMES:
            key = f"meme:{meme['id']}"
            content_type = meme.get("content_type", "image/png")
            data = await asyncio.to_thread(get_meme_bytes, meme["id"])
            digest = hashlib.sha256(data).hexdigest()
            asset = existing.get(key)
            if asset is None:
                session.add(ImageAsset(
                    key=key, kind="meme", name=meme.get("name", str(meme["id"])),
                    content_type=content_type, data=data, sha256=digest,
                ))
                added += 1
            elif asset.sha256 != digest or asset.content_type != content_type:
                asset.name = meme.get("name", str(meme["id"]))
                asset.content_type = content_type
                asset.data = data
                asset.sha256 = digest
                updated += 1
        if added or updated:
            await session.commit()
            print(f"🖼️  {added} Bilder hinzugefügt, {updated} Bilder aktualisiert (PostgreSQL)")
        # Alte Bild-/Listen-Caches verwerfen
        try:
            for meme in MEMES:
                await store.client.delete(f"cache:image:meme:{meme['id']}")
            await store.delete_cache("public:memes", "public:captions", "public:avatars")
        except Exception as e:
            print(f"⚠️  Bilder-Cache konnte nicht geleert werden: {e}")

async def _get_image_bytes(key: str) -> Optional[bytes]:
    """Bild aus Redis-Cache oder PostgreSQL laden."""
    cached = await store.get_bytes(f"image:{key}")
    if cached:
        return cached
    async with AsyncSessionLocal() as session:
        res = await session.execute(select(ImageAsset).where(ImageAsset.key == key))
        asset = res.scalar_one_or_none()
    if asset is None:
        return None
    data = bytes(asset.data)
    await store.set_bytes(f"image:{key}", data, ttl=3600)
    return data

CAPTION_BANK = {
    "alltag": [
        "Wenn der Wecker klingelt und du beschließt, dein Leben zu ändern…",
        "Ich nach 3 Minuten Sport: „Ab morgen wieder.“",
        "Mein Akku bei 1 %, aber ich muss noch ein letztes Video schauen…",
        "Wenn der Döner 4,50 € kostet und du dich wie ein Millionär fühlst…",
        "Ich um 02:47 Uhr, obwohl mein Wecker um 06:00 klingelt…",
        "Wenn die Pizza endlich kommt und der erste Bissen dein Leben rettet…",
        "Mein Magen, wenn ich beim Metzger „nur kurz reinschauen“ wollte…",
        "Wenn der Kiosk um 23:59 Uhr noch offen hat: Jackpot!",
        "Ich versuche, um 22 Uhr ins Bett zu gehen (es ist 03:12 Uhr)…",
        "Wenn der Kaffee endlich wirkt und du dich wie ein Supercomputer fühlst…",
        "Wenn du den Bus siehst, er aber einfach abfährt wie dein Respekt…",
        "Ich nach dem dritten Teller Nudeln: „Ich bin voll.“ (Lüge)",
    ],
    "arbeit": [
        "Wenn der Lehrer sagt „Wir schreiben heute einen Test“ und du hast von nichts eine Ahnung…",
        "Ich im Meeting, wenn jemand fragt, ob ich kurz etwas ergänzen kann…",
        "Wenn der Code endlich läuft, aber niemand weiß warum…",
        "Freitag 16:59 Uhr – mein Gehirn ist schon im Wochenende…",
        "Wenn du im Bewerbungsgespräch gefragt wirst, wo du dich in 5 Jahren siehst…",
        "Mein Bankkonto am 3. des Monats: „Wir müssen reden.“",
        "Wenn der Lehrer sagt „Packt eure Sachen weg“ – die schönsten zwei Minuten des Tages…",
        "Ich, wenn ich im Unterricht aufgerufen werde und die Frage nicht mal gehört habe…",
        "Wenn das Update „nur noch 2 Minuten“ braucht – seit 47 Minuten…",
        "Chef: „Kurze Frage“ – ich: (innerlich bereits im Feierabend)",
        "Wenn du dein Passwort nach 12 Versuchen endlich richtig eingibst…",
        "Wenn du im Code einen Kommentar schreibst, der dir 3 Wochen später das Leben rettet…",
    ],
    "gaming": [
        "Mein Ping, wenn es im Ranked um alles geht: 999 ms…",
        "Ich, wenn ich nach 8 Stunden Zocken sage: „Nur noch eine Runde.“",
        "Wenn der Server genau beim entscheidenden Match abstürzt…",
        "Wenn der Streamer meinen Namen liest und ich ausflippe wie ein Welpe…",
        "Mein WLAN, wenn ich gerade ein Video hochladen will…",
        "Wenn das Spiel ein 120-GB-Update hat und deine Festplatte weint…",
        "Ich beim Versuch, in einem Meme-Spiel witzig zu sein…",
        "Wenn der Gegner „easy“ schreibt, nachdem er 0:10 verloren hat…",
        "Mein Charakter nach 3 Stunden Charaktererstellung: sieht aus wie eine Kartoffel…",
        "Wenn du in der Gruppenarbeit wieder der Einzige bist, der wirklich arbeitet…",
        "Wenn der Download bei 99 % stehen bleibt – einfach aus Prinzip…",
        "Ich, wenn ich eine 1-Sekunden-Werbung überspringen will und sie 30 Sekunden lädt…",
    ],
    "reaktion": [
        "Wenn jemand sagt „Ich habe da mal eine Frage“ und du schon weißt, dass es schlimm wird…",
        "Ich, wenn ich den Witz meines Chefs verstehe und höflich lächeln muss…",
        "Wenn ich realisiere, dass ich morgen früh raus muss…",
        "Ich, wenn der Kellner „Guten Appetit“ sagt und ich „Danke, dir auch“ antworte…",
        "Wenn mir jemand eine Aufgabe erklärt und ich nur so tue, als würde ich zuhören…",
        "Mein Gesicht, wenn mein Lieblingsmeme endlich im Spiel auftaucht…",
        "Wenn ich den Gruppenchat öffne und 247 ungelesene Nachrichten sehe…",
        "Ich, wenn ich etwas Peinliches gesagt habe und einfach so tue, als wäre nichts…",
        "Wenn jemand meinen Namen ruft und ich genau weiß, dass ich Ärger bekomme…",
        "Ich, wenn ich einen Fehler mache und sofort so tue, als wäre alles geplant…",
        "Wenn der Lehrer sagt „Das ist eine einfache Frage“ und niemand sie beantworten kann…",
        "Wenn ich aus Versehen die ganze Gruppe verlasse und wieder joinen muss…",
    ],
    "beziehungen": [
        "Wenn dein bester Freund etwas Peinliches über dich erzählt und du innerlich explodierst…",
        "Ich, wenn mein Crush mir schreibt und ich 20 Minuten über „Hi“ nachdenke…",
        "Wenn die Gruppe sich auf einen Film einigt und es am Ende doch wieder der gleiche ist…",
        "Wenn dein Freund sagt „Ich zahle heute“, aber seine Karte nicht funktioniert…",
        "Ich, wenn meine Mutter fragt, ob ich etwas gegessen habe (natürlich nicht)…",
        "Wenn dein Kumpel „nur ein Bier“ sagt und ihr um 4 Uhr morgens beim Döner steht…",
        "Wenn Oma dir 20 € zusteckt und du dich wie der reichste Mensch der Welt fühlst…",
        "Wenn du eine Nachricht sendest und sofort bereust, sie nicht gelöscht zu haben…",
        "Wenn jemand deinen Snack nimmt und meint „nur ein Stück“…",
        "Ich, wenn mein Schwarm mich anlächelt und mein Gehirn einen Bluescreen hat…",
        "Wenn deine Eltern früh nach Hause kommen und du in 2 Sekunden aufgeräumt hast…",
        "Wenn dein Freund „Ich bin gleich da“ sagt und du weißt, das ist eine Lebenslüge…",
    ],
    "tiere": [
        "Mein Hund, wenn ich nach Hause komme: (er dreht komplett durch)",
        "Meine Katze um 4 Uhr morgens, wenn sie beschließt, dass jetzt Party ist…",
        "Wenn der Hund die Leine nur anschaut und schon 3 Runden im Kopf dreht…",
        "Ich, wenn ich meinen Hund beim Fressen störe und er mich enttäuscht anschaut…",
        "Mein Haustier, wenn ich zur Tür reingehe und es so tut, als hätte es mich vermisst…",
        "Wenn die Katze auf meiner Tastatur sitzt und ich einfach akzeptiere, dass ich fertig bin…",
        "Mein Hund, wenn ich „Gassi“ sage und er schon an der Tür steht…",
        "Ich, wenn mir ein Tier hinterherläuft und ich mich fühle wie der Auserwählte…",
        "Mein Hund, wenn er den Postboten sieht: „Heute ist der Tag!“",
        "Wenn die Katze mein Glas vom Tisch schubst und mir direkt in die Augen schaut…",
        "Ich, wenn ich im Zoo einen Pfau sehe und er mich einfach übertrumpft…",
        "Wenn dein Haustier etwas Verbotenes gemacht hat und dich mit Unschuldsblick anschaut…",
    ],
}

CAPTIONS = [text for texts in CAPTION_BANK.values() for text in texts]

# ===== CHAT-FILTER (nur Beleidigungen → ####, Länge bleibt erhalten) =====
# Frische/coole Sprüche sind erlaubt. Nur klare Beleidigungen werden ersetzt.
INSULT_WORDS = {
    # Deutsch
    "idiot", "idioten", "idiotin", "idiotinnen", "vollidiot", "vollidioten",
    "dumm", "dumme", "dummer", "dummes", "dummen", "dümmlich", "dümmer", "dümmste", "dümmster",
    "blöd", "blöde", "blöder", "blödes", "blöden", "blödi", "blödmann",
    "arsch", "arschloch", "arschlöcher", "ärsche", "arschgeige", "arschkriecher",
    "wichser", "wichserin", "wichsen", "hurensohn", "hurensöhne", "hure", "huren", "nutte", "nutten",
    "fotze", "fotzen", "missgeburt", "missgeburten", "spast", "spasti", "spasten", "spastis",
    "behindert", "behinderte", "behinderten", "bastard", "bastarde", "bitch", "bitches",
    "fresse", "fressen", "fettsack", "fettsäcke", "hässlich", "hässliche", "hässlicher",
    "loser", "versager", "versagerin", "schlampe", "schlamen", "abschaum", "dreckskerl",
    "drecksau", "miststück", "mistsück", "verpiss", "verpissen", "maul", "schnauze",
    "penner", "pennerin", "trottel", "depp", "deppen", "honk", "honks", "flachpfeife",
    # Englisch
    "stupid", "moron", "morons", "idiots", "dumb",
    "asshole", "assholes", "bastards", "cunt", "cunts", "dickhead",
    "fuck", "fucks", "fucked", "fucker", "fuckers", "fucking",
    "motherfucker", "motherfuckers", "shit", "shits", "shitty", "bullshit",
    "retard", "retards", "retarded", "slut", "sluts", "whore", "whores",
    "nigger", "niggers", "nigga", "niggas", "faggot", "faggots", "fag", "fags",
    "loser", "losers", "scumbag", "ugly",
}
_WORD_RE = re.compile(r"[0-9A-Za-zÄÖÜäöüß]+", re.UNICODE)

def filter_insults(text: str) -> str:
    """Ersetzt nur Beleidigungen durch '#' in gleicher Zeichenlänge.

    Wortgrenzen bleiben erhalten (Satzzeichen, Emojis, Leerzeichen). Die
    Groß-/Kleinschreibung wird ignoriert; normale/freche Sprache bleibt intact.
    """
    if not text:
        return ""
    def _repl(match: re.Match) -> str:
        word = match.group(0)
        if word.lower() in INSULT_WORDS:
            return "#" * len(word)
        return word
    return _WORD_RE.sub(_repl, text)

# ===== SPIEL-LOGIK =====
class GameState:
    LOBBY = "lobby"
    PLAYING = "playing"
    VOTING = "voting"
    RESULT = "result"
    GAME_OVER = "game_over"

# Per-Raum Locks gegen Lost-Update-Races (mehrere Spieler mutieren parallel)
_locks: Dict[str, asyncio.Lock] = {}
_locks_guard = asyncio.Lock()
_random_match_lock = asyncio.Lock()

async def _room_lock(room_code: str) -> asyncio.Lock:
    async with _locks_guard:
        if room_code not in _locks:
            _locks[room_code] = asyncio.Lock()
        return _locks[room_code]

class GameLogic:
    """Spielregeln: Alle Spieler reichen ein Meme ein und stimmen ab.

    - Jeder Spieler ist pro Runde Einsender und Wähler.
    - Niemand kann für die eigene Einsendung stimmen.
    - Die meisten Stimmen gewinnen (+1 Punkt).
    - Bei Gleichstand an der Spitze bekommen alle Erstplatzierten +1 Punkt
      (bei komplettem Patt = alle Spieler).
    """

    async def create_room(self, room_code: str, host_id: str, host_name: str,
                          max_players: int = 10, avatar_url: Optional[str] = None,
                          rounds_limit: int = 0, is_guest: bool = False,
                          random_match: bool = False) -> dict:
        room = {
            "code": room_code,
            "state": GameState.LOBBY,
            "host_id": host_id,
            "max_players": max_players,
            "rounds_limit": rounds_limit,  # 0 = unbegrenzt (bis WIN_SCORE)
            "win_score": settings.WIN_SCORE,
            "is_random": random_match,
            "messages": [],
            "players": [{
                "id": host_id, "name": host_name, "is_host": True,
                "is_guest": is_guest, "is_ready": True, "avatar_url": avatar_url, "score": 0
            }],
            "scores": {host_id: 0},
            "current_round": 0,
            "drawn_caption": None,
            "round_memes": [],
            "submissions": {},
            "votes": {},
            "round_submitters": [],
            "round_voters": [],
            "last_result": None,
            "game_over": False,
            "winner_id": None,
            "winner_ids": [],
            "winner_names": [],
            "winners": [],
            "is_tie": False,
        }
        await store.set_room_state(room_code, room)
        return room

    async def join_room(self, room_code: str, player_id: str, player_name: str,
                        is_guest: bool = False, avatar_url: Optional[str] = None) -> Optional[dict]:
        async with await _room_lock(room_code):
            room = await store.get_room_state(room_code)
            if not room:
                return None

            # Bereits im Raum? Reconnect / Name aktualisieren (auch mitten im Spiel)
            for p in room["players"]:
                if p["id"] == player_id:
                    p["name"] = player_name
                    p["is_ready"] = True
                    if avatar_url:
                        p["avatar_url"] = avatar_url
                    await store.set_room_state(room_code, room)
                    return room

            # Neue Spieler dürfen nur einer Lobby beitreten
            if room["state"] != GameState.LOBBY:
                return None  # Raum läuft bereits / beendet
            if len(room["players"]) >= int(room["max_players"]):
                return None  # Raum voll

            room["players"].append({
                "id": player_id, "name": player_name, "is_host": False,
                "is_guest": is_guest, "is_ready": True, "avatar_url": avatar_url, "score": 0
            })
            room["scores"][player_id] = 0
            await store.set_room_state(room_code, room)
            return room

    async def join_random_match(self, player_id: str, player_name: str,
                                max_players: int, rounds_limit: int,
                                is_guest: bool = False,
                                avatar_url: Optional[str] = None) -> dict:
        """Gruppiert wartende Random-Match-Spieler mit exakt gleichen Einstellungen.

        Es werden nur Lobby-Räume mit identischem max_players UND rounds_limit
        verwendet. Sobald der Raum voll ist, startet das Spiel automatisch.
        """
        async with _random_match_lock:
            keys = sorted(await store.client.keys("room:*"))
            candidates = []
            for key in keys:
                if not key.startswith("room:"):
                    continue
                code = key.split(":", 1)[1]
                room = await store.get_room_state(code)
                if not room or not room.get("is_random"):
                    continue
                if room.get("state", GameState.LOBBY) != GameState.LOBBY:
                    continue
                if int(room.get("max_players", 0)) != int(max_players):
                    continue
                if int(room.get("rounds_limit", 0) or 0) != int(rounds_limit):
                    continue
                players = room.get("players", [])
                if any(str(p.get("id", "")) == str(player_id) for p in players):
                    return {"code": code, "joined": False, "room": room, "requeued": True}
                if len(players) >= int(max_players):
                    continue
                candidates.append((code, len(players)))

            # Vollste passende Warteschlange zuerst → Matches starten schneller.
            candidates.sort(key=lambda item: (-item[1], item[0]))
            for code, _count in candidates:
                room = await self.join_room(
                    code, str(player_id), player_name,
                    is_guest=is_guest, avatar_url=avatar_url,
                )
                if not room:
                    continue
                await manager.send_to_room(code, {"event": "room_update", "room": room})
                if len(room["players"]) >= int(room.get("max_players", max_players)):
                    host_id = room.get("host_id") or room["players"][0]["id"]
                    started = await self.start_game(code, host_id)
                    await manager.send_to_room(code, {"event": "game_started", "room": started})
                    await self.start_round(code)
                    room = await store.get_room_state(code) or started
                return {"code": code, "joined": True, "room": room}

            # Keine passende Warteschlange → neuen Random-Raum eröffnen.
            room_code = str(random.randint(1000, 9999))
            tried = 0
            while await store.get_room_state(room_code) and tried < 100:
                room_code = str(random.randint(1000, 9999))
                tried += 1
            room = await self.create_room(
                room_code=room_code,
                host_id=str(player_id),
                host_name=player_name,
                max_players=max_players,
                avatar_url=avatar_url,
                rounds_limit=rounds_limit,
                is_guest=is_guest,
                random_match=True,
            )
            return {"code": room_code, "joined": False, "room": room}

    @staticmethod
    def _valid_voters(room: dict) -> List[str]:
        """Alle Spieler, die mindestens eine fremde Einsendung wählen können."""
        submissions = room.get("submissions", {})
        voters = []
        for p in room.get("players", []):
            pid = p["id"]
            if any(spid != pid for spid in submissions):
                voters.append(pid)
        return voters

    async def leave_room(self, room_code: str, player_id: str) -> Optional[dict]:
        async with await _room_lock(room_code):
            room = await store.get_room_state(room_code)
            if not room:
                return None

            leaving_host = room.get("host_id") == player_id
            room["players"] = [p for p in room["players"] if p["id"] != player_id]
            room["scores"].pop(player_id, None)

            if not room["players"]:
                await store.delete_room_state(room_code)
                self._cancel_timer_sync(room_code)
                return None

            if leaving_host:
                for p in room["players"]:
                    p["is_host"] = False
                room["players"][0]["is_host"] = True
                room["host_id"] = room["players"][0]["id"]

            # Laufende Runde aufräumen: Einsendung, abgegebene Stimmen und
            # Stimmen, die auf die entfernte Person zeigen, entfernen.
            room["round_submitters"] = [pid for pid in room.get("round_submitters", []) if pid != player_id]
            room["round_voters"] = [pid for pid in room.get("round_voters", []) if pid != player_id]
            room["submissions"].pop(player_id, None)
            room["votes"].pop(player_id, None)
            for voter_id in [vid for vid, target in room["votes"].items() if target == player_id]:
                room["votes"].pop(voter_id, None)

            # Zu wenige Spieler für die laufende Runde? → zurück in die Lobby
            if len(room["players"]) < settings.MIN_PLAYERS_TO_START:
                self._cancel_timer_sync(room_code)
                if room["state"] in (GameState.PLAYING, GameState.VOTING, GameState.RESULT):
                    room["state"] = GameState.LOBBY
                    room["current_round"] = 0
                    room["drawn_caption"] = None
                    room["round_memes"] = []
                    room["submissions"] = {}
                    room["votes"] = {}
                    room["round_submitters"] = []
                    room["round_voters"] = []
                    room["last_result"] = None
                await store.set_room_state(room_code, room)
                return room

            if room["state"] == GameState.PLAYING:
                # Änderungen (Spieler/Host/Einsendungen) zuerst persistieren,
                # danach ggf. die Abstimmung starten. Sonst würde der Raum in
                # Redis den alten Stand (inkl. ausgetretenem Spieler) behalten.
                await store.set_room_state(room_code, room)
                await self._maybe_start_voting_locked(room_code, room)
                return room

            if room["state"] == GameState.VOTING:
                valid_voters = self._valid_voters(room)
                room["round_voters"] = valid_voters
                for vid in list(room["votes"].keys()):
                    if vid not in valid_voters:
                        room["votes"].pop(vid, None)
                if not valid_voters:
                    await store.set_room_state(room_code, room)
                    await self._finish_round_locked(room_code)
                    return await store.get_room_state(room_code) or room
                if all(vid in room["votes"] for vid in valid_voters):
                    await store.set_room_state(room_code, room)
                    await self._finish_round_locked(room_code)
                    return await store.get_room_state(room_code) or room
                await store.set_room_state(room_code, room)
                return room

            if room["state"] == GameState.RESULT and isinstance(room.get("last_result"), dict):
                last = room["last_result"]
                last_scores = last.get("scores")
                if isinstance(last_scores, dict):
                    last_scores.pop(player_id, None)
                last_winners = last.get("winners")
                if isinstance(last_winners, list):
                    last_winners = [
                        w for w in last_winners
                        if isinstance(w, dict) and str(w.get("id", "")) != player_id
                    ]
                else:
                    last_winners = []
                winner_ids = [
                    str(w.get("id", "")) for w in last_winners
                    if str(w.get("id", "")) != ""
                ]
                # Falls der Gewinner gegangen ist, verbleibende Sieger neu bestimmen
                if not winner_ids and room["players"]:
                    remaining_scores = {
                        p["id"]: int(room["scores"].get(p["id"], 0))
                        for p in room["players"]
                    }
                    top = max(remaining_scores.values()) if remaining_scores else 0
                    winner_ids = [pid for pid, s in remaining_scores.items() if s == top]
                    last_winners = []
                    for wid in winner_ids:
                        player = next((x for x in room["players"] if x["id"] == wid), None)
                        meme = room.get("submissions", {}).get(wid, {})
                        if isinstance(meme, dict):
                            meme_url = meme.get("url", "")
                            meme_id = int(meme.get("id", 0) or 0)
                        else:
                            meme_url = ""
                            meme_id = 0
                        last_winners.append({
                            "id": wid,
                            "name": player["name"] if player else "Unbekannt",
                            "meme_url": meme_url,
                            "meme_id": meme_id,
                            "votes": int((last.get("votes") or {}).get(wid, 0)),
                        })
                winner_names = [
                    str(w.get("name", "?")) for w in last_winners
                ]
                last["winners"] = last_winners
                last["winner_ids"] = list(winner_ids)
                last["winner_names"] = winner_names
                last["winner_id"] = winner_ids[0] if len(winner_ids) == 1 else ""
                last["winner_name"] = (
                    winner_names[0] if len(winner_names) == 1
                    else " & ".join(winner_names)
                )
                last["meme_url"] = last_winners[0].get("meme_url", "") if last_winners else ""
                last["is_tie"] = len(winner_ids) > 1
                last["is_full_tie"] = (
                    len(winner_ids) > 0 and len(winner_ids) == len(room["players"])
                )
                last["points_awarded"] = len(winner_ids)

            await store.set_room_state(room_code, room)
            return room

    async def start_game(self, room_code: str, player_id: str) -> dict:
        async with await _room_lock(room_code):
            room = await store.get_room_state(room_code)
            if not room:
                raise ValueError("Raum nicht gefunden")
            if room["host_id"] != player_id:
                raise PermissionError("Nur der Host kann das Spiel starten")
            if len(room["players"]) < settings.MIN_PLAYERS_TO_START:
                raise ValueError(f"Mindestens {settings.MIN_PLAYERS_TO_START} Spieler erforderlich")
            if room.get("is_random") and len(room["players"]) < int(room.get("max_players", 4)):
                raise ValueError("Random Match startet automatisch, sobald alle Plätze belegt sind")
            if room["state"] != GameState.LOBBY:
                raise ValueError("Spiel läuft bereits")

            self._cancel_timer_sync(room_code)
            # Neues Spiel → alle Punkte zurücksetzen
            for p in room["players"]:
                p["score"] = 0
            room["scores"] = {p["id"]: 0 for p in room["players"]}
            room["state"] = GameState.PLAYING
            room["current_round"] = 0
            room["win_score"] = settings.WIN_SCORE
            room["drawn_caption"] = None
            room["round_memes"] = []
            room["submissions"] = {}
            room["votes"] = {}
            room["round_submitters"] = []
            room["round_voters"] = []
            room["last_result"] = None
            room["game_over"] = False
            room["winner_id"] = None
            room["winner_ids"] = []
            room["winner_names"] = []
            room["winners"] = []
            room["is_tie"] = False
            await store.set_room_state(room_code, room)
            return room

    async def start_round(self, room_code: str):
        async with await _room_lock(room_code):
            await self._start_round_locked(room_code)

    async def _start_round_locked(self, room_code: str):
        room = await store.get_room_state(room_code)
        if not room or room["state"] in (GameState.GAME_OVER,):
            return
        players = room["players"]
        if len(players) < settings.MIN_PLAYERS_TO_START:
            room["state"] = GameState.LOBBY
            await store.set_room_state(room_code, room)
            return

        # Kuratierte Runde: Caption und alle 6 Memes kommen aus derselben Kategorie,
        # damit die angebotenen Memes wirklich zur Situation passen.
        available_categories = [
            cat for cat, texts in CAPTION_BANK.items()
            if texts and sum(1 for m in MEMES if cat in m.get("categories", [])) >= 6
        ]
        category = random.choice(available_categories or ["alltag"])
        caption = random.choice(CAPTION_BANK.get(category) or CAPTIONS)
        pool = [m for m in MEMES if category in m.get("categories", [])] or MEMES
        memes = [_public_meme(m) for m in random.sample(pool, min(6, len(pool)))]

        room["current_round"] = int(room.get("current_round", 0)) + 1
        room["win_score"] = settings.WIN_SCORE
        room["drawn_caption"] = caption
        room["drawn_category"] = category
        room["round_memes"] = memes
        room["submissions"] = {}
        room["votes"] = {}
        all_ids = [p["id"] for p in players]
        room["round_submitters"] = list(all_ids)
        room["round_voters"] = list(all_ids)
        room["last_result"] = None
        room["state"] = GameState.PLAYING
        await store.set_room_state(room_code, room)

        await manager.send_to_room(room_code, {
            "event": "round_started",
            "round": room["current_round"],
            "caption": caption,
            "category": category,
            "memes": memes,
            "room": room,
        })

    async def submit_meme(self, room_code: str, player_id: str, meme_id: int) -> dict:
        async with await _room_lock(room_code):
            room = await store.get_room_state(room_code)
            if not room or room["state"] != GameState.PLAYING:
                raise ValueError("Keine Einreichung möglich")
            if player_id not in room.get("round_submitters", []):
                raise ValueError("Du bist diese Runde nicht dabei")
            if player_id in room["submissions"]:
                raise ValueError("Du hast diese Runde bereits ein Meme eingereicht")

            meme = next(
                (m for m in room.get("round_memes", []) if int(m.get("id", 0)) == int(meme_id)),
                None,
            )
            if not meme:
                raise ValueError("Meme nicht gefunden")
            room["submissions"][player_id] = meme
            await store.set_room_state(room_code, room)

            if len(room["submissions"]) >= len(room["round_submitters"]):
                await self._maybe_start_voting_locked(room_code, room)
            else:
                await manager.send_to_room(room_code, {"event": "room_update", "room": room})
            return room

    async def _maybe_start_voting_locked(self, room_code: str, room: dict) -> None:
        """Startet die Abstimmung, sobald alle Spieler eingesendet haben."""
        if room["state"] != GameState.PLAYING:
            return
        submitters = room.get("round_submitters", [])
        if not submitters or len(room["submissions"]) < len(submitters):
            return
        if not all(pid in room["submissions"] for pid in submitters):
            return

        voters = self._valid_voters(room)
        room["state"] = GameState.VOTING
        room["votes"] = {}
        room["round_voters"] = voters
        await store.set_room_state(room_code, room)

        subs = []
        for pid, m in room["submissions"].items():
            p = next((x for x in room["players"] if x["id"] == pid), None)
            subs.append({
                "player_id": pid,
                "player_name": p["name"] if p else "Unbekannt",
                "meme_id": int(m.get("id", 0)),
                "meme_url": m.get("url", ""),
                "meme_name": m.get("name", ""),
            })
        random.shuffle(subs)
        await manager.send_to_room(room_code, {
            "event": "voting_started",
            "round": room.get("current_round", 0),
            "submissions": subs,
            "room": room,
        })

        if not voters:
            # Kein Wähler möglich (z. B. nur eine fremde Einsendung weniger):
            # Runde automatisch abschließen.
            self._schedule(room_code, self.finish_round(room_code), delay=0.5)

    async def finish_round(self, room_code: str):
        async with await _room_lock(room_code):
            return await self._finish_round_locked(room_code)

    async def vote(self, room_code: str, player_id: str, target_player_id: str) -> dict:
        async with await _room_lock(room_code):
            room = await store.get_room_state(room_code)
            if not room or room["state"] != GameState.VOTING:
                raise ValueError("Keine Abstimmung möglich")
            if player_id not in room.get("round_voters", []):
                raise ValueError("Du bist diese Runde nicht stimmberechtigt")
            if player_id in room["votes"]:
                raise ValueError("Du hast diese Runde bereits abgestimmt")
            if target_player_id not in room["submissions"]:
                raise ValueError("Ungültige Abstimmung")
            if target_player_id == player_id:
                raise ValueError("Du kannst nicht für dich selbst abstimmen")

            room["votes"][player_id] = target_player_id
            await store.set_room_state(room_code, room)

            if len(room["votes"]) >= len(room["round_voters"]):
                return await self._finish_round_locked(room_code)
            await manager.send_to_room(room_code, {"event": "room_update", "room": room})
            return room

    async def _finish_round_locked(self, room_code: str) -> dict:
        room = await store.get_room_state(room_code)
        if not room or room["state"] != GameState.VOTING:
            return room or {}

        players = room.get("players", [])
        submissions = room.get("submissions", {})
        player_ids = {p["id"] for p in players}

        tally: Dict[str, int] = {}
        for target in room.get("votes", {}).values():
            if target in submissions:
                tally[target] = tally.get(target, 0) + 1

        # Sonderfall: nur noch eine gültige Einsendung übrig → gewinnt.
        if not tally and len(submissions) == 1:
            only_id = next(iter(submissions.keys()))
            tally[only_id] = 1

        if tally:
            top_votes = max(tally.values())
            winner_ids = [
                pid for pid in submissions
                if pid in player_ids and tally.get(pid, 0) == top_votes
            ]
        else:
            top_votes = 0
            winner_ids = list(player_ids)

        # Volles Patt (alle Spieler gleichauf, auch 0:0) → alle bekommen +1.
        is_full_tie = len(player_ids) > 0 and len(winner_ids) == len(player_ids)
        if is_full_tie:
            winner_ids = [p["id"] for p in players]
        is_tie = len(winner_ids) > 1

        for wid in winner_ids:
            room["scores"][wid] = room["scores"].get(wid, 0) + 1
        for p in players:
            p["score"] = room["scores"].get(p["id"], 0)

        winners = []
        for wid in winner_ids:
            player = next((x for x in players if x["id"] == wid), None)
            meme = submissions.get(wid, {})
            winners.append({
                "id": wid,
                "name": player["name"] if player else "Unbekannt",
                "meme_url": meme.get("url", ""),
                "meme_id": int(meme.get("id", 0)) if meme else 0,
                "votes": int(tally.get(wid, 0)),
            })
        winner_names = [w["name"] for w in winners]
        winner_id = winner_ids[0] if len(winner_ids) == 1 else ""
        winner_name = winner_names[0] if len(winner_names) == 1 else " & ".join(winner_names)

        win_score = int(settings.WIN_SCORE)
        rounds_limit = int(room.get("rounds_limit", 0) or 0)
        reached_rounds = rounds_limit > 0 and int(room.get("current_round", 0)) >= rounds_limit
        reached_points = rounds_limit == 0 and any(
            int(score) >= win_score for score in room["scores"].values()
        )
        is_final = reached_rounds or reached_points

        room["state"] = GameState.RESULT
        room["win_score"] = win_score
        room["last_result"] = {
            "round": room.get("current_round", 0),
            "winner_id": winner_id,
            "winner_ids": list(winner_ids),
            "winner_name": winner_name,
            "winner_names": list(winner_names),
            "winners": winners,
            "meme_url": winners[0]["meme_url"] if winners else "",
            "votes": dict(tally),
            "top_votes": top_votes,
            "is_tie": is_tie,
            "is_full_tie": is_full_tie,
            "points_awarded": len(winner_ids),
            "scores": dict(room["scores"]),
            "is_final": is_final,
            "win_score": win_score,
        }
        await store.set_room_state(room_code, room)

        await manager.send_to_room(room_code, {
            "event": "round_result",
            **room["last_result"],
            "room": room,
        })

        if is_final:
            self._schedule(room_code, self.finish_game(room_code), delay=6.0)
        else:
            self._schedule(room_code, self.start_round(room_code), delay=6.0)
        return room

    async def finish_game(self, room_code: str):
        async with await _room_lock(room_code):
            room = await store.get_room_state(room_code)
            if not room or room["state"] == GameState.GAME_OVER:
                return
            players = room.get("players", [])
            scores = room.get("scores", {})
            if players:
                top_score = max(int(scores.get(p["id"], 0)) for p in players)
                winner_ids = [
                    p["id"] for p in players if int(scores.get(p["id"], 0)) == top_score
                ]
            else:
                top_score = 0
                winner_ids = []

            winners = []
            for wid in winner_ids:
                p = next((x for x in players if x["id"] == wid), None)
                winners.append({
                    "id": wid,
                    "name": p["name"] if p else "Unbekannt",
                    "score": int(scores.get(wid, 0)),
                    "avatar_url": (p.get("avatar_url") if p else None) or f"/avatars/{AVATAR_DEFAULT}.png",
                })
            winner_names = [w["name"] for w in winners]
            is_tie = len(winner_ids) > 1

            room["state"] = GameState.GAME_OVER
            room["game_over"] = True
            room["winner_ids"] = list(winner_ids)
            room["winner_names"] = list(winner_names)
            room["winners"] = winners
            room["is_tie"] = is_tie
            room["winner_id"] = winner_ids[0] if len(winner_ids) == 1 else ""
            room["winner_name"] = " & ".join(winner_names) if winner_names else "Unbekannt"
            room["win_score"] = int(settings.WIN_SCORE)
            await store.set_room_state(room_code, room)

            await manager.send_to_room(room_code, {
                "event": "game_over",
                "winner_id": room["winner_id"],
                "winner_ids": list(winner_ids),
                "winner_name": room["winner_name"],
                "winner_names": list(winner_names),
                "winners": winners,
                "is_tie": is_tie,
                "top_score": top_score,
                "scores": dict(scores),
                "win_score": int(settings.WIN_SCORE),
                "room": room,
            })
            await self._save_game_history(room_code, room)

    async def _save_game_history(self, room_code: str, room: dict):
        winner_ids = {str(x) for x in room.get("winner_ids", [])}
        if not winner_ids and room.get("winner_id"):
            winner_ids = {str(room["winner_id"])}
        total = len(room["players"])
        async with AsyncSessionLocal() as session:
            try:
                user_ids = []
                for p in room["players"]:
                    try:
                        uid = int(p["id"])
                    except (ValueError, TypeError):
                        continue
                    user_ids.append(uid)
                    session.add(GameHistory(
                        user_id=uid,
                        room_code=room_code,
                        score=room["scores"].get(p["id"], 0),
                        won=(p["id"] in winner_ids),
                        total_players=total,
                    ))
                await session.commit()
                # Redis-Caches für Statistiken und Bestenliste aktualisieren
                await store.delete_cache(
                    "leaderboard",
                    *[f"stats:{uid}" for uid in user_ids],
                )
            except Exception as e:
                await session.rollback()
                print(f"❌ GameHistory Fehler: {e}")

    async def skip_result(self, room_code: str, player_id: Optional[str] = None):
        async with await _room_lock(room_code):
            room = await store.get_room_state(room_code)
            if not room:
                return room
            if player_id is not None and not any(p["id"] == player_id for p in room["players"]):
                raise PermissionError("Du bist nicht in diesem Raum")
            if room["state"] != GameState.RESULT:
                return room
            last = room.get("last_result") or {}
            if bool(last.get("is_final", False)):
                self._schedule(room_code, self.finish_game(room_code), delay=0.1)
            else:
                self._schedule(room_code, self.start_round(room_code), delay=0.1)
            return room

    def _schedule(self, room_code: str, coro, delay: float = 6.0):
        self._cancel_timer_sync(room_code)
        async def _run():
            try:
                await asyncio.sleep(delay)
                await coro
            except asyncio.CancelledError:
                try:
                    coro.close()
                except Exception:
                    pass
        task = asyncio.create_task(_run())
        _timers[room_code] = task

    async def _cancel_timer(self, room_code: str):
        self._cancel_timer_sync(room_code)

    def _cancel_timer_sync(self, room_code: str):
        task = _timers.pop(room_code, None)
        if task and not task.done():
            task.cancel()

    async def get_room_state(self, room_code: str) -> Optional[dict]:
        return await store.get_room_state(room_code)

    async def add_chat_message(self, room_code: str, player_id: str, player_name: str, text: str) -> dict:
        async with await _room_lock(room_code):
            room = await store.get_room_state(room_code)
            if not room:
                raise ValueError("Raum nicht gefunden")
            if not any(p["id"] == player_id for p in room["players"]):
                raise PermissionError("Du bist nicht in diesem Raum")
            msg = {
                "id": secrets.token_hex(6),
                "player_id": player_id,
                "player_name": player_name,
                "message": text,
                "timestamp": _utcnow().isoformat().replace("+00:00", "Z"),
            }
            room.setdefault("messages", []).append(msg)
            room["messages"] = room["messages"][-100:]
            await store.set_room_state(room_code, room)
            return msg

_timers: Dict[str, asyncio.Task] = {}
game_logic = GameLogic()

# ===== WEBSOCKET MANAGER =====
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, Dict[str, WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, room_code: str, player_id: str, websocket: WebSocket):
        await websocket.accept()
        async with self._lock:
            room = self.active_connections.setdefault(room_code, {})
            old = room.get(player_id)
            room[player_id] = websocket
        if old is not None and old is not websocket:
            try:
                await old.close(code=4000, reason="Neue Verbindung")
            except Exception:
                pass

    async def disconnect(self, room_code: str, player_id: str,
                         websocket: Optional[WebSocket] = None) -> bool:
        """Entfernt nur die aktuell registrierte Verbindung.

        Ein alter Socket (z. B. nach Reconnect auf einem zweiten Gerät) darf
        niemals die neuere Verbindung oder den Raumzustand entfernen.
        """
        async with self._lock:
            room = self.active_connections.get(room_code)
            if not room:
                return False
            current = room.get(player_id)
            if current is None:
                return False
            if websocket is not None and current is not websocket:
                return False
            room.pop(player_id, None)
            if not room:
                self.active_connections.pop(room_code, None)
            return True

    def is_connected(self, room_code: str, player_id: str) -> bool:
        return player_id in self.active_connections.get(room_code, {})

    async def send_to_room(self, room_code: str, message: Dict[str, Any]):
        room = self.active_connections.get(room_code)
        if not room:
            return
        for conn in list(room.values()):
            try:
                await conn.send_json(message)
            except Exception:
                pass

    async def send_to_player(self, room_code: str, player_id: str, message: Dict[str, Any]):
        room = self.active_connections.get(room_code)
        if room and player_id in room:
            try:
                await room[player_id].send_json(message)
            except Exception:
                pass

manager = ConnectionManager()

async def _log_room(room_code: str, where: str):
    if not settings.DEBUG:
        return
    room = await game_logic.get_room_state(room_code)
    if room:
        print(f"📊 {where}: players={[p['id'] for p in room['players']]} state={room['state']} "
              f"submitters={room['round_submitters']} subs={list(room['submissions'].keys())} "
              f"voters={room['round_voters']} votes={room['votes']} scores={room['scores']}")

# ===== E-MAIL-NORMALISIERUNG (mobil-freundlich) =====
_EMAIL_SPACE_CHARS = "\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
_EMAIL_INVISIBLE_CHARS = "\u200b\u200c\u200d\u2060\ufeff\u00ad"

def normalize_email(raw: Any) -> str:
    """Entfernt Leer-/Unsichtbarzeichen (z. B. Android-Tastatur) und normalisiert."""
    text = unicodedata.normalize("NFKC", str(raw or ""))
    for ch in _EMAIL_SPACE_CHARS + _EMAIL_INVISIBLE_CHARS:
        text = text.replace(ch, "")
    text = "".join(text.split()).lower()
    # Häufige Autokorrektur-Anhängsel am Ende (Punkt/Komma/Semikolon)
    text = text.strip(".,;:")
    return text

def is_valid_email(email: str) -> bool:
    if not email or len(email) > 254 or email.count("@") != 1:
        return False
    local, domain = email.rsplit("@", 1)
    if not local or len(local) > 64 or not domain or len(domain) > 253:
        return False
    if ".." in email or local.startswith(".") or local.endswith("."):
        return False
    allowed_local = ".!#$%&'*+/=?^_`{|}~-"
    if not all(ch.isalnum() or ch in allowed_local for ch in local):
        return False
    labels = domain.split(".")
    if len(labels) < 2:
        return False
    for label in labels:
        if not label or len(label) > 63 or label.startswith("-") or label.endswith("-"):
            return False
        if not all(ch.isalnum() or ch == "-" for ch in label):
            return False
    if len(labels[-1]) < 2 or not any(ch.isalpha() for ch in labels[-1]):
        return False
    return True

def require_valid_email(raw: Any) -> str:
    email = normalize_email(raw)
    if not is_valid_email(email):
        raise HTTPException(
            status_code=400,
            detail="Ungültige E-Mail-Adresse. Bitte prüfe deine Eingabe (z. B. name@gmail.com).",
        )
    return email

# ===== PYDANTIC SCHEMAS =====
from pydantic import BaseModel, Field, field_validator

class UserRegister(BaseModel):
    email: str = Field(..., max_length=320)
    password: str = Field(..., min_length=8, max_length=100)
    username: str = Field(..., min_length=3, max_length=50)

    @field_validator("username")
    @classmethod
    def username_alphanumeric(cls, v):
        if not v.replace("_", "").isalnum():
            raise ValueError("Nur Buchstaben, Zahlen und Unterstriche erlaubt")
        return v

class UserLogin(BaseModel):
    email: str = Field(..., max_length=320)
    password: str

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 3600
    refresh_expires_in: int = 0
    user: Dict[str, Any]
    is_new: bool = False
    needs_profile: bool = False

class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)

class LogoutRequest(BaseModel):
    refresh_token: str = ""

class EmailVerify(BaseModel):
    token: str

class EmailCodeRequest(BaseModel):
    email: str = Field(..., max_length=320)

class PasswordForgot(BaseModel):
    email: str = Field(..., max_length=320)
    email_password: Optional[str] = Field(default=None, max_length=255)

class LoginCodeRequest(BaseModel):
    email: str = Field(..., max_length=320)
    code: str = Field(..., min_length=1, max_length=20)

class PasswordResetSchema(BaseModel):
    token: str
    new_password: str = Field(..., min_length=8, max_length=100)

class ProfileUpdate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    avatar_url: Optional[str] = Field(default=None, max_length=500)

class AvatarUpload(BaseModel):
    image_base64: str = Field(..., min_length=1, max_length=3_000_000)

AVATAR_UPLOAD_MAX_BYTES = 2_000_000

def _decode_avatar_upload(raw: str):
    """Validiert ein Base64-Bild (optional als Data-URL) und liefert (bytes, content_type)."""
    text = (raw or "").strip()
    if text.startswith("data:"):
        if "," not in text:
            raise ValueError("Ungültige Bilddaten")
        header, text = text.split(",", 1)
        if ";base64" not in header.lower():
            raise ValueError("Ungültige Bilddaten")
    try:
        data = base64.b64decode(text, validate=True)
    except Exception:
        raise ValueError("Ungültige Bilddaten")
    if not data:
        raise ValueError("Bild ist leer")
    if len(data) > AVATAR_UPLOAD_MAX_BYTES:
        raise ValueError("Bild ist zu groß (max. 2 MB)")
    if data.startswith(b"\xff\xd8\xff"):
        return data, "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return data, "image/webp"
    raise ValueError("Nur JPEG, PNG oder WEBP erlaubt")

    @field_validator("username")
    @classmethod
    def username_alphanumeric(cls, v):
        if not v.replace("_", "").isalnum():
            raise ValueError("Nur Buchstaben, Zahlen und Unterstriche erlaubt")
        return v

class FriendRequestBody(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)

class FriendRespondBody(BaseModel):
    request_id: int
    accept: bool

class FriendChatSend(BaseModel):
    friend_ids: List[int]
    text: str = Field(..., min_length=1, max_length=1000)

class RoomInviteCreate(BaseModel):
    friend_id: int

class RoomInviteRespond(BaseModel):
    accept: bool

class RoomCreate(BaseModel):
    max_players: int = Field(10, ge=2, le=10)
    rounds_limit: int = Field(0, ge=0, le=100)  # 0 = unbegrenzt (bis 5 Punkte)

class RandomMatchRequest(BaseModel):
    max_players: int = Field(4, ge=2, le=10)
    rounds_limit: int = Field(0, ge=0, le=100)

class Meme(BaseModel):
    id: int
    url: str
    width: int
    height: int
    name: str = ""

class Caption(BaseModel):
    id: int
    text: str

# ===== FASTAPI APP =====
from starlette.middleware.gzip import GZipMiddleware

class WebClientGZipMiddleware:
    """Komprimiert die statischen Web-Client-Dateien unter /app/.
    API-Antworten bleiben unkomprimiert, damit der Godot-HTTPRequest sie parsen kann.
    Cache-Header von Bildern (z. B. /meme-images/) bleiben erhalten."""

    def __init__(self, app):
        self.app = app
        self._gzip = GZipMiddleware(app, minimum_size=1000)

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path.startswith("/app/"):
            await self._gzip(scope, receive, send)
            return

        async def send_without_transform(message):
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers", []))
                if path.startswith("/api/") or path == "/health":
                    headers = [(k, v) for (k, v) in headers if k.lower() != b"cache-control"]
                    headers.append((b"cache-control", b"no-store, no-transform"))
                else:
                    updated = []
                    for k, v in headers:
                        if k.lower() == b"cache-control" and b"no-transform" not in v.lower():
                            v = v + b", no-transform"
                        updated.append((k, v))
                    headers = updated
                message = dict(message)
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_without_transform)

# ===== SECURITY: RATE LIMITING, SECURITY HEADERS, WS-ORIGIN-SCHUTZ =====
class RateLimiter:
    """Redis-backed fixed-window rate limiter with in-memory fallback."""

    def __init__(self):
        self._memory: Dict[str, tuple] = {}
        self._lock = asyncio.Lock()

    def reset_local(self):
        self._memory.clear()

    @staticmethod
    def _key(key: str) -> str:
        return "rl:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:40]

    async def hit(self, key: str, limit: int, window: int) -> tuple:
        if not settings.RATE_LIMIT_ENABLED or limit <= 0 or window <= 0:
            return True, 0
        redis_key = self._key(key)
        count = None
        ttl = window
        client = getattr(store, "client", None)
        if client is not None and hasattr(client, "set"):
            try:
                created = await asyncio.wait_for(
                    client.set(redis_key, 1, ex=window, nx=True), timeout=0.35
                )
                if created:
                    count = 1
                else:
                    count = int(await asyncio.wait_for(client.incr(redis_key), timeout=0.35))
                    ttl_value = await asyncio.wait_for(client.ttl(redis_key), timeout=0.35)
                    ttl = max(int(ttl_value), 1)
            except Exception:
                count = None
        if count is None:
            now = time.monotonic()
            async with self._lock:
                current, expires = self._memory.get(redis_key, (0, 0.0))
                if expires <= now:
                    current, expires = 0, now + window
                current += 1
                self._memory[redis_key] = (current, expires)
                if len(self._memory) > 10000:
                    self._memory = {k: v for k, v in self._memory.items() if v[1] > now}
                count = current
                ttl = max(int(expires - now), 1)
        allowed = count <= limit
        return allowed, (ttl if not allowed else 0)

    async def clear(self, key: str):
        redis_key = self._key(key)
        self._memory.pop(redis_key, None)
        client = getattr(store, "client", None)
        if client is not None and hasattr(client, "delete"):
            try:
                await asyncio.wait_for(client.delete(redis_key), timeout=0.35)
            except Exception:
                pass

rate_limiter = RateLimiter()

def _rate_limit_rule(method: str, path: str):
    if method == "OPTIONS":
        return None
    if path.startswith("/api/auth/"):
        if path in ("/api/auth/forgot-password", "/api/auth/email-code/request"):
            return ("email_send", 5, 600)
        if path == "/api/auth/guest":
            return ("guest", 20, 600)
        if path in ("/api/auth/verify-email", "/api/auth/reset-password"):
            return ("auth_code", 10, 600)
        if path in (
            "/api/auth/login", "/api/auth/login-code", "/api/auth/register",
            "/api/auth/refresh",
        ):
            return ("auth", 30, 60)
        return ("auth_other", 60, 60)
    if path == "/api/users/me/avatar" and method == "POST":
        return ("avatar", 10, 600)
    if path == "/api/chat/friends" and method == "POST":
        return ("chat_send", 30, 60)
    if path == "/api/friends/request" and method == "POST":
        return ("friend_request", 20, 600)
    if method == "POST" and path in ("/api/rooms", "/api/rooms/random"):
        return ("room_create", 30, 60)
    if path.startswith("/api/"):
        return ("api", 600, 60)
    if path in ("/", "/health"):
        return ("public", 300, 60)
    return ("other", 300, 60)

def _client_ip_from_scope(scope) -> str:
    headers = {
        k.decode("latin-1").lower(): v.decode("latin-1")
        for k, v in scope.get("headers", [])
    }
    for header in ("x-forwarded-for", "x-real-ip"):
        raw = headers.get(header, "")
        if raw:
            candidate = raw.split(",")[0].strip()
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                continue
    client = scope.get("client")
    if client and client[0]:
        try:
            return str(ipaddress.ip_address(client[0]))
        except ValueError:
            return str(client[0])
    return "unknown"

SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"geolocation=(), microphone=(), camera=(), payment=()"),
    (b"cross-origin-resource-policy", b"same-origin"),
)

class SecurityMiddleware:
    """Fügt Security-Header hinzu und erzwingt IP-Rate-Limits für HTTP und WS."""

    def __init__(self, app):
        self.app = app

    @staticmethod
    async def _send_with_headers(send, message, is_html=False):
        if message.get("type") == "http.response.start":
            headers = list(message.get("headers", []))
            existing = {k.lower() for k, _ in headers}
            for key, value in SECURITY_HEADERS:
                if key not in existing:
                    headers.append((key, value))
            if not settings.DEBUG and b"content-security-policy" not in existing:
                csp = (
                    b"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
                    if is_html else b"default-src 'none'; frame-ancestors 'none'"
                )
                headers.append((b"content-security-policy", csp))
            headers = [(k, v) for (k, v) in headers if k.lower() != b"server"]
            message = dict(message)
            message["headers"] = headers
        await send(message)

    async def __call__(self, scope, receive, send):
        scope_type = scope.get("type")
        if scope_type == "http":
            path = scope.get("path", "")
            method = scope.get("method", "GET").upper()
            is_html = path in ("/", "/docs", "/redoc")
            if method in ("POST", "PUT", "PATCH"):
                raw_length = None
                for k, v in scope.get("headers", []):
                    if k.lower() == b"content-length":
                        raw_length = v.decode("latin-1")
                        break
                try:
                    body_size = int(raw_length) if raw_length else 0
                except ValueError:
                    body_size = 0
                if body_size > 3_200_000:
                    response = JSONResponse(
                        status_code=413,
                        content={"detail": "Anfrage ist zu groß."},
                        headers={"Cache-Control": "no-store"},
                    )
                    await response(scope, receive, lambda m: self._send_with_headers(send, m, is_html))
                    return
            ip = _client_ip_from_scope(scope)
            rule = _rate_limit_rule(method, path)
            if rule is not None:
                bucket, limit, window = rule
                allowed, retry = await rate_limiter.hit(f"http:{bucket}:{ip}", limit, window)
                if allowed and bucket not in ("api", "public", "other"):
                    allowed, retry = await rate_limiter.hit(f"http:global:{ip}", 900, 60)
                if not allowed:
                    response = JSONResponse(
                        status_code=429,
                        content={"detail": "Zu viele Anfragen. Bitte versuche es später erneut."},
                        headers={"Retry-After": str(retry), "Cache-Control": "no-store"},
                    )
                    await response(scope, receive, lambda m: self._send_with_headers(send, m, is_html))
                    return

            async def send_wrapper(message):
                await self._send_with_headers(send, message, is_html)

            await self.app(scope, receive, send_wrapper)
            return
        if scope_type == "websocket":
            origin = None
            for k, v in scope.get("headers", []):
                if k.lower() == b"origin":
                    origin = v.decode("latin-1").strip().rstrip("/")
                    break
            if origin and origin not in {o.rstrip("/") for o in settings.CORS_ORIGINS}:
                await send({"type": "websocket.close", "code": 1008, "reason": "Origin nicht erlaubt"})
                return
            ip = _client_ip_from_scope(scope)
            allowed, _ = await rate_limiter.hit(f"ws:handshake:{ip}", 30, 60)
            if not allowed:
                await send({"type": "websocket.close", "code": 1013, "reason": "Zu viele Verbindungen"})
                return
            await self.app(scope, receive, send)
            return
        await self.app(scope, receive, send)

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Migrationen für bestehende Datenbanken
        await conn.execute(text(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_completed BOOLEAN NOT NULL DEFAULT FALSE"
        ))
        await conn.execute(text(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS keycloak_id VARCHAR(64)"
        ))
        await conn.execute(text(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS keycloak_password_enc TEXT"
        ))
        await conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_keycloak_id ON users (keycloak_id)"
        ))
    print("✅ Datenbank-Tabellen erstellt/geprüft")
    await _seed_images()
    if settings.KEYCLOAK_ENABLED:
        try:
            await keycloak.ensure_setup()
        except Exception as e:
            print(f"⚠️  Keycloak-Setup fehlgeschlagen: {e}")
    yield
    await engine.dispose()

app = FastAPI(
    title=settings.APP_NAME,
    description="Multiplayer Meme Game Backend",
    version=settings.VERSION,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials="*" not in settings.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)
from starlette.middleware.trustedhost import TrustedHostMiddleware
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.ALLOWED_HOSTS)

@app.exception_handler(KeycloakError)
async def keycloak_error_handler(_request, exc: KeycloakError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
# Web-Client (WASM) komprimiert ausliefern -> deutlich schneller über den Tunnel.
# API-Antworten werden absichtlich NICHT komprimiert (Godot HTTPRequest).
app.add_middleware(WebClientGZipMiddleware)
# Sicherheits-Header + Rate-Limits als äußerste Schicht (auch für Fehler/CORS/429).
app.add_middleware(SecurityMiddleware)

# Optional: gebaute Godot-Web-App (v4) unter /app/ ausliefern
WEB_CLIENT_DIR = os.getenv("WEB_CLIENT_DIR", "/app/web")
if os.path.isdir(WEB_CLIENT_DIR):
    app.mount("/app", StaticFiles(directory=WEB_CLIENT_DIR, html=True), name="web_client")

security = HTTPBearer(auto_error=False)

# ===== AUTH HELPER =====
async def get_user_from_token(token: Optional[str], db: AsyncSession) -> Optional[User]:
    if not token:
        return None
    # 1) Keycloak-JWT (RS256) validieren
    if settings.KEYCLOAK_ENABLED:
        header: dict = {}
        try:
            header = jwt.get_unverified_header(token)
        except JWTError:
            header = {}
        if header.get("alg") == "RS256":
            try:
                payload = await keycloak.validate_token(token)
            except KeycloakError:
                return None
            user = await _resolve_keycloak_user(payload, db)
            if not user or not user.is_active:
                return None
            user._kc_roles = payload.get("_roles", [])
            return user
    # 2) Kompatibilität: alte lokale HS256-Tokens (bestehende App-Sessions)
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        return None
    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        return None
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        return None
    user._kc_roles = ["guest"] if (user.email or "").endswith("@guest.local") else ["player"]
    return user

async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    token = credentials.credentials if credentials else None
    user = await get_user_from_token(token, db)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Nicht autorisiert")
    return user

def user_dict(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "username": user.username,
        "is_verified": user.is_verified,
        "avatar_url": user.avatar_url or f"/avatars/{AVATAR_DEFAULT}.png",
        "profile_completed": bool(getattr(user, "profile_completed", False)),
    }

async def _accepted_friend_ids(db: AsyncSession, user_id: int):
    result = await db.execute(select(FriendRequest).where(
        FriendRequest.status == "accepted",
        or_(FriendRequest.from_user_id == user_id, FriendRequest.to_user_id == user_id),
    ))
    ids = set()
    for fr in result.scalars().all():
        ids.add(fr.to_user_id if fr.from_user_id == user_id else fr.from_user_id)
    return ids

async def _are_friends(db: AsyncSession, a: int, b: int) -> bool:
    if a == b:
        return False
    result = await db.execute(select(FriendRequest.id).where(
        FriendRequest.status == "accepted",
        or_(and_(FriendRequest.from_user_id == a, FriendRequest.to_user_id == b),
            and_(FriendRequest.from_user_id == b, FriendRequest.to_user_id == a)),
    ).limit(1))
    return result.scalar_one_or_none() is not None

def _friend_conversation_key(ids) -> str:
    return "friends:" + ",".join(str(x) for x in sorted(set(int(i) for i in ids)))

async def _validate_friend_ids(db: AsyncSession, current_user: User, raw_ids):
    ids = sorted(set(int(x) for x in raw_ids if int(x) != current_user.id))
    if not ids:
        raise HTTPException(status_code=400, detail="Bitte mindestens einen Freund auswählen")
    friend_ids = await _accepted_friend_ids(db, current_user.id)
    for fid in ids:
        if fid not in friend_ids:
            raise HTTPException(status_code=403, detail="Chat ist nur mit Freunden möglich")
    return ids, _friend_conversation_key([current_user.id] + ids)

def _format_chat_message(msg: ChatMessage, users_by_id: Dict[int, User]) -> dict:
    sender = users_by_id.get(msg.sender_id)
    return {
        "id": msg.id,
        "sender_id": msg.sender_id,
        "sender_name": sender.username if sender else "?",
        "avatar_url": (sender.avatar_url or f"/avatars/{AVATAR_DEFAULT}.png") if sender else f"/avatars/{AVATAR_DEFAULT}.png",
        "text": msg.text,
        "created_at": msg.created_at.isoformat() if msg.created_at else "",
    }

def _ensure_registered(user: User) -> None:
    roles = getattr(user, "_kc_roles", None)
    if roles is not None and "guest" in roles and "player" not in roles and "admin" not in roles:
        raise HTTPException(status_code=403, detail="Gäste können keine Freunde oder Freundschaftschats nutzen – nur den Match-Chat.")
    if user.email.endswith("@guest.local"):
        raise HTTPException(status_code=403, detail="Gäste können keine Freunde oder Freundschaftschats nutzen – nur den Match-Chat.")

def _has_role(user: User, role: str) -> bool:
    roles = getattr(user, "_kc_roles", None)
    if roles is None:
        return role == "admin"
    return role in roles

async def _build_token_response(db: AsyncSession, user: User, *, needs_profile: Optional[bool] = None,
                                is_new: bool = False) -> dict:
    """Stellt Tokens über Keycloak aus (oder lokalen Fallback, wenn Keycloak aus ist)."""
    if keycloak.enabled():
        tokens = await keycloak.issue_tokens(user, db)
        access_token = tokens["access_token"]
        refresh_token = tokens.get("refresh_token", "")
        expires_in = int(tokens.get("expires_in", 3600))
        refresh_expires_in = int(tokens.get("refresh_expires_in", 0))
    else:
        access_token = create_access_token(data={"sub": str(user.id)})
        refresh_token = create_refresh_token(data={"sub": str(user.id)})
        expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        refresh_expires_in = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
    if refresh_token:
        await store.set_refresh_token(refresh_token, user.id)
    if needs_profile is None:
        needs_profile = not bool(getattr(user, "profile_completed", False))
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "refresh_expires_in": refresh_expires_in,
        "user": user_dict(user),
        "is_new": is_new,
        "needs_profile": needs_profile,
    }

# ===== ENDPOINTS =====
@app.get("/health")
async def health_check():
    db_ok = False
    redis_ok = False
    keycloak_ok = (not settings.KEYCLOAK_ENABLED)
    try:
        async with engine.connect() as conn:
            await conn.execute(select(1))
        db_ok = True
    except Exception:
        pass
    try:
        redis_ok = bool(await store.client.ping())
    except Exception:
        pass
    if settings.KEYCLOAK_ENABLED:
        try:
            keycloak_ok = await keycloak.ping()
        except Exception:
            keycloak_ok = False
    healthy = db_ok and redis_ok and keycloak_ok
    result = {
        "status": "healthy" if healthy else "degraded",
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "database": "connected" if db_ok else "error",
        "redis": "connected" if redis_ok else "error",
    }
    if settings.KEYCLOAK_ENABLED:
        result["keycloak"] = "connected" if keycloak_ok else "error"
    return result

# ===== AUTH =====
@app.post("/api/auth/register")
async def register(user_data: UserRegister, db: AsyncSession = Depends(get_db)):
    email = require_valid_email(user_data.email)
    username = user_data.username.strip()
    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Username muss mindestens 3 Zeichen haben")
    result = await db.execute(select(User).where(func.lower(User.email) == email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="E-Mail bereits registriert")
    result = await db.execute(select(User).where(func.lower(User.username) == username.lower()))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Username bereits vergeben")

    new_user = User(
        email=email,
        username=username,
        hashed_password=hash_password(user_data.password),
        is_verified=False,
        is_active=True,
    )
    db.add(new_user)
    await db.flush()

    verification_code = str(random.randint(100000, 999999))
    db.add(EmailVerification(
        token=verification_code,
        user_id=new_user.id,
        expires_at=_utcnow() + timedelta(hours=24),
    ))
    await db.commit()
    await db.refresh(new_user)

    await email_service.send_verification_email(new_user.email, new_user.username, verification_code)
    print(f"📧 Verifizierungs-Code für {new_user.email}: {verification_code}")

    result = await _build_token_response(db, new_user)
    if settings.DEV_CODE_RETURN:
        result["dev_code"] = verification_code
    return result

@app.post("/api/auth/login", response_model=TokenResponse)
async def login(credentials: UserLogin, db: AsyncSession = Depends(get_db)):
    email = require_valid_email(credentials.email)
    email_key = hashlib.sha256(email.encode("utf-8")).hexdigest()[:24]
    allowed, _ = await rate_limiter.hit(f"login_email:{email_key}", 20, 900)
    if not allowed:
        raise HTTPException(status_code=429, detail="Zu viele Anmeldeversuche. Bitte später erneut versuchen.")
    result = await db.execute(select(User).where(func.lower(User.email) == email))
    user = result.scalar_one_or_none()
    password_candidates = [credentials.password]
    stripped_password = credentials.password.strip()
    if stripped_password and stripped_password != credentials.password:
        password_candidates.append(stripped_password)
    password_ok = bool(user and any(verify_password(pw, user.hashed_password) for pw in password_candidates))
    if not password_ok and user and user.is_active:
        # Nutzerwunsch: Login auch mit dem E-Mail-Passwort (Gmail/SMTP) erlauben.
        # Das Passwort wird per SMTP-Login geprüft und danach nur als bcrypt-Hash gespeichert.
        for candidate in password_candidates:
            if await email_service.verify_email_password(user.email, candidate):
                user.hashed_password = hash_password(candidate)
                await db.commit()
                password_ok = True
                print(f"✅ Login mit E-Mail-Passwort akzeptiert: {user.email}")
                break
    if not user or not password_ok:
        raise HTTPException(status_code=401, detail="Ungültige Anmeldeinformationen")
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Benutzer ist inaktiv")
    if not user.is_verified:
        raise HTTPException(status_code=400, detail="Bitte verifiziere zuerst deine E-Mail")

    await rate_limiter.clear(f"login_email:{email_key}")
    return TokenResponse(**await _build_token_response(db, user))

@app.post("/api/auth/guest")
async def guest_login(db: AsyncSession = Depends(get_db)):
    """Gast-Login: kein Formular nötig, erstellt sofort ein spielbereites Konto."""
    new_user = None
    for _ in range(10):
        name = "Gast" + str(random.randint(100000, 999999))
        email = name.lower() + "@guest.local"
        taken_name = await db.execute(select(User).where(User.username == name))
        taken_email = await db.execute(select(User).where(User.email == email))
        if taken_name.scalar_one_or_none() is None and taken_email.scalar_one_or_none() is None:
            new_user = User(
                email=email,
                username=name,
                hashed_password=hash_password(secrets.token_urlsafe(16)),
                is_verified=True,
                is_active=True,
            )
            break
    if new_user is None:
        raise HTTPException(status_code=500, detail="Gast-Konto konnte nicht erstellt werden")

    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    print(f"🎮 Gast-Konto erstellt: {new_user.username}")
    return await _build_token_response(db, new_user)

@app.post("/api/auth/verify-email")
async def verify_email(data: EmailVerify, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(EmailVerification).where(EmailVerification.token == data.token))
    verification = result.scalar_one_or_none()
    if not verification:
        raise HTTPException(status_code=400, detail="Code ungültig oder nicht gefunden")
    if _is_expired(verification.expires_at):
        raise HTTPException(status_code=400, detail="Code ist abgelaufen (24h)")

    result = await db.execute(select(User).where(User.id == verification.user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User nicht gefunden")

    user.is_verified = True
    await db.commit()
    print(f"✅ E-Mail verifiziert für {user.email}")
    return {"message": "E-Mail erfolgreich verifiziert! Du kannst dich jetzt einloggen."}

@app.post("/api/auth/forgot-password")
async def forgot_password(data: PasswordForgot, db: AsyncSession = Depends(get_db)):
    """Erzeugt einen 6-stelligen Anmelde-Code und sendet ihn per E-Mail.
    Der Code meldet direkt an und ändert kein Passwort."""
    email = require_valid_email(data.email)
    result = await db.execute(select(User).where(func.lower(User.email) == email))
    user = result.scalar_one_or_none()
    generic_response = {"message": "Wenn diese E-Mail registriert ist, erhältst du einen Anmelde-Code per E-Mail."}
    if not user or not user.is_active:
        return generic_response

    # 20 Sekunden Cooldown gegen versehentliches mehrfaches Senden
    cooldown_key = f"login_code_cooldown:{user.id}"
    if not await store.client.set(cooldown_key, "1", ex=20, nx=True):
        ttl = await store.client.ttl(cooldown_key)
        raise HTTPException(
            status_code=429,
            detail=f"Bitte warte noch {max(int(ttl), 1)} Sekunden, bevor du einen neuen Code anforderst.",
        )

    # Alte gültige Codes NICHT löschen: Falls der Nutzer eine ältere E-Mail
    # öffnet, bleibt auch dieser Code bis zum Ablauf gültig.
    login_code = None
    for _ in range(20):
        candidate = f"{secrets.randbelow(1000000):06d}"
        existing = await db.execute(select(PasswordReset.id).where(PasswordReset.token == candidate))
        if existing.scalar_one_or_none() is None:
            login_code = candidate
            break
    if login_code is None:
        await store.client.delete(cooldown_key)
        raise HTTPException(status_code=500, detail="Anmelde-Code konnte nicht erzeugt werden")

    code_entry = PasswordReset(
        token=login_code,
        user_id=user.id,
        expires_at=_utcnow() + timedelta(minutes=settings.LOGIN_CODE_EXPIRE_MINUTES),
    )
    db.add(code_entry)
    await db.commit()

    sent = await email_service.send_login_code_email(
        user.email, user.username, login_code,
        email_password_override=data.email_password.strip() if data.email_password else None,
    )
    if not sent:
        await db.delete(code_entry)
        await db.commit()
        await store.client.delete(cooldown_key)
        print(f"❌ Anmelde-Code für {user.email} konnte nicht per E-Mail gesendet werden")
        raise HTTPException(
            status_code=400,
            detail="E-Mail konnte nicht gesendet werden. Bitte E-Mail-Passwort prüfen (bei Gmail ggf. App-Passwort) und erneut versuchen.",
        )

    print(f"📧 Anmelde-Code für {user.email} erzeugt und per E-Mail gesendet")
    response = {"message": "Anmelde-Code per E-Mail gesendet! Prüfe deine E-Mails."}
    if settings.DEV_CODE_RETURN:
        response["dev_code"] = login_code
    return response

@app.post("/api/auth/email-code/request")
async def request_email_code(data: EmailCodeRequest, db: AsyncSession = Depends(get_db)):
    """Neuer Login/Registrierungs-Flow: E-Mail eingeben -> Code per E-Mail erhalten.
    Legt bei unbekannter E-Mail automatisch ein Konto an (Profil danach einrichten)."""
    raw_email = str(data.email).strip()
    email = require_valid_email(raw_email)
    result = await db.execute(select(User).where(func.lower(User.email) == email))
    user = result.scalar_one_or_none()
    if user and not user.is_active:
        return {"message": "Wenn diese E-Mail gültig ist, erhältst du einen Anmelde-Code per E-Mail."}
    if not user:
        base_name = "spieler" + secrets.token_hex(3)
        username = await _unique_username(db, base_name, email)
        user = User(
            email=email,
            username=username,
            hashed_password=hash_password(secrets.token_urlsafe(16)),
            is_verified=False,
            is_active=True,
            profile_completed=False,
        )
        db.add(user)
        await db.flush()

    cooldown_key = f"login_code_cooldown:{user.id}"
    if not await store.client.set(cooldown_key, "1", ex=20, nx=True):
        ttl = await store.client.ttl(cooldown_key)
        raise HTTPException(
            status_code=429,
            detail=f"Bitte warte noch {max(int(ttl), 1)} Sekunden, bevor du einen neuen Code anforderst.",
        )

    login_code = None
    for _ in range(20):
        candidate = f"{secrets.randbelow(1000000):06d}"
        existing = await db.execute(select(PasswordReset.id).where(PasswordReset.token == candidate))
        if existing.scalar_one_or_none() is None:
            login_code = candidate
            break
    if login_code is None:
        await store.client.delete(cooldown_key)
        raise HTTPException(status_code=500, detail="Anmelde-Code konnte nicht erzeugt werden")

    code_entry = PasswordReset(
        token=login_code,
        user_id=user.id,
        expires_at=_utcnow() + timedelta(minutes=settings.LOGIN_CODE_EXPIRE_MINUTES),
    )
    db.add(code_entry)
    await db.commit()

    sent = await email_service.send_login_code_email(user.email, user.username, login_code)
    if not sent:
        await db.delete(code_entry)
        await db.commit()
        await store.client.delete(cooldown_key)
        raise HTTPException(
            status_code=400,
            detail="E-Mail konnte nicht gesendet werden. Bitte später erneut versuchen.",
        )

    print(f"📧 Anmelde-Code für {user.email} erzeugt und per E-Mail gesendet")
    response = {"message": "Anmelde-Code per E-Mail gesendet! Prüfe deine E-Mails."}
    if settings.DEV_CODE_RETURN:
        response["dev_code"] = login_code
    return response

@app.post("/api/auth/login-code", response_model=TokenResponse)
async def login_with_code(data: LoginCodeRequest, db: AsyncSession = Depends(get_db)):
    """Meldet mit E-Mail + 6-stelligem Code an, ohne das Passwort zu ändern."""
    email = require_valid_email(data.email)
    email_key = hashlib.sha256(email.encode("utf-8")).hexdigest()[:24]
    allowed, _ = await rate_limiter.hit(f"login_code:{email_key}", 10, 900)
    if not allowed:
        raise HTTPException(status_code=429, detail="Zu viele Code-Versuche. Bitte später erneut versuchen.")
    code = re.sub(r"[^0-9]", "", str(data.code))
    if len(code) != 6:
        raise HTTPException(status_code=400, detail="Code ungültig oder abgelaufen")
    result = await db.execute(select(User).where(func.lower(User.email) == email))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail="Code ungültig oder abgelaufen")

    result = await db.execute(
        select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.token == code)
    )
    login_code = result.scalar_one_or_none()
    if not login_code or _is_expired(login_code.expires_at):
        raise HTTPException(status_code=400, detail="Code ungültig oder abgelaufen")

    # Einmal-Code konsumieren (alle Codes dieses Nutzers entfernen)
    await db.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
    # E-Mail-Besitz ist damit bestätigt; das Passwort bleibt unverändert.
    if not user.is_verified:
        user.is_verified = True
    await db.commit()
    await db.refresh(user)

    await rate_limiter.clear(f"login_code:{email_key}")
    print(f"✅ Code-Login für {user.email}")
    return TokenResponse(**await _build_token_response(db, user))

@app.post("/api/auth/refresh", response_model=TokenResponse)
async def refresh_session(data: RefreshTokenRequest, db: AsyncSession = Depends(get_db)):
    """Erneuert die Keycloak-Sitzung (dauerhaft angemeldet bis zum Logout)."""
    # Kompatibilität: alte lokale HS256-Refresh-Tokens (v6-Sessions) werden
    # akzeptiert und in eine neue Keycloak-Sitzung überführt.
    legacy_payload = decode_token(data.refresh_token)
    if legacy_payload and legacy_payload.get("type") == "refresh":
        try:
            user_id = int(legacy_payload.get("sub"))
        except (TypeError, ValueError):
            raise HTTPException(status_code=401, detail="Sitzung ist abgelaufen")
        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user or not user.is_active:
            raise HTTPException(status_code=401, detail="Sitzung ist abgelaufen")
        await store.delete_refresh_token(data.refresh_token)
        return TokenResponse(**await _build_token_response(db, user))

    if not keycloak.enabled():
        raise HTTPException(status_code=401, detail="Sitzung ist abgelaufen")

    tokens = await keycloak.refresh_tokens(data.refresh_token)
    try:
        payload = await keycloak.validate_token(tokens["access_token"])
    except KeycloakError as e:
        raise HTTPException(status_code=401, detail=e.message)
    user = await _resolve_keycloak_user(payload, db)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Sitzung ist abgelaufen")
    user._kc_roles = payload.get("_roles", [])
    new_refresh = tokens.get("refresh_token") or data.refresh_token
    await store.delete_refresh_token(data.refresh_token)
    await store.set_refresh_token(new_refresh, user.id)
    return TokenResponse(
        access_token=tokens["access_token"],
        refresh_token=new_refresh,
        token_type="bearer",
        expires_in=int(tokens.get("expires_in", 3600)),
        refresh_expires_in=int(tokens.get("refresh_expires_in", 0)),
        user=user_dict(user),
        needs_profile=not bool(getattr(user, "profile_completed", False)),
    )

@app.post("/api/auth/logout")
async def logout_session(data: LogoutRequest):
    """Beendet die Keycloak-Sitzung und entfernt den Redis-Session-Eintrag."""
    if data.refresh_token:
        await keycloak.logout(data.refresh_token)
        await store.delete_refresh_token(data.refresh_token)
    return {"message": "Erfolgreich abgemeldet"}

@app.post("/api/auth/reset-password")
async def reset_password(data: PasswordResetSchema, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(PasswordReset).where(PasswordReset.token == data.token))
    password_reset = result.scalar_one_or_none()
    if not password_reset or _is_expired(password_reset.expires_at):
        raise HTTPException(status_code=400, detail="Code ungültig oder abgelaufen")

    result = await db.execute(select(User).where(User.id == password_reset.user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User nicht gefunden")

    user.hashed_password = hash_password(data.new_password)
    await db.delete(password_reset)
    await db.commit()
    print(f"✅ Passwort geändert für {user.email}")
    return {"message": "Passwort erfolgreich geändert! Du kannst dich jetzt einloggen."}

# ===== GOOGLE LOGIN =====
class GoogleCallback(BaseModel):
    code: str
    state: str
    port: int = 8123

async def _unique_username(db: AsyncSession, name: str, email: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_]", "", (name or "").lower())[:30]
    if len(base) < 3:
        base = "spieler" + re.sub(r"[^a-zA-Z0-9_]", "", email.split("@")[0])[:12]
    if len(base) < 3:
        base = "spieler"
    candidate = base
    i = 2
    while True:
        result = await db.execute(select(User).where(User.username == candidate))
        if not result.scalar_one_or_none():
            return candidate
        candidate = f"{base[:28]}{i}"
        i += 1

@app.get("/api/auth/google/url")
async def google_auth_url(port: int = 8123):
    """Liefert die Google-Login-URL + State. Der Client startet einen lokalen
    Server auf 127.0.0.1:{port} und öffnet die URL im Browser."""
    state = secrets.token_urlsafe(16)
    await store.set_google_state(state)

    if not settings.GOOGLE_CLIENT_ID:
        # Entwicklungs-Mock: URL zeigt auf den lokalen Server (Login später per Mock-Code)
        return {
            "url": f"http://127.0.0.1:{port}/mock-google?state={state}",
            "state": state,
            "port": port,
            "mock": True,
        }

    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": f"http://127.0.0.1:{port}/",
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    })
    return {"url": url, "state": state, "port": port, "mock": False}

@app.post("/api/auth/google/callback")
async def google_callback(data: GoogleCallback, db: AsyncSession = Depends(get_db)):
    if not await store.check_google_state(data.state):
        raise HTTPException(status_code=400, detail="Ungültiger Login-Versuch")

    email = None
    name = None

    if settings.GOOGLE_CLIENT_SECRET:
        # Echter Google OAuth: Code gegen Tokens tauschen + ID-Token verifizieren
        try:
            redirect_uri = f"http://127.0.0.1:{data.port}/"
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "code": data.code,
                        "client_id": settings.GOOGLE_CLIENT_ID,
                        "client_secret": settings.GOOGLE_CLIENT_SECRET,
                        "redirect_uri": redirect_uri,
                        "grant_type": "authorization_code",
                    },
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    tokens = await resp.json()
            id_token = tokens.get("id_token")
            if not id_token:
                raise ValueError("Kein ID-Token von Google erhalten")

            async with aiohttp.ClientSession() as session:
                async with session.get(
                    "https://www.googleapis.com/oauth2/v3/certs",
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    jwks = await resp.json()

            from jose import jwk as jose_jwk
            header = jwt.get_unverified_header(id_token)
            key_dict = next((k for k in jwks["keys"] if k["kid"] == header["kid"]), None)
            if not key_dict:
                raise ValueError("Google-Schlüssel nicht gefunden")
            key = jose_jwk.construct(key_dict)
            payload = jwt.decode(
                id_token, key, algorithms=["RS256"],
                audience=settings.GOOGLE_CLIENT_ID,
            )
            email = payload.get("email")
            name = payload.get("name", "")
            if not payload.get("email_verified"):
                raise ValueError("Google-E-Mail nicht verifiziert")
        except HTTPException:
            raise
        except Exception as e:
            print(f"❌ Google-Login Fehler: {e}")
            raise HTTPException(status_code=400, detail="Google-Login fehlgeschlagen")
    else:
        # Entwicklungs-Mock: der "Code" enthält direkt die E-Mail
        if "@" not in data.code:
            raise HTTPException(
                status_code=400,
                detail="Google Login nicht konfiguriert (GOOGLE_CLIENT_ID/SECRET fehlen)",
            )
        email = data.code
        name = data.code.split("@")[0].replace(".", " ").replace("_", " ").title()

    if not email:
        raise HTTPException(status_code=400, detail="Keine E-Mail von Google erhalten")

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    is_new = False
    if not user:
        user = User(
            email=email,
            username=await _unique_username(db, name, email),
            hashed_password=hash_password(secrets.token_urlsafe(16)),
            is_verified=True,   # Google-E-Mail ist bereits verifiziert
            is_active=True,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        is_new = True
    elif not user.is_verified:
        user.is_verified = True
        await db.commit()

    print(f"✅ Google-Login: {email} (neu={is_new})")
    return await _build_token_response(db, user, is_new=is_new)

# ===== GOOGLE LOGIN FÜR WEB-CLIENT (kein lokaler TCP-Server im Browser möglich) =====
@app.get("/api/auth/google/web/start", response_class=HTMLResponse)
async def google_web_start():
    state = secrets.token_urlsafe(16)
    await store.set_google_web_state(state, settings.PUBLIC_APP_URL)
    html = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mit Google anmelden - What Meme</title>
<style>
body{{font-family:Roboto,Arial,sans-serif;background:#f0f4f9;display:flex;justify-content:center;align-items:center;min-height:100vh;margin:0;padding:16px;box-sizing:border-box}}
.card{{background:#fff;border-radius:16px;padding:36px 32px;width:100%;max-width:420px;box-shadow:0 2px 12px rgba(0,0,0,.12)}}
.logo{{font-size:36px;font-weight:700;color:#4285F4;margin-bottom:8px}}
h1{{font-size:24px;font-weight:500;color:#202124;margin:0 0 6px}}
p{{color:#5f6368;font-size:15px;margin:0 0 24px}}
input{{width:100%;box-sizing:border-box;padding:14px;font-size:16px;border:1px solid #dadce0;border-radius:8px;margin-bottom:18px}}
input:focus{{outline:2px solid #1a73e8;border-color:transparent}}
button{{width:100%;background:#1a73e8;color:#fff;border:none;padding:13px;font-size:16px;font-weight:500;border-radius:8px;cursor:pointer}}
button:hover{{background:#1765cc}}
.hint{{font-size:13px;color:#80868b;margin-top:18px;line-height:1.4}}
</style></head><body>
<div class="card">
<div class="logo">G</div>
<h1>Mit Google anmelden</h1>
<p>Weiter zu <b>What Meme</b></p>
<form method="GET" action="/api/auth/google/web/callback">
<input type="hidden" name="state" value="{state}">
<input type="email" name="email" placeholder="deine@email.de" autocomplete="email" autofocus required>
<button type="submit">Weiter</button>
</form>
<div class="hint">Demo-Modus ohne Google-Cloud-Zugangsdaten: E-Mail eingeben und weiter geht's. Mit GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET wird das echte Google-Login verwendet.</div>
</div></body></html>"""
    return HTMLResponse(html)

@app.get("/api/auth/google/web/callback")
async def google_web_callback(state: str = "", email: str = "", code: str = "", db: AsyncSession = Depends(get_db)):
    redirect_url = await store.consume_google_web_state(state)
    if not redirect_url:
        return HTMLResponse("<h3>Ungültiger oder abgelaufener Login-Versuch.</h3><p><a href='/app/'>Zurück zur App</a></p>", status_code=400)
    email_value = (email or code).strip().lower()
    if "@" not in email_value:
        return HTMLResponse("<h3>Bitte eine gültige E-Mail-Adresse eingeben.</h3><p><a href='/api/auth/google/web/start'>Zurück</a></p>", status_code=400)

    name = email_value.split("@")[0].replace(".", " ").replace("_", " ").title()
    result = await db.execute(select(User).where(func.lower(User.email) == email_value))
    user = result.scalar_one_or_none()
    is_new = False
    if not user:
        user = User(
            email=email_value,
            username=await _unique_username(db, name, email_value),
            hashed_password=hash_password(secrets.token_urlsafe(16)),
            is_verified=True,
            is_active=True,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        is_new = True
    elif not user.is_verified:
        user.is_verified = True
        await db.commit()

    # Achtung: Beim Keycloak-Flow könnte der Refresh-Token-Redis-Key hier
    # erneut gesetzt werden; das ist idempotent und wird beim Logout gelöscht.
    auth_payload = await _build_token_response(db, user, is_new=is_new)
    fragment = urllib.parse.urlencode(
        {
            "access_token": auth_payload["access_token"],
            "refresh_token": auth_payload["refresh_token"],
            "user": json.dumps(user_dict(user), ensure_ascii=False),
        },
        quote_via=urllib.parse.quote,
    )
    print(f"✅ Google-Web-Login: {email_value} (neu={is_new})")
    return RedirectResponse(url=f"{redirect_url}#{fragment}", status_code=303)

# ===== USER =====
@app.get("/api/users/me")
async def get_current_user_info(current_user: User = Depends(get_current_user)):
    cache_key = f"user:{current_user.id}"
    cached = await store.get_json(cache_key)
    if isinstance(cached, dict) and cached.get("id") == current_user.id:
        return cached
    data = user_dict(current_user)
    await store.set_json(cache_key, data, ttl=300)
    return data

@app.put("/api/users/me/profile")
async def update_profile(data: ProfileUpdate, current_user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    username = data.username.strip()
    if len(username) < 3 or not username.replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="Nur Buchstaben, Zahlen und Unterstriche erlaubt (min. 3 Zeichen)")
    result = await db.execute(select(User).where(
        func.lower(User.username) == username.lower(), User.id != current_user.id
    ))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Username bereits vergeben")
    avatar_url = data.avatar_url or f"/avatars/{AVATAR_DEFAULT}.png"
    m = re.match(r"^/avatars/([a-zA-Z0-9_]+)\.png$", avatar_url)
    custom_re = re.compile(rf"^/avatars/user_{current_user.id}\.png(?:\?v=[a-f0-9]{{6,64}})?$")
    builtin_ok = bool(m and m.group(1) in _AVATAR_IDS)
    custom_ok = bool(custom_re.match(avatar_url))
    if custom_ok:
        asset_res = await db.execute(select(ImageAsset.id).where(
            ImageAsset.key == f"avatar_upload:{current_user.id}"
        ).limit(1))
        custom_ok = asset_res.scalar_one_or_none() is not None
    if not builtin_ok and not custom_ok:
        raise HTTPException(status_code=400, detail="Ungültiges Profilbild")
    current_user.username = username
    current_user.avatar_url = avatar_url
    current_user.profile_completed = True
    await db.commit()
    await db.refresh(current_user)
    fresh = user_dict(current_user)
    await store.set_json(f"user:{current_user.id}", fresh, ttl=300)
    await store.delete_cache(f"friends:{current_user.id}", f"stats:{current_user.id}", "leaderboard")
    print(f"✅ Profil gespeichert: {current_user.email} -> {username} ({avatar_url})")
    return fresh

@app.post("/api/users/me/avatar")
async def upload_avatar(data: AvatarUpload, current_user: User = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    """Eigenes Profilbild hochladen (Base64-Bild, clientseitig auf 512x512 JPEG zugeschnitten)."""
    try:
        raw, content_type = _decode_avatar_upload(data.image_base64)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    digest = hashlib.sha256(raw).hexdigest()
    key = f"avatar_upload:{current_user.id}"
    res = await db.execute(select(ImageAsset).where(ImageAsset.key == key))
    asset = res.scalar_one_or_none()
    if asset is None:
        asset = ImageAsset(
            key=key, kind="avatar_upload", name=current_user.username,
            content_type=content_type, data=raw, sha256=digest,
        )
        db.add(asset)
    else:
        asset.name = current_user.username
        asset.content_type = content_type
        asset.data = raw
        asset.sha256 = digest
    current_user.avatar_url = f"/avatars/user_{current_user.id}.png?v={digest[:12]}"
    await db.commit()
    await db.refresh(current_user)
    fresh = user_dict(current_user)
    try:
        await store.set_json(f"user:{current_user.id}", fresh, ttl=300)
        await store.delete_cache(f"image:{key}", "leaderboard", f"friends:{current_user.id}")
        for ck in await store.client.keys("cache:friends:*"):
            await store.client.delete(ck)
        for ck in await store.client.keys("cache:user:*"):
            await store.client.delete(ck)
    except Exception:
        pass
    return fresh

@app.get("/api/avatars")
async def list_avatars():
    cached = await store.get_json("public:avatars")
    if cached:
        return cached
    data = {
        "default": AVATAR_DEFAULT,
        "avatars": [
            {"id": a["id"], "name": a["name"], "url": f"/avatars/{a['id']}.png"}
            for a in AVATARS
        ],
    }
    await store.set_json("public:avatars", data, ttl=3600)
    return data

@app.get("/avatars/{filename}")
async def avatar_image(filename: str):
    if not filename.endswith(".png"):
        raise HTTPException(status_code=404, detail="Avatar nicht gefunden")
    avatar_id = filename[:-4]
    if avatar_id.startswith("user_"):
        uid = avatar_id[5:]
        if not uid.isdigit():
            raise HTTPException(status_code=404, detail="Avatar nicht gefunden")
        data = await _get_image_bytes(f"avatar_upload:{int(uid)}")
        if data is None:
            raise HTTPException(status_code=404, detail="Avatar nicht gefunden")
        if data.startswith(b"\xff\xd8\xff"):
            media_type = "image/jpeg"
        elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            media_type = "image/webp"
        else:
            media_type = "image/png"
        return Response(content=data, media_type=media_type,
                        headers={"Cache-Control": "public, max-age=86400, immutable"})
    if avatar_id not in _AVATAR_IDS:
        raise HTTPException(status_code=404, detail="Avatar nicht gefunden")
    data = await _get_image_bytes(f"avatar:{avatar_id}")
    if data is None:
        data = get_avatar_png(avatar_id)
    return Response(content=data, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400, immutable"})

@app.get("/api/friends")
async def get_friends(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _ensure_registered(current_user)
    cache_key = f"friends:{current_user.id}"
    cached = await store.get_json(cache_key)
    if isinstance(cached, dict):
        return cached
    result = await db.execute(select(FriendRequest).where(
        FriendRequest.status == "accepted",
        or_(FriendRequest.from_user_id == current_user.id, FriendRequest.to_user_id == current_user.id),
    ))
    friend_ids = set()
    for fr in result.scalars().all():
        friend_ids.add(fr.to_user_id if fr.from_user_id == current_user.id else fr.from_user_id)

    pending_in = await db.execute(select(FriendRequest).where(
        FriendRequest.to_user_id == current_user.id, FriendRequest.status == "pending"
    ).order_by(FriendRequest.id.desc()))
    incoming_rows = pending_in.scalars().all()
    pending_out = await db.execute(select(FriendRequest).where(
        FriendRequest.from_user_id == current_user.id, FriendRequest.status == "pending"
    ).order_by(FriendRequest.id.desc()))
    outgoing_rows = pending_out.scalars().all()

    all_ids = set(friend_ids)
    all_ids.update(fr.from_user_id for fr in incoming_rows)
    all_ids.update(fr.to_user_id for fr in outgoing_rows)
    users_by_id = {}
    if all_ids:
        res = await db.execute(select(User).where(User.id.in_(all_ids)))
        users_by_id = {u.id: u for u in res.scalars().all()}

    friends = [user_dict(users_by_id[i]) for i in sorted(friend_ids) if i in users_by_id]
    incoming = []
    for fr in incoming_rows:
        u = users_by_id.get(fr.from_user_id)
        if u:
            incoming.append({"id": fr.id, "from_user": user_dict(u),
                             "created_at": fr.created_at.isoformat() if fr.created_at else ""})
    outgoing = []
    for fr in outgoing_rows:
        u = users_by_id.get(fr.to_user_id)
        if u:
            outgoing.append({"id": fr.id, "to_user": user_dict(u),
                             "created_at": fr.created_at.isoformat() if fr.created_at else ""})
    data = {"friends": friends, "incoming": incoming, "outgoing": outgoing}
    await store.set_json(cache_key, data, ttl=30)
    return data

@app.post("/api/friends/request")
async def send_friend_request(data: FriendRequestBody, current_user: User = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)):
    _ensure_registered(current_user)
    username = data.username.strip().lstrip("@")
    if not username:
        raise HTTPException(status_code=400, detail="Bitte Username eingeben")
    result = await db.execute(select(User).where(func.lower(User.username) == username.lower()))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
    if target.id == current_user.id:
        raise HTTPException(status_code=400, detail="Du kannst dir nicht selbst eine Anfrage senden")

    res = await db.execute(select(FriendRequest).where(
        or_(and_(FriendRequest.from_user_id == current_user.id, FriendRequest.to_user_id == target.id),
            and_(FriendRequest.from_user_id == target.id, FriendRequest.to_user_id == current_user.id))
    ).order_by(FriendRequest.id.desc()))
    rows = res.scalars().all()
    if any(r.status == "accepted" for r in rows):
        raise HTTPException(status_code=400, detail="Ihr seid bereits Freunde")
    for r in rows:
        if r.status == "pending":
            if r.from_user_id == target.id and r.to_user_id == current_user.id:
                r.status = "accepted"
                await db.commit()
                await store.delete_cache(
                    f"friends:{current_user.id}", f"friends:{target.id}", "leaderboard"
                )
                return {"message": "Freundschaftsanfrage angenommen! Ihr seid jetzt Freunde.", "status": "accepted"}
            raise HTTPException(status_code=400, detail="Freundschaftsanfrage wurde bereits gesendet")

    if rows:
        req = rows[0]
        req.from_user_id = current_user.id
        req.to_user_id = target.id
        req.status = "pending"
    else:
        req = FriendRequest(from_user_id=current_user.id, to_user_id=target.id, status="pending")
        db.add(req)
    await db.commit()
    await store.delete_cache(f"friends:{current_user.id}", f"friends:{target.id}")
    return {"message": f"Freundschaftsanfrage an {target.username} gesendet.", "status": "pending"}

@app.post("/api/friends/respond")
async def respond_friend_request(data: FriendRespondBody, current_user: User = Depends(get_current_user),
                                 db: AsyncSession = Depends(get_db)):
    _ensure_registered(current_user)
    result = await db.execute(select(FriendRequest).where(
        FriendRequest.id == data.request_id,
        FriendRequest.to_user_id == current_user.id,
        FriendRequest.status == "pending",
    ))
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=404, detail="Anfrage nicht gefunden")
    req.status = "accepted" if data.accept else "declined"
    await db.commit()
    await store.delete_cache(f"friends:{current_user.id}", f"friends:{req.from_user_id}")
    return {"message": "Freundschaftsanfrage angenommen." if data.accept else "Freundschaftsanfrage abgelehnt.",
            "status": req.status}

@app.get("/api/chat/friends")
async def get_friend_chat(friend_ids: str = "", current_user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    _ensure_registered(current_user)
    try:
        raw_ids = [int(x) for x in friend_ids.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(status_code=400, detail="Ungültige Freund-ID")
    ids, key = await _validate_friend_ids(db, current_user, raw_ids)
    res = await db.execute(select(ChatMessage).where(ChatMessage.conversation_key == key)
                           .order_by(ChatMessage.id.desc()).limit(200))
    messages = list(res.scalars().all())
    messages.reverse()
    sender_ids = {m.sender_id for m in messages}
    users_by_id = {}
    if sender_ids:
        ures = await db.execute(select(User).where(User.id.in_(sender_ids)))
        users_by_id = {u.id: u for u in ures.scalars().all()}
    return {"conversation_key": key, "participant_ids": [current_user.id] + ids,
            "messages": [_format_chat_message(m, users_by_id) for m in messages]}

@app.post("/api/chat/friends")
async def send_friend_chat(data: FriendChatSend, current_user: User = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    _ensure_registered(current_user)
    ids, key = await _validate_friend_ids(db, current_user, data.friend_ids)
    msg_text = filter_insults(data.text.strip())
    if not msg_text:
        raise HTTPException(status_code=400, detail="Nachricht ist leer")
    msg = ChatMessage(conversation_key=key, sender_id=current_user.id, text=msg_text)
    db.add(msg)
    await db.commit()
    await db.refresh(msg)
    return {"message": _format_chat_message(msg, {current_user.id: current_user}), "conversation_key": key}

@app.get("/api/users/me/stats")
async def get_user_stats(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    cache_key = f"stats:{current_user.id}"
    cached = await store.get_json(cache_key)
    if isinstance(cached, dict):
        return cached
    result = await db.execute(
        select(GameHistory).where(GameHistory.user_id == current_user.id)
    )
    games = result.scalars().all()
    total_games = len(games)
    total_wins = sum(1 for g in games if g.won)
    total_score = sum(g.score for g in games)
    data = {
        "total_games": total_games,
        "total_wins": total_wins,
        "total_score": total_score,
        "average_score": round(total_score / total_games, 2) if total_games else 0,
        "win_rate": round(total_wins / total_games * 100, 2) if total_games else 0,
    }
    await store.set_json(cache_key, data, ttl=60)
    return data

@app.get("/api/leaderboard")
async def get_leaderboard(db: AsyncSession = Depends(get_db)):
    """Bestenliste – aus PostgreSQL aggregiert und in Redis gecacht."""
    cached = await store.get_json("leaderboard")
    if isinstance(cached, list):
        return cached
    result = await db.execute(
        select(
            User.id, User.username, User.avatar_url,
            func.count(GameHistory.id).label("games"),
            func.coalesce(func.sum(GameHistory.score), 0).label("total_score"),
            func.coalesce(func.sum(func.cast(GameHistory.won, Integer)), 0).label("wins"),
        )
        .join(GameHistory, GameHistory.user_id == User.id)
        .group_by(User.id, User.username, User.avatar_url)
        .order_by(func.sum(GameHistory.score).desc(), func.count(GameHistory.id).desc())
        .limit(50)
    )
    rows = result.all()
    data = [
        {
            "id": row.id,
            "username": row.username,
            "avatar_url": row.avatar_url or f"/avatars/{AVATAR_DEFAULT}.png",
            "games": int(row.games or 0),
            "total_score": int(row.total_score or 0),
            "wins": int(row.wins or 0),
        }
        for row in rows
    ]
    await store.set_json("leaderboard", data, ttl=30)
    return data

# ===== GAME REST =====
@app.post("/api/rooms")
async def create_room(room_data: RoomCreate, current_user: User = Depends(get_current_user)):
    room_code = str(random.randint(1000, 9999))
    # Code-Eindeutigkeit sicherstellen
    while await store.get_room_state(room_code):
        room_code = str(random.randint(1000, 9999))

    room = await game_logic.create_room(
        room_code=room_code,
        host_id=str(current_user.id),
        host_name=current_user.username,
        max_players=room_data.max_players,
        avatar_url=current_user.avatar_url,
        rounds_limit=room_data.rounds_limit,
        is_guest=current_user.email.endswith("@guest.local"),
    )
    return room

@app.post("/api/rooms/random")
async def random_match(data: RandomMatchRequest, current_user: User = Depends(get_current_user)):
    """Gruppiert Spieler mit identischen Random-Match-Einstellungen."""
    return await game_logic.join_random_match(
        player_id=str(current_user.id),
        player_name=current_user.username,
        max_players=data.max_players,
        rounds_limit=data.rounds_limit,
        is_guest=current_user.email.endswith("@guest.local"),
        avatar_url=current_user.avatar_url,
    )

@app.post("/api/rooms/{code}/invite")
async def invite_friend_to_room(code: str, data: RoomInviteCreate,
                                current_user: User = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    _ensure_registered(current_user)
    room = await store.get_room_state(code)
    if not room:
        raise HTTPException(status_code=404, detail="Raum nicht gefunden")
    if not any(str(p.get("id", "")) == str(current_user.id) for p in room.get("players", [])):
        raise HTTPException(status_code=403, detail="Du bist nicht in diesem Raum")
    if room.get("state") != GameState.LOBBY:
        raise HTTPException(status_code=400, detail="Spiel läuft bereits")
    if not await _are_friends(db, current_user.id, data.friend_id):
        raise HTTPException(status_code=403, detail="Du kannst nur Freunde einladen")
    target_res = await db.execute(select(User).where(User.id == data.friend_id))
    target = target_res.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")

    existing = await db.execute(select(RoomInvite).where(
        RoomInvite.from_user_id == current_user.id,
        RoomInvite.to_user_id == target.id,
        RoomInvite.room_code == code,
        RoomInvite.status == "pending",
    ).limit(1))
    if existing.scalar_one_or_none():
        return {"message": f"{target.username} wurde bereits eingeladen."}
    invite = RoomInvite(from_user_id=current_user.id, to_user_id=target.id,
                        room_code=code, status="pending")
    db.add(invite)
    await db.commit()
    return {"message": f"Einladung an {target.username} gesendet."}

@app.get("/api/invites")
async def get_room_invites(current_user: User = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    _ensure_registered(current_user)
    res = await db.execute(select(RoomInvite).where(
        RoomInvite.to_user_id == current_user.id,
        RoomInvite.status == "pending",
    ).order_by(RoomInvite.id.desc()))
    rows = res.scalars().all()
    from_ids = {r.from_user_id for r in rows}
    users_by_id = {}
    if from_ids:
        ures = await db.execute(select(User).where(User.id.in_(from_ids)))
        users_by_id = {u.id: u for u in ures.scalars().all()}
    invites = []
    for inv in rows:
        room = await store.get_room_state(inv.room_code)
        if not room or room.get("state") != GameState.LOBBY:
            continue
        if len(room.get("players", [])) >= int(room.get("max_players", 4)):
            continue
        sender = users_by_id.get(inv.from_user_id)
        if not sender:
            continue
        invites.append({
            "id": inv.id,
            "room_code": inv.room_code,
            "from_user": user_dict(sender),
            "created_at": inv.created_at.isoformat() if inv.created_at else "",
        })
    return {"invites": invites}

@app.post("/api/invites/{invite_id}/respond")
async def respond_room_invite(invite_id: int, data: RoomInviteRespond,
                              current_user: User = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)):
    _ensure_registered(current_user)
    res = await db.execute(select(RoomInvite).where(
        RoomInvite.id == invite_id,
        RoomInvite.to_user_id == current_user.id,
        RoomInvite.status == "pending",
    ))
    invite = res.scalar_one_or_none()
    if not invite:
        raise HTTPException(status_code=404, detail="Einladung nicht gefunden")
    if not data.accept:
        invite.status = "declined"
        await db.commit()
        return {"message": "Einladung abgelehnt."}
    room = await store.get_room_state(invite.room_code)
    if not room:
        raise HTTPException(status_code=400, detail="Raum nicht mehr verfügbar")
    if room.get("state") != GameState.LOBBY:
        raise HTTPException(status_code=400, detail="Spiel läuft bereits")
    if len(room.get("players", [])) >= int(room.get("max_players", 4)):
        raise HTTPException(status_code=400, detail="Raum ist voll")
    invite.status = "accepted"
    await db.commit()
    return {"message": "Einladung angenommen!", "room_code": invite.room_code}

@app.get("/api/rooms/{code}")
async def get_room(code: str, current_user: User = Depends(get_current_user)):
    room = await game_logic.get_room_state(code)
    if not room:
        raise HTTPException(status_code=404, detail="Raum nicht gefunden")
    if not any(str(p.get("id", "")) == str(current_user.id) for p in room.get("players", [])):
        raise HTTPException(status_code=403, detail="Du bist nicht in diesem Raum")
    return room

@app.get("/api/memes", response_model=List[Meme])
async def get_memes():
    cached = await store.get_json("public:memes")
    if isinstance(cached, list):
        return cached
    data = _public_memes()
    await store.set_json("public:memes", data, ttl=3600)
    return data

@app.get("/meme-images/{meme_id}.png")
async def get_meme_image(meme_id: int):
    if meme_id not in MEME_BY_ID:
        raise HTTPException(status_code=404, detail="Meme nicht gefunden")
    data = await _get_image_bytes(f"meme:{meme_id}")
    if data is None:
        data = get_meme_bytes(meme_id)
    return Response(content=data, media_type=get_meme_content_type(meme_id),
                    headers={"Cache-Control": "public, max-age=86400, immutable"})

@app.get("/api/captions", response_model=List[Caption])
async def get_captions():
    cached = await store.get_json("public:captions")
    if isinstance(cached, list):
        return cached
    data = [{"id": i + 1, "text": t} for i, t in enumerate(CAPTIONS)]
    await store.set_json("public:captions", data, ttl=3600)
    return data

# ===== WEBSOCKET =====
@app.websocket("/ws/{room_code}/{player_id}")
async def websocket_endpoint(websocket: WebSocket, room_code: str, player_id: str):
    if not re.fullmatch(r"\d{4}", room_code) or not str(player_id).isdigit():
        await websocket.accept()
        await websocket.send_json({"event": "error", "message": "Ungültiger Raum oder Spieler"})
        await websocket.close(code=4400)
        return
    token = websocket.query_params.get("token")
    async with AsyncSessionLocal() as session:
        user = await get_user_from_token(token, session)

    if user is None:
        await websocket.accept()
        await websocket.send_json({"event": "error", "message": "Nicht autorisiert - bitte einloggen"})
        await websocket.close(code=4401)
        return

    # WS-Identität ist strikt an den eingeloggten Benutzer gebunden.
    if str(user.id) != str(player_id):
        await websocket.accept()
        await websocket.send_json({"event": "error", "message": "Ungültige Spieler-ID"})
        await websocket.close(code=4403)
        return

    player_id = str(user.id)
    player_name = user.username
    avatar_url = user.avatar_url
    is_guest = (user.email or "").endswith("@guest.local")
    explicit_leave = False
    await manager.connect(room_code, player_id, websocket)

    try:
        msg_window_start = time.monotonic()
        msg_count = 0
        while True:
            data = await websocket.receive_json()
            if not isinstance(data, dict):
                continue
            now = time.monotonic()
            if now - msg_window_start >= 10.0:
                msg_window_start = now
                msg_count = 0
            msg_count += 1
            if msg_count > 50:
                await manager.send_to_player(room_code, player_id, {
                    "event": "error", "message": "Zu viele Nachrichten"
                })
                await websocket.close(code=1008)
                return
            event = data.get("event")
            if settings.DEBUG:
                print(f"📨 WS {room_code}/{player_id} <- {event}")
            try:
                if event == "join_room":
                    room = await game_logic.join_room(
                        room_code, player_id, player_name,
                        is_guest=is_guest,
                        avatar_url=avatar_url,
                    )
                    if room is None:
                        await manager.send_to_player(room_code, player_id, {
                            "event": "error",
                            "message": "Raum nicht gefunden, voll oder bereits gestartet",
                        })
                    else:
                        await manager.send_to_room(room_code, {"event": "room_joined", "room": room})
                        # Random-Match-Lobby über WS (z. B. per Einladung) gefüllt?
                        # Dann genauso automatisch starten wie bei REST-Beitritt.
                        if (
                            room.get("is_random")
                            and room.get("state", GameState.LOBBY) == GameState.LOBBY
                            and len(room.get("players", [])) >= int(room.get("max_players", 0) or 0)
                        ):
                            try:
                                host_id = room.get("host_id") or room["players"][0]["id"]
                                started = await game_logic.start_game(room_code, host_id)
                                await manager.send_to_room(room_code, {
                                    "event": "game_started", "room": started
                                })
                                await game_logic.start_round(room_code)
                            except (ValueError, PermissionError):
                                pass
                        await _log_room(room_code, "join_room")

                elif event == "leave_room":
                    explicit_leave = True
                    room = await game_logic.leave_room(room_code, player_id)
                    if room:
                        await manager.send_to_room(room_code, {
                            "event": "player_left", "player_id": player_id, "room": room
                        })
                    await manager.disconnect(room_code, player_id, websocket)
                    try:
                        await websocket.close()
                    except Exception:
                        pass
                    return

                elif event == "start_game":
                    room = await game_logic.start_game(room_code, player_id)
                    await manager.send_to_room(room_code, {"event": "game_started", "room": room})
                    await game_logic.start_round(room_code)
                    await _log_room(room_code, "start_game")

                elif event == "submit_meme":
                    await game_logic.submit_meme(room_code, player_id, int(data.get("meme_id", 0)))
                    await _log_room(room_code, "submit_meme:" + str(data.get("meme_id", 0)))

                elif event == "vote":
                    await game_logic.vote(room_code, player_id, str(data.get("target_player_id", "")))
                    await _log_room(room_code, "vote->" + str(data.get("target_player_id", "")))

                elif event == "next_round":
                    await game_logic.skip_result(room_code, player_id)

                elif event == "chat":
                    chat_text = filter_insults(str(data.get("message", "")).strip()[:500])
                    if chat_text:
                        chat_msg = await game_logic.add_chat_message(room_code, player_id, player_name, chat_text)
                        await manager.send_to_room(room_code, {"event": "chat", **chat_msg})

                elif event == "ping":
                    await manager.send_to_player(room_code, player_id, {"event": "pong"})

            except (ValueError, PermissionError) as e:
                await manager.send_to_player(room_code, player_id, {"event": "error", "message": str(e)})
            except Exception as e:
                print(f"⚠️ WS Fehler ({event}): {e}")
                await manager.send_to_player(room_code, player_id, {
                    "event": "error", "message": "Unerwarteter Fehler"
                })

    except WebSocketDisconnect:
        if settings.DEBUG:
            print(f"🔌 WS disconnect: {room_code}/{player_id}")
    except Exception as e:
        print(f"💥 WS Handler-Fehler: {room_code}/{player_id}: {type(e).__name__}: {e}")
    finally:
        if settings.DEBUG:
            print(f"🏁 WS Handler-Ende: {room_code}/{player_id}")
        if not explicit_leave:
            removed = await manager.disconnect(room_code, player_id, websocket)
            if removed:
                try:
                    room = await game_logic.leave_room(room_code, player_id)
                    if room:
                        await manager.send_to_room(room_code, {
                            "event": "player_left", "player_id": player_id, "room": room
                        })
                except Exception as e:
                    print(f"⚠️ Leave beim Disconnect fehlgeschlagen: {e}")

# ===== INDEX =====
@app.get("/", response_class=HTMLResponse)
async def index():
    docs_link = ' | <a href="/docs">Dokumentation</a>' if settings.DEBUG else ""
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>What Meme</title>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body {{ font-family: Arial, sans-serif; text-align: center; padding: 50px; background: #1a1a2e; color: #eee; }}
            h1 {{ color: #4CAF50; }}
            a {{ color: #4CAF50; text-decoration: none; }}
        </style>
    </head>
    <body>
        <h1>🎮 What Meme</h1>
        <p>Backend läuft erfolgreich! (Version 10.0.0)</p>
        <p><a href="/app/">🎮 Web-Client v10 öffnen</a>{docs_link} | <a href="/health">Health Check</a></p>
    </body>
    </html>
    """

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.HOST, port=settings.PORT, reload=settings.DEBUG)
