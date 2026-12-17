"""Tests for Snacks & Beverages catalog, cart API, ticket integration, and Admin Manage Snacks."""

from __future__ import annotations

from unittest.mock import patch


def test_snacks_page_displays_all_menu_items(client):
    resp = client.get("/snacks")
    assert resp.status_code == 200
    for expected in [
        b"Regular Popcorn",
        b"Medium Popcorn",
        b"Large Popcorn",
        b"Cheese Popcorn",
        b"Coke",
        b"Sprite",
        b"Pepsi",
        b"Cold Coffee",
        b"Popcorn + Coke",
        b"Large Popcorn + 2 Cokes",
        b"Family Combo",
    ]:
        assert expected in resp.data


def test_cart_operations_and_standalone_checkout(client):
    # Add Cheese Popcorn (180) and Coke (80)
    r1 = client.post("/cart/add", json={"snack_id": "SNK-CHS-POP", "quantity": 1})
    assert r1.status_code == 200
    assert r1.get_json()["cart"]["total_amount"] == 180

    r2 = client.post("/cart/add", json={"snack_id": "SNK-COKE", "quantity": 1})
    assert r2.status_code == 200
    assert r2.get_json()["cart"]["total_amount"] == 260

    # Increment Cheese Popcorn to qty 2 -> 360 + 80 = 440
    r3 = client.post("/cart/update", json={"snack_id": "SNK-CHS-POP", "delta": 1})
    assert r3.status_code == 200
    data = r3.get_json()["cart"]
    assert data["total_qty"] == 3
    assert data["total_amount"] == 440

    # Remove Coke -> 360
    r4 = client.post("/cart/remove", json={"snack_id": "SNK-COKE"})
    assert r4.status_code == 200
    assert r4.get_json()["cart"]["total_amount"] == 360

    # Standalone snack checkout
    co = client.post(
        "/snacks/checkout",
        data={
            "customer_name": "Snack Lover",
            "customer_email": "snack@example.com",
            "theatre_name": "Movie Magic IMAX Jubilee",
            "payment_method": "UPI",
        },
        follow_redirects=True,
    )
    assert co.status_code == 200
    assert b"Snack Order Confirmed!" in co.data
    assert b"Cheese Popcorn" in co.data
    assert b"360" in co.data

    db = client.application.extensions["db"]
    orders = db.list_all_snack_orders()
    assert len(orders) == 1
    assert orders[0]["total_amount"] == 360


def test_combined_movie_ticket_and_snack_booking(client):
    db = client.application.extensions["db"]
    show = db.list_all_shows()[0]
    show_id = show["show_id"]
    ticket_price = int(show["ticket_price"])

    # Add Family Combo (400) + Cold Coffee (120) = 520 snacks
    client.post("/cart/add", json={"snack_id": "SNK-FAMILY-COMBO", "quantity": 1})
    client.post("/cart/add", json={"snack_id": "SNK-COLD-COFFEE", "quantity": 1})

    with patch.object(
        client.application.extensions["sns"].client,
        "publish",
        return_value={"MessageId": "sns-combo-1"},
    ) as mock_publish:
        resp = client.post(
            f"/book/{show_id}",
            data={
                "selected_seats": "D1,D2",
                "customer_name": "Combo Viewer",
                "customer_email": "combo@example.com",
                "payment_method": "CARD",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Ticket Booking Confirmed!" in resp.data
        assert b"Family Combo" in resp.data
        assert b"Cold Coffee" in resp.data

        expected_ticket = ticket_price * 2
        expected_snack = 520
        expected_total = expected_ticket + expected_snack
        assert f"₹{expected_ticket}".encode("utf-8") in resp.data
        assert f"₹{expected_snack}".encode("utf-8") in resp.data
        assert f"₹{expected_total}".encode("utf-8") in resp.data
        mock_publish.assert_called_once()
        sns_msg = mock_publish.call_args.kwargs["Message"]
        assert "Family Combo" in sns_msg
        assert f"INR {expected_total}" in sns_msg

    # Verify DynamoDB saved both booking and linked snack order
    orders = db.list_all_snack_orders()
    assert len(orders) == 1
    assert orders[0]["total_amount"] == 520
    booking = db.get_booking(orders[0]["booking_id"])
    assert booking is not None
    assert booking["ticket_amount"] == expected_ticket
    assert booking["snack_amount"] == 520
    assert booking["total_amount"] == expected_total


def test_admin_manage_snacks_crud_and_availability(client):
    client.post(
        "/admin/login",
        data={"email": "admin@moviemagic.local", "password": "AdminPassword123!"},
    )

    page = client.get("/admin/snacks")
    assert page.status_code == 200
    assert b"Manage Snacks" in page.data

    # Add new snack
    add_resp = client.post(
        "/admin/snacks",
        data={
            "snack_name": "Nachos Supreme",
            "category": "Combos",
            "price": "220",
            "image_url": "/static/images/snacks/family_combo.svg",
            "description": "Crispy nachos with salsa and cheese dip.",
            "available": "on",
        },
        follow_redirects=True,
    )
    assert add_resp.status_code == 200
    assert b"Nachos Supreme" in add_resp.data

    db = client.application.extensions["db"]
    nachos = [s for s in db.list_snacks() if s["snack_name"] == "Nachos Supreme"][0]

    # Edit snack
    edit_resp = client.post(
        f"/admin/snacks/{nachos['snack_id']}/edit",
        data={
            "snack_name": "Loaded Nachos",
            "category": "Combos",
            "price": "240",
            "image_url": "/static/images/snacks/large_combo.svg",
            "description": "Upgraded cheese nachos.",
            "available": "on",
        },
        follow_redirects=True,
    )
    assert edit_resp.status_code == 200
    assert b"Loaded Nachos" in edit_resp.data

    # Toggle availability -> Out of Stock -> cannot be added to cart
    toggle_resp = client.post(
        f"/admin/snacks/{nachos['snack_id']}/toggle",
        follow_redirects=True,
    )
    assert toggle_resp.status_code == 200
    assert b"Out of Stock" in toggle_resp.data

    add_unavail = client.post("/cart/add", json={"snack_id": nachos["snack_id"], "quantity": 1})
    assert add_unavail.status_code == 400

    # Delete snack
    del_resp = client.post(
        f"/admin/snacks/{nachos['snack_id']}/delete",
        follow_redirects=True,
    )
    assert del_resp.status_code == 200
    assert b"Snack removed from menu" in del_resp.data
