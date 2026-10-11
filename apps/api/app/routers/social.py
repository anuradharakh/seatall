"""Friends, groups and the current user. `user_id` is a query parameter until login (S12)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.social import service
from app.social.service import SocialError

router = APIRouter(prefix="/api", tags=["social"])
_STATUS = {"not_found": 404, "forbidden": 403, "invalid": 422}


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except SocialError as exc:
        raise HTTPException(status_code=_STATUS[exc.kind], detail=exc.message)


class NewFriend(BaseModel):
    handle: str | None = None
    friend_id: str | None = None


class NewGroup(BaseModel):
    name: str
    member_ids: list[str]


@router.get("/me")
def get_me(user_id: str):
    return _call(service.me, user_id)


@router.get("/users/search")
def search_users(q: str, user_id: str):
    return {"users": _call(service.search_users, user_id, q)}


@router.get("/me/friends")
def get_friends(user_id: str):
    return {"friends": _call(service.list_friends, user_id)}


@router.post("/me/friends")
def post_friend(body: NewFriend, user_id: str):
    return _call(service.add_friend, user_id, body.handle, body.friend_id)


@router.get("/me/plans")
def get_my_plans(user_id: str):
    """The home screen's plans: the ones this person is in that are booked or still being planned."""
    from app.persistence.plans import my_plans
    return {"plans": my_plans(user_id)}


@router.get("/me/groups")
def get_groups(user_id: str):
    return {"groups": _call(service.list_groups, user_id)}


@router.post("/groups")
def post_group(body: NewGroup, user_id: str):
    return _call(service.create_group, user_id, body.name, body.member_ids)
