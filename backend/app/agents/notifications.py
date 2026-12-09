"""Notification Agent (PART 13): preference-gated delivery, dedup, history.

Email requires explicit opt-in AND configured SMTP. In-app notifications are
always stored. Duplicate alerts are prevented by unique dedup keys.
"""
from __future__ import annotations

import smtplib
import uuid
from email.mime.text import MIMEText

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..core.logging import get_logger
from ..db import utcnow
from ..models.event import Event
from ..models.notification import Briefing, DeliveryAttempt, Notification, NotificationPreference
from ..models.user import User

log = get_logger(__name__)

MAX_DELIVERY_ATTEMPTS = 3


def _create_notification(db: Session, user: User, kind: str, title: str, body: str,
                         ref_type: str, ref_id: uuid.UUID, dedup_key: str) -> Notification | None:
    exists = db.execute(select(Notification).where(Notification.dedup_key == dedup_key)).scalar_one_or_none()
    if exists:
        return None
    notification = Notification(user_id=user.id, kind=kind, title=title, body=body,
                                ref_type=ref_type, ref_id=ref_id, dedup_key=dedup_key)
    db.add(notification)
    db.flush()
    return notification


def send_email(db: Session, notification: Notification, to_address: str) -> DeliveryAttempt:
    settings = get_settings()
    prior = db.execute(select(DeliveryAttempt).where(
        DeliveryAttempt.notification_id == notification.id)).scalars().all()
    attempt = DeliveryAttempt(notification_id=notification.id, channel="email",
                              attempt=len(prior) + 1)
    db.add(attempt)
    if not settings.smtp_host or not settings.smtp_from:
        attempt.status = "skipped"
        attempt.error = "SMTP not configured; in-app notification only"
        db.commit()
        return attempt
    try:
        msg = MIMEText(notification.body, "plain", "utf-8")
        msg["Subject"] = notification.title
        msg["From"] = settings.smtp_from
        msg["To"] = to_address
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            if settings.smtp_starttls:
                server.starttls()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(settings.smtp_from, [to_address], msg.as_string())
        attempt.status = "sent"
        attempt.delivered_at = utcnow()
    except Exception as exc:
        attempt.status = "failed"
        attempt.error = str(exc)[:500]
        log.warning("email delivery failed", extra={"extra_data": {"error": attempt.error}})
    db.commit()
    return attempt


def notify_briefing(db: Session, briefing: Briefing) -> dict:
    users = db.execute(select(User).where(User.is_active.is_(True))).scalars().all()
    created = sent = skipped = 0
    pref_field = "weekly_report" if briefing.kind.startswith("weekly") else "daily_briefing"
    for user in users:
        pref = db.execute(select(NotificationPreference).where(
            NotificationPreference.user_id == user.id)).scalar_one_or_none()
        if pref is not None and not getattr(pref, pref_field):
            continue
        notification = _create_notification(
            db, user, "briefing", briefing.title,
            briefing.markdown[:5000], "briefing", briefing.id,
            dedup_key=f"briefing:{briefing.id}:{user.id}")
        if notification is None:
            continue
        created += 1
        if pref is not None and pref.email_enabled and pref.email_address:
            attempt = send_email(db, notification, pref.email_address)
            if attempt.status == "sent":
                sent += 1
            else:
                skipped += 1
    db.commit()
    return {"created": created, "emailed": sent, "email_skipped_or_failed": skipped}


def alert_important_events(db: Session, *, min_score: float = 80.0) -> dict:
    events = db.execute(select(Event).where(Event.importance_score >= min_score,
                                            Event.merged_into_id.is_(None))).scalars().all()
    prefs = db.execute(select(NotificationPreference).where(
        NotificationPreference.event_alerts.is_(True))).scalars().all()
    created = 0
    for pref in prefs:
        user = db.get(User, pref.user_id)
        if user is None or not user.is_active:
            continue
        for event in events:
            if event.importance_score < pref.event_alert_min_score:
                continue
            notification = _create_notification(
                db, user, "event_alert", f"Important event: {event.title[:120]}",
                event.summary[:2000], "event", event.id,
                dedup_key=f"event_alert:{event.id}:{user.id}")
            if notification is None:
                continue
            created += 1
            if pref.email_enabled and pref.email_address:
                send_email(db, notification, pref.email_address)
    db.commit()
    return {"alerts_created": created}


def retry_failed_deliveries(db: Session) -> int:
    failed = db.execute(select(DeliveryAttempt).where(
        DeliveryAttempt.status == "failed", DeliveryAttempt.attempt < MAX_DELIVERY_ATTEMPTS)
    ).scalars().all()
    retried = 0
    for attempt in failed:
        notification = db.get(Notification, attempt.notification_id)
        if notification is None:
            continue
        pref = db.execute(select(NotificationPreference).where(
            NotificationPreference.user_id == notification.user_id)).scalar_one_or_none()
        if pref and pref.email_enabled and pref.email_address:
            send_email(db, notification, pref.email_address)
            retried += 1
    return retried