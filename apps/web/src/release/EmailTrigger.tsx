/** E-mail triggers (HELP-4): each e-mail that arrives starts a run. The mail comes from a mailbox the project connects
 * (IMAP, Settings › Mailboxes and webhooks) or from a mail service that posts it (a Mailgun route, SendGrid Inbound Parse,
 * Postmark inbound). Which part of the e-mail fills each input field is picked from a list, never written; the
 * address to send mail to (or to paste into the mail service) is shown with a Copy button. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import type { SampleOut, SkippedMail, TriggerCreated, TriggerOut } from "../api/generated";
import { msg, rich, useT } from "../i18n";
import { formatDateTime } from "../i18n/format";
import type { WF } from "../ir/model";
import { useActionConnections } from "../inspector/ActionFields";
import { type InputField, inputFields } from "../run/inputForm";
import { confirmDialog } from "../ui/dialog";
import { CopyText } from "./CopyText";
import { hookUrl } from "./WebhookTrigger";

export type Source = "imap" | "mailgun" | "sendgrid" | "postmark";

/** Where mail can come from (message keys). */
export const SOURCES: Record<Source, string> = {
  imap: msg("emailTrigger.source.imap"),
  mailgun: msg("emailTrigger.source.mailgun"),
  sendgrid: msg("emailTrigger.source.sendgrid"),
  postmark: msg("emailTrigger.source.postmark"),
};

const PASTE: Record<Exclude<Source, "imap">, string> = {
  mailgun: msg("emailTrigger.paste.mailgun"),
  sendgrid: msg("emailTrigger.paste.sendgrid"),
  postmark: msg("emailTrigger.paste.postmark"),
};

/** The parts of an e-mail an input field can be filled with, in plain words (message keys). */
export const EMAIL_PARTS: [string, string][] = [
  ["text", msg("emailTrigger.part.text")],
  ["subject", msg("emailTrigger.part.subject")],
  ["from", msg("emailTrigger.part.from")],
  ["from_name", msg("emailTrigger.part.fromName")],
  ["full_text", msg("emailTrigger.part.fullText")],
  ["to", msg("emailTrigger.part.to")],
  ["cc", msg("emailTrigger.part.cc")],
  ["message_id", msg("emailTrigger.part.messageId")],
  ["date", msg("emailTrigger.part.date")],
  ["attachments", msg("emailTrigger.part.attachments")],
];

/** A first guess at the part of an e-mail that fills an input field, from the field's name ("" for none). Pure. */
export function suggest(field: string): string {
  const n = field.toLowerCase();
  if (/attach|file|document/.test(n)) return "attachments";
  if (/subject|title|topic/.test(n)) return "subject";
  if (/message_?id|thread/.test(n)) return "message_id";
  if (/(^|_)(e?mail|from|sender|address)($|_)/.test(n) && !/body|text/.test(n)) return "from";
  if (/name|who|customer|person/.test(n)) return "from_name";
  if (/date|when|time/.test(n)) return "date";
  if (/question|message|body|text|content|request|ticket|query|input|issue|description|prompt|email/.test(n)) return "text";
  return "";
}

/** The trigger's mapping from what was picked: a template per filled field (null when nothing is picked: the e-mail's
 * own fields are the input). Pure. */
export function mappingFor(choice: Record<string, string>): Record<string, string> | null {
  const out = Object.fromEntries(Object.entries(choice).filter(([, part]) => part).map(([f, part]) => [f, `{{ body.${part} }}`]));
  return Object.keys(out).length ? out : null;
}

/** What a kept mapping picked, for the pickers (a template that is not one part of the e-mail is left out). Pure. */
export function choiceOf(mapping: unknown): Record<string, string> {
  if (!mapping || typeof mapping !== "object") return {};
  const out: Record<string, string> = {};
  for (const [f, t] of Object.entries(mapping as Record<string, unknown>)) {
    const m = typeof t === "string" ? /^\{\{\s*body\.([a-z_]+)\s*\}\}$/.exec(t.trim()) : null;
    if (m) out[f] = m[1];
  }
  return out;
}

/** The workflow's input fields a mapping can fill (its conversation's messages too: an e-mail's text starts it). */
function fieldsOf(wf: WF | null): InputField[] {
  return wf ? inputFields(wf) : [];
}

function Pickers({ fields, choice, onChange }: { fields: InputField[]; choice: Record<string, string>; onChange: (c: Record<string, string>) => void }) {
  const t = useT();
  if (!fields.length) return <p className="small muted">{t("emailTrigger.openWorkflow")}</p>;
  return (
    <table className="small email-pickers" aria-label={t("emailTrigger.pickers")}>
      <tbody>
        {fields.map((f) => (
          <tr key={f.name}>
            <td><b>{f.label ?? f.name}</b></td>
            <td>
              <select aria-label={t("emailTrigger.fill", { field: f.name })} value={choice[f.name] ?? ""} onChange={(e) => onChange({ ...choice, [f.name]: e.target.value })}>
                <option value="">{t("emailTrigger.notFromMail")}</option>
                {EMAIL_PARTS.map(([part, label]) => <option key={part} value={part}>{t(label)}</option>)}
              </select>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const splitList = (text: string) => text.split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean);

export function NewEmailTrigger({ onCreate, wf }: {
  onCreate: (config: Record<string, unknown>, secret?: string) => Promise<boolean | void>; wf?: WF | null;
}) {
  const t = useT();
  const [source, setSource] = useState<Source>("imap");
  const connections = useActionConnections();
  const mailboxes = (Array.isArray(connections.data) ? connections.data : []).filter((c) => c.kind === "imap");
  const [connection, setConnection] = useState("");
  const [folder, setFolder] = useState("INBOX");
  const [senders, setSenders] = useState("");
  const [secret, setSecret] = useState("");
  const fields = useMemo(() => fieldsOf(wf ?? null), [wf]);
  const [choice, setChoice] = useState<Record<string, string>>({});
  useEffect(() => { // a first guess for each field, once the workflow is known
    setChoice(Object.fromEntries(fields.map((f) => [f.name, suggest(f.name)])));
  }, [fields]);
  const chosen = connection || mailboxes[0]?.id || "";
  const blocker = source === "imap" && !chosen ? t("emailTrigger.addMailbox") : null;
  const create = () => {
    const config: Record<string, unknown> = { source, input_mapping: mappingFor(choice) };
    if (source === "imap") { config.connection_id = chosen; config.folder = folder.trim() || "INBOX"; }
    if (senders.trim()) config.senders = splitList(senders);
    return onCreate(config, source === "mailgun" && secret.trim() ? secret.trim() : undefined).then(() => setSecret(""));
  };
  return (
    <fieldset className="email-builder">
      <legend className="small">{t("emailTrigger.title")}</legend>
      <div className="row gap wrap small">
        <label className="row gap">{t("emailTrigger.comesFrom")}
          <select aria-label={t("emailTrigger.sourceLabel")} value={source} onChange={(e) => setSource(e.target.value as Source)}>
            {(Object.keys(SOURCES) as Source[]).map((s) => <option key={s} value={s}>{t(SOURCES[s])}</option>)}
          </select>
        </label>
        {source === "imap" && mailboxes.length > 0 && (
          <>
            <select aria-label={t("emailTrigger.mailbox")} value={chosen} onChange={(e) => setConnection(e.target.value)}>
              {mailboxes.map((c) => <option key={c.id} value={c.id}>{c.name}{c.config.address ? ` (${String(c.config.address)})` : ""}</option>)}
            </select>
            <input aria-label={t("emailTrigger.folder")} value={folder} onChange={(e) => setFolder(e.target.value)} size={10}
              placeholder="INBOX" // i18n-ignore: a folder's name
            />
          </>
        )}
      </div>
      {source === "imap" && Array.isArray(connections.data) && mailboxes.length === 0 && (
        <p className="small warn-text">{rich("emailTrigger.noMailbox", { link: <a href="/settings/action-connections">{t("emailTrigger.mailboxSettings")}</a> })}</p>
      )}
      {source === "imap" && mailboxes.length > 0 && <p className="small muted">{t("emailTrigger.reads")}</p>}
      {source !== "imap" && <p className="small muted">{t(PASTE[source])}</p>}
      {source === "mailgun" && (
        <label className="small">{t("emailTrigger.key")}
          <input type="password" autoComplete="off" aria-label={t("emailTrigger.keyLabel")} value={secret} onChange={(e) => setSecret(e.target.value)} />
        </label>
      )}
      <label className="small">{t("emailTrigger.senders")}
        <input aria-label={t("emailTrigger.sendersLabel")} value={senders} onChange={(e) => setSenders(e.target.value)} placeholder={t("emailTrigger.anyone")} />
      </label>
      <Pickers fields={fields} choice={choice} onChange={setChoice} />
      <p className="small muted">{t("emailTrigger.automatic")}</p>
      {blocker && <p className="small muted">{blocker}</p>}
      <button type="button" className="small" disabled={Boolean(blocker)} onClick={() => void create()}>{t("emailTrigger.add")}</button>
    </fieldset>
  );
}

/** An e-mail trigger in the list: where mail goes (to copy), which mail it takes, a test e-mail, and the pickers. */
const SKIPPED: Record<string, string> = {
  automatic: msg("emailTrigger.skipped.automatic"),
  sender: msg("emailTrigger.skipped.sender"),
  too_large: msg("emailTrigger.skipped.too_large"),
  held: msg("emailTrigger.skipped.held"),
  refused: msg("emailTrigger.skipped.refused"),
};

/** The last e-mails that did not start a run, and why: where a mail went that nobody saw a run for. */
function SkippedMails({ mails }: { mails: SkippedMail[] }) {
  const t = useT();
  if (mails.length === 0) return null;
  return (
    <details data-testid="email-skipped">
      <summary>{t("emailTrigger.skipped", { n: mails.length })}</summary>
      <ul>
        {mails.map((m, i) => (
          <li key={`${m.at}-${i}`}>
            {formatDateTime(m.at)}{m.sender && <> · {m.sender} · “{m.subject || t("emailTrigger.noSubject")}”</>}
            {": "}{t(SKIPPED[m.why] ?? "", { why: m.detail })}
          </li>
        ))}
      </ul>
    </details>
  );
}

export function EmailRow({ t: trigger, act, onShown, wf }: {
  t: TriggerOut; act: (call: () => Promise<unknown>) => Promise<void>; onShown: (t: TriggerCreated) => void; wf?: WF | null;
}) {
  const t = useT();
  const source = String(trigger.config.source ?? "imap") as Source;
  const [editing, setEditing] = useState(false);
  const [choice, setChoice] = useState<Record<string, string>>(() => choiceOf(trigger.config.input_mapping));
  const [secret, setSecret] = useState("");
  const fields = useMemo(() => fieldsOf(wf ?? null), [wf]);
  const listening = !!trigger.listening_until;
  const sample = useQuery({
    queryKey: ["trigger-sample", trigger.id],
    queryFn: () => apiFetch<SampleOut>(`/triggers/${trigger.id}/sample`),
    enabled: listening || !!trigger.sample_at,
    refetchInterval: listening ? 3000 : false,
  });
  const caught = sample.data?.received_at ? (sample.data.body as Record<string, unknown> | undefined) : undefined;
  const qc = useQueryClient();
  useEffect(() => { if (listening && caught) void qc.invalidateQueries({ queryKey: ["triggers"] }); }, [listening, caught, qc]);
  const patch = (json: Record<string, unknown>) => act(async () => {
    const out = await apiFetch<TriggerCreated>(`/triggers/${trigger.id}`, { method: "PATCH", json });
    if (out.secret || out.secret_url) onShown(out);
  });
  const rotate = async () => {
    const address = source === "sendgrid";
    if (await confirmDialog({
      title: address ? t("webhook.newAddressTitle") : t("emailTrigger.newPasswordTitle"),
      body: address ? t("webhook.newAddressBody") : t("emailTrigger.newPasswordBody"),
      confirm: address ? t("emailTrigger.newAddress") : t("emailTrigger.newPassword"), danger: true,
    })) await patch({ rotate_secret: true });
  };
  const senders = Array.isArray(trigger.config.senders) ? (trigger.config.senders as string[]) : [];
  const needsKey = source === "mailgun" && !trigger.secret_set;
  return (
    <div className="webhook-row small" data-testid="email-row">
      {source === "imap" ? (
        <div className="row gap wrap">
          <span>{t("emailTrigger.sendTo")}</span>
          {trigger.address ? <CopyText text={trigger.address} label={t("emailTrigger.mailboxAddress")} testId="email-address" />
            : <span className="warn-text">{t("emailTrigger.noAddress")}</span>}
          <span className="muted">· {t("emailTrigger.inFolder", { folder: String(trigger.config.folder ?? "INBOX") })}</span>
        </div>
      ) : (
        <div className="row gap wrap">
          <span>{t("emailTrigger.postsTo", { source: t(SOURCES[source] ?? "") })}</span>
          {trigger.url ? <CopyText text={hookUrl(trigger.url)} label={t("emailTrigger.address")} testId="email-address" />
            : <span className="muted">{t("emailTrigger.addressHidden")}</span>}
        </div>
      )}
      {needsKey && (
        <div className="row gap wrap" data-testid="email-needs-key">
          <span className="warn-text">{t("emailTrigger.needsKey")}</span>
          <input type="password" autoComplete="off" aria-label={t("emailTrigger.keyLabel")} value={secret} onChange={(e) => setSecret(e.target.value)} />
          <button type="button" className="small" disabled={!secret.trim()} onClick={() => void patch({ secret: secret.trim() }).then(() => setSecret(""))}>{t("common.save")}</button>
        </div>
      )}
      <p className="muted">{senders.length ? t("emailTrigger.onlyFrom", { senders: senders.join(", ") }) : t("emailTrigger.fromAnyone")}</p>
      <div className="row gap wrap">
        <button type="button" className="link small" aria-pressed={listening}
          onClick={() => void act(() => apiFetch(`/triggers/${trigger.id}/listen`, { method: "POST", json: { on: !listening } }))}>
          {listening ? t("emailTrigger.stopWaiting") : t("emailTrigger.wait")}
        </button>
        <button type="button" className="link small" aria-expanded={editing} onClick={() => setEditing(!editing)}>{t("emailTrigger.map")}</button>
        {(source === "sendgrid" || source === "postmark") && (
          <button type="button" className="link small" onClick={() => void rotate()}>
            {source === "sendgrid" ? t("emailTrigger.newAddress") : t("emailTrigger.newPassword")}
          </button>
        )}
      </div>
      <SkippedMails mails={trigger.skipped_mail ?? []} />
      {listening && !caught && <p className="muted" aria-live="polite">{t("emailTrigger.waiting")}</p>}
      {caught && (
        <p className="muted" data-testid="email-sample">
          {rich("emailTrigger.sample", {
            from: <b>{String(caught.from ?? "?")}</b>, subject: String(caught.subject ?? ""), text: String(caught.text ?? "").slice(0, 120),
          })}
        </p>
      )}
      {editing && (
        <div>
          <Pickers fields={fields} choice={choice} onChange={setChoice} />
          <button type="button" className="small" onClick={() => void patch({ input_mapping: mappingFor(choice) }).then(() => setEditing(false))}>{t("common.save")}</button>
        </div>
      )}
    </div>
  );
}
