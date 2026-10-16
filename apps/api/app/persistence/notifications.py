"""The bell: a person's alerts (booked, cancelled, venue cancelled, someone changed the plan...).

Alerts are written by the plan actions (`plan_chat.notify`); this module only reads them and marks them read.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from app.db.models import Notification
from app.db.session import session_scope
from app.persistence.messages import _uuid


def list_for(user_id: str, limit: int = 30) -> dict:
    """Newest first, plus how many are unread (the number on the bell)."""
    uid = _uuid(user_id)
    if uid is None:
        return {"unread": 0, "notifications": []}
    with session_scope() as s:
        rows = list(s.scalars(select(Notification).where(Notification.user_id == uid)
                              .order_by(Notification.created_at.desc()).limit(limit)))
        unread = s.scalar(select(func.count()).select_from(Notification)
                          .where(Notification.user_id == uid, Notification.read_at.is_(None)))
        return {"unread": unread, "notifications": [{
            "id": str(n.id), "type": n.type, "body": n.body,
            "plan_id": str(n.plan_id) if n.plan_id else None, "group_id": str(n.group_id) if n.group_id else None,
            "created_at": n.created_at.isoformat(), "read_at": n.read_at.isoformat() if n.read_at else None,
        } for n in rows]}


def mark_read(user_id: str, ids: list[str] | None = None) -> int:
    """Mark the given alerts (or all of them) as read, only ever this person's own. Returns what is still unread."""
    uid = _uuid(user_id)
    if uid is None:
        return 0
    with session_scope() as s:
        q = update(Notification).where(Notification.user_id == uid, Notification.read_at.is_(None))
        if ids is not None:
            q = q.where(Notification.id.in_([i for i in map(_uuid, ids) if i]))
        s.execute(q.values(read_at=datetime.now(timezone.utc)))
        return s.scalar(select(func.count()).select_from(Notification)
                        .where(Notification.user_id == uid, Notification.read_at.is_(None)))
