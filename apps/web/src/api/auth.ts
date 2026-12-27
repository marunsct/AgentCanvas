/** Sign-in (M7-T1): OIDC authorization code + PKCE with oidc-client-ts, or nothing in the API's dev mode.
 *
 * Cookie sessions (`session: "cookie"` in the configuration): the API signs the browser in itself and keeps the
 * session behind an HttpOnly cookie, so this page holds no token. Signing in is a visit to `/api/v1/auth/login`; every
 * call sends the session cookie (same origin) and the readable CSRF cookie's value in `X-CSRF-Token`.
 *
 * `saml` (SAML 2.0) always uses cookie sessions: `/api/v1/auth/login` starts a SAML sign-in instead.
 *
 * The API says which at `GET /v1/auth/config`. `matura` is OIDC against Matura (TS9a): the token names one
 * organisation, so switching organisation signs in again with Matura's tenant parameter (from the app's own switcher,
 * or an address that names one: Matura's launch page), and members and roles are managed in Matura's portal.
 * oidc-client-ts is loaded only when sign-in is on, so the
 * dev build's entry bundle does not grow. */
import type { User, UserManager } from "oidc-client-ts";
import { confirmDialog } from "../ui/dialog";

export interface AuthConfig {
  mode: "dev" | "oidc" | "matura" | "saml";
  session?: "token" | "cookie";
  issuer?: string | null;
  client_id?: string | null;
  scopes?: string | null;
  audience?: string | null;
  portal_url?: string | null;
  tenant_param?: string | null;
}

export const CALLBACK_PATH = "/auth/callback";

let manager: UserManager | null = null;
let user: User | null = null;
let config: AuthConfig = { mode: "dev" };
/** The API keeps the session (an HttpOnly cookie): no token here. */
let cookieMode = false;

export const LOGIN_PATH = "/api/v1/auth/login";
export const CSRF_HEADER = "X-CSRF-Token";

/** Whether the API keeps the session behind a cookie (cookie sessions). */
export function cookieSessions(): boolean {
  return cookieMode;
}

/** The CSRF value of the session cookie (cookie sessions), sent with every call; null otherwise. */
export function csrfToken(): string | null {
  if (!cookieMode) return null;
  try {
    for (const part of document.cookie.split(";")) {
      const [name, ...value] = part.trim().split("=");
      if (name === "__Host-ac_csrf" || name === "ac_csrf") return decodeURIComponent(value.join("="));
    }
  } catch { /* cookies blocked */ }
  return null;
}

/** The API's sign-in address, coming back to `returnTo` (a path of this app). */
export function loginUrl(returnTo: string, extra: Record<string, string> = {}): string {
  return `${LOGIN_PATH}?${new URLSearchParams({ return_to: returnTo, ...extra }).toString()}`;
}

/** Whether a sign-in redirect happened moments ago (a loop guard); otherwise remember that one happens now. */
function redirectedMomentsAgo(): boolean {
  let last = 0;
  try { last = Number(sessionStorage.getItem(LAST_REDIRECT) ?? 0); } catch { /* storage blocked */ }
  if (Date.now() - last < 60_000) return true;
  try { sessionStorage.setItem(LAST_REDIRECT, String(Date.now())); } catch { /* storage blocked */ }
  return false;
}

/** The person asks to sign in themselves (they signed out, or press "Try again"): the guard stops only a page that
 * sends itself round. */
export function letSignIn(): void {
  try { sessionStorage.removeItem(LAST_REDIRECT); } catch { /* storage blocked */ }
}

/** Cookie sessions: end this session at the API; returns where the browser goes next (the provider's sign-out). */
async function endCookieSession(): Promise<string> {
  try {
    const token = csrfToken();
    const res = await fetch("/api/v1/auth/logout", { method: "POST", headers: token ? { [CSRF_HEADER]: token } : {} });
    const body = (await res.json().catch(() => ({}))) as { redirect?: unknown };
    return typeof body.redirect === "string" ? body.redirect : "/";
  } catch {
    return "/";
  }
}

/** Whether organisations, members and roles come from Matura. */
export function maturaMode(): boolean {
  return config.mode === "matura";
}

/** Matura's portal, where admins manage members and roles (null outside Matura mode). */
export function portalUrl(): string | null {
  return maturaMode() ? config.portal_url ?? null : null;
}

const LAST_REDIRECT = "agentcanvas.signin.redirected_at";
/** The organisation an address last sent this tab to sign in to, and when, until a sign-in succeeds. */
const ASKED_ORG = "agentcanvas.signin.asked_organisation";

/** Forget what the app kept in this tab for the person signed in (the Playground conversation, canvas views, the
 * tour), before the tab signs in as someone else or in another organisation: a same-tab redirect keeps
 * sessionStorage. The sign-in redirect guards stay, they stop a sign-in loop; oidc-client-ts manages its own keys. */
export function forgetSessionData(): void {
  try {
    for (const k of Object.keys(sessionStorage)) {
      if (k.startsWith("agentcanvas.") && k !== LAST_REDIRECT && k !== ASKED_ORG) sessionStorage.removeItem(k);
    }
    localStorage.removeItem("agentcanvas.clipboard"); // blocks copied on the canvas (canvas/clipboard.ts)
  } catch { /* storage blocked: nothing was kept */ }
}

/** Matura mode: sign in again to act in another organisation (the token names one). */
export async function switchOrganisation(orgId: string): Promise<void> {
  if (!manager || !maturaMode()) return;
  forgetSessionData();
  await signInTo(manager, orgId, "/");
}

function tenantParam(): string {
  return config.tenant_param ?? "matura_tenant";
}

/** Sign in for one organisation (Matura's tenant parameter takes its id or address name), coming back to `state`. */
function signInTo(m: UserManager, org: string, state: string): Promise<void> {
  // these replace the manager's own extra parameters, so the audience is named again
  return m.signinRedirect({
    state,
    extraQueryParams: { ...(config.audience ? { audience: config.audience } : {}), [tenantParam()]: org },
  });
}

const ORG_NAME = /^[a-z0-9-]{1,63}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Take the organisation this page's address names (`?matura_tenant=`, as Matura's launch page opens the app) and
 * drop the parameter from the address bar. Anyone can write such a link, so only an address name or a UUID counts;
 * anything else is dropped and ignored. */
function takeAddressedOrganisation(): string | null {
  const url = new URL(location.href);
  const value = url.searchParams.get(tenantParam());
  if (value === null) return null;
  url.searchParams.delete(tenantParam());
  // one leading slash: "//host" would read as another site's address
  history.replaceState(history.state, "", url.pathname.replace(/^\/+/, "/") + url.search + url.hash);
  if (UUID.test(value)) return value.toLowerCase();
  return ORG_NAME.test(value) ? value : null;
}

/** Whether a Matura access token is for the organisation named (`tid` its id, `tenant` its address name). The token
 * is only read, to decide whether to sign in again; the API is what verifies it. */
function tokenIsFor(token: string, org: string): boolean {
  try {
    const part = (token.split(".")[1] ?? "").replace(/-/g, "+").replace(/_/g, "/");
    const bytes = Uint8Array.from(atob(part), (c) => c.charCodeAt(0));
    const claims = JSON.parse(new TextDecoder().decode(bytes)) as { tid?: unknown; tenant?: unknown };
    return (UUID.test(org) ? claims.tid : claims.tenant) === org; // as Matura reads the parameter
  } catch {
    return false;
  }
}

/** Whether an address sent this tab to sign in to `org` moments ago and no sign-in has succeeded since (Matura
 * refused, or the person came back): asking again at once could loop. Otherwise remember that we ask now. */
function askedMomentsAgo(org: string): boolean {
  try {
    const [last, at] = (sessionStorage.getItem(ASKED_ORG) ?? "").split(" ");
    if (last === org && Date.now() - Number(at) < 60_000) return true;
    sessionStorage.setItem(ASKED_ORG, `${org} ${Date.now()}`);
  } catch { /* storage blocked: the address we come back to no longer names the organisation, so no loop */ }
  return false;
}

/** The bearer token for API calls, or null in dev mode / before sign-in. */
export function accessToken(): string | null {
  return user && !user.expired ? user.access_token : null;
}

/** Send the browser to the identity provider, coming back to the current page afterwards. */
export async function signIn(): Promise<void> {
  if (cookieMode) {
    location.assign(loginUrl(location.pathname + location.search));
    return;
  }
  if (!manager) return;
  await manager.signinRedirect({ state: location.pathname + location.search });
}

/** Whether this page signs in with an identity provider (false in the API's dev mode). */
export function signInEnabled(): boolean {
  return manager !== null || cookieMode;
}

/** Whether the token we hold has expired, so a call would only earn a 401 (false in dev mode / before sign-in). */
export function tokenExpired(): boolean {
  return !!manager && !!user && user.expired === true;
}

let renewing: Promise<boolean> | null = null;

/** Renew the token without leaving the page (hidden iframe or refresh token); true when it worked. Single-flight:
 * many calls answered 401 at once share one renewal, because presenting the same refresh token twice can make the
 * identity provider revoke the whole token family and force a full sign-in. */
export function renew(): Promise<boolean> {
  const m = manager;
  if (!m) return Promise.resolve(false);
  renewing ??= (async () => {
    try {
      user = await m.signinSilent();
      return !!user && !user.expired;
    } catch {
      return false;
    } finally {
      renewing = null;
    }
  })();
  return renewing;
}

/** The API refused our token and renewing did not help: sign in again, unless we did so moments ago. A token the
 * identity provider just issued being refused means a configuration problem (audience, issuer, clock, keys), and
 * redirecting again would loop forever; the caller shows the error instead. Returns whether it redirected. */
export function signInAgain(): boolean {
  if (!manager && !cookieMode) return false;
  if (redirectedMomentsAgo()) return false;
  signIn().catch(tellSignInFailed);
  return true;
}

/** The API wants a stronger sign-in than the token shows (multi-factor; RFC 9470's insufficient_user_authentication):
 * sign in again at the identity provider, asking it to authenticate afresh (`prompt=login`) and, when the API names
 * them, at the level it needs (`acr_values`). Same guard as `signInAgain`: a provider that still does not do it gets
 * the API's explanation shown instead of a redirect loop. Returns whether it redirected. */
export function stepUp(acrValues?: string | null): boolean {
  if (!manager && !cookieMode) return false;
  if (redirectedMomentsAgo()) return false;
  if (cookieMode) {  // `step`: the API shows the provider's refusal rather than asking it a second time
    location.assign(loginUrl(location.pathname + location.search, {
      prompt: "login", step: "true", ...(acrValues ? { acr_values: acrValues } : {}),
    }));
    return true;
  }
  if (!manager) return false;
  manager.signinRedirect({
    state: location.pathname + location.search,
    prompt: "login",
    ...(acrValues ? { acr_values: acrValues } : {}),
  }).catch(tellSignInFailed);
  return true;
}

/** Sign out at the identity provider; providers without an end-session endpoint just forget the local session. */
export async function signOut(): Promise<void> {
  letSignIn();
  if (cookieMode) {
    forgetSessionData();
    location.assign(await endCookieSession());
    return;
  }
  if (!manager) return;
  forgetSessionData();
  try {
    await manager.signoutRedirect();
  } catch {
    await manager.removeUser();
    location.assign("/");
  }
}

/** Forget this account and let the user pick another at the identity provider. */
export async function switchAccount(): Promise<void> {
  letSignIn();
  if (cookieMode) {
    forgetSessionData();
    await endCookieSession();
    location.assign(loginUrl("/", { prompt: "select_account" }));
    return;
  }
  if (!manager) return;
  forgetSessionData();
  await manager.removeUser();
  await manager.signinRedirect({ state: "/", prompt: "select_account" });
}

export async function fetchAuthConfig(): Promise<AuthConfig> {
  const res = await fetch("/api/v1/auth/config");
  if (!res.ok) throw new Error(`cannot load the sign-in configuration (HTTP ${res.status})`);
  return (await res.json()) as AuthConfig;
}

/** What to say for `e`: the browser says only "Failed to fetch" (in its own words) when the identity provider is
 * down or unreachable. */
function signInError(e: unknown, issuer?: string | null): Error {
  if (!issuer || !(e instanceof TypeError) || !/fetch|network|load failed/i.test(e.message)) return e instanceof Error ? e : new Error(String(e));
  return new Error(
    `The sign-in server (${new URL(issuer).host}) does not answer. Try again in a minute; if it stays like this, ` +
    "tell the person who runs it. Your work in AgentCanvas is not affected.", { cause: e },
  );
}

/** The session ended and the way to sign in again failed too: say so over the page the person is still on (what they
 * typed is kept), and let them try again. */
async function tellSignInFailed(e: unknown): Promise<void> {
  const again = await confirmDialog({
    title: "Your session has ended", body: signInError(e, config.issuer).message, confirm: "Sign in again", cancel: "Not now",
  });
  if (again) signIn().catch(tellSignInFailed);
}

/** Start sign-in for this page load. Resolves to where the app should be (the callback restores the page the
 * user was on); never resolves while the browser is being redirected to the identity provider. In Matura mode an
 * address naming another organisation than the session's signs in for that one. */
export async function initAuth(cfg: AuthConfig): Promise<string | null> {
  try {
    return await settle(cfg);
  } catch (e) {
    throw signInError(e, cfg.issuer);
  }
}

async function settle(cfg: AuthConfig): Promise<string | null> {
  config = cfg;
  if (config.mode === "dev") return null;
  if (config.session === "cookie") {
    cookieMode = true;
    // no CSRF cookie: no session here yet, so sign in now rather than after a refused call (unless we just did:
    // then the calls' errors say why instead of a loop)
    if (csrfToken() === null && !redirectedMomentsAgo()) {
      location.assign(loginUrl(location.pathname + location.search + location.hash));
      return new Promise<never>(() => {}); // the page is navigating away
    }
    return null;
  }
  if (!config.issuer || !config.client_id) throw new Error("sign-in is on but the API has no OIDC client configured");
  const { UserManager, WebStorageStateStore } = await import("oidc-client-ts");
  manager = new UserManager({
    authority: config.issuer,
    client_id: config.client_id,
    redirect_uri: `${location.origin}${CALLBACK_PATH}`,
    post_logout_redirect_uri: location.origin,
    response_type: "code", // PKCE is on by default for the code flow
    scope: config.scopes ?? "openid profile email offline_access", // offline_access: a refresh token renews silently
    extraQueryParams: config.audience ? { audience: config.audience } : {},
    automaticSilentRenew: true,
    userStore: new WebStorageStateStore({ store: window.sessionStorage }),
  });
  manager.events.addUserLoaded((u) => { user = u; });
  manager.events.addUserUnloaded(() => { user = null; });
  if (location.pathname === CALLBACK_PATH) {
    // the redirect back from sign-in, or the hidden iframe of a silent renew: signinCallback tells them apart
    const signedIn = await manager.signinCallback();
    if (!signedIn) return new Promise<never>(() => {}); // silent renew: the parent window picks up the new token
    user = signedIn;
    try { sessionStorage.removeItem(ASKED_ORG); } catch { /* storage blocked */ }
    return typeof user.state === "string" && user.state.startsWith("/") ? user.state : "/";
  }
  const org = maturaMode() ? takeAddressedOrganisation() : null;
  user = await manager.getUser();
  if (org) {
    const same = !!user && tokenIsFor(user.access_token, org);
    if (!(same && !user?.expired) && !askedMomentsAgo(org)) {
      const state = location.pathname + location.search + location.hash; // without the parameter by now
      if (!same) {
        forgetSessionData();
        await manager.removeUser();
      }
      await signInTo(manager, org, state);
      return new Promise<never>(() => {}); // the page is navigating away
    }
  }
  if (!user || user.expired) {
    await signIn();
    return new Promise<never>(() => {}); // the page is navigating away
  }
  return null;
}
