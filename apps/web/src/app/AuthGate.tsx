/** Holds the app back until sign-in is settled (M7-T1: at once in dev mode, after the OIDC redirect otherwise)
 * and the session's project is chosen (M7-T2). */
import { lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { fetchAuthConfig, initAuth, letSignIn, signInEnabled, switchAccount } from "../api/auth";
import { ApiError } from "../api/client";
import { chooseProject } from "../api/queries";
import { canOrg, consoleOnly, isRunOnly, loadMe, useMe } from "../api/session";
import { t } from "../i18n";

const ClosingOrganisation = lazy(() => import("./ClosingOrganisation").then((m) => ({ default: m.ClosingOrganisation })));

// one start-up per page load: StrictMode runs effects twice in development, and a second redirect callback would
// find its sign-in state already consumed
let startup: Promise<void> | null = null;

function start(): Promise<void> {
  startup ??= fetchAuthConfig()
    .then(initAuth)
    .then((back) => {
      if (back) history.replaceState(null, "", back); // leave the callback URL before the router reads it
      return loadMe();
    })
    .then(async (me) => {
      // an operator whose own organisation is closed still has the operator console, and nothing else (App.tsx)
      if (consoleOnly(me) && location.pathname.startsWith("/operator")) return;
      // someone who only runs apps sees no project (HELP-6): the Apps pages need none
      if (isRunOnly(me)) return;
      await chooseProject().catch((e: Error) => { if (!consoleOnly(me) || closing(e)) throw e; });
    });
  return startup;
}

/** The start-up was refused because the organisation is being deleted, and this is one of its admins: they are signed
 * in (the API still says who they are) and may take the deletion back. */
function closing(e: Error): boolean {
  return e instanceof ApiError && e.problem.code === "organisation_deleting" && useMe.getState().loaded && canOrg("admin");
}

/** The API was called without a session: its own words tell a program what to send, not a person what to do. */
function notSignedIn(e: Error): boolean {
  return e instanceof ApiError && e.status === 401 && /^sign in: /.test(e.message);
}

export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<"pending" | "ready" | Error>("pending");
  useEffect(() => {
    let live = true;
    start()
      .then(() => { if (live) setState("ready"); })
      .catch((e: unknown) => { if (live) setState(e instanceof Error ? e : new Error(String(e))); });
    return () => { live = false; };
  }, []);
  if (state === "ready") return <>{children}</>;
  if (state === "pending") return <div className="page muted" role="status">Signing in…</div>;
  const otherAccount = signInEnabled()
    && <button type="button" onClick={() => { switchAccount().catch((e: Error) => setState(e)); }}>Sign in with a different account</button>;
  if (closing(state)) {
    return (
      <Suspense fallback={<div className="page muted" role="status">Loading…</div>}>
        <ClosingOrganisation>{otherAccount}</ClosingOrganisation>
      </Suspense>
    );
  }
  return (
    <div className="page" role="alert">
      <h2>Could not sign in</h2>
      <p className="error-text">{notSignedIn(state) ? t("signIn.needed") : state.message}</p>
      <div className="row gap">
        <button type="button" onClick={() => { letSignIn(); location.assign("/"); }}>Try again</button>
        {otherAccount}
      </div>
    </div>
  );
}
