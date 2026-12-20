import smtplib
import ssl

import pytest
from sqlalchemy import select

from app import mail
from app.config import settings
from app.models import Mail
from tests.conftest import Inline


class FakeSMTP:
    made: list["FakeSMTP"] = []
    refuse = False

    def __init__(self, host, port, timeout, context=None):
        self.host, self.port, self.timeout, self.context = host, port, timeout, context
        self.steps, self.messages = [], []
        FakeSMTP.made.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.steps.append("quit")

    def starttls(self, context=None):
        self.context = context
        self.steps.append("starttls")

    def login(self, user, password):
        if self.refuse:
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Authentication failed")
        self.steps.append(("login", user, password))

    def send_message(self, message):
        self.messages.append(message)


class FakeSMTPOverTLS(FakeSMTP):
    pass


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.made = []
    monkeypatch.setattr(FakeSMTP, "refuse", False)
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", FakeSMTPOverTLS)
    monkeypatch.setattr(mail, "pool", Inline())
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.ie")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_user", "greenloop")
    monkeypatch.setattr(settings, "smtp_password", "harbour-lantern")
    monkeypatch.setattr(settings, "mail_from", "GreenLoop <hello@greenloop.ie>")
    return FakeSMTP


def write(db, email="ciara@example.ie"):
    made = mail.later(db, email, "Your bag from Áine's Café", "Code 4821", "<p>Code 4821</p>")
    db.commit()
    return db.get(Mail, made.id)


def test_with_no_smtp_host_a_message_waits_in_the_outbox_as_not_sent_with_the_reason(
    db, monkeypatch
):
    monkeypatch.setattr(settings, "smtp_host", "")
    kept = write(db)
    assert (kept.status, kept.reason) == ("Not sent", "SMTP_HOST is not set.")
    assert (kept.email, kept.subject, kept.text) == (
        "ciara@example.ie",
        "Your bag from Áine's Café",
        "Code 4821",
    )


@pytest.mark.parametrize(
    "email",
    [
        "ciaran@greenloop.example",
        "deleted-1@deleted.invalid",
        "x@shop.test",
        "x@localhost",
        "x@example.com",
        "x@mail.example.org",
    ],
)
def test_an_example_address_waits_in_the_outbox_and_never_reaches_the_server(db, smtp, email):
    kept = write(db, email)
    assert (kept.status, kept.reason) == ("Not sent", "Example addresses are never sent.")
    assert smtp.made == []


def test_a_message_goes_over_starttls_after_signing_in_with_plain_text_and_html(db, smtp):
    kept = write(db)
    db.refresh(kept)
    server = smtp.made[0]
    assert (server.host, server.port, type(server)) == ("smtp.example.ie", 587, FakeSMTP)
    assert server.context.verify_mode == ssl.CERT_REQUIRED and server.context.check_hostname
    assert server.steps == ["starttls", ("login", "greenloop", "harbour-lantern"), "quit"]
    message = server.messages[0]
    assert (message["From"], message["To"]) == (
        "GreenLoop <hello@greenloop.ie>",
        "ciara@example.ie",
    )
    assert message["Subject"] == "Your bag from Áine's Café"
    assert message.get_body(("plain",)).get_content().strip() == "Code 4821"
    assert message.get_body(("html",)).get_content().strip() == "<p>Code 4821</p>"
    assert kept.status == "Sent" and kept.sent_at is not None


def test_port_465_uses_tls_from_the_start(db, smtp, monkeypatch):
    monkeypatch.setattr(settings, "smtp_port", 465)
    write(db)
    server = smtp.made[0]
    assert type(server) is FakeSMTPOverTLS and "starttls" not in server.steps
    assert server.context.verify_mode == ssl.CERT_REQUIRED and server.context.check_hostname


def test_without_a_user_it_sends_without_signing_in(db, smtp, monkeypatch):
    monkeypatch.setattr(settings, "smtp_user", "")
    write(db)
    assert smtp.made[0].steps == ["starttls", "quit"] and smtp.made[0].messages


def test_a_refused_message_stays_in_the_outbox_as_not_sent_with_what_the_server_said(db, smtp):
    smtp.refuse = True
    kept = write(db)
    db.refresh(kept)
    assert kept.status == "Not sent" and "Authentication failed" in kept.reason
    assert smtp.made[0].messages == []


def test_a_message_from_a_change_that_is_undone_is_never_sent(db, smtp):
    mail.later(db, "ciara@example.ie", "Your bag", "Code 4821", "<p>Code 4821</p>")
    db.rollback()
    assert smtp.made == [] and db.scalars(select(Mail)).all() == []
