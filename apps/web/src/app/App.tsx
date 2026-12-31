import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useState } from "react";
import { createBrowserRouter, createRoutesFromElements, Navigate, Outlet, Route, RouterProvider, useLocation } from "react-router";
import { DialogHost } from "../ui/dialog";
import { GlobalErrors } from "../ui/GlobalErrors";
import { shouldRetry } from "../api/retry";
import { ForBuilders } from "./ForBuilders";
import { AppShell, RouteBoundary } from "./AppShell";
import { AuthGate } from "./AuthGate";
import { HomePage } from "./HomePage";
import { KnownWorkflow, NotFound } from "./KnownWorkflow";
import { consoleOnly, ME, runOnly, useMe } from "../api/session";
import { useT } from "../i18n";
import { ShortcutKey } from "./ShortcutKey";

// each page is its own chunk: the home page does not download the editor, CodeMirror or ELK
const EditorPage = lazy(() => import("../editor/EditorPage").then((m) => ({ default: m.EditorPage })));
const EventsPage = lazy(() => import("../events/EventsPage").then((m) => ({ default: m.EventsPage })));
const InboxPage = lazy(() => import("../inbox/InboxPage").then((m) => ({ default: m.InboxPage })));
const WaitingPage = lazy(() => import("../inbox/WaitingPage").then((m) => ({ default: m.WaitingPage })));
const MemoryPage = lazy(() => import("../memory/MemoryPage").then((m) => ({ default: m.MemoryPage })));
const TablesPage = lazy(() => import("../tables/TablesPage").then((m) => ({ default: m.TablesPage })));
const KnowledgePage = lazy(() => import("../knowledge/KnowledgePage").then((m) => ({ default: m.KnowledgePage })));
const WizardsPage = lazy(() => import("./wizards/WizardsPage").then((m) => ({ default: m.WizardsPage })));
const EvaluationIndex = lazy(() => import("../evaluation/EvaluationIndex").then((m) => ({ default: m.EvaluationIndex })));
const EvaluationPage = lazy(() => import("../evaluation/EvaluationPage").then((m) => ({ default: m.EvaluationPage })));
const RunsPage = lazy(() => import("../runs/RunsPage").then((m) => ({ default: m.RunsPage })));
const GuidePage = lazy(() => import("../guide/GuidePage").then((m) => ({ default: m.GuidePage })));
const SettingsPage = lazy(() => import("../settings/SettingsPage").then((m) => ({ default: m.SettingsPage })));
const OAuthCallback = lazy(() => import("../settings/OAuthCallback").then((m) => ({ default: m.OAuthCallback })));
const SharePage = lazy(() => import("../share/SharePage").then((m) => ({ default: m.SharePage })));
const FormPage = lazy(() => import("../forms/FormPage").then((m) => ({ default: m.FormPage })));
const FormStatusPage = lazy(() => import("../forms/FormStatusPage").then((m) => ({ default: m.FormStatusPage })));
const RunSummaryPage = lazy(() => import("../summary/RunSummaryPage").then((m) => ({ default: m.RunSummaryPage })));
const ApprovalLinkPage = lazy(() => import("../inbox/ApprovalLinkPage").then((m) => ({ default: m.ApprovalLinkPage })));
const PlaygroundPage = lazy(() => import("../playground/PlaygroundPage").then((m) => ({ default: m.PlaygroundPage })));
const LivePage = lazy(() => import("../live/LivePage").then((m) => ({ default: m.LivePage })));
const AppsPage = lazy(() => import("../apps/AppsPage").then((m) => ({ default: m.AppsPage })));
const AppPage = lazy(() => import("../apps/AppPage").then((m) => ({ default: m.AppPage })));
const GoLivePage = lazy(() => import("../release/GoLivePage").then((m) => ({ default: m.GoLivePage })));
const WorkspacePage = lazy(() => import("../workspace/WorkspacePage").then((m) => ({ default: m.WorkspacePage })));
// the operator console (OPS-7b): only operators see its link; the API refuses everyone else
const OperatorPage = lazy(() => import("../operator/OperatorPage").then((m) => ({ default: m.OperatorPage })));
const TenantList = lazy(() => import("../operator/OperatorPage").then((m) => ({ default: m.TenantList })));
const TenantDetail = lazy(() => import("../operator/TenantDetail").then((m) => ({ default: m.TenantDetail })));
const UsageExport = lazy(() => import("../operator/UsageExport").then((m) => ({ default: m.UsageExport })));

// one retry: an unreachable API shows its error (with a Retry button) in seconds, not after three back-offs
const queryClient = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: shouldRetry } } });

/** Home: the workflows, or for someone who only runs apps (the `user` role, HELP-6) the Apps gallery. */
function Home() {
  return runOnly() ? <Navigate to="/apps" replace /> : <HomePage />;
}

/** The Inbox. A notice's link leads here for everyone it was sent to: someone who only runs apps gets the page with
 * what waits for them instead. */
function InboxOrWaiting() {
  const { search } = useLocation();
  return runOnly() ? <Navigate to={`/waiting${search}`} replace /> : <InboxPage />;
}

function ConsoleOnly() {
  const t = useT();
  const why = useMe((s) => s.me.org_closed);
  return (
    <main>
      <p className="notice" role="status" data-testid="console-only">{t("operator.consoleOnly", { why: why ?? "" })}</p>
      <RouteBoundary label={t("shell.thisPage")}>
        <Suspense fallback={<div className="page muted" role="status">{t("common.loading")}</div>}><Outlet /></Suspense>
      </RouteBoundary>
    </main>
  );
}

/** What every signed-in page sits in: the "?" key, the page's error boundary and the loading fallback. */
function Root() {
  return (
    <>
      <ShortcutKey />
      <RouteBoundary label="This page">
        <Suspense fallback={<div className="page muted" role="status">Loading…</div>}>
          <Outlet />
        </Suspense>
      </RouteBoundary>
    </>
  );
}

const operatorPages = (
  <Route path="/operator" element={<OperatorPage />}>
    <Route index element={<TenantList />} />
    <Route path="orgs/:id" element={<TenantDetail />} />
    <Route path="usage" element={<UsageExport />} />
  </Route>
);

/** For an operator whose own organisation is closed: the console with what is closed and why, no other page. */
export const consoleRoutes = createRoutesFromElements(
  <Route element={<ConsoleOnly />}>
    {operatorPages}
    <Route path="*" element={<Navigate to="/operator" replace />} />
  </Route>,
);

// a data router: the Workspace asks before another page or Back drops unsaved code (useBlocker needs one)
export const routes = createRoutesFromElements(
  <Route element={<Root />}>
    <Route path="/workflows/:id" element={<ForBuilders><EditorPage /></ForBuilders>} />
    <Route element={<AppShell />}>
      <Route path="/" element={<Home />} />
      <Route path="/apps" element={<AppsPage />} />
      <Route path="/apps/:id" element={<AppPage />} />
      <Route path="/settings/:section?" element={<SettingsPage />} />
      <Route path="/oauth/callback" element={<OAuthCallback />} />
      <Route path="/inbox" element={<InboxOrWaiting />} />
      <Route path="/waiting" element={<WaitingPage />} />
      <Route element={<ForBuilders />}>
        <Route path="/workflows/:id/evaluation" element={<KnownWorkflow><EvaluationPage /></KnownWorkflow>} />
        <Route path="/workflows/:id/go-live" element={<GoLivePage />} />
        <Route path="/evaluation" element={<EvaluationIndex />} />
        <Route path="/workflows/:id/workspace" element={<KnownWorkflow><WorkspacePage /></KnownWorkflow>} />
        <Route path="/playground" element={<PlaygroundPage />} />
        <Route path="/runs" element={<RunsPage />} />
        <Route path="/live" element={<LivePage />} />
        <Route path="/memory" element={<MemoryPage />} />
        <Route path="/knowledge" element={<KnowledgePage />} />
        <Route path="/wizards/:key?" element={<WizardsPage />} />
        <Route path="/tables" element={<TablesPage />} />
        <Route path="/workspace" element={<WorkspacePage />} />
        <Route path="/events" element={<EventsPage />} />
      </Route>
      <Route path="/guide/:page?" element={<GuidePage />} />
      {operatorPages}
      {/* the addresses these had before Settings existed */}
      <Route path="/setup" element={<Navigate to="/settings/models" replace />} />
      <Route path="/members" element={<Navigate to="/settings/members" replace />} />
      <Route path="/audit" element={<Navigate to="/settings/audit" replace />} />
      <Route path="/policies" element={<Navigate to="/settings/policies" replace />} />
      <Route path="*" element={<NotFound />} />
    </Route>
  </Route>,
);

/** Made once signed in (a share page never makes one): it starts following the address bar when created. */
function Pages() {
  const [router] = useState(() => createBrowserRouter(consoleOnly(ME) ? consoleRoutes : routes));
  return <RouterProvider router={router} />;
}

export function App() {
  // S23: a share link's chat page (/s/<token>) is public: no sign-in, no project, none of the app around it
  if (location.pathname.startsWith("/s/")) {
    return (
      <>
        <GlobalErrors />
        <Suspense fallback={<p className="share-loading" role="status">Loading…</p>}><SharePage /></Suspense>
      </>
    );
  }
  // what became of a sent form (/f/status#<token>): the visitor's own page, public like the form
  if (/^\/f\/status\/?$/.test(location.pathname)) {
    return (
      <>
        <GlobalErrors />
        <Suspense fallback={<p className="share-loading" role="status">Loading…</p>}><FormStatusPage /></Suspense>
      </>
    );
  }
  // HELP-4: a form trigger's page (/f/<token>) is public too
  if (location.pathname.startsWith("/f/")) {
    return (
      <>
        <GlobalErrors />
        <Suspense fallback={<p className="share-loading" role="status">Loading…</p>}><FormPage /></Suspense>
      </>
    );
  }
  // HELP-7: a run's summary page (/r/<token>): public for a link for anyone, signed in for the organisation's
  if (location.pathname.startsWith("/r/")) {
    return (
      <>
        <GlobalErrors />
        <Suspense fallback={<p className="share-loading" role="status">Loading…</p>}><RunSummaryPage /></Suspense>
      </>
    );
  }
  // F-9: an Approve or Deny link from an approval notification: its token decides, or it leads to the Inbox
  if (location.pathname === "/approve") {
    return (
      <>
        <GlobalErrors />
        <Suspense fallback={<p className="share-loading" role="status">Loading…</p>}><ApprovalLinkPage /></Suspense>
      </>
    );
  }
  return (
    <AuthGate>
    <GlobalErrors />
    <DialogHost />
    <QueryClientProvider client={queryClient}>
      <Pages />
    </QueryClientProvider>
    </AuthGate>
  );
}
