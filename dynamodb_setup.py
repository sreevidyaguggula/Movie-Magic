"""Safely create all six Amazon DynamoDB tables and secondary indexes for Movie Magic."""

from __future__ import annotations

import logging
from typing import Any

from botocore.exceptions import ClientError

from config import Config
from services.dynamodb_service import get_dynamodb_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def get_table_definitions() -> list[dict[str, Any]]:
    """Return Cloud/DynamoDB schema definitions for all six Movie Magic tables."""
    return [
        {
            "TableName": Config.USERS_TABLE,
            "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "email", "AttributeType": "S"},
                {"AttributeName": "role", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "email-index",
                    "KeySchema": [{"AttributeName": "email", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "role-index",
                    "KeySchema": [
                        {"AttributeName": "role", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": Config.MOVIES_TABLE,
            "KeySchema": [{"AttributeName": "movie_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "movie_id", "AttributeType": "S"},
                {"AttributeName": "genre", "AttributeType": "S"},
                {"AttributeName": "language", "AttributeType": "S"},
                {"AttributeName": "release_date", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "genre-index",
                    "KeySchema": [
                        {"AttributeName": "genre", "KeyType": "HASH"},
                        {"AttributeName": "release_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "language-index",
                    "KeySchema": [
                        {"AttributeName": "language", "KeyType": "HASH"},
                        {"AttributeName": "release_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": Config.THEATRES_TABLE,
            "KeySchema": [{"AttributeName": "theatre_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "theatre_id", "AttributeType": "S"},
                {"AttributeName": "city", "AttributeType": "S"},
                {"AttributeName": "theatre_name", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "city-index",
                    "KeySchema": [
                        {"AttributeName": "city", "KeyType": "HASH"},
                        {"AttributeName": "theatre_name", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": Config.SHOWS_TABLE,
            "KeySchema": [{"AttributeName": "show_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "show_id", "AttributeType": "S"},
                {"AttributeName": "movie_id", "AttributeType": "S"},
                {"AttributeName": "theatre_id", "AttributeType": "S"},
                {"AttributeName": "show_date", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "movie_id-index",
                    "KeySchema": [
                        {"AttributeName": "movie_id", "KeyType": "HASH"},
                        {"AttributeName": "show_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "theatre_id-index",
                    "KeySchema": [
                        {"AttributeName": "theatre_id", "KeyType": "HASH"},
                        {"AttributeName": "show_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": Config.BOOKINGS_TABLE,
            "KeySchema": [{"AttributeName": "booking_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "booking_id", "AttributeType": "S"},
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "booking_status", "AttributeType": "S"},
                {"AttributeName": "show_id", "AttributeType": "S"},
                {"AttributeName": "booking_date", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "user_id-index",
                    "KeySchema": [
                        {"AttributeName": "user_id", "KeyType": "HASH"},
                        {"AttributeName": "booking_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "booking_status-index",
                    "KeySchema": [
                        {"AttributeName": "booking_status", "KeyType": "HASH"},
                        {"AttributeName": "booking_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "show_id-index",
                    "KeySchema": [
                        {"AttributeName": "show_id", "KeyType": "HASH"},
                        {"AttributeName": "booking_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": Config.SEATS_TABLE,
            "KeySchema": [
                {"AttributeName": "show_id", "KeyType": "HASH"},
                {"AttributeName": "seat_id", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "show_id", "AttributeType": "S"},
                {"AttributeName": "seat_id", "AttributeType": "S"},
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": Config.SNACKS_TABLE,
            "KeySchema": [{"AttributeName": "snack_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "snack_id", "AttributeType": "S"},
                {"AttributeName": "category", "AttributeType": "S"},
                {"AttributeName": "snack_name", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "category-index",
                    "KeySchema": [
                        {"AttributeName": "category", "KeyType": "HASH"},
                        {"AttributeName": "snack_name", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": Config.SNACK_ORDERS_TABLE,
            "KeySchema": [{"AttributeName": "order_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "order_id", "AttributeType": "S"},
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "booking_id", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "user_id-index",
                    "KeySchema": [
                        {"AttributeName": "user_id", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "booking_id-index",
                    "KeySchema": [{"AttributeName": "booking_id", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
    ]


def ensure_tables_exist(client=None) -> list[str]:
    """Create all missing DynamoDB tables and wait until active."""
    client = client or get_dynamodb_client()
    existing_tables = set(client.list_tables().get("TableNames", []))
    created: list[str] = []

    for schema in get_table_definitions():
        table_name = schema["TableName"]
        if table_name in existing_tables:
            logger.info("Table already exists: %s", table_name)
            continue
        try:
            logger.info("Creating DynamoDB table: %s ...", table_name)
            client.create_table(**schema)
            waiter = client.get_waiter("table_exists")
            waiter.wait(TableName=table_name)
            created.append(table_name)
            logger.info("Table active: %s", table_name)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ResourceInUseException":
                logger.info("Table already created concurrently: %s", table_name)
            else:
                logger.error("Failed creating table %s: %s", table_name, exc)
                raise
    return created


if __name__ == "__main__":
    newly_created = ensure_tables_exist()
    print(f"DynamoDB setup complete. Created tables: {newly_created or 'None (all existed)'}")
