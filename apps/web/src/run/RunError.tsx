import { useCopilot } from "../copilot/copilot";
import { runErrorHelp } from "../help/diagnostics";
import { HelpText } from "../help/HelpText";
import { useRun } from "./runStore";

/** Why the run failed or stopped, what that means and how to fix it, and "Ask the Copilot why": in the Run tab and
 * above the Timeline (where a failed run opened from Runs or History lands). */
export function RunError({ compact = false }: { compact?: boolean }) {
  const error = useRun((s) => s.error);
  if (!error) return null;
  return (
    // compact (the Timeline's) is not announced again: the Run tab's is the alert
    <div className={compact ? "run-error compact" : "run-error"} data-testid={compact ? "timeline-run-error" : "run-error"}>
      <p className="error-text" role={compact ? undefined : "alert"}>{error}</p>
      <HelpText help={runErrorHelp(error)} className="run-hint" />
      <button type="button" className="link small" data-testid={compact ? undefined : "ask-copilot-why"}
        onClick={() => useCopilot.getState().askFor(`Why did the last run fail? The error was: ${error}`, "ask")}>
        ✦ Ask the Copilot why
      </button>
    </div>
  );
}
