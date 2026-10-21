import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.extraction.heuristic import HeuristicEventExtractor
from app.inbox import build_runtime, get_runtime
from main import app


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(store_path=tmp_path / "store.json", keys_dir=tmp_path / "keys")


@pytest.fixture
def runtime(settings):
    return build_runtime(settings, extractor=HeuristicEventExtractor(settings.timezone))


@pytest.fixture
def client(runtime):
    app.dependency_overrides[get_runtime] = lambda: runtime
    yield TestClient(app)
    app.dependency_overrides.clear()
