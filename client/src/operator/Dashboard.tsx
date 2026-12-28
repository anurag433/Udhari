import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowLeft,
  ArrowUpRight,
  Check,
  ClipboardList,
  KeyRound,
  LayoutDashboard,
  LogOut,
  RefreshCw,
  Settings,
  ShieldCheck,
  UsersRound,
} from "lucide-react";
import { Button, Field, Modal, Theme } from "../ui";
import { operation, portalBase, moment } from "./access";
import { Wordmark } from "./SignIn";

type Person = {
  id: string;
  full_name: string;
  username: string;
  date_joined: string;
  last_login: string | null;
  is_active: boolean;
  recovery_configured: boolean;
};
type EventRow = {
  id: number;
  action: string;
  success: boolean;
  created_at: string;
  operator_id: string | null;
  target_id: string | null;
  ip: string | null;
  request_id: string;
};
type Case = {
  id: string;
  user_id: string;
  username: string;
  state: string;
  failures: number;
  can_issue: boolean;
  expires_at: string;
  created_at: string;
};
type Page<T> = { count: number; results: T[] };
type Summary = {
  total: number;
  active: number;
  inactive: number;
  requests: number;
  completed: number;
  failed: number;
  recent_users: Person[];
  events: EventRow[];
};
const sections = [
  ["Overview", LayoutDashboard],
  ["Users", UsersRound],
  ["Recovery requests", KeyRound],
  ["Security activity", Activity],
  ["Account settings", Settings],
] as const;
function useResource<T>(path: string) {
  return useQuery({
    queryKey: ["ops", path],
    queryFn: () => operation<T>(path),
  });
}
function Message({ error }: { error?: Error | null }) {
  return error ? (
    <p className="error" role="alert">
      {error.message}
    </p>
  ) : null;
}
function Loading() {
  return (
    <p aria-busy="true" role="status">
      Loading records…
    </p>
  );
}
function Info({ pairs }: { pairs: [string, ReactNode][] }) {
  return (
    <dl className="ops-info">
      {pairs.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}
function Pagination({
  page,
  count,
  set,
}: {
  page: number;
  count: number;
  set: (p: number) => void;
}) {
  return (
    <div className="ops-page">
      <small>
        {count} records · Page {page} of {Math.max(1, Math.ceil(count / 20))}
      </small>
      <div className="actions">
        <Button
          variant="outline"
          disabled={page <= 1}
          onClick={() => set(page - 1)}
        >
          Previous
        </Button>
        <Button
          variant="outline"
          disabled={page * 20 >= count}
          onClick={() => set(page + 1)}
        >
          Next
        </Button>
      </div>
    </div>
  );
}
function EventList({
  rows,
  full = false,
}: {
  rows: EventRow[];
  full?: boolean;
}) {
  return rows.length ? (
    <ul className="ops-events">
      {rows.map((r) => (
        <li key={r.id}>
          <span
            className={r.success ? "ops-event-icon" : "ops-event-icon failed"}
          >
            {r.success ? <Check size={15} /> : <Activity size={15} />}
          </span>
          <div>
            <strong>{r.action.replaceAll("_", " ")}</strong>
            <small>
              {moment(r.created_at)} · {r.success ? "Success" : "Failure"}
            </small>
            {full && (
              <details>
                <summary>Event details</summary>
                <Info
                  pairs={[
                    ["Operator ID", r.operator_id || "—"],
                    ["Target ID", r.target_id || "—"],
                    ["Address", r.ip || "Local console"],
                    ["Request ID", r.request_id],
                  ]}
                />
              </details>
            )}
          </div>
        </li>
      ))}
    </ul>
  ) : (
    <p>No security activity recorded.</p>
  );
}
function Overview({ select }: { select: (id: string) => void }) {
  const q = useResource<Summary>("overview");
  if (q.error) return <Message error={q.error} />;
  if (!q.data) return <Loading />;
  const d = q.data;
  return (
    <>
      <div className="ops-metrics">
        {[
          ["Registered users", d.total],
          ["Active accounts", d.active],
          ["Inactive accounts", d.inactive],
          ["Recovery requests", d.requests],
          ["Completed recoveries", d.completed],
          ["Failed verifications & resets", d.failed],
        ].map(([k, v]) => (
          <div key={k}>
            <small>{k}</small>
            <b>{v}</b>
          </div>
        ))}
      </div>
      <div className="ops-columns">
        <section className="ops-panel">
          <h2>
            <UsersRound size={19} />
            Recent registrations
          </h2>
          {d.recent_users.length ? (
            d.recent_users.map((u) => (
              <button
                className="ops-person"
                key={u.id}
                onClick={() => select(u.id)}
              >
                <span className="avatar">
                  {(u.full_name || u.username).slice(0, 1).toUpperCase()}
                </span>
                <div>
                  <strong>{u.full_name || u.username}</strong>
                  <small>
                    @{u.username} · {moment(u.date_joined)}
                  </small>
                </div>
                <ArrowUpRight size={16} />
              </button>
            ))
          ) : (
            <p>No registered users.</p>
          )}
        </section>
        <section className="ops-panel">
          <h2>
            <Activity size={19} />
            Recent activity
          </h2>
          <EventList rows={d.events} />
        </section>
      </div>
    </>
  );
}
function Directory({ select }: { select: (id: string) => void }) {
  const [page, pageTo] = useState(1),
    [term, setTerm] = useState(""),
    [search, setSearch] = useState(""),
    [status, setStatus] = useState("all"),
    [sort, setSort] = useState("newest");
  const params = new URLSearchParams({
    page: String(page),
    search,
    status,
    sort,
  });
  const q = useResource<Page<Person>>("users?" + params);
  return (
    <>
      <form
        className="ops-filter"
        onSubmit={(e) => {
          e.preventDefault();
          pageTo(1);
          setSearch(term);
        }}
      >
        <Field label="Username or name">
          <input
            type="search"
            value={term}
            maxLength={80}
            onChange={(e) => setTerm(e.target.value)}
          />
        </Field>
        <Field label="Account status">
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              pageTo(1);
            }}
          >
            <option value="all">All accounts</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </Field>
        <Field label="Sort users">
          <select
            value={sort}
            onChange={(e) => {
              setSort(e.target.value);
              pageTo(1);
            }}
          >
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="username">Username A–Z</option>
          </select>
        </Field>
        <Button type="submit">Search</Button>
      </form>
      <Message error={q.error} />
      {q.data ? (
        <>
          <div className="ops-panel">
            <h2>User directory</h2>
            {q.data.results.length ? (
              q.data.results.map((u) => (
                <button
                  className="ops-person"
                  key={u.id}
                  onClick={() => select(u.id)}
                >
                  <div className="grow">
                    <strong>{u.full_name || u.username}</strong>
                    <small>
                      @{u.username} · Joined {moment(u.date_joined)}
                    </small>
                  </div>
                  <span>{u.is_active ? "Active" : "Inactive"}</span>
                  <ArrowUpRight size={16} />
                </button>
              ))
            ) : (
              <p>No matching users.</p>
            )}
          </div>
          <Pagination page={page} count={q.data.count} set={pageTo} />
        </>
      ) : (
        !q.error && <Loading />
      )}
    </>
  );
}
function PersonDetails({
  id,
  back,
  onCase,
}: {
  id: string;
  back: () => void;
  onCase: () => void;
}) {
  const q = useResource<Person>("users/" + id),
    [confirm, setConfirm] = useState(false),
    [busy, setBusy] = useState(false),
    [error, fail] = useState<Error | null>(null);
  if (!q.data) return q.error ? <Message error={q.error} /> : <Loading />;
  const u = q.data;
  return (
    <>
      <Button variant="ghost" onClick={back}>
        <ArrowLeft size={16} />
        User directory
      </Button>
      <section className="ops-panel">
        <h2>{u.full_name || u.username}</h2>
        <Info
          pairs={[
            ["Username", "@" + u.username],
            ["User ID", u.id],
            ["Account status", u.is_active ? "Active" : "Inactive"],
            ["Joined", moment(u.date_joined)],
            ["Last login", moment(u.last_login)],
            [
              "Assisted recovery",
              u.recovery_configured ? "Configured" : "Unconfigured",
            ],
          ]}
        />
        <Button
          disabled={!u.recovery_configured || !u.is_active}
          onClick={() => setConfirm(true)}
        >
          Open recovery request
        </Button>
      </section>
      {confirm && (
        <Modal
          title="Open recovery request"
          busy={busy}
          close={() => setConfirm(false)}
        >
          <p>
            Start a ten-minute challenge for @{u.username}. This closes any
            earlier request for this account.
          </p>
          <form
            className="form"
            onSubmit={async (e) => {
              e.preventDefault();
              const payload = Object.fromEntries(new FormData(e.currentTarget));
              setBusy(true);
              try {
                await operation("users/" + u.id + "/recovery", payload);
                onCase();
              } catch (err) {
                fail(err as Error);
              } finally {
                setBusy(false);
              }
            }}
          >
            <Field label="Confirm operator password">
              <input
                type="password"
                name="password"
                autoComplete="current-password"
                required
                maxLength={512}
              />
            </Field>
            <Message error={error} />
            <Button type="submit" disabled={busy}>
              Start challenge
            </Button>
          </form>
        </Modal>
      )}
    </>
  );
}
function Cases() {
  const [page, pageTo] = useState(1),
    q = useResource<Page<Case>>("cases?page=" + page),
    [selected, select] = useState<Case | null>(null),
    [code, setCode] = useState(""),
    [copied, setCopied] = useState(""),
    [error, fail] = useState<Error | null>(null),
    [busy, setBusy] = useState(false);
  function close() {
    select(null);
    setCode("");
    setCopied("");
    fail(null);
  }
  async function issue(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!selected || busy) return;
    setBusy(true);
    fail(null);
    try {
      const data = await operation<{ code: string }>(
        "cases/" + selected.id + "/issue",
        Object.fromEntries(new FormData(e.currentTarget)),
      );
      setCode(data.code);
      void q.refetch();
    } catch (err) {
      fail(err as Error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <p className="intro">
        Ask the account holder to open Forgot password and choose
        administrator-assisted recovery in their own browser. Refresh after they
        verify.
      </p>
      <Message error={q.error} />
      {q.data ? (
        <>
          <div className="ops-panel">
            <h2>
              <ClipboardList size={19} />
              Request history
            </h2>
            {q.data.results.length ? (
              q.data.results.map((r) => (
                <article className="ops-case" key={r.id}>
                  <div>
                    <strong>@{r.username}</strong>
                    <small>
                      Opened {moment(r.created_at)} · {r.failures} failed
                      attempts
                    </small>
                    <small>Deadline {moment(r.expires_at)}</small>
                  </div>
                  <span className="ops-state">{r.state}</span>
                  {r.can_issue && (
                    <Button variant="outline" onClick={() => select(r)}>
                      Issue code
                    </Button>
                  )}
                </article>
              ))
            ) : (
              <p>No requests have been opened.</p>
            )}
          </div>
          <Pagination page={page} count={q.data.count} set={pageTo} />
        </>
      ) : (
        !q.error && <Loading />
      )}
      {selected && (
        <Modal
          title={code ? "Temporary recovery code" : "Authorize recovery code"}
          close={close}
          busy={busy}
        >
          {code ? (
            <>
              <p>
                Share this code privately with @{selected.username}. They must
                redeem it in their verified browser within 15 minutes.
              </p>
              <code className="recovery">{code}</code>
              <div className="actions">
                <Button
                  variant="outline"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(code);
                      setCopied("Copied.");
                    } catch {
                      setCopied("Select the code and copy it manually.");
                    }
                  }}
                >
                  Copy code
                </Button>
                <Button onClick={close}>Done</Button>
              </div>
              <small role="status">{copied}</small>
            </>
          ) : (
            <form className="form" onSubmit={issue}>
              <p>
                Identity verified for @{selected.username}. Confirm your
                operator password to issue one code.
              </p>
              <Field label="Confirm operator password">
                <input
                  name="password"
                  type="password"
                  required
                  autoComplete="current-password"
                  maxLength={512}
                />
              </Field>
              <Message error={error} />
              <Button type="submit" disabled={busy}>
                Generate temporary code
              </Button>
            </form>
          )}
        </Modal>
      )}
    </>
  );
}
function ActivityPage() {
  const [page, pageTo] = useState(1),
    q = useResource<Page<EventRow>>("events?page=" + page);
  return (
    <>
      <Message error={q.error} />
      {q.data ? (
        <>
          <div className="ops-panel">
            <h2>Audit trail</h2>
            <EventList rows={q.data.results} full />
          </div>
          <Pagination page={page} count={q.data.count} set={pageTo} />
        </>
      ) : (
        !q.error && <Loading />
      )}
    </>
  );
}
function SettingsPage() {
  const q = useResource<{
      id: string;
      username: string;
      two_factor: string;
      created_at: string;
      idle_minutes: number;
      expires_at: string;
    }>("settings"),
    [msg, setMsg] = useState(""),
    [busy, setBusy] = useState(false);
  if (!q.data) return q.error ? <Message error={q.error} /> : <Loading />;
  const s = q.data;
  return (
    <section className="ops-panel">
      <h2>
        <ShieldCheck size={19} />
        Operator account
      </h2>
      <Info
        pairs={[
          ["Operator username", s.username],
          ["Operator ID", s.id],
          ["Second factor", s.two_factor],
          ["Enrolled", moment(s.created_at)],
          ["Inactivity limit", s.idle_minutes + " minutes"],
          ["Session deadline", moment(s.expires_at)],
        ]}
      />
      <h3>Other sessions</h3>
      <form
        className="form"
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          setBusy(true);
          try {
            const r = await operation<{ revoked: number }>(
              "settings/revoke",
              Object.fromEntries(new FormData(form)),
            );
            form.reset();
            setMsg("Other sessions revoked: " + r.revoked);
          } catch (err) {
            setMsg((err as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <Field label="Confirm operator password">
          <input
            type="password"
            autoComplete="current-password"
            name="password"
            required
          />
        </Field>
        <Button type="submit" disabled={busy} variant="outline">
          Sign out other sessions
        </Button>
        <small role="status">{msg}</small>
      </form>
    </section>
  );
}
export default function Dashboard() {
  const [section, setSection] = useState(0),
    [user, setUser] = useState(""),
    [error, fail] = useState<Error | null>(null),
    cache = useQueryClient();
  const signin = () => location.replace(portalBase() + "sign-in");
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    function reset() {
      clearTimeout(timer);
      timer = setTimeout(signin, 900000);
    }
    function restore(e: PageTransitionEvent) {
      if (e.persisted) location.reload();
    }
    reset();
    window.addEventListener("operator-active", reset);
    window.addEventListener("pageshow", restore);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("operator-active", reset);
      window.removeEventListener("pageshow", restore);
    };
  }, []);
  function navigate(i: number) {
    setUser("");
    setSection(i);
    fail(null);
  }
  function select(id: string) {
    setSection(1);
    setUser(id);
  }
  return (
    <div className="ops-shell">
      <header className="ops-top">
        <Wordmark />
        <div>
          <ShieldCheck size={16} /> Platform operations
        </div>
        <Theme />
      </header>
      <div className="ops-frame">
        <aside className="ops-nav">
          <nav aria-label="Operations navigation">
            {sections.map(([name, Icon], i) => (
              <button
                key={name}
                aria-current={section === i ? "page" : undefined}
                onClick={() => navigate(i)}
              >
                <Icon size={18} />
                {name}
              </button>
            ))}
          </nav>
          <button
            onClick={async () => {
              try {
                await operation("logout", {});
                cache.clear();
                signin();
              } catch (err) {
                fail(err as Error);
              }
            }}
          >
            <LogOut size={17} />
            Sign out
          </button>
        </aside>
        <main className="ops-main">
          <div className="ops-title">
            <div>
              <h1>{user ? "User details" : sections[section][0]}</h1>
            </div>
            <Button
              variant="outline"
              onClick={() =>
                void cache.invalidateQueries({ queryKey: ["ops"] })
              }
            >
              <RefreshCw size={15} />
              Refresh
            </Button>
          </div>
          <Message error={error} />
          {section === 0 ? (
            <Overview select={select} />
          ) : section === 1 ? (
            user ? (
              <PersonDetails
                key={user}
                id={user}
                back={() => navigate(1)}
                onCase={() => {
                  void cache.invalidateQueries({ queryKey: ["ops"] });
                  navigate(2);
                }}
              />
            ) : (
              <Directory select={select} />
            )
          ) : section === 2 ? (
            <Cases />
          ) : section === 3 ? (
            <ActivityPage />
          ) : (
            <SettingsPage />
          )}
        </main>
      </div>
    </div>
  );
}
