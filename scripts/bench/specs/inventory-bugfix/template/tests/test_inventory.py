import pytest

from inventory import Inventory, InsufficientStock


def test_add_and_count():
    inv = Inventory()
    inv.add("a", 3)
    assert inv.count("a") == 3


def test_remove_more_than_in_stock_raises_and_keeps_stock():
    inv = Inventory()
    inv.add("a", 2)
    with pytest.raises(InsufficientStock):
        inv.remove("a", 5)
    assert inv.count("a") == 2
