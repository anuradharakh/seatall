import json

import trigger


def test_cli_pairs_an_unconnected_user_and_prints_events(monkeypatch, capsys, settings, store):
    monkeypatch.setattr(trigger, "get_settings", lambda: settings)
    monkeypatch.setattr(trigger, "get_store", lambda: store)

    assert trigger.main(["user_004"]) == 0

    output = capsys.readouterr()
    result = json.loads(output.out)
    assert result["user_id"] == "user_004"
    assert result["muse_agent_id"] == "muse-user_004"
    assert result["event_count"] > 0
    assert "Paired user_004" in output.err
    assert [entry["type"] for entry in store.audit_log(user_id="user_004")] == [
        "pact.connect",
        "a2a.social_events",
    ]
