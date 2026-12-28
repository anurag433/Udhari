import { createRoot } from "react-dom/client";
import { lazy, Suspense } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SignIn } from "../src/operator/SignIn";
import "../src/style.css";
import "../src/operator/portal.css";
const Dashboard = lazy(() => import("../src/operator/Dashboard"));
const client = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <Suspense fallback={<main aria-busy="true">Opening workspace…</main>}>
      {location.pathname.endsWith("/sign-in") ? <SignIn /> : <Dashboard />}
    </Suspense>
  </QueryClientProvider>,
);
