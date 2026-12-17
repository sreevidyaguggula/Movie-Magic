"""Authentication, password hashing, and role-based access tests."""

from __future__ import annotations


def test_customer_registration_login_and_logout(client):
    resp = client.post(
        "/register",
        data={
            "name": "Priya Nair",
            "email": "priya@example.com",
            "phone": "9876543210",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Welcome to Movie Magic, Priya Nair!" in resp.data

    # Verify password is stored hashed, never plaintext
    db = client.application.extensions["db"]
    user = db.get_user_by_email("priya@example.com")
    assert user is not None
    assert user["password_hash"] != "StrongPassword123!"
    assert user["role"] == "customer"

    # Logout
    logout_resp = client.post("/logout", follow_redirects=True)
    assert logout_resp.status_code == 200
    assert b"logged out safely" in logout_resp.data

    # Login again
    login_resp = client.post(
        "/login",
        data={"email": "priya@example.com", "password": "StrongPassword123!"},
        follow_redirects=True,
    )
    assert login_resp.status_code == 200
    assert b"Welcome back, Priya Nair!" in login_resp.data


def test_duplicate_email_rejected(client):
    payload = {
        "name": "User One",
        "email": "dup@example.com",
        "phone": "9876543210",
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    client.post("/register", data=payload)
    client.post("/logout")
    resp = client.post("/register", data=payload, follow_redirects=True)
    assert b"already exists" in resp.data


def test_customer_cannot_access_admin_or_admin_login(client):
    client.post(
        "/register",
        data={
            "name": "Normal User",
            "email": "normal@example.com",
            "phone": "9123456780",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    resp = client.get("/admin", follow_redirects=True)
    assert b"Administrator authentication is required" in resp.data

    client.post("/logout")
    resp2 = client.post(
        "/admin/login",
        data={"email": "normal@example.com", "password": "Password123!"},
        follow_redirects=True,
    )
    assert b"do not have permission" in resp2.data


def test_admin_login_succeeds(client):
    resp = client.post(
        "/admin/login",
        data={"email": "admin@moviemagic.local", "password": "AdminPassword123!"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Admin Dashboard" in resp.data
