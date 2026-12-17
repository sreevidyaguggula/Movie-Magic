"""Amazon SNS integration for Movie Magic booking confirmation emails."""

from __future__ import annotations

import logging
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from config import Config
from services.dynamodb_service import maybe_start_mock_aws

logger = logging.getLogger(__name__)


class SNSService:
    """Publishes booking confirmation and contact notifications via Amazon SNS."""

    def __init__(self) -> None:
        maybe_start_mock_aws()
        self.client = boto3.client("sns", region_name=Config.AWS_REGION)
        self.topic_arn = Config.SNS_TOPIC_ARN

    def send_booking_confirmation(self, booking: dict[str, Any], customer_name: str) -> dict[str, Any]:
        """Publish ticket booking confirmation to MovieMagicNotifications SNS topic.

        Note: A standard SNS email topic delivers messages to all confirmed topic
        subscribers. For customer-specific email delivery in production, configure
        SNS filter policies on subscription attributes or integrate Amazon SES.
        """
        if booking.get("booking_status") != "CONFIRMED":
            logger.info("Skipping SNS notification because booking status is not CONFIRMED.")
            return {"sent": False, "reason": "Booking not confirmed"}

        if not self.topic_arn:
            logger.warning("SNS_TOPIC_ARN is not configured; skipping SNS publish.")
            return {"sent": False, "reason": "SNS_TOPIC_ARN not configured"}

        seats_str = ", ".join(booking.get("selected_seats", []))
        snack_items = booking.get("snack_items", [])
        if snack_items:
            snack_lines = ", ".join(
                f"{item['snack_name']} x{item['quantity']} (INR {item['subtotal']})"
                for item in snack_items
            )
            snack_block = (
                f"Ticket Charges: INR {booking.get('ticket_amount', booking.get('total_amount', 0))}\n"
                f"Snacks Ordered: {snack_lines}\n"
                f"Snack Charges : INR {booking.get('snack_amount', 0)}\n"
            )
        else:
            snack_block = ""

        subject = "Movie Magic - Ticket Booking Confirmation"
        message = (
            "Hello {name},\n\n"
            "Your movie ticket booking has been confirmed!\n\n"
            "Booking Details:\n"
            "----------------------------------------\n"
            "Customer Name : {name}\n"
            "Booking ID    : {booking_id}\n"
            "Movie Name    : {movie_name}\n"
            "Theatre Name  : {theatre_name}\n"
            "Show Date     : {show_date}\n"
            "Show Time     : {show_time}\n"
            "Selected Seats: {seats}\n"
            "{snack_block}"
            "Total Amount  : INR {amount}\n"
            "Booking Status: {status}\n"
            "----------------------------------------\n\n"
            "Thank you for choosing Movie Magic!\n"
            "YOUR MOVIE. YOUR SEATS. YOUR EXPERIENCE.\n"
        ).format(
            name=customer_name,
            booking_id=booking.get("booking_id", ""),
            movie_name=booking.get("movie_name", ""),
            theatre_name=booking.get("theatre_name", ""),
            show_date=booking.get("show_date", ""),
            show_time=booking.get("show_time", ""),
            seats=seats_str,
            snack_block=snack_block,
            amount=booking.get("total_amount", 0),
            status=booking.get("booking_status", ""),
        )

        try:
            # MessageAttributes enables optional SNS subscription filter policies
            # for customer-specific email routing when configured on subscriptions.
            response = self.client.publish(
                TopicArn=self.topic_arn,
                Subject=subject[:100],
                Message=message,
                MessageAttributes={
                    "customer_email": {
                        "DataType": "String",
                        "StringValue": str(booking.get("customer_email", "unknown")),
                    },
                    "event_type": {
                        "DataType": "String",
                        "StringValue": "BOOKING_CONFIRMED",
                    },
                },
            )
            message_id = response.get("MessageId", "")
            logger.info("SNS booking confirmation published: MessageId=%s", message_id)
            return {"sent": True, "message_id": message_id}
        except (ClientError, BotoCoreError) as exc:
            logger.error("Failed to publish SNS notification: %s", exc)
            return {"sent": False, "reason": str(exc)}

    def send_contact_notification(self, name: str, email: str, subject: str, body: str) -> dict[str, Any]:
        """Forward customer contact inquiry to the SNS topic when configured."""
        if not self.topic_arn:
            return {"sent": False, "reason": "SNS_TOPIC_ARN not configured"}

        message = (
            "New Movie Magic Contact Inquiry\n"
            "----------------------------------------\n"
            f"Name   : {name}\n"
            f"Email  : {email}\n"
            f"Subject: {subject}\n\n"
            f"Message:\n{body}\n"
        )
        try:
            resp = self.client.publish(
                TopicArn=self.topic_arn,
                Subject=f"Movie Magic Contact: {subject}"[:100],
                Message=message,
            )
            return {"sent": True, "message_id": resp.get("MessageId", "")}
        except (ClientError, BotoCoreError) as exc:
            logger.error("Failed to publish contact SNS message: %s", exc)
            return {"sent": False, "reason": str(exc)}
