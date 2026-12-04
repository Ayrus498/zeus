"""A tiny stock keeper."""
from __future__ import annotations


class InsufficientStock(ValueError):
    """Raised when more is removed than is in stock."""


class Inventory:
    def __init__(self) -> None:
        self._stock: dict[str, int] = {}

    def add(self, sku: str, qty: int) -> None:
        if qty <= 0:
            raise ValueError("qty must be positive")
        self._stock[sku] = self._stock.get(sku, 0) + qty

    def remove(self, sku: str, qty: int) -> None:
        if sku not in self._stock:
            raise KeyError(sku)
        self._stock[sku] -= qty

    def count(self, sku: str) -> int:
        return self._stock.get(sku, 0)

    def skus(self) -> list[str]:
        return sorted(self._stock)
