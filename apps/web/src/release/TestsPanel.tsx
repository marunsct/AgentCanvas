/** Saved test cases (M6-T9): list, run against the draft, see which assertion failed; and (HELP-10) a new one from an
 * input typed in the workflow's input form, the same form as the Run tab's. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { CaseResult, TestCaseIn, TestCaseOut, TestRunOut, VersionOut } from "../api/generated";
import { useCan } from "../api/session";
import { useEditor } from "../editor/store";
import type { WF } from "../ir/model";
import { InputModeToggle, useInputForm } from "../run/InputForm";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { useSubmitOnce } from "../ui/useSubmitOnce";

export function TestsPanel() {
  const wf = useEditor((s) => s.wf);
  const canBuild = useCan("builder"); // running, recording and deleting need a builder: a viewer only reads the cases
  const qc = useQueryClient();
  const key = ["test-cases", wf?.id];
  const cases = useQuery({ queryKey: key, enabled: Boolean(wf), queryFn: () => apiFetch<TestCaseOut[]>(`/workflows/${wf!.id}/test-cases`) });
  const versions = useQuery({
    queryKey: ["versions", wf?.id], enabled: Boolean(wf) && canBuild, queryFn: () => apiFetch<VersionOut[]>(`/workflows/${wf!.id}/versions`),
  });
  const [version, setVersion] = useState(""); // what the tests run: a saved version, or the draft
  const run = useMutation({
    mutationFn: async () => {
      await useEditor.getState().flush();
      return apiFetch<TestRunOut>(`/workflows/${wf!.id}/test-cases/run`, { method: "POST", json: version ? { version } : {} });
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: key }),
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiFetch(`/workflows/${wf!.id}/test-cases/${id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: key }),
  });
  const [runId, setRunId] = useState("");
  const record = useMutation({
    mutationFn: () => apiFetch(`/runs/${runId.trim()}/test-case`, { method: "POST", json: { name: `recorded ${runId.trim().slice(-6)}`, workflow_id: wf!.id } }),
    onSuccess: () => { setRunId(""); void qc.invalidateQueries({ queryKey: key }); },
  });
  const recordOnce = useSubmitOnce(async () => { if (runId.trim()) await record.mutateAsync(); });
  if (!wf) return null;
  const list = cases.data ?? [];
  return (
    <div className="panel-body tests-panel">
      <h3>Test cases</h3>
      <div className="row gap">
        {canBuild && (
          <button type="button" className="primary" disabled={list.length === 0 || run.isPending} onClick={() => run.mutate()}>
            {run.isPending ? "Running…" : "▶ Run tests"}
          </button>
        )}
        {canBuild && (versions.data ?? []).length > 0 && (
          <select aria-label="run the tests against" value={version} onChange={(e) => { setVersion(e.target.value); run.reset(); }}>
            <option value="">the draft</option>
            {versions.data!.map((v) => <option key={v.id} value={v.id}>v{v.semver}</option>)}
          </select>
        )}
        {run.data && (
          <span className={`badge ${run.data.failed ? "err" : "ok"}`} data-testid="test-summary">
            {run.data.passed} passed · {run.data.failed} failed
          </span>
        )}
      </div>
      {run.error && <p className="error-text">{(run.error as Error).message}</p>}
      <QueryStatus q={cases} what="test cases" />
      {cases.isSuccess && list.length === 0 && (
        <p className="muted">{canBuild ? "Run the workflow, then “Save as test case” in the Run tab." : "No test cases yet."}</p>
      )}
      {canBuild && (
        <form className="row gap" {...recordOnce}>
          <input placeholder="run_… (e.g. a production run)" value={runId} onChange={(e) => setRunId(e.target.value)} aria-label="record run id" />
          <button type="submit" className="small">Record as test</button>
        </form>
      )}
      {record.error && <p className="error-text small">{(record.error as Error).message}</p>}
      {canBuild && <NewTestCase wf={wf} onAdded={() => void qc.invalidateQueries({ queryKey: key })} />}
      <ul className="case-list">
        {list.map((c) => (
          <CaseRow key={c.id} c={c} onDelete={!canBuild ? undefined : async () => {
            if (await confirmDialog({ title: `Delete the test case ${c.name}?`, confirm: "Delete", danger: true })) remove.mutate(c.id);
          }} />
        ))}
      </ul>
      {remove.error && <p className="error-text small" role="alert">{(remove.error as Error).message}</p>}
    </div>
  );
}

function CaseRow({ c, onDelete }: { c: TestCaseOut; onDelete?: () => void }) {
  const r = c.last_result as CaseResult | null | undefined;
  return (
    <li data-testid={`case-${c.name}`}>
      <div className="row gap">
        <span className={`badge ${r ? (r.passed ? "ok" : "err") : ""}`}>{r ? (r.passed ? "pass" : "fail") : "not run"}</span>
        <b>{c.name}</b>
        <span className="spacer" />
        {onDelete && <button type="button" className="link small" aria-label={`delete test ${c.name}`} onClick={onDelete}>✕</button>}
      </div>
      {r && !r.passed && <ul className="failures">{(r.failures ?? []).map((f, i) => <li key={i} className="error-text small">{f}</li>)}</ul>}
    </li>
  );
}

const OUTCOMES: { status: NonNullable<NonNullable<TestCaseIn["expect"]>["status"]>; label: string }[] = [
  { status: "success", label: "finishes" }, { status: "interrupted", label: "stops to ask a person" }, { status: "error", label: "fails" },
];

/** A test case from an input typed here: "this input must finish" (or stop for a person, or fail). */
function NewTestCase({ wf, onAdded }: { wf: WF; onAdded: () => void }) {
  const [json, setJson] = useState(false);
  const [name, setName] = useState("");
  const [status, setStatus] = useState<(typeof OUTCOMES)[number]["status"]>("success");
  const form = useInputForm(wf, { json, id: "case", label: "test case input" });
  const add = useMutation({
    mutationFn: (body: TestCaseIn) => apiFetch(`/workflows/${wf.id}/test-cases`, { method: "POST", json: body }),
    onSuccess: (_, body) => { toast(`Test case “${body.name}” added`); setName(""); onAdded(); },
  });
  const blocker = !name.trim() ? "Give the test case a name" : form.problem;
  return (
    <details className="new-test-case" data-testid="new-test-case">
      <summary className="small">+ New test case from an input</summary>
      <label className="small">Name <input value={name} onChange={(e) => setName(e.target.value)} aria-label="test case name" /></label>
      <InputModeToggle json={json} onChange={setJson} label="test case input as" />
      {form.view}
      <label className="small">The run must{" "}
        <select aria-label="what the run must do" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
          {OUTCOMES.map((o) => <option key={o.status} value={o.status}>{o.label}</option>)}
        </select>
      </label>
      <button type="button" className="small" disabled={Boolean(blocker) || add.isPending} title={blocker ?? undefined}
        onClick={() => form.input && add.mutate({ name: name.trim(), input: form.input, expect: { status } })}>
        {add.isPending ? "Adding…" : "Add test case"}
      </button>
      {add.error && <p className="error-text small" role="alert">{(add.error as Error).message}</p>}
    </details>
  );
}
