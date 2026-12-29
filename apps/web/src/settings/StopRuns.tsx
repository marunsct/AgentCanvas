/** Settings › Organisation › General: the kill switch (F-5, SEC-10). An admin stops every run in flight in the
 * organisation, and may also hold new runs until they release the hold; the reason goes to the audit log. Runs on
 * other servers stop at their next heartbeat (about 10 seconds), and see a hold within 15 seconds. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { RunHoldOut, StopRunsOut } from "../api/generated";
import { useCanOrg } from "../api/session";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";
import { latestError } from "./latest";

const HOLDS = ["run-holds"];

function what(h: RunHoldOut): string {
  if (h.scope === "org") return "All new runs";
  return `New runs of ${h.scope} ${h.target_id}`;
}

export function StopRuns() {
  const admin = useCanOrg("admin");
  const qc = useQueryClient();
  const [hold, setHold] = useState(false);
  const holds = useQuery({
    queryKey: HOLDS, enabled: admin,
    queryFn: () => apiFetch<RunHoldOut[]>("/org/runs/holds"),
  });
  const stop = useMutation({
    mutationFn: (body: { reason: string; hold?: boolean }) =>
      apiFetch<StopRunsOut>("/org/runs/stop", { method: "POST", json: body }),
    onSuccess: (out) => {
      const n = out.stopping.length + out.cancelled.length;
      const stopped = n === 0 ? "No runs were in flight" : `Stopping ${n} run${n === 1 ? "" : "s"}`;
      toast(out.hold ? `${stopped}; new runs are held` : stopped);
      if (out.hold) void qc.invalidateQueries({ queryKey: HOLDS });
    },
  });
  const release = useMutation({
    mutationFn: (id: string) => apiFetch<RunHoldOut>(`/org/runs/holds/${id}`, { method: "DELETE" }),
    onSuccess: () => { toast("New runs may start again"); void qc.invalidateQueries({ queryKey: HOLDS }); },
  });
  if (!admin) return null;
  const ask = async () => {
    const reason = await promptDialog({
      title: hold ? "Stop every run in flight and hold new ones?" : "Stop every run in flight?",
      body: hold
        ? "Every running run in the organisation stops, on every server, within about 10 seconds. New runs are refused, and schedules and webhooks skip, until you release the hold here."
        : "Every running run in the organisation stops, on every server, within about 10 seconds. New runs still start: tick “Also hold new runs” to refuse them until you release the hold.",
      confirm: hold ? "Stop and hold" : "Stop all runs", danger: true,
      input: { label: "Reason (kept in the audit log)", placeholder: "e.g. an agent is looping", required: true },
    });
    if (reason && reason.trim()) stop.mutate(hold ? { reason: reason.trim(), hold: true } : { reason: reason.trim() });
  };
  const free = async (h: RunHoldOut) => {
    if (await confirmDialog({ title: "Release the hold?", body: `${what(h)} may start again (other servers within 15 seconds).`, confirm: "Release" })) {
      release.mutate(h.id);
    }
  };
  const active = Array.isArray(holds.data) ? holds.data : [];
  const error = latestError(stop, release);
  return (
    <section className="settings-card danger-zone" aria-label="Stop all runs">
      <h2>Stop all runs</h2>
      <p className="muted small">For an emergency: an agent looping, spending, or calling something it should not.</p>
      {active.length > 0 && (
        <ul className="run-holds" aria-label="holds on new runs" data-testid="run-holds">
          {active.map((h) => (
            <li key={h.id} className="row gap">
              <span role="status"><b>{what(h)} are held</b>{h.until ? ` until ${new Date(h.until).toLocaleString()}` : ""}: {h.reason}</span>
              <span className="spacer" />
              <button type="button" className="link small" disabled={release.isPending} onClick={() => void free(h)}>Release</button>
            </li>
          ))}
        </ul>
      )}
      <label className="row gap small">
        <input type="checkbox" checked={hold} onChange={(e) => setHold(e.target.checked)} />
        Also hold new runs until released (schedules and webhooks skip meanwhile)
      </label>
      <button type="button" className="danger" disabled={stop.isPending} onClick={ask}>Stop all runs…</button>
      {error && <p role="alert" className="error-text small">{error.message}</p>}
    </section>
  );
}
