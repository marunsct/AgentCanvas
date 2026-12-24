/** A deployment's AI-system record (E-13): what it is for, who owns it, its risk class and the data it handles,
 * filled in here; the evidence (models, tools, approvals, evaluations, who published it) is read by the server.
 * Anyone may read it and download it for an auditor; builders fill it in. Notes are reminders, never errors. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import type { DeploymentOut, MemberOut, RecordFields, SystemRecordOut } from "../api/generated";
import { can } from "../api/session";
import { msg, t, useT } from "../i18n";

/** The form: every field of a save, filled in. */
export type RecordForm = Required<RecordFields>;
type Risk = NonNullable<RecordForm["risk_class"]>;

const RISKS: [Risk, string][] = [
  ["minimal", msg("record.risk.minimal")],
  ["limited", msg("record.risk.limited")],
  ["high", msg("record.risk.high")],
];
/** The kinds of data, as the record keeps them (English), and what they are called here. */
const CATEGORY: Record<string, string> = {
  "public information": msg("record.data.public"), "internal business data": msg("record.data.internal"),
  "customer contact details": msg("record.data.contact"), "personal data": msg("record.data.personal"),
  "special-category personal data": msg("record.data.special"), "children's data": msg("record.data.children"),
  "financial data": msg("record.data.financial"), "health data": msg("record.data.health"),
  "credentials or secrets": msg("record.data.credentials"),
};
const CATEGORIES = Object.keys(CATEGORY);
const EMPTY: RecordForm = {
  purpose: "", owner_id: null, risk_class: null, risk_rationale: "", data_categories: [], end_user_facing: null, review_date: null,
  affected_persons: "", use_period: "", complaints: "", legal_basis: "",
};
/** What the impact assessments ask besides (AIQ-11): the field, its label and its hint. */
const ASSESSMENT: [keyof RecordForm & ("affected_persons" | "use_period" | "complaints" | "legal_basis"), string, string][] = [
  ["affected_persons", msg("record.affected"), msg("record.affectedHint")],
  ["use_period", msg("record.usePeriod"), msg("record.usePeriodHint")],
  ["complaints", msg("record.complaints"), msg("record.complaintsHint")],
  ["legal_basis", msg("record.legalBasis"), msg("record.legalBasisHint")],
];

function evidence(r: SystemRecordOut): string {
  const ev = r.evaluation;
  const kinds = [ev.release_gate && t("record.evidence.gate"), ev.experiment && t("record.evidence.experiment"),
    ev.red_team && t("record.evidence.redTeam"), ev.online.length > 0 && t("record.evidence.online")].filter(Boolean);
  return kinds.length ? kinds.join(", ") : t("record.evidence.none");
}

export function SystemRecordSection({ deployment }: { deployment: DeploymentOut }) {
  const t = useT();
  const qc = useQueryClient();
  const key = ["system-record", deployment.id];
  const url = `/deployments/${deployment.id}/system-record`;
  const rec = useQuery({ queryKey: key, queryFn: () => apiFetch<SystemRecordOut>(url) });
  const members = useQuery({ queryKey: ["members"], queryFn: () => apiFetch<MemberOut[]>("/org/members"), enabled: can("builder") });
  const [form, setForm] = useState<RecordForm>(EMPTY);
  const [other, setOther] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const seeded = useRef<string | null>(null); // the deployment the form was filled from: a refetch must not wipe typing
  const seed = (r: SystemRecordOut) => {
    const { purpose, owner_id, risk_class, risk_rationale, data_categories, end_user_facing, review_date } = r.record;
    const { affected_persons, use_period, complaints, legal_basis } = r.record;
    setForm({
      purpose, owner_id, risk_class, risk_rationale, data_categories, end_user_facing, review_date,
      affected_persons: affected_persons ?? "", use_period: use_period ?? "", complaints: complaints ?? "", legal_basis: legal_basis ?? "",
    });
    setOther(data_categories.filter((c) => !CATEGORIES.includes(c)).join(", "));
  };
  useEffect(() => {
    if (!rec.data || seeded.current === deployment.id) return;
    seeded.current = deployment.id;
    seed(rec.data);
  }, [rec.data, deployment.id]);
  const save = useMutation({
    mutationFn: (body: RecordForm) => apiFetch<SystemRecordOut>(url, { method: "PUT", json: body }),
    onSuccess: (out) => {
      qc.setQueryData(key, out);
      seed(out);
      setStatus(t("record.saved"));
      void qc.invalidateQueries({ queryKey: ["share", deployment.id] }); // the AI notice's default wording may change
    },
  });
  const download = useMutation({
    mutationFn: ({ format, document = "record" }: { format: "markdown" | "html"; document?: "record" | "fria" | "dpia" }) =>
      apiDownload(
        `${url}/export?format=${format}${document === "record" ? "" : `&document=${document}`}`,
        `${document === "record" ? "system-record" : document}.${format === "html" ? "html" : "md"}`,
      ),
  });
  const set = (patch: Partial<RecordForm>) => { setForm((f) => ({ ...f, ...patch })); setStatus(null); };
  const ticked = (c: string) => form.data_categories.includes(c);
  const tick = (c: string, on: boolean) =>
    set({ data_categories: on ? [...form.data_categories, c] : form.data_categories.filter((x) => x !== c) });
  const submit = () => {
    const extra = other.split(",").map((s) => s.trim()).filter(Boolean);
    const categories = [...form.data_categories.filter((c) => CATEGORIES.includes(c)), ...extra];
    const trimmed = Object.fromEntries(ASSESSMENT.map(([k]) => [k, form[k].trim()]));
    save.mutate({ ...form, ...trimmed, purpose: form.purpose.trim(), risk_rationale: form.risk_rationale.trim(), data_categories: [...new Set(categories)] });
  };
  const id = `record-${deployment.id}`;
  const data = rec.data;
  const incidents = data?.incidents ?? [];
  const floor = data?.data_handling.minimum_days ?? 0;
  const editable = can("builder");
  const owners = (members.data ?? []).filter((m) => m.accepted !== false && !m.deactivated);
  const needsReason = form.risk_class !== null && !form.risk_rationale.trim();
  const error = (rec.error ?? save.error ?? download.error) as Error | null;
  return (
    <details className="connect share-box small" data-testid={`record-${deployment.environment}`}>
      <summary>{t("record.title", { risk: data?.record.risk_class ?? "none", notes: data?.notes.length ?? 0 })}</summary>
      <p>
        {t("record.intro")}
      </p>
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {data && (
        <>
          {data.notes.length > 0 && (
            <ul className="record-notes" aria-label={t("record.notes")} data-testid="record-notes">
              {data.notes.map((n) => <li key={n}>{n}</li>)}
            </ul>
          )}
          <p className="muted" data-testid="record-evidence">
            {t("record.evidence", {
              version: data.version.semver, models: data.models.length, services: data.subprocessors.length, tools: data.tools.length,
              approvals: data.approvals.length, ungated: data.ungated.length, evidence: evidence(data),
            })}
          </p>
          {(incidents.length > 0 || floor > 0) && (
            <p className="muted" data-testid="record-high-risk">
              {floor > 0 && `${t("record.kept", { n: floor })} `}
              {incidents.length > 0 && t("record.incidents", {
                n: incidents.length, open: incidents.filter((i) => i.status === "draft" || i.status === "open").length,
              })}
            </p>
          )}
          <fieldset disabled={!editable || save.isPending} className="record-form">
            <label htmlFor={`${id}-purpose`}>{t("record.purpose")}</label>
            <textarea id={`${id}-purpose`} value={form.purpose} maxLength={2000}
                      placeholder={t("record.purposeHint")}
                      onChange={(e) => set({ purpose: e.target.value })} />
            <label htmlFor={`${id}-owner`}>{t("record.owner")}</label>
            <select id={`${id}-owner`} value={form.owner_id ?? ""} onChange={(e) => set({ owner_id: e.target.value || null })}>
              <option value="">{t("record.noOwner")}</option>
              {form.owner_id && !owners.some((m) => m.user_id === form.owner_id) && (
                <option value={form.owner_id}>{data.record.owner_email ?? t("record.ownerLeft", { who: form.owner_id })}</option>
              )}
              {owners.map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ? `${m.display_name} (${m.email})` : m.email}</option>)}
            </select>
            <label htmlFor={`${id}-risk`}>{t("record.riskClass")}</label>
            <select id={`${id}-risk`} value={form.risk_class ?? ""} onChange={(e) => set({ risk_class: (e.target.value || null) as Risk | null })}>
              <option value="">{t("record.notClassified")}</option>
              {RISKS.map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
            </select>
            <label htmlFor={`${id}-rationale`}>{t("record.rationale")}</label>
            <textarea id={`${id}-rationale`} value={form.risk_rationale} maxLength={2000} aria-invalid={needsReason || undefined}
                      aria-describedby={needsReason ? `${id}-rationale-help` : undefined}
                      onChange={(e) => set({ risk_rationale: e.target.value })} />
            {needsReason && <p id={`${id}-rationale-help`} className="error-text">{t("record.rationaleMissing")}</p>}
            <fieldset className="record-categories">
              <legend>{t("record.data")}</legend>
              {CATEGORIES.map((c) => (
                <label key={c} className="row gap">
                  <input type="checkbox" checked={ticked(c)} onChange={(e) => tick(c, e.target.checked)} />{t(CATEGORY[c])}
                </label>
              ))}
              <label htmlFor={`${id}-other`}>{t("record.other")}</label>
              <input id={`${id}-other`} value={other} onChange={(e) => { setOther(e.target.value); setStatus(null); }} />
            </fieldset>
            <label htmlFor={`${id}-audience`}>{t("record.endUsers")}</label>
            <select id={`${id}-audience`} value={form.end_user_facing === null ? "" : String(form.end_user_facing)}
                    onChange={(e) => set({ end_user_facing: e.target.value === "" ? null : e.target.value === "true" })}>
              <option value="">{t("record.notStated")}</option>
              <option value="true">{t("record.public")}</option>
              <option value="false">{t("record.staff")}</option>
            </select>
            <label htmlFor={`${id}-review`}>{t("record.review")}</label>
            <input id={`${id}-review`} type="date" value={form.review_date ?? ""} onChange={(e) => set({ review_date: e.target.value || null })} />
            <fieldset className="record-assessment">
              <legend>{t("record.assessments")}</legend>
              {ASSESSMENT.map(([k, label, hint]) => (
                <span key={k} className="stack">
                  <label htmlFor={`${id}-${k}`}>{t(label)}</label>
                  <textarea id={`${id}-${k}`} value={form[k]} maxLength={2000} placeholder={t(hint)} onChange={(e) => set({ [k]: e.target.value })} />
                </span>
              ))}
            </fieldset>
          </fieldset>
          <div className="row gap wrap">
            {editable && <button type="button" className="small" disabled={save.isPending || needsReason} onClick={submit}>{t("record.save")}</button>}
            <button type="button" className="small" disabled={download.isPending} onClick={() => download.mutate({ format: "markdown" })}>{t("record.markdown")}</button>
            <button type="button" className="small" disabled={download.isPending} onClick={() => download.mutate({ format: "html" })}>{t("record.html")}</button>
            <button type="button" className="small" disabled={download.isPending} title={t("record.friaHint")}
                    onClick={() => download.mutate({ format: "html", document: "fria" })}>{t("record.fria")}</button>
            <button type="button" className="small" disabled={download.isPending} title={t("record.dpiaHint")}
                    onClick={() => download.mutate({ format: "html", document: "dpia" })}>{t("record.dpia")}</button>
          </div>
          {status && <p className="muted" role="status">{status}</p>}
        </>
      )}
    </details>
  );
}
