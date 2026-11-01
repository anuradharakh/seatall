from src import reference


def test_eval_reference_is_the_40_eval_venues_with_unique_ids():
    ids = reference.eval_reference_place_ids()
    assert len(ids) == 40 and len(set(ids)) == 40
