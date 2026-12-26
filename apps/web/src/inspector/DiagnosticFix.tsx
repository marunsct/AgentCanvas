/** A button that puts a problem right in one edit, where the way to do it is the same for everybody. */
import type { Diagnostic } from "../api/types";
import { can } from "../api/session";
import { useEditor } from "../editor/store";
import type { Command } from "../ir/commands";
import { type Channel, findElement, nameProblem, type WF } from "../ir/model";
import { CHAT_FIELD } from "./StateDesigner";

/**
 * What the field a block saves its result in holds, by block and setting; text where nothing is said. A step's result
 * is shown with the run's (`out`), not asked for when it starts, as in the templates.
 */
export const HOLDS: Record<string, string> = {
  "action.add_row.output": "object", "action.email.output": "object", "action.http.output": "object",
  "action.message.output": "object", "action.read_rows.output": "object", "connector.action.output": "object",
  "core.approval.output": "boolean", "core.decide.output": "object", "core.memory_recall.output": "array", "core.wait.output": "object",
  "guard.external.flag_output": "boolean", "guard.external.report_output": "object",
  "guard.injection.flag_output": "boolean", "guard.injection.report_output": "object",
  "guard.moderation.flag_output": "boolean", "guard.moderation.report_output": "object",
  "guard.pii.flag_output": "boolean", "guard.pii.report_output": "object",
  "guard.schema.flag_output": "boolean", "guard.schema.output": "object", "guard.schema.report_output": "object",
  "knowledge.search.output": "array", "knowledge.search.sources_output": "array",
};

/** The data field an E021 or E023 misses, as the step that names it needs it. */
function missingField(wf: WF, d: Pick<Diagnostic, "code" | "node_id" | "path" | "field">): Channel | null {
  const name = d.field;
  if (!name || nameProblem(name, wf.state.channels.map((c) => c.name), "data field")) return null;
  if (name === "messages") return CHAT_FIELD;
  if (name === "structured_response") return { name, type: { type: "object" }, io: "out" }; // an agent's structured output
  const el = d.node_id ? findElement(wf, d.node_id) : undefined;
  const setting = d.path?.replace(/^config\./, "");
  const type = HOLDS[`${el?.type}.${setting}`];
  if (type) return { name, type: { type }, io: "out" };
  const written = d.code === "E021" && (!setting || /^(output|writes\b.*)$/.test(setting));
  return { name, type: { type: "string" }, ...(written ? { io: "out" as const } : {}) };
}

/** The edit that solves `d` in `wf` and what its button says; null when a person has to decide. */
export function diagnosticFix(wf: WF, d: Pick<Diagnostic, "code" | "node_id" | "path" | "field">): { label: string; commands: Command[] } | null {
  if (d.code === "E071") { // kept per user, but the run is not told who that is
    const taken = new Set(wf.context.fields.map((f) => f.name));
    let name = "user_id";
    for (let i = 2; taken.has(name); i++) name = `user_id_${i}`; // one a caller fills in is not who they are
    const field = { name, type: { type: "string" }, source: "user" as const, required: false, description: "Who the run is for" };
    return { label: `Add ${name} (who the run is for)`, commands: [{ op: "SetContext", fields: [...wf.context.fields, field] }] };
  }
  if (d.code === "E021" || d.code === "E023") {
    const field = missingField(wf, d);
    return field && { label: `Add the data field “${field.name}”`, commands: [{ op: "SetChannels", channels: [...wf.state.channels, field] }] };
  }
  return null;
}

export function DiagnosticFix({ d }: { d: Diagnostic }) {
  const wf = useEditor((s) => s.wf);
  const dispatch = useEditor((s) => s.dispatch);
  const fix = wf && can("builder") ? diagnosticFix(wf, d) : null;
  if (!fix) return null;
  return <button type="button" className="small diag-fix" onClick={() => dispatch(fix.commands)}>{fix.label}</button>;
}
