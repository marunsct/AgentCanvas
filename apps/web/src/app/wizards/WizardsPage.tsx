/** Outcome wizards (HELP-8): pick a job (answer a support inbox, answer from our documents, a morning report,
 * approve requests, handle form submissions), answer three to five plain questions with pickers, and get a workflow
 * that does it: its trigger (switched off until you go live), who hears when it fails, a saved sample test. Then try
 * the sample and land on the Go-live checklist. No JSON, no templates to write. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { API_BASE, apiFetch } from "../../api/client";
import type { ActionConnectionOut, KnowledgeBaseOut, RecipeApplied, RecipeOut, RecipeQuestion, TestRunOut } from "../../api/generated";
import { PROJECT_ID } from "../../api/queries";
import { useCan, useMe } from "../../api/session";
import { ACTION_CONNECTIONS, useActionConnections } from "../../inspector/ActionFields";
import { CopyText } from "../../release/CopyText";
import { ConnectionForm, type Draft, EMPTY, type Kind, kindDefaults, toBody as connectionBody } from "../../settings/ActionConnections";
import { PageHeader } from "../../ui/PageHeader";
import { QueryStatus } from "../../ui/QueryStatus";
import { SampleOutcome } from "./SampleOutcome";
import { type Answers, asked, browserZone, fullUrl, initial, missing, toBody } from "./answers";

export function useRecipes() {
  return useQuery({ queryKey: ["recipes"], queryFn: () => apiFetch<RecipeOut[]>("/recipes"), staleTime: 60_000 });
}

export function WizardsPage() {
  const { key } = useParams();
  const canBuild = useCan("builder");
  const recipes = useRecipes();
  const recipe = recipes.data?.find((r) => r.key === key);
  return (
    <div className="page wizards">
      <PageHeader title={recipe ? recipe.title : "Set up a job"}
        crumbs={recipe ? [{ label: "Set up a job", to: "/wizards" }] : undefined}
        description={recipe ? recipe.outcome : "Pick what you want done, answer a few questions, and it is set up for you: what starts it, who hears when it fails, and a test. You go live from a checklist."} />
      {!canBuild && <p className="muted" data-testid="wizard-read-only">Your role can look, but setting up a job needs a builder.</p>}
      <QueryStatus q={recipes} what="the wizards" />
      {recipes.data && !key && <WizardCards recipes={recipes.data} />}
      {recipes.data && key && !recipe && <p className="error-text">There is no wizard “{key}”. <Link to="/wizards">See them all</Link></p>}
      {recipe && canBuild && <Wizard recipe={recipe} />}
    </div>
  );
}

export function WizardCards({ recipes }: { recipes: RecipeOut[] }) {
  return (
    <ul className="cards" data-testid="wizard-cards">
      {recipes.map((r) => (
        <li key={r.key}>
          <Link to={`/wizards/${r.key}`} className="card" data-testid={`wizard-${r.key}`}>
            <b>{r.title}</b>
            <span className="muted">{r.outcome}</span>
            <small>{r.questions.length} questions</small>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function newKey(): string {
  return globalThis.crypto?.randomUUID?.() ?? `wiz-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function Wizard({ recipe }: { recipe: RecipeOut }) {
  const email = useMe((s) => s.me.email);
  const qc = useQueryClient();
  const [answers, setAnswers] = useState<Answers>(() => initial(recipe.questions, email));
  const [key] = useState(newKey); // one per filled-in wizard: a retry or a double click makes nothing twice
  const set = (id: string, v: string) => setAnswers((a) => ({ ...a, [id]: v }));
  const apply = useMutation({
    mutationFn: () => apiFetch<RecipeApplied>(`/projects/${PROJECT_ID}/recipes/${recipe.key}/apply`, {
      method: "POST", json: { answers: toBody(recipe.questions, answers) }, headers: { "Idempotency-Key": key },
    }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["workflows"] }),
  });
  if (apply.data) return <Done recipe={recipe} out={apply.data} />;
  const shown = recipe.questions.filter((q) => asked(q, answers));
  const lacking = missing(recipe.questions, answers);
  return (
    <form className="wizard stack gap" data-testid="wizard-form" onSubmit={(e) => { e.preventDefault(); if (!lacking) apply.mutate(); }}>
      <ol className="wizard-questions stack gap">
        {shown.map((q) => (
          <li key={q.id} className="settings-card" data-testid={`question-${q.id}`}>
            <Question q={q} value={answers[q.id] ?? ""} onChange={(v) => set(q.id, v)} />
          </li>
        ))}
      </ol>
      <section className="muted small" aria-label="what it makes">
        <b>It makes:</b> {recipe.makes.join("; ")}.
      </section>
      <div className="row gap">
        <button type="submit" className="primary" disabled={Boolean(lacking) || apply.isPending} data-testid="wizard-create">
          {apply.isPending ? "Setting it up…" : "Set it up"}</button>
        {lacking && <span className="muted small" data-testid="wizard-missing">Answer “{lacking.label}” first.</span>}
        <Link to="/wizards" className="small">Pick another job</Link>
      </div>
      {apply.error && <p className="error-text" role="alert">Could not set it up: {(apply.error as Error).message}</p>}
    </form>
  );
}

function Question({ q, value, onChange }: { q: RecipeQuestion; value: string; onChange: (v: string) => void }) {
  const id = `wizard-${q.id}`;
  const help = q.help ? <p className="muted small" id={`${id}-help`}>{q.help}</p> : null;
  const optional = q.required === false ? <span className="muted small"> (optional)</span> : null;
  if (q.kind === "choice") {
    return (
      <fieldset className="stack">
        <legend><b>{q.label}</b></legend>
        {(q.options ?? []).map((o) => (
          <label key={o.value} className="row gap">
            <input type="radio" name={id} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} />
            <span>{o.label}{o.help ? <span className="muted small"> — {o.help}</span> : null}</span>
          </label>
        ))}
        {help}
      </fieldset>
    );
  }
  const label = <label htmlFor={id}><b>{q.label}</b>{optional}</label>;
  let control;
  if (q.kind === "connection") return <ConnectionQuestion q={q} value={value} onChange={onChange} label={label} help={help} id={id} />;
  if (q.kind === "knowledge_base") return <KnowledgeQuestion value={value} onChange={onChange} label={label} help={help} id={id} />;
  if (q.kind === "time") control = <input id={id} type="time" value={value} onChange={(e) => onChange(e.target.value)} />;
  else if (q.kind === "timezone") control = <TimeZone id={id} value={value} onChange={onChange} />;
  else if (q.kind === "text" && q.long) {
    control = <textarea id={id} rows={3} maxLength={q.max_length ?? 200} value={value} onChange={(e) => onChange(e.target.value)} />;
  } else {
    const many = q.kind === "emails" || q.kind === "members";
    control = (
      <input id={id} type="text" maxLength={many ? 4000 : q.max_length ?? 200} value={value} onChange={(e) => onChange(e.target.value)}
        placeholder={many ? "name@example.com, another@example.com" : q.placeholder || undefined} autoComplete={many ? "email" : "off"} />
    );
  }
  return <div className="stack">{label}{control}{help}</div>;
}

function TimeZone({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  const zones = (Intl as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? [];
  if (!zones.length) return <input id={id} value={value} onChange={(e) => onChange(e.target.value)} placeholder={browserZone()} />;
  const all = zones.includes(value) || !value ? zones : [value, ...zones];
  return (
    <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      {!zones.includes("UTC") && <option value="UTC">UTC</option>}
      {all.map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
    </select>
  );
}

function ConnectionQuestion({ q, value, onChange, label, help, id }: {
  q: RecipeQuestion; value: string; onChange: (v: string) => void; label: React.ReactNode; help: React.ReactNode; id: string;
}) {
  const qc = useQueryClient();
  const kinds = (q.connection_kinds ?? []) as Kind[];
  const list = useActionConnections();
  const fits = (list.data ?? []).filter((c) => kinds.includes(c.kind as Kind));
  const [draft, setDraft] = useState<Draft | null>(null);
  const add = useMutation({
    mutationFn: (d: Draft) => apiFetch<ActionConnectionOut>(`/projects/${PROJECT_ID}/action-connections`, { method: "POST", json: connectionBody(d) }),
    onSuccess: (c) => { setDraft(null); onChange(c.id); void qc.invalidateQueries({ queryKey: ACTION_CONNECTIONS }); },
  });
  return (
    <div className="stack">
      {label}
      <div className="row gap">
        <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">{q.required === false ? "None" : fits.length ? "Choose one…" : "None yet: add one"}</option>
          {fits.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.kind_label}){c.status === "failed" ? " — last test failed" : ""}</option>)}
        </select>
        {!draft && <button type="button" className="small" onClick={() => setDraft({ ...EMPTY, ...kindDefaults(kinds[0] ?? "smtp") })}>+ Add a new one</button>}
      </div>
      {help}
      {draft && (
        <div className="notes" data-testid={`new-connection-${q.id}`}>
          <ConnectionForm draft={draft} setDraft={setDraft} editing={null} pending={add.isPending} kinds={kinds}
            onSave={() => add.mutate(draft)} onCancel={() => setDraft(null)} />
          {add.error && <p className="error-text small" role="alert">Could not add it: {(add.error as Error).message}</p>}
        </div>
      )}
    </div>
  );
}

function KnowledgeQuestion({ value, onChange, label, help, id }: {
  value: string; onChange: (v: string) => void; label: React.ReactNode; help: React.ReactNode; id: string;
}) {
  const kbs = useQuery({
    queryKey: ["knowledge", PROJECT_ID],
    queryFn: () => apiFetch<KnowledgeBaseOut[]>(`/projects/${PROJECT_ID}/knowledge`),
  });
  return (
    <div className="stack">
      {label}
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{kbs.data?.length ? "Choose one…" : "None yet"}</option>
        {(kbs.data ?? []).map((kb) => <option key={kb.id} value={kb.name}>{kb.name}</option>)}
      </select>
      {kbs.data && kbs.data.length === 0 && (
        <p className="small warn-text" data-testid="no-knowledge">No documents yet: add them on the <Link to="/knowledge">Knowledge page</Link>, then come back.</p>
      )}
      {help}
    </div>
  );
}

/** What was made, what to keep (a form's link, a secret address shown once), the sample tried, and the way on. */
function Done({ recipe, out }: { recipe: RecipeOut; out: RecipeApplied }) {
  const navigate = useNavigate();
  const sample = useMutation({
    mutationFn: () => apiFetch<TestRunOut>(`/workflows/${out.workflow_id}/test-cases/run`, { method: "POST", json: { ids: [out.test_id], outcome: true } }),
  });
  const result = sample.data?.results[0];
  const t = out.trigger;
  return (
    <section className="stack gap" data-testid="wizard-done">
      <div className="settings-card">
        <h2>“{out.name}” is set up</h2>
        <ul>{out.made.map((m) => <li key={m}>{m[0].toUpperCase() + m.slice(1)}</li>)}</ul>
        {!!out.skipped?.length && <ul className="warn-text small" data-testid="wizard-skipped">{out.skipped.map((s) => <li key={s}>Not set up: {s}</li>)}</ul>}
        {t?.form_url && (
          <p className="small" data-testid="wizard-form-link">Its form, for when you go live: <code>{fullUrl(t.form_url, location.origin, API_BASE)}</code>{" "}
            <CopyText text={fullUrl(t.form_url, location.origin, API_BASE)} label="Copy the link" /></p>
        )}
        {t?.secret_url && (
          <p className="small key-box" data-testid="wizard-secret-url">The secret address your website or form tool posts to (shown once: copy it now):{" "}
            <code>{fullUrl(t.secret_url, location.origin, API_BASE)}</code> <CopyText text={fullUrl(t.secret_url, location.origin, API_BASE)} label="Copy the address" /></p>
        )}
        {t?.url && <p className="small">The mail service posts each e-mail to <code>{fullUrl(t.url, location.origin, API_BASE)}</code>; its signing key goes in Publish › Triggers.</p>}
        {recipe.notes.map((n) => <p key={n} className="muted small">{n}</p>)}
      </div>
      {out.test_id && (
        <div className="settings-card">
          <h3>Try it with a sample</h3>
          <p className="muted small">It runs once with a sample, using your AI model. Nothing is sent: a test run only shows what it would send.</p>
          <button type="button" disabled={sample.isPending} onClick={() => sample.mutate()} data-testid="wizard-sample">
            {sample.isPending ? "Running…" : result ? "Try again" : "Try the sample"}</button>
          {result?.outcome && result.passed && <SampleOutcome outcome={result.outcome} />}
          {result && (result.passed
            ? <p className="ok-text" role="status" data-testid="wizard-sample-ok">It worked{result.status === "interrupted" ? ": it waits for a person, as it should" : ""}.</p>
            : <p className="error-text" role="alert" data-testid="wizard-sample-failed">It did not work yet: {(result.failures ?? []).join("; ")}</p>)}
          {sample.error && <p className="error-text" role="alert">Could not run it: {(sample.error as Error).message}</p>}
        </div>
      )}
      <div className="row gap">
        <button type="button" className="primary" data-testid="wizard-go-live" onClick={() => navigate(`/workflows/${out.workflow_id}?publish=api`)}>
          Go live: open the checklist</button>
        <Link to={`/workflows/${out.workflow_id}`}>Open the workflow</Link>
      </div>
    </section>
  );
}
