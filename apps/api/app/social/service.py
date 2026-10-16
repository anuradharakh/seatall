"""Friends and groups (DATA_MODEL.md §2.2, ROLLOUT_PLAN S8).

Friends are one-sided adds (no request/accept). Friends shown = `friends` rows plus
everyone the user shares an active group with. An admin creates a group from friends.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.data import directory
from app.db.models import Conversation, Friend, Group, GroupMember, User
from app.db.session import session_scope
from app.persistence.messages import _uuid

MAX_GROUP_NAME = 100


class SocialError(Exception):
    """`kind` is one of: not_found, forbidden, invalid."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


def _person(u: User) -> dict:
    return {"id": str(u.id), "handle": u.handle, "display_name": u.display_name, "photo_url": u.photo_url}


def _me(session, user_id: str) -> User:
    uid = _uuid(user_id)
    user = session.get(User, uid) if uid else None
    if user is None or user.status != "active":
        raise SocialError("forbidden", "Unknown user")
    return user


def _group_mates(session, uid: uuid.UUID) -> set[uuid.UUID]:
    mine = select(GroupMember.group_id).where(GroupMember.user_id == uid, GroupMember.status == "active")
    return set(session.scalars(select(GroupMember.user_id).where(
        GroupMember.group_id.in_(mine), GroupMember.status == "active", GroupMember.user_id != uid)))


def _friend_ids(session, uid: uuid.UUID) -> dict[uuid.UUID, str]:
    """friend id -> 'friend' (added) or 'group' (shares a group)."""
    out = {u: "group" for u in _group_mates(session, uid)}
    out.update({f: "friend" for f in session.scalars(select(Friend.friend_id).where(Friend.user_id == uid))})
    return out


def me(user_id: str) -> dict:
    with session_scope() as s:
        user = _me(s, user_id)
        assistant = s.scalar(select(Conversation.id).where(Conversation.kind == "assistant", Conversation.owner_user_id == user.id))
        return {**_person(user), "assistant_conversation_id": str(assistant) if assistant else None}


def search_users(user_id: str, q: str) -> list[dict]:
    """Members by exact @handle or exact email; never the caller; no email in the result."""
    q = (q or "").strip()
    if not q:
        raise SocialError("invalid", "Search needs a @handle or an email")
    with session_scope() as s:
        me_ = _me(s, user_id)
        by = User.email == q if "@" in q.lstrip("@") else User.handle == q.lstrip("@")
        rows = s.scalars(select(User).where(by, User.status == "active", User.id != me_.id, User.deleted_at.is_(None)))
        return [_person(u) for u in rows]


def add_friend(user_id: str, handle: str | None = None, friend_id: str | None = None) -> dict:
    with session_scope() as s:
        me_ = _me(s, user_id)
        if friend_id:
            fid = _uuid(friend_id)
            other = s.get(User, fid) if fid else None
        elif handle:
            other = s.scalar(select(User).where(User.handle == handle.lstrip("@")))
        else:
            raise SocialError("invalid", "Give a handle or a friend_id")
        if other is None or other.status != "active":
            raise SocialError("not_found", "No such SeatAll member")
        if other.id == me_.id:
            raise SocialError("invalid", "You can't add yourself")
        s.execute(insert(Friend).values(user_id=me_.id, friend_id=other.id, source="handle").on_conflict_do_nothing())
        return _person(other)


def list_friends(user_id: str) -> list[dict]:
    with session_scope() as s:
        me_ = _me(s, user_id)
        ids = _friend_ids(s, me_.id)
        people = {u.id: u for u in s.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
        return sorted(({**_person(people[i]), "via": via} for i, via in ids.items() if i in people),
                      key=lambda p: p["display_name"].lower())


def list_groups(user_id: str) -> list[dict]:
    with session_scope() as s:
        me_ = _me(s, user_id)
        gids = list(s.scalars(select(GroupMember.group_id).where(GroupMember.user_id == me_.id, GroupMember.status == "active")))
        out = []
        for g in s.scalars(select(Group).where(Group.id.in_(gids)).order_by(Group.name)):
            members = s.execute(select(User, GroupMember.role).join(GroupMember, GroupMember.user_id == User.id)
                                .where(GroupMember.group_id == g.id, GroupMember.status == "active")).all()
            conv = s.scalar(select(Conversation.id).where(Conversation.group_id == g.id))
            out.append({"id": str(g.id), "name": g.name, "status": g.status,
                        "conversation_id": str(conv) if conv else None, "is_admin": g.created_by == me_.id,
                        "members": [{**_person(u), "role": role} for u, role in members]})
        return out


def create_group(user_id: str, name: str, member_ids: list[str]) -> dict:
    """The caller becomes the admin; every member must be one of the caller's friends."""
    name = (name or "").strip()
    if not name or len(name) > MAX_GROUP_NAME:
        raise SocialError("invalid", f"A group needs a name of 1-{MAX_GROUP_NAME} characters")
    wanted = {m for m in map(_uuid, member_ids or []) if m}
    if len(wanted) != len(set(member_ids or [])):
        raise SocialError("invalid", "member_ids must be user ids")
    with session_scope() as s:
        me_ = _me(s, user_id)
        wanted.discard(me_.id)
        if not wanted:
            raise SocialError("invalid", "Pick at least one friend")
        strangers = wanted - set(_friend_ids(s, me_.id))
        if strangers:
            raise SocialError("invalid", "You can only add your friends to a group")
        group = Group(name=name, status="active", created_by=me_.id)
        s.add(group)
        s.flush()
        now = func.now()
        s.add(GroupMember(group_id=group.id, user_id=me_.id, role="admin", status="active", joined_at=now))
        s.add_all(GroupMember(group_id=group.id, user_id=m, role="member", status="active", joined_at=now) for m in wanted)
        conv = Conversation(kind="group", group_id=group.id)
        s.add(conv)
        s.flush()
        gid, cid = str(group.id), str(conv.id)
    directory.refresh()        # the agent resolves groups from the directory cache
    return next(g for g in list_groups(user_id) if g["id"] == gid) | {"conversation_id": cid}
