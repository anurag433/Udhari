import { describe, it, expect, vi, afterEach } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { operation, portalBase } from "./access";
import { SignIn } from "./SignIn";
import { SecretResult } from "../Assisted";
afterEach(() => vi.unstubAllGlobals());
describe("operator access", () => {
  it("resolves only against the runtime entry", () => {
    vi.stubGlobal("location", { pathname: "/arbitrary/private/sign-in" });
    expect(portalBase()).toBe("/arbitrary/private/");
  });
  it("sends CSRF and credentials on same-origin writes", async () => {
    vi.stubGlobal("location", { pathname: "/configured/sign-in" });
    vi.stubGlobal("document", { cookie: "theme=dark; csrftoken=csrf-proof" });
    const fetch = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ next: "otp" }) });
    vi.stubGlobal("fetch", fetch);
    await operation("login", { username: "user" });
    expect(fetch).toHaveBeenCalledWith(
      "/configured/service/login",
      expect.objectContaining({
        credentials: "same-origin",
        cache: "no-store",
        headers: expect.objectContaining({ "X-CSRFToken": "csrf-proof" }),
      }),
    );
  });
  it("offers a password field and no registration control", () => {
    const html = renderToStaticMarkup(<SignIn />);
    expect(html).toContain('type="password"');
    expect(html).not.toContain("Register");
  });
  it("presents one-time credential controls", () => {
    const html = renderToStaticMarkup(
      <SecretResult value="example" close={() => {}} />,
    );
    expect(html).toContain("Copy code");
    expect(html).toContain("Done");
  });
});
