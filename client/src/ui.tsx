import {
  cloneElement,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactElement,
  type ReactNode,
} from "react";
import { Link } from "react-router-dom";
import {
  ArrowDownLeft,
  ArrowUpRight,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Inbox,
  Sun,
  Moon,
  RefreshCw,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { money, type Event } from "./api";
export { Button };
export function Brand() {
  return (
    <Link className="brand" to="/">
      <img src="/mark.svg" alt="" />
      Udhari<span>.</span>
    </Link>
  );
}
export function Theme() {
  const [mode, set] = useState(
    () =>
      localStorage.getItem("theme") ||
      (matchMedia("(prefers-color-scheme:dark)").matches ? "dark" : "light"),
  );
  useEffect(() => {
    document.documentElement.dataset.theme = mode;
    localStorage.setItem("theme", mode);
  }, [mode]);
  return (
    <button
      className="icon-btn"
      aria-label={mode === "dark" ? "Use light mode" : "Use dark mode"}
      onClick={() => set(mode === "light" ? "dark" : "light")}
    >
      {mode === "dark" ? <Sun /> : <Moon />}
    </button>
  );
}
export function State({
  error,
  retry,
}: {
  error?: Error | null;
  retry?: () => void;
}) {
  return error ? (
    <div className="empty" role="alert">
      <p>{error.message}</p>
      <Button variant="outline" onClick={retry || (() => location.reload())}>
        <RefreshCw size={16} />
        Retry
      </Button>
    </div>
  ) : (
    <div aria-label="Loading ledger" role="status" className="skeleton" />
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <Inbox size={22} />
      <p>{children}</p>
    </div>
  );
}
export function ErrorLine({ error }: { error?: Error | null }) {
  return error ? (
    <p role="alert" className="error">
      {error.message}
    </p>
  ) : null;
}
export function Field({
  label,
  children,
}: {
  label: string;
  children: ReactElement<{ id?: string }>;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {cloneElement(children, { id })}
    </div>
  );
}
export function Heading({
  eyebrow,
  title,
  children,
}: {
  eyebrow?: string;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="heading">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
      </div>
      <div className="actions">{children}</div>
    </div>
  );
}
export function Modal({
  title,
  children,
  close,
  busy = false,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
  busy?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const d = ref.current;
    d?.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-busy={busy}
      onCancel={(e) => {
        if (busy) e.preventDefault();
        else close();
      }}
    >
      <div className="heading">
        <h2 id={titleId}>{title}</h2>
        <button
          className="icon-btn"
          aria-label="Close dialog"
          disabled={busy}
          onClick={close}
        >
          ×
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Status({ value }: { value: string }) {
  return <span className={"status " + value}>{value}</span>;
}
export function Metrics({
  incoming,
  outgoing,
}: {
  incoming: number;
  outgoing: number;
}) {
  return (
    <div className="metrics">
      {[
        ["You are owed", incoming, "receive"],
        ["You owe", outgoing, "owe"],
        ["Net balance", incoming - outgoing, "net"],
      ].map(([label, val, cls]) => (
        <div className={"metric " + cls} key={label}>
          <span>
            {cls === "receive" ? (
              <ArrowDownLeft />
            ) : cls === "owe" ? (
              <ArrowUpRight />
            ) : (
              <ArrowRight />
            )}
            {label}
          </span>
          <strong>{money(Number(val))}</strong>
        </div>
      ))}
    </div>
  );
}
export function Events({ items }: { items: Event[] }) {
  return items.length ? (
    <div className="list">
      {items.map((row) => {
        const content = (
          <>
            <div
              className={"glyph " + (row.type === "repayment" ? "mint" : "")}
            >
              {row.type === "repayment" ? <ArrowDownLeft /> : <ArrowUpRight />}
            </div>
            <div className="grow">
              <b>{row.title}</b>
              <small>
                {row.date} · {row.group || row.payer} · {row.type}
              </small>
            </div>
            <div className="amount">
              {money(row.amount_paise)}
              <small>
                <Status value={row.status} />
              </small>
            </div>
          </>
        );
        return row.deleted ? (
          <div className="row" key={row.id}>
            {content}
          </div>
        ) : (
          <Link
            className="row"
            key={row.id}
            to={"/groups/" + row.group_id + "/expense/" + row.expense_id}
          >
            {content}
          </Link>
        );
      })}
    </div>
  ) : (
    <Empty>No activity matches this view.</Empty>
  );
}
export function Pager({
  page,
  count,
  change,
}: {
  page: number;
  count: number;
  change: (p: number) => void;
}) {
  return count > 25 ? (
    <div className="actions">
      <Button
        variant="outline"
        disabled={page === 1}
        onClick={() => change(page - 1)}
      >
        <ChevronLeft />
        Previous
      </Button>
      <span>
        {page} / {Math.ceil(count / 25)}
      </span>
      <Button
        variant="outline"
        disabled={page * 25 >= count}
        onClick={() => change(page + 1)}
      >
        Next
        <ChevronRight />
      </Button>
    </div>
  ) : null;
}
