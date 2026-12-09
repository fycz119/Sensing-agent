"""Notifications + saved items + user preferences."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import get_current_user
from ..db import get_db, utcnow
from ..models.notification import DeliveryAttempt, Notification, NotificationPreference
from ..models.user import SavedItem, User
from ..schemas.api import NotificationPreferenceRequest, SavedItemRequest
from .serialize import row_dict

router = APIRouter(prefix="/api", tags=["notifications"])


@router.get("/notifications")
def list_notifications(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                       unread_only: bool = False, limit: int = 50):
    query = select(Notification).where(Notification.user_id == user.id).order_by(
        Notification.created_at.desc()).limit(limit)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    return [row_dict(n, ["id", "kind", "title", "body", "ref_type", "ref_id", "read_at", "created_at"])
            for n in db.execute(query).scalars()]


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: uuid.UUID, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    n.read_at = utcnow()
    db.commit()
    return {"read": True}


@router.get("/notifications/preferences")
def get_preferences(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    pref = db.execute(select(NotificationPreference).where(
        NotificationPreference.user_id == user.id)).scalar_one_or_none()
    if pref is None:
        pref = NotificationPreference(user_id=user.id)
        db.add(pref)
        db.commit()
    return row_dict(pref, ["email_enabled", "email_address", "daily_briefing", "weekly_report",
                           "event_alerts", "event_alert_min_score", "timezone"])


@router.put("/notifications/preferences")
def update_preferences(body: NotificationPreferenceRequest, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    pref = db.execute(select(NotificationPreference).where(
        NotificationPreference.user_id == user.id)).scalar_one_or_none()
    if pref is None:
        pref = NotificationPreference(user_id=user.id)
        db.add(pref)
    for field, value in body.model_dump().items():
        setattr(pref, field, value)
    db.commit()
    return row_dict(pref, ["email_enabled", "email_address", "daily_briefing", "weekly_report",
                           "event_alerts", "event_alert_min_score", "timezone"])


@router.get("/notifications/delivery-history")
def delivery_history(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                     limit: int = 50):
    rows = db.execute(
        select(DeliveryAttempt, Notification)
        .join(Notification, Notification.id == DeliveryAttempt.notification_id)
        .where(Notification.user_id == user.id)
        .order_by(DeliveryAttempt.created_at.desc()).limit(limit)
    ).all()
    return [{"notification_title": n.title,
             **row_dict(a, ["id", "channel", "attempt", "status", "error", "delivered_at", "created_at"])}
            for a, n in rows]


@router.post("/saved")
def save_item(body: SavedItemRequest, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    exists = db.execute(select(SavedItem).where(
        SavedItem.user_id == user.id, SavedItem.item_type == body.item_type,
        SavedItem.item_id == body.item_id)).scalar_one_or_none()
    if exists:
        return {"saved": True, "id": str(exists.id)}
    item = SavedItem(user_id=user.id, item_type=body.item_type, item_id=body.item_id, note=body.note)
    db.add(item)
    db.commit()
    return {"saved": True, "id": str(item.id)}


@router.get("/saved")
def list_saved(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [row_dict(s, ["id", "item_type", "item_id", "note", "created_at"])
            for s in db.execute(select(SavedItem).where(SavedItem.user_id == user.id)
                                .order_by(SavedItem.created_at.desc())).scalars()]