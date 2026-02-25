from __future__ import annotations

import json
import requests
from dataclasses import dataclass
from datetime import datetime


@dataclass
class GraphConfig:
    tenant_id: str
    client_id: str
    client_secret: str
    user_id: str
    scopes: str


class GraphClient:
    def __init__(self, config: GraphConfig) -> None:
        self.config = config
        self._token: str | None = None

    def _get_token(self) -> str:
        if self._token:
            return self._token
        url = f"https://login.microsoftonline.com/{self.config.tenant_id}/oauth2/v2.0/token"
        data = {
            "client_id": self.config.client_id,
            "client_secret": self.config.client_secret,
            "grant_type": "client_credentials",
            "scope": self.config.scopes,
        }
        resp = requests.post(url, data=data, timeout=30)
        resp.raise_for_status()
        token = resp.json().get("access_token", "")
        self._token = token
        return token

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._get_token()}", "Content-Type": "application/json"}

    def get_message(self, message_id: str) -> dict:
        url = f"https://graph.microsoft.com/v1.0/users/{self.config.user_id}/messages/{message_id}"
        resp = requests.get(url, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        return resp.json()

    def send_mail(self, subject: str, body: str, to: list[str], cc: list[str]) -> None:
        url = f"https://graph.microsoft.com/v1.0/users/{self.config.user_id}/sendMail"
        payload = {
            "message": {
                "subject": subject,
                "body": {"contentType": "HTML", "content": body},
                "toRecipients": [{"emailAddress": {"address": addr}} for addr in to],
                "ccRecipients": [{"emailAddress": {"address": addr}} for addr in cc],
            },
            "saveToSentItems": True,
        }
        resp = requests.post(url, headers=self._headers(), data=json.dumps(payload), timeout=30)
        resp.raise_for_status()


    def list_messages(self, search: str, top: int = 10, folder: str | None = None) -> list[dict]:
        if folder:
            base = f"https://graph.microsoft.com/v1.0/users/{self.config.user_id}/mailFolders/{folder}/messages"
        else:
            base = f"https://graph.microsoft.com/v1.0/users/{self.config.user_id}/messages"
        url = (
            f"{base}?$search=\"{search}\"&$top={top}"
            f"&$select=id,subject,from,body,receivedDateTime"
        )
        headers = self._headers()
        headers["ConsistencyLevel"] = "eventual"
        resp = requests.get(url, headers=headers, timeout=30)
        resp.raise_for_status()
        return resp.json().get("value", [])


    def poll_inbox(self, top: int = 20) -> list[dict]:
        """Fetch the most recent messages from the agent inbox, newest first."""
        url = (
            f"https://graph.microsoft.com/v1.0/users/{self.config.user_id}"
            f"/mailFolders/Inbox/messages"
            f"?$top={top}&$orderby=receivedDateTime+desc"
            f"&$select=id,subject,from,toRecipients,ccRecipients,body,receivedDateTime,conversationId,hasAttachments"
        )
        resp = requests.get(url, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        return resp.json().get("value", [])

    def list_attachments(self, message_id: str) -> list[dict]:
        url = (
            f"https://graph.microsoft.com/v1.0/users/{self.config.user_id}/messages/{message_id}/attachments"
            f"?$select=id,name,contentType,size,isInline"
        )
        resp = requests.get(url, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        return resp.json().get("value", [])

    def get_attachment_content(self, message_id: str, attachment_id: str) -> bytes:
        url = (
            f"https://graph.microsoft.com/v1.0/users/{self.config.user_id}/messages/{message_id}"
            f"/attachments/{attachment_id}/$value"
        )
        resp = requests.get(url, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        return resp.content
    def subscribe(self, notification_url: str, resource: str, validation_token: str, expiration: datetime) -> dict:
        url = "https://graph.microsoft.com/v1.0/subscriptions"
        payload = {
            "changeType": "created",
            "notificationUrl": notification_url,
            "resource": resource,
            "expirationDateTime": expiration.isoformat(),
            "clientState": validation_token,
        }
        resp = requests.post(url, headers=self._headers(), data=json.dumps(payload), timeout=30)
        resp.raise_for_status()
        return resp.json()
