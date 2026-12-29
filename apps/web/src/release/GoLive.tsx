/** The Go-live checklist (HELP-8), at the top of the Publish drawer: what is left before the workflow does its job on
 * its own (its model answers, its connections work, a sample run worked, it has a test, people approve what AI writes
 * before it goes out, a spending limit, failure alerts, published, shared, something starts it), each with why and the
 * one thing to do about it. A fix is a button that does it (turn the triggers on), an editor change you can undo (the
 * spending limit), or a link to where it is done. It stays open while anything is left, a warning too: a form that runs
 * the draft must not be folded away under "Ready" (P3). The page outside the editor (GoLivePage.tsx) shows the same. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { apiFetch } from "../api/client";
import type { GoLiveCheck, GoLiveFix, GoLiveOut } from "../api/generated";
import { useCan } from "../api/session";
import { useEditor } from "../editor/store";
import { panelId, tabId } from "../editor/Tabs";
import { type PublishTab, useUi } from "../editor/ui";
import { msg, useT } from "../i18n";
import type { Command } from "../ir/commands";

const MARK: Record<string, { icon: string; word: string }> = {
  ok: { icon: "✓", word: msg("goLive.mark.ok") },
  todo: { icon: "○", word: msg("goLive.mark.todo") },
  warn: { icon: "!", word: msg("goLive.mark.warn") },
  skip: { icon: "–", word: msg("goLive.mark.skip") },
};

export const goLiveKey = (wfId: string) => ["go-live", wfId] as const;

/** Take the reader to a Publish tab: on the page of its own the tabs are far below the checklist, and the tab may be
 * the open one already, so that choosing it alone changed nothing on screen. */
function showTab(tab: PublishTab) {
  const el = document.getElementById(tabId("publish", tab));
  el?.focus({ preventScroll: true });
  el?.scrollIntoView?.({ block: "start" });
  document.getElementById(panelId("publish", tab))?.animate?.([{ background: "var(--accent-soft)" }, { background: "transparent" }], 1200);
}

/** Open one section of a tab ("Share as an app or a chat widget"): all of them are folded, and "Set up the share link"
 * led to four closed lines. The section is drawn once its deployments are read, so wait for it a little. */
async function unfold(tab: PublishTab, section: string) {
  for (let i = 0; i < 30; i += 1) {
    const box = document.getElementById(panelId("publish", tab))?.querySelector<HTMLDetailsElement>(`details[data-section="${section}"]`);
    if (box) {
      box.open = true;
      box.querySelector("summary")?.focus({ preventScroll: true });
      box.scrollIntoView?.({ block: "nearest" });
      return;
    }
    await new Promise((r) => setTimeout(r, 100));
  }
}

/** Where an "open" fix goes: a page (`/settings/…`), a Publish tab (`publish:triggers`) or a section of it (`publish:share:website`), a side tab (`run`, `tests`)
 * or a step on the canvas (`node:n_send`). Outside the editor (`editor`: its address) the last two lead into it. */
export function openTarget(to: string, navigate: (path: string) => void, editor?: string) {
  const ui = useUi.getState();
  if (to.startsWith("/")) navigate(to);
  else if (to.startsWith("publish:")) {
    const [tab, section] = to.slice("publish:".length).split(":") as [PublishTab, string | undefined];
    ui.setPublish(tab);
    requestAnimationFrame(() => { showTab(tab); if (section) void unfold(tab, section); }); // once it is the selected one
  }
  else if (editor && (to === "run" || to === "tests")) navigate(`${editor}?side=${to}`);
  else if (editor && to.startsWith("node:")) navigate(`${editor}?node=${encodeURIComponent(to.slice("node:".length))}`);
  else if (to === "run" || to === "tests") ui.showSide(to);
  else if (to.startsWith("node:")) { useEditor.getState().select(to.slice("node:".length)); ui.showSide("inspect"); }
}

/** `outside`: shown on a page of its own, not over the editor. */
export function GoLive({ wfId, outside = false }: { wfId: string; outside?: boolean }) {
  const t = useT();
  const canBuild = useCan("builder");
  const navigate = useNavigate();
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: goLiveKey(wfId), // asked when the drawer opens and after a fix: it checks the model live
    queryFn: () => apiFetch<GoLiveOut>(`/workflows/${wfId}/go-live`),
  });
  const act = useMutation({
    mutationFn: (id: string) => apiFetch<GoLiveOut>(`/workflows/${wfId}/go-live/${id}/fix`, { method: "POST" }),
    onSuccess: (out) => {
      qc.setQueryData(goLiveKey(wfId), out);
      void qc.invalidateQueries({ queryKey: ["triggers", wfId] });
      void qc.invalidateQueries({ queryKey: ["notify-rules", wfId] });
      void qc.invalidateQueries({ queryKey: ["test-cases", wfId] });
    },
  });
  const fix = async (c: GoLiveCheck, f: GoLiveFix) => {
    if (f.kind === "action") act.mutate(c.id);
    else if (f.kind === "edit" && f.edit) {
      const edit = f.edit as unknown as Command | { commands: Command[] };
      useEditor.getState().dispatch("commands" in edit ? edit.commands : [edit]); // undo takes it back, like any change
      await useEditor.getState().flush();
      void qc.invalidateQueries({ queryKey: goLiveKey(wfId) });
    } else if (f.to) openTarget(f.to, navigate, outside ? `/workflows/${wfId}` : undefined);
  };
  const data = list.data;
  const left = data ? data.checks.filter((c) => c.status === "todo" || c.status === "warn") : [];
  // one main button: the first thing left to do. It stood on the last one (what starts it) while the steps before were open
  const next = data?.checks.find((c) => c.fix && c.status === "todo")?.id;
  return (
    <details className="go-live" data-testid="go-live" open={!data || left.length > 0}>
      <summary>
        <b>{t("goLive.title")}</b>{" "}
        {data && (!data.ready
          ? <span className="muted small" data-testid="go-live-left">{t("goLive.left", { done: data.done, total: data.total, left: left.length })}</span>
          : left.length > 0
            ? <span className="warn-text small" data-testid="go-live-look">{t("goLive.readyLook", { n: left.length })}</span>
            : <span className="ok-text small" data-testid="go-live-ready">{t("goLive.ready")}</span>)}
        {list.isPending && <span className="muted small" role="status">{t("goLive.checking")}</span>}
      </summary>
      {list.isError && <p className="error-text small" role="alert">{t("goLive.failed", { why: (list.error as Error).message })}</p>}
      {data && (
        <ul className="go-live-checks">
          {data.checks.map((c) => (
            <li key={c.id} className={`go-live-${c.status}`} data-testid={`go-live-${c.id}`}>
              <span className="go-live-mark" aria-label={MARK[c.status] ? t(MARK[c.status].word) : c.status}>{MARK[c.status]?.icon ?? "?"}</span>
              <div className="stack">
                <b className="small">{c.title}</b>
                <span className="muted small">{c.why}</span>
              </div>
              {c.fix && c.status !== "ok" && (
                <button type="button" className={`small${c.id === next ? " primary" : ""}`}
                  disabled={(c.fix.kind !== "open" && !canBuild) || act.isPending} data-testid={`go-live-fix-${c.id}`}
                  title={c.fix.kind !== "open" && !canBuild ? t("common.needsBuilder") : undefined}
                  onClick={() => void fix(c, c.fix!)}>{c.fix.label}</button>
              )}
            </li>
          ))}
        </ul>
      )}
      {act.error && <p className="error-text small" role="alert">{t("goLive.fixFailed", { why: (act.error as Error).message })}</p>}
      {data && (
        <button type="button" className="link small" onClick={() => void list.refetch()} disabled={list.isFetching}>
          {list.isFetching ? t("goLive.checking") : t("goLive.again")}</button>
      )}
    </details>
  );
}
