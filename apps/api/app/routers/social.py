"""Friends, groups and the current user. `user_id` is a query parameter until login (S12)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.social import service
from app.social.service import SocialError
from app.security.current_user import CurrentUser, OwnAccount

router = APIRouter(prefix="/api", tags=["social"])
_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422, "conflict": 409}


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except SocialError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


class MeChange(BaseModel):
    full_name: str | None = None
    handle: str | None = None          # with or without "@"
    phone: str | None = None           # the booking phone; "" removes it


class NewFriend(BaseModel):
    handle: str | None = None
    friend_id: str | None = None


class MarkRead(BaseModel):
    ids: list[str] | None = None        # none = everything


class PrefsChange(BaseModel):
    changes: dict = {}                  # field -> your whole answer ([] = none)
    declined: list[str] = []            # fields you'd rather not say
    source: str = "profile"             # profile | onboarding


class NewMood(BaseModel):
    title: str
    pictures: list[str]                 # keys of the app's built-in pictures
    vibes: list[str] = []
    context: str | None = None


class NewGroup(BaseModel):
    name: str
    member_ids: list[str]


@router.get("/me")
def get_me(user_id: CurrentUser):
    return _call(service.me, user_id)


@router.put("/me")
def put_me(body: MeChange, user_id: CurrentUser):
    """Change your own full name, @username and/or booking phone (UX v2 / B-V1)."""
    return _call(service.update_me, user_id, body.full_name, body.handle, body.phone)


@router.get("/users/search")
def search_users(q: str, user_id: CurrentUser):
    return {"users": _call(service.search_users, user_id, q)}


@router.get("/me/friends")
def get_friends(user_id: CurrentUser):
    return {"friends": _call(service.list_friends, user_id)}


@router.post("/me/friends")
def post_friend(body: NewFriend, user_id: CurrentUser):
    return _call(service.add_friend, user_id, body.handle, body.friend_id)


@router.get("/me/plans")
def get_my_plans(user_id: CurrentUser, past: bool = False, all: bool = False):
    """The home screen's plans (booked or still being planned, not yet over; plans nobody is moving left out);
    `past=true`: the Plans tab's Past chip; `all=true`: every current plan, for the Plans tab (each says if it's `stale`)."""
    from app.persistence.plans import my_plans
    return {"plans": my_plans(user_id, limit=20 if past else 200 if all else 5, past=past, with_stale=all or past)}


@router.get("/me/notifications")
def get_notifications(user_id: CurrentUser, limit: int = 30):
    """The bell: this person's alerts, newest first, and how many are unread."""
    from app.persistence import notifications
    return notifications.list_for(user_id, min(max(limit, 1), 100))


@router.post("/me/notifications/read")
def read_notifications(body: MarkRead, user_id: CurrentUser):
    """Mark some (or all) of this person's alerts as read."""
    from app.persistence import notifications
    return {"unread": notifications.mark_read(user_id, body.ids)}


@router.get("/me/conversations")
def get_my_conversations(user_id: CurrentUser):
    """The Messages hub: group chats, shared plan chats and past 1:1 SeatAll chats, newest first (read-only)."""
    from app.chat import hub
    try:
        return {"conversations": hub.my_conversations(user_id)}
    except hub.HubError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.get("/me/private-chats/{plan_id}")
def get_private_chat(plan_id: str, user_id: CurrentUser):
    """One past 1:1 chat with SeatAll and the chat id to continue it with (read-only; only its owner gets it)."""
    from app.chat import hub
    try:
        return hub.private_chat(user_id, plan_id)
    except hub.HubError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.get("/me/groups")
def get_groups(user_id: CurrentUser):
    return {"groups": _call(service.list_groups, user_id)}


@router.post("/groups")
def post_group(body: NewGroup, user_id: CurrentUser):
    return _call(service.create_group, user_id, body.name, body.member_ids)


class MemberIn(BaseModel):
    user_id: str


class RhythmIn(BaseModel):
    frequency: str | None = None        # weekly | biweekly | monthly; null clears it
    day: str | None = None              # mon … sun
    time: str | None = None             # HH:MM


@router.put("/groups/{group_id}/rhythm")
def put_rhythm(group_id: str, body: RhythmIn, user_id: CurrentUser):
    """The admin sets (or clears) how often the group usually meets (readiness plan C7)."""
    return _call(service.set_rhythm, user_id, group_id, body.frequency, body.day, body.time)


@router.get("/me/noticed")
def get_noticed(user_id: CurrentUser):
    """Home's "SeatAll noticed": groups past their usual rhythm with nothing planned."""
    return {"noticed": _call(service.noticed, user_id)}


@router.get("/me/curated")
def get_curated(user_id: CurrentUser, first: str | None = None):
    """Home's curated events (C6): the best events of the next two weeks for each of your groups (or just you);
    `first`: the "SeatAll noticed" group, put first so Home's one card shows its events."""
    from app.services import curated
    _call(service.me, user_id)                       # a real user, or the usual 404
    return curated.for_me(user_id, first=first)


@router.get("/me/friends/{friend_id}/together")
def get_together(friend_id: str, user_id: CurrentUser):
    """You and a friend: nights out together, your rhythm, the recent ones (a friend's profile, C11)."""
    return _call(service.together, user_id, friend_id)


@router.post("/groups/{group_id}/members")
def post_member(group_id: str, body: MemberIn, user_id: CurrentUser):
    """Any member adds one of their friends (UX v2 / B-V6)."""
    return _call(service.add_member, user_id, group_id, body.user_id)


@router.post("/groups/{group_id}/admin")
def post_admin(group_id: str, body: MemberIn, user_id: CurrentUser):
    """The admin hands the role to another member."""
    return _call(service.make_admin, user_id, group_id, body.user_id)


@router.post("/groups/{group_id}/leave")
def post_leave(group_id: str, user_id: CurrentUser):
    return _call(service.leave_group, user_id, group_id)


@router.get("/me/preferences")
def get_my_preferences(user_id: CurrentUser):
    """Your own preferences, each with its state: answered, unanswered or declined (UX refresh B4)."""
    from app.memory import profile_prefs
    try:
        return profile_prefs.read(user_id)
    except profile_prefs.ProfileError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.put("/me/preferences")
def put_my_preferences(body: PrefsChange, user_id: CurrentUser):
    """Edit your own preferences from the Profile or onboarding: each given field is replaced; all or nothing."""
    from app.memory import profile_prefs
    try:
        return profile_prefs.write(user_id, body.changes, body.declined, body.source)
    except profile_prefs.ProfileError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


def _moods(fn, *args):
    from app.memory import moods
    try:
        return fn(*args)
    except moods.MoodError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


@router.get("/me/moods")
def get_my_moods(user_id: CurrentUser):
    """Your saved mood boards, newest first (only yours; UX refresh B5)."""
    from app.memory import moods
    return {"moods": _moods(moods.list_mine, user_id)}


@router.post("/me/moods")
def post_mood(body: NewMood, user_id: CurrentUser):
    from app.memory import moods
    return _moods(moods.create, user_id, body.title, body.pictures, body.vibes, body.context)


@router.put("/me/moods/{mood_id}")
def put_mood(mood_id: str, body: NewMood, user_id: CurrentUser):
    """Rename a mood or change its pictures (only yours)."""
    from app.memory import moods
    return _moods(moods.update, user_id, mood_id, body.title, body.pictures, body.vibes, body.context)


@router.delete("/me/moods/{mood_id}")
def delete_mood(mood_id: str, user_id: CurrentUser):
    from app.memory import moods
    _moods(moods.delete, user_id, mood_id)
    return {"deleted": True}
