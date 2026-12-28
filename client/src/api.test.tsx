import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { paise, money, apiUrl } from "./api";
import { Metrics, Status, Button } from "./ui";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetModules();
});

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

describe("cross-origin API client", () => {
  it("sends credentials include and caches csrf_token when VITE_API_BASE_URL is set", async () => {
    vi.stubEnv("VITE_API_BASE_URL", "https://udhari-ceva.onrender.com/");
    vi.stubGlobal("document", { cookie: "" });
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ user: null, questions: [], csrf_token: "tok123" }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ id: "1" }),
      });
    vi.stubGlobal("fetch", fetchMock);
    const { api } = await import("./api");
    await api("session");
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "https://udhari-ceva.onrender.com/api/v1/session",
      expect.objectContaining({
        method: "GET",
        credentials: "include",
      }),
    );
    await api("auth/login", "POST", { username: "asha", password: "x" });
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "https://udhari-ceva.onrender.com/api/v1/auth/login",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        headers: expect.objectContaining({
          "Content-Type": "application/json",
          "X-CSRFToken": "tok123",
        }),
      }),
    );
  });

  it("propagates server error messages on failed registration", async () => {
    vi.stubEnv("VITE_API_BASE_URL", "https://udhari-ceva.onrender.com");
    vi.stubGlobal("document", { cookie: "" });
    const fetchMock = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 400,
      json: async () => ({
        code: "invalid",
        message: "That username is already in use.",
        field_errors: {},
      }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const { api } = await import("./api");
    await expect(
      api("auth/register", "POST", { username: "asha" }),
    ).rejects.toThrow("That username is already in use.");
  });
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
