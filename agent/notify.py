"""Avisos al equipo: Zoho Cliq (webhook entrante) y/o email por SMTP (p. ej. Zoho Mail)."""
import os
import smtplib
from email.message import EmailMessage

import requests


def notify(subject: str, text: str):
    url = os.getenv("APP_URL", "")
    body = f"{text}\n\n{('Abrir: ' + url) if url else ''}".strip()
    sent = False
    if os.getenv("CLIQ_WEBHOOK_URL"):
        try:
            requests.post(os.environ["CLIQ_WEBHOOK_URL"], json={"text": f"*{subject}*\n{body}"}, timeout=20)
            sent = True
        except requests.RequestException as e:
            print("Cliq:", e)
    if os.getenv("SMTP_HOST") and os.getenv("NOTIFY_TO"):
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, os.environ["SMTP_USER"], os.environ["NOTIFY_TO"]
        msg.set_content(body)
        try:
            with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "465"))) as s:
                s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                s.send_message(msg)
            sent = True
        except Exception as e:  # noqa: BLE001
            print("Email:", e)
    if not sent:
        print(f"[aviso] {subject}\n{body}")
