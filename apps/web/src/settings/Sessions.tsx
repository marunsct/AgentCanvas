/** Settings › You › Sessions: where you are signed in to the web app (cookie sessions keep them on the server), with
 * a way to end one, all but this one, or all of them. Signing out everywhere also refuses the identity provider's
 * tokens issued before it, in token sessions too, so other browsers and scripts must sign in again. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { cookieSessions, signOut } from "../api/auth";
import type { SessionOut } from "../api/generated";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";
import { latestError } from "./latest";

/** A short name for a browser from its user agent ("Firefox on Linux"), or the raw text when unknown. */
export function deviceName(userAgent: string | null | undefined): string {
  if (!userAgent) return "Unknown browser";
  const browser = /Edg\//.test(userAgent) ? "Edge" : /Firefox\//.test(userAgent) ? "Firefox"
    : /Chrome\//.test(userAgent) ? "Chrome" : /Safari\//.test(userAgent) ? "Safari" : null;
  const os = /Windows/.test(userAgent) ? "Windows" : /iPhone|iPad/.test(userAgent) ? "iOS"
    : /Mac OS X/.test(userAgent) ? "macOS" : /Android/.test(userAgent) ? "Android" : /Linux/.test(userAgent) ? "Linux" : null;
  if (!browser) return userAgent.slice(0, 60);
  return os ? `${browser} on ${os}` : browser;
}

export function Sessions() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["sessions"], queryFn: () => apiFetch<SessionOut[]>("/me/sessions") });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["sessions"] });
  const end = useMutation({
    mutationFn: (id: string) => apiFetch(`/me/sessions/${encodeURIComponent(id)}`, { method: "DELETE" }),
    onSuccess: () => { toast("Signed that session out"); refresh(); },
  });
  const everywhere = useMutation({
    mutationFn: (others: boolean) => apiFetch<{ sessions: number }>(`/me/sessions${others ? "?others=true" : ""}`, { method: "DELETE" }),
    onSuccess: (_out, others) => {
      if (others) { toast("Signed out everywhere else"); refresh(); return; }
      void signOut(); // this browser too: off to sign in again
    },
  });
  const askEverywhere = async (others: boolean) => {
    const ok = await confirmDialog({
      title: others ? "Sign out other sessions?" : "Sign out everywhere?",
      body: others
        ? "Every other browser signed in as you is signed out, and sign-ins made before now stop working. This one stays signed in."
        : "Every browser signed in as you is signed out, this one too, and sign-ins made before now stop working. Your API tokens keep working.",
      confirm: others ? "Sign out others" : "Sign out everywhere", danger: true,
    });
    if (ok) everywhere.mutate(others);
  };
  const rows = q.data ?? [];
  const error = latestError(end, everywhere);
  return (
    <section className="settings-card" aria-label="Sessions">
      <h2>Sessions</h2>
      <p className="muted small">
        {cookieSessions()
          ? "Where you are signed in to AgentCanvas. A session ends when you sign out, after a while without use, and at the longest a sign-in may last."
          : "This server leaves sessions to your identity provider, so none are listed here. Signing out everywhere still makes every browser and script that uses an earlier sign-in sign in again."}
      </p>
      {!q.data ? <QueryStatus q={q} what="your sessions" /> : rows.length > 0 && (
        <table className="table" aria-label="your sessions">
          <thead><tr><th>Browser</th><th>Address</th><th>Signed in</th><th>Last used</th><th aria-label="actions" /></tr></thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} className={s.state === "active" ? "" : "muted"}>
                <td title={s.user_agent ?? undefined}>
                  {deviceName(s.user_agent)}{s.current && <span className="badge small"> this browser</span>}
                </td>
                <td>{s.ip ?? "unknown"}</td>
                <td title={exact(s.created_at)}>{ago(s.created_at)}</td>
                <td title={exact(s.last_seen_at)}>{s.state === "active" ? ago(s.last_seen_at) : s.state}</td>
                <td className="actions">{s.state === "active" && !s.current && (
                  <button type="button" className="link small" aria-label={`end the session of ${deviceName(s.user_agent)}`}
                    disabled={end.isPending} onClick={() => end.mutate(s.id)}>End</button>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="row gap wrap">
        {cookieSessions() && (
          <button type="button" disabled={everywhere.isPending} onClick={() => void askEverywhere(true)}>Sign out other sessions</button>
        )}
        <button type="button" className="danger" disabled={everywhere.isPending} onClick={() => void askEverywhere(false)}>Sign out everywhere</button>
      </div>
      {error && <p className="error-text small" role="alert">Could not sign out: {error.message}</p>}
    </section>
  );
}
