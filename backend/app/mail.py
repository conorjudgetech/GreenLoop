import html
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app import ai
from app.config import settings
from app.db import SessionLocal, new_id, utcnow
from app.models import Bag, BagOrder, Mail

pool = ThreadPoolExecutor(max_workers=1)
NO_HOST = "SMTP_HOST is not set."
EXAMPLE = "Example addresses are never sent."
# Source: https://www.rfc-editor.org/rfc/rfc2606
EXAMPLE_NAMES = ("example", "invalid", "localhost", "test")
EXAMPLE_DOMAINS = ("example.com", "example.net", "example.org")
# Source: https://www.rfc-editor.org/rfc/rfc8314#section-3.3
IMPLICIT_TLS_PORT = 465
TIMEOUT = 10


def example(email: str) -> bool:
    domain = email.rpartition("@")[2].strip().rstrip(".").lower()
    return domain.rpartition(".")[2] in EXAMPLE_NAMES or any(
        domain == name or domain.endswith(f".{name}") for name in EXAMPLE_DOMAINS
    )


def later(db: Session, email: str, subject: str, text: str, page: str) -> Mail:
    mail = Mail(id=new_id(), email=email, subject=subject, text=text, html=page)
    if not settings.smtp_host:
        mail.status, mail.reason = "Not sent", NO_HOST
    elif example(email):
        mail.status, mail.reason = "Not sent", EXAMPLE
    else:
        db.info.setdefault("mail", []).append(mail.id)
    db.add(mail)
    return mail


def bag_pass(db: Session, order: BagOrder, bag: Bag) -> Mail:
    shop = bag.business
    start, end = (moment.astimezone(ai.DUBLIN) for moment in (bag.collect_from, bag.collect_to))
    when = f"{start:%A} {start.day} {start:%B}, {start:%H:%M} to {end:%H:%M}"
    place = f"{shop.name}, {shop.address or shop.area}"
    link = f"{settings.public_url}/orders/{order.token}"
    subject = f"Your bag from {shop.name}"
    text = "\n".join(
        [
            bag.title,
            place,
            f"Collect {when}",
            "",
            f"Code {order.code}",
            "Show this code at the counter.",
            "",
            f"Your order: {link}",
        ]
    )
    safe = html.escape
    page = (
        '<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#1F2421">'
        f'<h1 style="margin:0 0 8px;font-size:22px">{safe(bag.title)}</h1>'
        f'<p style="margin:0">{safe(place)}</p>'
        f'<p style="margin:0 0 16px">Collect {safe(when)}</p>'
        '<p style="margin:0;color:#6B726E">Code</p>'
        '<p style="margin:0 0 4px;font:600 40px/48px Menlo,Consolas,monospace;letter-spacing:6px">'
        f"{safe(order.code)}</p>"
        '<p style="margin:0 0 16px">Show this code at the counter.</p>'
        f'<p style="margin:0"><a href="{safe(link)}" style="color:#1F4D3A">Your order</a></p>'
        "</div>"
    )
    return later(db, order.email, subject, text, page)


def message_of(mail: Mail) -> EmailMessage:
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = mail.email
    message["Subject"] = mail.subject
    message.set_content(mail.text)
    message.add_alternative(mail.html, subtype="html")
    return message


def send(message: EmailMessage) -> None:
    secure = settings.smtp_port == IMPLICIT_TLS_PORT
    checked = ssl.create_default_context()
    address = settings.smtp_host, settings.smtp_port
    if secure:
        server = smtplib.SMTP_SSL(*address, timeout=TIMEOUT, context=checked)
    else:
        server = smtplib.SMTP(*address, timeout=TIMEOUT)
    with server as smtp:
        if not secure:
            smtp.starttls(context=checked)
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


def deliver(ids: list[str]) -> None:
    with SessionLocal() as db:
        for mail in db.scalars(select(Mail).where(Mail.id.in_(ids))):
            try:
                send(message_of(mail))
            except (smtplib.SMTPException, OSError) as exc:
                mail.status, mail.reason = "Not sent", (str(exc) or type(exc).__name__)[:200]
            else:
                mail.status, mail.reason, mail.sent_at = "Sent", "", utcnow()
        db.commit()


@event.listens_for(Session, "after_commit")
def sent_after_commit(session: Session) -> None:
    if waiting := session.info.pop("mail", None):
        pool.submit(deliver, waiting)


@event.listens_for(Session, "after_rollback")
def dropped_after_rollback(session: Session) -> None:
    session.info.pop("mail", None)
