"""CLI utility to create an administrator account in DynamoDB."""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dynamodb_setup import ensure_tables_exist
from services.auth_service import AuthError, AuthService
from services.dynamodb_service import DynamoDBService


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a Movie Magic administrator user.")
    parser.add_argument("--name", default="Movie Magic Admin", help="Administrator full name")
    parser.add_argument("--email", required=True, help="Administrator email address")
    parser.add_argument("--phone", default="9999999999", help="Administrator phone number")
    parser.add_argument("--password", default="", help="Admin password (prompted securely if omitted)")
    args = parser.parse_args()

    password = args.password or getpass.getpass("Enter administrator password (min 8 chars): ")

    db = DynamoDBService()
    ensure_tables_exist(db.client)
    auth = AuthService(db)

    try:
        admin = auth.create_admin_user(
            name=args.name,
            email=args.email,
            phone=args.phone,
            password=password,
        )
    except AuthError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Admin user created successfully: {admin['user_id']} ({admin['email']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
