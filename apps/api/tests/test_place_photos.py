"""Venue photos (UX refresh B3): a place's first photo found by its place id; Google is faked, nothing is billed."""

import requests

from app.services import place_photos

PID = "ChIJN1t_tDeuEmsRUsoyG83frY4"


class Fake:
    def __init__(self, status=200, body=None, exc=None):
        self.status_code, self.body, self.exc = status, body or {}, exc

    def json(self):
        return self.body


def fake_get(monkeypatch, details, media=None):
    calls = []

    def get(url, **kw):
        calls.append((url, kw))
        resp = details if url.endswith(PID) else media
        if resp.exc:
            raise resp.exc
        return resp
    monkeypatch.setattr(place_photos.requests, "get", get)
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "test-key")
    return calls


def test_the_first_photo_at_the_asked_width(monkeypatch):
    calls = fake_get(monkeypatch, Fake(body={"photos": [{"name": f"places/{PID}/photos/A1"}, {"name": "x"}]}),
                     Fake(body={"photoUri": "https://lh3.googleusercontent.com/a1"}))
    assert place_photos.photo_url(PID, 400) == "https://lh3.googleusercontent.com/a1"
    assert calls[0][1]["headers"]["X-Goog-FieldMask"] == "photos"           # only the photos field is asked for
    assert calls[1][0].endswith(f"places/{PID}/photos/A1/media")
    assert calls[1][1]["params"] == {"maxWidthPx": 400, "skipHttpRedirect": "true"}


def test_the_width_is_kept_within_limits(monkeypatch):
    calls = fake_get(monkeypatch, Fake(body={"photos": [{"name": "p"}]}), Fake(body={"photoUri": "u"}))
    place_photos.photo_url(PID, 99999)
    place_photos.photo_url(PID, 1)
    assert [c[1]["params"]["maxWidthPx"] for c in calls if "params" in c[1]] == [1600, 100]


def test_no_photo_no_key_or_not_a_place_id_gives_none_without_asking_google(monkeypatch):
    calls = fake_get(monkeypatch, Fake(body={}))
    assert place_photos.photo_url(PID) is None                              # the place has no photos
    assert place_photos.photo_url("hub-a") is None                          # demo places, not Google ids
    assert place_photos.photo_url("pl-rsvp-demo") is None
    assert place_photos.photo_url("../../v1/other?x=1") is None             # never forwarded to Google
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY")
    assert place_photos.photo_url(PID) is None
    assert len(calls) == 1


def test_a_google_error_or_timeout_gives_none(monkeypatch):
    fake_get(monkeypatch, Fake(status=403))
    assert place_photos.photo_url(PID) is None
    fake_get(monkeypatch, Fake(exc=requests.Timeout()))
    assert place_photos.photo_url(PID) is None
    fake_get(monkeypatch, Fake(body={"photos": [{"name": "p"}]}), Fake(status=400))
    assert place_photos.photo_url(PID) is None
