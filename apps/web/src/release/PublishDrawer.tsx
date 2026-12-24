/** The Publish surface: everything that takes the workflow out of the editor — publishing it behind an API, sharing it
 * as a chat page or widget and as an app for colleagues, starting it from webhooks and schedules, and exporting it — opened from the top bar's
 * Publish button. Versions (save, compare, restore) stay in the side panel's Versions tab. */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, VersionOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { TabList, TabPanel, tabId } from "../editor/Tabs";
import { type PublishTab, useUi } from "../editor/ui";
import { AgentSpecExport } from "./AgentSpec";
import { PackExport } from "./PackExport";
import { AppSection } from "./AppSection";
import { ChannelsSection } from "./ChannelsSection";
import { ExportSection } from "./ExportSection";
import { GoLive } from "./GoLive";
import { NotifySection } from "./NotifySection";
import { PublishSection } from "./PublishSection";
import { ShareSection } from "./ShareSection";
import { TeamsSection } from "./TeamsSection";
import { TriggersSection } from "./TriggersSection";

const TABS: { id: PublishTab; label: string; testId: string }[] = [
  { id: "api", label: "Publish & API", testId: "publish-tab-api" },
  { id: "share", label: "Share & embed", testId: "publish-tab-share" },
  { id: "triggers", label: "Triggers & schedules", testId: "publish-tab-triggers" },
  { id: "notify", label: "Results & alerts", testId: "publish-tab-notify" },
  { id: "export", label: "Export", testId: "publish-tab-export" },
];

export const PUBLISH_TABS = TABS.map((t) => t.id);

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Tab and Shift+Tab stay inside `box` (a modal's focus trap): from its last control to its first and back. */
export function trapTab(e: React.KeyboardEvent, box: HTMLElement | null) {
  if (e.key !== "Tab" || !box) return;
  const all = [...box.querySelectorAll<HTMLElement>(FOCUSABLE)];
  if (!all.length) return;
  const [first, last] = [all[0], all[all.length - 1]];
  if (e.shiftKey && (document.activeElement === first || !box.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && (document.activeElement === last || !box.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
}

/** A modal over the side panel: focus stays inside it, and ▶ Test, ✦ Copilot and the command palette close it (the
 * side panel they switch to is under it). */
export function PublishDrawer() {
  const tab = useUi((s) => s.publish);
  const wf = useEditor((s) => s.wf);
  const box = useRef<HTMLElement>(null);
  const open = tab !== null;
  useEffect(() => {
    if (!open) return;
    // the keyboard lands on the open tab; Escape closes and goes back to the Publish button
    document.getElementById(tabId("publish", useUi.getState().publish ?? "api"))?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || document.querySelector("[data-testid=dialog]")) return; // a confirm dialog closes first
      if (e.target instanceof HTMLSelectElement) return; // Escape closes an open list first, not the drawer under it
      useUi.getState().setPublish(null);
      document.querySelector<HTMLElement>("[data-testid=publish-button]")?.focus();
    };
    // capture: seen before a confirm dialog's own Escape handler removes the dialog
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open]);
  if (!tab || !wf) return null;
  const close = () => useUi.getState().setPublish(null);
  return (
    <aside ref={box} className="publish-drawer" role="dialog" aria-modal="true" aria-label="Publish" data-testid="publish-drawer"
      onKeyDown={(e) => trapTab(e, box.current)}>
      <div className="row gap publish-drawer-head">
        <h3>Publish</h3>
        <span className="muted small">{wf.name}</span>
        <button type="button" className="link publish-close" onClick={close} aria-label="close Publish">✕</button>
      </div>
      <GoLive wfId={wf.id} />
      <TabList prefix="publish" label="Publish" value={tab} onChange={(t) => useUi.getState().setPublish(t)} tabs={TABS} />
      <TabPanel prefix="publish" id={tab} className="publish-drawer-body">
        {tab === "api" && <PublishSection wfId={wf.id} />}
        {tab === "share" && <ShareTab wfId={wf.id} />}
        {tab === "triggers" && <TriggersSection wfId={wf.id} />}
        {tab === "notify" && <NotifySection wfId={wf.id} />}
        {tab === "export" && <ExportTab wfId={wf.id} name={wf.name} />}
      </TabPanel>
    </aside>
  );
}

/** Each live deployment's app for colleagues (HELP-6), share link and website widget, Slack (HELP-5a) and Teams (HELP-5b); a workflow that is not published
 * has nothing to share yet. */
function ShareTab({ wfId }: { wfId: string }) {
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  const live = (deps.data ?? []).filter((d) => d.active);
  if (deps.isPending) return <p className="muted" role="status">Loading…</p>;
  if (deps.isError) return <p className="error-text small" role="alert">Could not load the deployments: {(deps.error as Error).message}</p>;
  if (!live.length) {
    return (
      <div data-testid="share-none">
        <p className="muted">A share link opens a published version: publish the workflow first.</p>
        <button type="button" className="small" onClick={() => useUi.getState().setPublish("api")}>Go to Publish &amp; API</button>
      </div>
    );
  }
  return (
    <ul className="version-list">
      {live.map((d) => (
        <li key={d.id}>
          <div className="row gap"><b>{d.environment}</b> v{d.semver}</div>
          <AppSection deployment={d} />
          <ShareSection deployment={d} />
          <ChannelsSection deployment={d} />
          <TeamsSection deployment={d} />
        </li>
      ))}
    </ul>
  );
}

function ExportTab({ wfId, name }: { wfId: string; name: string }) {
  const versions = useQuery({ queryKey: ["versions", wfId], queryFn: () => apiFetch<VersionOut[]>(`/workflows/${wfId}/versions`) });
  return (
    <>
      <ExportSection wfId={wfId} versions={versions.data ?? []} />
      <AgentSpecExport wfId={wfId} name={name} />
      <PackExport wfId={wfId} name={name} />
    </>
  );
}
