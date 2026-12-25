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
import { msg, useT } from "../i18n";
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
  { id: "api", label: msg("publish.tab.api"), testId: "publish-tab-api" },
  { id: "share", label: msg("publish.tab.share"), testId: "publish-tab-share" },
  { id: "triggers", label: msg("publish.tab.triggers"), testId: "publish-tab-triggers" },
  { id: "notify", label: msg("publish.tab.notify"), testId: "publish-tab-notify" },
  { id: "export", label: msg("publish.tab.export"), testId: "publish-tab-export" },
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
  const t = useT();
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
    <aside ref={box} className="publish-drawer" role="dialog" aria-modal="true" aria-label={t("publish.title")} data-testid="publish-drawer"
      onKeyDown={(e) => trapTab(e, box.current)}>
      <div className="row gap publish-drawer-head">
        <h3>{t("publish.title")}</h3>
        <span className="muted small">{wf.name}</span>
        <button type="button" className="link publish-close" onClick={close} aria-label={t("publish.close")}>✕</button>
      </div>
      <GoLive wfId={wf.id} />
      <PublishTabs wfId={wf.id} name={wf.name} tab={tab} />
    </aside>
  );
}

/** The tabs and the open one's content: in the drawer over the editor, and on the go-live page outside it
 * (GoLivePage.tsx). Both keep the open tab in the UI store, so a fix or a link of either opens it. */
export function PublishTabs({ wfId, name, tab }: { wfId: string; name: string; tab: PublishTab }) {
  const t = useT();
  return (
    <>
      <TabList prefix="publish" label={t("publish.title")} value={tab} onChange={(id) => useUi.getState().setPublish(id)}
        tabs={TABS.map((x) => ({ ...x, label: t(x.label) }))} />
      <TabPanel prefix="publish" id={tab} className="publish-drawer-body">
        {tab === "api" && <PublishSection wfId={wfId} />}
        {tab === "share" && <ShareTab wfId={wfId} />}
        {tab === "triggers" && <TriggersSection wfId={wfId} />}
        {tab === "notify" && <NotifySection wfId={wfId} />}
        {tab === "export" && <ExportTab wfId={wfId} name={name} />}
      </TabPanel>
    </>
  );
}

/** Each live deployment's app for colleagues (HELP-6), share link and website widget, Slack (HELP-5a) and Teams (HELP-5b); a workflow that is not published
 * has nothing to share yet. */
function ShareTab({ wfId }: { wfId: string }) {
  const t = useT();
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  const live = (deps.data ?? []).filter((d) => d.active);
  if (deps.isPending) return <p className="muted" role="status">{t("common.loading")}</p>;
  if (deps.isError) return <p className="error-text small" role="alert">{t("publish.loadFailed", { why: (deps.error as Error).message })}</p>;
  if (!live.length) {
    return (
      <div data-testid="share-none">
        <p className="muted">{t("publish.shareFirst")}</p>
        <button type="button" className="small" onClick={() => useUi.getState().setPublish("api")}>{t("publish.goApi")}</button>
      </div>
    );
  }
  return (
    <ul className="version-list">
      {live.map((d) => (
        <li key={d.id}>
          <div className="row gap"><b>{d.environment}</b> {t("publish.version", { version: d.semver })}</div>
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
