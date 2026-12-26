/** A button that puts a problem right in one edit, where the way to do it is the same for everybody. */
import type { Diagnostic } from "../api/types";
import { can } from "../api/session";
import { useEditor } from "../editor/store";
import type { Command } from "../ir/commands";
import type { WF } from "../ir/model";

/** The edit that solves `d` in `wf` and what its button says; null when a person has to decide. */
export function diagnosticFix(wf: WF, d: Pick<Diagnostic, "code">): { label: string; commands: Command[] } | null {
  if (d.code === "E071") { // kept per user, but the run is not told who that is
    const taken = new Set(wf.context.fields.map((f) => f.name));
    let name = "user_id";
    for (let i = 2; taken.has(name); i++) name = `user_id_${i}`; // one a caller fills in is not who they are
    const field = { name, type: { type: "string" }, source: "user" as const, required: false, description: "Who the run is for" };
    return { label: `Add ${name} (who the run is for)`, commands: [{ op: "SetContext", fields: [...wf.context.fields, field] }] };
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
