/** Outcome wizards (HELP-8): pick a job (answer a support inbox, answer from our documents, a morning report…),
 * answer a few plain questions with pickers (a channel or folder is chosen from the app itself), and get a workflow
 * that does it: its trigger (switched off until you go live), who hears when it fails, a saved sample test. Then try
 * the sample and land on the Go-live checklist. No JSON, no templates to write. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { API_BASE, apiFetch } from "../../api/client";
import type { ActionConnectionOut, KnowledgeBaseOut, QuestionOut as RecipeQuestion, RecipeApplied, RecipeOut, TestRunOut } from "../../api/generated";
import { PROJECT_ID } from "../../api/queries";
import { useCan, useCanOrg, useMe } from "../../api/session";
import { rich, useT } from "../../i18n";
import { ACTION_CONNECTIONS, useActionConnections } from "../../inspector/ActionFields";
import { CopyText } from "../../release/CopyText";
import { ConnectionForm, type Draft, EMPTY, type Kind, kindDefaults, kindLabel, toBody as connectionBody } from "../../settings/ActionConnections";
import { useBusinessConnectors } from "../../settings/businessConnectors";
import { fromAddress, OptionPicker, type Picking } from "../../settings/OptionPicker";
import { useTables } from "../../tables/tables";
import { PageHeader } from "../../ui/PageHeader";
import { QueryStatus } from "../../ui/QueryStatus";
import { ShownOnce } from "../../ui/ShownOnce";
import { SampleOutcome } from "./SampleOutcome";
import { type Answers, asked, browserZone, fullUrl, initial, itemOf, missing, ready, suggested, toBody } from "./answers";

export function useRecipes() {
  return useQuery({ queryKey: ["recipes"], queryFn: () => apiFetch<RecipeOut[]>("/recipes"), staleTime: 60_000 });
}

export function WizardsPage() {
  const t = useT();
  const { key } = useParams();
  const canBuild = useCan("builder");
  const recipes = useRecipes();
  const recipe = recipes.data?.find((r) => r.key === key);
  return (
    <div className="page wizards">
      <PageHeader title={recipe ? recipe.title : t("nav.wizards")}
        crumbs={recipe ? [{ label: t("nav.wizards"), to: "/wizards" }] : undefined}
        description={recipe ? recipe.outcome : t("wizard.intro")} />
      {!canBuild && <p className="muted" data-testid="wizard-read-only">{t("wizard.readOnly")}</p>}
      <QueryStatus q={recipes} what={t("wizard.what")} />
      {recipes.data && !key && <WizardCards recipes={recipes.data} />}
      {recipes.data && key && !recipe && <p className="error-text">{rich("wizard.unknown", { key, link: <Link to="/wizards">{t("wizard.seeAll")}</Link> })}</p>}
      {recipe && canBuild && <Wizard recipe={recipe} />}
    </div>
  );
}

export function WizardCards({ recipes }: { recipes: RecipeOut[] }) {
  const t = useT();
  return (
    <ul className="cards" data-testid="wizard-cards">
      {recipes.map((r) => (
        <li key={r.key}>
          <Link to={`/wizards/${r.key}`} className="card" data-testid={`wizard-${r.key}`}>
            <b>{r.title}</b>
            <span className="muted">{r.outcome}</span>
            <small>{t("wizard.questions", { n: r.questions.filter((q) => asked(q, initial(r.questions, ""))).length })}</small>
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
  const t = useT();
  const email = useMe((s) => s.me.email);
  const qc = useQueryClient();
  const apps = useBusinessConnectors().data?.connectors;
  const [given, setGiven] = useState<Answers>({});
  const answers = { ...initial(recipe.questions, email), ...suggested(recipe.questions, apps ?? []), ...given };
  const [key] = useState(newKey); // one per filled-in wizard: a retry or a double click makes nothing twice
  const set = (id: string, v: string) => setGiven((a) => ({ ...a, [id]: v }));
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
      {(recipe.apps ?? []).map((id) => <AppReady key={id} connector={id} needed />)}
      <ol className="wizard-questions stack gap">
        {shown.map((q) => (
          <li key={q.id} className="settings-card" data-testid={`question-${q.id}`}>
            <Question q={q} value={answers[q.id] ?? ""} onChange={(v) => set(q.id, v)} />
          </li>
        ))}
      </ol>
      <section className="muted small" aria-label={t("wizard.makesLabel")}>
        {rich("wizard.makes", { label: <b>{t("wizard.makesIt")}</b>, list: recipe.makes.join("; ") })}
      </section>
      <div className="row gap">
        <button type="submit" className="primary" disabled={Boolean(lacking) || apply.isPending} data-testid="wizard-create">
          {apply.isPending ? t("wizard.creating") : t("wizard.create")}</button>
        {lacking && <span className="muted small" data-testid="wizard-missing">{t("wizard.answerFirst", { question: lacking.label })}</span>}
        <Link to="/wizards" className="small">{t("wizard.pickAnother")}</Link>
      </div>
      {apply.error && <p className="error-text" role="alert">{t("wizard.failed", { why: (apply.error as Error).message })}</p>}
    </form>
  );
}

const MAIL_EXAMPLE = "name@example.com, another@example.com";

function Question({ q, value, onChange }: { q: RecipeQuestion; value: string; onChange: (v: string) => void }) {
  const t = useT();
  const id = `wizard-${q.id}`;
  const help = q.help ? <p className="muted small" id={`${id}-help`}>{q.help}</p> : null;
  const optional = q.required === false ? <span className="muted small">{t("wizard.optional")}</span> : null;
  if (q.kind === "choice") {
    const chosenApp = q.options?.find((o) => o.value === value)?.connector;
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
        {chosenApp && <AppReady connector={chosenApp} />}
      </fieldset>
    );
  }
  const label = <label htmlFor={id}><b>{q.label}</b>{optional}</label>;
  let control;
  if (q.kind === "connection") return <ConnectionQuestion q={q} value={value} onChange={onChange} label={label} help={help} id={id} />;
  if (q.kind === "item") return <ItemQuestion q={q} value={value} onChange={onChange} help={help} id={id} />;
  if (q.kind === "knowledge_base") return <KnowledgeQuestion value={value} onChange={onChange} label={label} help={help} id={id} />;
  if (q.kind === "table") return <TableQuestion value={value} onChange={onChange} label={label} help={help} id={id} />;
  if (q.kind === "time") control = <input id={id} type="time" value={value} onChange={(e) => onChange(e.target.value)} />;
  else if (q.kind === "timezone") control = <TimeZone id={id} value={value} onChange={onChange} />;
  else if (q.kind === "text" && q.long) {
    control = <textarea id={id} rows={3} maxLength={q.max_length ?? 200} value={value} onChange={(e) => onChange(e.target.value)} />;
  } else {
    const many = q.kind === "emails" || q.kind === "members";
    control = (
      <input id={id} type="text" maxLength={many ? 4000 : q.max_length ?? 200} value={value} onChange={(e) => onChange(e.target.value)}
        placeholder={many ? MAIL_EXAMPLE : q.placeholder || undefined} autoComplete={many ? "email" : "off"} />
    );
  }
  return <div className="stack">{label}{control}{help}</div>;
}

/** Whether an app a job works through can be used, and what to do when it cannot: an admin sets it up in Settings,
 * others see whom to ask. The job can be set up before that; its Go-live checklist keeps saying it. */
function AppReady({ connector, needed }: { connector: string; needed?: boolean }) {
  const t = useT();
  const admin = useCanOrg("admin");
  const list = useBusinessConnectors();
  const app = list.data?.connectors.find((c) => c.id === connector);
  if (!list.data) return null;
  const name = app?.title ?? connector;
  if (ready(app)) return <p className="small ok-text" data-testid={`app-${connector}`}>{t("wizard.app.ready", { app: name })}</p>;
  const ask = list.data.ask ?? [];
  return (
    <div className="notes small" role="note" data-testid={`app-${connector}`}>
      {!app?.org.enabled ? t("wizard.app.off", { app: name })
        : app.connection.service === "reconnect" ? t("wizard.app.reconnect", { app: name }) : t("wizard.app.missing", { app: name })}{" "}
      {admin ? <Link to="/settings/connectors">{t("wizard.app.setUp", { app: name })}</Link>
        : ask.length ? t("wizard.app.ask", { who: ask.join(", ") }) : t("wizard.app.askAdmin")}{" "}
      {needed ? t("wizard.app.goOnNeeded") : t("wizard.app.goOn")}
    </div>
  );
}

const idName = (field: string) => field.replace(/_/g, " ").replace(/\bid\b/, "ID");

/** A channel or folder in an app: chosen from a list the app gives, or its id or web address typed. */
function ItemQuestion({ q, value, onChange, help, id }: {
  q: RecipeQuestion; value: string; onChange: (v: string) => void; help: React.ReactNode; id: string;
}) {
  const t = useT();
  const item = itemOf(value);
  const fields = q.fields ?? [];
  const main = q.field ?? "";
  const picking = (q.picking ?? {}) as Picking;
  const addresses = q.addresses ?? {};
  const type = (f: string, text: string) => {
    // the name, and what the picker found with it (a workbook's drive), belonged to what was chosen before
    const rest = Object.fromEntries(Object.entries(item).filter(([k]) => fields.includes(k)));
    onChange(JSON.stringify({ ...rest, [f]: fromAddress(text, { address: addresses[f] }) }));
  };
  return (
    <fieldset className="stack">
      <legend><b>{q.label}</b></legend>
      {item.label && <span data-testid={`chosen-${q.id}`}>{item.label}</span>}
      <OptionPicker connector={q.connector ?? ""} owner={q.owner ?? ""} field={main} picking={picking} values={item} identity="auto"
        onPick={(patch, o) => onChange(JSON.stringify({ ...item, ...patch, label: o.label }))} />
      {fields.map((f) => (
        <label key={f} className="stack small" htmlFor={`${id}-${f}`}>
          <span className="muted">{addresses[f] ? t("wizard.item.typedOrPasted", { field: idName(f) }) : t("wizard.item.typed", { field: idName(f) })}</span>
          <input id={`${id}-${f}`} type="text" value={item[f] ?? ""} maxLength={1000} autoComplete="off" onChange={(e) => type(f, e.target.value)} />
        </label>
      ))}
      {help}
    </fieldset>
  );
}

function TimeZone({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  const zones = (Intl as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? [];
  if (!zones.length) return <input id={id} value={value} onChange={(e) => onChange(e.target.value)} placeholder={browserZone()} />;
  const all = zones.includes(value) || !value ? zones : [value, ...zones];
  return (
    <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      {/* i18n-ignore: a time zone's name */}
      {!zones.includes("UTC") && <option value="UTC">UTC</option>}
      {all.map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
    </select>
  );
}

function ConnectionQuestion({ q, value, onChange, label, help, id }: {
  q: RecipeQuestion; value: string; onChange: (v: string) => void; label: React.ReactNode; help: React.ReactNode; id: string;
}) {
  const t = useT();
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
          <option value="">{q.required === false ? t("wizard.none") : fits.length ? t("wizard.choose") : t("wizard.noneYetAdd")}</option>
          {fits.map((c) => <option key={c.id} value={c.id}>{c.status === "failed" ? t("wizard.optionFailed", { name: c.name, kind: kindLabel(c) }) : t("wizard.option", { name: c.name, kind: kindLabel(c) })}</option>)}
        </select>
        {!draft && <button type="button" className="small" onClick={() => setDraft({ ...EMPTY, ...kindDefaults(kinds[0] ?? "smtp") })}>{t("wizard.addNew")}</button>}
      </div>
      {help}
      {draft && (
        <div className="notes" data-testid={`new-connection-${q.id}`}>
          <ConnectionForm draft={draft} setDraft={setDraft} editing={null} pending={add.isPending} kinds={kinds}
            onSave={() => add.mutate(draft)} onCancel={() => setDraft(null)} />
          {add.error && <p className="error-text small" role="alert">{t("wizard.addFailed", { why: (add.error as Error).message })}</p>}
        </div>
      )}
    </div>
  );
}

function KnowledgeQuestion({ value, onChange, label, help, id }: {
  value: string; onChange: (v: string) => void; label: React.ReactNode; help: React.ReactNode; id: string;
}) {
  const t = useT();
  const kbs = useQuery({
    queryKey: ["knowledge", PROJECT_ID],
    queryFn: () => apiFetch<KnowledgeBaseOut[]>(`/projects/${PROJECT_ID}/knowledge`),
  });
  return (
    <div className="stack">
      {label}
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{kbs.data?.length ? t("wizard.choose") : t("wizard.noneYet")}</option>
        {(kbs.data ?? []).map((kb) => <option key={kb.id} value={kb.name}>{kb.name}</option>)}
      </select>
      {kbs.data && kbs.data.length === 0 && (
        <p className="small warn-text" data-testid="no-knowledge">{rich("wizard.noDocuments", { link: <Link to="/knowledge">{t("wizard.knowledgePage")}</Link> })}</p>
      )}
      {help}
    </div>
  );
}

/** A table of the project (Tables page): its newest rows are what the job works on. */
function TableQuestion({ value, onChange, label, help, id }: {
  value: string; onChange: (v: string) => void; label: React.ReactNode; help: React.ReactNode; id: string;
}) {
  const t = useT();
  const tables = useTables();
  return (
    <div className="stack">
      {label}
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{tables.data?.length ? t("wizard.choose") : t("wizard.noneYet")}</option>
        {(tables.data ?? []).map((x) => <option key={x.id} value={x.name}>{t("wizard.table.option", { name: x.name, rows: x.rows })}</option>)}
      </select>
      {tables.data?.length === 0 && (
        <p className="small warn-text" data-testid="no-tables">{rich("wizard.table.none", { link: <Link to="/tables">{t("nav.tables")}</Link> })}</p>
      )}
      {help}
    </div>
  );
}

/** What was made, what to keep (a form's link, a secret address shown once), the sample tried, and the way on. */
function Done({ recipe, out }: { recipe: RecipeOut; out: RecipeApplied }) {
  const t = useT();
  const admin = useCanOrg("admin");
  const navigate = useNavigate();
  const sample = useMutation({
    mutationFn: () => apiFetch<TestRunOut>(`/workflows/${out.workflow_id}/test-cases/run`, { method: "POST", json: { ids: [out.test_id], outcome: true } }),
  });
  const result = sample.data?.results[0];
  const trigger = out.trigger;
  return (
    <section className="stack gap" data-testid="wizard-done">
      <div className="settings-card">
        <h2>{t("wizard.done.title", { name: out.name })}</h2>
        <ul>{out.made.map((m) => <li key={m}>{m[0].toUpperCase() + m.slice(1)}</li>)}</ul>
        {!!out.skipped?.length && <ul className="warn-text small" data-testid="wizard-skipped">{out.skipped.map((s) => <li key={s}>{t("wizard.done.skipped", { what: s })}</li>)}</ul>}
        {trigger?.form_url && (
          <p className="small" data-testid="wizard-form-link">{t("wizard.done.form")}{" "}
            <CopyText text={fullUrl(trigger.form_url, location.origin, API_BASE)} label={t("wizard.done.copyLink")} /></p>
        )}
        {trigger?.secret_url && (
          <ShownOnce value={fullUrl(trigger.secret_url, location.origin, API_BASE)} label={t("wizard.done.copyAddress")} testId="wizard-secret-url">
            {t("wizard.done.secret")}
          </ShownOnce>
        )}
        {trigger?.url && <p className="small">{rich("wizard.done.mail", { url: <code>{fullUrl(trigger.url, location.origin, API_BASE)}</code> })}</p>}
        {recipe.notes.map((n) => <p key={n} className="muted small">{n}</p>)}
      </div>
      {!!out.waiting?.length && (
        <div className="settings-card" data-testid="wizard-waiting">
          <h3>{t("wizard.waiting.title")}</h3>
          <ul>{out.waiting.map((w) => <li key={w.connector}>{w.detail}</li>)}</ul>
          <p className="small">{admin ? <Link to="/settings/connectors">{t("wizard.waiting.setUp")}</Link>
            : out.ask?.length ? t("wizard.app.ask", { who: out.ask.join(", ") }) : t("wizard.app.askAdmin")}</p>
          <p className="muted small">{t("wizard.waiting.later")}</p>
        </div>
      )}
      {out.test_id && (
        <div className="settings-card">
          <h3>{t("wizard.sample.title")}</h3>
          <p className="muted small">{t("wizard.sample.how")}</p>
          <button type="button" disabled={sample.isPending} onClick={() => sample.mutate()} data-testid="wizard-sample">
            {sample.isPending ? t("wizard.sample.running") : result ? t("wizard.sample.again") : t("wizard.sample.try")}</button>
          {result?.outcome && result.passed && <SampleOutcome outcome={result.outcome} />}
          {result && !(result.passed && result.outcome?.stopped) && (result.passed // stopped: what it would do says why
            ? <p className="ok-text" role="status" data-testid="wizard-sample-ok">{result.status === "interrupted" ? t("wizard.sample.okWaits") : t("wizard.sample.ok")}</p>
            : <p className="error-text" role="alert" data-testid="wizard-sample-failed">{t("wizard.sample.notYet", { why: (result.failures ?? []).join("; ") })}</p>)}
          {sample.error && <p className="error-text" role="alert">{t("wizard.sample.failed", { why: (sample.error as Error).message })}</p>}
        </div>
      )}
      <div className="row gap">
        <button type="button" className="primary" data-testid="wizard-go-live" onClick={() => navigate(`/workflows/${out.workflow_id}/go-live`)}>
          {t("wizard.goLive")}</button>
        <Link to={`/workflows/${out.workflow_id}`}>{t("wizard.openWorkflow")}</Link>
      </div>
    </section>
  );
}
