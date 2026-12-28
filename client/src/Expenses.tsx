import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Edit3,
  Trash2,
  ReceiptText,
} from "lucide-react";
import {
  api,
  resource,
  money,
  paise,
  today,
  localDay,
  useAction,
  categories,
  type Group,
  type Member,
  type Expense,
  type Share,
  type Payment,
} from "./api";
import { useGroup } from "./Group";
import {
  Button,
  Heading,
  Field,
  State,
  Modal,
  ErrorLine,
  Status,
  Empty,
} from "./ui";
function useRetryKey() {
  const saved = useRef({ signature: "", key: "" });
  return (payload: unknown, reset = false) => {
    if (reset) saved.current.signature = "";
    const signature = JSON.stringify(payload);
    if (saved.current.signature !== signature)
      saved.current = { signature, key: crypto.randomUUID() };
    return saved.current.key;
  };
}
export function ExpenseForm() {
  const { path, group, members } = useGroup(),
    { id } = useParams(),
    q = resource<Expense>(id ? path + "/expenses/" + id : "");
  if (!group.data || !members.data || (id && !q.data))
    return <State error={group.error || members.error || q.error} />;
  return (
    <Editor
      key={id || group.data.id}
      g={group.data}
      members={members.data}
      path={path}
      existing={q.data}
    />
  );
}
const methods: Record<string, string> = {
  equal: "Equal · all members",
  selected: "Equal · selected members",
  exact: "Exact amounts",
  percentage: "Percentages",
  shares: "Weighted shares",
};
type Preview = {
  payer: string;
  amount_paise: number;
  shares: { member_id: string; name: string; amount_paise: number }[];
};
function Editor({
  g,
  members,
  path,
  existing: e,
}: {
  g: Group;
  members: Member[];
  path: string;
  existing?: Expense;
}) {
  const action = useAction(),
    nav = useNavigate(),
    retry = useRetryKey(),
    [preview, setPreview] = useState<Preview | null>(null),
    [date, setDate] = useState(e?.expense_date || today()),
    [method, setMethod] = useState(e?.split_method || "equal"),
    [payer, setPayer] = useState(e?.payer_membership_id || g.member_id);
  const [selected, setSelected] = useState<string[]>(
      e ? e.shares.map((s) => s.member_id) : members.map((m) => m.id),
    ),
    [values, setValues] = useState<Record<string, string>>(() =>
      Object.fromEntries(
        (e?.shares || []).map((s) => [
          s.member_id,
          String(
            ["exact", "percentage"].includes(e!.split_method)
              ? s.input / 100
              : s.input,
          ),
        ]),
      ),
    );
  const eligible = members.filter(
      (m) =>
        localDay(m.joined_at) <= date &&
        (!e ||
          m.joined_at <= (e as Expense & { created_at: string }).created_at),
    ),
    payload = useRef<object>({});
  return (
    <>
      <Link className="back" to={"/" + path}>
        <ArrowLeft size={15} />
        {g.name}
      </Link>
      <Heading
        eyebrow="EXPENSE ENTRY"
        title={e ? "Edit expense" : "Add an expense"}
      />
      <form
        className="panel form"
        onSubmit={(ev) => {
          ev.preventDefault();
          const d = Object.fromEntries(
            new FormData(ev.currentTarget),
          ) as Record<string, string>;
          const body = {
            title: d.title,
            amount_paise: paise(d.amount),
            description: d.description,
            expense_date: date,
            category: d.category,
            payer_membership_id: payer,
            split_method: method,
            version: e?.version,
            participants: eligible
              .filter((m) => method === "equal" || selected.includes(m.id))
              .map((m) => ({
                membership_id: m.id,
                ...(method === "exact"
                  ? { amount_paise: paise(values[m.id] || "") }
                  : method === "percentage"
                    ? { percent_bps: paise(values[m.id] || "") }
                    : method === "shares"
                      ? { weight: Number(values[m.id] || 1) }
                      : {}),
              })),
          };
          action.mutate(async () => {
            const r = await api<Preview>(path + "/expenses/preview", "POST", {
              ...body,
              ...(e ? { expense_id: e.id } : {}),
            });
            payload.current = body;
            setPreview(r);
          });
        }}
      >
        <Field label="What was it for?">
          <input
            name="title"
            required
            maxLength={120}
            defaultValue={e?.title}
          />
        </Field>
        <div className="form-grid">
          <Field label="Amount (₹)">
            <input
              name="amount"
              inputMode="decimal"
              pattern="[0-9]+(\.[0-9]{1,2})?"
              required
              defaultValue={e ? e.amount_paise / 100 : ""}
            />
          </Field>
          <Field label="Expense date">
            <input
              type="date"
              required
              min={localDay(g.joined_at)}
              max={today()}
              value={date}
              onChange={(ev) => setDate(ev.target.value)}
            />
          </Field>
          <Field label="Paid by">
            <select
              value={payer}
              disabled={!!e}
              onChange={(ev) => setPayer(ev.target.value)}
            >
              {eligible.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Category">
            <select name="category" defaultValue={e?.category || "food"}>
              {categories.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="Description (optional)">
          <textarea
            name="description"
            defaultValue={e?.description}
            maxLength={1000}
          />
        </Field>
        <fieldset>
          <legend>Split the expense</legend>
          <Field label="Split method">
            <select
              value={method}
              onChange={(ev) => setMethod(ev.target.value)}
            >
              {Object.entries(methods).map(([k, v]) => (
                <option value={k} key={k}>
                  {v}
                </option>
              ))}
            </select>
          </Field>
          {eligible.map((m) => (
            <div className="row split-row" key={m.id}>
              <label className="grow">
                <input
                  type="checkbox"
                  disabled={method === "equal"}
                  checked={method === "equal" || selected.includes(m.id)}
                  onChange={(ev) =>
                    setSelected(
                      ev.target.checked
                        ? [...selected, m.id]
                        : selected.filter((id) => id !== m.id),
                    )
                  }
                />
                {m.name}
              </label>
              {selected.includes(m.id) &&
                ["exact", "percentage", "shares"].includes(method) && (
                  <Field
                    label={
                      method === "exact"
                        ? "INR"
                        : method === "percentage"
                          ? "Percent"
                          : "Weight"
                    }
                  >
                    <input
                      aria-label={m.name + " " + method}
                      inputMode="decimal"
                      required
                      value={values[m.id] ?? (method === "shares" ? "1" : "")}
                      onChange={(ev) =>
                        setValues({ ...values, [m.id]: ev.target.value })
                      }
                    />
                  </Field>
                )}
            </div>
          ))}
        </fieldset>
        <ErrorLine error={action.error} />
        <Button type="submit" disabled={action.isPending}>
          Preview split <ArrowRight size={16} />
        </Button>
      </form>
      {preview && (
        <Modal title="Review expense split" close={() => setPreview(null)}>
          <p>Paid by {preview.payer}</p>
          {preview.shares.map((s) => (
            <div className="row" key={s.member_id}>
              <span className="grow">{s.name}</span>
              <b>{money(s.amount_paise)}</b>
            </div>
          ))}
          <div className="row">
            <strong className="grow">Total</strong>
            <strong>{money(preview.amount_paise)}</strong>
          </div>
          <ErrorLine error={action.error} />
          <Button
            disabled={action.isPending}
            onClick={() =>
              action.mutate(async () => {
                const r = await api<{ id: string }>(
                  path + "/expenses" + (e ? "/" + e.id : ""),
                  e ? "PATCH" : "POST",
                  payload.current,
                  retry(payload.current),
                );
                nav("/" + path + "/expense/" + r.id);
              })
            }
          >
            <Check size={16} />
            Save expense
          </Button>
        </Modal>
      )}
    </>
  );
}
type Command = {
  title: string;
  url: string;
  method: string;
  body: Record<string, unknown>;
  edit?: boolean;
  share?: Share;
  payment?: Payment;
};
export function ExpenseDetail() {
  const { id } = useParams(),
    { group, path } = useGroup(),
    q = resource<Expense>(path + "/expenses/" + id),
    [cmd, setCmd] = useState<Command | null>(null),
    [review, setReview] = useState(false),
    [message, setMessage] = useState(""),
    action = useAction(),
    nav = useNavigate(),
    retry = useRetryKey();
  if (!group.data || !q.data) return <State error={group.error || q.error} />;
  const e = q.data,
    g = group.data,
    owner = g.member_id === e.payer_membership_id,
    editable = owner && !e.repayments.some((p) => p.status === "confirmed");
  const ask = (v: Command) => {
    retry(null, true);
    action.reset();
    setCmd(v);
    setReview(!v.edit);
    setMessage("");
  };
  const pay = (s: Share, direct: boolean) =>
    ask({
      title: direct ? "Record receipt" : "Request confirmation",
      url: path + "/repayments",
      method: "POST",
      body: {
        version: e.version,
        share_id: s.id,
        mode: direct ? "direct" : "request",
      },
      edit: true,
      share: s,
    });
  const decision = (p: Payment, v: string) =>
    ask({
      title: {
        confirm: "Confirm receipt",
        reject: "Reject request",
        cancel: "Cancel request",
      }[v]!,
      url: path + "/repayments/" + p.id + "/" + v,
      method: "POST",
      body: { version: e.version },
      payment: p,
      edit: v === "reject",
    });
  return (
    <>
      <Link className="back" to={"/" + path}>
        <ArrowLeft size={15} />
        {g.name}
      </Link>
      <Heading eyebrow="EXPENSE DETAIL" title={e.title}>
        {editable && (
          <>
            <Link
              className="btn outline-btn"
              to={"/" + path + "/expense/" + id + "/edit"}
            >
              <Edit3 size={15} />
              Edit
            </Link>
            <Button
              variant="ghost"
              onClick={() =>
                ask({
                  title: "Delete expense",
                  url: path + "/expenses/" + id,
                  method: "DELETE",
                  body: { version: e.version },
                })
              }
            >
              <Trash2 size={15} />
              Delete
            </Button>
          </>
        )}
      </Heading>
      <section className="receipt-summary">
        <ReceiptText />
        <div>
          <small>
            {e.category} · {e.expense_date}
          </small>
          <h2>{money(e.amount_paise)}</h2>
          <p>
            Paid by <b>{e.payer}</b> · Recorded by {e.creator}
          </p>
        </div>
        <Status value={e.status} />
      </section>
      {e.description && <p className="callout">{e.description}</p>}
      <h2>Allocation · {methods[e.split_method]}</h2>
      <div className="list">
        {e.shares.map((s) => {
          const pending = e.repayments.find(
            (p) => p.share_id === s.id && p.status === "pending",
          );
          return (
            <div className="row" key={s.id}>
              <div className="grow">
                <b>{s.name}</b>
                <small>
                  {money(s.amount_paise)} allocated ·{" "}
                  <Status value={s.status} />
                </small>
                {pending && (
                  <small>Pending request · {money(pending.amount_paise)}</small>
                )}
              </div>
              <div className="amount">
                {money(s.remaining)}
                <small>outstanding</small>
              </div>
              {s.remaining > 0 && (owner || s.member_id === g.member_id) && (
                <div className="actions">
                  {(owner || !pending) && (
                    <Button variant="outline" onClick={() => pay(s, owner)}>
                      {owner ? "Record receipt" : "Request confirmation"}
                    </Button>
                  )}
                  {owner && (
                    <Button
                      variant="ghost"
                      onClick={() =>
                        ask({
                          title: "Send payment reminder",
                          url: path + "/reminders",
                          method: "POST",
                          body: { share_id: s.id },
                          share: s,
                        })
                      }
                    >
                      Remind
                    </Button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <h2>Repayment history</h2>
      {e.repayments.length ? (
        <div className="list">
          {e.repayments.map((p) => (
            <div className="row" key={p.id}>
              <div className="grow">
                <b>
                  {p.name} · {money(p.amount_paise)}
                </b>
                <small>
                  {p.paid_date} · <Status value={p.status} />
                </small>
                {p.note && <small>{p.note}</small>}
                {p.reason && <small>{p.reason}</small>}
              </div>
              {p.status === "pending" &&
                (owner ? (
                  <div className="actions">
                    <Button onClick={() => decision(p, "confirm")}>
                      Confirm
                    </Button>
                    <Button
                      variant="outline"
                      onClick={() => decision(p, "reject")}
                    >
                      Reject
                    </Button>
                  </div>
                ) : p.member_id === g.member_id ? (
                  <Button
                    variant="outline"
                    onClick={() => decision(p, "cancel")}
                  >
                    Cancel
                  </Button>
                ) : null)}
            </div>
          ))}
        </div>
      ) : (
        <Empty>No repayments recorded for this expense.</Empty>
      )}
      <p role="status">{message}</p>
      {cmd && (
        <Modal title={cmd.title} close={() => setCmd(null)}>
          <p>
            {e.title} · {cmd.share?.name || cmd.payment?.name || e.payer}
          </p>
          {review ? (
            <>
              <p>
                {cmd.body.amount_paise || cmd.payment
                  ? money(
                      Number(
                        cmd.body.amount_paise || cmd.payment?.amount_paise,
                      ),
                    ) + " · "
                  : ""}
                {cmd.body.paid_date ? String(cmd.body.paid_date) : ""}
              </p>
              {Boolean(cmd.body.note) && <p>{String(cmd.body.note)}</p>}
              {cmd.title.includes("receipt") && (
                <p>Confirm only after receiving this payment.</p>
              )}
              <Button
                disabled={action.isPending}
                onClick={() =>
                  action.mutate(async () => {
                    await api(
                      cmd.url,
                      cmd.method,
                      cmd.body,
                      retry([cmd.url, cmd.body]),
                    );
                    setCmd(null);
                    setMessage(cmd.title + " completed.");
                    if (cmd.method === "DELETE") nav("/" + path);
                  })
                }
              >
                Confirm action
              </Button>
            </>
          ) : (
            <form
              onSubmit={(ev) => {
                ev.preventDefault();
                const d = Object.fromEntries(
                  new FormData(ev.currentTarget),
                ) as Record<string, string>;
                setCmd({
                  ...cmd,
                  body: {
                    ...cmd.body,
                    ...(cmd.share
                      ? {
                          amount_paise: paise(d.amount),
                          paid_date: d.paid_date,
                          note: d.note,
                        }
                      : { reason: d.reason }),
                  },
                });
                setReview(true);
              }}
            >
              {cmd.share ? (
                <>
                  <Field label="Amount (₹)">
                    <input
                      name="amount"
                      type="number"
                      step=".01"
                      min=".01"
                      max={cmd.share.remaining / 100}
                      defaultValue={cmd.share.remaining / 100}
                      required
                    />
                  </Field>
                  <Field label="Payment date">
                    <input
                      type="date"
                      name="paid_date"
                      defaultValue={today()}
                      min={e.expense_date}
                      max={today()}
                      required
                    />
                  </Field>
                  <Field label="Note (optional)">
                    <textarea name="note" maxLength={1000} />
                  </Field>
                </>
              ) : (
                <Field label="Reason (optional)">
                  <textarea name="reason" maxLength={500} />
                </Field>
              )}
              <Button type="submit">Review details</Button>
            </form>
          )}
          <ErrorLine error={action.error} />
        </Modal>
      )}
    </>
  );
}
