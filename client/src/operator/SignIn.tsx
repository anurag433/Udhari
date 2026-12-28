import { useState } from "react";
import { LockKeyhole, ShieldCheck, ArrowRight, BookOpen } from "lucide-react";
import { Button, Field } from "../ui";
import { operation, portalBase } from "./access";
export function Wordmark() {
  return (
    <div className="ops-brand">
      <BookOpen aria-hidden="true" /> Udhari<span>.</span>
    </div>
  );
}
export function SignIn() {
  const [otp, setOtp] = useState(false),
    [busy, setBusy] = useState(false),
    [error, fail] = useState("");
  return (
    <main className="ops-login">
      <section className="ops-login-identity">
        <Wordmark />
        <div>
          <ShieldCheck size={34} />
          <h1>Platform operations</h1>
          <p>Restricted workspace for account support and security review.</p>
        </div>
      </section>
      <section className="ops-login-form">
        <LockKeyhole />
        <h2>{otp ? "Verify your authenticator" : "Operator sign-in"}</h2>
        <p>
          {otp
            ? "Enter the current six-digit code from your authenticator app."
            : "Use your platform operator credentials."}
        </p>
        <form
          key={String(otp)}
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy) return;
            const data = Object.fromEntries(new FormData(e.currentTarget));
            setBusy(true);
            fail("");
            try {
              await operation(otp ? "otp" : "login", data);
              if (otp) location.replace(portalBase());
              else setOtp(true);
            } catch (err) {
              fail((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          {otp ? (
            <Field label="Authenticator code">
              <input
                name="otp"
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                autoFocus
              />
            </Field>
          ) : (
            <>
              <Field label="Operator username">
                <input
                  name="username"
                  autoComplete="username"
                  required
                  maxLength={40}
                />
              </Field>
              <Field label="Operator password">
                <input
                  type="password"
                  name="password"
                  autoComplete="current-password"
                  required
                  maxLength={512}
                />
              </Field>
            </>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <Button type="submit" disabled={busy}>
            {otp ? "Verify and sign in" : "Continue"}
            <ArrowRight size={16} />
          </Button>
          {otp && (
            <Button
              variant="ghost"
              onClick={() => {
                fail("");
                setOtp(false);
              }}
            >
              Start again
            </Button>
          )}
        </form>
      </section>
    </main>
  );
}
