import { useShallow } from "zustand/react/shallow";
import { useT } from "../i18n";
import { useRun } from "./runStore";

/** How the run is going, said by a screen reader as it changes: that it started, waits for an answer, finished or
 * failed was only to be seen. (Why it failed is announced by the error itself.) */
export function RunStatus() {
  const t = useT();
  const run = useRun(useShallow((s) => ({
    busy: s.running || s.starting, stopping: s.stopping, waits: s.interrupts.filter((i) => i.kind !== "timer").length,
    timer: s.interrupts.some((i) => i.kind === "timer"), paused: s.breakpoint, failed: s.error !== null, done: s.finalOutput !== null,
  })));
  const said = run.stopping ? t("run.status.stopping")
    : run.busy ? t("run.status.running")
    : run.failed ? t("run.status.failed")
    : run.waits > 0 ? t("run.status.waits", { count: run.waits })
    : run.timer ? t("run.status.timer")
    : run.paused ? t("run.status.breakpoint")
    : run.done ? t("run.status.finished") : "";
  return <p className="visually-hidden" role="status" data-testid="run-status">{said}</p>;
}
