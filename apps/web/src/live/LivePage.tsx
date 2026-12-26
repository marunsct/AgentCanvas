/** Live: everything the project has published, scheduled or listening for webhooks, in one place — per workflow its
 * deployments (version, API, MCP and A2A addresses, share link), schedules (next and last run) and webhooks, with a
 * way into the workflow to change them. Read-only: publishing and triggers are managed with Publish in the editor's top bar. */
import { Radio } from "lucide-react";
import { Link } from "react-router";
import { PROJECT_NAME } from "../api/queries";
import { type LiveDeployment, type LiveTrigger, publishState, runState, TRIGGER_NAMES, until, useLive, withSomethingLive, type WorkflowLive } from "../app/live";
import { useT } from "../i18n";
import { unpinned } from "../release/unpinned";
import { Badge } from "../ui/Badge";
import { toast } from "../ui/dialog";
import { EmptyState } from "../ui/EmptyState";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";
import { LiveBatches } from "./LiveBatches";

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Copied.");
  } catch {
    toast("Could not copy: select the address and copy it yourself.");
  }
}

function Address({ label, url }: { label: string; url: string }) {
  return (
    <span className="live-address">
      <span className="muted small">{label}</span> <code title={url}>{url}</code>
      <button type="button" className="link small" onClick={() => void copy(url)} aria-label={`copy the ${label} address`}>Copy</button>
    </span>
  );
}

/** The organisation's rules changed after this version was published, and it breaks them now (AIQ-01). */
function PolicyDrift({ d }: { d: LiveDeployment }) {
  const drift = d.policy_drift ?? [];
  const blocked = drift.some((b) => b.mode === "block");
  return (
    <p className={blocked ? "error-text small" : "warn-text small"} role="status" data-testid={`live-drift-${d.id}`}>
      <b>Policy drift:</b> {blocked ? "its runs are refused" : "its runs note it"} — this version breaks{" "}
      {[...new Set(drift.map((b) => `“${b.policy}”`))].join(", ")} (changed since it was published). {drift[0].message}
    </p>
  );
}

function Deployment({ d }: { d: LiveDeployment }) {
  const t = useT();
  return (
    <li className="live-item" data-testid={`live-deployment-${d.id}`}>
      <div className="row gap">
        <b>{d.environment === "prod" ? "Production" : d.environment}</b>
        <Badge tone={d.active ? "ok" : "warn"}>{d.active ? `v${d.semver}` : `v${d.semver} · switched off`}</Badge>
        {d.draft_changed && <span className="muted small" title="The draft has changes that are not published yet">draft edited since</span>}
        <span className="spacer" />
        <span className="muted small" title={exact(d.created_at)}>published {ago(d.created_at)}</span>
      </div>
      {(d.policy_drift ?? []).length > 0 && <PolicyDrift d={d} />}
      {unpinned(d) && <p className="warn-text small" role="status" data-testid={`live-unpinned-${d.id}`}>{t(unpinned(d)!.text)}</p>}
      <div className="live-addresses">
        <Address label="API" url={`${d.api_url}/runs/wait`} />
        <Address label="MCP" url={d.mcp_url} />
        <Address label="A2A" url={d.a2a_url} />
        {d.share_path && (
          <span className="live-address">
            <span className="muted small">Share link</span> <a href={d.share_path} target="_blank" rel="noreferrer">{location.origin}{d.share_path}</a>
            <button type="button" className="link small" onClick={() => void copy(location.origin + d.share_path)} aria-label="copy the share link">Copy</button>
          </span>
        )}
      </div>
    </li>
  );
}

function Trigger({ t, deployments }: { t: LiveTrigger; deployments: LiveDeployment[] }) {
  const runs = t.deployment_id ? deployments.find((d) => d.id === t.deployment_id) : null;
  const gone = !!runs && !runs.active;
  const what = gone ? `starts nothing: ${runs.environment} is unpublished` : t.deployment_id ? (runs ? `runs v${runs.semver}` : "runs a deployment") : "runs the draft";
  return (
    <li className="live-item" data-testid={`live-trigger-${t.id}`}>
      <div className="row gap">
        <b>{TRIGGER_NAMES[t.kind]}</b>
        <Badge tone={!t.enabled ? "neutral" : gone ? "warn" : "running"}>{t.enabled ? "on" : "off"}</Badge>
        <span className={gone ? "warn-text small" : "muted small"}>{what}</span>
        {(t.failures ?? 0) > 0 && <Badge tone="err" title={t.last_error ?? undefined}>{t.failures} failed to start</Badge>}
      </div>
      {t.kind === "cron" ? (
        <p className="small">
          <code>{t.schedule}</code> <span className="muted">({t.timezone})</span>
          {t.next_run && <> · next <span title={exact(t.next_run)}>{until(t.next_run)}</span></>}
          {t.last_fired && <> · last <span title={exact(t.last_fired)}>{ago(t.last_fired)}</span></>}
          {t.last_run_status && <> <Badge tone={runState(t.last_run_status).tone}>{runState(t.last_run_status).label}</Badge></>}
        </p>
      ) : t.url && <div className="live-addresses"><Address label="POST" url={t.url} /></div>}
    </li>
  );
}

function WorkflowCard({ w }: { w: WorkflowLive }) {
  const t = useT();
  const pub = publishState(w);
  const run = w.last_run;
  return (
    <section className="live-card" aria-label={w.name} data-testid={`live-${w.id}`}>
      <div className="row gap live-card-head">
        <h2><Link to={`/workflows/${w.id}`}>{w.name}</Link></h2>
        <Badge tone={pub.tone} title={pub.title}>{pub.label}</Badge>
        <span className="spacer" />
        {run && <span className="small" title={`${exact(run.started_at)}${run.error ? ` — ${run.error}` : ""}`}>
          Last run <Badge tone={runState(run.status).tone}>{runState(run.status).label}</Badge> <span className="muted">{ago(run.started_at)}</span>
        </span>}
        <Link to={`/workflows/${w.id}/go-live`} className="button small" data-testid={`live-go-live-${w.id}`}>{t("goLive.title")}</Link>
        <Link to={`/workflows/${w.id}`} className="button small" title="Publishing and triggers are under Publish in the editor's top bar">Open</Link>
      </div>
      {w.deployments.length > 0 && <ul className="live-list" aria-label="deployments">{w.deployments.map((d) => <Deployment key={d.id} d={d} />)}</ul>}
      {w.triggers.length > 0 && <ul className="live-list" aria-label="triggers">{w.triggers.map((t) => <Trigger key={t.id} t={t} deployments={w.deployments} />)}</ul>}
    </section>
  );
}

export function LivePage() {
  const live = useLive();
  const shown = withSomethingLive(live.data ?? []);
  return (
    <div className="page live">
      <PageHeader title="Live" description={`What ${PROJECT_NAME} has published, scheduled or listening for webhooks.`} />
      <QueryStatus q={live} what="what is live" />
      {live.data && shown.length === 0 && (
        <EmptyState icon={Radio} title="Nothing is live yet" testId="live-empty">
          Open a workflow and choose Publish in its top bar to give it an API, MCP and A2A address and a share link,
          or add a schedule or a webhook there.
        </EmptyState>
      )}
      <LiveBatches />
      {shown.map((w) => <WorkflowCard key={w.id} w={w} />)}
    </div>
  );
}
