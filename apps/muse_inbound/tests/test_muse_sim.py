import json

import pytest

import muse_sim


@pytest.fixture
def sim(monkeypatch, settings, client):
    # `client` installs the runtime override on the app that muse_sim sends to.
    monkeypatch.setattr(muse_sim, "load_settings", lambda: settings)


def test_sim_sends_messy_message_in_process(sim, capsys, runtime):
    assert muse_sim.main(["user_002", "--message", "messy"]) == 0
    reply = json.loads(capsys.readouterr().out)
    assert "Saved 4 events to Beste's SeatAll inbox" in reply["message"]["parts"][0]["text"]
    assert len(runtime.store.events_for("user_002")) == 4


@pytest.mark.parametrize("tamper", muse_sim.TAMPERS)
def test_sim_tampered_requests_are_rejected(sim, capsys, runtime, tamper):
    assert muse_sim.main(["user_001", "--tamper", tamper]) == 1
    assert "error" in json.loads(capsys.readouterr().out)
    assert runtime.store.events_for("user_001") == []
