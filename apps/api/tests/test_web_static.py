"""The API serving the web app's build (production): files, deep links, and the API still winning every address it owns."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.web_static import LONG, NEVER, mount_web

HTML = {"accept": "text/html,application/xhtml+xml,*/*;q=0.8"}       # what a browser sends for a page


@pytest.fixture
def build(tmp_path, monkeypatch):
    web = tmp_path / "web"
    (web / "_expo/static/js/web").mkdir(parents=True)
    (web / "assets").mkdir()
    (web / "index.html").write_text("<html>the app</html>")
    (web / "_expo/static/js/web/app-abc123.js").write_text("console.log(1)")
    (web / "assets/logo.png").write_bytes(b"png")
    (web / "favicon.ico").write_bytes(b"ico")
    (tmp_path / "secret.txt").write_text("not for the web")
    monkeypatch.setenv("SEATALL_WEB_DIR", str(web))
    return web


@pytest.fixture
def client(build):
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/chat")
    def chat():
        return {"reply": "hi"}

    @app.get("/api/me/plans")
    def plans():
        return []

    assert mount_web(app) is True                      # after every API route, as main.py does
    return TestClient(app)


def test_the_root_and_a_deep_link_open_the_app_and_are_never_cached(client):
    for path in ("/", "/plan/123", "/chat/abc", "/group/new"):
        r = client.get(path, headers=HTML)
        assert (r.status_code, r.text, r.headers["cache-control"]) == (200, "<html>the app</html>", NEVER), path


def test_built_files_are_cached_for_a_year_and_other_files_are_not(client):
    js = client.get("/_expo/static/js/web/app-abc123.js")
    assert (js.status_code, js.text, js.headers["cache-control"]) == (200, "console.log(1)", LONG)
    assert client.get("/assets/logo.png").headers["cache-control"] == LONG
    assert client.get("/favicon.ico").headers["cache-control"] == NEVER


def test_head_is_answered_like_get(client):
    r = client.head("/plan/123", headers=HTML)
    assert (r.status_code, r.headers["cache-control"]) == (200, NEVER)


def test_the_api_keeps_its_own_addresses(client):
    assert client.get("/health", headers=HTML).json() == {"ok": True}
    assert client.post("/chat").json() == {"reply": "hi"}
    assert client.get("/api/me/plans", headers=HTML).json() == []


def test_a_wrong_api_address_or_a_missing_file_is_a_404_never_the_web_page(client):
    assert client.get("/api/nothing", headers=HTML).status_code == 404
    assert client.get("/api", headers=HTML).status_code == 404
    assert client.get("/_expo/static/js/web/gone.js", headers=HTML).status_code == 404
    assert client.get("/plan/123").status_code == 404                  # not a browser page request: a call to an address that does not exist


def test_nothing_outside_the_web_folder_is_served(client):
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/assets/../../secret.txt"):
        r = client.get(path, headers=HTML)
        assert "not for the web" not in r.text and r.status_code in (200, 404), path
        assert r.status_code == 404 or r.text == "<html>the app</html>", path


def test_with_no_build_nothing_is_added(tmp_path, monkeypatch):
    monkeypatch.setenv("SEATALL_WEB_DIR", str(tmp_path / "missing"))
    app = FastAPI()
    assert mount_web(app) is False and not app.routes[len(FastAPI().routes):]
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("SEATALL_WEB_DIR", str(tmp_path / "empty"))      # a folder without index.html is no build either
    assert mount_web(FastAPI()) is False


def test_the_real_api_has_no_web_routes_when_there_is_no_build():
    import main
    assert not [r for r in main.app.routes if getattr(r, "path", "") == "/{path:path}"]
