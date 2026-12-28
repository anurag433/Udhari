import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  ReceiptText,
  Split,
  CheckCheck,
  ArrowUpRight,
  LockKeyhole,
  BookOpen,
} from "lucide-react";
import { api, cache, resource, useAction, type User } from "./api";
import { Brand, Button, Field, Theme, ErrorLine, State } from "./ui";
export function PublicHeader() {
  return (
    <header className="public-nav">
      <Brand />
      <nav>
        <Theme />
        <Link to="/login">Log in</Link>
        <Link className="btn primary" to="/register">
          Get started <ArrowUpRight size={15} />
        </Link>
      </nav>
    </header>
  );
}
export function Landing() {
  return (
    <div className="public">
      <PublicHeader />
      <main className="landing">
        <div className="hero">
          <div className="hero-copy">
            <div className="eyebrow">
              <span className="rule" /> THE SHARED EXPENSE LEDGER
            </div>
            <h1>
              Split expenses.
              <br />
              Track dues.
              <br />
              <em>Stay sorted.</em>
            </h1>
            <p>
              One shared ledger for your flat, your trips, and the people you
              split life with.
            </p>
            <Link className="btn primary" to="/register">
              Create your account <ArrowRight size={18} />
            </Link>
          </div>
          <div
            className="illustration"
            role="img"
            aria-label="An illustrated Udhari ledger with a shared expense slip and a confirmed receipt"
          >
            <div className="back-sheet" />
            <div className="book">
              <div className="binding" />
              <div className="book-inside">
                <BookOpen size={32} />
                <div className="book-title">
                  Shared
                  <br />
                  <i>ledger.</i>
                </div>
                <div className="book-lines" />
                <div className="book-foot">
                  UDHARI <span>INR</span>
                </div>
              </div>
            </div>
            <div className="slip">
              <div className="slip-head">
                <ReceiptText size={18} /> EXPENSE SLIP
              </div>
              <b>Split recorded</b>
              <div className="slip-lines" />
              <div className="slip-foot">
                <CheckCheck size={17} /> Accounted for
              </div>
            </div>
          </div>
        </div>
        <section className="features">
          {[
            [
              ReceiptText,
              "Record an expense",
              "Choose who paid and who shared it.",
            ],
            [Split, "See your share", "Track original dues down to the paisa."],
            [
              CheckCheck,
              "Confirm a repayment",
              "The original payer confirms each receipt.",
            ],
          ].map(([I, title, copy]) => {
            const Icon = I as typeof Split;
            return (
              <article key={String(title)}>
                <Icon />
                <div>
                  <h3>{String(title)}</h3>
                  <p>{String(copy)}</p>
                </div>
              </article>
            );
          })}
        </section>
      </main>
      <footer>
        <Brand />
        <span>Shared expenses, in INR.</span>
      </footer>
    </div>
  );
}
export function Auth({ mode }: { mode: "login" | "register" | "recover" }) {
  const navigate = useNavigate(),
    session = resource<{ user: User | null; questions: string[] }>("session"),
    action = useAction();
  const [username, setUser] = useState(""),
    [questions, setQs] = useState([0, 1, 2]),
    [phase, setPhase] = useState(0),
    [code, setCode] = useState("");
  const register = mode === "register",
    recover = mode === "recover",
    answers = register || (recover && phase === 1);
  const title = code
    ? "Save your recovery code"
    : register
      ? "Create an account"
      : !recover
        ? "Welcome back"
        : phase === 2
          ? "Choose a new password"
          : "Recover your account";
  if (!session.data) return <State error={session.error} />;
  const questionNames = session.data.questions;
  return (
    <div className="public">
      <PublicHeader />
      <main className="auth-wrap">
        <section className="auth-card">
          <div className="eyebrow">
            <LockKeyhole size={14} /> ACCOUNT ACCESS
          </div>
          <h1>{title}</h1>
          {code ? (
            <>
              <p>
                Store this one-time code offline. You’ll need it with your three
                answers to recover your account.
              </p>
              <code className="recovery">{code}</code>
              <Button
                onClick={() =>
                  navigate(register ? "/dashboard" : "/login", {
                    replace: true,
                  })
                }
              >
                I saved my code <ArrowRight size={16} />
              </Button>
            </>
          ) : (
            <form
              key={phase}
              onSubmit={(e) => {
                e.preventDefault();
                const f = Object.fromEntries(
                  new FormData(e.currentTarget),
                ) as Record<string, string>;
                action.mutate(async () => {
                  const a = questions.map((question, i) => ({
                    question,
                    answer: f["answer" + i],
                  }));
                  if (register) {
                    const r = await api<{ recovery_code: string; user: User }>(
                      "auth/register",
                      "POST",
                      {
                        full_name: f.full_name,
                        password: f.password,
                        username,
                        answers: a,
                      },
                    );
                    cache.removeQueries({
                      predicate: (q) => q.queryKey[0] !== "session",
                    });
                    cache.setQueryData(["session"], {
                      user: r.user,
                      questions: questionNames,
                    });
                    setCode(r.recovery_code);
                  } else if (!recover) {
                    await api("auth/login", "POST", {
                      username,
                      password: f.password,
                    });
                    cache.removeQueries({
                      predicate: (q) => q.queryKey[0] !== "session",
                    });
                    await cache.invalidateQueries();
                    navigate("/dashboard", { replace: true });
                  } else if (phase === 0) {
                    const r = await api<{ questions: number[] }>(
                      "auth/recover/start",
                      "POST",
                      { username },
                    );
                    setQs(r.questions.slice(0, 3));
                    setPhase(1);
                  } else if (phase === 1) {
                    await api("auth/recover/verify", "POST", {
                      username,
                      answers: a,
                      recovery_code: f.recovery_code,
                    });
                    setPhase(2);
                  } else {
                    const r = await api<{ recovery_code: string }>(
                      "auth/recover/reset",
                      "POST",
                      { password: f.password },
                    );
                    setCode(r.recovery_code);
                  }
                });
              }}
            >
              {register && (
                <Field label="Full name">
                  <input
                    name="full_name"
                    maxLength={80}
                    autoComplete="name"
                    required
                  />
                </Field>
              )}
              {phase === 0 && (
                <Field label="Username">
                  <input
                    value={username}
                    onChange={(e) => setUser(e.target.value)}
                    autoComplete="username"
                    maxLength={30}
                    required
                  />
                </Field>
              )}
              {(!recover || phase === 2) && (
                <Field
                  label={
                    register || recover
                      ? "Password · at least 15 characters"
                      : "Password"
                  }
                >
                  <input
                    name="password"
                    type="password"
                    autoComplete={
                      register || recover ? "new-password" : "current-password"
                    }
                    minLength={register || recover ? 15 : 1}
                    maxLength={512}
                    required
                  />
                </Field>
              )}
              {answers && (
                <fieldset>
                  <legend>Recovery questions</legend>
                  {questions.map((q, i) => (
                    <div key={i}>
                      {(register || recover) && (
                        <Field label={"Question " + (i + 1)}>
                          <select
                            value={q}
                            onChange={(e) =>
                              setQs(
                                questions.map((v, j) =>
                                  j === i ? +e.target.value : v,
                                ),
                              )
                            }
                          >
                            {questionNames.map((text, k) => (
                              <option
                                disabled={k !== q && questions.includes(k)}
                                key={k}
                                value={k}
                              >
                                {text}
                              </option>
                            ))}
                          </select>
                        </Field>
                      )}
                      <Field
                        label={register ? "Your answer" : questionNames[q]}
                      >
                        <input
                          name={"answer" + i}
                          type="password"
                          autoComplete="off"
                          required
                          maxLength={200}
                        />
                      </Field>
                    </div>
                  ))}
                </fieldset>
              )}
              {recover && phase === 1 && (
                <Field label="Offline recovery code">
                  <input type="password" name="recovery_code" required />
                </Field>
              )}
              <ErrorLine error={action.error} />
              <Button type="submit" disabled={action.isPending}>
                {action.isPending
                  ? "Please wait…"
                  : register
                    ? "Create account"
                    : recover
                      ? "Continue"
                      : "Log in"}
                <ArrowRight size={16} />
              </Button>
            </form>
          )}
          {!code && (
            <div className="auth-links">
              {mode === "login" ? (
                <>
                  <Link to="/recover">Forgot password?</Link>
                  <Link to="/register">Create an account</Link>
                </>
              ) : (
                <Link to="/login">Back to login</Link>
              )}
            </div>
          )}
          {recover && !code && (
            <Link className="back" to="/recover/assisted">
              Use administrator-assisted recovery
            </Link>
          )}
        </section>
      </main>
    </div>
  );
}
