"""The API refuses to start in production with a missing setting or a development switch on, and says which."""

import pytest
from fastapi.testclient import TestClient

from app.startup_checks import MUST_NOT_BE_ON, REQUIRED, check_prod_settings, prod_problems

GOOD = {"SEATALL_ENV": "prod", **{name: "x" for name in REQUIRED}}


def test_outside_production_nothing_is_checked():
    assert prod_problems({}) == [] and prod_problems({"SEATALL_ENV": "local", "SEATALL_DEMO_TOOLS": "true"}) == []


def test_a_complete_production_setup_passes():
    assert prod_problems(GOOD) == [] and prod_problems({**GOOD, "SEATALL_ENV": "production"}) == []
    check_prod_settings(GOOD)


@pytest.mark.parametrize("name", list(REQUIRED))
def test_each_missing_setting_is_named(name):
    env = {k: v for k, v in GOOD.items() if k != name}
    assert [p.split(" ")[0] for p in prod_problems(env)] == [name]
    assert prod_problems({**GOOD, name: ""}) != []                       # empty counts as missing


@pytest.mark.parametrize("name", list(MUST_NOT_BE_ON))
@pytest.mark.parametrize("value", ["true", "True", "1", "yes"])
def test_a_development_switch_that_is_on_stops_the_start(name, value):
    assert [p.split(" ")[0] for p in prod_problems({**GOOD, name: value})] == [name]
    assert prod_problems({**GOOD, name: "false"}) == []


def test_every_problem_is_listed_at_once_and_no_value_is_printed():
    secret = "super-secret-value"
    with pytest.raises(RuntimeError) as err:
        check_prod_settings({"SEATALL_ENV": "prod", "SEATALL_DEMO_TOOLS": "true", "BOOKING_PROVIDER_KEY": secret})
    text = str(err.value)
    assert all(name in text for name in ["EVENTS_READER_DATABASE_URL", "SEATALL_OAUTH_STATE_SECRET", "SEATALL_KMS_KEY", "SEATALL_DEMO_TOOLS"])
    assert secret not in text


def test_the_real_app_will_not_start_in_production_without_them(monkeypatch):
    import main
    monkeypatch.setenv("SEATALL_ENV", "prod")
    for name in REQUIRED:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="Refusing to start in production"):
        with TestClient(main.app):
            pass
