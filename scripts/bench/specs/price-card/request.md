Build a front-end component as a plain ES module, `src/pricecard.mjs` (no dependencies, no build step; the project's package.json already has "type": "module"). It exports `renderPriceCard({ name, price, currency = "USD", discount = 0 })` and returns an HTML string.

- The root element is `<div class="price-card">`. It contains `<h3 class="name">NAME</h3>` and a price line.
- `name` is HTML-escaped (`&`, `<`, `>`, `"`, `'`), so `<b>` appears as `&lt;b&gt;`.
- `price` is a number (>= 0) shown with exactly two decimals and the currency symbol in front: USD `$`, EUR `€`, GBP `£`; any other currency code is shown as the code and a space, e.g. `CHF 5.00`.
- With `discount` 0 the price line is `<span class="now">$100.00</span>`.
- With `discount` between 1 and 100 (a percentage) it is `<s class="old">$100.00</s> <span class="now">$80.00</span>` (the discounted price rounded to two decimals), followed by `<span class="badge">-20%</span>` inside the card.
- A `price` that is not a finite number >= 0, an empty `name`, or a `discount` outside 0 to 100 throws a `TypeError` for a bad price or name and a `RangeError` for a bad discount.

Acceptance: the exact markup above for each case.
