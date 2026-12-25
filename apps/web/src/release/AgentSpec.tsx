/** Open Agent Spec (S16): download this workflow as an Agent Spec flow (importing one: Import.tsx, S31). */
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { AgentSpecExport as ExportOut } from "../api/generated";
import { useT } from "../i18n";


function save(doc: unknown, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** A file name from a workflow name: "Ticket triage" -> "ticket-triage.agentspec.json". */
export function specFileName(name: string): string {
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return `${base || "workflow"}.agentspec.json`;
}

export function AgentSpecExport({ wfId, name }: { wfId: string; name: string }) {
  const t = useT();
  const [report, setReport] = useState<string[] | null>(null);
  const run = useMutation({
    mutationFn: () => apiFetch<ExportOut>(`/workflows/${wfId}/agent-spec`),
    onSuccess: (out) => { save(out.spec, specFileName(name)); setReport(out.report); },
  });
  return (
    <div className="small" data-testid="agentspec-export">
      <button type="button" className="link" onClick={() => run.mutate()} disabled={run.isPending}
        title={t("agentspec.hint")}>
        {t("agentspec.download")}</button>
      {run.error && <p className="error-text" role="alert">{(run.error as Error).message}</p>}
      {report && (
        <div className="notes" data-testid="agentspec-report">
          {report.length === 0
            ? <p className="muted">{t("agentspec.complete")}</p>
            : <><p className="muted">{t("agentspec.report")}</p>
              <ul>{report.map((r) => <li key={r}>{r}</li>)}</ul></>}
        </div>
      )}
    </div>
  );
}
