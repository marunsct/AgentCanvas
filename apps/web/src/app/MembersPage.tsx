/** Members (M7-T3): who belongs to the organisation and with which role. Admins invite, change roles and remove.
 * With Matura (TS9a) the list is read-only here: members and roles are managed in Matura's portal. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { maturaMode } from "../api/auth";
import { apiDownload, apiFetch } from "../api/client";
import { orgPortalUrl, useMe, usePermission } from "../api/session";
import { msg, useT } from "../i18n";
import { CopyText } from "../release/CopyText";
import { latestError } from "../settings/latest";
import { roleOptions, useRoles } from "../settings/OrgRoles";
import { QueryStatus } from "../ui/QueryStatus";
import type { MemberOut as Member } from "../api/generated";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";


const ROLES: { role: string; what: string }[] = [
  { role: "user", what: "runs the apps shared with them, nothing else" },
  { role: "viewer", what: "sees workflows and runs" },
  { role: "reviewer", what: "also answers approvals in the Inbox" },
  { role: "builder", what: "also builds, runs and publishes" },
  { role: "admin", what: "also manages members" },
];

/** What an invitation did (message key): it waits for a first sign-in, for the person's yes, or for nothing. */
function howInvited(m: Member): string {
  if (m.invited) return msg("members.invited");
  return m.accepted ? msg("members.added") : msg("members.invitedElsewhere");
}

export function MembersPage() {
  const t = useT();
  const qc = useQueryClient();
  const members = useQuery({ queryKey: ["members"], queryFn: () => apiFetch<Member[]>("/org/members") });
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("builder");
  const choices = roleOptions(useRoles().data);
  const [invited, setInvited] = useState<Member | null>(null);
  const done = () => void qc.invalidateQueries({ queryKey: ["members"] });
  const set = useMutation({
    mutationFn: (body: { email: string; role: string }) => apiFetch<Member>("/org/members", { method: "PUT", json: body }),
    onSuccess: () => { setEmail(""); done(); },
  });
  /** Inviting is also how the API changes a role: for someone already here, say so and ask first. */
  const invite = async () => {
    const to = email.trim();
    const there = members.data?.find((m) => m.email.toLowerCase() === to.toLowerCase());
    if (there) {
      const has = there.custom_role ?? there.role;
      if (has === role) { toast(`${there.email} is already here as ${has}`, "info"); return; }
      if (!(await confirmDialog({
        title: `${there.email} is already ${there.invited ? "invited" : "a member"}`,
        body: `Their role is ${has}. Change it to ${role}?`, confirm: "Change the role",
      }))) return;
    }
    setInvited(null);
    set.mutate({ email: to, role }, { onSuccess: (m) => { if (there) toast(`${to} is now ${role}`); else setInvited(m); } });
  };
  const remove = useMutation({
    mutationFn: (id: string) => apiFetch(`/org/members/${id}`, { method: "DELETE" }),
    onSuccess: done,
  });
  const erase = useMutation({
    mutationFn: ({ id, ...body }: { id: string; reason: string; conversations: boolean }) =>
      apiFetch<{ account_erased: boolean }>(`/org/members/${id}/erase`, { method: "POST", json: body }),
    onSuccess: (out) => { done(); toast(out.account_erased ? "Erased" : "Erased here; they keep their account in another organisation"); },
  });
  const signOutMember = useMutation({
    mutationFn: (id: string) => apiFetch<{ sessions: number }>(`/org/members/${id}/sign-out`, { method: "POST" }),
    onSuccess: (out) => toast(out.sessions ? `Signed out of ${out.sessions} session${out.sessions > 1 ? "s" : ""}` : "Signed out"),
  });
  const askSignOut = async (m: Member) => {
    if (await confirmDialog({
      title: `Sign ${m.email} out everywhere?`,
      body: "Every browser they are signed in with is signed out at once, and sign-ins made before now stop working. They can sign in again unless you also remove them. Their API tokens keep working.",
      confirm: "Sign out", danger: true,
    })) signOutMember.mutate(m.user_id);
  };
  const exportData = useMutation({
    mutationFn: (id: string) => apiDownload(`/org/members/${id}/export`, `agentcanvas-${id}.json`),
  });
  const askErase = async (m: Member) => {
    const reason = await promptDialog({
      title: `Erase ${m.email}?`,
      body: "They are removed, their API tokens and sign-ins revoked, and their memories and Copilot chats deleted. Their name and email are removed unless they belong to another organisation. This cannot be undone.",
      confirm: "Next", danger: true,
      input: { label: "Reason (the request you are answering, kept in the audit log)", required: true },
    });
    if (!reason || !reason.trim()) return;
    const conversations = await confirmDialog({
      title: "Also delete the conversations they started?",
      body: "With the files they attached. Otherwise those stay with the project.",
      confirm: "Delete them too", cancel: "Keep them", danger: true,
    });
    erase.mutate({ id: m.user_id, reason: reason.trim(), conversations });
  };
  const me = useMe((s) => s.me);
  // who manages members: admins, or a custom role with that permission (the API refuses what is above them)
  const admin = usePermission("members.manage") && !maturaMode();
  const exports = usePermission("data.export");  // a person's data; erasing them needs both
  const portal = orgPortalUrl("members");
  const error = latestError(set, remove, erase, exportData, signOutMember);
  return (
    <section className="settings-card members">
      <h2>Members</h2>
      <p className="muted small">Who belongs to this organisation, and what each role may do.</p>
      <ul className="small muted">{ROLES.map((r) => <li key={r.role}><b>{r.role}</b> {r.what}</li>)}</ul>
      <p className="small muted">Ready-made and custom roles, and what each may do: Settings › Organisation › Roles.</p>
      {maturaMode() && (
        <p className="muted" data-testid="managed-in-matura">
          Members and roles are managed in Matura{portal ? <>: <a href={portal} target="_blank" rel="noreferrer" data-testid="portal-link">open the portal</a></> : "."}
        </p>
      )}
      {admin && (
        <form className="row gap" onSubmit={(e) => { e.preventDefault(); void invite(); }}>
          <input type="email" required pattern="[^@\s]+@[^@\s]+\.[^@\s]+" title="An address like name@example.com" placeholder="name@example.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="email" />
          <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="role">
            {choices.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
          </select>
          <button type="submit" className="primary" disabled={set.isPending}>Invite</button>
        </form>
      )}
      {invited && (
        <div className="small" role="status" data-testid="invited">
          <p>{t(howInvited(invited), { email: invited.email, role: invited.custom_role ?? invited.role })}</p>
          <CopyText text={`${location.origin}/`} label={t("members.signInAddress")} />
        </div>
      )}
      {error && <p className="error-text" role="alert">{error.message}</p>}
      <QueryStatus q={members} what="members" />
      <table className="table members" data-testid="members">
        <thead><tr><th>Member</th><th>Status</th><th>Role</th><th aria-label="actions" /></tr></thead>
        <tbody>
          {(members.data ?? []).map((m) => (
            <tr key={m.user_id}>
              <td>{m.display_name ?? m.email}{m.display_name && <span className="muted small"> {m.email}</span>}</td>
              <td>{m.deactivated
                ? <span className="badge err" title="Suspended by your identity provider over SCIM; it can reactivate them">deactivated</span>
                : m.invited || !m.accepted
                ? <span className="badge warn" title="It takes effect when they next sign in">{m.invited ? "invited" : "awaiting acceptance"}</span>
                : <span className="badge ok">member</span>}</td>
              <td>
                {admin && m.user_id !== me.id
                  ? <select value={m.custom_role ?? m.role} aria-label={`role of ${m.email}`} onChange={(e) => set.mutate({ email: m.email, role: e.target.value })}>
                      {choices.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
                    </select>
                  : m.custom_role ?? m.role}
              </td>
              <td>{admin && m.user_id !== me.id && (
                m.invited
                  ? <button type="button" className="link small" onClick={async () => { if (await confirmDialog({ title: `Cancel the invitation to ${m.email}?`, confirm: "Cancel invitation", cancel: "Keep it", danger: true })) remove.mutate(m.user_id); }}>Cancel invitation</button>
                  : <>
                      <button type="button" className="link small" onClick={async () => { if (await confirmDialog({ title: `Remove ${m.email}?`, body: "They lose access to this organisation at once.", confirm: "Remove", danger: true })) remove.mutate(m.user_id); }}>Remove</button>{" "}
                      <button type="button" className="link small" disabled={signOutMember.isPending} onClick={() => void askSignOut(m)}>Sign out</button>{" "}
                      {exports && <>
                        <button type="button" className="link small" disabled={exportData.isPending} onClick={() => exportData.mutate(m.user_id)}>Export data</button>{" "}
                        <button type="button" className="link small" disabled={erase.isPending} onClick={() => void askErase(m)}>Erase…</button>
                      </>}
                    </>
              )}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
