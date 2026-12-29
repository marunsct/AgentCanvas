/** Decision card for a pending interrupt (build-guide/06 §9): tool approval, approval, or input request; a Wait step
 * (kind "timer") only says what it waits for, since nobody decides it. What is asked is shown to be read
 * (ValueView); Edit opens it in an editor that keeps its type, and nothing is sent back unless something changed. */
import Form from "@rjsf/core";
import { BUTTON_TEMPLATES, withItemDefaults } from "../ui/rjsfTemplates";
import { validator } from "../ui/validator";
import { useState } from "react";
import { msg, useT } from "../i18n";
import { waitingFor } from "../inspector/wait";
import { Markdown } from "../ui/Markdown";
import { ValueEditor } from "./ValueEditor";
import { ValueView } from "./ValueView";
import { fieldLabel, isEmpty, ready, same, typedAnswer } from "./value";

export interface PendingInterrupt {
  id: string;
  kind: "tool_approval" | "approval" | "input" | "timer" | string;
  payload: unknown;
}

interface ActionRequest {
  name: string;
  args: Record<string, unknown>;
  description?: string;
}

const TITLE: Record<string, string> = {
  tool_approval: msg("inbox.card.toolTitle"),
  approval: msg("inbox.card.approvalTitle"),
  input: msg("inbox.card.inputTitle"),
};
const HINT: Record<string, string> = {
  tool_approval: msg("inbox.card.toolHint"),
  approval: msg("inbox.card.approvalHint"),
  input: msg("inbox.card.inputHint"),
};

/** `step`: the step that asks, where the page around the card does not name it (two approvals side by side). */
export function DecisionCard({ intr, step, onDecide, busy, onStop }: {
  intr: PendingInterrupt; step?: string; onDecide: (value: unknown) => void; busy?: boolean; onStop?: () => void;
}) {
  const t = useT();
  const payload = (intr.payload ?? {}) as Record<string, unknown>;
  if (intr.kind === "timer") return <WaitCard payload={payload} onStop={onStop} busy={busy} />;
  const needed = intr.kind === "input" ? t("inbox.card.inputNeeded") : t("inbox.card.approvalNeeded");
  return (
    <div className="interrupt-card" role="group" aria-label={step ? `${needed}: ${step}` : needed}>
      {step && <p className="card-step">{step}</p>}
      <b>{TITLE[intr.kind] ? t(TITLE[intr.kind]) : needed}</b>{" "}
      <small className="muted">{HINT[intr.kind] ? t(HINT[intr.kind]) : ""}</small>
      {intr.kind === "tool_approval"
        ? <ToolApproval requests={(payload.action_requests as ActionRequest[]) ?? []} onDecide={onDecide} busy={busy} />
        : intr.kind === "approval"
          ? <><About about={payload.about} /><ValueApproval value={payload.value} onDecide={onDecide} busy={busy} /></>
          : <InputRequest payload={payload} onDecide={onDecide} busy={busy} />}
    </div>
  );
}

/** A run paused at a Wait step: it continues on its own; Stop (builders) cancels it. */
function WaitCard({ payload, onStop, busy }: { payload: Record<string, unknown>; onStop?: () => void; busy?: boolean }) {
  const t = useT();
  return (
    <div className="interrupt-card waiting" role="group" aria-label={t("inbox.wait.title")}>
      <b>{t("inbox.wait.title")}</b> <small className="muted">{t("inbox.wait.hint")}</small>
      <p data-testid="wait-for">{t("inbox.wait.for", { what: waitingFor(payload) })}</p>
      {onStop && <button type="button" disabled={busy} onClick={onStop}>{t("inbox.wait.stop")}</button>}
    </div>
  );
}

function ToolApproval({ requests, onDecide, busy }: { requests: ActionRequest[]; onDecide: (v: unknown) => void; busy?: boolean }) {
  const t = useT();
  const [drafts, setDrafts] = useState<unknown[]>(() => requests.map((r) => r.args));
  const [editing, setEditing] = useState<ReadonlySet<number>>(new Set());
  const [message, setMessage] = useState("");
  const edited = requests.map((r, i) => !same(drafts[i], r.args));
  const approve = () =>
    onDecide({
      decisions: requests.map((r, i) =>
        (edited[i] ? { type: "edit", edited_action: { name: r.name, args: drafts[i] } } : { type: "approve" })),
    });
  return (
    <>
      {requests.map((r, i) => (
        <div key={i} className="action">
          <code>{r.name}</code>
          {editing.has(i)
            ? <ValueEditor original={r.args} label={t("inbox.card.argumentsOf", { tool: r.name })}
                onChange={(v) => setDrafts((all) => all.map((d, j) => (j === i ? v : d)))} />
            : (
              <>
                <div className="value-view" data-testid="decision-value"><ValueView value={r.args} /></div>
                <button type="button" className="link small" disabled={busy} aria-label={t("inbox.card.editArguments", { tool: r.name })}
                  onClick={() => setEditing(new Set([...editing, i]))}>{t("inbox.card.edit")}</button>
              </>
            )}
        </div>
      ))}
      <input aria-label={t("inbox.card.reasonLabel")} placeholder={t("inbox.card.reason")} value={message} onChange={(e) => setMessage(e.target.value)} />
      <div className="row gap">
        <button type="button" className="primary" disabled={busy || !drafts.every(ready)} onClick={approve}>
          {edited.some(Boolean) ? t("inbox.card.approveEdited") : t("inbox.card.approve")}
        </button>
        <button type="button" disabled={busy}
          onClick={() => onDecide({ decisions: requests.map(() => ({ type: "reject", message: message || "Rejected by reviewer" })) })}>
          {t("inbox.card.reject")}
        </button>
      </div>
    </>
  );
}

/** The fields the step shows beside what it asks (its "Also show"), such as the message a draft answers. */
function About({ about }: { about: unknown }) {
  const t = useT();
  const read = about && typeof about === "object" ? Object.entries(about).filter(([, v]) => !isEmpty(v)) : [];
  if (!read.length) return null;
  return (
    <section className="decision-about" aria-label={t("inbox.card.about")} data-testid="decision-about">
      {read.map(([name, value]) => <div key={name}><b className="small">{fieldLabel(name)}</b><ValueView value={value} /></div>)}
    </section>
  );
}

function ValueApproval({ value: asked, onDecide, busy }: { value: unknown; onDecide: (v: unknown) => void; busy?: boolean }) {
  const t = useT();
  const value = asked ?? null; // a step with nothing to show
  const [draft, setDraft] = useState<unknown>(value);
  const [editing, setEditing] = useState(false);
  const edited = !same(draft, value);
  const stopEditing = () => { setEditing(false); setDraft(value); };
  return (
    <>
      {editing
        ? <ValueEditor original={value} label={t("inbox.card.valueLabel")} onChange={setDraft} />
        : <div className="value-view" data-testid="decision-value"><ValueView value={value} /></div>}
      <div className="row gap">
        <button type="button" className="primary" disabled={busy || !ready(draft)}
          onClick={() => onDecide(edited ? { approved: true, value: draft } : { approved: true })}>
          {edited ? t("inbox.card.approveEdited") : t("inbox.card.approve")}
        </button>
        {editing
          ? <button type="button" disabled={busy} onClick={stopEditing}>{t("inbox.card.undoEdits")}</button>
          : <button type="button" disabled={busy} onClick={() => setEditing(true)}>{t("inbox.card.edit")}</button>}
        <button type="button" disabled={busy} onClick={() => onDecide({ approved: false })}>{t("inbox.card.reject")}</button>
      </div>
    </>
  );
}

const OURS = ["kind", "canvas_node_id", "prompt", "question", "error", "response_schema", "asked_by", "can_decline"];

function InputRequest({ payload, onDecide, busy }: { payload: Record<string, unknown>; onDecide: (v: unknown) => void; busy?: boolean }) {
  const t = useT();
  const schema = payload.response_schema as Record<string, unknown> | undefined;
  const [draft, setDraft] = useState("");
  const question = payload.prompt ?? payload.question;
  const rest = Object.fromEntries(Object.entries(payload).filter(([k]) => !OURS.includes(k)));
  return (
    <>
      {typeof payload.asked_by === "string" && payload.asked_by && <p className="muted small">{t("inbox.card.askedBy", { tool: payload.asked_by })}</p>}
      {typeof question === "string" && question && <Markdown text={question} />}
      {typeof payload.error === "string" && <p className="error-text" role="alert">{t("inbox.card.tryAgain", { why: payload.error })}</p>}
      {Object.keys(rest).length > 0 && <div className="value-view" data-testid="decision-value"><ValueView value={rest} /></div>}
      {schema ? (
        <Form schema={withItemDefaults(schema)} validator={validator} templates={{ ButtonTemplates: BUTTON_TEMPLATES }} onSubmit={(e) => onDecide(e.formData)} disabled={busy} />
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); if (!busy && draft.trim()) onDecide(typedAnswer(draft)); }}>
          <input placeholder={t("inbox.card.answer")} value={draft} onChange={(e) => setDraft(e.target.value)} aria-label={t("inbox.card.answerLabel")} />
          <button type="submit" className="primary" disabled={busy || !draft.trim()}>{t("inbox.card.sendAnswer")}</button>
        </form>
      )}
      {payload.can_decline === true && (
        <button type="button" disabled={busy} onClick={() => onDecide({ action: "decline" })}>{t("inbox.card.decline")}</button>
      )}
    </>
  );
}
