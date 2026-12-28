import { useState } from "react";
import { CredentialSettings } from "./Assisted";
import {
  Link,
  NavLink,
  Navigate,
  Outlet,
  useNavigate,
  useOutletContext,
} from "react-router-dom";
import {
  Bell,
  BookOpen,
  LayoutDashboard,
  Users,
  LogOut,
  UserRound,
  Plus,
  ArrowUpRight,
  Link2,
  ArrowRight,
  Menu,
  X,
} from "lucide-react";
import {
  api,
  cache,
  resource,
  useAction,
  money,
  type User,
  type Dashboard,
  type Page,
} from "./api";
import {
  Brand,
  Theme,
  Heading,
  Metrics,
  Button,
  ErrorLine,
  Field,
  State,
  Empty,
  Events,
  Pager,
  Modal,
} from "./ui";
export function Workspace() {
  const session = resource<{ user: User | null }>("session"),
    action = useAction(),
    nav = useNavigate(),
    [open, setOpen] = useState(false);
  if (!session.data) return <State error={session.error} />;
  if (!session.data.user) return <Navigate to="/login" replace />;
  const user = session.data.user;
  return (
    <div className="workspace">
      <aside className={open ? "sidebar open" : "sidebar"}>
        <Brand />
        <nav aria-label="Workspace">
          {[
            [LayoutDashboard, "Overview", "/dashboard"],
            [Users, "Groups", "/groups"],
            [Bell, "Notifications", "/notifications"],
            [UserRound, "Account", "/profile"],
          ].map(([I, label, path]) => {
            const Icon = I as typeof Bell;
            return (
              <NavLink
                key={String(path)}
                to={String(path)}
                onClick={() => setOpen(false)}
              >
                <Icon size={18} />
                {String(label)}
              </NavLink>
            );
          })}
        </nav>
        <div className="sidebar-end">
          <div className="identity">
            <span className="avatar">{user.full_name.slice(0, 1)}</span>
            <div>
              <b>{user.full_name}</b>
              <small>@{user.username}</small>
            </div>
          </div>
          <Button
            variant="ghost"
            disabled={action.isPending}
            onClick={() =>
              action.mutate(async () => {
                await api("auth/logout", "POST", {});
                cache.clear();
                nav("/login", { replace: true });
              })
            }
          >
            <LogOut size={17} />
            Log out
          </Button>
          <ErrorLine error={action.error} />
        </div>
      </aside>
      <div className="workspace-main">
        <header className="topbar">
          <button
            className="icon-btn mobile"
            aria-label="Toggle navigation"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            {open ? <X /> : <Menu />}
          </button>
          <span>
            <BookOpen size={16} /> Personal workspace
          </span>
          <div className="actions">
            <Theme />
            <Link
              aria-label="Notifications"
              className="icon-btn"
              to="/notifications"
            >
              <Bell size={18} />
            </Link>
          </div>
        </header>
        <main className="content">
          <Outlet context={user} />
        </main>
      </div>
    </div>
  );
}
export function Home({ groupsOnly = false }: { groupsOnly?: boolean }) {
  const q = resource<Dashboard>("dashboard"),
    [chooseGroup, setChooseGroup] = useState(false),
    user = useOutletContext<User>(),
    [filter, setFilter] = useState("");
  if (!q.data) return <State error={q.error} />;
  const d = q.data,
    groups = d.groups.filter((g) => !filter || filter === g.id),
    selected = d.groups.find((g) => g.id === filter);
  return (
    <>
      <Heading
        eyebrow={groupsOnly ? "WORKSPACE" : "PERSONAL LEDGER"}
        title={groupsOnly ? "Your groups" : "Overview"}
      >
        <Link className="btn outline-btn" to="/groups/join">
          <Link2 size={16} />
          Join group
        </Link>
        <Link className="btn primary" to="/groups/new">
          <Plus size={16} />
          Create group
        </Link>
      </Heading>
      {!groupsOnly && (
        <>
          <p className="intro">
            Your shared finances, {user.full_name.split(" ")[0]}.
          </p>
          {d.groups.length > 1 && (
            <Field label="Group filter">
              <select
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                <option value="">All groups</option>
                {d.groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Metrics
            incoming={selected?.incoming ?? d.incoming}
            outgoing={selected?.outgoing ?? d.outgoing}
          />
        </>
      )}
      <div className="section-head">
        <h2>{groupsOnly ? "Active groups" : "Your groups"}</h2>
        <small>{groups.length} active</small>
      </div>
      {groups.length ? (
        <div className="group-grid">
          {groups.map((g) => (
            <Link className="group-card" key={g.id} to={"/groups/" + g.id}>
              <div className="between">
                <div className="glyph">
                  <Users />
                </div>
                <ArrowUpRight size={18} />
              </div>
              <h3>{g.name}</h3>
              <small>
                {g.member_count} members · {g.role}
              </small>
              <div className="card-foot">
                <span>Net balance</span>
                <b
                  className={g.incoming >= g.outgoing ? "positive" : "negative"}
                >
                  {money(g.incoming - g.outgoing)}
                </b>
              </div>
            </Link>
          ))}
        </div>
      ) : (
        <Empty>
          Create a group or enter an invite code to start your shared ledger.
        </Empty>
      )}
      {!groupsOnly && (
        <>
          {d.pending.length > 0 && (
            <>
              <h2>Pending confirmations</h2>
              <Events
                items={d.pending.filter(
                  (i) => !filter || filter === i.group_id,
                )}
              />
            </>
          )}
          <div className="section-head">
            <h2>Recent activity</h2>
            {groups.length === 1 && (
              <Link
                className="text-link"
                to={"/groups/" + groups[0].id + "/new"}
              >
                Add expense <Plus size={14} />
              </Link>
            )}
            {groups.length > 1 && (
              <Button variant="outline" onClick={() => setChooseGroup(true)}>
                <Plus size={16} />
                Add expense
              </Button>
            )}
            {chooseGroup && (
              <Modal title="Choose a group" close={() => setChooseGroup(false)}>
                {groups.map((g) => (
                  <Link
                    key={g.id}
                    className="row"
                    to={"/groups/" + g.id + "/new"}
                  >
                    {g.name}
                    <ArrowRight size={16} />
                  </Link>
                ))}
              </Modal>
            )}
          </div>
          <Events
            items={d.activity.filter((i) => !filter || filter === i.group_id)}
          />
        </>
      )}
    </>
  );
}
export function GroupForm({ join = false }: { join?: boolean }) {
  const action = useAction(),
    nav = useNavigate();
  return (
    <>
      <Heading
        eyebrow="GROUPS"
        title={join ? "Join a group" : "Create a group"}
      />
      <form
        className="panel form"
        onSubmit={(e) => {
          e.preventDefault();
          const f = Object.fromEntries(new FormData(e.currentTarget));
          action.mutate(async () => {
            const g = await api<{ id: string }>(
              join ? "groups/join" : "groups",
              "POST",
              f,
            );
            nav("/groups/" + g.id);
          });
        }}
      >
        {join ? (
          <Field label="12-character invite code">
            <input
              name="code"
              required
              minLength={12}
              maxLength={12}
              autoCapitalize="characters"
            />
          </Field>
        ) : (
          <>
            <Field label="Group name">
              <input name="name" maxLength={80} required />
            </Field>
            <Field label="Description (optional)">
              <textarea name="description" maxLength={1000} />
            </Field>
          </>
        )}
        <ErrorLine error={action.error} />
        <Button type="submit" disabled={action.isPending}>
          {join ? "Join group" : "Create group"}
          <ArrowRight size={16} />
        </Button>
      </form>
    </>
  );
}
export function Profile() {
  const user = useOutletContext<User>(),
    action = useAction(),
    [ok, setOk] = useState("");
  return (
    <>
      <Heading eyebrow="ACCOUNT" title="Profile & security" />
      {["Profile", "Change password"].map((t, i) => (
        <form
          className="panel form"
          key={t}
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget,
              data = Object.fromEntries(new FormData(form));
            setOk("");
            action.mutate(async () => {
              await api(i ? "auth/password" : "me", i ? "POST" : "PATCH", data);
              setOk(i ? "Password updated." : "Profile saved.");
              if (i) form.reset();
            });
          }}
        >
          <h2>{t}</h2>
          {i ? (
            <>
              <Field label="Current password">
                <input
                  type="password"
                  name="current_password"
                  autoComplete="current-password"
                  required
                />
              </Field>
              <Field label="New password · 15 characters minimum">
                <input
                  type="password"
                  name="password"
                  autoComplete="new-password"
                  minLength={15}
                  maxLength={512}
                  required
                />
              </Field>
            </>
          ) : (
            <>
              <p>@{user.username}</p>
              <Field label="Full name">
                <input
                  name="full_name"
                  defaultValue={user.full_name}
                  maxLength={80}
                  required
                />
              </Field>
            </>
          )}
          <Button type="submit" disabled={action.isPending}>
            {i ? "Update password" : "Save profile"}
          </Button>
        </form>
      ))}
      <ErrorLine error={action.error} />
      <p role="status">{ok}</p>
      <CredentialSettings />
    </>
  );
}
type Notice = {
  id: string;
  message: string;
  read_at: string | null;
  created_at: string;
  expense_id: string;
  member__group_id: string;
  expense__deleted_at: string | null;
};
export function Notifications() {
  const [p, set] = useState(1),
    q = resource<Page<Notice>>("notifications?page=" + p),
    security =
      resource<{ id: number; message: string; created_at: string }[]>(
        "me/security-alerts",
      ),
    a = useAction();
  if (!q.data) return <State error={q.error} />;
  return (
    <>
      <Heading eyebrow="INBOX" title="Notifications">
        <Button
          variant="outline"
          disabled={a.isPending}
          onClick={() =>
            a.mutate(() => api("notifications/read-all", "POST", {}))
          }
        >
          Mark all read
        </Button>
      </Heading>
      <ErrorLine error={a.error} />
      <ErrorLine error={security.error} />
      {security.data?.map((n) => (
        <article className="row" key={n.id}>
          <Bell size={18} />
          <div>
            <b>{n.message}</b>
            <small>{new Date(n.created_at).toLocaleString()}</small>
          </div>
        </article>
      ))}
      {q.data.count ? (
        <div className="list">
          {q.data.results.map((n) => (
            <div className="row" key={n.id}>
              <Bell size={18} />
              <Link
                className="grow"
                to={
                  "/groups/" +
                  n.member__group_id +
                  (n.expense__deleted_at
                    ? "/history"
                    : "/expense/" + n.expense_id)
                }
              >
                <b>{n.message}</b>
                <small>{new Date(n.created_at).toLocaleString()}</small>
              </Link>
              {!n.read_at ? (
                <Button
                  variant="ghost"
                  disabled={a.isPending}
                  onClick={() =>
                    a.mutate(() => api("notifications/" + n.id, "PATCH", {}))
                  }
                >
                  Mark read
                </Button>
              ) : (
                <small>Read</small>
              )}
            </div>
          ))}
        </div>
      ) : (
        <Empty>Your group updates will appear here.</Empty>
      )}
      <Pager page={p} count={q.data.count} change={set} />
    </>
  );
}
