"""Google place photos with a faked Places API (no network, no key spent)."""

import pytest
import requests

from app.services import place_photos as pp


class Reply:
    def __init__(self, body=None, content=b"", ctype="image/jpeg", error=None):
        self._body, self.content, self.headers, self._error = body, content, {"content-type": ctype}, error

    def raise_for_status(self):
        if self._error:
            raise self._error

    def json(self):
        return self._body


@pytest.fixture(autouse=True)
def key_and_clean_cache(monkeypatch):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "test-key")
    pp._refs.clear(), pp._images.clear()
    yield
    pp._refs.clear(), pp._images.clear()


def test_refs_are_capped_validated_and_cached(monkeypatch):
    photos = [{"name": f"places/ChIJabc/photos/ref{i}", "authorAttributions": [{"displayName": f"P{i}"}]} for i in range(6)]
    photos.insert(0, {"name": "../../etc/passwd"})                        # a bad name is dropped
    calls = []
    monkeypatch.setattr(pp.requests, "get", lambda *a, **k: calls.append(1) or Reply({"photos": photos}))
    refs = pp.photo_refs("ChIJabc")
    assert [r["credit"] for r in refs] == ["P0", "P1", "P2", "P3"]
    pp.photo_refs("ChIJabc")
    assert len(calls) == 1


def test_no_key_bad_id_or_failure_gives_nothing(monkeypatch):
    monkeypatch.setattr(pp.requests, "get", lambda *a, **k: pytest.fail("must not call"))
    assert pp.photo_refs(None) == [] and pp.photo_refs("../x") == []
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY")
    assert pp.photo_refs("ChIJabc") == [] and pp.photo_bytes("places/a/photos/b") is None

    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "k")
    def boom(*a, **k):
        raise requests.Timeout("slow")
    monkeypatch.setattr(pp.requests, "get", boom)
    assert pp.photo_refs("ChIJabc") == [] and pp.photo_bytes("places/a/photos/b") is None


def test_bytes_only_for_photo_names_and_images(monkeypatch):
    monkeypatch.setattr(pp.requests, "get", lambda *a, **k: Reply(content=b"\xff\xd8jpeg"))
    assert pp.photo_bytes("places/a/photos/b") == b"\xff\xd8jpeg"
    assert pp.photo_bytes("https://evil.example.com/x") is None and pp.photo_bytes("places/a/../b") is None
    pp._images.clear()
    monkeypatch.setattr(pp.requests, "get", lambda *a, **k: Reply(content=b"<html>", ctype="text/html"))
    assert pp.photo_bytes("places/a/photos/b") is None
