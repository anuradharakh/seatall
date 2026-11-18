"""Home's events matched by each interest (events_search._by_interest, outing_vectors): no database, no Vertex."""

from app.services import events_search as es


def _rows(*vectors):
    return [{"id": f"e{i}", "embedding": "[" + ",".join(str(x) for x in v) + "]", "similarity": 0.5} for i, v in enumerate(vectors)]


TABLE = {"concert_festival": [1.0, 0.0, 0.0], "meetup_community_event": [0.0, 1.0, 0.0], "museum_gallery_exhibit": [0.0, 0.0, 1.0]}


def test_an_event_counts_as_close_as_its_best_matching_interest():
    rows = _rows([0.9, 0.1, 0.0], [0.1, 0.0, 0.9])
    es._by_interest(rows, TABLE, ["concert_festival", "museum_gallery_exhibit"])
    assert abs(rows[0]["similarity"] - 0.9) < 1e-9 and abs(rows[1]["similarity"] - 0.9) < 1e-9


def test_an_event_nearest_an_outing_nobody_picked_is_pushed_down():
    rows = _rows([0.9, 0.1, 0.0], [0.6, 0.8, 0.0], [0.0, 0.0, 1.0])    # a concert, a meetup that mentions music, a museum
    es._by_interest(rows, TABLE, ["concert_festival"])
    assert abs(rows[1]["similarity"] - (0.6 - es.UNPICKED_PENALTY)) < 1e-9
    assert rows[0]["similarity"] == 0.9
    es._by_interest(rows, TABLE, ["concert_festival", "meetup_community_event"])
    assert rows[1]["similarity"] == 0.8                                  # picked by someone: no push-down


def test_an_event_with_no_embedding_has_no_similarity():
    rows = [{"id": "x", "embedding": None, "similarity": 0.5}]
    es._by_interest(rows, TABLE, ["concert_festival"])
    assert rows[0]["similarity"] is None


def test_outing_vectors_are_kept_only_when_every_outing_has_one(monkeypatch):
    monkeypatch.setattr(es, "_OUTING_VECTORS", {})
    assert es.outing_vectors(embed=lambda name: None if name.startswith("K") else [1.0]) is None
    table = es.outing_vectors(embed=lambda name: [1.0])
    assert table and all(v == [1.0] for v in table.values())
    assert es._OUTING_VECTORS == {}                                      # a given embed (tests, the eval) is not kept
