import numpy as np
import pytest

from eval.compare import ndcg, pair_winner, precision_at_k, ranks, spearman


def test_ranks_average_ties():
    assert list(ranks([10, 20, 20, 30])) == [1, 2.5, 2.5, 4]


def test_spearman_perfect_and_reversed():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1)


def test_spearman_constant_is_nan():
    assert np.isnan(spearman([1, 1, 1], [1, 2, 3]))


def test_precision_at_k():
    truth = [5, 4, 3, 2, 1, 0]
    assert precision_at_k(truth, truth, k=3) == 1
    assert precision_at_k(truth, truth[::-1], k=3) == 0


def test_ndcg_perfect_is_one_and_worse_is_lower():
    truth = [5, 4, 3, 2, 1]
    assert ndcg(truth, truth) == pytest.approx(1)
    assert ndcg(truth, truth[::-1]) < 1


def test_pair_winner_majority_and_abstention():
    assert pair_winner(["a", "a", "b"]) == "a"
    assert pair_winner(["a", "both", "b"]) is None
    assert pair_winner(["a", "both", "a"]) == "a"
    assert pair_winner([]) is None
