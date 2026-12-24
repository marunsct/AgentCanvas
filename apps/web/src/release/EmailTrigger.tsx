/** E-mail triggers (HELP-4): each e-mail that arrives starts a run. The mail comes from a mailbox the project connects
 * (IMAP, Settings › Mailboxes and webhooks) or from a mail service that posts it (a Mailgun route, SendGrid Inbound Parse,
 * Postmark inbound). Which part of the e-mail fills each input field is picked from a list, never written; the
 * address to send mail to (or to paste into the mail service) is shown with a Copy button. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import type { SampleOut, TriggerCreated, TriggerOut } from "../api/generated";
import type { WF } from "../ir/model";
import { useActionConnections } from "../inspector/ActionFields";
import { type InputField, inputFields } from "../run/inputForm";
import { CopyText } from "./CopyText";
import { hookUrl } from "./WebhookTrigger";

export type Source = "imap" | "mailgun" | "sendgrid" | "postmark";

export const SOURCES: Record<Source, string> = {
  imap: "A mailbox I connect (IMAP: Gmail, Outlook, any mail server)",
  mailgun: "A Mailgun route",
  sendgrid: "SendGrid Inbound Parse",
  postmark: "Postmark inbound",
};

const PASTE: Record<Exclude<Source, "imap">, string> = {
  mailgun: "In Mailgun: Receiving › Create route, action “Forward” to this address; then paste the route's HTTP webhook signing key (Settings › API Security) below.",
  sendgrid: "In SendGrid: Settings › Inbound Parse › Add Host & URL, and paste this address as the Destination URL. Keep it like a password: anyone with it can send mail in.",
  postmark: "In Postmark: your server's inbound stream › Settings, and paste this address (it holds a user name and password) as the webhook URL.",
};

/** The parts of an e-mail an input field can be filled with, in plain words. */
export const EMAIL_PARTS: [string, string][] = [
  ["text", "Message (without quoted replies)"],
  ["subject", "Subject"],
  ["from", "Sender's address"],
  ["from_name", "Sender's name"],
  ["full_text", "Whole message text"],
  ["to", "To addresses"],
  ["cc", "Cc addresses"],
  ["message_id", "Message id (to reply in the same thread)"],
  ["date", "Date sent"],
  ["attachments", "Attachments (files)"],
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
  if (!fields.length) return <p className="small muted">Open the workflow to choose which part of each e-mail fills its input; without a choice the e-mail's own fields (from, subject, text…) are the input.</p>;
  return (
    <table className="small email-pickers" aria-label="what fills each input field">
      <tbody>
        {fields.map((f) => (
          <tr key={f.name}>
            <td><b>{f.label ?? f.name}</b></td>
            <td>
              <select aria-label={`fill ${f.name} with`} value={choice[f.name] ?? ""} onChange={(e) => onChange({ ...choice, [f.name]: e.target.value })}>
                <option value="">— not from the e-mail —</option>
                {EMAIL_PARTS.map(([part, label]) => <option key={part} value={part}>{label}</option>)}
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
  const blocker = source === "imap" && !chosen ? "Add a mailbox connection first" : null;
  const create = () => {
    const config: Record<string, unknown> = { source, input_mapping: mappingFor(choice) };
    if (source === "imap") { config.connection_id = chosen; config.folder = folder.trim() || "INBOX"; }
    if (senders.trim()) config.senders = splitList(senders);
    return onCreate(config, source === "mailgun" && secret.trim() ? secret.trim() : undefined).then(() => setSecret(""));
  };
  return (
    <fieldset className="email-builder">
      <legend className="small">E-mail: each e-mail that arrives starts a run</legend>
      <div className="row gap wrap small">
        <label className="row gap">Mail comes from
          <select aria-label="where the mail comes from" value={source} onChange={(e) => setSource(e.target.value as Source)}>
            {(Object.keys(SOURCES) as Source[]).map((s) => <option key={s} value={s}>{SOURCES[s]}</option>)}
          </select>
        </label>
        {source === "imap" && mailboxes.length > 0 && (
          <>
            <select aria-label="mailbox" value={chosen} onChange={(e) => setConnection(e.target.value)}>
              {mailboxes.map((c) => <option key={c.id} value={c.id}>{c.name}{c.config.address ? ` (${String(c.config.address)})` : ""}</option>)}
            </select>
            <input aria-label="folder" value={folder} onChange={(e) => setFolder(e.target.value)} size={10} placeholder="INBOX" />
          </>
        )}
      </div>
      {source === "imap" && Array.isArray(connections.data) && mailboxes.length === 0 && (
        <p className="small warn-text">No mailbox yet: add one under <a href="/settings/action-connections">Settings › Mailboxes and webhooks</a> (kind “Mailbox (IMAP)”), then come back.</p>
      )}
      {source === "imap" && mailboxes.length > 0 && <p className="small muted">Mail that arrives from now on is read about once a minute and left unread. Forward or send mail to the mailbox to start runs.</p>}
      {source !== "imap" && <p className="small muted">{PASTE[source]}</p>}
      {source === "mailgun" && (
        <label className="small">HTTP webhook signing key (you can paste it later)
          <input type="password" autoComplete="off" aria-label="Mailgun signing key" value={secret} onChange={(e) => setSecret(e.target.value)} />
        </label>
      )}
      <label className="small">Only from (optional: addresses or domains, e.g. example.com)
        <input aria-label="only from these senders" value={senders} onChange={(e) => setSenders(e.target.value)} placeholder="anyone" />
      </label>
      <Pickers fields={fields} choice={choice} onChange={setChoice} />
      <p className="small muted">Automatic mail (out-of-office replies, bounces, newsletters) never starts a run.</p>
      {blocker && <p className="small muted">{blocker}</p>}
      <button type="button" className="small" disabled={Boolean(blocker)} onClick={() => void create()}>+ E-mail trigger</button>
    </fieldset>
  );
}

/** An e-mail trigger in the list: where mail goes (to copy), which mail it takes, a test e-mail, and the pickers. */
export function EmailRow({ t, act, onShown, wf }: {
  t: TriggerOut; act: (call: () => Promise<unknown>) => Promise<void>; onShown: (t: TriggerCreated) => void; wf?: WF | null;
}) {
  const source = String(t.config.source ?? "imap") as Source;
  const [editing, setEditing] = useState(false);
  const [choice, setChoice] = useState<Record<string, string>>(() => choiceOf(t.config.input_mapping));
  const [secret, setSecret] = useState("");
  const fields = useMemo(() => fieldsOf(wf ?? null), [wf]);
  const listening = !!t.listening_until;
  const sample = useQuery({
    queryKey: ["trigger-sample", t.id],
    queryFn: () => apiFetch<SampleOut>(`/triggers/${t.id}/sample`),
    enabled: listening || !!t.sample_at,
    refetchInterval: listening ? 3000 : false,
  });
  const caught = sample.data?.received_at ? (sample.data.body as Record<string, unknown> | undefined) : undefined;
  const qc = useQueryClient();
  useEffect(() => { if (listening && caught) void qc.invalidateQueries({ queryKey: ["triggers"] }); }, [listening, caught, qc]);
  const patch = (json: Record<string, unknown>) => act(async () => {
    const out = await apiFetch<TriggerCreated>(`/triggers/${t.id}`, { method: "PATCH", json });
    if (out.secret || out.secret_url) onShown(out);
  });
  const senders = Array.isArray(t.config.senders) ? (t.config.senders as string[]) : [];
  const needsKey = source === "mailgun" && !t.secret_set;
  return (
    <div className="webhook-row small" data-testid="email-row">
      {source === "imap" ? (
        <div className="row gap wrap">
          <span>Send or forward mail to</span>
          {t.address ? <CopyText text={t.address} label="the mailbox's address" testId="email-address" /> : <span className="warn-text">the mailbox (its connection has no address)</span>}
          <span className="muted">· folder {String(t.config.folder ?? "INBOX")}</span>
        </div>
      ) : (
        <div className="row gap wrap">
          <span>{SOURCES[source]} posts to</span>
          {t.url ? <CopyText text={hookUrl(t.url)} label="the address" testId="email-address" /> : <span className="muted">its secret address (shown when made)</span>}
        </div>
      )}
      {needsKey && (
        <div className="row gap wrap" data-testid="email-needs-key">
          <span className="warn-text">⚠ Refuses every e-mail until you paste Mailgun's HTTP webhook signing key.</span>
          <input type="password" autoComplete="off" aria-label="Mailgun signing key" value={secret} onChange={(e) => setSecret(e.target.value)} />
          <button type="button" className="small" disabled={!secret.trim()} onClick={() => void patch({ secret: secret.trim() }).then(() => setSecret(""))}>Save</button>
        </div>
      )}
      <p className="muted">{senders.length ? `Only mail from ${senders.join(", ")}.` : "Mail from anyone."} Automatic mail never runs.</p>
      <div className="row gap wrap">
        <button type="button" className="link small" aria-pressed={listening}
          onClick={() => void act(() => apiFetch(`/triggers/${t.id}/listen`, { method: "POST", json: { on: !listening } }))}>
          {listening ? "Stop waiting" : "Wait for a test e-mail"}
        </button>
        <button type="button" className="link small" aria-expanded={editing} onClick={() => setEditing(!editing)}>Choose what fills each field</button>
        {(source === "sendgrid" || source === "postmark") && (
          <button type="button" className="link small" onClick={() => void patch({ rotate_secret: true })}>
            {source === "sendgrid" ? "New secret address" : "New password"}
          </button>
        )}
      </div>
      {listening && !caught && <p className="muted" aria-live="polite">Waiting… send a test e-mail now (for ten minutes). It is kept to check the fields, not run.</p>}
      {caught && (
        <p className="muted" data-testid="email-sample">
          Test e-mail from <b>{String(caught.from ?? "?")}</b>: “{String(caught.subject ?? "")}” — {String(caught.text ?? "").slice(0, 120)}
        </p>
      )}
      {editing && (
        <div>
          <Pickers fields={fields} choice={choice} onChange={setChoice} />
          <button type="button" className="small" onClick={() => void patch({ input_mapping: mappingFor(choice) }).then(() => setEditing(false))}>Save</button>
        </div>
      )}
    </div>
  );
}
