import pytest

from inventory import InsufficientStock, Inventory


def test_remove_too_many_raises_and_keeps_stock():
    inv = Inventory()
    inv.add("a", 2)
    with pytest.raises(InsufficientStock):
        inv.remove("a", 3)
    assert inv.count("a") == 2


def test_remove_exact_stock_unlists_the_sku():
    inv = Inventory()
    inv.add("a", 2)
    inv.remove("a", 2)
    assert inv.count("a") == 0 and inv.skus() == []


def test_remove_some():
    inv = Inventory()
    inv.add("a", 5)
    inv.remove("a", 2)
    assert inv.count("a") == 3 and inv.skus() == ["a"]


def test_unknown_sku():
    with pytest.raises(KeyError):
        Inventory().remove("zzz", 1)


def test_add_accumulates_and_validates():
    inv = Inventory()
    inv.add("a", 1)
    inv.add("a", 2)
    assert inv.count("a") == 3
    with pytest.raises(ValueError):
        inv.add("a", 0)


def test_skus_sorted():
    inv = Inventory()
    for s in ("b", "c", "a"):
        inv.add(s, 1)
    assert inv.skus() == ["a", "b", "c"]


def test_insufficient_stock_is_a_value_error():
    assert issubclass(InsufficientStock, ValueError)


def test_negative_or_zero_remove_is_rejected():
    inv = Inventory()
    inv.add("a", 2)
    with pytest.raises(ValueError):
        inv.remove("a", 0)
    assert inv.count("a") == 2
