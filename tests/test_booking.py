"""Atomic seat booking, duplicate prevention, SNS publish, and cancellation tests."""

from __future__ import annotations

from unittest.mock import patch


def _register_and_login(client, email: str, name: str = "Customer"):
    client.post(
        "/register",
        data={
            "name": name,
            "email": email,
            "phone": "9876543210",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )


def test_booking_flow_and_duplicate_seat_prevention(client):
    db = client.application.extensions["db"]
    shows = db.list_all_shows()
    assert len(shows) > 0
    show_id = shows[0]["show_id"]
    ticket_price = int(shows[0]["ticket_price"])

    _register_and_login(client, "alice@example.com", "Alice")

    # Book seats A1, A2
    with patch.object(
        client.application.extensions["sns"].client,
        "publish",
        return_value={"MessageId": "sns-msg-123"},
    ) as mock_publish:
        resp = client.post(
            f"/book/{show_id}",
            data={"selected_seats": "A1,A2", "payment_method": "UPI"},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Ticket Booking Confirmed!" in resp.data
        assert f"₹{ticket_price * 2}".encode("utf-8") in resp.data
        mock_publish.assert_called_once()

    # Verify customer booking history contains the booking
    history_resp = client.get("/my-bookings")
    assert history_resp.status_code == 200
    assert b"A1, A2" in history_resp.data

    # Extract booking_id for authorization check
    alice = db.get_user_by_email("alice@example.com")
    alice_bookings = db.list_bookings_by_user(alice["user_id"])
    assert len(alice_bookings) == 1
    booking_id = alice_bookings[0]["booking_id"]

    # Second customer tries to book A2 (already booked) AND access Alice's confirmation
    client.post("/logout")
    _register_and_login(client, "bob@example.com", "Bob")

    forbidden_resp = client.get(f"/confirmation/{booking_id}")
    assert forbidden_resp.status_code == 403

    with patch.object(
        client.application.extensions["sns"].client,
        "publish",
    ) as mock_publish_bob:
        dup_resp = client.post(
            f"/book/{show_id}",
            data={"selected_seats": "A2,A3", "payment_method": "CARD"},
            follow_redirects=True,
        )
        assert dup_resp.status_code == 200
        assert b"no longer available" in dup_resp.data
        mock_publish_bob.assert_not_called()

    # Admin cancels Alice's booking and seats A1, A2 become AVAILABLE again
    client.post("/logout")
    client.post(
        "/admin/login",
        data={"email": "admin@moviemagic.local", "password": "AdminPassword123!"},
    )
    cancel_resp = client.post(
        f"/admin/bookings/{booking_id}/cancel",
        follow_redirects=True,
    )
    assert cancel_resp.status_code == 200
    assert b"cancelled and seats released" in cancel_resp.data

    seats = {s["seat_id"]: s for s in db.get_seats_for_show(show_id)}
    assert seats["A1"]["status"] == "AVAILABLE"
    assert seats["A2"]["status"] == "AVAILABLE"


def test_guest_checkout_with_name_and_email(client):
    db = client.application.extensions["db"]
    show_id = db.list_all_shows()[0]["show_id"]

    with patch.object(
        client.application.extensions["sns"].client,
        "publish",
        return_value={"MessageId": "sns-guest-1"},
    ) as mock_publish:
        resp = client.post(
            f"/book/{show_id}",
            data={
                "selected_seats": "B1,B2",
                "customer_name": "Guest Moviegoer",
                "customer_email": "guest@example.com",
                "payment_method": "CARD",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Ticket Booking Confirmed!" in resp.data
        assert b"Guest Moviegoer" in resp.data
        assert b"B1, B2" in resp.data
        mock_publish.assert_called_once()

