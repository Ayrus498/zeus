import test from "node:test";
import assert from "node:assert/strict";
import { renderPriceCard } from "../src/pricecard.mjs";

test("plain price", () => {
  const h = renderPriceCard({ name: "Mug", price: 100 });
  assert.match(h, /^<div class="price-card">/);
  assert.match(h, /<h3 class="name">Mug<\/h3>/);
  assert.match(h, /<span class="now">\$100\.00<\/span>/);
  assert.doesNotMatch(h, /badge|class="old"/);
});

test("discount", () => {
  const h = renderPriceCard({ name: "Mug", price: 100, discount: 20 });
  assert.match(h, /<s class="old">\$100\.00<\/s> <span class="now">\$80\.00<\/span>/);
  assert.match(h, /<span class="badge">-20%<\/span>/);
});

test("rounding", () => {
  assert.match(renderPriceCard({ name: "x", price: 9.99, discount: 33 }), /<span class="now">\$6\.69<\/span>/);
});

test("currencies", () => {
  assert.match(renderPriceCard({ name: "x", price: 5, currency: "EUR" }), /€5\.00/);
  assert.match(renderPriceCard({ name: "x", price: 5, currency: "GBP" }), /£5\.00/);
  assert.match(renderPriceCard({ name: "x", price: 5, currency: "CHF" }), /CHF 5\.00/);
});

test("escaping", () => {
  const h = renderPriceCard({ name: `<b>"A" & 'B'</b>`, price: 1 });
  assert.match(h, /&lt;b&gt;&quot;A&quot; &amp; &#39;B&#39;&lt;\/b&gt;/);
  assert.doesNotMatch(h, /<b>/);
});

test("bad price or name", () => {
  assert.throws(() => renderPriceCard({ name: "x", price: -1 }), TypeError);
  assert.throws(() => renderPriceCard({ name: "x", price: NaN }), TypeError);
  assert.throws(() => renderPriceCard({ name: "x", price: "5" }), TypeError);
  assert.throws(() => renderPriceCard({ name: "", price: 5 }), TypeError);
});

test("bad discount", () => {
  assert.throws(() => renderPriceCard({ name: "x", price: 5, discount: 101 }), RangeError);
  assert.throws(() => renderPriceCard({ name: "x", price: 5, discount: -1 }), RangeError);
});
