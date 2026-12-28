import { QueryClient, useQuery, useMutation } from "@tanstack/react-query";
export const cache = new QueryClient({
  defaultOptions: {
    queries: { retry: false, staleTime: 10000, refetchOnWindowFocus: true },
    mutations: { retry: false },
  },
});
export type User = { id: string; username: string; full_name: string };
export type Group = {
  id: string;
  name: string;
  description: string;
  member_id: string;
  role: string;
  invite_code: string;
  member_count: number;
  created_at: string;
  joined_at: string;
  incoming: number;
  outgoing: number;
};
export type Member = {
  id: string;
  name: string;
  username: string;
  role: string;
  joined_at: string;
};
export type Payment = {
  id: string;
  share_id: string;
  member_id: string;
  name: string;
  status: string;
  paid_date: string;
  note: string;
  reason: string;
  amount_paise: number;
};
export type Share = {
  id: string;
  member_id: string;
  name: string;
  remaining: number;
  amount_paise: number;
  input: number;
  status: string;
};
export type Expense = {
  id: string;
  title: string;
  group_id: string;
  description: string;
  payer: string;
  payer_membership_id: string;
  creator: string;
  category: string;
  split_method: string;
  expense_date: string;
  status: string;
  amount_paise: number;
  version: number;
  shares: Share[];
  repayments: Payment[];
};
export type Event = {
  deleted?: boolean;
  id: string;
  expense_id: string;
  group_id: string;
  group?: string;
  date: string;
  type: string;
  title: string;
  category: string;
  payer: string;
  amount_paise: number;
  status: string;
};
export type Dashboard = {
  groups: Group[];
  incoming: number;
  outgoing: number;
  net: number;
  activity: Event[];
  pending: Event[];
};
export type Balances = {
  count: number;
  original: Expense[];
  simplified: { debtor: string; creditor: string; amount_paise: number }[];
  members: Record<string, { incoming: number; outgoing: number }>;
  total_expenses: number;
};
export type Page<T> = { count: number; page: number; results: T[] };
export const today = () =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
export const localDay = (date: string) =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(date));
export const money = (paise: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: paise % 100 ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(paise / 100);
export function paise(input: string) {
  if (!/^\d{1,8}(\.\d{1,2})?$/.test(input)) return 0;
  const [whole, fraction = ""] = input.split(".");
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
}
export const categories = [
  "food",
  "rent",
  "grocery",
  "electricity",
  "travel",
  "other",
];
const rawApiBase = (import.meta.env.VITE_API_BASE_URL || "")
  .trim()
  .replace(/\/+$/, "");
let memoryCsrf = "";

export const apiUrl = (path: string) =>
  `${rawApiBase}/api/v1/${path.replace(/^\/+/, "")}`;

export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
): Promise<T> {
  const safe = method === "GET" || method === "HEAD";
  const csrf =
    document.cookie
      .split("; ")
      .find((c) => c.startsWith("csrftoken="))
      ?.slice(10) || memoryCsrf;
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    ...(safe ? {} : { "X-CSRFToken": csrf }),
    ...(key ? { "Idempotency-Key": key } : {}),
  };
  let res: Response;
  try {
    res = await fetch(apiUrl(path), {
      method,
      credentials: rawApiBase ? "include" : "same-origin",
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Connection interrupted. Check your connection and retry.");
  }
  const data = await res.json().catch(() => null);
  if (res.ok && data && typeof data === "object" && "csrf_token" in data) {
    const token = (data as { csrf_token?: unknown }).csrf_token;
    if (typeof token === "string") memoryCsrf = token;
  }
  if (!res.ok) {
    if (res.status === 401 && data?.code === "not_authenticated")
      void cache.invalidateQueries({ queryKey: ["session"] });
    throw new Error(
      data?.message || "The server could not complete this request.",
    );
  }
  return data as T;
}
export const resource = <T>(path: string) =>
  useQuery({ queryKey: [path], queryFn: () => api<T>(path), enabled: !!path });
export function useAction() {
  return useMutation({
    mutationFn: async (fn: () => Promise<unknown>) => fn(),
    onSuccess: () => cache.invalidateQueries(),
  });
}
