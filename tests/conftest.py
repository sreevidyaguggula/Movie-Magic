"""Shared pytest fixtures using moto to mock AWS DynamoDB and SNS locally."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Ensure test environment never hits real AWS and allows HTTP test sessions
os.environ["AWS_ACCESS_KEY_ID"] = "testing"
os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
os.environ["AWS_SECURITY_TOKEN"] = "testing"
os.environ["AWS_SESSION_TOKEN"] = "testing"
os.environ["AWS_DEFAULT_REGION"] = "ap-south-1"
os.environ["AWS_REGION"] = "ap-south-1"
os.environ["FLASK_ENV"] = "development"
os.environ["ALLOW_HTTP_SESSION"] = "true"
os.environ["USE_MOCK_AWS"] = "false"


@pytest.fixture()
def aws_env():
    """Spin up clean mocked DynamoDB tables and SNS topic per test."""
    with mock_aws():
        sns_client = boto3.client("sns", region_name="ap-south-1")
        topic_resp = sns_client.create_topic(Name="MovieMagicNotifications")
        topic_arn = topic_resp["TopicArn"]

        from config import Config
        from dynamodb_setup import ensure_tables_exist
        from sample_data import seed_sample_data

        Config.SNS_TOPIC_ARN = topic_arn
        Config.USE_MOCK_AWS = False

        ddb_client = boto3.client("dynamodb", region_name="ap-south-1")
        ensure_tables_exist(ddb_client)

        from app import create_app

        app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SESSION_COOKIE_SECURE": False,
            }
        )
        db = app.extensions["db"]
        seed_sample_data(db)

        auth = app.extensions["auth"]
        auth.create_admin_user(
            name="Admin User",
            email="admin@moviemagic.local",
            phone="9999999999",
            password="AdminPassword123!",
        )

        yield app


@pytest.fixture()
def client(aws_env):
    return aws_env.test_client()
