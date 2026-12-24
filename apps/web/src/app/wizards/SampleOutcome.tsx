/** What a wizard's sample would really do, in plain words (N6): what a person would be asked, and the e-mail, message
 * or row it would send, each to be read as it would arrive. Nothing was sent. */
import type { Outcome, WouldSend } from "../../api/generated";
import { ValueView } from "../../inbox/ValueView";
import { msg, useT } from "../../i18n";

const KIND: Record<string, string> = {
  email: msg("wizard.outcome.email"), message: msg("wizard.outcome.message"), row: msg("wizard.outcome.row"),
  http: msg("wizard.outcome.http"), connector: msg("wizard.outcome.connector"), tool: msg("wizard.outcome.tool"),
};
const FIELD: Record<string, string> = {
  to: msg("wizard.field.to"), cc: msg("wizard.field.cc"), bcc: msg("wizard.field.bcc"), subject: msg("wizard.field.subject"),
  body: msg("wizard.field.body"), title: msg("wizard.field.title"), text: msg("wizard.field.text"), fields: msg("wizard.field.fields"),
  table: msg("wizard.field.table"), row: msg("wizard.field.row"), app: msg("wizard.field.app"), action: msg("wizard.field.action"),
  attachments: msg("wizard.field.attachments"),
};
const HIDDEN = new Set(["in_reply_to", "references", "headers"]); // how it travels, not what it says

export function SampleOutcome({ outcome }: { outcome: Outcome }) {
  const t = useT();
  const { waits_for: waits = [], sends = [], result = [] } = outcome;
  return (
    <div className="stack gap" data-testid="wizard-outcome">
      {waits.map((w, i) => (
        <section key={i} aria-label={t("wizard.outcome.asks", { step: w.step })}>
          <p><b>{t("wizard.outcome.asks", { step: w.step })}</b></p>
          <div className="value-view"><ValueView value={w.value} /></div>
          {w.kind === "input"
            ? <p className="muted small">{t("wizard.outcome.needsAnswer")}</p>
            : <p className="muted small">{sends.length > 0 ? t("wizard.outcome.approvedThen") : t("wizard.outcome.approved")}</p>}
        </section>
      ))}
      {sends.map((s, i) => <Sends key={i} s={s} />)}
      {outcome.answer && (
        <section aria-label={t("wizard.outcome.answer")}>
          <p><b>{t("wizard.outcome.answer")}</b></p>
          <div className="value-view"><ValueView value={outcome.answer} /></div>
        </section>
      )}
      {result.length > 0 && (
        <section aria-label={t("wizard.outcome.result")}>
          <p><b>{t("wizard.outcome.result")}</b></p>
          <div className="value-view"><ValueView value={Object.fromEntries(result.map((r) => [r.label, r.value]))} /></div>
        </section>
      )}
      {outcome.stopped && <p className="warn-text small" role="alert">{t("wizard.outcome.stopped", { why: outcome.stopped })}</p>}
      {sends.length > 0 && <p className="ok-text small" data-testid="wizard-nothing-sent">{t("wizard.outcome.nothingSent")}</p>}
    </div>
  );
}

function Sends({ s }: { s: WouldSend }) {
  const t = useT();
  const title = KIND[s.kind] ? t(KIND[s.kind]) : s.summary;
  const fields = Object.fromEntries(Object.entries(s.fields ?? {}).filter(([k]) => !HIDDEN.has(k))
    .map(([k, v]) => [s.kind !== "tool" && FIELD[k] ? t(FIELD[k]) : k, k === "to" && Array.isArray(v) ? v.join(", ") : v]));
  return (
    <section aria-label={title} data-testid={`would-send-${s.kind}`}>
      <p><b>{title}</b> {s.step && <span className="muted small">{t("wizard.outcome.step", { step: s.step })}</span>}</p>
      <div className="value-view"><ValueView value={Object.keys(fields).length ? fields : s.summary} /></div>
    </section>
  );
}
