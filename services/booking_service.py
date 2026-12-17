"""Booking workflow, server-side pricing, simulated payment, and atomic seat locking."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from botocore.exceptions import ClientError

from services.dynamodb_service import DynamoDBService
from services.sns_service import SNSService

logger = logging.getLogger(__name__)

MAX_SEATS_PER_BOOKING = 10


class BookingError(ValueError):
    """Raised when seat selection, payment simulation, or booking state is invalid."""


class BookingService:
    """Coordinates ticket booking, cancellation, and SNS notifications."""

    def __init__(self, db: DynamoDBService, sns: SNSService) -> None:
        self.db = db
        self.sns = sns

    @staticmethod
    def sort_seats(seats: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Sort seats by row letter and numeric column (e.g. A1..A10, B1..B10)."""

        def key_fn(seat: dict[str, Any]) -> tuple[str, int]:
            sid = seat.get("seat_id", "")
            row = "".join(ch for ch in sid if ch.isalpha())
            num_str = "".join(ch for ch in sid if ch.isdigit())
            return (row, int(num_str) if num_str else 0)

        return sorted(seats, key=key_fn)

    def resolve_snack_cart(self, raw_cart: dict[str, int]) -> tuple[list[dict[str, Any]], int]:
        """Validate snack items and calculate authoritative snack totals from DynamoDB."""
        resolved_items: list[dict[str, Any]] = []
        snack_total = 0

        for snack_id, raw_qty in raw_cart.items():
            try:
                qty = int(raw_qty)
            except (TypeError, ValueError):
                continue
            if qty <= 0:
                continue
            if qty > 20:
                raise BookingError("Maximum quantity per snack item is 20.")

            snack = self.db.get_snack(snack_id)
            if not snack:
                raise BookingError("One of the snacks in your cart is no longer in the catalog.")
            if not snack.get("available", True):
                raise BookingError(f"Sorry, {snack['snack_name']} is currently unavailable.")

            unit_price = int(snack["price"])
            subtotal = unit_price * qty
            snack_total += subtotal
            resolved_items.append(
                {
                    "snack_id": snack["snack_id"],
                    "snack_name": snack["snack_name"],
                    "category": snack.get("category", ""),
                    "image_url": snack.get("image_url", ""),
                    "quantity": qty,
                    "unit_price": unit_price,
                    "subtotal": subtotal,
                }
            )

        return resolved_items, snack_total

    def create_booking(
        self,
        user: dict[str, Any],
        show_id: str,
        raw_seats: list[str],
        payment_method: str,
        snack_cart: dict[str, int] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate show, seats & snacks server-side, run simulated payment, and book atomically."""
        if not show_id:
            raise BookingError("Invalid show selected.")

        # Deduplicate while preserving order
        seen: set[str] = set()
        selected_seats: list[str] = []
        for s in raw_seats:
            seat_id = s.strip().upper()
            if seat_id and seat_id not in seen:
                seen.add(seat_id)
                selected_seats.append(seat_id)

        if not selected_seats:
            raise BookingError("Please select at least one seat.")
        if len(selected_seats) > MAX_SEATS_PER_BOOKING:
            raise BookingError(f"You can book at most {MAX_SEATS_PER_BOOKING} seats per transaction.")

        allowed_methods = {"UPI", "CARD", "NETBANKING"}
        clean_method = payment_method.strip().upper()
        if clean_method not in allowed_methods:
            raise BookingError("Please select a valid simulated payment method.")

        show = self.db.get_show(show_id)
        if not show:
            raise BookingError("The selected show could not be found.")

        movie = self.db.get_movie(show["movie_id"])
        theatre = self.db.get_theatre(show["theatre_id"])
        if not movie or not theatre:
            raise BookingError("Show details are incomplete. Please choose another show.")

        # Verify all requested seats exist and are currently AVAILABLE
        show_seats = {s["seat_id"]: s for s in self.db.get_seats_for_show(show_id)}
        for seat_id in selected_seats:
            seat_rec = show_seats.get(seat_id)
            if not seat_rec:
                raise BookingError(f"Seat {seat_id} does not exist for this show.")
            if seat_rec.get("status") != "AVAILABLE":
                raise BookingError(f"Seat {seat_id} is no longer available. Please choose different seats.")

        # Server-side price calculation (never trust browser totals)
        ticket_price = int(show["ticket_price"])
        number_of_tickets = len(selected_seats)
        ticket_amount = ticket_price * number_of_tickets

        snack_items, snack_amount = self.resolve_snack_cart(snack_cart or {})
        total_amount = ticket_amount + snack_amount

        booking_id = f"MM-{uuid.uuid4().hex[:10].upper()}"
        payment_reference = f"SIM-{clean_method}-{uuid.uuid4().hex[:8].upper()}"
        booking_date = datetime.now(timezone.utc).isoformat()
        snack_order_id = f"SNKORD-{uuid.uuid4().hex[:10].upper()}" if snack_items else ""

        booking_item = {
            "booking_id": booking_id,
            "user_id": user["user_id"],
            "show_id": show_id,
            "customer_name": user["name"],
            "customer_email": user["email"],
            "movie_name": movie["movie_name"],
            "theatre_name": theatre["theatre_name"],
            "show_date": show["show_date"],
            "show_time": show["show_time"],
            "selected_seats": selected_seats,
            "number_of_tickets": number_of_tickets,
            "ticket_amount": ticket_amount,
            "snack_amount": snack_amount,
            "snack_items": snack_items,
            "snack_order_id": snack_order_id,
            "total_amount": total_amount,
            "booking_status": "CONFIRMED",
            "booking_date": booking_date,
            "payment_reference": payment_reference,
        }

        snack_order_item = (
            {
                "order_id": snack_order_id,
                "user_id": user["user_id"],
                "booking_id": booking_id,
                "customer_name": user["name"],
                "customer_email": user["email"],
                "theatre_name": theatre["theatre_name"],
                "items": snack_items,
                "total_amount": snack_amount,
                "order_status": "CONFIRMED",
                "payment_reference": payment_reference,
                "created_at": booking_date,
            }
            if snack_items
            else None
        )

        try:
            self.db.atomic_create_booking(booking_item, show_id, selected_seats, snack_order_item=snack_order_item)
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "")
            logger.warning("Atomic booking failed (%s): %s", error_code, exc)
            if error_code in ("TransactionCanceledException", "ConditionalCheckFailedException"):
                raise BookingError(
                    "One or more selected seats were just booked by another customer. Please re-select seats."
                ) from exc
            raise BookingError("Database error while confirming booking. Please try again.") from exc

        # Only send confirmation email AFTER transaction succeeds
        sns_result = self.sns.send_booking_confirmation(booking_item, user["name"])
        return booking_item, sns_result

    def create_standalone_snack_order(
        self,
        user: dict[str, Any],
        snack_cart: dict[str, int],
        payment_method: str,
        theatre_name: str = "Concession Counter",
    ) -> dict[str, Any]:
        """Validate snack cart server-side and persist standalone snack order in DynamoDB."""
        snack_items, total_amount = self.resolve_snack_cart(snack_cart)
        if not snack_items:
            raise BookingError("Your snack cart is empty.")

        allowed_methods = {"UPI", "CARD", "NETBANKING"}
        clean_method = payment_method.strip().upper()
        if clean_method not in allowed_methods:
            raise BookingError("Please select a valid simulated payment method.")

        order_id = f"SNKORD-{uuid.uuid4().hex[:10].upper()}"
        payment_reference = f"SIM-{clean_method}-{uuid.uuid4().hex[:8].upper()}"
        order_item = {
            "order_id": order_id,
            "user_id": user["user_id"],
            "booking_id": "STANDALONE",
            "customer_name": user["name"],
            "customer_email": user["email"],
            "theatre_name": theatre_name or "Concession Counter",
            "items": snack_items,
            "total_amount": total_amount,
            "order_status": "CONFIRMED",
            "payment_reference": payment_reference,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.db.put_snack_order(order_item)
        return order_item

    def cancel_booking(self, booking_id: str) -> dict[str, Any]:
        """Cancel a confirmed booking and release its seats atomically."""
        booking = self.db.get_booking(booking_id)
        if not booking:
            raise BookingError("Booking record not found.")
        if booking.get("booking_status") != "CONFIRMED":
            raise BookingError("Only confirmed bookings can be cancelled.")

        try:
            self.db.atomic_cancel_booking(booking)
        except ClientError as exc:
            logger.error("Atomic cancel failed for %s: %s", booking_id, exc)
            raise BookingError("Unable to cancel booking due to a concurrent state change.") from exc

        booking["booking_status"] = "CANCELLED"
        return booking
