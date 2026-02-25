#!/usr/bin/env python3
"""
Register a Microsoft Graph webhook subscription for the agent mailbox.
Run once (or again when the subscription expires, max ~179 days).

Usage:
    python scripts/subscribe.py --url https://xxxx.ngrok-free.app
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Allow running from repo root without installing the package
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

from coordination.email.graph_client import GraphClient, GraphConfig


def main() -> None:
    parser = argparse.ArgumentParser(description="Register Graph webhook subscription")
    parser.add_argument(
        "--url",
        required=True,
        help="Public HTTPS URL of your webhook, e.g. https://xxxx.ngrok-free.app",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=179,
        help="Subscription lifetime in days (max 179 for mail, default: 179)",
    )
    args = parser.parse_args()

    notification_url = args.url.rstrip("/") + "/webhook"

    tenant_id = os.environ["GRAPH_TENANT_ID"]
    client_id = os.environ["GRAPH_CLIENT_ID"]
    client_secret = os.environ["GRAPH_CLIENT_SECRET"]
    # Monitor the agent mailbox, not the admin/personal account
    user_id = os.environ.get("GRAPH_AGENT_USER_ID") or "agent@jasonmanhattangmail.onmicrosoft.com"
    scopes = os.environ.get("GRAPH_SCOPES", "https://graph.microsoft.com/.default")
    validation_token = os.environ.get("GRAPH_WEBHOOK_VALIDATION_TOKEN", "")

    if not client_secret:
        sys.exit("ERROR: GRAPH_CLIENT_SECRET is not set in .env")

    client = GraphClient(
        GraphConfig(
            tenant_id=tenant_id,
            client_id=client_id,
            client_secret=client_secret,
            user_id=user_id,
            scopes=scopes,
        )
    )

    expiration = datetime.now(timezone.utc) + timedelta(days=args.days)

    print(f"Registering subscription...")
    print(f"  notificationUrl : {notification_url}")
    print(f"  monitored user  : {user_id}")
    print(f"  resource        : users/{user_id}/mailFolders('Inbox')/messages")
    print(f"  expires         : {expiration.isoformat()}")
    print()
    print("NOTE: coord-webhook must be running (coord-webhook) so Graph can validate the URL.")
    print()

    try:
        result = client.subscribe(
            notification_url=notification_url,
            resource=f"users/{user_id}/mailFolders('Inbox')/messages",
            validation_token=validation_token,
            expiration=expiration,
        )
    except Exception as exc:
        # Try to extract the Graph error detail from the response
        detail = ""
        if hasattr(exc, "response") and exc.response is not None:
            try:
                detail = exc.response.json().get("error", {}).get("message", "")
            except Exception:
                detail = exc.response.text
        msg = f"{exc}\n  Graph error: {detail}" if detail else str(exc)
        sys.exit(f"ERROR: Graph subscription failed — {msg}")

    sub_id = result.get("id", "unknown")
    exp = result.get("expirationDateTime", "unknown")
    print(f"\n✅ Subscription registered!")
    print(f"   id      : {sub_id}")
    print(f"   expires : {exp}")
    print(f"\nSave the subscription ID — you'll need it to renew or delete it.")
    print(f"Renewal command (re-run with same --url before expiry):")
    print(f"  python scripts/subscribe.py --url {args.url}")


if __name__ == "__main__":
    main()
