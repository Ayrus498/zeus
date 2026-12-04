import pytest

from intervals import contains, gaps, merge, total_length


def test_merge_overlap_and_touch():
    assert merge([(6, 8), (1, 3), (2, 4)]) == [(1, 4), (6, 8)]


def test_merge_adjacent_integers_join():
    assert merge([(1, 3), (4, 6)]) == [(1, 6)]
    assert merge([(1, 3), (5, 6)]) == [(1, 3), (5, 6)]


def test_merge_sorted_and_input_untouched():
    data = [(10, 12), (1, 2), (3, 4)]
    assert merge(data) == [(1, 4), (10, 12)]
    assert data == [(10, 12), (1, 2), (3, 4)]


def test_merge_nested_and_empty():
    assert merge([(1, 10), (2, 3)]) == [(1, 10)]
    assert merge([]) == []


def test_total_length():
    assert total_length([(1, 3)]) == 3
    assert total_length([(1, 3), (2, 5), (10, 10)]) == 6
    assert total_length([]) == 0


def test_gaps():
    assert gaps([(2, 3), (6, 7)], 0, 9) == [(0, 1), (4, 5), (8, 9)]
    assert gaps([(0, 9)], 0, 9) == []
    assert gaps([], 1, 4) == [(1, 4)]


def test_contains():
    assert contains([(1, 3), (7, 9)], 3) and contains([(1, 3), (7, 9)], 7)
    assert not contains([(1, 3), (7, 9)], 5)


def test_errors():
    with pytest.raises(ValueError):
        merge([(3, 1)])
    with pytest.raises(ValueError):
        total_length([(2, 1)])
    with pytest.raises(ValueError):
        gaps([], 5, 1)
