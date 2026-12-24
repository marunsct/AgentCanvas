/** The Go-live checklist (HELP-8), at the top of the Publish drawer: what is left before the workflow does its job on
 * its own (its model answers, its connections work, a sample run worked, it has a test, people approve what AI writes
 * before it goes out, a spending limit, failure alerts, published, shared, something starts it), each with why and the
 * one thing to do about it. A fix is a button that does it (turn the triggers on), an editor change you can undo (the
 * spending limit), or a link to where it is done. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { apiFetch } from "../api/client";
import type { GoLiveCheck, GoLiveFix, GoLiveOut } from "../api/generated";
import { useCan } from "../api/session";
import { useEditor } from "../editor/store";
import { type PublishTab, useUi } from "../editor/ui";
import type { Command } from "../ir/commands";

const MARK: Record<string, { icon: string; word: string }> = {
  ok: { icon: "✓", word: "done" },
  todo: { icon: "○", word: "to do" },
  warn: { icon: "!", word: "check" },
  skip: { icon: "–", word: "not needed" },
};

export const goLiveKey = (wfId: string) => ["go-live", wfId] as const;

/** Where an "open" fix goes: a page (`/settings/…`), a Publish tab (`publish:triggers`), a side tab (`run`, `tests`)
 * or a step on the canvas (`node:n_send`). */
export function openTarget(to: string, navigate: (path: string) => void) {
  const ui = useUi.getState();
  if (to.startsWith("/")) navigate(to);
  else if (to.startsWith("publish:")) ui.setPublish(to.slice("publish:".length) as PublishTab);
  else if (to === "run" || to === "tests") ui.showSide(to);
  else if (to.startsWith("node:")) { useEditor.getState().select(to.slice("node:".length)); ui.showSide("inspect"); }
}

export function GoLive({ wfId }: { wfId: string }) {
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
    } else if (f.to) openTarget(f.to, navigate);
  };
  const data = list.data;
  const left = data ? data.checks.filter((c) => c.status === "todo" || c.status === "warn") : [];
  return (
    <details className="go-live" data-testid="go-live" open={!data || !data.ready}>
      <summary>
        <b>Go live</b>{" "}
        {data && (data.ready
          ? <span className="ok-text small" data-testid="go-live-ready">Ready: it does its job on its own</span>
          : <span className="muted small" data-testid="go-live-left">{data.done} of {data.total} done · {left.length} left</span>)}
        {list.isPending && <span className="muted small" role="status">Checking…</span>}
      </summary>
      {list.isError && <p className="error-text small" role="alert">Could not check: {(list.error as Error).message}</p>}
      {data && (
        <ul className="go-live-checks">
          {data.checks.map((c) => (
            <li key={c.id} className={`go-live-${c.status}`} data-testid={`go-live-${c.id}`}>
              <span className="go-live-mark" aria-label={MARK[c.status]?.word ?? c.status}>{MARK[c.status]?.icon ?? "?"}</span>
              <div className="stack">
                <b className="small">{c.title}</b>
                <span className="muted small">{c.why}</span>
              </div>
              {c.fix && c.status !== "ok" && (
                <button type="button" className={`small${c.fix.kind === "action" ? " primary" : ""}`}
                  disabled={(c.fix.kind !== "open" && !canBuild) || act.isPending} data-testid={`go-live-fix-${c.id}`}
                  title={c.fix.kind !== "open" && !canBuild ? "needs a builder" : undefined}
                  onClick={() => void fix(c, c.fix!)}>{c.fix.label}</button>
              )}
            </li>
          ))}
        </ul>
      )}
      {act.error && <p className="error-text small" role="alert">Could not do it: {(act.error as Error).message}</p>}
      {data && (
        <button type="button" className="link small" onClick={() => void list.refetch()} disabled={list.isFetching}>
          {list.isFetching ? "Checking…" : "Check again"}</button>
      )}
    </details>
  );
}
