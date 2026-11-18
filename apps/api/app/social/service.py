"""Friends and groups (DATA_MODEL.md §2.2, ROLLOUT_PLAN S8).

Friends are one-sided adds (no request/accept). Friends shown = `friends` rows plus
everyone the user shares an active group with. An admin creates a group from friends.

Membership after that (UX v2 / B-V6, decided 2026-11-02): any member adds one of their friends; anyone leaves,
except the admin while others remain (make someone else admin first) and the organizer of one of the group's
open plans (hand it off first). Leaving answers "can't make it" on the group's open plans. Each change is a
system line in the group chat; the person added gets no alert (no such alert type yet).
"""

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.data import directory
from app.db.models import Conversation, Friend, Group, GroupMember, User
from app.db.session import session_scope
from app.persistence.messages import _uuid
from app.services import rhythm

MAX_GROUP_NAME = 100
HANDLE = re.compile(r"^[a-z0-9_]{3,30}$")          # users.handle_format
# "@SeatAll" in a chat calls the agent, so nobody may be called that (or sound like everyone / staff)
RESERVED_HANDLES = {"seatall", "seat_all", "everyone", "here", "admin", "support", "help"}


class SocialError(Exception):
    """`kind` is one of: not_found, forbidden, invalid, conflict."""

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
        return {**_person(user), "full_name": user.full_name, "phone": user.phone_e164,     # your own only, never others'
                "assistant_conversation_id": str(assistant) if assistant else None}


def update_me(user_id: str, full_name: str | None = None, handle: str | None = None, phone: str | None = None) -> dict:
    """Change your full name, @username and/or booking phone (UX v2 onboarding step 1 and the Profile). The first name
    everyone sees follows the full name's first word, as the seed people's do. A @username is lower case, 3-30 letters,
    digits or _, unique whatever the case, and never one of RESERVED_HANDLES. The phone is the one a booking uses
    (a US number or one with its +country code, stored as E.164); "" removes it, and the next booking asks again."""
    if full_name is None and handle is None and phone is None:
        raise SocialError("invalid", "Nothing to change")
    with session_scope() as s:
        user = _me(s, user_id)
        if full_name is not None:
            name = re.sub(r"\s+", " ", full_name).strip()
            if not 1 <= len(name) <= 100:
                raise SocialError("invalid", "Your name needs 1-100 characters")
            first = name.split(" ")[0]
            if len(first) > 50:
                raise SocialError("invalid", "Your first name can have at most 50 characters")
            user.full_name, user.display_name = name, first
        if handle is not None:
            h = handle.strip().lstrip("@").lower()
            if not HANDLE.match(h):
                raise SocialError("invalid", "A @username has 3-30 lower-case letters, digits or _")
            if h in RESERVED_HANDLES:
                raise SocialError("invalid", f"@{h} is reserved")
            taken = s.scalar(select(User.id).where(User.handle == h, User.id != user.id))
            if taken is not None:
                raise SocialError("conflict", "That @username is taken")
            user.handle = h
        if phone is not None:
            from app.services.booking_flow import normalize_phone
            number = normalize_phone(phone) if phone.strip() else None
            if phone.strip() and number is None:
                raise SocialError("invalid", "Enter a US number or one with its country code, like +44 20 7946 0958")
            user.phone_e164 = number
        s.flush()
    directory.refresh()              # the agent finds people by name and @username through the directory
    return me(user_id)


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
                        "conversation_id": str(conv) if conv else None,
                        "is_admin": any(u.id == me_.id and role == "admin" for u, role in members),
                        "members": [{**_person(u), "role": role} for u, role in members],
                        "recurring": g.recurring, "rhythm": rhythm.for_group(s, g)})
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


def _membership(s, group_id: str, uid: uuid.UUID) -> tuple[Group, GroupMember]:
    """The active group and the caller's active membership of it; not_found otherwise (no peeking at others')."""
    gid = _uuid(group_id)
    group = s.get(Group, gid) if gid else None
    mine = s.get(GroupMember, (gid, uid)) if group else None
    if group is None or group.status != "active" or mine is None or mine.status != "active":
        raise SocialError("not_found", "Group not found")
    return group, mine


def _say(s, group: Group, actor: uuid.UUID, line: str) -> None:
    """A system line in the group's chat (in this transaction, so it goes out with the change)."""
    from app.chat.events import notify_message
    from app.db.models import Message
    conv = s.scalar(select(Conversation.id).where(Conversation.group_id == group.id))
    if conv is None:
        return
    msg = Message(conversation_id=conv, sender_type="system", text=line)
    s.add(msg)
    s.flush()
    s.execute(Conversation.__table__.update().where(Conversation.id == conv).values(last_message_id=msg.id, updated_at=func.now()))
    notify_message(s, conv, msg.id)


def add_member(user_id: str, group_id: str, member_id: str) -> dict:
    """Any member adds one of their friends (or someone who left, back). 409 if they're already in."""
    with session_scope() as s:
        me_ = _me(s, user_id)
        group, _ = _membership(s, group_id, me_.id)
        uid = _uuid(member_id)
        if uid is None or uid == me_.id:
            raise SocialError("invalid", "Pick someone to add")
        if uid not in _friend_ids(s, me_.id):
            raise SocialError("invalid", "You can only add your friends to a group")
        person = s.get(User, uid)
        if person is None or person.status != "active":
            raise SocialError("not_found", "Unknown user")
        row = s.get(GroupMember, (group.id, uid))
        if row is not None and row.status == "active":
            raise SocialError("conflict", f"{person.display_name} is already in {group.name}")
        if row is None:
            s.add(GroupMember(group_id=group.id, user_id=uid, role="member", status="active", joined_at=func.now()))
        else:                                   # left (or never accepted an old invite): back as a member
            row.status, row.role, row.joined_at, row.left_at = "active", "member", func.now(), None
        _say(s, group, me_.id, f"{me_.display_name} added {person.display_name}.")
        gid = str(group.id)
    directory.refresh()
    return next(g for g in list_groups(user_id) if g["id"] == gid)


def make_admin(user_id: str, group_id: str, member_id: str) -> dict:
    """The admin hands the role to another member (one admin per group)."""
    with session_scope() as s:
        me_ = _me(s, user_id)
        group, mine = _membership(s, group_id, me_.id)
        if mine.role != "admin":
            raise SocialError("forbidden", "Only the group admin can do that")
        uid = _uuid(member_id)
        other = s.get(GroupMember, (group.id, uid)) if uid and uid != me_.id else None
        if other is None or other.status != "active":
            raise SocialError("invalid", "Pick another member of the group")
        mine.role = "member"
        s.flush()                               # uq_group_members_one_admin: step down before the other steps up
        other.role = "admin"
        _say(s, group, me_.id, f"{s.get(User, uid).display_name} is now the group admin.")
        gid = str(group.id)
    directory.refresh()
    return next(g for g in list_groups(user_id) if g["id"] == gid)


def leave_group(user_id: str, group_id: str) -> dict:
    """Leave a group. The admin can't while others remain, nor the organizer of one of its open plans.
    The group's open plans you were in get "can't make it" (their organizers are told as usual)."""
    from app.db.models import Plan, PlanParticipant
    from app.persistence import rsvp as rsvp_store
    from app.persistence.plans import CURRENT, is_past

    with session_scope() as s:
        me_ = _me(s, user_id)
        group, mine = _membership(s, group_id, me_.id)
        others = s.scalar(select(func.count()).select_from(GroupMember).where(
            GroupMember.group_id == group.id, GroupMember.status == "active", GroupMember.user_id != me_.id))
        if mine.role == "admin" and others:
            raise SocialError("conflict", "You're the admin: make someone else admin before you leave")
        open_plans = [p for p in s.scalars(select(Plan).join(PlanParticipant, PlanParticipant.plan_id == Plan.id).where(
            Plan.group_id == group.id, Plan.status.in_(CURRENT), PlanParticipant.user_id == me_.id)) if not is_past(p)]
        mine_to_run = [p for p in open_plans if p.organizer_id == me_.id]
        if mine_to_run:
            raise SocialError("conflict", f'You organize "{mine_to_run[0].title or "a plan"}" in this group: hand it off or cancel it first')
        to_decline = [str(p.id) for p in open_plans]
        gid, last_one = group.id, not others
    for pid in to_decline:                      # its own transaction: drops their vote, tells the organizer
        rsvp_store.set_rsvp(pid, user_id, "declined")
    with session_scope() as s:
        group, mine = s.get(Group, gid), s.get(GroupMember, (gid, me_.id))
        mine.status, mine.left_at = "left", func.now()
        if last_one:                            # the last one out: nobody is left to run it
            group.status = "archived"
        else:
            _say(s, group, me_.id, f"{me_.display_name} left the group.")
    directory.refresh()
    return {"left": True, "group_id": str(gid), "declined_plans": to_decline}


def set_rhythm(user_id: str, group_id: str, frequency: str | None, day: str | None = None, time: str | None = None) -> dict:
    """The admin says how often the group usually meets ("weekly on Thursdays"), or clears it (frequency None).
    Saved in `groups.recurring`, which the agent already reads for "my Thursday group"; Home's "SeatAll noticed" uses it."""
    import re
    if frequency is not None and frequency not in rhythm.FREQUENCIES:
        raise SocialError("invalid", f"frequency must be one of {', '.join(rhythm.FREQUENCIES)}")
    day = (day or "").lower()[:3] or None
    if day is not None and day not in rhythm.DAYS:
        raise SocialError("invalid", "day must be mon, tue, wed, thu, fri, sat or sun")
    if time is not None and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time):
        raise SocialError("invalid", "time must be HH:MM")
    with session_scope() as s:
        me_ = _me(s, user_id)
        group, mine = _membership(s, group_id, me_.id)
        if mine.role != "admin":
            raise SocialError("forbidden", "Only the group admin can do that")
        group.recurring = {k: v for k, v in {"frequency": frequency, "day": day, "time": time}.items() if v} if frequency else None
        label = rhythm.stated_label(group.recurring)
        _say(s, group, me_.id, f"{me_.display_name} set the group's rhythm: {label}." if label
             else f"{me_.display_name} cleared the group's usual rhythm.")
        gid = str(group.id)
    directory.refresh()
    return next(g for g in list_groups(user_id) if g["id"] == gid)


def noticed(user_id: str) -> list[dict]:
    """Home's "SeatAll noticed": your groups that are past their usual rhythm with nothing planned, longest quiet first."""
    out = []
    for g in list_groups(user_id):
        r = g["rhythm"]
        if r["overdue"]:
            out.append({"group_id": g["id"], "group_name": g["name"], "conversation_id": g["conversation_id"],
                        "rhythm": r, "faces": [m["display_name"] for m in g["members"]][:4]})
    return sorted(out, key=lambda n: -(n["rhythm"]["days_since"] or 0))


def together(user_id: str, friend_id: str) -> dict:
    """You and a friend: the past outings you were both in (not declined), how many, and your rhythm together."""
    from app.db.models import Plan, PlanOption
    with session_scope() as s:
        me_ = _me(s, user_id)
        fid = _uuid(friend_id)
        if fid is None or fid not in _friend_ids(s, me_.id):
            raise SocialError("not_found", "Not one of your friends")
        rows = rhythm.past_outing_plans(s, user_ids=[me_.id, fid])
        dates = [start for _, start in rows]
        plans = list(s.scalars(select(Plan).where(Plan.id.in_([pid for pid, _ in rows]))
                               .order_by(Plan.start_at.desc()).limit(12))) if rows else []
        shared = []
        for p in plans:
            place = s.get(PlanOption, p.selected_option_id) if p.selected_option_id else s.scalar(
                select(PlanOption).where(PlanOption.plan_id == p.id).order_by(PlanOption.rank).limit(1))
            shared.append({"plan_id": str(p.id), "title": p.title or (place.name if place else "A night out"),
                           "venue": place.name if place else None, "start_at": p.start_at.isoformat()})
        r = rhythm.summarize(dates, None, has_open_plan=False)
        return {"nights_out": len(dates), "rhythm": {**r, "overdue": False}, "outings": shared}
