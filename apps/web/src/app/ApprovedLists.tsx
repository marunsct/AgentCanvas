/** Settings › Policies: the organisation's approved models and connectors (AIQ-01). An empty list approves everything
 * of its kind. The editor flags anything else (E098, E099), publishing refuses it, and every run start checks it:
 * block refuses the run, warn lets it go on and notes it. Everyone reads them; admins change them. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { RunPolicyOut } from "../api/generated";
import { canOrg } from "../api/session";
import { QueryStatus } from "../ui/QueryStatus";
import { toast } from "../ui/dialog";

const KEY = ["run-policy"];

/** One entry a line (or comma-separated), trimmed, no blanks or repeats. */
export function entries(text: string): string[] {
  return [...new Set(text.split(/[\n,]/).map((s) => s.trim().toLowerCase()).filter(Boolean))];
}

export function ApprovedLists() {
  const qc = useQueryClient();
  const admin = canOrg("admin");
  const lists = useQuery({ queryKey: KEY, queryFn: () => apiFetch<RunPolicyOut>("/org/run-policy") });
  const [models, setModels] = useState("");
  const [connectors, setConnectors] = useState("");
  const [mode, setMode] = useState<RunPolicyOut["mode"]>("block");
  const [packages, setPackages] = useState("");
  const packagesShown = lists.data?.packages_mode === "allowlist";
  useEffect(() => {
    if (!lists.data) return;
    setModels(lists.data.models.join("\n"));
    setConnectors(lists.data.connectors.join("\n"));
    setMode(lists.data.mode);
    setPackages((lists.data.python_packages ?? []).join("\n"));
  }, [lists.data]);
  const save = useMutation({
    mutationFn: () => apiFetch<RunPolicyOut>("/org/run-policy", {
      method: "PUT",
      json: {
        models: entries(models), connectors: entries(connectors), mode,
        ...(packagesShown ? { python_packages: entries(packages) } : {}),
      },
    }),
    onSuccess: (out) => { qc.setQueryData(KEY, out); toast("Saved the approved lists"); },
  });
  return (
    <section aria-label="Approved models and connectors" data-testid="approved-lists">
      <h3>Approved models and connectors</h3>
      <p className="small muted">
        Runs may use only these. One per line; an empty list approves everything. Models: <code>provider:model</code>,
        or a prefix ending in <code>*</code> (<code>anthropic:*</code>); backup models and “Use the cheapest of” count
        too. Connectors: a gallery or business connector's id (<code>github</code>), or an app connector's host
        (<code>mcp.example.com</code>, <code>*.example.com</code>).
      </p>
      <QueryStatus q={lists} what="approved lists" />
      {lists.data && (
        <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <div className="row gap">
            <label className="grow">Models
              <textarea aria-label="approved models" rows={4} value={models} disabled={!admin}
                placeholder="every model" onChange={(e) => setModels(e.target.value)} />
            </label>
            <label className="grow">Connectors
              <textarea aria-label="approved connectors" rows={4} value={connectors} disabled={!admin}
                placeholder="every connector" onChange={(e) => setConnectors(e.target.value)} />
            </label>
          </div>
          {admin && lists.data.gallery.length > 0 && (
            <p className="small muted">Known connectors: {lists.data.gallery.join(", ")}</p>
          )}
          {packagesShown && (
            <label className="grow">Python packages
              <textarea aria-label="approved python packages" rows={4} value={packages} disabled={!admin}
                placeholder="none: no project may install packages" onChange={(e) => setPackages(e.target.value)} />
              <span className="small muted">
                What a project's <code>requirements.txt</code> may install into the sandbox: a name (any version) or
                {" "}<code>name==1.2.3</code>. Unlike the lists above, an empty list approves none.
              </span>
            </label>
          )}
          <div className="row gap">
            <select aria-label="when a run uses something not approved" value={mode} disabled={!admin}
              onChange={(e) => setMode(e.target.value as RunPolicyOut["mode"])}>
              <option value="block">Refuse the run</option><option value="warn">Let it run and note it</option>
            </select>
            {admin && <button type="submit" className="primary" disabled={save.isPending}>Save lists</button>}
          </div>
          {save.isError && <p className="error-text" role="alert">{(save.error as Error).message}</p>}
        </form>
      )}
    </section>
  );
}
