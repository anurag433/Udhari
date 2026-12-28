import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { KeyRound, ShieldCheck } from "lucide-react";
import { api, resource, cache } from "./api";
import { Button, Field, State } from "./ui";
import { PublicHeader } from "./Auth";

export function SecretResult({
  value,
  close,
}: {
  value: string;
  close: () => void;
}) {
  const [message, setMessage] = useState("");
  return (
    <div className="form" aria-live="polite">
      <p>Keep this code in a secure location. Closing this view clears it.</p>
      <code className="recovery">{value}</code>
      <div className="actions">
        <Button
          variant="outline"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(value);
              setMessage("Copied.");
            } catch {
              setMessage("Select the code and copy it manually.");
            }
          }}
        >
          Copy code
        </Button>
        <Button onClick={close}>Done</Button>
      </div>
      {message && <small role="status">{message}</small>}
    </div>
  );
}
export function CredentialSettings() {
  const [kind, setKind] = useState("assistance"),
    [value, setValue] = useState(""),
    [error, fail] = useState(""),
    [busy, setBusy] = useState(false);
  async function generate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = e.currentTarget;
    setBusy(true);
    fail("");
    try {
      const result = await api<{ code: string }>(
        "me/recovery/" + kind,
        "POST",
        Object.fromEntries(new FormData(form)),
      );
      form.reset();
      setValue(result.code);
    } catch (err) {
      fail((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel form">
      <h2>Recovery credentials</h2>
      {value ? (
        <SecretResult value={value} close={() => setValue("")} />
      ) : (
        <form className="form" onSubmit={generate}>
          <Field label="Credential to generate">
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="assistance">Assisted recovery key</option>
              <option value="personal">Personal recovery code</option>
            </select>
          </Field>
          <p>
            {kind === "assistance"
              ? "Save this separate key somewhere you can access if you lose your personal recovery code. You’ll need it for administrator-assisted recovery."
              : "Use this code with your three security answers to recover your account independently."}{" "}
            Generating a replacement invalidates the previous credential of this
            type and closes open recovery requests.
          </p>
          <Field label="Confirm your password">
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
              maxLength={512}
            />
          </Field>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <Button type="submit" disabled={busy}>
            Generate{" "}
            {kind === "assistance"
              ? "assisted recovery key"
              : "personal recovery code"}
          </Button>
        </form>
      )}
    </section>
  );
}
export function Assisted() {
  const catalog = resource<{ questions: string[] }>("session"),
    [phase, setPhase] = useState<"verify" | "reset" | "done">("verify"),
    [name, setName] = useState(""),
    [error, fail] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const data: Record<string, unknown> = Object.fromEntries(
      new FormData(e.currentTarget),
    );
    if (phase === "verify") data.question = Number(data.question);
    if (phase === "reset" && data.password !== data.confirm) {
      fail("Passwords must match.");
      return;
    }
    setBusy(true);
    fail("");
    try {
      await api("auth/assisted/" + phase, "POST", data);
      if (phase === "reset") {
        cache.clear();
        setPhase("done");
      } else setPhase("reset");
    } catch (err) {
      fail((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="public">
      <PublicHeader />
      <main className="auth-wrap">
        <section className="auth-card">
          <ShieldCheck />
          <h1>
            {phase === "verify"
              ? "Verify your identity"
              : phase === "reset"
                ? "Reset your password"
                : "Password updated"}
          </h1>
          {phase === "done" ? (
            <>
              <p>
                Sign in with your new password. You can generate fresh recovery
                credentials in Profile &amp; security.
              </p>
              <Link className="btn primary" to="/login">
                Log in
              </Link>
            </>
          ) : (
            <>
              <p>
                {phase === "verify"
                  ? "After support opens your request, enter your previously configured recovery details here privately."
                  : "Use this same browser and enter the temporary code supplied by support. It expires after 15 minutes."}
              </p>
              {!catalog.data ? (
                <State error={catalog.error} />
              ) : (
                <form key={phase} className="form" onSubmit={submit}>
                  <Field label="Username">
                    <input
                      name="username"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      autoComplete="username"
                      required
                      maxLength={30}
                    />
                  </Field>
                  {phase === "verify" ? (
                    <>
                      <Field label="Your previously selected question">
                        <select name="question" required defaultValue="">
                          <option disabled value="">
                            Choose a question
                          </option>
                          {catalog.data.questions.map((q, i) => (
                            <option key={q} value={i}>
                              {q}
                            </option>
                          ))}
                        </select>
                      </Field>
                      <Field label="Security answer">
                        <input
                          name="answer"
                          type="password"
                          autoComplete="off"
                          required
                          maxLength={200}
                        />
                      </Field>
                      <Field label="Assisted recovery key">
                        <input
                          name="assistance_key"
                          type="password"
                          autoComplete="off"
                          required
                          maxLength={128}
                        />
                      </Field>
                    </>
                  ) : (
                    <>
                      <Field label="Temporary recovery code">
                        <input
                          name="code"
                          type="password"
                          autoComplete="off"
                          required
                          maxLength={128}
                        />
                      </Field>
                      {["password", "confirm"].map((k, i) => (
                        <Field
                          key={k}
                          label={
                            i
                              ? "Confirm new password"
                              : "New password · 15 characters minimum"
                          }
                        >
                          <input
                            name={k}
                            type="password"
                            autoComplete="new-password"
                            required
                            minLength={15}
                            maxLength={512}
                          />
                        </Field>
                      ))}
                    </>
                  )}
                  {error && (
                    <p className="error" role="alert">
                      {error}
                    </p>
                  )}
                  <Button type="submit" disabled={busy}>
                    <KeyRound size={16} />
                    {phase === "verify"
                      ? "Verify recovery details"
                      : "Reset password"}
                  </Button>
                </form>
              )}
              <Button
                variant="ghost"
                onClick={() => {
                  fail("");
                  setPhase(phase === "verify" ? "reset" : "verify");
                }}
              >
                {phase === "verify"
                  ? "I already verified in this browser"
                  : "Back to identity verification"}
              </Button>
            </>
          )}
          <Link className="back" to="/recover">
            Personal code recovery
          </Link>
        </section>
      </main>
    </div>
  );
}
