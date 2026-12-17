"""CLI utility to create the MovieMagicNotifications Amazon SNS topic and email subscription."""

from __future__ import annotations

import argparse
import os
import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def main() -> int:
    parser = argparse.ArgumentParser(description="Create MovieMagicNotifications SNS topic and subscribe an email.")
    parser.add_argument("--topic-name", default="MovieMagicNotifications", help="SNS topic name")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "ap-south-1"), help="AWS region")
    parser.add_argument("--email", default="", help="Optional email address to subscribe to the topic")
    args = parser.parse_args()

    try:
        sns = boto3.client("sns", region_name=args.region)
        resp = sns.create_topic(Name=args.topic_name)
        topic_arn = resp["TopicArn"]
        print(f"SNS Topic ready: {topic_arn}")

        if args.email:
            sub = sns.subscribe(
                TopicArn=topic_arn,
                Protocol="email",
                Endpoint=args.email.strip(),
            )
            print(f"Subscription requested (status={sub.get('SubscriptionArn')}).")
            print(f"IMPORTANT: Open {args.email} and click 'Confirm subscription' in the AWS confirmation email.")

        print(f"\nAdd this to your .env file:\nSNS_TOPIC_ARN={topic_arn}")
        return 0
    except (ClientError, BotoCoreError) as exc:
        print(f"Error creating SNS topic: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
