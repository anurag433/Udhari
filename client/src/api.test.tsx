import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { paise, money, apiUrl } from "./api";
import { Metrics, Status, Button } from "./ui";
describe("currency entry", () => {
  it.each([
    ["0.01", 1],
    ["100.10", 10010],
    ["123456.78", 12345678],
    ["1.234", 0],
    ["1e2", 0],
    ["-3", 0],
  ])("%s → %i", (value, amount) => expect(paise(String(value))).toBe(amount));
  it("formats fractional INR", () => expect(money(10001)).toContain("100.01"));
  it("builds same-origin API URLs by default", () =>
    expect(apiUrl("session")).toBe("/api/v1/session"));
});
describe("ledger components", () => {
  it("retains distinct gross and net values", () => {
    const html = renderToStaticMarkup(
      <Metrics incoming={50000} outgoing={30000} />,
    );
    for (const s of [
      "You are owed",
      "You owe",
      "Net balance",
      "₹500",
      "₹300",
      "₹200",
    ])
      expect(html).toContain(s);
  });
  it("renders explicit status text", () =>
    expect(renderToStaticMarkup(<Status value="partial" />)).toContain(
      "partial</span>",
    ));
  it("defaults to a non-submitting button", () =>
    expect(renderToStaticMarkup(<Button>Review</Button>)).toContain(
      'type="button"',
    ));
});
