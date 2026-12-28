export const portalBase = () => location.pathname.replace(/sign-in$/, "");
export async function operation<T>(
  path: string,
  body?: Record<string, unknown>,
): Promise<T> {
  const csrf =
    document.cookie
      .split("; ")
      .find((v) => v.startsWith("csrftoken="))
      ?.slice(10) || "";
  const response = await fetch(portalBase() + "service/" + path, {
    method: body ? "POST" : "GET",
    credentials: "same-origin",
    cache: "no-store",
    headers: { "X-CSRFToken": csrf, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 404 && !location.pathname.endsWith("/sign-in"))
      location.replace(portalBase() + "sign-in");
    throw new Error(
      result?.message ||
        "Access expired or the request could not be completed.",
    );
  }
  if (!location.pathname.endsWith("/sign-in"))
    window.dispatchEvent(new Event("operator-active"));
  return result;
}
export const moment = (s: string | null) =>
  s
    ? new Date(s).toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "Never";
