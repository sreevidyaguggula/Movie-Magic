"""Comprehensive tests for CSRF protection, search filters, and admin edit/delete workflows."""

from __future__ import annotations


import io
from pathlib import Path


def test_csrf_protection_rejects_missing_token(aws_env):
    aws_env.config["WTF_CSRF_ENABLED"] = True
    csrf_client = aws_env.test_client()
    resp = csrf_client.post(
        "/login",
        data={"email": "nobody@example.com", "password": "Password123!"},
    )
    assert resp.status_code == 400
    assert b"Security Token Expired" in resp.data
    aws_env.config["WTF_CSRF_ENABLED"] = False


def test_location_and_language_filters(client):
    resp_lang = client.get("/movies?language=Telugu")
    assert resp_lang.status_code == 200
    assert b"Pushpa 2: The Rule" in resp_lang.data

    resp_loc = client.get("/movies?location=Hyderabad")
    assert resp_loc.status_code == 200
    assert b"Pushpa 2: The Rule" in resp_loc.data

    resp_theatre = client.get("/theatres?city=Hyderabad&movie_id=MOV-PUSHPA-2")
    assert resp_theatre.status_code == 200
    assert b"Movie Magic IMAX Jubilee" in resp_theatre.data


def test_admin_edit_delete_search_and_guards(client):
    # Register a customer so manage_users search has data
    client.post(
        "/register",
        data={
            "name": "Kiran Rao",
            "email": "kiran@example.com",
            "phone": "9876501234",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    client.post("/logout")

    # Login as admin
    client.post(
        "/admin/login",
        data={"email": "admin@moviemagic.local", "password": "AdminPassword123!"},
    )

    # Search customer in /admin/users
    users_resp = client.get("/admin/users?q=kiran")
    assert users_resp.status_code == 200
    assert b"Kiran Rao" in users_resp.data

    # Add, edit, and delete a standalone movie (no shows)
    client.post(
        "/admin/movies",
        data={
            "movie_name": "Temp Film",
            "genre": "Drama",
            "language": "Hindi",
            "duration": "1h 50m",
            "rating": "7.5",
            "release_date": "2026-12-22",
            "poster_url": "/static/images/posters/midnight_cafe.svg",
            "description": "Temporary test film.",
        },
    )
    db = client.application.extensions["db"]
    temp_movie = [m for m in db.list_movies() if m["movie_name"] == "Temp Film"][0]

    edit_resp = client.post(
        f"/admin/movies/{temp_movie['movie_id']}/edit",
        data={
            "movie_name": "Temp Film Edited",
            "genre": "Thriller",
            "language": "Hindi",
            "duration": "1h 55m",
            "rating": "8.0",
            "release_date": "2026-12-22",
            "poster_url": "/static/images/posters/midnight_cafe.svg",
            "description": "Edited description.",
        },
        follow_redirects=True,
    )
    assert edit_resp.status_code == 200
    assert b"Temp Film Edited" in edit_resp.data

    del_resp = client.post(
        f"/admin/movies/{temp_movie['movie_id']}/delete",
        follow_redirects=True,
    )
    assert del_resp.status_code == 200
    assert b"Movie deleted successfully" in del_resp.data

    # Guard: cannot delete a movie that still has scheduled shows
    guard_resp = client.post(
        "/admin/movies/MOV-PUSHPA-2/delete",
        follow_redirects=True,
    )
    assert guard_resp.status_code == 200
    assert b"Cannot delete movie while active shows exist" in guard_resp.data

    # Deactivate & re-activate movie
    client.post("/admin/movies/MOV-DEVARA/toggle", follow_redirects=True)
    hidden_check = client.get("/movies")
    assert b"Devara" not in hidden_check.data
    client.post("/admin/movies/MOV-DEVARA/toggle", follow_redirects=True)
    visible_check = client.get("/movies")
    assert b"Devara" in visible_check.data

    # Upload poster file and sync ticket price
    svg_bytes = io.BytesIO(b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"></svg>')
    upload_resp = client.post(
        "/admin/movies/MOV-RRR/edit",
        data={
            "movie_name": "RRR",
            "genre": "Period",
            "language": "Telugu",
            "duration": "3h 07m",
            "rating": "9.2",
            "release_date": "2022-03-25",
            "ticket_price": "260",
            "poster_url": "/static/images/posters/rrr.svg",
            "poster_file": (svg_bytes, "rrr_custom.svg"),
            "is_active_present": "1",
            "is_active": "on",
            "sync_show_prices": "on",
            "description": "Updated epic description.",
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert upload_resp.status_code == 200
    rrr_updated = db.get_movie("MOV-RRR")
    assert rrr_updated["poster_url"].startswith("/static/uploads/posters/")
    assert rrr_updated["rating"] == "9.2"
    assert db.list_shows_by_movie("MOV-RRR")[0]["ticket_price"] == 260
    # Clean up uploaded test file
    uploaded_file = Path(client.application.root_path) / rrr_updated["poster_url"].lstrip("/")
    if uploaded_file.exists():
        uploaded_file.unlink()

    # Add, edit, and delete a standalone theatre
    client.post(
        "/admin/theatres",
        data={
            "theatre_name": "Temp Cinema",
            "address": "MG Road",
            "city": "Pune",
            "location": "Camp, Pune",
        },
    )
    temp_th = [t for t in db.list_theatres() if t["theatre_name"] == "Temp Cinema"][0]
    edit_th = client.post(
        f"/admin/theatres/{temp_th['theatre_id']}/edit",
        data={
            "theatre_name": "Temp Cinema Gold",
            "address": "MG Road",
            "city": "Pune",
            "location": "Camp, Pune",
        },
        follow_redirects=True,
    )
    assert b"Temp Cinema Gold" in edit_th.data

    del_th = client.post(
        f"/admin/theatres/{temp_th['theatre_id']}/delete",
        follow_redirects=True,
    )
    assert b"Theatre deleted successfully" in del_th.data
