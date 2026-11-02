import numpy as np
import pytest

from src import scoring


def unit(*xs):
    return scoring.l2_normalize(np.array(xs, dtype=np.float32))


def anchors():
    # two toy dimensions in a 3-d space: "warm" points along x, "bright" along y
    return {"decor": {
        "warm": {"positive": [unit(1, 0, 0)], "negative": [unit(-1, 0, 0)]},
        "bright": {"positive": [unit(0, 1, 0)], "negative": [unit(0, -1, 0)]},
    }}


def test_mean_embedding_is_unit_length_and_between_inputs():
    m = scoring.mean_embedding([unit(1, 0, 0), unit(0, 1, 0)])
    assert np.linalg.norm(m) == pytest.approx(1.0)
    assert m[0] == pytest.approx(m[1]) and m[2] == 0


def test_dimension_score_high_when_closer_to_positive():
    a = anchors()["decor"]["warm"]
    assert scoring.score_dimension(unit(1, 0, 0), a) > 0.9
    assert scoring.score_dimension(unit(-1, 0, 0), a) < 0.1
    assert scoring.score_dimension(unit(0, 0, 1), a) == pytest.approx(0.5)


def test_vibe_profile_order_matches_dimension_keys():
    a = anchors()
    p = scoring.vibe_profile(unit(1, 0.1, 0), a)
    assert scoring.dimension_keys(a) == [("decor", "warm"), ("decor", "bright")]
    assert p[0] > p[1]


def test_profile_match_prefers_same_shape_and_ignores_level():
    board = np.array([0.9, 0.2, 0.6, 0.1])
    same_shape_lower = board - 0.3
    opposite = 1 - board
    assert scoring.profile_match(board, same_shape_lower) == pytest.approx(1.0)
    assert scoring.profile_match(board, opposite) == pytest.approx(-1.0)
    assert scoring.profile_match(board, np.ones(4) * 0.5) == 0.0   # flat profile: no signal


def test_board_profile_blends_image_and_text():
    a = anchors()
    img = [unit(1, 0, 0)]
    txt = unit(0, 1, 0)
    p = scoring.board_profile(img, txt, a, image_weight=0.6, text_weight=0.4)
    expected = 0.6 * scoring.vibe_profile(img[0], a) + 0.4 * scoring.vibe_profile(txt, a)
    assert p == pytest.approx(expected)


def test_board_embedding_is_unit_length():
    e = scoring.board_embedding([unit(1, 0, 0), unit(0, 1, 0)], unit(0, 0, 1))
    assert np.linalg.norm(e) == pytest.approx(1.0)


def test_reference_vector_is_mean_of_unit_vectors():
    r = scoring.reference_vector([unit(1, 0, 0), unit(0, 1, 0)])
    assert r == pytest.approx([0.5, 0.5, 0.0])


def test_centered_cosine_removes_the_shared_component():
    # every venue shares a big z component; the board and venue A differ from it along x
    ref = np.array([0.0, 0.0, 1.0])
    board, a, b = unit(1, 0, 3), unit(1, 0, 3), unit(0, 1, 3)
    assert scoring.cosine(board, b) > 0.8                       # raw cosines crowd together
    assert scoring.centered_cosine(board, a, ref) == pytest.approx(1.0)
    assert scoring.centered_cosine(board, b, ref) < 0.3         # but centered, B is clearly worse


def test_board_embedding_without_text_is_the_images_alone():
    imgs = [unit(1, 0, 0), unit(0, 1, 0)]
    alone = scoring.board_embedding(imgs)
    assert alone == pytest.approx(scoring.mean_embedding(imgs))
    blended = scoring.board_embedding(imgs, unit(0, 0, 1))
    assert blended[2] > 0 and alone[2] == 0
