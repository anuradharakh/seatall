import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.store import JsonStore, get_store
from main import app


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(store_path=tmp_path / "store.json")


@pytest.fixture
def store(settings) -> JsonStore:
    return JsonStore(settings.store_path, settings.internal_users)


@pytest.fixture
def client(settings, store):
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    yield TestClient(app)
    app.dependency_overrides.clear()
