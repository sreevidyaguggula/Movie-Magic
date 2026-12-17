"""Authentication, validation, and role-based access control for Movie Magic."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Callable

from flask import flash, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from services.dynamodb_service import DynamoDBService

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_REGEX = re.compile(r"^[0-9+\-\s]{7,15}$")


class AuthError(ValueError):
    """Raised when registration or authentication validation fails."""


class AuthService:
    """Handles customer and admin registration, login, and password security."""

    def __init__(self, db: DynamoDBService) -> None:
        self.db = db

    def register_customer(
        self,
        name: str,
        email: str,
        phone: str,
        password: str,
        confirm_password: str,
    ) -> dict[str, Any]:
        clean_name = " ".join(name.strip().split())
        clean_email = email.strip().lower()
        clean_phone = phone.strip()

        if len(clean_name) < 2 or len(clean_name) > 80:
            raise AuthError("Full name must be between 2 and 80 characters.")
        if not EMAIL_REGEX.match(clean_email):
            raise AuthError("Please enter a valid email address.")
        if not PHONE_REGEX.match(clean_phone):
            raise AuthError("Please enter a valid phone number (7 to 15 digits).")
        if len(password) < 8:
            raise AuthError("Password must be at least 8 characters long.")
        if password != confirm_password:
            raise AuthError("Passwords do not match.")

        existing = self.db.get_user_by_email(clean_email)
        if existing:
            raise AuthError("An account with this email already exists.")

        user_item = {
            "user_id": f"USR-{uuid.uuid4().hex[:12].upper()}",
            "name": clean_name,
            "email": clean_email,
            "phone": clean_phone,
            "password_hash": generate_password_hash(password),
            "role": "customer",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.db.create_user(user_item)
        return user_item

    def create_admin_user(
        self,
        name: str,
        email: str,
        phone: str,
        password: str,
    ) -> dict[str, Any]:
        clean_name = " ".join(name.strip().split())
        clean_email = email.strip().lower()
        clean_phone = phone.strip()

        if not EMAIL_REGEX.match(clean_email):
            raise AuthError("Invalid admin email address.")
        if len(password) < 8:
            raise AuthError("Admin password must be at least 8 characters.")

        existing = self.db.get_user_by_email(clean_email)
        if existing:
            raise AuthError("An account with this email already exists.")

        user_item = {
            "user_id": f"ADM-{uuid.uuid4().hex[:12].upper()}",
            "name": clean_name,
            "email": clean_email,
            "phone": clean_phone,
            "password_hash": generate_password_hash(password),
            "role": "admin",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.db.create_user(user_item)
        return user_item

    def authenticate(self, email: str, password: str, required_role: str | None = None) -> dict[str, Any]:
        clean_email = email.strip().lower()
        if not clean_email or not password:
            raise AuthError("Email and password are required.")

        user = self.db.get_user_by_email(clean_email)
        if not user or not check_password_hash(user.get("password_hash", ""), password):
            raise AuthError("Invalid email or password.")

        if required_role and user.get("role") != required_role:
            raise AuthError("You do not have permission to access this portal.")

        return user


def set_user_session(user: dict[str, Any]) -> None:
    """Persist authenticated user identity cleanly in Flask server-signed session."""
    session.clear()
    session.permanent = True
    session["user_id"] = user["user_id"]
    session["user_name"] = user["name"]
    session["user_email"] = user["email"]
    session["user_role"] = user.get("role", "customer")


def login_required(view: Callable) -> Callable:
    """Require an authenticated user session."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view: Callable) -> Callable:
    """Require an authenticated administrator session."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id") or session.get("user_role") != "admin":
            flash("Administrator authentication is required.", "danger")
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)

    return wrapped
