import { Component, lazy, Suspense, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route, Link, Navigate } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { cache, resource, type User } from "./api";
import { Landing, Auth } from "./Auth";
import { State } from "./ui";
import "./style.css";

const Assisted = lazy(() =>
  import("./Assisted").then((m) => ({ default: m.Assisted })),
);
const Workspace = lazy(() =>
  import("./Workspace").then((m) => ({ default: m.Workspace })),
);
const Home = lazy(() =>
  import("./Workspace").then((m) => ({ default: m.Home })),
);
const GroupForm = lazy(() =>
  import("./Workspace").then((m) => ({ default: m.GroupForm })),
);
const Profile = lazy(() =>
  import("./Workspace").then((m) => ({ default: m.Profile })),
);
const Notifications = lazy(() =>
  import("./Workspace").then((m) => ({ default: m.Notifications })),
);
const GroupPage = lazy(() =>
  import("./Group").then((m) => ({ default: m.GroupPage })),
);
const ExpenseForm = lazy(() =>
  import("./Expenses").then((m) => ({ default: m.ExpenseForm })),
);
const ExpenseDetail = lazy(() =>
  import("./Expenses").then((m) => ({ default: m.ExpenseDetail })),
);

class Boundary extends Component<{ children: ReactNode }, { error: boolean }> {
  state = { error: false };
  static getDerivedStateFromError() {
    return { error: true };
  }
  render() {
    return this.state.error ? (
      <main className="auth-wrap">
        <h1>Unable to display this page</h1>
        <a className="btn primary" href="/">
          Return home
        </a>
      </main>
    ) : (
      this.props.children
    );
  }
}
function Start() {
  const q = resource<{ user: User | null }>("session");
  if (!q.data) return <State error={q.error} />;
  return q.data.user ? <Navigate to="/dashboard" replace /> : <Landing />;
}
function Missing() {
  return (
    <main className="auth-wrap">
      <section>
        <div className="eyebrow">404</div>
        <h1>Page not found</h1>
        <Link className="btn primary" to="/">
          Return home
        </Link>
      </section>
    </main>
  );
}
createRoot(document.getElementById("root")!).render(
  <Boundary>
    <QueryClientProvider client={cache}>
      <BrowserRouter>
        <Suspense
          fallback={
            <main className="auth-wrap">
              <State />
            </main>
          }
        >
          <Routes>
            <Route path="/" element={<Start />} />
            <Route path="/recover/assisted" element={<Assisted />} />
            {(["login", "register", "recover"] as const).map((mode) => (
              <Route
                key={mode}
                path={mode}
                element={<Auth key={mode} mode={mode} />}
              />
            ))}
            <Route element={<Workspace />}>
              <Route path="dashboard" element={<Home />} />
              <Route path="groups" element={<Home groupsOnly />} />
              <Route path="profile" element={<Profile />} />
              <Route path="notifications" element={<Notifications />} />
              <Route path="groups/new" element={<GroupForm />} />
              <Route path="groups/join" element={<GroupForm join />} />
              <Route path="groups/:g" element={<GroupPage />} />
              {["balances", "history", "members"].map((tab) => (
                <Route
                  key={tab}
                  path={"groups/:g/" + tab}
                  element={<GroupPage tab={tab} />}
                />
              ))}
              <Route path="groups/:g/new" element={<ExpenseForm />} />
              <Route
                path="groups/:g/expense/:id/edit"
                element={<ExpenseForm />}
              />
              <Route path="groups/:g/expense/:id" element={<ExpenseDetail />} />
            </Route>
            <Route path="*" element={<Missing />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  </Boundary>,
);
