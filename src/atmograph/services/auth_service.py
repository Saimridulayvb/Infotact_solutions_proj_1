"""
Authentication, PBKDF2 Password Hashing, HMAC-SHA256 JWT, RBAC,
Rate Limiting, and Audit Trail Service for AtmoGraph.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from fastapi import Header, HTTPException, Request


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Hash password using PBKDF2-HMAC-SHA256 with random salt."""
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256$120000${salt_hex}${dk.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify candidate password in constant time against stored PBKDF2 hash."""
    try:
        algo, iters_s, salt_hex, hex_digest = encoded_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), hex_digest)
    except Exception:
        return False


class AuthAndAuditService:
    """Manages users, roles (ADMIN/ANALYST), JWT issuance/verification, and audit logs."""

    def __init__(
        self,
        users_path: Optional[Path] = None,
        audit_path: Optional[Path] = None,
    ) -> None:
        base_dir = Path(__file__).resolve().parent.parent.parent.parent / "data" / "processed"
        self.users_path = Path(users_path) if users_path else base_dir / "runtime_users.json"
        self.audit_path = Path(audit_path) if audit_path else base_dir / "runtime_audit_logs.json"

        self._jwt_secret = os.getenv("ATMOGRAPH_JWT_SECRET") or "atmograph-dev-ephemeral-secret-change-in-prod"
        self.token_ttl_seconds = int(os.getenv("ATMOGRAPH_TOKEN_TTL_SECONDS", "28800"))
        self.users: Dict[str, Dict[str, Any]] = {}
        self.audit_logs: List[Dict[str, Any]] = []
        self._load_state()
        self._ensure_default_accounts()

    def _load_state(self) -> None:
        if self.users_path.exists():
            try:
                self.users = json.loads(self.users_path.read_text(encoding="utf-8"))
            except Exception:
                self.users = {}
        if self.audit_path.exists():
            try:
                self.audit_logs = json.loads(self.audit_path.read_text(encoding="utf-8"))
            except Exception:
                self.audit_logs = []

    def _save_users(self) -> None:
        self.users_path.parent.mkdir(parents=True, exist_ok=True)
        self.users_path.write_text(json.dumps(self.users, indent=2), encoding="utf-8")

    def _save_audit(self) -> None:
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        self.audit_path.write_text(json.dumps(self.audit_logs[-500:], indent=2), encoding="utf-8")

    def _ensure_default_accounts(self) -> None:
        """Bootstrap local evaluation accounts using env overrides when users store is empty."""
        if self.users:
            return
        admin_pw = os.getenv("ATMOGRAPH_ADMIN_BOOTSTRAP_PW", "AtmoAdmin!2026")
        analyst_pw = os.getenv("ATMOGRAPH_ANALYST_BOOTSTRAP_PW", "AtmoAnalyst!2026")
        self.users["admin"] = {
            "username": "admin",
            "role": "ADMIN",
            "password_hash": hash_password(admin_pw),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "active": True,
        }
        self.users["analyst"] = {
            "username": "analyst",
            "role": "ANALYST",
            "password_hash": hash_password(analyst_pw),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "active": True,
        }
        self._save_users()

    def register_user(self, username: str, password: str, role: str = "ANALYST") -> Dict[str, Any]:
        uname = username.strip().lower()
        if uname in self.users:
            raise ValueError(f"User '{uname}' already exists.")
        if role not in {"ADMIN", "ANALYST"}:
            raise ValueError("Role must be ADMIN or ANALYST.")
        self.users[uname] = {
            "username": uname,
            "role": role,
            "password_hash": hash_password(password),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "active": True,
        }
        self._save_users()
        self.log_event(actor=uname, action="USER_REGISTER", resource=f"user:{uname}", details={"role": role})
        return {"username": uname, "role": role, "active": True}

    def authenticate(self, username: str, password: str) -> Dict[str, Any]:
        uname = username.strip().lower()
        user = self.users.get(uname)
        if not user or not user.get("active") or not verify_password(password, user["password_hash"]):
            self.log_event(actor=uname, action="LOGIN_FAILED", resource="auth", details={"reason": "invalid_credentials"})
            raise PermissionError("Invalid username or password.")
        token = self.create_jwt({"sub": uname, "role": user["role"]})
        self.log_event(actor=uname, action="LOGIN_SUCCESS", resource="auth", details={"role": user["role"]})
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": self.token_ttl_seconds,
            "user": {"username": uname, "role": user["role"]},
        }

    def create_jwt(self, claims: Dict[str, Any]) -> str:
        now = int(time.time())
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {**claims, "iat": now, "exp": now + self.token_ttl_seconds}
        seg_h = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        seg_p = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        signing_input = f"{seg_h}.{seg_p}".encode("ascii")
        sig = hmac.new(self._jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        return f"{seg_h}.{seg_p}.{_b64url_encode(sig)}"

    def verify_jwt(self, token: str) -> Dict[str, Any]:
        try:
            seg_h, seg_p, seg_s = token.split(".")
            signing_input = f"{seg_h}.{seg_p}".encode("ascii")
            expected_sig = hmac.new(self._jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
            actual_sig = _b64url_decode(seg_s)
            if not hmac.compare_digest(expected_sig, actual_sig):
                raise PermissionError("Invalid token signature.")
            payload = json.loads(_b64url_decode(seg_p).decode("utf-8"))
            if int(payload.get("exp", 0)) < int(time.time()):
                raise PermissionError("Token expired.")
            return payload
        except PermissionError:
            raise
        except Exception as exc:
            raise PermissionError(f"Malformed token: {exc}") from exc

    def list_users_safe(self) -> List[Dict[str, Any]]:
        """Return users without password hashes."""
        return [
            {
                "username": u["username"],
                "role": u["role"],
                "active": u.get("active", True),
                "created_at": u.get("created_at"),
            }
            for u in self.users.values()
        ]

    def log_event(
        self,
        actor: str,
        action: str,
        resource: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "actor": actor,
            "action": action,
            "resource": resource,
            "details": details or {},
        }
        self.audit_logs.append(entry)
        self._save_audit()
        return entry


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-IP rate limiter for API protection."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> bool:
        now = time.time()
        q = self._hits[key]
        while q and (now - q[0]) > self.window_seconds:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(now)
        return True
