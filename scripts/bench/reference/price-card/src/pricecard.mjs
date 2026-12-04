const E = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"};
const SYM = { USD: "$", EUR: "€", GBP: "£" };
export function renderPriceCard({ name, price, currency = "USD", discount = 0 }) {
  if (typeof name !== "string" || !name) throw new TypeError("name");
  if (typeof price !== "number" || !Number.isFinite(price) || price < 0) throw new TypeError("price");
  if (typeof discount !== "number" || discount < 0 || discount > 100) throw new RangeError("discount");
  const sym = SYM[currency] ?? currency + " ";
  const money = (v) => sym + v.toFixed(2);
  const safe = name.replace(/[&<>"']/g, (c) => E[c]);
  const line = discount ? `<s class="old">${money(price)}</s> <span class="now">${money(Math.round(price * (100 - discount)) / 100)}</span>` : `<span class="now">${money(price)}</span>`;
  return `<div class="price-card"><h3 class="name">${safe}</h3>${line}${discount ? `<span class="badge">-${discount}%</span>` : ""}</div>`;
}
