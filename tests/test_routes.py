"""Route smoke tests and admin CRUD tests across all Movie Magic pages."""

from __future__ import annotations


def test_public_pages_load(client):
    for path in ["/", "/movies", "/theatres", "/about", "/contact", "/login", "/register", "/admin/login", "/health"]:
        resp = client.get(path)
        assert resp.status_code == 200, f"Expected 200 for {path}, got {resp.status_code}"

    # Verify homepage hero heading & subtitle
    home = client.get("/")
    assert b"YOUR MOVIE." in home.data
    assert b"Book your favourite movies anytime, anywhere." in home.data


def test_movie_search_and_details(client):
    all_movies_page = client.get("/movies")
    assert all_movies_page.status_code == 200
    for expected_title in [
        b"Pushpa 2: The Rule",
        b"Kalki 2898 AD",
        b"Devara",
        b"Game Changer",
        b"Hanu-Man",
        b"Salaar",
        b"RRR",
        b"Baahubali 2",
        b"Hi Nanna",
        b"Arjun Reddy",
        b"Eetha",
        b"Above the Below",
        b"Bad Day",
        b"Idupu Kayitham",
        b"Maatrubhumi",
        b"Summer Holidays",
        b"Vrushakarma",
    ]:
        assert expected_title in all_movies_page.data

    home_page = client.get("/")
    assert home_page.status_code == 200
    assert b"Eetha" in home_page.data
    assert b"Vrushakarma" in home_page.data

    assert b"View Details" in all_movies_page.data
    assert b"Book Tickets" in all_movies_page.data

    resp = client.get("/movies?q=Kalki&genre=Sci-Fi")
    assert resp.status_code == 200
    assert b"Kalki 2898 AD" in resp.data

    details = client.get("/movies/MOV-KALKI-2898-AD")
    assert details.status_code == 200
    assert b"Available Theatres" in details.data

    db = client.application.extensions["db"]
    show = db.list_shows_by_movie("MOV-KALKI-2898-AD")[0]
    seats_page = client.get(f"/seats/{show['show_id']}")
    assert seats_page.status_code == 200
    assert b"A1" in seats_page.data
    assert b"F10" in seats_page.data


def test_admin_crud_flows(client):
    client.post(
        "/admin/login",
        data={"email": "admin@moviemagic.local", "password": "AdminPassword123!"},
    )

    for admin_path in ["/admin", "/admin/movies", "/admin/theatres", "/admin/shows", "/admin/bookings", "/admin/users"]:
        assert client.get(admin_path).status_code == 200

    # Add a movie
    add_movie = client.post(
        "/admin/movies",
        data={
            "movie_name": "Quantum Drift",
            "genre": "Action",
            "language": "English",
            "duration": "2h 10m",
            "rating": "8.5",
            "release_date": "2026-12-20",
            "poster_url": "/static/images/posters/pushpa_2.svg",
            "description": "High speed cyber-thriller.",
        },
        follow_redirects=True,
    )
    assert add_movie.status_code == 200
    assert b"Quantum Drift" in add_movie.data

    # Add a theatre
    add_theatre = client.post(
        "/admin/theatres",
        data={
            "theatre_name": "Cyberplex Arena",
            "address": "HITEC City",
            "city": "Hyderabad",
            "location": "Madhapur, Hyderabad",
        },
        follow_redirects=True,
    )
    assert add_theatre.status_code == 200
    assert b"Cyberplex Arena" in add_theatre.data

    # Create a show and block a seat as admin
    db = client.application.extensions["db"]
    quantum = [m for m in db.list_movies() if m["movie_name"] == "Quantum Drift"][0]
    cyberplex = [t for t in db.list_theatres() if t["theatre_name"] == "Cyberplex Arena"][0]

    add_show = client.post(
        "/admin/shows",
        data={
            "movie_id": quantum["movie_id"],
            "theatre_id": cyberplex["theatre_id"],
            "show_date": "2026-12-25",
            "show_time": "07:00 PM",
            "ticket_price": "200",
            "total_seats": "60",
        },
        follow_redirects=True,
    )
    assert add_show.status_code == 200
    assert b"Show scheduled and seats initialized" in add_show.data

    show = db.list_shows_by_movie(quantum["movie_id"])[0]
    block_seat = client.post(
        f"/admin/shows/{show['show_id']}/seats",
        data={"seat_id": "A1", "action": "BLOCKED"},
        follow_redirects=True,
    )
    assert block_seat.status_code == 200
    assert b"Seat A1 updated to BLOCKED" in block_seat.data

    # Contact form validation & submission
    contact_resp = client.post(
        "/contact",
        data={
            "name": "Ravi Kumar",
            "email": "ravi@example.com",
            "subject": "Group Booking",
            "message": "Looking to reserve 8 seats for Friday evening.",
        },
        follow_redirects=True,
    )
    assert contact_resp.status_code == 200
    assert b"received your message" in contact_resp.data

    # 404 handler check
    not_found = client.get("/movies/MOV-DOES-NOT-EXIST")
    assert not_found.status_code == 404
    assert b"Scene Not Found" in not_found.data

