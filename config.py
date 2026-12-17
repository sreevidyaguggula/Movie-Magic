"""Application configuration for Movie Magic."""

import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Base configuration loaded from environment variables."""

    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or os.urandom(32)
    FLASK_ENV = os.environ.get("FLASK_ENV", "production")
    DEBUG = FLASK_ENV == "development"

    # Session & Cookie Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = FLASK_ENV == "production" and os.environ.get("ALLOW_HTTP_SESSION", "false").lower() != "true"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=6)

    # CSRF Protection
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024

    # AWS Configuration (IAM Role credentials used automatically by boto3 on EC2)
    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")
    SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")
    DYNAMODB_ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL") or None
    DYNAMODB_TABLE_PREFIX = os.environ.get("DYNAMODB_TABLE_PREFIX", "MovieMagic_")
    USE_MOCK_AWS = os.environ.get("USE_MOCK_AWS", "false").lower() == "true"

    # Table Names
    USERS_TABLE = f"{DYNAMODB_TABLE_PREFIX}Users"
    MOVIES_TABLE = f"{DYNAMODB_TABLE_PREFIX}Movies"
    THEATRES_TABLE = f"{DYNAMODB_TABLE_PREFIX}Theatres"
    SHOWS_TABLE = f"{DYNAMODB_TABLE_PREFIX}Shows"
    BOOKINGS_TABLE = f"{DYNAMODB_TABLE_PREFIX}Bookings"
    SEATS_TABLE = f"{DYNAMODB_TABLE_PREFIX}Seats"
    SNACKS_TABLE = f"{DYNAMODB_TABLE_PREFIX}Snacks"
    SNACK_ORDERS_TABLE = f"{DYNAMODB_TABLE_PREFIX}SnackOrders"
    CONTACTS_TABLE = f"{DYNAMODB_TABLE_PREFIX}Contacts"

    # Seat layout defaults (Rows A-F, 10 seats per row = 60 seats)
    SEAT_ROWS = ["A", "B", "C", "D", "E", "F"]
    SEATS_PER_ROW = 10
    DEFAULT_TICKET_PRICE = 200
