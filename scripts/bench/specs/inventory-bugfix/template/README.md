# Inventory

`Inventory.remove(sku, qty)` takes `qty` items out of stock. It must raise `InsufficientStock` when fewer than `qty` are in stock (and leave the stock unchanged), and `KeyError` for an unknown sku. A sku whose stock reaches 0 is no longer listed by `skus()`.
 `remove` with a quantity that is not positive raises `ValueError`.
