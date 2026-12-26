/** Settings › Organisation › Event webhooks (DEV-4): addresses of the organisation's own systems that get signed
 * events as they happen (a run failed, a version was published, an approval waits…), each delivery's log, a test
 * button and "Send again". The signing secret is shown once. Admins only. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { WebhookDeliveryOut as DeliveryOut, WebhookEventTypeOut as EventTypeOut, WebhookOut, WebhookSaved } from "../api/generated";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { latestError } from "./latest";

const KEY = ["org-webhooks"];

export function OrgWebhooks() {
  const qc = useQueryClient();
  const hooks = useQuery({ queryKey: KEY, queryFn: () => apiFetch<WebhookOut[]>("/org/webhooks") });
  const types = useQuery({ queryKey: ["webhook-event-types"], queryFn: () => apiFetch<EventTypeOut[]>("/org/webhook-event-types") });
  const [url, setUrl] = useState("");
  const [picked, setPicked] = useState<string[]>(["run.failed"]);
  const [secret, setSecret] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => apiFetch<WebhookSaved>("/org/webhooks", { method: "POST", json: { url: url.trim(), types: picked } }),
    onSuccess: (out) => { setSecret(out.secret ?? null); setUrl(""); void qc.invalidateQueries({ queryKey: KEY }); },
  });
  const change = useMutation({
    mutationFn: ({ id, json }: { id: string; json: Record<string, unknown> }) =>
      apiFetch<WebhookSaved>(`/org/webhooks/${id}`, { method: "PATCH", json }),
    onSuccess: (out) => { if (out.secret) setSecret(out.secret); void qc.invalidateQueries({ queryKey: KEY }); },
  });
  const add = async () => {
    const same = hooks.data?.find((h) => h.url.replace(/\/+$/, "") === url.trim().replace(/\/+$/, ""));
    if (same && !await confirmDialog({
      title: "Add this address again?", confirm: "Add it again",
      body: `${same.url} is on the list already (${same.types.join(", ")}). Added twice, it gets an event picked for both two times.`,
    })) return;
    create.mutate();
  };
  const renew = async (h: WebhookOut) => {
    if (await confirmDialog({
      title: "Make a new signing secret?", confirm: "New secret", danger: true,
      body: `The secret ${h.url} checks signatures with now stops at once: your system refuses the events until it has the new one.`,
    })) change.mutate({ id: h.id, json: { new_secret: true } });
  };
  const remove = async (h: WebhookOut) => {
    if (!await confirmDialog({ title: "Delete this event webhook?", body: `${h.url} will get no more events; its delivery log goes too.`, confirm: "Delete", danger: true })) return;
    await apiFetch(`/org/webhooks/${h.id}`, { method: "DELETE" });
    void qc.invalidateQueries({ queryKey: KEY });
  };
  if (!hooks.data) return <section className="settings-card"><h2>Event webhooks</h2><QueryStatus q={hooks} what="the event webhooks" /></section>;
  const failed = latestError(create, change);
  const flip = (t: string) => setPicked(picked.includes(t) ? picked.filter((x) => x !== t) : [...picked, t]);
  return (
    <section className="settings-card" aria-label="Event webhooks">
      <h2>Event webhooks</h2>
      <p className="muted small">
        Your own systems hear what happens as it happens: a JSON POST to an https address for each event you pick, signed
        with <code>X-AgentCanvas-Signature: sha256=…</code> over <code>&lt;X-AgentCanvas-Timestamp&gt;.&lt;body&gt;</code>.
        Events carry ids and statuses only, never what a run was asked or answered. Each is tried again for about three
        hours until your system answers 2xx. To send results to people instead, use a workflow's Publish › Results &amp; alerts.
      </p>
      {secret && (
        <div className="callout" role="status" aria-label="webhook signing secret">
          <p><strong>Copy the signing secret now.</strong> It is not shown again.</p>
          <div className="row gap">
            <code className="mono" data-testid="org-webhook-secret">{secret}</code>
            <button type="button" onClick={() => void navigator.clipboard?.writeText(secret).then(() => toast("Copied"))}>Copy</button>
            <button type="button" className="link small" onClick={() => setSecret(null)}>Done</button>
          </div>
        </div>
      )}
      <ul className="version-list" aria-label="event webhooks">
        {hooks.data.map((h) => (
          <li key={h.id} data-testid="org-webhook">
            <div className="row gap">
              <code className="small">{h.url}</code>
              {!h.active && <span className="badge warn">off</span>}
              <span className="small muted">{h.types.join(", ")}</span>
              <span className="spacer" />
              <button type="button" className="link small" onClick={() => setOpen(open === h.id ? null : h.id)}>
                {open === h.id ? "Hide deliveries" : "Deliveries"}</button>
              <button type="button" className="small" onClick={() => change.mutate({ id: h.id, json: { active: !h.active } })}>
                {h.active ? "Switch off" : "Switch on"}</button>
              <button type="button" className="link small" onClick={() => void renew(h)}>New secret</button>
              <button type="button" className="link small" aria-label={`delete webhook ${h.url}`} onClick={() => void remove(h)}>✕</button>
            </div>
            {open === h.id && <Deliveries hookId={h.id} />}
          </li>
        ))}
      </ul>
      <h3>Add an address</h3>
      <input aria-label="webhook address" value={url} placeholder="https://example.com/agentcanvas-events" onChange={(e) => setUrl(e.target.value)} />
      <fieldset className="radio-list" aria-label="event types">
        <legend className="small">Events to send</legend>
        <label className="row small"><input type="checkbox" checked={picked.includes("*")} onChange={() => flip("*")} />Every event, including ones added later</label>
        {(types.data ?? []).map((t) => (
          <label key={t.type} className="row small" title={t.description}>
            <input type="checkbox" checked={picked.includes(t.type)} disabled={picked.includes("*")} onChange={() => flip(t.type)} />
            <code>{t.type}</code> <span className="muted">{t.description}</span>
          </label>
        ))}
      </fieldset>
      <button type="button" className="primary" disabled={!url.trim() || !picked.length || create.isPending} onClick={() => void add()}>Add</button>
      {failed && <p className="error-text small" role="alert">{failed.message}</p>}
    </section>
  );
}

function Deliveries({ hookId }: { hookId: string }) {
  const qc = useQueryClient();
  const key = ["org-webhook-deliveries", hookId];
  const q = useQuery({ queryKey: key, queryFn: () => apiFetch<DeliveryOut[]>(`/org/webhooks/${hookId}/deliveries`) });
  const act = useMutation({
    mutationFn: (path: string) => apiFetch<DeliveryOut>(path, { method: "POST" }),
    onSuccess: (d) => { toast(d.status === "delivered" ? "Delivered" : `Not delivered yet: ${d.last_error ?? d.status}`); void qc.invalidateQueries({ queryKey: key }); },
  });
  return (
    <div className="small">
      <button type="button" className="small" disabled={act.isPending} onClick={() => act.mutate(`/org/webhooks/${hookId}/test`)}>Send test</button>
      {!q.data ? <QueryStatus q={q} what="the deliveries" /> : !q.data.length ? <p className="muted">No deliveries in the last 30 days.</p> : (
        <table className="small" aria-label="deliveries">
          <thead><tr><th>When</th><th>Event</th><th>Status</th><th>Attempts</th><th>Last answer</th><th /></tr></thead>
          <tbody>
            {q.data.map((d) => (
              <tr key={d.id}>
                <td>{new Date(d.created_at).toLocaleString()}</td>
                <td><code>{d.type}</code></td>
                <td><span className={`badge ${d.status === "delivered" ? "ok" : d.status === "failed" ? "err" : ""}`}>{d.status}</span></td>
                <td>{d.attempts}</td>
                <td>{d.last_error ?? d.last_status ?? "—"}</td>
                <td><button type="button" className="link small" onClick={() => act.mutate(`/org/webhooks/${hookId}/deliveries/${d.id}/redeliver`)}>Send again</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
