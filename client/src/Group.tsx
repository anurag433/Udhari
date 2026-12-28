import { useState } from "react";
import {
  Link,
  NavLink,
  useParams,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import { Plus, Download, Users, ReceiptText, Settings2 } from "lucide-react";
import {
  api,
  apiUrl,
  resource,
  useAction,
  money,
  categories,
  type Group,
  type Member,
  type Balances,
  type Page,
  type Event,
} from "./api";
import {
  Button,
  Heading,
  Empty,
  Field,
  Modal,
  State,
  Metrics,
  Events,
  ErrorLine,
  Pager,
  Status,
} from "./ui";
export function useGroup() {
  const { g } = useParams();
  const path = "groups/" + g;
  return {
    path,
    group: resource<Group>(path),
    members: resource<Member[]>(path + "/members"),
  };
}
export function GroupPage({ tab = "overview" }: { tab?: string }) {
  const { path, group, members } = useGroup(),
    [params, setParams] = useSearchParams(),
    page = Number(params.get("page") || 1),
    q = resource<Balances>(path + "/balances?page=" + page);
  if (!group.data || !members.data || !q.data)
    return <State error={group.error || members.error || q.error} />;
  const g = group.data,
    b = q.data,
    personal = b.members[g.member_id] || { incoming: 0, outgoing: 0 },
    name = (id: string) =>
      members.data?.find((m) => m.id === id)?.name ||
      b.original.flatMap((e) => e.shares).find((s) => s.member_id === id)
        ?.name ||
      "Former member";
  return (
    <>
      <Heading eyebrow="GROUP LEDGER" title={g.name}>
        <Link className="btn primary" to={"/" + path + "/new"}>
          <Plus size={16} />
          Add expense
        </Link>
      </Heading>
      <p className="intro">
        {g.description || "Visible since you joined"} · {g.member_count} members
      </p>
      <nav className="tabs">
        {["overview", "balances", "history", "members"].map((t) => (
          <NavLink
            key={t}
            end
            to={"/" + path + (t === "overview" ? "" : "/" + t)}
          >
            {t}
          </NavLink>
        ))}
      </nav>
      {tab === "overview" ? (
        <>
          <Metrics {...personal} />
          <div className="section-head">
            <h2>Expenses</h2>
            <small>Visible since you joined · {money(b.total_expenses)}</small>
          </div>
          {b.original.length ? (
            <div className="list">
              {b.original.map((e) => (
                <Link
                  className="row"
                  key={e.id}
                  to={"/" + path + "/expense/" + e.id}
                >
                  <div className="glyph">
                    <ReceiptText />
                  </div>
                  <div className="grow">
                    <b>{e.title}</b>
                    <small>
                      {e.category} · {e.payer} · {e.expense_date}
                    </small>
                  </div>
                  <div className="amount">
                    {money(e.amount_paise)}
                    <small>
                      <Status value={e.status} />
                    </small>
                  </div>
                </Link>
              ))}
            </div>
          ) : (
            <Empty>Your first expense starts the group ledger.</Empty>
          )}
        </>
      ) : tab === "members" ? (
        <Members g={g} members={members.data} path={path} />
      ) : tab === "history" ? (
        <History path={path} members={members.data} />
      ) : (
        <BalancesView b={b} path={path} name={name} />
      )}
      {(tab === "overview" || tab === "balances") && (
        <Pager
          page={page}
          count={b.count}
          change={(n) => setParams({ page: String(n) })}
        />
      )}
    </>
  );
}
function BalancesView({
  b,
  path,
  name,
}: {
  b: Balances;
  path: string;
  name: (s: string) => string;
}) {
  const [simple, set] = useState(false);
  return (
    <>
      <h2>Member balances</h2>
      <div className="list">
        {Object.entries(b.members).map(([id, v]) => (
          <div className="row" key={id}>
            <b className="grow">{name(id)}</b>
            <span className="positive">Due in {money(v.incoming)}</span>
            <span className="negative">Due out {money(v.outgoing)}</span>
          </div>
        ))}
        {!Object.keys(b.members).length && <Empty>No outstanding dues.</Empty>}
      </div>
      <div className="section-head">
        <h2>Outstanding obligations</h2>
        <div className="segmented">
          {["Original", "Simplified"].map((t, i) => (
            <button
              aria-pressed={simple === !!i}
              key={t}
              onClick={() => set(!!i)}
            >
              {t}
            </button>
          ))}
        </div>
      </div>
      {simple ? (
        <>
          <p className="callout">
            Simplified balances are advisory. Use the original expense to record
            a payment to its payer.
          </p>
          {b.simplified.map((s) => (
            <div className="row" key={s.debtor + s.creditor}>
              <span className="grow">
                {name(s.debtor)} → {name(s.creditor)}
              </span>
              <b>{money(s.amount_paise)}</b>
            </div>
          ))}
        </>
      ) : (
        b.original.flatMap((e) =>
          e.shares
            .filter((s) => s.remaining > 0)
            .map((s) => (
              <Link
                className="row"
                key={s.id}
                to={"/" + path + "/expense/" + e.id}
              >
                <div className="grow">
                  <b>
                    {s.name} → {e.payer}
                  </b>
                  <small>{e.title}</small>
                </div>
                <b>{money(s.remaining)}</b>
              </Link>
            )),
        )
      )}
    </>
  );
}
function Members({
  g,
  members,
  path,
}: {
  g: Group;
  members: Member[];
  path: string;
}) {
  const [cmd, set] = useState<{
      label: string;
      endpoint: string;
      method: string;
      body: object;
      exit?: boolean;
    } | null>(null),
    action = useAction(),
    nav = useNavigate(),
    [note, notice] = useState("");
  const ask = (
    label: string,
    endpoint: string,
    method = "POST",
    body = {},
    exit = false,
  ) => set({ label, endpoint, method, body, exit });
  return (
    <>
      <div className="panel invite">
        <div>
          <small>Group invite code</small>
          <code>{g.invite_code}</code>
        </div>
        {g.role !== "member" && (
          <Button
            variant="outline"
            onClick={() => ask("Rotate invite code", path + "/rotate-code")}
          >
            Rotate code
          </Button>
        )}
      </div>
      <h2>Members</h2>
      <div className="list">
        {members.map((m) => (
          <div className="row" key={m.id}>
            <div className="glyph">
              <Users />
            </div>
            <div className="grow">
              <b>{m.name}</b>
              <small>
                @{m.username} · {m.role}
              </small>
            </div>
            <div className="actions">
              {g.role === "owner" && m.id !== g.member_id && (
                <>
                  <Button
                    variant="ghost"
                    onClick={() =>
                      ask(
                        m.role === "admin" ? "Revoke admin" : "Grant admin",
                        path + "/members/" + m.id,
                        "PATCH",
                        { role: m.role === "admin" ? "member" : "admin" },
                      )
                    }
                  >
                    {m.role === "admin" ? "Revoke admin" : "Grant admin"}
                  </Button>
                  <Button
                    variant="ghost"
                    onClick={() =>
                      ask(
                        "Transfer ownership to " + m.name,
                        path + "/transfer-owner",
                        "POST",
                        { member_id: m.id },
                      )
                    }
                  >
                    Transfer ownership
                  </Button>
                </>
              )}
              {m.id !== g.member_id &&
                m.role !== "owner" &&
                (g.role === "owner" ||
                  (g.role === "admin" && m.role === "member")) && (
                  <Button
                    variant="ghost"
                    onClick={() =>
                      ask(
                        "Remove " + m.name,
                        path + "/members/" + m.id,
                        "DELETE",
                      )
                    }
                  >
                    Remove
                  </Button>
                )}
            </div>
          </div>
        ))}
      </div>
      {g.role !== "member" && (
        <form
          className="panel form"
          onSubmit={(e) => {
            e.preventDefault();
            ask(
              "Save group details",
              path,
              "PATCH",
              Object.fromEntries(new FormData(e.currentTarget)),
            );
          }}
        >
          <h2>
            <Settings2 size={18} /> Group settings
          </h2>
          <Field label="Group name">
            <input name="name" defaultValue={g.name} required maxLength={80} />
          </Field>
          <Field label="Description">
            <textarea
              name="description"
              defaultValue={g.description}
              maxLength={1000}
            />
          </Field>
          <Button variant="outline" type="submit">
            Save changes
          </Button>
        </form>
      )}
      {g.role !== "owner" ? (
        <Button
          variant="destructive"
          onClick={() => ask("Leave group", path + "/leave", "POST", {}, true)}
        >
          Leave group
        </Button>
      ) : members.length === 1 ? (
        <Button
          variant="destructive"
          onClick={() =>
            ask("Archive group", path + "/archive", "POST", {}, true)
          }
        >
          Archive group
        </Button>
      ) : null}
      <p role="status">{note}</p>
      {cmd && (
        <Modal title={cmd.label} close={() => set(null)}>
          <p>Apply this change to {g.name}?</p>
          <ErrorLine error={action.error} />
          <Button
            disabled={action.isPending}
            onClick={() =>
              action.mutate(async () => {
                await api(cmd.endpoint, cmd.method, cmd.body);
                if (cmd.exit) nav("/groups");
                set(null);
                notice("Group updated.");
              })
            }
          >
            Confirm change
          </Button>
        </Modal>
      )}
    </>
  );
}
function History({ members, path }: { members: Member[]; path: string }) {
  const [filters, set] = useState<Record<string, string>>({}),
    [p, setPage] = useState(1),
    params = new URLSearchParams({ ...filters, page: String(p) }).toString(),
    q = resource<Page<Event>>(path + "/history?" + params);
  const filter = (k: string, v: string) => {
    set({ ...filters, [k]: v });
    setPage(1);
  };
  return (
    <>
      <div className="section-head">
        <h2>Transaction history</h2>
        <div className="actions">
          {["csv", "pdf"].map((fmt) => (
            <a
              className="btn outline-btn"
              key={fmt}
              href={apiUrl(path + "/export?" + params + "&format=" + fmt)}
              download
            >
              <Download size={15} />
              {fmt.toUpperCase()}
            </a>
          ))}
        </div>
      </div>
      <div className="filter-grid">
        <Field label="Search">
          <input
            type="search"
            value={filters.q || ""}
            onChange={(e) => filter("q", e.target.value)}
          />
        </Field>
        {["from", "to"].map((k) => (
          <Field key={k} label={k}>
            <input type="date" onChange={(e) => filter(k, e.target.value)} />
          </Field>
        ))}
        {Object.entries({
          category: categories,
          status: [
            "unpaid",
            "partial",
            "settled",
            "pending",
            "confirmed",
            "rejected",
            "canceled",
            "deleted",
          ],
          payer: members.map((m) => m.id),
          participant: members.map((m) => m.id),
          sort: ["newest", "oldest"],
        }).map(([k, opts]) => (
          <Field label={k} key={k}>
            <select onChange={(e) => filter(k, e.target.value)}>
              {k !== "sort" && <option value="">All</option>}
              {opts.map((o) => (
                <option key={o} value={o}>
                  {members.find((m) => m.id === o)?.name || o}
                </option>
              ))}
            </select>
          </Field>
        ))}
      </div>
      {q.data ? (
        <>
          <Events items={q.data.results} />
          <Pager page={p} count={q.data.count} change={setPage} />
        </>
      ) : (
        <State error={q.error} />
      )}
    </>
  );
}
