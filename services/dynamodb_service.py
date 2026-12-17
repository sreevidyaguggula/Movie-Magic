"""DynamoDB client, resource management, and data-access helpers."""

from __future__ import annotations

import logging
import os
from decimal import Decimal
from typing import Any

import boto3
import botocore.session
from boto3.dynamodb.conditions import Key
from botocore.exceptions import BotoCoreError, ClientError

from config import Config

logger = logging.getLogger(__name__)

_mock_aws_ctx = None
_demo_mode_active: bool | None = None


def is_demo_mode() -> bool:
    """Return True when explicitly requested or running locally without AWS credentials."""
    global _demo_mode_active
    if _demo_mode_active is not None:
        return _demo_mode_active
    if _mock_aws_ctx is not None or Config.USE_MOCK_AWS:
        _demo_mode_active = True
        return True
    if Config.FLASK_ENV == "production" or Config.DYNAMODB_ENDPOINT_URL:
        _demo_mode_active = False
        return False
    if os.environ.get("USE_MOCK_AWS", "").lower() == "false":
        _demo_mode_active = False
        return False
    creds = botocore.session.get_session().get_credentials()
    _demo_mode_active = creds is None
    return _demo_mode_active


def maybe_start_mock_aws() -> None:
    """Start in-memory moto AWS mock when running in local demo mode."""
    global _mock_aws_ctx
    if is_demo_mode() and _mock_aws_ctx is None:
        from moto import mock_aws

        _mock_aws_ctx = mock_aws()
        _mock_aws_ctx.start()
        logger.warning("DEMO MODE: running with in-memory moto AWS mock (DynamoDB & SNS).")


def get_dynamodb_resource():
    """Return a configured boto3 DynamoDB resource using IAM role or env credentials."""
    maybe_start_mock_aws()
    kwargs: dict[str, Any] = {"region_name": Config.AWS_REGION}
    if Config.DYNAMODB_ENDPOINT_URL:
        kwargs["endpoint_url"] = Config.DYNAMODB_ENDPOINT_URL
    return boto3.resource("dynamodb", **kwargs)


def get_dynamodb_client():
    """Return a configured boto3 low-level DynamoDB client (for transactions & DDL)."""
    maybe_start_mock_aws()
    kwargs: dict[str, Any] = {"region_name": Config.AWS_REGION}
    if Config.DYNAMODB_ENDPOINT_URL:
        kwargs["endpoint_url"] = Config.DYNAMODB_ENDPOINT_URL
    return boto3.client("dynamodb", **kwargs)


def from_decimal(obj: Any) -> Any:
    """Recursively convert DynamoDB Decimal values to int/float for JSON & Jinja."""
    if isinstance(obj, list):
        return [from_decimal(x) for x in obj]
    if isinstance(obj, dict):
        return {k: from_decimal(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    return obj


class DynamoDBService:
    """Encapsulates all DynamoDB operations across Movie Magic tables."""

    def __init__(self) -> None:
        self.resource = get_dynamodb_resource()
        self.client = get_dynamodb_client()
        self.users_table = self.resource.Table(Config.USERS_TABLE)
        self.movies_table = self.resource.Table(Config.MOVIES_TABLE)
        self.theatres_table = self.resource.Table(Config.THEATRES_TABLE)
        self.shows_table = self.resource.Table(Config.SHOWS_TABLE)
        self.bookings_table = self.resource.Table(Config.BOOKINGS_TABLE)
        self.seats_table = self.resource.Table(Config.SEATS_TABLE)
        self.snacks_table = self.resource.Table(Config.SNACKS_TABLE)
        self.snack_orders_table = self.resource.Table(Config.SNACK_ORDERS_TABLE)

    @staticmethod
    def _scan_all(table) -> list[dict[str, Any]]:
        """Paginated scan helper for small catalog tables when no filter key applies."""
        items: list[dict[str, Any]] = []
        response = table.scan()
        items.extend(response.get("Items", []))
        while "LastEvaluatedKey" in response:
            response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
            items.extend(response.get("Items", []))
        return [from_decimal(item) for item in items]

    @staticmethod
    def _query_all(table, **kwargs) -> list[dict[str, Any]]:
        """Paginated query helper for partition/GSI lookups."""
        items: list[dict[str, Any]] = []
        response = table.query(**kwargs)
        items.extend(response.get("Items", []))
        while "LastEvaluatedKey" in response:
            kwargs["ExclusiveStartKey"] = response["LastEvaluatedKey"]
            response = table.query(**kwargs)
            items.extend(response.get("Items", []))
        return [from_decimal(item) for item in items]

    # -------------------- USERS --------------------

    def create_user(self, user_item: dict[str, Any]) -> None:
        self.users_table.put_item(
            Item=user_item,
            ConditionExpression="attribute_not_exists(user_id)",
        )

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        resp = self.users_table.get_item(Key={"user_id": user_id})
        item = resp.get("Item")
        return from_decimal(item) if item else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        items = self._query_all(
            self.users_table,
            IndexName="email-index",
            KeyConditionExpression=Key("email").eq(email.strip().lower()),
            Limit=1,
        )
        return items[0] if items else None

    def list_users_by_role(self, role: str = "customer") -> list[dict[str, Any]]:
        return self._query_all(
            self.users_table,
            IndexName="role-index",
            KeyConditionExpression=Key("role").eq(role),
            ScanIndexForward=False,
        )

    def count_users_by_role(self, role: str = "customer") -> int:
        resp = self.users_table.query(
            IndexName="role-index",
            KeyConditionExpression=Key("role").eq(role),
            Select="COUNT",
        )
        return int(resp.get("Count", 0))

    # -------------------- MOVIES --------------------

    def put_movie(self, movie_item: dict[str, Any]) -> None:
        self.movies_table.put_item(Item=movie_item)

    def get_movie(self, movie_id: str) -> dict[str, Any] | None:
        resp = self.movies_table.get_item(Key={"movie_id": movie_id})
        item = resp.get("Item")
        return from_decimal(item) if item else None

    def delete_movie(self, movie_id: str) -> None:
        self.movies_table.delete_item(Key={"movie_id": movie_id})

    def list_movies(
        self,
        genre: str = "",
        language: str = "",
        include_inactive: bool = False,
    ) -> list[dict[str, Any]]:
        if genre:
            movies = self._query_all(
                self.movies_table,
                IndexName="genre-index",
                KeyConditionExpression=Key("genre").eq(genre),
                ScanIndexForward=False,
            )
            if language:
                movies = [m for m in movies if m.get("language", "").lower() == language.lower()]
        elif language:
            movies = self._query_all(
                self.movies_table,
                IndexName="language-index",
                KeyConditionExpression=Key("language").eq(language),
                ScanIndexForward=False,
            )
        else:
            movies = self._scan_all(self.movies_table)

        if not include_inactive:
            movies = [m for m in movies if m.get("is_active", True) is not False]
        return movies

    def update_shows_ticket_price_for_movie(self, movie_id: str, ticket_price: int) -> int:
        """Update ticket_price on all scheduled shows for a given movie."""
        shows = self.list_shows_by_movie(movie_id)
        for sh in shows:
            self.shows_table.update_item(
                Key={"show_id": sh["show_id"]},
                UpdateExpression="SET ticket_price = :price",
                ExpressionAttributeValues={":price": ticket_price},
            )
        return len(shows)

    # -------------------- THEATRES --------------------

    def put_theatre(self, theatre_item: dict[str, Any]) -> None:
        self.theatres_table.put_item(Item=theatre_item)

    def get_theatre(self, theatre_id: str) -> dict[str, Any] | None:
        resp = self.theatres_table.get_item(Key={"theatre_id": theatre_id})
        item = resp.get("Item")
        return from_decimal(item) if item else None

    def delete_theatre(self, theatre_id: str) -> None:
        self.theatres_table.delete_item(Key={"theatre_id": theatre_id})

    def list_theatres(self, city: str = "") -> list[dict[str, Any]]:
        if city:
            return self._query_all(
                self.theatres_table,
                IndexName="city-index",
                KeyConditionExpression=Key("city").eq(city),
            )
        return self._scan_all(self.theatres_table)

    # -------------------- SHOWS --------------------

    def put_show(self, show_item: dict[str, Any]) -> None:
        self.shows_table.put_item(Item=show_item)

    def get_show(self, show_id: str) -> dict[str, Any] | None:
        resp = self.shows_table.get_item(Key={"show_id": show_id})
        item = resp.get("Item")
        return from_decimal(item) if item else None

    def delete_show(self, show_id: str) -> None:
        self.shows_table.delete_item(Key={"show_id": show_id})

    def list_shows_by_movie(self, movie_id: str) -> list[dict[str, Any]]:
        return self._query_all(
            self.shows_table,
            IndexName="movie_id-index",
            KeyConditionExpression=Key("movie_id").eq(movie_id),
        )

    def list_shows_by_theatre(self, theatre_id: str) -> list[dict[str, Any]]:
        return self._query_all(
            self.shows_table,
            IndexName="theatre_id-index",
            KeyConditionExpression=Key("theatre_id").eq(theatre_id),
        )

    def list_all_shows(self) -> list[dict[str, Any]]:
        return self._scan_all(self.shows_table)

    # -------------------- SEATS --------------------

    def initialize_seats_for_show(self, show_id: str, total_seats: int = 60) -> None:
        """Batch-write seat rows A-F for a newly created show."""
        seat_ids = self._generate_seat_ids(total_seats)
        with self.seats_table.batch_writer() as batch:
            for seat_id in seat_ids:
                batch.put_item(
                    Item={
                        "show_id": show_id,
                        "seat_id": seat_id,
                        "status": "AVAILABLE",
                        "booking_id": "",
                    }
                )

    @staticmethod
    def _generate_seat_ids(total_seats: int) -> list[str]:
        rows = Config.SEAT_ROWS
        per_row = Config.SEATS_PER_ROW
        seat_ids: list[str] = []
        for r_idx, row in enumerate(rows):
            for num in range(1, per_row + 1):
                if len(seat_ids) >= total_seats:
                    return seat_ids
                seat_ids.append(f"{row}{num}")
        # Support shows larger than 60 seats if admin enters more
        extra_row_ord = ord(rows[-1]) + 1
        while len(seat_ids) < total_seats:
            row_label = chr(extra_row_ord)
            for num in range(1, per_row + 1):
                if len(seat_ids) >= total_seats:
                    return seat_ids
                seat_ids.append(f"{row_label}{num}")
            extra_row_ord += 1
        return seat_ids

    def get_seats_for_show(self, show_id: str) -> list[dict[str, Any]]:
        return self._query_all(
            self.seats_table,
            KeyConditionExpression=Key("show_id").eq(show_id),
        )

    def delete_seats_for_show(self, show_id: str) -> None:
        seats = self.get_seats_for_show(show_id)
        with self.seats_table.batch_writer() as batch:
            for seat in seats:
                batch.delete_item(Key={"show_id": show_id, "seat_id": seat["seat_id"]})

    def update_seat_status(self, show_id: str, seat_id: str, status: str) -> None:
        """Admin helper to mark an unbooked seat AVAILABLE or BLOCKED."""
        self.seats_table.update_item(
            Key={"show_id": show_id, "seat_id": seat_id},
            UpdateExpression="SET #st = :st",
            ConditionExpression="#st <> :booked",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":st": status, ":booked": "BOOKED"},
        )

    # -------------------- BOOKINGS --------------------

    def get_booking(self, booking_id: str) -> dict[str, Any] | None:
        resp = self.bookings_table.get_item(Key={"booking_id": booking_id})
        item = resp.get("Item")
        return from_decimal(item) if item else None

    def list_bookings_by_user(self, user_id: str) -> list[dict[str, Any]]:
        return self._query_all(
            self.bookings_table,
            IndexName="user_id-index",
            KeyConditionExpression=Key("user_id").eq(user_id),
            ScanIndexForward=False,
        )

    def list_all_bookings(self, status_filter: str = "") -> list[dict[str, Any]]:
        if status_filter:
            return self._query_all(
                self.bookings_table,
                IndexName="booking_status-index",
                KeyConditionExpression=Key("booking_status").eq(status_filter),
                ScanIndexForward=False,
            )
        confirmed = self._query_all(
            self.bookings_table,
            IndexName="booking_status-index",
            KeyConditionExpression=Key("booking_status").eq("CONFIRMED"),
            ScanIndexForward=False,
        )
        cancelled = self._query_all(
            self.bookings_table,
            IndexName="booking_status-index",
            KeyConditionExpression=Key("booking_status").eq("CANCELLED"),
            ScanIndexForward=False,
        )
        combined = confirmed + cancelled
        combined.sort(key=lambda b: b.get("booking_date", ""), reverse=True)
        return combined

    def atomic_create_booking(
        self,
        booking_item: dict[str, Any],
        show_id: str,
        seat_ids: list[str],
        snack_order_item: dict[str, Any] | None = None,
    ) -> None:
        """Atomically lock seats as BOOKED and insert booking (plus optional snack order)."""
        transact_items: list[dict[str, Any]] = []
        for seat_id in seat_ids:
            transact_items.append(
                {
                    "Update": {
                        "TableName": Config.SEATS_TABLE,
                        "Key": {
                            "show_id": {"S": show_id},
                            "seat_id": {"S": seat_id},
                        },
                        "UpdateExpression": "SET #st = :booked, booking_id = :bid",
                        "ConditionExpression": "#st = :available",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {
                            ":booked": {"S": "BOOKED"},
                            ":available": {"S": "AVAILABLE"},
                            ":bid": {"S": booking_item["booking_id"]},
                        },
                    }
                }
            )

        snack_items_ddb = [
            {
                "M": {
                    "snack_id": {"S": str(item["snack_id"])},
                    "snack_name": {"S": str(item["snack_name"])},
                    "quantity": {"N": str(item["quantity"])},
                    "unit_price": {"N": str(item["unit_price"])},
                    "subtotal": {"N": str(item["subtotal"])},
                }
            }
            for item in booking_item.get("snack_items", [])
        ]

        transact_items.append(
            {
                "Put": {
                    "TableName": Config.BOOKINGS_TABLE,
                    "Item": {
                        "booking_id": {"S": str(booking_item["booking_id"])},
                        "user_id": {"S": str(booking_item["user_id"])},
                        "show_id": {"S": str(booking_item["show_id"])},
                        "customer_name": {"S": str(booking_item.get("customer_name", ""))},
                        "customer_email": {"S": str(booking_item.get("customer_email", ""))},
                        "movie_name": {"S": str(booking_item["movie_name"])},
                        "theatre_name": {"S": str(booking_item["theatre_name"])},
                        "show_date": {"S": str(booking_item.get("show_date", ""))},
                        "show_time": {"S": str(booking_item.get("show_time", ""))},
                        "selected_seats": {"L": [{"S": s} for s in seat_ids]},
                        "number_of_tickets": {"N": str(booking_item["number_of_tickets"])},
                        "ticket_amount": {"N": str(booking_item.get("ticket_amount", booking_item["total_amount"]))},
                        "snack_amount": {"N": str(booking_item.get("snack_amount", 0))},
                        "snack_items": {"L": snack_items_ddb},
                        "snack_order_id": {"S": str(booking_item.get("snack_order_id", ""))},
                        "total_amount": {"N": str(booking_item["total_amount"])},
                        "booking_status": {"S": str(booking_item["booking_status"])},
                        "booking_date": {"S": str(booking_item["booking_date"])},
                        "payment_reference": {"S": str(booking_item.get("payment_reference", ""))},
                    },
                    "ConditionExpression": "attribute_not_exists(booking_id)",
                }
            }
        )

        if snack_order_item:
            transact_items.append(
                {
                    "Put": {
                        "TableName": Config.SNACK_ORDERS_TABLE,
                        "Item": {
                            "order_id": {"S": str(snack_order_item["order_id"])},
                            "user_id": {"S": str(snack_order_item["user_id"])},
                            "booking_id": {"S": str(snack_order_item.get("booking_id", ""))},
                            "customer_name": {"S": str(snack_order_item.get("customer_name", ""))},
                            "customer_email": {"S": str(snack_order_item.get("customer_email", ""))},
                            "theatre_name": {"S": str(snack_order_item.get("theatre_name", ""))},
                            "items": {"L": snack_items_ddb},
                            "total_amount": {"N": str(snack_order_item["total_amount"])},
                            "order_status": {"S": str(snack_order_item["order_status"])},
                            "payment_reference": {"S": str(snack_order_item.get("payment_reference", ""))},
                            "created_at": {"S": str(snack_order_item["created_at"])},
                        },
                        "ConditionExpression": "attribute_not_exists(order_id)",
                    }
                }
            )

        self.client.transact_write_items(TransactItems=transact_items)

    def atomic_cancel_booking(self, booking: dict[str, Any]) -> None:
        """Atomically mark booking CANCELLED, cancel linked snack order, and release seats."""
        booking_id = booking["booking_id"]
        show_id = booking["show_id"]
        seat_ids = booking.get("selected_seats", [])
        snack_order_id = booking.get("snack_order_id", "")

        transact_items: list[dict[str, Any]] = [
            {
                "Update": {
                    "TableName": Config.BOOKINGS_TABLE,
                    "Key": {"booking_id": {"S": booking_id}},
                    "UpdateExpression": "SET booking_status = :cancelled",
                    "ConditionExpression": "booking_status = :confirmed",
                    "ExpressionAttributeValues": {
                        ":cancelled": {"S": "CANCELLED"},
                        ":confirmed": {"S": "CONFIRMED"},
                    },
                }
            }
        ]

        if snack_order_id:
            transact_items.append(
                {
                    "Update": {
                        "TableName": Config.SNACK_ORDERS_TABLE,
                        "Key": {"order_id": {"S": snack_order_id}},
                        "UpdateExpression": "SET order_status = :cancelled",
                        "ExpressionAttributeValues": {":cancelled": {"S": "CANCELLED"}},
                    }
                }
            )

        for seat_id in seat_ids:
            transact_items.append(
                {
                    "Update": {
                        "TableName": Config.SEATS_TABLE,
                        "Key": {
                            "show_id": {"S": show_id},
                            "seat_id": {"S": seat_id},
                        },
                        "UpdateExpression": "SET #st = :available, booking_id = :empty",
                        "ConditionExpression": "booking_id = :bid",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {
                            ":available": {"S": "AVAILABLE"},
                            ":empty": {"S": ""},
                            ":bid": {"S": booking_id},
                        },
                    }
                }
            )

        self.client.transact_write_items(TransactItems=transact_items)

    # -------------------- SNACKS & SNACK ORDERS --------------------

    def put_snack(self, snack_item: dict[str, Any]) -> None:
        self.snacks_table.put_item(Item=snack_item)

    def get_snack(self, snack_id: str) -> dict[str, Any] | None:
        resp = self.snacks_table.get_item(Key={"snack_id": snack_id})
        item = resp.get("Item")
        return from_decimal(item) if item else None

    def delete_snack(self, snack_id: str) -> None:
        self.snacks_table.delete_item(Key={"snack_id": snack_id})

    def list_snacks(self, category: str = "", available_only: bool = False) -> list[dict[str, Any]]:
        if category:
            items = self._query_all(
                self.snacks_table,
                IndexName="category-index",
                KeyConditionExpression=Key("category").eq(category),
            )
        else:
            items = self._scan_all(self.snacks_table)
        if available_only:
            items = [s for s in items if bool(s.get("available", True))]
        cat_order = {"Popcorn": 0, "Beverages": 1, "Combos": 2}
        items.sort(key=lambda s: (cat_order.get(s.get("category", ""), 99), int(s.get("price", 0)), s.get("snack_name", "")))
        return items

    def put_snack_order(self, order_item: dict[str, Any]) -> None:
        self.snack_orders_table.put_item(
            Item=order_item,
            ConditionExpression="attribute_not_exists(order_id)",
        )

    def get_snack_order(self, order_id: str) -> dict[str, Any] | None:
        resp = self.snack_orders_table.get_item(Key={"order_id": order_id})
        item = resp.get("Item")
        return from_decimal(item) if item else None

    def list_snack_orders_by_user(self, user_id: str) -> list[dict[str, Any]]:
        return self._query_all(
            self.snack_orders_table,
            IndexName="user_id-index",
            KeyConditionExpression=Key("user_id").eq(user_id),
            ScanIndexForward=False,
        )

    def list_all_snack_orders(self) -> list[dict[str, Any]]:
        items = self._scan_all(self.snack_orders_table)
        items.sort(key=lambda o: o.get("created_at", ""), reverse=True)
        return items


def is_dynamodb_error(exc: Exception) -> bool:
    return isinstance(exc, (ClientError, BotoCoreError))
