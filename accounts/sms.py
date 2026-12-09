"""Simulated SMS delivery. Real SMS is out of scope: the console backend prints messages.

Set `SMS_BACKEND = "locmem"` (tests do) to collect messages in `outbox` instead.
"""

from dataclasses import dataclass

from django.conf import settings


@dataclass
class SMSMessage:
    to: str
    body: str


outbox: list[SMSMessage] = []


def send_sms(to, body):
    message = SMSMessage(to=to, body=body)
    if getattr(settings, "SMS_BACKEND", "console") == "locmem":
        outbox.append(message)
    else:
        print(f"\n----- SMS to {to} -----\n{body}\n-----------------------\n", flush=True)
    return message
